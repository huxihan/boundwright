import React, { useEffect, useMemo, useRef, useState } from 'react';
import type {
  BlueprintDiff,
  GitSyncState,
  LiveRunEvent,
  SddConfig,
  StatechartIR,
  Workpack,
  WorkpackAdapterInfo,
  WorkpackAttachment,
  WorkpackAttachmentInput,
  WorkpackBenchmark,
  WorkpackBlindAudit,
  WorkpackHygiene,
} from '../types';
import type { ConfigureSddInput, RuntimeCapabilities } from '../runtime/types';
import { cleanModuleName } from '../i18n/humanize';
import { humanText, stripCodeRefs, stripInternalIds, stripSelfProof } from '../presentation/copy';
import { summarizeBlueprintDiff, type DiffSummary } from '../presentation/diff';
import {
  ARCHIVE_RESOLUTION_LABEL,
  blockingWorkpacksOf,
  cleanWorkpackSummary,
  confirmableGate,
  continueCommand,
  defaultViewingStage,
  deriveWorkpackTrack,
  effectiveResolution,
  evidenceText,
  expandScopeCommand,
  FIX_MODE_BADGE_LABEL,
  gateActionLabel,
  type InspectableStage,
  isActiveWorkpack,
  isBlockedByActiveWorkpack,
  isSingleGateWorkpack,
  KIND_LABEL,
  missingRedBeforeGreen,
  offlineArchiveCommand,
  offlineConfirmCommand,
  offlineContextCommand,
  offlineSddConfigCommand,
  parseStructuredDoc,
  RED_BEFORE_GREEN_BLOCKER,
  resolvedBlockersOf,
  sortActiveWorkpacks,
  STAGE_LABEL,
  stageStatusText,
  stageSteps,
  type StructuredDocInline,
  TRACK_LABEL,
  triggeredGuardsOf,
  workpackModuleIds,
} from '../presentation/workpack';
import { EllipsisText } from './EllipsisText';
import { tx, useI18n } from '../i18n/locale';

const WORKPACK_CREATION_PROMPT = '/bw-workpack';
const MAX_PASTE_IMAGE_BYTES = 2 * 1024 * 1024;
const MAX_ATTACHMENTS = 6;

function copyTextSafe(text: string): boolean {
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).catch(() => {});
      return true;
    }
  } catch {
    // 忽略离线环境剪贴板限制
  }
  return false;
}

function cleanParagraph(text: string | undefined): string {
  if (!text) return '';
  return stripSelfProof(stripInternalIds(stripCodeRefs(text)));
}

function readSingleImageFile(file: File, index: number): Promise<WorkpackAttachmentInput> {
  return new Promise((resolve, reject) => {
    if (!file.type || !file.type.startsWith('image/')) {
      reject(new Error(tx(`仅支持图片格式截图（${file.name || '未知文件'}）`, `Only image files are supported (${file.name || 'unknown file'})`)));
      return;
    }
    if (file.size > MAX_PASTE_IMAGE_BYTES) {
      reject(new Error(tx(`单张截图不能超过 2 MiB（${file.name || '截图'}）`, `Each screenshot must be under 2 MiB (${file.name || 'image'})`)));
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(tx('读取本地截图失败', 'Failed to read local image')));
    reader.onload = () => {
      const dataUrl = typeof reader.result === 'string' ? reader.result : '';
      const commaIdx = dataUrl.indexOf(',');
      const dataBase64 = commaIdx >= 0 ? dataUrl.slice(commaIdx + 1) : '';
      const ext = file.type.split('/')[1]?.replace('jpeg', 'jpg') || 'png';
      const safeName = file.name && file.name.trim() ? file.name.trim() : `paste-${Date.now()}-${index}.${ext}`;
      resolve({
        name: safeName,
        mimeType: file.type,
        dataBase64,
        dataUrl,
      });
    };
    reader.readAsDataURL(file);
  });
}

function InlineSpans({ spans }: { spans: StructuredDocInline[] }) {
  return (
    <>
      {spans.map((sp, i) =>
        sp.kind === 'code' ? (
          <code key={i} className="bw-inline-code">
            {sp.text}
          </code>
        ) : (
          <React.Fragment key={i}>{sp.text}</React.Fragment>
        ),
      )}
    </>
  );
}

function StructuredDocReader({ markdown }: { markdown: string }) {
  const blocks = useMemo(() => parseStructuredDoc(markdown), [markdown]);
  if (blocks.length === 0) return null;
  return (
    <div className="bw-structured-doc" data-structured-doc>
      {blocks.map((block, idx) => {
        if (block.kind === 'divider') {
          return <hr key={idx} className="bw-doc-hr" />;
        }
        if (block.kind === 'heading') {
          return (
            <h5 key={idx} className={`bw-doc-heading level-${block.level}`}>
              <InlineSpans spans={block.inlines} />
            </h5>
          );
        }
        if (block.kind === 'quote') {
          return (
            <div key={idx} className="bw-doc-meta-quote">
              <InlineSpans spans={block.inlines} />
            </div>
          );
        }
        if (block.kind === 'list') {
          const Tag = block.ordered ? 'ol' : 'ul';
          return (
            <Tag key={idx} className="bw-doc-list">
              {block.items.map((itemSpans, j) => (
                <li key={j}>
                  <InlineSpans spans={itemSpans} />
                </li>
              ))}
            </Tag>
          );
        }
        return (
          <p key={idx} className="bw-doc-para">
            <InlineSpans spans={block.inlines} />
          </p>
        );
      })}
    </div>
  );
}

function AttachmentGallery({
  attachments,
  canOpenFile,
  onPreview,
  onOpenFile,
}: {
  attachments: WorkpackAttachment[];
  canOpenFile: boolean;
  onPreview: (att: { name: string; dataUrl: string }) => void;
  onOpenFile?: (relPath: string) => void;
}) {
  const { tx: t } = useI18n();
  if (!attachments || attachments.length === 0) return null;
  return (
    <div className="bw-shot-gallery" data-attachment-gallery>
      {attachments.map((att) =>
        att.dataUrl ? (
          <button
            key={att.path || att.name}
            type="button"
            className="bw-shot-thumb-btn"
            onClick={() => onPreview({ name: att.name, dataUrl: att.dataUrl! })}
            title={t(`点击放大查看 ${att.name}`, `Click to enlarge ${att.name}`)}
          >
            <img src={att.dataUrl} alt={att.name} className="bw-shot-thumb-img" />
            <span className="bw-shot-thumb-caption">{att.name}</span>
          </button>
        ) : (
          <div key={att.path || att.name} className="bw-shot-fallback" data-attachment-fallback>
            <span className="bw-shot-fallback-title">{t('现场截图：', 'Screenshot: ')}{att.name}</span>
            <code className="bw-inline-code">{att.path}</code>
            {canOpenFile && onOpenFile && (
              <button
                type="button"
                className="bw-mini-btn"
                onClick={() => onOpenFile(att.path)}
              >
                {t('在工作区打开', 'Open in workspace')}
              </button>
            )}
          </div>
        ),
      )}
    </div>
  );
}

function DiffSummaryCard({
  title,
  summary,
  id,
}: {
  title: string;
  summary: DiffSummary;
  id?: string;
}) {
  const { tx: t } = useI18n();
  return (
    <section
      className={`bw-diff-report-card ${summary.hasRegression ? 'has-regression' : 'is-clean'}`}
      id={id}
      data-diff-card
    >
      <div className="bw-diff-head">
        <strong>{title}</strong>
        <div className="bw-diff-badges">
          {summary.progressPhrases.map((p) => (
            <span key={p} className="bw-align-badge tone-aligned">
              {p}
            </span>
          ))}
          {summary.regressionPhrases.map((r) => (
            <span key={r} className="bw-align-badge tone-drift">
              {r}
            </span>
          ))}
          {summary.progressPhrases.length === 0 && summary.regressionPhrases.length === 0 && (
            <span className="bw-muted-note">{summary.headline}</span>
          )}
        </div>
      </div>

      {(summary.progressLines.length > 0 || summary.regressionLines.length > 0) && (
        <ul className="bw-diff-line-list">
          {summary.regressionLines.map((line, idx) => (
            <li key={`reg-${idx}`} className="is-regression">
              {t('回退：', 'Regression: ')}{line}
            </li>
          ))}
          {summary.progressLines.slice(0, 6).map((line, idx) => (
            <li key={`prog-${idx}`} className="is-progress">
              {t('进展：', 'Progress: ')}{line}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export interface WorkboardViewProps {
  ir: StatechartIR;
  workpacks: Workpack[];
  workpackAdapter?: WorkpackAdapterInfo | null;
  sddConfig?: SddConfig | null;
  selectedWorkpackName: string | null;
  gitSync: GitSyncState | null;
  recentEvents: LiveRunEvent[];
  blueprintDiff: BlueprintDiff | null;
  capabilities: RuntimeCapabilities;
  onSelectWorkpack: (name: string) => void;
  onViewImpactInBlueprint: (wp: Workpack) => void;
  onUpdateWorkpackContext?: (
    name: string,
    input: {
      painPoint?: string;
      attachments?: WorkpackAttachmentInput[];
      blockedBy?: string[];
    },
  ) => Promise<{ workpack?: Workpack; readOnly?: boolean; command?: string; message?: string; error?: string }>;
  onConfirmGate: (
    name: string,
    gate: 'scope' | 'spec',
  ) => Promise<{ workpack?: Workpack; readOnly?: boolean; command?: string; message?: string; error?: string }>;
  onArchiveWorkpack?: (
    name: string,
    input: {
      resolution: 'superseded' | 'cancelled';
      supersededBy?: string;
      reason?: string;
    },
  ) => Promise<{
    workpack?: Workpack;
    hasDirtyWorkspace?: boolean;
    terminatedIntent?: boolean;
    readOnly?: boolean;
    command?: string;
    message?: string;
    error?: string;
  }>;
  onConfigureSdd?: (
    input: ConfigureSddInput,
  ) => Promise<{
    sddConfig?: SddConfig | null;
    workpackAdapter?: WorkpackAdapterInfo | null;
    syncedChanges?: string[];
    readOnly?: boolean;
    command?: string;
    message?: string;
    error?: string;
  }>;
  onLaunchWorkpack: (
    name: string,
    customPrompt?: string,
  ) => Promise<{
    launched: boolean;
    shortCommand: string;
    message?: string;
    readOnly?: boolean;
  }>;
  onSyncBranch: () => Promise<void>;
  onExportOfflineHtml?: () => Promise<string>;
  onOpenWorkspaceFile?: (relPath: string) => void;
  initialViewingStage?: InspectableStage;
  initialArchiveOpen?: boolean;
  initialSddConfigOpen?: boolean;
}

export function WorkboardView({
  ir,
  workpacks,
  workpackAdapter,
  sddConfig,
  selectedWorkpackName,
  gitSync,
  recentEvents,
  blueprintDiff,
  capabilities,
  onSelectWorkpack,
  onViewImpactInBlueprint,
  onUpdateWorkpackContext,
  onConfirmGate,
  onArchiveWorkpack,
  onConfigureSdd,
  onLaunchWorkpack,
  onSyncBranch,
  onExportOfflineHtml,
  onOpenWorkspaceFile,
  initialViewingStage,
  initialArchiveOpen = false,
  initialSddConfigOpen = false,
}: WorkboardViewProps) {
  const { locale, isEn, tx: t } = useI18n();
  const effectiveAdapter: 'openspec' | 'builtin' =
    sddConfig?.adapter || workpackAdapter?.selected || 'builtin';
  const [sddConfigOpen, setSddConfigOpen] = useState(initialSddConfigOpen);
  const [sddAdapterDraft, setSddAdapterDraft] = useState<'openspec' | 'builtin'>(effectiveAdapter);
  const [sddBuiltinRoot, setSddBuiltinRoot] = useState(
    sddConfig?.builtinRoot || workpackAdapter?.builtinRoot || '.boundwright/workpacks/items',
  );
  const [sddAutoSync, setSddAutoSync] = useState<boolean>(
    sddConfig?.autoSyncOpenspec ?? workpackAdapter?.autoSyncOpenspec ?? true,
  );
  const [creationCopyMessage, setCreationCopyMessage] = useState('');

  const [editPainPoint, setEditPainPoint] = useState('');
  const [editAttachments, setEditAttachments] = useState<WorkpackAttachmentInput[]>([]);

  const [archiveOpen, setArchiveOpen] = useState(initialArchiveOpen);
  const [archiveMode, setArchiveMode] = useState<'superseded' | 'cancelled'>('superseded');
  const [archiveTarget, setArchiveTarget] = useState('');
  const [archiveReason, setArchiveReason] = useState('');
  const [lightboxImage, setLightboxImage] = useState<{ name: string; dataUrl: string } | null>(null);

  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; command?: string } | null>(null);

  const isReadOnly = capabilities.mode === 'static';
  const workpackMap = useMemo(() => new Map(workpacks.map((w) => [w.name, w])), [workpacks]);
  const activeList = useMemo(() => sortActiveWorkpacks(workpacks), [workpacks]);
  const archivedList = useMemo(() => workpacks.filter((w) => !isActiveWorkpack(w)), [workpacks]);

  const selected = useMemo(() => {
    if (selectedWorkpackName) {
      const hit = workpacks.find((w) => w.name === selectedWorkpackName);
      if (hit) return hit;
    }
    return activeList[0] || archivedList[0] || null;
  }, [workpacks, selectedWorkpackName, activeList, archivedList]);

  const defaultStage: InspectableStage = selected ? defaultViewingStage(selected) : 'assess';
  const [viewingStage, setViewingStage] = useState<InspectableStage>(
    () => initialViewingStage || defaultStage,
  );
  const prevTrackRef = useRef<string>(
    selected ? `${selected.name}:${selected.stage}` : '',
  );

  useEffect(() => {
    const curKey = selected ? `${selected.name}:${selected.stage}` : '';
    if (curKey !== prevTrackRef.current) {
      prevTrackRef.current = curKey;
      setViewingStage(selected ? defaultViewingStage(selected) : 'assess');
      setArchiveOpen(false);
      setNotice(null);
      setEditPainPoint(selected?.painPoint || '');
      setEditAttachments([]);
    }
  }, [selected]);

  const mergeCandidates = useMemo(() => {
    if (!selected) return [];
    return workpacks.filter(
      (w) => w.name !== selected.name && effectiveResolution(w) !== 'cancelled' && w.relations?.supersededBy !== selected.name,
    );
  }, [workpacks, selected]);

  useEffect(() => {
    if (mergeCandidates.length > 0 && !mergeCandidates.some((c) => c.name === archiveTarget)) {
      setArchiveTarget(mergeCandidates[0].name);
    } else if (mergeCandidates.length === 0 && archiveMode === 'superseded') {
      setArchiveMode('cancelled');
    }
  }, [mergeCandidates, archiveTarget, archiveMode]);

  const latestDiffSummary = useMemo(
    () => summarizeBlueprintDiff(blueprintDiff, ir),
    [blueprintDiff, ir, locale],
  );

  const selectedResultSummary = useMemo(
    () => (selected?.resultDiff ? summarizeBlueprintDiff(selected.resultDiff, ir) : null),
    [selected?.resultDiff, ir, locale],
  );

  const workpackEvents = useMemo(() => {
    if (!selected) return [];
    const internalTypes = new Set(['intent.created', 'intent.running', 'intent.completed', 'execution.prepared']);
    return recentEvents
      .filter((ev) => {
        if (internalTypes.has(ev.type)) return false;
        if ((ev.summary || '').includes('.execution.json') || (ev.summary || '').includes('意图单')) return false;
        const extra = (ev as unknown as { extra?: Record<string, unknown> }).extra;
        const details = ev.details;
        const wpTag = (extra && extra.workpack) || (details && details.workpack);
        if (wpTag === selected.name) return true;
        if (selected.executionRef && ev.intentId === selected.executionRef) return true;
        return false;
      })
      .slice(-8)
      .reverse();
  }, [recentEvents, selected]);

  const moduleNameOf = (mid: string) => {
    const m = ir.modules.find((x) => x.id === mid);
    return m ? cleanModuleName(m) : mid || t('未命名模块', 'Unnamed module');
  };

  const appendImageFiles = async (
    files: File[],
    current: WorkpackAttachmentInput[],
    setter: React.Dispatch<React.SetStateAction<WorkpackAttachmentInput[]>>,
  ) => {
    if (files.length === 0) return;
    if (current.length + files.length > MAX_ATTACHMENTS) {
      setNotice({ text: t(`单个工作包最多附带 ${MAX_ATTACHMENTS} 张现场截图。`, `Up to ${MAX_ATTACHMENTS} screenshots per workpack.`) });
      return;
    }
    try {
      const loaded = await Promise.all(
        files.map((f, i) => readSingleImageFile(f, current.length + i + 1)),
      );
      setter((prev) => [...prev, ...loaded].slice(0, MAX_ATTACHMENTS));
    } catch (err) {
      setNotice({ text: err instanceof Error ? err.message : String(err) });
    }
  };

  const handleClipboardPaste = (
    e: React.ClipboardEvent,
    current: WorkpackAttachmentInput[],
    setter: React.Dispatch<React.SetStateAction<WorkpackAttachmentInput[]>>,
  ) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    const imgFiles: File[] = [];
    for (let i = 0; i < items.length; i += 1) {
      const item = items[i];
      if (item.type && item.type.startsWith('image/')) {
        const f = item.getAsFile();
        if (f) imgFiles.push(f);
      }
    }
    if (imgFiles.length > 0) {
      e.preventDefault();
      void appendImageFiles(imgFiles, current, setter);
    }
  };

  const handleSaveContext = async (wp: Workpack) => {
    const cleanPain = editPainPoint.trim();
    if (isReadOnly || !onUpdateWorkpackContext) {
      const cmd = offlineContextCommand(wp.name, { painPoint: cleanPain });
      copyTextSafe(cmd);
      setNotice({
        text: t('请复制以下命令补充工作包痛点上下文：', 'Copy this command to update workpack context:'),
        command: cmd,
      });
      return;
    }
    setBusy(true);
    try {
      const res = await onUpdateWorkpackContext(wp.name, {
        painPoint: cleanPain,
        ...(editAttachments.length > 0 ? { attachments: editAttachments } : {}),
      });
      if (res.error) {
        setNotice({ text: res.error });
      } else if (res.readOnly && res.command) {
        setNotice({ text: res.message || t('当前为只读离线快照：', 'Read-only offline snapshot:'), command: res.command });
      } else {
        setEditAttachments([]);
        setNotice({ text: t('✓ 已保存痛点描述与现场截图，可点击「交给 Agent 推进」起草正式影响评估。', '✓ Saved context and screenshots. Click "Continue with Agent" to draft the impact assessment.') });
      }
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    setSddAdapterDraft(sddConfig?.adapter || workpackAdapter?.selected || 'builtin');
    if (sddConfig?.builtinRoot || workpackAdapter?.builtinRoot) {
      setSddBuiltinRoot(sddConfig?.builtinRoot || workpackAdapter?.builtinRoot || '.boundwright/workpacks/items');
    }
    if (typeof (sddConfig?.autoSyncOpenspec ?? workpackAdapter?.autoSyncOpenspec) === 'boolean') {
      setSddAutoSync(Boolean(sddConfig?.autoSyncOpenspec ?? workpackAdapter?.autoSyncOpenspec));
    }
  }, [
    sddConfig?.adapter,
    sddConfig?.builtinRoot,
    sddConfig?.autoSyncOpenspec,
    workpackAdapter?.selected,
    workpackAdapter?.builtinRoot,
    workpackAdapter?.autoSyncOpenspec,
  ]);

  const handleApplySddConfig = async (extra?: { syncOpenspec?: boolean; syncGuidance?: boolean }) => {
    const input: ConfigureSddInput = {
      adapter: sddAdapterDraft,
      ...(sddAdapterDraft === 'builtin' && sddBuiltinRoot.trim() ? { root: sddBuiltinRoot.trim() } : {}),
      autoSyncOpenspec: sddAutoSync,
      ...(extra?.syncOpenspec ? { syncOpenspec: true } : {}),
      ...(extra?.syncGuidance ? { syncGuidance: true } : {}),
    };
    if (isReadOnly || !onConfigureSdd) {
      const cmd = offlineSddConfigCommand(input);
      copyTextSafe(cmd);
      setNotice({
        text: t('当前为只读离线快照，请复制以下命令在工作区更新 SDD 配置：', 'Read-only offline snapshot. Copy this command to update SDD settings:'),
        command: cmd,
      });
      return;
    }
    setBusy(true);
    try {
      const res = await onConfigureSdd(input);
      if (res.error) {
        setNotice({ text: res.error });
      } else if (res.readOnly && res.command) {
        setNotice({ text: res.message || t('当前为只读离线快照：', 'Read-only offline snapshot:'), command: res.command });
      } else if (extra?.syncGuidance) {
        setNotice({ text: t('✓ 已向工作区 OpenSpec 配置非破坏性注入Boundwright托管协作指引。', '✓ Non-destructively synced Boundwright collaboration guidance to OpenSpec config.') });
      } else if (extra?.syncOpenspec) {
        const count = res.syncedChanges?.length || 0;
        setNotice({
          text:
            count > 0
              ? t(`✓ 已幂等扫描并纳管 ${count} 个存量 OpenSpec 变更。`, `✓ Scanned and adopted ${count} existing OpenSpec ${count === 1 ? 'change' : 'changes'}.`)
              : t('✓ 已完成 OpenSpec 变更扫描，所有目录均在看板纳管中。', '✓ OpenSpec scan complete — all changes are already tracked on the board.'),
        });
      } else {
        setNotice({
          text: t(
            `✓ 已更新工作区 SDD 承载模式为「${sddAdapterDraft === 'openspec' ? 'OpenSpec' : '内置模式'}」。`,
            `✓ Updated workspace SDD adapter to "${sddAdapterDraft === 'openspec' ? 'OpenSpec' : 'Built-in'}".`,
          ),
        });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async (wp: Workpack, gate: 'scope' | 'spec') => {
    if (isReadOnly) {
      const cmd = offlineConfirmCommand(wp.name, gate);
      copyTextSafe(cmd);
      setNotice({
        text: t('当前为只读离线快照，请复制以下命令在工作区确认门禁：', 'Read-only offline snapshot. Copy this command to confirm the gate:'),
        command: cmd,
      });
      return;
    }
    setBusy(true);
    try {
      const res = await onConfirmGate(wp.name, gate);
      if (res.error) {
        setNotice({ text: res.error });
      } else if (res.readOnly && res.command) {
        setNotice({ text: res.message || t('当前为只读离线快照：', 'Read-only offline snapshot:'), command: res.command });
      } else {
        setNotice({
          text: isSingleGateWorkpack(wp)
            ? t('✓ 已确认漏测复盘，进入测试与施工阶段。', '✓ Confirmed defect review — moving to Test & Build.')
            : wp.escalatedToSpec && gate === 'spec'
              ? t('✓ 已完成升挡规格确认，放宽边界恢复施工。', '✓ Confirmed escalated spec — boundary expanded, build resumed.')
              : gate === 'scope'
                ? t('✓ 已确认影响范围，进入规格设计阶段。', '✓ Scope confirmed — moving to Spec Design.')
                : t('✓ 已确认规格，进入测试与施工阶段。', '✓ Spec confirmed — moving to Test & Build.'),
        });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleLaunch = async (wp: Workpack, customPrompt?: string) => {
    const shortCmd = customPrompt?.trim() || continueCommand(wp.name);
    if (isReadOnly) {
      copyTextSafe(shortCmd);
      setNotice({
        text: t('当前为只读离线快照，请复制指令粘贴到 Agent 会话：', 'Read-only offline snapshot. Copy this command into your Agent conversation:'),
        command: shortCmd,
      });
      return;
    }
    setBusy(true);
    try {
      const res = await onLaunchWorkpack(wp.name, customPrompt);
      if (res.launched) {
        setNotice({
          text:
            res.message ||
            (customPrompt
              ? t('✓ 已拉起 Agent 会话在当前工作包原地增补影响范围。', '✓ Launched Agent conversation to expand scope in-place.')
              : t('✓ 已拉起新的 Agent 会话继续推进该工作包。', '✓ Launched a new Agent conversation to continue this workpack.')),
        });
      } else {
        copyTextSafe(res.shortCommand || shortCmd);
        setNotice({
          text: res.message || t('已复制指令，粘贴到任意 Agent 会话即可继续：', 'Command copied — paste into any Agent conversation to continue:'),
          command: res.shortCommand || shortCmd,
        });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitArchive = async (e: React.FormEvent, wp: Workpack) => {
    e.preventDefault();
    if (archiveMode === 'superseded' && !archiveTarget) {
      setNotice({ text: t('请选择要并入的目标工作包。', 'Select a target workpack to merge into.') });
      return;
    }
    if (archiveMode === 'cancelled' && !archiveReason.trim()) {
      setNotice({ text: t('直接关闭工作包时请填写一句话关闭原因。', 'Provide a brief reason when cancelling a workpack.') });
      return;
    }
    const payload = {
      resolution: archiveMode,
      ...(archiveMode === 'superseded' ? { supersededBy: archiveTarget } : {}),
      ...(archiveReason.trim() ? { reason: archiveReason.trim() } : {}),
    };
    if (isReadOnly || !onArchiveWorkpack) {
      const cmd = offlineArchiveCommand(wp.name, payload);
      copyTextSafe(cmd);
      setNotice({
        text: t('当前为只读离线快照，请复制以下命令在工作区执行归档：', 'Read-only offline snapshot. Copy this command to archive in your workspace:'),
        command: cmd,
      });
      return;
    }
    setBusy(true);
    try {
      const res = await onArchiveWorkpack(wp.name, payload);
      if (res.error) {
        setNotice({ text: res.error });
      } else if (res.readOnly && res.command) {
        setNotice({ text: res.message || t('当前为只读离线快照：', 'Read-only offline snapshot:'), command: res.command });
      } else {
        setArchiveOpen(false);
        setArchiveReason('');
        const dirtyHint = res.hasDirtyWorkspace
          ? t('（检测到工作区仍有未提交代码，请由承接工作包统一纳管或还原）', ' (uncommitted changes detected in workspace — adopt or revert them)')
          : '';
        setNotice({
          text:
            archiveMode === 'superseded'
              ? t(`✓ 已并入目标工作包并归档${dirtyHint}。`, `✓ Merged into target workpack and archived${dirtyHint}.`)
              : t(`✓ 已关闭并移入归档${dirtyHint}。`, `✓ Cancelled and archived${dirtyHint}.`),
        });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleCopyContinue = (wp: Workpack) => {
    const cmd = continueCommand(wp.name);
    copyTextSafe(cmd);
    setNotice({ text: t('✓ 已复制续推指令：', '✓ Continue command copied:'), command: cmd });
  };

  const rawGate = selected ? confirmableGate(selected) : null;
  const isViewingHistory = Boolean(selected && viewingStage !== defaultStage);
  // 门禁确认主按钮仅在检视当前活跃待确认阶段时开放，防止回看历史阶段时误确认
  const gate = !isViewingHistory ? rawGate : null;

  const impactedIds = selected ? workpackModuleIds(selected) : [];
  const activeTriggeredGuards = useMemo(
    () => (selected ? triggeredGuardsOf(selected) : []),
    [selected, locale],
  );
  const activeBlockingWps = useMemo(
    () => (selected ? blockingWorkpacksOf(selected, workpacks) : []),
    [selected, workpacks],
  );
  const resolvedBlockingWps = useMemo(
    () => (selected ? resolvedBlockersOf(selected, workpacks) : []),
    [selected, workpacks],
  );
  const supersedesWps = useMemo(() => {
    if (!selected?.relations?.supersedes?.length) return [];
    return selected.relations.supersedes.map((id) => workpackMap.get(id) || ({ name: id, title: id } as Workpack));
  }, [selected, workpackMap]);
  const supersededByWp = useMemo(() => {
    const targetId = selected?.relations?.supersededBy;
    if (!targetId) return null;
    return workpackMap.get(targetId) || ({ name: targetId, title: targetId } as Workpack);
  }, [selected, workpackMap]);

  const hasRelationsStrip =
    activeBlockingWps.length > 0 ||
    resolvedBlockingWps.length > 0 ||
    supersedesWps.length > 0 ||
    Boolean(supersededByWp);

  const displayBlockers = useMemo(() => {
    if (!selected) return [];
    const cleaned = (selected.blockers || [])
      .filter((b) => !(activeTriggeredGuards.length > 0 && b.startsWith('触发历史防线：')))
      .filter((b) => !(activeBlockingWps.length > 0 && b.startsWith('等待前置工作包：')))
      .map((b) => cleanWorkpackSummary(b) || cleanParagraph(b) || b)
      .filter(Boolean);
    if (
      selected.stage === 'build' &&
      selected.progress.tasksTotal > 0 &&
      selected.progress.tasksDone >= selected.progress.tasksTotal &&
      missingRedBeforeGreen(selected) &&
      !cleaned.some((b) => b.includes('先失败后通过') || b.includes('Red-before-Green'))
    ) {
      cleaned.push(t(RED_BEFORE_GREEN_BLOCKER, 'Missing Red-before-Green test run evidence'));
    }
    return cleaned;
  }, [selected, activeTriggeredGuards, activeBlockingWps, locale]);

  const hasTasksOrEvidence = Boolean(
    selected &&
      (selected.progress.tasksTotal > 0 ||
        (selected.tasks && selected.tasks.length > 0) ||
        selected.evidence.red.length > 0 ||
        selected.evidence.green.length > 0 ||
        selected.evidence.regression !== 'none'),
  );

  const selectedResolution = selected ? effectiveResolution(selected) : null;

  const renderImpactAndRationaleCard = (wp: Workpack, showRationale: boolean) => (
    <section className="bw-wp-card" data-section="impact">
      <div className="bw-wp-card-head">
        <h4>
          {showRationale && wp.confirmedRationale?.length
            ? t('影响模块与设计脉络符合性', 'Impacted Modules & Rationale Alignment')
            : t('影响模块', 'Impacted Modules')}
        </h4>
        {impactedIds.length > 0 && (
          <button
            type="button"
            className="bw-primary-link-btn"
            data-action="view-in-blueprint"
            onClick={() => onViewImpactInBlueprint(wp)}
          >
            {t('在蓝图中查看 →', 'View in Blueprint →')}
          </button>
        )}
      </div>
      {impactedIds.length > 0 ? (
        <div className="bw-impact-chips">
          {impactedIds.map((mid) => (
            <span key={mid} className="bw-mod-tag">
              {moduleNameOf(mid)}
            </span>
          ))}
        </div>
      ) : (
        <p className="bw-muted-note">{t('尚未标记波及模块，完成影响评估后自动更新。', 'No impacted modules tagged yet; updated automatically after impact assessment.')}</p>
      )}

      {showRationale && wp.confirmedRationale && wp.confirmedRationale.length > 0 && (
        <div className="bw-wp-rationale-box" data-confirmed-rationale>
          <div className="bw-wp-subhead">{t('已确认模块设计脉络对照', 'Confirmed Module Design Rationale')}</div>
          <ul className="bw-wp-rationale-list">
            {wp.confirmedRationale.map((cr) => (
              <li key={cr.moduleId}>
                <strong>{cr.moduleName}{t('：', ': ')}</strong>
                <span>
                  {[cr.solution, cr.design]
                    .filter(Boolean)
                    .map((s) => cleanWorkpackSummary(s))
                    .join(' · ')}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );

  const renderTasksEvidenceCard = (wp: Workpack) => (
    <section className="bw-wp-card" data-section="tasks-evidence">
      <div className="bw-wp-card-head">
        <h4>{t('任务与测试证据', 'Tasks & Test Evidence')}</h4>
        <span className="bw-muted-note">
          {t(`任务 ${wp.progress.tasksDone}/${wp.progress.tasksTotal}`, `Tasks ${wp.progress.tasksDone}/${wp.progress.tasksTotal}`)}
        </span>
      </div>
      <div className="bw-evidence-row">
        <span className="bw-evidence-pill" data-evidence-red-green>
          {t('测试回执：', 'Test runs: ')}{evidenceText(wp)}
        </span>
        <span className={`bw-evidence-pill reg-${wp.evidence.regression}`}>
          {t('最小回归：', 'Minimal regression: ')}
          {wp.evidence.regression === 'passed'
            ? t('已通过', 'Passed')
            : wp.evidence.regression === 'failed'
              ? t('未通过', 'Failed')
              : t('待运行', 'Pending')}
        </span>
      </div>

      {wp.tasks && wp.tasks.length > 0 ? (
        <ul className="bw-wp-task-list">
          {wp.tasks.map((task, idx) => (
            <li key={idx} className={task.done ? 'is-done' : ''}>
              <span className="bw-task-mark">{task.done ? '✓' : '○'}</span>
              <span>{cleanWorkpackSummary(task.text) || task.text}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="bw-muted-note">{t('规格确认后拆解测试先行任务清单。', 'Test-first tasks will be broken down once the spec is confirmed.')}</p>
      )}
    </section>
  );

  const renderGateStamps = (wp: Workpack) => (
    <div className="bw-gate-stamps">
      {isSingleGateWorkpack(wp) ? (
        wp.gates.scope && wp.gateStatus?.scope !== 'stale' ? (
          <span className="bw-stamp-pill">{t(`复盘已由 ${wp.gates.scope.by} 确认`, `Review confirmed by ${wp.gates.scope.by}`)}</span>
        ) : wp.gateStatus?.scope === 'stale' || wp.gateStatus?.spec === 'stale' ? (
          <span className="bw-stamp-pill is-stale">{t('复盘已修改，待重新确认', 'Review edited — re-confirm required')}</span>
        ) : null
      ) : (
        <>
          {wp.gates.scope && (
            <span className="bw-stamp-pill">{t(`范围已由 ${wp.gates.scope.by} 确认`, `Scope confirmed by ${wp.gates.scope.by}`)}</span>
          )}
          {wp.gates.spec && wp.gateStatus?.spec !== 'stale' && (
            <span className="bw-stamp-pill">{t(`规格已由 ${wp.gates.spec.by} 确认`, `Spec confirmed by ${wp.gates.spec.by}`)}</span>
          )}
          {wp.gateStatus?.spec === 'stale' && (
            <span className="bw-stamp-pill is-stale">{t('规格已修改，待重新确认', 'Spec edited — re-confirm required')}</span>
          )}
        </>
      )}
    </div>
  );

  const renderEventsCard = () => (
    <section className="bw-wp-card" data-section="events">
      <h4>{t('实时动态', 'Live Activity')}</h4>
      {workpackEvents.length > 0 ? (
        <ul className="bw-compact-list">
          {workpackEvents.map((ev) => (
            <li key={ev.eventId}>{humanText(ev.summary || ev.step || t('状态更新', 'Status update'), 72)}</li>
          ))}
        </ul>
      ) : (
        <p className="bw-muted-note">{t('暂无新的施工动态', 'No recent build activity')}</p>
      )}
    </section>
  );

  const renderBenchmarkCard = (wp: Workpack) => {
    const bm: WorkpackBenchmark | null | undefined = wp.benchmark || wp.evidence?.benchmark;
    if (!bm && wp.kind !== 'tune') return null;
    const unit = bm?.unit ? ` ${bm.unit}` : '';
    const improved = bm
      ? bm.direction === 'higher'
        ? bm.deltaPct > 0
        : bm.deltaPct < 0
      : false;
    return (
      <section className="bw-wp-card" data-section="benchmark" data-benchmark-card>
        <div className="bw-wp-card-head">
          <h4>{t('基准指标演进', 'Benchmark Trend')}</h4>
          {bm && (
            <span className={`bw-align-badge ${improved ? 'tone-aligned' : 'tone-orphan'}`}>
              {bm.deltaPct > 0 ? `+${bm.deltaPct}%` : `${bm.deltaPct}%`} · {t(`共 ${bm.rounds} 轮`, `${bm.rounds} ${bm.rounds === 1 ? 'round' : 'rounds'}`)}
              {bm.rollbacks > 0 ? t(`（回滚 ${bm.rollbacks} 次）`, ` (${bm.rollbacks} ${bm.rollbacks === 1 ? 'rollback' : 'rollbacks'})`) : ''}
            </span>
          )}
        </div>
        {bm ? (
          <div className="bw-metric-grid">
            <div className="bw-metric-cell">
              <span>{t('度量指标', 'Metric')}</span>
              <strong>{bm.metricName}</strong>
            </div>
            <div className="bw-metric-cell">
              <span>{t('首轮基线', 'Baseline')}</span>
              <strong>{`${bm.baselineValue}${unit}`}</strong>
            </div>
            <div className="bw-metric-cell">
              <span>{t('当前最优', 'Best')}</span>
              <strong className={improved ? 'tone-aligned' : ''}>{`${bm.bestValue}${unit}`}</strong>
            </div>
            <div className="bw-metric-cell">
              <span>{t('最新实测', 'Latest')}</span>
              <strong>{`${bm.latestValue}${unit}`}</strong>
            </div>
          </div>
        ) : (
          <p className="bw-muted-note">
            {t(
              '尚未记录调优基准，实跑时附加度量参数即可对比首轮基线与最新实测变化。',
              'No benchmark recorded yet. Attach metric measurements during test runs to compare against baseline.',
            )}
          </p>
        )}
      </section>
    );
  };

  const renderHygieneCard = (wp: Workpack) => {
    const hyg: WorkpackHygiene | null | undefined = wp.hygiene;
    if (!hyg) return null;
    const slimmed = hyg.netLines < 0;
    const netText = slimmed
      ? t(`净瘦身 ${Math.abs(hyg.netLines)} 行`, `Net -${Math.abs(hyg.netLines)} lines`)
      : hyg.netLines === 0
        ? t('净行数为 0', 'Net 0 lines')
        : t(`净增 +${hyg.netLines} 行`, `Net +${hyg.netLines} lines`);
    return (
      <section className="bw-wp-card" data-section="hygiene" data-hygiene-card>
        <div className="bw-wp-card-head">
          <h4>{t('代码净度摘要（Unslop）', 'Code Hygiene (Unslop)')}</h4>
          <span className={`bw-align-badge ${hyg.clean ? 'tone-aligned' : 'tone-orphan'}`}>
            {hyg.clean ? t('✓ 零冗余异味', '✓ Clean') : t('待收尾减法去噪', 'Cleanup recommended')}
          </span>
        </div>
        <div className="bw-evidence-row">
          <span className="bw-evidence-pill">{`+${hyg.addedLines} / -${hyg.deletedLines}`}</span>
          <span className={`bw-evidence-pill ${slimmed ? 'reg-passed' : ''}`}>{netText}</span>
          <span className="bw-evidence-pill">
            {t(
              `裸吞异常 ${hyg.bareExceptCount} · 透传包装 ${hyg.trivialWrapperCount}`,
              `Bare except ${hyg.bareExceptCount} · Trivial wrappers ${hyg.trivialWrapperCount}`,
            )}
          </span>
        </div>
        {hyg.warnings && hyg.warnings.length > 0 && (
          <ul className="bw-compact-list">
            {hyg.warnings.map((w, idx) => (
              <li key={idx}>{cleanWorkpackSummary(w) || w}</li>
            ))}
          </ul>
        )}
      </section>
    );
  };

  const renderBlindAuditCard = (wp: Workpack) => {
    const ba: WorkpackBlindAudit | null | undefined = wp.blindAudit;
    if (!wp.requiresBlindAudit && !ba) return null;
    const status = ba?.status || 'pending';
    const badgeLabel =
      status === 'passed'
        ? t('✓ 独立盲审通过', '✓ Blind Audit Passed')
        : status === 'blocked'
          ? t('✕ 独立盲审阻断', '✕ Blind Audit Blocked')
          : status === 'stale'
            ? t('↻ 源码变动待重审', '↻ Code Changed — Re-audit Needed')
            : t('待独立盲审', 'Pending Blind Audit');
    const badgeTone =
      status === 'passed' ? 'tone-aligned' : status === 'blocked' ? 'tone-drift' : 'tone-orphan';
    return (
      <section className="bw-wp-card" data-section="blind-audit" data-blind-audit-card>
        <div className="bw-wp-card-head">
          <h4>{t('无上下文独立盲审', 'Context-Free Blind Audit')}</h4>
          <span className={`bw-align-badge ${badgeTone}`}>{badgeLabel}</span>
        </div>
        {ba?.summary && <p className="bw-body-text">{cleanWorkpackSummary(ba.summary)}</p>}
        {ba && ba.blockingFindings.length > 0 && (
          <ul className="bw-compact-list bw-audit-blocking-list">
            {ba.blockingFindings.map((f, idx) => (
              <li key={`bf-${idx}`}>{t('阻断问题：', 'Blocker: ')}{cleanWorkpackSummary(f) || f}</li>
            ))}
          </ul>
        )}
        {ba && ba.scenarios.length > 0 ? (
          <ul className="bw-compact-list">
            {ba.scenarios.map((s, idx) => (
              <li key={`sc-${idx}`}>{t('挑刺场景：', 'Adversarial case: ')}{cleanWorkpackSummary(s) || s}</li>
            ))}
          </ul>
        ) : (
          <p className="bw-muted-note">
            {t(
              '跨模块高风险变更需由独立只读盲审子代理核验异常与幂等边界后登记回执。',
              'High-risk cross-module changes require an independent read-only blind audit to verify edge cases and idempotency.',
            )}
          </p>
        )}
      </section>
    );
  };

  return (
    <div className="bw-view-stack" id="workboard-view">
      {latestDiffSummary && (
        <DiffSummaryCard
          id="blueprint-diff-banner"
          title={t('最新蓝图快照对比摘要', 'Latest Blueprint Snapshot Diff')}
          summary={latestDiffSummary}
        />
      )}

      <div className="bw-workboard-toolbar">
        <div>
          <h2>{t('演进看板', 'Evolution Workboard')}</h2>
          <p className="bw-muted-note">
            {t(
              `按工作包风险轨道动态推进评估、规格、施工与验收闭环 · 当前承载：${effectiveAdapter === 'openspec' ? 'OpenSpec' : '内置模式'}`,
              `Advance assessment, spec, build, and verification by risk track · Adapter: ${effectiveAdapter === 'openspec' ? 'OpenSpec' : 'Built-in'}`,
            )}
          </p>
        </div>
        <div className="bw-workboard-toolbar-actions">
          <button
            type="button"
            className={`bw-btn bw-sdd-pill-btn ${sddConfigOpen ? 'is-open' : ''}`}
            data-sdd-config-toggle
            data-sdd-badge={effectiveAdapter}
            onClick={() => setSddConfigOpen((v) => !v)}
          >
            <span>{t(`SDD：${effectiveAdapter === 'openspec' ? 'OpenSpec' : '内置模式'}`, `SDD: ${effectiveAdapter === 'openspec' ? 'OpenSpec' : 'Built-in'}`)}</span>
            {effectiveAdapter === 'openspec' && (sddConfig?.openspecGuidanceSynced ?? workpackAdapter?.openspecGuidanceSynced) && (
              <span className="bw-sdd-synced-dot" title={t('协作指引已注入', 'Collaboration guidance synced')}>✓</span>
            )}
          </button>
          {!isReadOnly && onExportOfflineHtml && (
            <button
              type="button"
              className="bw-btn"
              onClick={async () => {
                const msg = await onExportOfflineHtml();
                setNotice({ text: msg });
              }}
            >
              {t('导出离线快照', 'Export Offline Snapshot')}
            </button>
          )}
        </div>
      </div>

      {sddConfigOpen && (
        <section className="bw-sdd-config-card" data-sdd-configurator>
          <div className="bw-wp-card-head">
            <div>
              <strong>{t('SDD 框架与 OpenSpec 双向桥接配置', 'SDD Adapter & OpenSpec Bridge Settings')}</strong>
              <p className="bw-muted-note">
                {t(
                  '切换新工作包默认承载适配器，已登记的存量工作包继续按各自原目录无损读取。',
                  'Switch the default adapter for new workpacks. Existing workpacks continue to load from their original locations.',
                )}
              </p>
            </div>
            <button type="button" className="bw-mini-btn" onClick={() => setSddConfigOpen(false)}>
              {t('收起配置', 'Close')}
            </button>
          </div>

          <div className="bw-archive-mode-tabs">
            <label className="bw-radio-pill">
              <input
                type="radio"
                name="bw-sdd-adapter"
                checked={sddAdapterDraft === 'openspec'}
                onChange={() => setSddAdapterDraft('openspec')}
              />
              <span>{t('OpenSpec 模式', 'OpenSpec Mode')}</span>
            </label>
            <label className="bw-radio-pill">
              <input
                type="radio"
                name="bw-sdd-adapter"
                checked={sddAdapterDraft === 'builtin'}
                onChange={() => setSddAdapterDraft('builtin')}
              />
              <span>{t('零依赖内置模式', 'Zero-Dependency Built-in')}</span>
            </label>
          </div>

          {sddAdapterDraft === 'builtin' && (
            <label className="bw-field-label">
              {t('内置工作包承载相对目录', 'Built-in Workpack Directory')}
              <input
                type="text"
                className="bw-input"
                value={sddBuiltinRoot}
                onChange={(e) => setSddBuiltinRoot(e.target.value)}
                placeholder=".boundwright/workpacks/items"
              />
            </label>
          )}

          <label className="bw-escaped-check-row">
            <input
              type="checkbox"
              checked={sddAutoSync}
              onChange={(e) => setSddAutoSync(e.target.checked)}
            />
            <span>{t('自动扫描并幂等纳管工作区 OpenSpec 活跃与归档变更', 'Auto-scan and adopt active & archived OpenSpec changes')}</span>
          </label>

          {isReadOnly && (
            <div className="bw-readonly-box" data-sdd-readonly-command>
              <p className="bw-muted-note">{t('当前为只读离线快照，可在工作区执行以下命令更新配置：', 'Read-only offline snapshot. Run this command in your workspace to update settings:')}</p>
              <code className="bw-cmd-code" data-offline-command>
                {offlineSddConfigCommand({
                  adapter: sddAdapterDraft,
                  ...(sddAdapterDraft === 'builtin' && sddBuiltinRoot.trim()
                    ? { root: sddBuiltinRoot.trim() }
                    : {}),
                  autoSyncOpenspec: sddAutoSync,
                  ...(sddAdapterDraft === 'openspec' ? { syncOpenspec: true, syncGuidance: true } : {}),
                })}
              </code>
            </div>
          )}

          <div className="bw-draft-form-actions">
            <button
              type="button"
              className="bw-btn is-primary"
              data-action="save-sdd-config"
              disabled={busy}
              onClick={() => handleApplySddConfig()}
            >
              {isReadOnly ? t('复制配置命令', 'Copy Config Command') : t('保存承载配置', 'Save Settings')}
            </button>
            <button
              type="button"
              className="bw-btn"
              data-action="sync-openspec-changes"
              disabled={busy}
              onClick={() => handleApplySddConfig({ syncOpenspec: true })}
            >
              {t('同步存量 OpenSpec 变更', 'Sync OpenSpec Changes')}
            </button>
            <button
              type="button"
              className="bw-btn"
              data-action="sync-openspec-guidance"
              disabled={busy}
              onClick={() => handleApplySddConfig({ syncGuidance: true })}
            >
              {(sddConfig?.openspecGuidanceSynced ?? workpackAdapter?.openspecGuidanceSynced)
                ? t('重新同步Boundwright协作指引（已注入）', 'Re-sync Boundwright Guidance (Synced)')
                : t('注入Boundwright协作指引', 'Sync Boundwright Guidance')}
            </button>
          </div>
        </section>
      )}

      <section className="bw-workpack-create-guide" aria-label={t('创建工作包', 'Create workpack')} data-workpack-create-guide>
        <div>
          <p className="bw-muted-note">
            {isReadOnly
              ? t('离线快照为只读。请在目标项目的 Agent 对话中创建工作包。', 'Offline snapshot is read-only. Create workpacks from your project\'s Agent conversation.')
              : t('在当前项目的 Agent 对话中创建工作包。', 'Create a workpack from this project\'s Agent conversation.')}
          </p>
          <p className="bw-workpack-create-command">
            {isEn ? (
              <>Send <code className="bw-cmd-code">{WORKPACK_CREATION_PROMPT}</code> and tell your Agent what you want to change.</>
            ) : (
              <>发送 <code className="bw-cmd-code">{WORKPACK_CREATION_PROMPT}</code> 后，告诉 Agent 你想改什么。</>
            )}
          </p>
        </div>
        <button
          type="button"
          className="bw-btn"
          data-action="copy-workpack-create-prompt"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(WORKPACK_CREATION_PROMPT);
              setCreationCopyMessage(t('已复制创建指令', 'Command copied'));
            } catch {
              setCreationCopyMessage(t('剪贴板不可用，可选中指令手动复制。', 'Clipboard unavailable — select and copy manually.'));
            }
          }}
        >
          {t('复制创建指令', 'Copy Command')}
        </button>
        {creationCopyMessage && <p className="bw-muted-note" role="status">{creationCopyMessage}</p>}
      </section>

      {workpacks.length === 0 ? (
        <section className="bw-empty-workboard" id="workboard-empty">
          <strong>{t('当前尚无立项的工作包', 'No workpacks created yet')}</strong>
        </section>
      ) : (
        <div className="bw-workboard-layout">
          {/* 左侧分组列表 */}
          <aside className="bw-workpack-list" id="workpack-list" aria-label={t('工作包列表', 'Workpack list')}>
            <div className="bw-wp-group" data-group="active">
              <div className="bw-wp-group-title">{t(`进行中（${activeList.length}）`, `Active (${activeList.length})`)}</div>
              {activeList.length === 0 ? (
                <p className="bw-muted-note bw-wp-empty-hint">{t('暂无进行中的工作包', 'No active workpacks')}</p>
              ) : (
                <ul className="bw-wp-items">
                  {activeList.map((wp) => {
                    const isBlocked = isBlockedByActiveWorkpack(wp, workpacks);
                    const wpTrack = deriveWorkpackTrack(wp);
                    const modHint =
                      wp.impactModuleIds?.length > 0
                        ? wp.impactModuleIds.map(moduleNameOf).join(t('、', ', '))
                        : '';
                    const originSub = cleanWorkpackSummary(wp.origin?.summary) || modHint;
                    const statusSub = isBlocked ? t('等待前置修复', 'Blocked by prerequisite') : stageStatusText(wp);
                    const subText = originSub ? `${originSub} · ${statusSub}` : statusSub;
                    return (
                      <li key={wp.name}>
                        <button
                          type="button"
                          data-workpack-item={wp.name}
                          className={`bw-wp-item-btn ${selected?.name === wp.name ? 'is-active' : ''} ${isBlocked ? 'is-blocked' : ''}`}
                          onClick={() => onSelectWorkpack(wp.name)}
                        >
                          <div className="bw-wp-item-top">
                            <div className="bw-wp-item-tags">
                              <span className={`bw-kind-badge kind-${wp.kind}`}>
                                {KIND_LABEL[wp.kind]}
                              </span>
                              <span className={`bw-track-pill track-${wpTrack}`} data-track-badge={wpTrack}>
                                {TRACK_LABEL[wpTrack]}
                              </span>
                            </div>
                            <div className="bw-wp-item-tags">
                              {isBlocked && (
                                <span className="bw-blocked-pill" data-blocked-badge>
                                  {t('等待前置修复', 'Blocked')}
                                </span>
                              )}
                              <span className="bw-stage-tag">{STAGE_LABEL[wp.stage]}</span>
                            </div>
                          </div>
                          <EllipsisText as="div" lines={2} className="bw-wp-item-title" text={wp.title} />
                          <EllipsisText as="div" className="bw-wp-item-sub" text={subText} />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            <div className="bw-wp-group" data-group="archived">
              <div className="bw-wp-group-title">{t(`已归档（${archivedList.length}）`, `Archived (${archivedList.length})`)}</div>
              {archivedList.length === 0 ? (
                <p className="bw-muted-note bw-wp-empty-hint">{t('暂无已归档工作包', 'No archived workpacks')}</p>
              ) : (
                <ul className="bw-wp-items">
                  {archivedList.map((wp) => {
                    const res = effectiveResolution(wp) || 'completed';
                    const targetId = wp.relations?.supersededBy;
                    const targetWp = targetId ? workpackMap.get(targetId) : null;
                    return (
                      <li key={wp.name}>
                        <button
                          type="button"
                          data-workpack-item={wp.name}
                          className={`bw-wp-item-btn is-archived ${selected?.name === wp.name ? 'is-active' : ''}`}
                          onClick={() => onSelectWorkpack(wp.name)}
                        >
                          <div className="bw-wp-item-top">
                            <span className={`bw-kind-badge kind-${wp.kind}`}>
                              {KIND_LABEL[wp.kind]}
                            </span>
                            <span
                              className={`bw-stage-tag is-done is-res-${res}`}
                              data-resolution-badge={res}
                            >
                              {ARCHIVE_RESOLUTION_LABEL[res]}
                            </span>
                          </div>
                          <EllipsisText as="div" lines={2} className="bw-wp-item-title" text={wp.title} />
                          {res === 'superseded' && targetId && (
                            <div className="bw-wp-item-sub">
                              {t('已并入：', 'Merged into: ')}{targetWp ? targetWp.title : targetId}
                            </div>
                          )}
                          {res === 'cancelled' && wp.archiveReason && (
                            <EllipsisText
                              as="div"
                              className="bw-wp-item-sub"
                              text={t(`关闭原因：${cleanWorkpackSummary(wp.archiveReason)}`, `Reason: ${cleanWorkpackSummary(wp.archiveReason)}`)}
                            />
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </aside>

          {/* 右侧工作包详情 */}
          {selected && (
            <section className="bw-workpack-detail" id="workpack-detail" data-workpack={selected.name}>
              <header className="bw-wp-detail-head">
                <div>
                  <div className="bw-wp-detail-badges">
                    <span className={`bw-kind-badge kind-${selected.kind}`}>
                      {KIND_LABEL[selected.kind]}
                    </span>
                    <span
                      className={`bw-track-pill track-${deriveWorkpackTrack(selected)}`}
                      data-detail-track={deriveWorkpackTrack(selected)}
                    >
                      {TRACK_LABEL[deriveWorkpackTrack(selected)]}
                    </span>
                    {selected.kind === 'fix' &&
                      selected.fixMode &&
                      selected.fixMode !== 'standard' && (
                        <span className="bw-fixmode-pill" data-fix-mode-badge>
                          {FIX_MODE_BADGE_LABEL[selected.fixMode]}
                        </span>
                      )}
                    <span className="bw-adapter-pill">
                      {selected.adapter === 'openspec' ? 'OpenSpec' : t('内置模式', 'Built-in')}
                    </span>
                    <span className="bw-stage-tag">
                      {selected.stage === 'done' && selectedResolution
                        ? ARCHIVE_RESOLUTION_LABEL[selectedResolution]
                        : STAGE_LABEL[selected.stage]}
                    </span>
                    {renderGateStamps(selected)}
                  </div>
                  <h3>{selected.title}</h3>
                  {selected.origin?.summary && (
                    <p className="bw-muted-note">{cleanWorkpackSummary(selected.origin.summary)}</p>
                  )}
                </div>

                {selected.stage !== 'done' && (
                  <div className="bw-wp-detail-actions">
                    {gate && (
                      <button
                        type="button"
                        className="bw-btn is-primary"
                        data-action="confirm-gate"
                        data-gate={gate}
                        disabled={busy || Boolean(!isReadOnly && gitSync?.freezeActions)}
                        onClick={() => handleConfirm(selected, gate)}
                      >
                        {gateActionLabel(selected, gate)}
                      </button>
                    )}

                    <button
                      type="button"
                      className={`bw-btn ${!gate ? 'is-primary' : ''}`}
                      data-action="launch-workpack"
                      disabled={busy}
                      onClick={() => handleLaunch(selected)}
                    >
                      {capabilities.canLaunchConversation
                        ? t('交给 Agent 推进', 'Continue with Agent')
                        : t('交给 Agent 推进（复制指令）', 'Continue with Agent (Copy)')}
                    </button>

                    {capabilities.canLaunchConversation && (
                      <button
                        type="button"
                        className="bw-btn"
                        data-action="copy-continue"
                        onClick={() => handleCopyContinue(selected)}
                      >
                        {t('复制续推指令', 'Copy Command')}
                      </button>
                    )}

                    <button
                      type="button"
                      className="bw-btn"
                      data-action="toggle-archive-panel"
                      onClick={() => setArchiveOpen((v) => !v)}
                    >
                      {archiveOpen ? t('收起归档', 'Close Archive') : t('归档 / 合并关闭', 'Archive / Close')}
                    </button>
                  </div>
                )}
              </header>

              {/* 阻塞与替代双向关联跳转条 */}
              {hasRelationsStrip && (
                <div className="bw-relation-strip" data-relation-strip>
                  {activeBlockingWps.map((b) => (
                    <button
                      key={`blk-${b.name}`}
                      type="button"
                      className="bw-relation-pill is-blocking"
                      onClick={() => onSelectWorkpack(b.name)}
                    >
                      {t(`前置阻塞：${b.title}（${STAGE_LABEL[b.stage]}）→`, `Blocked by: ${b.title} (${STAGE_LABEL[b.stage]}) →`)}
                    </button>
                  ))}
                  {activeBlockingWps.length === 0 &&
                    resolvedBlockingWps.map((b) => (
                      <button
                        key={`blk-done-${b.name}`}
                        type="button"
                        className="bw-relation-pill is-resolved"
                        onClick={() => onSelectWorkpack(b.name)}
                      >
                        {t(`前置修复已归档：${b.title} · 可继续推进 →`, `Prerequisite archived: ${b.title} · Ready to proceed →`)}
                      </button>
                    ))}
                  {supersedesWps.map((s) => (
                    <button
                      key={`sup-${s.name}`}
                      type="button"
                      className="bw-relation-pill"
                      onClick={() => onSelectWorkpack(s.name)}
                    >
                      {t('替代自：', 'Supersedes: ')}{s.title}
                    </button>
                  ))}
                  {supersededByWp && (
                    <button
                      type="button"
                      className="bw-relation-pill is-superseded-by"
                      onClick={() => onSelectWorkpack(supersededByWp.name)}
                    >
                      {t('已并入：', 'Merged into: ')}{supersededByWp.title} →
                    </button>
                  )}
                </div>
              )}

              {/* 内联归档 / 合并关闭操作面板 */}
              {archiveOpen && selected.stage !== 'done' && (
                <form
                  className="bw-archive-panel"
                  data-archive-panel
                  onSubmit={(e) => handleSubmitArchive(e, selected)}
                >
                  <div className="bw-archive-mode-tabs">
                    <label className="bw-radio-pill">
                      <input
                        type="radio"
                        name="bw-archive-mode"
                        checked={archiveMode === 'superseded'}
                        disabled={mergeCandidates.length === 0}
                        onChange={() => setArchiveMode('superseded')}
                      />
                      <span>{t('并入已有工作包', 'Merge into Existing Workpack')}</span>
                    </label>
                    <label className="bw-radio-pill">
                      <input
                        type="radio"
                        name="bw-archive-mode"
                        checked={archiveMode === 'cancelled'}
                        onChange={() => setArchiveMode('cancelled')}
                      />
                      <span>{t('直接关闭', 'Cancel Workpack')}</span>
                    </label>
                  </div>

                  {archiveMode === 'superseded' && mergeCandidates.length > 0 ? (
                    <div className="bw-create-grid">
                      <label className="bw-field-label">
                        {t('选择承接的目标工作包', 'Target Workpack')}
                        <select
                          className="bw-select"
                          value={archiveTarget}
                          onChange={(e) => setArchiveTarget(e.target.value)}
                        >
                          {mergeCandidates.map((c) => (
                            <option key={c.name} value={c.name}>
                              {t(`${c.title}（${STAGE_LABEL[c.stage]}）`, `${c.title} (${STAGE_LABEL[c.stage]})`)}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="bw-field-label">
                        {t('合并备注（可选）', 'Merge Note (optional)')}
                        <input
                          type="text"
                          className="bw-input"
                          value={archiveReason}
                          onChange={(e) => setArchiveReason(e.target.value)}
                          placeholder={t('例如：与主重构工作包一并推进', 'e.g., Combined into main refactor workpack')}
                        />
                      </label>
                    </div>
                  ) : (
                    <label className="bw-field-label">
                      {t('一句话关闭原因（必填）', 'Cancellation Reason (required)')}
                      <input
                        type="text"
                        className="bw-input"
                        value={archiveReason}
                        onChange={(e) => setArchiveReason(e.target.value)}
                        placeholder={t('例如：范围已被其他方案覆盖，无需单独施工', 'e.g., Covered by another solution, no longer needed')}
                        required
                      />
                    </label>
                  )}

                  <p className="bw-muted-note">
                    {t(
                      '归档后将自动终止该工作包的独立施工边界；若工作区已有半成品改动，请由承接工作包纳管或手动还原。',
                      'Archiving ends this workpack\'s isolated write boundary. Any uncommitted edits should be adopted by the target workpack or reverted.',
                    )}
                  </p>

                  <div className="bw-draft-form-actions">
                    <button type="submit" className="bw-btn is-primary" disabled={busy}>
                      {archiveMode === 'superseded' ? t('确认并入归档', 'Confirm Merge & Archive') : t('确认关闭归档', 'Confirm Cancel & Archive')}
                    </button>
                    <button type="button" className="bw-btn" onClick={() => setArchiveOpen(false)}>
                      {t('取消', 'Cancel')}
                    </button>
                  </div>
                </form>
              )}

              {notice && (
                <div className="bw-feedback-note" role="status" data-workboard-notice>
                  <span>{notice.text}</span>
                  {notice.command && (
                    <code className="bw-cmd-code" data-offline-command>
                      {notice.command}
                    </code>
                  )}
                </div>
              )}

              {/* 内聚演进轨触碰公开入口或跨界自动升挡置顶横幅 */}
              {(selected.escalatedToSpec ||
                ((selected.kind === 'tune' || selected.kind === 'refactor') &&
                  (selected.boundary?.interceptCount || 0) > 0)) && (
                <div className="bw-callout-box is-drift bw-escalation-banner" data-escalation-banner>
                  <div>
                    <strong>{t('内聚快车道已触发边界保护升挡：', 'Cohesive fast-track escalated by boundary protection: ')}</strong>
                    <span>
                      {cleanWorkpackSummary(selected.escalationReason) ||
                        t(
                          '施工触碰模块公开交接入口或跨模块契约，已自动挂起等待确认接口规格。',
                          'Edits touched a public module interface or cross-module contract — paused pending interface spec confirmation.',
                        )}
                    </span>
                  </div>
                  {selected.stage !== 'done' &&
                    (rawGate === 'spec' ? (
                      <button
                        type="button"
                        className="bw-btn is-primary"
                        data-action="confirm-escalation-spec"
                        disabled={busy || Boolean(!isReadOnly && gitSync?.freezeActions)}
                        onClick={() => handleConfirm(selected, 'spec')}
                      >
                        {t('升挡确认规格', 'Confirm Escalated Spec')}
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="bw-mini-btn is-recommend"
                        data-action="draft-escalation-spec"
                        onClick={() => handleLaunch(selected)}
                      >
                        {t('让 Agent 补写接口规格', 'Ask Agent to Draft Spec')}
                      </button>
                    ))}
                </div>
              )}

              {/* 按演进轨道动态生成的真实步骤进度条（2–4 步，无跳过空壳步） */}
              <div className="bw-stage-stepper" id="workpack-stages" aria-label={t('演进阶段进度', 'Workpack stage progress')}>
                {stageSteps(selected).map((step, idx) => (
                  <button
                    key={step.stage}
                    type="button"
                    data-stage={step.stage}
                    data-stage-state={step.state}
                    data-stage-viewing={viewingStage === step.stage ? 'true' : undefined}
                    className={`bw-stage-step is-${step.state} ${viewingStage === step.stage ? 'is-viewing' : ''}`}
                    onClick={() => setViewingStage(step.stage as InspectableStage)}
                  >
                    <span className="bw-stage-num">{step.state === 'done' ? '✓' : idx + 1}</span>
                    <span className="bw-stage-label">{step.label}</span>
                  </button>
                ))}
              </div>

              {isViewingHistory && (
                <div className="bw-history-stage-banner" data-history-stage-banner role="status">
                  <span>
                    {t(
                      `正在回看「${STAGE_LABEL[viewingStage]}」阶段记录${selected.stage === 'done' ? '（该工作包已归档）' : `（当前活跃阶段：${STAGE_LABEL[selected.stage]}）`}`,
                      `Viewing "${STAGE_LABEL[viewingStage]}" history${selected.stage === 'done' ? ' (workpack archived)' : ` (current stage: ${STAGE_LABEL[selected.stage]})`}`,
                    )}
                  </span>
                  <button
                    type="button"
                    className="bw-mini-btn"
                    data-action="return-current-stage"
                    onClick={() => setViewingStage(defaultStage)}
                  >
                    {t('返回当前阶段', 'Return to Current Stage')}
                  </button>
                </div>
              )}

              {/* 阻断原因 / 施工边界告警与防裂变原地扩权入口 / 防线唤醒 */}
              {(displayBlockers.length > 0 ||
                activeTriggeredGuards.length > 0 ||
                selected.boundary?.baselineChanged ||
                (selected.boundary?.interceptCount || 0) > 0) && (
                <div className="bw-wp-alerts" data-section="blockers">
                  {selected.boundary?.baselineChanged && (
                    <div className="bw-callout-box is-drift">
                      <span>{t('基准已变化：工作区分支提交已偏离施工绑定基准，施工已暂停。', 'Baseline changed: workspace commits diverged from the locked baseline; build paused.')}</span>
                      {!isReadOnly && (
                        <button type="button" className="bw-mini-btn" onClick={onSyncBranch}>
                          {t('同步分支基准', 'Sync Branch Baseline')}
                        </button>
                      )}
                    </div>
                  )}
                  {(selected.boundary?.interceptCount || 0) > 0 && (
                    <div className="bw-callout-box is-drift bw-scope-expand-alert" data-boundary-expand-guide>
                      <div>
                        {t(
                          `写前门禁已拦截 ${selected.boundary!.interceptCount} 次越界修改尝试。若确需一并修改关联模块，请原地增补范围（保留既有任务与红绿记录），切勿重复新建工作包。`,
                          `Pre-write gate blocked ${selected.boundary!.interceptCount} out-of-bounds edit ${selected.boundary!.interceptCount === 1 ? 'attempt' : 'attempts'}. If related modules must be changed, expand scope in-place rather than creating a duplicate workpack.`,
                        )}
                      </div>
                      {selected.stage !== 'done' && (
                        <button
                          type="button"
                          className="bw-mini-btn is-recommend"
                          data-action="expand-current-scope"
                          onClick={() => handleLaunch(selected, expandScopeCommand(selected))}
                        >
                          {t('在当前工作包增补影响范围（推荐）', 'Expand Scope In-Place (Recommended)')}
                        </button>
                      )}
                    </div>
                  )}
                  {activeTriggeredGuards.length > 0 && (
                    <div className="bw-callout-box is-drift bw-guard-wakeup-box" data-triggered-guards>
                      <strong>{t(`实跑失败唤醒历史回归防线（${activeTriggeredGuards.length}）`, `Test failure triggered regression guards (${activeTriggeredGuards.length})`)}</strong>
                      <ul className="bw-guard-wakeup-list">
                        {activeTriggeredGuards.map((g) => (
                          <li key={g.key} data-triggered-guard-item>
                            <div>{t('触发场景：', 'Scenario: ')}{g.scenario}</div>
                            {g.reason && <div>{t('防护原因：', 'Guard rationale: ')}{g.reason}</div>}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {displayBlockers.map((b, idx) => (
                    <div key={idx} className="bw-blocker-chip">
                      {t('当前待办：', 'Blocker: ')}{b}
                    </div>
                  ))}
                </div>
              )}

              {/* ==================== 按检视阶段（viewingStage）动态切换主舞台焦点 ==================== */}

              {viewingStage === 'assess' && (
                <>
                  {/* 痛点原声与现场截图 / 待撰写评估引导卡 */}
                  {(selected.painPoint ||
                    (selected.attachments && selected.attachments.length > 0) ||
                    (!selected.docs?.assess && selected.stage === 'assess')) && (
                    <section className="bw-wp-card bw-wp-focus-card" data-section="pain-context">
                      <div className="bw-wp-card-head">
                        <h4>{t('立项痛点与现场截图', 'Problem Context & Screenshots')}</h4>
                        {!selected.docs?.assess && selected.stage === 'assess' && (
                          <span className="bw-muted-note">
                            {t(
                              '下一步：点击右上角「交给 Agent 推进」，Agent 将自动读取痛点与截图起草评估',
                              'Next: click "Continue with Agent" to draft the impact assessment from this context.',
                            )}
                          </span>
                        )}
                      </div>

                      {selected.painPoint && (
                        <p className="bw-body-text bw-pain-quote">{cleanWorkpackSummary(selected.painPoint)}</p>
                      )}

                      {selected.attachments && selected.attachments.length > 0 && (
                        <AttachmentGallery
                          attachments={selected.attachments}
                          canOpenFile={capabilities.canOpenWorkspaceFile}
                          onPreview={(img) => setLightboxImage(img)}
                          onOpenFile={onOpenWorkspaceFile}
                        />
                      )}

                      {!selected.docs?.assess && selected.stage === 'assess' && (
                        <div className="bw-context-supplement" data-assess-empty-guide>
                          <textarea
                            className="bw-textarea"
                            rows={2}
                            data-pain-point-input
                            value={editPainPoint}
                            onChange={(e) => setEditPainPoint(e.target.value)}
                            onPaste={(e) => handleClipboardPaste(e, editAttachments, setEditAttachments)}
                            placeholder={t(
                              '补充痛点背景或直接粘贴剪贴板截图，帮助 Agent 一次写准影响范围…',
                              'Add problem context or paste screenshots to help the Agent scope impact accurately…',
                            )}
                          />
                          <div className="bw-attachment-row">
                            <label className="bw-attachment-picker" data-attachment-picker>
                              <span>{t('+ 粘贴或添加截图', '+ Paste or Add Screenshot')}</span>
                              <input
                                type="file"
                                accept="image/png,image/jpeg,image/webp,image/gif"
                                multiple
                                className="bw-sr-only"
                                onChange={(e) => {
                                  const files = Array.from(e.target.files || []);
                                  void appendImageFiles(files, editAttachments, setEditAttachments);
                                  e.target.value = '';
                                }}
                              />
                            </label>
                            {editAttachments.map((att, idx) => (
                              <span key={`${att.name}-${idx}`} className="bw-pending-shot-chip">
                                <span>{att.name}</span>
                                <button
                                  type="button"
                                  className="bw-chip-remove"
                                  onClick={() =>
                                    setEditAttachments((prev) => prev.filter((_, i) => i !== idx))
                                  }
                                >
                                  ×
                                </button>
                              </span>
                            ))}
                            <button
                              type="button"
                              className="bw-btn"
                              disabled={busy || (!editPainPoint.trim() && editAttachments.length === 0)}
                              onClick={() => handleSaveContext(selected)}
                            >
                              {t('保存痛点与截图', 'Save Context')}
                            </button>
                          </div>
                        </div>
                      )}
                    </section>
                  )}

                  {/* 完整影响评估 / 漏测复盘正文 */}
                  <section className="bw-wp-card bw-wp-focus-card" data-section="assess-doc">
                    <div className="bw-wp-card-head">
                      <h4>{isSingleGateWorkpack(selected) ? t('漏测复盘摘要', 'Escaped-Defect Review') : t('影响评估全文', 'Impact Assessment')}</h4>
                      {renderGateStamps(selected)}
                    </div>
                    {selected.assessText ? (
                      <StructuredDocReader markdown={selected.assessText} />
                    ) : selected.assessSummary ? (
                      <p className="bw-body-text">{cleanWorkpackSummary(selected.assessSummary)}</p>
                    ) : (
                      <p className="bw-muted-note">
                        {t(
                          '尚无影响评估正文，点击右上角「交给 Agent 推进」自动调研影响模块并生成完整评估说明。',
                          'No impact assessment yet. Click "Continue with Agent" to analyze impacted modules and draft the assessment.',
                        )}
                      </p>
                    )}
                  </section>

                  {/* 影响模块与设计脉络符合性对照 */}
                  {renderImpactAndRationaleCard(selected, true)}

                  {/* 仅当已存在历史任务或实跑记录时展示，避免评估初期渲染空白测试噪音卡 */}
                  {hasTasksOrEvidence && renderTasksEvidenceCard(selected)}
                </>
              )}

              {viewingStage === 'spec' && (
                <>
                  {selectedResultSummary && (
                    <DiffSummaryCard
                      title={
                        selectedResultSummary.hasRegression
                          ? t('固化验收未通过 · 快照存在回退', 'Verification Failed · Snapshot Regression')
                          : t('固化验收结果 · 蓝图演进摘要', 'Verification Result · Blueprint Diff')
                      }
                      summary={selectedResultSummary}
                    />
                  )}

                  {/* 规格设计全文主焦点 */}
                  <section className="bw-wp-card bw-wp-focus-card" data-section="spec">
                    <div className="bw-wp-card-head">
                      <h4>{isSingleGateWorkpack(selected) ? t('漏测复盘摘要', 'Escaped-Defect Review') : t('规格设计与验收标准', 'Spec Design & Acceptance Criteria')}</h4>
                      {renderGateStamps(selected)}
                    </div>
                    {selected.specText ? (
                      <>
                        <StructuredDocReader markdown={selected.specText} />
                        <details className="bw-subtle-details" data-spec-full>
                          <summary>{t('展开规格全文（原始文档）', 'Expand Raw Spec Document')}</summary>
                          <pre className="bw-spec-pre">{selected.specText}</pre>
                        </details>
                      </>
                    ) : selected.specSummary || selected.assessSummary ? (
                      <p className="bw-body-text">
                        {cleanWorkpackSummary(selected.specSummary || selected.assessSummary)}
                      </p>
                    ) : (
                      <p className="bw-muted-note">
                        {t(
                          '尚无规格设计文档，点击右上角「交给 Agent 推进」编写目标业务规则、流转变化与测试先行任务。',
                          'No spec document yet. Click "Continue with Agent" to author target rules, transitions, and test-first tasks.',
                        )}
                      </p>
                    )}
                  </section>

                  <div className="bw-wp-sections-grid">
                    {renderImpactAndRationaleCard(selected, false)}
                    {hasTasksOrEvidence && renderTasksEvidenceCard(selected)}
                  </div>

                  {workpackEvents.length > 0 && renderEventsCard()}
                </>
              )}

              {viewingStage === 'build' && (
                <>
                  {selectedResultSummary && (
                    <DiffSummaryCard
                      title={
                        selectedResultSummary.hasRegression
                          ? t('固化验收未通过 · 快照存在回退', 'Verification Failed · Snapshot Regression')
                          : t('固化验收结果 · 蓝图演进摘要', 'Verification Result · Blueprint Diff')
                      }
                      summary={selectedResultSummary}
                    />
                  )}

                  {/* 测试与施工主焦点：任务清单、基准趋势与代码净度证据 */}
                  {renderBenchmarkCard(selected)}
                  {renderTasksEvidenceCard(selected)}
                  {renderHygieneCard(selected)}
                  {selected.blindAudit && renderBlindAuditCard(selected)}

                  <div className="bw-wp-sections-grid">
                    {renderImpactAndRationaleCard(selected, false)}
                    {renderEventsCard()}
                  </div>
                </>
              )}

              {viewingStage === 'verify' && (
                <>
                  {selected.stage === 'done' && selectedResolution && (
                    <section
                      className={`bw-wp-card bw-resolution-banner is-res-${selectedResolution}`}
                      data-archive-resolution-banner={selectedResolution}
                    >
                      <div className="bw-wp-card-head">
                        <strong>
                          {selectedResolution === 'completed'
                            ? t('✓ 已通过最小回归与蓝图快照验收归档', '✓ Verified & Archived (Minimal Regression & Snapshot Passed)')
                            : selectedResolution === 'superseded'
                              ? t(`⇄ 已并入工作包：${supersededByWp ? supersededByWp.title : ''}`, `⇄ Merged into workpack: ${supersededByWp ? supersededByWp.title : ''}`)
                              : t('✕ 该工作包已人工关闭归档', '✕ Workpack manually cancelled and archived')}
                        </strong>
                        {selectedResolution === 'superseded' && supersededByWp && (
                          <button
                            type="button"
                            className="bw-primary-link-btn"
                            onClick={() => onSelectWorkpack(supersededByWp.name)}
                          >
                            {t('跳转到承接工作包 →', 'Open Target Workpack →')}
                          </button>
                        )}
                      </div>
                      {selected.archiveReason && (
                        <p className="bw-body-text">{cleanWorkpackSummary(selected.archiveReason)}</p>
                      )}
                    </section>
                  )}

                  {selectedResultSummary && (
                    <DiffSummaryCard
                      title={
                        selectedResultSummary.hasRegression
                          ? t('固化验收未通过 · 快照存在回退', 'Verification Failed · Snapshot Regression')
                          : t('固化验收结果 · 蓝图演进摘要', 'Verification Result · Blueprint Diff')
                      }
                      summary={selectedResultSummary}
                    />
                  )}

                  {renderBenchmarkCard(selected)}
                  {(selected.hygiene || selected.requiresBlindAudit || selected.blindAudit) && (
                    <div className="bw-wp-sections-grid">
                      {renderHygieneCard(selected)}
                      {renderBlindAuditCard(selected)}
                    </div>
                  )}

                  <div className="bw-wp-sections-grid">
                    {renderTasksEvidenceCard(selected)}
                    {renderImpactAndRationaleCard(selected, false)}
                  </div>

                  {workpackEvents.length > 0 && renderEventsCard()}
                </>
              )}
            </section>
          )}
        </div>
      )}

      {/* 截图大图灯箱 */}
      {lightboxImage && (
        <div
          className="bw-lightbox-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={t(`预览截图 ${lightboxImage.name}`, `Preview screenshot ${lightboxImage.name}`)}
          onClick={() => setLightboxImage(null)}
        >
          <div className="bw-lightbox-card" onClick={(e) => e.stopPropagation()}>
            <div className="bw-wp-card-head">
              <strong>{lightboxImage.name}</strong>
              <button type="button" className="bw-btn" onClick={() => setLightboxImage(null)}>
                {t('关闭预览', 'Close Preview')}
              </button>
            </div>
            <img src={lightboxImage.dataUrl} alt={lightboxImage.name} className="bw-lightbox-img" />
          </div>
        </div>
      )}
    </div>
  );
}
