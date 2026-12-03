/**
 * 工作包表达层：阶段、类型、门禁与证据的人话标签，以及离线 / 续推命令文本。
 * 内部执行边界编号（executionRef）不出现在任何输出中。
 */
import type { Workpack, WorkpackKind, WorkpackOrigin, WorkpackStage } from '../types';

export const STAGE_ORDER: Array<Exclude<WorkpackStage, 'done'>> = ['assess', 'spec', 'build', 'verify'];

export const STAGE_LABEL: Record<WorkpackStage, string> = {
  assess: '影响评估',
  spec: '规格设计',
  build: '测试与施工',
  verify: '固化验收',
  done: '已完成',
};

export const KIND_LABEL: Record<WorkpackKind, string> = {
  feature: '新功能',
  fix: '偏差修复',
  harden: '模块硬化',
};

export interface WorkpackDraft {
  title: string;
  kind: WorkpackKind;
  origin: WorkpackOrigin;
  /** 按钮文案，如「转为修复工作包」。 */
  actionLabel: string;
}

export function isActiveWorkpack(wp: Workpack): boolean {
  return wp.stage !== 'done';
}

export function activeWorkpacks(workpacks: Workpack[] | null | undefined): Workpack[] {
  return (workpacks || []).filter(isActiveWorkpack);
}

export function workpackModuleIds(wp: Workpack): string[] {
  return Array.from(new Set([...(wp.impactModuleIds || []), ...(wp.origin?.moduleIds || [])]));
}

export function workpacksTouching(workpacks: Workpack[] | null | undefined, moduleIds: string[]): Workpack[] {
  const set = new Set(moduleIds);
  return activeWorkpacks(workpacks).filter((wp) => workpackModuleIds(wp).some((m) => set.has(m)));
}

function gateState(wp: Workpack, gate: 'scope' | 'spec'): 'pending' | 'confirmed' | 'stale' {
  if (wp.gateStatus) return wp.gateStatus[gate];
  return wp.gates?.[gate] ? 'confirmed' : 'pending';
}

/** 当前阶段的一句话状态，例如「规格待确认」「任务 2/5」。 */
export function stageStatusText(wp: Workpack): string {
  switch (wp.stage) {
    case 'assess':
      if (wp.docs && !wp.docs.assess) return '等待撰写影响评估';
      return '范围待确认';
    case 'spec':
      if (gateState(wp, 'spec') === 'stale') return '规格已修改，需重新确认';
      if (wp.docs && !wp.docs.spec) return '等待撰写规格';
      return '规格待确认';
    case 'build': {
      const { tasksDone, tasksTotal } = wp.progress || { tasksDone: 0, tasksTotal: 0 };
      if (wp.boundary?.baselineChanged) return '基准已变化，施工已暂停';
      if (tasksTotal > 0 && tasksDone >= tasksTotal && (wp.evidence?.green || []).length === 0) {
        return '缺少测试实跑证据';
      }
      return tasksTotal > 0 ? `任务 ${tasksDone}/${tasksTotal}` : '等待拆解测试与任务';
    }
    case 'verify':
      if (wp.resultDiff?.hasRegression) return '快照出现回退，暂不归档';
      if (wp.evidence?.regression === 'failed') return '最小回归未通过';
      return '等待固化验收';
    case 'done':
    default:
      return '已归档';
  }
}

/** 门禁按钮：只在当前阶段且前置满足时可确认。 */
export function confirmableGate(wp: Workpack): 'scope' | 'spec' | null {
  if (wp.stage === 'assess' && (!wp.docs || wp.docs.assess) && gateState(wp, 'scope') !== 'confirmed') {
    return 'scope';
  }
  if (
    wp.stage === 'spec' &&
    gateState(wp, 'scope') === 'confirmed' &&
    (!wp.docs || wp.docs.spec) &&
    gateState(wp, 'spec') !== 'confirmed'
  ) {
    return 'spec';
  }
  return null;
}

export const GATE_ACTION_LABEL: Record<'scope' | 'spec', string> = {
  scope: '确认范围',
  spec: '确认规格',
};

/** 阶段进度条：每段 done / current / todo。 */
export function stageSteps(wp: Workpack): Array<{ stage: WorkpackStage; label: string; state: 'done' | 'current' | 'todo' }> {
  const idx = wp.stage === 'done' ? STAGE_ORDER.length : STAGE_ORDER.indexOf(wp.stage);
  return STAGE_ORDER.map((stage, i) => ({
    stage,
    label: STAGE_LABEL[stage],
    state: i < idx ? 'done' : i === idx ? 'current' : 'todo',
  }));
}

export function evidenceText(wp: Workpack): string {
  const red = (wp.evidence?.red || []).length;
  const green = (wp.evidence?.green || []).length;
  if (red === 0 && green === 0) return '尚无测试实跑记录';
  return `先失败 ${red} 次 · 后通过 ${green} 次`;
}

export function continueCommand(name: string): string {
  return `/bw workpack ${name}`;
}

function shellQuote(text: string): string {
  return `"${text.replace(/(["\\$`])/g, '\\$1')}"`;
}

/** 离线只读快照中提供的可复制创建命令。 */
export function offlineCreateCommand(draft: Pick<WorkpackDraft, 'title' | 'kind' | 'origin'>): string {
  const parts = ['bw workpack new', `--title ${shellQuote(draft.title)}`, `--kind ${draft.kind}`];
  (draft.origin?.moduleIds || []).forEach((m) => parts.push(`--module ${m}`));
  if (draft.origin?.summary) parts.push(`--summary ${shellQuote(draft.origin.summary)}`);
  return parts.join(' ');
}

export function offlineConfirmCommand(name: string, gate: 'scope' | 'spec'): string {
  return `bw workpack confirm ${name} --gate ${gate}`;
}
