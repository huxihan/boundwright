import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import communityIrJson from './fixtures/community-ir.sample.json';
import sampleDiffJson from './fixtures/blueprint-diff.sample.json';
import type {
  BlueprintDiff,
  IrBoundary,
  IrMatrixCell,
  IrStateMachine,
  IrTransition,
  StatechartIR,
  Workpack,
} from '../src/types';
import {
  formatHealthCounts,
  healthOfBoundary,
  healthOfDiagnostic,
  healthOfMatrixCell,
  healthOfTransition,
  HEALTH_THEMES,
  machineHealthCounts,
  moduleHealthCounts,
  overallHealth,
  visibleDiagnostics,
} from '../src/presentation/health';
import {
  deriveHardening,
  HARDENING_LABEL,
  HARDENING_SCOPE,
  moduleHardening,
  SHELL_RISK_SCOPE,
} from '../src/presentation/hardening';
import {
  confirmableGate,
  gateActionLabel,
  missingRedBeforeGreen,
  offlineCreateCommand,
  RED_BEFORE_GREEN_BLOCKER,
  SINGLE_GATE_ACTION_LABEL,
  stageStatusText,
  stageSteps,
  triggeredGuardsOf,
} from '../src/presentation/workpack';
import { containsMachineText, humanText, oneSentence, stripCodeRefs, stripInternalIds, stripSelfProof } from '../src/presentation/copy';
import { briefVisibleTexts, buildBrief, NO_ACTIVITY_TEXT } from '../src/presentation/brief';
import { summarizeBlueprintDiff } from '../src/presentation/diff';
import {
  computeFlowImpact,
  computeSystemImpact,
  impactOriginFromModule,
  impactOriginFromState,
  impactOriginFromWorkpack,
} from '../src/presentation/impact';
import {
  buildModuleRationaleStrip,
  buildPanoramaGuide,
  computeGuideFocus,
  guideVisibleTexts,
  MISSING_RATIONALE_PROMPT,
  stripVisibleTexts,
  toGuideLayerView,
} from '../src/presentation/guide';

const communityIr = communityIrJson as unknown as StatechartIR;
const sampleDiff = sampleDiffJson as unknown as BlueprintDiff;

describe('6.1 presentation/health 健康度映射与模块计数', () => {
  it('覆盖映射表全部诊断来源：正常 / 有偏差 / 待确认 / 待实现', () => {
    assert.equal(healthOfDiagnostic('VERIFIED'), 'ok');
    assert.equal(healthOfDiagnostic('FORBIDDEN'), 'ok');
    assert.equal(healthOfDiagnostic('DRIFT'), 'drift');
    assert.equal(healthOfDiagnostic('GAP'), 'pending');
    assert.equal(healthOfDiagnostic('PLAN'), 'plan');
    assert.equal(healthOfDiagnostic(null), 'plan');

    // forbidden kind 即便 diagnosticStatus 为空也属于已确认的正常防呆规则
    const forbTr = { kind: 'forbidden', diagnosticStatus: null } as unknown as IrTransition;
    assert.equal(healthOfTransition(forbTr), 'ok');

    // 边界 DRIFT / GAP / PLAN / VERIFIED
    assert.equal(healthOfBoundary({ diagnosticStatus: 'DRIFT' } as IrBoundary), 'drift');
    assert.equal(healthOfBoundary({ diagnosticStatus: 'GAP' } as IrBoundary), 'pending');
    assert.equal(healthOfBoundary({ diagnosticStatus: 'PLAN' } as IrBoundary), 'plan');
    assert.equal(healthOfBoundary({ diagnosticStatus: 'VERIFIED' } as IrBoundary), 'ok');

    // 矩阵未定义组合 -> 待确认；其余结果 -> 正常
    assert.equal(healthOfMatrixCell({ result: 'UNHANDLED_GAP' } as IrMatrixCell), 'pending');
    assert.equal(healthOfMatrixCell({ result: 'TRANSITION' } as IrMatrixCell), 'ok');
    assert.equal(healthOfMatrixCell({ result: 'FORBIDDEN' } as IrMatrixCell), 'ok');
    assert.equal(healthOfMatrixCell({ result: 'NOT_APPLICABLE' } as IrMatrixCell), 'ok');
  });

  it('连线主题同时以文字标签与线型区分健康度（不单靠颜色）', () => {
    assert.equal(HEALTH_THEMES.drift.edgeTag, '偏差');
    assert.equal(HEALTH_THEMES.pending.edgeTag, '待确认');
    assert.notEqual(HEALTH_THEMES.pending.dash, '');
    assert.equal(HEALTH_THEMES.plan.edgeTag, '待实现');
    assert.notEqual(HEALTH_THEMES.plan.dash, HEALTH_THEMES.pending.dash);
  });

  it('汇总不变量反例、死锁、矩阵盲区与无主实现，规划项不计入偏差或待确认', () => {
    const sm: IrStateMachine = {
      id: 'sm-1',
      ref: 'sm-1@1',
      name: '支付流程',
      kind: 'entity-lifecycle',
      moduleIds: ['pay'],
      subjectRef: null,
      states: [],
      regions: [],
      events: [],
      transitions: [
        { id: 't0', entry: true, kind: 'allowed', diagnosticStatus: null } as unknown as IrTransition,
        { id: 't1', entry: false, kind: 'allowed', diagnosticStatus: 'VERIFIED' } as unknown as IrTransition,
        { id: 't2', entry: false, kind: 'forbidden', diagnosticStatus: 'FORBIDDEN' } as unknown as IrTransition,
        { id: 't3', entry: false, kind: 'allowed', diagnosticStatus: 'PLAN' } as unknown as IrTransition,
        { id: 't4', entry: false, kind: 'allowed', diagnosticStatus: 'DRIFT' } as unknown as IrTransition,
        { id: 't5', entry: false, kind: 'allowed', diagnosticStatus: 'GAP' } as unknown as IrTransition,
      ],
      invariants: [],
      matrix: [
        {
          stateId: 's1',
          cells: [
            { eventId: 'e1', result: 'UNHANDLED_GAP', transitionIds: [], targets: [], guardRefs: [], diagnostics: [], inheritedFrom: null },
            { eventId: 'e2', result: 'TRANSITION', transitionIds: ['t1'], targets: ['s2'], guardRefs: [], diagnostics: ['VERIFIED'], inheritedFrom: null },
          ],
        },
      ],
      verification: {
        explored: 2,
        reachable: ['s1'],
        unreachable: [],
        deadlocks: [{ stateId: 's1', reason: '无离开路径' }],
        violations: [
          {
            invariantId: 'inv-1',
            kind: 'guard-bypass',
            targetStateId: 's2',
            missingGuardRefs: [],
            claimRefs: [],
            shortestCounterexample: [],
            transitionIds: ['t4'],
            events: [],
          },
        ],
        complete: true,
        limits: [],
        statement: '',
      },
      summary: {
        VERIFIED: 1,
        PLAN: 1,
        DRIFT: 1,
        GAP: 1,
        FORBIDDEN: 1,
        UNHANDLED_GAP: 1,
        deadlocks: 1,
        unreachable: 0,
        counterexamples: 1,
        nondeterminism: 0,
      },
      structurallyClean: false,
    };

    const mCounts = machineHealthCounts(sm);
    // 1 条 DRIFT + 1 处不变量反例 + 1 处死锁 = 3 处偏差；1 条 GAP + 1 格 UNHANDLED_GAP = 2 处待确认；1 条 PLAN
    assert.deepEqual(mCounts, { drift: 3, pending: 2, plan: 1 });
    assert.equal(formatHealthCounts(mCounts), '3 处偏差 · 2 处待确认');
    assert.equal(overallHealth(mCounts), 'drift');
    assert.equal(formatHealthCounts({ drift: 0, pending: 0, plan: 4 }), '正常');
    assert.equal(overallHealth({ drift: 0, pending: 0, plan: 4 }), 'ok');

    // 模块级计数叠加跨模块边界与无主实现
    const irWithOrphan: StatechartIR = {
      ...communityIr,
      understanding: {
        ...communityIr.understanding!,
        modules: communityIr.understanding!.modules.map((um) =>
          um.moduleId === 'im'
            ? {
                ...um,
                orphanTodos: [
                  {
                    clusterId: 'cluster-orphan-1',
                    moduleId: 'im',
                    moduleName: '即时通讯',
                    title: '未挂靠推送分支',
                    unitIds: ['unit-im-push'],
                    paths: ['src/im/push.py'],
                    symbols: ['push_silent'],
                    pinned: false,
                    questionId: null,
                    claimRefs: [],
                    hypothesis: { inferredPurpose: '静默推送降级处理', evidenceSummary: '', confidenceNote: '' },
                    options: [],
                  },
                ],
              }
            : um,
        ),
      },
    };
    const imBase = moduleHealthCounts(communityIr, 'im');
    const imWithOrphan = moduleHealthCounts(irWithOrphan, 'im');
    assert.equal(imWithOrphan.pending, imBase.pending + 1);
    assert.equal(visibleDiagnostics('issues').has('PLAN'), false);
    assert.equal(visibleDiagnostics('issues').has('DRIFT'), true);
    assert.equal(visibleDiagnostics('issues').has('GAP'), true);
  });
});

describe('6.2 presentation/hardening 固化度分级与缺省退化', () => {
  it('覆盖黑盒保护 / 规则已理清 / 测试已固化三档判定，且不暴露 L0-L3 代号', () => {
    // 未就绪 -> 黑盒保护
    assert.equal(deriveHardening({ ready: false }, null, { mode: 'active-hardening', lastRunPassed: true, lastRunAt: 't' }), 'blackbox');
    // 治理决策 L0 或 deferred -> 黑盒保护
    assert.equal(
      deriveHardening({ ready: true }, { decision: { status: 'approved', level: 'L0', owner: 'u', reason: '', approvedDigest: null } }, null),
      'blackbox',
    );
    assert.equal(
      deriveHardening({ ready: true }, { decision: { status: 'deferred', level: null, owner: 'u', reason: '', approvedDigest: null } }, null),
      'blackbox',
    );
    // 硬化清单黑盒模式 -> 黑盒保护
    assert.equal(
      deriveHardening(
        { ready: true },
        { decision: { status: 'approved', level: 'L2', owner: 'u', reason: '', approvedDigest: null } },
        { mode: 'black-box-protected-zone', lastRunPassed: true, lastRunAt: 't' },
      ),
      'blackbox',
    );
    // 主动硬化且最近一次实跑通过 -> 测试已固化
    assert.equal(
      deriveHardening(
        { ready: true },
        { decision: { status: 'approved', level: 'L2', owner: 'u', reason: '', approvedDigest: null } },
        { mode: 'active-hardening', lastRunPassed: true, lastRunAt: '2026-12-01T00:00:00Z' },
      ),
      'locked',
    );
    // 主动硬化但最近一次实跑失败或尚未实跑 -> 规则已理清
    assert.equal(
      deriveHardening(
        { ready: true },
        { decision: { status: 'approved', level: 'L2', owner: 'u', reason: '', approvedDigest: null } },
        { mode: 'active-hardening', lastRunPassed: false, lastRunAt: '2026-12-01T00:00:00Z' },
      ),
      'clarified',
    );

    // 字段缺失（如未硬化的外部仓库或旧离线快照）-> 退化为规则已理清，不显示测试已固化
    const degraded = moduleHardening(communityIr, 'posts', undefined);
    assert.equal(degraded.level, 'clarified');
    assert.equal(degraded.label, '规则已理清');

    const locked = moduleHardening(communityIr, 'posts', {
      hardening: { posts: { mode: 'active-hardening', lastRunPassed: true, lastRunAt: '2026-12-01T00:00:00Z' } },
    });
    assert.equal(locked.level, 'locked');
    assert.equal(locked.label, '测试已固化');

    for (const txt of [
      ...Object.values(HARDENING_LABEL),
      ...Object.values(HARDENING_SCOPE),
      ...Object.values(SHELL_RISK_SCOPE),
    ]) {
      assert.doesNotMatch(txt, /\bL[0-3]\b/);
      assert.equal(containsMachineText(txt), false, `固化度提示含机器套话: "${txt}"`);
    }
  });

  it('纯核通过但壳层未实跑/受阻/过期时保持「规则已理清」并在四层简报输出风险提示与防线计数', () => {
    const govApproved = {
      decision: { status: 'approved' as const, level: 'L2' as const, owner: 'u', reason: '', approvedDigest: null },
    };

    // 纯核与壳层均通过，或无需壳层测试 -> 测试已固化
    assert.equal(
      deriveHardening(
        { ready: true },
        govApproved,
        { mode: 'active-hardening', lastRunPassed: true, lastRunAt: 't', coreVerified: true, shellStatus: 'verified' },
      ),
      'locked',
    );
    assert.equal(
      deriveHardening(
        { ready: true },
        govApproved,
        { mode: 'active-hardening', lastRunPassed: true, lastRunAt: 't', coreVerified: true, shellStatus: 'not-required' },
      ),
      'locked',
    );

    // 纯核通过但壳层未实跑 / 环境受阻 / 过期 -> 保持「规则已理清」
    for (const shellStatus of ['unverified', 'blocked-by-env', 'stale'] as const) {
      assert.equal(
        deriveHardening(
          { ready: true },
          govApproved,
          { mode: 'active-hardening', lastRunPassed: true, lastRunAt: 't', coreVerified: true, shellStatus },
        ),
        'clarified',
      );
    }

    const brief = buildBrief(
      {
        ir: communityIr,
        workbench: {
          hardening: {
            posts: {
              mode: 'active-hardening',
              lastRunPassed: false,
              lastRunAt: '2026-12-03T00:00:00Z',
              coreVerified: true,
              shellStatus: 'unverified',
              activeGuardCount: 3,
            },
          },
        },
        workpacks: [],
      },
      { kind: 'module', moduleId: 'posts' },
    );
    assert.ok(brief);
    assert.equal(brief.hardening.level, 'clarified');
    assert.equal(brief.hardening.label, '规则已理清');
    assert.match(brief.hardening.scope, /核心逻辑单测已通过，但跨模块契约或外部环境验证尚未实跑/);
    assert.equal(brief.hardening.guardNote, '已沉淀 3 条历史回归防线，改动关联文件时自动复查');
    for (const line of briefVisibleTexts(brief)) {
      assert.equal(containsMachineText(line), false, `分层简报泄漏机器文本: "${line}"`);
      assert.doesNotMatch(line, /unverified|blocked-by-env|shellStatus|coreVerified|guard-/);
    }
  });
});

describe('4.1 presentation/workpack 漏测单门禁、先红后绿阻塞与红灯防线清洗', () => {
  it('覆盖真实漏测单门禁按钮文案、差异化先红后绿阻塞提示、离线命令与历史防线唤醒去噪', () => {
    const baseEscaped: Workpack = {
      contractVersion: '1.0',
      name: 'fix-penny-tail',
      title: '修复拆单优惠券分摊尾差',
      kind: 'fix',
      fixMode: 'escaped',
      adapter: 'builtin',
      location: '.boundwright/workpacks/items/fix-penny-tail',
      origin: { moduleIds: ['posts'], refs: [], summary: '联调暴露尾差 0.01 元' },
      stage: 'assess',
      gates: { scope: null, spec: null },
      gateStatus: { scope: 'pending', spec: 'pending' },
      docs: { assess: true, spec: false, tasks: false },
      progress: { tasksDone: 0, tasksTotal: 0 },
      evidence: { red: [], green: [], regression: 'none' },
      impactModuleIds: ['posts'],
      specSummary: '',
      executionRef: null,
      resultDiff: null,
      updatedAt: '2026-12-03T00:00:00Z',
    };

    const g = confirmableGate(baseEscaped);
    assert.equal(g, 'scope');
    assert.equal(gateActionLabel(baseEscaped, g!), SINGLE_GATE_ACTION_LABEL);
    assert.equal(stageStatusText(baseEscaped), '漏测复盘待确认');
    assert.equal(stageSteps(baseEscaped)[0].label, '漏测复盘');

    // 进入 build 且仅有绿灯、缺少前置失败复现 -> 提示先失败后通过阻塞
    const noRedBuild: Workpack = {
      ...baseEscaped,
      stage: 'build',
      progress: { tasksDone: 2, tasksTotal: 2 },
      evidence: {
        red: [],
        green: [{ testId: 'test_penny', at: '2026-12-03T01:00:00Z', exitCode: 0 }],
        redBeforeGreen: false,
        regression: 'none',
        failingTestIds: [],
      },
    };
    assert.equal(missingRedBeforeGreen(noRedBuild), true);
    assert.equal(stageStatusText(noRedBuild), RED_BEFORE_GREEN_BLOCKER);
    assert.equal(containsMachineText(RED_BEFORE_GREEN_BLOCKER), false);

    // harden 与 post-hoc 免除前置红灯要求
    assert.equal(missingRedBeforeGreen({ ...noRedBuild, kind: 'harden', fixMode: null }), false);
    assert.equal(missingRedBeforeGreen({ ...noRedBuild, kind: 'fix', fixMode: 'post-hoc' }), false);

    // 红灯唤醒防线：剥离内部 guardId 与源码路径，仅输出触发场景与防护原因；转绿后不再提示
    const redTriggered: Workpack = {
      ...baseEscaped,
      stage: 'build',
      progress: { tasksDone: 1, tasksTotal: 2 },
      evidence: {
        red: [
          {
            testId: 'pytest tests/test_pricing.py',
            at: '2026-12-03T01:00:00Z',
            exitCode: 1,
            triggeredGuards: [
              {
                guardId: 'guard-orders-penny-tail',
                scenario: '3 件商品用券拆单退款出现尾差（guard-orders-penny-tail，`orders/pricing.py:42`）',
                reason: '分摊余数须归入末笔子单，防止出现负退款金额',
                watchedPaths: ['orders/pricing.py'],
              },
            ],
          },
        ],
        green: [],
        failingTestIds: ['pytest tests/test_pricing.py'],
        regression: 'failed',
      },
    };
    const guards = triggeredGuardsOf(redTriggered);
    assert.equal(guards.length, 1);
    assert.match(guards[0].scenario, /3 件商品用券拆单退款出现尾差/);
    assert.equal(containsMachineText(guards[0].scenario), false);
    assert.equal(containsMachineText(guards[0].reason), false);
    assert.equal(stageStatusText(redTriggered), '实跑触发历史回归防线，请先排查');

    const greenFixed: Workpack = {
      ...redTriggered,
      evidence: {
        ...redTriggered.evidence,
        green: [{ testId: 'pytest tests/test_pricing.py', at: '2026-12-03T02:00:00Z', exitCode: 0 }],
        failingTestIds: [],
        triggeredGuards: [],
      },
    };
    assert.equal(triggeredGuardsOf(greenFixed).length, 0);

    // 离线只读命令携带 --escaped / --post-hoc
    const cmdEscaped = offlineCreateCommand({
      title: '修复拆单尾差',
      kind: 'fix',
      fixMode: 'escaped',
      origin: { moduleIds: ['posts'], refs: [], summary: '' },
    });
    assert.equal(cmdEscaped, 'bw workpack new --title "修复拆单尾差" --kind fix --escaped --module posts');
  });
});

describe('6.3 presentation/copy & brief 零自证人话表达与四层简报', () => {
  it('剔除源码位置、内部编号、契约枚举与自证套话，并截取首句', () => {
    const noisy =
      'goal:orders-pay 与 unit-orders-core 在 `src/orders/service.ts:42-58` 触发 ACT-0007（提交 a1b2c3d4e5）违背 L2 门禁 DRIFT，已对齐 12 项断言且经确定性核验通过。第二句不应保留。';
    const cleaned = humanText(noisy);
    assert.equal(containsMachineText(cleaned), false, `残留机器文本: ${cleaned}`);
    assert.doesNotMatch(cleaned, /第二句/);
    assert.doesNotMatch(cleaned, /service\.ts|goal:|unit-|ACT-|a1b2c3d4e5|L2|DRIFT|对齐\s*\d+\s*项断言|确定性/);

    assert.equal(stripCodeRefs('在 orders/service.py:19 直接改表'), '在 直接改表');
    assert.equal(stripInternalIds('conflicts-intent：绕过审核直达发布（post-lifecycle#p-legacy，c-1@1）'), '绕过审核直达发布');
    assert.equal(stripSelfProof('输出带回执的确定性制品，绝不编造默认结果'), '输出 制品');
    assert.equal(oneSentence('第一句说明业务职责。第二句是冗长补充。'), '第一句说明业务职责。');
  });

  it('生成模块 / 状态 / 连线 / 边界四层简报，关联动态来自真实工作包，且全部可见文字零编号零套话', () => {
    const wp: Workpack = {
      contractVersion: '1.0',
      name: 'fix-post-bypass',
      title: '修复草稿绕过审核直接发布',
      kind: 'fix',
      adapter: 'builtin',
      location: '.boundwright/workpacks/items/fix-post-bypass',
      origin: { moduleIds: ['posts'], refs: ['post-lifecycle#p-legacy'], summary: '绕过内容审核直达已发布' },
      stage: 'build',
      gates: { scope: { confirmedAt: 't', by: 'u', digest: 'd1' }, spec: { confirmedAt: 't', by: 'u', digest: 'd2' } },
      progress: { tasksDone: 1, tasksTotal: 3 },
      evidence: { red: [{ testId: 't', at: 't', exitCode: 1 }], green: [], regression: 'none' },
      impactModuleIds: ['posts'],
      specSummary: '禁止从草稿直接发布',
      executionRef: 'ACT-0012',
      resultDiff: null,
      updatedAt: '2026-12-01T00:00:00Z',
    };

    // 1) 有工作包触及的偏差连线
    const driftBrief = buildBrief(
      { ir: communityIr, workpacks: [wp] },
      { kind: 'transition', machineId: 'post-lifecycle', transitionId: 'p-legacy' },
    );
    assert.ok(driftBrief);
    assert.equal(driftBrief.health, 'drift');
    assert.equal(driftBrief.activity.items.length, 1);
    assert.equal(driftBrief.activity.items[0].title, '修复草稿绕过审核直接发布');
    assert.equal(driftBrief.activity.items[0].stageLabel, '测试与施工');
    assert.ok(driftBrief.codePaths.length > 0);
    assert.ok(driftBrief.drafts.some((d) => d.kind === 'fix'));

    // 2) 无相关工作包时显示「暂无进行中的工作」并提供发起入口
    const imBrief = buildBrief({ ir: communityIr, workpacks: [wp] }, { kind: 'module', moduleId: 'im' });
    assert.ok(imBrief);
    assert.equal(imBrief.activity.items.length, 0);
    assert.equal(imBrief.activity.emptyText, NO_ACTIVITY_TEXT);
    assert.ok(imBrief.drafts.length > 0);

    // 3) 遍历样例 IR 的所有模块、状态、连线、跨模块交接：断言输出不含编号模式与禁用短语
    const allBriefs = [
      ...communityIr.modules.map((m) => buildBrief({ ir: communityIr, workpacks: [wp] }, { kind: 'module', moduleId: m.id })),
      ...communityIr.boundaries.map((b) => buildBrief({ ir: communityIr, workpacks: [wp] }, { kind: 'boundary', boundaryId: b.id })),
      ...communityIr.stateMachines.flatMap((sm) => [
        ...sm.states
          .filter((s) => s.kind !== 'initial')
          .map((s) => buildBrief({ ir: communityIr, workpacks: [wp] }, { kind: 'state', machineId: sm.id, stateId: s.id })),
        ...sm.transitions
          .filter((t) => !t.entry)
          .map((t) => buildBrief({ ir: communityIr, workpacks: [wp] }, { kind: 'transition', machineId: sm.id, transitionId: t.id })),
      ]),
    ];

    for (const brief of allBriefs) {
      assert.ok(brief);
      for (const line of briefVisibleTexts(brief)) {
        assert.equal(
          containsMachineText(line),
          false,
          `简报「${brief.kicker}:${brief.title}」泄漏机器文本或自证套话: "${line}"`,
        );
        assert.doesNotMatch(line, /执行器|ACT-0012/);
      }
    }
  });

  it('按真实样例渲染快照对比摘要，并支持沿交接与共享对象计算影响范围且不改动计数', () => {
    const diffSummary = summarizeBlueprintDiff(sampleDiff, communityIr);
    assert.ok(diffSummary);
    assert.equal(diffSummary.hasRegression, true);
    assert.ok(diffSummary.progressPhrases.some((p) => p.includes('消除') && p.includes('偏差')));
    assert.ok(diffSummary.regressionPhrases.some((p) => p.includes('新增') && p.includes('偏差')));
    for (const line of [...diffSummary.progressLines, ...diffSummary.regressionLines]) {
      assert.equal(containsMachineText(line), false, `diff 行含机器文本: ${line}`);
    }

    const beforeCounts = moduleHealthCounts(communityIr, 'diet');
    const origin = impactOriginFromModule(communityIr, 'diet');
    const impact = computeSystemImpact(communityIr, origin);
    // diet 与 posts 既存在交接又共享「帖子」对象，posts 应纳入波及模块，而 im 不与 diet 直接交接
    assert.equal(impact.moduleIds.has('diet'), true);
    assert.equal(impact.moduleIds.has('posts'), true);
    assert.equal(impact.moduleIds.has('im'), false);
    assert.deepEqual(moduleHealthCounts(communityIr, 'diet'), beforeCounts);

    const sm = communityIr.stateMachines.find((x) => x.id === 'post-lifecycle')!;
    const stateImpact = computeFlowImpact(sm, impactOriginFromState(communityIr, 'post-lifecycle', 'draft'), impact);
    assert.equal(stateImpact.stateIds.has('draft'), true);
    assert.equal(stateImpact.transitionIds.has('p-submit'), true);

    const wpOrigin = impactOriginFromWorkpack({
      contractVersion: '1.0',
      name: 'wp-1',
      title: '修复越权发布',
      kind: 'fix',
      adapter: 'builtin',
      location: 'x',
      origin: { moduleIds: ['posts'], refs: ['post-lifecycle#p-legacy'], summary: '' },
      stage: 'build',
      gates: { scope: null, spec: null },
      progress: { tasksDone: 0, tasksTotal: 1 },
      evidence: { red: [], green: [], regression: 'none' },
      impactModuleIds: ['posts'],
      specSummary: '',
      executionRef: null,
      resultDiff: null,
      updatedAt: 't',
    });
    const wpFlow = computeFlowImpact(sm, wpOrigin, computeSystemImpact(communityIr, wpOrigin));
    assert.deepEqual([...wpFlow.transitionIds], ['p-legacy']);
  });
});

describe('5.1 presentation/guide 脉络状态映射、旧快照退化与零自证表达', () => {
  it('覆盖已确认 / 推测 / 冲突 / 缺失四种状态映射、确认按钮门禁、旧快照退化及零机器文本', () => {
    // 1) 四种状态映射与一键确认限制（冲突项绝不提供一键确认）
    const confirmed = toGuideLayerView({
      targetId: 'rationale-posts-solution',
      statement: '先经内容审核再发布，已在 src/posts/publish.py:24 对齐 8 项断言且确定性核验通过。第二句冗余。',
      status: 'confirmed',
      sourceKinds: ['owner', 'code'],
      basis: '负责人已确认',
      paths: ['src/posts/publish.py'],
      confirmation: { actor: 'Alice', date: '2026-12-01T08:00:00Z' },
      conflict: null,
      missingReason: null,
    });
    assert.equal(confirmed.statusLabel, '已确认');
    assert.equal(confirmed.canOneClickConfirm, false);
    assert.equal(confirmed.canAlignWithAi, false);
    assert.equal(containsMachineText(confirmed.statement), false);

    const inferred = toGuideLayerView({
      targetId: 'rationale-posts-design',
      statement: '发布迁移必须经审核守卫（post-lifecycle#p-approve，ACT-0003，L2）',
      status: 'inferred',
      sourceKinds: ['inference'],
      basis: 'AI 依据 src/posts/guard.py 推演',
      paths: ['src/posts/guard.py'],
      confirmation: null,
      conflict: null,
      missingReason: null,
    });
    assert.equal(inferred.statusLabel, '推测脉络 · 待确认');
    assert.equal(inferred.canOneClickConfirm, true);
    assert.equal(inferred.canAlignWithAi, true);
    assert.deepEqual(inferred.evidencePaths, ['src/posts/guard.py']);
    assert.equal(containsMachineText(inferred.statement), false);

    const conflict = toGuideLayerView({
      targetId: 'rationale-im-solution',
      statement: '长连接推送会话消息',
      status: 'conflict',
      sourceKinds: ['code'],
      basis: '文档与代码冲突',
      paths: ['src/im/socket.ts'],
      confirmation: null,
      conflict: {
        doc: '定时轮询拉取消息（见 `docs/im.md`）',
        code: 'WebSocket 长连接推送（`src/im/socket.ts:10`）',
        docPaths: ['docs/im.md'],
        codePaths: ['src/im/socket.ts'],
      },
      missingReason: null,
    });
    assert.equal(conflict.statusLabel, '文档与代码冲突 · 待确认');
    assert.equal(conflict.canOneClickConfirm, false);
    assert.equal(conflict.canAlignWithAi, true);
    assert.equal(containsMachineText(conflict.conflict!.doc), false);
    assert.equal(containsMachineText(conflict.conflict!.code), false);

    const missing = toGuideLayerView({
      targetId: null,
      statement: '',
      status: 'missing',
      sourceKinds: [],
      basis: '',
      paths: [],
      confirmation: null,
      conflict: null,
      missingReason: '仓库中未找到方案线索，已调查材料也不足以推演核心思路',
    });
    assert.equal(missing.statusLabel, '缺失');
    assert.equal(missing.statement, '');
    assert.ok(missing.missingReason.length > 0);
    assert.equal(missing.canOneClickConfirm, false);
    assert.equal(missing.canAlignWithAi, true);
    assert.equal(missing.alignActionLabel, '补全脉络');

    // 2) 旧快照缺少 understanding.rationale 时只显示「尚未建立设计脉络」与补全指令，不编造文字
    const legacyIr: StatechartIR = {
      ...communityIr,
      understanding: { ...communityIr.understanding!, rationale: undefined },
    };
    const legacyGuide = buildPanoramaGuide(legacyIr);
    assert.equal(legacyGuide.hasRationale, false);
    assert.equal(legacyGuide.emptyPrompt, MISSING_RATIONALE_PROMPT);
    assert.equal(legacyGuide.cards.length, 0);
    assert.equal(legacyGuide.clarifyCommand, '/bw clarify');
    const legacyStrip = buildModuleRationaleStrip(legacyIr, 'posts');
    assert.equal(legacyStrip.hasRationale, false);
    assert.equal(legacyStrip.emptyPrompt, MISSING_RATIONALE_PROMPT);
    assert.equal(legacyStrip.clarifyCommand, '/bw clarify posts');

    // 3) 完整全景导读、待确认汇总、上下游交接与四环脉络条均不含内部编号、源码路径与自证套话
    const richIr: StatechartIR = {
      ...communityIr,
      understanding: {
        ...communityIr.understanding!,
        rationale: {
          ...communityIr.understanding!.rationale!,
          summary: {
            pendingCount: 3,
            inferredCount: 2,
            conflictCount: 1,
            confirmedCount: 4,
            missingCount: 2,
            staleDocCount: 1,
            residueCount: 1,
            driftCount: 0,
          },
          modules: communityIr.understanding!.rationale!.modules.map((m) =>
            m.moduleId === 'posts'
              ? {
                  ...m,
                  solution: {
                    targetId: 'rationale-posts-solution',
                    statement: '帖子先审后发，审核通过才可发布（c-review@1，经机械校验通过）',
                    status: 'confirmed',
                    sourceKinds: ['owner'],
                    basis: '负责人已确认',
                    paths: ['src/posts/publish.py'],
                    confirmation: { actor: 'Owner', date: '2026-12-01T00:00:00Z' },
                    conflict: null,
                    missingReason: null,
                  },
                  design: {
                    targetId: 'rationale-posts-design',
                    statement: '禁止从草稿绕过审核直接发布（post-lifecycle#p-legacy，DRIFT）',
                    status: 'inferred',
                    sourceKinds: ['inference'],
                    basis: '依据 src/posts/guard.py 推演',
                    paths: ['src/posts/guard.py'],
                    confirmation: null,
                    conflict: null,
                    missingReason: null,
                  },
                  implementation: {
                    ...m.implementation,
                    residues: [{ unitId: 'unit-legacy-pub', name: '旧直发入口 CLEANUP_PLANNED', paths: ['src/posts/legacy.py'] }],
                    staleDocs: [{ targetId: 'rationale-posts-solution', statement: '旧文档 `docs/old.md` 允许直发', paths: ['docs/old.md'], reason: '过期' }],
                  },
                }
              : m,
          ),
        },
      },
    };
    const guide = buildPanoramaGuide(richIr);
    assert.equal(guide.hasRationale, true);
    assert.equal(guide.pendingBanner?.text, '3 处设计脉络待确认（含 1 处文档与代码冲突）');
    // diet -> posts -> im 交接顺序与微缩上下游
    const postsCard = guide.cards.find((c) => c.moduleId === 'posts')!;
    assert.deepEqual(postsCard.neighbors.upstreamNames, ['饮食适配']);
    assert.deepEqual(postsCard.neighbors.downstreamNames, ['即时通讯']);
    assert.match(postsCard.selfCheckPrompt || '', /1 处旧方案残留待清理/);

    for (const line of guideVisibleTexts(guide)) {
      assert.equal(containsMachineText(line), false, `导读可见文案含机器代号或路径: "${line}"`);
    }
    const strip = buildModuleRationaleStrip(richIr, 'posts');
    assert.equal(strip.rings.length, 3);
    for (const line of stripVisibleTexts(strip)) {
      assert.equal(containsMachineText(line), false, `脉络条可见文案含机器代号或路径: "${line}"`);
    }

    // 导读联动高亮纯函数计算
    const modFocus = computeGuideFocus(richIr, { kind: 'module', moduleId: 'posts' })!;
    assert.equal(modFocus.moduleIds.has('posts'), true);
    assert.equal(modFocus.moduleIds.has('im'), true);
    assert.equal(modFocus.moduleIds.has('diet'), true);
  });
});

describe('9.1 wp-20261203-9702 反引号保词清洗、结构化文档解析与关联/归档表达派生', () => {
  it('stripCodeRefs 保留反引号内的中文业务词面并清除尾部半截反引号，且不破坏零机器代号约束', async () => {
    const wpMod = (await import('../src/presentation/workpack')) as Record<string, unknown>;

    const rawTruncated =
      '修订 `README.md` 中已过期的把关台首屏说明：不再描述为默认打开独立的 `项目理解对照页`，而是保留双向锚定、`OR…';
    const stripped = stripCodeRefs(rawTruncated);
    assert.match(stripped, /独立的\s*项目理解对照页/);
    assert.doesNotMatch(stripped, /`/);

    // 工作包单行摘要清洗：脱去反引号但保留 README.md 与中文词面，剔除半截反引号与内部 ACT 编号
    const cleanWorkpackSummary = wpMod.cleanWorkpackSummary as ((t?: string | null) => string) | undefined;
    assert.equal(typeof cleanWorkpackSummary, 'function');
    const summaryText = cleanWorkpackSummary!(
      '修订 `README.md` 与 `项目理解对照页`（内部边界 ACT-0088），保留 `OR…',
    );
    assert.match(summaryText, /修订 README\.md 与 项目理解对照页/);
    assert.doesNotMatch(summaryText, /ACT-0088|`/);

    // 结构化 Markdown 解析：识别标题、列表与行内代码胶囊，剥离 HTML 注释
    const parseStructuredDoc = wpMod.parseStructuredDoc as ((md?: string | null) => Array<{ kind: string }>) | undefined;
    assert.equal(typeof parseStructuredDoc, 'function');
    const blocks = parseStructuredDoc!(
      '<!-- 模板注释 -->\n# 影响评估：交互优化\n\n## 要做什么\n\n- 补齐 `assessText` 全文\n- 修复 `stripCodeRefs` 吃词\n',
    );
    assert.ok(blocks.some((b) => b.kind === 'heading'));
    assert.ok(blocks.some((b) => b.kind === 'list'));
  });

  it('派生前置阻塞状态排序、三态归档标签、原地扩权指令与离线归档命令', async () => {
    const wpMod = (await import('../src/presentation/workpack')) as Record<string, unknown>;
    const isBlockedByActiveWorkpack = wpMod.isBlockedByActiveWorkpack as
      | ((wp: Workpack, all: Workpack[]) => boolean)
      | undefined;
    const sortActiveWorkpacks = wpMod.sortActiveWorkpacks as ((all: Workpack[]) => Workpack[]) | undefined;
    const effectiveResolution = wpMod.effectiveResolution as
      | ((wp: Workpack) => 'completed' | 'superseded' | 'cancelled' | null)
      | undefined;
    const expandScopeCommand = wpMod.expandScopeCommand as ((wp: Workpack) => string) | undefined;
    const offlineArchiveCommand = wpMod.offlineArchiveCommand as
      | ((name: string, opts: { resolution: 'superseded' | 'cancelled'; supersededBy?: string; reason?: string }) => string)
      | undefined;

    assert.equal(typeof isBlockedByActiveWorkpack, 'function');
    assert.equal(typeof sortActiveWorkpacks, 'function');
    assert.equal(typeof effectiveResolution, 'function');
    assert.equal(typeof expandScopeCommand, 'function');
    assert.equal(typeof offlineArchiveCommand, 'function');

    const blockerWp: Workpack = {
      contractVersion: '1.0',
      name: 'wp-blocker',
      title: '前置基础修复',
      kind: 'fix',
      adapter: 'builtin',
      location: 'x',
      origin: { moduleIds: ['posts'], refs: [], summary: '' },
      stage: 'build',
      gates: { scope: null, spec: null },
      progress: { tasksDone: 0, tasksTotal: 1 },
      evidence: { red: [], green: [], regression: 'none' },
      impactModuleIds: ['posts'],
      specSummary: '',
      executionRef: null,
      resultDiff: null,
      updatedAt: '2026-12-03T00:00:00Z',
    };
    const waitingWp: Workpack = {
      ...blockerWp,
      name: 'wp-waiting',
      title: '依赖前置的功能包',
      kind: 'feature',
      relations: { blockedBy: ['wp-blocker'], supersedes: [], supersededBy: null },
    } as unknown as Workpack;

    assert.equal(isBlockedByActiveWorkpack!(waitingWp, [waitingWp, blockerWp]), true);
    const ordered = sortActiveWorkpacks!([waitingWp, blockerWp]);
    assert.equal(ordered[0].name, 'wp-blocker');
    assert.equal(ordered[1].name, 'wp-waiting');

    // 前置包归档后阻塞解除
    const doneBlocker: Workpack = { ...blockerWp, stage: 'done' };
    assert.equal(isBlockedByActiveWorkpack!(waitingWp, [waitingWp, doneBlocker]), false);
    assert.equal(effectiveResolution!(doneBlocker), 'completed');

    const expandCmd = expandScopeCommand!(blockerWp);
    assert.match(expandCmd, /wp-blocker/);
    assert.match(expandCmd, /增补影响范围/);

    assert.equal(
      offlineArchiveCommand!('wp-dup', { resolution: 'superseded', supersededBy: 'wp-main' }),
      'bw workpack archive wp-dup --into wp-main',
    );
    assert.equal(
      offlineArchiveCommand!('wp-dup', { resolution: 'cancelled', reason: '方案合并' }),
      'bw workpack archive wp-dup --cancel --reason "方案合并"',
    );
  });
});

describe('10.1 四轨道动态步骤派生、免前置红灯证据文案、升挡确认与离线 SDD 配置命令', () => {
  it('按 standard / escaped / cohesive / solidify 四轨生成真实进度步骤（消除空壳规格步与免红灯误导文案）', async () => {
    const wpMod = (await import('../src/presentation/workpack')) as Record<string, unknown>;
    const deriveWorkpackTrack = wpMod.deriveWorkpackTrack as ((wp: Workpack) => string) | undefined;
    const evidenceText = wpMod.evidenceText as ((wp: Workpack) => string) | undefined;
    const offlineSddConfigCommand = wpMod.offlineSddConfigCommand as
      | ((opts: Record<string, unknown>) => string)
      | undefined;

    assert.equal(typeof deriveWorkpackTrack, 'function');
    assert.equal(typeof evidenceText, 'function');
    assert.equal(typeof offlineSddConfigCommand, 'function');

    const baseWp: Workpack = {
      contractVersion: '1.0',
      name: 'wp-base',
      title: '基准工作包',
      kind: 'feature',
      adapter: 'openspec',
      location: 'openspec/changes/wp-base',
      origin: { moduleIds: ['posts'], refs: [], summary: '' },
      stage: 'build',
      gates: { scope: null, spec: null },
      progress: { tasksDone: 1, tasksTotal: 1 },
      evidence: {
        red: [],
        green: [{ testId: 't1', at: '2026-12-04T00:00:00Z', exitCode: 0 }],
        redBeforeGreen: false,
        regression: 'passed',
      },
      impactModuleIds: ['posts'],
      specSummary: '',
      executionRef: null,
      resultDiff: null,
      updatedAt: '2026-12-04T00:00:00Z',
    };

    // 1) standard：4 步完整门禁
    assert.equal(deriveWorkpackTrack!(baseWp), 'standard');
    assert.deepEqual(
      stageSteps(baseWp).map((s) => s.stage),
      ['assess', 'spec', 'build', 'verify'],
    );

    // 2) escaped：3 步「漏测复盘 → 复现与修复 → 防线入账」，不渲染空壳 spec 步骤
    const escapedWp = { ...baseWp, kind: 'fix', fixMode: 'escaped', stage: 'assess' } as unknown as Workpack;
    assert.equal(deriveWorkpackTrack!(escapedWp), 'escaped');
    const escapedSteps = stageSteps(escapedWp);
    assert.deepEqual(
      escapedSteps.map((s) => `${s.stage}:${s.label}`),
      ['assess:漏测复盘', 'build:复现与修复', 'verify:防线入账'],
    );
    assert.equal(escapedSteps.some((s) => s.stage === 'spec'), false);

    // 3) cohesive（tune / refactor）：2 步「受控自动演进 → 净度与回归核验」，免前置红灯且无「先失败 0 次」误导文案
    const tuneWp = { ...baseWp, kind: 'tune', stage: 'build' } as unknown as Workpack;
    assert.equal(deriveWorkpackTrack!(tuneWp), 'cohesive');
    assert.deepEqual(
      stageSteps(tuneWp).map((s) => `${s.stage}:${s.label}`),
      ['build:受控自动演进', 'verify:净度与回归核验'],
    );
    assert.equal(missingRedBeforeGreen(tuneWp), false);
    const tuneEv = evidenceText!(tuneWp);
    assert.doesNotMatch(tuneEv, /先失败\s*0\s*次/);
    assert.match(tuneEv, /通过\s*1\s*次/);
    assert.equal(containsMachineText(tuneEv), false);

    // 4) 内聚轨中途触碰公开入口升挡至 spec：无需前置 scope 确认即可一键「升挡确认规格」
    const escalatedRefactor = {
      ...baseWp,
      kind: 'refactor',
      escalatedToSpec: true,
      escalationReason: '触碰公开入口 posts_api.py',
      stage: 'spec',
      gates: { scope: null, spec: null },
      gateStatus: { scope: 'pending', spec: 'pending' },
      docs: { assess: false, spec: true, tasks: true },
    } as unknown as Workpack;
    assert.equal(deriveWorkpackTrack!(escalatedRefactor), 'standard');
    assert.equal(confirmableGate(escalatedRefactor), 'spec');
    assert.equal(gateActionLabel(escalatedRefactor, 'spec'), '升挡确认规格');
    const escSteps = stageSteps(escalatedRefactor);
    assert.equal(escSteps[0].stage, 'spec');
    assert.equal(escSteps[0].state, 'current');

    // 5) solidify（post-hoc / harden）：无空壳步且免红灯无误导文案
    const postHocWp = { ...baseWp, kind: 'fix', fixMode: 'post-hoc', stage: 'build' } as unknown as Workpack;
    assert.equal(deriveWorkpackTrack!(postHocWp), 'solidify');
    assert.equal(stageSteps(postHocWp).some((s) => s.stage === 'spec'), false);
    assert.doesNotMatch(evidenceText!(postHocWp), /先失败\s*0\s*次/);

    // 6) 离线静态快照可复制 SDD 配置命令
    assert.equal(
      offlineSddConfigCommand!({ adapter: 'openspec', syncOpenspec: true, syncGuidance: true }),
      'bw workpack config --adapter openspec --sync-openspec --sync-guidance',
    );
    assert.equal(
      offlineSddConfigCommand!({ adapter: 'builtin', root: '.boundwright/workpacks/items', autoSyncOpenspec: false }),
      'bw workpack config --adapter builtin --root ".boundwright/workpacks/items" --no-auto-sync-openspec',
    );
  });
});
