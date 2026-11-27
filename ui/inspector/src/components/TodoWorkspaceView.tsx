import React, { useState } from 'react';
import {
  compileActionChecklist,
  type GovernanceTier,
  type ModuleGuardrails,
  type SolutionOption,
} from '../model/actionPlan';
import type {
  ActionIntent,
  BlueprintDiff,
  GitSyncState,
  IrModule,
  LiveRunEvent,
} from '../types';
import type { RuntimeCapabilities } from '../runtime/types';
import { cleanModuleName } from '../i18n/humanize';

interface TodoWorkspaceViewProps {
  projectTitle: string;
  activeModule: IrModule | null;
  readyModules: IrModule[];
  guardrails: ModuleGuardrails | null;
  allSolutions: SolutionOption[];
  moduleSolutions: SolutionOption[];
  selectedSolutionIds: Set<string>;
  completedTaskIds: Set<string>;
  tierOverrides: Record<string, GovernanceTier>;
  gitSync: GitSyncState | null;
  intents: ActionIntent[];
  recentEvents: LiveRunEvent[];
  blueprintDiff: BlueprintDiff | null;
  capabilities: RuntimeCapabilities;
  engineerMode: boolean;
  onToggleSolutionIncluded: (solutionId: string) => void;
  onToggleTaskDone: (solutionId: string) => void;
  onSelectModuleScope: (scope: string) => void;
  onDispatchSolutionsIntent: (opts: { launchSession: boolean }) => Promise<{
    intent: ActionIntent;
    message?: string;
  }>;
  onLaunchIntentSession: (intentId: string) => Promise<string>;
  onExportOfflineHtml: () => Promise<string>;
}

function copyTextSafe(text: string): boolean {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    navigator.clipboard.writeText(text).catch(() => {});
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', 'true');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return ok || Boolean(navigator.clipboard);
  } catch {
    return false;
  }
}

const INTENT_STATUS_LABEL: Record<ActionIntent['status'], string> = {
  pending: '待执行',
  running: '代理施工中',
  completed: '已验证合龙',
  blocked: '基准失配阻断',
};

export function TodoWorkspaceView({
  projectTitle,
  activeModule,
  readyModules,
  guardrails,
  allSolutions,
  moduleSolutions,
  selectedSolutionIds,
  completedTaskIds,
  gitSync,
  intents,
  recentEvents,
  blueprintDiff,
  capabilities,
  engineerMode,
  onToggleSolutionIncluded,
  onToggleTaskDone,
  onSelectModuleScope,
  onDispatchSolutionsIntent,
  onLaunchIntentSession,
  onExportOfflineHtml,
}: TodoWorkspaceViewProps) {
  const [viewMode, setViewMode] = useState<'checklist' | 'markdown'>('checklist');
  const [copyFeedback, setCopyFeedback] = useState<string>('');
  const [dispatchNotice, setDispatchNotice] = useState<string>('');
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [deferredOpen, setDeferredOpen] = useState<boolean>(false);

  const candidateList = activeModule ? moduleSolutions : allSolutions;
  const activeList = candidateList.filter((s) => selectedSolutionIds.has(s.id));
  const deferredList = candidateList.filter((s) => !selectedSolutionIds.has(s.id));

  const scopeLabel = activeModule ? cleanModuleName(activeModule) : '全部就绪模块';
  const compiled = compileActionChecklist(
    projectTitle,
    scopeLabel,
    activeModule ? guardrails : null,
    activeList,
    completedTaskIds,
  );

  const freezeDispatch = Boolean(gitSync?.freezeActions);
  const latestIntent = intents.length > 0 ? intents[intents.length - 1] : null;

  const handleCopy = () => {
    copyTextSafe(compiled.markdown);
    setCopyFeedback('✓ 已复制 Markdown');
    window.setTimeout(() => setCopyFeedback(''), 2000);
  };

  const handleDownload = () => {
    const blob = new Blob([compiled.markdown], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `todo-${activeModule ? activeModule.id : 'project'}.md`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const handleSubmitIntent = async (launchSession: boolean) => {
    setSubmitting(true);
    try {
      const res = await onDispatchSolutionsIntent({ launchSession });
      const shortCmd = `/bw apply ${res.intent.intentId}`;
      copyTextSafe(shortCmd);
      setDispatchNotice(
        res.message ||
          `✓ 已生成结构化意图单 ${res.intent.intentId}（已同步复制短指令 ${shortCmd}）`,
      );
    } catch (err) {
      setDispatchNotice(`下发失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleCopyShortApply = (intentId: string) => {
    const cmd = `/bw apply ${intentId}`;
    copyTextSafe(cmd);
    setDispatchNotice(`✓ 已复制短指令：${cmd}，可直接粘贴至任意编码代理会话执行`);
  };

  const handleLaunchExisting = async (intentId: string) => {
    setSubmitting(true);
    try {
      const msg = await onLaunchIntentSession(intentId);
      setDispatchNotice(msg);
    } catch (err) {
      setDispatchNotice(`拉起会话失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleExportHtml = async () => {
    try {
      const msg = await onExportOfflineHtml();
      setDispatchNotice(msg);
    } catch (err) {
      setDispatchNotice(`导出失败：${err instanceof Error ? err.message : String(err)}`);
    }
  };

  return (
    <div className="aek-view-stack" id="todos-view">
      {/* 实时转绿战报（当收到新快照对比结果时自动展示） */}
      {blueprintDiff && (
        <section className="aek-diff-report-card" id="blueprint-diff-banner">
          <div className="aek-diff-head">
            <strong>
              蓝图实时验收战报 · 模型版本 v{blueprintDiff.beforeModel.revision} → v
              {blueprintDiff.afterModel.revision}
            </strong>
            <div className="aek-diff-badges">
              <span className="aek-align-badge tone-aligned">
                转绿合龙 +{blueprintDiff.improvedCount}
              </span>
              {(blueprintDiff.orphanClarifiedCount || 0) > 0 && (
                <span className="aek-align-badge tone-aligned">
                  澄清无主实现 +{blueprintDiff.orphanClarifiedCount}
                </span>
              )}
              {blueprintDiff.regressedCount > 0 && (
                <span className="aek-align-badge tone-drift">
                  新增回退 {blueprintDiff.regressedCount}
                </span>
              )}
            </div>
          </div>
          {blueprintDiff.transitions.length > 0 && (
            <div className="aek-diff-items">
              {blueprintDiff.transitions.slice(0, 5).map((tr) => (
                <span key={`${tr.stateMachineId}-${tr.transitionId}`} className="aek-diff-chip">
                  <code>
                    {tr.stateMachineId}#{tr.transitionId}
                  </code>{' '}
                  {tr.before} → <strong>{tr.after}</strong>
                </span>
              ))}
            </div>
          )}
        </section>
      )}

      {/* 交互式代理派发与意图单（ActionIntent）控制卡 */}
      <section className="aek-dispatch-card" id="intent-dispatch-panel">
        <div className="aek-dispatch-head">
          <div>
            <h3>一键派发编码代理 · 结构化意图单协同</h3>
            <p className="aek-muted-note">
              告别手工复制百行 Markdown：将下方勾选的改造范围、门禁挡位与黑盒保护禁区编译为绑定当前 Git 基准的{' '}
              <code>ActionIntent</code>，一键拉起新代理会话或复制单行短指令执行。
            </p>
          </div>

          <div className="aek-dispatch-btns">
            <button
              type="button"
              id="submit-intent-btn"
              className="aek-export-btn is-primary"
              disabled={submitting || compiled.totalCount === 0 || freezeDispatch}
              onClick={() => handleSubmitIntent(false)}
              title={
                freezeDispatch
                  ? '当前分支处于分叉或黑盒越界保护状态，请先在顶栏同步分支蓝图'
                  : '在 .boundwright/intents/ 生成意图单并自动复制 /bw apply 短指令'
              }
            >
              {submitting ? '正在生成…' : '生成意图单并复制短指令'}
            </button>

            {capabilities.mode !== 'static' && (
              <button
                type="button"
                id="launch-session-btn"
                className="aek-export-btn is-accent-outline"
                disabled={submitting || compiled.totalCount === 0 || freezeDispatch}
                onClick={() => handleSubmitIntent(true)}
              >
                生成并拉起新代理会话执行
              </button>
            )}

            {capabilities.mode !== 'static' && (
              <button type="button" className="aek-export-btn" onClick={handleExportHtml}>
                导出单文件离线 HTML
              </button>
            )}
          </div>
        </div>

        {freezeDispatch && gitSync && (
          <div className="aek-freeze-alert">
            <strong>分支防串线保护已生效：</strong>
            {gitSync.message}
          </div>
        )}

        {dispatchNotice && (
          <div className="aek-dispatch-feedback" role="status">
            {dispatchNotice}
          </div>
        )}

        {latestIntent && (
          <div className="aek-active-intent-bar" data-intent-id={latestIntent.intentId}>
            <div className="aek-intent-info">
              <span className={`aek-intent-status status-${latestIntent.status}`}>
                {INTENT_STATUS_LABEL[latestIntent.status]}
              </span>
              <strong>{latestIntent.intentId}</strong>
              <span>{latestIntent.title}</span>
              <span className="aek-muted-tag">
                基准：{latestIntent.gitBaseline.branch}
                {latestIntent.gitBaseline.shortCommit
                  ? `@${latestIntent.gitBaseline.shortCommit}`
                  : ''}
              </span>
            </div>

            <div className="aek-intent-actions">
              <button
                type="button"
                className="aek-ghost-btn"
                onClick={() => handleCopyShortApply(latestIntent.intentId)}
              >
                复制 <code>/bw apply {latestIntent.intentId}</code>
              </button>
              {capabilities.mode !== 'static' && (
                <button
                  type="button"
                  className="aek-ghost-btn"
                  disabled={submitting}
                  onClick={() => handleLaunchExisting(latestIntent.intentId)}
                >
                  拉起代理会话 →
                </button>
              )}
            </div>
          </div>
        )}

        {recentEvents.length > 0 && (
          <div className="aek-live-events-box" id="live-progress-stream">
            <div className="aek-live-events-title">
              <span>实时代理施工动态（最新 { Math.min(recentEvents.length, 6) } 条）</span>
            </div>
            <ul className="aek-live-events-list">
              {recentEvents
                .slice(-6)
                .reverse()
                .map((ev) => (
                  <li key={ev.eventId}>
                    <span className="aek-ev-step">{ev.step || ev.type}</span>
                    <span>{ev.summary || ev.type}</span>
                    {ev.paths && ev.paths.length > 0 && (
                      <code>{ev.paths.slice(0, 2).join(', ')}</code>
                    )}
                  </li>
                ))}
            </ul>
          </div>
        )}
      </section>

      <div className="aek-todo-page-card">
        <div className="aek-todo-page-head">
          <div>
            <h2>推进待办清单</h2>
            <p className="aek-muted-note">
              汇总自各模块识别出的偏差修复、结构收口、新代码门禁与待查缺口；可直接打钩跟踪进度，或移出暂不推进的事项。
            </p>
          </div>

          <div className="aek-todo-top-actions">
            <div className="aek-view-switch">
              <button
                type="button"
                className={`aek-mini-tab ${viewMode === 'checklist' ? 'is-active' : ''}`}
                onClick={() => setViewMode('checklist')}
              >
                待办列表
              </button>
              <button
                type="button"
                className={`aek-mini-tab ${viewMode === 'markdown' ? 'is-active' : ''}`}
                onClick={() => setViewMode('markdown')}
              >
                Markdown 预览
              </button>
            </div>

            <button
              type="button"
              className="aek-export-btn is-primary"
              id="copy-tasks-btn"
              onClick={handleCopy}
              disabled={compiled.totalCount === 0}
            >
              {copyFeedback || '复制 Markdown'}
            </button>
            <button
              type="button"
              className="aek-export-btn"
              id="download-tasks-btn"
              onClick={handleDownload}
              disabled={compiled.totalCount === 0}
            >
              下载 .md
            </button>
          </div>
        </div>

        {/* Scope Filter & Progress Bar */}
        <div className="aek-todo-filter-bar">
          <div className="aek-todo-scope-tabs">
            <button
              type="button"
              className={`aek-scope-chip ${!activeModule ? 'is-active' : ''}`}
              onClick={() => onSelectModuleScope('l0')}
            >
              全部模块汇总 ({allSolutions.filter((s) => selectedSolutionIds.has(s.id)).length})
            </button>
            {readyModules.map((m) => {
              const count = allSolutions.filter(
                (s) => s.moduleId === m.id && selectedSolutionIds.has(s.id),
              ).length;
              return (
                <button
                  key={m.id}
                  type="button"
                  className={`aek-scope-chip ${activeModule?.id === m.id ? 'is-active' : ''}`}
                  onClick={() => onSelectModuleScope(`mod:${m.id}`)}
                >
                  {cleanModuleName(m)} ({count})
                </button>
              );
            })}
          </div>

          <div className="aek-todo-progress-inline">
            <span>
              已完成 <strong>{compiled.doneCount}</strong> / {compiled.totalCount}
            </span>
            <div className="aek-progress-mini-track">
              <div
                className="aek-progress-fill"
                style={{
                  width:
                    compiled.totalCount > 0
                      ? `${Math.round((compiled.doneCount / compiled.totalCount) * 100)}%`
                      : '0%',
                }}
              />
            </div>
          </div>
        </div>

        {viewMode === 'checklist' ? (
          <div className="aek-todo-list-body" id="todo-checklist">
            {compiled.groups.length === 0 ? (
              <div className="aek-todo-empty">
                当前范围暂无纳入本期的待办项；可从下方「暂缓项」中重新加入。
              </div>
            ) : (
              compiled.groups.map((grp) => (
                <div key={grp.index} className="aek-todo-group">
                  <div className="aek-todo-group-header">
                    <h4>{grp.title}</h4>
                    <span className="aek-muted-tag">{grp.tasks.length} 项</span>
                  </div>
                  <ul className="aek-todo-items">
                    {grp.tasks.map((t) => (
                      <li key={t.solutionId} className={t.done ? 'is-done' : ''}>
                        <div className="aek-todo-item-main">
                          <label className="aek-todo-row">
                            <input
                              type="checkbox"
                              checked={t.done}
                              onChange={() => onToggleTaskDone(t.solutionId)}
                            />
                            <div className="aek-todo-content">
                              <div className="aek-todo-meta-line">
                                <span className={`aek-sol-badge group-${grp.key}`}>{t.badge}</span>
                                {!activeModule && (
                                  <span className="aek-issue-scope-tag">{t.moduleName}</span>
                                )}
                                <span className="aek-todo-text">{t.text}</span>
                              </div>
                              <div className="aek-todo-rationale">{t.rationale}</div>
                              {engineerMode && t.targetPaths.length > 0 && (
                                <div className="aek-sol-paths">
                                  <code>{t.targetPaths.join(', ')}</code>
                                </div>
                              )}
                            </div>
                          </label>

                          <button
                            type="button"
                            className="aek-defer-btn"
                            onClick={() => onToggleSolutionIncluded(t.solutionId)}
                            title="移出本期推进清单"
                          >
                            移出本期
                          </button>
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              ))
            )}

            {deferredList.length > 0 && (
              <div className="aek-deferred-drawer">
                <button
                  type="button"
                  className="aek-deferred-toggle"
                  onClick={() => setDeferredOpen((v) => !v)}
                >
                  <span>
                    {deferredOpen ? '▾' : '▸'} 暂不纳入本期 ({deferredList.length} 项)
                  </span>
                  <span className="aek-muted-tag">点击展开可随时重新加入</span>
                </button>

                {deferredOpen && (
                  <ul className="aek-deferred-list">
                    {deferredList.map((d) => (
                      <li key={d.id} className="aek-deferred-item">
                        <div>
                          <span className={`aek-sol-badge group-${d.group}`}>{d.badge}</span>{' '}
                          <span>{d.title}</span>
                        </div>
                        <button
                          type="button"
                          className="aek-restore-btn"
                          onClick={() => onToggleSolutionIncluded(d.id)}
                        >
                          + 重新纳入
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        ) : (
          <pre className="aek-markdown-preview" id="todo-markdown-preview">
            {compiled.markdown}
          </pre>
        )}
      </div>
    </div>
  );
}
