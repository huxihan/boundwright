import React, { useState } from 'react';
import type { Workpack } from '../types';
import type { RuntimeMode } from '../runtime/types';
import {
  findActiveCleanupWorkpack,
  formatClarifyCommand,
  type GuideSelfCheckDetails,
  type ModuleRationaleStripView,
} from '../presentation/guide';
import { LayerDetailsBlock, SelfCheckDetailsBlock } from './BlueprintGuide';
import { EllipsisText } from './EllipsisText';
import type { BlueprintNoticeData } from './BlueprintNotice';
import { useI18n } from '../i18n/locale';

export interface RationaleStripProps {
  strip: ModuleRationaleStripView;
  runtimeMode: RuntimeMode;
  workpacks?: Workpack[];
  confirmingTargetId?: string | null;
  onNotice?: (notice: BlueprintNoticeData) => void;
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
  onCreateCleanupWorkpack?: (
    moduleId: string,
    moduleName: string,
    summary: string,
    details?: GuideSelfCheckDetails,
  ) => Promise<{
    readOnly?: boolean;
    command?: string;
    message?: string;
    error?: string;
  }>;
}

export function RationaleStrip({
  strip,
  runtimeMode,
  workpacks,
  confirmingTargetId,
  onNotice,
  onOpenWorkpack,
  onConfirmRationale,
  onLaunchRationale,
  onCreateCleanupWorkpack,
}: RationaleStripProps) {
  const { tx: t } = useI18n();
  const [creatingCleanup, setCreatingCleanup] = useState(false);

  const isStatic = runtimeMode === 'static';

  const triggerAlign = async () => {
    const fallbackCmd = formatClarifyCommand([strip.moduleId]);
    if (isStatic || !onLaunchRationale) {
      const res = onLaunchRationale ? await onLaunchRationale([strip.moduleId]) : null;
      onNotice?.({
        text: res?.message || t('当前为只读离线快照，请复制对齐指令粘贴到 Agent 会话：', 'Read-only offline snapshot. Copy the alignment command into your Agent conversation:'),
        command: res?.shortCommand || fallbackCmd,
        readOnly: true,
      });
      return;
    }
    const res = await onLaunchRationale([strip.moduleId]);
    if (res.launched) {
      onNotice?.({
        text: res.message || t(`已在宿主拉起「${strip.moduleName}」设计脉络对齐会话`, `Started design rationale alignment session for "${strip.moduleName}"`),
      });
    } else {
      onNotice?.({
        text: res.message || t('请复制以下对齐指令粘贴到 Agent 会话执行：', 'Copy this alignment command into your Agent conversation:'),
        command: res.shortCommand || fallbackCmd,
        readOnly: res.readOnly,
      });
    }
  };

  const triggerConfirm = async (targetId: string) => {
    if (isStatic) {
      await triggerAlign();
      return;
    }
    if (!onConfirmRationale) return;
    const res = await onConfirmRationale(targetId, strip.moduleId);
    if (res && res.error) {
      onNotice?.({ text: res.error });
    }
  };

  const triggerCleanup = async () => {
    if (!onCreateCleanupWorkpack || !strip.implementation?.selfCheckPrompt) return;
    setCreatingCleanup(true);
    try {
      const res = await onCreateCleanupWorkpack(
        strip.moduleId,
        strip.moduleName,
        strip.implementation.selfCheckPrompt,
        strip.implementation.details,
      );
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
          text: t(`已为「${strip.moduleName}」创建清理工作包，可在演进看板继续推进。`, `Created cleanup workpack for "${strip.moduleName}". Continue in Evolution Workboard.`),
        });
      }
    } finally {
      setCreatingCleanup(false);
    }
  };

  if (!strip.hasRationale) {
    return (
      <section
        className="bw-rationale-strip is-empty"
        id="rationale-strip"
        aria-label={t('模块四环设计脉络', 'Module 4-link design rationale')}
      >
        <div className="bw-guide-empty-bar" data-strip-empty>
          <div className="bw-guide-empty-copy">
            <strong>{strip.emptyPrompt}</strong>
            <span className="bw-muted-note">
              {t(
                '尚未记录本模块的需求、方案与设计脉络，可交由 AI 补全并与负责人确认。',
                'Requirement, approach, and design rationale are not yet recorded for this module. Ask AI to draft and confirm with the owner.',
              )}
            </span>
          </div>
          <div className="bw-guide-bar-actions">
            {isStatic && (
              <span className="bw-guide-readonly-pill" data-rationale-readonly-hint>
                {t('只读快照', 'Read-only snapshot')} · <code data-rationale-command>{strip.clarifyCommand}</code>
              </span>
            )}
            <button
              type="button"
              className="bw-mini-btn is-primary"
              data-rationale-align={strip.moduleId}
              onClick={triggerAlign}
            >
              {t('补全脉络', 'Complete rationale')}
            </button>
          </div>
        </div>
      </section>
    );
  }

  const impl = strip.implementation;
  const hasCleanable =
    Boolean(impl) &&
    (impl!.details.residues.length > 0 || impl!.details.staleDocs.length > 0);
  const existingCleanup = findActiveCleanupWorkpack(workpacks, strip.moduleId);
  const anyRingPending = strip.rings.some(
    (r) => r.layer.isPending || r.layer.status === 'missing',
  );

  return (
    <section className="bw-rationale-strip" id="rationale-strip" aria-label={t('模块四环设计脉络', 'Module 4-link design rationale')}>
      {isStatic && anyRingPending && (
        <div className="bw-strip-readonly-bar" data-rationale-readonly-hint>
          <span>{t('只读快照 · 本模块存在待确认或缺失脉络，复制指令到会话即可对齐：', 'Read-only snapshot · Pending or missing rationale in this module — copy command to align:')}</span>
          <code data-rationale-command>{strip.clarifyCommand}</code>
        </div>
      )}

      <div className="bw-rationale-rings" data-rationale-rings>
        {strip.rings.map((ring) => {
          const { layer } = ring;
          return (
            <div
              key={ring.key}
              className={`bw-rationale-ring status-${layer.status}`}
              data-rationale-ring={ring.key}
              data-ring-status={layer.status}
            >
              <div className="bw-rationale-ring-head">
                <EllipsisText as="strong" className="bw-rationale-ring-title" text={ring.title} />
                <span className={`bw-rationale-badge status-${layer.status}`}>
                  {layer.statusLabel}
                </span>
              </div>

              <EllipsisText
                as="p"
                lines={3}
                className="bw-rationale-ring-body"
                text={
                  layer.status === 'missing'
                    ? layer.missingReason
                    : layer.conflict
                      ? t(`文档：${layer.conflict.doc} ／ 代码：${layer.conflict.code}`, `Docs: ${layer.conflict.doc} / Code: ${layer.conflict.code}`)
                      : layer.statement
                }
              />

              <LayerDetailsBlock layer={layer} />

              {(layer.canOneClickConfirm || layer.canAlignWithAi) && (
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
                      data-rationale-align={layer.targetId || `${strip.moduleId}-${ring.key}`}
                      onClick={triggerAlign}
                    >
                      {layer.alignActionLabel}
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}

        {impl && (
          <div
            className={`bw-rationale-ring tone-${impl.statusTone}`}
            data-rationale-ring="implementation"
            data-ring-status={impl.statusTone}
          >
            <div className="bw-rationale-ring-head">
              <EllipsisText as="strong" className="bw-rationale-ring-title" text={impl.title} />
              <span className={`bw-rationale-badge tone-${impl.statusTone}`}>
                {impl.statusLabel}
              </span>
            </div>
            <EllipsisText as="p" lines={3} className="bw-rationale-ring-body" text={impl.summary} />
            <SelfCheckDetailsBlock details={impl.details} />
            {hasCleanable && existingCleanup && onOpenWorkpack ? (
              <div className="bw-guide-inline-btns">
                <button
                  type="button"
                  className="bw-mini-btn"
                  data-open-cleanup-workpack={existingCleanup.name}
                  onClick={() => onOpenWorkpack(existingCleanup.name)}
                >
                  {t('查看清理工作包 →', 'Open cleanup workpack →')}
                </button>
              </div>
            ) : (
              hasCleanable &&
              onCreateCleanupWorkpack && (
                <div className="bw-guide-inline-btns">
                  <button
                    type="button"
                    className="bw-mini-btn"
                    data-create-cleanup-workpack={strip.moduleId}
                    disabled={creatingCleanup}
                    onClick={triggerCleanup}
                  >
                    {creatingCleanup ? t('创建中…', 'Creating…') : t('创建清理工作包', 'Create cleanup workpack')}
                  </button>
                </div>
              )
            )}
          </div>
        )}
      </div>
    </section>
  );
}
