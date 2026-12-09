/**
 * 健康度表达层：把诊断结果归并为面向人的「正常 / 有偏差 / 待确认 / 待实现」。
 *
 * | 展示 | 来源 |
 * | --- | --- |
 * | 有偏差 | 迁移 DRIFT、边界 DRIFT、不变量反例、卡死 |
 * | 待确认 | 迁移 GAP、边界 GAP、矩阵 UNHANDLED_GAP、无主实现 |
 * | 待实现（中性） | PLAN |
 * | 正常 | VERIFIED、FORBIDDEN（防呆拦截属于正常规则） |
 */
import type { DiagnosticStatus, IrBoundary, IrMatrixCell, IrStateMachine, IrTransition, StatechartIR } from '../types';
import { isEn, tx } from '../i18n/locale';

export type HealthStatus = 'ok' | 'drift' | 'pending' | 'plan';

export interface HealthTheme {
  label: string;
  /** 连线上的短文字标签（正常不加标签）。 */
  edgeTag: string;
  stroke: string;
  /** 线型：实线 / 虚线 / 点线，与颜色一起区分健康度。 */
  dash: string;
  strokeWidth: number;
}

export const HEALTH_THEMES: Record<HealthStatus, HealthTheme> = {
  ok: {
    get label() { return tx('正常', 'Healthy'); },
    edgeTag: '',
    stroke: '#0f766e',
    dash: '',
    strokeWidth: 1.8,
  },
  drift: {
    get label() { return tx('有偏差', 'Drift'); },
    get edgeTag() { return tx('偏差', 'Drift'); },
    stroke: '#dc2626',
    dash: '9 3 2 3',
    strokeWidth: 2.9,
  },
  pending: {
    get label() { return tx('待确认', 'Pending'); },
    get edgeTag() { return tx('待确认', 'Pending'); },
    stroke: '#b45309',
    dash: '6 4',
    strokeWidth: 2.2,
  },
  plan: {
    get label() { return tx('待实现', 'Planned'); },
    get edgeTag() { return tx('待实现', 'Planned'); },
    stroke: '#64748b',
    dash: '2 4',
    strokeWidth: 1.8,
  },
};

export function formatEdgeHealthLabel(action: string, health: HealthStatus): string {
  const tag = HEALTH_THEMES[health].edgeTag;
  const trimmed = (action || '').trim();
  if (!tag) return trimmed;
  return trimmed ? `${tag} · ${trimmed}` : tag;
}

export const HEALTH_LABEL: Record<HealthStatus, string> = {
  get ok() { return HEALTH_THEMES.ok.label; },
  get drift() { return HEALTH_THEMES.drift.label; },
  get pending() { return HEALTH_THEMES.pending.label; },
  get plan() { return HEALTH_THEMES.plan.label; },
};

/** 迁移 / 边界诊断码 → 健康度。缺省诊断（尚未有证据）视为待实现规划。 */
export function healthOfDiagnostic(status: DiagnosticStatus | null | undefined): HealthStatus {
  switch (status) {
    case 'DRIFT':
      return 'drift';
    case 'GAP':
      return 'pending';
    case 'VERIFIED':
    case 'FORBIDDEN':
      return 'ok';
    case 'PLAN':
    default:
      return 'plan';
  }
}

export function healthOfTransition(tr: IrTransition): HealthStatus {
  if (tr.kind === 'forbidden') return 'ok';
  return healthOfDiagnostic(tr.diagnosticStatus);
}

export function healthOfBoundary(b: IrBoundary): HealthStatus {
  return healthOfDiagnostic(b.diagnosticStatus);
}

/** 状态 × 动作核对格：未定义的组合归入待确认，其余均为已定义规则。 */
export function healthOfMatrixCell(cell: IrMatrixCell): HealthStatus {
  return cell.result === 'UNHANDLED_GAP' ? 'pending' : 'ok';
}

export interface HealthCounts {
  drift: number;
  pending: number;
  plan: number;
}

export function emptyCounts(): HealthCounts {
  return { drift: 0, pending: 0, plan: 0 };
}

function addCount(counts: HealthCounts, h: HealthStatus, n = 1): void {
  if (h === 'drift') counts.drift += n;
  else if (h === 'pending') counts.pending += n;
  else if (h === 'plan') counts.plan += n;
}

/** 单张状态机内的健康度计数（含矩阵未定义组合、不变量反例与卡死）。 */
export function machineHealthCounts(sm: IrStateMachine): HealthCounts {
  const counts = emptyCounts();
  sm.transitions.forEach((t) => {
    if (t.entry) return;
    addCount(counts, healthOfTransition(t));
  });
  sm.matrix.forEach((row) => row.cells.forEach((cell) => addCount(counts, healthOfMatrixCell(cell))));
  counts.drift += sm.verification.violations.length + sm.verification.deadlocks.length;
  return counts;
}

export function boundaryTouchesModule(b: IrBoundary, moduleId: string): boolean {
  return (
    b.moduleIds.includes(moduleId) ||
    (b.fromModuleIds || []).includes(moduleId) ||
    (b.toModuleIds || []).includes(moduleId)
  );
}

/** 无主实现待澄清条数（每个聚类是一个待拍板项）。 */
export function orphanCountForModule(ir: StatechartIR, moduleId: string): number {
  const um = ir.understanding?.modules.find((m) => m.moduleId === moduleId);
  if (um) return um.orphanTodos.length;
  return (ir.understanding?.orphanTodos || []).filter((o) => o.moduleId === moduleId).length;
}

/** 模块级健康度计数：模块所属状态机 + 触及该模块的跨模块关系 + 无主实现。 */
export function moduleHealthCounts(ir: StatechartIR, moduleId: string): HealthCounts {
  const counts = emptyCounts();
  ir.stateMachines
    .filter((sm) => sm.moduleIds.includes(moduleId))
    .forEach((sm) => {
      const c = machineHealthCounts(sm);
      counts.drift += c.drift;
      counts.pending += c.pending;
      counts.plan += c.plan;
    });
  ir.boundaries.filter((b) => boundaryTouchesModule(b, moduleId)).forEach((b) => addCount(counts, healthOfBoundary(b)));
  counts.pending += orphanCountForModule(ir, moduleId);
  return counts;
}

/** 模块总体健康度：有偏差优先，其次待确认，否则正常（待实现不影响健康结论）。 */
export function overallHealth(counts: HealthCounts): HealthStatus {
  if (counts.drift > 0) return 'drift';
  if (counts.pending > 0) return 'pending';
  return 'ok';
}

/** 「1 处偏差 · 2 处待确认」；无问题时为「正常」。待实现不计入。 */
export function formatHealthCounts(counts: HealthCounts): string {
  const parts: string[] = [];
  if (isEn()) {
    if (counts.drift > 0) parts.push(`${counts.drift} ${counts.drift === 1 ? 'drift' : 'drifts'}`);
    if (counts.pending > 0) parts.push(`${counts.pending} pending`);
    return parts.length ? parts.join(' · ') : 'Healthy';
  }
  if (counts.drift > 0) parts.push(`${counts.drift} 处偏差`);
  if (counts.pending > 0) parts.push(`${counts.pending} 处待确认`);
  return parts.length ? parts.join(' · ') : '正常';
}

/** 健康度过滤：只看问题时保留偏差与待确认，返回需在图中可见的诊断码集合。 */
export type HealthFilter = 'all' | 'issues';

export function visibleDiagnostics(filter: HealthFilter): Set<DiagnosticStatus> {
  if (filter === 'issues') return new Set<DiagnosticStatus>(['DRIFT', 'GAP']);
  return new Set<DiagnosticStatus>(['VERIFIED', 'PLAN', 'DRIFT', 'GAP', 'FORBIDDEN']);
}
