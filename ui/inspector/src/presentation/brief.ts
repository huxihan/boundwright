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
import { isEn, tx } from '../i18n/locale';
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
  return m ? cleanModuleName(m) : tx('未命名模块', 'Unnamed module');
}

function stateName(sm: IrStateMachine, stateId: string | null): string {
  if (!stateId) return tx('待查明去向', 'Unknown outcome');
  const st = sm.states.find((s) => s.id === stateId);
  return st ? splitDisplayTitle(st.name).primary : tx('未命名状态', 'Unnamed state');
}

function eventName(sm: IrStateMachine, tr: IrTransition): string {
  const ev = tr.eventId ? sm.events.find((e) => e.id === tr.eventId) : undefined;
  return ev?.name || (tr.entry ? tx('初始进入', 'Initial entry') : tx('后续动作', 'Next action'));
}

function joinNames(names: string[]): string {
  const uniq = Array.from(new Set(names.filter(Boolean)));
  return uniq.length ? uniq.join(tx('、', ', ')) : '';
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
  return { items, emptyText: tx(NO_ACTIVITY_TEXT, 'No active workpacks') };
}

function hardeningFor(ctx: BriefContext, moduleId: string | null): Brief['hardening'] {
  if (!moduleId) {
    return {
      level: 'blackbox',
      label: tx('黑盒保护', 'Black-Box Protected'),
      scope: tx('暂不改动，作为保护边界防止被误伤', 'Protected as a read-only boundary to prevent accidental edits.'),
      moduleName: '',
    };
  }
  const groupRepo = ctx.workbench?.groupOverview?.repos.find((r) => r.id === moduleId);
  if (groupRepo) {
    return groupRepo.hasBlueprint
      ? {
          level: 'locked',
          label:
            groupRepo.moduleCount > 0
              ? tx(`已建图 · ${groupRepo.moduleCount} 模块`, `Mapped · ${groupRepo.moduleCount} ${groupRepo.moduleCount === 1 ? 'module' : 'modules'}`)
              : tx('已建图', 'Mapped'),
          scope: tx(
            '该子仓已生成独立蓝图，点击「进入仓库蓝图」可直接切换查看',
            'This sub-repo has its own blueprint. Click "Open Repo Blueprint" to inspect it.',
          ),
          moduleName: groupRepo.name,
        }
      : {
          level: 'blackbox',
          label: tx('待建图', 'Not Mapped'),
          scope: tx(
            '该子仓尚未生成蓝图，可在上方批量范围中勾选或进入该仓扫描',
            'This sub-repo has no blueprint yet. Select it in the batch scope above or open it to scan.',
          ),
          moduleName: groupRepo.name,
        };
  }
  if (ctx.ir.model.modelId === 'uninitialized-bootstrap') {
    return {
      level: 'blackbox',
      label: tx('待建图', 'Not Mapped'),
      scope: tx(
        '当前仓库尚未生成蓝图快照，勾选扫描范围即可批量生成首份蓝图',
        'No blueprint snapshot yet. Select modules to scan and generate your first blueprint.',
      ),
      moduleName: moduleName(ctx.ir, moduleId),
    };
  }
  return { ...moduleHardening(ctx.ir, moduleId, ctx.workbench), moduleName: moduleName(ctx.ir, moduleId) };
}

function transitionTarget(sm: IrStateMachine, tr: IrTransition): string {
  if (tr.kind === 'forbidden') return tx('直接拒绝', 'is rejected');
  return tr.toStateId
    ? tx(`进入「${stateName(sm, tr.toStateId)}」`, `transitions to "${stateName(sm, tr.toStateId)}"`)
    : tx('去向待查明', 'has an unknown outcome');
}

/** 单条流转的问题描述（只在偏差 / 待确认时返回）。 */
function transitionIssueLine(sm: IrStateMachine, tr: IrTransition): string | null {
  const h = healthOfTransition(tr);
  const from = stateName(sm, tr.fromStateId);
  const ev = eventName(sm, tr);
  if (h === 'drift') {
    const why = humanText(tr.conformance?.reason || tr.reasons[0] || '', 40) || tx('走出了偏离业务预期的路径', 'diverges from confirmed business intent');
    return tx(`「${from}」收到「${ev}」${transitionTarget(sm, tr)}：${why}`, `"${from}" on "${ev}" ${transitionTarget(sm, tr)}: ${why}`);
  }
  if (h === 'pending') return tx(`「${from}」收到「${ev}」后的去向待确认`, `Outcome after "${from}" receives "${ev}" is unconfirmed`);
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
    lines.push(tx(`未满足前置规则即可进入「${stateName(sm, v.targetStateId)}」`, `Can enter "${stateName(sm, v.targetStateId)}" without meeting preconditions`));
  });
  sm.verification.deadlocks.forEach((d) => {
    lines.push(tx(`进入「${stateName(sm, d.stateId)}」后缺少离开路径`, `No exit transition after entering "${stateName(sm, d.stateId)}"`));
  });
  return lines;
}

function boundaryIssueLine(ir: StatechartIR, b: IrBoundary, selfId?: string): string | null {
  const h = healthOfBoundary(b);
  if (h !== 'drift' && h !== 'pending') return null;
  const others = b.moduleIds.filter((m) => m !== selfId);
  const otherName = others.length ? joinNames(others.map((m) => moduleName(ir, m))) : tx('外部模块', 'external module');
  const rel = RELATION_KIND_HUMAN[b.relationKind] || tx('协作', 'interaction');
  if (h === 'drift') {
    const why = humanText(b.reasons[0] || '', 36);
    return tx(`与「${otherName}」之间的${rel}越界${why ? `：${why}` : ''}`, `${rel} violation with "${otherName}"${why ? `: ${why}` : ''}`);
  }
  return tx(`与「${otherName}」之间的${rel}约定待确认`, `${rel} contract with "${otherName}" pending confirmation`);
}

function draftsForModule(ctx: BriefContext, moduleId: string, drift: number, pending: number, hardening: HardeningInfo): WorkpackDraft[] {
  const name = moduleName(ctx.ir, moduleId);
  const drafts: WorkpackDraft[] = [];
  if (drift > 0 || pending > 0) {
    drafts.push({
      title: drift > 0 ? tx(`修复「${name}」的流转偏差`, `Fix transition drift in "${name}"`) : tx(`厘清「${name}」的待确认项`, `Clarify pending items in "${name}"`),
      kind: 'fix',
      origin: { moduleIds: [moduleId], refs: [], summary: tx(`${name}：${formatHealthCounts({ drift, pending, plan: 0 })}`, `${name}: ${formatHealthCounts({ drift, pending, plan: 0 })}`) },
      actionLabel: tx('转为修复工作包', 'Create Fix Workpack'),
    });
  }
  if (hardening.level !== 'locked') {
    drafts.push({
      title: tx(`固化「${name}」的业务规则`, `Harden business rules in "${name}"`),
      kind: 'harden',
      origin: { moduleIds: [moduleId], refs: [], summary: tx(`${name} 当前为「${hardening.label}」，补齐测试锁定规则`, `${name} is currently "${hardening.label}"; add tests to lock its rules.`) },
      actionLabel: tx('发起模块硬化', 'Harden Module'),
    });
  }
  drafts.push({
    title: tx(`「${name}」新功能`, `New feature in "${name}"`),
    kind: 'feature',
    origin: { moduleIds: [moduleId], refs: [], summary: tx(`在 ${name} 内新增功能`, `Add new feature in ${name}`) },
    actionLabel: tx('发起新功能', 'New Feature'),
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
  if (upstream) relations.push({ label: tx('上游', 'Upstream'), value: upstream });
  if (downstream) relations.push({ label: tx('下游', 'Downstream'), value: downstream });
  if (objects) relations.push({ label: tx('交接对象', 'Shared objects'), value: objects });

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
    if (unhandled > 0) {
      lines.push(
        isEn()
          ? `${unhandled} "State × Action" ${unhandled === 1 ? 'combination is' : 'combinations are'} not yet defined`
          : `${unhandled} 种「状态 × 动作」组合尚未定义处理方式`,
      );
    }
    const orphanCount = um?.orphanTodos.length || 0;
    if (orphanCount > 0) {
      lines.push(
        isEn()
          ? `${orphanCount} code ${orphanCount === 1 ? 'unit is' : 'units are'} not anchored to any known requirement and need review`
          : `${orphanCount} 处代码未挂靠已知需求，需要拍板`,
      );
    }
  }
  if (!lines.length) {
    lines.push(
      mod.ready
        ? tx('业务规则运行正常', 'Business rules are healthy')
        : tx('暂未展开内部细节', 'Internal details not yet expanded'),
    );
    if (counts.plan > 0) {
      lines.push(
        isEn()
          ? `${counts.plan} planned ${counts.plan === 1 ? 'item' : 'items'} awaiting implementation`
          : `另有 ${counts.plan} 项规划待实现`,
      );
    }
  }
  const hardening = hardeningFor(ctx, mod.id);
  const codePaths = uniq([
    ...mod.ownership.owned.flatMap((u) => u.paths),
    ...(um?.implementations || []).flatMap((im) => im.paths),
  ]);
  return {
    target,
    kicker: tx('模块', 'Module'),
    title: cleanModuleName(mod),
    health,
    healthLabel: HEALTH_LABEL[health],
    position: { summary: humanText(um?.purpose || mod.purpose) || tx('职责待补充', 'Responsibility pending documentation'), relations },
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
  const summary = tx(`「${from}」收到「${ev}」后${transitionTarget(sm, tr)}`, `"${from}" on "${ev}" ${transitionTarget(sm, tr)}`);
  const lines: string[] = [];
  if (health === 'drift') {
    lines.push(tx(`触发：在「${from}」收到「${ev}」时`, `Trigger: when "${from}" receives "${ev}"`));
    lines.push(
      tx(
        `后果：${humanText(tr.conformance?.reason || tr.reasons[0] || '', 50) || '走出了偏离业务预期的路径'}`,
        `Impact: ${humanText(tr.conformance?.reason || tr.reasons[0] || '', 50) || 'diverges from confirmed business intent'}`,
      ),
    );
  } else if (health === 'pending') {
    lines.push(tx('该情况发生后的处理结果尚未查清，图中如实留白', 'Outcome for this case is unverified and left explicitly open.'));
    tr.gaps.slice(0, 2).forEach((g) => {
      const t = humanText(g.reason, 50);
      if (t) lines.push(t);
    });
  } else if (health === 'plan') {
    lines.push(tx('已确认的目标设计，代码尚未实现', 'Confirmed target design not yet implemented in code.'));
  } else if (tr.kind === 'forbidden') {
    lines.push(tx('业务规则明确拒绝该操作', 'Business rules explicitly forbid this action.'));
  } else {
    lines.push(tx('现状代码与业务预期一致', 'Current code matches business intent.'));
  }
  tr.guards.forEach((g) => {
    const t = humanText(g.text, 40);
    if (t && (/[\u4e00-\u9fa5]/.test(t) || isEn())) lines.push(tx(`前置条件：${t}`, `Guard: ${t}`));
  });
  const refs = [`${sm.id}#${tr.id}`];
  const drafts: WorkpackDraft[] = [];
  if (health === 'drift' || health === 'pending') {
    drafts.push({
      title:
        health === 'drift'
          ? tx(`修复「${ev}」流转偏差`, `Fix drift on "${ev}" transition`)
          : tx(`查明「${from}」收到「${ev}」后的去向`, `Clarify outcome after "${from}" receives "${ev}"`),
      kind: 'fix',
      origin: { moduleIds: [...sm.moduleIds], refs, summary: lines.find((l) => l.startsWith('后果') || l.startsWith('Impact:')) || summary },
      actionLabel: tx('转为修复工作包', 'Create Fix Workpack'),
    });
  } else if (health === 'plan') {
    drafts.push({
      title: tx(`实现「${ev}」流转`, `Implement "${ev}" transition`),
      kind: 'feature',
      origin: { moduleIds: [...sm.moduleIds], refs, summary },
      actionLabel: tx('发起新功能', 'New Feature'),
    });
  }
  return {
    target,
    kicker: tx('流转', 'Transition'),
    title: ev,
    health,
    healthLabel: HEALTH_LABEL[health],
    position: {
      summary: claim || summary,
      relations: [
        ...(claim ? [{ label: tx('流转', 'Transition'), value: summary }] : []),
        { label: tx('所属流程', 'Workflow'), value: humanText(sm.name, 30) || tx('业务流程', 'Business flow') },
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
  const name = isGap ? tx('待查明去向', 'Unknown outcome') : stateName(sm, target.stateId);
  const out = isGap
    ? sm.transitions.filter((t) => `gap:${t.id}` === target.stateId)
    : sm.transitions.filter((t) => t.fromStateId === target.stateId && !t.entry);
  const issues = out.map((t) => transitionIssueLine(sm, t)).filter((x): x is string => Boolean(x));
  sm.verification.deadlocks
    .filter((d) => d.stateId === target.stateId)
    .forEach(() => issues.push(tx(`进入「${name}」后缺少离开路径`, `No exit transition after entering "${name}"`)));
  const healths = out.map(healthOfTransition);
  const health: HealthStatus =
    issues.length && (healths.includes('drift') || sm.verification.deadlocks.some((d) => d.stateId === target.stateId))
      ? 'drift'
      : healths.includes('pending') || isGap
        ? 'pending'
        : 'ok';
  const lines = issues.length
    ? issues
    : [
        st?.kind === 'terminal'
          ? tx('流程在此结束，不再向后流转', 'Terminal state — workflow ends here.')
          : tx(`可执行 ${out.length} 种动作，处理方式均已定义`, `${out.length} ${out.length === 1 ? 'action' : 'actions'} available, all handled.`),
      ];
  const parent = st?.parentStateId ? stateName(sm, st.parentStateId) : '';
  const codePaths = uniq(out.flatMap(codePathsOfTransition));
  return {
    target,
    kicker: tx('状态', 'State'),
    title: name,
    health,
    healthLabel: HEALTH_LABEL[health],
    position: {
      summary: isGap
        ? tx('该分支之后的处理结果尚未查清', 'Outcome after this branch is not yet verified.')
        : tx(`「${humanText(sm.name, 30) || '业务流程'}」中的一个阶段`, `A stage in "${humanText(sm.name, 30) || 'Business flow'}"`),
      relations: parent ? [{ label: tx('所在阶段组', 'Parent stage'), value: parent }] : [],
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
              title: tx(`修复「${name}」阶段的流转问题`, `Fix transition issues in "${name}"`),
              kind: 'fix',
              origin: { moduleIds: [...sm.moduleIds], refs: [`${sm.id}:${target.stateId}`], summary: lines[0] },
              actionLabel: tx('转为修复工作包', 'Create Fix Workpack'),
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
  const rel = RELATION_KIND_HUMAN[b.relationKind] || tx('协作', 'interaction');
  const lines: string[] = [];
  if (health === 'drift') {
    lines.push(tx(`越界：${humanText(b.reasons[0] || '', 50) || '存在未约定的跨模块直接访问'}`, `Violation: ${humanText(b.reasons[0] || '', 50) || 'uncontracted cross-module access'}`));
  } else if (health === 'pending') {
    lines.push(tx('双方的交接约定尚未查清', 'Handoff contract between these modules is not yet verified.'));
  } else if (health === 'plan') {
    lines.push(tx('交接约定已确认，代码尚未实现', 'Handoff contract confirmed; implementation pending.'));
  } else {
    lines.push(tx('双方交接符合约定', 'Cross-module handoff matches contract.'));
  }
  b.claims.slice(0, 2).forEach((c) => {
    const t = humanText(c.statement, 50);
    if (t) lines.push(t);
  });
  const primary = fromIds[0] || b.moduleIds[0] || null;
  return {
    target,
    kicker: tx('跨模块交接', 'Cross-Module Handoff'),
    title: `${fromName} → ${toName}`,
    health,
    healthLabel: HEALTH_LABEL[health],
    position: {
      summary: tx(`${fromName}与${toName}之间的${rel}`, `${rel} between ${fromName} and ${toName}`),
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
              title: tx(`修复「${fromName}」与「${toName}」的${rel}越界`, `Fix ${rel} violation between "${fromName}" and "${toName}"`),
              kind: 'fix',
              origin: { moduleIds: [...b.moduleIds], refs: [`${b.kind}:${b.id}`], summary: lines[0] },
              actionLabel: tx('转为修复工作包', 'Create Fix Workpack'),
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
