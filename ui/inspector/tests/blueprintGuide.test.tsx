import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import communityIrJson from './fixtures/community-ir.sample.json';
import type { IrRationaleProjection, RationaleLayer, StatechartIR } from '../src/types';
import {
  buildCleanupWorkpackTitle,
  buildModuleRationaleStrip,
  buildPanoramaGuide,
  computeGuideFocus,
  findActiveCleanupWorkpack,
  resolvePanoramaHighlight,
} from '../src/presentation/guide';
import { computeSystemImpact, impactOriginFromModule } from '../src/presentation/impact';
import { moduleHealthCounts } from '../src/presentation/health';
import { BlueprintGuide } from '../src/components/BlueprintGuide';
import { RationaleStrip } from '../src/components/RationaleStrip';
import { CollapsibleMatrix } from '../src/components/CollapsibleMatrix';

const baseIr = communityIrJson as unknown as StatechartIR;

function makeLayer(partial: Partial<RationaleLayer> & Pick<RationaleLayer, 'status'>): RationaleLayer {
  return {
    targetId: null,
    statement: '',
    sourceKinds: [],
    basis: '',
    paths: [],
    confirmation: null,
    conflict: null,
    missingReason: null,
    ...partial,
  };
}

function makeIrWithRationale(opts?: {
  allConfirmed?: boolean;
  withoutStages?: boolean;
}): StatechartIR {
  const allConfirmed = Boolean(opts?.allConfirmed);
  const withoutStages = Boolean(opts?.withoutStages);
  const rationale: IrRationaleProjection = {
    project: {
      problem: makeLayer({
        targetId: 'rationale:project:problem',
        statement: '集中呈现社区业务边界与状态迁移，防止跨模块隐式耦合。',
        status: 'confirmed',
        sourceKinds: ['owner'],
        basis: '负责人确认目标',
        confirmation: { actor: 'Alice', date: '2026-12-01T00:00:00Z' },
      }),
      approach: makeLayer({
        targetId: 'rationale:project:approach',
        statement: '按内容生命周期、即时消息与饮食推荐拆分为独立边界交接。',
        status: allConfirmed ? 'confirmed' : 'inferred',
        sourceKinds: [allConfirmed ? 'owner' : 'inference'],
        basis: '根据模块交接方向推演',
        paths: ['src/posts/service.ts'],
      }),
      design: makeLayer({
        status: 'missing',
        missingReason: '尚未补充项目级总体设计约束',
      }),
      stageSource: withoutStages ? 'handoff' : 'stages',
      stages: withoutStages
        ? [
            { name: '帖子管理、即时通讯', summary: '', moduleIds: ['posts', 'im'] },
            { name: '饮食适配', summary: '', moduleIds: ['diet'] },
          ]
        : [
            {
              name: '内容与会话受理',
              summary: '承接帖子流转与会话投递',
              moduleIds: ['posts', 'im'],
            },
            {
              name: '个性化推荐适配',
              summary: '消费已发布内容生成饮食建议',
              moduleIds: ['diet'],
            },
          ],
      staleDocs: [],
    },
    modules: [
      {
        moduleId: 'posts',
        moduleName: '帖子管理',
        requirement: makeLayer({
          targetId: 'rationale:posts:req',
          statement: '管理帖子从草稿审核到发布的完整状态闭环。',
          status: 'confirmed',
          sourceKinds: ['owner'],
        }),
        solution: makeLayer({
          targetId: 'rationale:posts:sol',
          statement: '统一经审核网关变更帖子发布态，禁止外部模块直写表。',
          status: allConfirmed ? 'confirmed' : 'inferred',
          sourceKinds: [allConfirmed ? 'owner' : 'inference'],
          basis: '由状态迁移守卫推演',
          paths: ['src/posts/review.ts'],
        }),
        design: makeLayer({
          targetId: 'rationale:posts:des',
          statement: '帖子发布必须经过异步队列投递审核结果。',
          status: allConfirmed ? 'confirmed' : 'conflict',
          sourceKinds: allConfirmed ? ['owner'] : ['doc', 'code'],
          basis: '架构文档与控制器实现不一致',
          paths: ['docs/posts.md', 'src/posts/controller.ts'],
          conflict: allConfirmed
            ? null
            : {
                doc: '所有帖子须经异步审核队列投递',
                code: '控制器在保存后直接同步改写发布状态',
                docPaths: ['docs/posts.md'],
                codePaths: ['src/posts/controller.ts'],
              },
        }),
        implementation: {
          unitCount: 4,
          alignedCount: 3,
          residues: allConfirmed
            ? []
            : [{ unitId: 'unit:legacy-publish', name: '旧版同步直发入口', paths: ['src/posts/legacy.ts'] }],
          staleDocs: [],
          designDrift: [],
        },
      },
      {
        moduleId: 'im',
        moduleName: '即时通讯',
        requirement: makeLayer({
          targetId: 'rationale:im:req',
          statement: '保障会话建连、消息投递与断线重连有序恢复。',
          status: 'confirmed',
          sourceKinds: ['owner'],
        }),
        solution: makeLayer({
          targetId: 'rationale:im:sol',
          statement: '采用心跳探活与指数退避重连维持会话状态机。',
          status: 'confirmed',
          sourceKinds: ['doc', 'owner'],
          basis: '会话协议文档与负责人确认',
          paths: ['docs/im.md'],
        }),
        design: makeLayer({
          status: 'missing',
          missingReason: '尚未补充重连幂等与消息去重关键约束',
        }),
        implementation: {
          unitCount: 3,
          alignedCount: 3,
          residues: [],
          staleDocs: [],
          designDrift: [],
        },
      },
      {
        moduleId: 'diet',
        moduleName: '饮食适配',
        requirement: makeLayer({
          targetId: 'rationale:diet:req',
          statement: '根据用户偏好与健康标签生成饮食推荐。',
          status: 'confirmed',
          sourceKinds: ['owner'],
        }),
        solution: makeLayer({
          targetId: 'rationale:diet:sol',
          statement: '只读订阅已发布帖子快照并在独立规则集内计算推荐评分。',
          status: 'confirmed',
          sourceKinds: ['owner'],
        }),
        design: makeLayer({
          targetId: 'rationale:diet:des',
          statement: '严禁饮食推荐反向改写上游帖子数据。',
          status: 'confirmed',
          sourceKinds: ['owner'],
        }),
        implementation: {
          unitCount: 2,
          alignedCount: 2,
          residues: [],
          staleDocs: [],
          designDrift: [],
        },
      },
    ],
    summary: allConfirmed
      ? {
          pendingCount: 0,
          inferredCount: 0,
          conflictCount: 0,
          confirmedCount: 9,
          missingCount: 2,
          staleDocCount: 0,
          residueCount: 0,
          driftCount: 0,
        }
      : {
          pendingCount: 3,
          inferredCount: 2,
          conflictCount: 1,
          confirmedCount: 6,
          missingCount: 2,
          staleDocCount: 0,
          residueCount: 1,
          driftCount: 0,
        },
  };

  return {
    ...baseIr,
    understanding: {
      ...baseIr.understanding!,
      rationale,
    },
  };
}

describe('5.2 & 5.5 BlueprintGuide 全景层导读渲染、确认门禁与离线降级', () => {
  it('有待确认与阶段信息时：渲染汇总条、主干流向 SVG、微缩上下游 SVG、自查提示，且冲突项无一键确认', () => {
    const ir = makeIrWithRationale();
    const guide = buildPanoramaGuide(ir);
    const html = renderToStaticMarkup(
      <BlueprintGuide guide={guide} runtimeMode="live" onEnterModule={() => {}} />,
    );

    assert.match(html, /3 处设计脉络待确认（含 1 处文档与代码冲突）/);
    assert.match(html, /交由 AI 集中对齐/);
    assert.match(html, /data-guide-stem-svg/);
    assert.match(html, /内容与会话受理/);
    assert.match(html, /承接帖子流转与会话投递/);
    assert.match(html, /data-guide-neighbor-svg/);
    assert.match(html, /解决什么/);
    assert.match(html, /为什么这么设计/);
    assert.match(html, /1 处旧方案残留待清理/);
    assert.match(html, /data-guide-enter-module="posts"/);

    // 项目级推测项（rationale:project:approach）提供「确认无误」，但模块级冲突项（rationale:posts:des）绝无「确认无误」
    assert.match(html, /data-rationale-confirm="rationale:project:approach"/);
    assert.doesNotMatch(html, /data-rationale-confirm="rationale:posts:des"/);
    assert.match(html, /data-rationale-align="rationale:posts:des"/);
  });

  it('无待确认且缺省阶段元素时：隐藏待确认汇总条，主干流向按交接拓扑退化且不编造阶段说明', () => {
    const ir = makeIrWithRationale({ allConfirmed: true, withoutStages: true });
    const guide = buildPanoramaGuide(ir);
    const html = renderToStaticMarkup(
      <BlueprintGuide guide={guide} runtimeMode="live" onEnterModule={() => {}} />,
    );

    assert.doesNotMatch(html, /data-guide-pending-bar/);
    assert.doesNotMatch(html, /1 处旧方案残留待清理/);
    assert.match(html, /data-guide-stem-svg/);
    assert.doesNotMatch(html, /承接帖子流转与会话投递/);
  });

  it('旧快照缺 understanding.rationale 时：仅提示尚未建立设计脉络与补全入口，不编造文字', () => {
    const legacyIr: StatechartIR = {
      ...baseIr,
      understanding: baseIr.understanding
        ? { ...baseIr.understanding, rationale: undefined }
        : undefined,
    };
    const guide = buildPanoramaGuide(legacyIr);
    const html = renderToStaticMarkup(
      <BlueprintGuide guide={guide} runtimeMode="live" onEnterModule={() => {}} />,
    );

    assert.match(html, /data-guide-empty/);
    assert.match(html, /尚未建立设计脉络/);
    assert.match(html, /补全脉络/);
    assert.doesNotMatch(html, /data-guide-cards/);
  });

  it('离线静态快照（static）中：不渲染一键确认写按钮，直接展示只读提示与可复制 /bw clarify 指令', () => {
    const ir = makeIrWithRationale();
    const guide = buildPanoramaGuide(ir);
    const html = renderToStaticMarkup(
      <BlueprintGuide guide={guide} runtimeMode="static" onEnterModule={() => {}} />,
    );

    assert.doesNotMatch(html, /data-rationale-confirm=/);
    assert.match(html, /只读快照/);
    assert.match(html, /\/bw clarify/);
    assert.match(html, /与 AI 对齐/);
  });
});

describe('5.3 导读与主画布瞬时高亮联动、影响点优先级与计数不变', () => {
  it('悬停卡片与点击阶段计算高亮集合，影响点开启时严格优先，且健康度计数保持不变', () => {
    const ir = makeIrWithRationale();
    const countsBefore = Object.fromEntries(
      ir.modules.map((m) => [m.id, moduleHealthCounts(ir, m.id)]),
    );

    const cardFocus = computeGuideFocus(ir, { kind: 'module', moduleId: 'posts' });
    assert.ok(cardFocus);
    assert.equal(cardFocus!.moduleIds.has('posts'), true);
    assert.ok(cardFocus!.boundaryIds.size >= 1);

    const stageFocus = computeGuideFocus(ir, {
      kind: 'stage',
      stageId: 'stage-2',
      moduleIds: ['diet'],
    });
    assert.ok(stageFocus);
    assert.deepEqual([...stageFocus!.moduleIds], ['diet']);

    // 当影响点高亮开启时，resolvePanoramaHighlight 严格返回 systemImpact，不被导读悬停覆盖
    const origin = impactOriginFromModule(ir, 'im');
    const sysImpact = computeSystemImpact(ir, origin);
    const resolvedWithImpact = resolvePanoramaHighlight(sysImpact, stageFocus);
    assert.equal(resolvedWithImpact, sysImpact);
    const resolvedWithoutImpact = resolvePanoramaHighlight(null, stageFocus);
    assert.equal(resolvedWithoutImpact, stageFocus);

    const countsAfter = Object.fromEntries(
      ir.modules.map((m) => [m.id, moduleHealthCounts(ir, m.id)]),
    );
    assert.deepEqual(countsBefore, countsAfter);
  });
});

describe('5.4 RationaleStrip 模块下钻四环脉络条完整与缺失渲染', () => {
  it('四环完整模块依次渲染需求、方案、设计、实现与自查，并置于完整核对表上方', () => {
    const ir = makeIrWithRationale({ allConfirmed: true });
    const strip = buildModuleRationaleStrip(ir, 'diet');
    const sm = ir.stateMachines[0];
    const html = renderToStaticMarkup(
      <div>
        <RationaleStrip strip={strip} runtimeMode="live" />
        <CollapsibleMatrix machine={sm} />
      </div>,
    );

    assert.match(html, /需求：解决什么/);
    assert.match(html, /方案：核心思路/);
    assert.match(html, /设计：关键约束/);
    assert.match(html, /实现与自查/);
    assert.match(html, /已承接 2\/2 处实现/);
    assert.ok(
      html.indexOf('id="rationale-strip"') < html.indexOf('完整核对表'),
      '四环脉络条必须位于完整核对表上方',
    );
  });

  it('某环缺失时显示缺失原因与补全脉络入口，推测项提供一键确认而冲突项仅提供与 AI 对齐', () => {
    const ir = makeIrWithRationale();
    const missingStrip = buildModuleRationaleStrip(ir, 'im');
    const missingHtml = renderToStaticMarkup(
      <RationaleStrip strip={missingStrip} runtimeMode="live" />,
    );
    assert.match(missingHtml, /尚未补充重连幂等与消息去重关键约束/);
    assert.match(missingHtml, /补全脉络/);

    const mixedStrip = buildModuleRationaleStrip(ir, 'posts');
    const mixedHtml = renderToStaticMarkup(
      <RationaleStrip
        strip={mixedStrip}
        runtimeMode="live"
        onCreateCleanupWorkpack={async () => ({})}
      />,
    );
    // posts 方案环为 inferred（有确认无误），设计环为 conflict（无确认无误，仅有与 AI 对齐）
    assert.match(mixedHtml, /data-rationale-confirm="rationale:posts:sol"/);
    assert.doesNotMatch(mixedHtml, /data-rationale-confirm="rationale:posts:des"/);
    assert.match(mixedHtml, /data-rationale-align="rationale:posts:des"/);
    assert.match(mixedHtml, /创建清理工作包/);
  });

  it('清理工作包标题按实际待清理类型精准区分，且已存在进行中清理工作包时改为跳转入口避免重复立项', () => {
    assert.equal(
      buildCleanupWorkpackTitle('前端离线把关台源码', {
        residues: [],
        staleDocs: [{ statement: '旧说明', reason: '过期', paths: ['docs/a.md'] }],
      }),
      '清理「前端离线把关台源码」过期文档',
    );
    assert.equal(
      buildCleanupWorkpackTitle('零门槛 CLI 分发与交互式协同总控', {
        residues: [{ name: '旧入口', paths: ['a.py'] }],
        staleDocs: [],
      }),
      '清理「零门槛 CLI 分发与交互式协同总控」旧方案残留',
    );
    assert.equal(
      buildCleanupWorkpackTitle('帖子管理', {
        residues: [{ name: '旧入口', paths: ['a.py'] }],
        staleDocs: [{ statement: '旧说明', reason: '过期', paths: ['docs/a.md'] }],
      }),
      '清理「帖子管理」过期文档与旧方案残留',
    );

    const ir = makeIrWithRationale();
    const guide = buildPanoramaGuide(ir);
    const existingWp = {
      contractVersion: '1.0',
      name: 'wp-20261203-8606',
      title: '清理帖子管理旧方案残留',
      kind: 'fix' as const,
      adapter: 'builtin' as const,
      location: '.boundwright/workpacks/items/wp-20261203-8606',
      origin: { moduleIds: ['posts'], refs: [], summary: '1 处旧方案残留待清理' },
      stage: 'assess' as const,
      gates: { scope: null, spec: null },
      progress: { tasksDone: 0, tasksTotal: 0 },
      evidence: { red: [], green: [], regression: 'none' as const },
      impactModuleIds: ['posts'],
      specSummary: '',
      executionRef: null,
      resultDiff: null,
      updatedAt: '2026-12-03T00:00:00Z',
    };
    assert.equal(findActiveCleanupWorkpack([existingWp], 'posts')?.name, 'wp-20261203-8606');
    assert.equal(findActiveCleanupWorkpack([existingWp], 'im'), null);

    const guideHtml = renderToStaticMarkup(
      <BlueprintGuide
        guide={guide}
        runtimeMode="live"
        workpacks={[existingWp]}
        onEnterModule={() => {}}
        onOpenWorkpack={() => {}}
        onCreateCleanupWorkpack={async () => ({})}
      />,
    );
    assert.match(guideHtml, /data-open-cleanup-workpack="wp-20261203-8606"/);
    assert.match(guideHtml, /查看清理工作包/);
    assert.doesNotMatch(guideHtml, /data-create-cleanup-workpack="posts"/);
  });
});
