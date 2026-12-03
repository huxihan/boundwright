/**
 * 快照对比表达层：把后端 `blueprint_diff` 的进展 / 回退条目翻译为人话摘要。
 * 例如「消除 1 处偏差 · 闭合 1 处待确认」；条目引用解析为业务名，不展示内部编号与诊断码。
 */
import type { BlueprintDiff, BlueprintDiffItem, IrStateMachine, StatechartIR } from '../types';
import { cleanModuleName, splitDisplayTitle, RELATION_KIND_HUMAN } from '../i18n/humanize';

type Category = 'drift' | 'pending' | 'plan' | 'risk' | 'governance';

const PROGRESS_CATEGORY: Record<string, Category> = {
  'drift-removed': 'drift',
  'entangled-cleared': 'drift',
  'gap-closed': 'pending',
  'unhandled-gap-closed': 'pending',
  'orphan-clarified': 'pending',
  'rationale-confirmed': 'pending',
  'rationale-conflict-resolved': 'pending',
  'doc-stale-isolated': 'pending',
  'plan-realized': 'plan',
  'governance-upgraded': 'governance',
};

const REGRESSION_CATEGORY: Record<string, Category> = {
  'verified-degraded': 'drift',
  'new-drift': 'drift',
  'new-boundary-drift': 'drift',
  'new-deadlock': 'drift',
  'new-counterexample': 'drift',
  'rationale-design-drift': 'drift',
  'new-gap': 'pending',
  'new-unhandled-gap': 'pending',
  'rationale-conflict-added': 'pending',
  'new-unreachable': 'risk',
  'governance-degraded': 'governance',
};

function categoryOf(item: BlueprintDiffItem, table: Record<string, Category>): Category {
  if (item.kind === 'risk-eliminated') {
    return item.scope === 'deadlock' || item.scope === 'counterexample' ? 'drift' : 'risk';
  }
  return table[item.kind] || 'risk';
}

const PROGRESS_PHRASE: Record<Category, (n: number) => string> = {
  drift: (n) => `消除 ${n} 处偏差`,
  pending: (n) => `闭合 ${n} 处待确认`,
  plan: (n) => `兑现 ${n} 项规划`,
  risk: (n) => `消除 ${n} 项风险`,
  governance: (n) => `确认 ${n} 个模块的改造方案`,
};

const REGRESSION_PHRASE: Record<Category, (n: number) => string> = {
  drift: (n) => `新增 ${n} 处偏差`,
  pending: (n) => `新增 ${n} 处待确认`,
  plan: (n) => `退回 ${n} 项规划`,
  risk: (n) => `新增 ${n} 项风险`,
  governance: (n) => `${n} 个模块的改造方案需复核`,
};

const ORDER: Category[] = ['drift', 'pending', 'plan', 'risk', 'governance'];

function phrase(items: BlueprintDiffItem[], table: Record<string, Category>, phrases: Record<Category, (n: number) => string>): string[] {
  const counts = new Map<Category, number>();
  items.forEach((it) => {
    const c = categoryOf(it, table);
    counts.set(c, (counts.get(c) || 0) + 1);
  });
  return ORDER.filter((c) => counts.get(c)).map((c) => phrases[c](counts.get(c) || 0));
}

function stateLabel(sm: IrStateMachine | undefined, stateId: string): string {
  const st = sm?.states.find((s) => s.id === stateId);
  return st ? splitDisplayTitle(st.name).primary : '';
}

/** 将条目引用解析为业务名短语；无法解析时返回空串（不暴露内部编号）。 */
export function describeDiffRef(item: BlueprintDiffItem, ir?: StatechartIR | null): string {
  if (!ir) return '';
  const ref = item.ref || '';
  if (item.scope === 'transition' || item.scope === 'counterexample') {
    const [smId, inner] = ref.split('#');
    const sm = ir.stateMachines.find((m) => m.id === smId);
    if (!sm) return '';
    if (item.scope === 'counterexample') return `「${sm.name}」的前置规则`;
    const tr = sm.transitions.find((t) => t.id === inner);
    if (!tr) return `「${sm.name}」中的一条流转`;
    const ev = sm.events.find((e) => e.id === tr.eventId)?.name || '后续动作';
    return `「${stateLabel(sm, tr.fromStateId)}」收到「${ev}」`;
  }
  if (item.scope === 'matrix' || item.scope === 'deadlock' || item.scope === 'unreachable') {
    const idx = ref.indexOf(':');
    const smId = ref.slice(0, idx);
    const rest = ref.slice(idx + 1);
    const sm = ir.stateMachines.find((m) => m.id === smId);
    if (!sm) return '';
    if (item.scope === 'matrix') {
      const [stId, evId] = rest.split('×');
      const ev = sm.events.find((e) => e.id === evId)?.name || '某动作';
      return `「${stateLabel(sm, stId) || '某状态'}」×「${ev}」`;
    }
    return `「${stateLabel(sm, rest) || '某状态'}」`;
  }
  if (item.scope === 'boundary') {
    const id = ref.slice(ref.indexOf(':') + 1);
    const b = ir.boundaries.find((x) => x.id === id);
    if (!b) return '一处跨模块交接';
    const name = (mid: string) => {
      const m = ir.modules.find((x) => x.id === mid);
      return m ? cleanModuleName(m) : '';
    };
    const from = (b.fromModuleIds || b.moduleIds.slice(0, 1)).map(name).filter(Boolean).join('、');
    const to = (b.toModuleIds || b.moduleIds.slice(1)).map(name).filter(Boolean).join('、');
    return `「${from || '模块'}」→「${to || '模块'}」的${RELATION_KIND_HUMAN[b.relationKind] || '交接'}`;
  }
  if (item.scope === 'governance') {
    const m = ir.modules.find((x) => x.id === ref);
    return m ? `「${cleanModuleName(m)}」` : '';
  }
  if (item.scope === 'understanding') {
    if (item.kind.startsWith('rationale') || item.kind === 'doc-stale-isolated') {
      const head = ref.split(':')[0];
      if (head === 'project') return '项目整体设计脉络';
      const mod = ir.modules.find((x) => x.id === head || ref.includes(`-${x.id}-`));
      return mod ? `「${cleanModuleName(mod)}」的设计脉络` : '一处设计脉络';
    }
    return '一处无主实现';
  }
  return '';
}

const PROGRESS_ITEM_TEXT: Record<Category, string> = {
  drift: '偏差已消除',
  pending: '待确认项已闭合',
  plan: '规划已实现',
  risk: '风险已消除',
  governance: '改造方案已确认',
};

const REGRESSION_ITEM_TEXT: Record<Category, string> = {
  drift: '出现新的偏差',
  pending: '出现新的待确认项',
  plan: '规划被退回',
  risk: '出现新的风险',
  governance: '改造方案需复核',
};

export interface DiffSummary {
  headline: string;
  progressPhrases: string[];
  regressionPhrases: string[];
  progressLines: string[];
  regressionLines: string[];
  hasRegression: boolean;
}

export function summarizeBlueprintDiff(diff: BlueprintDiff | null | undefined, ir?: StatechartIR | null): DiffSummary | null {
  if (!diff) return null;
  const progress = Array.isArray(diff.progress) ? diff.progress : [];
  const regressions = Array.isArray(diff.regressions) ? diff.regressions : [];
  const progressPhrases = phrase(progress, PROGRESS_CATEGORY, PROGRESS_PHRASE);
  const regressionPhrases = phrase(regressions, REGRESSION_CATEGORY, REGRESSION_PHRASE);
  const line = (it: BlueprintDiffItem, table: Record<string, Category>, texts: Record<Category, string>) => {
    const where = describeDiffRef(it, ir);
    const what = texts[categoryOf(it, table)];
    return where ? `${where}：${what}` : what;
  };
  const all = [...progressPhrases, ...regressionPhrases];
  return {
    headline: all.length ? all.join(' · ') : '本次快照没有可见变化',
    progressPhrases,
    regressionPhrases,
    progressLines: progress.map((it) => line(it, PROGRESS_CATEGORY, PROGRESS_ITEM_TEXT)),
    regressionLines: regressions.map((it) => line(it, REGRESSION_CATEGORY, REGRESSION_ITEM_TEXT)),
    hasRegression: Boolean(diff.hasRegression ?? regressions.length > 0),
  };
}
