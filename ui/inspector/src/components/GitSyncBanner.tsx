import React, { useState } from 'react';
import type { GitSyncState } from '../types';
import type { RuntimeMode } from '../runtime/types';

interface GitSyncBannerProps {
  gitSync: GitSyncState | null;
  runtimeMode: RuntimeMode;
  syncing: boolean;
  onSyncBranch: () => void;
}

const MODE_META: Record<
  GitSyncState['mode'],
  { badge: string; tone: 'ok' | 'info' | 'warn' | 'danger' }
> = {
  clean: { badge: '分支已同步', tone: 'ok' },
  'switched-clean': { badge: '已跟随切分支', tone: 'info' },
  dirty: { badge: '工作区待同步', tone: 'warn' },
  diverged: { badge: '分支分叉冻结', tone: 'danger' },
  'protected-violation': { badge: '黑盒禁区告警', tone: 'danger' },
};

export function GitSyncBanner({
  gitSync,
  runtimeMode,
  syncing,
  onSyncBranch,
}: GitSyncBannerProps) {
  const [copiedCmd, setCopiedCmd] = useState(false);

  if (runtimeMode === 'static' || !gitSync) {
    return null;
  }

  const meta = MODE_META[gitSync.mode] || MODE_META.clean;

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
        <span className="bw-git-branch-pill" title="当前工作区 Git 分支与提交基准">
          <span className="bw-git-icon">⎇</span>
          <strong>{gitSync.branch}</strong>
          {gitSync.shortCommit && <code>{gitSync.shortCommit}</code>}
        </span>

        <span className={`bw-git-status-badge tone-${meta.tone}`}>{meta.badge}</span>

        <span className="bw-git-msg">{gitSync.message}</span>

        {gitSync.driftedModules.length > 0 && (
          <span className="bw-git-drift-tags">
            异动模块：{gitSync.driftedModules.join('、')}
          </span>
        )}
      </div>

      <div className="bw-git-banner-actions">
        {gitSync.freezeActions && (
          <span className="bw-freeze-pill" title="为防止基于旧分支基准或越界状态误改代码，已自动冻结改造意图下发">
            已冻结代码改造下发
          </span>
        )}

        {(gitSync.mode === 'diverged' || gitSync.mode === 'dirty') && (
          <button
            type="button"
            className="bw-git-sync-btn"
            id="sync-branch-btn"
            disabled={syncing}
            onClick={onSyncBranch}
          >
            {syncing ? '正在同步分支槽…' : '一键同步当前分支蓝图'}
          </button>
        )}

        {gitSync.mode !== 'clean' && (
          <button
            type="button"
            className="bw-git-cmd-btn"
            onClick={handleCopySyncCmd}
            title={gitSync.syncCommand}
          >
            {copiedCmd ? '✓ 已复制同步命令' : '复制 CLI 命令'}
          </button>
        )}
      </div>
    </div>
  );
}
