import type { InspectorPayload } from '../types';
import type {
  BlueprintRuntime,
  CreateIntentInput,
  CreateIntentResult,
  RuntimeStateBundle,
  RuntimeStreamEvent,
} from './types';

export interface InjectedLiveBridge {
  mode: 'live';
  initialState?: Omit<RuntimeStateBundle, 'payload'>;
  request: <T = unknown>(
    path: string,
    opts?: { method?: 'GET' | 'POST'; body?: unknown },
  ) => Promise<T>;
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
        payload: this.fallbackPayload,
        blueprint: init?.blueprint || null,
        gitSync: init?.gitSync || null,
        intents: init?.intents || [],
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
      message: `已导出零外部请求单文件离线蓝图：${res.outputPath}`,
    };
  }

  async openWorkspaceFile(): Promise<boolean> {
    return false;
  }
}
