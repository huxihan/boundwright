import type { InspectorPayload, SddConfig, Workpack, WorkpackAdapterInfo } from '../types';
import { formatClarifyCommand } from '../presentation/guide';
import { continueCommand } from '../presentation/workpack';
import { tx } from '../i18n/locale';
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

export interface InjectedLiveBridge {
  mode: 'live';
  initialState?: Partial<Omit<RuntimeStateBundle, 'payload'>>;
  request: <T = unknown>(
    path: string,
    opts?: { method?: 'GET' | 'POST'; body?: unknown },
  ) => Promise<T>;
  switchWorkspace?: (
    nextWs: string,
    opts?: { moduleId?: string | null },
  ) => Promise<RuntimeStateBundle | null>;
  syncUrlParams?: (params: { moduleId?: string | null }) => void;
  subscribe: (handler: (ev: RuntimeStreamEvent) => void) => () => void;
}

declare global {
  interface Window {
    __BW_RUNTIME__?: InjectedLiveBridge;
  }
}

/**
 * 本地 `bw serve` 在线守护服务适配器：
 * 通过服务端 `GET /` 动态注入的 `window.__BW_RUNTIME__` 同源桥接对象发起受 CSRF 保护的读写调用并订阅 SSE，
 * 确保编译进静态离线模板的前端脚本自身保持零网络字面量调用。
 */
export class LiveServiceAdapter implements BlueprintRuntime {
  readonly mode = 'live' as const;

  private readonly fallbackPayload: InspectorPayload;
  private readonly bridge: InjectedLiveBridge;

  constructor(fallbackPayload: InspectorPayload, bridge: InjectedLiveBridge) {
    this.fallbackPayload = fallbackPayload;
    this.bridge = bridge;
  }

  async connect(): Promise<RuntimeStateBundle> {
    try {
      const state = await this.bridge.request<RuntimeStateBundle>('/api/state', { method: 'GET' });
      return {
        ...state,
        workpacks: Array.isArray(state.workpacks)
          ? state.workpacks
          : this.fallbackPayload.workbench?.workpacks || [],
        workpackAdapter: state.workpackAdapter || null,
        sddConfig: state.sddConfig || this.fallbackPayload.workbench?.sddConfig || null,
        capabilities: {
          mode: 'live',
          canLaunchConversation: Boolean(state.capabilities?.canLaunchConversation),
          canOpenWorkspaceFile: false,
          hostKind: state.capabilities?.hostKind || 'live-http',
        },
      };
    } catch {
      const init = this.bridge.initialState;
      return {
        workspace: init?.workspace,
        workspaces: init?.workspaces || [],
        payload: this.fallbackPayload,
        blueprint: init?.blueprint || null,
        gitSync: init?.gitSync || null,
        intents: init?.intents || [],
        workpacks: Array.isArray(init?.workpacks)
          ? init!.workpacks
          : this.fallbackPayload.workbench?.workpacks || [],
        workpackAdapter: init?.workpackAdapter || null,
        sddConfig: init?.sddConfig || this.fallbackPayload.workbench?.sddConfig || null,
        recentEvents: init?.recentEvents || [],
        blueprintDiff: init?.blueprintDiff || null,
        capabilities: {
          mode: 'live',
          canLaunchConversation: Boolean(init?.capabilities?.canLaunchConversation),
          canOpenWorkspaceFile: false,
          hostKind: init?.capabilities?.hostKind || 'live-http',
        },
      };
    }
  }

  subscribe(listener: (event: RuntimeStreamEvent) => void): () => void {
    return this.bridge.subscribe(listener);
  }

  async switchWorkspace(
    workspacePath: string,
    opts?: { moduleId?: string | null },
  ): Promise<RuntimeStateBundle | null> {
    const target = workspacePath.trim();
    if (!target) return null;
    const state = this.bridge.switchWorkspace
      ? await this.bridge.switchWorkspace(target, opts)
      : await this.bridge.request<RuntimeStateBundle>(
          `/api/state?ws=${encodeURIComponent(target)}`,
          { method: 'GET' },
        );
    if (!state) return null;
    return {
      ...state,
      workpacks: Array.isArray(state.workpacks)
        ? state.workpacks
        : state.payload?.workbench?.workpacks || [],
      workpackAdapter: state.workpackAdapter || null,
      sddConfig: state.sddConfig || state.payload?.workbench?.sddConfig || null,
      capabilities: {
        mode: 'live',
        canLaunchConversation: Boolean(state.capabilities?.canLaunchConversation),
        canOpenWorkspaceFile: false,
        hostKind: state.capabilities?.hostKind || 'live-http',
      },
    };
  }

  syncFocusModule(moduleId: string | null): void {
    this.bridge.syncUrlParams?.({ moduleId });
  }

  async saveDecisions(
    decisions: Array<{
      moduleId: string;
      level: 'L0' | 'L1' | 'L2' | 'L3';
      owner?: string;
      reason?: string;
    }>,
  ): Promise<RuntimeStateBundle | null> {
    const res = await this.bridge.request<{ status: string; state: RuntimeStateBundle }>(
      '/api/decisions',
      {
        method: 'POST',
        body: { decisions },
      },
    );
    return res.state || null;
  }

  async submitIntent(input: CreateIntentInput): Promise<CreateIntentResult> {
    return this.bridge.request<CreateIntentResult>('/api/intents', {
      method: 'POST',
      body: input,
    });
  }

  async launchSession(intentId: string): Promise<{
    launched: boolean;
    mode: string;
    conversationId?: string;
    fallbackCommand?: string;
    message?: string;
  }> {
    return this.bridge.request(`/api/intents/${encodeURIComponent(intentId)}/launch`, {
      method: 'POST',
      body: {},
    });
  }

  async createWorkpack(input: CreateWorkpackInput): Promise<CreateWorkpackResult> {
    const res = await this.bridge.request<{
      status?: string;
      workpack: Workpack;
      workpacks?: Workpack[];
    }>('/api/workpacks', {
      method: 'POST',
      body: input,
    });
    return {
      status: res.status || 'created',
      workpack: res.workpack,
      workpacks: res.workpacks,
    };
  }

  async updateWorkpackContext(
    name: string,
    input: UpdateWorkpackContextInput,
  ): Promise<UpdateWorkpackContextResult> {
    const res = await this.bridge.request<{
      status?: string;
      workpack: Workpack;
      workpacks?: Workpack[];
    }>(`/api/workpacks/${encodeURIComponent(name)}/context`, {
      method: 'POST',
      body: input,
    });
    return {
      status: res.status || 'ok',
      workpack: res.workpack,
      workpacks: res.workpacks,
    };
  }

  async confirmWorkpack(name: string, gate: 'scope' | 'spec', by?: string): Promise<ConfirmWorkpackResult> {
    const res = await this.bridge.request<{ status?: string; workpack: Workpack }>(
      `/api/workpacks/${encodeURIComponent(name)}/confirm`,
      {
        method: 'POST',
        body: by ? { gate, by } : { gate },
      },
    );
    return {
      status: res.status || 'ok',
      workpack: res.workpack,
    };
  }

  async archiveWorkpack(name: string, input: ArchiveWorkpackInput): Promise<ArchiveWorkpackResult> {
    const res = await this.bridge.request<{
      status?: string;
      workpack: Workpack;
      workpacks?: Workpack[];
      terminatedIntent?: boolean;
      hasDirtyWorkspace?: boolean;
    }>(`/api/workpacks/${encodeURIComponent(name)}/archive`, {
      method: 'POST',
      body: input,
    });
    return {
      status: res.status || 'archived',
      workpack: res.workpack,
      workpacks: res.workpacks,
      terminatedIntent: res.terminatedIntent,
      hasDirtyWorkspace: res.hasDirtyWorkspace,
    };
  }

  async configureSdd(input: ConfigureSddInput): Promise<ConfigureSddResult> {
    const res = await this.bridge.request<{
      status?: string;
      sddConfig?: SddConfig;
      workpackAdapter?: WorkpackAdapterInfo;
      syncedChanges?: string[];
      workpacks?: Workpack[];
    }>('/api/workpacks/config', {
      method: 'POST',
      body: input,
    });
    return {
      status: res.status || 'ok',
      sddConfig: res.sddConfig || null,
      workpackAdapter: res.workpackAdapter || null,
      syncedChanges: res.syncedChanges,
      workpacks: res.workpacks,
    };
  }

  async launchWorkpack(name: string, customPrompt?: string): Promise<LaunchWorkpackResult> {
    if (customPrompt?.trim()) {
      return {
        launched: false,
        channel: 'copy-command-fallback',
        shortCommand: customPrompt.trim(),
        message: tx(
          '已复制原地扩权指令，粘贴到当前或新建 Agent 会话即可在当前工作包增补范围：',
          'In-place scope expansion command ready — paste into your Agent conversation to expand this workpack:',
        ),
      };
    }
    const res = await this.bridge.request<{
      launched?: boolean;
      channel?: string;
      shortCommand?: string;
      conversationId?: string;
      reason?: string;
    }>(`/api/workpacks/${encodeURIComponent(name)}/launch`, {
      method: 'POST',
      body: {},
    });
    return {
      launched: Boolean(res.launched),
      channel: res.channel || 'copy-command-fallback',
      shortCommand: res.shortCommand || continueCommand(name),
      conversationId: res.conversationId,
      reason: res.reason,
    };
  }

  async launchRationaleAlignment(moduleIds?: string[]): Promise<LaunchRationaleResult> {
    const cleanIds = (moduleIds || []).map((m) => m.trim()).filter(Boolean);
    const fallbackCmd = formatClarifyCommand(cleanIds);
    const res = await this.bridge.request<{
      launched?: boolean;
      channel?: string;
      shortCommand?: string;
      conversationId?: string;
      reason?: string;
      message?: string;
    }>('/api/rationale/launch', {
      method: 'POST',
      body: { moduleIds: cleanIds },
    });
    return {
      launched: Boolean(res.launched),
      channel: res.channel || 'copy-command-fallback',
      shortCommand: res.shortCommand || fallbackCmd,
      conversationId: res.conversationId,
      reason: res.reason,
      message: res.message,
    };
  }

  async syncBranch(): Promise<RuntimeStateBundle | null> {
    const res = await this.bridge.request<{ status: string; state: RuntimeStateBundle }>(
      '/api/sync-branch',
      {
        method: 'POST',
        body: {},
      },
    );
    return res.state || null;
  }

  async exportOfflineHtml(
    outputPath?: string,
  ): Promise<{ status: string; outputPath?: string; message?: string }> {
    const res = await this.bridge.request<{ status: string; outputPath: string }>(
      '/api/export-html',
      {
        method: 'POST',
        body: outputPath ? { outputPath } : {},
      },
    );
    return {
      status: res.status,
      outputPath: res.outputPath,
      message: tx(`已导出离线蓝图快照：${res.outputPath}`, `Exported offline blueprint snapshot: ${res.outputPath}`),
    };
  }

  async openWorkspaceFile(): Promise<boolean> {
    return false;
  }
}
