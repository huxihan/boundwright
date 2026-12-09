import React, { useEffect, useMemo, useState } from 'react';
import type { Edge, Node } from '@xyflow/react';
import type { DiagnosticStatus, StatechartIR } from '../types';
import {
  layoutRuleFlowGraph,
  type GraphBounds,
  type LayoutDirection,
  type OrthogonalEdgeData,
  type RuleFlowNodeData,
} from '../layout/elkLayout';
import { StatechartCanvas } from './StatechartCanvas';
import { useLocale } from '../i18n/locale';

interface RuleFlowCanvasProps {
  ir: StatechartIR;
  moduleId: string;
  direction: LayoutDirection;
  visibleStatuses: Set<DiagnosticStatus>;
  dimmed: boolean;
  summarySlot?: React.ReactNode;
  detailSlot?: React.ReactNode;
  selectedTargetId: string | null;
  onClearSelection: () => void;
}

export function RuleFlowCanvas({
  ir,
  moduleId,
  direction,
  visibleStatuses,
  dimmed,
  summarySlot,
  detailSlot,
  selectedTargetId,
  onClearSelection,
}: RuleFlowCanvasProps) {
  const locale = useLocale();
  const [nodes, setNodes] = useState<Array<Node<RuleFlowNodeData>>>([]);
  const [edges, setEdges] = useState<Array<Edge<OrthogonalEdgeData>>>([]);
  const [bounds, setBounds] = useState<GraphBounds>({
    minX: 0,
    minY: 0,
    maxX: 640,
    maxY: 320,
    width: 640,
    height: 320,
  });
  const [seq, setSeq] = useState(0);

  const visKey = useMemo(() => [...visibleStatuses].sort().join(','), [visibleStatuses]);

  useEffect(() => {
    let cancelled = false;
    layoutRuleFlowGraph(ir, moduleId, { direction, visibleStatuses }).then((res) => {
      if (cancelled) return;
      setNodes(res.nodes);
      setEdges(res.edges);
      setBounds(res.bounds);
      setSeq((n) => n + 1);
    });
    return () => {
      cancelled = true;
    };
  }, [ir, moduleId, direction, visKey, visibleStatuses, locale]);

  const styledNodes = useMemo(
    () =>
      nodes.map((n) => ({
        ...n,
        data: { ...n.data, dimmed: n.type === 'boundsAnchor' ? false : dimmed },
      })),
    [nodes, dimmed],
  );

  const styledEdges = useMemo(
    () =>
      edges.map((e) => ({
        ...e,
        data: { ...e.data!, dimmed },
      })),
    [edges, dimmed],
  );

  return (
    <div id="rule-flow-canvas" data-module-id={moduleId}>
      <StatechartCanvas
        nodes={styledNodes}
        edges={styledEdges}
        bounds={bounds}
        layoutKey={`rule-${moduleId}-${direction}-${visKey}-${seq}`}
        hasSpotlight={false}
        selectedTargetId={selectedTargetId}
        summarySlot={summarySlot}
        detailSlot={detailSlot}
        onClearSpotlight={() => {}}
        onClearSelection={onClearSelection}
        onSelectNode={() => {}}
        onSelectEdge={() => {}}
      />
    </div>
  );
}
