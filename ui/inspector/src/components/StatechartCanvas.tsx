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
  type StateNodeData,
} from '../layout/elkLayout';
import { STATUS_THEMES } from '../i18n/humanize';

interface CanvasInteractionCallbacks {
  onSelectNode: (nodeId: string, kind: string) => void;
  onSelectEdge: (edgeId: string, kind: string) => void;
}

const CanvasInteractionContext = createContext<CanvasInteractionCallbacks>({
  onSelectNode: () => {},
  onSelectEdge: () => {},
});

function StateNodeComponent({ data }: NodeProps<Node<StateNodeData>>) {
  const { onSelectNode } = useContext(CanvasInteractionContext);
  const opacity = data.dimmed ? 0.18 : 1;

  if (data.kind === 'compound') {
    return (
      <div
        className={`aek-compound-box inspector-node ${data.selected ? 'is-selected' : ''} ${
          data.highlighted ? 'is-highlighted' : ''
        }`}
        data-kind="state"
        data-id={data.stateId}
        style={{ width: data.width, height: data.height, opacity }}
      >
        <Handle type="target" position={Position.Top} className="aek-hidden-handle" />
        <div
          className="aek-compound-header"
          onClick={(e) => {
            e.stopPropagation();
            onSelectNode(data.stateId, data.kind);
          }}
        >
          <span className="aek-compound-kicker">阶段组</span>
          <span className="aek-compound-title">{data.primary}</span>
          {data.engineerMode && <code className="aek-eng-tag">{data.stateId}</code>}
        </div>
        <Handle type="source" position={Position.Bottom} className="aek-hidden-handle" />
      </div>
    );
  }

  if (data.kind === 'initial') {
    return (
      <div
        className="aek-initial-dot"
        title="起点"
        style={{ width: data.width, height: data.height, opacity }}
      >
        <Handle type="source" position={Position.Bottom} className="aek-hidden-handle" />
        <span className="aek-initial-core" />
      </div>
    );
  }

  if (data.kind === 'gap') {
    return (
      <div
        className={`aek-state-card is-gap inspector-node ${data.selected ? 'is-selected' : ''} ${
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
        <Handle type="target" position={Position.Top} className="aek-hidden-handle" />
        <div className="aek-state-primary">❓ {data.primary}</div>
        <div className="aek-state-secondary">点击连线查看待确认项</div>
      </div>
    );
  }

  return (
    <div
      className={`aek-state-card inspector-node ${data.kind === 'terminal' ? 'is-terminal' : ''} ${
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
      <Handle type="target" position={Position.Top} className="aek-hidden-handle" />
      <div className="aek-state-top-row">
        <span className="aek-state-primary">{data.primary}</span>
        {data.kind === 'terminal' && <span className="aek-terminal-pill">结束</span>}
      </div>
      {data.secondary && <div className="aek-state-secondary">{data.secondary}</div>}
      {data.forbiddenActions.length > 0 && (
        <div
          className="aek-forbidden-chip"
          title={data.forbiddenActions.map((f) => `已拦截：${f.eventName}`).join('；')}
        >
          🛡 拦截 {data.forbiddenActions[0].eventName}
          {data.forbiddenActions.length > 1 ? ` +${data.forbiddenActions.length - 1}` : ''}
        </div>
      )}
      {data.engineerMode && <code className="aek-eng-tag">{data.stateId}</code>}
      <Handle type="source" position={Position.Bottom} className="aek-hidden-handle" />
    </div>
  );
}

function ModuleNodeComponent({ data }: NodeProps<Node<ModuleNodeData>>) {
  const { onSelectNode } = useContext(CanvasInteractionContext);
  const m = data.module;
  const opacity = data.dimmed ? 0.22 : 1;
  const hasDrift = m.risk.DRIFT > 0 || m.risk.counterexamples > 0;

  return (
    <div
      className={`aek-module-card inspector-node ${!m.ready ? 'is-pending' : ''} ${
        hasDrift ? 'has-drift' : ''
      } ${data.selected ? 'is-selected' : ''}`}
      data-kind="module"
      data-id={m.id}
      style={{ width: data.width, height: data.height, opacity }}
      onClick={(e) => {
        e.stopPropagation();
        onSelectNode(m.id, 'module');
      }}
    >
      <Handle type="target" position={Position.Left} className="aek-hidden-handle" />
      <div className="aek-module-header">
        <span className="aek-module-title">{data.displayName}</span>
        <span className={`aek-module-badge ${m.ready ? (hasDrift ? 'is-alert' : 'is-ready') : 'is-muted'}`}>
          {m.ready ? (data.attentionCount > 0 ? `${data.attentionCount} 项待关注` : '已核实') : '保护边界'}
        </span>
      </div>
      <div className="aek-module-purpose">{m.purpose}</div>
      <div className="aek-module-footer">
        <span className="aek-gov-mini">方案：{data.governanceTitle}</span>
        {data.engineerMode && <code className="aek-eng-tag">{m.id}</code>}
      </div>
      <Handle type="source" position={Position.Right} className="aek-hidden-handle" />
    </div>
  );
}

function OrthogonalEdgeComponent({ data }: EdgeProps<Edge<OrthogonalEdgeData>>) {
  const { onSelectEdge } = useContext(CanvasInteractionContext);
  if (!data || data.points.length < 2) return null;
  const theme = STATUS_THEMES[data.status] || STATUS_THEMES.VERIFIED;
  const pathD = buildRoundedOrthogonalPath(data.points, 8);
  const opacity = data.dimmed ? 0.14 : 1;
  const strokeWidth = data.highlighted || data.selected ? 3.2 : data.status === 'DRIFT' ? 2.6 : 1.9;
  const markerId = `url(#aek-arrow-${data.status})`;

  const handleEdgeClick = (e: React.MouseEvent) => {
    if (data.entry) return;
    e.stopPropagation();
    onSelectEdge(data.rawId, data.edgeKind);
  };

  return (
    <>
      <g
        className={`aek-edge-group ${data.entry ? '' : 'inspector-edge'} ${
          data.highlighted ? 'is-spotlight' : ''
        }`}
        data-kind={data.edgeKind}
        data-id={data.rawId}
        style={{ opacity }}
        onClick={handleEdgeClick}
      >
        {!data.entry && (
          <path d={pathD} fill="none" stroke="transparent" strokeWidth={16} className="aek-edge-hit" />
        )}
        <path
          d={pathD}
          fill="none"
          stroke={theme.stroke}
          strokeWidth={strokeWidth}
          strokeDasharray={theme.dash || undefined}
          markerEnd={markerId}
          className={data.highlighted ? 'aek-edge-animated' : undefined}
        />
      </g>
      {!data.entry && data.labelBox && data.actionLabel && (
        <EdgeLabelRenderer>
          <div
            className={`aek-edge-label inspector-edge status-${data.status} ${
              data.labelBox.height > 30 ? 'is-multiline' : ''
            } ${data.selected ? 'is-selected' : ''} ${data.highlighted ? 'is-highlighted' : ''}`}
            data-kind={data.edgeKind}
            data-id={data.rawId}
            title={data.fullEventName}
            onClick={handleEdgeClick}
            style={{
              position: 'absolute',
              transform: `translate(${data.labelBox.x.toFixed(1)}px, ${data.labelBox.y.toFixed(1)}px)`,
              width: `${data.labelBox.width}px`,
              height: `${data.labelBox.height}px`,
              opacity,
              pointerEvents: 'all',
            }}
          >
            <span className="aek-edge-label-text">{data.actionLabel}</span>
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

interface CanvasInnerProps {
  nodes: Array<Node<StateNodeData | ModuleNodeData>>;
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
      bodyEl.querySelector(`.aek-state-card[data-id="${esc}"]`) ||
      bodyEl.querySelector(`.aek-module-card[data-id="${esc}"]`) ||
      bodyEl.querySelector(`.aek-edge-label[data-id="${esc}"]`) ||
      bodyEl.querySelector(`.aek-compound-box[data-id="${esc}"] .aek-compound-header`) ||
      bodyEl.querySelector(`[data-id="${esc}"]`);

    if (!anchorEl) {
      setPopoverPos({ left: Math.max(12, W - 364), top: 12, maxHeight: Math.max(220, H - 24) });
      return;
    }

    const ar = anchorEl.getBoundingClientRect();
    const tx = ar.left - bodyRect.left;
    const ty = ar.top - bodyRect.top;
    const tw = ar.width;
    const th = ar.height;

    const popW = Math.min(352, W - 24);
    const popH = popoverWrapRef.current ? popoverWrapRef.current.offsetHeight : 280;
    const gap = 14;

    const spaceRight = W - (tx + tw) - 12;
    const spaceLeft = tx - 12;

    let left: number;
    if (spaceRight >= popW + gap) {
      // Plenty of room to the right of the node
      left = tx + tw + gap;
    } else if (spaceLeft >= popW + gap) {
      // Node is toward the right side -> pop out on its left
      left = tx - popW - gap;
    } else if (spaceRight >= spaceLeft) {
      left = Math.max(12, Math.min(W - popW - 12, tx + tw + gap));
    } else {
      left = Math.max(12, tx - popW - gap);
    }

    const maxH = Math.max(220, H - 24);
    const effectiveH = Math.min(popH || 260, maxH);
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

  const hasSelection = Boolean(selectedTargetId);

  return (
    <CanvasInteractionContext.Provider value={{ onSelectNode, onSelectEdge }}>
      <div className="aek-canvas-stage-wrap" ref={wrapperRef}>
        <div className="aek-canvas-toolbar">
          <div className="aek-legend-bar" aria-label="连线含义图例">
            <span className="aek-legend-item">
              <i className="aek-line-sample sample-verified" /> 已核实
            </span>
            <span className="aek-legend-item">
              <i className="aek-line-sample sample-drift" /> 实现偏差
            </span>
            <span className="aek-legend-item">
              <i className="aek-line-sample sample-plan" /> 待实现规划
            </span>
            <span className="aek-legend-item">
              <i className="aek-line-sample sample-gap" /> 待查明
            </span>
          </div>

          {summarySlot}
        </div>

        <div className="aek-canvas-body" ref={bodyRef}>
          <div className="aek-canvas-shell" id="diagram-stage" style={{ height: `${canvasHeight}px` }}>
            <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden="true">
              <defs>
                {Object.entries(STATUS_THEMES).map(([status, st]) => (
                  <marker
                    key={status}
                    id={`aek-arrow-${status}`}
                    markerWidth="9"
                    markerHeight="9"
                    refX="7.5"
                    refY="4.5"
                    orient="auto"
                    markerUnits="userSpaceOnUse"
                  >
                    <path d="M0.5,1 L8,4.5 L0.5,8 Z" fill={st.stroke} />
                  </marker>
                ))}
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
                if (hasSpotlight) onClearSpotlight();
                if (hasSelection) onClearSelection();
              }}
              onNodeClick={(_, node) => {
                const d = node.data as StateNodeData | ModuleNodeData;
                if ('module' in d) onSelectNode(node.id, 'module');
                else onSelectNode(node.id, d.kind);
              }}
              onEdgeClick={(_, edge) => {
                const d = edge.data as OrthogonalEdgeData | undefined;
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
              className={`aek-popover-anchor ${popoverPos ? 'is-floating' : 'is-stacked'}`}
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
