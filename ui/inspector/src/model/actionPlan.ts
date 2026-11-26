import type {
  GovItem,
  IrBoundary,
  IrModule,
  IrStateMachine,
  SpotlightIssue,
  StatechartIR,
} from '../types';
import {
  cleanModuleName,
  GOVERNANCE_HUMAN_MAP,
  humanizeGovAdvice,
  humanizeInlineCodeRefs,
  RELATION_KIND_HUMAN,
  SMELL_HUMAN_TITLES,
  splitDisplayTitle,
} from '../i18n/humanize';

export type GovernanceTier = 'L0' | 'L1' | 'L2' | 'L3';

export interface DiscoverableIssue {
  id: string;
  moduleId: string;
  moduleName: string;
  machineId?: string;
  machineName?: string;
  category: 'drift' | 'smell' | 'gap';
  badge: string;
  title: string;
  summary: string;
  impact: string;
  flowSteps?: string[];
  assertions: string[];
  codePaths: string[];
  evidenceRefs: string[];
  spotlight?: SpotlightIssue;
  linkedSolutionIds: string[];
}

export interface GuardrailZoneItem {
  label: string;
  modeBadge: string;
  description: string;
  paths: string[];
}

export interface ModuleGuardrails {
  moduleId: string;
  moduleName: string;
  recordedLevel: GovernanceTier;
  recordedStatus: 'draft' | 'approved' | 'deferred' | 'needs-review';
  ownerNote: string;
  allowedPaths: string[];
  entangledPaths: string[];
  sproutRequired: boolean;
  sproutRule: string;
  ratchetSummary: string;
  invariantRules: string[];
  protectedZones: GuardrailZoneItem[];
}

export interface SolutionOption {
  id: string;
  group: 'refactor' | 'guardrail' | 'investigation';
  groupTitle: string;
  moduleId: string;
  moduleName: string;
  badge: string;
  title: string;
  rationale: string;
  taskText: string;
  targetPaths: string[];
  defaultChecked: boolean;
  minTier?: GovernanceTier;
}

const TIER_RANK: Record<GovernanceTier, number> = { L0: 0, L1: 1, L2: 2, L3: 3 };

function dedupeStrings(items: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of items) {
    const t = raw.trim();
    if (!t || seen.has(t)) continue;
    seen.add(t);
    out.push(t);
  }
  return out;
}

function formatPathScopeBrief(paths: string[]): string {
  if (paths.length === 0) return '';
  const shortNames = paths.map((p) => p.split('/').pop() || p);
  if (shortNames.length <= 2) {
    return `（定位：\`${shortNames.join('`、`')}\`）`;
  }
  return `（涉及 \`${shortNames[0]}\`、\`${shortNames[1]}\` 等 ${shortNames.length} 个模块内文件）`;
}

export function buildDiscoverableIssues(
  ir: StatechartIR,
  scopeModuleId: string | null,
  engineerMode: boolean,
): DiscoverableIssue[] {
  const issues: DiscoverableIssue[] = [];
  const modMap = new Map(ir.modules.map((m) => [m.id, m]));
  const targetModules = scopeModuleId
    ? ir.modules.filter((m) => m.id === scopeModuleId)
    : ir.modules;
  const targetModSet = new Set(targetModules.map((m) => m.id));

  // 1. Statechart DRIFT violations & transitions
  for (const sm of ir.stateMachines) {
    const primaryModId = sm.moduleIds.find((id) => targetModSet.has(id));
    if (!primaryModId) continue;
    const mod = modMap.get(primaryModId)!;
    const modName = cleanModuleName(mod);
    const stateMap = new Map(sm.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
    const eventMap = new Map(sm.events.map((e) => [e.id, e.name]));
    const trMap = new Map(sm.transitions.map((t) => [t.id, t]));
    const coveredDriftTrIds = new Set<string>();

    sm.verification.violations.forEach((v, idx) => {
      const nodeSet = new Set<string>();
      const edgeSet = new Set<string>();
      let driftEdgeId: string | undefined;
      const stepLabels: string[] = [];

      v.shortestCounterexample.forEach((step, sIdx) => {
        nodeSet.add(step.fromStateId);
        nodeSet.add(step.toStateId);
        if (sIdx === 0) {
          stepLabels.push(stateMap.get(step.fromStateId) || step.fromStateId);
        }
        const evName = step.eventId ? eventMap.get(step.eventId) || step.eventId : '';
        const dstName = stateMap.get(step.toStateId) || step.toStateId;
        stepLabels.push(evName ? `经「${evName}」→ ${dstName}` : `进入 ${dstName}`);

        step.transitionIds.forEach((tid) => {
          edgeSet.add(tid);
          const tr = trMap.get(tid);
          if (tr?.diagnosticStatus === 'DRIFT') {
            driftEdgeId = tid;
            coveredDriftTrIds.add(tid);
          }
          const fromSt = tr ? sm.states.find((s) => s.id === tr.fromStateId) : undefined;
          if (fromSt?.parentStateId) nodeSet.add(fromSt.parentStateId);
          const toSt = tr?.toStateId ? sm.states.find((s) => s.id === tr.toStateId) : undefined;
          if (toSt?.parentStateId) nodeSet.add(toSt.parentStateId);
        });
      });

      const driftTr = driftEdgeId ? trMap.get(driftEdgeId) : undefined;
      const targetName = stateMap.get(v.targetStateId) || v.targetStateId;
      const rawReason =
        driftTr?.conformance?.reason ||
        `现有代码绕过了必经前置校验，直接进入了「${targetName}」状态`;
      const summary = humanizeInlineCodeRefs(rawReason, engineerMode);
      const codePaths = dedupeStrings(
        (driftTr?.codeUnits || []).flatMap((u) => u.paths),
      );
      const assertions = dedupeStrings(
        (driftTr?.claims || []).map((c) => c.statement),
      );
      const solId = driftEdgeId
        ? `sol-drift-${sm.id}-${driftEdgeId}`
        : `sol-violation-${sm.id}-${v.invariantId}`;

      const spot: SpotlightIssue = {
        id: `spot-violation-${sm.id}-${idx}`,
        severity: 'drift',
        badge: '实现偏差路径',
        title: `未满足前置条件即进入「${targetName}」`,
        detail: summary,
        nodeIds: [...nodeSet],
        edgeIds: [...edgeSet],
        focusTransitionId: driftEdgeId || v.transitionIds[v.transitionIds.length - 1],
      };

      issues.push({
        id: `issue-violation-${sm.id}-${v.invariantId}`,
        moduleId: primaryModId,
        moduleName: modName,
        machineId: sm.id,
        machineName: sm.name,
        category: 'drift',
        badge: '实现偏差',
        title: `未满足前置规则即进入「${targetName}」`,
        summary,
        impact: `会导致业务状态被错误标记为「${targetName}」，破坏上下游数据一致性与必守业务守卫。`,
        flowSteps: stepLabels,
        assertions,
        codePaths,
        evidenceRefs: driftTr?.evidenceRefs || [],
        spotlight: spot,
        linkedSolutionIds: [solId],
      });
    });

    // Standalone DRIFT transitions not already covered by an invariant counterexample
    sm.transitions
      .filter((t) => !t.entry && t.diagnosticStatus === 'DRIFT' && !coveredDriftTrIds.has(t.id))
      .forEach((t) => {
        const srcName = stateMap.get(t.fromStateId) || t.fromStateId;
        const dstName = t.toStateId ? stateMap.get(t.toStateId) || t.toStateId : '未知状态';
        const evName = (t.eventId && eventMap.get(t.eventId)) || t.eventId || '内部流转';
        const rawReason =
          t.conformance?.reason || t.reasons.join('；') || '现有代码路径偏离已确认的业务规则';
        const summary = humanizeInlineCodeRefs(rawReason, engineerMode);
        const nodeSet = new Set<string>([t.fromStateId, ...(t.toStateId ? [t.toStateId] : [])]);
        const fromSt = sm.states.find((s) => s.id === t.fromStateId);
        if (fromSt?.parentStateId) nodeSet.add(fromSt.parentStateId);

        issues.push({
          id: `issue-drift-tr-${sm.id}-${t.id}`,
          moduleId: primaryModId,
          moduleName: modName,
          machineId: sm.id,
          machineName: sm.name,
          category: 'drift',
          badge: '实现偏差',
          title: `「${srcName}」触发「${evName}」错误流向「${dstName}」`,
          summary,
          impact: '现有分支行为与确认后的目标状态规则不一致，需在改造中收口修正。',
          flowSteps: [srcName, `经「${evName}」→ ${dstName}`],
          assertions: dedupeStrings(t.claims.map((c) => c.statement)),
          codePaths: dedupeStrings(t.codeUnits.flatMap((u) => u.paths)),
          evidenceRefs: t.evidenceRefs,
          spotlight: {
            id: `spot-drift-${sm.id}-${t.id}`,
            severity: 'drift',
            badge: '实现偏差',
            title: `「${srcName}」→「${dstName}」`,
            detail: summary,
            nodeIds: [...nodeSet],
            edgeIds: [t.id],
            focusTransitionId: t.id,
          },
          linkedSolutionIds: [`sol-drift-${sm.id}-${t.id}`],
        });
      });
  }

  // 2. Cross-module DRIFT boundaries
  ir.boundaries
    .filter(
      (b) =>
        b.diagnosticStatus === 'DRIFT' &&
        b.moduleIds.some((mid) => targetModSet.has(mid)),
    )
    .forEach((b) => {
      const primaryModId = b.moduleIds.find((mid) => targetModSet.has(mid)) || b.moduleIds[0];
      const mod = modMap.get(primaryModId);
      const modName = mod ? cleanModuleName(mod) : primaryModId;
      const relHuman = RELATION_KIND_HUMAN[b.relationKind] || b.relationKind;
      const summary = humanizeInlineCodeRefs(b.reasons.join('；'), engineerMode);
      issues.push({
        id: `issue-boundary-drift-${b.id}`,
        moduleId: primaryModId,
        moduleName: modName,
        category: 'drift',
        badge: '跨模块越界',
        title: `${b.fromName} → ${b.toName}（${relHuman}越界）`,
        summary,
        impact: '跨模块直接穿透数据边界或反向依赖，修改一处极易隐式破坏邻接模块。',
        assertions: dedupeStrings(b.claims.map((c) => c.statement)),
        codePaths: b.paths || [],
        evidenceRefs: b.evidenceRefs,
        linkedSolutionIds: [`sol-bdrift-${b.id}`],
      });
    });

  // 3. Architecture Smells
  for (const mod of targetModules) {
    const modName = cleanModuleName(mod);
    for (const s of mod.smells) {
      const smellTitle = SMELL_HUMAN_TITLES[s.kind] || '代码结构耦合隐患';
      issues.push({
        id: `issue-smell-${mod.id}-${s.id}`,
        moduleId: mod.id,
        moduleName: modName,
        category: 'smell',
        badge: '结构痛点',
        title: smellTitle,
        summary: humanizeInlineCodeRefs(s.description, engineerMode),
        impact:
          s.heavyDependencies.length > 0
            ? `核心业务判断与外部重依赖（${s.heavyDependencies.join('、')}）直接绑死，导致难以编写独立快速的自动测试，后续改码易引入回归。`
            : '状态标记分散或职责交织，后续叠加新需求时极易遗漏分支校验。',
        assertions: [],
        codePaths: dedupeStrings(s.locations.map((l) => l.path)),
        evidenceRefs: [],
        linkedSolutionIds: [`sol-gov-${mod.id}`],
      });
    }
  }

  // 4. GAP transitions & Unhandled Matrix Cells & Deadlocks
  for (const sm of ir.stateMachines) {
    const primaryModId = sm.moduleIds.find((id) => targetModSet.has(id));
    if (!primaryModId) continue;
    const mod = modMap.get(primaryModId)!;
    const modName = cleanModuleName(mod);
    const stateMap = new Map(sm.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
    const eventMap = new Map(sm.events.map((e) => [e.id, e.name]));

    sm.transitions
      .filter((t) => !t.entry && t.kind === 'allowed' && t.diagnosticStatus === 'GAP')
      .forEach((t) => {
        const srcName = stateMap.get(t.fromStateId) || t.fromStateId;
        const evName = (t.eventId && eventMap.get(t.eventId)) || t.eventId || '后续动作';
        const gapNodeId = t.toStateId || `gap:${t.id}`;
        const nodeSet = new Set<string>([t.fromStateId, gapNodeId]);
        const stObj = sm.states.find((s) => s.id === t.fromStateId);
        if (stObj?.parentStateId) nodeSet.add(stObj.parentStateId);

        const gapReason =
          t.gaps.map((g) => g.reason).join('；') ||
          t.reasons.join('；') ||
          '当前已读代码与文档尚未覆盖该分支去向，如实留白待核实。';

        issues.push({
          id: `issue-gap-${sm.id}-${t.id}`,
          moduleId: primaryModId,
          moduleName: modName,
          machineId: sm.id,
          machineName: sm.name,
          category: 'gap',
          badge: '待查明去向',
          title: `「${srcName}」触发「${evName}」后的流转结果待确认`,
          summary: humanizeInlineCodeRefs(gapReason, engineerMode),
          impact: '在未核清真实恢复或兜底去向前，涉及该分支的需求变更将被前置拦截，避免盲目猜测编码。',
          flowSteps: [srcName, `触发「${evName}」→ ❓ 待查明去向`],
          assertions: dedupeStrings(t.claims.map((c) => c.statement)),
          codePaths: dedupeStrings(t.gaps.map((g) => g.path).filter(Boolean)),
          evidenceRefs: t.evidenceRefs,
          spotlight: {
            id: `spot-gap-${sm.id}-${t.id}`,
            severity: 'gap',
            badge: '待查明去向',
            title: `「${srcName}」触发「${evName}」`,
            detail: gapReason,
            nodeIds: [...nodeSet],
            edgeIds: [t.id],
            focusTransitionId: t.id,
          },
          linkedSolutionIds: [`sol-gap-${sm.id}-${t.id}`],
        });
      });

    // Group UNHANDLED_GAP cells by event so it reads cleanly
    const unhandledByEvent = new Map<string, string[]>();
    for (const row of sm.matrix) {
      for (const cell of row.cells) {
        if (cell.result === 'UNHANDLED_GAP') {
          const arr = unhandledByEvent.get(cell.eventId) || [];
          arr.push(stateMap.get(row.stateId) || row.stateId);
          unhandledByEvent.set(cell.eventId, arr);
        }
      }
    }
    for (const [evId, stateNames] of unhandledByEvent.entries()) {
      const evName = eventMap.get(evId) || evId;
      issues.push({
        id: `issue-unhandled-${sm.id}-${evId}`,
        moduleId: primaryModId,
        moduleName: modName,
        machineId: sm.id,
        machineName: sm.name,
        category: 'gap',
        badge: '未定义边界',
        title: `处于「${stateNames.join(' / ')}」时若收到「${evName}」缺少处理约定`,
        summary: `完备性核对发现：当流程正处于「${stateNames.join('、')}」阶段时，若并发或重复触发「${evName}」，当前既无允许流转也无明确拦截规则。`,
        impact: '高并发或网络重试场景下可能出现重复执行或状态竞态，建议明确补齐幂等保持或拒绝策略。',
        assertions: [],
        codePaths: [],
        evidenceRefs: [],
        linkedSolutionIds: [`sol-unhandled-${sm.id}-${evId}`],
      });
    }

    sm.verification.deadlocks.forEach((d) => {
      const sName = stateMap.get(d.stateId) || d.stateId;
      issues.push({
        id: `issue-deadlock-${sm.id}-${d.stateId}`,
        moduleId: primaryModId,
        moduleName: modName,
        machineId: sm.id,
        machineName: sm.name,
        category: 'drift',
        badge: '卡死风险',
        title: `进入非结束状态「${sName}」后缺少离开路径`,
        summary: d.reason,
        impact: '业务实体一旦落入该状态将无法继续流转或正常完结。',
        assertions: [],
        codePaths: [],
        evidenceRefs: [],
        spotlight: {
          id: `spot-deadlock-${sm.id}-${d.stateId}`,
          severity: 'warning',
          badge: '卡死风险',
          title: `「${sName}」缺少出边`,
          detail: d.reason,
          nodeIds: [d.stateId],
          edgeIds: [],
        },
        linkedSolutionIds: [`sol-deadlock-${sm.id}-${d.stateId}`],
      });
    });
  }

  return issues;
}

export function buildModuleGuardrails(
  ir: StatechartIR,
  moduleId: string,
  effectiveTier: GovernanceTier,
): ModuleGuardrails | null {
  const mod = ir.modules.find((m) => m.id === moduleId);
  if (!mod) return null;
  const gm = ir.governance.modules.find((g) => g.moduleId === moduleId);
  const recordedLevel: GovernanceTier = gm?.decision.level || gm?.recommendedLevel || 'L0';
  const recordedStatus = gm?.decision.status || 'draft';

  const allowedPaths = dedupeStrings(mod.ownership.owned.flatMap((u) => u.paths));
  const entangledPaths = dedupeStrings(mod.ownership.entangledDrift.flatMap((u) => u.paths));
  const smellCoupledPaths = dedupeStrings(mod.smells.flatMap((s) => s.locations.map((l) => l.path)));

  const sproutRequired = effectiveTier === 'L1' || entangledPaths.length > 0;
  const sproutRule =
    effectiveTier === 'L0'
      ? '本模块当前划为暂缓保护区，不安排主动重构；若其他模块迭代不得顺手改写本模块内部实现。'
      : sproutRequired
        ? '新增业务需求或分支须编写为独立的零 IO 纯函数/小单元（Sprout），仅在原入口单行调用接入，严禁向复杂老函数继续内联堆砌 if/else。'
        : effectiveTier === 'L2'
          ? '允许在本模块专属代码白名单内原位抽出零 IO 核心状态判断纯函数，外层接口与数据库事务框架保持稳定不动。'
          : '将业务规则与状态核心独立为纯模块，所有外部接口与旧入口统一收口调用该纯核，禁止任何旁路直改状态字段。';

  const moduleGovItems = ir.governance.items.filter((it) =>
    it.targetScope.moduleIds.includes(moduleId),
  );
  const ratchetCount = moduleGovItems.reduce((acc, it) => acc + it.ratchetPolicy.baseline, 0);
  const ratchetSummary =
    moduleGovItems.length > 0
      ? `存量已知问题（共 ${ratchetCount} 处基线定位）已冻结豁免，不强制一次性推倒重写；但新提交代码执行「只降不升」棘轮门禁——零新增越界直写、零新增未声明状态分支。`
      : '当前模块无存量违规豁免包袱，新增代码直接按目标状态表与模块边界门禁准入。';

  // Invariants across this module's state machines
  const machines = ir.stateMachines.filter((sm) => sm.moduleIds.includes(moduleId));
  const invariantRules: string[] = [];
  for (const sm of machines) {
    const stateMap = new Map(sm.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
    for (const inv of sm.invariants) {
      const targetName = stateMap.get(inv.targetStateId) || inv.targetStateId;
      invariantRules.push(
        `【${sm.name}】进入「${targetName}」前必须满足前置校验守卫，严禁新代码绕过守卫直接落库赋值。`,
      );
    }
    if (TIER_RANK[effectiveTier] >= 2) {
      const cellCount = sm.matrix.reduce((acc, r) => acc + r.cells.length, 0);
      invariantRules.push(
        `【${sm.name}】配套毫秒级表驱动自动测试覆盖全部 ${cellCount} 个「状态 × 动作」组合格，新代码合并前须零回退通过。`,
      );
    }
  }
  if (invariantRules.length === 0 && smellCoupledPaths.length > 0) {
    invariantRules.push('新增或调整业务规则时，保持核心判断可脱离数据库与网络独立单测验证。');
  }

  // Protected adjacent zones
  const protectedZones: GuardrailZoneItem[] = [];
  const relatedBounds = ir.boundaries.filter((b) => b.moduleIds.includes(moduleId));
  const adjModuleIds = new Set<string>();
  relatedBounds.forEach((b) => {
    b.moduleIds.forEach((mid) => {
      if (mid !== moduleId) adjModuleIds.add(mid);
    });
  });
  (ir.sharedObjects || []).forEach((so) => {
    if (so.moduleIds.includes(moduleId)) {
      so.moduleIds.forEach((mid) => {
        if (mid !== moduleId) adjModuleIds.add(mid);
      });
    }
  });

  for (const adjId of adjModuleIds) {
    const adjMod = ir.modules.find((m) => m.id === adjId);
    if (!adjMod) continue;
    const adjGm = ir.governance.modules.find((g) => g.moduleId === adjId);
    const adjLvl = adjGm?.decision.level || adjGm?.recommendedLevel || 'L0';
    const isBlackBox = !adjMod.ready || adjLvl === 'L0' || adjGm?.decision.status === 'deferred';
    const adjPaths = dedupeStrings(adjMod.ownership.owned.flatMap((u) => u.paths));
    protectedZones.push({
      label: `邻接模块 · ${cleanModuleName(adjMod)}`,
      modeBadge: isBlackBox ? '黑盒保护禁区' : '仅走公开接口',
      description: isBlackBox
        ? '暂不改动的保护边界模块：本模块单点改造时严禁顺手触碰其代码与数据表，同时它也不会阻塞本模块独立推进。'
        : '已定界邻接模块：跨模块协作只能调用既有公开交接接口，禁止越权直写对方内部存储。',
      paths: adjPaths,
    });
  }

  // Unaligned handoffs warning in protected zones
  relatedBounds
    .filter((b) => b.kind === 'relation' && (!b.aligned || b.diagnosticStatus === 'GAP' || b.diagnosticStatus === 'PLAN'))
    .forEach((b) => {
      const relHuman = RELATION_KIND_HUMAN[b.relationKind] || b.relationKind;
      protectedZones.push({
        label: `跨模块交接 · ${b.fromName} → ${b.toName}`,
        modeBadge: b.aligned ? '规划待落地' : '未对齐禁改交接',
        description: b.aligned
          ? `跨模块${relHuman}契约尚处于规划阶段，调整交接载荷须双边同步验收。`
          : `该跨模块${relHuman}边界尚未经双边模块对齐确认；在补齐对齐前，禁止单方面修改交接协议。`,
        paths: [],
      });
    });

  (ir.ownership?.sharedInfra || []).forEach((infra) => {
    protectedZones.push({
      label: `公共技术底座 · ${infra.name}`,
      modeBadge: '单向调用保护',
      description: '业务模块可单向调用公共基础设施，严禁在公共底座中反向引用或硬编码具体业务模块逻辑。',
      paths: infra.paths,
    });
  });

  return {
    moduleId,
    moduleName: cleanModuleName(mod),
    recordedLevel,
    recordedStatus,
    ownerNote: gm?.decision.reason || '',
    allowedPaths,
    entangledPaths: entangledPaths.length > 0 ? entangledPaths : (effectiveTier === 'L1' ? smellCoupledPaths : []),
    sproutRequired,
    sproutRule,
    ratchetSummary,
    invariantRules,
    protectedZones,
  };
}

export function buildSolutionOptions(
  ir: StatechartIR,
  scopeModuleId: string | null,
  tierOverrides: Record<string, GovernanceTier>,
): SolutionOption[] {
  const options: SolutionOption[] = [];
  const targetModules = scopeModuleId
    ? ir.modules.filter((m) => m.id === scopeModuleId)
    : ir.modules.filter((m) => m.ready);

  for (const mod of targetModules) {
    const modName = cleanModuleName(mod);
    const gm = ir.governance.modules.find((g) => g.moduleId === mod.id);
    const defaultTier: GovernanceTier = gm?.decision.level || gm?.recommendedLevel || 'L0';
    const tier: GovernanceTier = tierOverrides[mod.id] || defaultTier;
    const rank = TIER_RANK[tier];
    const modPrefix = scopeModuleId ? '' : `【${modName}】`;

    if (!mod.ready || rank === 0) {
      options.push({
        id: `sol-freeze-${mod.id}`,
        group: 'guardrail',
        groupTitle: '新代码控制约束与边界保护',
        moduleId: mod.id,
        moduleName: modName,
        badge: '保护禁区',
        title: `${modPrefix}将「${modName}」登记为黑盒保护边界，暂缓内部存量改造`,
        rationale: '当前不投入重构成本，通过边界禁区规则防止其他模块迭代时误伤本模块。',
        taskText: `将模块「${modName}」（\`${mod.id}\`）纳入黑盒保护禁区，在变更门禁中禁止其他模块越界修改其专属路径或未对齐交接接口。`,
        targetPaths: dedupeStrings(mod.ownership.owned.flatMap((u) => u.paths)),
        defaultChecked: true,
      });
      continue;
    }

    const machines = ir.stateMachines.filter((sm) => sm.moduleIds.includes(mod.id));

    // 1. Specific DRIFT fixes
    for (const sm of machines) {
      const stateMap = new Map(sm.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
      const eventMap = new Map(sm.events.map((e) => [e.id, e.name]));

      sm.transitions
        .filter((t) => !t.entry && t.diagnosticStatus === 'DRIFT')
        .forEach((t) => {
          const srcName = stateMap.get(t.fromStateId) || t.fromStateId;
          const dstName = t.toStateId ? stateMap.get(t.toStateId) || t.toStateId : '目标状态';
          const evName = (t.eventId && eventMap.get(t.eventId)) || t.eventId || '异常分支';
          const paths = dedupeStrings(t.codeUnits.flatMap((u) => u.paths));
          const pathHint = formatPathScopeBrief(paths);

          options.push({
            id: `sol-drift-${sm.id}-${t.id}`,
            group: 'refactor',
            groupTitle: '偏差修复与代码库渐进改造',
            moduleId: mod.id,
            moduleName: modName,
            badge: '偏差修复',
            title: `${modPrefix}修复「${evName}」绕过前置规则直入「${dstName}」的实现偏差`,
            rationale:
              rank >= 2
                ? `收口「${srcName} → ${dstName}」存量越界分支，严格补齐前置守卫校验，消除最短不变量反例。`
                : '当前选择「老代码不动」挡位：默认先冻结存量偏差，若本期确需修复该业务 Bug 可勾选此项单点收口。',
            taskText: `修复【${sm.name}】中「${srcName}」触发「${evName}」错误进入「${dstName}」的实现偏差，补齐前置守卫校验并通过反例回归验证${pathHint}。`,
            targetPaths: paths,
            defaultChecked: rank >= 2,
          });
        });

      // PLAN transitions implementation
      const planTransitions = sm.transitions.filter(
        (t) => !t.entry && t.kind === 'allowed' && t.diagnosticStatus === 'PLAN',
      );
      if (planTransitions.length > 0) {
        const planDesc = planTransitions
          .map((t) => {
            const ev = (t.eventId && eventMap.get(t.eventId)) || t.eventId || '动作';
            const dst = t.toStateId ? stateMap.get(t.toStateId) || t.toStateId : '目标态';
            return `「${ev} → ${dst}」`;
          })
          .join('、');
        const paths = dedupeStrings(mod.ownership.owned.flatMap((u) => u.paths));
        options.push({
          id: `sol-plan-${sm.id}`,
          group: 'refactor',
          groupTitle: '偏差修复与代码库渐进改造',
          moduleId: mod.id,
          moduleName: modName,
          badge: '规划落地',
          title: `${modPrefix}落地【${sm.name}】已确认的 ${planTransitions.length} 项待实现规划流转`,
          rationale: `将设计已确认但现状尚未实现的流转分支（${planDesc}）按新代码规范接入。`,
          taskText: `在【${sm.name}】中按纯函数状态入口实现已确认的目标规划分支：${planDesc}，并同步将对应诊断状态转为 VERIFIED。`,
          targetPaths: paths,
          defaultChecked: rank >= 2,
        });
      }
    }

    // Cross-module boundary DRIFT fixes
    ir.boundaries
      .filter((b) => b.diagnosticStatus === 'DRIFT' && b.moduleIds.includes(mod.id))
      .forEach((b) => {
        const relHuman = RELATION_KIND_HUMAN[b.relationKind] || b.relationKind;
        options.push({
          id: `sol-bdrift-${b.id}`,
          group: 'refactor',
          groupTitle: '偏差修复与代码库渐进改造',
          moduleId: mod.id,
          moduleName: modName,
          badge: '边界解耦',
          title: `${modPrefix}收口「${b.fromName} → ${b.toName}」的跨模块${relHuman}越界`,
          rationale: '改为调用目标模块公开交接接口或领域事件，停止直接读写他方内部存储。',
          taskText: `在「${b.fromName}」与「${b.toName}」之间建立公开交接适配入口，替换存量跨模块越权${relHuman}调用。`,
          targetPaths: b.paths || [],
          defaultChecked: rank >= 2,
        });
      });

    // Governance pattern refactoring (deduplicated per pattern for this module)
    const modGovItems: GovItem[] = ir.governance.items.filter((it) =>
      it.targetScope.moduleIds.includes(mod.id),
    );
    const seenPatterns = new Set<string>();
    const uniqueGovItems = modGovItems.filter((it) => {
      if (seenPatterns.has(it.pattern)) return false;
      seenPatterns.add(it.pattern);
      return true;
    });

    if (uniqueGovItems.length > 0) {
      const tierCard = GOVERNANCE_HUMAN_MAP[tier];
      const patternTitles = uniqueGovItems
        .map((it) => humanizeGovAdvice(it.pattern, it.patternName, it.pavedRoad, false).title)
        .join(' + ');
      const scopePaths = dedupeStrings(uniqueGovItems.flatMap((it) => it.targetScope.paths));
      const pathNote = formatPathScopeBrief(scopePaths);

      const actionDetail =
        tier === 'L1'
          ? '保持现有复杂函数不动，建立旁路独立纯函数扩展点（Sprout），后续新增业务分支一律独立编写并单行挂载'
          : tier === 'L2'
            ? uniqueGovItems.map((it) => it.levels.L2.action).join('；')
            : uniqueGovItems.map((it) => it.levels.L3.action).join('；');

      options.push({
        id: `sol-gov-${mod.id}`,
        group: 'refactor',
        groupTitle: '偏差修复与代码库渐进改造',
        moduleId: mod.id,
        moduleName: modName,
        badge: tierCard.tagline,
        title: `${modPrefix}执行代码库改造：${tierCard.title}（${patternTitles}）`,
        rationale: actionDetail,
        taskText: `按「${tierCard.title}」改造模块「${modName}」：${actionDetail}${pathNote}。`,
        targetPaths: scopePaths,
        defaultChecked: true,
      });
    }

    // 2. New-code guardrails & automated matrix tests
    if (machines.length > 0 && rank >= 2) {
      const totalCells = machines.reduce(
        (acc, sm) => acc + sm.matrix.reduce((s, r) => s + r.cells.length, 0),
        0,
      );
      const smNames = machines.map((sm) => sm.name).join('、');
      options.push({
        id: `sol-matrix-test-${mod.id}`,
        group: 'guardrail',
        groupTitle: '新代码控制约束与边界保护',
        moduleId: mod.id,
        moduleName: modName,
        badge: '自动化门禁',
        title: `${modPrefix}生成毫秒级「状态 × 动作」表驱动单测（覆盖 ${totalCells} 个流转组合）`,
        rationale: `针对 ${smNames} 建立零外部依赖的表驱动测试，自动锁死必守前置守卫与防呆拦截规则。`,
        taskText: `为模块「${modName}」（${smNames}）编写表驱动状态矩阵单测（共 ${totalCells} 个状态×动作格与必守不变量断言），接入本地与 CI 必过门禁。`,
        targetPaths: dedupeStrings(mod.ownership.owned.flatMap((u) => u.paths)),
        defaultChecked: true,
      });
    }

    options.push({
      id: `sol-guardrail-${mod.id}`,
      group: 'guardrail',
      groupTitle: '新代码控制约束与边界保护',
      moduleId: mod.id,
      moduleName: modName,
      badge: '新代码约束',
      title: `${modPrefix}启用新代码准入约束（修改白名单 + 存量棘轮只降不升 + 邻接保护禁区）`,
      rationale:
        '约束人工与 AI 后续改码范围：只准在本模块白名单内落盘、禁止向耦合老函数硬塞分支、严禁触碰邻接保护区。',
      taskText: `落盘模块「${modName}」的新代码控制约束：限定修改白名单范围，冻结存量豁免棘轮基线（只降不升），对新需求启用独立纯单元扩展与邻接模块黑盒保护校验。`,
      targetPaths: dedupeStrings(mod.ownership.owned.flatMap((u) => u.paths)),
      defaultChecked: true,
    });

    // 3. GAP & Unhandled boundary investigations
    for (const sm of machines) {
      const stateMap = new Map(sm.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
      const eventMap = new Map(sm.events.map((e) => [e.id, e.name]));

      sm.transitions
        .filter((t) => !t.entry && t.kind === 'allowed' && t.diagnosticStatus === 'GAP')
        .forEach((t) => {
          const srcName = stateMap.get(t.fromStateId) || t.fromStateId;
          const evName = (t.eventId && eventMap.get(t.eventId)) || t.eventId || '后续动作';
          options.push({
            id: `sol-gap-${sm.id}-${t.id}`,
            group: 'investigation',
            groupTitle: '待查缺口补齐与跨模块对齐',
            moduleId: mod.id,
            moduleName: modName,
            badge: '缺口补查',
            title: `${modPrefix}核实「${srcName}」触发「${evName}」后的业务去向并闭合留白`,
            rationale: '补读客户端重试、运维配置或与业务负责人确认真实去向，解除该分支上的变更前置阻塞。',
            taskText: `补查并确认【${sm.name}】中「${srcName}」在「${evName}」发生后的目标状态与补偿策略，更新理解模型闭合 GAP 留白。`,
            targetPaths: dedupeStrings(t.gaps.map((g) => g.path).filter(Boolean)),
            defaultChecked: true,
          });
        });

      const unhandledByEvent = new Map<string, string[]>();
      for (const row of sm.matrix) {
        for (const cell of row.cells) {
          if (cell.result === 'UNHANDLED_GAP') {
            const arr = unhandledByEvent.get(cell.eventId) || [];
            arr.push(stateMap.get(row.stateId) || row.stateId);
            unhandledByEvent.set(cell.eventId, arr);
          }
        }
      }
      for (const [evId, stateNames] of unhandledByEvent.entries()) {
        const evName = eventMap.get(evId) || evId;
        options.push({
          id: `sol-unhandled-${sm.id}-${evId}`,
          group: 'investigation',
          groupTitle: '待查缺口补齐与跨模块对齐',
          moduleId: mod.id,
          moduleName: modName,
          badge: '边界补齐',
          title: `${modPrefix}明确「${stateNames.join(' / ')}」阶段收到「${evName}」时的幂等或拒绝规则`,
          rationale: '消除状态×动作完备性核对中的未定义盲区，防止并发重入导致重复副作用。',
          taskText: `明确【${sm.name}】处于「${stateNames.join('、')}」子阶段时收到「${evName}」的处理约定（幂等保持或显式拦截），闭合完备性矩阵未定义格。`,
          targetPaths: dedupeStrings(mod.ownership.owned.flatMap((u) => u.paths)),
          defaultChecked: true,
        });
      }
    }
  }

  return options;
}

export interface CompiledTaskGroup {
  index: number;
  key: SolutionOption['group'];
  title: string;
  tasks: Array<{
    code: string;
    solutionId: string;
    moduleName: string;
    badge: string;
    title: string;
    rationale: string;
    text: string;
    targetPaths: string[];
    done: boolean;
  }>;
}

export function compileActionChecklist(
  projectTitle: string,
  scopeLabel: string,
  guardrails: ModuleGuardrails | null,
  activeSolutions: SolutionOption[],
  completedTaskIds: Set<string>,
): { groups: CompiledTaskGroup[]; markdown: string; totalCount: number; doneCount: number } {
  const orderedGroups: Array<{ key: SolutionOption['group']; title: string }> = [
    { key: 'refactor', title: '问题修复与代码结构收口' },
    { key: 'guardrail', title: '新代码准入与单测门禁' },
    { key: 'investigation', title: '待核实业务留白与边界对齐' },
  ];

  const groups: CompiledTaskGroup[] = [];
  let gIdx = 0;
  let totalCount = 0;
  let doneCount = 0;

  for (const og of orderedGroups) {
    const list = activeSolutions.filter((s) => s.group === og.key);
    if (list.length === 0) continue;
    gIdx += 1;
    const tasks = list.map((s, tIdx) => {
      const done = completedTaskIds.has(s.id);
      totalCount += 1;
      if (done) doneCount += 1;
      return {
        code: `${gIdx}.${tIdx + 1}`,
        solutionId: s.id,
        moduleName: s.moduleName,
        badge: s.badge,
        title: s.title,
        rationale: s.rationale,
        text: s.taskText,
        targetPaths: s.targetPaths,
        done,
      };
    });
    groups.push({ index: gIdx, key: og.key, title: og.title, tasks });
  }

  const lines: string[] = [
    `# 推进待办清单 — ${scopeLabel}（${projectTitle}）`,
    '',
  ];

  if (guardrails) {
    const tierTitle = GOVERNANCE_HUMAN_MAP[guardrails.recordedLevel].title;
    lines.push('## 代码修改边界与新代码准则');
    lines.push('');
    lines.push(`- **改造策略**：${tierTitle}`);
    if (guardrails.allowedPaths.length > 0) {
      lines.push(`- **可修改范围**：\`${guardrails.allowedPaths.join('`、`')}\``);
    }
    lines.push(`- **新代码要求**：${guardrails.sproutRule}`);
    lines.push(`- **防劣化底线**：${guardrails.ratchetSummary}`);
    if (guardrails.protectedZones.length > 0) {
      const zoneSummary = guardrails.protectedZones
        .map((z) => `${z.label}（${z.modeBadge}）`)
        .join('；');
      lines.push(`- **保护禁区**：${zoneSummary}`);
    }
    lines.push('');
  }

  if (groups.length === 0) {
    lines.push('_当前暂无纳入本期的推进项。_');
  } else {
    for (const grp of groups) {
      lines.push(`## ${grp.index}. ${grp.title}`);
      lines.push('');
      for (const t of grp.tasks) {
        lines.push(`- [${t.done ? 'x' : ' '}] ${t.text}`);
      }
      lines.push('');
    }
  }

  return {
    groups,
    markdown: lines.join('\n').trimEnd() + '\n',
    totalCount,
    doneCount,
  };
}
