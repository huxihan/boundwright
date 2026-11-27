import type { ActionIntent, InspectorPayload } from '../types';
import type {
  BlueprintRuntime,
  CreateIntentInput,
  CreateIntentResult,
  RuntimeStateBundle,
  RuntimeStreamEvent,
} from './types';

/**
 * 纯离线静态 HTML 适配器（`file://` 或导出单文件快照）：
 * 零外部请求、零网络调用，所有本地勾选与草稿意图持久化于浏览器 `localStorage`，
 * 并生成可一键复制回 CLI / 对话窗执行的 `/bw apply` 离线意图摘要。
 */
export class StaticHtmlAdapter implements BlueprintRuntime {
  readonly mode = 'static' as const;

  private readonly initialPayload: InspectorPayload;
  private readonly storageKey: string;
  private intents: ActionIntent[] = [];
  private listeners = new Set<(event: RuntimeStreamEvent) => void>();

  constructor(payload: InspectorPayload) {
    this.initialPayload = payload;
    this.storageKey = `bw-offline-intents:${payload.ir.model.modelId}@${payload.ir.model.revision}`;
    try {
      const raw = window.localStorage.getItem(this.storageKey);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          this.intents = parsed;
        }
      }
    } catch {
      // 忽略离线沙箱或隐私模式存储限制
    }
  }

  async connect(): Promise<RuntimeStateBundle> {
    return {
      payload: this.initialPayload,
      blueprint: {
        revision: this.initialPayload.ir.model.revision,
      },
      gitSync: null,
      intents: [...this.intents],
      recentEvents: [],
      blueprintDiff: null,
      capabilities: {
        mode: 'static',
        canLaunchConversation: false,
        canOpenWorkspaceFile: false,
        hostKind: 'offline-html',
      },
    };
  }

  subscribe(listener: (event: RuntimeStreamEvent) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  async saveDecisions(): Promise<RuntimeStateBundle | null> {
    return null;
  }

  async submitIntent(input: CreateIntentInput): Promise<CreateIntentResult> {
    const seq = String(this.intents.length + 1).padStart(4, '0');
    const intentId = `ACT-LOCAL-${seq}`;
    const now = new Date().toISOString();
    const intent: ActionIntent = {
      contractVersion: '1.0',
      intentId,
      kind: input.kind,
      title: input.title || `离线草稿意图 · ${input.kind}`,
      status: 'pending',
      createdAt: now,
      updatedAt: now,
      gitBaseline: {
        branch: 'offline-snapshot',
        slot: 'offline-snapshot',
        headCommit: null,
        shortCommit: null,
      },
      modelBinding: this.initialPayload.ir.model,
      targetModules: input.targetModules || [],
      allowedPaths: input.allowedPaths || [],
      protectedPaths: input.protectedPaths || [],
      payload: input.payload || {},
      applyCommand: `bw serve  # 在线打开后可直接一键派发或执行 /bw apply ${intentId}`,
      lastResult: null,
    };
    this.intents = [...this.intents, intent];
    try {
      window.localStorage.setItem(this.storageKey, JSON.stringify(this.intents));
    } catch {
      // 忽略存储异常
    }
    for (const fn of this.listeners) {
      fn({ type: 'intent.updated', payload: { intent, intents: [...this.intents] } });
    }
    return {
      status: 'offline-saved',
      intent,
      applied: null,
      launchedSession: null,
    };
  }

  async launchSession(intentId: string): Promise<{
    launched: boolean;
    mode: string;
    fallbackCommand?: string;
    message?: string;
  }> {
    return {
      launched: false,
      mode: 'offline-copy',
      fallbackCommand: `/bw apply ${intentId}`,
      message: '当前为纯离线静态 HTML 快照，请运行 bw serve 启动实时协同或复制 Markdown 任务单交给代理执行。',
    };
  }

  async syncBranch(): Promise<RuntimeStateBundle | null> {
    return null;
  }

  async exportOfflineHtml(): Promise<{ status: string; outputPath?: string; message?: string }> {
    return {
      status: 'already-offline',
      message: '当前页面本身即为零外部请求的单文件离线 HTML 快照，可直接另存或分享。',
    };
  }

  async openWorkspaceFile(): Promise<boolean> {
    return false;
  }
}
