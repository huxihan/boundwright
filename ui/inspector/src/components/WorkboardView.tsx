import React, { useEffect, useMemo, useState } from 'react';
import type {
  BlueprintDiff,
  GitSyncState,
  LiveRunEvent,
  StatechartIR,
  Workpack,
  WorkpackAdapterInfo,
  WorkpackKind,
  WorkpackOrigin,
} from '../types';
import type { RuntimeCapabilities } from '../runtime/types';
import { cleanModuleName } from '../i18n/humanize';
import { humanText, stripCodeRefs, stripInternalIds, stripSelfProof } from '../presentation/copy';
import { summarizeBlueprintDiff, type DiffSummary } from '../presentation/diff';
import {
  confirmableGate,
  continueCommand,
  evidenceText,
  GATE_ACTION_LABEL,
  isActiveWorkpack,
  KIND_LABEL,
  offlineConfirmCommand,
  offlineCreateCommand,
  STAGE_LABEL,
  stageStatusText,
  stageSteps,
  workpackModuleIds,
} from '../presentation/workpack';
import { EllipsisText } from './EllipsisText';

function copyTextSafe(text: string): boolean {
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).catch(() => {});
      return true;
    }
  } catch {
    // 忽略离线环境剪贴板限制
  }
  return false;
}

function cleanParagraph(text: string | undefined): string {
  if (!text) return '';
  return stripSelfProof(stripInternalIds(stripCodeRefs(text)));
}

function DiffSummaryCard({
  title,
  summary,
  id,
}: {
  title: string;
  summary: DiffSummary;
  id?: string;
}) {
  return (
    <section
      className={`bw-diff-report-card ${summary.hasRegression ? 'has-regression' : 'is-clean'}`}
      id={id}
      data-diff-card
    >
      <div className="bw-diff-head">
        <strong>{title}</strong>
        <div className="bw-diff-badges">
          {summary.progressPhrases.map((p) => (
            <span key={p} className="bw-align-badge tone-aligned">
              {p}
            </span>
          ))}
          {summary.regressionPhrases.map((r) => (
            <span key={r} className="bw-align-badge tone-drift">
              {r}
            </span>
          ))}
          {summary.progressPhrases.length === 0 && summary.regressionPhrases.length === 0 && (
            <span className="bw-muted-note">{summary.headline}</span>
          )}
        </div>
      </div>

      {(summary.progressLines.length > 0 || summary.regressionLines.length > 0) && (
        <ul className="bw-diff-line-list">
          {summary.regressionLines.map((line, idx) => (
            <li key={`reg-${idx}`} className="is-regression">
              回退：{line}
            </li>
          ))}
          {summary.progressLines.slice(0, 6).map((line, idx) => (
            <li key={`prog-${idx}`} className="is-progress">
              进展：{line}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export interface WorkboardViewProps {
  ir: StatechartIR;
  workpacks: Workpack[];
  workpackAdapter?: WorkpackAdapterInfo | null;
  selectedWorkpackName: string | null;
  gitSync: GitSyncState | null;
  recentEvents: LiveRunEvent[];
  blueprintDiff: BlueprintDiff | null;
  capabilities: RuntimeCapabilities;
  onSelectWorkpack: (name: string) => void;
  onViewImpactInBlueprint: (wp: Workpack) => void;
  onCreateWorkpack: (input: {
    title: string;
    kind: WorkpackKind;
    origin: WorkpackOrigin;
  }) => Promise<{ workpack?: Workpack; readOnly?: boolean; command?: string; message?: string; error?: string }>;
  onConfirmGate: (
    name: string,
    gate: 'scope' | 'spec',
  ) => Promise<{ workpack?: Workpack; readOnly?: boolean; command?: string; message?: string; error?: string }>;
  onLaunchWorkpack: (name: string) => Promise<{
    launched: boolean;
    shortCommand: string;
    message?: string;
    readOnly?: boolean;
  }>;
  onSyncBranch: () => Promise<void>;
  onExportOfflineHtml?: () => Promise<string>;
}

export function WorkboardView({
  ir,
  workpacks,
  workpackAdapter,
  selectedWorkpackName,
  gitSync,
  recentEvents,
  blueprintDiff,
  capabilities,
  onSelectWorkpack,
  onViewImpactInBlueprint,
  onCreateWorkpack,
  onConfirmGate,
  onLaunchWorkpack,
  onSyncBranch,
  onExportOfflineHtml,
}: WorkboardViewProps) {
  const [creatingOpen, setCreatingOpen] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newKind, setNewKind] = useState<WorkpackKind>('feature');
  const [newModules, setNewModules] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; command?: string } | null>(null);

  const isReadOnly = capabilities.mode === 'static';
  const activeList = useMemo(() => workpacks.filter(isActiveWorkpack), [workpacks]);
  const archivedList = useMemo(() => workpacks.filter((w) => !isActiveWorkpack(w)), [workpacks]);

  const selected = useMemo(() => {
    if (selectedWorkpackName) {
      const hit = workpacks.find((w) => w.name === selectedWorkpackName);
      if (hit) return hit;
    }
    return activeList[0] || archivedList[0] || null;
  }, [workpacks, selectedWorkpackName, activeList, archivedList]);

  useEffect(() => {
    setNotice(null);
  }, [selected?.name, selected?.stage]);

  const latestDiffSummary = useMemo(
    () => summarizeBlueprintDiff(blueprintDiff, ir),
    [blueprintDiff, ir],
  );

  const selectedResultSummary = useMemo(
    () => (selected?.resultDiff ? summarizeBlueprintDiff(selected.resultDiff, ir) : null),
    [selected?.resultDiff, ir],
  );

  const workpackEvents = useMemo(() => {
    if (!selected) return [];
    const internalTypes = new Set(['intent.created', 'intent.running', 'intent.completed', 'execution.prepared']);
    return recentEvents
      .filter((ev) => {
        if (internalTypes.has(ev.type)) return false;
        if ((ev.summary || '').includes('.execution.json') || (ev.summary || '').includes('意图单')) return false;
        const extra = (ev as unknown as { extra?: Record<string, unknown> }).extra;
        const details = ev.details;
        const wpTag = (extra && extra.workpack) || (details && details.workpack);
        if (wpTag === selected.name) return true;
        if (selected.executionRef && ev.intentId === selected.executionRef) return true;
        return false;
      })
      .slice(-8)
      .reverse();
  }, [recentEvents, selected]);

  const moduleNameOf = (mid: string) => {
    const m = ir.modules.find((x) => x.id === mid);
    return m ? cleanModuleName(m) : '未命名模块';
  };

  const handleSubmitNew = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim()) return;
    const origin: WorkpackOrigin = {
      moduleIds: newModules,
      refs: [],
      summary: newModules.length
        ? `涉及模块：${newModules.map(moduleNameOf).join('、')}`
        : '从演进看板直接立项',
    };
    if (isReadOnly) {
      const cmd = offlineCreateCommand({ title: newTitle.trim(), kind: newKind, origin });
      copyTextSafe(cmd);
      setNotice({
        text: '当前为只读离线快照，请复制以下命令在工作区创建工作包：',
        command: cmd,
      });
      return;
    }
    setBusy(true);
    try {
      const res = await onCreateWorkpack({ title: newTitle.trim(), kind: newKind, origin });
      if (res.error) {
        setNotice({ text: res.error });
      } else if (res.readOnly && res.command) {
        setNotice({ text: res.message || '当前为只读离线快照：', command: res.command });
      } else {
        setCreatingOpen(false);
        setNewTitle('');
        setNewModules([]);
        if (res.workpack) onSelectWorkpack(res.workpack.name);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async (wp: Workpack, gate: 'scope' | 'spec') => {
    if (isReadOnly) {
      const cmd = offlineConfirmCommand(wp.name, gate);
      copyTextSafe(cmd);
      setNotice({
        text: '当前为只读离线快照，请复制以下命令在工作区确认门禁：',
        command: cmd,
      });
      return;
    }
    setBusy(true);
    try {
      const res = await onConfirmGate(wp.name, gate);
      if (res.error) {
        setNotice({ text: res.error });
      } else if (res.readOnly && res.command) {
        setNotice({ text: res.message || '当前为只读离线快照：', command: res.command });
      } else {
        setNotice({
          text: gate === 'scope' ? '✓ 已确认影响范围，进入规格设计阶段。' : '✓ 已确认规格，进入测试与施工阶段。',
        });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleLaunch = async (wp: Workpack) => {
    const shortCmd = continueCommand(wp.name);
    if (isReadOnly) {
      copyTextSafe(shortCmd);
      setNotice({
        text: '当前为只读离线快照，请复制续推指令粘贴到 Agent 会话：',
        command: shortCmd,
      });
      return;
    }
    setBusy(true);
    try {
      const res = await onLaunchWorkpack(wp.name);
      if (res.launched) {
        setNotice({ text: res.message || '✓ 已拉起新的 Agent 会话继续推进该工作包。' });
      } else {
        copyTextSafe(res.shortCommand || shortCmd);
        setNotice({
          text: res.message || '已复制续推指令，粘贴到任意 Agent 会话即可从当前阶段继续：',
          command: res.shortCommand || shortCmd,
        });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleCopyContinue = (wp: Workpack) => {
    const cmd = continueCommand(wp.name);
    copyTextSafe(cmd);
    setNotice({ text: '✓ 已复制续推指令：', command: cmd });
  };

  const toggleNewModule = (mid: string) => {
    setNewModules((prev) => (prev.includes(mid) ? prev.filter((x) => x !== mid) : [...prev, mid]));
  };

  const gate = selected ? confirmableGate(selected) : null;
  const impactedIds = selected ? workpackModuleIds(selected) : [];

  return (
    <div className="bw-view-stack" id="workboard-view">
      {latestDiffSummary && (
        <DiffSummaryCard
          id="blueprint-diff-banner"
          title="最新蓝图快照对比摘要"
          summary={latestDiffSummary}
        />
      )}

      <div className="bw-workboard-toolbar">
        <div>
          <h2>演进看板</h2>
          <p className="bw-muted-note">
            按「影响评估 → 规格设计 → 测试与施工 → 固化验收」推进真实立项的工作包
            {workpackAdapter ? ` · 当前承载：${workpackAdapter.selected === 'openspec' ? 'OpenSpec' : '内置模式'}` : ''}
          </p>
        </div>
        <div className="bw-workboard-toolbar-actions">
          {!isReadOnly && onExportOfflineHtml && (
            <button
              type="button"
              className="bw-btn"
              onClick={async () => {
                const msg = await onExportOfflineHtml();
                setNotice({ text: msg });
              }}
            >
              导出离线快照
            </button>
          )}
          <button
            type="button"
            className="bw-btn is-primary"
            data-action="new-workpack"
            onClick={() => setCreatingOpen((v) => !v)}
          >
            {creatingOpen ? '收起新建' : '+ 新建工作包'}
          </button>
        </div>
      </div>

      {creatingOpen && (
        <form className="bw-create-workpack-card" onSubmit={handleSubmitNew} data-new-workpack-form>
          <div className="bw-create-grid">
            <label className="bw-field-label">
              工作包标题
              <input
                type="text"
                className="bw-input"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="例如：支持优惠券叠加计价"
                required
              />
            </label>
            <label className="bw-field-label">
              工作包类型
              <select
                className="bw-select"
                value={newKind}
                onChange={(e) => setNewKind(e.target.value as WorkpackKind)}
              >
                <option value="feature">新功能</option>
                <option value="fix">偏差修复</option>
                <option value="harden">模块硬化</option>
              </select>
            </label>
          </div>

          {ir.modules.length > 0 && (
            <div className="bw-module-pick-row">
              <span className="bw-muted-note">关联模块（可选）：</span>
              {ir.modules.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className={`bw-chip-toggle ${newModules.includes(m.id) ? 'is-selected' : ''}`}
                  onClick={() => toggleNewModule(m.id)}
                >
                  {cleanModuleName(m)}
                </button>
              ))}
            </div>
          )}

          {isReadOnly && newTitle.trim() && (
            <div className="bw-readonly-box" data-readonly-notice>
              <p className="bw-muted-note">当前为只读离线快照，可在工作区执行以下命令创建工作包：</p>
              <code className="bw-cmd-code" data-offline-command>
                {offlineCreateCommand({
                  title: newTitle.trim(),
                  kind: newKind,
                  origin: { moduleIds: newModules, refs: [], summary: '' },
                })}
              </code>
            </div>
          )}

          <div className="bw-draft-form-actions">
            <button type="submit" className="bw-btn is-primary" disabled={busy || !newTitle.trim()}>
              {isReadOnly ? '复制创建命令' : busy ? '创建中…' : '确认立项'}
            </button>
            <button type="button" className="bw-btn" onClick={() => setCreatingOpen(false)}>
              取消
            </button>
          </div>
        </form>
      )}

      {workpacks.length === 0 ? (
        <section className="bw-empty-workboard" id="workboard-empty">
          <strong>当前尚无立项的工作包</strong>
          <p className="bw-muted-note">
            我们不会自动凑数生成待办。你可以在「全景蓝图」点击任意模块或偏差连线转为工作包，或点击上方「+ 新建工作包」立项。
          </p>
        </section>
      ) : (
        <div className="bw-workboard-layout">
          {/* 左侧分组列表 */}
          <aside className="bw-workpack-list" id="workpack-list" aria-label="工作包列表">
            <div className="bw-wp-group" data-group="active">
              <div className="bw-wp-group-title">进行中（{activeList.length}）</div>
              {activeList.length === 0 ? (
                <p className="bw-muted-note bw-wp-empty-hint">暂无进行中的工作包</p>
              ) : (
                <ul className="bw-wp-items">
                  {activeList.map((wp) => {
                    const originSub = cleanParagraph(wp.origin?.summary);
                    const statusSub = stageStatusText(wp);
                    const subText = originSub ? `${originSub} · ${statusSub}` : statusSub;
                    return (
                      <li key={wp.name}>
                        <button
                          type="button"
                          data-workpack-item={wp.name}
                          className={`bw-wp-item-btn ${selected?.name === wp.name ? 'is-active' : ''}`}
                          onClick={() => onSelectWorkpack(wp.name)}
                        >
                          <div className="bw-wp-item-top">
                            <span className={`bw-kind-badge kind-${wp.kind}`}>
                              {KIND_LABEL[wp.kind]}
                            </span>
                            <span className="bw-stage-tag">{STAGE_LABEL[wp.stage]}</span>
                          </div>
                          <EllipsisText as="div" lines={2} className="bw-wp-item-title" text={wp.title} />
                          <EllipsisText as="div" className="bw-wp-item-sub" text={subText} />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            <div className="bw-wp-group" data-group="archived">
              <div className="bw-wp-group-title">已归档（{archivedList.length}）</div>
              {archivedList.length === 0 ? (
                <p className="bw-muted-note bw-wp-empty-hint">暂无已归档工作包</p>
              ) : (
                <ul className="bw-wp-items">
                  {archivedList.map((wp) => (
                    <li key={wp.name}>
                      <button
                        type="button"
                        data-workpack-item={wp.name}
                        className={`bw-wp-item-btn is-archived ${selected?.name === wp.name ? 'is-active' : ''}`}
                        onClick={() => onSelectWorkpack(wp.name)}
                      >
                        <div className="bw-wp-item-top">
                          <span className={`bw-kind-badge kind-${wp.kind}`}>
                            {KIND_LABEL[wp.kind]}
                          </span>
                          <span className="bw-stage-tag is-done">{STAGE_LABEL.done}</span>
                        </div>
                        <EllipsisText as="div" lines={2} className="bw-wp-item-title" text={wp.title} />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </aside>

          {/* 右侧工作包详情 */}
          {selected && (
            <section className="bw-workpack-detail" id="workpack-detail" data-workpack={selected.name}>
              <header className="bw-wp-detail-head">
                <div>
                  <div className="bw-wp-detail-badges">
                    <span className={`bw-kind-badge kind-${selected.kind}`}>
                      {KIND_LABEL[selected.kind]}
                    </span>
                    <span className="bw-adapter-pill">
                      {selected.adapter === 'openspec' ? 'OpenSpec' : '内置模式'}
                    </span>
                    <span className="bw-stage-tag">{STAGE_LABEL[selected.stage]}</span>
                  </div>
                  <h3>{selected.title}</h3>
                  {selected.origin?.summary && (
                    <p className="bw-muted-note">{cleanParagraph(selected.origin.summary)}</p>
                  )}
                </div>

                {selected.stage !== 'done' && (
                  <div className="bw-wp-detail-actions">
                    {gate && (
                      <button
                        type="button"
                        className="bw-btn is-primary"
                        data-action="confirm-gate"
                        data-gate={gate}
                        disabled={busy || Boolean(!isReadOnly && gitSync?.freezeActions)}
                        onClick={() => handleConfirm(selected, gate)}
                      >
                        {GATE_ACTION_LABEL[gate]}
                      </button>
                    )}

                    <button
                      type="button"
                      className={`bw-btn ${!gate ? 'is-primary' : ''}`}
                      data-action="launch-workpack"
                      disabled={busy}
                      onClick={() => handleLaunch(selected)}
                    >
                      {capabilities.canLaunchConversation ? '交给 Agent 推进' : '交给 Agent 推进（复制指令）'}
                    </button>

                    {capabilities.canLaunchConversation && (
                      <button
                        type="button"
                        className="bw-btn"
                        data-action="copy-continue"
                        onClick={() => handleCopyContinue(selected)}
                      >
                        复制续推指令
                      </button>
                    )}
                  </div>
                )}
              </header>

              {notice && (
                <div className="bw-feedback-note" role="status" data-workboard-notice>
                  <span>{notice.text}</span>
                  {notice.command && (
                    <code className="bw-cmd-code" data-offline-command>{notice.command}</code>
                  )}
                </div>
              )}

              {/* 四阶段进度条 */}
              <div className="bw-stage-stepper" id="workpack-stages" aria-label="四阶段进度">
                {stageSteps(selected).map((step, idx) => (
                  <div
                    key={step.stage}
                    className={`bw-stage-step is-${step.state}`}
                    data-stage={step.stage}
                    data-stage-state={step.state}
                  >
                    <span className="bw-stage-num">{step.state === 'done' ? '✓' : idx + 1}</span>
                    <span className="bw-stage-label">{step.label}</span>
                  </div>
                ))}
              </div>

              {/* 阻断原因 / 施工边界告警 */}
              {((selected.blockers && selected.blockers.length > 0) ||
                selected.boundary?.baselineChanged ||
                (selected.boundary?.interceptCount || 0) > 0) && (
                <div className="bw-wp-alerts" data-section="blockers">
                  {selected.boundary?.baselineChanged && (
                    <div className="bw-callout-box is-drift">
                      <span>基准已变化：工作区分支提交已偏离施工绑定基准，施工已暂停。</span>
                      {!isReadOnly && (
                        <button type="button" className="bw-mini-btn" onClick={onSyncBranch}>
                          同步分支基准
                        </button>
                      )}
                    </div>
                  )}
                  {(selected.boundary?.interceptCount || 0) > 0 && (
                    <div className="bw-callout-box is-drift">
                      写前门禁已拦截 {selected.boundary!.interceptCount} 次越界修改尝试。
                    </div>
                  )}
                  {(selected.blockers || []).map((b, idx) => (
                    <div key={idx} className="bw-blocker-chip">
                      当前待办：{b}
                    </div>
                  ))}
                </div>
              )}

              {/* 验收进展与回退摘要 */}
              {selectedResultSummary && (
                <DiffSummaryCard
                  title={
                    selectedResultSummary.hasRegression
                      ? '固化验收未通过 · 快照存在回退'
                      : '固化验收结果 · 蓝图演进摘要'
                  }
                  summary={selectedResultSummary}
                />
              )}

              <div className="bw-wp-sections-grid">
                {/* 影响模块 */}
                <section className="bw-wp-card" data-section="impact">
                  <div className="bw-wp-card-head">
                    <h4>影响模块</h4>
                    {impactedIds.length > 0 && (
                      <button
                        type="button"
                        className="bw-primary-link-btn"
                        data-action="view-in-blueprint"
                        onClick={() => onViewImpactInBlueprint(selected)}
                      >
                        在蓝图中查看 →
                      </button>
                    )}
                  </div>
                  {impactedIds.length > 0 ? (
                    <div className="bw-impact-chips">
                      {impactedIds.map((mid) => (
                        <span key={mid} className="bw-mod-tag">
                          {moduleNameOf(mid)}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <p className="bw-muted-note">尚未标记波及模块，完成影响评估后自动更新。</p>
                  )}
                </section>

                {/* 任务与红绿测试进度 */}
                <section className="bw-wp-card" data-section="tasks-evidence">
                  <div className="bw-wp-card-head">
                    <h4>任务与测试证据</h4>
                    <span className="bw-muted-note">
                      任务 {selected.progress.tasksDone}/{selected.progress.tasksTotal}
                    </span>
                  </div>
                  <div className="bw-evidence-row">
                    <span className="bw-evidence-pill" data-evidence-red-green>
                      测试回执：{evidenceText(selected)}
                    </span>
                    <span className={`bw-evidence-pill reg-${selected.evidence.regression}`}>
                      最小回归：
                      {selected.evidence.regression === 'passed'
                        ? '已通过'
                        : selected.evidence.regression === 'failed'
                          ? '未通过'
                          : '待运行'}
                    </span>
                  </div>

                  {selected.tasks && selected.tasks.length > 0 ? (
                    <ul className="bw-wp-task-list">
                      {selected.tasks.map((t, idx) => (
                        <li key={idx} className={t.done ? 'is-done' : ''}>
                          <span className="bw-task-mark">{t.done ? '✓' : '○'}</span>
                          <span>{cleanParagraph(t.text) || t.text}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="bw-muted-note">规格确认后拆解测试先行任务清单。</p>
                  )}
                </section>
              </div>

              {/* 规格摘要与展开全文 */}
              <section className="bw-wp-card" data-section="spec">
                <div className="bw-wp-card-head">
                  <h4>规格与范围摘要</h4>
                  <div className="bw-gate-stamps">
                    {selected.gates.scope && (
                      <span className="bw-stamp-pill">
                        范围已由 {selected.gates.scope.by} 确认
                      </span>
                    )}
                    {selected.gates.spec && selected.gateStatus?.spec !== 'stale' && (
                      <span className="bw-stamp-pill">
                        规格已由 {selected.gates.spec.by} 确认
                      </span>
                    )}
                    {selected.gateStatus?.spec === 'stale' && (
                      <span className="bw-stamp-pill is-stale">规格已修改，待重新确认</span>
                    )}
                  </div>
                </div>
                <p className="bw-body-text">
                  {cleanParagraph(selected.specSummary || selected.assessSummary) ||
                    '尚无规格摘要，点击「交给 Agent 推进」起草评估或规格文档。'}
                </p>
                {selected.specText && (
                  <details className="bw-subtle-details" data-spec-full>
                    <summary>展开规格全文</summary>
                    <pre className="bw-spec-pre">{selected.specText}</pre>
                  </details>
                )}
              </section>

              {/* 实时施工动态 */}
              <section className="bw-wp-card" data-section="events">
                <h4>实时动态</h4>
                {workpackEvents.length > 0 ? (
                  <ul className="bw-compact-list">
                    {workpackEvents.map((ev) => (
                      <li key={ev.eventId}>
                        {humanText(ev.summary || ev.step || '状态更新', 72)}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="bw-muted-note">暂无新的施工动态</p>
                )}
              </section>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
