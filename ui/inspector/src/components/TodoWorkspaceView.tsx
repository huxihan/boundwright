import React, { useState } from 'react';
import {
  compileActionChecklist,
  type ModuleGuardrails,
  type SolutionOption,
} from '../model/actionPlan';
import type { IrModule } from '../types';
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
  engineerMode: boolean;
  onToggleSolutionIncluded: (solutionId: string) => void;
  onToggleTaskDone: (solutionId: string) => void;
  onSelectModuleScope: (scope: string) => void;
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

export function TodoWorkspaceView({
  projectTitle,
  activeModule,
  readyModules,
  guardrails,
  allSolutions,
  moduleSolutions,
  selectedSolutionIds,
  completedTaskIds,
  engineerMode,
  onToggleSolutionIncluded,
  onToggleTaskDone,
  onSelectModuleScope,
}: TodoWorkspaceViewProps) {
  const [viewMode, setViewMode] = useState<'checklist' | 'markdown'>('checklist');
  const [copyFeedback, setCopyFeedback] = useState<string>('');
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

  return (
    <div className="aek-view-stack" id="todos-view">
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
