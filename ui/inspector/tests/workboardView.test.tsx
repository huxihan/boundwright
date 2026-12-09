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
  resolveWorkspaceKind,
} from '../src/components/WorkbenchShell';
import { BlueprintView } from '../src/components/BlueprintView';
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
      resolveProjectTitle('Boundwright', '/Users/dev/boundwright', undefined, 'Boundwright自举架构与核心状态协议蓝图'),
      'Boundwright',
    );
    assert.equal(
      resolveProjectTitle('未初始化仓库', '/Users/dev/order-service', undefined, '默认标题'),
      'order-service',
    );

    // 多项目切换器：点击项目名触发自定义下拉列表（而非标题+独立 select），带图标与单仓/仓库组类型标签
    const workspaces = [
      { path: '/Users/dev/team-a/api', name: 'api', branch: 'main', workspaceKind: 'single' as const },
      { path: '/Users/dev/team-b/api', name: 'api', branch: 'dev', workspaceKind: 'single' as const },
    ];
    assert.equal(formatWorkspaceOptionLabel(workspaces[0], workspaces), 'api（team-a）');
    assert.equal(resolveWorkspaceKind(workspaces[0]), 'single');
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
        defaultSwitcherOpen
        onSelectTab={() => {}}
        onSyncBranch={() => {}}
        onSelectWorkspace={() => {}}
      >
        <div />
      </WorkbenchShell>,
    );
    assert.doesNotMatch(htmlMulti, /<select[^>]*data-project-switcher/);
    assert.doesNotMatch(htmlMulti, /bw-brand-dot/);
    assert.match(htmlMulti, /data-brand-icon="single"/);
    assert.match(htmlMulti, /data-project-switcher/);
    assert.match(htmlMulti, /data-project-title[^>]*>api</);
    assert.match(htmlMulti, /data-workspace-kind="single"[^>]*>单仓</);
    assert.match(htmlMulti, /data-project-switcher-menu/);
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

    // 模块纯核已过但跨模块壳层未实跑 + 沉淀历史防线计数
    const modBrief = buildBrief(
      {
        ir,
        workbench: {
          hardening: {
            posts: {
              mode: 'active-hardening',
              lastRunPassed: false,
              lastRunAt: '2026-12-03T00:00:00Z',
              coreVerified: true,
              shellStatus: 'unverified',
              activeGuardCount: 2,
            },
          },
        },
        workpacks: [],
      },
      { kind: 'module', moduleId: 'posts' },
    );
    const modHtml = renderToStaticMarkup(
      <BriefPanel
        brief={modBrief}
        runtimeMode="live"
        onClose={() => {}}
        onCreateWorkpack={async () => ({})}
      />,
    );
    assert.match(modHtml, /规则已理清/);
    assert.match(modHtml, /核心逻辑单测已通过，但跨模块契约或外部环境验证尚未实跑/);
    assert.match(modHtml, /data-hardening-guards[^>]*>已沉淀 2 条历史回归防线/);
    assert.doesNotMatch(modHtml, /测试已固化/);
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

  it('4.2 支持勾选「真实场景漏测」、单门禁「确认复盘并开工」、红灯唤醒防线原因展示与离线可复制命令', () => {
    const escapedAssessWp: Workpack = {
      contractVersion: '1.0',
      name: 'fix-penny-escaped',
      title: '修复拆单分摊尾差',
      kind: 'fix',
      fixMode: 'escaped',
      adapter: 'builtin',
      location: '.boundwright/workpacks/items/fix-penny-escaped',
      origin: { moduleIds: ['posts'], refs: [], summary: '联调暴露尾差 0.01 元' },
      stage: 'assess',
      gates: { scope: null, spec: null },
      gateStatus: { scope: 'pending', spec: 'pending' },
      docs: { assess: true, spec: false, tasks: false },
      progress: { tasksDone: 0, tasksTotal: 0 },
      evidence: { red: [], green: [], regression: 'none' },
      impactModuleIds: ['posts'],
      assessSummary: '分摊余数归入末笔子单，沉淀代码级回归防线。',
      specSummary: '',
      blockers: ['漏测复盘待确认'],
      executionRef: null,
      resultDiff: null,
      updatedAt: '2026-12-03T00:00:00Z',
    };

    const htmlSingleGate = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={[escapedAssessWp]}
        selectedWorkpackName="fix-penny-escaped"
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{
          mode: 'static',
          canLaunchConversation: false,
          canOpenWorkspaceFile: false,
          hostKind: 'offline-html',
        }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: false, shortCommand: '/bw workpack fix-penny-escaped' })}
        onSyncBranch={async () => {}}
      />,
    );

    assert.match(htmlSingleGate, /真实场景漏测/);
    assert.match(htmlSingleGate, /data-fix-mode-badge[^>]*>真实场景漏测</);
    assert.match(htmlSingleGate, /确认复盘并开工/);
    assert.match(htmlSingleGate, /漏测复盘摘要/);
    assert.doesNotMatch(htmlSingleGate, />escaped<|>post-hoc</);

    // 红灯触发历史回归防线 + 先红后绿阻塞展示，且不泄漏 guardId 或源文件路径
    const triggeredWp: Workpack = {
      ...escapedAssessWp,
      stage: 'build',
      gates: {
        scope: { confirmedAt: '2026-12-03T00:10:00Z', by: 'Owner', digest: 'd1' },
        spec: { confirmedAt: '2026-12-03T00:10:00Z', by: 'Owner', digest: 'd1' },
      },
      gateStatus: { scope: 'confirmed', spec: 'confirmed' },
      progress: { tasksDone: 1, tasksTotal: 1 },
      evidence: {
        red: [
          {
            testId: 'pytest tests/test_pricing.py',
            at: '2026-12-03T00:20:00Z',
            exitCode: 1,
            triggeredGuards: [
              {
                guardId: 'guard-posts-penny-tail',
                scenario: '3 件商品用券拆单退款出现尾差（guard-posts-penny-tail，`orders/pricing.py:18`）',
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
      blockers: ['有测试最近一次实跑未通过', '触发历史防线：3 件商品用券拆单退款出现尾差'],
    };

    const htmlTriggered = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={[triggeredWp]}
        selectedWorkpackName="fix-penny-escaped"
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{
          mode: 'live',
          canLaunchConversation: true,
          canOpenWorkspaceFile: false,
          hostKind: 'live-http',
        }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: true, shortCommand: '/bw workpack fix-penny-escaped' })}
        onSyncBranch={async () => {}}
      />,
    );

    assert.match(htmlTriggered, /data-triggered-guards/);
    assert.match(htmlTriggered, /触发场景：3 件商品用券拆单退款出现尾差/);
    assert.match(htmlTriggered, /防护原因：分摊余数须归入末笔子单，防止出现负退款金额/);
    assert.match(htmlTriggered, /复盘已由 Owner 确认/);
    assert.doesNotMatch(htmlTriggered, /guard-posts-penny-tail|orders\/pricing\.py/);
  });

  it('9.2 评估阶段聚焦全文与设计脉络并隐藏空白测试噪音、展示创建提示及离线附件降级', () => {
    const assessWp: Workpack = {
      contractVersion: '1.0',
      name: 'wp-ux-assess',
      title: '重构看板评估体验',
      kind: 'feature',
      adapter: 'builtin',
      location: '.boundwright/workpacks/items/wp-ux-assess',
      origin: { moduleIds: ['posts'], refs: [], summary: '涉及模块：帖子管理' },
      painPoint: '点击确认范围前看不到完整评估正文，且反引号吃词',
      attachments: [
        {
          name: 'paste-1.png',
          path: '.boundwright/workpacks/items/wp-ux-assess/attachments/paste-1.png',
          mimeType: 'image/png',
          bytes: 128,
          dataUrl: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
        },
        {
          name: 'large-offline.jpg',
          path: '.boundwright/workpacks/items/wp-ux-assess/attachments/large-offline.jpg',
          mimeType: 'image/jpeg',
          bytes: 409600,
          dataUrl: null,
        },
      ],
      stage: 'assess',
      gates: { scope: null, spec: null },
      gateStatus: { scope: 'pending', spec: 'pending' },
      docs: { assess: true, spec: false, tasks: false },
      progress: { tasksDone: 0, tasksTotal: 0 },
      tasks: [],
      evidence: { red: [], green: [], regression: 'none' },
      impactModuleIds: ['posts'],
      confirmedRationale: [
        {
          moduleId: 'posts',
          moduleName: '帖子模块',
          solution: '帖子必须先审后发',
          design: '状态机门禁独立校验',
        },
      ],
      assessSummary: '修订 `README.md` 与 `项目理解对照页` 说明。',
      assessText:
        '# 影响评估：重构看板评估体验\n\n## 要做什么\n\n- 补齐 `assessText` 评估全文\n- 修复 `项目理解对照页` 反引号吃词\n',
      specSummary: '',
      blockers: ['影响范围待确认'],
      executionRef: null,
      resultDiff: null,
      updatedAt: '2026-12-04T00:00:00Z',
    };

    const htmlAssess = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={[assessWp]}
        selectedWorkpackName="wp-ux-assess"
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{
          mode: 'live',
          canLaunchConversation: true,
          canOpenWorkspaceFile: true,
          hostKind: 'antigravity',
        }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: true, shortCommand: '/bw workpack wp-ux-assess' })}
        onSyncBranch={async () => {}}
      />,
    );

    assert.match(htmlAssess, /data-workpack-create-guide/);
    assert.match(htmlAssess, /<code[^>]*>\/bw-workpack<\/code>/);
    assert.doesNotMatch(htmlAssess, /描述你想改什么/);
    assert.doesNotMatch(htmlAssess, /data-new-workpack-form/);
    // 2) 评估阶段主焦点：呈现痛点原声、内联截图缩略图、超阈值截图路径降级、完整结构化评估正文与设计脉络符合性
    assert.match(htmlAssess, /点击确认范围前看不到完整评估正文/);
    assert.match(htmlAssess, /data:image\/png;base64,/);
    assert.match(htmlAssess, /large-offline\.jpg/);
    assert.match(htmlAssess, /<code[^>]*class="bw-inline-code"[^>]*>assessText<\/code>/);
    assert.match(htmlAssess, /项目理解对照页/);
    assert.match(htmlAssess, /帖子必须先审后发/);
    assert.match(htmlAssess, /状态机门禁独立校验/);
    // 3) 评估阶段无任务与测试记录时隐藏空白「尚无测试实跑记录」噪音卡
    assert.doesNotMatch(htmlAssess, /尚无测试实跑记录/);
  });

  it('9.3 支持四阶段进度条点击回溯历史、越界原地扩权引导、阻塞/替代关联条及内联合并/关闭三态归档', () => {
    const wpBlocker: Workpack = {
      contractVersion: '1.0',
      name: 'wp-core-fix',
      title: '前置核心契约修复',
      kind: 'fix',
      adapter: 'builtin',
      location: '.boundwright/workpacks/items/wp-core-fix',
      origin: { moduleIds: ['posts'], refs: [], summary: '' },
      stage: 'build',
      gates: {
        scope: { confirmedAt: '2026-12-03T01:00:00Z', by: 'Alice', digest: 'd1' },
        spec: { confirmedAt: '2026-12-03T02:00:00Z', by: 'Alice', digest: 'd2' },
      },
      gateStatus: { scope: 'confirmed', spec: 'confirmed' },
      docs: { assess: true, spec: true, tasks: true },
      progress: { tasksDone: 1, tasksTotal: 2 },
      tasks: [{ text: '修复契约', done: true }, { text: '补齐校验', done: false }],
      evidence: { red: [{ testId: 't1', at: 't', exitCode: 1 }], green: [], regression: 'none' },
      impactModuleIds: ['posts'],
      assessText: '## 历史评估全文\n最初只评估了 `posts` 模块。',
      specSummary: '修复前置契约',
      specText: '## 历史规格全文\n前置契约细则。',
      boundary: { baselineChanged: false, interceptCount: 2 },
      executionRef: 'ACT-0101',
      resultDiff: null,
      updatedAt: '2026-12-04T01:00:00Z',
    };

    const wpBlocked: Workpack = {
      ...wpBlocker,
      name: 'wp-follow-feat',
      title: '依赖前置的看板优化',
      kind: 'feature',
      stage: 'spec',
      boundary: { baselineChanged: false, interceptCount: 0 },
      relations: {
        blockedBy: ['wp-core-fix'],
        supersedes: ['wp-old-dup'],
        supersededBy: null,
      },
      executionRef: null,
    };

    const wpCompleted: Workpack = {
      ...wpBlocker,
      name: 'wp-done-ok',
      title: '已通过验收工作包',
      stage: 'done',
      resolution: 'completed',
      executionRef: null,
    };
    const wpSuperseded: Workpack = {
      ...wpBlocker,
      name: 'wp-old-dup',
      title: '早期重复拆分的旧包',
      stage: 'done',
      resolution: 'superseded',
      relations: { blockedBy: [], supersedes: [], supersededBy: 'wp-follow-feat' },
      executionRef: null,
    };
    const wpCancelled: Workpack = {
      ...wpBlocker,
      name: 'wp-dropped',
      title: '已放弃的临时方案',
      stage: 'done',
      resolution: 'cancelled',
      archiveReason: '需求方向调整关闭',
      executionRef: null,
    };

    const allWps = [wpBlocked, wpBlocker, wpCompleted, wpSuperseded, wpCancelled];

    // A) 在 build 阶段回看 assess 历史阶段 + 越界拦截原地扩权推荐动作
    const extraBacktrackProps: Record<string, unknown> = { initialViewingStage: 'assess' };
    const htmlBacktrack = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={allWps}
        selectedWorkpackName="wp-core-fix"
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{ mode: 'live', canLaunchConversation: true, canOpenWorkspaceFile: false, hostKind: 'live' }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: true, shortCommand: '/bw workpack wp-core-fix' })}
        onSyncBranch={async () => {}}
        {...extraBacktrackProps}
      />,
    );
    // 进度条节点为可点击 button，展示历史回看横幅与历史评估全文，并提供「在当前工作包增补影响范围（推荐）」
    assert.match(htmlBacktrack, /<button[^>]*data-stage="assess"/);
    assert.match(htmlBacktrack, /data-history-stage-banner/);
    assert.match(htmlBacktrack, /返回当前阶段/);
    assert.match(htmlBacktrack, /最初只评估了/);
    assert.match(htmlBacktrack, /在当前工作包增补影响范围（推荐）/);
    // 左侧列表：受阻包带「等待前置修复」标签，已归档区分「已完成」「已并入」「已关闭」
    assert.match(htmlBacktrack, /data-blocked-badge[^>]*>等待前置修复</);
    assert.match(htmlBacktrack, /data-resolution-badge="completed"[^>]*>已完成</);
    assert.match(htmlBacktrack, /data-resolution-badge="superseded"[^>]*>已并入</);
    assert.match(htmlBacktrack, /data-resolution-badge="cancelled"[^>]*>已关闭</);

    // B) 选中含关联关系的 wp-follow-feat 并展开内联归档面板
    const extraArchiveProps: Record<string, unknown> = { initialArchiveOpen: true };
    const htmlRelations = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={allWps}
        selectedWorkpackName="wp-follow-feat"
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{ mode: 'live', canLaunchConversation: true, canOpenWorkspaceFile: false, hostKind: 'live' }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: true, shortCommand: '/bw workpack wp-follow-feat' })}
        onSyncBranch={async () => {}}
        {...extraArchiveProps}
      />,
    );
    assert.match(htmlRelations, /data-relation-strip/);
    assert.match(htmlRelations, /前置阻塞：前置核心契约修复/);
    assert.match(htmlRelations, /替代自：早期重复拆分的旧包/);
    assert.match(htmlRelations, /data-archive-panel/);
    assert.match(htmlRelations, /并入已有工作包/);
    assert.match(htmlRelations, /直接关闭/);
    assert.doesNotMatch(htmlRelations, /ACT-0101/);
  });

  it('10.2 支持顶栏 SDD 配置器、escaped 三步无空壳进度条、内聚轨两步流与升挡横幅、基准趋势卡及净度/盲审验收摘要', () => {
    // 1) 真实漏测工作包：三步「漏测复盘 → 复现与修复 → 防线入账」，绝不渲染 data-stage="spec" 空壳步骤
    const escapedWp = {
      contractVersion: '1.0',
      name: 'fix-escaped-3step',
      title: '修复优惠券并发超扣漏测',
      kind: 'fix',
      fixMode: 'escaped',
      track: 'escaped',
      adapter: 'openspec',
      location: 'openspec/changes/fix-escaped-3step',
      origin: { moduleIds: ['posts'], refs: [], summary: '线上并发复现' },
      stage: 'assess',
      gates: { scope: null, spec: null },
      gateStatus: { scope: 'pending', spec: 'pending' },
      docs: { assess: true, spec: false, tasks: false },
      progress: { tasksDone: 0, tasksTotal: 0 },
      evidence: { red: [], green: [], regression: 'none' },
      impactModuleIds: ['posts'],
      assessSummary: '补充并发锁断言与防线。',
      specSummary: '',
      executionRef: null,
      resultDiff: null,
      updatedAt: '2026-12-04T02:00:00Z',
    } as unknown as Workpack;

    const sddExtraProps: Record<string, unknown> = {
      sddConfig: {
        contractVersion: '1.0',
        adapter: 'openspec',
        configured: true,
        source: 'config',
        builtinRoot: '.boundwright/workpacks/items',
        autoSyncOpenspec: true,
        openspecAvailable: true,
        openspecRoot: true,
        openspecConfigPath: 'openspec/config.yaml',
        openspecGuidanceSynced: true,
      },
      initialSddConfigOpen: true,
    };

    const htmlEscapedAndSdd = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={[escapedWp]}
        workpackAdapter={{ selected: 'openspec', configured: true, openspecAvailable: true }}
        selectedWorkpackName="fix-escaped-3step"
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{ mode: 'static', canLaunchConversation: false, canOpenWorkspaceFile: false, hostKind: 'offline' }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: false, shortCommand: '/bw workpack fix-escaped-3step' })}
        onSyncBranch={async () => {}}
        {...sddExtraProps}
      />,
    );

    assert.match(htmlEscapedAndSdd, /data-sdd-config-toggle/);
    assert.match(htmlEscapedAndSdd, /SDD：OpenSpec/);
    assert.match(htmlEscapedAndSdd, /data-sdd-configurator/);
    assert.match(htmlEscapedAndSdd, /bw workpack config/);
    // 三步进度条无 spec 空壳步
    assert.match(htmlEscapedAndSdd, /漏测复盘/);
    assert.match(htmlEscapedAndSdd, /复现与修复/);
    assert.match(htmlEscapedAndSdd, /防线入账/);
    assert.doesNotMatch(htmlEscapedAndSdd, /data-stage="spec"/);

    // 2) 性能调优内聚快车道工作包：两步进度条 + 基准指标演进卡 + 无「先失败 0 次」误导告警
    const tuneWp = {
      contractVersion: '1.0',
      name: 'tune-feed-query',
      title: '优化推荐流查询延迟',
      kind: 'tune',
      track: 'cohesive',
      adapter: 'builtin',
      location: '.boundwright/workpacks/items/tune-feed-query',
      origin: { moduleIds: ['posts'], refs: [], summary: '单模块私有查询缓存优化' },
      stage: 'build',
      gates: { scope: null, spec: null },
      progress: { tasksDone: 2, tasksTotal: 2 },
      tasks: [{ text: '采集基线延迟', done: true }, { text: '引入批处理预取', done: true }],
      evidence: {
        red: [],
        green: [{ testId: 'pytest tests/test_feed_perf.py', at: '2026-12-04T03:00:00Z', exitCode: 0 }],
        redBeforeGreen: false,
        regression: 'passed',
      },
      benchmark: {
        metricName: 'p95_latency',
        unit: 'ms',
        direction: 'lower',
        baselineValue: 180,
        bestValue: 64,
        latestValue: 68,
        deltaPct: -62.22,
        rounds: 3,
        rollbacks: 1,
      },
      impactModuleIds: ['posts'],
      specSummary: '',
      executionRef: 'ACT-0201',
      resultDiff: null,
      updatedAt: '2026-12-04T03:10:00Z',
    } as unknown as Workpack;

    const htmlTune = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={[tuneWp]}
        selectedWorkpackName="tune-feed-query"
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{ mode: 'live', canLaunchConversation: true, canOpenWorkspaceFile: false, hostKind: 'live' }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: true, shortCommand: '/bw workpack tune-feed-query' })}
        onSyncBranch={async () => {}}
      />,
    );

    assert.match(htmlTune, /受控自动演进/);
    assert.match(htmlTune, /净度与回归核验/);
    assert.doesNotMatch(htmlTune, /data-stage="assess"|data-stage="spec"/);
    assert.doesNotMatch(htmlTune, /先失败\s*0\s*次|缺少先失败后通过/);
    assert.match(htmlTune, /data-benchmark-card/);
    assert.match(htmlTune, /p95_latency/);
    assert.match(htmlTune, /180\s*ms/);
    assert.match(htmlTune, /64\s*ms/);
    assert.match(htmlTune, /-62\.22%/);
    assert.doesNotMatch(htmlTune, /ACT-0201/);

    // 3) 内聚重构触碰公开入口自动升挡 + 跨模块高危验收展示 Unslop 代码净度与独立盲审回执
    const escalatedWp = {
      ...tuneWp,
      name: 'refactor-post-entry',
      title: '收敛帖子私有装配层',
      kind: 'refactor',
      track: 'standard',
      escalatedToSpec: true,
      escalationReason: '施工触碰公开交接入口，已自动升挡挂起',
      stage: 'spec',
      docs: { assess: false, spec: true, tasks: true },
      gateStatus: { scope: 'pending', spec: 'pending' },
      specText: '## 接口变更说明\n补充导出门面兼容参数。',
      executionRef: null,
    } as unknown as Workpack;

    const verifyHighRiskWp = {
      ...tuneWp,
      name: 'feat-cross-mod-sync',
      title: '跨模块饮食与帖子联动归档',
      kind: 'feature',
      track: 'standard',
      stage: 'verify',
      gates: {
        scope: { confirmedAt: 't', by: 'Owner', digest: 'd1' },
        spec: { confirmedAt: 't', by: 'Owner', digest: 'd2' },
      },
      gateStatus: { scope: 'confirmed', spec: 'confirmed' },
      evidence: {
        red: [{ testId: 't', at: 't', exitCode: 1 }],
        green: [{ testId: 't', at: 't', exitCode: 0 }],
        redBeforeGreen: true,
        regression: 'passed',
      },
      benchmark: null,
      hygiene: {
        addedLines: 42,
        deletedLines: 68,
        netLines: -26,
        bareExceptCount: 0,
        trivialWrapperCount: 0,
        deepNestingCount: 0,
        clean: true,
        warnings: [],
      },
      requiresBlindAudit: true,
      blindAudit: {
        required: true,
        status: 'passed',
        verdict: 'passed',
        digestCurrent: true,
        scenarios: ['帖子撤回后饮食卡片引用同步失效降级', '重复归档请求保持幂等'],
        blockingFindings: [],
        summary: '跨模块状态联动边界均已有强断言覆盖',
        auditor: 'blind-auditor',
        auditedAt: '2026-12-04T04:00:00Z',
      },
      impactModuleIds: ['posts', 'diet'],
      executionRef: null,
    } as unknown as Workpack;

    const htmlEscalated = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={[escalatedWp, verifyHighRiskWp]}
        selectedWorkpackName="refactor-post-entry"
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{ mode: 'live', canLaunchConversation: true, canOpenWorkspaceFile: false, hostKind: 'live' }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: true, shortCommand: '/bw workpack refactor-post-entry' })}
        onSyncBranch={async () => {}}
      />,
    );
    assert.match(htmlEscalated, /data-escalation-banner/);
    assert.match(htmlEscalated, /升挡确认规格/);

    const htmlVerify = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={[escalatedWp, verifyHighRiskWp]}
        selectedWorkpackName="feat-cross-mod-sync"
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{ mode: 'live', canLaunchConversation: true, canOpenWorkspaceFile: false, hostKind: 'live' }}
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: true, shortCommand: '/bw workpack feat-cross-mod-sync' })}
        onSyncBranch={async () => {}}
      />,
    );
    assert.match(htmlVerify, /data-hygiene-card/);
    assert.match(htmlVerify, /净瘦身\s*26\s*行|-26/);
    assert.match(htmlVerify, /data-blind-audit-card/);
    assert.match(htmlVerify, /独立盲审通过/);
    assert.match(htmlVerify, /帖子撤回后饮食卡片引用同步失效降级/);
  });

  it('WorkbenchShell 在 live 与 mcp-app 模式下均支持按当前项目组与全局已注册项目分组切换，BriefPanel 展示跨仓契约与未检出降级', () => {
    const groupedWorkspaces = [
      {
        path: '/suite/acme-web',
        name: 'acme-web',
        alias: 'acme-web',
        branch: 'main',
        groupId: 'acme',
        groupName: 'Acme 电商组',
        inCurrentGroup: true,
      },
      {
        path: '/suite/acme-api',
        name: 'acme-api',
        alias: 'acme-api',
        branch: 'feat/orders',
        groupId: 'acme',
        groupName: 'Acme 电商组',
        inCurrentGroup: true,
      },
      {
        path: '/other/blog-cli',
        name: 'blog-cli',
        branch: 'main',
        inCurrentGroup: false,
      },
    ];

    const liveSwitcherHtml = renderToStaticMarkup(
      <WorkbenchShell
        title="acme-web"
        activeTab="blueprint"
        activeWorkpackCount={0}
        runtimeMode="live"
        gitSync={null}
        modules={ir.modules}
        syncingBranch={false}
        currentWorkspace="/suite/acme-web"
        workspaces={groupedWorkspaces as never}
        defaultSwitcherOpen
        onSelectTab={() => {}}
        onSyncBranch={() => {}}
        onSelectWorkspace={() => {}}
      >
        <div />
      </WorkbenchShell>,
    );
    assert.match(liveSwitcherHtml, /data-project-switcher/);
    assert.match(liveSwitcherHtml, /data-brand-icon="group"/);
    assert.match(liveSwitcherHtml, /data-workspace-kind="group"[^>]*>仓库组</);
    assert.match(liveSwitcherHtml, /data-switcher-group="当前仓库组 · Acme 电商组"/);
    assert.match(liveSwitcherHtml, /data-switcher-group="其他已注册项目"/);
    assert.match(liveSwitcherHtml, /acme-api/);
    assert.match(liveSwitcherHtml, /feat\/orders/);
    assert.match(liveSwitcherHtml, /blog-cli/);
    assert.match(liveSwitcherHtml, /data-workspace-kind="single"/);

    const modBrief = buildBrief(
      {
        ir,
        workbench: {
          federation: {
            contractVersion: '1.0',
            repo: 'acme-web',
            publishedContracts: [
              {
                contractId: 'posts.feed.v1',
                moduleId: 'posts',
                kind: 'http-api',
                title: '帖子流公开查询接口',
              },
            ],
            peerLinks: [
              {
                linkId: 'peer-posts-api',
                localModuleId: 'posts',
                direction: 'consumes',
                title: '调用内容审核微服务',
                peerRef: { repo: 'acme-api', moduleId: 'audit', contractId: 'audit.check.v1' },
                status: 'RESOLVED',
                targetWorkspacePath: '/suite/acme-api',
                targetBranch: 'feat/orders',
              },
              {
                linkId: 'peer-posts-missing',
                localModuleId: 'posts',
                direction: 'consumes',
                title: '调用归档冷存服务',
                peerRef: { repo: 'cold-archive', moduleId: 'vault' },
                status: 'UNRESOLVED_PEER',
                targetWorkspacePath: null,
              },
            ],
            consumedByPeers: [
              {
                linkId: 'peer-admin-posts',
                repo: 'acme-admin',
                workspacePath: '/suite/acme-admin',
                callerModuleId: 'moderation-panel',
                targetModuleId: 'posts',
                contractId: 'posts.feed.v1',
                title: '运营后台抽检动态流',
              },
            ],
          },
        } as never,
        workpacks: [],
      },
      { kind: 'module', moduleId: 'posts' },
    );

    const briefHtml = renderToStaticMarkup(
      <BriefPanel
        brief={modBrief}
        runtimeMode="live"
        federation={
          {
            contractVersion: '1.0',
            repo: 'acme-web',
            publishedContracts: [
              {
                contractId: 'posts.feed.v1',
                moduleId: 'posts',
                kind: 'http-api',
                title: '帖子流公开查询接口',
              },
            ],
            peerLinks: [
              {
                linkId: 'peer-posts-api',
                localModuleId: 'posts',
                direction: 'consumes',
                title: '调用内容审核微服务',
                peerRef: { repo: 'acme-api', moduleId: 'audit', contractId: 'audit.check.v1' },
                status: 'RESOLVED',
                targetWorkspacePath: '/suite/acme-api',
                targetBranch: 'feat/orders',
              },
              {
                linkId: 'peer-posts-missing',
                localModuleId: 'posts',
                direction: 'consumes',
                title: '调用归档冷存服务',
                peerRef: { repo: 'cold-archive', moduleId: 'vault' },
                status: 'UNRESOLVED_PEER',
                targetWorkspacePath: null,
              },
            ],
            consumedByPeers: [
              {
                linkId: 'peer-admin-posts',
                repo: 'acme-admin',
                workspacePath: '/suite/acme-admin',
                callerModuleId: 'moderation-panel',
                targetModuleId: 'posts',
                contractId: 'posts.feed.v1',
                title: '运营后台抽检动态流',
              },
            ],
          } as never
        }
        onNavigatePeer={() => {}}
        onClose={() => {}}
        onCreateWorkpack={async () => ({})}
      />,
    );
    assert.match(briefHtml, /data-brief-federation/);
    assert.match(briefHtml, /acme-api:audit#audit\.check\.v1/);
    assert.match(briefHtml, /本地未检出/);
    assert.match(briefHtml, /acme-admin:moderation-panel/);
  });

  it('未初始化仓库在全景页展示清晰扫描引导，进入候选模块后隐藏顶部重复横幅并提供直接扫描按钮而非误标黑盒保护', () => {
    const bootstrapIr: StatechartIR = {
      ...ir,
      model: { modelId: 'uninitialized-bootstrap', contractVersion: '1.0', revision: 0, digest: '0'.repeat(64) },
      project: { id: 'pengcook', name: 'pengcook' },
      scope: '当前仓库尚未生成蓝图快照：请选择 1 个候选模块开始扫描生成首份蓝图。',
      readyModuleIds: [],
      modules: [
        {
          id: 'pengcook-ai',
          ref: 'pengcook-ai@0',
          name: 'pengcook-ai',
          purpose: '候选业务目录 `pengcook-ai/`',
          boundary: '待初始化扫描确认边界',
          status: 'candidate',
          ready: false,
          stateMachineIds: [],
          ownership: { owned: [], entangledDrift: [], sharedInfraReverse: [] },
          smells: [],
          risk: { DRIFT: 0, GAP: 0, UNHANDLED_GAP: 0, counterexamples: 0, deadlocks: 0, unreachable: 0, smells: 0 },
        },
        {
          id: 'pengcook-api',
          ref: 'pengcook-api@0',
          name: 'pengcook-api',
          purpose: '候选业务目录 `pengcook-api/`',
          boundary: '待初始化扫描确认边界',
          status: 'candidate',
          ready: false,
          stateMachineIds: [],
          ownership: { owned: [], entangledDrift: [], sharedInfraReverse: [] },
          smells: [],
          risk: { DRIFT: 0, GAP: 0, UNHANDLED_GAP: 0, counterexamples: 0, deadlocks: 0, unreachable: 0, smells: 0 },
        },
      ],
      boundaries: [],
      stateMachines: [],
    };

    const panoramaHtml = renderToStaticMarkup(
      <BlueprintView
        ir={bootstrapIr}
        workpacks={[]}
        runtimeMode="mcp-app"
        canOpenFile={true}
        activeModuleId={null}
        impactOrigin={null}
        submittingClusterId={null}
        submittingQuickstart={false}
        onNotice={() => {}}
        onChangeModule={() => {}}
        onChangeImpact={() => {}}
        onOpenWorkpack={() => {}}
        onCreateWorkpack={async () => ({})}
        onClarifyOrphan={async () => {}}
        onSubmitQuickstartScope={async () => {}}
        onOpenWorkspaceFile={() => {}}
      />,
    );
    assert.match(panoramaHtml, /id="quickstart-banner"/);
    assert.match(panoramaHtml, /尚未生成蓝图 · 选择范围批量生成/);
    assert.match(panoramaHtml, /data-scope-chip="pengcook-ai"/);
    assert.match(panoramaHtml, /data-scope-chip="pengcook-api"/);
    assert.match(panoramaHtml, /全仓批量生成蓝图（2 个模块）/);
    assert.doesNotMatch(panoramaHtml, /开始极速破冰/);

    const groupOverviewHtml = renderToStaticMarkup(
      <BlueprintView
        ir={{
          ...bootstrapIr,
          model: { modelId: 'group-overview:pengcook', contractVersion: '1.0', revision: 2, digest: '0'.repeat(64) },
          readyModuleIds: ['pengcook-ai', 'pengcook-api'],
        }}
        workbench={{
          groupOverview: {
            groupId: 'pengcook',
            groupName: 'pengcook',
            rootDir: '/suite/pengcook',
            totalRepos: 2,
            mappedRepos: 2,
            unmappedRepos: 0,
            repos: [
              {
                id: 'pengcook-ai',
                name: 'pengcook-ai',
                relPath: './pengcook-ai',
                path: '/suite/pengcook/pengcook-ai',
                branch: 'main',
                hasBlueprint: true,
                blueprintRevision: 2,
                moduleCount: 3,
                readyModuleCount: 3,
                driftCount: 0,
                pendingCount: 0,
                summary: 'AI 菜谱推理服务',
              },
              {
                id: 'pengcook-api',
                name: 'pengcook-api',
                relPath: './pengcook-api',
                path: '/suite/pengcook/pengcook-api',
                branch: 'main',
                hasBlueprint: true,
                blueprintRevision: 1,
                moduleCount: 4,
                readyModuleCount: 4,
                driftCount: 0,
                pendingCount: 0,
                summary: '后端主接口',
              },
            ],
          },
        }}
        workpacks={[]}
        runtimeMode="mcp-app"
        canOpenFile={true}
        activeModuleId={null}
        impactOrigin={null}
        submittingClusterId={null}
        submittingQuickstart={false}
        onNotice={() => {}}
        onChangeModule={() => {}}
        onChangeImpact={() => {}}
        onOpenWorkpack={() => {}}
        onCreateWorkpack={async () => ({})}
        onClarifyOrphan={async () => {}}
        onSubmitQuickstartScope={async () => {}}
        onOpenWorkspaceFile={() => {}}
      />,
    );
    assert.match(groupOverviewHtml, /data-group-overview-banner/);
    assert.match(groupOverviewHtml, /已自动聚合全部 2\/2 个子仓蓝图/);
    assert.doesNotMatch(groupOverviewHtml, /id="quickstart-banner"/);

    const moduleHtml = renderToStaticMarkup(
      <BlueprintView
        ir={bootstrapIr}
        workpacks={[]}
        runtimeMode="mcp-app"
        canOpenFile={true}
        activeModuleId="pengcook-api"
        impactOrigin={null}
        submittingClusterId={null}
        submittingQuickstart={false}
        onNotice={() => {}}
        onChangeModule={() => {}}
        onChangeImpact={() => {}}
        onOpenWorkpack={() => {}}
        onCreateWorkpack={async () => ({})}
        onClarifyOrphan={async () => {}}
        onSubmitQuickstartScope={async () => {}}
        onOpenWorkspaceFile={() => {}}
      />,
    );
    assert.doesNotMatch(moduleHtml, /id="quickstart-banner"/);
    assert.doesNotMatch(moduleHtml, /该模块当前处于黑盒保护边界/);
    assert.match(moduleHtml, /待建图/);
    assert.match(moduleHtml, /pengcook-api · 尚未建图/);
    assert.match(moduleHtml, /data-action="quickstart-active-module"/);
    assert.match(moduleHtml, /扫描「pengcook-api」并生成蓝图/);
  });
});
