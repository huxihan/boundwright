import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import {
  buildDiscoverableIssues,
  buildModuleGuardrails,
  buildSolutionOptions,
  compileActionChecklist,
} from '../src/model/actionPlan';
import type { StatechartIR } from '../src/types';

function buildSyntheticIr(): StatechartIR {
  return {
    irVersion: '1.0',
    contractVersion: '1.0',
    model: { modelId: 'm-orders', contractVersion: '1.0', revision: 1, digest: 'a'.repeat(64) },
    project: { id: 'shop', name: '电商交易系统' },
    scope: '订单与账单模块审阅',
    synthetic: true,
    readyModuleIds: ['orders'],
    modules: [
      {
        id: 'orders',
        ref: 'orders@1',
        name: '订单履约（候选）',
        purpose: '管理订单支付与发货流转',
        boundary: '仅经 OrderService 修改订单表',
        status: 'agreed',
        ready: true,
        stateMachineIds: ['order-sm'],
        ownership: {
          owned: [{ id: 'orders-core', paths: ['src/orders/service.ts', 'src/orders/domain.ts'] }],
          entangledDrift: [],
          sharedInfraReverse: [],
        },
        smells: [
          {
            id: 'sm-io',
            ref: 'sm-io@1',
            kind: 'io-entangled-decision',
            description: '在 src/orders/service.ts:30 内联调用支付网关并落库',
            locations: [{ path: 'src/orders/service.ts', symbol: 'shipOrder' }],
            heavyDependencies: ['Postgres', 'StripeGateway'],
          },
        ],
        risk: { DRIFT: 1, GAP: 1, UNHANDLED_GAP: 1, counterexamples: 1, deadlocks: 1, unreachable: 0, smells: 1 },
      },
      {
        id: 'billing',
        ref: 'billing@1',
        name: '账单结算',
        purpose: '管理发票与清分',
        boundary: '暂缓展开保护区',
        status: 'agreed',
        ready: false,
        stateMachineIds: [],
        ownership: {
          owned: [{ id: 'billing-core', paths: ['src/billing/invoice.ts'] }],
          entangledDrift: [],
          sharedInfraReverse: [],
        },
        smells: [],
        risk: { DRIFT: 0, GAP: 0, UNHANDLED_GAP: 0, counterexamples: 0, deadlocks: 0, unreachable: 0, smells: 0 },
      },
    ],
    boundaries: [
      {
        id: 'b-direct-write',
        kind: 'relation',
        relationKind: 'writes',
        moduleIds: ['orders', 'billing'],
        fromModuleIds: ['orders'],
        toModuleIds: ['billing'],
        fromRef: 'orders@1',
        toRef: 'billing@1',
        fromName: '订单履约',
        toName: '账单结算',
        diagnosticStatus: 'DRIFT',
        reasons: ['src/orders/service.ts:95 直接写入发票表'],
        aligned: true,
        roles: [],
        claims: [{ ref: 'c-1@1', statement: '禁止跨模块直写发票表', kind: 'observed', review: 'confirmed' }],
        evidenceRefs: ['ev-1'],
        paths: ['src/orders/service.ts'],
      },
      {
        id: 'b-unaligned-handoff',
        kind: 'relation',
        relationKind: 'handoff',
        moduleIds: ['orders', 'billing'],
        fromModuleIds: ['orders'],
        toModuleIds: ['billing'],
        fromRef: 'orders@1',
        toRef: 'billing@1',
        fromName: '订单履约',
        toName: '账单结算',
        diagnosticStatus: 'GAP',
        reasons: ['退款清分协议待确认'],
        aligned: false,
        roles: [],
        claims: [],
        evidenceRefs: [],
      },
    ],
    ownership: {
      owned: [],
      sharedInfra: [{ id: 'db-infra', name: '数据库底座', paths: ['src/shared/db.ts'] }],
      entangledDrift: [],
    },
    stateMachines: [
      {
        id: 'order-sm',
        ref: 'order-sm@1',
        name: '订单生命周期',
        kind: 'entity-lifecycle',
        moduleIds: ['orders'],
        subjectRef: 'order@1',
        states: [
          { id: 'init', name: '起点', kind: 'initial', parentStateId: null, regionId: null, claimRefs: [] },
          { id: 'unpaid', name: '待支付', kind: 'normal', parentStateId: null, regionId: null, claimRefs: [] },
          { id: 'shipped', name: '已发货', kind: 'terminal', parentStateId: null, regionId: null, claimRefs: [] },
          { id: 'frozen', name: '风控挂起', kind: 'normal', parentStateId: null, regionId: null, claimRefs: [] },
        ],
        regions: [],
        events: [
          { id: 'force-ship', name: '后台强发' },
          { id: 'auto-cancel', name: '超时关单' },
          { id: 'refund-cb', name: '退款回调' },
        ],
        transitions: [
          {
            id: 't-entry',
            fromStateId: 'init',
            toStateId: 'unpaid',
            target: 'unpaid',
            eventId: null,
            kind: 'allowed',
            diagnosticStatus: 'VERIFIED',
            reasons: [],
            entry: true,
            inheritedScope: [],
            guardRefs: [],
            guards: [],
            claims: [],
            evidenceRefs: [],
            codeUnits: [],
            gaps: [],
            questions: [],
          },
          {
            id: 't-force',
            fromStateId: 'unpaid',
            toStateId: 'shipped',
            target: 'shipped',
            eventId: 'force-ship',
            kind: 'allowed',
            diagnosticStatus: 'DRIFT',
            reasons: ['未支付即发货'],
            entry: false,
            inheritedScope: [],
            guardRefs: [],
            guards: [],
            claims: [{ ref: 'c-pay@1', statement: '发货前必须完成支付校验', kind: 'observed', review: 'confirmed' }],
            evidenceRefs: ['ev-drift'],
            conformance: { status: 'conflicts-intent', reason: 'src/orders/service.ts:66 跳过支付直发' },
            codeUnits: [{ id: 'orders-core', bucket: 'owned', paths: ['src/orders/service.ts'] }],
            gaps: [],
            questions: [],
          },
          {
            id: 't-plan',
            fromStateId: 'unpaid',
            toStateId: 'shipped',
            target: 'shipped',
            eventId: 'auto-cancel',
            kind: 'allowed',
            diagnosticStatus: 'PLAN',
            reasons: ['待实现'],
            entry: false,
            inheritedScope: [],
            guardRefs: [],
            guards: [],
            claims: [],
            evidenceRefs: [],
            codeUnits: [],
            gaps: [],
            questions: [],
          },
          {
            id: 't-gap',
            fromStateId: 'unpaid',
            toStateId: null,
            target: null,
            eventId: 'refund-cb',
            kind: 'allowed',
            diagnosticStatus: 'GAP',
            reasons: ['回调去向未知'],
            entry: false,
            inheritedScope: [],
            guardRefs: [],
            guards: [],
            claims: [],
            evidenceRefs: [],
            codeUnits: [],
            gaps: [{ path: 'src/orders/service.ts', status: 'open', reason: '尚未核清逆向回调去向' }],
            questions: [],
          },
        ],
        invariants: [
          {
            id: 'inv-paid-before-ship',
            kind: 'required-guard',
            targetStateId: 'shipped',
            requiredGuardRefs: ['rule-paid@1'],
            claimRefs: ['c-pay@1'],
          },
        ],
        matrix: [
          {
            stateId: 'unpaid',
            cells: [
              {
                eventId: 'force-ship',
                result: 'TRANSITION',
                transitionIds: ['t-force'],
                targets: ['shipped'],
                guardRefs: [],
                diagnostics: ['DRIFT'],
                inheritedFrom: null,
              },
              {
                eventId: 'refund-cb',
                result: 'UNHANDLED_GAP',
                transitionIds: [],
                targets: [],
                guardRefs: [],
                diagnostics: [],
                inheritedFrom: null,
              },
            ],
          },
        ],
        verification: {
          explored: 4,
          reachable: ['init', 'unpaid', 'shipped', 'frozen'],
          unreachable: [],
          deadlocks: [{ stateId: 'frozen', reason: '进入风控挂起后无解冻或终结路径' }],
          violations: [
            {
              invariantId: 'inv-paid-before-ship',
              kind: 'required-guard',
              targetStateId: 'shipped',
              missingGuardRefs: ['rule-paid@1'],
              claimRefs: ['c-pay@1'],
              shortestCounterexample: [
                {
                  transitionIds: ['t-force'],
                  eventId: 'force-ship',
                  fromStateId: 'unpaid',
                  toStateId: 'shipped',
                  diagnostics: ['DRIFT'],
                },
              ],
              transitionIds: ['t-force'],
              events: ['force-ship'],
            },
          ],
          complete: true,
          limits: [],
          statement: '已完成有界探索',
        },
        summary: {
          VERIFIED: 1,
          PLAN: 1,
          DRIFT: 1,
          GAP: 1,
          FORBIDDEN: 0,
          UNHANDLED_GAP: 1,
          deadlocks: 1,
          unreachable: 0,
          counterexamples: 1,
          nondeterminism: 0,
        },
        structurallyClean: false,
      },
    ],
    governance: {
      items: [
        {
          id: 'gov-orders-fcis',
          source: { kind: 'smell', ref: 'sm-io@1', smellKind: 'io-entangled-decision' },
          problem: 'IO 耦合',
          pattern: 'functional-core-imperative-shell',
          patternName: 'Functional Core, Imperative Shell',
          pavedRoad: '原位抽离纯状态决策函数',
          evidenceRefs: [],
          codeLocations: [{ path: 'src/orders/service.ts', symbol: 'shipOrder' }],
          targetScope: { moduleIds: ['orders'], paths: ['src/orders/service.ts'] },
          ratchetPolicy: {
            metric: 'branchPoints',
            baseline: 3,
            rule: 'monotonic-decrease',
            scopePaths: ['src/orders/service.ts'],
            exemption: '存量豁免',
          },
          levels: {
            L0: { label: 'L0', action: '冻结', gates: [] },
            L1: { label: 'L1', action: '旁路生芽', gates: ['sprout'] },
            L2: { label: 'L2', action: '原位抽出订单状态纯核并补矩阵测试', gates: ['matrix'] },
            L3: { label: 'L3', action: '彻底独立领域纯包', gates: ['matrix', 'arch'] },
          },
        },
      ],
      modules: [
        {
          moduleId: 'orders',
          itemIds: ['gov-orders-fcis'],
          bindingDigest: 'b'.repeat(64),
          recommendedLevel: 'L2',
          decision: { status: 'approved', level: 'L2', owner: '架构师', reason: '稳妥抽核', approvedDigest: 'b'.repeat(64) },
        },
        {
          moduleId: 'billing',
          itemIds: [],
          bindingDigest: 'c'.repeat(64),
          recommendedLevel: 'L0',
          decision: { status: 'deferred', level: 'L0', owner: '架构师', reason: '外围暂缓', approvedDigest: null },
        },
      ],
    },
    limitations: [],
  };
}

describe('actionPlan pure derivation', () => {
  it('derives violation, boundary drift, smell, gap, unhandled matrix, and deadlock issues', () => {
    const ir = buildSyntheticIr();
    const issues = buildDiscoverableIssues(ir, 'orders', false);
    const ids = new Set(issues.map((i) => i.id));
    assert.ok(ids.has('issue-violation-order-sm-inv-paid-before-ship'));
    assert.ok(ids.has('issue-boundary-drift-b-direct-write'));
    assert.ok(ids.has('issue-smell-orders-sm-io'));
    assert.ok(ids.has('issue-gap-order-sm-t-gap'));
    assert.ok(ids.has('issue-unhandled-order-sm-refund-cb'));
    assert.ok(ids.has('issue-deadlock-order-sm-frozen'));

    const violation = issues.find((i) => i.id === 'issue-violation-order-sm-inv-paid-before-ship')!;
    assert.ok(violation.summary.includes('现有代码逻辑'));
    assert.deepEqual(violation.linkedSolutionIds, ['sol-drift-order-sm-t-force']);
  });

  it('computes module guardrails, sprout rules, invariants, and adjacent black-box protected zones', () => {
    const ir = buildSyntheticIr();
    const l2Guard = buildModuleGuardrails(ir, 'orders', 'L2');
    assert.ok(l2Guard !== null);
    assert.equal(l2Guard.moduleName, '订单履约');
    assert.equal(l2Guard.sproutRequired, false);
    assert.ok(l2Guard.ratchetSummary.includes('共 3 处基线定位'));
    assert.equal(l2Guard.invariantRules.length, 2);
    assert.ok(l2Guard.protectedZones.some((z) => z.modeBadge === '黑盒保护禁区'));
    assert.ok(l2Guard.protectedZones.some((z) => z.modeBadge === '未对齐禁改交接'));
    assert.ok(l2Guard.protectedZones.some((z) => z.modeBadge === '单向调用保护'));

    const l1Guard = buildModuleGuardrails(ir, 'orders', 'L1')!;
    assert.equal(l1Guard.sproutRequired, true);
    assert.deepEqual(l1Guard.entangledPaths, ['src/orders/service.ts']);
  });

  it('builds tier-sensitive solutions and compiles deterministic markdown checklist', () => {
    const ir = buildSyntheticIr();
    const l0Solutions = buildSolutionOptions(ir, 'billing', {});
    assert.equal(l0Solutions.length, 1);
    assert.equal(l0Solutions[0].id, 'sol-freeze-billing');

    const l2Solutions = buildSolutionOptions(ir, 'orders', {});
    assert.ok(l2Solutions.some((s) => s.id === 'sol-matrix-test-orders' && s.defaultChecked));
    const l1Solutions = buildSolutionOptions(ir, 'orders', { orders: 'L1' });
    assert.ok(!l1Solutions.some((s) => s.id === 'sol-matrix-test-orders'));
    const driftL1 = l1Solutions.find((s) => s.id === 'sol-drift-order-sm-t-force')!;
    assert.equal(driftL1.defaultChecked, false);

    const guardrails = buildModuleGuardrails(ir, 'orders', 'L2');
    const compiled = compileActionChecklist(
      ir.project.name,
      '订单履约',
      guardrails,
      l2Solutions,
      new Set(['sol-guardrail-orders']),
    );
    assert.equal(compiled.totalCount, l2Solutions.length);
    assert.equal(compiled.doneCount, 1);
    assert.equal(compiled.groups.length, 3);
    assert.match(compiled.markdown, /# 推进待办清单 — 订单履约（电商交易系统）/);
    assert.match(compiled.markdown, /- \[x\] 落盘模块「订单履约」的新代码控制约束/);
  });
});
