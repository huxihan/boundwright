import React, { useEffect, useState } from 'react';
import type { IrStateMachine, OrphanTodo, WorkpackFixMode, WorkpackOrigin } from '../types';
import type { RuntimeMode } from '../runtime/types';
import type { Brief } from '../presentation/brief';
import { humanText } from '../presentation/copy';
import { KIND_LABEL, offlineCreateCommand, type WorkpackDraft } from '../presentation/workpack';
import { CollapsibleMatrix } from './CollapsibleMatrix';

function copyTextSafe(text: string): boolean {
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).catch(() => {});
      return true;
    }
  } catch {
    // 忽略离线剪贴板限制
  }
  return false;
}

interface BriefPanelProps {
  brief: Brief | null;
  runtimeMode: RuntimeMode;
  activeMachine?: IrStateMachine | null;
  canOpenFile?: boolean;
  submittingClusterId?: string | null;
  impactActive?: boolean;
  onClose: () => void;
  onEnterModule?: (moduleId: string) => void;
  onHighlightImpact?: () => void;
  onOpenWorkpack?: (name: string) => void;
  onCreateWorkpack: (input: {
    title: string;
    kind: WorkpackDraft['kind'];
    fixMode?: WorkpackFixMode | null;
    origin: WorkpackOrigin;
  }) => Promise<{ readOnly?: boolean; command?: string; message?: string; error?: string }>;
  onClarifyOrphan?: (
    todo: OrphanTodo,
    decision: 'adopt' | 'refine' | 'cleanup-planned',
    statement?: string,
  ) => Promise<void>;
  onOpenWorkspaceFile?: (relPath: string) => void;
}

export function BriefPanel({
  brief,
  runtimeMode,
  activeMachine,
  canOpenFile,
  submittingClusterId,
  impactActive,
  onClose,
  onEnterModule,
  onHighlightImpact,
  onOpenWorkpack,
  onCreateWorkpack,
  onClarifyOrphan,
  onOpenWorkspaceFile,
}: BriefPanelProps) {
  const [activeDraft, setActiveDraft] = useState<WorkpackDraft | null>(null);
  const [draftTitle, setDraftTitle] = useState('');
  const [creating, setCreating] = useState(false);
  const [feedback, setFeedback] = useState<{ text: string; command?: string } | null>(null);
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [refiningCluster, setRefiningCluster] = useState<string | null>(null);
  const [refineText, setRefineText] = useState('');

  const targetKey = brief ? JSON.stringify(brief.target) : '';
  useEffect(() => {
    setActiveDraft(null);
    setDraftTitle('');
    setFeedback(null);
    setCopiedCmd(false);
    setRefiningCluster(null);
    setRefineText('');
  }, [targetKey]);

  if (!brief) return null;

  const canHighlight = brief.target.kind === 'module' || brief.target.kind === 'state';

  const handleOpenDraft = (draft: WorkpackDraft) => {
    setActiveDraft(draft);
    setDraftTitle(draft.title);
    setCopiedCmd(false);
    if (runtimeMode === 'static') {
      const cmd = offlineCreateCommand(draft);
      setFeedback({
        text: '当前为只读离线快照，复制下方命令即可在工作区创建工作包：',
        command: cmd,
      });
    } else {
      setFeedback(null);
    }
  };

  const handleConfirmDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeDraft || !draftTitle.trim()) return;
    if (runtimeMode === 'static') {
      const cmd = offlineCreateCommand({ ...activeDraft, title: draftTitle.trim() });
      copyTextSafe(cmd);
      setCopiedCmd(true);
      setFeedback({
        text: '当前为只读离线快照，已为你准备可复制的创建命令：',
        command: cmd,
      });
      return;
    }
    setCreating(true);
    try {
      const res = await onCreateWorkpack({
        title: draftTitle.trim(),
        kind: activeDraft.kind,
        origin: activeDraft.origin,
      });
      if (res.error) {
        setFeedback({ text: res.error });
      } else if (res.readOnly && res.command) {
        setFeedback({
          text: res.message || '当前为只读离线快照，请复制以下命令创建工作包：',
          command: res.command,
        });
      } else {
        setActiveDraft(null);
        setFeedback({ text: '已立项工作包，可前往演进看板继续推进。' });
      }
    } finally {
      setCreating(false);
    }
  };

  const offlineCmdPreview =
    activeDraft && runtimeMode === 'static'
      ? offlineCreateCommand({ ...activeDraft, title: draftTitle.trim() || activeDraft.title })
      : feedback?.command;

  return (
    <aside className="bw-sidebar-card" id="inspector-drawer" aria-live="polite">
      <div className="bw-drawer-head">
        <div className="bw-drawer-head-row">
          <span className={`bw-inline-tag health-${brief.health}`}>{brief.kicker} · {brief.healthLabel}</span>
          <button type="button" className="bw-drawer-close" onClick={onClose} title="收起简报">
            × 收起
          </button>
        </div>
        <h2 id="drawer-title">{brief.kicker} · {brief.title}</h2>
      </div>

      <div id="drawer-body" className="bw-brief-layers">
        {/* 第 1 层：定位 */}
        <section className="bw-info-block" data-brief-layer="position">
          <h4>定位</h4>
          <p className="bw-body-text">{brief.position.summary}</p>
          {brief.position.relations.length > 0 && (
            <dl className="bw-brief-relations">
              {brief.position.relations.map((r, idx) => (
                <div key={idx} className="bw-brief-rel-row">
                  <dt>{r.label}</dt>
                  <dd>{r.value}</dd>
                </div>
              ))}
            </dl>
          )}

          <div className="bw-brief-inline-actions">
            {onEnterModule && brief.target.kind === 'module' && brief.moduleId && (
              <button
                type="button"
                className="bw-primary-link-btn"
                data-action="enter-flow-graph"
                onClick={() => onEnterModule(brief.moduleId!)}
              >
                进入流转子图 →
              </button>
            )}
            {canHighlight && onHighlightImpact && (
              <button
                type="button"
                className={`bw-ghost-btn ${impactActive ? 'is-active' : ''}`}
                data-action="highlight-impact"
                onClick={onHighlightImpact}
              >
                {impactActive ? '取消影响点高亮' : '查看影响点'}
              </button>
            )}
          </div>

          {brief.codePaths.length > 0 && (
            <details className="bw-subtle-details" data-brief-code>
              <summary>相关代码（{brief.codePaths.length}）</summary>
              <ul className="bw-code-path-list">
                {brief.codePaths.map((p) => (
                  <li key={p}>
                    {canOpenFile && onOpenWorkspaceFile ? (
                      <button
                        type="button"
                        className="bw-code-link-btn"
                        onClick={() => onOpenWorkspaceFile(p)}
                      >
                        <code>{p}</code>
                      </button>
                    ) : (
                      <code>{p}</code>
                    )}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>

        {/* 第 2 层：现状与问题 */}
        <section className="bw-info-block" data-brief-layer="status">
          <h4>现状与问题 · {brief.status.headline}</h4>
          <ul className="bw-compact-list">
            {brief.status.lines.map((line, idx) => (
              <li key={idx}>{line}</li>
            ))}
          </ul>

          {brief.orphanTodos.length > 0 && onClarifyOrphan && (
            <div className="bw-orphan-list" data-orphan-decisions>
              {brief.orphanTodos.map((todo) => {
                const busy = submittingClusterId === todo.clusterId;
                const isRefining = refiningCluster === todo.clusterId;
                const guess = humanText(todo.hypothesis?.inferredPurpose, 54) || humanText(todo.title, 40) || '发现一处未挂靠已知需求的实现分支';
                return (
                  <div key={todo.clusterId} className="bw-orphan-card">
                    <div className="bw-orphan-title">待确认实现：{guess}</div>
                    {runtimeMode === 'static' ? (
                      <p className="bw-muted-note">离线只读快照中暂不可直接回写，请运行 bw serve 在线拍板。</p>
                    ) : (
                      <>
                        <div className="bw-orphan-actions">
                          <button
                            type="button"
                            className="bw-mini-btn is-primary"
                            disabled={busy}
                            onClick={() => onClarifyOrphan(todo, 'adopt', guess)}
                          >
                            采纳为正式规则
                          </button>
                          <button
                            type="button"
                            className="bw-mini-btn"
                            disabled={busy}
                            onClick={() => {
                              setRefiningCluster(isRefining ? null : todo.clusterId);
                              setRefineText(guess);
                            }}
                          >
                            修正说明
                          </button>
                          <button
                            type="button"
                            className="bw-mini-btn is-warn"
                            disabled={busy}
                            onClick={() => onClarifyOrphan(todo, 'cleanup-planned')}
                          >
                            标记清理
                          </button>
                        </div>
                        {isRefining && (
                          <div className="bw-orphan-refine">
                            <input
                              type="text"
                              className="bw-input"
                              value={refineText}
                              onChange={(e) => setRefineText(e.target.value)}
                              placeholder="填写该逻辑的真实业务用途"
                            />
                            <button
                              type="button"
                              className="bw-mini-btn is-primary"
                              disabled={busy || !refineText.trim()}
                              onClick={async () => {
                                await onClarifyOrphan(todo, 'refine', refineText.trim());
                                setRefiningCluster(null);
                              }}
                            >
                              确认回写
                            </button>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {activeMachine && (
            <div className="bw-brief-matrix-wrap">
              <CollapsibleMatrix machine={activeMachine} />
            </div>
          )}
        </section>

        {/* 第 3 层：硬化程度 */}
        <section className="bw-info-block" data-brief-layer="hardening">
          <h4>硬化程度</h4>
          <div className="bw-hardening-row">
            <span className={`bw-hardening-pill level-${brief.hardening.level}`}>
              {brief.hardening.label}
            </span>
            <span className="bw-body-text">{brief.hardening.scope}</span>
          </div>
          {brief.hardening.guardNote && (
            <p className="bw-muted-note" data-hardening-guards>
              {brief.hardening.guardNote}
            </p>
          )}
        </section>

        {/* 第 4 层：关联动态 */}
        <section className="bw-info-block" data-brief-layer="activity">
          <h4>关联动态</h4>
          {brief.activity.items.length > 0 ? (
            <ul className="bw-activity-list">
              {brief.activity.items.map((item) => (
                <li key={item.name} className="bw-activity-item">
                  {onOpenWorkpack ? (
                    <button
                      type="button"
                      className="bw-activity-link"
                      onClick={() => onOpenWorkpack(item.name)}
                    >
                      <strong>{item.title}</strong>
                      <span className="bw-stage-tag">{item.stageLabel}</span>
                    </button>
                  ) : (
                    <span>
                      <strong>{item.title}</strong> · {item.stageLabel}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="bw-muted-note" data-empty-activity>{brief.activity.emptyText}</p>
          )}

          {brief.drafts.length > 0 && !activeDraft && (
            <div className="bw-draft-triggers">
              {brief.drafts.map((d) => (
                <button
                  key={`${d.kind}-${d.actionLabel}`}
                  type="button"
                  className={`bw-draft-btn kind-${d.kind}`}
                  data-start-workpack={d.kind}
                  onClick={() => handleOpenDraft(d)}
                >
                  {d.actionLabel}
                </button>
              ))}
            </div>
          )}

          {activeDraft && (
            <form className="bw-draft-form" onSubmit={handleConfirmDraft} data-workpack-form>
              <div className="bw-draft-form-head">
                <span className={`bw-kind-badge kind-${activeDraft.kind}`}>
                  {KIND_LABEL[activeDraft.kind]}
                </span>
                <span className="bw-muted-note">{activeDraft.origin.summary}</span>
              </div>
              <label className="bw-field-label">
                工作包标题
                <input
                  type="text"
                  className="bw-input"
                  value={draftTitle}
                  onChange={(e) => setDraftTitle(e.target.value)}
                  required
                />
              </label>

              {runtimeMode === 'static' && offlineCmdPreview ? (
                <div className="bw-readonly-box" data-readonly-notice>
                  <p className="bw-muted-note">当前为只读离线快照，请复制以下命令在工作区创建工作包：</p>
                  <code className="bw-cmd-code" data-offline-command>{offlineCmdPreview}</code>
                  <div className="bw-draft-form-actions">
                    <button
                      type="button"
                      className="bw-btn is-primary"
                      onClick={() => {
                        copyTextSafe(offlineCmdPreview);
                        setCopiedCmd(true);
                      }}
                    >
                      {copiedCmd ? '✓ 已复制命令' : '复制创建命令'}
                    </button>
                    <button
                      type="button"
                      className="bw-btn"
                      onClick={() => {
                        setActiveDraft(null);
                        setFeedback(null);
                      }}
                    >
                      关闭
                    </button>
                  </div>
                </div>
              ) : (
                <div className="bw-draft-form-actions">
                  <button
                    type="submit"
                    className="bw-btn is-primary"
                    disabled={creating || !draftTitle.trim()}
                    data-confirm-create-workpack
                  >
                    {creating ? '立项中…' : '确认立项'}
                  </button>
                  <button
                    type="button"
                    className="bw-btn"
                    onClick={() => setActiveDraft(null)}
                  >
                    取消
                  </button>
                </div>
              )}
            </form>
          )}

          {feedback && !activeDraft && (
            <div className="bw-feedback-note" role="status">
              <span>{feedback.text}</span>
              {feedback.command && (
                <div className="bw-readonly-box" data-readonly-notice>
                  <code className="bw-cmd-code" data-offline-command>{feedback.command}</code>
                </div>
              )}
            </div>
          )}
        </section>
      </div>
    </aside>
  );
}
