import React, { useState } from 'react';
import type { GitSyncState, IrModule } from '../types';
import type { RuntimeMode } from '../runtime/types';
import { cleanModuleName } from '../i18n/humanize';
import { tx, useI18n } from '../i18n/locale';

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
  clean: {
    get badge() { return tx('分支已同步', 'Branch Synced'); },
    tone: 'ok',
    get desc() { return tx('当前分支代码与蓝图保持一致', 'Current branch code matches the blueprint.'); },
  },
  'switched-clean': {
    get badge() { return tx('已跟随切分支', 'Branch Switched'); },
    tone: 'info',
    get desc() { return tx('已切换到当前分支对应的蓝图快照', 'Switched to the blueprint snapshot for this branch.'); },
  },
  dirty: {
    get badge() { return tx('工作区待同步', 'Workspace Dirty'); },
    tone: 'warn',
    get desc() { return tx('检测到本地代码改动，建议完成后刷新蓝图快照', 'Local changes detected; refresh the blueprint snapshot once ready.'); },
  },
  diverged: {
    get badge() { return tx('分支基准已变化', 'Baseline Diverged'); },
    tone: 'danger',
    get desc() { return tx('当前分支提交已偏离蓝图基准，请先同步后再推进施工', 'Branch commits diverged from blueprint baseline — sync before continuing.'); },
  },
  'protected-violation': {
    get badge() { return tx('保护边界告警', 'Protected Zone Alert'); },
    tone: 'danger',
    get desc() { return tx('检测到触碰黑盒保护边界的改动，请先核查恢复', 'Edits touched a black-box protected zone — review and revert first.'); },
  },
};

export function GitSyncBanner({
  gitSync,
  modules,
  runtimeMode,
  syncing,
  onSyncBranch,
}: GitSyncBannerProps) {
  const { tx: t } = useI18n();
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
          <span className="bw-git-drift-tags">{t(`涉及模块：${modNames.join('、')}`, `Affected modules: ${modNames.join(', ')}`)}</span>
        )}
      </div>

      <div className="bw-git-banner-actions">
        {gitSync.freezeActions && (
          <span className="bw-freeze-pill">{t('施工已暂停', 'Build paused')}</span>
        )}

        {(gitSync.mode === 'diverged' || gitSync.mode === 'dirty') && (
          <button
            type="button"
            className="bw-git-sync-btn"
            id="sync-branch-btn"
            disabled={syncing}
            onClick={onSyncBranch}
          >
            {syncing ? t('同步中…', 'Syncing…') : t('同步当前分支蓝图', 'Sync Branch Blueprint')}
          </button>
        )}

        <button
          type="button"
          className="bw-git-cmd-btn"
          onClick={handleCopySyncCmd}
          title={gitSync.syncCommand}
        >
          {copiedCmd ? t('✓ 已复制命令', '✓ Command copied') : t('复制同步命令', 'Copy sync command')}
        </button>
      </div>
    </div>
  );
}
