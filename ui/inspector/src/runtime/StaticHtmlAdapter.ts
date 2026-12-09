import type { ActionIntent, InspectorPayload, Workpack } from '../types';
import { formatClarifyCommand } from '../presentation/guide';
import { tx } from '../i18n/locale';
import {
  continueCommand,
  offlineArchiveCommand,
  offlineConfirmCommand,
  offlineContextCommand,
  offlineCreateCommand,
  offlineSddConfigCommand,
} from '../presentation/workpack';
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

/**
 * 纯离线静态 HTML 适配器（`file://` 或导出单文件快照）：
 * 零外部请求、零网络调用；读取导出时刻嵌入 `payload.workbench.workpacks` 的工作包快照，
 * 所有写操作保持只读并返回可复制的 `bw workpack …` 命令，绝不静默失败或伪造工作包。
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
      if (typeof window !== 'undefined' && window.localStorage) {
        const raw = window.localStorage.getItem(this.storageKey);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (Array.isArray(parsed)) {
            this.intents = parsed;
          }
        }
      }
    } catch {
      // 忽略离线沙箱或隐私模式存储限制
    }
  }

  private snapshotWorkpacks(): Workpack[] {
    const embedded = this.initialPayload.workbench?.workpacks;
    return Array.isArray(embedded) ? embedded.map((wp) => ({ ...wp })) : [];
  }

  async connect(): Promise<RuntimeStateBundle> {
    return {
      payload: this.initialPayload,
      blueprint: {
        revision: this.initialPayload.ir.model.revision,
      },
      gitSync: null,
      intents: [...this.intents],
      workpacks: this.snapshotWorkpacks(),
      workpackAdapter: null,
      sddConfig: this.initialPayload.workbench?.sddConfig || null,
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
      title: input.title || tx(`离线草稿意图 · ${input.kind}`, `Offline draft intent · ${input.kind}`),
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
      applyCommand: `bw serve`,
      lastResult: null,
    };
    this.intents = [...this.intents, intent];
    try {
      if (typeof window !== 'undefined' && window.localStorage) {
        window.localStorage.setItem(this.storageKey, JSON.stringify(this.intents));
      }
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
      message: tx(
        '当前为只读离线快照，请在终端运行 bw serve 启动实时操作台。',
        'Read-only offline snapshot. Run `bw serve` in your terminal to start the live workbench.',
      ),
    };
  }

  async createWorkpack(input: CreateWorkpackInput): Promise<CreateWorkpackResult> {
    const command = offlineCreateCommand({
      title: input.title,
      kind: input.kind,
      fixMode: input.fixMode,
      origin: input.origin || { moduleIds: [], refs: [], summary: '' },
      painPoint: input.painPoint,
      blockedBy: input.blockedBy,
      supersedes: input.supersedes,
      archiveSuperseded: input.archiveSuperseded,
    });
    return {
      status: 'readonly',
      readOnly: true,
      command,
      message: tx(
        '当前为只读离线快照，请复制以下命令在工作区创建工作包：',
        'Read-only offline snapshot. Copy this command to create the workpack in your workspace:',
      ),
    };
  }

  async updateWorkpackContext(
    name: string,
    input: UpdateWorkpackContextInput,
  ): Promise<UpdateWorkpackContextResult> {
    const command = offlineContextCommand(name, {
      painPoint: input.painPoint,
      blockedBy: input.blockedBy,
    });
    return {
      status: 'readonly',
      readOnly: true,
      command,
      message: tx(
        '当前为只读离线快照，请复制以下命令在工作区补充工作包上下文：',
        'Read-only offline snapshot. Copy this command to update workpack context:',
      ),
    };
  }

  async confirmWorkpack(name: string, gate: 'scope' | 'spec'): Promise<ConfirmWorkpackResult> {
    const command = offlineConfirmCommand(name, gate);
    return {
      status: 'readonly',
      readOnly: true,
      command,
      message: tx(
        '当前为只读离线快照，请复制以下命令在工作区确认门禁：',
        'Read-only offline snapshot. Copy this command to confirm the gate:',
      ),
    };
  }

  async archiveWorkpack(name: string, input: ArchiveWorkpackInput): Promise<ArchiveWorkpackResult> {
    const command = offlineArchiveCommand(name, {
      resolution: input.resolution,
      supersededBy: input.supersededBy,
      reason: input.reason,
    });
    return {
      status: 'readonly',
      readOnly: true,
      command,
      message: tx(
        '当前为只读离线快照，请复制以下命令在工作区归档该工作包：',
        'Read-only offline snapshot. Copy this command to archive the workpack:',
      ),
    };
  }

  async configureSdd(input: ConfigureSddInput): Promise<ConfigureSddResult> {
    const command = offlineSddConfigCommand(input);
    return {
      status: 'readonly',
      readOnly: true,
      command,
      message: tx(
        '当前为只读离线快照，请复制以下命令在工作区更新 SDD 配置：',
        'Read-only offline snapshot. Copy this command to update SDD settings:',
      ),
    };
  }

  async launchWorkpack(name: string, customPrompt?: string): Promise<LaunchWorkpackResult> {
    const shortCommand = customPrompt?.trim() || continueCommand(name);
    return {
      launched: false,
      readOnly: true,
      channel: 'offline-readonly',
      shortCommand,
      message: tx(
        '当前为只读离线快照，请复制续推指令粘贴到 Agent 会话：',
        'Read-only offline snapshot. Copy this command and paste it into your Agent conversation:',
      ),
    };
  }

  async launchRationaleAlignment(moduleIds?: string[]): Promise<LaunchRationaleResult> {
    const shortCommand = formatClarifyCommand(moduleIds);
    return {
      launched: false,
      readOnly: true,
      channel: 'offline-readonly',
      shortCommand,
      message: tx(
        '当前为只读离线快照，请复制对齐指令粘贴到 Agent 会话：',
        'Read-only offline snapshot. Copy this alignment command into your Agent conversation:',
      ),
    };
  }

  async syncBranch(): Promise<RuntimeStateBundle | null> {
    return null;
  }

  async exportOfflineHtml(): Promise<{ status: string; outputPath?: string; message?: string }> {
    return {
      status: 'already-offline',
      message: tx(
        '当前页面本身即为零外部请求的离线快照，可直接另存或分享。',
        'This page is already a zero-network offline snapshot — save or share it directly.',
      ),
    };
  }

  async openWorkspaceFile(): Promise<boolean> {
    return false;
  }
}
