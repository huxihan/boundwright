import React from 'react';
import type {
  DiagnosticStatus,
  GovItem,
  GovModule,
  IrBoundary,
  IrModule,
  IrState,
  IrStateMachine,
  IrTransition,
} from '../types';
import {
  cleanModuleName,
  GOVERNANCE_HUMAN_MAP,
  humanizeGovAdvice,
  humanizeGuardText,
  humanizeInlineCodeRefs,
  RELATION_KIND_HUMAN,
  SMELL_HUMAN_TITLES,
  splitDisplayTitle,
  STATUS_THEMES,
} from '../i18n/humanize';

export type SelectionTarget =
  | { kind: 'module'; moduleId: string }
  | { kind: 'state'; machineId: string; stateId: string }
  | { kind: 'transition'; machineId: string; transitionId: string }
  | { kind: 'boundary'; boundaryId: string };

interface ContextSidebarProps {
  selection: SelectionTarget | null;
  modules: IrModule[];
  boundaries: IrBoundary[];
  machines: IrStateMachine[];
  govItems: GovItem[];
  govModules: GovModule[];
  engineerMode: boolean;
  onClose: () => void;
  onEnterModule?: (moduleId: string) => void;
}

function dedupeClaims<T extends { ref: string; statement: string }>(claims: T[]): T[] {
  const seen = new Set<string>();
  return claims.filter((c) => {
    if (seen.has(c.ref)) return false;
    seen.add(c.ref);
    return true;
  });
}

export function ContextSidebar({
  selection,
  modules,
  boundaries,
  machines,
  govItems,
  govModules,
  engineerMode,
  onClose,
  onEnterModule,
}: ContextSidebarProps) {
  if (!selection) return null;

  const findGovModule = (mid: string) => govModules.find((g) => g.moduleId === mid);
  const findGovItems = (mids: string[], sourceRef?: string) => {
    const matched = govItems.filter(
      (it) =>
        (sourceRef && it.source.ref === sourceRef) ||
        mids.some((m) => it.targetScope.moduleIds.includes(m)),
    );
    const seen = new Set<string>();
    return matched.filter((it) => {
      const key = engineerMode ? it.id : it.pattern;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  };

  if (selection.kind === 'module') {
    const mod = modules.find((m) => m.id === selection.moduleId) || modules[0];
    if (!mod) return null;
    const gm = findGovModule(mod.id);
    const items = findGovItems([mod.id]);
    const chosenLevel = gm?.decision.level || gm?.recommendedLevel || 'L0';
    const chosenCard = GOVERNANCE_HUMAN_MAP[chosenLevel];
    const isApproved = gm?.decision.status === 'approved' || gm?.decision.status === 'deferred';

    return (
      <aside className="aek-sidebar-card" id="inspector-drawer" aria-live="polite">
        <div className="aek-drawer-head">
          <div className="aek-drawer-head-row">
            <span className="aek-drawer-kicker">模块概览</span>
            <button type="button" className="aek-drawer-close" onClick={onClose} title="收起详情">
              × 收起
            </button>
          </div>
          <h2 id="drawer-title">模块 · {cleanModuleName(mod)}</h2>
          <p className="aek-drawer-sub" id="drawer-subtitle">
            {mod.ready ? '已完成规则校对与流转检验' : '当前作为邻接保护边界，尚未展开内部源码'}
          </p>
        </div>

        <div id="drawer-body">
          <div className="aek-info-block">
            <h4>业务职责与边界</h4>
            <p className="aek-body-text">{mod.purpose}</p>
            <p className="aek-muted-note">边界：{mod.boundary}</p>
            {onEnterModule && mod.ready && mod.stateMachineIds.length > 0 && (
              <button
                type="button"
                className="aek-primary-link-btn"
                onClick={() => onEnterModule(mod.id)}
              >
                查看该模块业务流转图 →
              </button>
            )}
          </div>

          <div className="aek-info-block">
            <h4>{isApproved ? '已确定的改造方案' : '推荐改造方案'}</h4>
            <div className="aek-gov-highlight-card">
              <div className="aek-gov-card-top">
                <strong>{chosenCard.title}</strong>
                <span className={`aek-gov-status-pill ${isApproved ? 'is-approved' : 'is-draft'}`}>
                  {isApproved ? '负责人已确认' : '建议方案'}
                </span>
              </div>
              <p className="aek-body-text">{chosenCard.summary}</p>
              {gm?.decision.reason && (
                <p className="aek-muted-note">备注：{gm.decision.reason}</p>
              )}
            </div>

            <details className="aek-subtle-details">
              <summary>对比全部 4 种改造力度选项</summary>
              <ul className="aek-compact-list">
                {(['L0', 'L1', 'L2', 'L3'] as const).map((lvl) => (
                  <li key={lvl}>
                    <strong>{GOVERNANCE_HUMAN_MAP[lvl].title}</strong>：{GOVERNANCE_HUMAN_MAP[lvl].summary}
                  </li>
                ))}
              </ul>
            </details>
          </div>

          {mod.smells.length > 0 && (
            <div className="aek-info-block">
              <h4>代码中识别到的维护痛点</h4>
              <ul className="aek-compact-list">
                {mod.smells.map((s) => (
                  <li key={s.id}>
                    <strong>{SMELL_HUMAN_TITLES[s.kind] || '结构耦合问题'}</strong>
                    <div className="aek-muted-note">{s.description}</div>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {items.length > 0 && (
            <div className="aek-info-block">
              <h4>具体落地方式（治理建议）</h4>
              <ul className="aek-compact-list">
                {items.map((it) => {
                  const adv = humanizeGovAdvice(it.pattern, it.patternName, it.pavedRoad, engineerMode);
                  return (
                    <li key={it.id}>
                      <strong>{adv.title}</strong>：{adv.advice}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          {engineerMode && (
            <div className="aek-info-block is-engineer">
              <h4>工程师核对明细</h4>
              <ul className="aek-compact-list">
                <li>
                  模块标识：<code>{mod.id}</code> · 治理代号：
                  <code>{gm?.decision.level || `建议 ${gm?.recommendedLevel}`}</code>
                </li>
                <li>
                  专属代码路径：
                  {mod.ownership.owned.length > 0
                    ? mod.ownership.owned.map((u) => u.paths.join(', ')).join('；')
                    : '未登记'}
                </li>
                {gm?.bindingDigest && (
                  <li>
                    治理绑定摘要：<code>{gm.bindingDigest.slice(0, 16)}…</code>
                  </li>
                )}
              </ul>
            </div>
          )}
        </div>
      </aside>
    );
  }

  if (selection.kind === 'state') {
    const sm = machines.find((m) => m.id === selection.machineId);
    const isGap = selection.stateId.startsWith('gap:');
    const st: IrState | undefined = sm?.states.find((s) => s.id === selection.stateId);
    if (!sm || (!st && !isGap)) return null;

    const eventMap = new Map(sm.events.map((e) => [e.id, e.name]));
    const stateMap = new Map(sm.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
    const outEdges = sm.transitions.filter((t) => t.fromStateId === selection.stateId && !t.entry);
    const gov = findGovItems(sm.moduleIds);
    const titleName = isGap ? '待查明去向' : splitDisplayTitle(st!.name).primary;
    const parentName = st?.parentStateId ? stateMap.get(st.parentStateId) : null;

    return (
      <aside className="aek-sidebar-card" id="inspector-drawer" aria-live="polite">
        <div className="aek-drawer-head">
          <div className="aek-drawer-head-row">
            <span className="aek-drawer-kicker">业务状态说明</span>
            <button type="button" className="aek-drawer-close" onClick={onClose} title="收起详情">
              × 收起
            </button>
          </div>
          <h2 id="drawer-title">状态 · {titleName}</h2>
          <p className="aek-drawer-sub" id="drawer-subtitle">
            所属流程：{sm.name}
            {parentName ? ` · 位于「${parentName}」阶段组内` : ''}
          </p>
        </div>

        <div id="drawer-body">
          <div className="aek-info-block">
            <h4>从该状态出发的流转</h4>
            {outEdges.length > 0 ? (
              <ul className="aek-compact-list">
                {outEdges.map((t) => {
                  const ev = (t.eventId && eventMap.get(t.eventId)) || t.eventId || '自动进入';
                  if (t.kind === 'forbidden') {
                    return (
                      <li key={t.id}>
                        <span className="aek-inline-tag status-FORBIDDEN">防呆拦截</span> 收到「{ev}」时直接拒绝
                      </li>
                    );
                  }
                  const dst = t.toStateId ? stateMap.get(t.toStateId) || t.toStateId : '待查明去向';
                  const diag = (t.diagnosticStatus || 'PLAN') as DiagnosticStatus;
                  return (
                    <li key={t.id}>
                      <span className={`aek-inline-tag status-${diag}`}>{STATUS_THEMES[diag].label}</span> 收到「{ev}」→ 进入「{dst}」
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="aek-muted-note">
                {st?.kind === 'terminal' ? '这是本流程的结束状态，不再向后流转。' : '当前无后续分支，请点击具体连线查看原因。'}
              </p>
            )}
          </div>

          {gov.length > 0 && (
            <div className="aek-info-block">
              <h4>所属模块治理建议</h4>
              <ul className="aek-compact-list">
                {gov.map((g) => {
                  const adv = humanizeGovAdvice(g.pattern, g.patternName, g.pavedRoad, engineerMode);
                  return (
                    <li key={g.id}>
                      <strong>{adv.title}</strong>：{adv.advice}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          {engineerMode && st && (
            <div className="aek-info-block is-engineer">
              <h4>工程师核对明细</h4>
              <ul className="aek-compact-list">
                <li>
                  状态 ID：<code>{st.id}</code>（类型 <code>{st.kind}</code>）
                </li>
                <li>
                  关联断言：
                  {st.claimRefs.length ? st.claimRefs.map((r) => <code key={r}>{r} </code>) : '无'}
                </li>
              </ul>
            </div>
          )}
        </div>
      </aside>
    );
  }

  if (selection.kind === 'transition') {
    const sm = machines.find((m) => m.id === selection.machineId);
    const tr: IrTransition | undefined = sm?.transitions.find((t) => t.id === selection.transitionId);
    if (!sm || !tr) return null;

    const stateMap = new Map(sm.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
    const eventMap = new Map(sm.events.map((e) => [e.id, e.name]));
    const fromName = stateMap.get(tr.fromStateId) || tr.fromStateId;
    const toName =
      tr.kind === 'forbidden'
        ? '直接拦截拒绝'
        : tr.toStateId
          ? stateMap.get(tr.toStateId) || tr.toStateId
          : '待查明去向';
    const evName = (tr.eventId && eventMap.get(tr.eventId)) || tr.eventId || '初始进入';
    const status: DiagnosticStatus =
      tr.kind === 'forbidden' ? 'FORBIDDEN' : ((tr.diagnosticStatus || 'PLAN') as DiagnosticStatus);
    const theme = STATUS_THEMES[status];
    const specificGov = findGovItems(sm.moduleIds, `${sm.id}#${tr.id}`);

    const uniqueClaims = dedupeClaims(tr.claims);

    return (
      <aside className="aek-sidebar-card" id="inspector-drawer" aria-live="polite">
        <div className="aek-drawer-head">
          <div className="aek-drawer-head-row">
            <span className={`aek-inline-tag status-${status}`}>{theme.label}</span>
            <button type="button" className="aek-drawer-close" onClick={onClose} title="收起详情">
              × 收起
            </button>
          </div>
          <h2 id="drawer-title">迁移 · {evName}</h2>
          <p className="aek-drawer-sub" id="drawer-subtitle">
            从「{fromName}」→「{toName}」
          </p>
        </div>

        <div id="drawer-body">
          <div className="aek-info-block">
            <h4>诊断结论与守卫规则</h4>
            <p className="aek-body-text">{theme.humanExplain}。</p>
            {tr.conformance && tr.conformance.status !== 'conforms' && (
              <div className="aek-callout-box is-drift">
                {humanizeInlineCodeRefs(tr.conformance.reason, engineerMode)}
              </div>
            )}
            {tr.guards.length > 0 ? (
              <ul className="aek-compact-list">
                {tr.guards.map((g) => (
                  <li key={g.ref}>前置条件：{humanizeGuardText(g.text, engineerMode)}</li>
                ))}
              </ul>
            ) : (
              <p className="aek-muted-note">无额外前置拦截条件。</p>
            )}
            {tr.inheritedScope.length > 0 && (
              <p className="aek-muted-note">
                统一生效范围：包含阶段组内全部子状态（
                {tr.inheritedScope.map((sid) => stateMap.get(sid) || sid).join('、')}）
              </p>
            )}
          </div>

          <div className="aek-info-block">
            <h4>模型断言与源码证据</h4>
            {uniqueClaims.length > 0 ? (
              <ul className="aek-compact-list">
                {uniqueClaims.map((c) => (
                  <li key={c.ref}>{c.statement}</li>
                ))}
              </ul>
            ) : (
              <p className="aek-muted-note">无单独附加说明。</p>
            )}
          </div>

          {(tr.gaps.length > 0 || tr.questions.length > 0) && (
            <div className="aek-info-block">
              <h4>显式缺口与未决问题</h4>
              <ul className="aek-compact-list">
                {tr.gaps.map((g, i) => (
                  <li key={i}>{g.reason}</li>
                ))}
                {tr.questions.length > 0 && (
                  <li className="aek-muted-note">关联待补查项（后续读取客户端或部署配置后闭合）</li>
                )}
              </ul>
            </div>
          )}

          <div className="aek-info-block">
            <h4>可控治理建议</h4>
            {specificGov.length > 0 ? (
              <ul className="aek-compact-list">
                {specificGov.map((g) => {
                  const adv = humanizeGovAdvice(g.pattern, g.patternName, g.pavedRoad, engineerMode);
                  return (
                    <li key={g.id}>
                      <strong>{adv.title}</strong>：{adv.advice}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="aek-muted-note">该流转本身无需单独改造。</p>
            )}
          </div>

          {engineerMode && (
            <div className="aek-info-block is-engineer">
              <h4>工程师核对明细</h4>
              <ul className="aek-compact-list">
                <li>
                  迁移 ID：<code>{tr.id}</code> · 原始诊断码：<code>{status}</code>
                </li>
                {tr.codeUnits.map((u) => (
                  <li key={u.id}>
                    代码定位：<code>{u.paths.join(', ')}</code>
                  </li>
                ))}
                {tr.evidenceRefs.length > 0 && (
                  <li>
                    调查证据引用：<code>{tr.evidenceRefs.join(', ')}</code>
                  </li>
                )}
              </ul>
            </div>
          )}
        </div>
      </aside>
    );
  }

  const b = boundaries.find((item) => item.id === selection.boundaryId);
  if (!b) return null;
  const theme = STATUS_THEMES[b.diagnosticStatus] || STATUS_THEMES.VERIFIED;
  const relHuman = RELATION_KIND_HUMAN[b.relationKind] || b.relationKind;

  const uniqueBoundaryClaims = dedupeClaims(b.claims);

  return (
    <aside className="aek-sidebar-card" id="inspector-drawer" aria-live="polite">
      <div className="aek-drawer-head">
        <div className="aek-drawer-head-row">
          <span className={`aek-inline-tag status-${b.diagnosticStatus}`}>{theme.label}</span>
          <button type="button" className="aek-drawer-close" onClick={onClose} title="收起详情">
            × 收起
          </button>
        </div>
        <h2 id="drawer-title">跨模块协作 · {relHuman}</h2>
        <p className="aek-drawer-sub" id="drawer-subtitle">
          {b.fromName} → {b.toName}（{b.aligned ? '双方边界已确认' : '待双边模块确认'}）
        </p>
      </div>
      <div id="drawer-body">
        <div className="aek-info-block">
          <h4>协作分工约定</h4>
          {b.roles.length > 0 ? (
            <ul className="aek-compact-list">
              {b.roles.map((r, idx) => {
                const mName = modules.find((m) => m.id === r.moduleId)?.name || r.moduleId;
                return (
                  <li key={idx}>
                    <strong>{mName}</strong>：{r.role}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="aek-body-text">{b.reasons.join('；')}</p>
          )}
        </div>
        {uniqueBoundaryClaims.length > 0 && (
          <div className="aek-info-block">
            <h4>业务说明</h4>
            <ul className="aek-compact-list">
              {uniqueBoundaryClaims.map((c) => (
                <li key={c.ref}>{c.statement}</li>
              ))}
            </ul>
          </div>
        )}
        {engineerMode && (
          <div className="aek-info-block is-engineer">
            <h4>工程师核对明细</h4>
            <p className="aek-muted-note">
              关系 ID：<code>{b.id}</code> · 类型：<code>{b.kind}/{b.relationKind}</code>
            </p>
          </div>
        )}
      </div>
    </aside>
  );
}
