import React from 'react';
import type { GitSyncState, IrModule } from '../types';
import type { RuntimeMode, WorkspaceSummary } from '../runtime/types';
import { GitSyncBanner } from './GitSyncBanner';

export type WorkbenchTab = 'blueprint' | 'workboard';

export function resolveProjectTitle(
  projectName: string | undefined,
  currentWorkspace?: string,
  workspaces?: WorkspaceSummary[],
  fallbackTitle?: string,
): string {
  const matched = currentWorkspace
    ? workspaces?.find((w) => w.path === currentWorkspace)
    : undefined;
  const folderName =
    matched?.name ||
    (currentWorkspace
      ? currentWorkspace
          .replace(/[\\/]+$/, '')
          .split(/[\\/]/)
          .pop() || ''
      : '');
  const cleanProjectName = (projectName || '').trim();
  if (
    cleanProjectName &&
    cleanProjectName !== '未初始化仓库' &&
    cleanProjectName !== 'workspace'
  ) {
    return cleanProjectName;
  }
  if (folderName) {
    return folderName;
  }
  return (fallbackTitle || '').trim() || 'Boundwright';
}

export function formatWorkspaceOptionLabel(
  ws: WorkspaceSummary,
  all: WorkspaceSummary[],
): string {
  const baseName = (ws.name || '').trim() || ws.path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || ws.path;
  const hasDuplicateName =
    all.filter((item) => ((item.name || '').trim() || item.path.split(/[\\/]/).pop()) === baseName)
      .length > 1;
  if (!hasDuplicateName) {
    return baseName;
  }
  const parts = ws.path.replace(/[\\/]+$/, '').split(/[\\/]/).filter(Boolean);
  const parent = parts.length >= 2 ? parts[parts.length - 2] : '';
  return parent ? `${baseName}（${parent}）` : baseName;
}

interface WorkbenchShellProps {
  title: string;
  activeTab: WorkbenchTab;
  activeWorkpackCount: number;
  runtimeMode: RuntimeMode;
  gitSync: GitSyncState | null;
  modules: IrModule[];
  syncingBranch: boolean;
  currentWorkspace?: string;
  workspaces?: WorkspaceSummary[];
  switchingWorkspace?: boolean;
  onSelectTab: (tab: WorkbenchTab) => void;
  onSyncBranch: () => void;
  onSelectWorkspace?: (workspacePath: string) => void;
  notification?: React.ReactNode;
  children: React.ReactNode;
}

export function WorkbenchShell({
  title,
  activeTab,
  activeWorkpackCount,
  runtimeMode,
  gitSync,
  modules,
  syncingBranch,
  currentWorkspace,
  workspaces,
  switchingWorkspace = false,
  onSelectTab,
  onSyncBranch,
  onSelectWorkspace,
  notification,
  children,
}: WorkbenchShellProps) {
  const runtimeBadgeLabel =
    runtimeMode === 'mcp-app'
      ? 'IDE 原生面板'
      : runtimeMode === 'live'
        ? '实时守护服务'
        : '离线只读快照';

  const canSwitchProject =
    runtimeMode === 'mcp-app' &&
    Boolean(onSelectWorkspace) &&
    Array.isArray(workspaces) &&
    workspaces.length > 1;

  return (
    <div className="bw-app-shell" id="workbench-shell">
      <header className="bw-topbar">
        <div className="bw-topbar-brand">
          <span className="bw-brand-dot" />
          <div className="bw-topbar-title-group">
            <h1
              className="bw-project-title"
              data-project-title
              title={currentWorkspace || undefined}
            >
              {title}
            </h1>
            {canSwitchProject && workspaces && (
              <select
                className="bw-project-switcher"
                data-project-switcher
                aria-label="切换项目"
                value={currentWorkspace || workspaces[0]?.path || ''}
                disabled={switchingWorkspace}
                onChange={(ev) => {
                  const nextPath = ev.target.value;
                  if (nextPath && nextPath !== currentWorkspace) {
                    onSelectWorkspace?.(nextPath);
                  }
                }}
              >
                {workspaces.map((ws) => (
                  <option key={ws.path} value={ws.path}>
                    {formatWorkspaceOptionLabel(ws, workspaces)}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>

        <nav className="bw-workspace-nav" id="workspace-tabs" aria-label="操作台视图切换">
          <button
            type="button"
            data-workspace="blueprint"
            className={`bw-ws-tab ${activeTab === 'blueprint' ? 'is-active' : ''}`}
            onClick={() => onSelectTab('blueprint')}
          >
            <span>全景蓝图</span>
          </button>

          <button
            type="button"
            data-workspace="workboard"
            className={`bw-ws-tab ${activeTab === 'workboard' ? 'is-active' : ''}`}
            onClick={() => onSelectTab('workboard')}
          >
            <span>演进看板</span>
            {activeWorkpackCount > 0 && (
              <span className="bw-ws-count" data-workboard-count>
                {activeWorkpackCount}
              </span>
            )}
          </button>
        </nav>

        <div className="bw-topbar-controls">
          <span className={`bw-runtime-pill mode-${runtimeMode}`} id="runtime-mode-badge">
            {runtimeBadgeLabel}
          </span>
        </div>
      </header>

      {notification && <div className="bw-notification-anchor">{notification}</div>}

      <GitSyncBanner
        gitSync={gitSync}
        modules={modules}
        runtimeMode={runtimeMode}
        syncing={syncingBranch}
        onSyncBranch={onSyncBranch}
      />

      <main className="bw-main-container">{children}</main>
    </div>
  );
}
