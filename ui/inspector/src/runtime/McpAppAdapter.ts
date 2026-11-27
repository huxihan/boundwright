import {
  App as McpApp,
  applyDocumentTheme,
  applyHostFonts,
  applyHostStyleVariables,
  type McpUiHostContext,
} from '@modelcontextprotocol/ext-apps';
import type { InspectorPayload } from '../types';
import type {
  BlueprintRuntime,
  CreateIntentInput,
  CreateIntentResult,
  RuntimeStateBundle,
  RuntimeStreamEvent,
} from './types';

const PASSTHROUGH_SCHEMA = {
  '~standard': {
    version: 1 as const,
    vendor: 'boundwright',
    validate: (value: unknown) => ({ value }),
  },
};

function extractToolJson<T>(result: {
  structuredContent?: unknown;
  content?: Array<{ type: string; text?: string }>;
  isError?: boolean;
}): T | null {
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

/**
 * Antigravity / MCP Apps 原生侧边栏（`aux_pane`）适配器：
 * 通过 `@modelcontextprotocol/ext-apps` 与宿主双向通信，同步宿主深浅色主题，
 * 支持一键创建新对话（`_meta["com.google.antigravity/message"] = { target: "new" }`）
 * 及点击路径直接在编辑器打开源码文件（`com.google.antigravity/toggle-aux-pane`）。
 */
export class McpAppAdapter implements BlueprintRuntime {
  readonly mode = 'mcp-app' as const;

  private readonly fallbackPayload: InspectorPayload;
  private app: McpApp | null = null;
  private workspaceRoot: string = '';
  private lastEventSeq = 0;
  private lastSnapshotDir: string | undefined;
  private lastBranchKey = '';
  private listeners = new Set<(event: RuntimeStreamEvent) => void>();

  constructor(fallbackPayload: InspectorPayload) {
    this.fallbackPayload = fallbackPayload;
  }

  private emit(ev: RuntimeStreamEvent): void {
    for (const fn of this.listeners) {
      fn(ev);
    }
  }

  async connect(): Promise<RuntimeStateBundle> {
    const app = new McpApp(
      { name: 'Boundwright Blueprint', version: '0.2.0' },
      {},
      { autoResize: true },
    );

    // 必须在 connect() 前注册一次性通知监听器，防止错失宿主首帧推送
    app.onhostcontextchanged = (ctx) => {
      syncHostStyles(ctx);
    };

    app.ontoolresult = (params) => {
      const parsed = extractToolJson<RuntimeStateBundle>(params);
      if (parsed && parsed.payload?.ir) {
        if (parsed.workspace) this.workspaceRoot = parsed.workspace;
        this.emit({
          type: 'snapshot.updated',
          payload: {
            payload: parsed.payload,
            blueprint: parsed.blueprint,
            blueprintDiff: parsed.blueprintDiff,
          },
        });
        if (parsed.gitSync) {
          this.emit({ type: 'git.changed', payload: parsed.gitSync });
        }
      }
    };

    await app.connect();
    this.app = app;
    syncHostStyles(app.getHostContext());

    const res = await app.callServerTool({ name: 'bw_get_state', arguments: {} });
    const bundle = extractToolJson<RuntimeStateBundle>(res);
    if (bundle && bundle.payload?.ir) {
      if (bundle.workspace) this.workspaceRoot = bundle.workspace;
      this.lastSnapshotDir = bundle.blueprint?.snapshotDir;
      this.lastBranchKey = `${bundle.gitSync?.branch || ''}:${bundle.gitSync?.mode || ''}`;
      if (bundle.recentEvents.length > 0) {
        this.lastEventSeq = bundle.recentEvents[bundle.recentEvents.length - 1].seq;
      }
      return {
        ...bundle,
        capabilities: {
          mode: 'mcp-app',
          canLaunchConversation: true,
          canOpenWorkspaceFile: true,
          hostKind: 'antigravity-mcp-app',
        },
      };
    }

    return {
      payload: this.fallbackPayload,
      blueprint: null,
      gitSync: null,
      intents: [],
      recentEvents: [],
      blueprintDiff: null,
      capabilities: {
        mode: 'mcp-app',
        canLaunchConversation: true,
        canOpenWorkspaceFile: true,
        hostKind: 'antigravity-mcp-app',
      },
    };
  }

  subscribe(listener: (event: RuntimeStreamEvent) => void): () => void {
    this.listeners.add(listener);
    const timer = window.setInterval(async () => {
      if (!this.app || document.visibilityState === 'hidden') return;
      try {
        const res = await this.app.callServerTool({ name: 'bw_get_state', arguments: {} });
        const state = extractToolJson<RuntimeStateBundle>(res);
        if (!state) return;
        if (state.workspace) this.workspaceRoot = state.workspace;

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

        for (const ev of state.recentEvents || []) {
          if (ev.seq > this.lastEventSeq) {
            this.lastEventSeq = ev.seq;
            this.emit({ type: 'agent.progress', payload: ev });
          }
        }
      } catch {
        // 忽略后台轻量轮询瞬时错误
      }
    }, 2200);

    return () => {
      this.listeners.delete(listener);
      window.clearInterval(timer);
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
      arguments: { decisions },
    });
    const parsed = extractToolJson<{ state?: RuntimeStateBundle }>(res);
    return parsed?.state || null;
  }

  async submitIntent(input: CreateIntentInput): Promise<CreateIntentResult> {
    if (!this.app) {
      throw new Error('MCP App 尚未连接宿主');
    }
    const res = await this.app.callServerTool({
      name: 'bw_create_intent',
      arguments: input as unknown as Record<string, unknown>,
    });
    const parsed = extractToolJson<CreateIntentResult>(res);
    if (!parsed || !parsed.intent) {
      throw new Error('创建意图单失败');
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
    if (!this.app) {
      return {
        launched: false,
        mode: 'disconnected',
        fallbackCommand: `/bw apply ${intentId}`,
      };
    }
    const text =
      promptText ||
      `/bw apply ${intentId}\n请读取并严格按意图单 ${intentId} 的模块范围、门禁等级与保护禁区执行，完成后刷新蓝图快照并验证通过。`;
    const msgParams = {
      role: 'user' as const,
      content: [{ type: 'text' as const, text }],
      _meta: {
        'com.google.antigravity/message': { target: 'new' },
      },
    };
    const res = await this.app.sendMessage(msgParams as Parameters<McpApp['sendMessage']>[0]);
    if (res.isError) {
      return {
        launched: false,
        mode: 'host-rejected',
        fallbackCommand: `/bw apply ${intentId}`,
        message: '宿主拒绝自动发起对话，请复制短指令发送给代理。',
      };
    }
    return {
      launched: true,
      mode: 'mcp-app-new-conversation',
      message: `已在宿主拉起新代理会话执行 ${intentId}`,
    };
  }

  async syncBranch(): Promise<RuntimeStateBundle | null> {
    if (!this.app) return null;
    const res = await this.app.callServerTool({ name: 'bw_sync_branch', arguments: {} });
    const parsed = extractToolJson<{ state?: RuntimeStateBundle }>(res);
    return parsed?.state || null;
  }

  async exportOfflineHtml(
    outputPath?: string,
  ): Promise<{ status: string; outputPath?: string; message?: string }> {
    if (!this.app) {
      return { status: 'disconnected', message: 'MCP App 未连接' };
    }
    const res = await this.app.callServerTool({
      name: 'bw_export_html',
      arguments: outputPath ? { outputPath } : {},
    });
    const parsed = extractToolJson<{ status: string; outputPath?: string }>(res);
    return {
      status: parsed?.status || 'exported',
      outputPath: parsed?.outputPath,
      message: parsed?.outputPath ? `已导出离线蓝图：${parsed.outputPath}` : '已完成离线蓝图导出',
    };
  }

  async openWorkspaceFile(relPath: string): Promise<boolean> {
    if (!this.app || !relPath) return false;
    const normalized = relPath.startsWith('/')
      ? relPath
      : this.workspaceRoot
        ? `${this.workspaceRoot.replace(/\/+$/, '')}/${relPath.replace(/^\/+/, '')}`
        : '';
    if (!normalized) return false;
    try {
      const rawProtocol = this.app as unknown as {
        request: (req: { method: string; params: Record<string, unknown> }, schema: unknown) => Promise<unknown>;
      };
      await rawProtocol.request(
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
