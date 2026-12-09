import type {
  ActionIntent,
  ActionIntentKind,
  BlueprintDiff,
  GitSyncState,
  InspectorPayload,
  LiveRunEvent,
  SddConfig,
  SddRoleModels,
  Workpack,
  WorkpackAdapterInfo,
  WorkpackAttachmentInput,
  WorkpackFixMode,
  WorkpackKind,
  WorkpackOrigin,
} from '../types';

export type RuntimeMode = 'static' | 'live' | 'mcp-app';

export interface RuntimeCapabilities {
  mode: RuntimeMode;
  canLaunchConversation: boolean;
  canOpenWorkspaceFile: boolean;
  hostKind: string;
}

export type WorkspaceKind = 'single' | 'group';

export interface WorkspaceSummary {
  path: string;
  name: string;
  alias?: string | null;
  branch?: string | null;
  groupId?: string | null;
  groupName?: string | null;
  inCurrentGroup?: boolean;
  role?: string | null;
  workspaceKind?: WorkspaceKind;
  isGroupRoot?: boolean;
  memberCount?: number;
  parentGroupPath?: string | null;
}

export interface RuntimeStateBundle {
  workspace?: string;
  workspaces?: WorkspaceSummary[];
  payload: InspectorPayload;
  blueprint?: {
    revision?: number;
    snapshotDir?: string;
    branch?: string;
    slot?: string;
  } | null;
  gitSync: GitSyncState | null;
  intents: ActionIntent[];
  workpacks: Workpack[];
  workpackAdapter?: WorkpackAdapterInfo | null;
  sddConfig?: SddConfig | null;
  recentEvents: LiveRunEvent[];
  blueprintDiff: BlueprintDiff | null;
  capabilities: RuntimeCapabilities;
}

export interface CreateIntentInput {
  kind: ActionIntentKind;
  title?: string;
  targetModules?: string[];
  allowedPaths?: string[];
  protectedPaths?: string[];
  payload?: Record<string, unknown>;
  autoApply?: boolean;
  launchSession?: boolean;
}

export interface CreateIntentResult {
  status: string;
  intent: ActionIntent;
  applied?: Record<string, unknown> | null;
  launchedSession?: {
    launched: boolean;
    mode?: string;
    channel?: string;
    conversationId?: string;
    fallbackCommand?: string;
    shortCommand?: string;
    message?: string;
  } | null;
}

export interface CreateWorkpackInput {
  title: string;
  kind: WorkpackKind;
  fixMode?: WorkpackFixMode | null;
  name?: string;
  origin?: WorkpackOrigin;
  painPoint?: string;
  attachments?: WorkpackAttachmentInput[];
  blockedBy?: string[];
  supersedes?: string[];
  archiveSuperseded?: boolean;
}

export interface CreateWorkpackResult {
  status: string;
  workpack?: Workpack;
  workpacks?: Workpack[];
  readOnly?: boolean;
  command?: string;
  message?: string;
}

export interface UpdateWorkpackContextInput {
  painPoint?: string;
  attachments?: WorkpackAttachmentInput[];
  blockedBy?: string[];
}

export interface UpdateWorkpackContextResult {
  status: string;
  workpack?: Workpack;
  workpacks?: Workpack[];
  readOnly?: boolean;
  command?: string;
  message?: string;
}

export interface ArchiveWorkpackInput {
  resolution: 'superseded' | 'cancelled';
  supersededBy?: string;
  reason?: string;
  by?: string;
}

export interface ArchiveWorkpackResult {
  status: string;
  workpack?: Workpack;
  workpacks?: Workpack[];
  terminatedIntent?: boolean;
  hasDirtyWorkspace?: boolean;
  readOnly?: boolean;
  command?: string;
  message?: string;
}

export interface ConfirmWorkpackResult {
  status: string;
  workpack?: Workpack;
  readOnly?: boolean;
  command?: string;
  message?: string;
}

export interface LaunchWorkpackResult {
  launched: boolean;
  channel: string;
  shortCommand: string;
  conversationId?: string;
  reason?: string;
  message?: string;
  readOnly?: boolean;
}

export interface LaunchRationaleResult {
  launched: boolean;
  channel: string;
  shortCommand: string;
  conversationId?: string;
  reason?: string;
  message?: string;
  readOnly?: boolean;
}

export interface ConfigureSddInput {
  adapter?: 'openspec' | 'builtin';
  root?: string;
  autoSyncOpenspec?: boolean;
  syncOpenspec?: boolean;
  syncGuidance?: boolean;
  roleModels?: SddRoleModels;
}

export interface ConfigureSddResult {
  status: string;
  sddConfig?: SddConfig | null;
  workpackAdapter?: WorkpackAdapterInfo | null;
  syncedChanges?: string[];
  workpacks?: Workpack[];
  readOnly?: boolean;
  command?: string;
  message?: string;
}

export type RuntimeStreamEvent =
  | { type: 'connected'; payload: { workspace?: string; gitSync?: GitSyncState } }
  | {
      type: 'snapshot.updated';
      payload: {
        payload: InspectorPayload;
        blueprint?: RuntimeStateBundle['blueprint'];
        blueprintDiff?: BlueprintDiff | null;
      };
    }
  | { type: 'git.changed'; payload: GitSyncState }
  | { type: 'agent.progress'; payload: LiveRunEvent }
  | {
      type: 'intent.updated';
      payload: { event?: LiveRunEvent; intent?: ActionIntent | null; intents?: ActionIntent[] };
    }
  | {
      type: 'workpack.updated';
      payload: {
        workpacks: Workpack[];
        workpackAdapter?: WorkpackAdapterInfo | null;
        sddConfig?: SddConfig | null;
      };
    }
  | {
      type: 'workspace.changed';
      payload: RuntimeStateBundle;
    };

export interface BlueprintRuntime {
  readonly mode: RuntimeMode;
  connect(): Promise<RuntimeStateBundle>;
  subscribe(listener: (event: RuntimeStreamEvent) => void): () => void;
  switchWorkspace?(
    workspacePath: string,
    opts?: { moduleId?: string | null },
  ): Promise<RuntimeStateBundle | null>;
  syncFocusModule?(moduleId: string | null): void;
  saveDecisions(
    decisions: Array<{
      moduleId: string;
      level: 'L0' | 'L1' | 'L2' | 'L3';
      owner?: string;
      reason?: string;
    }>,
  ): Promise<RuntimeStateBundle | null>;
  submitIntent(input: CreateIntentInput): Promise<CreateIntentResult>;
  launchSession(
    intentId: string,
    promptText?: string,
  ): Promise<{
    launched: boolean;
    mode: string;
    conversationId?: string;
    fallbackCommand?: string;
    message?: string;
  }>;
  createWorkpack(input: CreateWorkpackInput): Promise<CreateWorkpackResult>;
  updateWorkpackContext(
    name: string,
    input: UpdateWorkpackContextInput,
  ): Promise<UpdateWorkpackContextResult>;
  confirmWorkpack(name: string, gate: 'scope' | 'spec', by?: string): Promise<ConfirmWorkpackResult>;
  archiveWorkpack(name: string, input: ArchiveWorkpackInput): Promise<ArchiveWorkpackResult>;
  configureSdd(input: ConfigureSddInput): Promise<ConfigureSddResult>;
  launchWorkpack(name: string, customPrompt?: string): Promise<LaunchWorkpackResult>;
  launchRationaleAlignment(moduleIds?: string[]): Promise<LaunchRationaleResult>;
  syncBranch(): Promise<RuntimeStateBundle | null>;
  exportOfflineHtml(
    outputPath?: string,
  ): Promise<{ status: string; outputPath?: string; message?: string }>;
  openWorkspaceFile(relPath: string): Promise<boolean>;
}
