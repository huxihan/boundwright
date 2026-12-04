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
  WorkpackFixMode,
  WorkpackHygiene,
  WorkpackKind,
  WorkpackOrigin,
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
  offlineCreateCommand,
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
      reject(new Error(`仅支持图片格式截图（${file.name || '未知文件'}）`));
      return;
    }
    if (file.size > MAX_PASTE_IMAGE_BYTES) {
      reject(new Error(`单张截图不能超过 2 MiB（${file.name || '截图'}）`));
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('读取本地截图失败'));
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
            title={`点击放大查看 ${att.name}`}
          >
            <img src={att.dataUrl} alt={att.name} className="bw-shot-thumb-img" />
            <span className="bw-shot-thumb-caption">{att.name}</span>
          </button>
        ) : (
          <div key={att.path || att.name} className="bw-shot-fallback" data-attachment-fallback>
            <span className="bw-shot-fallback-title">现场截图：{att.name}</span>
            <code className="bw-inline-code">{att.path}</code>
            {canOpenFile && onOpenFile && (
              <button
                type="button"
                className="bw-mini-btn"
                onClick={() => onOpenFile(att.path)}
              >
                在工作区打开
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
              回退：{line}
            </li>
          ))}
          {summary.progressLines.slice(0, 6).map((line, idx) => (
            <li key={`prog-${idx}`} className="is-progress">
              进展：{line}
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
  onCreateWorkpack: (input: {
    title: string;
    kind: WorkpackKind;
    fixMode?: WorkpackFixMode | null;
    origin: WorkpackOrigin;
    painPoint?: string;
    attachments?: WorkpackAttachmentInput[];
    blockedBy?: string[];
    supersedes?: string[];
    archiveSuperseded?: boolean;
  }) => Promise<{ workpack?: Workpack; readOnly?: boolean; command?: string; message?: string; error?: string }>;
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
  initialCreatingOpen?: boolean;
  initialNewKind?: WorkpackKind;
  initialEscaped?: boolean;
  initialNewTitle?: string;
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
  onCreateWorkpack,
  onUpdateWorkpackContext,
  onConfirmGate,
  onArchiveWorkpack,
  onConfigureSdd,
  onLaunchWorkpack,
  onSyncBranch,
  onExportOfflineHtml,
  onOpenWorkspaceFile,
  initialCreatingOpen = false,
  initialNewKind = 'feature',
  initialEscaped = false,
  initialNewTitle = '',
  initialViewingStage,
  initialArchiveOpen = false,
  initialSddConfigOpen = false,
}: WorkboardViewProps) {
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
  const [creatingOpen, setCreatingOpen] = useState(initialCreatingOpen);
  const [newTitle, setNewTitle] = useState(initialNewTitle);
  const [newKind, setNewKind] = useState<WorkpackKind>(initialNewKind);
  const [newEscaped, setNewEscaped] = useState(initialNewKind === 'fix' ? initialEscaped : false);
  const [newModules, setNewModules] = useState<string[]>([]);
  const [newPainPoint, setNewPainPoint] = useState('');
  const [newAttachments, setNewAttachments] = useState<WorkpackAttachmentInput[]>([]);
  const [newBlockedBy, setNewBlockedBy] = useState<string>('');
  const [newSupersedes, setNewSupersedes] = useState<string>('');
  const [newArchiveSuperseded, setNewArchiveSuperseded] = useState(true);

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
    [blueprintDiff, ir],
  );

  const selectedResultSummary = useMemo(
    () => (selected?.resultDiff ? summarizeBlueprintDiff(selected.resultDiff, ir) : null),
    [selected?.resultDiff, ir],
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
    return m ? cleanModuleName(m) : mid || '未命名模块';
  };

  const newFixMode: WorkpackFixMode | undefined =
    newKind === 'fix' && newEscaped ? 'escaped' : undefined;

  const appendImageFiles = async (
    files: File[],
    current: WorkpackAttachmentInput[],
    setter: React.Dispatch<React.SetStateAction<WorkpackAttachmentInput[]>>,
  ) => {
    if (files.length === 0) return;
    if (current.length + files.length > MAX_ATTACHMENTS) {
      setNotice({ text: `单个工作包最多附带 ${MAX_ATTACHMENTS} 张现场截图。` });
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

  const handleSubmitNew = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim()) return;
    const origin: WorkpackOrigin = {
      moduleIds: newModules,
      refs: [],
      summary: newModules.length
        ? `涉及模块：${newModules.map(moduleNameOf).join('、')}`
        : '从演进看板直接立项',
    };
    const blockedBy = newBlockedBy ? [newBlockedBy] : undefined;
    const supersedes = newSupersedes ? [newSupersedes] : undefined;
    const painPoint = newPainPoint.trim() || undefined;
    if (isReadOnly) {
      const cmd = offlineCreateCommand({
        title: newTitle.trim(),
        kind: newKind,
        fixMode: newFixMode,
        origin,
        painPoint,
        blockedBy,
        supersedes,
        archiveSuperseded: Boolean(supersedes && newArchiveSuperseded),
      });
      copyTextSafe(cmd);
      setNotice({
        text: '当前为只读离线快照，请复制以下命令在工作区创建工作包：',
        command: cmd,
      });
      return;
    }
    setBusy(true);
    try {
      const res = await onCreateWorkpack({
        title: newTitle.trim(),
        kind: newKind,
        ...(newFixMode ? { fixMode: newFixMode } : {}),
        origin,
        ...(painPoint ? { painPoint } : {}),
        ...(newAttachments.length > 0 ? { attachments: newAttachments } : {}),
        ...(blockedBy ? { blockedBy } : {}),
        ...(supersedes ? { supersedes, archiveSuperseded: newArchiveSuperseded } : {}),
      });
      if (res.error) {
        setNotice({ text: res.error });
      } else if (res.readOnly && res.command) {
        setNotice({ text: res.message || '当前为只读离线快照：', command: res.command });
      } else {
        setCreatingOpen(false);
        setNewTitle('');
        setNewEscaped(false);
        setNewModules([]);
        setNewPainPoint('');
        setNewAttachments([]);
        setNewBlockedBy('');
        setNewSupersedes('');
        if (res.workpack) onSelectWorkpack(res.workpack.name);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleSaveContext = async (wp: Workpack) => {
    const cleanPain = editPainPoint.trim();
    if (isReadOnly || !onUpdateWorkpackContext) {
      const cmd = offlineContextCommand(wp.name, { painPoint: cleanPain });
      copyTextSafe(cmd);
      setNotice({
        text: '请复制以下命令补充工作包痛点上下文：',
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
        setNotice({ text: res.message || '当前为只读离线快照：', command: res.command });
      } else {
        setEditAttachments([]);
        setNotice({ text: '✓ 已保存痛点描述与现场截图，可点击「交给 Agent 推进」起草正式影响评估。' });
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
        text: '当前为只读离线快照，请复制以下命令在工作区更新 SDD 配置：',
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
        setNotice({ text: res.message || '当前为只读离线快照：', command: res.command });
      } else if (extra?.syncGuidance) {
        setNotice({ text: '✓ 已向工作区 OpenSpec 配置非破坏性注入筑界托管协作指引。' });
      } else if (extra?.syncOpenspec) {
        const count = res.syncedChanges?.length || 0;
        setNotice({
          text:
            count > 0
              ? `✓ 已幂等扫描并纳管 ${count} 个存量 OpenSpec 变更。`
              : '✓ 已完成 OpenSpec 变更扫描，所有目录均在看板纳管中。',
        });
      } else {
        setNotice({
          text: `✓ 已更新工作区 SDD 承载模式为「${sddAdapterDraft === 'openspec' ? 'OpenSpec' : '内置模式'}」。`,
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
        text: '当前为只读离线快照，请复制以下命令在工作区确认门禁：',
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
        setNotice({ text: res.message || '当前为只读离线快照：', command: res.command });
      } else {
        setNotice({
          text: isSingleGateWorkpack(wp)
            ? '✓ 已确认漏测复盘，进入测试与施工阶段。'
            : wp.escalatedToSpec && gate === 'spec'
              ? '✓ 已完成升挡规格确认，放宽边界恢复施工。'
              : gate === 'scope'
                ? '✓ 已确认影响范围，进入规格设计阶段。'
                : '✓ 已确认规格，进入测试与施工阶段。',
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
        text: '当前为只读离线快照，请复制指令粘贴到 Agent 会话：',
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
              ? '✓ 已拉起 Agent 会话在当前工作包原地增补影响范围。'
              : '✓ 已拉起新的 Agent 会话继续推进该工作包。'),
        });
      } else {
        copyTextSafe(res.shortCommand || shortCmd);
        setNotice({
          text: res.message || '已复制指令，粘贴到任意 Agent 会话即可继续：',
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
      setNotice({ text: '请选择要并入的目标工作包。' });
      return;
    }
    if (archiveMode === 'cancelled' && !archiveReason.trim()) {
      setNotice({ text: '直接关闭工作包时请填写一句话关闭原因。' });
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
        text: '当前为只读离线快照，请复制以下命令在工作区执行归档：',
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
        setNotice({ text: res.message || '当前为只读离线快照：', command: res.command });
      } else {
        setArchiveOpen(false);
        setArchiveReason('');
        const dirtyHint = res.hasDirtyWorkspace
          ? '（检测到工作区仍有未提交代码，请由承接工作包统一纳管或还原）'
          : '';
        setNotice({
          text:
            archiveMode === 'superseded'
              ? `✓ 已并入目标工作包并归档${dirtyHint}。`
              : `✓ 已关闭并移入归档${dirtyHint}。`,
        });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleCopyContinue = (wp: Workpack) => {
    const cmd = continueCommand(wp.name);
    copyTextSafe(cmd);
    setNotice({ text: '✓ 已复制续推指令：', command: cmd });
  };

  const toggleNewModule = (mid: string) => {
    setNewModules((prev) => (prev.includes(mid) ? prev.filter((x) => x !== mid) : [...prev, mid]));
  };

  const rawGate = selected ? confirmableGate(selected) : null;
  const isViewingHistory = Boolean(selected && viewingStage !== defaultStage);
  // 门禁确认主按钮仅在检视当前活跃待确认阶段时开放，防止回看历史阶段时误确认
  const gate = !isViewingHistory ? rawGate : null;

  const impactedIds = selected ? workpackModuleIds(selected) : [];
  const activeTriggeredGuards = useMemo(
    () => (selected ? triggeredGuardsOf(selected) : []),
    [selected],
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
      !cleaned.some((b) => b.includes('先失败后通过'))
    ) {
      cleaned.push(RED_BEFORE_GREEN_BLOCKER);
    }
    return cleaned;
  }, [selected, activeTriggeredGuards, activeBlockingWps]);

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
        <h4>{showRationale && wp.confirmedRationale?.length ? '影响模块与设计脉络符合性' : '影响模块'}</h4>
        {impactedIds.length > 0 && (
          <button
            type="button"
            className="bw-primary-link-btn"
            data-action="view-in-blueprint"
            onClick={() => onViewImpactInBlueprint(wp)}
          >
            在蓝图中查看 →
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
        <p className="bw-muted-note">尚未标记波及模块，完成影响评估后自动更新。</p>
      )}

      {showRationale && wp.confirmedRationale && wp.confirmedRationale.length > 0 && (
        <div className="bw-wp-rationale-box" data-confirmed-rationale>
          <div className="bw-wp-subhead">已确认模块设计脉络对照</div>
          <ul className="bw-wp-rationale-list">
            {wp.confirmedRationale.map((cr) => (
              <li key={cr.moduleId}>
                <strong>{cr.moduleName}：</strong>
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
        <h4>任务与测试证据</h4>
        <span className="bw-muted-note">
          任务 {wp.progress.tasksDone}/{wp.progress.tasksTotal}
        </span>
      </div>
      <div className="bw-evidence-row">
        <span className="bw-evidence-pill" data-evidence-red-green>
          测试回执：{evidenceText(wp)}
        </span>
        <span className={`bw-evidence-pill reg-${wp.evidence.regression}`}>
          最小回归：
          {wp.evidence.regression === 'passed'
            ? '已通过'
            : wp.evidence.regression === 'failed'
              ? '未通过'
              : '待运行'}
        </span>
      </div>

      {wp.tasks && wp.tasks.length > 0 ? (
        <ul className="bw-wp-task-list">
          {wp.tasks.map((t, idx) => (
            <li key={idx} className={t.done ? 'is-done' : ''}>
              <span className="bw-task-mark">{t.done ? '✓' : '○'}</span>
              <span>{cleanWorkpackSummary(t.text) || t.text}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="bw-muted-note">规格确认后拆解测试先行任务清单。</p>
      )}
    </section>
  );

  const renderGateStamps = (wp: Workpack) => (
    <div className="bw-gate-stamps">
      {isSingleGateWorkpack(wp) ? (
        wp.gates.scope && wp.gateStatus?.scope !== 'stale' ? (
          <span className="bw-stamp-pill">复盘已由 {wp.gates.scope.by} 确认</span>
        ) : wp.gateStatus?.scope === 'stale' || wp.gateStatus?.spec === 'stale' ? (
          <span className="bw-stamp-pill is-stale">复盘已修改，待重新确认</span>
        ) : null
      ) : (
        <>
          {wp.gates.scope && (
            <span className="bw-stamp-pill">范围已由 {wp.gates.scope.by} 确认</span>
          )}
          {wp.gates.spec && wp.gateStatus?.spec !== 'stale' && (
            <span className="bw-stamp-pill">规格已由 {wp.gates.spec.by} 确认</span>
          )}
          {wp.gateStatus?.spec === 'stale' && (
            <span className="bw-stamp-pill is-stale">规格已修改，待重新确认</span>
          )}
        </>
      )}
    </div>
  );

  const renderEventsCard = () => (
    <section className="bw-wp-card" data-section="events">
      <h4>实时动态</h4>
      {workpackEvents.length > 0 ? (
        <ul className="bw-compact-list">
          {workpackEvents.map((ev) => (
            <li key={ev.eventId}>{humanText(ev.summary || ev.step || '状态更新', 72)}</li>
          ))}
        </ul>
      ) : (
        <p className="bw-muted-note">暂无新的施工动态</p>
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
          <h4>基准指标演进</h4>
          {bm && (
            <span className={`bw-align-badge ${improved ? 'tone-aligned' : 'tone-orphan'}`}>
              {bm.deltaPct > 0 ? `+${bm.deltaPct}%` : `${bm.deltaPct}%`} · 共 {bm.rounds} 轮
              {bm.rollbacks > 0 ? `（回滚 ${bm.rollbacks} 次）` : ''}
            </span>
          )}
        </div>
        {bm ? (
          <div className="bw-metric-grid">
            <div className="bw-metric-cell">
              <span>度量指标</span>
              <strong>{bm.metricName}</strong>
            </div>
            <div className="bw-metric-cell">
              <span>首轮基线</span>
              <strong>{`${bm.baselineValue}${unit}`}</strong>
            </div>
            <div className="bw-metric-cell">
              <span>当前最优</span>
              <strong className={improved ? 'tone-aligned' : ''}>{`${bm.bestValue}${unit}`}</strong>
            </div>
            <div className="bw-metric-cell">
              <span>最新实测</span>
              <strong>{`${bm.latestValue}${unit}`}</strong>
            </div>
          </div>
        ) : (
          <p className="bw-muted-note">
            尚未记录调优基准，实跑时附加度量参数即可对比首轮基线与最新实测变化。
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
      ? `净瘦身 ${Math.abs(hyg.netLines)} 行`
      : hyg.netLines === 0
        ? '净行数为 0'
        : `净增 +${hyg.netLines} 行`;
    return (
      <section className="bw-wp-card" data-section="hygiene" data-hygiene-card>
        <div className="bw-wp-card-head">
          <h4>代码净度摘要（Unslop）</h4>
          <span className={`bw-align-badge ${hyg.clean ? 'tone-aligned' : 'tone-orphan'}`}>
            {hyg.clean ? '✓ 零冗余异味' : '待收尾减法去噪'}
          </span>
        </div>
        <div className="bw-evidence-row">
          <span className="bw-evidence-pill">{`+${hyg.addedLines} / -${hyg.deletedLines}`}</span>
          <span className={`bw-evidence-pill ${slimmed ? 'reg-passed' : ''}`}>{netText}</span>
          <span className="bw-evidence-pill">
            {`裸吞异常 ${hyg.bareExceptCount} · 透传包装 ${hyg.trivialWrapperCount}`}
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
        ? '✓ 独立盲审通过'
        : status === 'blocked'
          ? '✕ 独立盲审阻断'
          : status === 'stale'
            ? '↻ 源码变动待重审'
            : '待独立盲审';
    const badgeTone =
      status === 'passed' ? 'tone-aligned' : status === 'blocked' ? 'tone-drift' : 'tone-orphan';
    return (
      <section className="bw-wp-card" data-section="blind-audit" data-blind-audit-card>
        <div className="bw-wp-card-head">
          <h4>无上下文独立盲审</h4>
          <span className={`bw-align-badge ${badgeTone}`}>{badgeLabel}</span>
        </div>
        {ba?.summary && <p className="bw-body-text">{cleanWorkpackSummary(ba.summary)}</p>}
        {ba && ba.blockingFindings.length > 0 && (
          <ul className="bw-compact-list bw-audit-blocking-list">
            {ba.blockingFindings.map((f, idx) => (
              <li key={`bf-${idx}`}>阻断问题：{cleanWorkpackSummary(f) || f}</li>
            ))}
          </ul>
        )}
        {ba && ba.scenarios.length > 0 ? (
          <ul className="bw-compact-list">
            {ba.scenarios.map((s, idx) => (
              <li key={`sc-${idx}`}>挑刺场景：{cleanWorkpackSummary(s) || s}</li>
            ))}
          </ul>
        ) : (
          <p className="bw-muted-note">
            跨模块高风险变更需由独立只读盲审子代理核验异常与幂等边界后登记回执。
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
          title="最新蓝图快照对比摘要"
          summary={latestDiffSummary}
        />
      )}

      <div className="bw-workboard-toolbar">
        <div>
          <h2>演进看板</h2>
          <p className="bw-muted-note">
            按工作包风险轨道动态推进评估、规格、施工与验收闭环
            {` · 当前承载：${effectiveAdapter === 'openspec' ? 'OpenSpec' : '内置模式'}`}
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
            <span>{`SDD：${effectiveAdapter === 'openspec' ? 'OpenSpec' : '内置模式'}`}</span>
            {effectiveAdapter === 'openspec' && (sddConfig?.openspecGuidanceSynced ?? workpackAdapter?.openspecGuidanceSynced) && (
              <span className="bw-sdd-synced-dot" title="协作指引已注入">✓</span>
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
              导出离线快照
            </button>
          )}
          <button
            type="button"
            className="bw-btn is-primary"
            data-action="new-workpack"
            onClick={() => setCreatingOpen((v) => !v)}
          >
            {creatingOpen ? '收起新建' : '+ 新建工作包'}
          </button>
        </div>
      </div>

      {sddConfigOpen && (
        <section className="bw-sdd-config-card" data-sdd-configurator>
          <div className="bw-wp-card-head">
            <div>
              <strong>SDD 框架与 OpenSpec 双向桥接配置</strong>
              <p className="bw-muted-note">
                切换新工作包默认承载适配器，已登记的存量工作包继续按各自原目录无损读取。
              </p>
            </div>
            <button type="button" className="bw-mini-btn" onClick={() => setSddConfigOpen(false)}>
              收起配置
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
              <span>OpenSpec 模式</span>
            </label>
            <label className="bw-radio-pill">
              <input
                type="radio"
                name="bw-sdd-adapter"
                checked={sddAdapterDraft === 'builtin'}
                onChange={() => setSddAdapterDraft('builtin')}
              />
              <span>零依赖内置模式</span>
            </label>
          </div>

          {sddAdapterDraft === 'builtin' && (
            <label className="bw-field-label">
              内置工作包承载相对目录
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
            <span>自动扫描并幂等纳管工作区 OpenSpec 活跃与归档变更</span>
          </label>

          {isReadOnly && (
            <div className="bw-readonly-box" data-sdd-readonly-command>
              <p className="bw-muted-note">当前为只读离线快照，可在工作区执行以下命令更新配置：</p>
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
              {isReadOnly ? '复制配置命令' : '保存承载配置'}
            </button>
            <button
              type="button"
              className="bw-btn"
              data-action="sync-openspec-changes"
              disabled={busy}
              onClick={() => handleApplySddConfig({ syncOpenspec: true })}
            >
              同步存量 OpenSpec 变更
            </button>
            <button
              type="button"
              className="bw-btn"
              data-action="sync-openspec-guidance"
              disabled={busy}
              onClick={() => handleApplySddConfig({ syncGuidance: true })}
            >
              {(sddConfig?.openspecGuidanceSynced ?? workpackAdapter?.openspecGuidanceSynced)
                ? '重新同步筑界协作指引（已注入）'
                : '注入筑界协作指引'}
            </button>
          </div>
        </section>
      )}

      {creatingOpen && (
        <form className="bw-create-workpack-card" onSubmit={handleSubmitNew} data-new-workpack-form>
          <div className="bw-create-grid">
            <label className="bw-field-label">
              工作包标题
              <input
                type="text"
                className="bw-input"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="例如：支持优惠券叠加计价"
                required
              />
            </label>
            <label className="bw-field-label">
              工作包类型
              <select
                className="bw-select"
                value={newKind}
                onChange={(e) => {
                  const next = e.target.value as WorkpackKind;
                  setNewKind(next);
                  if (next !== 'fix') setNewEscaped(false);
                }}
              >
                <option value="feature">新功能</option>
                <option value="fix">偏差修复</option>
                <option value="harden">模块硬化</option>
                <option value="tune">性能调优</option>
                <option value="refactor">内聚重构</option>
              </select>
            </label>
          </div>

          {(newKind === 'tune' || newKind === 'refactor') && (
            <p className="bw-muted-note bw-cohesive-hint" data-cohesive-hint>
              单模块已硬化且无脉络冲突时自动进入内聚快车道（免前置审批直达施工，触碰公开交接入口时自动升挡保护）。
            </p>
          )}

          {newKind === 'fix' && (
            <label className="bw-escaped-check-row" data-escaped-option>
              <input
                type="checkbox"
                data-escaped-checkbox
                checked={newEscaped}
                onChange={(e) => setNewEscaped(e.target.checked)}
              />
              <span>真实场景漏测（联调或线上暴露，复盘一次确认即可开工）</span>
            </label>
          )}

          <label className="bw-field-label">
            痛点 / 需求背景描述（可选，支持直接粘贴剪贴板截图）
            <textarea
              className="bw-textarea"
              rows={3}
              data-pain-point-input
              value={newPainPoint}
              onChange={(e) => setNewPainPoint(e.target.value)}
              onPaste={(e) => handleClipboardPaste(e, newAttachments, setNewAttachments)}
              placeholder="写下发现的具体问题、期望体验或复现步骤；可直接按 Ctrl/Cmd + V 粘贴现场截图，Agent 执行时将自动读取。"
            />
          </label>

          <div className="bw-attachment-row">
            <label className="bw-attachment-picker" data-attachment-picker>
              <span>+ 选择或粘贴现场截图（PNG/JPG/WEBP，≤ 2 MiB）</span>
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp,image/gif"
                multiple
                className="bw-sr-only"
                onChange={(e) => {
                  const files = Array.from(e.target.files || []);
                  void appendImageFiles(files, newAttachments, setNewAttachments);
                  e.target.value = '';
                }}
              />
            </label>
            {newAttachments.length > 0 && (
              <div className="bw-pending-shots">
                {newAttachments.map((att, idx) => (
                  <span key={`${att.name}-${idx}`} className="bw-pending-shot-chip">
                    {att.dataUrl && <img src={att.dataUrl} alt={att.name} className="bw-mini-shot" />}
                    <span>{att.name}</span>
                    <button
                      type="button"
                      className="bw-chip-remove"
                      onClick={() =>
                        setNewAttachments((prev) => prev.filter((_, i) => i !== idx))
                      }
                      aria-label={`移除截图 ${att.name}`}
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>

          {ir.modules.length > 0 && (
            <div className="bw-module-pick-row">
              <span className="bw-muted-note">关联模块（可选）：</span>
              {ir.modules.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className={`bw-chip-toggle ${newModules.includes(m.id) ? 'is-selected' : ''}`}
                  onClick={() => toggleNewModule(m.id)}
                >
                  {cleanModuleName(m)}
                </button>
              ))}
            </div>
          )}

          {activeList.length > 0 && (
            <div className="bw-create-grid bw-relation-inputs">
              <label className="bw-field-label">
                前置依赖工作包（可选）
                <select
                  className="bw-select"
                  value={newBlockedBy}
                  onChange={(e) => setNewBlockedBy(e.target.value)}
                >
                  <option value="">无前置阻塞（可直接推进）</option>
                  {activeList.map((w) => (
                    <option key={w.name} value={w.name}>
                      等待：{w.title}
                    </option>
                  ))}
                </select>
              </label>
              <label className="bw-field-label">
                合并替代已有工作包（可选）
                <select
                  className="bw-select"
                  value={newSupersedes}
                  onChange={(e) => setNewSupersedes(e.target.value)}
                >
                  <option value="">不替代其他工作包</option>
                  {activeList.map((w) => (
                    <option key={w.name} value={w.name}>
                      替代：{w.title}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {newSupersedes && (
            <label className="bw-escaped-check-row">
              <input
                type="checkbox"
                checked={newArchiveSuperseded}
                onChange={(e) => setNewArchiveSuperseded(e.target.checked)}
              />
              <span>立项同时将被替代的原工作包标记为「已并入」并移入归档</span>
            </label>
          )}

          {isReadOnly && newTitle.trim() && (
            <div className="bw-readonly-box" data-readonly-notice>
              <p className="bw-muted-note">当前为只读离线快照，可在工作区执行以下命令创建工作包：</p>
              <code className="bw-cmd-code" data-offline-command>
                {offlineCreateCommand({
                  title: newTitle.trim(),
                  kind: newKind,
                  fixMode: newFixMode,
                  origin: { moduleIds: newModules, refs: [], summary: '' },
                  painPoint: newPainPoint.trim() || undefined,
                  blockedBy: newBlockedBy ? [newBlockedBy] : undefined,
                  supersedes: newSupersedes ? [newSupersedes] : undefined,
                  archiveSuperseded: Boolean(newSupersedes && newArchiveSuperseded),
                })}
              </code>
            </div>
          )}

          <div className="bw-draft-form-actions">
            <button type="submit" className="bw-btn is-primary" disabled={busy || !newTitle.trim()}>
              {isReadOnly ? '复制创建命令' : busy ? '创建中…' : '确认立项'}
            </button>
            <button type="button" className="bw-btn" onClick={() => setCreatingOpen(false)}>
              取消
            </button>
          </div>
        </form>
      )}

      {workpacks.length === 0 ? (
        <section className="bw-empty-workboard" id="workboard-empty">
          <strong>当前尚无立项的工作包</strong>
          <p className="bw-muted-note">
            我们不会自动凑数生成待办。你可以在「全景蓝图」点击任意模块或偏差连线转为工作包，或点击上方「+ 新建工作包」写下痛点与截图立项。
          </p>
        </section>
      ) : (
        <div className="bw-workboard-layout">
          {/* 左侧分组列表 */}
          <aside className="bw-workpack-list" id="workpack-list" aria-label="工作包列表">
            <div className="bw-wp-group" data-group="active">
              <div className="bw-wp-group-title">进行中（{activeList.length}）</div>
              {activeList.length === 0 ? (
                <p className="bw-muted-note bw-wp-empty-hint">暂无进行中的工作包</p>
              ) : (
                <ul className="bw-wp-items">
                  {activeList.map((wp) => {
                    const isBlocked = isBlockedByActiveWorkpack(wp, workpacks);
                    const wpTrack = deriveWorkpackTrack(wp);
                    const modHint =
                      wp.impactModuleIds?.length > 0
                        ? wp.impactModuleIds.map(moduleNameOf).join('、')
                        : '';
                    const originSub = cleanWorkpackSummary(wp.origin?.summary) || modHint;
                    const statusSub = isBlocked ? '等待前置修复' : stageStatusText(wp);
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
                                  等待前置修复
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
              <div className="bw-wp-group-title">已归档（{archivedList.length}）</div>
              {archivedList.length === 0 ? (
                <p className="bw-muted-note bw-wp-empty-hint">暂无已归档工作包</p>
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
                              已并入：{targetWp ? targetWp.title : targetId}
                            </div>
                          )}
                          {res === 'cancelled' && wp.archiveReason && (
                            <EllipsisText
                              as="div"
                              className="bw-wp-item-sub"
                              text={`关闭原因：${cleanWorkpackSummary(wp.archiveReason)}`}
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
                      {selected.adapter === 'openspec' ? 'OpenSpec' : '内置模式'}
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
                      {capabilities.canLaunchConversation ? '交给 Agent 推进' : '交给 Agent 推进（复制指令）'}
                    </button>

                    {capabilities.canLaunchConversation && (
                      <button
                        type="button"
                        className="bw-btn"
                        data-action="copy-continue"
                        onClick={() => handleCopyContinue(selected)}
                      >
                        复制续推指令
                      </button>
                    )}

                    <button
                      type="button"
                      className="bw-btn"
                      data-action="toggle-archive-panel"
                      onClick={() => setArchiveOpen((v) => !v)}
                    >
                      {archiveOpen ? '收起归档' : '归档 / 合并关闭'}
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
                      前置阻塞：{b.title}（{STAGE_LABEL[b.stage]}）→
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
                        前置修复已归档：{b.title} · 可继续推进 →
                      </button>
                    ))}
                  {supersedesWps.map((s) => (
                    <button
                      key={`sup-${s.name}`}
                      type="button"
                      className="bw-relation-pill"
                      onClick={() => onSelectWorkpack(s.name)}
                    >
                      替代自：{s.title}
                    </button>
                  ))}
                  {supersededByWp && (
                    <button
                      type="button"
                      className="bw-relation-pill is-superseded-by"
                      onClick={() => onSelectWorkpack(supersededByWp.name)}
                    >
                      已并入：{supersededByWp.title} →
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
                      <span>并入已有工作包</span>
                    </label>
                    <label className="bw-radio-pill">
                      <input
                        type="radio"
                        name="bw-archive-mode"
                        checked={archiveMode === 'cancelled'}
                        onChange={() => setArchiveMode('cancelled')}
                      />
                      <span>直接关闭</span>
                    </label>
                  </div>

                  {archiveMode === 'superseded' && mergeCandidates.length > 0 ? (
                    <div className="bw-create-grid">
                      <label className="bw-field-label">
                        选择承接的目标工作包
                        <select
                          className="bw-select"
                          value={archiveTarget}
                          onChange={(e) => setArchiveTarget(e.target.value)}
                        >
                          {mergeCandidates.map((c) => (
                            <option key={c.name} value={c.name}>
                              {c.title}（{STAGE_LABEL[c.stage]}）
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="bw-field-label">
                        合并备注（可选）
                        <input
                          type="text"
                          className="bw-input"
                          value={archiveReason}
                          onChange={(e) => setArchiveReason(e.target.value)}
                          placeholder="例如：与主重构工作包一并推进"
                        />
                      </label>
                    </div>
                  ) : (
                    <label className="bw-field-label">
                      一句话关闭原因（必填）
                      <input
                        type="text"
                        className="bw-input"
                        value={archiveReason}
                        onChange={(e) => setArchiveReason(e.target.value)}
                        placeholder="例如：范围已被其他方案覆盖，无需单独施工"
                        required
                      />
                    </label>
                  )}

                  <p className="bw-muted-note">
                    归档后将自动终止该工作包的独立施工边界；若工作区已有半成品改动，请由承接工作包纳管或手动还原。
                  </p>

                  <div className="bw-draft-form-actions">
                    <button type="submit" className="bw-btn is-primary" disabled={busy}>
                      {archiveMode === 'superseded' ? '确认并入归档' : '确认关闭归档'}
                    </button>
                    <button type="button" className="bw-btn" onClick={() => setArchiveOpen(false)}>
                      取消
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
                    <strong>内聚快车道已触发边界保护升挡：</strong>
                    <span>
                      {cleanWorkpackSummary(selected.escalationReason) ||
                        '施工触碰模块公开交接入口或跨模块契约，已自动挂起等待确认接口规格。'}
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
                        升挡确认规格
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="bw-mini-btn is-recommend"
                        data-action="draft-escalation-spec"
                        onClick={() => handleLaunch(selected)}
                      >
                        让 Agent 补写接口规格
                      </button>
                    ))}
                </div>
              )}

              {/* 按演进轨道动态生成的真实步骤进度条（2–4 步，无跳过空壳步） */}
              <div className="bw-stage-stepper" id="workpack-stages" aria-label="演进阶段进度">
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
                    正在回看「{STAGE_LABEL[viewingStage]}」阶段记录
                    {selected.stage === 'done'
                      ? '（该工作包已归档）'
                      : `（当前活跃阶段：${STAGE_LABEL[selected.stage]}）`}
                  </span>
                  <button
                    type="button"
                    className="bw-mini-btn"
                    data-action="return-current-stage"
                    onClick={() => setViewingStage(defaultStage)}
                  >
                    返回当前阶段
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
                      <span>基准已变化：工作区分支提交已偏离施工绑定基准，施工已暂停。</span>
                      {!isReadOnly && (
                        <button type="button" className="bw-mini-btn" onClick={onSyncBranch}>
                          同步分支基准
                        </button>
                      )}
                    </div>
                  )}
                  {(selected.boundary?.interceptCount || 0) > 0 && (
                    <div className="bw-callout-box is-drift bw-scope-expand-alert" data-boundary-expand-guide>
                      <div>
                        写前门禁已拦截 {selected.boundary!.interceptCount} 次越界修改尝试。若确需一并修改关联模块，请原地增补范围（保留既有任务与红绿记录），切勿重复新建工作包。
                      </div>
                      {selected.stage !== 'done' && (
                        <button
                          type="button"
                          className="bw-mini-btn is-recommend"
                          data-action="expand-current-scope"
                          onClick={() => handleLaunch(selected, expandScopeCommand(selected))}
                        >
                          在当前工作包增补影响范围（推荐）
                        </button>
                      )}
                    </div>
                  )}
                  {activeTriggeredGuards.length > 0 && (
                    <div className="bw-callout-box is-drift bw-guard-wakeup-box" data-triggered-guards>
                      <strong>实跑失败唤醒历史回归防线（{activeTriggeredGuards.length}）</strong>
                      <ul className="bw-guard-wakeup-list">
                        {activeTriggeredGuards.map((g) => (
                          <li key={g.key} data-triggered-guard-item>
                            <div>触发场景：{g.scenario}</div>
                            {g.reason && <div>防护原因：{g.reason}</div>}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {displayBlockers.map((b, idx) => (
                    <div key={idx} className="bw-blocker-chip">
                      当前待办：{b}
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
                        <h4>立项痛点与现场截图</h4>
                        {!selected.docs?.assess && selected.stage === 'assess' && (
                          <span className="bw-muted-note">
                            下一步：点击右上角「交给 Agent 推进」，Agent 将自动读取痛点与截图起草评估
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
                            placeholder="补充痛点背景或直接粘贴剪贴板截图，帮助 Agent 一次写准影响范围…"
                          />
                          <div className="bw-attachment-row">
                            <label className="bw-attachment-picker" data-attachment-picker>
                              <span>+ 粘贴或添加截图</span>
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
                              保存痛点与截图
                            </button>
                          </div>
                        </div>
                      )}
                    </section>
                  )}

                  {/* 完整影响评估 / 漏测复盘正文 */}
                  <section className="bw-wp-card bw-wp-focus-card" data-section="assess-doc">
                    <div className="bw-wp-card-head">
                      <h4>{isSingleGateWorkpack(selected) ? '漏测复盘摘要' : '影响评估全文'}</h4>
                      {renderGateStamps(selected)}
                    </div>
                    {selected.assessText ? (
                      <StructuredDocReader markdown={selected.assessText} />
                    ) : selected.assessSummary ? (
                      <p className="bw-body-text">{cleanWorkpackSummary(selected.assessSummary)}</p>
                    ) : (
                      <p className="bw-muted-note">
                        尚无影响评估正文，点击右上角「交给 Agent 推进」自动调研影响模块并生成完整评估说明。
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
                          ? '固化验收未通过 · 快照存在回退'
                          : '固化验收结果 · 蓝图演进摘要'
                      }
                      summary={selectedResultSummary}
                    />
                  )}

                  {/* 规格设计全文主焦点 */}
                  <section className="bw-wp-card bw-wp-focus-card" data-section="spec">
                    <div className="bw-wp-card-head">
                      <h4>{isSingleGateWorkpack(selected) ? '漏测复盘摘要' : '规格设计与验收标准'}</h4>
                      {renderGateStamps(selected)}
                    </div>
                    {selected.specText ? (
                      <>
                        <StructuredDocReader markdown={selected.specText} />
                        <details className="bw-subtle-details" data-spec-full>
                          <summary>展开规格全文（原始文档）</summary>
                          <pre className="bw-spec-pre">{selected.specText}</pre>
                        </details>
                      </>
                    ) : selected.specSummary || selected.assessSummary ? (
                      <p className="bw-body-text">
                        {cleanWorkpackSummary(selected.specSummary || selected.assessSummary)}
                      </p>
                    ) : (
                      <p className="bw-muted-note">
                        尚无规格设计文档，点击右上角「交给 Agent 推进」编写目标业务规则、流转变化与测试先行任务。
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
                          ? '固化验收未通过 · 快照存在回退'
                          : '固化验收结果 · 蓝图演进摘要'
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
                            ? '✓ 已通过最小回归与蓝图快照验收归档'
                            : selectedResolution === 'superseded'
                              ? `⇄ 已并入工作包：${supersededByWp ? supersededByWp.title : ''}`
                              : '✕ 该工作包已人工关闭归档'}
                        </strong>
                        {selectedResolution === 'superseded' && supersededByWp && (
                          <button
                            type="button"
                            className="bw-primary-link-btn"
                            onClick={() => onSelectWorkpack(supersededByWp.name)}
                          >
                            跳转到承接工作包 →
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
                          ? '固化验收未通过 · 快照存在回退'
                          : '固化验收结果 · 蓝图演进摘要'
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
          aria-label={`预览截图 ${lightboxImage.name}`}
          onClick={() => setLightboxImage(null)}
        >
          <div className="bw-lightbox-card" onClick={(e) => e.stopPropagation()}>
            <div className="bw-wp-card-head">
              <strong>{lightboxImage.name}</strong>
              <button type="button" className="bw-btn" onClick={() => setLightboxImage(null)}>
                关闭预览
              </button>
            </div>
            <img src={lightboxImage.dataUrl} alt={lightboxImage.name} className="bw-lightbox-img" />
          </div>
        </div>
      )}
    </div>
  );
}
