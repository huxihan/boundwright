import React, { useState } from 'react';
import type { GitSyncState, IrModule } from '../types';
import type { RuntimeMode } from '../runtime/types';
import { cleanModuleName } from '../i18n/humanize';

interface GitSyncBannerProps {
  gitSync: GitSyncState | null;
  modules: IrModule[];
  runtimeMode: RuntimeMode;
  syncing: boolean;
  onSyncBranch: () => void;
}

const MODE_META: Record<
  GitSyncState['mode'],
  { badge: string; tone: 'ok' | 'info' | 'warn' | 'danger'; desc: string }
> = {
  clean: { badge: '分支已同步', tone: 'ok', desc: '当前分支代码与蓝图保持一致' },
  'switched-clean': { badge: '已跟随切分支', tone: 'info', desc: '已切换到当前分支对应的蓝图快照' },
  dirty: { badge: '工作区待同步', tone: 'warn', desc: '检测到本地代码改动，建议完成后刷新蓝图快照' },
  diverged: { badge: '分支基准已变化', tone: 'danger', desc: '当前分支提交已偏离蓝图基准，请先同步后再推进施工' },
  'protected-violation': { badge: '保护边界告警', tone: 'danger', desc: '检测到触碰黑盒保护边界的改动，请先核查恢复' },
};

export function GitSyncBanner({
  gitSync,
  modules,
  runtimeMode,
  syncing,
  onSyncBranch,
}: GitSyncBannerProps) {
  const [copiedCmd, setCopiedCmd] = useState(false);

  if (runtimeMode === 'static' || !gitSync || gitSync.mode === 'clean') {
    return null;
  }

  const meta = MODE_META[gitSync.mode] || MODE_META.clean;
  const modNames = gitSync.driftedModules
    .map((mid) => {
      const m = modules.find((x) => x.id === mid);
      return m ? cleanModuleName(m) : null;
    })
    .filter((x): x is string => Boolean(x));

  const handleCopySyncCmd = () => {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      navigator.clipboard.writeText(gitSync.syncCommand).catch(() => {});
    }
    setCopiedCmd(true);
    window.setTimeout(() => setCopiedCmd(false), 1800);
  };

  return (
    <div
      className={`bw-git-banner tone-${meta.tone}`}
      id="git-sync-banner"
      data-git-mode={gitSync.mode}
      role="status"
      aria-live="polite"
    >
      <div className="bw-git-banner-main">
        <span className="bw-git-branch-pill">
          <span className="bw-git-icon">⎇</span>
          <strong>{gitSync.branch}</strong>
        </span>

        <span className={`bw-git-status-badge tone-${meta.tone}`}>{meta.badge}</span>

        <span className="bw-git-msg">{meta.desc}</span>

        {modNames.length > 0 && (
          <span className="bw-git-drift-tags">涉及模块：{modNames.join('、')}</span>
        )}
      </div>

      <div className="bw-git-banner-actions">
        {gitSync.freezeActions && (
          <span className="bw-freeze-pill">施工已暂停</span>
        )}

        {(gitSync.mode === 'diverged' || gitSync.mode === 'dirty') && (
          <button
            type="button"
            className="bw-git-sync-btn"
            id="sync-branch-btn"
            disabled={syncing}
            onClick={onSyncBranch}
          >
            {syncing ? '同步中…' : '同步当前分支蓝图'}
          </button>
        )}

        <button
          type="button"
          className="bw-git-cmd-btn"
          onClick={handleCopySyncCmd}
          title={gitSync.syncCommand}
        >
          {copiedCmd ? '✓ 已复制命令' : '复制同步命令'}
        </button>
      </div>
    </div>
  );
}
