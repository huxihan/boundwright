import type {
  DiagnosticStatus,
  IrModule,
  IrStateMachine,
  SpotlightIssue,
} from '../types';
import { isEn, tx } from '../i18n/locale';

export interface StatusTheme {
  label: string;
  shortBadge: string;
  stroke: string;
  fill: string;
  border: string;
  text: string;
  dash: string;
  humanExplain: string;
}

export const STATUS_THEMES: Record<DiagnosticStatus, StatusTheme> = {
  VERIFIED: {
    get label() { return tx('已核实正常', 'Verified'); },
    shortBadge: '',
    stroke: '#0f766e',
    fill: '#f0fdfa',
    border: '#99f6e4',
    text: '#115e59',
    dash: '',
    get humanExplain() { return tx('现状代码与已确认的业务预期一致', 'Current code matches confirmed business intent.'); },
  },
  DRIFT: {
    get label() { return tx('实现偏差', 'Drift'); },
    get shortBadge() { return tx('偏差', 'Drift'); },
    stroke: '#dc2626',
    fill: '#fef2f2',
    border: '#fca5a5',
    text: '#991b1b',
    dash: '',
    get humanExplain() { return tx('现有代码走出了偏离业务预期或越界的路径，需重点关注', 'Current code diverges from confirmed intent or crosses boundaries and needs attention.'); },
  },
  PLAN: {
    get label() { return tx('待实现规划', 'Planned'); },
    get shortBadge() { return tx('规划', 'Plan'); },
    stroke: '#2563eb',
    fill: '#eff6ff',
    border: '#93c5fd',
    text: '#1e40af',
    dash: '6 4',
    get humanExplain() { return tx('已确认的目标设计方案，当前代码中尚未落地', 'Confirmed target design not yet implemented in code.'); },
  },
  GAP: {
    get label() { return tx('待查明去向', 'Unknown Gap'); },
    get shortBadge() { return tx('待查', 'Gap'); },
    stroke: '#d97706',
    fill: '#fffbeb',
    border: '#fcd34d',
    text: '#92400e',
    dash: '4 4',
    get humanExplain() { return tx('该情况发生后的处理结果尚未在已读资料中查清，不编造默认结果', 'Outcome for this case is not yet verified in inspected evidence — left open rather than assumed.'); },
  },
  FORBIDDEN: {
    get label() { return tx('防呆拦截', 'Forbidden'); },
    get shortBadge() { return tx('拦截', 'Blocked'); },
    stroke: '#7c3aed',
    fill: '#f5f3ff',
    border: '#c4b5fd',
    text: '#5b21b6',
    dash: '2 3',
    get humanExplain() { return tx('业务规则明确禁止并直接拒绝的操作', 'Action explicitly forbidden and rejected by business rules.'); },
  },
};

export interface GovernanceCardSpec {
  title: string;
  tagline: string;
  summary: string;
}

export const GOVERNANCE_HUMAN_MAP: Record<'L0' | 'L1' | 'L2' | 'L3', GovernanceCardSpec> = {
  L0: {
    get title() { return tx('暂不改动 · 划入保护边界', 'Keep Untouched · Protected Boundary'); },
    get tagline() { return tx('零代码改造', 'Zero refactoring'); },
    get summary() { return tx('先记录已知情况，本次不动这部分老代码；同时划为保护区，防止其他模块改动时误伤它。', 'Record current behavior without modifying legacy code, and seal it as a protected zone against accidental edits.'); },
  },
  L1: {
    get title() { return tx('老代码不动 · 新功能独立写', 'Freeze Legacy · Sprout New Logic'); },
    get tagline() { return tx('冻结历史复杂度', 'Freeze legacy complexity'); },
    get summary() { return tx('不重构现有复杂文件，但禁止继续往老函数里硬塞分支；新逻辑一律写成独立小函数单行接入。', 'Leave legacy files unrefactored while blocking new inline branches; add new logic as standalone pure helpers.'); },
  },
  L2: {
    get title() { return tx('微创抽出核心判断并补测试', 'Extract Pure Core & Add Tests'); },
    get tagline() { return tx('推荐稳妥方案', 'Recommended'); },
    get summary() { return tx('保留外层框架与数据库读写不动，只把核心状态判断原位抽成纯函数，用自动表格测试锁死所有分支。', 'Keep outer I/O and framework untouched; extract core state decisions into pure functions locked by table tests.'); },
  },
  L3: {
    get title() { return tx('核心规则与外部读写彻底解耦', 'Full Core & I/O Isolation'); },
    get tagline() { return tx('深度架构隔离', 'Deep isolation'); },
    get summary() { return tx('把业务状态核心独立成纯模块，所有入口统一调用，支持毫秒级离线全量验证。', 'Isolate business state rules into a pure module invoked by all entrypoints for millisecond offline verification.'); },
  },
};

export const SMELL_HUMAN_TITLES: Record<string, string> = {
  get 'implicit-state-flags'() { return tx('多个状态混用或隐式标记，不易一眼看清当前阶段', 'Multiple implicit state flags mixed together, obscuring the active stage'); },
  get 'cross-aggregate-mutation'() { return tx('跨模块直接改写其他模块的数据表', 'Direct cross-module mutation of another module\'s data tables'); },
  get 'io-entangled-decision'() { return tx('业务判断与数据库/网络调用混写在一起，难以单独验证', 'Business decisions entangled with database/network I/O, hard to verify in isolation'); },
  get 'variation-branch-sprawl'() { return tx('同一处堆叠大量相似业务分支，新增类型容易改乱主流程', 'Sprawling conditional branches in one place; adding new variants risks breaking the main flow'); },
};

export const RELATION_KIND_HUMAN: Record<string, string> = {
  get handoff() { return tx('业务交接', 'Handoff'); },
  get writes() { return tx('写入数据', 'Writes'); },
  get reads() { return tx('读取数据', 'Reads'); },
  get calls() { return tx('接口调用', 'Calls'); },
  get governs() { return tx('运行承载', 'Governs'); },
  get 'owns-data'() { return tx('数据归属', 'Owns Data'); },
  get 'depends-on'() { return tx('反向依赖', 'Depends On'); },
  get entangled() { return tx('职责混杂', 'Entangled'); },
};

export const PATTERN_HUMAN_ADVICE: Record<string, { title: string; advice: string }> = {
  'state-pattern-kernel': {
    get title() { return tx('统一状态流转入口', 'Unify State Transition Entry'); },
    get advice() { return tx('明确列出所有合法业务阶段，所有状态变更集中在一处校验，禁止其他业务代码绕过规则直接改状态字段。', 'Explicitly list all valid stages and validate every transition in one place; forbid bypassing rules to mutate state directly.'); },
  },
  'bounded-context-write-gate': {
    get title() { return tx('收紧跨模块数据边界', 'Enforce Cross-Module Write Gate'); },
    get advice() { return tx('跨模块协作统一走对方公开的交接接口或事件通知，不再直接改写其他模块内部的数据表。', 'Route cross-module collaboration through public handoff interfaces or events instead of mutating internal tables directly.'); },
  },
  'functional-core-imperative-shell': {
    get title() { return tx('业务判断与读写副作用分离', 'Separate Decisions from I/O Effects'); },
    get advice() { return tx('先把「是否满足条件、下一步进入哪个状态」单独算清楚，再执行写库或网络推送，便于离线自动核对。', 'Compute preconditions and next states purely before executing database writes or network calls for fast offline verification.'); },
  },
  'strategy-policy-seam': {
    get title() { return tx('新增业务类型独立扩展', 'Extend New Variants Independently'); },
    get advice() { return tx('新功能或新类型拆成独立处理单元接入，不再往原有复杂主流程里堆叠条件分支。', 'Extract new features or variants into isolated handlers rather than stacking branches onto complex legacy flows.'); },
  },
};

export function humanizeInlineCodeRefs(text: string, engineerMode: boolean): string {
  if (engineerMode) return text;
  return text.replace(/[A-Za-z0-9_./-]+:\d+(?:-\d+)?/g, tx('现有代码逻辑', 'existing code logic'));
}

export function humanizeGuardText(text: string, engineerMode: boolean): string {
  const trimmed = text.trim();
  if (engineerMode) return trimmed;
  if (/^[A-Za-z0-9_.:-]+(?:@\d+)?$/.test(trimmed)) {
    return tx('满足该阶段既定前置业务校验规则', 'Satisfies required business preconditions for this stage');
  }
  return humanizeInlineCodeRefs(trimmed, false);
}

export function humanizeGovAdvice(
  pattern: string,
  patternName: string,
  pavedRoad: string,
  engineerMode: boolean,
): { title: string; advice: string } {
  if (engineerMode) {
    return { title: patternName, advice: pavedRoad };
  }
  const hit = PATTERN_HUMAN_ADVICE[pattern];
  if (hit) return hit;
  return {
    title: patternName,
    advice: humanizeInlineCodeRefs(pavedRoad, false),
  };
}

export function cleanModuleName(mod: IrModule): string {
  if (mod.ready || mod.status === 'agreed') {
    return mod.name.replace(/（候选）|\(候选\)/g, '').trim();
  }
  return mod.name;
}

export function splitDisplayTitle(raw: string): { primary: string; secondary: string } {
  const match = raw.match(/^(.+?)[（(]([^）)]+)[）)]$/);
  if (match && match[1].trim().length >= 2) {
    return { primary: match[1].trim(), secondary: match[2].trim() };
  }
  return { primary: raw.trim(), secondary: '' };
}

export function compactEdgeAction(raw: string, maxUnits = 17.5): string {
  const cleaned = raw
    .replace(/\[(?:VERIFIED|PLAN|DRIFT|GAP|FORBIDDEN)\]\s*/g, '')
    .replace(/（目标分离路径）|（存量逻辑）/g, '')
    .trim();
  let units = 0;
  let cutIndex = cleaned.length;
  for (let i = 0; i < cleaned.length; i += 1) {
    const step = cleaned.charCodeAt(i) > 255 ? 1 : 0.54;
    if (units + step > maxUnits) {
      cutIndex = i;
      break;
    }
    units += step;
  }
  if (cutIndex >= cleaned.length) return cleaned;
  return cleaned.slice(0, Math.max(4, cutIndex)).trimEnd() + '…';
}

export function summarizeMachinePlain(sm: IrStateMachine): string {
  const s = sm.summary;
  const parts: string[] = [];
  if (isEn()) {
    if (s.VERIFIED > 0) parts.push(`${s.VERIFIED} verified`);
    if (s.DRIFT > 0) parts.push(`${s.DRIFT} ${s.DRIFT === 1 ? 'drift' : 'drifts'}`);
    if (s.PLAN > 0) parts.push(`${s.PLAN} planned`);
    if (s.GAP > 0) parts.push(`${s.GAP} unknown`);
    if (s.UNHANDLED_GAP > 0) parts.push(`${s.UNHANDLED_GAP} unhandled`);
    if (s.deadlocks > 0) parts.push(`${s.deadlocks} ${s.deadlocks === 1 ? 'deadlock' : 'deadlocks'}`);
    if (s.unreachable > 0) parts.push(`${s.unreachable} unreachable`);
    return parts.length ? parts.join(' · ') : 'No anomalies detected';
  }
  if (s.VERIFIED > 0) parts.push(`${s.VERIFIED} 条已核实流转`);
  if (s.DRIFT > 0) parts.push(`${s.DRIFT} 处实现偏差`);
  if (s.PLAN > 0) parts.push(`${s.PLAN} 项待实现规划`);
  if (s.GAP > 0) parts.push(`${s.GAP} 处待查明去向`);
  if (s.UNHANDLED_GAP > 0) parts.push(`${s.UNHANDLED_GAP} 处边界情况未定义`);
  if (s.deadlocks > 0) parts.push(`${s.deadlocks} 处卡死风险`);
  if (s.unreachable > 0) parts.push(`${s.unreachable} 个孤立状态`);
  return parts.length ? parts.join(' · ') : '当前无异常风险项';
}

export function moduleAttentionCount(mod: IrModule): number {
  return mod.risk.DRIFT + mod.risk.counterexamples + mod.risk.deadlocks + mod.risk.GAP;
}

export function buildSpotlightIssues(sm: IrStateMachine): SpotlightIssue[] {
  const issues: SpotlightIssue[] = [];
  const stateMap = new Map(sm.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
  const eventMap = new Map(sm.events.map((e) => [e.id, e.name]));
  const trMap = new Map(sm.transitions.map((t) => [t.id, t]));

  sm.verification.violations.forEach((v, idx) => {
    const nodeSet = new Set<string>();
    const edgeSet = new Set<string>();
    let driftEdgeId: string | undefined;

    v.shortestCounterexample.forEach((step) => {
      nodeSet.add(step.fromStateId);
      nodeSet.add(step.toStateId);
      step.transitionIds.forEach((tid) => {
        edgeSet.add(tid);
        const tr = trMap.get(tid);
        if (tr?.diagnosticStatus === 'DRIFT') driftEdgeId = tid;
        const fromSt = tr ? sm.states.find((s) => s.id === tr.fromStateId) : undefined;
        if (fromSt?.parentStateId) nodeSet.add(fromSt.parentStateId);
        const toSt = tr?.toStateId ? sm.states.find((s) => s.id === tr.toStateId) : undefined;
        if (toSt?.parentStateId) nodeSet.add(toSt.parentStateId);
      });
    });

    const driftTr = driftEdgeId ? trMap.get(driftEdgeId) : undefined;
    const targetName = stateMap.get(v.targetStateId) || v.targetStateId;
    const eventChain = v.events.map((eid) => eventMap.get(eid) || eid).join(' → ');
    const plainReason = driftTr?.conformance?.reason
      ? driftTr.conformance.reason.replace(/[A-Za-z0-9_./-]+:\d+(?:-\d+)?/g, tx('现有代码', 'existing code'))
      : tx(
          `经过「${eventChain}」直接进入了「${targetName}」，跳过了必经校验规则`,
          `Reached "${targetName}" via "${eventChain}" while bypassing required precondition checks.`,
        );

    issues.push({
      id: `violation-${idx}-${v.invariantId}`,
      severity: 'drift',
      badge: tx('实现偏差路径', 'Drift Path'),
      title: tx(`未满足前置规则即进入「${targetName}」`, `Entered "${targetName}" without meeting preconditions`),
      detail: plainReason,
      nodeIds: [...nodeSet],
      edgeIds: [...edgeSet],
      focusTransitionId: driftEdgeId || v.transitionIds[v.transitionIds.length - 1],
    });
  });

  sm.transitions
    .filter((t) => !t.entry && t.kind === 'allowed' && t.diagnosticStatus === 'GAP')
    .forEach((t) => {
      const srcName = stateMap.get(t.fromStateId) || t.fromStateId;
      const evName = (t.eventId && eventMap.get(t.eventId)) || t.eventId || tx('后续动作', 'next action');
      const gapNodeId = t.toStateId || `gap:${t.id}`;
      const nodeSet = new Set<string>([t.fromStateId, gapNodeId]);
      const stObj = sm.states.find((s) => s.id === t.fromStateId);
      if (stObj?.parentStateId) nodeSet.add(stObj.parentStateId);
      issues.push({
        id: `gap-${t.id}`,
        severity: 'gap',
        badge: tx('待查明去向', 'Unknown Outcome'),
        title: tx(`「${srcName}」触发「${evName}」后的去向待确认`, `Outcome after "${srcName}" triggers "${evName}" is unconfirmed`),
        detail: tx(
          '当前已读资料尚未覆盖该分支的后续处理，图中已如实留白，不会假定自动恢复成功。',
          'Current evidence does not cover what happens next on this branch; left explicitly open instead of assuming a happy path.',
        ),
        nodeIds: [...nodeSet],
        edgeIds: [t.id],
        focusTransitionId: t.id,
      });
    });

  sm.verification.deadlocks.forEach((d) => {
    const sName = stateMap.get(d.stateId) || d.stateId;
    issues.push({
      id: `deadlock-${d.stateId}`,
      severity: 'warning',
      badge: tx('卡死风险', 'Deadlock Risk'),
      title: tx(`进入「${sName}」后缺少离开路径`, `No exit transition after entering "${sName}"`),
      detail: d.reason,
      nodeIds: [d.stateId],
      edgeIds: [],
    });
  });

  return issues;
}
