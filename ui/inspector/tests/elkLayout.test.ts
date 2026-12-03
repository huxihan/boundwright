import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import {
  buildRoundedOrthogonalPath,
  estimateTextPx,
  layoutBoundaryPanorama,
  layoutRuleFlowGraph,
  layoutStatechartGraph,
} from '../src/layout/elkLayout';
import communityIrJson from './fixtures/community-ir.sample.json';
import type { DiagnosticStatus, IrBoundary, IrModule, IrStateMachine, StatechartIR } from '../src/types';

interface Box {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

function overlapArea(a: Box, b: Box, tol = 1.5): number {
  const ox = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
  const oy = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
  return ox > tol && oy > tol ? ox * oy : 0;
}

describe('elkLayout deterministic orthogonal geometry', () => {
  it('estimates CJK/ASCII pixel widths and builds rounded orthogonal SVG paths', () => {
    assert.ok(estimateTextPx('状态机') > estimateTextPx('abc'));
    const path = buildRoundedOrthogonalPath([
      { x: 0, y: 0 },
      { x: 60, y: 0 },
      { x: 60, y: 50 },
    ]);
    assert.match(path, /^M 0\.0 0\.0 L .* Q 60\.0 0\.0 .* L 60\.0 50\.0$/);
  });

  it('produces finite coordinates and collision-free leaf boxes & labels for compound statecharts', async () => {
    const sm: IrStateMachine = {
      id: 'commit-sm',
      ref: 'commit-sm@1',
      name: '原子快照提交流程',
      kind: 'coordination-protocol',
      moduleIds: ['storage'],
      subjectRef: null,
      states: [
        { id: 'start', name: '开始', kind: 'initial', parentStateId: null, regionId: null, claimRefs: [] },
        { id: 'building', name: '候选构建（临时目录）', kind: 'compound', parentStateId: null, regionId: null, claimRefs: [] },
        { id: 'writing', name: '写入文件', kind: 'normal', parentStateId: 'building', regionId: null, claimRefs: [] },
        { id: 'verifying', name: '摘要核验', kind: 'normal', parentStateId: 'building', regionId: null, claimRefs: [] },
        { id: 'published', name: '已原子发布', kind: 'terminal', parentStateId: null, regionId: null, claimRefs: [] },
      ],
      regions: [],
      events: [
        { id: 'write-ok', name: '落盘完成' },
        { id: 'verify-ok', name: '校验通过切换指针' },
        { id: 'io-crash', name: '磁盘中断异常' },
        { id: 'direct-edit', name: '原位篡改已发布快照' },
      ],
      transitions: [
        {
          id: 't-init',
          fromStateId: 'start',
          toStateId: 'writing',
          target: 'writing',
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
          id: 't-step',
          fromStateId: 'writing',
          toStateId: 'verifying',
          target: 'verifying',
          eventId: 'write-ok',
          kind: 'allowed',
          diagnosticStatus: 'VERIFIED',
          reasons: [],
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
          id: 't-pub',
          fromStateId: 'verifying',
          toStateId: 'published',
          target: 'published',
          eventId: 'verify-ok',
          kind: 'allowed',
          diagnosticStatus: 'VERIFIED',
          reasons: [],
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
          fromStateId: 'building',
          toStateId: null,
          target: null,
          eventId: 'io-crash',
          kind: 'allowed',
          diagnosticStatus: 'GAP',
          reasons: ['清理回退待核实'],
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
          id: 't-forb',
          fromStateId: 'published',
          toStateId: null,
          target: null,
          eventId: 'direct-edit',
          kind: 'forbidden',
          diagnosticStatus: 'FORBIDDEN',
          reasons: [],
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
        explored: 4,
        reachable: ['start', 'building', 'writing', 'verifying', 'published'],
        unreachable: [],
        deadlocks: [],
        violations: [],
        complete: true,
        limits: [],
        statement: 'ok',
      },
      summary: {
        VERIFIED: 3,
        PLAN: 0,
        DRIFT: 0,
        GAP: 1,
        FORBIDDEN: 1,
        UNHANDLED_GAP: 0,
        deadlocks: 0,
        unreachable: 0,
        counterexamples: 0,
        nondeterminism: 0,
      },
      structurallyClean: true,
    };

    const allVisible = new Set<DiagnosticStatus>(['VERIFIED', 'PLAN', 'DRIFT', 'GAP', 'FORBIDDEN']);
    for (const direction of ['RIGHT', 'DOWN'] as const) {
      const res = await layoutStatechartGraph(sm, {
        direction,
        visibleStatuses: allVisible,
      });

      assert.ok(Number.isFinite(res.bounds.width) && res.bounds.width > 0);
      assert.ok(Number.isFinite(res.bounds.height) && res.bounds.height > 0);

      const stateNodes = res.nodes.filter((n) => n.type === 'stateNode');
      assert.equal(stateNodes.length, 6); // 5 states + 1 gap:t-gap node

      const leafBoxes: Box[] = [];
      for (const n of stateNodes) {
        assert.ok(Number.isFinite(n.position.x) && Number.isFinite(n.position.y));
        assert.ok((n.width ?? 0) > 0 && (n.height ?? 0) > 0);
        if (n.data.kind !== 'compound') {
          leafBoxes.push({
            id: n.id,
            x: n.position.x,
            y: n.position.y,
            width: n.width!,
            height: n.height!,
          });
        }
      }

      for (let i = 0; i < leafBoxes.length; i += 1) {
        for (let j = i + 1; j < leafBoxes.length; j += 1) {
          assert.equal(
            overlapArea(leafBoxes[i], leafBoxes[j]),
            0,
            `Leaf nodes overlapped (${direction}): ${leafBoxes[i].id} <-> ${leafBoxes[j].id}`,
          );
        }
      }

      const labels: Box[] = [];
      for (const e of res.edges) {
        assert.ok((e.data?.points.length ?? 0) >= 2);
        for (const pt of e.data!.points) {
          assert.ok(Number.isFinite(pt.x) && Number.isFinite(pt.y));
        }
        if (e.data?.labelBox) {
          labels.push({ id: `lbl:${e.id}`, ...e.data.labelBox });
        }
      }
      for (let i = 0; i < labels.length; i += 1) {
        for (let j = i + 1; j < labels.length; j += 1) {
          assert.equal(overlapArea(labels[i], labels[j]), 0, `Edge labels overlapped: ${labels[i].id} <-> ${labels[j].id}`);
        }
        for (const leaf of leafBoxes) {
          assert.equal(overlapArea(labels[i], leaf), 0, `Label overlapped node: ${labels[i].id} <-> ${leaf.id}`);
        }
      }
    }
  });

  it('lays out L0 boundary panorama cards and relation labels without collisions', async () => {
    const modules: IrModule[] = ['orders', 'payments', 'inventory'].map((id) => ({
      id,
      ref: `${id}@1`,
      name: id,
      purpose: `${id} 核心职责`,
      boundary: '公开接口协作',
      status: 'agreed',
      ready: true,
      stateMachineIds: [],
      ownership: { owned: [], entangledDrift: [], sharedInfraReverse: [] },
      smells: [],
      risk: { DRIFT: 0, GAP: 0, UNHANDLED_GAP: 0, counterexamples: 0, deadlocks: 0, unreachable: 0, smells: 0 },
    }));
    const boundaries: IrBoundary[] = [
      {
        id: 'b-1',
        kind: 'relation',
        relationKind: 'handoff',
        moduleIds: ['orders', 'payments'],
        fromModuleIds: ['orders'],
        toModuleIds: ['payments'],
        fromRef: 'orders@1',
        toRef: 'payments@1',
        fromName: 'orders',
        toName: 'payments',
        diagnosticStatus: 'VERIFIED',
        reasons: [],
        aligned: true,
        roles: [],
        claims: [],
        evidenceRefs: [],
      },
      {
        id: 'b-2',
        kind: 'relation',
        relationKind: 'calls',
        moduleIds: ['orders', 'inventory'],
        fromModuleIds: ['orders'],
        toModuleIds: ['inventory'],
        fromRef: 'orders@1',
        toRef: 'inventory@1',
        fromName: 'orders',
        toName: 'inventory',
        diagnosticStatus: 'DRIFT',
        reasons: ['越界调用'],
        aligned: true,
        roles: [],
        claims: [],
        evidenceRefs: [],
      },
    ];
    const res = await layoutBoundaryPanorama(modules, boundaries, {
      direction: 'RIGHT',
      visibleStatuses: new Set<DiagnosticStatus>(['VERIFIED', 'DRIFT', 'PLAN', 'GAP', 'FORBIDDEN']),
    });
    const modNodes = res.nodes.filter((n) => n.type === 'moduleNode');
    assert.equal(modNodes.length, 3);
    assert.equal(res.edges.length, 2);
    for (let i = 0; i < modNodes.length; i += 1) {
      for (let j = i + 1; j < modNodes.length; j += 1) {
        assert.equal(
          overlapArea(
            { id: modNodes[i].id, x: modNodes[i].position.x, y: modNodes[i].position.y, width: modNodes[i].width!, height: modNodes[i].height! },
            { id: modNodes[j].id, x: modNodes[j].position.x, y: modNodes[j].position.y, width: modNodes[j].width!, height: modNodes[j].height! },
          ),
          0,
        );
      }
    }
  });

  it('7.3 generates non-empty collision-free input -> rule -> outcome flow graph for pure-rule modules', async () => {
    const ir = communityIrJson as unknown as StatechartIR;
    // diet 模块无状态机，仅有业务场景、规则与规划
    const dietMod = ir.modules.find((m) => m.id === 'diet')!;
    assert.equal(dietMod.stateMachineIds.length, 0);

    for (const direction of ['RIGHT', 'DOWN'] as const) {
      const res = await layoutRuleFlowGraph(ir, 'diet', { direction });
      const ruleNodes = res.nodes.filter((n) => n.type === 'ruleNode');
      assert.ok(ruleNodes.length >= 3, `纯规则模块节点数不足: ${ruleNodes.length}`);
      const kinds = new Set(ruleNodes.map((n) => n.data.stepKind));
      assert.equal(kinds.has('input'), true);
      assert.equal(kinds.has('rule'), true);
      assert.equal(kinds.has('outcome'), true);
      assert.ok(res.edges.length >= 2, `纯规则模块连线数不足: ${res.edges.length}`);

      const boxes: Box[] = ruleNodes.map((n) => ({
        id: n.id,
        x: n.position.x,
        y: n.position.y,
        width: n.width!,
        height: n.height!,
      }));
      for (let i = 0; i < boxes.length; i += 1) {
        for (let j = i + 1; j < boxes.length; j += 1) {
          assert.equal(overlapArea(boxes[i], boxes[j]), 0, `Rule nodes overlapped: ${boxes[i].id} <-> ${boxes[j].id}`);
        }
      }
    }
  });
});
