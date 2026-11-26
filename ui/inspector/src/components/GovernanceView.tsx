import React, { useState } from 'react';
import type { GovernanceTier, ModuleGuardrails } from '../model/actionPlan';
import type { GovModule, IrModule } from '../types';
import { cleanModuleName, GOVERNANCE_HUMAN_MAP } from '../i18n/humanize';

interface GovernanceViewProps {
  activeModule: IrModule | null;
  allModules: IrModule[];
  govModules: GovModule[];
  guardrails: ModuleGuardrails | null;
  activeTier: GovernanceTier;
  tierOverrides: Record<string, GovernanceTier>;
  activeTodoCount: number;
  engineerMode: boolean;
  onChangeModuleTier: (moduleId: string, tier: GovernanceTier) => void;
  onResetModuleTier: (moduleId: string) => void;
  onSelectModule: (moduleId: string) => void;
  onOpenTodos: () => void;
}

function shortPath(p: string): string {
  const parts = p.split('/');
  return parts.length <= 3 ? p : `…/${parts.slice(-2).join('/')}`;
}

export function GovernanceView({
  activeModule,
  allModules,
  govModules,
  guardrails,
  activeTier,
  tierOverrides,
  activeTodoCount,
  engineerMode,
  onChangeModuleTier,
  onResetModuleTier,
  onSelectModule,
  onOpenTodos,
}: GovernanceViewProps) {
  const [showAllAllowedPaths, setShowAllAllowedPaths] = useState<boolean>(false);

  const isOverridden = Boolean(
    activeModule &&
      guardrails &&
      tierOverrides[activeModule.id] &&
      tierOverrides[activeModule.id] !== guardrails.recordedLevel,
  );

  return (
    <div className="aek-view-stack" id="governance-view">
      <div className="aek-view-banner">
        <div>
          <h2>
            {activeModule
              ? `${cleanModuleName(activeModule)} · 代码库改造策略与新代码准则`
              : '全仓模块改造策略总览'}
          </h2>
          <p className="aek-section-desc">
            {activeModule
              ? '根据存量耦合程度选择合适的改造力度，明确日常需求迭代允许改哪里、新代码必须守住哪些红线。'
              : '查看各业务模块当前的改造基调与边界状态；点击任意模块可查看该模块的文件白名单与新代码准入细则。'}
          </p>
        </div>

        <button type="button" className="aek-primary-link-btn" onClick={onOpenTodos}>
          查看推进待办 ({activeTodoCount}) →
        </button>
      </div>

      <div className="aek-plan-subcard">
        <div className="aek-subcard-header">
          <div>
            <h3>{activeModule ? '改造力度选择' : '各模块改造基调'}</h3>
            <p className="aek-muted-note">
              {activeModule
                ? '不主张盲目推倒重写老代码；切换改造力度会自动同步更新新代码准则与推进待办。'
                : '暂缓改造的模块将自动作为保护边界，防止其他模块开发时误伤。'}
            </p>
          </div>
          {isOverridden && activeModule && guardrails && (
            <button
              type="button"
              className="aek-reset-tier-btn"
              onClick={() => onResetModuleTier(activeModule.id)}
            >
              ↺ 恢复原定方案（{GOVERNANCE_HUMAN_MAP[guardrails.recordedLevel].title}）
            </button>
          )}
        </div>

        {activeModule && guardrails ? (
          <div className="aek-tier-grid" role="radiogroup" aria-label="代码库改造力度">
            {(['L0', 'L1', 'L2', 'L3'] as const).map((lvl) => {
              const spec = GOVERNANCE_HUMAN_MAP[lvl];
              const isSelected = activeTier === lvl;
              const isRecorded = guardrails.recordedLevel === lvl;
              const isConfirmed =
                isRecorded &&
                (guardrails.recordedStatus === 'approved' || guardrails.recordedStatus === 'deferred');

              return (
                <button
                  key={lvl}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  data-tier={lvl}
                  className={`aek-tier-card ${isSelected ? 'is-selected' : ''}`}
                  onClick={() => onChangeModuleTier(activeModule.id, lvl)}
                >
                  <div className="aek-tier-card-top">
                    <span className="aek-tier-tagline">
                      {spec.tagline}
                      {engineerMode ? ` (${lvl})` : ''}
                    </span>
                    {isRecorded && (
                      <span className={`aek-tier-origin ${isConfirmed ? 'is-approved' : 'is-rec'}`}>
                        {isConfirmed ? '已确认' : '推荐'}
                      </span>
                    )}
                  </div>
                  <strong className="aek-tier-title">{spec.title}</strong>
                  <p className="aek-tier-summary">{spec.summary}</p>
                </button>
              );
            })}
          </div>
        ) : (
          <div className="aek-panorama-gov-grid">
            {allModules.map((m) => {
              const gm = govModules.find((g) => g.moduleId === m.id);
              const recorded = gm?.decision.level || gm?.recommendedLevel || 'L0';
              const eff = tierOverrides[m.id] || recorded;
              const spec = GOVERNANCE_HUMAN_MAP[eff];
              const isConfirmed = gm?.decision.status === 'approved' || gm?.decision.status === 'deferred';
              return (
                <div key={m.id} className="aek-pano-gov-item">
                  <div className="aek-pano-gov-top">
                    <strong>{cleanModuleName(m)}</strong>
                    <span className={`aek-tier-origin ${isConfirmed ? 'is-approved' : 'is-rec'}`}>
                      {isConfirmed ? '已确认' : '建议'}
                    </span>
                  </div>
                  <div className="aek-pano-gov-plan">{spec.title}</div>
                  <p className="aek-muted-note">{spec.summary}</p>
                  <button
                    type="button"
                    className="aek-text-btn"
                    onClick={() => onSelectModule(m.id)}
                  >
                    查看该模块代码约束细则 →
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {guardrails && (
        <div className="aek-guardrail-grid" id="guardrail-cards">
          <div className="aek-guardrail-card zone-allow">
            <div className="aek-guardrail-head">
              <span className="aek-zone-dot dot-allow" />
              <h4>可修改范围（模块专属白名单）</h4>
            </div>
            <p className="aek-guardrail-lead">
              本模块日常迭代与修复限定在以下目录/文件内落地，状态变更统一经核心校验入口执行：
            </p>
            {guardrails.allowedPaths.length > 0 ? (
              <>
                <div className="aek-path-chips">
                  {(showAllAllowedPaths ? guardrails.allowedPaths : guardrails.allowedPaths.slice(0, 5)).map(
                    (p) => (
                      <code key={p} className="aek-path-chip" title={p}>
                        {engineerMode ? p : shortPath(p)}
                      </code>
                    ),
                  )}
                </div>
                {guardrails.allowedPaths.length > 5 && (
                  <button
                    type="button"
                    className="aek-text-btn"
                    onClick={() => setShowAllAllowedPaths((v) => !v)}
                  >
                    {showAllAllowedPaths
                      ? '收起列表'
                      : `展开全部 ${guardrails.allowedPaths.length} 个白名单文件`}
                  </button>
                )}
              </>
            ) : (
              <p className="aek-muted-note">当前模块暂处于外围保护状态，未开放内部源码修改白名单。</p>
            )}
          </div>

          <div className="aek-guardrail-card zone-control">
            <div className="aek-guardrail-head">
              <span className="aek-zone-dot dot-control" />
              <h4>新代码准入红线（人工与 AI 共同遵守）</h4>
            </div>
            <ul className="aek-guardrail-list">
              <li>
                <strong>新功能写法：</strong>
                {guardrails.sproutRule}
              </li>
              <li>
                <strong>存量防劣化：</strong>
                {guardrails.ratchetSummary}
              </li>
              {guardrails.invariantRules.map((rule, idx) => (
                <li key={idx}>
                  <strong>核心守卫：</strong>
                  {rule}
                </li>
              ))}
            </ul>
          </div>

          <div className="aek-guardrail-card zone-forbid">
            <div className="aek-guardrail-head">
              <span className="aek-zone-dot dot-forbid" />
              <h4>邻接保护边界（严禁越界顺手改动）</h4>
            </div>
            {guardrails.protectedZones.length > 0 ? (
              <ul className="aek-zone-list">
                {guardrails.protectedZones.map((z, idx) => (
                  <li key={idx}>
                    <div className="aek-zone-row">
                      <strong>{z.label}</strong>
                      <span className="aek-zone-badge">{z.modeBadge}</span>
                    </div>
                    <div className="aek-muted-note">{z.description}</div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="aek-muted-note">当前模块无额外跨模块耦合保护区。</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
