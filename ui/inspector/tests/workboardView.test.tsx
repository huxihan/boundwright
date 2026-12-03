import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import communityIrJson from './fixtures/community-ir.sample.json';
import sampleDiffJson from './fixtures/blueprint-diff.sample.json';
import type { BlueprintDiff, StatechartIR, Workpack } from '../src/types';
import {
  WorkbenchShell,
  formatWorkspaceOptionLabel,
  resolveProjectTitle,
} from '../src/components/WorkbenchShell';
import { BriefPanel } from '../src/components/BriefPanel';
import { WorkboardView } from '../src/components/WorkboardView';
import { buildBrief } from '../src/presentation/brief';

const ir = communityIrJson as unknown as StatechartIR;
const sampleDiff = sampleDiffJson as unknown as BlueprintDiff;

describe('7.1 & 7.4 WorkbenchShell 双视图导航与 BriefPanel 四层简报渲染', () => {
  it('顶层仅提供全景蓝图与演进看板两个入口，无立项工作包时不显示计数且不含旧开关', () => {
    const htmlZero = renderToStaticMarkup(
      <WorkbenchShell
        title="社区系统操作台"
        activeTab="blueprint"
        activeWorkpackCount={0}
        runtimeMode="live"
        gitSync={null}
        modules={ir.modules}
        syncingBranch={false}
        onSelectTab={() => {}}
        onSyncBranch={() => {}}
      >
        <div id="blueprint-view">蓝图</div>
      </WorkbenchShell>,
    );
    assert.match(htmlZero, /data-workspace="blueprint"/);
    assert.match(htmlZero, /data-workspace="workboard"/);
    assert.doesNotMatch(htmlZero, /data-workspace="understanding"|data-workspace="governance"|data-workspace="todos"/);
    assert.doesNotMatch(htmlZero, /工程师明细/);
    assert.doesNotMatch(htmlZero, /data-workboard-count/);

    const htmlTwo = renderToStaticMarkup(
      <WorkbenchShell
        title="社区系统操作台"
        activeTab="workboard"
        activeWorkpackCount={2}
        runtimeMode="live"
        gitSync={null}
        modules={ir.modules}
        syncingBranch={false}
        onSelectTab={() => {}}
        onSyncBranch={() => {}}
      >
        <div />
      </WorkbenchShell>,
    );
    assert.match(htmlTwo, /data-workboard-count[^>]*>2</);

    // 项目标题解析：优先展示项目名称而非冗长蓝图文档副标题；未初始化时回退工作区目录名
    assert.equal(
      resolveProjectTitle('Boundwright', '/Users/dev/boundwright', undefined, 'Boundwright（筑界）自举架构与核心状态协议蓝图'),
      'Boundwright',
    );
    assert.equal(
      resolveProjectTitle('未初始化仓库', '/Users/dev/order-service', undefined, '默认标题'),
      'order-service',
    );

    // 多项目切换器：仅在 mcp-app 且已登记项目 > 1 时展示，同名目录自动补充父目录区分，不干扰顶层视图 data-workspace
    const workspaces = [
      { path: '/Users/dev/team-a/api', name: 'api', branch: 'main' },
      { path: '/Users/dev/team-b/api', name: 'api', branch: 'dev' },
    ];
    assert.equal(formatWorkspaceOptionLabel(workspaces[0], workspaces), 'api（team-a）');
    const htmlMulti = renderToStaticMarkup(
      <WorkbenchShell
        title="api"
        activeTab="blueprint"
        activeWorkpackCount={0}
        runtimeMode="mcp-app"
        gitSync={null}
        modules={ir.modules}
        syncingBranch={false}
        currentWorkspace="/Users/dev/team-a/api"
        workspaces={workspaces}
        onSelectTab={() => {}}
        onSyncBranch={() => {}}
        onSelectWorkspace={() => {}}
      >
        <div />
      </WorkbenchShell>,
    );
    assert.match(htmlMulti, /data-project-title[^>]*>api</);
    assert.match(htmlMulti, /data-project-switcher/);
    assert.match(htmlMulti, /api（team-a）/);
    assert.match(htmlMulti, /api（team-b）/);
  });

  it('未选中任何对象时不展开简报；选中流转时展示四层简报、相关代码与完整核对表折叠入口', () => {
    const empty = renderToStaticMarkup(
      <BriefPanel
        brief={null}
        runtimeMode="live"
        onClose={() => {}}
        onCreateWorkpack={async () => ({})}
      />,
    );
    assert.equal(empty, '');

    const sm = ir.stateMachines.find((x) => x.id === 'post-lifecycle')!;
    const brief = buildBrief(
      { ir, workpacks: [] },
      { kind: 'transition', machineId: 'post-lifecycle', transitionId: 'p-legacy' },
    );
    const html = renderToStaticMarkup(
      <BriefPanel
        brief={brief}
        runtimeMode="live"
        activeMachine={sm}
        onClose={() => {}}
        onCreateWorkpack={async () => ({})}
      />,
    );
    assert.match(html, /data-brief-layer="position"/);
    assert.match(html, /data-brief-layer="status"/);
    assert.match(html, /data-brief-layer="hardening"/);
    assert.match(html, /data-brief-layer="activity"/);
    assert.match(html, /相关代码/);
    assert.match(html, /完整核对表/);
    assert.match(html, /暂无进行中的工作/);
    assert.match(html, /转为修复工作包/);
  });
});

describe('8.2 WorkboardView 分组、四阶段门禁、红绿证据与真实 blueprintDiff 渲染', () => {
  it('渲染进行中与已归档分组、门禁确认与续推入口，并按 1.2 真实契约样例展示进展与回退摘要且隐藏内部编号', () => {
    const activeWp: Workpack = {
      contractVersion: '1.0',
      name: 'fix-post-review',
      title: '修复草稿绕过审核直接发布',
      kind: 'fix',
      adapter: 'openspec',
      location: 'openspec/changes/fix-post-review',
      origin: { moduleIds: ['posts'], refs: ['post-lifecycle#p-legacy'], summary: '绕过内容审核直达发布' },
      stage: 'spec',
      gates: {
        scope: { confirmedAt: '2026-12-01T00:00:00Z', by: 'Alice', digest: 'd-scope' },
        spec: null,
      },
      gateStatus: { scope: 'confirmed', spec: 'pending' },
      docs: { assess: true, spec: true, tasks: true },
      progress: { tasksDone: 1, tasksTotal: 2 },
      tasks: [
        { text: '补充绕过审核拦截测试', done: true },
        { text: '移除直达发布的旁路写入', done: false },
      ],
      evidence: {
        red: [{ testId: 'test_review_gate', at: '2026-12-01T01:00:00Z', exitCode: 1 }],
        green: [{ testId: 'test_review_gate', at: '2026-12-01T02:00:00Z', exitCode: 0 }],
        regression: 'passed',
      },
      impactModuleIds: ['posts', 'diet'],
      specSummary: '草稿必须先提交审核并通过审核后方可发布。',
      specText: '## 业务规则\n草稿必须先进入审核中，审核通过才可进入已发布。',
      blockers: ['规格待确认'],
      boundary: { baselineChanged: false, interceptCount: 1 },
      executionRef: 'ACT-0099',
      resultDiff: sampleDiff,
      updatedAt: '2026-12-01T02:00:00Z',
    };

    const archivedWp: Workpack = {
      ...activeWp,
      name: 'harden-im',
      title: '固化即时通讯重连规则',
      kind: 'harden',
      stage: 'done',
      executionRef: 'ACT-0088',
      resultDiff: {
        ...sampleDiff,
        hasRegression: false,
        regressions: [],
        summary: { progressCount: sampleDiff.progress.length, regressionCount: 0, hasRegression: false },
      },
    };

    const html = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={[activeWp, archivedWp]}
        workpackAdapter={{ selected: 'openspec', configured: true, openspecAvailable: true }}
        selectedWorkpackName="fix-post-review"
        gitSync={null}
        recentEvents={[
          {
            seq: 1,
            eventId: 'ev-1',
            timestamp: '2026-12-01T02:00:00Z',
            type: 'agent.progress',
            intentId: 'ACT-0099',
            summary: '已完成规格初稿等待确认',
          },
        ]}
        blueprintDiff={sampleDiff}
        capabilities={{
          mode: 'live',
          canLaunchConversation: true,
          canOpenWorkspaceFile: false,
          hostKind: 'antigravity',
        }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onCreateWorkpack={async () => ({})}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: true, shortCommand: '/bw workpack fix-post-review' })}
        onSyncBranch={async () => {}}
      />,
    );

    // 进行中 / 已归档分组
    assert.match(html, /进行中（1）/);
    assert.match(html, /已归档（1）/);
    // 四阶段进度条：assess=done, spec=current
    assert.match(html, /data-stage="assess"\s+data-stage-state="done"/);
    assert.match(html, /data-stage="spec"\s+data-stage-state="current"/);
    // 门禁与 Agent 推进入口
    assert.match(html, /确认规格/);
    assert.match(html, /交给 Agent 推进/);
    assert.match(html, /复制续推指令/);
    // 影响模块跳转、规格展开、红绿证据、越界拦截、实时动态
    assert.match(html, /在蓝图中查看/);
    assert.match(html, /展开规格全文/);
    assert.match(html, /先失败 1 次 · 后通过 1 次/);
    assert.match(html, /拦截 1 次越界修改尝试/);
    assert.match(html, /已完成规格初稿等待确认/);
    // 真实 blueprint-diff.sample.json 进展与回退摘要正常渲染
    assert.match(html, /消除 2 处偏差/);
    assert.match(html, /新增 2 处偏差/);
    // 绝不暴露内部执行边界编号 ACT-0099 / ACT-0088
    assert.doesNotMatch(html, /ACT-0099|ACT-0088/);
  });
});
