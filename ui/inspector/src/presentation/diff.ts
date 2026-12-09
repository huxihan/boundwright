/**
 * 快照对比表达层：把后端 `blueprint_diff` 的进展 / 回退条目翻译为人话摘要。
 * 例如「消除 1 处偏差 · 闭合 1 处待确认」；条目引用解析为业务名，不展示内部编号与诊断码。
 */
import type { BlueprintDiff, BlueprintDiffItem, IrStateMachine, StatechartIR } from '../types';
import { cleanModuleName, splitDisplayTitle, RELATION_KIND_HUMAN } from '../i18n/humanize';
import { isEn, tx } from '../i18n/locale';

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
  drift: (n) => (isEn() ? `Resolved ${n} ${n === 1 ? 'drift' : 'drifts'}` : `消除 ${n} 处偏差`),
  pending: (n) => (isEn() ? `Closed ${n} pending ${n === 1 ? 'item' : 'items'}` : `闭合 ${n} 处待确认`),
  plan: (n) => (isEn() ? `Realized ${n} ${n === 1 ? 'plan' : 'plans'}` : `兑现 ${n} 项规划`),
  risk: (n) => (isEn() ? `Eliminated ${n} ${n === 1 ? 'risk' : 'risks'}` : `消除 ${n} 项风险`),
  governance: (n) => (isEn() ? `Confirmed plan for ${n} ${n === 1 ? 'module' : 'modules'}` : `确认 ${n} 个模块的改造方案`),
};

const REGRESSION_PHRASE: Record<Category, (n: number) => string> = {
  drift: (n) => (isEn() ? `${n} new ${n === 1 ? 'drift' : 'drifts'}` : `新增 ${n} 处偏差`),
  pending: (n) => (isEn() ? `${n} new pending ${n === 1 ? 'item' : 'items'}` : `新增 ${n} 处待确认`),
  plan: (n) => (isEn() ? `${n} ${n === 1 ? 'plan' : 'plans'} reverted` : `退回 ${n} 项规划`),
  risk: (n) => (isEn() ? `${n} new ${n === 1 ? 'risk' : 'risks'}` : `新增 ${n} 项风险`),
  governance: (n) => (isEn() ? `Plan review needed for ${n} ${n === 1 ? 'module' : 'modules'}` : `${n} 个模块的改造方案需复核`),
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
    if (item.scope === 'counterexample') return tx(`「${sm.name}」的前置规则`, `Precondition rule of "${sm.name}"`);
    const tr = sm.transitions.find((t) => t.id === inner);
    if (!tr) return tx(`「${sm.name}」中的一条流转`, `A transition in "${sm.name}"`);
    const ev = sm.events.find((e) => e.id === tr.eventId)?.name || tx('后续动作', 'next action');
    return tx(`「${stateLabel(sm, tr.fromStateId)}」收到「${ev}」`, `"${stateLabel(sm, tr.fromStateId)}" on "${ev}"`);
  }
  if (item.scope === 'matrix' || item.scope === 'deadlock' || item.scope === 'unreachable') {
    const idx = ref.indexOf(':');
    const smId = ref.slice(0, idx);
    const rest = ref.slice(idx + 1);
    const sm = ir.stateMachines.find((m) => m.id === smId);
    if (!sm) return '';
    if (item.scope === 'matrix') {
      const [stId, evId] = rest.split('×');
      const ev = sm.events.find((e) => e.id === evId)?.name || tx('某动作', 'an action');
      return tx(`「${stateLabel(sm, stId) || '某状态'}」×「${ev}」`, `"${stateLabel(sm, stId) || 'a state'}" × "${ev}"`);
    }
    return tx(`「${stateLabel(sm, rest) || '某状态'}」`, `"${stateLabel(sm, rest) || 'a state'}"`);
  }
  if (item.scope === 'boundary') {
    const id = ref.slice(ref.indexOf(':') + 1);
    const b = ir.boundaries.find((x) => x.id === id);
    if (!b) return tx('一处跨模块交接', 'A cross-module handoff');
    const name = (mid: string) => {
      const m = ir.modules.find((x) => x.id === mid);
      return m ? cleanModuleName(m) : '';
    };
    const sep = tx('、', ', ');
    const from = (b.fromModuleIds || b.moduleIds.slice(0, 1)).map(name).filter(Boolean).join(sep);
    const to = (b.toModuleIds || b.moduleIds.slice(1)).map(name).filter(Boolean).join(sep);
    const rel = RELATION_KIND_HUMAN[b.relationKind] || tx('交接', 'handoff');
    return tx(`「${from || '模块'}」→「${to || '模块'}」的${rel}`, `"${from || 'module'}" → "${to || 'module'}" (${rel})`);
  }
  if (item.scope === 'governance') {
    const m = ir.modules.find((x) => x.id === ref);
    return m ? tx(`「${cleanModuleName(m)}」`, `"${cleanModuleName(m)}"`) : '';
  }
  if (item.scope === 'understanding') {
    if (item.kind.startsWith('rationale') || item.kind === 'doc-stale-isolated') {
      const head = ref.split(':')[0];
      if (head === 'project') return tx('项目整体设计脉络', 'Project-wide design rationale');
      const mod = ir.modules.find((x) => x.id === head || ref.includes(`-${x.id}-`));
      return mod ? tx(`「${cleanModuleName(mod)}」的设计脉络`, `Design rationale of "${cleanModuleName(mod)}"`) : tx('一处设计脉络', 'A design rationale item');
    }
    return tx('一处无主实现', 'An ownerless implementation');
  }
  return '';
}

const PROGRESS_ITEM_TEXT: Record<Category, string> = {
  get drift() { return tx('偏差已消除', 'Drift resolved'); },
  get pending() { return tx('待确认项已闭合', 'Pending item closed'); },
  get plan() { return tx('规划已实现', 'Plan realized'); },
  get risk() { return tx('风险已消除', 'Risk eliminated'); },
  get governance() { return tx('改造方案已确认', 'Governance plan confirmed'); },
};

const REGRESSION_ITEM_TEXT: Record<Category, string> = {
  get drift() { return tx('出现新的偏差', 'New drift introduced'); },
  get pending() { return tx('出现新的待确认项', 'New pending item'); },
  get plan() { return tx('规划被退回', 'Plan reverted'); },
  get risk() { return tx('出现新的风险', 'New risk introduced'); },
  get governance() { return tx('改造方案需复核', 'Governance plan needs review'); },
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
    return where ? tx(`${where}：${what}`, `${where}: ${what}`) : what;
  };
  const all = [...progressPhrases, ...regressionPhrases];
  return {
    headline: all.length ? all.join(' · ') : tx('本次快照没有可见变化', 'No visible changes in this snapshot'),
    progressPhrases,
    regressionPhrases,
    progressLines: progress.map((it) => line(it, PROGRESS_CATEGORY, PROGRESS_ITEM_TEXT)),
    regressionLines: regressions.map((it) => line(it, REGRESSION_CATEGORY, REGRESSION_ITEM_TEXT)),
    hasRegression: Boolean(diff.hasRegression ?? regressions.length > 0),
  };
}
