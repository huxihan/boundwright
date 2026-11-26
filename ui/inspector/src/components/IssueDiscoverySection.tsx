import React, { useState } from 'react';
import type { DiscoverableIssue } from '../model/actionPlan';
import type { SpotlightIssue } from '../types';

interface IssueDiscoverySectionProps {
  issues: DiscoverableIssue[];
  engineerMode: boolean;
  activeSpotlightId: string | null;
  selectedSolutionIds: Set<string>;
  onFocusSpotlight: (issue: DiscoverableIssue, spot: SpotlightIssue) => void;
  onToggleSolutionFromIssue: (solutionId: string) => void;
}

export function IssueDiscoverySection({
  issues,
  engineerMode,
  activeSpotlightId,
  selectedSolutionIds,
  onFocusSpotlight,
  onToggleSolutionFromIssue,
}: IssueDiscoverySectionProps) {
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => new Set());

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const driftCount = issues.filter((i) => i.category === 'drift').length;
  const smellCount = issues.filter((i) => i.category === 'smell').length;
  const gapCount = issues.filter((i) => i.category === 'gap').length;

  return (
    <section className="aek-flow-issues-block" id="section-issues" aria-labelledby="heading-issues">
      <div className="aek-subblock-head">
        <div>
          <h3 id="heading-issues">识别出的偏差与待确认项</h3>
          <p className="aek-muted-note">
            点击任意条目展开详细依据与影响说明，或直接在上方流转图中高亮定位。
          </p>
        </div>

        <div className="aek-issue-counters">
          {driftCount > 0 && <span className="aek-count-pill is-drift">实现偏差 {driftCount}</span>}
          {smellCount > 0 && <span className="aek-count-pill is-smell">结构痛点 {smellCount}</span>}
          {gapCount > 0 && <span className="aek-count-pill is-gap">待查与边界留白 {gapCount}</span>}
        </div>
      </div>

      {issues.length === 0 ? (
        <div className="aek-clean-banner">
          ✓ 当前范围内未检出实现偏差、结构痛点或未决留白，已建模流转均与预期一致。
        </div>
      ) : (
        <div className="aek-issue-list" id="issue-list">
          {issues.map((issue) => {
            const isOpen = expandedIds.has(issue.id);
            const isSpotActive = Boolean(issue.spotlight && activeSpotlightId === issue.spotlight.id);
            const primarySolId = issue.linkedSolutionIds[0];
            const isSolSelected = primarySolId ? selectedSolutionIds.has(primarySolId) : false;

            return (
              <div
                key={issue.id}
                className={`aek-issue-item cat-${issue.category} ${isOpen ? 'is-open' : ''} ${
                  isSpotActive ? 'is-spotlit' : ''
                }`}
                data-issue-id={issue.id}
              >
                <button
                  type="button"
                  className="aek-issue-trigger"
                  aria-expanded={isOpen}
                  onClick={() => toggleExpand(issue.id)}
                >
                  <div className="aek-issue-trigger-left">
                    <span className="aek-issue-chevron">{isOpen ? '▾' : '▸'}</span>
                    <span className={`aek-issue-badge badge-${issue.category}`}>
                      {issue.badge}
                    </span>
                    <span className="aek-issue-scope-tag">
                      {issue.machineName || issue.moduleName}
                    </span>
                    <strong className="aek-issue-title">{issue.title}</strong>
                  </div>

                  <div className="aek-issue-trigger-right">
                    <span className="aek-expand-label">{isOpen ? '收起' : '查看详情'}</span>
                  </div>
                </button>

                {isOpen && (
                  <div className="aek-issue-detail">
                    <div className="aek-issue-detail-grid">
                      <div className="aek-detail-col">
                        <h4>现状说明</h4>
                        <p className="aek-body-text">{issue.summary}</p>
                        <h4>影响评估</h4>
                        <p className="aek-muted-note">{issue.impact}</p>
                      </div>

                      <div className="aek-detail-col">
                        {issue.flowSteps && issue.flowSteps.length > 0 && (
                          <>
                            <h4>触发流转链路</h4>
                            <div className="aek-step-chain">
                              {issue.flowSteps.map((st, idx) => (
                                <span key={idx} className="aek-chain-chip">
                                  {st}
                                </span>
                              ))}
                            </div>
                          </>
                        )}

                        {issue.assertions.length > 0 && (
                          <>
                            <h4>业务规则依据</h4>
                            <ul className="aek-compact-list">
                              {issue.assertions.map((a, idx) => (
                                <li key={idx}>{a}</li>
                              ))}
                            </ul>
                          </>
                        )}

                        {engineerMode && (issue.codePaths.length > 0 || issue.evidenceRefs.length > 0) && (
                          <div className="aek-eng-inline-box">
                            {issue.codePaths.length > 0 && (
                              <div>
                                代码文件：<code>{issue.codePaths.join(', ')}</code>
                              </div>
                            )}
                            {issue.evidenceRefs.length > 0 && (
                              <div>
                                调查证据：<code>{issue.evidenceRefs.join(', ')}</code>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="aek-issue-actions">
                      {issue.spotlight && (
                        <button
                          type="button"
                          className={`aek-action-pill-btn ${isSpotActive ? 'is-active' : ''}`}
                          onClick={() => onFocusSpotlight(issue, issue.spotlight!)}
                        >
                          {isSpotActive ? '取消图中高亮' : '在图中高亮路径'}
                        </button>
                      )}

                      {primarySolId && (
                        <button
                          type="button"
                          className={`aek-action-pill-btn is-secondary ${isSolSelected ? 'is-checked' : ''}`}
                          onClick={() => onToggleSolutionFromIssue(primarySolId)}
                        >
                          {isSolSelected ? '✓ 已纳入推进待办' : '+ 加入推进待办'}
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
