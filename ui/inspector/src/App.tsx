import React, { useEffect, useMemo, useRef, useState } from 'react';
import type {
  BlueprintDiff,
  GitSyncState,
  InspectorPayload,
  LiveRunEvent,
  OrphanTodo,
  SddConfig,
  Workpack,
  WorkpackAdapterInfo,
  WorkpackAttachmentInput,
  WorkpackFixMode,
  WorkpackKind,
  WorkpackOrigin,
} from './types';
import {
  StaticHtmlAdapter,
  type BlueprintRuntime,
  type ConfigureSddInput,
  type RuntimeCapabilities,
  type RuntimeStateBundle,
  type WorkspaceSummary,
} from './runtime';
import { activeWorkpacks } from './presentation/workpack';
import { impactOriginFromWorkpack, type ImpactOrigin } from './presentation/impact';
import {
  WorkbenchShell,
  resolveProjectTitle,
  type WorkbenchTab,
} from './components/WorkbenchShell';
import { BlueprintView, type QuickstartSubmitFeedback } from './components/BlueprintView';
import { BlueprintNotice, type BlueprintNoticeData } from './components/BlueprintNotice';
import { WorkboardView } from './components/WorkboardView';
import { ViewErrorBoundary } from './components/ViewErrorBoundary';
import { tx, useI18n } from './i18n/locale';

const DEFAULT_CAPABILITIES: RuntimeCapabilities = {
  mode: 'static',
  canLaunchConversation: false,
  canOpenWorkspaceFile: false,
  hostKind: 'offline-html',
};

export function App({
  payload: initialPayload,
  runtime: initialRuntime,
}: {
  payload: InspectorPayload;
  runtime?: BlueprintRuntime;
}) {
  const { tx: t } = useI18n();
  const [activeRuntime, setActiveRuntime] = useState<BlueprintRuntime>(
    () => initialRuntime || new StaticHtmlAdapter(initialPayload),
  );
  const [livePayload, setLivePayload] = useState<InspectorPayload>(initialPayload);
  const [currentWorkspace, setCurrentWorkspace] = useState<string | undefined>(undefined);
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [switchingWorkspace, setSwitchingWorkspace] = useState<boolean>(false);
  const [gitSync, setGitSync] = useState<GitSyncState | null>(null);
  const [workpacks, setWorkpacks] = useState<Workpack[]>(
    () => initialPayload.workbench?.workpacks || [],
  );
  const [workpackAdapter, setWorkpackAdapter] = useState<WorkpackAdapterInfo | null>(null);
  const [sddConfig, setSddConfig] = useState<SddConfig | null>(
    () => initialPayload.workbench?.sddConfig || null,
  );
  const [recentEvents, setRecentEvents] = useState<LiveRunEvent[]>([]);
  const [blueprintDiff, setBlueprintDiff] = useState<BlueprintDiff | null>(null);
  const [capabilities, setCapabilities] = useState<RuntimeCapabilities>(DEFAULT_CAPABILITIES);
  const [syncingBranch, setSyncingBranch] = useState<boolean>(false);
  const [submittingClusterId, setSubmittingClusterId] = useState<string | null>(null);
  const [submittingQuickstart, setSubmittingQuickstart] = useState<boolean>(false);
  const [confirmingRationaleId, setConfirmingRationaleId] = useState<string | null>(null);
  const [blueprintNotices, setBlueprintNotices] = useState<(BlueprintNoticeData & { id: number })[]>([]);
  const nextNoticeId = useRef(0);
  const blueprintNotice = blueprintNotices[0];

  const showBlueprintNotice = (notice: BlueprintNoticeData) => {
    const id = nextNoticeId.current++;
    setBlueprintNotices((pending) => [...pending, { ...notice, id }]);
  };

  // 默认首屏：全景蓝图的系统全景图（支持通过 URL ?module=<id> 深链直达指定模块）
  const [activeTab, setActiveTab] = useState<WorkbenchTab>('blueprint');
  const [activeModuleId, setActiveModuleId] = useState<string | null>(() => {
    if (typeof window === 'undefined' || !window.location?.search) return null;
    const reqMod = new URLSearchParams(window.location.search).get('module');
    if (reqMod && initialPayload.ir?.modules?.some((m) => m.id === reqMod)) {
      return reqMod;
    }
    return null;
  });
  const [impactOrigin, setImpactOrigin] = useState<ImpactOrigin | null>(null);
  const [selectedWorkpackName, setSelectedWorkpackName] = useState<string | null>(null);

  const applyStateBundle = (bundle: RuntimeStateBundle, resetSelection: boolean) => {
    if (bundle.payload?.ir) setLivePayload(bundle.payload);
    if (bundle.workspace) setCurrentWorkspace(bundle.workspace);
    if (Array.isArray(bundle.workspaces)) setWorkspaces(bundle.workspaces);
    setGitSync(bundle.gitSync);
    setWorkpacks(bundle.workpacks || bundle.payload?.workbench?.workpacks || []);
    setWorkpackAdapter(bundle.workpackAdapter || null);
    setSddConfig(bundle.sddConfig || bundle.payload?.workbench?.sddConfig || null);
    setRecentEvents(bundle.recentEvents || []);
    setBlueprintDiff(bundle.blueprintDiff || null);
    setCapabilities(bundle.capabilities);
    if (resetSelection) {
      setActiveModuleId(null);
      setImpactOrigin(null);
      setSelectedWorkpackName(null);
    }
  };

  useEffect(() => {
    let cancelled = false;
    let unsubscribe = () => {};

    async function bootRuntime() {
      let rt = activeRuntime;
      try {
        const connectPromise = rt.connect();
        const bundle =
          rt.mode === 'mcp-app'
            ? await Promise.race([
                connectPromise,
                new Promise<never>((_, reject) =>
                  window.setTimeout(() => reject(new Error('mcp-handshake-timeout')), 2500),
                ),
              ])
            : await connectPromise;
        if (cancelled) return;
        applyStateBundle(bundle, false);
      } catch {
        if (cancelled) return;
        const fallbackRt = new StaticHtmlAdapter(initialPayload);
        rt = fallbackRt;
        setActiveRuntime(fallbackRt);
        const fbBundle = await fallbackRt.connect();
        if (cancelled) return;
        setWorkpacks(fbBundle.workpacks || []);
        setSddConfig(fbBundle.sddConfig || null);
        setCapabilities(fbBundle.capabilities);
      }

      unsubscribe = rt.subscribe((ev) => {
        if (cancelled) return;
        if (ev.type === 'workspace.changed') {
          applyStateBundle(ev.payload, true);
        } else if (ev.type === 'snapshot.updated') {
          if (ev.payload.payload?.ir) {
            setLivePayload(ev.payload.payload);
          }
          if (ev.payload.blueprintDiff !== undefined) {
            setBlueprintDiff(ev.payload.blueprintDiff || null);
          }
        } else if (ev.type === 'git.changed') {
          setGitSync(ev.payload);
        } else if (ev.type === 'workpack.updated') {
          if (Array.isArray(ev.payload.workpacks)) {
            setWorkpacks(ev.payload.workpacks);
          }
          if (ev.payload.workpackAdapter !== undefined) {
            setWorkpackAdapter(ev.payload.workpackAdapter || null);
          }
          if (ev.payload.sddConfig !== undefined) {
            setSddConfig(ev.payload.sddConfig || null);
          }
        } else if (ev.type === 'agent.progress') {
          setRecentEvents((prev) => {
            if (prev.some((x) => x.eventId === ev.payload.eventId)) return prev;
            return [...prev.slice(-49), ev.payload];
          });
        }
      });
    }

    bootRuntime();
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [activeRuntime, initialPayload]);

  const { ir, config, workbench } = livePayload;
  const activeCount = useMemo(() => activeWorkpacks(workpacks).length, [workpacks]);
  const projectTitle = useMemo(
    () => resolveProjectTitle(ir.project?.name, currentWorkspace, workspaces, config.title),
    [ir.project?.name, currentWorkspace, workspaces, config.title],
  );

  useEffect(() => {
    if (typeof document !== 'undefined' && projectTitle) {
      document.title = `${projectTitle} · Boundwright`;
    }
  }, [projectTitle]);

  const handleSelectWorkspace = async (
    workspacePath: string,
    targetModuleId?: string | null,
    peerRepo?: string,
  ) => {
    if (!workspacePath) return;
    if (workspacePath === currentWorkspace) {
      if (targetModuleId && ir.modules.some((m) => m.id === targetModuleId)) {
        setActiveModuleId(targetModuleId);
        setActiveTab('blueprint');
        activeRuntime.syncFocusModule?.(targetModuleId);
      }
      return;
    }
    if (!activeRuntime.switchWorkspace) {
      return;
    }
    setSwitchingWorkspace(true);
    try {
      const nextBundle = await activeRuntime.switchWorkspace(workspacePath, {
        moduleId: targetModuleId || null,
      });
      if (nextBundle) {
        applyStateBundle(nextBundle, true);
        if (targetModuleId) {
          const nextMods = nextBundle.payload?.ir?.modules || [];
          if (nextMods.some((m) => m.id === targetModuleId)) {
            setActiveModuleId(targetModuleId);
            setActiveTab('blueprint');
            activeRuntime.syncFocusModule?.(targetModuleId);
          } else {
            activeRuntime.syncFocusModule?.(null);
            showBlueprintNotice({
              text: tx(
                `已切换至关联仓库${peerRepo ? `「${peerRepo}」` : ''}，未找到模块「${targetModuleId}」，已定位至系统全景。`,
                `Switched to peer repo${peerRepo ? ` "${peerRepo}"` : ''}; module "${targetModuleId}" was not found, showing system panorama.`,
              ),
            });
          }
        }
      }
    } catch (err) {
      showBlueprintNotice({
        text: tx(
          `切换工作区失败：${err instanceof Error ? err.message : String(err)}`,
          `Failed to switch workspace: ${err instanceof Error ? err.message : String(err)}`,
        ),
      });
    } finally {
      setSwitchingWorkspace(false);
    }
  };

  const handleSyncBranch = async () => {
    setSyncingBranch(true);
    try {
      const nextBundle = await activeRuntime.syncBranch();
      if (nextBundle) {
        if (nextBundle.payload?.ir) setLivePayload(nextBundle.payload);
        setGitSync(nextBundle.gitSync);
        if (Array.isArray(nextBundle.workpacks)) setWorkpacks(nextBundle.workpacks);
      }
    } finally {
      setSyncingBranch(false);
    }
  };

  const handleCreateWorkpack = async (input: {
    title: string;
    kind: WorkpackKind;
    fixMode?: WorkpackFixMode | null;
    origin: WorkpackOrigin;
    painPoint?: string;
    attachments?: WorkpackAttachmentInput[];
    blockedBy?: string[];
    supersedes?: string[];
    archiveSuperseded?: boolean;
  }) => {
    try {
      const res = await activeRuntime.createWorkpack(input);
      if (Array.isArray(res.workpacks)) {
        setWorkpacks(res.workpacks);
        if (res.workpack) setSelectedWorkpackName(res.workpack.name);
      } else if (res.workpack) {
        const created = res.workpack;
        setWorkpacks((prev) => [created, ...prev.filter((w) => w.name !== created.name)]);
        setSelectedWorkpackName(created.name);
      }
      return {
        workpack: res.workpack,
        readOnly: res.readOnly,
        command: res.command,
        message: res.message,
      };
    } catch (err) {
      return { error: err instanceof Error ? err.message : String(err) };
    }
  };

  const handleUpdateWorkpackContext = async (
    name: string,
    input: {
      painPoint?: string;
      attachments?: WorkpackAttachmentInput[];
      blockedBy?: string[];
    },
  ) => {
    try {
      const res = await activeRuntime.updateWorkpackContext(name, input);
      if (Array.isArray(res.workpacks)) {
        setWorkpacks(res.workpacks);
      } else if (res.workpack) {
        const updated = res.workpack;
        setWorkpacks((prev) => prev.map((w) => (w.name === updated.name ? updated : w)));
      }
      return {
        workpack: res.workpack,
        readOnly: res.readOnly,
        command: res.command,
        message: res.message,
      };
    } catch (err) {
      return { error: err instanceof Error ? err.message : String(err) };
    }
  };

  const handleConfirmGate = async (name: string, gate: 'scope' | 'spec') => {
    try {
      const res = await activeRuntime.confirmWorkpack(name, gate);
      if (res.workpack) {
        const updated = res.workpack;
        setWorkpacks((prev) => prev.map((w) => (w.name === updated.name ? updated : w)));
      }
      return {
        workpack: res.workpack,
        readOnly: res.readOnly,
        command: res.command,
        message: res.message,
      };
    } catch (err) {
      return { error: err instanceof Error ? err.message : String(err) };
    }
  };

  const handleArchiveWorkpack = async (
    name: string,
    input: {
      resolution: 'superseded' | 'cancelled';
      supersededBy?: string;
      reason?: string;
    },
  ) => {
    try {
      const res = await activeRuntime.archiveWorkpack(name, input);
      if (Array.isArray(res.workpacks)) {
        setWorkpacks(res.workpacks);
      } else if (res.workpack) {
        const archived = res.workpack;
        setWorkpacks((prev) => prev.map((w) => (w.name === archived.name ? archived : w)));
      }
      return {
        workpack: res.workpack,
        hasDirtyWorkspace: res.hasDirtyWorkspace,
        terminatedIntent: res.terminatedIntent,
        readOnly: res.readOnly,
        command: res.command,
        message: res.message,
      };
    } catch (err) {
      return { error: err instanceof Error ? err.message : String(err) };
    }
  };

  const handleConfigureSdd = async (input: ConfigureSddInput) => {
    try {
      const res = await activeRuntime.configureSdd(input);
      if (res.sddConfig) setSddConfig(res.sddConfig);
      if (res.workpackAdapter) setWorkpackAdapter(res.workpackAdapter);
      if (Array.isArray(res.workpacks)) setWorkpacks(res.workpacks);
      return {
        sddConfig: res.sddConfig,
        workpackAdapter: res.workpackAdapter,
        syncedChanges: res.syncedChanges,
        readOnly: res.readOnly,
        command: res.command,
        message: res.message,
      };
    } catch (err) {
      return { error: err instanceof Error ? err.message : String(err) };
    }
  };

  const handleLaunchWorkpack = async (name: string, customPrompt?: string) => {
    const res = await activeRuntime.launchWorkpack(name, customPrompt);
    return {
      launched: res.launched,
      shortCommand: res.shortCommand,
      message: res.message || res.reason,
      readOnly: res.readOnly,
    };
  };

  const handleClarifyOrphan = async (
    todo: OrphanTodo,
    decision: 'adopt' | 'refine' | 'cleanup-planned',
    statement?: string,
  ) => {
    setSubmittingClusterId(todo.clusterId);
    try {
      await activeRuntime.submitIntent({
        kind: 'clarify-understanding',
        title: tx(`澄清无主实现 · ${todo.moduleName}`, `Clarify ownerless implementation · ${todo.moduleName}`),
        targetModules: [todo.moduleId],
        allowedPaths: todo.paths,
        autoApply: activeRuntime.mode !== 'static',
        payload: {
          clarifications: [
            {
              clusterId: todo.clusterId,
              moduleId: todo.moduleId,
              decision,
              statement: statement || todo.hypothesis.inferredPurpose,
              unitIds: todo.unitIds,
              paths: todo.paths,
              questionId: todo.questionId,
            },
          ],
        },
      });
      if (activeRuntime.mode !== 'static') {
        const refreshed = await activeRuntime.connect();
        if (refreshed.payload?.ir) setLivePayload(refreshed.payload);
        if (refreshed.blueprintDiff) setBlueprintDiff(refreshed.blueprintDiff);
      }
    } finally {
      setSubmittingClusterId(null);
    }
  };

  const handleConfirmRationale = async (targetId: string, moduleId?: string) => {
    setConfirmingRationaleId(targetId);
    try {
      await activeRuntime.submitIntent({
        kind: 'clarify-understanding',
        title: tx(`确认设计脉络 · ${moduleId || '项目总括'}`, `Confirm design rationale · ${moduleId || 'Project overview'}`),
        targetModules: moduleId ? [moduleId] : ir.modules.map((m) => m.id),
        autoApply: activeRuntime.mode !== 'static',
        payload: {
          channel: 'ui',
          rationaleDecisions: [
            {
              targetId,
              decision: 'confirm',
            },
          ],
        },
      });
      if (activeRuntime.mode !== 'static') {
        const refreshed = await activeRuntime.connect();
        if (refreshed.payload?.ir) setLivePayload(refreshed.payload);
        if (refreshed.blueprintDiff !== undefined) {
          setBlueprintDiff(refreshed.blueprintDiff || null);
        }
      }
      return {};
    } catch (err) {
      return { error: err instanceof Error ? err.message : String(err) };
    } finally {
      setConfirmingRationaleId(null);
    }
  };

  const handleLaunchRationale = async (moduleIds?: string[]) => {
    const res = await activeRuntime.launchRationaleAlignment(moduleIds);
    return {
      launched: res.launched,
      shortCommand: res.shortCommand,
      message: res.message || res.reason,
      readOnly: res.readOnly,
    };
  };

  const handleSubmitQuickstartScope = async (input: {
    focusModules: string[];
    peripheralIds: string[];
    groupRepos?: string[];
  }): Promise<QuickstartSubmitFeedback> => {
    const cleanFocus = input.focusModules.filter(Boolean);
    const cleanGroupRepos = (input.groupRepos || []).filter(Boolean);
    const targetList = cleanGroupRepos.length > 0 ? cleanGroupRepos : cleanFocus;
    const labelSummary = targetList.join(tx('、', ', '));
    setSubmittingQuickstart(true);
    try {
      const isGroupBatch = cleanGroupRepos.length > 0;
      const res = await activeRuntime.submitIntent({
        kind: 'scope-quickstart',
        title: isGroupBatch
          ? tx(`仓库组批量建图 · ${labelSummary}`, `Repo group batch scan · ${labelSummary}`)
          : cleanFocus.length > 1
            ? tx(`批量范围建图 · ${labelSummary}`, `Batch scope scan · ${labelSummary}`)
            : tx(`单模块建图范围 · 聚焦 ${labelSummary}`, `Single-module scan · focus ${labelSummary}`),
        targetModules: targetList,
        autoApply: activeRuntime.mode !== 'static',
        launchSession: activeRuntime.mode !== 'static',
        payload: isGroupBatch
          ? { groupRepos: cleanGroupRepos }
          : {
              focus: cleanFocus[0],
              focusModules: cleanFocus,
              peripheral: input.peripheralIds,
            },
      });

      if (activeRuntime.mode === 'static') {
        const cliCmd = isGroupBatch
          ? `bw bootstrap --group --workspace .`
          : `bw quickstart --focus ${cleanFocus[0]} --workspace .`;
        const message = tx(
          `当前为离线只读快照，无法直接触发扫描。请在项目目录终端运行以下命令，或在 AI 对话窗输入 /bw 针对「${labelSummary}」批量生成蓝图：`,
          `Read-only offline snapshot — cannot trigger a scan directly. Run this command in your terminal or send /bw to your Agent for "${labelSummary}":`,
        );
        showBlueprintNotice({ text: message, command: cliCmd, readOnly: true });
        return {
          status: 'copy-command',
          focusModuleId: targetList[0] || '',
          message,
          command: cliCmd,
          readOnly: true,
        };
      }

      const fallbackCmd =
        res.launchedSession?.fallbackCommand ||
        res.launchedSession?.shortCommand ||
        (res.intent?.intentId ? `/bw apply ${res.intent.intentId}` : `/bw`);

      if (res.launchedSession?.launched) {
        const message = isGroupBatch
          ? tx(
              `已锁定仓库组待建图子仓范围「${labelSummary}」，并在对话窗发起批量蓝图生成（${res.intent.intentId}）；完成后此视图会自动聚合更新。`,
              `Locked repo-group scan scope "${labelSummary}" and started batch blueprint generation (${res.intent.intentId}); this view will refresh automatically when done.`,
            )
          : tx(
              `已锁定扫描范围「${labelSummary}」，并在对话窗发起蓝图生成（${res.intent.intentId}）；扫描完成后蓝图会自动刷新。`,
              `Locked scan scope "${labelSummary}" and started blueprint generation (${res.intent.intentId}); the blueprint will refresh automatically when done.`,
            );
        showBlueprintNotice({ text: message });
        return {
          status: 'launched',
          focusModuleId: targetList[0] || '',
          message,
          command: fallbackCmd,
        };
      }

      const message = isGroupBatch
        ? tx(
            `已锁定待补齐子仓范围「${labelSummary}」。当前面板未绑定对话窗，请复制下方指令发送到 AI 对话窗执行批量建图：`,
            `Locked sub-repo scan scope "${labelSummary}". No linked conversation in this panel — copy the command below into your Agent conversation:`,
          )
        : tx(
            `已锁定扫描范围「${labelSummary}」（未选目录已自动隔离保护）。当前面板未绑定对话窗，请复制下方指令发送到该项目的 AI 对话窗开始生成蓝图：`,
            `Locked scan scope "${labelSummary}" (unselected directories are automatically protected). Copy the command below into your Agent conversation to start:`,
          );
      showBlueprintNotice({ text: message, command: fallbackCmd });
      return {
        status: 'copy-command',
        focusModuleId: targetList[0] || '',
        message,
        command: fallbackCmd,
      };
    } catch (err) {
      const detail = err instanceof Error ? err.message : String(err);
      const message = tx(`发起「${labelSummary}」蓝图扫描失败：${detail}`, `Failed to start blueprint scan for "${labelSummary}": ${detail}`);
      showBlueprintNotice({ text: message });
      return {
        status: 'error',
        focusModuleId: targetList[0] || '',
        message,
      };
    } finally {
      setSubmittingQuickstart(false);
    }
  };

  const handleExportOfflineHtml = async (): Promise<string> => {
    const res = await activeRuntime.exportOfflineHtml();
    return res.message || tx('已完成离线快照导出', 'Offline snapshot exported');
  };

  return (
    <WorkbenchShell
      title={projectTitle}
      activeTab={activeTab}
      activeWorkpackCount={activeCount}
      runtimeMode={capabilities.mode}
      gitSync={gitSync}
      modules={ir.modules}
      syncingBranch={syncingBranch}
      currentWorkspace={currentWorkspace}
      workspaces={workspaces}
      hasFederationGroup={Boolean(workbench?.federation?.group || workbench?.groupOverview)}
      switchingWorkspace={switchingWorkspace}
      onSelectTab={(tab) => setActiveTab(tab)}
      onSyncBranch={handleSyncBranch}
      onSelectWorkspace={activeRuntime.switchWorkspace ? handleSelectWorkspace : undefined}
      notification={blueprintNotice && (
        <BlueprintNotice
          key={blueprintNotice.id}
          notice={blueprintNotice}
          onDismiss={() => setBlueprintNotices((pending) => pending.slice(1))}
        />
      )}
    >
      {activeTab === 'blueprint' && (
        <ViewErrorBoundary
          viewName={t('全景蓝图', 'System Blueprint')}
          resetKey={`${currentWorkspace || ''}:${ir.model.revision}`}
        >
          <BlueprintView
            ir={ir}
            workbench={workbench}
            workpacks={workpacks}
            runtimeMode={capabilities.mode}
            canOpenFile={capabilities.canOpenWorkspaceFile}
            activeModuleId={activeModuleId}
            impactOrigin={impactOrigin}
            submittingClusterId={submittingClusterId}
            submittingQuickstart={submittingQuickstart}
            confirmingRationaleId={confirmingRationaleId}
            onChangeModule={(mid) => {
              setActiveModuleId(mid);
              activeRuntime.syncFocusModule?.(mid);
            }}
            onChangeImpact={(origin) => setImpactOrigin(origin)}
            onNavigatePeer={activeRuntime.switchWorkspace ? handleSelectWorkspace : undefined}
            onOpenWorkpack={(name) => {
              setSelectedWorkpackName(name);
              setActiveTab('workboard');
            }}
            onCreateWorkpack={handleCreateWorkpack}
            onClarifyOrphan={handleClarifyOrphan}
            onConfirmRationale={handleConfirmRationale}
            onLaunchRationale={handleLaunchRationale}
            onNotice={showBlueprintNotice}
            onSubmitQuickstartScope={handleSubmitQuickstartScope}
            onOpenWorkspaceFile={(relPath) => {
              activeRuntime.openWorkspaceFile(relPath).catch(() => {});
            }}
          />
        </ViewErrorBoundary>
      )}

      {activeTab === 'workboard' && (
        <ViewErrorBoundary
          viewName={t('演进看板', 'Evolution Workboard')}
          resetKey={`${currentWorkspace || ''}:${ir.model.revision}-${workpacks.length}`}
        >
          <WorkboardView
            ir={ir}
            workpacks={workpacks}
            workpackAdapter={workpackAdapter}
            sddConfig={sddConfig}
            selectedWorkpackName={selectedWorkpackName}
            gitSync={gitSync}
            recentEvents={recentEvents}
            blueprintDiff={blueprintDiff}
            capabilities={capabilities}
            onSelectWorkpack={(name) => setSelectedWorkpackName(name)}
            onViewImpactInBlueprint={(wp) => {
              setImpactOrigin(impactOriginFromWorkpack(wp));
              setActiveModuleId(null);
              setActiveTab('blueprint');
            }}
            onUpdateWorkpackContext={handleUpdateWorkpackContext}
            onConfirmGate={handleConfirmGate}
            onArchiveWorkpack={handleArchiveWorkpack}
            onConfigureSdd={handleConfigureSdd}
            onLaunchWorkpack={handleLaunchWorkpack}
            onSyncBranch={handleSyncBranch}
            onExportOfflineHtml={handleExportOfflineHtml}
            onOpenWorkspaceFile={(relPath) => {
              activeRuntime.openWorkspaceFile(relPath).catch(() => {});
            }}
          />
        </ViewErrorBoundary>
      )}
    </WorkbenchShell>
  );
}
