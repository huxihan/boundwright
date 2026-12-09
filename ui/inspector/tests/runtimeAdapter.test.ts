import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import communityIrJson from './fixtures/community-ir.sample.json';
import { StaticHtmlAdapter } from '../src/runtime/StaticHtmlAdapter';
import { LiveServiceAdapter } from '../src/runtime/LiveServiceAdapter';
import { McpAppAdapter, type McpAppClientLike } from '../src/runtime/McpAppAdapter';
import type { InspectorPayload, StatechartIR, Workpack } from '../src/types';
import type { RuntimeStateBundle, RuntimeStreamEvent } from '../src/runtime/types';

const sampleIr = communityIrJson as unknown as StatechartIR;

function makeSampleWorkpack(): Workpack {
  return {
    contractVersion: '1.0',
    name: 'fix-diet-write',
    title: '修复饮食适配跨模块直写帖子表',
    kind: 'fix',
    adapter: 'builtin',
    location: '.boundwright/workpacks/items/fix-diet-write',
    origin: { moduleIds: ['diet', 'posts'], refs: ['relation:diet-writes-post'], summary: '跨模块越权写入' },
    stage: 'assess',
    gates: { scope: null, spec: null },
    progress: { tasksDone: 0, tasksTotal: 0 },
    evidence: { red: [], green: [], regression: 'none' },
    impactModuleIds: ['diet', 'posts'],
    specSummary: '',
    executionRef: null,
    resultDiff: null,
    updatedAt: '2026-12-01T00:00:00Z',
  };
}

describe('8.1 runtime adapters 工作包读写、订阅与离线只读行为', () => {
  it('StaticHtmlAdapter 读取导出时刻嵌入的工作包，缺省时不伪造，写操作返回可复制命令且保持只读', async () => {
    const emptyPayload: InspectorPayload = {
      ir: sampleIr,
      config: { contractVersion: '1.0', id: 'cfg', title: '测试操作台', audience: '负责人', readerGoals: [] },
    };
    const emptyRt = new StaticHtmlAdapter(emptyPayload);
    const emptyState = await emptyRt.connect();
    assert.deepEqual(emptyState.workpacks, []);
    assert.equal(emptyState.capabilities.mode, 'static');

    const embedded = makeSampleWorkpack();
    const withWpPayload: InspectorPayload = {
      ...emptyPayload,
      workbench: { workpacks: [embedded] },
    };
    const rt = new StaticHtmlAdapter(withWpPayload);
    const initial = await rt.connect();
    assert.equal(initial.workpacks.length, 1);
    assert.equal(initial.workpacks[0].name, 'fix-diet-write');

    // 创建工作包：只读提示 + 可复制 bw workpack new 命令，不改动离线快照列表
    const created = await rt.createWorkpack({
      title: '修复审核绕过',
      kind: 'fix',
      origin: { moduleIds: ['posts'], refs: ['post-lifecycle#p-legacy'], summary: '绕过内容审核' },
    });
    assert.equal(created.readOnly, true);
    assert.equal(created.workpack, undefined);
    assert.match(created.command || '', /^bw workpack new --title "修复审核绕过" --kind fix --module posts/);

    const createdEscaped = await rt.createWorkpack({
      title: '修复优惠券拆单尾差',
      kind: 'fix',
      fixMode: 'escaped',
      origin: { moduleIds: ['posts'], refs: [], summary: '' },
    });
    assert.equal(createdEscaped.readOnly, true);
    assert.equal(
      createdEscaped.command,
      'bw workpack new --title "修复优惠券拆单尾差" --kind fix --escaped --module posts',
    );

    // 确认门禁：只读提示 + 可复制 bw workpack confirm 命令
    const confirmed = await rt.confirmWorkpack('fix-diet-write', 'scope');
    assert.equal(confirmed.readOnly, true);
    assert.equal(confirmed.command, 'bw workpack confirm fix-diet-write --gate scope');

    // 拉起续推：只读提示 + /bw workpack <name>
    const launched = await rt.launchWorkpack('fix-diet-write');
    assert.equal(launched.launched, false);
    assert.equal(launched.readOnly, true);
    assert.equal(launched.shortCommand, '/bw workpack fix-diet-write');

    // 拉起脉络对齐：只读提示 + 可复制 /bw clarify 指令
    const clarifyAll = await rt.launchRationaleAlignment();
    assert.equal(clarifyAll.launched, false);
    assert.equal(clarifyAll.readOnly, true);
    assert.equal(clarifyAll.shortCommand, '/bw clarify');
    const clarifyMod = await rt.launchRationaleAlignment(['posts', 'diet']);
    assert.equal(clarifyMod.readOnly, true);
    assert.equal(clarifyMod.shortCommand, '/bw clarify posts diet');

    const after = await rt.connect();
    assert.equal(after.workpacks.length, 1);
    assert.equal(after.workpacks[0].stage, 'assess');
  });

  it('LiveServiceAdapter 转发工作包创建 / 确认 / 拉起请求并订阅 workpack.updated 事件', async () => {
    const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
    let pushedHandler: ((ev: RuntimeStreamEvent) => void) | null = null;
    const wp = makeSampleWorkpack();

    const live = new LiveServiceAdapter(
      { ir: sampleIr, config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] } },
      {
        mode: 'live',
        async request<T>(path: string, opts?: { method?: 'GET' | 'POST'; body?: unknown }): Promise<T> {
          calls.push({ path, method: opts?.method, body: opts?.body });
          if (path === '/api/state') {
            return {
              payload: { ir: sampleIr, config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] } },
              gitSync: null,
              intents: [],
              workpacks: [wp],
              workpackAdapter: { selected: 'openspec', configured: true, openspecAvailable: true },
              recentEvents: [],
              blueprintDiff: null,
              capabilities: { mode: 'live', canLaunchConversation: false, canOpenWorkspaceFile: false, hostKind: 'generic' },
            } as unknown as T;
          }
          if (path === '/api/workpacks') {
            return { status: 'created', workpack: wp } as unknown as T;
          }
          if (path === '/api/workpacks/fix-diet-write/confirm') {
            return { status: 'ok', workpack: { ...wp, stage: 'spec' } } as unknown as T;
          }
          if (path === '/api/workpacks/fix-diet-write/launch') {
            return { launched: false, channel: 'copy-command-fallback', shortCommand: '/bw workpack fix-diet-write' } as unknown as T;
          }
          if (path === '/api/rationale/launch') {
            return {
              launched: true,
              channel: 'antigravity-conversations-http',
              conversationId: 'conv-rat-1',
              shortCommand: '/bw clarify posts',
            } as unknown as T;
          }
          if (path === '/api/intents') {
            return {
              status: 'applied',
              intent: {
                contractVersion: '1.0',
                intentId: 'ACT-0001',
                kind: 'clarify-understanding',
                title: '确认设计脉络',
                status: 'applied',
                createdAt: '2026-12-01T00:00:00Z',
                updatedAt: '2026-12-01T00:00:00Z',
                gitBaseline: { branch: 'main', slot: 'main', headCommit: null, shortCommit: null },
                modelBinding: sampleIr.model,
                targetModules: ['posts'],
                allowedPaths: [],
                protectedPaths: [],
                payload: opts?.body || {},
                applyCommand: 'bw apply ACT-0001',
                lastResult: null,
              },
              applied: { status: 'applied' },
            } as unknown as T;
          }
          throw new Error(`unexpected ${path}`);
        },
        subscribe(handler) {
          pushedHandler = handler;
          return () => {
            pushedHandler = null;
          };
        },
      },
    );

    const bundle = await live.connect();
    assert.equal(bundle.workpacks.length, 1);
    assert.equal(bundle.workpackAdapter?.selected, 'openspec');

    const cr = await live.createWorkpack({ title: wp.title, kind: 'fix', origin: wp.origin });
    assert.equal(cr.workpack?.name, 'fix-diet-write');
    const cf = await live.confirmWorkpack('fix-diet-write', 'scope');
    assert.equal(cf.workpack?.stage, 'spec');
    const ln = await live.launchWorkpack('fix-diet-write');
    assert.equal(ln.shortCommand, '/bw workpack fix-diet-write');
    assert.equal(calls.length, 4);

    // 在线脉络对齐拉起 + 单条 confirm 一键确认提交
    const ratLaunch = await live.launchRationaleAlignment(['posts']);
    assert.equal(ratLaunch.launched, true);
    assert.equal(ratLaunch.shortCommand, '/bw clarify posts');
    assert.deepEqual(calls[4], {
      path: '/api/rationale/launch',
      method: 'POST',
      body: { moduleIds: ['posts'] },
    });

    const confirmRes = await live.submitIntent({
      kind: 'clarify-understanding',
      title: '确认设计脉络 · posts',
      targetModules: ['posts'],
      autoApply: true,
      payload: {
        channel: 'ui',
        rationaleDecisions: [{ targetId: 'rationale:posts:design', decision: 'confirm' }],
      },
    });
    assert.equal(confirmRes.status, 'applied');
    assert.equal(calls.length, 6);

    const received: Workpack[][] = [];
    const unsub = live.subscribe((ev) => {
      if (ev.type === 'workpack.updated') received.push(ev.payload.workpacks);
    });
    assert.ok(pushedHandler);
    (pushedHandler as (ev: RuntimeStreamEvent) => void)({
      type: 'workpack.updated',
      payload: { workpacks: [{ ...wp, stage: 'build' }] },
    });
    assert.equal(received.length, 1);
    assert.equal(received[0][0].stage, 'build');
    unsub();
  });

  it('McpAppAdapter 全程绑定当前 workspace、支持零端口切换多项目且全局无会话视图优雅退化复制指令', async () => {
    const toolCalls: Array<{ name: string; arguments: Record<string, unknown> }> = [];
    const wpAlpha = makeSampleWorkpack();
    const wpBeta: Workpack = { ...wpAlpha, name: 'add-order-export', title: '支持订单批量导出', kind: 'feature' };

    const makeBundle = (wsPath: string, projectName: string, wps: Workpack[]): RuntimeStateBundle => ({
      workspace: wsPath,
      workspaces: [
        { path: '/repo/alpha', name: 'alpha', branch: 'main' },
        { path: '/repo/beta', name: 'beta', branch: 'feat/export' },
      ],
      payload: {
        ir: { ...sampleIr, project: { id: projectName, name: projectName } },
        config: { contractVersion: '1.0', id: 'c', title: '冗长蓝图说明副标题', audience: 'a', readerGoals: [] },
      },
      gitSync: null,
      intents: [],
      workpacks: wps,
      workpackAdapter: { selected: 'builtin', configured: true, openspecAvailable: false },
      recentEvents: [],
      blueprintDiff: null,
      capabilities: {
        mode: 'mcp-app',
        canLaunchConversation: true,
        canOpenWorkspaceFile: true,
        hostKind: 'antigravity-mcp-app',
      },
    });

    const mockClient: McpAppClientLike = {
      ontoolinput: null,
      ontoolresult: null,
      onhostcontextchanged: null,
      async connect() {
        // 模拟宿主在对话中调用 open_blueprint({ workspace: '/repo/alpha' }) 传入初始参数
        this.ontoolinput?.({ arguments: { workspace: '/repo/alpha' } });
      },
      getHostCapabilities() {
        // 模拟全局侧边栏视图（无 message 会话能力）
        return { serverTools: {} };
      },
      async callServerTool(params) {
        toolCalls.push(params);
        if (params.name === 'bw_get_state') {
          const targetWs = String(params.arguments.workspace || '/repo/alpha');
          return {
            structuredContent:
              targetWs === '/repo/beta'
                ? makeBundle('/repo/beta', '订单导出服务', [wpBeta])
                : makeBundle('/repo/alpha', '社区服务', [wpAlpha]),
          };
        }
        if (params.name === 'bw_create_workpack') {
          return { structuredContent: { status: 'created', workpack: wpBeta } };
        }
        if (params.name === 'bw_confirm_workpack') {
          return { structuredContent: { status: 'ok', workpack: { ...wpBeta, stage: 'spec' } } };
        }
        throw new Error(`unexpected tool: ${params.name}`);
      },
      async sendMessage() {
        throw new Error('global surface has no conversation');
      },
    };

    const mcp = new McpAppAdapter(
      { ir: sampleIr, config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] } },
      () => mockClient,
    );

    const initial = await mcp.connect();
    assert.equal(initial.workspace, '/repo/alpha');
    assert.equal(initial.workspaces?.length, 2);
    assert.equal(initial.capabilities.canLaunchConversation, false);
    assert.deepEqual(toolCalls[0], { name: 'bw_get_state', arguments: { workspace: '/repo/alpha' } });

    // 切换到第二个项目 /repo/beta：后续创建与确认工作包均自动携带 /repo/beta，不回跳 /repo/alpha
    const switched = await mcp.switchWorkspace('/repo/beta');
    assert.ok(switched);
    assert.equal(switched.workspace, '/repo/beta');
    assert.equal(switched.payload.ir.project.name, '订单导出服务');
    assert.equal(switched.workpacks[0].name, 'add-order-export');

    await mcp.createWorkpack({ title: wpBeta.title, kind: 'feature', origin: wpBeta.origin });
    await mcp.confirmWorkpack('add-order-export', 'scope');
    assert.equal(toolCalls[2].arguments.workspace, '/repo/beta');
    assert.equal(toolCalls[3].arguments.workspace, '/repo/beta');

    // 全局视图无会话能力时优雅回退为复制短指令，不抛未捕获异常
    const launchRes = await mcp.launchWorkpack('add-order-export');
    assert.equal(launchRes.launched, false);
    assert.equal(launchRes.shortCommand, '/bw workpack add-order-export');

    const ratFallback = await mcp.launchRationaleAlignment(['posts']);
    assert.equal(ratFallback.launched, false);
    assert.equal(ratFallback.shortCommand, '/bw clarify posts');
  });

  it('McpAppAdapter 在 visibilitychange 切回可见时立即同步状态，且归档与上下文更新贯通三大适配器', async () => {
    // 1) StaticHtmlAdapter 归档与补充上下文只读命令
    const staticRt = new StaticHtmlAdapter({
      ir: sampleIr,
      config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] },
    }) as unknown as Record<string, (...args: unknown[]) => Promise<Record<string, unknown>>>;
    assert.equal(typeof staticRt.archiveWorkpack, 'function');
    assert.equal(typeof staticRt.updateWorkpackContext, 'function');
    const roArch = await staticRt.archiveWorkpack('wp-old', {
      resolution: 'superseded',
      supersededBy: 'wp-target',
    });
    assert.equal(roArch.readOnly, true);
    assert.equal(roArch.command, 'bw workpack archive wp-old --into wp-target');

    // 2) LiveServiceAdapter 转发 /context 与 /archive
    const livePaths: string[] = [];
    const wp = makeSampleWorkpack();
    const liveRt = new LiveServiceAdapter(
      { ir: sampleIr, config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] } },
      {
        mode: 'live',
        async request<T>(path: string): Promise<T> {
          livePaths.push(path);
          return { status: 'ok', workpack: { ...wp, stage: 'done' }, workpacks: [{ ...wp, stage: 'done' }] } as unknown as T;
        },
        subscribe: () => () => {},
      },
    ) as unknown as Record<string, (...args: unknown[]) => Promise<Record<string, unknown>>>;
    await liveRt.updateWorkpackContext('fix-diet-write', { painPoint: '补充复现路径' });
    await liveRt.archiveWorkpack('fix-diet-write', { resolution: 'cancelled', reason: '已由重构覆盖' });
    assert.deepEqual(livePaths, [
      '/api/workpacks/fix-diet-write/context',
      '/api/workpacks/fix-diet-write/archive',
    ]);

    // 3) McpAppAdapter visibilitychange 即时拉取 + 门禁/正文/归档指纹变更推送
    let currentWpState: Record<string, unknown> = {
      ...wp,
      gateStatus: { scope: 'pending', spec: 'pending' },
      assessText: '',
    };
    let getStateCount = 0;
    const mcpToolCalls: string[] = [];
    const mockClient: McpAppClientLike = {
      ontoolinput: null,
      ontoolresult: null,
      onhostcontextchanged: null,
      async connect() {},
      async callServerTool(params) {
        mcpToolCalls.push(params.name);
        if (params.name === 'bw_get_state') {
          getStateCount += 1;
          return {
            structuredContent: {
              workspace: '/repo/alpha',
              payload: {
                ir: sampleIr,
                config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] },
              },
              gitSync: null,
              intents: [],
              workpacks: [currentWpState],
              recentEvents: [],
              blueprintDiff: null,
            },
          };
        }
        if (params.name === 'bw_update_workpack' || params.name === 'bw_archive_workpack') {
          return {
            structuredContent: {
              status: 'ok',
              workpack: { ...wp, stage: 'done' },
              workpacks: [{ ...wp, stage: 'done' }],
            },
          };
        }
        throw new Error(`unexpected ${params.name}`);
      },
      async sendMessage() {
        return {};
      },
    };

    const listeners: Record<string, Array<() => void>> = {};
    const prevDoc = (globalThis as Record<string, unknown>).document;
    const fakeDoc = {
      visibilityState: 'hidden',
      addEventListener(ev: string, fn: () => void) {
        (listeners[ev] ||= []).push(fn);
      },
      removeEventListener(ev: string, fn: () => void) {
        listeners[ev] = (listeners[ev] || []).filter((x) => x !== fn);
      },
    };
    (globalThis as Record<string, unknown>).document = fakeDoc;
    try {
      const mcp = new McpAppAdapter(
        { ir: sampleIr, config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] } },
        () => mockClient,
      );
      await mcp.connect();
      assert.equal(getStateCount, 1);

      const updates: Workpack[][] = [];
      const unsub = mcp.subscribe((ev) => {
        if (ev.type === 'workpack.updated') updates.push(ev.payload.workpacks);
      });

      // Agent 在后台写入了 assessText（updatedAt 假设相同精度或仅正文与门禁变化），切回面板可见立即拉取并触发更新
      currentWpState = {
        ...currentWpState,
        docs: { assess: true, spec: false, tasks: false },
        assessText: '# 影响评估\n完整正文内容',
        gateStatus: { scope: 'confirmed', spec: 'pending' },
      };
      fakeDoc.visibilityState = 'visible';
      for (const fn of listeners.visibilitychange || []) {
        fn();
      }
      await new Promise((r) => setTimeout(r, 25));
      assert.equal(getStateCount, 2);
      assert.equal(updates.length, 1);

      const dynMcp = mcp as unknown as Record<string, (...args: unknown[]) => Promise<Record<string, unknown>>>;
      await dynMcp.updateWorkpackContext('fix-diet-write', { painPoint: '立项痛点' });
      await dynMcp.archiveWorkpack('fix-diet-write', { resolution: 'superseded', supersededBy: 'wp-next' });
      assert.ok(mcpToolCalls.includes('bw_update_workpack'));
      assert.ok(mcpToolCalls.includes('bw_archive_workpack'));
      unsub();
    } finally {
      (globalThis as Record<string, unknown>).document = prevDoc;
    }
  });

  it('configureSdd 贯通 StaticHtmlAdapter 只读命令降级、LiveServiceAdapter HTTP 桥接与 McpAppAdapter 工具调用', async () => {
    const staticRt = new StaticHtmlAdapter({
      ir: sampleIr,
      config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] },
    }) as unknown as Record<string, (...args: unknown[]) => Promise<Record<string, unknown>>>;
    assert.equal(typeof staticRt.configureSdd, 'function');
    const roCfg = await staticRt.configureSdd({ adapter: 'openspec', syncOpenspec: true, syncGuidance: true });
    assert.equal(roCfg.readOnly, true);
    assert.equal(roCfg.command, 'bw workpack config --adapter openspec --sync-openspec --sync-guidance');

    const liveCalls: Array<{ path: string; body?: unknown }> = [];
    const liveRt = new LiveServiceAdapter(
      { ir: sampleIr, config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] } },
      {
        mode: 'live',
        async request<T>(path: string, opts?: { body?: unknown }): Promise<T> {
          liveCalls.push({ path, body: opts?.body });
          return {
            status: 'ok',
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
            workpackAdapter: { selected: 'openspec', configured: true, openspecAvailable: true },
            workpacks: [],
          } as unknown as T;
        },
        subscribe: () => () => {},
      },
    ) as unknown as Record<string, (...args: unknown[]) => Promise<Record<string, unknown>>>;
    assert.equal(typeof liveRt.configureSdd, 'function');
    const liveRes = await liveRt.configureSdd({ adapter: 'openspec', syncGuidance: true });
    assert.equal(liveCalls[0].path, '/api/workpacks/config');
    assert.equal((liveRes.sddConfig as Record<string, unknown>)?.adapter, 'openspec');

    const mcpCalls: Array<{ name: string; arguments: Record<string, unknown> }> = [];
    const mcpClient: McpAppClientLike = {
      ontoolinput: null,
      ontoolresult: null,
      onhostcontextchanged: null,
      async connect() {},
      async callServerTool(params) {
        mcpCalls.push(params);
        if (params.name === 'bw_get_state') {
          return {
            structuredContent: {
              workspace: '/repo/alpha',
              payload: {
                ir: sampleIr,
                config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] },
              },
              gitSync: null,
              intents: [],
              workpacks: [],
              recentEvents: [],
              blueprintDiff: null,
            },
          };
        }
        if (params.name === 'bw_configure_workpack') {
          return {
            structuredContent: {
              status: 'ok',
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
              workpacks: [],
            },
          };
        }
        throw new Error(`unexpected ${params.name}`);
      },
      async sendMessage() {
        return {};
      },
    };
    const mcp = new McpAppAdapter(
      { ir: sampleIr, config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] } },
      () => mcpClient,
    );
    await mcp.connect();
    const dynMcp = mcp as unknown as Record<string, (...args: unknown[]) => Promise<Record<string, unknown>>>;
    assert.equal(typeof dynMcp.configureSdd, 'function');
    await dynMcp.configureSdd({ adapter: 'openspec', syncOpenspec: true });
    assert.equal(mcpCalls[1].name, 'bw_configure_workpack');
    assert.equal(mcpCalls[1].arguments.workspace, '/repo/alpha');
  });

  it('LiveServiceAdapter 支持经注入桥接调用 switchWorkspace 切换关联工作区且保持零网络字面量', async () => {
    const switchedCalls: Array<{ ws: string; opts?: unknown }> = [];
    const live = new LiveServiceAdapter(
      { ir: sampleIr, config: { contractVersion: '1.0', id: 'c', title: 't', audience: 'a', readerGoals: [] } },
      {
        mode: 'live',
        async request<T>(): Promise<T> {
          throw new Error('should use bridge.switchWorkspace when provided');
        },
        async switchWorkspace(nextWs: string, opts?: { moduleId?: string | null }): Promise<RuntimeStateBundle> {
          switchedCalls.push({ ws: nextWs, opts });
          return {
            workspace: '/suite/acme-api',
            workspaces: [
              { path: '/suite/acme-web', name: 'acme-web', branch: 'main' },
              { path: '/suite/acme-api', name: 'acme-api', branch: 'feat/v2' },
            ],
            payload: { ir: sampleIr, config: { contractVersion: '1.0', id: 'c', title: 'acme-api', audience: 'a', readerGoals: [] } },
            gitSync: null,
            intents: [],
            workpacks: [],
            recentEvents: [],
            blueprintDiff: null,
            capabilities: { mode: 'live', canLaunchConversation: true, canOpenWorkspaceFile: false, hostKind: 'antigravity' },
          };
        },
        subscribe: () => () => {},
      } as unknown as ConstructorParameters<typeof LiveServiceAdapter>[1],
    ) as unknown as {
      switchWorkspace?: (ws: string, opts?: { moduleId?: string | null }) => Promise<RuntimeStateBundle | null>;
    };

    assert.equal(typeof live.switchWorkspace, 'function');
    const nextBundle = await live.switchWorkspace!('/suite/acme-api', { moduleId: 'posts' });
    assert.equal(switchedCalls.length, 1);
    assert.equal(switchedCalls[0].ws, '/suite/acme-api');
    assert.deepEqual(switchedCalls[0].opts, { moduleId: 'posts' });
    assert.equal(nextBundle?.workspace, '/suite/acme-api');
    assert.equal(nextBundle?.capabilities.mode, 'live');
  });

  it('McpAppAdapter.submitIntent 在工具返回 isError 时透传后端真实错误信息', async () => {
    const payload: InspectorPayload = {
      ir: sampleIr,
      config: { contractVersion: '1.0', id: 'c', title: 'pengcook', audience: 'a', readerGoals: [] },
    };
    const mockClient: McpAppClientLike = {
      async connect() {},
      getHostCapabilities: () => ({ message: false, serverTools: true }),
      async callServerTool({ name }) {
        if (name === 'bw_get_state') {
          return {
            structuredContent: {
              workspace: '/suite/pengcook',
              workspaces: [{ path: '/suite/pengcook', name: 'pengcook', workspaceKind: 'single' }],
              payload,
              gitSync: null,
              intents: [],
              workpacks: [],
              recentEvents: [],
              blueprintDiff: null,
              capabilities: { mode: 'mcp-app', canLaunchConversation: false, canOpenWorkspaceFile: true, hostKind: 'antigravity-mcp-app' },
            },
          };
        }
        return {
          isError: true,
          structuredContent: { error: '聚焦子目录不存在: missing-mod' },
        };
      },
      async sendMessage() {
        return { isError: false };
      },
    };

    const mcp = new McpAppAdapter(payload, () => mockClient);
    await mcp.connect();
    await assert.rejects(
      () =>
        mcp.submitIntent({
          kind: 'scope-quickstart',
          autoApply: true,
          launchSession: true,
          payload: { focus: 'missing-mod' },
        }),
      /聚焦子目录不存在: missing-mod/,
    );
  });
});
