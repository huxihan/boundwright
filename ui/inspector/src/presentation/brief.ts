/**
 * 四层简报表达层：模块 / 状态 / 连线 / 跨模块交接 → 「定位、现状与问题、硬化程度、关联动态」。
 * 所有文字经 copy 层清洗为一句话人话；源码路径只放在 codePaths 中，供「相关代码」折叠按需展开。
 */
import type {
  IrBoundary,
  IrStateMachine,
  IrTransition,
  OrphanTodo,
  StatechartIR,
  WorkbenchPayload,
  Workpack,
} from '../types';
import { cleanModuleName, RELATION_KIND_HUMAN, splitDisplayTitle } from '../i18n/humanize';
import { humanText } from './copy';
import {
  boundaryTouchesModule,
  formatHealthCounts,
  healthOfBoundary,
  healthOfTransition,
  HEALTH_LABEL,
  moduleHealthCounts,
  overallHealth,
  type HealthStatus,
} from './health';
import { moduleHardening, type HardeningInfo } from './hardening';
import { STAGE_LABEL, workpacksTouching, type WorkpackDraft } from './workpack';

export type BriefTarget =
  | { kind: 'module'; moduleId: string }
  | { kind: 'state'; machineId: string; stateId: string }
  | { kind: 'transition'; machineId: string; transitionId: string }
  | { kind: 'boundary'; boundaryId: string };

export interface BriefRelation {
  label: string;
  value: string;
}

export interface BriefActivityItem {
  name: string;
  title: string;
  stageLabel: string;
}

export interface Brief {
  target: BriefTarget;
  kicker: string;
  title: string;
  health: HealthStatus;
  healthLabel: string;
  position: { summary: string; relations: BriefRelation[] };
  status: { tone: HealthStatus; headline: string; lines: string[] };
  hardening: HardeningInfo & { moduleName: string };
  activity: { items: BriefActivityItem[]; emptyText: string };
  codePaths: string[];
  moduleId: string | null;
  machineId: string | null;
  orphanTodos: OrphanTodo[];
  drafts: WorkpackDraft[];
}

export const NO_ACTIVITY_TEXT = '暂无进行中的工作';
const MAX_LINES = 4;

interface BriefContext {
  ir: StatechartIR;
  workbench?: WorkbenchPayload | null;
  workpacks?: Workpack[] | null;
}

function moduleName(ir: StatechartIR, moduleId: string): string {
  const m = ir.modules.find((x) => x.id === moduleId);
  return m ? cleanModuleName(m) : '未命名模块';
}

function stateName(sm: IrStateMachine, stateId: string | null): string {
  if (!stateId) return '待查明去向';
  const st = sm.states.find((s) => s.id === stateId);
  return st ? splitDisplayTitle(st.name).primary : '未命名状态';
}

function eventName(sm: IrStateMachine, tr: IrTransition): string {
  const ev = tr.eventId ? sm.events.find((e) => e.id === tr.eventId) : undefined;
  return ev?.name || (tr.entry ? '初始进入' : '后续动作');
}

function joinNames(names: string[]): string {
  const uniq = Array.from(new Set(names.filter(Boolean)));
  return uniq.length ? uniq.join('、') : '';
}

function uniq<T>(items: T[]): T[] {
  return Array.from(new Set(items));
}

function activityFor(ctx: BriefContext, moduleIds: string[]): Brief['activity'] {
  const items = workpacksTouching(ctx.workpacks, moduleIds).map((wp) => ({
    name: wp.name,
    title: humanText(wp.title, 40) || wp.name,
    stageLabel: STAGE_LABEL[wp.stage],
  }));
  return { items, emptyText: NO_ACTIVITY_TEXT };
}

function hardeningFor(ctx: BriefContext, moduleId: string | null): Brief['hardening'] {
  if (!moduleId) {
    return { level: 'blackbox', label: '黑盒保护', scope: '暂不改动，作为保护边界防止被误伤', moduleName: '' };
  }
  return { ...moduleHardening(ctx.ir, moduleId, ctx.workbench), moduleName: moduleName(ctx.ir, moduleId) };
}

function transitionTarget(sm: IrStateMachine, tr: IrTransition): string {
  if (tr.kind === 'forbidden') return '直接拒绝';
  return tr.toStateId ? `进入「${stateName(sm, tr.toStateId)}」` : '去向待查明';
}

/** 单条流转的问题描述（只在偏差 / 待确认时返回）。 */
function transitionIssueLine(sm: IrStateMachine, tr: IrTransition): string | null {
  const h = healthOfTransition(tr);
  const from = stateName(sm, tr.fromStateId);
  const ev = eventName(sm, tr);
  if (h === 'drift') {
    const why = humanText(tr.conformance?.reason || tr.reasons[0] || '', 40) || '走出了偏离业务预期的路径';
    return `「${from}」收到「${ev}」${transitionTarget(sm, tr)}：${why}`;
  }
  if (h === 'pending') return `「${from}」收到「${ev}」后的去向待确认`;
  return null;
}

function codePathsOfTransition(tr: IrTransition): string[] {
  return uniq([...tr.codeUnits.flatMap((u) => u.paths), ...tr.gaps.map((g) => g.path).filter(Boolean)]);
}

function machineIssueLines(sm: IrStateMachine): string[] {
  const lines: string[] = [];
  sm.transitions.forEach((t) => {
    if (t.entry) return;
    const line = transitionIssueLine(sm, t);
    if (line) lines.push(line);
  });
  sm.verification.violations.forEach((v) => {
    lines.push(`未满足前置规则即可进入「${stateName(sm, v.targetStateId)}」`);
  });
  sm.verification.deadlocks.forEach((d) => {
    lines.push(`进入「${stateName(sm, d.stateId)}」后缺少离开路径`);
  });
  return lines;
}

function boundaryIssueLine(ir: StatechartIR, b: IrBoundary, selfId?: string): string | null {
  const h = healthOfBoundary(b);
  if (h !== 'drift' && h !== 'pending') return null;
  const others = b.moduleIds.filter((m) => m !== selfId);
  const otherName = others.length ? joinNames(others.map((m) => moduleName(ir, m))) : '外部模块';
  const rel = RELATION_KIND_HUMAN[b.relationKind] || '协作';
  if (h === 'drift') {
    const why = humanText(b.reasons[0] || '', 36);
    return `与「${otherName}」之间的${rel}越界${why ? `：${why}` : ''}`;
  }
  return `与「${otherName}」之间的${rel}约定待确认`;
}

function draftsForModule(ctx: BriefContext, moduleId: string, drift: number, pending: number, hardening: HardeningInfo): WorkpackDraft[] {
  const name = moduleName(ctx.ir, moduleId);
  const drafts: WorkpackDraft[] = [];
  if (drift > 0 || pending > 0) {
    drafts.push({
      title: drift > 0 ? `修复「${name}」的流转偏差` : `厘清「${name}」的待确认项`,
      kind: 'fix',
      origin: { moduleIds: [moduleId], refs: [], summary: `${name}：${formatHealthCounts({ drift, pending, plan: 0 })}` },
      actionLabel: '转为修复工作包',
    });
  }
  if (hardening.level !== 'locked') {
    drafts.push({
      title: `固化「${name}」的业务规则`,
      kind: 'harden',
      origin: { moduleIds: [moduleId], refs: [], summary: `${name} 当前为「${hardening.label}」，补齐测试锁定规则` },
      actionLabel: '发起模块硬化',
    });
  }
  drafts.push({
    title: `「${name}」新功能`,
    kind: 'feature',
    origin: { moduleIds: [moduleId], refs: [], summary: `在 ${name} 内新增功能` },
    actionLabel: '发起新功能',
  });
  return drafts;
}

function moduleBrief(ctx: BriefContext, target: Extract<BriefTarget, { kind: 'module' }>): Brief | null {
  const { ir } = ctx;
  const mod = ir.modules.find((m) => m.id === target.moduleId);
  if (!mod) return null;
  const um = ir.understanding?.modules.find((m) => m.moduleId === mod.id);
  const counts = moduleHealthCounts(ir, mod.id);
  const health = overallHealth(counts);
  const relations: BriefRelation[] = [];
  const handoffs = ir.boundaries.filter((b) => b.kind === 'relation');
  const upstream = joinNames(
    handoffs
      .filter((b) => (b.toModuleIds || []).includes(mod.id))
      .flatMap((b) => (b.fromModuleIds || []).filter((m) => m !== mod.id).map((m) => moduleName(ir, m))),
  );
  const downstream = joinNames(
    handoffs
      .filter((b) => (b.fromModuleIds || []).includes(mod.id))
      .flatMap((b) => (b.toModuleIds || []).filter((m) => m !== mod.id).map((m) => moduleName(ir, m))),
  );
  const objects = joinNames(
    (ir.sharedObjects || []).filter((o) => o.moduleIds.includes(mod.id)).map((o) => humanText(o.name, 20)),
  );
  if (upstream) relations.push({ label: '上游', value: upstream });
  if (downstream) relations.push({ label: '下游', value: downstream });
  if (objects) relations.push({ label: '交接对象', value: objects });

  const machines = ir.stateMachines.filter((sm) => sm.moduleIds.includes(mod.id));
  const lines: string[] = [];
  if (mod.ready) {
    machines.forEach((sm) => lines.push(...machineIssueLines(sm)));
    ir.boundaries.filter((b) => boundaryTouchesModule(b, mod.id)).forEach((b) => {
      const line = boundaryIssueLine(ir, b, mod.id);
      if (line) lines.push(line);
    });
    const unhandled = machines.reduce(
      (acc, sm) => acc + sm.matrix.reduce((a, row) => a + row.cells.filter((c) => c.result === 'UNHANDLED_GAP').length, 0),
      0,
    );
    if (unhandled > 0) lines.push(`${unhandled} 种「状态 × 动作」组合尚未定义处理方式`);
    const orphanCount = um?.orphanTodos.length || 0;
    if (orphanCount > 0) lines.push(`${orphanCount} 处代码未挂靠已知需求，需要拍板`);
  }
  if (!lines.length) {
    lines.push(mod.ready ? '业务规则运行正常' : '暂未展开内部细节');
    if (counts.plan > 0) lines.push(`另有 ${counts.plan} 项规划待实现`);
  }
  const hardening = hardeningFor(ctx, mod.id);
  const codePaths = uniq([
    ...mod.ownership.owned.flatMap((u) => u.paths),
    ...(um?.implementations || []).flatMap((im) => im.paths),
  ]);
  return {
    target,
    kicker: '模块',
    title: cleanModuleName(mod),
    health,
    healthLabel: HEALTH_LABEL[health],
    position: { summary: humanText(um?.purpose || mod.purpose) || '职责待补充', relations },
    status: { tone: health, headline: formatHealthCounts(counts), lines: lines.slice(0, MAX_LINES) },
    hardening,
    activity: activityFor(ctx, [mod.id]),
    codePaths,
    moduleId: mod.id,
    machineId: machines[0]?.id || null,
    orphanTodos: mod.ready ? um?.orphanTodos || [] : [],
    drafts: mod.ready ? draftsForModule(ctx, mod.id, counts.drift, counts.pending, hardening) : [],
  };
}

function transitionBrief(ctx: BriefContext, target: Extract<BriefTarget, { kind: 'transition' }>): Brief | null {
  const { ir } = ctx;
  const sm = ir.stateMachines.find((m) => m.id === target.machineId);
  const tr = sm?.transitions.find((t) => t.id === target.transitionId);
  if (!sm || !tr) return null;
  const health = healthOfTransition(tr);
  const from = stateName(sm, tr.fromStateId);
  const ev = eventName(sm, tr);
  const primaryModule = sm.moduleIds[0] || null;
  const claim = humanText(tr.claims[0]?.statement || '', 50);
  const summary = `「${from}」收到「${ev}」后${transitionTarget(sm, tr)}`;
  const lines: string[] = [];
  if (health === 'drift') {
    lines.push(`触发：在「${from}」收到「${ev}」时`);
    lines.push(`后果：${humanText(tr.conformance?.reason || tr.reasons[0] || '', 50) || '走出了偏离业务预期的路径'}`);
  } else if (health === 'pending') {
    lines.push('该情况发生后的处理结果尚未查清，图中如实留白');
    tr.gaps.slice(0, 2).forEach((g) => {
      const t = humanText(g.reason, 50);
      if (t) lines.push(t);
    });
  } else if (health === 'plan') {
    lines.push('已确认的目标设计，代码尚未实现');
  } else if (tr.kind === 'forbidden') {
    lines.push('业务规则明确拒绝该操作');
  } else {
    lines.push('现状代码与业务预期一致');
  }
  tr.guards.forEach((g) => {
    const t = humanText(g.text, 40);
    if (t && /[\u4e00-\u9fa5]/.test(t)) lines.push(`前置条件：${t}`);
  });
  const refs = [`${sm.id}#${tr.id}`];
  const drafts: WorkpackDraft[] = [];
  if (health === 'drift' || health === 'pending') {
    drafts.push({
      title: health === 'drift' ? `修复「${ev}」流转偏差` : `查明「${from}」收到「${ev}」后的去向`,
      kind: 'fix',
      origin: { moduleIds: [...sm.moduleIds], refs, summary: lines.find((l) => l.startsWith('后果')) || summary },
      actionLabel: '转为修复工作包',
    });
  } else if (health === 'plan') {
    drafts.push({
      title: `实现「${ev}」流转`,
      kind: 'feature',
      origin: { moduleIds: [...sm.moduleIds], refs, summary },
      actionLabel: '发起新功能',
    });
  }
  return {
    target,
    kicker: '流转',
    title: ev,
    health,
    healthLabel: HEALTH_LABEL[health],
    position: {
      summary: claim || summary,
      relations: [
        ...(claim ? [{ label: '流转', value: summary }] : []),
        { label: '所属流程', value: humanText(sm.name, 30) || '业务流程' },
      ],
    },
    status: { tone: health, headline: HEALTH_LABEL[health], lines: lines.slice(0, MAX_LINES) },
    hardening: hardeningFor(ctx, primaryModule),
    activity: activityFor(ctx, sm.moduleIds),
    codePaths: codePathsOfTransition(tr),
    moduleId: primaryModule,
    machineId: sm.id,
    orphanTodos: [],
    drafts,
  };
}

function stateBrief(ctx: BriefContext, target: Extract<BriefTarget, { kind: 'state' }>): Brief | null {
  const { ir } = ctx;
  const sm = ir.stateMachines.find((m) => m.id === target.machineId);
  if (!sm) return null;
  const isGap = target.stateId.startsWith('gap:');
  const st = sm.states.find((s) => s.id === target.stateId);
  if (!st && !isGap) return null;
  const primaryModule = sm.moduleIds[0] || null;
  const name = isGap ? '待查明去向' : stateName(sm, target.stateId);
  const out = isGap
    ? sm.transitions.filter((t) => `gap:${t.id}` === target.stateId)
    : sm.transitions.filter((t) => t.fromStateId === target.stateId && !t.entry);
  const issues = out.map((t) => transitionIssueLine(sm, t)).filter((x): x is string => Boolean(x));
  sm.verification.deadlocks
    .filter((d) => d.stateId === target.stateId)
    .forEach(() => issues.push(`进入「${name}」后缺少离开路径`));
  const healths = out.map(healthOfTransition);
  const health: HealthStatus =
    issues.length && (healths.includes('drift') || sm.verification.deadlocks.some((d) => d.stateId === target.stateId))
      ? 'drift'
      : healths.includes('pending') || isGap
        ? 'pending'
        : 'ok';
  const lines = issues.length
    ? issues
    : [st?.kind === 'terminal' ? '流程在此结束，不再向后流转' : `可执行 ${out.length} 种动作，处理方式均已定义`];
  const parent = st?.parentStateId ? stateName(sm, st.parentStateId) : '';
  const codePaths = uniq(out.flatMap(codePathsOfTransition));
  return {
    target,
    kicker: '状态',
    title: name,
    health,
    healthLabel: HEALTH_LABEL[health],
    position: {
      summary: isGap ? '该分支之后的处理结果尚未查清' : `「${humanText(sm.name, 30) || '业务流程'}」中的一个阶段`,
      relations: parent ? [{ label: '所在阶段组', value: parent }] : [],
    },
    status: { tone: health, headline: HEALTH_LABEL[health], lines: lines.slice(0, MAX_LINES) },
    hardening: hardeningFor(ctx, primaryModule),
    activity: activityFor(ctx, sm.moduleIds),
    codePaths,
    moduleId: primaryModule,
    machineId: sm.id,
    orphanTodos: [],
    drafts:
      health === 'drift' || health === 'pending'
        ? [
            {
              title: `修复「${name}」阶段的流转问题`,
              kind: 'fix',
              origin: { moduleIds: [...sm.moduleIds], refs: [`${sm.id}:${target.stateId}`], summary: lines[0] },
              actionLabel: '转为修复工作包',
            },
          ]
        : [],
  };
}

function boundaryBrief(ctx: BriefContext, target: Extract<BriefTarget, { kind: 'boundary' }>): Brief | null {
  const { ir } = ctx;
  const b = ir.boundaries.find((x) => x.id === target.boundaryId);
  if (!b) return null;
  const health = healthOfBoundary(b);
  const fromIds = b.fromModuleIds?.length ? b.fromModuleIds : b.moduleIds.slice(0, 1);
  const toIds = b.toModuleIds?.length ? b.toModuleIds : b.moduleIds.slice(1);
  const fromName = joinNames(fromIds.map((m) => moduleName(ir, m))) || humanText(b.fromName, 20);
  const toName = joinNames(toIds.map((m) => moduleName(ir, m))) || humanText(b.toName, 20);
  const rel = RELATION_KIND_HUMAN[b.relationKind] || '协作';
  const lines: string[] = [];
  if (health === 'drift') {
    lines.push(`越界：${humanText(b.reasons[0] || '', 50) || '存在未约定的跨模块直接访问'}`);
  } else if (health === 'pending') {
    lines.push('双方的交接约定尚未查清');
  } else if (health === 'plan') {
    lines.push('交接约定已确认，代码尚未实现');
  } else {
    lines.push('双方交接符合约定');
  }
  b.claims.slice(0, 2).forEach((c) => {
    const t = humanText(c.statement, 50);
    if (t) lines.push(t);
  });
  const primary = fromIds[0] || b.moduleIds[0] || null;
  return {
    target,
    kicker: '跨模块交接',
    title: `${fromName} → ${toName}`,
    health,
    healthLabel: HEALTH_LABEL[health],
    position: {
      summary: `${fromName}与${toName}之间的${rel}`,
      relations: b.roles
        .slice(0, 3)
        .map((r) => ({ label: moduleName(ir, r.moduleId), value: humanText(r.role, 36) }))
        .filter((r) => r.value),
    },
    status: { tone: health, headline: HEALTH_LABEL[health], lines: lines.slice(0, MAX_LINES) },
    hardening: hardeningFor(ctx, primary),
    activity: activityFor(ctx, b.moduleIds),
    codePaths: uniq(b.paths || []),
    moduleId: primary,
    machineId: null,
    orphanTodos: [],
    drafts:
      health === 'drift' || health === 'pending'
        ? [
            {
              title: `修复「${fromName}」与「${toName}」的${rel}越界`,
              kind: 'fix',
              origin: { moduleIds: [...b.moduleIds], refs: [`${b.kind}:${b.id}`], summary: lines[0] },
              actionLabel: '转为修复工作包',
            },
          ]
        : [],
  };
}

export function buildBrief(ctx: BriefContext, target: BriefTarget | null): Brief | null {
  if (!target) return null;
  switch (target.kind) {
    case 'module':
      return moduleBrief(ctx, target);
    case 'transition':
      return transitionBrief(ctx, target);
    case 'state':
      return stateBrief(ctx, target);
    case 'boundary':
      return boundaryBrief(ctx, target);
    default:
      return null;
  }
}

/** 把简报中所有对人可见的文字摊平（测试零自证用）。 */
export function briefVisibleTexts(brief: Brief): string[] {
  return [
    brief.kicker,
    brief.title,
    brief.healthLabel,
    brief.position.summary,
    ...brief.position.relations.flatMap((r) => [r.label, r.value]),
    brief.status.headline,
    ...brief.status.lines,
    brief.hardening.label,
    brief.hardening.scope,
    ...(brief.hardening.guardNote ? [brief.hardening.guardNote] : []),
    ...brief.activity.items.flatMap((i) => [i.title, i.stageLabel]),
    brief.activity.emptyText,
    ...brief.drafts.flatMap((d) => [d.title, d.actionLabel]),
  ];
}
