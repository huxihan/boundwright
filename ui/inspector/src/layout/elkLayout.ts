import ELK, { type ElkExtendedEdge, type ElkNode } from 'elkjs/lib/elk.bundled.js';
import type { Edge, Node } from '@xyflow/react';
import type {
  DiagnosticStatus,
  IrBoundary,
  IrModule,
  IrStateMachine,
  IrTransition,
} from '../types';
import {
  cleanModuleName,
  compactEdgeAction,
  moduleAttentionCount,
  RELATION_KIND_HUMAN,
  splitDisplayTitle,
} from '../i18n/humanize';

const elk = new ELK();

export type LayoutDirection = 'DOWN' | 'RIGHT';

export interface StateNodeData extends Record<string, unknown> {
  kind: 'initial' | 'normal' | 'compound' | 'terminal' | 'gap' | 'region';
  stateId: string;
  primary: string;
  secondary: string;
  forbiddenActions: Array<{ id: string; eventName: string }>;
  dimmed: boolean;
  highlighted: boolean;
  selected: boolean;
  width: number;
  height: number;
  engineerMode: boolean;
}

export interface ModuleNodeData extends Record<string, unknown> {
  module: IrModule;
  displayName: string;
  attentionCount: number;
  governanceTitle: string;
  governanceTag: string;
  dimmed: boolean;
  selected: boolean;
  width: number;
  height: number;
  engineerMode: boolean;
}

export interface OrthogonalEdgeData extends Record<string, unknown> {
  edgeKind: 'transition' | 'boundary';
  rawId: string;
  status: DiagnosticStatus;
  actionLabel: string;
  fullEventName: string;
  entry: boolean;
  points: Array<{ x: number; y: number }>;
  labelBox: { x: number; y: number; width: number; height: number } | null;
  dimmed: boolean;
  highlighted: boolean;
  selected: boolean;
  engineerMode: boolean;
}

interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export function estimateTextPx(text: string, cjkPx = 13.5, asciiPx = 7.6): number {
  let w = 0;
  for (const ch of text) {
    w += ch.charCodeAt(0) > 255 ? cjkPx : asciiPx;
  }
  return Math.ceil(w);
}

function rectsOverlap(a: Rect, b: Rect, pad = 4): boolean {
  return !(
    a.x + a.width + pad <= b.x ||
    b.x + b.width + pad <= a.x ||
    a.y + a.height + pad <= b.y ||
    b.y + b.height + pad <= a.y
  );
}

function pointAtPolyline(points: Array<{ x: number; y: number }>, ratio: number): { x: number; y: number } {
  if (!points.length) return { x: 0, y: 0 };
  if (points.length === 1) return points[0];
  const segLens: number[] = [];
  let total = 0;
  for (let i = 0; i < points.length - 1; i += 1) {
    const len = Math.hypot(points[i + 1].x - points[i].x, points[i + 1].y - points[i].y);
    segLens.push(len);
    total += len;
  }
  if (total <= 1) return points[0];
  let target = total * Math.min(0.9, Math.max(0.1, ratio));
  for (let i = 0; i < segLens.length; i += 1) {
    if (target <= segLens[i] || i === segLens.length - 1) {
      const t = segLens[i] > 0 ? target / segLens[i] : 0;
      return {
        x: points[i].x + (points[i + 1].x - points[i].x) * t,
        y: points[i].y + (points[i + 1].y - points[i].y) * t,
      };
    }
    target -= segLens[i];
  }
  return points[Math.floor(points.length / 2)];
}

function placeLabelCollisionFree(
  initial: Rect,
  points: Array<{ x: number; y: number }>,
  obstacles: Rect[],
  placedLabels: Rect[],
): Rect {
  const collides = (cand: Rect) =>
    obstacles.some((o) => rectsOverlap(cand, o, 4)) ||
    placedLabels.some((l) => rectsOverlap(cand, l, 6));

  if (!collides(initial)) return initial;

  const ratios = [0.5, 0.36, 0.64, 0.24, 0.76, 0.5];
  const shifts = [
    [0, 0],
    [0, -22],
    [0, 22],
    [-28, 0],
    [28, 0],
    [0, -40],
    [0, 40],
    [-52, -18],
    [52, -18],
    [-52, 18],
    [52, 18],
    [0, -62],
    [0, 62],
  ];

  for (const r of ratios) {
    const anchor = pointAtPolyline(points, r);
    for (const [dx, dy] of shifts) {
      const cand: Rect = {
        x: anchor.x - initial.width / 2 + dx,
        y: anchor.y - initial.height / 2 + dy,
        width: initial.width,
        height: initial.height,
      };
      if (!collides(cand)) return cand;
    }
  }
  return initial;
}

export function buildRoundedOrthogonalPath(points: Array<{ x: number; y: number }>, radius = 8): string {
  if (points.length < 2) return '';
  if (points.length === 2) {
    return `M ${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)} L ${points[1].x.toFixed(1)} ${points[1].y.toFixed(1)}`;
  }
  const cmds: string[] = [`M ${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)}`];
  for (let i = 1; i < points.length - 1; i += 1) {
    const prev = points[i - 1];
    const curr = points[i];
    const next = points[i + 1];
    const d1 = Math.hypot(curr.x - prev.x, curr.y - prev.y);
    const d2 = Math.hypot(next.x - curr.x, next.y - curr.y);
    const r = Math.min(radius, d1 / 2, d2 / 2);
    if (r < 1.5) {
      cmds.push(`L ${curr.x.toFixed(1)} ${curr.y.toFixed(1)}`);
      continue;
    }
    const p1x = curr.x - ((curr.x - prev.x) / d1) * r;
    const p1y = curr.y - ((curr.y - prev.y) / d1) * r;
    const p2x = curr.x + ((next.x - curr.x) / d2) * r;
    const p2y = curr.y + ((next.y - curr.y) / d2) * r;
    cmds.push(`L ${p1x.toFixed(1)} ${p1y.toFixed(1)}`);
    cmds.push(`Q ${curr.x.toFixed(1)} ${curr.y.toFixed(1)} ${p2x.toFixed(1)} ${p2y.toFixed(1)}`);
  }
  const last = points[points.length - 1];
  cmds.push(`L ${last.x.toFixed(1)} ${last.y.toFixed(1)}`);
  return cmds.join(' ');
}

export interface GraphBounds {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
  width: number;
  height: number;
}

function measureGraphBounds(
  boxes: Array<{ x: number; y: number; width: number; height: number }>,
  fallbackW = 560,
  fallbackH = 440,
): GraphBounds {
  if (!boxes.length) {
    return { minX: 0, minY: 0, maxX: fallbackW, maxY: fallbackH, width: fallbackW, height: fallbackH };
  }
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const b of boxes) {
    minX = Math.min(minX, b.x);
    minY = Math.min(minY, b.y);
    maxX = Math.max(maxX, b.x + b.width);
    maxY = Math.max(maxY, b.y + b.height);
  }
  return {
    minX,
    minY,
    maxX,
    maxY,
    width: Math.max(220, Math.ceil(maxX - minX)),
    height: Math.max(180, Math.ceil(maxY - minY)),
  };
}

function appendBoundsAnchors<T extends Record<string, unknown>>(
  nodes: Array<Node<T>>,
  bounds: GraphBounds,
): Array<Node<T>> {
  if (!nodes.length) return nodes;
  return [
    ...nodes,
    {
      id: '__bounds_tl__',
      type: 'boundsAnchor',
      position: { x: bounds.minX - 6, y: bounds.minY - 6 },
      width: 1,
      height: 1,
      selectable: false,
      draggable: false,
      focusable: false,
      style: { width: 1, height: 1, pointerEvents: 'none', opacity: 0 },
      data: {} as T,
    },
    {
      id: '__bounds_br__',
      type: 'boundsAnchor',
      position: { x: bounds.maxX + 6, y: bounds.maxY + 6 },
      width: 1,
      height: 1,
      selectable: false,
      draggable: false,
      focusable: false,
      style: { width: 1, height: 1, pointerEvents: 'none', opacity: 0 },
      data: {} as T,
    },
  ];
}

export async function layoutStatechartGraph(
  sm: IrStateMachine,
  options: {
    direction: LayoutDirection;
    visibleStatuses: Set<DiagnosticStatus>;
    engineerMode: boolean;
  },
): Promise<{
  nodes: Array<Node<StateNodeData>>;
  edges: Array<Edge<OrthogonalEdgeData>>;
  bounds: GraphBounds;
}> {
  const eventMap = new Map(sm.events.map((e) => [e.id, e.name]));
  const forbiddenByState = new Map<string, Array<{ id: string; eventName: string }>>();
  sm.transitions.forEach((t) => {
    if (t.kind === 'forbidden') {
      const list = forbiddenByState.get(t.fromStateId) || [];
      list.push({ id: t.id, eventName: (t.eventId && eventMap.get(t.eventId)) || t.eventId || '禁止操作' });
      forbiddenByState.set(t.fromStateId, list);
    }
  });

  const childrenByParent = new Map<string | null, typeof sm.states>();
  sm.states.forEach((st) => {
    const key = st.parentStateId ?? null;
    const arr = childrenByParent.get(key) || [];
    arr.push(st);
    childrenByParent.set(key, arr);
  });

  const gapNodes: Array<{ id: string; fromStateId: string; transition: IrTransition }> = [];
  sm.transitions.forEach((t) => {
    const status = (t.diagnosticStatus || 'PLAN') as DiagnosticStatus;
    if (t.kind === 'allowed' && !t.entry && t.toStateId === null && options.visibleStatuses.has(status)) {
      gapNodes.push({ id: `gap:${t.id}`, fromStateId: t.fromStateId, transition: t });
    }
  });

  const nodeDimensions = new Map<string, { width: number; height: number }>();

  function buildElkSubtree(parentId: string | null): ElkNode[] {
    const list = childrenByParent.get(parentId) || [];
    const result: ElkNode[] = list.map((st) => {
      if (st.kind === 'compound') {
        const inner = buildElkSubtree(st.id);
        const titleW = estimateTextPx(`阶段组 · ${st.name}`) + 56;
        return {
          id: st.id,
          layoutOptions: {
            'elk.direction': 'DOWN',
            'elk.padding': '[top=46,left=24,bottom=22,right=24]',
            'elk.layered.spacing.nodeNodeBetweenLayers': '46',
            'elk.spacing.nodeNode': '40',
            'elk.nodeSize.minimum': `(${Math.max(236, titleW)}, 120)`,
            'elk.nodeSize.constraints': 'MINIMUM_SIZE',
          },
          children: inner,
        };
      }
      if (st.kind === 'initial') {
        const dim = { width: 24, height: 24 };
        nodeDimensions.set(st.id, dim);
        return { id: st.id, ...dim };
      }
      const { primary, secondary } = splitDisplayTitle(st.name);
      const forb = forbiddenByState.get(st.id) || [];
      const topRowW = estimateTextPx(primary, 14.5, 8.5) + (st.kind === 'terminal' ? 46 : 0);
      const forbW =
        forb.length > 0
          ? estimateTextPx(
              `拦截 ${forb[0].eventName}${forb.length > 1 ? ` +${forb.length - 1}` : ''}`,
              11.2,
              6.5,
            ) + 26
          : 0;
      const textW = Math.max(
        topRowW,
        secondary ? estimateTextPx(secondary, 11.5, 6.8) : 0,
        forbW,
        options.engineerMode ? estimateTextPx(st.id, 11, 6.8) : 0,
      );
      const width = Math.max(158, Math.min(280, textW + 38));
      let height = secondary ? 64 : 48;
      if (st.kind === 'terminal') height += 8;
      if (forb.length > 0) height += 22;
      if (options.engineerMode) height += 16;
      nodeDimensions.set(st.id, { width, height });
      return { id: st.id, width, height };
    });

    if (parentId === null) {
      gapNodes.forEach((g) => {
        const dim = { width: 152, height: 52 };
        nodeDimensions.set(g.id, dim);
        result.push({ id: g.id, ...dim });
      });
    }
    return result;
  }

  const visibleTransitions = sm.transitions.filter((t) => {
    if (t.kind === 'forbidden') return false;
    if (t.entry) return true;
    const status = (t.diagnosticStatus || 'PLAN') as DiagnosticStatus;
    return options.visibleStatuses.has(status);
  });

  const elkEdges: ElkExtendedEdge[] = visibleTransitions.map((t) => {
    const dstId = t.toStateId ?? `gap:${t.id}`;
    if (t.entry) {
      return { id: t.id, sources: [t.fromStateId], targets: [dstId] };
    }
    const rawEv = (t.eventId && eventMap.get(t.eventId)) || t.eventId || '';
    const actionLabel = compactEdgeAction(rawEv, 17.5);
    const singleLineW = estimateTextPx(actionLabel, 12.2, 6.8) + 20;
    const wrapTwoLines = options.direction === 'RIGHT' && singleLineW > 142;
    const labelW = wrapTwoLines
      ? Math.min(148, Math.max(108, Math.ceil(singleLineW * 0.56) + 16))
      : Math.max(64, singleLineW);
    const labelH = wrapTwoLines ? 38 : 25;
    return {
      id: t.id,
      sources: [t.fromStateId],
      targets: [dstId],
      labels: [
        {
          id: `lbl-${t.id}`,
          text: actionLabel,
          width: labelW,
          height: labelH,
        },
      ],
    };
  });

  const rootGraph: ElkNode = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': options.direction,
      'elk.hierarchyHandling': 'INCLUDE_CHILDREN',
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.layered.spacing.nodeNodeBetweenLayers': options.direction === 'DOWN' ? '62' : '54',
      'elk.layered.spacing.edgeNodeBetweenLayers': '26',
      'elk.layered.spacing.edgeEdgeBetweenLayers': '20',
      'elk.spacing.nodeNode': '42',
      'elk.spacing.edgeNode': '24',
      'elk.spacing.edgeEdge': '18',
      'elk.spacing.edgeLabel': '7',
      'elk.spacing.labelLabel': '12',
      'elk.spacing.nodeSelfLoop': '30',
      'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
      'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
      'elk.edgeLabels.inline': 'false',
    },
    children: buildElkSubtree(null),
    edges: elkEdges,
  };

  const laidOut = await elk.layout(rootGraph);

  const absPositions = new Map<string, { x: number; y: number; width: number; height: number }>();
  function walkPositions(node: ElkNode, ox: number, oy: number) {
    const nx = node.id === 'root' ? 0 : ox + (node.x ?? 0);
    const ny = node.id === 'root' ? 0 : oy + (node.y ?? 0);
    absPositions.set(node.id, {
      x: nx,
      y: ny,
      width: node.width ?? 0,
      height: node.height ?? 0,
    });
    (node.children || []).forEach((child) => walkPositions(child, nx, ny));
  }
  walkPositions(laidOut, 0, 0);

  const stateById = new Map(sm.states.map((s) => [s.id, s]));
  const obstacles: Rect[] = [];
  const rfNodes: Array<Node<StateNodeData>> = [];

  for (const [id, box] of absPositions.entries()) {
    if (id === 'root') continue;
    const isGap = id.startsWith('gap:');
    const st = stateById.get(id);
    if (!st && !isGap) continue;
    const kind = isGap ? 'gap' : st!.kind;
    const rawName = isGap ? '待查明去向' : st!.name;
    const { primary, secondary } = splitDisplayTitle(rawName);
    const forb = forbiddenByState.get(id) || [];

    if (kind === 'compound') {
      obstacles.push({ x: box.x, y: box.y, width: box.width, height: 38 });
    } else {
      obstacles.push({ x: box.x, y: box.y, width: box.width, height: box.height });
    }

    rfNodes.push({
      id,
      type: 'stateNode',
      position: { x: box.x, y: box.y },
      width: box.width,
      height: box.height,
      style: { width: box.width, height: box.height },
      zIndex: kind === 'compound' ? 0 : 2,
      selectable: true,
      draggable: false,
      data: {
        kind,
        stateId: id,
        primary,
        secondary,
        forbiddenActions: forb,
        dimmed: false,
        highlighted: false,
        selected: false,
        width: box.width,
        height: box.height,
        engineerMode: options.engineerMode,
      },
    });
  }

  // Sort edges by diagnostic importance so DRIFT/GAP labels get first pick of collision-free space
  const priorityOrder: Record<DiagnosticStatus, number> = {
    DRIFT: 0,
    GAP: 1,
    PLAN: 2,
    VERIFIED: 3,
    FORBIDDEN: 4,
  };
  const trById = new Map(visibleTransitions.map((t) => [t.id, t]));
  const sortedElkEdges = [...(laidOut.edges || [])].sort((a, b) => {
    const ta = trById.get(a.id);
    const tb = trById.get(b.id);
    const sa = (ta?.diagnosticStatus || 'VERIFIED') as DiagnosticStatus;
    const sb = (tb?.diagnosticStatus || 'VERIFIED') as DiagnosticStatus;
    return priorityOrder[sa] - priorityOrder[sb];
  });

  const placedLabels: Rect[] = [];
  const rfEdges: Array<Edge<OrthogonalEdgeData>> = [];

  for (const e of sortedElkEdges) {
    const tr = trById.get(e.id);
    if (!tr) continue;
    const containerId = (e as unknown as { container?: string }).container || 'root';
    const offset = absPositions.get(containerId) || { x: 0, y: 0, width: 0, height: 0 };
    const sec = e.sections?.[0];
    const pts: Array<{ x: number; y: number }> = [];
    if (sec) {
      pts.push({ x: sec.startPoint.x + offset.x, y: sec.startPoint.y + offset.y });
      (sec.bendPoints || []).forEach((bp) => {
        pts.push({ x: bp.x + offset.x, y: bp.y + offset.y });
      });
      pts.push({ x: sec.endPoint.x + offset.x, y: sec.endPoint.y + offset.y });
    }

    const status: DiagnosticStatus = tr.entry ? 'VERIFIED' : ((tr.diagnosticStatus || 'PLAN') as DiagnosticStatus);
    const fullEv = (tr.eventId && eventMap.get(tr.eventId)) || tr.eventId || '';
    const actionLabel = tr.entry ? '' : compactEdgeAction(fullEv, 17.5);
    let labelBox: Rect | null = null;

    if (!tr.entry && e.labels?.[0]) {
      const l = e.labels[0];
      const initRect: Rect = {
        x: (l.x ?? 0) + offset.x,
        y: (l.y ?? 0) + offset.y,
        width: l.width ?? 84,
        height: l.height ?? 26,
      };
      labelBox = placeLabelCollisionFree(initRect, pts, obstacles, placedLabels);
      placedLabels.push(labelBox);
    }

    const dstId = tr.toStateId ?? `gap:${tr.id}`;
    rfEdges.push({
      id: tr.id,
      source: tr.fromStateId,
      target: dstId,
      type: 'orthogonalEdge',
      zIndex: status === 'DRIFT' ? 3 : 1,
      selectable: !tr.entry,
      data: {
        edgeKind: 'transition',
        rawId: tr.id,
        status,
        actionLabel,
        fullEventName: fullEv,
        entry: tr.entry,
        points: pts,
        labelBox,
        dimmed: false,
        highlighted: false,
        selected: false,
        engineerMode: options.engineerMode,
      },
    });
  }

  const edgePointBoxes = rfEdges.flatMap((e) =>
    (e.data?.points || []).map((p) => ({ x: p.x, y: p.y, width: 1, height: 1 })),
  );
  const allBoxes = [
    ...rfNodes.map((n) => ({
      x: n.position.x,
      y: n.position.y,
      width: n.width ?? 160,
      height: n.height ?? 56,
    })),
    ...placedLabels,
    ...edgePointBoxes,
  ];
  const bounds = measureGraphBounds(allBoxes);
  return { nodes: appendBoundsAnchors(rfNodes, bounds), edges: rfEdges, bounds };
}

export async function layoutBoundaryPanorama(
  modules: IrModule[],
  boundaries: IrBoundary[],
  govTitles: Map<string, { title: string; tag: string }>,
  options: {
    direction: LayoutDirection;
    visibleStatuses: Set<DiagnosticStatus>;
    engineerMode: boolean;
  },
): Promise<{
  nodes: Array<Node<ModuleNodeData>>;
  edges: Array<Edge<OrthogonalEdgeData>>;
  bounds: GraphBounds;
}> {
  const cardW = 248;
  const cardH = options.engineerMode ? 124 : 108;

  const elkChildren: ElkNode[] = modules.map((m) => ({
    id: m.id,
    width: cardW,
    height: cardH,
  }));

  const modSet = new Set(modules.map((m) => m.id));
  const visibleBounds = boundaries.filter((b) => {
    if (!options.visibleStatuses.has(b.diagnosticStatus)) return false;
    if (b.kind !== 'relation') return false;
    const s = b.fromModuleIds?.[0] || b.moduleIds[0];
    const t = b.toModuleIds?.[0] || b.moduleIds[1] || s;
    return Boolean(s && t && modSet.has(s) && modSet.has(t) && s !== t);
  });

  const elkEdges: ElkExtendedEdge[] = visibleBounds.map((b) => {
    const s = b.fromModuleIds?.[0] || b.moduleIds[0];
    const t = b.toModuleIds?.[0] || b.moduleIds[1];
    const humanRel = RELATION_KIND_HUMAN[b.relationKind] || b.relationKind;
    const lw = Math.max(72, estimateTextPx(humanRel, 12.2, 6.8) + 22);
    return {
      id: b.id,
      sources: [s],
      targets: [t],
      labels: [{ id: `blbl-${b.id}`, text: humanRel, width: lw, height: 25 }],
    };
  });

  const laidOut = await elk.layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': options.direction,
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.layered.spacing.nodeNodeBetweenLayers': '116',
      'elk.spacing.nodeNode': '52',
      'elk.spacing.edgeNode': '34',
      'elk.spacing.edgeEdge': '24',
      'elk.spacing.labelLabel': '16',
      'elk.edgeLabels.inline': 'false',
    },
    children: elkChildren,
    edges: elkEdges,
  });

  const posMap = new Map<string, Rect>();
  const obstacles: Rect[] = [];
  (laidOut.children || []).forEach((c) => {
    const r: Rect = { x: c.x ?? 0, y: c.y ?? 0, width: c.width ?? cardW, height: c.height ?? cardH };
    posMap.set(c.id, r);
    obstacles.push(r);
  });

  const rfNodes: Array<Node<ModuleNodeData>> = modules.map((m) => {
    const r = posMap.get(m.id) || { x: 0, y: 0, width: cardW, height: cardH };
    const gov = govTitles.get(m.id) || { title: '待定方案', tag: '待确认' };
    return {
      id: m.id,
      type: 'moduleNode',
      position: { x: r.x, y: r.y },
      width: r.width,
      height: r.height,
      style: { width: r.width, height: r.height },
      zIndex: 2,
      draggable: false,
      selectable: true,
      data: {
        module: m,
        displayName: cleanModuleName(m),
        attentionCount: moduleAttentionCount(m),
        governanceTitle: gov.title,
        governanceTag: gov.tag,
        dimmed: false,
        selected: false,
        width: r.width,
        height: r.height,
        engineerMode: options.engineerMode,
      },
    };
  });

  const placedLabels: Rect[] = [];
  const bMap = new Map(visibleBounds.map((b) => [b.id, b]));
  const rfEdges: Array<Edge<OrthogonalEdgeData>> = (laidOut.edges || []).map((e) => {
    const b = bMap.get(e.id)!;
    const sec = e.sections?.[0];
    const pts: Array<{ x: number; y: number }> = [];
    if (sec) {
      pts.push({ x: sec.startPoint.x, y: sec.startPoint.y });
      (sec.bendPoints || []).forEach((bp) => pts.push({ x: bp.x, y: bp.y }));
      pts.push({ x: sec.endPoint.x, y: sec.endPoint.y });
    }
    const humanRel = RELATION_KIND_HUMAN[b.relationKind] || b.relationKind;
    let labelBox: Rect | null = null;
    if (e.labels?.[0]) {
      const l = e.labels[0];
      const initRect: Rect = {
        x: l.x ?? 0,
        y: l.y ?? 0,
        width: l.width ?? 88,
        height: l.height ?? 26,
      };
      labelBox = placeLabelCollisionFree(initRect, pts, obstacles, placedLabels);
      placedLabels.push(labelBox);
    }
    return {
      id: b.id,
      source: e.sources[0],
      target: e.targets[0],
      type: 'orthogonalEdge',
      zIndex: b.diagnosticStatus === 'DRIFT' ? 3 : 1,
      selectable: true,
      data: {
        edgeKind: 'boundary',
        rawId: b.id,
        status: b.diagnosticStatus,
        actionLabel: humanRel,
        fullEventName: `${b.fromName} → ${b.toName}（${humanRel}）`,
        entry: false,
        points: pts,
        labelBox,
        dimmed: false,
        highlighted: false,
        selected: false,
        engineerMode: options.engineerMode,
      },
    };
  });

  const edgePointBoxes = rfEdges.flatMap((e) =>
    (e.data?.points || []).map((p) => ({ x: p.x, y: p.y, width: 1, height: 1 })),
  );
  const allBoxes = [
    ...rfNodes.map((n) => ({
      x: n.position.x,
      y: n.position.y,
      width: n.width ?? cardW,
      height: n.height ?? cardH,
    })),
    ...placedLabels,
    ...edgePointBoxes,
  ];
  const bounds = measureGraphBounds(allBoxes, 640, 360);
  return { nodes: appendBoundsAnchors(rfNodes, bounds), edges: rfEdges, bounds };
}
