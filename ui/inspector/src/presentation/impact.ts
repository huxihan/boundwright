/**
 * 影响点高亮表达层：以模块、状态或进行中工作包为起点，沿跨模块交接与共享对象计算波及范围，
 * 并在流转子图中标出关联状态与连线。纯函数，不修改任何健康度或固化度计数。
 */
import type { IrStateMachine, StatechartIR, Workpack } from '../types';
import { cleanModuleName, splitDisplayTitle } from '../i18n/humanize';
import { tx } from '../i18n/locale';
import { boundaryTouchesModule } from './health';
import { workpackModuleIds } from './workpack';

export type ImpactOrigin =
  | { kind: 'module'; moduleId: string; label: string }
  | { kind: 'state'; moduleId: string; machineId: string; stateId: string; label: string }
  | { kind: 'workpack'; workpackName: string; moduleIds: string[]; refs: string[]; label: string };

export interface SystemImpact {
  origin: ImpactOrigin;
  seedModuleIds: Set<string>;
  moduleIds: Set<string>;
  boundaryIds: Set<string>;
}

export interface FlowImpact {
  stateIds: Set<string>;
  transitionIds: Set<string>;
}

export function impactOriginFromModule(ir: StatechartIR, moduleId: string): ImpactOrigin {
  const m = ir.modules.find((x) => x.id === moduleId);
  return {
    kind: 'module',
    moduleId,
    label: m ? cleanModuleName(m) : moduleId,
  };
}

export function impactOriginFromState(ir: StatechartIR, machineId: string, stateId: string): ImpactOrigin {
  const sm = ir.stateMachines.find((x) => x.id === machineId);
  const st = sm?.states.find((s) => s.id === stateId);
  const moduleId = sm?.moduleIds[0] || '';
  return {
    kind: 'state',
    moduleId,
    machineId,
    stateId,
    label: st ? splitDisplayTitle(st.name).primary : tx('待查明去向', 'Unknown outcome'),
  };
}

export function impactOriginFromWorkpack(wp: Workpack): ImpactOrigin {
  return {
    kind: 'workpack',
    workpackName: wp.name,
    moduleIds: workpackModuleIds(wp),
    refs: wp.origin?.refs || [],
    label: wp.title || wp.name,
  };
}

/** 计算全景图波及的模块集合与交接连线集合（沿交接关系与共享对象一跳扩散）。 */
export function computeSystemImpact(ir: StatechartIR, origin: ImpactOrigin): SystemImpact {
  const seeds = new Set<string>();
  if (origin.kind === 'module') {
    seeds.add(origin.moduleId);
  } else if (origin.kind === 'state') {
    const sm = ir.stateMachines.find((m) => m.id === origin.machineId);
    if (sm) sm.moduleIds.forEach((m) => seeds.add(m));
    if (origin.moduleId) seeds.add(origin.moduleId);
  } else {
    origin.moduleIds.forEach((m) => seeds.add(m));
  }

  const moduleIds = new Set<string>(seeds);
  const boundaryIds = new Set<string>();

  ir.boundaries.forEach((b) => {
    const endpoints = Array.from(
      new Set([...(b.moduleIds || []), ...(b.fromModuleIds || []), ...(b.toModuleIds || [])]),
    );
    if (endpoints.some((m) => seeds.has(m))) {
      boundaryIds.add(b.id);
      endpoints.forEach((m) => moduleIds.add(m));
    }
  });

  (ir.sharedObjects || []).forEach((obj) => {
    if ((obj.moduleIds || []).some((m) => seeds.has(m))) {
      (obj.moduleIds || []).forEach((m) => moduleIds.add(m));
      ir.boundaries.forEach((b) => {
        if ((obj.moduleIds || []).some((m) => boundaryTouchesModule(b, m)) && b.moduleIds.every((m) => moduleIds.has(m))) {
          boundaryIds.add(b.id);
        }
      });
    }
  });

  return { origin, seedModuleIds: seeds, moduleIds, boundaryIds };
}

function addParentChain(sm: IrStateMachine, stateId: string, out: Set<string>): void {
  let cur = sm.states.find((s) => s.id === stateId);
  while (cur?.parentStateId) {
    out.add(cur.parentStateId);
    cur = sm.states.find((s) => s.id === cur!.parentStateId);
  }
}

/** 计算流转子图内关联的状态节点与迁移连线。 */
export function computeFlowImpact(sm: IrStateMachine, origin: ImpactOrigin, system: SystemImpact): FlowImpact {
  const stateIds = new Set<string>();
  const transitionIds = new Set<string>();

  if (origin.kind === 'state' && origin.machineId === sm.id) {
    stateIds.add(origin.stateId);
    addParentChain(sm, origin.stateId, stateIds);
    sm.transitions.forEach((t) => {
      if (t.entry || t.kind === 'forbidden') return;
      const dstId = t.toStateId ?? `gap:${t.id}`;
      if (t.fromStateId === origin.stateId || dstId === origin.stateId) {
        transitionIds.add(t.id);
        stateIds.add(t.fromStateId);
        stateIds.add(dstId);
        addParentChain(sm, t.fromStateId, stateIds);
        if (t.toStateId) addParentChain(sm, t.toStateId, stateIds);
      }
    });
    return { stateIds, transitionIds };
  }

  if (origin.kind === 'workpack') {
    for (const ref of origin.refs) {
      if (ref.startsWith(`${sm.id}#`)) {
        const tid = ref.slice(sm.id.length + 1);
        const tr = sm.transitions.find((t) => t.id === tid);
        if (tr) {
          const dstId = tr.toStateId ?? `gap:${tr.id}`;
          transitionIds.add(tr.id);
          stateIds.add(tr.fromStateId);
          stateIds.add(dstId);
          addParentChain(sm, tr.fromStateId, stateIds);
          if (tr.toStateId) addParentChain(sm, tr.toStateId, stateIds);
        }
      } else if (ref.startsWith(`${sm.id}:`)) {
        const sid = ref.slice(sm.id.length + 1).split('×')[0];
        if (sid) {
          const sub = computeFlowImpact(
            sm,
            { kind: 'state', moduleId: sm.moduleIds[0] || '', machineId: sm.id, stateId: sid, label: origin.label },
            system,
          );
          sub.stateIds.forEach((x) => stateIds.add(x));
          sub.transitionIds.forEach((x) => transitionIds.add(x));
        }
      }
    }
    if (stateIds.size > 0 || transitionIds.size > 0) {
      return { stateIds, transitionIds };
    }
  }

  if (sm.moduleIds.some((m) => system.moduleIds.has(m))) {
    const problemEdges = sm.transitions.filter(
      (t) => !t.entry && t.kind !== 'forbidden' && (t.diagnosticStatus === 'DRIFT' || t.diagnosticStatus === 'GAP'),
    );
    const chosen = problemEdges.length > 0 && origin.kind === 'workpack' ? problemEdges : sm.transitions.filter((t) => !t.entry && t.kind !== 'forbidden');
    chosen.forEach((t) => {
      const dstId = t.toStateId ?? `gap:${t.id}`;
      transitionIds.add(t.id);
      stateIds.add(t.fromStateId);
      stateIds.add(dstId);
      addParentChain(sm, t.fromStateId, stateIds);
      if (t.toStateId) addParentChain(sm, t.toStateId, stateIds);
    });
    if (stateIds.size === 0) {
      sm.states.forEach((s) => stateIds.add(s.id));
    }
  }

  return { stateIds, transitionIds };
}
