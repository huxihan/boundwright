import type {
  DiagnosticStatus,
  IrModule,
  IrStateMachine,
  SpotlightIssue,
} from '../types';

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
    label: '已核实正常',
    shortBadge: '',
    stroke: '#0f766e',
    fill: '#f0fdfa',
    border: '#99f6e4',
    text: '#115e59',
    dash: '',
    humanExplain: '现状代码与已确认的业务预期一致',
  },
  DRIFT: {
    label: '实现偏差',
    shortBadge: '偏差',
    stroke: '#dc2626',
    fill: '#fef2f2',
    border: '#fca5a5',
    text: '#991b1b',
    dash: '',
    humanExplain: '现有代码走出了偏离业务预期或越界的路径，需重点关注',
  },
  PLAN: {
    label: '待实现规划',
    shortBadge: '规划',
    stroke: '#2563eb',
    fill: '#eff6ff',
    border: '#93c5fd',
    text: '#1e40af',
    dash: '6 4',
    humanExplain: '已确认的目标设计方案，当前代码中尚未落地',
  },
  GAP: {
    label: '待查明去向',
    shortBadge: '待查',
    stroke: '#d97706',
    fill: '#fffbeb',
    border: '#fcd34d',
    text: '#92400e',
    dash: '4 4',
    humanExplain: '该情况发生后的处理结果尚未在已读资料中查清，不编造默认结果',
  },
  FORBIDDEN: {
    label: '防呆拦截',
    shortBadge: '拦截',
    stroke: '#7c3aed',
    fill: '#f5f3ff',
    border: '#c4b5fd',
    text: '#5b21b6',
    dash: '2 3',
    humanExplain: '业务规则明确禁止并直接拒绝的操作',
  },
};

export interface GovernanceCardSpec {
  title: string;
  tagline: string;
  summary: string;
}

export const GOVERNANCE_HUMAN_MAP: Record<'L0' | 'L1' | 'L2' | 'L3', GovernanceCardSpec> = {
  L0: {
    title: '暂不改动 · 划入保护边界',
    tagline: '零代码改造',
    summary: '先记录已知情况，本次不动这部分老代码；同时划为保护区，防止其他模块改动时误伤它。',
  },
  L1: {
    title: '老代码不动 · 新功能独立写',
    tagline: '冻结历史复杂度',
    summary: '不重构现有复杂文件，但禁止继续往老函数里硬塞分支；新逻辑一律写成独立小函数单行接入。',
  },
  L2: {
    title: '微创抽出核心判断并补测试',
    tagline: '推荐稳妥方案',
    summary: '保留外层框架与数据库读写不动，只把核心状态判断原位抽成纯函数，用自动表格测试锁死所有分支。',
  },
  L3: {
    title: '核心规则与外部读写彻底解耦',
    tagline: '深度架构隔离',
    summary: '把业务状态核心独立成纯模块，所有入口统一调用，支持毫秒级离线全量验证。',
  },
};

export const SMELL_HUMAN_TITLES: Record<string, string> = {
  'implicit-state-flags': '多个状态混用或隐式标记，不易一眼看清当前阶段',
  'cross-aggregate-mutation': '跨模块直接改写其他模块的数据表',
  'io-entangled-decision': '业务判断与数据库/网络调用混写在一起，难以单独验证',
  'variation-branch-sprawl': '同一处堆叠大量相似业务分支，新增类型容易改乱主流程',
};

export const RELATION_KIND_HUMAN: Record<string, string> = {
  handoff: '业务交接',
  writes: '写入数据',
  reads: '读取数据',
  calls: '接口调用',
  governs: '运行承载',
  'owns-data': '数据归属',
  'depends-on': '反向依赖',
  entangled: '职责混杂',
};

export const PATTERN_HUMAN_ADVICE: Record<string, { title: string; advice: string }> = {
  'state-pattern-kernel': {
    title: '统一状态流转入口',
    advice: '明确列出所有合法业务阶段，所有状态变更集中在一处校验，禁止其他业务代码绕过规则直接改状态字段。',
  },
  'bounded-context-write-gate': {
    title: '收紧跨模块数据边界',
    advice: '跨模块协作统一走对方公开的交接接口或事件通知，不再直接改写其他模块内部的数据表。',
  },
  'functional-core-imperative-shell': {
    title: '业务判断与读写副作用分离',
    advice: '先把「是否满足条件、下一步进入哪个状态」单独算清楚，再执行写库或网络推送，便于离线自动核对。',
  },
  'strategy-policy-seam': {
    title: '新增业务类型独立扩展',
    advice: '新功能或新类型拆成独立处理单元接入，不再往原有复杂主流程里堆叠条件分支。',
  },
};

export function humanizeInlineCodeRefs(text: string, engineerMode: boolean): string {
  if (engineerMode) return text;
  return text.replace(/[A-Za-z0-9_./-]+:\d+(?:-\d+)?/g, '现有代码逻辑');
}

export function humanizeGuardText(text: string, engineerMode: boolean): string {
  const trimmed = text.trim();
  if (engineerMode) return trimmed;
  if (/^[A-Za-z0-9_.:-]+(?:@\d+)?$/.test(trimmed)) {
    return '满足该阶段既定前置业务校验规则';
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
      ? driftTr.conformance.reason.replace(/[A-Za-z0-9_./-]+:\d+(?:-\d+)?/g, '现有代码')
      : `经过「${eventChain}」直接进入了「${targetName}」，跳过了必经校验规则`;

    issues.push({
      id: `violation-${idx}-${v.invariantId}`,
      severity: 'drift',
      badge: '实现偏差路径',
      title: `未满足前置规则即进入「${targetName}」`,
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
      const evName = (t.eventId && eventMap.get(t.eventId)) || t.eventId || '后续动作';
      const gapNodeId = t.toStateId || `gap:${t.id}`;
      const nodeSet = new Set<string>([t.fromStateId, gapNodeId]);
      const stObj = sm.states.find((s) => s.id === t.fromStateId);
      if (stObj?.parentStateId) nodeSet.add(stObj.parentStateId);
      issues.push({
        id: `gap-${t.id}`,
        severity: 'gap',
        badge: '待查明去向',
        title: `「${srcName}」触发「${evName}」后的去向待确认`,
        detail: '当前已读资料尚未覆盖该分支的后续处理，图中已如实留白，不会假定自动恢复成功。',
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
      badge: '卡死风险',
      title: `进入「${sName}」后缺少离开路径`,
      detail: d.reason,
      nodeIds: [d.stateId],
      edgeIds: [],
    });
  });

  return issues;
}
