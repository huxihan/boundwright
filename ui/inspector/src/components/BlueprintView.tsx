import React, { useEffect, useMemo, useState } from 'react';
import type { Edge, Node } from '@xyflow/react';
import type {
  OrphanTodo,
  StatechartIR,
  WorkbenchPayload,
  Workpack,
  WorkpackFixMode,
  WorkpackOrigin,
} from '../types';
import type { RuntimeMode } from '../runtime/types';
import { cleanModuleName } from '../i18n/humanize';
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
  onSubmitQuickstartScope: (focusModuleId: string, peripheralIds: string[]) => Promise<void>;
  onOpenWorkspaceFile: (relPath: string) => void;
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
}: BlueprintViewProps) {
  const [direction] = useState<LayoutDirection>(defaultDirectionForViewport);
  const [healthFilter, setHealthFilter] = useState<HealthFilter>('all');
  const [activeMachineId, setActiveMachineId] = useState<string>('');
  const [selection, setSelection] = useState<BriefTarget | null>(null);
  const [quickstartFocus, setQuickstartFocus] = useState<string>(() => ir.modules[0]?.id || '');
  const [hoveredGuideModuleId, setHoveredGuideModuleId] = useState<string | null>(null);
  const [selectedGuideStage, setSelectedGuideStage] = useState<GuideStageView | null>(null);

  const isBootstrap = ir.model.modelId === 'uninitialized-bootstrap';

  const activeModule = useMemo(
    () => (activeModuleId ? ir.modules.find((m) => m.id === activeModuleId) || null : null),
    [activeModuleId, ir.modules],
  );

  const activeModuleHardening = useMemo(
    () => (activeModule ? moduleHardening(ir, activeModule.id, workbench) : null),
    [ir, activeModule, workbench],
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
    () => (!activeModule && !isBootstrap ? buildPanoramaGuide(ir, workbench) : null),
    [activeModule, isBootstrap, ir, workbench],
  );

  const moduleRationaleStrip = useMemo(
    () =>
      activeModule && !isBlackboxModule
        ? buildModuleRationaleStrip(ir, activeModule.id)
        : null,
    [activeModule, isBlackboxModule, ir],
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
  }, [activeModule, isBlackboxModule, currentMachine, direction, visibleStatuses, ir, workbench]);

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
      return { okCount: okModules, okUnit: '正常模块', counts: totals, hidden };
    }
    if (currentMachine) {
      const counts = machineHealthCounts(currentMachine);
      let okTransitions = 0;
      let hidden = 0;
      currentMachine.transitions.forEach((t) => {
        if (t.entry) return;
        if (healthOfTransition(t) === 'ok') okTransitions += 1;
        if (t.kind !== 'forbidden') {
          const st = (t.diagnosticStatus || 'PLAN');
          if (!visibleStatuses.has(st)) hidden += 1;
        }
      });
      return { okCount: okTransitions, okUnit: '正常流转', counts, hidden };
    }
    const counts = moduleHealthCounts(ir, activeModule.id);
    const okBounds = ir.boundaries.filter(
      (b) => b.moduleIds.includes(activeModule.id) && healthOfBoundary(b) === 'ok',
    ).length;
    return { okCount: okBounds, okUnit: '正常协作', counts, hidden: 0 };
  }, [activeModule, currentMachine, ir, visibleStatuses]);

  const activeBrief = useMemo(
    () => buildBrief({ ir, workbench, workpacks }, selection),
    [ir, workbench, workpacks, selection],
  );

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
        有偏差 <strong>{healthSummary.counts.drift}</strong>
      </span>
      <span className="bw-stat-chip chip-GAP" data-status-count="pending">
        待确认 <strong>{healthSummary.counts.pending}</strong>
      </span>
      {healthSummary.counts.plan > 0 && (
        <span className="bw-stat-chip chip-PLAN" data-status-count="plan">
          待实现 <strong>{healthSummary.counts.plan}</strong>
        </span>
      )}
      <span className="bw-filter-hint" id="filter-notice">
        {healthFilter === 'all'
          ? '展示全部'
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
              setSelection(null);
              onChangeModule(mid);
            }
          : undefined
      }
      onHighlightImpact={handleToggleImpactFromBrief}
      onOpenWorkpack={onOpenWorkpack}
      onCreateWorkpack={onCreateWorkpack}
      onClarifyOrphan={onClarifyOrphan}
      onOpenWorkspaceFile={onOpenWorkspaceFile}
    />
  );

  return (
    <div className="bw-view-stack" id="blueprint-view">
      {/* 顶部路径导航 + 模块快捷切换 + 健康度筛选 */}
      <div className="bw-blueprint-bar">
        <nav className="bw-breadcrumb" id="blueprint-breadcrumb" aria-label="蓝图层级路径">
          {activeModule ? (
            <>
              <button
                type="button"
                className="bw-crumb-link"
                data-action="back-to-panorama"
                onClick={() => onChangeModule(null)}
              >
                系统全景
              </button>
              <span className="bw-crumb-sep">&gt;</span>
              <strong className="bw-crumb-current">{cleanModuleName(activeModule)}</strong>
              {activeModuleHardening && (
                <span className={`bw-hardening-pill level-${activeModuleHardening.level}`}>
                  {activeModuleHardening.label}
                </span>
              )}
              <button
                type="button"
                className="bw-ghost-btn"
                data-action="open-module-brief"
                onClick={() => setSelection({ kind: 'module', moduleId: activeModule.id })}
              >
                模块简报
              </button>
            </>
          ) : (
            <>
              <strong className="bw-crumb-current">系统全景</strong>
              <EllipsisText className="bw-crumb-desc" text={humanText(ir.scope, 240)} />
            </>
          )}
        </nav>

        <div className="bw-filter-seg" id="filter-tabs" role="group" aria-label="健康度筛选">
          {(
            [
              ['all', '全部'],
              ['issues', '只看问题'],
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

      {/* 未初始化引导横幅（仅在尚未生成首个快照时出现） */}
      {isBootstrap && ir.modules.length > 0 && (
        <section className="bw-bootstrap-card" id="quickstart-banner">
          <div>
            <strong>选择首个聚焦模块开始建图</strong>
            <p className="bw-muted-note">
              其余目录会自动作为黑盒保护边界隔离，生成首份全景蓝图后即可按需展开。
            </p>
          </div>
          <div className="bw-bootstrap-controls">
            <select
              className="bw-select"
              value={quickstartFocus}
              onChange={(e) => setQuickstartFocus(e.target.value)}
              aria-label="选择首个聚焦模块"
            >
              {ir.modules.map((m) => (
                <option key={m.id} value={m.id}>
                  {cleanModuleName(m)}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="bw-btn is-primary"
              disabled={submittingQuickstart || !quickstartFocus}
              onClick={() => {
                const rest = ir.modules.map((m) => m.id).filter((id) => id !== quickstartFocus);
                onSubmitQuickstartScope(quickstartFocus, rest);
              }}
            >
              {submittingQuickstart ? '正在发起…' : '开始极速破冰'}
            </button>
          </div>
        </section>
      )}

      {/* 影响点高亮提示条 */}
      {impactOrigin && systemImpact && (
        <div className="bw-active-spotlight-bar" id="impact-banner" role="status">
          <div>
            <strong>影响点高亮：{impactOrigin.label}</strong>
            <span>
              {' '}
              — 波及 {systemImpact.moduleIds.size} 个模块，其余范围已淡化显示（健康度与固化度计数保持不变）
            </span>
          </div>
          <button
            type="button"
            className="bw-ghost-btn is-active"
            data-action="clear-impact"
            onClick={() => onChangeImpact(null)}
          >
            退出高亮
          </button>
        </div>
      )}

      {/* 主舞台画布 */}
      <div className="bw-canvas-card">
        {activeModule && (
          <div className="bw-canvas-card-header">
            <div>
              <h3 id="canvas-title">
                {isBlackboxModule
                  ? `${cleanModuleName(activeModule)} · 黑盒保护`
                  : currentMachine
                    ? currentMachine.name
                    : `${cleanModuleName(activeModule)} · 业务规则流向`}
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
              <div className="bw-machine-tabs" role="tablist" aria-label="模块内多流程图切换">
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
              setSelection(null);
              onChangeModule(mid);
            }}
          />
        ) : isBlackboxModule ? (
          <div className="bw-blackbox-stage" id="blackbox-stage">
            <div className="bw-canvas-toolbar">{summaryStripNode}</div>
            <div className="bw-empty-stage" id="diagram-stage">
              <div className="bw-empty-box">
                <span className="bw-hardening-pill level-blackbox">黑盒保护</span>
                <strong>该模块当前处于黑盒保护边界，不展开内部状态细节</strong>
                <p>
                  {humanText(activeModule.purpose, 68) ||
                    '暂不改动该模块，其他模块施工时会自动拦截越界修改。'}
                </p>
                <div className="bw-empty-actions">
                  <button
                    type="button"
                    className="bw-btn"
                    onClick={() => onChangeModule(null)}
                  >
                    ← 返回系统全景
                  </button>
                </div>
              </div>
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
                summary: card.selfCheckPrompt || '清理已隔离的过期文档或旧方案残留代码',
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
