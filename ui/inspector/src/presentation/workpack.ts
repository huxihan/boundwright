/**
 * 工作包表达层：阶段、类型、门禁与证据的人话标签，以及离线 / 续推命令文本。
 * 内部执行边界编号（executionRef）不出现在任何输出中。
 */
import type {
  SddRoleModels,
  Workpack,
  WorkpackFixMode,
  WorkpackKind,
  WorkpackOrigin,
  WorkpackResolution,
  WorkpackStage,
  WorkpackTrack,
} from '../types';
import { humanText, stripSelfProof, unwrapBackticksSafe } from './copy';
import { isEn, tx } from '../i18n/locale';

export const STAGE_ORDER: Array<Exclude<WorkpackStage, 'done'>> = ['assess', 'spec', 'build', 'verify'];

export const STAGE_LABEL: Record<WorkpackStage, string> = {
  get assess() { return tx('影响评估', 'Impact Assessment'); },
  get spec() { return tx('规格设计', 'Spec Design'); },
  get build() { return tx('测试与施工', 'Test & Build'); },
  get verify() { return tx('固化验收', 'Harden & Verify'); },
  get done() { return tx('已完成', 'Done'); },
};

export const KIND_LABEL: Record<WorkpackKind, string> = {
  get feature() { return tx('新功能', 'Feature'); },
  get fix() { return tx('偏差修复', 'Bug / Drift Fix'); },
  get harden() { return tx('模块硬化', 'Hardening'); },
  get tune() { return tx('性能调优', 'Tuning'); },
  get refactor() { return tx('内聚重构', 'Refactor'); },
};

export const TRACK_LABEL: Record<WorkpackTrack, string> = {
  get standard() { return tx('标准双门禁', 'Standard Dual-Gate'); },
  get escaped() { return tx('漏测单门禁', 'Escaped Single-Gate'); },
  get cohesive() { return tx('内聚快车道', 'Cohesive Fast-Track'); },
  get solidify() { return tx('防线追认', 'Retroactive Solidify'); },
};

export const FIX_MODE_BADGE_LABEL: Record<Exclude<WorkpackFixMode, 'standard'>, string> = {
  get escaped() { return tx('真实场景漏测', 'Escaped Defect'); },
  get 'post-hoc'() { return tx('热修补录', 'Post-Hoc Hotfix'); },
};

export const SINGLE_GATE_ACTION_LABEL = '确认复盘并开工';
export const ESCALATED_SPEC_ACTION_LABEL = '升挡确认规格';
export const RED_BEFORE_GREEN_BLOCKER = '缺少先失败后通过的测试实跑证据';

export const ARCHIVE_RESOLUTION_LABEL: Record<WorkpackResolution, string> = {
  get completed() { return tx('已完成', 'Completed'); },
  get superseded() { return tx('已并入', 'Superseded'); },
  get cancelled() { return tx('已关闭', 'Cancelled'); },
};

export type InspectableStage = Exclude<WorkpackStage, 'done'>;

export interface StructuredDocInline {
  kind: 'text' | 'code';
  text: string;
}

export type StructuredDocBlock =
  | { kind: 'heading'; level: 1 | 2 | 3; inlines: StructuredDocInline[] }
  | { kind: 'list'; ordered: boolean; items: StructuredDocInline[][] }
  | { kind: 'quote'; inlines: StructuredDocInline[] }
  | { kind: 'paragraph'; inlines: StructuredDocInline[] }
  | { kind: 'divider' };

export interface WorkpackDraft {
  title: string;
  kind: WorkpackKind;
  fixMode?: WorkpackFixMode | null;
  origin: WorkpackOrigin;
  /** 按钮文案，如「转为修复工作包」。 */
  actionLabel: string;
}

export interface HumanTriggeredGuard {
  key: string;
  scenario: string;
  reason: string;
}

export function deriveWorkpackTrack(
  wp: Pick<Workpack, 'kind' | 'fixMode' | 'track' | 'escalatedToSpec'>,
): WorkpackTrack {
  if (wp.escalatedToSpec) return 'standard';
  if (
    wp.track === 'standard' ||
    wp.track === 'escaped' ||
    wp.track === 'cohesive' ||
    wp.track === 'solidify'
  ) {
    return wp.track;
  }
  if (wp.kind === 'tune' || wp.kind === 'refactor') return 'cohesive';
  if (wp.kind === 'fix' && wp.fixMode === 'escaped') return 'escaped';
  if (wp.kind === 'harden' || (wp.kind === 'fix' && wp.fixMode === 'post-hoc')) return 'solidify';
  return 'standard';
}

export function isSingleGateWorkpack(wp: Pick<Workpack, 'kind' | 'fixMode'>): boolean {
  return wp.kind === 'fix' && (wp.fixMode === 'escaped' || wp.fixMode === 'post-hoc');
}

export function requiresRedBeforeGreen(wp: Pick<Workpack, 'kind' | 'fixMode'>): boolean {
  return wp.kind === 'feature' || (wp.kind === 'fix' && wp.fixMode !== 'post-hoc');
}

export function missingRedBeforeGreen(wp: Workpack): boolean {
  if (!requiresRedBeforeGreen(wp)) return false;
  const greenCount = (wp.evidence?.green || []).length;
  if (greenCount === 0) return false;
  if (wp.evidence?.redBeforeGreen !== undefined) return wp.evidence.redBeforeGreen === false;
  return (wp.evidence?.red || []).length === 0;
}

export function triggeredGuardsOf(wp: Workpack): HumanTriggeredGuard[] {
  const greenIds = new Set((wp.evidence?.green || []).map((g) => g.testId));
  const failingSet = wp.evidence?.failingTestIds ? new Set(wp.evidence.failingTestIds) : null;
  const fromRed = (wp.evidence?.red || [])
    .filter((r) => (failingSet ? failingSet.has(r.testId) : !greenIds.has(r.testId)))
    .flatMap((r) => r.triggeredGuards || []);
  const raw = [...(wp.evidence?.triggeredGuards || []), ...fromRed];
  const seen = new Set<string>();
  const out: HumanTriggeredGuard[] = [];
  for (const item of raw) {
    if (!item) continue;
    const scenario = humanText(item.scenario, 80);
    const reason = humanText(item.reason, 100);
    if (!scenario && !reason) continue;
    const dedupKey = `${scenario}::${reason}`;
    if (seen.has(dedupKey)) continue;
    seen.add(dedupKey);
    out.push({
      key: dedupKey,
      scenario: scenario || tx('历史边界场景', 'Historical edge case'),
      reason,
    });
  }
  return out;
}

export function isActiveWorkpack(wp: Workpack): boolean {
  return wp.stage !== 'done';
}

export function effectiveResolution(wp: Pick<Workpack, 'stage' | 'resolution' | 'archived'>): WorkpackResolution | null {
  if (wp.resolution === 'completed' || wp.resolution === 'superseded' || wp.resolution === 'cancelled') {
    return wp.resolution;
  }
  if (wp.stage === 'done' || wp.archived) {
    return 'completed';
  }
  return null;
}

export function blockingWorkpacksOf(wp: Workpack, allWorkpacks: Workpack[]): Workpack[] {
  const blockedIds = wp.relations?.blockedBy || [];
  if (!isActiveWorkpack(wp) || blockedIds.length === 0) return [];
  const byName = new Map(allWorkpacks.map((x) => [x.name, x]));
  return blockedIds
    .map((id) => byName.get(id))
    .filter((target): target is Workpack => Boolean(target && isActiveWorkpack(target)));
}

export function resolvedBlockersOf(wp: Workpack, allWorkpacks: Workpack[]): Workpack[] {
  const blockedIds = wp.relations?.blockedBy || [];
  if (blockedIds.length === 0) return [];
  const byName = new Map(allWorkpacks.map((x) => [x.name, x]));
  return blockedIds
    .map((id) => byName.get(id))
    .filter((target): target is Workpack => Boolean(target && !isActiveWorkpack(target)));
}

export function isBlockedByActiveWorkpack(wp: Workpack, allWorkpacks: Workpack[]): boolean {
  return blockingWorkpacksOf(wp, allWorkpacks).length > 0;
}

export function sortActiveWorkpacks(workpacks: Workpack[]): Workpack[] {
  const active = workpacks.filter(isActiveWorkpack);
  return [...active].sort((a, b) => {
    const aBlocked = isBlockedByActiveWorkpack(a, workpacks) ? 1 : 0;
    const bBlocked = isBlockedByActiveWorkpack(b, workpacks) ? 1 : 0;
    return aBlocked - bBlocked;
  });
}

/** 演进看板单行摘要与任务文本清洗：脱去反引号符号保留词面，清除半截反引号与内部 ACT 编号。 */
export function cleanWorkpackSummary(text?: string | null): string {
  if (!text) return '';
  const withoutAct = text
    .replace(/\bACT-\d+\b/g, '')
    .replace(/[（(][^）)]*内部边界[^）)]*[）)]/g, '')
    .replace(/[（(][\s，、；：,;:.·-]*[）)]/g, '');
  const unwrapped = unwrapBackticksSafe(stripSelfProof(withoutAct));
  return unwrapped
    .replace(/[ \t\u3000]+/g, ' ')
    .replace(/\s*([，。；：、！？,;:!?）)」])/g, '$1')
    .replace(/([（(「])\s+/g, '$1')
    .replace(/([，、；,;])\s*…/g, '…')
    .trim();
}

function parseInlineSpans(line: string): StructuredDocInline[] {
  const safeLine = line.replace(/\bACT-\d+\b/g, '').trim();
  if (!safeLine) return [];
  const out: StructuredDocInline[] = [];
  const re = /`([^`\n]+)`/g;
  let lastIdx = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(safeLine)) !== null) {
    if (m.index > lastIdx) {
      out.push({ kind: 'text', text: safeLine.slice(lastIdx, m.index).replace(/`/g, '') });
    }
    if (m[1].trim()) {
      out.push({ kind: 'code', text: m[1].trim() });
    }
    lastIdx = m.index + m[0].length;
  }
  if (lastIdx < safeLine.length) {
    const rest = unwrapBackticksSafe(safeLine.slice(lastIdx));
    if (rest) out.push({ kind: 'text', text: rest });
  }
  return out;
}

/** 将评估全文或规格全文解析为结构化段落、标题、列表与轻代码胶囊（剥离 HTML 注释与内部 ACT 编号）。 */
export function parseStructuredDoc(markdown?: string | null): StructuredDocBlock[] {
  if (!markdown) return [];
  const cleaned = markdown.replace(/<!--[\s\S]*?-->/g, '').replace(/\r\n/g, '\n');
  const lines = cleaned.split('\n');
  const blocks: StructuredDocBlock[] = [];
  let idx = 0;

  while (idx < lines.length) {
    const raw = lines[idx];
    const trimmed = raw.trim();
    if (!trimmed) {
      idx += 1;
      continue;
    }
    if (/^[-*_]{3,}$/.test(trimmed)) {
      blocks.push({ kind: 'divider' });
      idx += 1;
      continue;
    }
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const level = Math.min(3, headingMatch[1].length) as 1 | 2 | 3;
      const inlines = parseInlineSpans(headingMatch[2]);
      if (inlines.length > 0) {
        blocks.push({ kind: 'heading', level, inlines });
      }
      idx += 1;
      continue;
    }
    if (trimmed.startsWith('>')) {
      const quoteLines: string[] = [];
      while (idx < lines.length && lines[idx].trim().startsWith('>')) {
        quoteLines.push(lines[idx].trim().replace(/^>\s?/, ''));
        idx += 1;
      }
      const inlines = parseInlineSpans(quoteLines.filter(Boolean).join(' · '));
      if (inlines.length > 0) {
        blocks.push({ kind: 'quote', inlines });
      }
      continue;
    }
    const bulletMatch = trimmed.match(/^[-*+]\s+(?:\[[ xX]\]\s+)?(.+)$/);
    const orderedMatch = !bulletMatch ? trimmed.match(/^\d+[.)]\s+(.+)$/) : null;
    if (bulletMatch || orderedMatch) {
      const ordered = Boolean(orderedMatch);
      const items: StructuredDocInline[][] = [];
      while (idx < lines.length) {
        const cur = lines[idx].trim();
        const m = ordered
          ? cur.match(/^\d+[.)]\s+(.+)$/)
          : cur.match(/^[-*+]\s+(?:\[[ xX]\]\s+)?(.+)$/);
        if (!m) break;
        const itemText = m[1].replace(/\*\*(.+?)\*\*/g, '$1');
        const spans = parseInlineSpans(itemText);
        if (spans.length > 0) items.push(spans);
        idx += 1;
      }
      if (items.length > 0) {
        blocks.push({ kind: 'list', ordered, items });
      }
      continue;
    }

    const paraLines: string[] = [];
    while (idx < lines.length) {
      const cur = lines[idx].trim();
      if (
        !cur ||
        /^[-*_]{3,}$/.test(cur) ||
        /^#{1,4}\s+/.test(cur) ||
        cur.startsWith('>') ||
        /^[-*+]\s+/.test(cur) ||
        /^\d+[.)]\s+/.test(cur)
      ) {
        break;
      }
      paraLines.push(cur.replace(/\*\*(.+?)\*\*/g, '$1'));
      idx += 1;
    }
    const inlines = parseInlineSpans(paraLines.join(' '));
    if (inlines.length > 0) {
      blocks.push({ kind: 'paragraph', inlines });
    }
  }
  return blocks;
}

export function defaultViewingStage(wp: Workpack): InspectableStage {
  const steps = stageSteps(wp);
  if (wp.stage === 'done') {
    return (steps[steps.length - 1]?.stage as InspectableStage) || 'verify';
  }
  const hit = steps.find((s) => s.stage === wp.stage);
  return (hit?.stage as InspectableStage) || (steps[0]?.stage as InspectableStage) || wp.stage;
}

export function expandScopeCommand(wp: Pick<Workpack, 'name'>): string {
  return tx(
    `/bw workpack ${wp.name} 请在当前工作包原地增补影响范围（严禁新建工作包裂变），修订评估与规格文档后停下等待重新确认门禁`,
    `/bw workpack ${wp.name} Expand impact scope in-place within this workpack (do not fork a new one), update assess & spec docs, then pause for gate re-confirmation.`,
  );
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
      if (wp.fixMode === 'escaped') {
        if (gateState(wp, 'scope') === 'stale' || gateState(wp, 'spec') === 'stale') {
          return tx('漏测复盘已修改，需重新确认', 'Escaped-defect review edited — re-confirmation required');
        }
        if (wp.docs && !wp.docs.assess) return tx('等待撰写漏测复盘', 'Awaiting escaped-defect review');
        return tx('漏测复盘待确认', 'Escaped-defect review pending confirmation');
      }
      if (gateState(wp, 'scope') === 'stale') return tx('影响评估已修改，需重新确认', 'Impact assessment edited — re-confirmation required');
      if (wp.docs && !wp.docs.assess) return tx('等待撰写影响评估', 'Awaiting impact assessment');
      return tx('范围待确认', 'Scope pending confirmation');
    case 'spec':
      if (wp.escalatedToSpec) {
        if (gateState(wp, 'spec') === 'stale') return tx('升挡规格已修改，需重新确认', 'Escalated spec edited — re-confirmation required');
        if (wp.docs && !wp.docs.spec) return tx('已升挡挂起，等待补写接口规格', 'Escalated & paused — awaiting interface spec');
        return tx('已升挡，规格待确认', 'Escalated — spec pending confirmation');
      }
      if (gateState(wp, 'spec') === 'stale') return tx('规格已修改，需重新确认', 'Spec edited — re-confirmation required');
      if (wp.docs && !wp.docs.spec) return tx('等待撰写规格', 'Awaiting spec');
      return tx('规格待确认', 'Spec pending confirmation');
    case 'build': {
      const { tasksDone, tasksTotal } = wp.progress || { tasksDone: 0, tasksTotal: 0 };
      if (wp.boundary?.baselineChanged) return tx('基准已变化，施工已暂停', 'Baseline changed — build paused');
      if (triggeredGuardsOf(wp).length > 0) return tx('实跑触发历史回归防线，请先排查', 'Regression guard triggered — investigate first');
      if (tasksTotal > 0 && tasksDone >= tasksTotal) {
        if ((wp.evidence?.green || []).length === 0) return tx('缺少测试实跑证据', 'Missing passing test run evidence');
        if ((wp.evidence?.failingTestIds || []).length > 0) return tx('有测试最近一次实跑未通过', 'Some tests failed on the latest run');
        if (missingRedBeforeGreen(wp)) return tx(RED_BEFORE_GREEN_BLOCKER, 'Missing Red-before-Green test run evidence');
      }
      return tasksTotal > 0
        ? tx(`任务 ${tasksDone}/${tasksTotal}`, `Tasks ${tasksDone}/${tasksTotal}`)
        : tx('等待拆解测试与任务', 'Awaiting test & task breakdown');
    }
    case 'verify':
      if (wp.resultDiff?.hasRegression) return tx('快照出现回退，暂不归档', 'Snapshot regression detected — archive blocked');
      if (wp.evidence?.regression === 'failed') return tx('最小回归未通过', 'Minimal regression failed');
      if (wp.blindAudit?.required && wp.blindAudit.status === 'blocked') return tx('独立盲审阻断，待补测修复', 'Blind audit blocked — fixes required');
      if (wp.blindAudit?.required && wp.blindAudit.status !== 'passed') return tx('等待独立盲审核验', 'Awaiting independent blind audit');
      return tx('等待固化验收', 'Awaiting final verification');
    case 'done':
    default:
      return tx('已归档', 'Archived');
  }
}

/** 门禁按钮：只在当前阶段且前置满足时可确认。 */
export function confirmableGate(wp: Workpack): 'scope' | 'spec' | null {
  if (wp.stage === 'assess' && (!wp.docs || wp.docs.assess)) {
    if (gateState(wp, 'scope') !== 'confirmed') return 'scope';
    if (isSingleGateWorkpack(wp) && gateState(wp, 'spec') !== 'confirmed') return 'scope';
  }
  if (
    wp.stage === 'spec' &&
    (gateState(wp, 'scope') === 'confirmed' || Boolean(wp.escalatedToSpec)) &&
    (!wp.docs || wp.docs.spec) &&
    gateState(wp, 'spec') !== 'confirmed'
  ) {
    return 'spec';
  }
  return null;
}

export const GATE_ACTION_LABEL: Record<'scope' | 'spec', string> = {
  get scope() { return tx('确认范围', 'Confirm Scope'); },
  get spec() { return tx('确认规格', 'Confirm Spec'); },
};

export function gateActionLabel(
  wp: Pick<Workpack, 'kind' | 'fixMode' | 'escalatedToSpec'>,
  gate: 'scope' | 'spec',
): string {
  if (gate === 'scope' && isSingleGateWorkpack(wp)) return tx(SINGLE_GATE_ACTION_LABEL, 'Confirm Review & Start');
  if (gate === 'spec' && wp.escalatedToSpec) return tx(ESCALATED_SPEC_ACTION_LABEL, 'Confirm Escalated Spec');
  return GATE_ACTION_LABEL[gate];
}

function trackStepDefs(wp: Workpack): Array<{ stage: Exclude<WorkpackStage, 'done'>; label: string }> {
  const track = deriveWorkpackTrack(wp);
  if (track === 'escaped') {
    return [
      { stage: 'assess', label: tx('漏测复盘', 'Defect Review') },
      { stage: 'build', label: tx('复现与修复', 'Repro & Fix') },
      { stage: 'verify', label: tx('防线入账', 'Lock Guard') },
    ];
  }
  if (track === 'cohesive') {
    return [
      { stage: 'build', label: tx('受控自动演进', 'Bounded Evolution') },
      { stage: 'verify', label: tx('净度与回归核验', 'Hygiene & Regression') },
    ];
  }
  if ((wp.kind === 'tune' || wp.kind === 'refactor') && wp.escalatedToSpec) {
    return [
      { stage: 'spec', label: tx('升挡规格确认', 'Escalated Spec') },
      { stage: 'build', label: tx('受控自动演进', 'Bounded Evolution') },
      { stage: 'verify', label: tx('净度与回归核验', 'Hygiene & Regression') },
    ];
  }
  if (track === 'solidify') {
    if (wp.kind === 'fix' && wp.fixMode === 'post-hoc') {
      return [
        { stage: 'assess', label: tx('热修说明', 'Hotfix Summary') },
        { stage: 'build', label: tx('补测与入账', 'Backfill Tests') },
        { stage: 'verify', label: tx('防线入账', 'Lock Guard') },
      ];
    }
    if (wp.stage === 'spec' || wp.docs?.spec || wp.gates?.spec) {
      return [
        { stage: 'assess', label: tx('硬化评估', 'Hardening Assess') },
        { stage: 'spec', label: tx('防线规格', 'Guard Spec') },
        { stage: 'build', label: tx('强断言补测', 'Strong Tests') },
        { stage: 'verify', label: tx('防线固化', 'Lock Guards') },
      ];
    }
    return [
      { stage: 'assess', label: tx('硬化评估', 'Hardening Assess') },
      { stage: 'build', label: tx('强断言补测', 'Strong Tests') },
      { stage: 'verify', label: tx('防线固化', 'Lock Guards') },
    ];
  }
  return STAGE_ORDER.map((stage) => ({ stage, label: STAGE_LABEL[stage] }));
}

/** 阶段进度条：按工作包所属演进轨道生成真实 2–4 步，不渲染跳过的空壳阶段。 */
export function stageSteps(
  wp: Workpack,
): Array<{ stage: WorkpackStage; label: string; state: 'done' | 'current' | 'todo' }> {
  const defs = trackStepDefs(wp);
  const rawIdx = wp.stage === 'done' ? defs.length : defs.findIndex((d) => d.stage === wp.stage);
  const idx = rawIdx >= 0 ? rawIdx : 0;
  return defs.map((def, i) => ({
    stage: def.stage,
    label: def.label,
    state: i < idx ? 'done' : i === idx ? 'current' : 'todo',
  }));
}

export function evidenceText(wp: Workpack): string {
  const red = (wp.evidence?.red || []).length;
  const green = (wp.evidence?.green || []).length;
  if (red === 0 && green === 0) return tx('尚无测试实跑记录', 'No test runs recorded yet');
  if (!requiresRedBeforeGreen(wp) && red === 0) {
    return isEn()
      ? `${green} passing test ${green === 1 ? 'run' : 'runs'}`
      : `通过 ${green} 次实跑测试`;
  }
  return isEn()
    ? `${red} red → ${green} green runs`
    : `先失败 ${red} 次 · 后通过 ${green} 次`;
}

export function continueCommand(name: string): string {
  return `/bw workpack ${name}`;
}

function shellQuote(text: string): string {
  return `"${text.replace(/(["\\$`])/g, '\\$1')}"`;
}

/** 离线只读快照中提供的可复制创建命令。 */
export function offlineCreateCommand(
  draft: Pick<WorkpackDraft, 'title' | 'kind' | 'origin'> & {
    fixMode?: WorkpackFixMode | null;
    painPoint?: string;
    blockedBy?: string[];
    supersedes?: string[];
    archiveSuperseded?: boolean;
  },
): string {
  const parts = ['bw workpack new', `--title ${shellQuote(draft.title)}`, `--kind ${draft.kind}`];
  if (draft.kind === 'fix' && draft.fixMode === 'escaped') parts.push('--escaped');
  else if (draft.kind === 'fix' && draft.fixMode === 'post-hoc') parts.push('--post-hoc');
  (draft.origin?.moduleIds || []).forEach((m) => parts.push(`--module ${m}`));
  if (draft.origin?.summary) parts.push(`--summary ${shellQuote(draft.origin.summary)}`);
  if (draft.painPoint?.trim()) parts.push(`--pain-point ${shellQuote(draft.painPoint.trim())}`);
  (draft.blockedBy || []).forEach((b) => parts.push(`--blocked-by ${b}`));
  (draft.supersedes || []).forEach((s) => parts.push(`--supersedes ${s}`));
  if (draft.archiveSuperseded && (draft.supersedes || []).length > 0) {
    parts.push('--archive-superseded');
  }
  return parts.join(' ');
}

export function offlineConfirmCommand(name: string, gate: 'scope' | 'spec'): string {
  return `bw workpack confirm ${name} --gate ${gate}`;
}

export function offlineContextCommand(
  name: string,
  opts: { painPoint?: string; blockedBy?: string[] },
): string {
  const parts = [`bw workpack context ${name}`];
  if (opts.painPoint?.trim()) parts.push(`--pain-point ${shellQuote(opts.painPoint.trim())}`);
  (opts.blockedBy || []).forEach((b) => parts.push(`--blocked-by ${b}`));
  return parts.join(' ');
}

export function offlineArchiveCommand(
  name: string,
  opts: { resolution: 'superseded' | 'cancelled'; supersededBy?: string; reason?: string },
): string {
  const parts = [`bw workpack archive ${name}`];
  if (opts.resolution === 'superseded' && opts.supersededBy) {
    parts.push(`--into ${opts.supersededBy}`);
  } else {
    parts.push('--cancel');
  }
  if (opts.reason?.trim()) {
    parts.push(`--reason ${shellQuote(opts.reason.trim())}`);
  }
  return parts.join(' ');
}

export function offlineSddConfigCommand(opts: {
  adapter?: 'openspec' | 'builtin';
  root?: string;
  autoSyncOpenspec?: boolean;
  syncOpenspec?: boolean;
  syncGuidance?: boolean;
  roleModels?: SddRoleModels;
}): string {
  const parts = ['bw workpack config'];
  if (opts.adapter) parts.push(`--adapter ${opts.adapter}`);
  if (opts.root?.trim()) parts.push(`--root ${shellQuote(opts.root.trim())}`);
  if (typeof opts.autoSyncOpenspec === 'boolean') {
    parts.push(opts.autoSyncOpenspec ? '--auto-sync-openspec' : '--no-auto-sync-openspec');
  }
  if (opts.syncOpenspec) parts.push('--sync-openspec');
  if (opts.syncGuidance) parts.push('--sync-guidance');
  if (opts.roleModels?.architect) parts.push(`--architect-model ${opts.roleModels.architect}`);
  if (opts.roleModels?.executor) parts.push(`--executor-model ${opts.roleModels.executor}`);
  if (opts.roleModels?.auditor) parts.push(`--auditor-model ${opts.roleModels.auditor}`);
  return parts.join(' ');
}
