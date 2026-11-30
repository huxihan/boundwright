import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import {
  buildSpotlightIssues,
  cleanModuleName,
  compactEdgeAction,
  humanizeGovAdvice,
  humanizeGuardText,
  humanizeInlineCodeRefs,
  moduleAttentionCount,
  splitDisplayTitle,
  summarizeMachinePlain,
} from '../src/i18n/humanize';
import type { IrModule, IrStateMachine } from '../src/types';

describe('humanize pure helpers', () => {
  it('masks inline code line refs in reader mode and preserves them in engineer mode', () => {
    const raw = '在 orders/service.ts:42-58 直接改写状态';
    assert.equal(humanizeInlineCodeRefs(raw, false), '在 现有代码逻辑 直接改写状态');
    assert.equal(humanizeInlineCodeRefs(raw, true), raw);
  });

  it('humanizes opaque guard ids vs natural guard sentences', () => {
    assert.equal(humanizeGuardText('rule-pay-ok@1', false), '满足该阶段既定前置业务校验规则');
    assert.equal(humanizeGuardText('rule-pay-ok@1', true), 'rule-pay-ok@1');
    assert.equal(
      humanizeGuardText('库存校验 src/stock.py:12 通过', false),
      '库存校验 现有代码逻辑 通过',
    );
  });

  it('maps governance pattern advice by mode', () => {
    const reader = humanizeGovAdvice(
      'functional-core-imperative-shell',
      'Functional Core',
      '抽离 src/core.ts:10',
      false,
    );
    assert.equal(reader.title, '业务判断与读写副作用分离');
    const eng = humanizeGovAdvice(
      'functional-core-imperative-shell',
      'Functional Core',
      '抽离 src/core.ts:10',
      true,
    );
    assert.equal(eng.title, 'Functional Core');
    assert.equal(eng.advice, '抽离 src/core.ts:10');
  });

  it('cleans candidate suffixes only for ready or agreed modules and splits titles', () => {
    const baseMod: IrModule = {
      id: 'orders',
      ref: 'orders@1',
      name: '订单履约（候选）',
      purpose: '管理订单',
      boundary: '仅经公开服务改状态',
      status: 'candidate',
      ready: false,
      stateMachineIds: [],
      ownership: { owned: [], entangledDrift: [], sharedInfraReverse: [] },
      smells: [],
      risk: { DRIFT: 1, GAP: 2, UNHANDLED_GAP: 0, counterexamples: 1, deadlocks: 1, unreachable: 0, smells: 0 },
    };
    assert.equal(cleanModuleName(baseMod), '订单履约（候选）');
    assert.equal(cleanModuleName({ ...baseMod, ready: true }), '订单履约');
    assert.equal(moduleAttentionCount(baseMod), 5);

    assert.deepEqual(splitDisplayTitle('候选构建（并发写锁区）'), {
      primary: '候选构建',
      secondary: '并发写锁区',
    });
    assert.deepEqual(splitDisplayTitle('已发布'), { primary: '已发布', secondary: '' });
  });

  it('compacts edge labels and derives spotlight issues for violations, gaps, and deadlocks', () => {
    const compacted = compactEdgeAction('[DRIFT] 管理员强制跳过审核直接发布长标题动作（存量逻辑）', 10);
    assert.ok(!compacted.includes('[DRIFT]'));
    assert.ok(compacted.endsWith('…'));

    const sm: IrStateMachine = {
      id: 'post-sm',
      ref: 'post-sm@1',
      name: '帖子发布状态机',
      kind: 'entity-lifecycle',
      moduleIds: ['posts'],
      subjectRef: 'post@1',
      states: [
        { id: 'draft', name: '草稿', kind: 'normal', parentStateId: null, regionId: null, claimRefs: [] },
        { id: 'published', name: '已发布', kind: 'terminal', parentStateId: null, regionId: null, claimRefs: [] },
        { id: 'stuck', name: '卡住中', kind: 'normal', parentStateId: null, regionId: null, claimRefs: [] },
      ],
      regions: [],
      events: [
        { id: 'force-pub', name: '强制直发' },
        { id: 'timeout', name: '超时回调' },
      ],
      transitions: [
        {
          id: 't-drift',
          fromStateId: 'draft',
          toStateId: 'published',
          target: 'published',
          eventId: 'force-pub',
          kind: 'allowed',
          diagnosticStatus: 'DRIFT',
          reasons: ['绕过审核'],
          entry: false,
          inheritedScope: [],
          guardRefs: [],
          guards: [],
          claims: [],
          evidenceRefs: [],
          conformance: { status: 'conflicts-intent', reason: 'posts/api.ts:88 绕过审核' },
          codeUnits: [],
          gaps: [],
          questions: [],
        },
        {
          id: 't-gap',
          fromStateId: 'draft',
          toStateId: null,
          target: null,
          eventId: 'timeout',
          kind: 'allowed',
          diagnosticStatus: 'GAP',
          reasons: ['去向未定'],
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
      ],
      invariants: [],
      matrix: [],
      verification: {
        explored: 3,
        reachable: ['draft', 'published', 'stuck'],
        unreachable: [],
        deadlocks: [{ stateId: 'stuck', reason: '无任何出边' }],
        violations: [
          {
            invariantId: 'inv-audit',
            kind: 'required-guard',
            targetStateId: 'published',
            missingGuardRefs: ['rule-audit@1'],
            claimRefs: [],
            shortestCounterexample: [
              {
                transitionIds: ['t-drift'],
                eventId: 'force-pub',
                fromStateId: 'draft',
                toStateId: 'published',
                diagnostics: ['DRIFT'],
              },
            ],
            transitionIds: ['t-drift'],
            events: ['force-pub'],
          },
        ],
        complete: true,
        limits: [],
        statement: '有界状态检验完成',
      },
      summary: {
        VERIFIED: 1,
        PLAN: 0,
        DRIFT: 1,
        GAP: 1,
        FORBIDDEN: 0,
        UNHANDLED_GAP: 0,
        deadlocks: 1,
        unreachable: 0,
        counterexamples: 1,
        nondeterminism: 0,
      },
      structurallyClean: false,
    };

    assert.match(summarizeMachinePlain(sm), /1 处实现偏差/);
    const spots = buildSpotlightIssues(sm);
    assert.equal(spots.length, 3);
    assert.equal(spots[0].severity, 'drift');
    assert.ok(spots[0].detail.includes('现有代码'));
    assert.equal(spots[1].severity, 'gap');
    assert.ok(spots[1].nodeIds.includes('gap:t-gap'));
    assert.equal(spots[2].severity, 'warning');
  });
});
