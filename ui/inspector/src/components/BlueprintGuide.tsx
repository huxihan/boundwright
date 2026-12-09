import React, { useState } from 'react';
import type { Workpack } from '../types';
import type { RuntimeMode } from '../runtime/types';
import {
  findActiveCleanupWorkpack,
  formatClarifyCommand,
  type GuideFocusTarget,
  type GuideLayerView,
  type GuideModuleCardView,
  type GuideNeighborDiagram,
  type GuideSelfCheckDetails,
  type GuideStageView,
  type PanoramaGuideView,
} from '../presentation/guide';
import { EllipsisText } from './EllipsisText';
import type { BlueprintNoticeData } from './BlueprintNotice';
import { useI18n } from '../i18n/locale';

function MiniFlowArrow() {
  return (
    <svg
      className="bw-neighbor-arrow"
      viewBox="0 0 14 10"
      width="14"
      height="10"
      aria-hidden="true"
    >
      <line x1="0.5" y1="5" x2="9.5" y2="5" stroke="currentColor" strokeWidth="1.4" />
      <polygon points="8.6,2 13.5,5 8.6,8" fill="currentColor" />
    </svg>
  );
}

function StemFlowArrow() {
  return (
    <span className="bw-guide-stem-arrow" aria-hidden="true">
      <svg viewBox="0 0 18 12" width="18" height="12">
        <line x1="1" y1="6" x2="12" y2="6" stroke="currentColor" strokeWidth="1.5" />
        <polygon points="11,2.4 17,6 11,9.6" fill="currentColor" />
      </svg>
    </span>
  );
}

function NeighborMiniSvg({ neighbors }: { neighbors: GuideNeighborDiagram }) {
  const { tx: t } = useI18n();
  const allUp = neighbors.allUpstreamNames || neighbors.upstreamNames;
  const allDown = neighbors.allDownstreamNames || neighbors.downstreamNames;
  const hasUp = allUp.length > 0;
  const hasDown = allDown.length > 0;
  const upText = hasUp ? allUp.join(' · ') : t('入口起点', 'Entry');
  const selfText = neighbors.selfName;
  const downText = hasDown ? allDown.join(' · ') : t('终端输出', 'Output');

  return (
    <div
      className="bw-guide-neighbor-flow"
      data-guide-neighbor-svg
      role="group"
      aria-label={t(`上下游交接：${upText} 到 ${selfText} 到 ${downText}`, `Handoff flow: ${upText} to ${selfText} to ${downText}`)}
    >
      <div className={`bw-neighbor-pill ${hasUp ? 'is-side' : 'is-placeholder'}`}>
        <EllipsisText text={upText} className="bw-neighbor-label" />
      </div>
      <MiniFlowArrow />
      <div className="bw-neighbor-pill is-self">
        <EllipsisText text={selfText} className="bw-neighbor-label" />
      </div>
      <MiniFlowArrow />
      <div className={`bw-neighbor-pill ${hasDown ? 'is-side' : 'is-placeholder'}`}>
        <EllipsisText text={downText} className="bw-neighbor-label" />
      </div>
    </div>
  );
}

function StemStagesSvg({
  stages,
  activeStageId,
  onToggleStage,
}: {
  stages: GuideStageView[];
  activeStageId: string | null;
  onToggleStage?: (stage: GuideStageView) => void;
}) {
  const { tx: t } = useI18n();
  if (stages.length === 0) return null;

  return (
    <div className="bw-guide-stem-scroll">
      <div
        className="bw-guide-stem-flow"
        data-guide-stem-svg
        role="group"
        aria-label={t('主干阶段流向', 'Main stage flow')}
      >
        {stages.map((st, idx) => {
          const isActive = activeStageId === st.id;
          const modSummary = st.moduleNames.join(' · ');
          const subLine = st.summary || modSummary;
          const showSecondLine = Boolean(st.summary && modSummary);

          return (
            <React.Fragment key={st.id}>
              {idx > 0 && <StemFlowArrow />}
              <div
                className={`bw-guide-stage-node bw-guide-stage-card ${isActive ? 'is-active' : ''}`}
                data-guide-stage={st.id}
                role="button"
                tabIndex={0}
                aria-pressed={isActive}
                onClick={() => onToggleStage?.(st)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onToggleStage?.(st);
                  }
                }}
              >
                <div className="bw-guide-stage-top">
                  <span className="bw-guide-stage-num">{st.index}</span>
                  <EllipsisText as="strong" className="bw-guide-stage-title" text={st.name} />
                </div>
                {subLine && (
                  <EllipsisText as="div" className="bw-guide-stage-sub" text={subLine} />
                )}
                {showSecondLine && (
                  <EllipsisText as="div" className="bw-guide-stage-mods" text={modSummary} />
                )}
              </div>
            </React.Fragment>
          );
        })}
      </div>
    </div>
  );
}

export function LayerDetailsBlock({ layer }: { layer: GuideLayerView }) {
  const { tx: t } = useI18n();
  const hasDetails =
    Boolean(layer.basis) ||
    layer.sourceLabels.length > 0 ||
    Boolean(layer.confirmedBy) ||
    Boolean(layer.conflict) ||
    layer.evidencePaths.length > 0;
  if (!hasDetails) return null;

  return (
    <details className="bw-guide-details" data-guide-basis>
      <summary>{t('查看依据', 'View evidence')}</summary>
      <div className="bw-guide-details-body">
        {layer.sourceLabels.length > 0 && (
          <div className="bw-guide-detail-line">{t(`来源：${layer.sourceLabels.join('、')}`, `Sources: ${layer.sourceLabels.join(', ')}`)}</div>
        )}
        {layer.confirmedBy && (
          <div className="bw-guide-detail-line">{t(`确认记录：${layer.confirmedBy}`, `Confirmed by: ${layer.confirmedBy}`)}</div>
        )}
        {layer.basis && <div className="bw-guide-detail-line">{t(`推演与摘录：${layer.basis}`, `Inference & excerpt: ${layer.basis}`)}</div>}
        {layer.conflict && (
          <div className="bw-guide-conflict-box">
            <div>
              <strong>{t('文档声称：', 'Docs claim: ')}</strong>
              {layer.conflict.doc || t('未摘录', 'Not excerpted')}
              {layer.conflict.docPaths.length > 0 && (
                <div className="bw-guide-path-row">
                  {layer.conflict.docPaths.map((p) => (
                    <code key={p}>{p}</code>
                  ))}
                </div>
              )}
            </div>
            <div>
              <strong>{t('代码实现：', 'Code behavior: ')}</strong>
              {layer.conflict.code || t('未摘录', 'Not excerpted')}
              {layer.conflict.codePaths.length > 0 && (
                <div className="bw-guide-path-row">
                  {layer.conflict.codePaths.map((p) => (
                    <code key={p}>{p}</code>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
        {layer.evidencePaths.length > 0 && (
          <div className="bw-guide-path-row">
            {layer.evidencePaths.map((p) => (
              <code key={p}>{p}</code>
            ))}
          </div>
        )}
      </div>
    </details>
  );
}

export function SelfCheckDetailsBlock({ details }: { details: GuideSelfCheckDetails }) {
  const { tx: t } = useI18n();
  const hasAny =
    details.residues.length > 0 ||
    details.staleDocs.length > 0 ||
    details.designDrift.length > 0;
  if (!hasAny) return null;

  return (
    <details className="bw-guide-details" data-guide-selfcheck-details>
      <summary>{t('自查明细', 'Self-check details')}</summary>
      <div className="bw-guide-details-body">
        {details.staleDocs.map((d, idx) => (
          <div key={`stale-${idx}`} className="bw-guide-detail-line">
            <strong>{t('过期文档：', 'Stale doc: ')}</strong>
            {d.statement || d.reason || t('已判定过期并隔离', 'Marked stale and quarantined')}
            {d.paths.length > 0 && (
              <div className="bw-guide-path-row">
                {d.paths.map((p) => (
                  <code key={p}>{p}</code>
                ))}
              </div>
            )}
          </div>
        ))}
        {details.residues.map((r, idx) => (
          <div key={`res-${idx}`} className="bw-guide-detail-line">
            <strong>{t('旧方案残留：', 'Legacy residue: ')}</strong>
            {r.name}
            {r.paths.length > 0 && (
              <div className="bw-guide-path-row">
                {r.paths.map((p) => (
                  <code key={p}>{p}</code>
                ))}
              </div>
            )}
          </div>
        ))}
        {details.designDrift.map((dr, idx) => (
          <div key={`drift-${idx}`} className="bw-guide-detail-line">
            <strong>{t('偏离已确认设计：', 'Design drift: ')}</strong>
            {dr.reason}
          </div>
        ))}
      </div>
    </details>
  );
}

export interface BlueprintGuideProps {
  guide: PanoramaGuideView;
  runtimeMode: RuntimeMode;
  workpacks?: Workpack[];
  activeFocusTarget?: GuideFocusTarget | null;
  confirmingTargetId?: string | null;
  onNotice?: (notice: BlueprintNoticeData) => void;
  onHoverModule?: (moduleId: string | null) => void;
  onToggleStage?: (stage: GuideStageView) => void;
  onEnterModule: (moduleId: string) => void;
  onOpenWorkpack?: (name: string) => void;
  onConfirmRationale?: (
    targetId: string,
    moduleId?: string,
  ) => Promise<{ error?: string } | void>;
  onLaunchRationale?: (moduleIds?: string[]) => Promise<{
    launched: boolean;
    shortCommand: string;
    message?: string;
    readOnly?: boolean;
  }>;
  onCreateCleanupWorkpack?: (card: GuideModuleCardView) => Promise<{
    readOnly?: boolean;
    command?: string;
    message?: string;
    error?: string;
  }>;
}

export function BlueprintGuide({
  guide,
  runtimeMode,
  workpacks,
  activeFocusTarget,
  confirmingTargetId,
  onNotice,
  onHoverModule,
  onToggleStage,
  onEnterModule,
  onOpenWorkpack,
  onConfirmRationale,
  onLaunchRationale,
  onCreateCleanupWorkpack,
}: BlueprintGuideProps) {
  const { tx: t } = useI18n();
  const [creatingCleanupMod, setCreatingCleanupMod] = useState<string | null>(null);

  const isStatic = runtimeMode === 'static';
  const activeStageId =
    activeFocusTarget?.kind === 'stage' ? activeFocusTarget.stageId : null;
  const activeHoveredMod =
    activeFocusTarget?.kind === 'module' ? activeFocusTarget.moduleId : null;

  const triggerAlign = async (moduleIds?: string[]) => {
    const fallbackCmd = formatClarifyCommand(moduleIds);
    if (isStatic || !onLaunchRationale) {
      const res = onLaunchRationale ? await onLaunchRationale(moduleIds) : null;
      onNotice?.({
        text: res?.message || t('当前为只读离线快照，请复制对齐指令粘贴到 Agent 会话：', 'Read-only offline snapshot. Copy the alignment command into your Agent conversation:'),
        command: res?.shortCommand || fallbackCmd,
        readOnly: true,
      });
      return;
    }
    const res = await onLaunchRationale(moduleIds);
    if (res.launched) {
      onNotice?.({
        text: res.message || t(`已在宿主拉起设计脉络对齐会话（${res.shortCommand}）`, `Started design rationale alignment session (${res.shortCommand})`),
      });
    } else {
      onNotice?.({
        text: res.message || t('请复制以下对齐指令粘贴到 Agent 会话执行：', 'Copy this alignment command into your Agent conversation:'),
        command: res.shortCommand || fallbackCmd,
        readOnly: res.readOnly,
      });
    }
  };

  const triggerConfirm = async (targetId: string, moduleId?: string) => {
    if (isStatic) {
      await triggerAlign(moduleId ? [moduleId] : []);
      return;
    }
    if (!onConfirmRationale) return;
    const res = await onConfirmRationale(targetId, moduleId);
    if (res && res.error) {
      onNotice?.({ text: res.error });
    }
  };

  const triggerCleanupWorkpack = async (card: GuideModuleCardView) => {
    if (!onCreateCleanupWorkpack) return;
    setCreatingCleanupMod(card.moduleId);
    try {
      const res = await onCreateCleanupWorkpack(card);
      if (res.error) {
        onNotice?.({ text: res.error });
      } else if (res.readOnly && res.command) {
        onNotice?.({
          text: res.message || t('当前为只读离线快照，请复制以下命令创建清理工作包：', 'Read-only offline snapshot. Copy this command to create a cleanup workpack:'),
          command: res.command,
          readOnly: true,
        });
      } else {
        onNotice?.({
          text: t(`已为「${card.moduleName}」创建清理工作包，可在演进看板继续推进。`, `Created cleanup workpack for "${card.moduleName}". Continue in Evolution Workboard.`),
        });
      }
    } finally {
      setCreatingCleanupMod(null);
    }
  };

  if (!guide.hasRationale) {
    return (
      <section
        className="bw-guide-panel is-empty"
        id="blueprint-guide"
        aria-label={t('设计脉络图文导读', 'Design Rationale Guide')}
      >
        <div className="bw-guide-empty-bar" data-guide-empty>
          <div className="bw-guide-empty-copy">
            <strong>{guide.emptyPrompt}</strong>
            <span className="bw-muted-note">
              {t(
                '当前快照尚未生成「需求 → 方案 → 设计 → 实现」脉络，可交由 AI 梳理并与负责人对齐。',
                'This snapshot does not yet have a "Requirement → Approach → Design → Implementation" rationale chain. Ask AI to draft and align with the owner.',
              )}
            </span>
          </div>
          <div className="bw-guide-bar-actions">
            {isStatic && (
              <span className="bw-guide-readonly-pill" data-rationale-readonly-hint>
                {t('只读快照', 'Read-only snapshot')} · <code data-rationale-command>{guide.clarifyCommand}</code>
              </span>
            )}
            <button
              type="button"
              className="bw-mini-btn is-primary"
              data-rationale-align="project-empty"
              onClick={() => triggerAlign([])}
            >
              {t('补全脉络', 'Complete rationale')}
            </button>
          </div>
        </div>
      </section>
    );
  }

  const projectPendingLayers = [
    guide.problem ? { label: t('核心问题', 'Core Problem'), layer: guide.problem } : null,
    guide.approach ? { label: t('整体方案', 'Overall Approach'), layer: guide.approach } : null,
    guide.projectDesign ? { label: t('总体约束', 'System Constraints'), layer: guide.projectDesign } : null,
  ].filter((item): item is { label: string; layer: GuideLayerView } =>
    Boolean(item && item.layer.isPending),
  );

  return (
    <section className="bw-guide-panel" id="blueprint-guide" aria-label={t('设计脉络图文导读', 'Design Rationale Guide')}>
      {/* 1) 待确认汇总条（无待确认时不显示） */}
      {guide.pendingBanner && (
        <div className="bw-guide-pending-bar" data-guide-pending-bar>
          <div className="bw-guide-pending-copy">
            <span className="bw-guide-pending-dot" aria-hidden="true" />
            <strong>{guide.pendingBanner.text}</strong>
          </div>
          <div className="bw-guide-bar-actions">
            {isStatic && (
              <span className="bw-guide-readonly-pill" data-rationale-readonly-hint>
                {t('只读快照 · 对齐指令', 'Read-only snapshot · Align command')}{' '}
                <code data-rationale-command>{guide.pendingBanner.shortCommand}</code>
              </span>
            )}
            <button
              type="button"
              className="bw-mini-btn is-primary"
              data-rationale-align-all
              onClick={() => triggerAlign([])}
            >
              {guide.pendingBanner.actionLabel}
            </button>
          </div>
        </div>
      )}

      {/* 2) 核心问题与整体方案总括 + 主干阶段流向 SVG */}
      <div className="bw-guide-stem" data-guide-stem>
        <div className="bw-guide-stem-head">
          <div>
            <span className="bw-guide-kicker">{t('设计脉络导读', 'Design Rationale Guide')}</span>
            <p className="bw-guide-headline" data-guide-headline>
              {guide.headline}
            </p>
          </div>
          {activeStageId && (
            <button
              type="button"
              className="bw-ghost-btn is-active"
              data-action="clear-guide-stage"
              onClick={() => {
                const st = guide.stages.find((s) => s.id === activeStageId);
                if (st) onToggleStage?.(st);
              }}
            >
              {t('取消阶段高亮', 'Clear Stage Highlight')}
            </button>
          )}
        </div>

        {projectPendingLayers.length > 0 && (
          <div className="bw-guide-project-pending">
            {projectPendingLayers.map(({ label, layer }) => (
              <div
                key={`${label}-${layer.targetId || layer.status}`}
                className={`bw-guide-project-item status-${layer.status}`}
              >
                <span className={`bw-rationale-badge status-${layer.status}`}>
                  {label} · {layer.statusLabel}
                </span>
                <span className="bw-guide-project-text">
                  {layer.conflict
                    ? t(`文档：${layer.conflict.doc} ／ 代码：${layer.conflict.code}`, `Docs: ${layer.conflict.doc} / Code: ${layer.conflict.code}`)
                    : layer.statement}
                </span>
                <div className="bw-guide-inline-btns">
                  {!isStatic && layer.canOneClickConfirm && layer.targetId && (
                    <button
                      type="button"
                      className="bw-mini-btn is-primary"
                      data-rationale-confirm={layer.targetId}
                      disabled={confirmingTargetId === layer.targetId}
                      onClick={() => triggerConfirm(layer.targetId!)}
                    >
                      {confirmingTargetId === layer.targetId ? t('确认中…', 'Confirming…') : t('确认无误', 'Confirm')}
                    </button>
                  )}
                  {layer.canAlignWithAi && (
                    <button
                      type="button"
                      className="bw-mini-btn"
                      data-rationale-align={layer.targetId || label}
                      onClick={() => triggerAlign([])}
                    >
                      {layer.alignActionLabel}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        <StemStagesSvg
          stages={guide.stages}
          activeStageId={activeStageId}
          onToggleStage={onToggleStage}
        />
      </div>

      {/* 3) 模块图文导读卡网格（随页面自然纵向滚动，不使用内部滚动条） */}
      <div className="bw-guide-cards-scroll">
        <div className="bw-guide-grid" data-guide-cards>
          {guide.cards.map((card) => {
            const actionLayer =
              card.whyDesigned.isPending || card.whyDesigned.status === 'missing'
                ? card.whyDesigned
                : card.whatItSolves.isPending
                  ? card.whatItSolves
                  : null;
            const hasCleanableItems =
              card.selfCheckDetails.residues.length > 0 ||
              card.selfCheckDetails.staleDocs.length > 0;
            const existingCleanup = findActiveCleanupWorkpack(workpacks, card.moduleId);
            const isCardFocused = activeHoveredMod === card.moduleId;
            const whatText =
              card.whatItSolves.statement || card.whatItSolves.missingReason || '';
            const whyText = card.whyDesigned.conflict
              ? t(`文档：${card.whyDesigned.conflict.doc} ／ 代码：${card.whyDesigned.conflict.code}`, `Docs: ${card.whyDesigned.conflict.doc} / Code: ${card.whyDesigned.conflict.code}`)
              : card.whyDesigned.statement || card.whyDesigned.missingReason || '';

            return (
              <article
                key={card.moduleId}
                className={`bw-guide-card ${isCardFocused ? 'is-focused' : ''}`}
                data-guide-card={card.moduleId}
                onMouseEnter={() => onHoverModule?.(card.moduleId)}
                onMouseLeave={() => onHoverModule?.(null)}
              >
                <div className="bw-guide-card-head">
                  <div className="bw-guide-card-title">
                    <EllipsisText
                      as="strong"
                      className="bw-guide-card-name"
                      text={card.moduleName}
                    />
                    <span className={`bw-hardening-pill level-${card.hardening.level}`}>
                      {card.hardening.label}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="bw-guide-enter-btn"
                    data-guide-enter-module={card.moduleId}
                    onClick={() => onEnterModule(card.moduleId)}
                  >
                    {t('进入子图 →', 'Inspect Flow →')}
                  </button>
                </div>

                <NeighborMiniSvg neighbors={card.neighbors} />

                <div className="bw-guide-card-rows">
                  <div className="bw-guide-row">
                    <span className="bw-guide-row-label">{t('解决什么', 'What it solves')}</span>
                    <EllipsisText
                      as="span"
                      lines={2}
                      className="bw-guide-row-text"
                      text={whatText}
                    />
                  </div>

                  <div className="bw-guide-row">
                    <div className="bw-guide-row-head">
                      <span className="bw-guide-row-label">{t('为什么这么设计', 'Why designed this way')}</span>
                      <span
                        className={`bw-rationale-badge status-${card.whyDesigned.status}`}
                        data-rationale-status={card.whyDesigned.status}
                      >
                        {card.whyDesigned.statusLabel}
                      </span>
                    </div>
                    <EllipsisText
                      as="span"
                      lines={2}
                      className="bw-guide-row-text"
                      text={whyText}
                    />
                    <LayerDetailsBlock layer={card.whyDesigned} />
                  </div>
                </div>

                {card.selfCheckPrompt && (
                  <div className="bw-guide-selfcheck" data-guide-selfcheck>
                    <div className="bw-guide-selfcheck-row">
                      <EllipsisText
                        as="span"
                        className="bw-guide-selfcheck-text"
                        text={card.selfCheckPrompt}
                      />
                      {hasCleanableItems && existingCleanup && onOpenWorkpack ? (
                        <button
                          type="button"
                          className="bw-mini-btn"
                          data-open-cleanup-workpack={existingCleanup.name}
                          onClick={() => onOpenWorkpack(existingCleanup.name)}
                        >
                          {t('查看清理工作包 →', 'Open cleanup workpack →')}
                        </button>
                      ) : (
                        hasCleanableItems &&
                        onCreateCleanupWorkpack && (
                          <button
                            type="button"
                            className="bw-mini-btn"
                            data-create-cleanup-workpack={card.moduleId}
                            disabled={creatingCleanupMod === card.moduleId}
                            onClick={() => triggerCleanupWorkpack(card)}
                          >
                            {creatingCleanupMod === card.moduleId ? t('创建中…', 'Creating…') : t('创建清理工作包', 'Create cleanup workpack')}
                          </button>
                        )
                      )}
                    </div>
                    <SelfCheckDetailsBlock details={card.selfCheckDetails} />
                  </div>
                )}

                {actionLayer && (
                  <div className="bw-guide-card-actions" data-guide-card-actions>
                    {!isStatic && actionLayer.canOneClickConfirm && actionLayer.targetId && (
                      <button
                        type="button"
                        className="bw-mini-btn is-primary"
                        data-rationale-confirm={actionLayer.targetId}
                        disabled={confirmingTargetId === actionLayer.targetId}
                        onClick={() => triggerConfirm(actionLayer.targetId!, card.moduleId)}
                      >
                        {confirmingTargetId === actionLayer.targetId ? t('确认中…', 'Confirming…') : t('确认无误', 'Confirm')}
                      </button>
                    )}
                    {actionLayer.canAlignWithAi && (
                      <button
                        type="button"
                        className="bw-mini-btn"
                        data-rationale-align={actionLayer.targetId || card.moduleId}
                        onClick={() => triggerAlign([card.moduleId])}
                      >
                        {actionLayer.alignActionLabel}
                      </button>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      </div>
    </section>
  );
}
