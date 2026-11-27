import React, { useMemo, useState } from 'react';
import type {
  AlignmentStatus,
  ImplRole,
  IrModule,
  IrUnderstanding,
  OrphanTodo,
  StatechartIR,
  UnderstandingImplementation,
  UnderstandingModuleProjection,
  UnderstandingRequirement,
} from '../types';
import type { RuntimeCapabilities } from '../runtime/types';
import { cleanModuleName } from '../i18n/humanize';

interface UnderstandingViewProps {
  ir: StatechartIR;
  activeModule: IrModule | null;
  engineerMode: boolean;
  capabilities: RuntimeCapabilities;
  submittingClusterId: string | null;
  submittingQuickstart: boolean;
  onSelectModuleScope: (scope: string) => void;
  onJumpToFlowMachine: (moduleId: string, machineId?: string) => void;
  onOpenWorkspaceFile: (relPath: string) => void;
  onClarifyOrphan: (
    todo: OrphanTodo,
    decision: 'adopt' | 'refine' | 'cleanup-planned',
    statement?: string,
  ) => Promise<void>;
  onSubmitQuickstartScope: (focusModuleId: string, peripheralIds: string[]) => Promise<void>;
}

const ALIGNMENT_BADGE: Record<
  AlignmentStatus,
  { label: string; tone: 'aligned' | 'drift' | 'unimplemented' | 'orphan' | 'cleanup' }
> = {
  ALIGNED: { label: '已对齐实现', tone: 'aligned' },
  DRIFT: { label: '实现偏差', tone: 'drift' },
  UNIMPLEMENTED: { label: '待编码落地', tone: 'unimplemented' },
  ORPHAN_IMPL: { label: '无主实现待澄清', tone: 'orphan' },
  CLEANUP_PLANNED: { label: '计划下线清理', tone: 'cleanup' },
};

const REQ_KIND_LABEL: Record<UnderstandingRequirement['kind'], string> = {
  goal: '模块使命',
  scenario: '业务场景',
  rule: '业务规则',
  plan: '规划事项',
};

const ROLE_META: Array<{ role: ImplRole; title: string; subtitle: string }> = [
  { role: 'entrypoint', title: '入口与触发层', subtitle: 'CLI / HTTP / 定时入口' },
  { role: 'domain-core', title: '领域规则核心', subtitle: '状态流转与核心判断' },
  { role: 'persistence-io', title: '持久化与外部 IO', subtitle: '仓储读写与外部网关' },
  { role: 'shared-infra', title: '公共技术底座', subtitle: '跨模块基础原语' },
];

/**
 * 为尚未携带 `ir.understanding` 的历史快照生成确定性前端兜底投影，
 * 确保任意 `3.0` 契约快照打开首屏均能完整呈现「先需求、后实现」。
 */
export function ensureUnderstandingProjection(ir: StatechartIR): IrUnderstanding {
  if (ir.understanding && Array.isArray(ir.understanding.modules)) {
    return ir.understanding;
  }

  const modules: UnderstandingModuleProjection[] = ir.modules.map((m) => {
    const modMachines = ir.stateMachines.filter((sm) => sm.moduleIds.includes(m.id));
    const impls: UnderstandingImplementation[] = m.ownership.owned.map((u, idx) => ({
      id: u.id,
      moduleId: m.id,
      name: u.id,
      role: idx === 0 && m.ownership.owned.length > 1 ? 'entrypoint' : 'domain-core',
      bucket: 'owned',
      paths: u.paths,
      symbols: u.symbols || [],
      summary: `${cleanModuleName(m)} 核心代码单元（${u.paths.join(', ') || u.id}）`,
      callsUnitIds: [],
      dataRefs: [],
      stateMachineIds: modMachines.map((sm) => sm.id),
      transitionIds: [],
      fulfillsRequirementIds: [`goal:${m.id}`],
      alignmentStatus: m.risk.DRIFT > 0 ? 'DRIFT' : 'ALIGNED',
      reasons: [],
      orphanClusterId: null,
    }));

    const reqs: UnderstandingRequirement[] = [
      {
        id: `goal:${m.id}`,
        ref: m.ref,
        moduleId: m.id,
        kind: 'goal',
        title: `${cleanModuleName(m)} · 核心职责`,
        statement: m.purpose,
        steps: [],
        guardsAndExceptions: m.boundary ? [`职责边界：${m.boundary}`] : [],
        stateMachineRefs: modMachines.map((sm) => sm.id),
        transitionRefs: [],
        implementedByUnitIds: impls.map((im) => im.id),
        alignmentStatus: m.risk.DRIFT > 0 ? 'DRIFT' : impls.length > 0 ? 'ALIGNED' : 'UNIMPLEMENTED',
        evidenceRefs: [],
      },
      ...modMachines.map((sm) => ({
        id: `scenario:${sm.id}`,
        ref: sm.ref,
        moduleId: m.id,
        kind: 'scenario' as const,
        title: sm.name,
        statement: `围绕「${sm.name}」的业务阶段推进与前置守卫规则`,
        steps: sm.states.map((s) => s.name),
        guardsAndExceptions: sm.invariants.map(
          (inv) => `进入目标状态「${inv.targetStateId}」须满足必守前置条件`,
        ),
        stateMachineRefs: [sm.id],
        transitionRefs: sm.transitions.map((t) => t.id),
        implementedByUnitIds: impls.map((im) => im.id),
        alignmentStatus: (sm.summary.DRIFT > 0 ? 'DRIFT' : 'ALIGNED') as AlignmentStatus,
        evidenceRefs: [],
      })),
    ];

    return {
      moduleId: m.id,
      moduleName: m.name,
      purpose: m.purpose,
      boundary: m.boundary,
      ready: m.ready,
      hasStateMachine: modMachines.length > 0,
      stateMachineIds: modMachines.map((sm) => sm.id),
      actors: [],
      objects: [],
      requirements: reqs,
      implementations: impls,
      callEdges: [],
      orphanTodos: [],
      summary: {
        requirementCount: reqs.length,
        implementationCount: impls.length,
        alignedCount: reqs.filter((r) => r.alignmentStatus === 'ALIGNED').length,
        driftCount: impls.filter((im) => im.alignmentStatus === 'DRIFT').length,
        unimplementedCount: reqs.filter((r) => r.alignmentStatus === 'UNIMPLEMENTED').length,
        orphanCount: 0,
        cleanupPlannedCount: 0,
      },
    };
  });

  return {
    version: '1.0',
    defaultEntryView: true,
    projectGoal: {
      statement: ir.scope,
      reason: null,
      confirmed: true,
    },
    actors: [],
    modules,
    orphanTodos: [],
    summary: {
      totalRequirements: modules.reduce((s, m) => s + m.summary.requirementCount, 0),
      totalImplementations: modules.reduce((s, m) => s + m.summary.implementationCount, 0),
      orphanUnitCount: 0,
      orphanTodoCount: 0,
      alignedRequirementCount: modules.reduce((s, m) => s + m.summary.alignedCount, 0),
      unimplementedRequirementCount: modules.reduce((s, m) => s + m.summary.unimplementedCount, 0),
    },
  };
}

export function UnderstandingView({
  ir,
  activeModule,
  engineerMode,
  capabilities,
  submittingClusterId,
  submittingQuickstart,
  onSelectModuleScope,
  onJumpToFlowMachine,
  onOpenWorkspaceFile,
  onClarifyOrphan,
  onSubmitQuickstartScope,
}: UnderstandingViewProps) {
  const understanding = useMemo(() => ensureUnderstandingProjection(ir), [ir]);
  const isUninitializedBootstrap = ir.model.modelId === 'uninitialized-bootstrap';

  const [selectedReqId, setSelectedReqId] = useState<string | null>(null);
  const [selectedUnitId, setSelectedUnitId] = useState<string | null>(null);
  const [refineDrafts, setRefineDrafts] = useState<Record<string, string>>({});
  const [activeRefineCluster, setActiveRefineCluster] = useState<string | null>(null);
  const [overflowDrawerOpen, setOverflowDrawerOpen] = useState<boolean>(false);
  const [selectedFocusDir, setSelectedFocusDir] = useState<string>(
    ir.modules[0]?.id || '',
  );
  const [copiedPathToast, setCopiedPathToast] = useState<string>('');

  const scopedProjections = useMemo(() => {
    if (activeModule) {
      return understanding.modules.filter((m) => m.moduleId === activeModule.id);
    }
    const readyList = understanding.modules.filter((m) => m.ready);
    return readyList.length > 0 ? readyList : understanding.modules;
  }, [understanding.modules, activeModule]);

  const scopedOrphanTodos = useMemo(() => {
    if (activeModule) {
      return understanding.orphanTodos.filter((t) => t.moduleId === activeModule.id);
    }
    return understanding.orphanTodos;
  }, [understanding.orphanTodos, activeModule]);

  const pinnedOrphans = useMemo(
    () => scopedOrphanTodos.filter((t) => t.pinned).slice(0, 3),
    [scopedOrphanTodos],
  );
  const overflowOrphans = useMemo(
    () => scopedOrphanTodos.filter((t) => !pinnedOrphans.some((p) => p.clusterId === t.clusterId)),
    [scopedOrphanTodos, pinnedOrphans],
  );

  // 计算需求 <-> 实现双向联动高亮集合
  const { highlightedReqIds, highlightedUnitIds } = useMemo(() => {
    const reqSet = new Set<string>();
    const unitSet = new Set<string>();
    if (selectedReqId) {
      reqSet.add(selectedReqId);
      for (const mp of scopedProjections) {
        const found = mp.requirements.find((r) => r.id === selectedReqId);
        if (found) {
          found.implementedByUnitIds.forEach((uid) => unitSet.add(uid));
        }
      }
    } else if (selectedUnitId) {
      unitSet.add(selectedUnitId);
      for (const mp of scopedProjections) {
        const found = mp.implementations.find((im) => im.id === selectedUnitId);
        if (found) {
          found.fulfillsRequirementIds.forEach((rid) => reqSet.add(rid));
          found.callsUnitIds.forEach((cid) => unitSet.add(cid));
        }
      }
    }
    return { highlightedReqIds: reqSet, highlightedUnitIds: unitSet };
  }, [selectedReqId, selectedUnitId, scopedProjections]);

  const handlePathClick = (e: React.MouseEvent, relPath: string) => {
    e.stopPropagation();
    if (capabilities.canOpenWorkspaceFile) {
      onOpenWorkspaceFile(relPath);
      return;
    }
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      navigator.clipboard.writeText(relPath).catch(() => {});
    }
    setCopiedPathToast(relPath);
    window.setTimeout(() => setCopiedPathToast(''), 1800);
  };

  if (isUninitializedBootstrap) {
    const allModIds = ir.modules.map((m) => m.id);
    const focus = selectedFocusDir || allModIds[0] || '';
    const peripheral = allModIds.filter((id) => id !== focus);

    return (
      <div className="aek-view-stack" id="understanding-view">
        <div className="aek-bootstrap-wizard-card">
          <div className="aek-wizard-head">
            <span className="aek-step-num is-accent">01</span>
            <div>
              <h2>欢迎接入交互式蓝图 · 选择首个极速破冰模块</h2>
              <p className="aek-section-desc">
                当前工作区尚未建立理解快照。无需全量通读仓库：请先勾选 1 个核心业务目录深入建立「需求 ↔ 实现」双向蓝图，其余目录自动划为黑盒保护边界。
              </p>
            </div>
          </div>

          {ir.modules.length > 0 ? (
            <div className="aek-wizard-dir-grid">
              {ir.modules.map((m) => {
                const isPicked = focus === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    className={`aek-wizard-dir-card ${isPicked ? 'is-selected' : ''}`}
                    onClick={() => setSelectedFocusDir(m.id)}
                  >
                    <div className="aek-wizard-dir-top">
                      <strong>{m.name}</strong>
                      <span className={`aek-tier-origin ${isPicked ? 'is-approved' : 'is-rec'}`}>
                        {isPicked ? '本期破冰焦点' : '自动黑盒保护'}
                      </span>
                    </div>
                    <p className="aek-muted-note">{m.purpose}</p>
                  </button>
                );
              })}
            </div>
          ) : (
            <p className="aek-muted-note">当前仓库根目录将作为首个聚焦范围启动极速破冰。</p>
          )}

          <div className="aek-wizard-footer">
            <button
              type="button"
              className="aek-export-btn is-primary"
              disabled={submittingQuickstart}
              onClick={() => onSubmitQuickstartScope(focus || '.', peripheral)}
            >
              {submittingQuickstart ? '正在登记破冰范围…' : '确认聚焦范围并生成破冰意图单'}
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="aek-view-stack" id="understanding-view">
      {/* 顶部项目使命、业务角色与对齐度总览卡 */}
      <section className="aek-mission-banner" aria-label="项目使命与需求对齐总览">
        <div className="aek-mission-main">
          <div className="aek-mission-title-row">
            <svg
              className="aek-mission-icon"
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              aria-hidden="true"
            >
              <path
                d="M4 6h16M4 12h10m-10 6h16"
                stroke="#0f766e"
                strokeWidth="2.2"
                strokeLinecap="round"
              />
              <circle cx="18" cy="12" r="3" stroke="#0f766e" strokeWidth="2" />
            </svg>
            <h2>
              {activeModule
                ? `${cleanModuleName(activeModule)} · 业务需求与代码实现对照`
                : '项目全貌理解 · 先看业务需求，再看代码如何承接'}
            </h2>
          </div>

          <p className="aek-mission-desc">
            {activeModule
              ? `${activeModule.purpose}（职责边界：${activeModule.boundary || '已定界'}）`
              : understanding.projectGoal.statement || ir.scope}
          </p>

          {understanding.actors.length > 0 && (
            <div className="aek-actor-row">
              <span className="aek-actor-kicker">核心参与方：</span>
              {understanding.actors.map((actor) => (
                <span
                  key={actor.id}
                  className="aek-actor-chip"
                  title={actor.description || actor.statement || actor.name}
                >
                  {actor.name}
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="aek-mission-stats">
          <div className="aek-mission-stat">
            <span>已对齐需求</span>
            <strong className="tone-aligned">{understanding.summary.alignedRequirementCount}</strong>
          </div>
          <div className="aek-mission-stat">
            <span>实现单元</span>
            <strong>{understanding.summary.totalImplementations}</strong>
          </div>
          <div className="aek-mission-stat">
            <span>待澄清无主实现</span>
            <strong className={understanding.summary.orphanTodoCount > 0 ? 'tone-orphan' : ''}>
              {understanding.summary.orphanTodoCount}
            </strong>
          </div>
        </div>
      </section>

      {copiedPathToast && (
        <div className="aek-inline-toast" role="status">
          ✓ 已复制源码路径：<code>{copiedPathToast}</code>
        </div>
      )}

      {(selectedReqId || selectedUnitId) && (
        <div className="aek-link-filter-bar">
          <span>
            当前双向锚定高亮：
            <strong>
              {selectedReqId
                ? `需求「${selectedReqId}」及其承接代码单元`
                : `代码单元「${selectedUnitId}」及其支撑的业务需求`}
            </strong>
          </span>
          <button
            type="button"
            className="aek-ghost-btn is-active"
            onClick={() => {
              setSelectedReqId(null);
              setSelectedUnitId(null);
            }}
          >
            清除联动高亮
          </button>
        </div>
      )}

      {/* 存量无主实现（ORPHAN_IMPL）候选推断与三选一澄清区 */}
      {scopedOrphanTodos.length > 0 && (
        <section className="aek-orphan-section" id="orphan-clarify-panel" aria-label="存量无主实现待澄清">
          <div className="aek-subblock-head">
            <div>
              <h3>
                待您拍板：存量无主实现候选意图澄清（{scopedOrphanTodos.length} 项）
              </h3>
              <p className="aek-muted-note">
                系统在源码中发现了尚未挂靠确认需求的存量逻辑，并按调用链归并为基础推断。请直接采纳、一句话修正或标记清理：
              </p>
            </div>
          </div>

          <div className="aek-orphan-grid">
            {[...pinnedOrphans, ...(overflowDrawerOpen ? overflowOrphans : [])].map((todo) => {
              const isRefining = activeRefineCluster === todo.clusterId;
              const draftVal =
                refineDrafts[todo.clusterId] ?? todo.hypothesis.inferredPurpose;
              const busy = submittingClusterId === todo.clusterId;

              return (
                <div
                  key={todo.clusterId}
                  className="aek-orphan-card"
                  data-cluster-id={todo.clusterId}
                >
                  <div className="aek-orphan-card-top">
                    <span className="aek-align-badge tone-orphan">无主实现待澄清</span>
                    <span className="aek-issue-scope-tag">{todo.moduleName}</span>
                    {engineerMode && <code>{todo.clusterId}</code>}
                  </div>

                  <strong className="aek-orphan-title">
                    候选推断：{todo.hypothesis.inferredPurpose}
                  </strong>
                  <p className="aek-orphan-evidence">{todo.hypothesis.evidenceSummary}</p>

                  {todo.paths.length > 0 && (
                    <div className="aek-path-chips">
                      {todo.paths.map((p) => (
                        <button
                          key={p}
                          type="button"
                          className="aek-file-link-chip"
                          onClick={(e) => handlePathClick(e, p)}
                          title={
                            capabilities.canOpenWorkspaceFile
                              ? `点击在编辑器打开 ${p}`
                              : `点击复制路径 ${p}`
                          }
                        >
                          <code>{p}</code>
                        </button>
                      ))}
                    </div>
                  )}

                  {isRefining && (
                    <div className="aek-orphan-refine-box">
                      <input
                        type="text"
                        className="aek-orphan-input"
                        value={draftVal}
                        placeholder="请输入准确的真实业务规则表述…"
                        onChange={(e) =>
                          setRefineDrafts((prev) => ({
                            ...prev,
                            [todo.clusterId]: e.target.value,
                          }))
                        }
                      />
                      <button
                        type="button"
                        className="aek-export-btn is-primary"
                        disabled={busy || !draftVal.trim()}
                        onClick={() => {
                          onClarifyOrphan(todo, 'refine', draftVal.trim());
                          setActiveRefineCluster(null);
                        }}
                      >
                        确认提交修正
                      </button>
                    </div>
                  )}

                  <div className="aek-orphan-actions">
                    <button
                      type="button"
                      className="aek-orphan-btn is-adopt"
                      disabled={busy}
                      onClick={() => onClarifyOrphan(todo, 'adopt')}
                    >
                      {busy ? '正在回流更新…' : '✓ 采纳为正式需求'}
                    </button>
                    <button
                      type="button"
                      className="aek-orphan-btn"
                      disabled={busy}
                      onClick={() =>
                        setActiveRefineCluster((cur) =>
                          cur === todo.clusterId ? null : todo.clusterId,
                        )
                      }
                    >
                      ✎ 修正业务表述
                    </button>
                    <button
                      type="button"
                      className="aek-orphan-btn is-cleanup"
                      disabled={busy}
                      onClick={() => onClarifyOrphan(todo, 'cleanup-planned')}
                    >
                      ✕ 标记待清理废弃
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          {overflowOrphans.length > 0 && (
            <button
              type="button"
              className="aek-deferred-toggle"
              onClick={() => setOverflowDrawerOpen((v) => !v)}
            >
              <span>
                {overflowDrawerOpen
                  ? '▾ 收起次要无主实现条目'
                  : `▸ 展开其余 ${overflowOrphans.length} 项待澄清无主实现`}
              </span>
              <span className="aek-muted-tag">单模块默认置顶展示前 3 簇核心待办</span>
            </button>
          )}
        </section>
      )}

      {/* 按模块展开「上半/左：业务需求规格」 <-> 「下半/右：分层代码实现调用链」双向视图 */}
      {scopedProjections.map((mp) => {
        const hasHighlight = selectedReqId !== null || selectedUnitId !== null;
        return (
          <section
            key={mp.moduleId}
            className="aek-understanding-module-card"
            data-understanding-module={mp.moduleId}
          >
            <div className="aek-umod-header">
              <div>
                <div className="aek-umod-title-line">
                  <h3>{mp.moduleName}</h3>
                  {!mp.hasStateMachine ? (
                    <span className="aek-pure-rule-badge">
                      纯规则与计算模块（无跨步骤状态机）
                    </span>
                  ) : (
                    <span className="aek-sm-count-badge">
                      含 {mp.stateMachineIds.length} 张状态流转图
                    </span>
                  )}
                  {!mp.ready && <span className="aek-muted-tag">外围黑盒保护模块</span>}
                </div>
                <p className="aek-muted-note">
                  {mp.purpose} · 边界：{mp.boundary || '已定界'}
                </p>
              </div>

              <div className="aek-umod-actions">
                {!activeModule && (
                  <button
                    type="button"
                    className="aek-ghost-btn"
                    onClick={() => onSelectModuleScope(`mod:${mp.moduleId}`)}
                  >
                    聚焦本模块
                  </button>
                )}
                {mp.hasStateMachine && (
                  <button
                    type="button"
                    className="aek-primary-link-btn"
                    onClick={() => onJumpToFlowMachine(mp.moduleId, mp.stateMachineIds[0])}
                  >
                    查看状态流转验证图 →
                  </button>
                )}
              </div>
            </div>

            <div className="aek-dual-projection-grid">
              {/* 左栏/上区：业务需求侧（使命 / 场景推进步骤 / 守卫规则与例外） */}
              <div className="aek-projection-col">
                <div className="aek-col-kicker">
                  <span>① 业务需求与规则规格（{mp.requirements.length} 项）</span>
                  <span className="aek-muted-tag">点击卡片高亮右侧承接代码</span>
                </div>

                {mp.requirements.length === 0 ? (
                  <div className="aek-empty-projection">
                    暂未展开内部需求断言（当前作为外围保护边界管理）。
                  </div>
                ) : (
                  <div className="aek-req-list">
                    {mp.requirements.map((req) => {
                      const badge = ALIGNMENT_BADGE[req.alignmentStatus];
                      const isSelected = selectedReqId === req.id;
                      const isLinked = highlightedReqIds.has(req.id);
                      const isDimmed = hasHighlight && !isLinked;

                      return (
                        <div
                          key={req.id}
                          role="button"
                          tabIndex={0}
                          data-req-id={req.id}
                          className={`aek-req-card ${isSelected ? 'is-selected' : ''} ${
                            isLinked ? 'is-linked' : ''
                          } ${isDimmed ? 'is-dimmed' : ''}`}
                          onClick={() => {
                            setSelectedUnitId(null);
                            setSelectedReqId((cur) => (cur === req.id ? null : req.id));
                          }}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' || e.key === ' ') {
                              e.preventDefault();
                              setSelectedUnitId(null);
                              setSelectedReqId((cur) => (cur === req.id ? null : req.id));
                            }
                          }}
                        >
                          <div className="aek-req-top">
                            <span className={`aek-req-kind kind-${req.kind}`}>
                              {REQ_KIND_LABEL[req.kind]}
                            </span>
                            <span className={`aek-align-badge tone-${badge.tone}`}>
                              {badge.label}
                            </span>
                          </div>

                          <strong className="aek-req-title">{req.title}</strong>
                          {req.statement && req.statement !== req.title && (
                            <p className="aek-req-stmt">{req.statement}</p>
                          )}

                          {req.steps.length > 0 && (
                            <ol className="aek-req-steps">
                              {req.steps.map((st, idx) => (
                                <li key={typeof st === 'string' ? idx : st.id || idx}>
                                  {typeof st === 'string'
                                    ? st
                                    : st.actorName
                                      ? `${st.actorName}：${st.statement}`
                                      : st.statement}
                                </li>
                              ))}
                            </ol>
                          )}

                          {req.guardsAndExceptions.length > 0 && (
                            <ul className="aek-req-guards">
                              {req.guardsAndExceptions.map((g, idx) => (
                                <li key={idx}>{g}</li>
                              ))}
                            </ul>
                          )}

                          <div className="aek-req-foot">
                            <span className="aek-muted-tag">
                              承接代码单元：{req.implementedByUnitIds.length} 个
                            </span>
                            {req.stateMachineRefs.length > 0 && (
                              <button
                                type="button"
                                className="aek-text-btn"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onJumpToFlowMachine(mp.moduleId, req.stateMachineRefs[0]);
                                }}
                              >
                                下钻状态机守卫核对 →
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* 右栏/下区：代码实现侧（按四层职责角色展示调用流向与源码归属） */}
              <div className="aek-projection-col">
                <div className="aek-col-kicker">
                  <span>② 代码实现分层与调用归属（{mp.implementations.length} 个单元）</span>
                  <span className="aek-muted-tag">点击代码单元反查支撑需求</span>
                </div>

                {mp.implementations.length === 0 ? (
                  <div className="aek-empty-projection">
                    当前模块尚未登记代码实现单元。
                  </div>
                ) : (
                  <div className="aek-impl-lanes">
                    {ROLE_META.map((lane) => {
                      const units = mp.implementations.filter((im) => im.role === lane.role);
                      if (units.length === 0) return null;

                      return (
                        <div key={lane.role} className="aek-impl-lane" data-impl-role={lane.role}>
                          <div className="aek-impl-lane-head">
                            <strong>{lane.title}</strong>
                            <span>{lane.subtitle}</span>
                          </div>

                          <div className="aek-impl-unit-list">
                            {units.map((im) => {
                              const badge = ALIGNMENT_BADGE[im.alignmentStatus];
                              const isSelected = selectedUnitId === im.id;
                              const isLinked = highlightedUnitIds.has(im.id);
                              const isDimmed = hasHighlight && !isLinked;

                              return (
                                <div
                                  key={im.id}
                                  role="button"
                                  tabIndex={0}
                                  data-unit-id={im.id}
                                  className={`aek-impl-card ${isSelected ? 'is-selected' : ''} ${
                                    isLinked ? 'is-linked' : ''
                                  } ${isDimmed ? 'is-dimmed' : ''}`}
                                  onClick={() => {
                                    setSelectedReqId(null);
                                    setSelectedUnitId((cur) => (cur === im.id ? null : im.id));
                                  }}
                                  onKeyDown={(e) => {
                                    if (e.key === 'Enter' || e.key === ' ') {
                                      e.preventDefault();
                                      setSelectedReqId(null);
                                      setSelectedUnitId((cur) => (cur === im.id ? null : im.id));
                                    }
                                  }}
                                >
                                  <div className="aek-impl-top">
                                    <strong>{im.name}</strong>
                                    <span className={`aek-align-badge tone-${badge.tone}`}>
                                      {badge.label}
                                    </span>
                                  </div>

                                  <p className="aek-impl-summary">{im.summary}</p>

                                  {im.paths.length > 0 && (
                                    <div className="aek-path-chips">
                                      {im.paths.map((p) => (
                                        <button
                                          key={p}
                                          type="button"
                                          className="aek-file-link-chip"
                                          onClick={(e) => handlePathClick(e, p)}
                                          title={
                                            capabilities.canOpenWorkspaceFile
                                              ? `在编辑器中打开 ${p}`
                                              : `复制路径 ${p}`
                                          }
                                        >
                                          <code>{p}</code>
                                        </button>
                                      ))}
                                    </div>
                                  )}

                                  {(im.callsUnitIds.length > 0 || engineerMode) && (
                                    <div className="aek-impl-calls">
                                      {im.callsUnitIds.length > 0 && (
                                        <span>
                                          调用下游：{im.callsUnitIds.join(' → ')}
                                        </span>
                                      )}
                                      {engineerMode && im.symbols.length > 0 && (
                                        <code>符号：{im.symbols.join(', ')}</code>
                                      )}
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          </section>
        );
      })}
    </div>
  );
}
