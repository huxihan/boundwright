import React, { useEffect, useMemo, useState } from 'react';
import type { Edge, Node } from '@xyflow/react';
import type {
  FederationPeerLink,
  OrphanTodo,
  PublishedPeerContract,
  StatechartIR,
  WorkbenchFederationView,
  WorkbenchPayload,
  Workpack,
  WorkpackFixMode,
  WorkpackOrigin,
} from '../types';
import type { RuntimeMode } from '../runtime/types';
import { cleanModuleName } from '../i18n/humanize';
import { useI18n } from '../i18n/locale';
import {
  layoutBoundaryPanorama,
  layoutStatechartGraph,
  type GraphBounds,
  type LayoutDirection,
  type OrthogonalEdgeData,
} from '../layout/elkLayout';
import { StatechartCanvas, type AnyCanvasNodeData } from './StatechartCanvas';
import { humanText } from '../presentation/copy';
import {
  emptyCounts,
  healthOfBoundary,
  healthOfTransition,
  machineHealthCounts,
  moduleHealthCounts,
  visibleDiagnostics,
  type HealthFilter,
} from '../presentation/health';
import { moduleHardening } from '../presentation/hardening';
import { buildBrief, type BriefTarget } from '../presentation/brief';
import {
  computeFlowImpact,
  computeSystemImpact,
  impactOriginFromModule,
  impactOriginFromState,
  type ImpactOrigin,
} from '../presentation/impact';
import type { WorkpackDraft } from '../presentation/workpack';
import {
  buildCleanupWorkpackTitle,
  buildModuleRationaleStrip,
  buildPanoramaGuide,
  computeGuideFocus,
  resolvePanoramaHighlight,
  type GuideFocusTarget,
  type GuideModuleCardView,
  type GuideStageView,
} from '../presentation/guide';
import { RuleFlowCanvas } from './RuleFlowCanvas';
import { BriefPanel } from './BriefPanel';
import { CollapsibleMatrix } from './CollapsibleMatrix';
import { BlueprintGuide } from './BlueprintGuide';
import type { BlueprintNoticeData } from './BlueprintNotice';
import { RationaleStrip } from './RationaleStrip';
import { EllipsisText } from './EllipsisText';

function defaultDirectionForViewport(): LayoutDirection {
  if (typeof window !== 'undefined' && window.innerWidth < 680) {
    return 'DOWN';
  }
  return 'RIGHT';
}

export interface QuickstartSubmitFeedback {
  status: 'launched' | 'copy-command' | 'error';
  focusModuleId: string;
  message: string;
  command?: string;
  readOnly?: boolean;
}

export interface QuickstartScopeRequest {
  focusModules: string[];
  peripheralIds: string[];
  groupRepos?: string[];
}

interface BlueprintViewProps {
  ir: StatechartIR;
  workbench?: WorkbenchPayload | null;
  workpacks: Workpack[];
  runtimeMode: RuntimeMode;
  canOpenFile: boolean;
  activeModuleId: string | null;
  impactOrigin: ImpactOrigin | null;
  submittingClusterId: string | null;
  submittingQuickstart: boolean;
  confirmingRationaleId?: string | null;
  onNotice: (notice: BlueprintNoticeData) => void;
  onChangeModule: (moduleId: string | null) => void;
  onChangeImpact: (origin: ImpactOrigin | null) => void;
  onOpenWorkpack: (name: string) => void;
  onCreateWorkpack: (input: {
    title: string;
    kind: WorkpackDraft['kind'];
    fixMode?: WorkpackFixMode | null;
    origin: WorkpackOrigin;
  }) => Promise<{ readOnly?: boolean; command?: string; message?: string; error?: string }>;
  onClarifyOrphan: (
    todo: OrphanTodo,
    decision: 'adopt' | 'refine' | 'cleanup-planned',
    statement?: string,
  ) => Promise<void>;
  onConfirmRationale?: (
    targetId: string,
    moduleId?: string,
  ) => Promise<{ error?: string } | void>;
  onLaunchRationale?: (moduleIds?: string[]) => Promise<{
    launched: boolean;
    shortCommand: string;
    message?: string;
    readOnly?: boolean;
  }>;
  onSubmitQuickstartScope: (
    input: QuickstartScopeRequest,
  ) => Promise<QuickstartSubmitFeedback | void>;
  onOpenWorkspaceFile: (relPath: string) => void;
  onNavigatePeer?: (
    workspacePath: string,
    targetModuleId?: string | null,
    peerRepo?: string,
  ) => void;
}

export function BlueprintView({
  ir,
  workbench,
  workpacks,
  runtimeMode,
  canOpenFile,
  activeModuleId,
  impactOrigin,
  submittingClusterId,
  submittingQuickstart,
  confirmingRationaleId,
  onNotice,
  onChangeModule,
  onChangeImpact,
  onOpenWorkpack,
  onCreateWorkpack,
  onClarifyOrphan,
  onConfirmRationale,
  onLaunchRationale,
  onSubmitQuickstartScope,
  onOpenWorkspaceFile,
  onNavigatePeer,
}: BlueprintViewProps) {
  const { locale, isEn, tx: t } = useI18n();
  const [direction] = useState<LayoutDirection>(defaultDirectionForViewport);
  const [healthFilter, setHealthFilter] = useState<HealthFilter>('all');
  const [activeMachineId, setActiveMachineId] = useState<string>('');
  const [selection, setSelection] = useState<BriefTarget | null>(null);
  const [selectedScopeIds, setSelectedScopeIds] = useState<string[]>(() =>
    ir.modules.map((m) => m.id),
  );
  const [quickstartFeedback, setQuickstartFeedback] = useState<QuickstartSubmitFeedback | null>(null);
  const [quickstartCopied, setQuickstartCopied] = useState<'idle' | 'copied' | 'failed'>('idle');
  const [hoveredGuideModuleId, setHoveredGuideModuleId] = useState<string | null>(null);
  const [selectedGuideStage, setSelectedGuideStage] = useState<GuideStageView | null>(null);

  const groupOverview = workbench?.groupOverview || null;
  const isGroupOverview = Boolean(groupOverview);
  const isBootstrap = !isGroupOverview && ir.model.modelId === 'uninitialized-bootstrap';
  const unmappedGroupRepos = useMemo(
    () => (groupOverview ? groupOverview.repos.filter((r) => !r.hasBlueprint) : []),
    [groupOverview],
  );
  const candidateScopeIds = useMemo(
    () =>
      isGroupOverview
        ? unmappedGroupRepos.map((r) => r.id)
        : isBootstrap
          ? ir.modules.map((m) => m.id)
          : [],
    [isGroupOverview, isBootstrap, unmappedGroupRepos, ir.modules],
  );
  const candidateScopeKey = candidateScopeIds.join('\n');

  useEffect(() => {
    setSelectedScopeIds(candidateScopeIds);
  }, [candidateScopeKey]);

  useEffect(() => {
    setQuickstartFeedback(null);
    setQuickstartCopied('idle');
  }, [ir.model.modelId, ir.project?.id, activeModuleId]);

  const toggleScopeId = (id: string) => {
    setSelectedScopeIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  const handleRunQuickstart = async (targets: string[], opts?: { groupRepos?: boolean }) => {
    const cleanTargets = targets.filter(Boolean);
    if (cleanTargets.length === 0) return;
    setQuickstartCopied('idle');
    const feedback = await onSubmitQuickstartScope(
      opts?.groupRepos
        ? {
            focusModules: cleanTargets,
            peripheralIds: [],
            groupRepos: cleanTargets,
          }
        : {
            focusModules: cleanTargets,
            peripheralIds: ir.modules
              .map((m) => m.id)
              .filter((id) => !cleanTargets.includes(id)),
          },
    );
    if (feedback) {
      setQuickstartFeedback(feedback);
    }
  };

  const handleEnterPanoramaItem = (mid: string) => {
    if (groupOverview && onNavigatePeer) {
      const targetRepo = groupOverview.repos.find((r) => r.id === mid);
      if (targetRepo?.path) {
        setSelection(null);
        onNavigatePeer(targetRepo.path, null, targetRepo.name);
        return;
      }
    }
    setSelection(null);
    onChangeModule(mid);
  };

  const handleCopyQuickstartCommand = async (cmd: string) => {
    try {
      await navigator.clipboard.writeText(cmd);
      setQuickstartCopied('copied');
    } catch {
      setQuickstartCopied('failed');
    }
  };

  const activeModule = useMemo(
    () => (activeModuleId ? ir.modules.find((m) => m.id === activeModuleId) || null : null),
    [activeModuleId, ir.modules],
  );

  const activeModuleHardening = useMemo(
    () => (activeModule ? moduleHardening(ir, activeModule.id, workbench) : null),
    [ir, activeModule, workbench, locale],
  );

  const isBlackboxModule = Boolean(
    activeModule && (!activeModule.ready || activeModuleHardening?.level === 'blackbox'),
  );

  const moduleMachines = useMemo(
    () =>
      activeModule && !isBlackboxModule
        ? ir.stateMachines.filter((sm) => sm.moduleIds.includes(activeModule.id))
        : [],
    [activeModule, isBlackboxModule, ir.stateMachines],
  );

  useEffect(() => {
    if (moduleMachines.length > 0) {
      if (!moduleMachines.some((m) => m.id === activeMachineId)) {
        setActiveMachineId(moduleMachines[0].id);
      }
    } else {
      setActiveMachineId('');
    }
    setSelection(null);
    setHoveredGuideModuleId(null);
    setSelectedGuideStage(null);
  }, [activeModuleId, moduleMachines, activeMachineId]);

  const currentMachine = useMemo(
    () => moduleMachines.find((m) => m.id === activeMachineId) || moduleMachines[0] || null,
    [moduleMachines, activeMachineId],
  );

  const visibleStatuses = useMemo(() => visibleDiagnostics(healthFilter), [healthFilter]);

  const systemImpact = useMemo(
    () => (impactOrigin ? computeSystemImpact(ir, impactOrigin) : null),
    [ir, impactOrigin],
  );

  const activeGuideTarget = useMemo<GuideFocusTarget | null>(() => {
    if (hoveredGuideModuleId) {
      return { kind: 'module', moduleId: hoveredGuideModuleId };
    }
    if (selectedGuideStage) {
      return {
        kind: 'stage',
        stageId: selectedGuideStage.id,
        moduleIds: selectedGuideStage.moduleIds,
      };
    }
    return null;
  }, [hoveredGuideModuleId, selectedGuideStage]);

  const guideFocus = useMemo(
    () => (!activeModule ? computeGuideFocus(ir, activeGuideTarget) : null),
    [activeModule, ir, activeGuideTarget],
  );

  const panoramaHighlight = useMemo(
    () => resolvePanoramaHighlight(systemImpact, guideFocus),
    [systemImpact, guideFocus],
  );

  const panoramaGuide = useMemo(
    () => (!activeModule && !isBootstrap && !isGroupOverview ? buildPanoramaGuide(ir, workbench) : null),
    [activeModule, isBootstrap, isGroupOverview, ir, workbench, locale],
  );

  const moduleRationaleStrip = useMemo(
    () =>
      activeModule && !isBlackboxModule
        ? buildModuleRationaleStrip(ir, activeModule.id)
        : null,
    [activeModule, isBlackboxModule, ir, locale],
  );

  const flowImpact = useMemo(
    () =>
      impactOrigin && systemImpact && currentMachine
        ? computeFlowImpact(currentMachine, impactOrigin, systemImpact)
        : null,
    [impactOrigin, systemImpact, currentMachine],
  );

  // 全景图 / 状态流转子图布局
  const [rawNodes, setRawNodes] = useState<Array<Node<AnyCanvasNodeData>>>([]);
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
    let cancelled = false;
    async function runLayout() {
      if (!activeModule) {
        const res = await layoutBoundaryPanorama(ir.modules, ir.boundaries, {
          direction,
          visibleStatuses,
          ir,
          workbench,
        });
        if (!cancelled) {
          setRawNodes(res.nodes);
          setRawEdges(res.edges);
          setGraphBounds(res.bounds);
          setLayoutSeq((n) => n + 1);
        }
        return;
      }
      if (isBlackboxModule || !currentMachine) {
        if (!cancelled) {
          setRawNodes([]);
          setRawEdges([]);
        }
        return;
      }
      const res = await layoutStatechartGraph(currentMachine, {
        direction,
        visibleStatuses,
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
  }, [activeModule, isBlackboxModule, currentMachine, direction, visibleStatuses, ir, workbench, locale]);

  const styledNodes = useMemo(() => {
    return rawNodes.map((n) => {
      if (n.type === 'boundsAnchor') return n;
      const isSelected =
        selection !== null &&
        ((selection.kind === 'module' && n.id === selection.moduleId) ||
          (selection.kind === 'state' && n.id === selection.stateId));
      let isHighlighted = false;
      let isDimmed = false;
      if (!activeModule && panoramaHighlight) {
        isHighlighted = panoramaHighlight.moduleIds.has(n.id);
        isDimmed = !isHighlighted;
      } else if (activeModule && flowImpact) {
        isHighlighted = flowImpact.stateIds.has(n.id);
        isDimmed = !isHighlighted;
      }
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
  }, [rawNodes, activeModule, selection, panoramaHighlight, flowImpact]);

  const styledEdges = useMemo(() => {
    return rawEdges.map((e) => {
      const isSelected =
        selection !== null &&
        ((selection.kind === 'transition' && e.id === selection.transitionId) ||
          (selection.kind === 'boundary' && e.id === selection.boundaryId));
      let isHighlighted = false;
      let isDimmed = false;
      if (!activeModule && panoramaHighlight) {
        isHighlighted = panoramaHighlight.boundaryIds.has(e.id);
        isDimmed = !isHighlighted;
      } else if (activeModule && flowImpact) {
        isHighlighted = flowImpact.transitionIds.has(e.id);
        isDimmed = !isHighlighted;
      }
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
  }, [rawEdges, activeModule, selection, panoramaHighlight, flowImpact]);

  // 健康度汇总计数：严格源自底层 IR，切换过滤或影响点高亮绝不改变计数
  const healthSummary = useMemo(() => {
    if (!activeModule) {
      let okModules = 0;
      const totals = emptyCounts();
      ir.modules.forEach((m) => {
        const c = moduleHealthCounts(ir, m.id);
        totals.drift += c.drift;
        totals.pending += c.pending;
        totals.plan += c.plan;
        if (m.ready && c.drift === 0 && c.pending === 0) okModules += 1;
      });
      const hidden = ir.boundaries.filter(
        (b) => (b.kind === 'relation' || b.kind === 'entangled-drift') && !visibleStatuses.has(b.diagnosticStatus),
      ).length;
      return {
        okCount: okModules,
        okUnit: isGroupOverview ? t('已建图子仓', 'Mapped Repos') : t('正常模块', 'Healthy Modules'),
        counts: totals,
        hidden,
      };
    }
    if (currentMachine) {
      const counts = machineHealthCounts(currentMachine);
      let okTransitions = 0;
      let hidden = 0;
      currentMachine.transitions.forEach((tr) => {
        if (tr.entry) return;
        if (healthOfTransition(tr) === 'ok') okTransitions += 1;
        if (tr.kind !== 'forbidden') {
          const st = (tr.diagnosticStatus || 'PLAN');
          if (!visibleStatuses.has(st)) hidden += 1;
        }
      });
      return { okCount: okTransitions, okUnit: t('正常流转', 'Healthy Transitions'), counts, hidden };
    }
    const counts = moduleHealthCounts(ir, activeModule.id);
    const okBounds = ir.boundaries.filter(
      (b) => b.moduleIds.includes(activeModule.id) && healthOfBoundary(b) === 'ok',
    ).length;
    return { okCount: okBounds, okUnit: t('正常协作', 'Healthy Handoffs'), counts, hidden: 0 };
  }, [activeModule, currentMachine, ir, visibleStatuses, locale, isGroupOverview]);

  const activeBrief = useMemo(
    () => buildBrief({ ir, workbench, workpacks }, selection),
    [ir, workbench, workpacks, selection, locale],
  );

  const effectiveFederation = useMemo<WorkbenchFederationView | null>(() => {
    if (workbench?.federation) {
      return workbench.federation;
    }
    const ext = ir.externalBoundaries;
    if (!Array.isArray(ext) || ext.length === 0) {
      return null;
    }
    const publishedContracts: PublishedPeerContract[] = [];
    const peerLinks: FederationPeerLink[] = [];
    for (const item of ext) {
      if (item.direction === 'publishes') {
        publishedContracts.push({
          contractId: item.contractId || item.id,
          moduleId: item.localModuleId,
          kind: item.kind,
          title: item.title,
          paths: item.paths,
        });
      } else if (item.peerRef) {
        peerLinks.push({
          linkId: item.id,
          localModuleId: item.localModuleId,
          direction: 'consumes',
          title: item.title,
          peerRef: item.peerRef,
          status: item.status || 'DECLARED',
          targetWorkspacePath: item.targetWorkspacePath || null,
        });
      }
    }
    return {
      contractVersion: '1.0',
      repo: ir.project?.id || 'workspace',
      publishedContracts,
      peerLinks,
      consumedByPeers: [],
    };
  }, [ir.externalBoundaries, ir.project?.id, workbench?.federation]);

  const selectedTargetId = useMemo(() => {
    if (!selection) return null;
    if (selection.kind === 'module') return selection.moduleId;
    if (selection.kind === 'state') return selection.stateId;
    if (selection.kind === 'transition') return selection.transitionId;
    return selection.boundaryId;
  }, [selection]);

  const isImpactFromCurrentBrief = useMemo(() => {
    if (!impactOrigin || !selection) return false;
    if (selection.kind === 'module' && impactOrigin.kind === 'module') {
      return selection.moduleId === impactOrigin.moduleId;
    }
    if (selection.kind === 'state' && impactOrigin.kind === 'state') {
      return selection.machineId === impactOrigin.machineId && selection.stateId === impactOrigin.stateId;
    }
    return false;
  }, [impactOrigin, selection]);

  const handleToggleImpactFromBrief = () => {
    if (!selection) return;
    if (isImpactFromCurrentBrief) {
      onChangeImpact(null);
      return;
    }
    if (selection.kind === 'module') {
      onChangeImpact(impactOriginFromModule(ir, selection.moduleId));
    } else if (selection.kind === 'state') {
      onChangeImpact(impactOriginFromState(ir, selection.machineId, selection.stateId));
    }
  };

  const summaryStripNode = (
    <div className="bw-status-strip" id="summary-strip" aria-live="polite">
      <span className="bw-stat-chip chip-VERIFIED" data-status-count="ok">
        {healthSummary.okUnit} <strong>{healthSummary.okCount}</strong>
      </span>
      <span className="bw-stat-chip chip-DRIFT" data-status-count="drift">
        {t('有偏差', 'Drift')} <strong>{healthSummary.counts.drift}</strong>
      </span>
      <span className="bw-stat-chip chip-GAP" data-status-count="pending">
        {t('待确认', 'Pending')} <strong>{healthSummary.counts.pending}</strong>
      </span>
      {healthSummary.counts.plan > 0 && (
        <span className="bw-stat-chip chip-PLAN" data-status-count="plan">
          {t('待实现', 'Planned')} <strong>{healthSummary.counts.plan}</strong>
        </span>
      )}
      <span className="bw-filter-hint" id="filter-notice">
        {healthFilter === 'all'
          ? t('展示全部', 'Showing all')
          : isEn
            ? `Issues only (${healthSummary.hidden} healthy ${healthSummary.hidden === 1 ? 'edge' : 'edges'} hidden)`
            : `只看问题（已隐藏 ${healthSummary.hidden} 条非问题连线）`}
      </span>
    </div>
  );

  const briefNode = (
    <BriefPanel
      brief={activeBrief}
      runtimeMode={runtimeMode}
      activeMachine={activeModule ? currentMachine : null}
      canOpenFile={canOpenFile}
      submittingClusterId={submittingClusterId}
      impactActive={isImpactFromCurrentBrief}
      onClose={() => setSelection(null)}
      onEnterModule={
        !activeModule
          ? (mid) => {
              handleEnterPanoramaItem(mid);
            }
          : undefined
      }
      onHighlightImpact={handleToggleImpactFromBrief}
      onOpenWorkpack={onOpenWorkpack}
      onCreateWorkpack={onCreateWorkpack}
      onClarifyOrphan={onClarifyOrphan}
      onOpenWorkspaceFile={onOpenWorkspaceFile}
      federation={effectiveFederation}
      onNavigatePeer={onNavigatePeer}
    />
  );

  return (
    <div className="bw-view-stack" id="blueprint-view">
      {/* 顶部路径导航 + 模块快捷切换 + 健康度筛选 */}
      <div className="bw-blueprint-bar">
        <nav className="bw-breadcrumb" id="blueprint-breadcrumb" aria-label={t('蓝图层级路径', 'Blueprint breadcrumb')}>
          {activeModule ? (
            <>
              <button
                type="button"
                className="bw-crumb-link"
                data-action="back-to-panorama"
                onClick={() => onChangeModule(null)}
              >
                {t('系统全景', 'System Panorama')}
              </button>
              <span className="bw-crumb-sep">&gt;</span>
              <strong className="bw-crumb-current">{cleanModuleName(activeModule)}</strong>
              {isBootstrap ? (
                <span className="bw-hardening-pill level-unmapped">{t('待建图', 'Not Mapped')}</span>
              ) : (
                activeModuleHardening && (
                  <span className={`bw-hardening-pill level-${activeModuleHardening.level}`}>
                    {activeModuleHardening.label}
                  </span>
                )
              )}
              <button
                type="button"
                className="bw-ghost-btn"
                data-action="open-module-brief"
                onClick={() => setSelection({ kind: 'module', moduleId: activeModule.id })}
              >
                {t('模块简报', 'Module Brief')}
              </button>
            </>
          ) : (
            <>
              <strong className="bw-crumb-current">
                {isGroupOverview ? t('仓库组全景', 'Repo Group Panorama') : t('系统全景', 'System Panorama')}
              </strong>
              <EllipsisText className="bw-crumb-desc" text={humanText(ir.scope, 240)} />
            </>
          )}
        </nav>

        <div className="bw-filter-seg" id="filter-tabs" role="group" aria-label={t('健康度筛选', 'Health filter')}>
          {(
            [
              ['all', t('全部', 'All')],
              ['issues', t('只看问题', 'Issues Only')],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              data-filter={key}
              aria-pressed={healthFilter === key}
              className={`bw-seg-btn ${healthFilter === key ? 'is-active' : ''}`}
              onClick={() => setHealthFilter(key)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* 仓库组全景聚合状态条（已建图子仓直接复用，不要求重复生成；仅对尚未建图的子仓提供批量范围补齐） */}
      {isGroupOverview && !activeModule && groupOverview && (
        groupOverview.unmappedRepos === 0 ? (
          <section
            className="bw-group-summary-card"
            id="group-overview-banner"
            data-group-overview-banner
          >
            <div className="bw-bootstrap-copy">
              <strong>
                {t(
                  `已自动聚合全部 ${groupOverview.mappedRepos}/${groupOverview.totalRepos} 个子仓蓝图`,
                  `Aggregated all ${groupOverview.mappedRepos}/${groupOverview.totalRepos} sub-repo blueprints`,
                )}
              </strong>
              <p className="bw-muted-note">
                {t(
                  '当前仓库组直接复用各子仓已有蓝图，无需重复生成。点击下方任意子仓卡片即可直接进入查看内部蓝图与状态机。',
                  'This repo group reuses existing sub-repo blueprints directly. Click any sub-repo card below to inspect its internal blueprint and state machines.',
                )}
              </p>
            </div>
          </section>
        ) : (
          <section
            className="bw-bootstrap-card"
            id="quickstart-banner"
            data-group-batch-banner
          >
            <div className="bw-bootstrap-copy">
              <strong>
                {groupOverview.mappedRepos > 0
                  ? t(
                      `已聚合 ${groupOverview.mappedRepos}/${groupOverview.totalRepos} 个子仓蓝图 · 可批量补齐剩余 ${groupOverview.unmappedRepos} 个未建图子仓`,
                      `Aggregated ${groupOverview.mappedRepos}/${groupOverview.totalRepos} sub-repo blueprints · ${groupOverview.unmappedRepos} unmapped remaining`,
                    )
                  : t(
                      '仓库组尚未生成蓝图 · 选择子仓范围批量生成',
                      'No repo-group blueprints yet · Select sub-repos to batch scan',
                    )}
              </strong>
              <p className="bw-muted-note">
                {groupOverview.mappedRepos > 0
                  ? t(
                      '已建图的子仓可直接点击卡片进入查看，无需重新生成；下方仅列出尚未建图的子仓，可多选范围一键批量补齐。',
                      'Mapped sub-repos can be opened directly from their cards. Select unmapped sub-repos below to batch-generate blueprints.',
                    )
                  : t(
                      '勾选需要批量生成蓝图的子仓范围（支持多选或全选），点击右侧按钮交由 AI 代理依次完成建图。',
                      'Select the sub-repos to scan (multi-select or select all) and click the button on the right to let the AI agent build their blueprints.',
                    )}
              </p>
              <div className="bw-scope-picker" role="group" aria-label={t('选择批量建图子仓范围', 'Select sub-repos for batch scanning')}>
                {unmappedGroupRepos.map((repo) => {
                  const checked = selectedScopeIds.includes(repo.id);
                  return (
                    <button
                      key={repo.id}
                      type="button"
                      className={`bw-scope-chip ${checked ? 'is-selected' : ''}`}
                      aria-pressed={checked}
                      data-scope-chip={repo.id}
                      onClick={() => toggleScopeId(repo.id)}
                    >
                      <span className="bw-scope-check" aria-hidden="true">
                        {checked ? '✓' : ''}
                      </span>
                      <span>{repo.name}</span>
                    </button>
                  );
                })}
                {unmappedGroupRepos.length > 1 && (
                  <button
                    type="button"
                    className="bw-scope-toggle-all"
                    onClick={() =>
                      setSelectedScopeIds(
                        selectedScopeIds.length === unmappedGroupRepos.length
                          ? []
                          : unmappedGroupRepos.map((r) => r.id),
                      )
                    }
                  >
                    {selectedScopeIds.length === unmappedGroupRepos.length
                      ? t('清空选择', 'Clear selection')
                      : t('全选待建图', 'Select all unmapped')}
                  </button>
                )}
              </div>
            </div>
            <div className="bw-bootstrap-controls">
              <button
                type="button"
                className="bw-btn is-primary"
                data-action="submit-quickstart"
                disabled={submittingQuickstart || selectedScopeIds.length === 0}
                onClick={() => {
                  void handleRunQuickstart(selectedScopeIds, { groupRepos: true });
                }}
              >
                {submittingQuickstart
                  ? t('正在发起批量扫描…', 'Starting batch scan…')
                  : selectedScopeIds.length === unmappedGroupRepos.length && unmappedGroupRepos.length > 1
                    ? t(
                        `批量生成全部待建图子仓（${selectedScopeIds.length} 个）`,
                        `Batch Scan All Unmapped (${selectedScopeIds.length})`,
                      )
                    : t(
                        `批量生成选中仓库蓝图（${selectedScopeIds.length} 个）`,
                        `Scan Selected Repos (${selectedScopeIds.length})`,
                      )}
              </button>
            </div>
            {quickstartFeedback && (
              <div
                className={`bw-bootstrap-feedback is-${quickstartFeedback.status}`}
                role="status"
                data-quickstart-feedback={quickstartFeedback.status}
              >
                <span className="bw-bootstrap-feedback-text">{quickstartFeedback.message}</span>
                {quickstartFeedback.command && (
                  <div className="bw-bootstrap-feedback-cmd">
                    <code className="bw-cmd-code" data-quickstart-command>
                      {quickstartFeedback.command}
                    </code>
                    <button
                      type="button"
                      className="bw-mini-btn is-primary"
                      onClick={() => void handleCopyQuickstartCommand(quickstartFeedback.command!)}
                    >
                      {quickstartCopied === 'copied' ? t('已复制', 'Copied') : t('复制指令', 'Copy command')}
                    </button>
                  </div>
                )}
                {quickstartCopied === 'failed' && (
                  <span className="bw-muted-note">{t('复制失败，可选中上方指令手动复制。', 'Copy failed — select and copy the command manually.')}</span>
                )}
              </div>
            )}
          </section>
        )
      )}

      {/* 未初始化单仓引导横幅：支持多选范围批量生成蓝图，未选目录自动隔离保护 */}
      {isBootstrap && !activeModule && ir.modules.length > 0 && (
        <section className="bw-bootstrap-card" id="quickstart-banner">
          <div className="bw-bootstrap-copy">
            <strong>{t('尚未生成蓝图 · 选择范围批量生成', 'No Blueprint Yet · Select Scope to Scan')}</strong>
            <p className="bw-muted-note">
              {t(
                '勾选本次要生成蓝图的模块范围（支持单选、多选或全仓批量生成）；未勾选的目录会自动隔离为只读保护边界，后续随时按需展开。',
                'Select which modules to scan (single, multiple, or entire repo). Unselected directories are automatically sealed as read-only protected zones.',
              )}
            </p>
            <div className="bw-scope-picker" role="group" aria-label={t('选择蓝图扫描模块范围', 'Select module scan scope')}>
              {ir.modules.map((m) => {
                const checked = selectedScopeIds.includes(m.id);
                return (
                  <button
                    key={m.id}
                    type="button"
                    className={`bw-scope-chip ${checked ? 'is-selected' : ''}`}
                    aria-pressed={checked}
                    data-scope-chip={m.id}
                    onClick={() => toggleScopeId(m.id)}
                  >
                    <span className="bw-scope-check" aria-hidden="true">
                      {checked ? '✓' : ''}
                    </span>
                    <span>{cleanModuleName(m)}</span>
                  </button>
                );
              })}
              {ir.modules.length > 1 && (
                <button
                  type="button"
                  className="bw-scope-toggle-all"
                  onClick={() =>
                    setSelectedScopeIds(
                      selectedScopeIds.length === ir.modules.length
                        ? []
                        : ir.modules.map((m) => m.id),
                    )
                  }
                >
                  {selectedScopeIds.length === ir.modules.length ? t('清空选择', 'Clear') : t('全选', 'Select all')}
                </button>
              )}
            </div>
          </div>
          <div className="bw-bootstrap-controls">
            <button
              type="button"
              className="bw-btn is-primary"
              data-action="submit-quickstart"
              disabled={submittingQuickstart || selectedScopeIds.length === 0}
              onClick={() => {
                void handleRunQuickstart(selectedScopeIds);
              }}
            >
              {submittingQuickstart
                ? t('正在发起扫描…', 'Starting scan…')
                : selectedScopeIds.length === ir.modules.length && ir.modules.length > 1
                  ? t(
                      `全仓批量生成蓝图（${selectedScopeIds.length} 个模块）`,
                      `Scan Entire Repo (${selectedScopeIds.length} modules)`,
                    )
                  : selectedScopeIds.length === 1
                    ? t('生成选中模块蓝图（1 个）', 'Scan Selected Module (1)')
                    : t(
                        `批量生成蓝图（已选 ${selectedScopeIds.length} 个模块）`,
                        `Batch Scan (${selectedScopeIds.length} modules)`,
                      )}
            </button>
          </div>
          {quickstartFeedback && (
            <div
              className={`bw-bootstrap-feedback is-${quickstartFeedback.status}`}
              role="status"
              data-quickstart-feedback={quickstartFeedback.status}
            >
              <span className="bw-bootstrap-feedback-text">{quickstartFeedback.message}</span>
              {quickstartFeedback.command && (
                <div className="bw-bootstrap-feedback-cmd">
                  <code className="bw-cmd-code" data-quickstart-command>
                    {quickstartFeedback.command}
                  </code>
                  <button
                    type="button"
                    className="bw-mini-btn is-primary"
                    onClick={() => void handleCopyQuickstartCommand(quickstartFeedback.command!)}
                  >
                    {quickstartCopied === 'copied' ? t('已复制', 'Copied') : t('复制指令', 'Copy command')}
                  </button>
                </div>
              )}
              {quickstartCopied === 'failed' && (
                <span className="bw-muted-note">{t('复制失败，可选中上方指令手动复制。', 'Copy failed — select and copy the command manually.')}</span>
              )}
            </div>
          )}
        </section>
      )}

      {/* 影响点高亮提示条 */}
      {impactOrigin && systemImpact && (
        <div className="bw-active-spotlight-bar" id="impact-banner" role="status">
          <div>
            <strong>{t(`影响点高亮：${impactOrigin.label}`, `Impact Highlight: ${impactOrigin.label}`)}</strong>
            <span>
              {' '}
              {isEn
                ? `— affects ${systemImpact.moduleIds.size} ${systemImpact.moduleIds.size === 1 ? 'module' : 'modules'}; unrelated areas dimmed (health & hardening counts unchanged)`
                : `— 波及 ${systemImpact.moduleIds.size} 个模块，其余范围已淡化显示（健康度与固化度计数保持不变）`}
            </span>
          </div>
          <button
            type="button"
            className="bw-ghost-btn is-active"
            data-action="clear-impact"
            onClick={() => onChangeImpact(null)}
          >
            {t('退出高亮', 'Exit Highlight')}
          </button>
        </div>
      )}

      {/* 主舞台画布 */}
      <div className="bw-canvas-card">
        {activeModule && (
          <div className="bw-canvas-card-header">
            <div>
              <h3 id="canvas-title">
                {isBootstrap
                  ? t(`${cleanModuleName(activeModule)} · 尚未建图`, `${cleanModuleName(activeModule)} · Not Mapped`)
                  : isBlackboxModule
                    ? t(`${cleanModuleName(activeModule)} · 黑盒保护`, `${cleanModuleName(activeModule)} · Black-Box Protected`)
                    : currentMachine
                      ? currentMachine.name
                      : t(`${cleanModuleName(activeModule)} · 业务规则流向`, `${cleanModuleName(activeModule)} · Rule Flow`)}
              </h3>
              <p className="bw-canvas-subtitle" id="canvas-subtitle">
                <EllipsisText
                  text={humanText(
                    ir.understanding?.modules.find((u) => u.moduleId === activeModule.id)?.purpose ||
                      activeModule.purpose,
                    240,
                  )}
                />
              </p>
            </div>

            {moduleMachines.length > 1 && (
              <div className="bw-machine-tabs" role="tablist" aria-label={t('模块内多流程图切换', 'Module flow switcher')}>
                {moduleMachines.map((sm) => {
                  const mc = machineHealthCounts(sm);
                  const issueTotal = mc.drift + mc.pending;
                  return (
                    <button
                      key={sm.id}
                      type="button"
                      data-machine-tab={sm.id}
                      role="tab"
                      aria-selected={currentMachine?.id === sm.id}
                      className={`bw-machine-tab ${currentMachine?.id === sm.id ? 'is-active' : ''}`}
                      onClick={() => setActiveMachineId(sm.id)}
                    >
                      <span>{sm.name}</span>
                      {issueTotal > 0 && <span className="bw-tab-dot">{issueTotal}</span>}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {!activeModule ? (
          <StatechartCanvas
            nodes={styledNodes}
            edges={styledEdges}
            bounds={graphBounds}
            layoutKey={`panorama-${healthFilter}-${direction}-${layoutSeq}`}
            hasSpotlight={Boolean(impactOrigin)}
            selectedTargetId={selectedTargetId}
            summarySlot={summaryStripNode}
            detailSlot={briefNode}
            onClearSpotlight={() => onChangeImpact(null)}
            onClearSelection={() => setSelection(null)}
            onSelectNode={(nodeId) => setSelection({ kind: 'module', moduleId: nodeId })}
            onSelectEdge={(edgeId) => setSelection({ kind: 'boundary', boundaryId: edgeId })}
            onEnterModule={(mid) => {
              handleEnterPanoramaItem(mid);
            }}
          />
        ) : isBlackboxModule ? (
          <div className="bw-blackbox-stage" id="blackbox-stage">
            {!isBootstrap && <div className="bw-canvas-toolbar">{summaryStripNode}</div>}
            <div className="bw-empty-stage" id="diagram-stage">
              {isBootstrap ? (
                <div className="bw-empty-box bw-unmapped-box" data-unmapped-module={activeModule.id}>
                  <span className="bw-hardening-pill level-unmapped">{t('待建图', 'Not Mapped')}</span>
                  <strong>{t(`「${cleanModuleName(activeModule)}」尚未生成业务蓝图`, `"${cleanModuleName(activeModule)}" has no blueprint yet`)}</strong>
                  <p>
                    {t(
                      `当前仓库还没有蓝图快照，暂时无法查看「${cleanModuleName(activeModule)}」的内部状态流转与业务规则。点击下方按钮将聚焦扫描该目录并生成首份蓝图，其余兄弟目录会自动保持只读隔离保护。`,
                      `This repository has no blueprint snapshot yet, so internal states and rules for "${cleanModuleName(activeModule)}" are not available. Click below to scan this directory while keeping sibling directories read-only protected.`,
                    )}
                  </p>
                  <div className="bw-empty-actions">
                    <button
                      type="button"
                      className="bw-btn is-primary"
                      data-action="quickstart-active-module"
                      disabled={submittingQuickstart}
                      onClick={() => {
                        void handleRunQuickstart([activeModule.id]);
                      }}
                    >
                      {submittingQuickstart
                        ? t('正在发起扫描…', 'Starting scan…')
                        : t(`扫描「${cleanModuleName(activeModule)}」并生成蓝图`, `Scan "${cleanModuleName(activeModule)}" & Build Blueprint`)}
                    </button>
                    <button
                      type="button"
                      className="bw-btn"
                      onClick={() => onChangeModule(null)}
                    >
                      {t('← 返回系统全景', '← Back to System Panorama')}
                    </button>
                  </div>
                  {quickstartFeedback && (
                    <div
                      className={`bw-bootstrap-feedback is-${quickstartFeedback.status}`}
                      role="status"
                      data-quickstart-feedback={quickstartFeedback.status}
                    >
                      <span className="bw-bootstrap-feedback-text">
                        {quickstartFeedback.message}
                      </span>
                      {quickstartFeedback.command && (
                        <div className="bw-bootstrap-feedback-cmd">
                          <code className="bw-cmd-code" data-quickstart-command>
                            {quickstartFeedback.command}
                          </code>
                          <button
                            type="button"
                            className="bw-mini-btn is-primary"
                            onClick={() =>
                              void handleCopyQuickstartCommand(quickstartFeedback.command!)
                            }
                          >
                            {quickstartCopied === 'copied' ? t('已复制', 'Copied') : t('复制指令', 'Copy command')}
                          </button>
                        </div>
                      )}
                      {quickstartCopied === 'failed' && (
                        <span className="bw-muted-note">{t('复制失败，可选中上方指令手动复制。', 'Copy failed — select and copy the command manually.')}</span>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <div className="bw-empty-box">
                  <span className="bw-hardening-pill level-blackbox">{t('黑盒保护', 'Black-Box Protected')}</span>
                  <strong>{t('该模块当前处于黑盒保护边界，不展开内部状态细节', 'This module is sealed in a black-box protected zone')}</strong>
                  <p>
                    {humanText(activeModule.purpose, 68) ||
                      t('暂不改动该模块，其他模块施工时会自动拦截越界修改。', 'Kept untouched; out-of-bounds edits from other modules are automatically blocked.')}
                  </p>
                  <div className="bw-empty-actions">
                    <button
                      type="button"
                      className="bw-btn"
                      onClick={() => onChangeModule(null)}
                    >
                      {t('← 返回系统全景', '← Back to System Panorama')}
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        ) : currentMachine ? (
          <StatechartCanvas
            nodes={styledNodes}
            edges={styledEdges}
            bounds={graphBounds}
            layoutKey={`mod-${activeModule.id}-${currentMachine.id}-${healthFilter}-${direction}-${layoutSeq}`}
            hasSpotlight={Boolean(impactOrigin)}
            selectedTargetId={selectedTargetId}
            summarySlot={summaryStripNode}
            detailSlot={briefNode}
            onClearSpotlight={() => onChangeImpact(null)}
            onClearSelection={() => setSelection(null)}
            onSelectNode={(nodeId) =>
              setSelection({ kind: 'state', machineId: currentMachine.id, stateId: nodeId })
            }
            onSelectEdge={(edgeId) =>
              setSelection({
                kind: 'transition',
                machineId: currentMachine.id,
                transitionId: edgeId,
              })
            }
          />
        ) : (
          <RuleFlowCanvas
            ir={ir}
            moduleId={activeModule.id}
            direction={direction}
            visibleStatuses={visibleStatuses}
            dimmed={Boolean(systemImpact && !systemImpact.moduleIds.has(activeModule.id))}
            summarySlot={summaryStripNode}
            detailSlot={briefNode}
            selectedTargetId={selectedTargetId}
            onClearSelection={() => setSelection(null)}
          />
        )}
      </div>

      {!activeModule &&
        effectiveFederation &&
        (effectiveFederation.peerLinks.length > 0 ||
          effectiveFederation.consumedByPeers.length > 0 ||
          effectiveFederation.publishedContracts.length > 0) && (
          <section
            className="bw-federation-strip"
            data-federation-strip
            aria-label={t('跨仓外部契约边界', 'Cross-Repo Contract Boundaries')}
          >
            <div className="bw-federation-head">
              <div>
                <h3>{t('跨仓外部契约边界', 'Cross-Repo Contract Boundaries')}</h3>
                <p className="bw-muted-note">
                  {effectiveFederation.group
                    ? t(
                        `当前项目组：${effectiveFederation.group.name}（${effectiveFederation.group.memberCount} 个关联仓库）`,
                        `Repo group: ${effectiveFederation.group.name} (${effectiveFederation.group.memberCount} linked repos)`,
                      )
                    : t('本仓与外部关联仓库的公开及消费契约映射', 'Published and consumed contracts between this repo and linked peers')}
                </p>
              </div>
            </div>

            <div className="bw-fed-grid">
              {effectiveFederation.peerLinks.map((lk) => {
                const localMod = ir.modules.find((m) => m.id === lk.localModuleId);
                const localLabel = localMod ? cleanModuleName(localMod) : lk.localModuleId;
                const targetSpec =
                  `${lk.peerRef.repo}:${lk.peerRef.moduleId}` +
                  (lk.peerRef.contractId ? `#${lk.peerRef.contractId}` : '');
                const canJump =
                  runtimeMode !== 'static' &&
                  Boolean(lk.targetWorkspacePath) &&
                  Boolean(onNavigatePeer);
                return (
                  <article key={lk.linkId} className="bw-fed-card" data-peer-card={lk.linkId}>
                    <div className="bw-fed-card-top">
                      <span className="bw-fed-dir">{t('跨仓消费', 'Consumes Peer')}</span>
                      {lk.status === 'UNRESOLVED_PEER' ? (
                        <span className="bw-fed-badge tone-unresolved">{t('本地未检出', 'Not Checked Out')}</span>
                      ) : lk.status === 'RESOLVED' ? (
                        <span className="bw-fed-badge tone-resolved">{t('已关联', 'Linked')}</span>
                      ) : lk.status === 'RESOLVED_MISSING_TARGET' ? (
                        <span className="bw-fed-badge tone-warn">{t('模块待核对', 'Module Unverified')}</span>
                      ) : (
                        <span className="bw-fed-badge tone-readonly">{t('离线声明', 'Offline Decl')}</span>
                      )}
                    </div>
                    <strong className="bw-fed-title">{lk.title || targetSpec}</strong>
                    <p className="bw-fed-route">
                      <span>{localLabel}</span>
                      <span className="bw-crumb-sep">→</span>
                      <code>{targetSpec}</code>
                    </p>
                    {canJump && (
                      <div className="bw-fed-card-actions">
                        <button
                          type="button"
                          className="bw-mini-btn is-primary"
                          data-peer-jump={targetSpec}
                          onClick={() =>
                            onNavigatePeer?.(
                              lk.targetWorkspacePath!,
                              lk.peerRef.moduleId,
                              lk.peerRef.repo,
                            )
                          }
                        >
                          {t('跳转对端模块 →', 'Open Peer Module →')}
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}

              {effectiveFederation.consumedByPeers.map((cb) => {
                const targetMod = ir.modules.find((m) => m.id === cb.targetModuleId);
                const targetLabel = targetMod
                  ? cleanModuleName(targetMod)
                  : cb.targetModuleId || t('本仓模块', 'Local module');
                const callerSpec = `${cb.repo}:${cb.callerModuleId}`;
                const canJump =
                  runtimeMode !== 'static' &&
                  Boolean(cb.workspacePath) &&
                  Boolean(onNavigatePeer);
                return (
                  <article key={cb.linkId} className="bw-fed-card" data-inbound-peer={cb.linkId}>
                    <div className="bw-fed-card-top">
                      <span className="bw-fed-dir">{t('被下游消费', 'Consumed by Peer')}</span>
                      <span className="bw-fed-badge tone-resolved">{t('双向发现', 'Mutual Discovery')}</span>
                    </div>
                    <strong className="bw-fed-title">{cb.title || callerSpec}</strong>
                    <p className="bw-fed-route">
                      <code>{callerSpec}</code>
                      <span className="bw-crumb-sep">→</span>
                      <span>{targetLabel}</span>
                    </p>
                    {canJump && (
                      <div className="bw-fed-card-actions">
                        <button
                          type="button"
                          className="bw-mini-btn"
                          data-consumer-jump={callerSpec}
                          onClick={() =>
                            onNavigatePeer?.(cb.workspacePath, cb.callerModuleId, cb.repo)
                          }
                        >
                          {t('跳转下游消费方 →', 'Open Consumer →')}
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}

              {effectiveFederation.publishedContracts.map((pub) => {
                const mod = ir.modules.find((m) => m.id === pub.moduleId);
                const modLabel = mod ? cleanModuleName(mod) : pub.moduleId;
                return (
                  <article
                    key={pub.contractId}
                    className="bw-fed-card"
                    data-published-contract={pub.contractId}
                  >
                    <div className="bw-fed-card-top">
                      <span className="bw-fed-dir">{t('对外公开契约', 'Published Contract')}</span>
                      <span className="bw-fed-badge tone-published">{pub.kind}</span>
                    </div>
                    <strong className="bw-fed-title">{pub.title || pub.contractId}</strong>
                    <p className="bw-fed-route">
                      <span>{modLabel}</span>
                      <span className="bw-crumb-sep">·</span>
                      <code>{pub.contractId}</code>
                    </p>
                  </article>
                );
              })}
            </div>
          </section>
        )}

      {!activeModule && panoramaGuide && (
        <BlueprintGuide
          guide={panoramaGuide}
          runtimeMode={runtimeMode}
          workpacks={workpacks}
          activeFocusTarget={activeGuideTarget}
          confirmingTargetId={confirmingRationaleId}
          onHoverModule={(mid) => setHoveredGuideModuleId(mid)}
          onToggleStage={(stage) =>
            setSelectedGuideStage((prev) => (prev?.id === stage.id ? null : stage))
          }
          onEnterModule={(mid) => {
            setSelection(null);
            onChangeModule(mid);
          }}
          onOpenWorkpack={onOpenWorkpack}
          onConfirmRationale={onConfirmRationale}
          onLaunchRationale={onLaunchRationale}
          onNotice={onNotice}
          onCreateCleanupWorkpack={(card: GuideModuleCardView) =>
            onCreateWorkpack({
              title: buildCleanupWorkpackTitle(card.moduleName, card.selfCheckDetails),
              kind: 'fix',
              origin: {
                moduleIds: [card.moduleId],
                refs: card.whyDesigned.targetId ? [card.whyDesigned.targetId] : [],
                summary: card.selfCheckPrompt || t('清理已隔离的过期文档或旧方案残留代码', 'Clean up quarantined stale docs or legacy residue code'),
              },
            })
          }
        />
      )}

      {activeModule && !isBlackboxModule && moduleRationaleStrip && (
        <RationaleStrip
          strip={moduleRationaleStrip}
          runtimeMode={runtimeMode}
          workpacks={workpacks}
          confirmingTargetId={confirmingRationaleId}
          onOpenWorkpack={onOpenWorkpack}
          onConfirmRationale={onConfirmRationale}
          onLaunchRationale={onLaunchRationale}
          onNotice={onNotice}
          onCreateCleanupWorkpack={(modId, modName, summary, details) =>
            onCreateWorkpack({
              title: buildCleanupWorkpackTitle(modName, details),
              kind: 'fix',
              origin: {
                moduleIds: [modId],
                refs: [],
                summary,
              },
            })
          }
        />
      )}

      {activeModule && !isBlackboxModule && currentMachine && (
        <CollapsibleMatrix machine={currentMachine} />
      )}
    </div>
  );
}
