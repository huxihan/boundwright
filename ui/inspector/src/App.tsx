import React, { useEffect, useMemo, useState } from 'react';
import type { Edge, Node } from '@xyflow/react';
import type {
  ActionIntent,
  BlueprintDiff,
  DiagnosticStatus,
  GitSyncState,
  InspectorPayload,
  LiveRunEvent,
  OrphanTodo,
  SpotlightIssue,
} from './types';
import {
  cleanModuleName,
  GOVERNANCE_HUMAN_MAP,
  moduleAttentionCount,
  summarizeMachinePlain,
} from './i18n/humanize';
import {
  layoutBoundaryPanorama,
  layoutStatechartGraph,
  type GraphBounds,
  type LayoutDirection,
  type ModuleNodeData,
  type OrthogonalEdgeData,
  type StateNodeData,
} from './layout/elkLayout';
import {
  buildDiscoverableIssues,
  buildModuleGuardrails,
  buildSolutionOptions,
  type DiscoverableIssue,
  type GovernanceTier,
} from './model/actionPlan';
import {
  StaticHtmlAdapter,
  type BlueprintRuntime,
  type RuntimeCapabilities,
} from './runtime';
import { StatechartCanvas } from './components/StatechartCanvas';
import { ContextSidebar, type SelectionTarget } from './components/ContextSidebar';
import { CollapsibleMatrix } from './components/CollapsibleMatrix';
import { IssueDiscoverySection } from './components/IssueDiscoverySection';
import { GovernanceView } from './components/GovernanceView';
import { TodoWorkspaceView } from './components/TodoWorkspaceView';
import { GitSyncBanner } from './components/GitSyncBanner';
import { UnderstandingView } from './components/UnderstandingView';

type FilterMode = 'all' | 'risk' | 'compare';
type WorkspaceTab = 'understanding' | 'flow' | 'governance' | 'todos';

function visibleStatusSet(filter: FilterMode): Set<DiagnosticStatus> {
  if (filter === 'risk') return new Set(['DRIFT', 'GAP']);
  if (filter === 'compare') return new Set(['VERIFIED', 'DRIFT', 'PLAN']);
  return new Set(['VERIFIED', 'PLAN', 'DRIFT', 'GAP', 'FORBIDDEN']);
}

function defaultDirectionForViewport(): LayoutDirection {
  if (typeof window !== 'undefined' && window.innerWidth < 680) {
    return 'DOWN';
  }
  return 'RIGHT';
}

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
  const [activeRuntime, setActiveRuntime] = useState<BlueprintRuntime>(
    () => initialRuntime || new StaticHtmlAdapter(initialPayload),
  );
  const [livePayload, setLivePayload] = useState<InspectorPayload>(initialPayload);
  const [gitSync, setGitSync] = useState<GitSyncState | null>(null);
  const [intents, setIntents] = useState<ActionIntent[]>([]);
  const [recentEvents, setRecentEvents] = useState<LiveRunEvent[]>([]);
  const [blueprintDiff, setBlueprintDiff] = useState<BlueprintDiff | null>(null);
  const [capabilities, setCapabilities] = useState<RuntimeCapabilities>(DEFAULT_CAPABILITIES);
  const [syncingBranch, setSyncingBranch] = useState<boolean>(false);
  const [submittingClusterId, setSubmittingClusterId] = useState<string | null>(null);
  const [submittingQuickstart, setSubmittingQuickstart] = useState<boolean>(false);

  const { ir, config } = livePayload;
  const storageKey = `aek-inspector-v4:${ir.model.modelId}@${ir.model.revision}`;

  const readyModules = useMemo(() => ir.modules.filter((m) => m.ready), [ir.modules]);
  const pendingModules = useMemo(() => ir.modules.filter((m) => !m.ready), [ir.modules]);

  const initialScope = useMemo(() => {
    const firstWithSm = ir.stateMachines[0]?.moduleIds[0];
    if (firstWithSm) return `mod:${firstWithSm}`;
    const firstReady = ir.modules.find((m) => m.ready);
    return firstReady ? `mod:${firstReady.id}` : 'l0';
  }, [ir.stateMachines, ir.modules]);

  // 默认首屏打开「项目理解」（先看业务需求与职责，再联动下钻代码实现与状态机）
  const [workspace, setWorkspace] = useState<WorkspaceTab>('understanding');
  const [activeScope, setActiveScope] = useState<string>(initialScope);
  const [activeMachineId, setActiveMachineId] = useState<string>('');
  const [activeFilter, setActiveFilter] = useState<FilterMode>(config.defaultFilter || 'all');
  const [direction] = useState<LayoutDirection>(defaultDirectionForViewport);
  const [engineerMode, setEngineerMode] = useState<boolean>(false);
  const [activeSpotlight, setActiveSpotlight] = useState<SpotlightIssue | null>(null);
  const [pendingDropdownOpen, setPendingDropdownOpen] = useState<boolean>(false);
  const [selection, setSelection] = useState<SelectionTarget | null>(null);

  const [tierOverrides, setTierOverrides] = useState<Record<string, GovernanceTier>>({});
  const [manualSolutionState, setManualSolutionState] = useState<Record<string, boolean>>({});
  const [completedTaskIds, setCompletedTaskIds] = useState<Set<string>>(() => new Set());

  // 连接三态运行时并订阅 SSE / MCP App 实时推送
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
        if (bundle.payload?.ir) setLivePayload(bundle.payload);
        setGitSync(bundle.gitSync);
        setIntents(bundle.intents || []);
        setRecentEvents(bundle.recentEvents || []);
        if (bundle.blueprintDiff) setBlueprintDiff(bundle.blueprintDiff);
        setCapabilities(bundle.capabilities);
      } catch {
        if (cancelled) return;
        const fallbackRt = new StaticHtmlAdapter(initialPayload);
        rt = fallbackRt;
        setActiveRuntime(fallbackRt);
        const fbBundle = await fallbackRt.connect();
        if (cancelled) return;
        setCapabilities(fbBundle.capabilities);
      }

      unsubscribe = rt.subscribe((ev) => {
        if (cancelled) return;
        if (ev.type === 'snapshot.updated') {
          if (ev.payload.payload?.ir) {
            setLivePayload(ev.payload.payload);
          }
          if (ev.payload.blueprintDiff !== undefined) {
            setBlueprintDiff(ev.payload.blueprintDiff || null);
          }
        } else if (ev.type === 'git.changed') {
          setGitSync(ev.payload);
        } else if (ev.type === 'agent.progress') {
          setRecentEvents((prev) => {
            if (prev.some((x) => x.eventId === ev.payload.eventId)) return prev;
            return [...prev.slice(-49), ev.payload];
          });
        } else if (ev.type === 'intent.updated') {
          if (Array.isArray(ev.payload.intents)) {
            setIntents(ev.payload.intents);
          } else if (ev.payload.intent) {
            const nextIntent = ev.payload.intent;
            setIntents((prev) => {
              const idx = prev.findIndex((i) => i.intentId === nextIntent.intentId);
              if (idx >= 0) {
                const copy = [...prev];
                copy[idx] = nextIntent;
                return copy;
              }
              return [...prev, nextIntent];
            });
          }
        }
      });
    }

    bootRuntime();
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [activeRuntime, initialPayload]);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(storageKey);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed.tierOverrides && typeof parsed.tierOverrides === 'object') {
        setTierOverrides(parsed.tierOverrides);
      }
      if (parsed.manualSolutionState && typeof parsed.manualSolutionState === 'object') {
        setManualSolutionState(parsed.manualSolutionState);
      }
      if (Array.isArray(parsed.completedTaskIds)) {
        setCompletedTaskIds(new Set(parsed.completedTaskIds));
      }
    } catch {
      // Ignore storage access errors
    }
  }, [storageKey]);

  useEffect(() => {
    try {
      window.localStorage.setItem(
        storageKey,
        JSON.stringify({
          tierOverrides,
          manualSolutionState,
          completedTaskIds: [...completedTaskIds],
        }),
      );
    } catch {
      // Ignore storage write errors
    }
  }, [storageKey, tierOverrides, manualSolutionState, completedTaskIds]);

  const activeModuleId = activeScope.startsWith('mod:') ? activeScope.slice(4) : null;
  const activeModule = useMemo(
    () => (activeModuleId ? ir.modules.find((m) => m.id === activeModuleId) || null : null),
    [activeModuleId, ir.modules],
  );

  const moduleMachines = useMemo(
    () =>
      activeModuleId
        ? ir.stateMachines.filter((sm) => sm.moduleIds.includes(activeModuleId))
        : [],
    [activeModuleId, ir.stateMachines],
  );

  useEffect(() => {
    if (moduleMachines.length > 0) {
      if (!moduleMachines.some((m) => m.id === activeMachineId)) {
        setActiveMachineId(moduleMachines[0].id);
      }
    } else {
      setActiveMachineId('');
    }
    setActiveSpotlight(null);
    setSelection(null);
  }, [activeScope, moduleMachines, activeMachineId]);

  const currentMachine = useMemo(
    () => moduleMachines.find((m) => m.id === activeMachineId) || moduleMachines[0] || null,
    [moduleMachines, activeMachineId],
  );

  const govTitleMap = useMemo(() => {
    const map = new Map<string, { title: string; tag: string }>();
    ir.governance.modules.forEach((gm) => {
      const recorded = gm.decision.level || gm.recommendedLevel || 'L0';
      const eff = tierOverrides[gm.moduleId] || recorded;
      map.set(gm.moduleId, {
        title: GOVERNANCE_HUMAN_MAP[eff].title,
        tag: gm.decision.level ? '已确认' : '建议',
      });
    });
    return map;
  }, [ir.governance.modules, tierOverrides]);

  const issues = useMemo(
    () => buildDiscoverableIssues(ir, activeModuleId, engineerMode),
    [ir, activeModuleId, engineerMode],
  );

  const activeModuleTier: GovernanceTier = useMemo(() => {
    if (!activeModuleId) return 'L2';
    if (tierOverrides[activeModuleId]) return tierOverrides[activeModuleId];
    const gm = ir.governance.modules.find((g) => g.moduleId === activeModuleId);
    return gm?.decision.level || gm?.recommendedLevel || 'L0';
  }, [activeModuleId, tierOverrides, ir.governance.modules]);

  const guardrails = useMemo(
    () => (activeModuleId ? buildModuleGuardrails(ir, activeModuleId, activeModuleTier) : null),
    [ir, activeModuleId, activeModuleTier],
  );

  const allSolutions = useMemo(
    () => buildSolutionOptions(ir, null, tierOverrides),
    [ir, tierOverrides],
  );

  const moduleSolutions = useMemo(
    () => (activeModuleId ? buildSolutionOptions(ir, activeModuleId, tierOverrides) : allSolutions),
    [ir, activeModuleId, tierOverrides, allSolutions],
  );

  const selectedSolutionIds = useMemo(() => {
    const set = new Set<string>();
    const pool = new Map<string, boolean>();
    for (const s of [...allSolutions, ...moduleSolutions]) {
      pool.set(s.id, s.defaultChecked);
    }
    for (const [id, def] of pool.entries()) {
      const explicit = manualSolutionState[id];
      if (explicit === true || (explicit === undefined && def)) {
        set.add(id);
      }
    }
    return set;
  }, [allSolutions, moduleSolutions, manualSolutionState]);

  const scopedActiveTodoCount = useMemo(
    () => moduleSolutions.filter((s) => selectedSolutionIds.has(s.id)).length,
    [moduleSolutions, selectedSolutionIds],
  );

  const totalActiveTodoCount = useMemo(
    () => allSolutions.filter((s) => selectedSolutionIds.has(s.id)).length,
    [allSolutions, selectedSolutionIds],
  );

  const orphanTodoCount = ir.understanding?.summary.orphanTodoCount || 0;

  // Graph Layout (runs when in flow workspace)
  const [rawNodes, setRawNodes] = useState<Array<Node<StateNodeData | ModuleNodeData>>>([]);
  const [rawEdges, setRawEdges] = useState<Array<Edge<OrthogonalEdgeData>>>([]);
  const [graphBounds, setGraphBounds] = useState<GraphBounds>({
    minX: 0,
    minY: 0,
    maxX: 900,
    maxY: 400,
    width: 900,
    height: 400,
  });
  const [layoutSeq, setLayoutSeq] = useState(0);

  useEffect(() => {
    if (workspace !== 'flow') return undefined;
    let cancelled = false;
    const vis = visibleStatusSet(activeFilter);

    async function runLayout() {
      if (activeScope === 'l0') {
        const res = await layoutBoundaryPanorama(ir.modules, ir.boundaries, govTitleMap, {
          direction,
          visibleStatuses: vis,
          engineerMode,
        });
        if (!cancelled) {
          setRawNodes(res.nodes);
          setRawEdges(res.edges);
          setGraphBounds(res.bounds);
          setLayoutSeq((n) => n + 1);
        }
        return;
      }
      if (!activeModule || !activeModule.ready || !currentMachine) {
        if (!cancelled) {
          setRawNodes([]);
          setRawEdges([]);
        }
        return;
      }
      const res = await layoutStatechartGraph(currentMachine, {
        direction,
        visibleStatuses: vis,
        engineerMode,
      });
      if (!cancelled) {
        setRawNodes(res.nodes);
        setRawEdges(res.edges);
        setGraphBounds(res.bounds);
        setLayoutSeq((n) => n + 1);
      }
    }

    runLayout();
    return () => {
      cancelled = true;
    };
  }, [workspace, activeScope, activeModule, currentMachine, activeFilter, direction, engineerMode, ir, govTitleMap]);

  const styledNodes = useMemo(() => {
    const spotNodes = activeSpotlight ? new Set(activeSpotlight.nodeIds) : null;
    return rawNodes.map((n) => {
      const isSelected =
        selection !== null &&
        ((selection.kind === 'module' && n.id === selection.moduleId) ||
          (selection.kind === 'state' && n.id === selection.stateId));
      const isHighlighted = spotNodes ? spotNodes.has(n.id) : false;
      const isDimmed = spotNodes ? !isHighlighted && n.type !== 'boundsAnchor' : false;
      return {
        ...n,
        data: {
          ...n.data,
          selected: isSelected,
          highlighted: isHighlighted,
          dimmed: isDimmed,
        },
      };
    });
  }, [rawNodes, activeSpotlight, selection]);

  const styledEdges = useMemo(() => {
    const spotEdges = activeSpotlight ? new Set(activeSpotlight.edgeIds) : null;
    return rawEdges.map((e) => {
      const isSelected =
        selection !== null &&
        ((selection.kind === 'transition' && e.id === selection.transitionId) ||
          (selection.kind === 'boundary' && e.id === selection.boundaryId));
      const isHighlighted = spotEdges ? spotEdges.has(e.id) : false;
      const isDimmed = spotEdges ? !isHighlighted : false;
      return {
        ...e,
        zIndex: isHighlighted || isSelected ? 5 : e.zIndex,
        data: {
          ...e.data!,
          selected: isSelected,
          highlighted: isHighlighted,
          dimmed: isDimmed,
        },
      };
    });
  }, [rawEdges, activeSpotlight, selection]);

  const statusStats = useMemo(() => {
    const vis = visibleStatusSet(activeFilter);
    if (activeScope === 'l0' || !currentMachine) {
      const counts = { VERIFIED: 0, PLAN: 0, DRIFT: 0, GAP: 0, UNHANDLED_GAP: 0 };
      let hidden = 0;
      ir.boundaries.forEach((b) => {
        if (b.diagnosticStatus in counts) {
          counts[b.diagnosticStatus as keyof typeof counts] += 1;
        }
        if (!vis.has(b.diagnosticStatus)) hidden += 1;
      });
      return { counts, hidden };
    }
    let hidden = 0;
    currentMachine.transitions.forEach((t) => {
      if (!t.entry && t.kind !== 'forbidden') {
        const st = (t.diagnosticStatus || 'PLAN') as DiagnosticStatus;
        if (!vis.has(st)) hidden += 1;
      }
    });
    return {
      counts: {
        VERIFIED: currentMachine.summary.VERIFIED,
        PLAN: currentMachine.summary.PLAN,
        DRIFT: currentMachine.summary.DRIFT,
        GAP: currentMachine.summary.GAP,
        UNHANDLED_GAP: currentMachine.summary.UNHANDLED_GAP,
      },
      hidden,
    };
  }, [activeScope, currentMachine, activeFilter, ir.boundaries]);

  const handleFocusSpotlightFromIssue = (issue: DiscoverableIssue, spot: SpotlightIssue) => {
    if (activeSpotlight?.id === spot.id) {
      setActiveSpotlight(null);
      return;
    }
    setWorkspace('flow');
    if (issue.moduleId && activeScope !== `mod:${issue.moduleId}`) {
      setActiveScope(`mod:${issue.moduleId}`);
    }
    if (issue.machineId && issue.machineId !== activeMachineId) {
      setActiveMachineId(issue.machineId);
    }
    setSelection(null);
    window.setTimeout(() => {
      setActiveSpotlight(spot);
      const stage = document.getElementById('diagram-stage');
      if (stage) stage.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 30);
  };

  const handleToggleSolutionIncluded = (solutionId: string) => {
    const currentlyChecked = selectedSolutionIds.has(solutionId);
    setManualSolutionState((prev) => ({
      ...prev,
      [solutionId]: !currentlyChecked,
    }));
  };

  const handleToggleTaskDone = (solutionId: string) => {
    setCompletedTaskIds((prev) => {
      const next = new Set(prev);
      if (next.has(solutionId)) next.delete(solutionId);
      else next.add(solutionId);
      return next;
    });
  };

  const handleChangeModuleTier = (moduleId: string, tier: GovernanceTier) => {
    setTierOverrides((prev) => ({ ...prev, [moduleId]: tier }));
    if (activeRuntime.mode !== 'static') {
      activeRuntime
        .saveDecisions([
          {
            moduleId,
            level: tier,
            owner: 'Owner',
            reason: `在交互式蓝图切换治理挡位为 ${tier}`,
          },
        ])
        .then((nextBundle) => {
          if (nextBundle?.payload?.ir) {
            setLivePayload(nextBundle.payload);
            if (nextBundle.gitSync) setGitSync(nextBundle.gitSync);
          }
        })
        .catch(() => {});
    }
  };

  const handleSyncBranch = async () => {
    setSyncingBranch(true);
    try {
      const nextBundle = await activeRuntime.syncBranch();
      if (nextBundle) {
        if (nextBundle.payload?.ir) setLivePayload(nextBundle.payload);
        setGitSync(nextBundle.gitSync);
      }
    } finally {
      setSyncingBranch(false);
    }
  };

  const handleClarifyOrphan = async (
    todo: OrphanTodo,
    decision: 'adopt' | 'refine' | 'cleanup-planned',
    statement?: string,
  ) => {
    setSubmittingClusterId(todo.clusterId);
    try {
      const res = await activeRuntime.submitIntent({
        kind: 'clarify-understanding',
        title: `澄清无主实现 · ${todo.moduleName}`,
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
      setIntents((prev) => [...prev, res.intent]);
      if (activeRuntime.mode !== 'static') {
        const refreshed = await activeRuntime.connect();
        if (refreshed.payload?.ir) setLivePayload(refreshed.payload);
        if (refreshed.blueprintDiff) setBlueprintDiff(refreshed.blueprintDiff);
      }
    } finally {
      setSubmittingClusterId(null);
    }
  };

  const handleSubmitQuickstartScope = async (
    focusModuleId: string,
    peripheralIds: string[],
  ) => {
    setSubmittingQuickstart(true);
    try {
      const res = await activeRuntime.submitIntent({
        kind: 'scope-quickstart',
        title: `极速破冰范围 · 聚焦 ${focusModuleId}`,
        targetModules: [focusModuleId],
        autoApply: activeRuntime.mode !== 'static',
        launchSession: activeRuntime.mode !== 'static',
        payload: {
          focus: focusModuleId,
          peripheral: peripheralIds,
        },
      });
      setIntents((prev) => [...prev, res.intent]);
      setWorkspace('todos');
    } finally {
      setSubmittingQuickstart(false);
    }
  };

  const handleDispatchSolutionsIntent = async ({
    launchSession,
  }: {
    launchSession: boolean;
  }) => {
    const candidateSolutions = activeModule ? moduleSolutions : allSolutions;
    const chosen = candidateSolutions.filter((s) => selectedSolutionIds.has(s.id));
    const targetMods = Array.from(new Set(chosen.map((s) => s.moduleId)));
    const allowedPaths = Array.from(new Set(chosen.flatMap((s) => s.targetPaths)));
    const protectedPaths = Array.from(
      new Set(
        ir.modules
          .filter((m) => !m.ready || (tierOverrides[m.id] || '') === 'L0')
          .flatMap((m) => m.ownership.owned.flatMap((u) => u.paths)),
      ),
    );
    const decisions = targetMods.map((mid) => {
      const gm = ir.governance.modules.find((g) => g.moduleId === mid);
      const lvl = tierOverrides[mid] || gm?.decision.level || gm?.recommendedLevel || 'L1';
      return {
        moduleId: mid,
        level: lvl,
        owner: 'Owner',
        reason: `蓝图协同执行台确认挡位 ${lvl}`,
      };
    });

    const res = await activeRuntime.submitIntent({
      kind: 'implement-solutions',
      title: `${activeModule ? cleanModuleName(activeModule) : '全仓就绪模块'} · 推进 ${
        chosen.length
      } 项改造与门禁`,
      targetModules: targetMods,
      allowedPaths,
      protectedPaths,
      launchSession,
      payload: {
        decisions,
        solutions: chosen.map((s) => ({
          id: s.id,
          group: s.group,
          moduleId: s.moduleId,
          title: s.title,
          taskText: s.taskText,
          targetPaths: s.targetPaths,
        })),
      },
    });
    setIntents((prev) => [...prev, res.intent]);
    const launchMsg = res.launchedSession?.message;
    return {
      intent: res.intent,
      message: launchMsg,
    };
  };

  const handleLaunchIntentSession = async (intentId: string): Promise<string> => {
    const res = await activeRuntime.launchSession(intentId);
    if (res.launched) {
      return res.message || `✓ 已拉起新代理会话执行 ${intentId}`;
    }
    return (
      res.message ||
      `已准备就绪：请在代理对话窗输入 /bw apply ${intentId} 启动执行`
    );
  };

  const handleExportOfflineHtml = async (): Promise<string> => {
    const res = await activeRuntime.exportOfflineHtml();
    return res.message || '已完成离线 HTML 导出';
  };

  const runtimeBadgeLabel =
    capabilities.mode === 'mcp-app'
      ? 'IDE 原生面板'
      : capabilities.mode === 'live'
        ? '实时守护服务'
        : '离线静态快照';

  return (
    <div className="aek-app-shell">
      <header className="aek-topbar">
        <div className="aek-topbar-brand">
          <span className="aek-brand-dot" />
          <div>
            <h1 className="aek-project-title">{config.title}</h1>
            <div className="aek-project-meta">
              面向：{config.audience}
              {engineerMode && (
                <span>
                  {' '}
                  · 模型 <code>{ir.model.modelId}@{ir.model.revision}</code>
                </span>
              )}
              {' · '}
              <a href="index.md">文档总览</a>
              {' · '}
              <a href="sources.md">依据回查</a>
            </div>
          </div>
        </div>

        {/* 四维认知工作区切换（默认首屏：项目理解） */}
        <nav className="aek-workspace-nav" id="workspace-tabs" aria-label="功能视图切换">
          <button
            type="button"
            data-workspace="understanding"
            className={`aek-ws-tab ${workspace === 'understanding' ? 'is-active' : ''}`}
            onClick={() => setWorkspace('understanding')}
          >
            <span>项目理解</span>
            {orphanTodoCount > 0 && (
              <span className="aek-ws-count is-warn">{orphanTodoCount}</span>
            )}
          </button>
          <button
            type="button"
            data-workspace="flow"
            className={`aek-ws-tab ${workspace === 'flow' ? 'is-active' : ''}`}
            onClick={() => setWorkspace('flow')}
          >
            业务与流转
          </button>
          <button
            type="button"
            data-workspace="governance"
            className={`aek-ws-tab ${workspace === 'governance' ? 'is-active' : ''}`}
            onClick={() => setWorkspace('governance')}
          >
            改造与约束
          </button>
          <button
            type="button"
            data-workspace="todos"
            className={`aek-ws-tab ${workspace === 'todos' ? 'is-active' : ''}`}
            onClick={() => setWorkspace('todos')}
          >
            <span>协同执行台</span>
            <span className="aek-ws-count">{totalActiveTodoCount}</span>
          </button>
        </nav>

        <div className="aek-topbar-controls">
          <span className={`aek-runtime-pill mode-${capabilities.mode}`} id="runtime-mode-badge">
            {runtimeBadgeLabel}
          </span>
          <label className="aek-eng-toggle" title="展开代码文件路径、内部标识与核对参数">
            <input
              type="checkbox"
              checked={engineerMode}
              onChange={(e) => setEngineerMode(e.target.checked)}
            />
            <span>工程师明细</span>
          </label>
        </div>
      </header>

      <GitSyncBanner
        gitSync={gitSync}
        runtimeMode={capabilities.mode}
        syncing={syncingBranch}
        onSyncBranch={handleSyncBranch}
      />

      {/* 模块切换条（项目理解、业务与流转、改造与约束共用） */}
      {workspace !== 'todos' && ir.model.modelId !== 'uninitialized-bootstrap' && (
        <nav className="aek-module-bar" aria-label="模块范围切换">
          <div className="aek-scope-pills" id="scope-tabs">
            <button
              type="button"
              data-scope="l0"
              className={`aek-mod-pill ${activeScope === 'l0' ? 'is-active' : ''}`}
              onClick={() => {
                setActiveScope('l0');
                setPendingDropdownOpen(false);
              }}
            >
              系统全景
            </button>

            {readyModules.map((m) => {
              const attn = moduleAttentionCount(m);
              const scopeKey = `mod:${m.id}`;
              return (
                <button
                  key={m.id}
                  type="button"
                  data-scope={scopeKey}
                  className={`aek-mod-pill ${activeScope === scopeKey ? 'is-active' : ''}`}
                  onClick={() => {
                    setActiveScope(scopeKey);
                    setPendingDropdownOpen(false);
                  }}
                >
                  <span>{cleanModuleName(m)}</span>
                  {attn > 0 ? (
                    <span className="aek-attn-badge">{attn}</span>
                  ) : (
                    <span className="aek-ok-dot" title="无异常" />
                  )}
                </button>
              );
            })}

            {pendingModules.length > 0 &&
              pendingModules.length <= 2 &&
              pendingModules.map((m) => {
                const scopeKey = `mod:${m.id}`;
                return (
                  <button
                    key={m.id}
                    type="button"
                    data-scope={scopeKey}
                    className={`aek-mod-pill is-pending-pill ${activeScope === scopeKey ? 'is-active' : ''}`}
                    onClick={() => setActiveScope(scopeKey)}
                  >
                    {cleanModuleName(m)}（未展开）
                  </button>
                );
              })}

            {pendingModules.length > 2 && (
              <div className="aek-dropdown-wrap">
                <button
                  type="button"
                  className={`aek-mod-pill is-pending-pill ${
                    activeModule && !activeModule.ready ? 'is-active' : ''
                  }`}
                  onClick={() => setPendingDropdownOpen((v) => !v)}
                >
                  {activeModule && !activeModule.ready
                    ? `保护边界：${cleanModuleName(activeModule)} ▾`
                    : `其他保护模块 (${pendingModules.length}) ▾`}
                </button>
                {pendingDropdownOpen && (
                  <div className="aek-dropdown-menu">
                    {pendingModules.map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        data-scope={`mod:${m.id}`}
                        className="aek-dropdown-item"
                        onClick={() => {
                          setActiveScope(`mod:${m.id}`);
                          setPendingDropdownOpen(false);
                        }}
                      >
                        <span>{cleanModuleName(m)}</span>
                        <span className="aek-muted-tag">保护边界</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {workspace === 'flow' && (
            <div className="aek-filter-seg" id="filter-tabs" role="group" aria-label="流转筛选">
              {(
                [
                  ['all', '全部流转'],
                  ['risk', '只看异常与待查'],
                  ['compare', '现状对比规划'],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  data-filter={key}
                  aria-pressed={activeFilter === key}
                  className={`aek-seg-btn ${activeFilter === key ? 'is-active' : ''}`}
                  onClick={() => setActiveFilter(key)}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
        </nav>
      )}

      <main className="aek-main-container">
        {workspace === 'understanding' && (
          <UnderstandingView
            ir={ir}
            activeModule={activeModule}
            engineerMode={engineerMode}
            capabilities={capabilities}
            submittingClusterId={submittingClusterId}
            submittingQuickstart={submittingQuickstart}
            onSelectModuleScope={(sc) => setActiveScope(sc)}
            onJumpToFlowMachine={(modId, smId) => {
              setActiveScope(`mod:${modId}`);
              if (smId) setActiveMachineId(smId);
              setWorkspace('flow');
            }}
            onOpenWorkspaceFile={(relPath) => {
              activeRuntime.openWorkspaceFile(relPath).catch(() => {});
            }}
            onClarifyOrphan={handleClarifyOrphan}
            onSubmitQuickstartScope={handleSubmitQuickstartScope}
          />
        )}

        {workspace === 'flow' && (
          <div className="aek-view-stack" id="flow-view">
            {/* Full-Row Module Description Header */}
            <div className="aek-context-header">
              <div className="aek-context-text">
                <h2>
                  {activeScope === 'l0'
                    ? '系统模块职责与协作全景'
                    : cleanModuleName(activeModule!)}
                </h2>
                <p className="aek-section-desc">
                  {activeScope === 'l0'
                    ? ir.scope
                    : `${activeModule?.purpose || ''} · 边界：${activeModule?.boundary || '已定界'}`}
                </p>
              </div>
            </div>

            {activeSpotlight && (
              <div className="aek-active-spotlight-bar">
                <div>
                  <strong>路径高亮：{activeSpotlight.title}</strong> — {activeSpotlight.detail}
                </div>
                <button
                  type="button"
                  className="aek-ghost-btn is-active"
                  onClick={() => setActiveSpotlight(null)}
                >
                  退出高亮
                </button>
              </div>
            )}

            {/* Full-Width Diagram Card */}
            <div className="aek-canvas-card">
              <div className="aek-canvas-card-header">
                <div>
                  <h3 id="canvas-title">
                    {activeScope === 'l0'
                      ? '模块边界与交接关系图'
                      : currentMachine
                        ? currentMachine.name
                        : `${cleanModuleName(activeModule!)} · 说明`}
                  </h3>
                  <p className="aek-canvas-subtitle" id="canvas-subtitle">
                    {activeScope === 'l0'
                      ? '展示各业务模块职责边界与跨模块交接关系'
                      : !activeModule?.ready
                        ? '该模块当前作为保护边界，未展开内部源码流转。'
                        : currentMachine
                          ? summarizeMachinePlain(currentMachine)
                          : '无跨步骤状态保持的纯规则模块。'}
                  </p>
                </div>

                {moduleMachines.length > 1 && (
                  <div className="aek-machine-tabs" role="tablist" aria-label="模块内多流程图切换">
                    {moduleMachines.map((sm) => {
                      const riskCount = sm.summary.DRIFT + sm.summary.GAP;
                      return (
                        <button
                          key={sm.id}
                          type="button"
                          data-machine-tab={sm.id}
                          role="tab"
                          aria-selected={currentMachine?.id === sm.id}
                          className={`aek-machine-tab ${
                            currentMachine?.id === sm.id ? 'is-active' : ''
                          }`}
                          onClick={() => setActiveMachineId(sm.id)}
                        >
                          <span>{sm.name}</span>
                          {riskCount > 0 && <span className="aek-tab-dot">{riskCount}</span>}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>

              {(() => {
                const summaryStripNode = (
                  <div className="aek-status-strip" id="summary-strip" aria-live="polite">
                    <span className="aek-stat-chip chip-VERIFIED" data-status-count="VERIFIED">
                      已核实 <strong>{statusStats.counts.VERIFIED}</strong>
                    </span>
                    <span className="aek-stat-chip chip-DRIFT" data-status-count="DRIFT">
                      实现偏差 <strong>{statusStats.counts.DRIFT}</strong>
                    </span>
                    <span className="aek-stat-chip chip-PLAN" data-status-count="PLAN">
                      待实现规划 <strong>{statusStats.counts.PLAN}</strong>
                    </span>
                    <span className="aek-stat-chip chip-GAP" data-status-count="GAP">
                      待查明 <strong>{statusStats.counts.GAP}</strong>
                    </span>
                    {(engineerMode || statusStats.counts.UNHANDLED_GAP > 0) && (
                      <span className="aek-stat-chip chip-UNHANDLED" data-status-count="UNHANDLED_GAP">
                        未定义边界 <strong>{statusStats.counts.UNHANDLED_GAP}</strong>
                      </span>
                    )}
                    <span className="aek-filter-hint" id="filter-notice">
                      {activeFilter === 'all'
                        ? '展示全部流转'
                        : `已过滤隐藏 ${statusStats.hidden} 条非焦点流转`}
                    </span>
                  </div>
                );

                const selectedTargetId = selection
                  ? selection.kind === 'module'
                    ? selection.moduleId
                    : selection.kind === 'state'
                      ? selection.stateId
                      : selection.kind === 'transition'
                        ? selection.transitionId
                        : selection.boundaryId
                  : null;

                return activeScope === 'l0' || (activeModule?.ready && currentMachine) ? (
                  <StatechartCanvas
                    nodes={styledNodes}
                    edges={styledEdges}
                    bounds={graphBounds}
                    layoutKey={`${activeScope}-${currentMachine?.id || 'l0'}-${activeFilter}-${direction}-${layoutSeq}`}
                    hasSpotlight={Boolean(activeSpotlight)}
                    selectedTargetId={selectedTargetId}
                    summarySlot={summaryStripNode}
                    onClearSpotlight={() => setActiveSpotlight(null)}
                    onClearSelection={() => setSelection(null)}
                    onSelectNode={(nodeId, kind) => {
                      if (kind === 'module') {
                        setSelection({ kind: 'module', moduleId: nodeId });
                      } else if (currentMachine) {
                        setSelection({ kind: 'state', machineId: currentMachine.id, stateId: nodeId });
                      }
                    }}
                    onSelectEdge={(edgeId, kind) => {
                      if (kind === 'boundary') {
                        setSelection({ kind: 'boundary', boundaryId: edgeId });
                      } else if (currentMachine) {
                        setSelection({
                          kind: 'transition',
                          machineId: currentMachine.id,
                          transitionId: edgeId,
                        });
                      }
                    }}
                    detailSlot={
                      <ContextSidebar
                        selection={selection}
                        modules={ir.modules}
                        boundaries={ir.boundaries}
                        machines={ir.stateMachines}
                        govItems={ir.governance.items}
                        govModules={ir.governance.modules}
                        engineerMode={engineerMode}
                        onClose={() => setSelection(null)}
                        onEnterModule={
                          activeScope === 'l0'
                            ? (mid) => {
                                setSelection(null);
                                setActiveScope(`mod:${mid}`);
                              }
                            : undefined
                        }
                      />
                    }
                  />
                ) : (
                  <>
                    <div className="aek-canvas-toolbar">{summaryStripNode}</div>
                    <div className="aek-empty-stage" id="diagram-stage">
                      <div className="aek-empty-box">
                        <strong>
                          {activeModule?.ready ? '本模块无需状态流转图' : '本模块处于保护边界状态'}
                        </strong>
                        <p>{activeModule?.purpose}</p>
                        <p className="aek-muted-note">边界约定：{activeModule?.boundary}</p>
                        <button
                          type="button"
                          className="aek-primary-link-btn"
                          onClick={() => setWorkspace('understanding')}
                        >
                          查看本模块业务需求与代码实现对照 →
                        </button>
                      </div>
                    </div>
                  </>
                );
              })()}
            </div>

            {/* Compact Clickable Deviations & Issues right underneath the diagram */}
            <IssueDiscoverySection
              issues={issues}
              engineerMode={engineerMode}
              activeSpotlightId={activeSpotlight?.id || null}
              selectedSolutionIds={selectedSolutionIds}
              onFocusSpotlight={handleFocusSpotlightFromIssue}
              onToggleSolutionFromIssue={handleToggleSolutionIncluded}
            />

            {activeScope !== 'l0' && activeModule?.ready && currentMachine && (
              <CollapsibleMatrix machine={currentMachine} engineerMode={engineerMode} />
            )}
          </div>
        )}

        {workspace === 'governance' && (
          <GovernanceView
            activeModule={activeModule}
            allModules={ir.modules}
            govModules={ir.governance.modules}
            guardrails={guardrails}
            activeTier={activeModuleTier}
            tierOverrides={tierOverrides}
            activeTodoCount={scopedActiveTodoCount}
            engineerMode={engineerMode}
            onChangeModuleTier={handleChangeModuleTier}
            onResetModuleTier={(moduleId) =>
              setTierOverrides((prev) => {
                const next = { ...prev };
                delete next[moduleId];
                return next;
              })
            }
            onSelectModule={(mid) => setActiveScope(`mod:${mid}`)}
            onOpenTodos={() => setWorkspace('todos')}
          />
        )}

        {workspace === 'todos' && (
          <TodoWorkspaceView
            projectTitle={ir.project.name}
            activeModule={activeModule}
            readyModules={readyModules}
            guardrails={guardrails}
            allSolutions={allSolutions}
            moduleSolutions={moduleSolutions}
            selectedSolutionIds={selectedSolutionIds}
            completedTaskIds={completedTaskIds}
            tierOverrides={tierOverrides}
            gitSync={gitSync}
            intents={intents}
            recentEvents={recentEvents}
            blueprintDiff={blueprintDiff}
            capabilities={capabilities}
            engineerMode={engineerMode}
            onToggleSolutionIncluded={handleToggleSolutionIncluded}
            onToggleTaskDone={handleToggleTaskDone}
            onSelectModuleScope={(sc) => setActiveScope(sc)}
            onDispatchSolutionsIntent={handleDispatchSolutionsIntent}
            onLaunchIntentSession={handleLaunchIntentSession}
            onExportOfflineHtml={handleExportOfflineHtml}
          />
        )}
      </main>
    </div>
  );
}
