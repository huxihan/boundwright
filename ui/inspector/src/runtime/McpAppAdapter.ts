import {
  App as McpApp,
  applyDocumentTheme,
  applyHostFonts,
  applyHostStyleVariables,
  type McpUiHostContext,
} from '@modelcontextprotocol/ext-apps';
import type { InspectorPayload, SddConfig, Workpack, WorkpackAdapterInfo } from '../types';
import { formatClarifyCommand } from '../presentation/guide';
import { tx } from '../i18n/locale';
import { continueCommand } from '../presentation/workpack';
import type {
  ArchiveWorkpackInput,
  ArchiveWorkpackResult,
  BlueprintRuntime,
  ConfigureSddInput,
  ConfigureSddResult,
  ConfirmWorkpackResult,
  CreateIntentInput,
  CreateIntentResult,
  CreateWorkpackInput,
  CreateWorkpackResult,
  LaunchRationaleResult,
  LaunchWorkpackResult,
  RuntimeStateBundle,
  RuntimeStreamEvent,
  UpdateWorkpackContextInput,
  UpdateWorkpackContextResult,
} from './types';

const PASSTHROUGH_SCHEMA = {
  '~standard': {
    version: 1 as const,
    vendor: 'boundwright',
    validate: (value: unknown) => ({ value }),
  },
};

export interface McpToolResultLike {
  structuredContent?: unknown;
  content?: Array<{ type: string; text?: string }>;
  isError?: boolean;
}

export interface McpAppClientLike {
  ontoolinput?: ((params: { arguments?: Record<string, unknown> }) => void) | null;
  ontoolresult?: ((params: McpToolResultLike) => void) | null;
  onhostcontextchanged?: ((ctx: McpUiHostContext) => void) | null;
  connect(): Promise<void>;
  getHostContext?(): McpUiHostContext | undefined;
  getHostCapabilities?(): { message?: unknown; serverTools?: unknown; openLinks?: unknown } | undefined;
  callServerTool(params: {
    name: string;
    arguments: Record<string, unknown>;
  }): Promise<McpToolResultLike>;
  sendMessage(params: unknown): Promise<{ isError?: boolean }>;
  request?(
    req: { method: string; params: Record<string, unknown> },
    schema: unknown,
  ): Promise<unknown>;
}

function extractToolJson<T>(result: McpToolResultLike): T | null {
  if (result.structuredContent && typeof result.structuredContent === 'object') {
    return result.structuredContent as T;
  }
  const textBlock = result.content?.find((c) => c.type === 'text' && typeof c.text === 'string');
  if (textBlock?.text) {
    try {
      return JSON.parse(textBlock.text) as T;
    } catch {
      return null;
    }
  }
  return null;
}

function syncHostStyles(ctx: McpUiHostContext | undefined): void {
  if (!ctx) return;
  if (ctx.theme) {
    applyDocumentTheme(ctx.theme);
  }
  if (ctx.styles?.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }
  if (ctx.styles?.css?.fonts) {
    applyHostFonts(ctx.styles.css.fonts);
  }
}

function fingerprintWorkpacks(workpacks: Workpack[] | undefined): string {
  if (!Array.isArray(workpacks)) return '';
  return JSON.stringify(
    workpacks.map((w) => [
      w.name,
      w.stage,
      w.track,
      w.escalatedToSpec,
      w.fixMode,
      w.resolution,
      w.archived,
      w.archiveReason,
      w.updatedAt,
      w.gateStatus?.scope,
      w.gateStatus?.spec,
      w.gates?.scope?.digest,
      w.gates?.spec?.digest,
      w.docs?.assess,
      w.docs?.spec,
      w.docs?.tasks,
      (w.assessText || w.assessSummary || '').length,
      (w.specText || w.specSummary || '').length,
      w.painPoint || '',
      (w.attachments || []).length,
      w.relations?.blockedBy || [],
      w.relations?.supersedes || [],
      w.relations?.supersededBy || null,
      w.boundary?.baselineChanged,
      w.boundary?.interceptCount,
      w.progress?.tasksDone,
      w.progress?.tasksTotal,
      w.evidence?.regression,
      w.evidence?.redBeforeGreen,
      (w.evidence?.red || []).length,
      (w.evidence?.green || []).length,
      (w.evidence?.triggeredGuards || []).length,
      w.benchmark?.latestValue,
      w.hygiene?.netLines,
      w.blindAudit?.status,
    ]),
  );
}

/**
 * Antigravity / MCP Apps 原生侧边栏（`aux_pane`）与全局页面适配器：
 * 通过 `@modelcontextprotocol/ext-apps` 与宿主双向通信（0 端口占用），
 * 全程绑定当前选定的工作区路径并支持多项目一键切换。
 */
export class McpAppAdapter implements BlueprintRuntime {
  readonly mode = 'mcp-app' as const;

  private readonly fallbackPayload: InspectorPayload;
  private readonly createClient: () => McpAppClientLike;
  private app: McpAppClientLike | null = null;
  private workspaceRoot: string = '';
  private canMessageHost = true;
  private lastEventSeq = 0;
  private lastSnapshotDir: string | undefined;
  private lastBranchKey = '';
  private lastWorkpacksKey = '';
  private listeners = new Set<(event: RuntimeStreamEvent) => void>();

  constructor(fallbackPayload: InspectorPayload, clientFactory?: () => McpAppClientLike) {
    this.fallbackPayload = fallbackPayload;
    this.createClient =
      clientFactory ||
      (() =>
        new McpApp(
          { name: 'Boundwright Blueprint', version: '1.0.0' },
          {},
          { autoResize: true },
        ) as unknown as McpAppClientLike);
  }

  private emit(ev: RuntimeStreamEvent): void {
    for (const fn of this.listeners) {
      fn(ev);
    }
  }

  private withWorkspace<T extends Record<string, unknown>>(args: T): T & { workspace?: string } {
    return this.workspaceRoot ? { ...args, workspace: this.workspaceRoot } : args;
  }

  private hydrateBundle(bundle: RuntimeStateBundle): RuntimeStateBundle {
    if (bundle.workspace) {
      this.workspaceRoot = bundle.workspace;
    }
    this.lastSnapshotDir = bundle.blueprint?.snapshotDir;
    this.lastBranchKey = `${bundle.gitSync?.branch || ''}:${bundle.gitSync?.mode || ''}:${bundle.gitSync?.headCommit || ''}`;
    const workpacks = Array.isArray(bundle.workpacks)
      ? bundle.workpacks
      : this.fallbackPayload.workbench?.workpacks || [];
    this.lastWorkpacksKey = fingerprintWorkpacks(workpacks);
    const events = Array.isArray(bundle.recentEvents) ? bundle.recentEvents : [];
    this.lastEventSeq = events.length > 0 ? events[events.length - 1].seq : 0;
    return {
      ...bundle,
      workpacks,
      workpackAdapter: bundle.workpackAdapter || null,
      sddConfig: bundle.sddConfig || this.fallbackPayload.workbench?.sddConfig || null,
      recentEvents: events,
      capabilities: {
        mode: 'mcp-app',
        canLaunchConversation: this.canMessageHost,
        canOpenWorkspaceFile: true,
        hostKind: 'antigravity-mcp-app',
      },
    };
  }

  async connect(): Promise<RuntimeStateBundle> {
    const app = this.createClient();

    app.ontoolinput = (params) => {
      const wsArg = params?.arguments?.workspace;
      if (typeof wsArg === 'string' && wsArg.trim()) {
        this.workspaceRoot = wsArg.trim();
      }
    };

    app.onhostcontextchanged = (ctx) => {
      syncHostStyles(ctx);
    };

    app.ontoolresult = (params) => {
      const parsed = extractToolJson<RuntimeStateBundle>(params);
      if (parsed && parsed.payload?.ir) {
        const prevWs = this.workspaceRoot;
        const hydrated = this.hydrateBundle(parsed);
        if (hydrated.workspace && hydrated.workspace !== prevWs) {
          this.emit({ type: 'workspace.changed', payload: hydrated });
          return;
        }
        this.emit({
          type: 'snapshot.updated',
          payload: {
            payload: hydrated.payload,
            blueprint: hydrated.blueprint,
            blueprintDiff: hydrated.blueprintDiff,
          },
        });
        if (hydrated.gitSync) {
          this.emit({ type: 'git.changed', payload: hydrated.gitSync });
        }
        this.emit({
          type: 'workpack.updated',
          payload: {
            workpacks: hydrated.workpacks,
            workpackAdapter: hydrated.workpackAdapter,
            sddConfig: hydrated.sddConfig,
          },
        });
      }
    };

    await app.connect();
    this.app = app;
    const hostCaps = app.getHostCapabilities?.();
    this.canMessageHost = hostCaps ? Boolean(hostCaps.message) : true;
    syncHostStyles(app.getHostContext?.());

    const res = await app.callServerTool({
      name: 'bw_get_state',
      arguments: this.withWorkspace({}),
    });
    const bundle = extractToolJson<RuntimeStateBundle>(res);
    if (bundle && bundle.payload?.ir) {
      return this.hydrateBundle(bundle);
    }

    return {
      payload: this.fallbackPayload,
      blueprint: null,
      gitSync: null,
      intents: [],
      workpacks: this.fallbackPayload.workbench?.workpacks || [],
      workpackAdapter: null,
      sddConfig: this.fallbackPayload.workbench?.sddConfig || null,
      recentEvents: [],
      blueprintDiff: null,
      capabilities: {
        mode: 'mcp-app',
        canLaunchConversation: this.canMessageHost,
        canOpenWorkspaceFile: true,
        hostKind: 'antigravity-mcp-app',
      },
    };
  }

  async switchWorkspace(workspacePath: string): Promise<RuntimeStateBundle | null> {
    const nextWs = workspacePath.trim();
    if (!this.app || !nextWs) return null;
    this.workspaceRoot = nextWs;
    this.lastEventSeq = 0;
    const res = await this.app.callServerTool({
      name: 'bw_get_state',
      arguments: { workspace: nextWs },
    });
    const bundle = extractToolJson<RuntimeStateBundle>(res);
    if (!bundle || !bundle.payload?.ir) {
      return null;
    }
    return this.hydrateBundle(bundle);
  }

  subscribe(listener: (event: RuntimeStreamEvent) => void): () => void {
    this.listeners.add(listener);
    const runPoll = async () => {
      if (!this.app) return;
      if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
      try {
        const res = await this.app.callServerTool({
          name: 'bw_get_state',
          arguments: this.withWorkspace({}),
        });
        const state = extractToolJson<RuntimeStateBundle>(res);
        if (!state) return;
        if (state.workspace && !this.workspaceRoot) {
          this.workspaceRoot = state.workspace;
        }
        // 若轮询在用户刚切换项目的竞态中返回了旧工作区数据，直接丢弃以防回跳
        if (this.workspaceRoot && state.workspace && state.workspace !== this.workspaceRoot) {
          return;
        }

        const branchKey = `${state.gitSync?.branch || ''}:${state.gitSync?.mode || ''}:${state.gitSync?.headCommit || ''}`;
        if (state.gitSync && branchKey !== this.lastBranchKey) {
          this.lastBranchKey = branchKey;
          this.emit({ type: 'git.changed', payload: state.gitSync });
        }

        const snapDir = state.blueprint?.snapshotDir;
        if (snapDir && snapDir !== this.lastSnapshotDir) {
          this.lastSnapshotDir = snapDir;
          this.emit({
            type: 'snapshot.updated',
            payload: {
              payload: state.payload,
              blueprint: state.blueprint,
              blueprintDiff: state.blueprintDiff,
            },
          });
        }

        if (Array.isArray(state.workpacks)) {
          const wpKey = fingerprintWorkpacks(state.workpacks);
          if (wpKey !== this.lastWorkpacksKey) {
            this.lastWorkpacksKey = wpKey;
            this.emit({
              type: 'workpack.updated',
              payload: {
                workpacks: state.workpacks,
                workpackAdapter: state.workpackAdapter,
                sddConfig: state.sddConfig,
              },
            });
          }
        }

        for (const ev of state.recentEvents || []) {
          if (ev.seq > this.lastEventSeq) {
            this.lastEventSeq = ev.seq;
            this.emit({ type: 'agent.progress', payload: ev });
          }
        }
      } catch {
        // 忽略后台轻量轮询瞬时错误
      }
    };

    const handleVisibilityOrFocus = () => {
      if (typeof document === 'undefined' || document.visibilityState !== 'hidden') {
        void runPoll();
      }
    };
    const docTarget =
      typeof document !== 'undefined' && typeof document.addEventListener === 'function'
        ? document
        : null;
    const winTarget =
      typeof window !== 'undefined' && typeof window.addEventListener === 'function'
        ? window
        : null;
    docTarget?.addEventListener('visibilitychange', handleVisibilityOrFocus);
    winTarget?.addEventListener('focus', handleVisibilityOrFocus);

    const setTimer = typeof window !== 'undefined' ? window.setInterval : setInterval;
    const clearTimer = typeof window !== 'undefined' ? window.clearInterval : clearInterval;
    const timer = setTimer(runPoll, 2200);

    return () => {
      this.listeners.delete(listener);
      docTarget?.removeEventListener('visibilitychange', handleVisibilityOrFocus);
      winTarget?.removeEventListener('focus', handleVisibilityOrFocus);
      clearTimer(timer);
    };
  }

  async saveDecisions(
    decisions: Array<{
      moduleId: string;
      level: 'L0' | 'L1' | 'L2' | 'L3';
      owner?: string;
      reason?: string;
    }>,
  ): Promise<RuntimeStateBundle | null> {
    if (!this.app) return null;
    const res = await this.app.callServerTool({
      name: 'bw_save_decisions',
      arguments: this.withWorkspace({ decisions }),
    });
    const parsed = extractToolJson<{ state?: RuntimeStateBundle }>(res);
    return parsed?.state ? this.hydrateBundle(parsed.state) : null;
  }

  async submitIntent(input: CreateIntentInput): Promise<CreateIntentResult> {
    if (!this.app) {
      throw new Error(tx('MCP App 尚未连接宿主', 'MCP App is not connected to host'));
    }
    const res = await this.app.callServerTool({
      name: 'bw_create_intent',
      arguments: this.withWorkspace(input as unknown as Record<string, unknown>),
    });
    const parsed = extractToolJson<CreateIntentResult & { error?: string }>(res);
    if (res.isError || !parsed || !parsed.intent) {
      throw new Error(parsed?.error || tx('创建意图单失败', 'Failed to create intent'));
    }
    if (input.launchSession) {
      const launched = await this.launchSession(parsed.intent.intentId);
      parsed.launchedSession = launched;
    }
    return parsed;
  }

  async launchSession(
    intentId: string,
    promptText?: string,
  ): Promise<{
    launched: boolean;
    mode: string;
    conversationId?: string;
    fallbackCommand?: string;
    message?: string;
  }> {
    const fallbackCommand = `/bw apply ${intentId}`;
    if (!this.app || !this.canMessageHost) {
      return {
        launched: false,
        mode: this.app ? 'global-surface-copy' : 'disconnected',
        fallbackCommand,
        message: tx(
          '当前视图无关联对话，请复制短指令到对应项目对话窗执行。',
          'No linked conversation in this view. Copy the short command into your project conversation.',
        ),
      };
    }
    const text = promptText || fallbackCommand;
    const msgParams = {
      role: 'user' as const,
      content: [{ type: 'text' as const, text }],
      _meta: {
        'com.google.antigravity/message': { target: 'new' },
      },
    };
    try {
      const res = await this.app.sendMessage(msgParams);
      if (res?.isError) {
        return {
          launched: false,
          mode: 'host-rejected',
          fallbackCommand,
          message: tx(
            '宿主拒绝自动发起对话，请复制短指令发送给代理。',
            'Host declined auto-launching a conversation. Copy the command and send it to your agent.',
          ),
        };
      }
      return {
        launched: true,
        mode: 'mcp-app-new-conversation',
        message: tx('已在宿主拉起新会话', 'Started a new host conversation'),
      };
    } catch {
      return {
        launched: false,
        mode: 'host-rejected',
        fallbackCommand,
        message: tx(
          '当前视图不支持自动发起对话，请复制短指令发送给代理。',
          'This view does not support auto-launching conversations. Copy the command and send it to your agent.',
        ),
      };
    }
  }

  async createWorkpack(input: CreateWorkpackInput): Promise<CreateWorkpackResult> {
    if (!this.app) {
      throw new Error(tx('MCP App 尚未连接宿主', 'MCP App is not connected to host'));
    }
    const res = await this.app.callServerTool({
      name: 'bw_create_workpack',
      arguments: this.withWorkspace(input as unknown as Record<string, unknown>),
    });
    const parsed = extractToolJson<{
      status?: string;
      workpack?: Workpack;
      workpacks?: Workpack[];
      error?: string;
    }>(res);
    if (!parsed || !parsed.workpack) {
      throw new Error(parsed?.error || tx('创建工作包失败', 'Failed to create workpack'));
    }
    if (Array.isArray(parsed.workpacks)) {
      this.lastWorkpacksKey = fingerprintWorkpacks(parsed.workpacks);
    }
    return {
      status: parsed.status || 'created',
      workpack: parsed.workpack,
      workpacks: parsed.workpacks,
    };
  }

  async updateWorkpackContext(
    name: string,
    input: UpdateWorkpackContextInput,
  ): Promise<UpdateWorkpackContextResult> {
    if (!this.app) {
      throw new Error(tx('MCP App 尚未连接宿主', 'MCP App is not connected to host'));
    }
    const res = await this.app.callServerTool({
      name: 'bw_update_workpack',
      arguments: this.withWorkspace({ name, ...(input as unknown as Record<string, unknown>) }),
    });
    const parsed = extractToolJson<{
      status?: string;
      workpack?: Workpack;
      workpacks?: Workpack[];
      error?: string;
    }>(res);
    if (!parsed || !parsed.workpack) {
      throw new Error(parsed?.error || tx('更新工作包上下文失败', 'Failed to update workpack context'));
    }
    if (Array.isArray(parsed.workpacks)) {
      this.lastWorkpacksKey = fingerprintWorkpacks(parsed.workpacks);
    }
    return {
      status: parsed.status || 'ok',
      workpack: parsed.workpack,
      workpacks: parsed.workpacks,
    };
  }

  async confirmWorkpack(name: string, gate: 'scope' | 'spec', by?: string): Promise<ConfirmWorkpackResult> {
    if (!this.app) {
      throw new Error(tx('MCP App 尚未连接宿主', 'MCP App is not connected to host'));
    }
    const res = await this.app.callServerTool({
      name: 'bw_confirm_workpack',
      arguments: this.withWorkspace(by ? { name, gate, by } : { name, gate }),
    });
    const parsed = extractToolJson<{ status?: string; workpack?: Workpack; error?: string }>(res);
    if (!parsed || !parsed.workpack) {
      throw new Error(parsed?.error || tx('确认门禁失败', 'Failed to confirm gate'));
    }
    return { status: parsed.status || 'ok', workpack: parsed.workpack };
  }

  async archiveWorkpack(name: string, input: ArchiveWorkpackInput): Promise<ArchiveWorkpackResult> {
    if (!this.app) {
      throw new Error(tx('MCP App 尚未连接宿主', 'MCP App is not connected to host'));
    }
    const res = await this.app.callServerTool({
      name: 'bw_archive_workpack',
      arguments: this.withWorkspace({ name, ...(input as unknown as Record<string, unknown>) }),
    });
    const parsed = extractToolJson<{
      status?: string;
      workpack?: Workpack;
      workpacks?: Workpack[];
      terminatedIntent?: boolean;
      hasDirtyWorkspace?: boolean;
      error?: string;
    }>(res);
    if (!parsed || !parsed.workpack) {
      throw new Error(parsed?.error || tx('归档工作包失败', 'Failed to archive workpack'));
    }
    if (Array.isArray(parsed.workpacks)) {
      this.lastWorkpacksKey = fingerprintWorkpacks(parsed.workpacks);
    }
    return {
      status: parsed.status || 'archived',
      workpack: parsed.workpack,
      workpacks: parsed.workpacks,
      terminatedIntent: parsed.terminatedIntent,
      hasDirtyWorkspace: parsed.hasDirtyWorkspace,
    };
  }

  async configureSdd(input: ConfigureSddInput): Promise<ConfigureSddResult> {
    if (!this.app) {
      throw new Error(tx('MCP App 尚未连接宿主', 'MCP App is not connected to host'));
    }
    const res = await this.app.callServerTool({
      name: 'bw_configure_workpack',
      arguments: this.withWorkspace(input as unknown as Record<string, unknown>),
    });
    const parsed = extractToolJson<{
      status?: string;
      sddConfig?: SddConfig;
      workpackAdapter?: WorkpackAdapterInfo;
      syncedChanges?: string[];
      workpacks?: Workpack[];
      error?: string;
    }>(res);
    if (!parsed || parsed.error) {
      throw new Error(parsed?.error || tx('更新 SDD 配置失败', 'Failed to update SDD configuration'));
    }
    if (Array.isArray(parsed.workpacks)) {
      this.lastWorkpacksKey = fingerprintWorkpacks(parsed.workpacks);
    }
    return {
      status: parsed.status || 'ok',
      sddConfig: parsed.sddConfig || null,
      workpackAdapter: parsed.workpackAdapter || null,
      syncedChanges: parsed.syncedChanges,
      workpacks: parsed.workpacks,
    };
  }

  async launchWorkpack(name: string, customPrompt?: string): Promise<LaunchWorkpackResult> {
    const shortCommand = customPrompt?.trim() || continueCommand(name);
    if (!this.app || !this.canMessageHost) {
      return {
        launched: false,
        channel: this.app ? 'global-surface-copy' : 'disconnected',
        shortCommand,
        reason: tx(
          '当前为全局视图，请复制续推指令到对应项目对话窗继续推进',
          'Global view: copy the continue command into your project conversation.',
        ),
      };
    }
    const msgParams = {
      role: 'user' as const,
      content: [{ type: 'text' as const, text: shortCommand }],
      _meta: {
        'com.google.antigravity/message': { target: 'new' },
      },
    };
    try {
      const res = await this.app.sendMessage(msgParams);
      if (res?.isError) {
        return {
          launched: false,
          channel: 'host-rejected',
          shortCommand,
          reason: tx(
            '宿主暂不支持自动拉起会话，请复制续推指令到对话窗继续推进',
            'Host does not support auto-launching conversations. Copy the continue command to proceed.',
          ),
        };
      }
      return {
        launched: true,
        channel: 'mcp-app-new-conversation',
        shortCommand,
      };
    } catch {
      return {
        launched: false,
        channel: 'host-rejected',
        shortCommand,
        reason: tx(
          '当前视图暂不支持自动拉起会话，请复制续推指令到对话窗继续推进',
          'This view does not support auto-launching conversations. Copy the continue command to proceed.',
        ),
      };
    }
  }

  async launchRationaleAlignment(moduleIds?: string[]): Promise<LaunchRationaleResult> {
    const shortCommand = formatClarifyCommand(moduleIds);
    if (!this.app || !this.canMessageHost) {
      return {
        launched: false,
        channel: this.app ? 'global-surface-copy' : 'disconnected',
        shortCommand,
        reason: tx(
          '当前为全局视图，请复制对齐指令到对应项目对话窗执行',
          'Global view: copy the alignment command into your project conversation.',
        ),
      };
    }
    const msgParams = {
      role: 'user' as const,
      content: [{ type: 'text' as const, text: shortCommand }],
      _meta: {
        'com.google.antigravity/message': { target: 'new' },
      },
    };
    try {
      const res = await this.app.sendMessage(msgParams);
      if (res?.isError) {
        return {
          launched: false,
          channel: 'host-rejected',
          shortCommand,
          reason: tx(
            '宿主暂不支持自动拉起会话，请复制对齐指令到对话窗执行',
            'Host does not support auto-launching conversations. Copy the alignment command to proceed.',
          ),
        };
      }
      return {
        launched: true,
        channel: 'mcp-app-new-conversation',
        shortCommand,
      };
    } catch {
      return {
        launched: false,
        channel: 'host-rejected',
        shortCommand,
        reason: tx(
          '当前视图暂不支持自动拉起会话，请复制对齐指令到对话窗执行',
          'This view does not support auto-launching conversations. Copy the alignment command to proceed.',
        ),
      };
    }
  }

  async syncBranch(): Promise<RuntimeStateBundle | null> {
    if (!this.app) return null;
    const res = await this.app.callServerTool({
      name: 'bw_sync_branch',
      arguments: this.withWorkspace({}),
    });
    const parsed = extractToolJson<{ state?: RuntimeStateBundle }>(res);
    return parsed?.state ? this.hydrateBundle(parsed.state) : null;
  }

  async exportOfflineHtml(
    outputPath?: string,
  ): Promise<{ status: string; outputPath?: string; message?: string }> {
    if (!this.app) {
      return { status: 'disconnected', message: tx('MCP App 未连接', 'MCP App disconnected') };
    }
    const res = await this.app.callServerTool({
      name: 'bw_export_html',
      arguments: this.withWorkspace(outputPath ? { outputPath } : {}),
    });
    const parsed = extractToolJson<{ status: string; outputPath?: string }>(res);
    return {
      status: parsed?.status || 'exported',
      outputPath: parsed?.outputPath,
      message: parsed?.outputPath
        ? tx(`已导出离线蓝图：${parsed.outputPath}`, `Exported offline blueprint: ${parsed.outputPath}`)
        : tx('已完成离线蓝图导出', 'Offline blueprint export complete'),
    };
  }

  async openWorkspaceFile(relPath: string): Promise<boolean> {
    if (!this.app || !this.app.request || !relPath) return false;
    const normalized = relPath.startsWith('/')
      ? relPath
      : this.workspaceRoot
        ? `${this.workspaceRoot.replace(/\/+$/, '')}/${relPath.replace(/^\/+/, '')}`
        : '';
    if (!normalized) return false;
    try {
      await this.app.request(
        {
          method: 'com.google.antigravity/toggle-aux-pane',
          params: {
            tabType: 'fileView',
            uri: `file://${normalized}`,
          },
        },
        PASSTHROUGH_SCHEMA,
      );
      return true;
    } catch {
      return false;
    }
  }
}
