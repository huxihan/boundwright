import ELK, { type ElkExtendedEdge, type ElkNode } from 'elkjs/lib/elk.bundled.js';
import type { Edge, Node } from '@xyflow/react';
import type {
  DiagnosticStatus,
  IrBoundary,
  IrModule,
  IrStateMachine,
  IrTransition,
  StatechartIR,
  WorkbenchPayload,
} from '../types';
import {
  cleanModuleName,
  compactEdgeAction,
  RELATION_KIND_HUMAN,
  splitDisplayTitle,
} from '../i18n/humanize';
import {
  formatEdgeHealthLabel,
  formatHealthCounts,
  healthOfBoundary,
  healthOfTransition,
  moduleHealthCounts,
  overallHealth,
  type HealthStatus,
} from '../presentation/health';
import { hardeningInfo, moduleHardening, type HardeningInfo } from '../presentation/hardening';
import { humanText } from '../presentation/copy';
import { isEn, tx } from '../i18n/locale';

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
}

export interface ModuleNodeData extends Record<string, unknown> {
  module: IrModule;
  displayName: string;
  purposeSummary: string;
  health: HealthStatus;
  healthText: string;
  hardening: HardeningInfo;
  canDrillDown: boolean;
  isBootstrap?: boolean;
  enterLabel?: string;
  dimmed: boolean;
  highlighted: boolean;
  selected: boolean;
  width: number;
  height: number;
}

export type RuleStepKind = 'input' | 'rule' | 'outcome';

export interface RuleFlowNodeData extends Record<string, unknown> {
  stepKind: RuleStepKind;
  stepKicker: string;
  nodeId: string;
  primary: string;
  secondary: string;
  health: HealthStatus;
  dimmed: boolean;
  highlighted: boolean;
  selected: boolean;
  width: number;
  height: number;
}

export interface OrthogonalEdgeData extends Record<string, unknown> {
  edgeKind: 'transition' | 'boundary' | 'rule';
  rawId: string;
  status: DiagnosticStatus;
  health: HealthStatus;
  actionLabel: string;
  fullEventName: string;
  entry: boolean;
  points: Array<{ x: number; y: number }>;
  labelBox: { x: number; y: number; width: number; height: number } | null;
  dimmed: boolean;
  highlighted: boolean;
  selected: boolean;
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

function measureEdgeLabel(text: string, direction: LayoutDirection): { width: number; height: number } {
  const singleLineW = estimateTextPx(text, 12.2, 6.8) + 22;
  const wrapTwoLines = direction === 'RIGHT' && singleLineW > 162;
  const width = wrapTwoLines
    ? Math.min(168, Math.max(114, Math.ceil(singleLineW * 0.56) + 18))
    : Math.max(66, singleLineW);
  const height = wrapTwoLines ? 38 : 26;
  return { width, height };
}

export async function layoutStatechartGraph(
  sm: IrStateMachine,
  options: {
    direction: LayoutDirection;
    visibleStatuses: Set<DiagnosticStatus>;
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
      list.push({ id: t.id, eventName: (t.eventId && eventMap.get(t.eventId)) || tx('禁止操作', 'Forbidden action') });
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
        const titleW = estimateTextPx(tx(`阶段组 · ${st.name}`, `Group · ${st.name}`)) + 56;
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
              tx(
                `拦截 ${forb[0].eventName}${forb.length > 1 ? ` +${forb.length - 1}` : ''}`,
                `Blocked ${forb[0].eventName}${forb.length > 1 ? ` +${forb.length - 1}` : ''}`,
              ),
              11.2,
              6.5,
            ) + 26
          : 0;
      const textW = Math.max(
        topRowW,
        secondary ? estimateTextPx(secondary, 11.5, 6.8) : 0,
        forbW,
      );
      const width = Math.max(158, Math.min(280, textW + 38));
      let height = secondary ? 64 : 48;
      if (st.kind === 'terminal') height += 8;
      if (forb.length > 0) height += 22;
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
    const rawEv = (t.eventId && eventMap.get(t.eventId)) || tx('后续动作', 'Next action');
    const health = healthOfTransition(t);
    const displayLabel = formatEdgeHealthLabel(compactEdgeAction(rawEv, 15.5), health);
    const { width: labelW, height: labelH } = measureEdgeLabel(displayLabel, options.direction);
    return {
      id: t.id,
      sources: [t.fromStateId],
      targets: [dstId],
      labels: [
        {
          id: `lbl-${t.id}`,
          text: displayLabel,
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
      'elk.layered.spacing.nodeNodeBetweenLayers': options.direction === 'DOWN' ? '66' : '58',
      'elk.layered.spacing.edgeNodeBetweenLayers': '28',
      'elk.layered.spacing.edgeEdgeBetweenLayers': '22',
      'elk.spacing.nodeNode': '44',
      'elk.spacing.edgeNode': '26',
      'elk.spacing.edgeEdge': '18',
      'elk.spacing.edgeLabel': '8',
      'elk.spacing.labelLabel': '14',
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
    const rawName = isGap ? tx('待查明去向', 'Unknown outcome') : st!.name;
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
      },
    });
  }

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
    const health: HealthStatus = tr.entry ? 'ok' : healthOfTransition(tr);
    const fullEv = (tr.eventId && eventMap.get(tr.eventId)) || tx('后续动作', 'Next action');
    const actionLabel = tr.entry ? '' : formatEdgeHealthLabel(compactEdgeAction(fullEv, 15.5), health);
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
      zIndex: health === 'drift' ? 3 : 1,
      selectable: !tr.entry,
      data: {
        edgeKind: 'transition',
        rawId: tr.id,
        status,
        health,
        actionLabel,
        fullEventName: fullEv,
        entry: tr.entry,
        points: pts,
        labelBox,
        dimmed: false,
        highlighted: false,
        selected: false,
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
  options: {
    direction: LayoutDirection;
    visibleStatuses: Set<DiagnosticStatus>;
    ir?: StatechartIR;
    workbench?: WorkbenchPayload | null;
  },
): Promise<{
  nodes: Array<Node<ModuleNodeData>>;
  edges: Array<Edge<OrthogonalEdgeData>>;
  bounds: GraphBounds;
}> {
  const cardW = 264;
  const cardH = 128;

  const elkChildren: ElkNode[] = modules.map((m) => ({
    id: m.id,
    width: cardW,
    height: cardH,
  }));

  const modSet = new Set(modules.map((m) => m.id));
  const visibleBounds = boundaries.filter((b) => {
    if (!options.visibleStatuses.has(b.diagnosticStatus)) return false;
    if (b.kind !== 'relation' && b.kind !== 'entangled-drift') return false;
    const s = b.fromModuleIds?.[0] || b.moduleIds[0];
    const t = b.toModuleIds?.[0] || b.moduleIds[1] || s;
    return Boolean(s && t && modSet.has(s) && modSet.has(t) && s !== t);
  });

  const elkEdges: ElkExtendedEdge[] = visibleBounds.map((b) => {
    const s = b.fromModuleIds?.[0] || b.moduleIds[0];
    const t = b.toModuleIds?.[0] || b.moduleIds[1];
    const humanRel = RELATION_KIND_HUMAN[b.relationKind] || tx('协作', 'Interaction');
    const health = healthOfBoundary(b);
    const displayLabel = formatEdgeHealthLabel(humanRel, health);
    const { width: lw, height: lh } = measureEdgeLabel(displayLabel, options.direction);
    return {
      id: b.id,
      sources: [s],
      targets: [t],
      labels: [{ id: `blbl-${b.id}`, text: displayLabel, width: lw, height: lh }],
    };
  });

  const laidOut = await elk.layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': options.direction,
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.layered.spacing.nodeNodeBetweenLayers': '120',
      'elk.spacing.nodeNode': '54',
      'elk.spacing.edgeNode': '36',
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

  const isBootstrap = options.ir?.model.modelId === 'uninitialized-bootstrap';
  const groupOverview = options.workbench?.groupOverview || null;
  const groupRepoById = new Map((groupOverview?.repos || []).map((r) => [r.id, r]));

  const rfNodes: Array<Node<ModuleNodeData>> = modules.map((m) => {
    const r = posMap.get(m.id) || { x: 0, y: 0, width: cardW, height: cardH };
    const groupRepo = groupRepoById.get(m.id) || null;
    const baseHardening = options.ir
      ? moduleHardening(options.ir, m.id, options.workbench)
      : hardeningInfo(m.ready ? 'clarified' : 'blackbox');
    const hardening = groupRepo
      ? groupRepo.hasBlueprint
        ? {
            ...baseHardening,
            level: 'locked' as const,
            label:
              groupRepo.moduleCount > 0
                ? tx(`已建图 · ${groupRepo.moduleCount} 模块`, `Mapped · ${groupRepo.moduleCount} ${groupRepo.moduleCount === 1 ? 'module' : 'modules'}`)
                : tx('已建图', 'Mapped'),
            scope: tx(
              '该子仓已生成独立蓝图，点击可直接进入查看内部状态与规则',
              'This sub-repo has its own blueprint. Click to inspect its internal states and rules.',
            ),
          }
        : {
            ...baseHardening,
            level: 'blackbox' as const,
            label: tx('待建图', 'Not Mapped'),
            scope: tx(
              '该子仓尚未生成蓝图，可勾选加入批量建图范围或进入单独扫描',
              'This sub-repo has no blueprint yet. Select it for batch scanning or open it individually.',
            ),
          }
      : isBootstrap
        ? {
            ...baseHardening,
            label: tx('待建图', 'Not Mapped'),
            scope: tx(
              '尚未扫描该目录，勾选范围后可批量生成首份蓝图',
              'Directory not yet scanned. Select it in scope to generate your first blueprint.',
            ),
          }
        : baseHardening;
    const counts = options.ir
      ? moduleHealthCounts(options.ir, m.id)
      : {
          drift: m.risk.DRIFT + m.risk.counterexamples + m.risk.deadlocks,
          pending: m.risk.GAP + m.risk.UNHANDLED_GAP,
          plan: 0,
        };
    const health: HealthStatus = !m.ready ? 'ok' : overallHealth(counts);
    const healthText = groupRepo
      ? groupRepo.hasBlueprint
        ? formatHealthCounts(counts)
        : tx('尚未扫描', 'Not scanned')
      : isBootstrap
        ? tx('尚未扫描', 'Not scanned')
        : !m.ready
          ? tx('暂未展开', 'Collapsed')
          : formatHealthCounts(counts);
    const um = options.ir?.understanding?.modules.find((u) => u.moduleId === m.id);
    const purposeSummary = humanText(um?.purpose || m.purpose, 240) || tx('职责待补充', 'Responsibility pending');
    const enterLabel = groupRepo
      ? groupRepo.hasBlueprint
        ? tx('进入仓库蓝图 →', 'Open Repo Blueprint →')
        : tx('进入该仓建图 →', 'Scan This Repo →')
      : undefined;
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
        purposeSummary,
        health,
        healthText,
        hardening,
        canDrillDown: groupRepo ? groupRepo.hasBlueprint : m.ready && hardening.level !== 'blackbox',
        isBootstrap,
        enterLabel,
        dimmed: false,
        highlighted: false,
        selected: false,
        width: r.width,
        height: r.height,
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
    const humanRel = RELATION_KIND_HUMAN[b.relationKind] || tx('协作', 'Interaction');
    const health = healthOfBoundary(b);
    const actionLabel = formatEdgeHealthLabel(humanRel, health);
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
      zIndex: health === 'drift' ? 3 : 1,
      selectable: true,
      data: {
        edgeKind: 'boundary',
        rawId: b.id,
        status: b.diagnosticStatus,
        health,
        actionLabel,
        fullEventName: `${b.fromName} → ${b.toName}（${humanRel}）`,
        entry: false,
        points: pts,
        labelBox,
        dimmed: false,
        highlighted: false,
        selected: false,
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

function statusFromHealth(health: HealthStatus): DiagnosticStatus {
  if (health === 'drift') return 'DRIFT';
  if (health === 'pending') return 'GAP';
  if (health === 'plan') return 'PLAN';
  return 'VERIFIED';
}

const STEP_KICKER: Record<RuleStepKind, string> = {
  get input() { return tx('输入', 'Input'); },
  get rule() { return tx('规则判断', 'Rule Check'); },
  get outcome() { return tx('结果', 'Outcome'); },
};

/**
 * 纯规则（无状态机）模块的「输入 → 规则判断 → 结果」确定性流向图布局。
 * 数据源自该模块的业务场景、业务规则、规划项以及上下游交接关系，确保绝不退化为空白文字占位。
 */
export async function layoutRuleFlowGraph(
  ir: StatechartIR,
  moduleId: string,
  options: {
    direction: LayoutDirection;
    visibleStatuses?: Set<DiagnosticStatus>;
  },
): Promise<{
  nodes: Array<Node<RuleFlowNodeData>>;
  edges: Array<Edge<OrthogonalEdgeData>>;
  bounds: GraphBounds;
}> {
  const mod = ir.modules.find((m) => m.id === moduleId);
  if (!mod) {
    const emptyBounds = measureGraphBounds([]);
    return { nodes: [], edges: [], bounds: emptyBounds };
  }
  const um = ir.understanding?.modules.find((u) => u.moduleId === moduleId);
  const modNameOf = (mid: string) => {
    const hit = ir.modules.find((x) => x.id === mid);
    return hit ? cleanModuleName(hit) : tx('关联模块', 'Related module');
  };

  interface RawStep {
    id: string;
    stepKind: RuleStepKind;
    primary: string;
    secondary: string;
    health: HealthStatus;
  }

  const inputs: RawStep[] = [];
  const rules: RawStep[] = [];
  const outcomes: RawStep[] = [];

  // 1) 输入：场景触发 + 上游交接
  (um?.requirements || [])
    .filter((r) => r.kind === 'scenario')
    .slice(0, 3)
    .forEach((sc, idx) => {
      inputs.push({
        id: `in-sc-${idx}`,
        stepKind: 'input',
        primary: humanText(sc.title, 22) || tx('业务触发场景', 'Trigger scenario'),
        secondary: humanText(sc.statement, 36),
        health: sc.alignmentStatus === 'DRIFT' ? 'drift' : sc.alignmentStatus === 'UNIMPLEMENTED' ? 'plan' : 'ok',
      });
    });

  ir.boundaries
    .filter((b) => b.kind === 'relation' && (b.toModuleIds || []).includes(moduleId) && !(b.fromModuleIds || []).includes(moduleId))
    .slice(0, 2)
    .forEach((b, idx) => {
      const fromNames = (b.fromModuleIds || []).map(modNameOf).join(tx('、', ', ')) || tx('上游模块', 'Upstream module');
      inputs.push({
        id: `in-bnd-${idx}`,
        stepKind: 'input',
        primary: tx(`来自「${fromNames}」`, `From "${fromNames}"`),
        secondary: tx(`${RELATION_KIND_HUMAN[b.relationKind] || '业务交接'}输入`, `${RELATION_KIND_HUMAN[b.relationKind] || 'Handoff'} input`),
        health: healthOfBoundary(b),
      });
    });

  if (inputs.length === 0) {
    inputs.push({
      id: 'in-default',
      stepKind: 'input',
      primary: tx(`${cleanModuleName(mod)}输入`, `${cleanModuleName(mod)} input`),
      secondary: tx('接收上游调用或业务数据', 'Receives upstream calls or business data'),
      health: 'ok',
    });
  }

  // 2) 规则判断：业务规则 + 待落地规划
  (um?.requirements || [])
    .filter((r) => r.kind === 'rule' || r.kind === 'plan')
    .slice(0, 4)
    .forEach((r, idx) => {
      const health: HealthStatus =
        r.kind === 'plan' || r.alignmentStatus === 'UNIMPLEMENTED'
          ? 'plan'
          : r.alignmentStatus === 'DRIFT'
            ? 'drift'
            : r.alignmentStatus === 'ORPHAN_IMPL'
              ? 'pending'
              : 'ok';
      rules.push({
        id: `rule-${idx}`,
        stepKind: 'rule',
        primary: humanText(r.title, 22) || tx('业务规则判断', 'Business rule check'),
        secondary: humanText(r.statement, 38),
        health,
      });
    });

  if (rules.length === 0) {
    rules.push({
      id: 'rule-purpose',
      stepKind: 'rule',
      primary: tx(`${cleanModuleName(mod)}规则校验`, `${cleanModuleName(mod)} rule check`),
      secondary: humanText(um?.purpose || mod.purpose, 38) || tx('按模块职责处理输入', 'Processes input per module rules'),
      health: 'ok',
    });
  }

  // 3) 结果：下游交接 + 模块产出对象
  const downstream = ir.boundaries.filter(
    (b) => b.kind === 'relation' && (b.fromModuleIds || []).includes(moduleId) && !(b.toModuleIds || []).includes(moduleId),
  );
  downstream.slice(0, 3).forEach((b, idx) => {
    const toNames = (b.toModuleIds || []).map(modNameOf).join(tx('、', ', ')) || tx('下游模块', 'Downstream module');
    const rel = RELATION_KIND_HUMAN[b.relationKind] || tx('交接', 'Handoff');
    outcomes.push({
      id: `out-bnd-${idx}`,
      stepKind: 'outcome',
      primary: tx(`交接至「${toNames}」`, `Handoff to "${toNames}"`),
      secondary: humanText(b.claims[0]?.statement || b.reasons[0] || '', 36) || rel,
      health: healthOfBoundary(b),
    });
  });

  if (outcomes.length === 0) {
    (um?.objects || []).slice(0, 2).forEach((obj, idx) => {
      outcomes.push({
        id: `out-obj-${idx}`,
        stepKind: 'outcome',
        primary: tx(`产出「${humanText(obj.name, 18) || '业务结果'}」`, `Produces "${humanText(obj.name, 18) || 'Business result'}"`),
        secondary: humanText(um?.purpose || mod.purpose, 36),
        health: 'ok',
      });
    });
  }

  if (outcomes.length === 0) {
    outcomes.push({
      id: 'out-default',
      stepKind: 'outcome',
      primary: tx('返回处理结果', 'Return result'),
      secondary: humanText(um?.purpose || mod.purpose, 36) || tx('完成本模块规则处理', 'Completes rule processing'),
      health: 'ok',
    });
  }

  const vis = options.visibleStatuses || new Set<DiagnosticStatus>(['VERIFIED', 'PLAN', 'DRIFT', 'GAP', 'FORBIDDEN']);
  const allSteps = [...inputs, ...rules, ...outcomes];
  const cardW = 224;
  const cardH = 82;

  const rawConnections: Array<{ id: string; src: string; dst: string; action: string; health: HealthStatus }> = [];
  const primaryRule = rules[0];
  inputs.forEach((inp, idx) => {
    rules.forEach((rl, rIdx) => {
      if (rIdx === 0 || inputs.length === 1) {
        const health = rl.health === 'plan' ? 'plan' : inp.health;
        if (vis.has(statusFromHealth(health))) {
          rawConnections.push({
            id: `rf-in-${idx}-${rIdx}`,
            src: inp.id,
            dst: rl.id,
            action: rl.health === 'plan' ? tx('规划触发', 'Planned trigger') : tx('进入判断', 'Evaluate'),
            health,
          });
        }
      }
    });
  });

  outcomes.forEach((out, oIdx) => {
    const matchedRule =
      out.health === 'plan' ? rules.find((r) => r.health === 'plan') || primaryRule : primaryRule;
    const health: HealthStatus =
      out.health === 'drift' || matchedRule.health === 'drift'
        ? 'drift'
        : out.health === 'pending' || matchedRule.health === 'pending'
          ? 'pending'
          : out.health === 'plan' || matchedRule.health === 'plan'
            ? 'plan'
            : 'ok';
    if (vis.has(statusFromHealth(health))) {
      rawConnections.push({
        id: `rf-out-${oIdx}`,
        src: matchedRule.id,
        dst: out.id,
        action:
          health === 'drift'
            ? tx('越界写入', 'Violation')
            : health === 'plan'
              ? tx('规划输出', 'Planned output')
              : tx('规则通过', 'Passed'),
        health,
      });
    }
  });

  // 保底确保只看问题过滤以外至少有一条可见边连接输入-规则-结果
  if (rawConnections.length === 0 && vis.has('VERIFIED')) {
    rawConnections.push(
      { id: 'rf-fb-1', src: inputs[0].id, dst: primaryRule.id, action: tx('进入判断', 'Evaluate'), health: 'ok' },
      { id: 'rf-fb-2', src: primaryRule.id, dst: outcomes[0].id, action: tx('规则通过', 'Passed'), health: 'ok' },
    );
  }

  const elkEdges: ElkExtendedEdge[] = rawConnections.map((c) => {
    const labelText = formatEdgeHealthLabel(c.action, c.health);
    const { width, height } = measureEdgeLabel(labelText, options.direction);
    return {
      id: c.id,
      sources: [c.src],
      targets: [c.dst],
      labels: [{ id: `rflbl-${c.id}`, text: labelText, width, height }],
    };
  });

  const laidOut = await elk.layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': options.direction,
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.layered.spacing.nodeNodeBetweenLayers': '104',
      'elk.spacing.nodeNode': '42',
      'elk.spacing.edgeNode': '28',
      'elk.spacing.edgeEdge': '20',
      'elk.spacing.labelLabel': '14',
      'elk.edgeLabels.inline': 'false',
    },
    children: allSteps.map((s) => ({ id: s.id, width: cardW, height: cardH })),
    edges: elkEdges,
  });

  const posMap = new Map<string, Rect>();
  const obstacles: Rect[] = [];
  (laidOut.children || []).forEach((c) => {
    const r: Rect = { x: c.x ?? 0, y: c.y ?? 0, width: c.width ?? cardW, height: c.height ?? cardH };
    posMap.set(c.id, r);
    obstacles.push(r);
  });

  const rfNodes: Array<Node<RuleFlowNodeData>> = allSteps.map((s) => {
    const r = posMap.get(s.id) || { x: 0, y: 0, width: cardW, height: cardH };
    return {
      id: s.id,
      type: 'ruleNode',
      position: { x: r.x, y: r.y },
      width: r.width,
      height: r.height,
      style: { width: r.width, height: r.height },
      zIndex: 2,
      selectable: false,
      draggable: false,
      data: {
        stepKind: s.stepKind,
        stepKicker: STEP_KICKER[s.stepKind],
        nodeId: s.id,
        primary: s.primary,
        secondary: s.secondary,
        health: s.health,
        dimmed: false,
        highlighted: false,
        selected: false,
        width: r.width,
        height: r.height,
      },
    };
  });

  const placedLabels: Rect[] = [];
  const connById = new Map(rawConnections.map((c) => [c.id, c]));
  const rfEdges: Array<Edge<OrthogonalEdgeData>> = (laidOut.edges || []).map((e) => {
    const conn = connById.get(e.id)!;
    const sec = e.sections?.[0];
    const pts: Array<{ x: number; y: number }> = [];
    if (sec) {
      pts.push({ x: sec.startPoint.x, y: sec.startPoint.y });
      (sec.bendPoints || []).forEach((bp) => pts.push({ x: bp.x, y: bp.y }));
      pts.push({ x: sec.endPoint.x, y: sec.endPoint.y });
    }
    const actionLabel = formatEdgeHealthLabel(conn.action, conn.health);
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
    const status = statusFromHealth(conn.health);
    return {
      id: conn.id,
      source: e.sources[0],
      target: e.targets[0],
      type: 'orthogonalEdge',
      zIndex: conn.health === 'drift' ? 3 : 1,
      selectable: false,
      data: {
        edgeKind: 'rule',
        rawId: conn.id,
        status,
        health: conn.health,
        actionLabel,
        fullEventName: actionLabel,
        entry: false,
        points: pts,
        labelBox,
        dimmed: false,
        highlighted: false,
        selected: false,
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
  const bounds = measureGraphBounds(allBoxes, 640, 320);
  return { nodes: appendBoundsAnchors(rfNodes, bounds), edges: rfEdges, bounds };
}
