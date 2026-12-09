import React, { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  Background,
  BackgroundVariant,
  Controls,
  EdgeLabelRenderer,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useOnViewportChange,
  useReactFlow,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
} from '@xyflow/react';
import {
  buildRoundedOrthogonalPath,
  type GraphBounds,
  type ModuleNodeData,
  type OrthogonalEdgeData,
  type RuleFlowNodeData,
  type StateNodeData,
} from '../layout/elkLayout';
import { HEALTH_THEMES, type HealthStatus } from '../presentation/health';
import { EllipsisText } from './EllipsisText';
import { useI18n } from '../i18n/locale';

export type AnyCanvasNodeData = StateNodeData | ModuleNodeData | RuleFlowNodeData;

interface CanvasInteractionCallbacks {
  onSelectNode: (nodeId: string, kind: string) => void;
  onSelectEdge: (edgeId: string, kind: string) => void;
  onEnterModule?: (moduleId: string) => void;
}

const CanvasInteractionContext = createContext<CanvasInteractionCallbacks>({
  onSelectNode: () => {},
  onSelectEdge: () => {},
});

function StateNodeComponent({ data }: NodeProps<Node<StateNodeData>>) {
  const { tx: t } = useI18n();
  const { onSelectNode } = useContext(CanvasInteractionContext);
  const opacity = data.dimmed ? 0.18 : 1;

  if (data.kind === 'compound') {
    return (
      <div
        className={`bw-compound-box inspector-node ${data.selected ? 'is-selected' : ''} ${
          data.highlighted ? 'is-highlighted' : ''
        }`}
        data-kind="state"
        data-id={data.stateId}
        style={{ width: data.width, height: data.height, opacity }}
      >
        <Handle type="target" position={Position.Top} className="bw-hidden-handle" />
        <div
          className="bw-compound-header"
          onClick={(e) => {
            e.stopPropagation();
            onSelectNode(data.stateId, data.kind);
          }}
        >
          <span className="bw-compound-kicker">{t('阶段组', 'Group')}</span>
          <span className="bw-compound-title">{data.primary}</span>
        </div>
        <Handle type="source" position={Position.Bottom} className="bw-hidden-handle" />
      </div>
    );
  }

  if (data.kind === 'initial') {
    return (
      <div
        className="bw-initial-dot"
        title={t('起点', 'Start')}
        style={{ width: data.width, height: data.height, opacity }}
      >
        <Handle type="source" position={Position.Bottom} className="bw-hidden-handle" />
        <span className="bw-initial-core" />
      </div>
    );
  }

  if (data.kind === 'gap') {
    return (
      <div
        className={`bw-state-card is-gap inspector-node ${data.selected ? 'is-selected' : ''} ${
          data.highlighted ? 'is-highlighted' : ''
        }`}
        data-kind="gap"
        data-id={data.stateId}
        style={{ width: data.width, height: data.height, opacity }}
        onClick={(e) => {
          e.stopPropagation();
          onSelectNode(data.stateId, data.kind);
        }}
      >
        <Handle type="target" position={Position.Top} className="bw-hidden-handle" />
        <div className="bw-state-primary">{data.primary}</div>
        <div className="bw-state-secondary">{t('点击连线查看待确认项', 'Click edge to inspect pending item')}</div>
      </div>
    );
  }

  return (
    <div
      className={`bw-state-card inspector-node ${data.kind === 'terminal' ? 'is-terminal' : ''} ${
        data.selected ? 'is-selected' : ''
      } ${data.highlighted ? 'is-highlighted' : ''}`}
      data-kind="state"
      data-id={data.stateId}
      style={{ width: data.width, height: data.height, opacity }}
      onClick={(e) => {
        e.stopPropagation();
        onSelectNode(data.stateId, data.kind);
      }}
    >
      <Handle type="target" position={Position.Top} className="bw-hidden-handle" />
      <div className="bw-state-top-row">
        <span className="bw-state-primary">{data.primary}</span>
        {data.kind === 'terminal' && <span className="bw-terminal-pill">{t('结束', 'End')}</span>}
      </div>
      {data.secondary && <div className="bw-state-secondary">{data.secondary}</div>}
      {data.forbiddenActions.length > 0 && (
        <div
          className="bw-forbidden-chip"
          title={data.forbiddenActions.map((f) => t(`已拦截：${f.eventName}`, `Blocked: ${f.eventName}`)).join(t('；', '; '))}
        >
          {t('拦截', 'Blocked')} {data.forbiddenActions[0].eventName}
          {data.forbiddenActions.length > 1 ? ` +${data.forbiddenActions.length - 1}` : ''}
        </div>
      )}
      <Handle type="source" position={Position.Bottom} className="bw-hidden-handle" />
    </div>
  );
}

function ModuleNodeComponent({ data }: NodeProps<Node<ModuleNodeData>>) {
  const { tx: t } = useI18n();
  const { onSelectNode, onEnterModule } = useContext(CanvasInteractionContext);
  const m = data.module;
  const opacity = data.dimmed ? 0.2 : 1;

  return (
    <div
      className={`bw-module-card inspector-node health-${data.health} hardening-${data.hardening.level} ${
        !m.ready ? 'is-pending' : ''
      } ${data.health === 'drift' ? 'has-drift' : ''} ${data.selected ? 'is-selected' : ''} ${
        data.highlighted ? 'is-highlighted' : ''
      }`}
      data-kind="module"
      data-id={m.id}
      data-health={data.health}
      data-hardening={data.hardening.level}
      style={{ width: data.width, height: data.height, opacity }}
      onClick={(e) => {
        e.stopPropagation();
        onSelectNode(m.id, 'module');
      }}
      onDoubleClick={(e) => {
        e.stopPropagation();
        if (onEnterModule) onEnterModule(m.id);
      }}
    >
      <Handle type="target" position={Position.Left} className="bw-hidden-handle" />
      <div className="bw-module-header">
        <EllipsisText className="bw-module-title" text={data.displayName} />
        <span className={`bw-hardening-pill level-${data.hardening.level}`} data-hardening-label={m.id}>
          {data.hardening.label}
        </span>
      </div>
      <EllipsisText as="div" lines={2} className="bw-module-purpose" text={data.purposeSummary} />
      <div className="bw-module-footer">
        <span
          className={`bw-module-badge ${
            !m.ready
              ? 'is-muted'
              : data.health === 'drift'
                ? 'is-alert'
                : data.health === 'pending'
                  ? 'is-warn'
                  : 'is-ready'
          }`}
          data-module-health={m.id}
        >
          {data.healthText}
        </span>
        {onEnterModule && (
          <button
            type="button"
            className="bw-module-enter-btn"
            data-enter-module={m.id}
            onClick={(e) => {
              e.stopPropagation();
              onEnterModule(m.id);
            }}
          >
            {data.enterLabel ||
              (data.canDrillDown
                ? t('进入子图 →', 'Inspect Flow →')
                : data.isBootstrap
                  ? t('去建图 →', 'Scan Module →')
                  : t('查看说明 →', 'View Details →'))}
          </button>
        )}
      </div>
      <Handle type="source" position={Position.Right} className="bw-hidden-handle" />
    </div>
  );
}

function RuleFlowNodeComponent({ data }: NodeProps<Node<RuleFlowNodeData>>) {
  const opacity = data.dimmed ? 0.2 : 1;
  return (
    <div
      className={`bw-rule-card step-${data.stepKind} health-${data.health} ${
        data.highlighted ? 'is-highlighted' : ''
      }`}
      data-kind="rule-step"
      data-step={data.stepKind}
      data-id={data.nodeId}
      style={{ width: data.width, height: data.height, opacity }}
    >
      <Handle type="target" position={Position.Left} className="bw-hidden-handle" />
      <div className="bw-rule-top">
        <span className={`bw-rule-kicker step-${data.stepKind}`}>{data.stepKicker}</span>
        {data.health !== 'ok' && (
          <span className={`bw-rule-health health-${data.health}`}>
            {HEALTH_THEMES[data.health].label}
          </span>
        )}
      </div>
      <div className="bw-state-primary">{data.primary}</div>
      {data.secondary && <div className="bw-state-secondary">{data.secondary}</div>}
      <Handle type="source" position={Position.Right} className="bw-hidden-handle" />
    </div>
  );
}

function OrthogonalEdgeComponent({ data }: EdgeProps<Edge<OrthogonalEdgeData>>) {
  const { onSelectEdge } = useContext(CanvasInteractionContext);
  if (!data || data.points.length < 2) return null;
  const health: HealthStatus = data.health || 'ok';
  const theme = HEALTH_THEMES[health];
  const pathD = buildRoundedOrthogonalPath(data.points, 8);
  const opacity = data.dimmed ? 0.14 : 1;
  const strokeWidth = data.highlighted || data.selected ? theme.strokeWidth + 0.8 : theme.strokeWidth;
  const markerId = `url(#bw-arrow-health-${health})`;
  const interactive = !data.entry && data.edgeKind !== 'rule';

  const handleEdgeClick = (e: React.MouseEvent) => {
    if (!interactive) return;
    e.stopPropagation();
    onSelectEdge(data.rawId, data.edgeKind);
  };

  return (
    <>
      <g
        className={`bw-edge-group ${interactive ? 'inspector-edge' : ''} health-${health} ${
          data.highlighted ? 'is-spotlight' : ''
        }`}
        data-kind={data.edgeKind}
        data-id={data.rawId}
        data-health={health}
        style={{ opacity }}
        onClick={handleEdgeClick}
      >
        {interactive && (
          <path d={pathD} fill="none" stroke="transparent" strokeWidth={16} className="bw-edge-hit" />
        )}
        <path
          d={pathD}
          fill="none"
          stroke={theme.stroke}
          strokeWidth={strokeWidth}
          strokeDasharray={theme.dash || undefined}
          markerEnd={markerId}
          className={data.highlighted ? 'bw-edge-animated' : undefined}
        />
      </g>
      {!data.entry && data.labelBox && data.actionLabel && (
        <EdgeLabelRenderer>
          <div
            className={`bw-edge-label ${interactive ? 'inspector-edge' : ''} status-${data.status} health-${health} ${
              data.labelBox.height > 30 ? 'is-multiline' : ''
            } ${data.selected ? 'is-selected' : ''} ${data.highlighted ? 'is-highlighted' : ''}`}
            data-kind={data.edgeKind}
            data-id={data.rawId}
            data-health={health}
            title={data.fullEventName}
            onClick={handleEdgeClick}
            style={{
              position: 'absolute',
              transform: `translate(${data.labelBox.x.toFixed(1)}px, ${data.labelBox.y.toFixed(1)}px)`,
              width: `${data.labelBox.width}px`,
              height: `${data.labelBox.height}px`,
              opacity,
              pointerEvents: interactive ? 'all' : 'none',
            }}
          >
            <span className="bw-edge-label-text">{data.actionLabel}</span>
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

function BoundsAnchorComponent() {
  return <div style={{ width: 1, height: 1, opacity: 0, pointerEvents: 'none' }} aria-hidden="true" />;
}

const NODE_TYPES = {
  stateNode: StateNodeComponent,
  moduleNode: ModuleNodeComponent,
  ruleNode: RuleFlowNodeComponent,
  boundsAnchor: BoundsAnchorComponent,
};

const EDGE_TYPES = {
  orthogonalEdge: OrthogonalEdgeComponent,
};

function FitViewTrigger({ layoutKey, canvasHeight }: { layoutKey: string; canvasHeight: number }) {
  const { fitView } = useReactFlow();
  useEffect(() => {
    const timer = window.setTimeout(() => {
      fitView({ padding: 0.07, duration: 160, maxZoom: 1.06 });
    }, 35);
    return () => window.clearTimeout(timer);
  }, [layoutKey, canvasHeight, fitView]);
  return null;
}

export interface CanvasInnerProps {
  nodes: Array<Node<AnyCanvasNodeData>>;
  edges: Array<Edge<OrthogonalEdgeData>>;
  bounds: GraphBounds;
  layoutKey: string;
  hasSpotlight: boolean;
  selectedTargetId: string | null;
  summarySlot?: React.ReactNode;
  detailSlot?: React.ReactNode;
  onClearSpotlight: () => void;
  onClearSelection: () => void;
  onSelectNode: (nodeId: string, kind: string) => void;
  onSelectEdge: (edgeId: string, kind: string) => void;
  onEnterModule?: (moduleId: string) => void;
}

function escapeAttr(val: string): string {
  if (typeof CSS !== 'undefined' && typeof CSS.escape === 'function') {
    return CSS.escape(val);
  }
  return val.replace(/["\\]/g, '\\$&');
}

function CanvasInner({
  nodes,
  edges,
  bounds,
  layoutKey,
  hasSpotlight,
  selectedTargetId,
  summarySlot,
  detailSlot,
  onClearSpotlight,
  onClearSelection,
  onSelectNode,
  onSelectEdge,
  onEnterModule,
}: CanvasInnerProps) {
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const popoverWrapRef = useRef<HTMLDivElement | null>(null);
  const [containerWidth, setContainerWidth] = useState<number>(960);
  const [popoverPos, setPopoverPos] = useState<{ left: number; top: number; maxHeight: number } | null>(
    null,
  );

  useEffect(() => {
    const el = wrapperRef.current;
    if (!el) return;
    const updateWidth = () => {
      const w = el.getBoundingClientRect().width;
      if (w > 0) setContainerWidth(w);
    };
    updateWidth();
    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(updateWidth);
      ro.observe(el);
      return () => ro.disconnect();
    }
    return undefined;
  }, []);

  const isNarrow = containerWidth < 680;
  const usableW = Math.max(280, containerWidth * 0.93);
  const scaleToFitW = Math.min(1.05, usableW / Math.max(220, bounds.width));
  const idealHeight = Math.round((bounds.height * scaleToFitW) / 0.88 + 34);
  const canvasHeight = isNarrow
    ? Math.max(340, Math.min(520, idealHeight))
    : Math.max(400, Math.min(680, idealHeight));

  const recomputePopoverPosition = useCallback(() => {
    if (!selectedTargetId || isNarrow) {
      setPopoverPos(null);
      return;
    }
    const bodyEl = bodyRef.current;
    if (!bodyEl) return;
    const bodyRect = bodyEl.getBoundingClientRect();
    const W = bodyRect.width;
    const H = bodyRect.height;
    if (W < 680 || H <= 0) {
      setPopoverPos(null);
      return;
    }

    const esc = escapeAttr(selectedTargetId);
    const anchorEl =
      bodyEl.querySelector(`.bw-state-card[data-id="${esc}"]`) ||
      bodyEl.querySelector(`.bw-module-card[data-id="${esc}"]`) ||
      bodyEl.querySelector(`.bw-edge-label[data-id="${esc}"]`) ||
      bodyEl.querySelector(`.bw-compound-box[data-id="${esc}"] .bw-compound-header`) ||
      bodyEl.querySelector(`[data-id="${esc}"]`);

    if (!anchorEl) {
      setPopoverPos({ left: Math.max(12, W - 380), top: 12, maxHeight: Math.max(240, H - 24) });
      return;
    }

    const ar = anchorEl.getBoundingClientRect();
    const tx = ar.left - bodyRect.left;
    const ty = ar.top - bodyRect.top;
    const tw = ar.width;
    const th = ar.height;

    const popW = Math.min(368, W - 24);
    const popH = popoverWrapRef.current ? popoverWrapRef.current.offsetHeight : 300;
    const gap = 14;

    const spaceRight = W - (tx + tw) - 12;
    const spaceLeft = tx - 12;

    let left: number;
    if (spaceRight >= popW + gap) {
      left = tx + tw + gap;
    } else if (spaceLeft >= popW + gap) {
      left = tx - popW - gap;
    } else if (spaceRight >= spaceLeft) {
      left = Math.max(12, Math.min(W - popW - 12, tx + tw + gap));
    } else {
      left = Math.max(12, tx - popW - gap);
    }

    const maxH = Math.max(240, H - 24);
    const effectiveH = Math.min(popH || 280, maxH);
    const idealTop = ty + th / 2 - effectiveH * 0.35;
    const top = Math.max(12, Math.min(H - effectiveH - 12, Math.round(idealTop)));

    setPopoverPos({ left: Math.round(left), top, maxHeight: maxH });
  }, [selectedTargetId, isNarrow]);

  useLayoutEffect(() => {
    recomputePopoverPosition();
    const raf = window.requestAnimationFrame(recomputePopoverPosition);
    return () => window.cancelAnimationFrame(raf);
  }, [recomputePopoverPosition, layoutKey, canvasHeight]);

  useOnViewportChange({
    onChange: recomputePopoverPosition,
  });

  const { tx: t } = useI18n();
  const hasSelection = Boolean(selectedTargetId);

  return (
    <CanvasInteractionContext.Provider value={{ onSelectNode, onSelectEdge, onEnterModule }}>
      <div className="bw-canvas-stage-wrap" ref={wrapperRef}>
        <div className="bw-canvas-toolbar">
          <div className="bw-legend-bar" aria-label={t('健康度图例', 'Health legend')}>
            <span className="bw-legend-item">
              <i className="bw-line-sample sample-ok" /> {t('正常（实线）', 'Healthy (solid)')}
            </span>
            <span className="bw-legend-item">
              <i className="bw-line-sample sample-drift" /> {t('有偏差（点划线）', 'Drift (dash-dot)')}
            </span>
            <span className="bw-legend-item">
              <i className="bw-line-sample sample-pending" /> {t('待确认（虚线）', 'Pending (dashed)')}
            </span>
            <span className="bw-legend-item">
              <i className="bw-line-sample sample-plan" /> {t('待实现（点线）', 'Planned (dotted)')}
            </span>
          </div>

          {summarySlot}
        </div>

        <div className="bw-canvas-body" ref={bodyRef}>
          <div className="bw-canvas-shell" id="diagram-stage" style={{ height: `${canvasHeight}px` }}>
            <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden="true">
              <defs>
                {(Object.entries(HEALTH_THEMES) as Array<[HealthStatus, (typeof HEALTH_THEMES)[HealthStatus]]>).map(
                  ([h, theme]) => (
                    <marker
                      key={h}
                      id={`bw-arrow-health-${h}`}
                      markerWidth="9"
                      markerHeight="9"
                      refX="7.5"
                      refY="4.5"
                      orient="auto"
                      markerUnits="userSpaceOnUse"
                    >
                      <path d="M0.5,1 L8,4.5 L0.5,8 Z" fill={theme.stroke} />
                    </marker>
                  ),
                )}
              </defs>
            </svg>

            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={NODE_TYPES}
              edgeTypes={EDGE_TYPES}
              nodesDraggable={false}
              nodesConnectable={false}
              elementsSelectable={true}
              minZoom={0.25}
              maxZoom={1.8}
              proOptions={{ hideAttribution: true }}
              onPaneClick={() => {
                if (hasSelection) onClearSelection();
                else if (hasSpotlight) onClearSpotlight();
              }}
              onNodeClick={(_, node) => {
                const d = node.data as AnyCanvasNodeData;
                if ('module' in d) onSelectNode(node.id, 'module');
                else if ('stateId' in d) onSelectNode(node.id, (d as StateNodeData).kind);
              }}
              onEdgeClick={(_, edge) => {
                const d = edge.data as OrthogonalEdgeData | undefined;
                if (d?.edgeKind === 'rule') return;
                onSelectEdge(edge.id, d?.edgeKind || 'transition');
              }}
            >
              <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="#cbd5e1" />
              <Controls showInteractive={false} position="bottom-left" />
              <FitViewTrigger layoutKey={layoutKey} canvasHeight={canvasHeight} />
            </ReactFlow>
          </div>

          {hasSelection && detailSlot && (
            <div
              ref={popoverWrapRef}
              className={`bw-popover-anchor ${popoverPos ? 'is-floating' : 'is-stacked'}`}
              style={
                popoverPos
                  ? {
                      left: `${popoverPos.left}px`,
                      top: `${popoverPos.top}px`,
                      maxHeight: `${popoverPos.maxHeight}px`,
                    }
                  : undefined
              }
            >
              {detailSlot}
            </div>
          )}
        </div>
      </div>
    </CanvasInteractionContext.Provider>
  );
}

export function StatechartCanvas(props: CanvasInnerProps) {
  return (
    <ReactFlowProvider>
      <CanvasInner {...props} />
    </ReactFlowProvider>
  );
}
