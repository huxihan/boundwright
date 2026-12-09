/**
 * 全景蓝图图文导读与四环设计脉络表达层（纯函数）。
 *
 * 只消费后端 `understanding.rationale` 确定性投影：
 * - 所有展示文字经 `copy` 层清洗（剔除源码位置、内部编号、契约枚举与自证套话，每环截取一句话）；
 * - 源码与文档路径只保留在用户主动展开的明细结构中，绝不拼入默认展示文案；
 * - 旧快照缺 `understanding.rationale` 时退化为「尚未建立设计脉络」提示与补全入口，不编造文字。
 */
import type {
  IrRationaleProjection,
  ModuleRationaleProjection,
  RationaleLayer,
  RationaleSourceKind,
  RationaleStatus,
  StatechartIR,
  WorkbenchPayload,
  Workpack,
} from '../types';
import { cleanModuleName } from '../i18n/humanize';
import { isEn, tx } from '../i18n/locale';
import { humanText } from './copy';
import { moduleHardening, type HardeningInfo } from './hardening';

export const RATIONALE_STATUS_LABEL: Record<RationaleStatus, string> = {
  get confirmed() { return tx('已确认', 'Confirmed'); },
  get inferred() { return tx('推测脉络 · 待确认', 'Inferred · Pending confirmation'); },
  get conflict() { return tx('文档与代码冲突 · 待确认', 'Docs vs. code conflict · Pending'); },
  get pending() { return tx('待确认', 'Pending confirmation'); },
  get missing() { return tx('缺失', 'Missing'); },
};

export const RATIONALE_SOURCE_LABEL: Record<RationaleSourceKind, string> = {
  get doc() { return tx('仓库文档', 'Repo docs'); },
  get comment() { return tx('源码标注', 'Code comments'); },
  get code() { return tx('代码观察', 'Code inspection'); },
  get owner() { return tx('负责人说明', 'Owner confirmation'); },
  get inference() { return tx('AI 推演', 'AI inference'); },
};

export const MISSING_RATIONALE_PROMPT = '尚未建立设计脉络';

export function formatClarifyCommand(moduleIds?: string[]): string {
  const clean = (moduleIds || []).map((m) => m.trim()).filter(Boolean);
  return clean.length > 0 ? `/bw clarify ${clean.join(' ')}` : '/bw clarify';
}

export interface GuideLayerView {
  targetId: string | null;
  status: RationaleStatus;
  statusLabel: string;
  isPending: boolean;
  statement: string;
  basis: string;
  missingReason: string;
  sourceLabels: string[];
  confirmedBy: string | null;
  conflict: {
    doc: string;
    code: string;
    docPaths: string[];
    codePaths: string[];
  } | null;
  /** 仅在用户主动展开依据时展示的仓库路径。 */
  evidencePaths: string[];
  canOneClickConfirm: boolean;
  canAlignWithAi: boolean;
  alignActionLabel: string;
}

export interface GuidePendingBanner {
  pendingCount: number;
  conflictCount: number;
  inferredCount: number;
  text: string;
  actionLabel: string;
  shortCommand: string;
}

export interface GuideStageView {
  id: string;
  index: number;
  name: string;
  summary: string;
  moduleIds: string[];
  moduleNames: string[];
}

export interface GuideNeighborDiagram {
  upstreamNames: string[];
  upstreamOverflow: number;
  allUpstreamNames?: string[];
  selfName: string;
  downstreamNames: string[];
  downstreamOverflow: number;
  allDownstreamNames?: string[];
}

export interface GuideSelfCheckDetails {
  residues: Array<{ name: string; paths: string[] }>;
  staleDocs: Array<{ statement: string; reason: string; paths: string[] }>;
  designDrift: Array<{ reason: string }>;
}

export interface GuideModuleCardView {
  moduleId: string;
  moduleName: string;
  hardening: HardeningInfo;
  neighbors: GuideNeighborDiagram;
  whatItSolves: GuideLayerView;
  whyDesigned: GuideLayerView;
  whyRingLabel: string;
  selfCheckPrompt: string | null;
  selfCheckDetails: GuideSelfCheckDetails;
  clarifyCommand: string;
}

export interface PanoramaGuideView {
  hasRationale: boolean;
  emptyPrompt: string;
  clarifyCommand: string;
  pendingBanner: GuidePendingBanner | null;
  headline: string;
  problem: GuideLayerView | null;
  approach: GuideLayerView | null;
  projectDesign: GuideLayerView | null;
  stageSource: IrRationaleProjection['project']['stageSource'];
  stages: GuideStageView[];
  cards: GuideModuleCardView[];
}

export interface ModuleStripRingView {
  key: 'requirement' | 'solution' | 'design';
  title: string;
  layer: GuideLayerView;
}

export interface ModuleImplementationRingView {
  title: string;
  statusTone: 'ok' | 'warning' | 'drift';
  statusLabel: string;
  summary: string;
  selfCheckPrompt: string | null;
  details: GuideSelfCheckDetails;
}

export interface ModuleRationaleStripView {
  moduleId: string;
  moduleName: string;
  hasRationale: boolean;
  emptyPrompt: string;
  clarifyCommand: string;
  rings: ModuleStripRingView[];
  implementation: ModuleImplementationRingView | null;
}

export interface GuideFocusHighlight {
  moduleIds: Set<string>;
  boundaryIds: Set<string>;
}

export type GuideFocusTarget =
  | { kind: 'module'; moduleId: string }
  | { kind: 'stage'; stageId: string; moduleIds: string[] };

export function toGuideLayerView(layer: RationaleLayer): GuideLayerView {
  const status = layer.status;
  const isPending = status === 'inferred' || status === 'conflict' || status === 'pending';
  const sourceLabels = Array.from(
    new Set((layer.sourceKinds || []).map((k) => RATIONALE_SOURCE_LABEL[k]).filter(Boolean)),
  );
  const statement = status === 'missing' ? '' : humanText(layer.statement, 240);
  const basis = humanText(layer.basis, 200);
  const missingReason =
    status === 'missing'
      ? humanText(layer.missingReason, 200) || tx('尚未补充该环脉络', 'This rationale link has not been documented yet.')
      : '';
  const conflict =
    status === 'conflict' && layer.conflict
      ? {
          doc: humanText(layer.conflict.doc, 200),
          code: humanText(layer.conflict.code, 200),
          docPaths: [...(layer.conflict.docPaths || [])],
          codePaths: [...(layer.conflict.codePaths || [])],
        }
      : null;

  const canOneClickConfirm =
    Boolean(layer.targetId) && (status === 'inferred' || status === 'pending');
  const canAlignWithAi = isPending || status === 'missing';
  const alignActionLabel = status === 'missing'
    ? tx('补全脉络', 'Complete rationale')
    : tx('与 AI 对齐', 'Align with AI');

  let confirmedBy: string | null = null;
  if (status === 'confirmed' && layer.confirmation?.actor) {
    const actor = humanText(layer.confirmation.actor, 24);
    const day = (layer.confirmation.date || '').slice(0, 10);
    confirmedBy = actor ? (day ? `${actor} · ${day}` : actor) : null;
  }

  return {
    targetId: layer.targetId || null,
    status,
    statusLabel: RATIONALE_STATUS_LABEL[status],
    isPending,
    statement,
    basis,
    missingReason,
    sourceLabels,
    confirmedBy,
    conflict,
    evidencePaths: [...(layer.paths || [])],
    canOneClickConfirm,
    canAlignWithAi,
    alignActionLabel,
  };
}

function buildSelfCheck(mod: ModuleRationaleProjection): {
  prompt: string | null;
  details: GuideSelfCheckDetails;
} {
  const impl = mod.implementation;
  const parts: string[] = [];
  if (impl.residues.length > 0) {
    parts.push(
      isEn()
        ? `${impl.residues.length} legacy ${impl.residues.length === 1 ? 'residue' : 'residues'} to clean up`
        : `${impl.residues.length} 处旧方案残留待清理`,
    );
  }
  if (impl.staleDocs.length > 0) {
    parts.push(
      isEn()
        ? `${impl.staleDocs.length} stale ${impl.staleDocs.length === 1 ? 'doc' : 'docs'}`
        : `${impl.staleDocs.length} 份过期文档`,
    );
  }
  if (impl.designDrift.length > 0) {
    parts.push(
      isEn()
        ? `${impl.designDrift.length} design ${impl.designDrift.length === 1 ? 'drift' : 'drifts'}`
        : `${impl.designDrift.length} 处偏离已确认设计`,
    );
  }
  return {
    prompt: parts.length > 0 ? parts.join(' · ') : null,
    details: {
      residues: impl.residues.map((r) => ({
        name: humanText(r.name, 36) || tx('待清理代码', 'Code to clean up'),
        paths: [...(r.paths || [])],
      })),
      staleDocs: impl.staleDocs.map((d) => ({
        statement: humanText(d.statement, 56),
        reason: humanText(d.reason, 56),
        paths: [...(d.paths || [])],
      })),
      designDrift: impl.designDrift.map((d) => ({
        reason: humanText(d.reason, 64) || tx('现存实现与已确认设计不一致', 'Current implementation diverges from confirmed design.'),
      })),
    },
  };
}

function computeModuleNeighbors(ir: StatechartIR, moduleId: string): GuideNeighborDiagram {
  const nameById = new Map(ir.modules.map((m) => [m.id, cleanModuleName(m)]));
  const upIds: string[] = [];
  const downIds: string[] = [];
  for (const b of ir.boundaries) {
    if (b.relationKind !== 'handoff') continue;
    const froms = b.fromModuleIds || [];
    const tos = b.toModuleIds || [];
    if (tos.includes(moduleId)) {
      for (const f of froms) {
        if (f && f !== moduleId && nameById.has(f) && !upIds.includes(f)) upIds.push(f);
      }
    }
    if (froms.includes(moduleId)) {
      for (const t of tos) {
        if (t && t !== moduleId && nameById.has(t) && !downIds.includes(t)) downIds.push(t);
      }
    }
  }
  const MAX_SIDE = 3;
  const allUpstreamNames = upIds.map((id) => nameById.get(id) || id);
  const allDownstreamNames = downIds.map((id) => nameById.get(id) || id);
  return {
    upstreamNames: allUpstreamNames.slice(0, MAX_SIDE),
    upstreamOverflow: Math.max(0, allUpstreamNames.length - MAX_SIDE),
    allUpstreamNames,
    selfName: nameById.get(moduleId) || moduleId,
    downstreamNames: allDownstreamNames.slice(0, MAX_SIDE),
    downstreamOverflow: Math.max(0, allDownstreamNames.length - MAX_SIDE),
    allDownstreamNames,
  };
}

export function buildCleanupWorkpackTitle(
  moduleName: string,
  details?: Pick<GuideSelfCheckDetails, 'residues' | 'staleDocs'> | null,
): string {
  const hasStale = Boolean(details && details.staleDocs.length > 0);
  const hasResidue = Boolean(details && details.residues.length > 0);
  if (hasStale && hasResidue) {
    return tx(`清理「${moduleName}」过期文档与旧方案残留`, `Clean up stale docs and legacy residue in "${moduleName}"`);
  }
  if (hasStale) {
    return tx(`清理「${moduleName}」过期文档`, `Clean up stale docs in "${moduleName}"`);
  }
  if (hasResidue) {
    return tx(`清理「${moduleName}」旧方案残留`, `Clean up legacy residue in "${moduleName}"`);
  }
  return tx(`清理「${moduleName}」过期文档与旧方案残留`, `Clean up stale docs and legacy residue in "${moduleName}"`);
}

export function findActiveCleanupWorkpack(
  workpacks: Workpack[] | null | undefined,
  moduleId: string,
): Workpack | null {
  if (!workpacks || workpacks.length === 0) return null;
  for (const wp of workpacks) {
    if (wp.stage === 'done') continue;
    const mods = new Set([...(wp.origin?.moduleIds || []), ...(wp.impactModuleIds || [])]);
    if (!mods.has(moduleId)) continue;
    if (
      wp.kind === 'fix' &&
      (wp.title.startsWith('清理') ||
        wp.title.startsWith('Clean up') ||
        /过期文档|旧方案残留|stale doc|legacy residue/i.test(wp.origin?.summary || ''))
    ) {
      return wp;
    }
  }
  return null;
}

function chooseCardWhyLayer(mod: ModuleRationaleProjection): {
  layer: GuideLayerView;
  label: string;
} {
  const sol = toGuideLayerView(mod.solution);
  const des = toGuideLayerView(mod.design);
  const designLabel = tx('设计', 'Design');
  const approachLabel = tx('方案', 'Approach');
  // 优先展示有冲突或推测待确认的一环，使负责人直接在卡片上看到待确认入口
  if (des.status === 'conflict') return { layer: des, label: designLabel };
  if (sol.status === 'conflict') return { layer: sol, label: approachLabel };
  if (des.isPending) return { layer: des, label: designLabel };
  if (sol.isPending) return { layer: sol, label: approachLabel };
  if (des.status !== 'missing') return { layer: des, label: designLabel };
  if (sol.status !== 'missing') return { layer: sol, label: approachLabel };
  return { layer: des, label: designLabel };
}

export function buildPanoramaGuide(
  ir: StatechartIR,
  workbench?: WorkbenchPayload | null,
): PanoramaGuideView {
  const rat = ir.understanding?.rationale;
  if (!rat) {
    return {
      hasRationale: false,
      emptyPrompt: tx(MISSING_RATIONALE_PROMPT, 'Design rationale not yet established'),
      clarifyCommand: formatClarifyCommand(),
      pendingBanner: null,
      headline: '',
      problem: null,
      approach: null,
      projectDesign: null,
      stageSource: 'none',
      stages: [],
      cards: [],
    };
  }

  const nameById = new Map(ir.modules.map((m) => [m.id, cleanModuleName(m)]));
  const problem = toGuideLayerView(rat.project.problem);
  const approach = toGuideLayerView(rat.project.approach);
  const projectDesign = toGuideLayerView(rat.project.design);

  const headlineParts = [problem.statement, approach.statement].filter(Boolean);
  const headline =
    headlineParts.join(' ') ||
    humanText(ir.understanding?.projectGoal?.statement, 68) ||
    humanText(ir.scope, 68);

  const { pendingCount, conflictCount, inferredCount } = rat.summary;
  const pendingBanner: GuidePendingBanner | null =
    pendingCount > 0
      ? {
          pendingCount,
          conflictCount,
          inferredCount,
          text: isEn()
            ? conflictCount > 0
              ? `${pendingCount} design rationale ${pendingCount === 1 ? 'item' : 'items'} pending confirmation (${conflictCount} docs vs. code ${conflictCount === 1 ? 'conflict' : 'conflicts'})`
              : `${pendingCount} design rationale ${pendingCount === 1 ? 'item' : 'items'} pending confirmation`
            : conflictCount > 0
              ? `${pendingCount} 处设计脉络待确认（含 ${conflictCount} 处文档与代码冲突）`
              : `${pendingCount} 处设计脉络待确认`,
          actionLabel: tx('交由 AI 集中对齐', 'Align all with AI'),
          shortCommand: formatClarifyCommand(),
        }
      : null;

  const rawStages = rat.project.stages || [];
  const stageJoinSep = tx('、', ', ');
  const stages: GuideStageView[] =
    rawStages.length > 0
      ? rawStages.map((s, idx) => ({
          id: `stage-${idx + 1}`,
          index: idx + 1,
          name: humanText(s.name, 80) || s.moduleIds.map((id) => nameById.get(id) || id).join(stageJoinSep),
          summary: rat.project.stageSource === 'stages' ? humanText(s.summary, 240) : '',
          moduleIds: s.moduleIds.filter((id) => nameById.has(id)),
          moduleNames: s.moduleIds.map((id) => nameById.get(id)).filter((x): x is string => Boolean(x)),
        }))
      : ir.modules.map((m, idx) => ({
          id: `stage-mod-${m.id}`,
          index: idx + 1,
          name: cleanModuleName(m),
          summary: '',
          moduleIds: [m.id],
          moduleNames: [cleanModuleName(m)],
        }));

  // 按主干阶段出现顺序排列模块卡片，未出现在阶段中的模块保持原顺序追加
  const orderedIds: string[] = [];
  for (const st of stages) {
    for (const mid of st.moduleIds) {
      if (nameById.has(mid) && !orderedIds.includes(mid)) orderedIds.push(mid);
    }
  }
  for (const m of ir.modules) {
    if (!orderedIds.includes(m.id)) orderedIds.push(m.id);
  }

  const modRatById = new Map(rat.modules.map((m) => [m.moduleId, m]));
  const cards: GuideModuleCardView[] = [];
  for (const mid of orderedIds) {
    const modRat = modRatById.get(mid);
    if (!modRat) continue;
    const whatItSolves = toGuideLayerView(modRat.requirement);
    const chosenWhy = chooseCardWhyLayer(modRat);
    const selfCheck = buildSelfCheck(modRat);
    cards.push({
      moduleId: mid,
      moduleName: nameById.get(mid) || humanText(modRat.moduleName, 24) || mid,
      hardening: moduleHardening(ir, mid, workbench),
      neighbors: computeModuleNeighbors(ir, mid),
      whatItSolves,
      whyDesigned: chosenWhy.layer,
      whyRingLabel: chosenWhy.label,
      selfCheckPrompt: selfCheck.prompt,
      selfCheckDetails: selfCheck.details,
      clarifyCommand: formatClarifyCommand([mid]),
    });
  }

  return {
    hasRationale: true,
    emptyPrompt: '',
    clarifyCommand: formatClarifyCommand(),
    pendingBanner,
    headline,
    problem,
    approach,
    projectDesign,
    stageSource: rat.project.stageSource,
    stages,
    cards,
  };
}

export function buildModuleRationaleStrip(
  ir: StatechartIR,
  moduleId: string,
): ModuleRationaleStripView {
  const irMod = ir.modules.find((m) => m.id === moduleId);
  const moduleName = irMod ? cleanModuleName(irMod) : moduleId;
  const rat = ir.understanding?.rationale;
  const modRat = rat?.modules.find((m) => m.moduleId === moduleId);
  if (!rat || !modRat) {
    return {
      moduleId,
      moduleName,
      hasRationale: false,
      emptyPrompt: tx(MISSING_RATIONALE_PROMPT, 'Design rationale not yet established'),
      clarifyCommand: formatClarifyCommand([moduleId]),
      rings: [],
      implementation: null,
    };
  }

  const rings: ModuleStripRingView[] = [
    { key: 'requirement', title: tx('需求：解决什么', 'Requirement: What it solves'), layer: toGuideLayerView(modRat.requirement) },
    { key: 'solution', title: tx('方案：核心思路', 'Approach: Core strategy'), layer: toGuideLayerView(modRat.solution) },
    { key: 'design', title: tx('设计：关键约束', 'Design: Key constraints'), layer: toGuideLayerView(modRat.design) },
  ];

  const impl = modRat.implementation;
  const selfCheck = buildSelfCheck(modRat);
  const baseUnitText =
    impl.unitCount > 0
      ? tx(`已承接 ${impl.alignedCount}/${impl.unitCount} 处实现`, `${impl.alignedCount}/${impl.unitCount} code units aligned`)
      : tx('暂未关联代码实现', 'No code units linked yet');
  const summary = selfCheck.prompt ? `${baseUnitText} · ${selfCheck.prompt}` : baseUnitText;
  const statusTone: ModuleImplementationRingView['statusTone'] =
    impl.designDrift.length > 0
      ? 'drift'
      : impl.residues.length > 0 || impl.staleDocs.length > 0
        ? 'warning'
        : 'ok';
  const statusLabel =
    impl.designDrift.length > 0
      ? tx('存在设计偏离', 'Design drift')
      : impl.residues.length > 0 || impl.staleDocs.length > 0
        ? tx('含待清理项', 'Cleanup needed')
        : impl.unitCount > 0
          ? tx('已承接', 'Aligned')
          : tx('待关联', 'Unlinked');

  return {
    moduleId,
    moduleName,
    hasRationale: true,
    emptyPrompt: '',
    clarifyCommand: formatClarifyCommand([moduleId]),
    rings,
    implementation: {
      title: tx('实现与自查', 'Implementation & Self-Check'),
      statusTone,
      statusLabel,
      summary,
      selfCheckPrompt: selfCheck.prompt,
      details: selfCheck.details,
    },
  };
}

/** 计算导读悬停卡片或点击阶段时的瞬时高亮集合（独立于影响点高亮，不改任何计数）。 */
export function computeGuideFocus(
  ir: StatechartIR,
  target: GuideFocusTarget | null,
): GuideFocusHighlight | null {
  if (!target) return null;
  if (target.kind === 'module') {
    const mid = target.moduleId;
    const moduleIds = new Set<string>([mid]);
    const boundaryIds = new Set<string>();
    for (const b of ir.boundaries) {
      const endpoints = Array.from(
        new Set([...(b.moduleIds || []), ...(b.fromModuleIds || []), ...(b.toModuleIds || [])]),
      );
      if (endpoints.includes(mid)) {
        boundaryIds.add(b.id);
        endpoints.forEach((id) => moduleIds.add(id));
      }
    }
    return { moduleIds, boundaryIds };
  }

  const moduleIds = new Set<string>(target.moduleIds);
  const boundaryIds = new Set<string>();
  for (const b of ir.boundaries) {
    const endpoints = Array.from(
      new Set([...(b.moduleIds || []), ...(b.fromModuleIds || []), ...(b.toModuleIds || [])]),
    );
    if (endpoints.length > 0 && endpoints.every((id) => moduleIds.has(id))) {
      boundaryIds.add(b.id);
    }
  }
  return { moduleIds, boundaryIds };
}

/**
 * 解析全景画布的有效高亮集合：当存在用户主动开启的影响点高亮（`systemImpact`）时，
 * 影响点高亮严格优先于导读瞬时联动高亮（`guideFocus`）。
 */
export function resolvePanoramaHighlight(
  systemImpact: { moduleIds: Set<string>; boundaryIds: Set<string> } | null,
  guideFocus: GuideFocusHighlight | null,
): { moduleIds: Set<string>; boundaryIds: Set<string> } | null {
  if (systemImpact) return systemImpact;
  return guideFocus;
}

/** 提取导读视图默认展示（未展开折叠明细前）的全部文案，供单测断言零机器代号与零自证套话。 */
export function guideVisibleTexts(guide: PanoramaGuideView): string[] {
  if (!guide.hasRationale) return [guide.emptyPrompt];
  const out: string[] = [guide.headline];
  if (guide.pendingBanner) out.push(guide.pendingBanner.text);
  for (const st of guide.stages) {
    out.push(st.name);
    if (st.summary) out.push(st.summary);
    out.push(...st.moduleNames);
  }
  const collectLayer = (l: GuideLayerView | null) => {
    if (!l) return;
    out.push(l.statusLabel);
    if (l.statement) out.push(l.statement);
    if (l.missingReason) out.push(l.missingReason);
    if (l.conflict) {
      out.push(l.conflict.doc, l.conflict.code);
    }
  };
  collectLayer(guide.problem);
  collectLayer(guide.approach);
  collectLayer(guide.projectDesign);
  for (const c of guide.cards) {
    out.push(c.moduleName, c.hardening.label);
    out.push(...c.neighbors.upstreamNames, c.neighbors.selfName, ...c.neighbors.downstreamNames);
    collectLayer(c.whatItSolves);
    collectLayer(c.whyDesigned);
    if (c.selfCheckPrompt) out.push(c.selfCheckPrompt);
  }
  return out.filter(Boolean);
}

export function stripVisibleTexts(strip: ModuleRationaleStripView): string[] {
  if (!strip.hasRationale) return [strip.emptyPrompt];
  const out: string[] = [strip.moduleName];
  for (const r of strip.rings) {
    out.push(r.title, r.layer.statusLabel);
    if (r.layer.statement) out.push(r.layer.statement);
    if (r.layer.missingReason) out.push(r.layer.missingReason);
    if (r.layer.conflict) out.push(r.layer.conflict.doc, r.layer.conflict.code);
  }
  if (strip.implementation) {
    out.push(strip.implementation.title, strip.implementation.statusLabel, strip.implementation.summary);
  }
  return out.filter(Boolean);
}

