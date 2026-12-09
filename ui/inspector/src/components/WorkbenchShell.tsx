import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { GitSyncState, IrModule } from '../types';
import type { RuntimeMode, WorkspaceKind, WorkspaceSummary } from '../runtime/types';
import { GitSyncBanner } from './GitSyncBanner';
import { tx, useI18n } from '../i18n/locale';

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
    cleanProjectName !== 'Uninitialized repository' &&
    cleanProjectName !== 'workspace'
  ) {
    return cleanProjectName;
  }
  if (folderName) {
    return folderName;
  }
  return (fallbackTitle || '').trim() || 'Boundwright';
}

export function resolveWorkspaceKind(
  ws?: WorkspaceSummary | null,
  fallbackIsGroup = false,
): WorkspaceKind {
  if (ws?.isGroupRoot) {
    return 'group';
  }
  if (ws?.workspaceKind === 'group' || ws?.workspaceKind === 'single') {
    return ws.workspaceKind;
  }
  if (ws?.groupId || ws?.inCurrentGroup) {
    return 'group';
  }
  return fallbackIsGroup ? 'group' : 'single';
}

export function workspaceKindLabel(kind: WorkspaceKind, ws?: WorkspaceSummary | null): string {
  if (ws?.isGroupRoot) return tx('仓库组', 'Repo Group');
  if (ws?.parentGroupPath) return tx('子仓', 'Sub-repo');
  return kind === 'group' ? tx('仓库组', 'Repo Group') : tx('单仓', 'Single Repo');
}

export function formatWorkspaceOptionLabel(
  ws: WorkspaceSummary,
  all: WorkspaceSummary[],
): string {
  const baseName =
    (ws.name || '').trim() || ws.path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || ws.path;
  const hasDuplicateName =
    all.filter((item) => ((item.name || '').trim() || item.path.split(/[\\/]/).pop()) === baseName)
      .length > 1;
  if (!hasDuplicateName) {
    return baseName;
  }
  const parts = ws.path.replace(/[\\/]+$/, '').split(/[\\/]/).filter(Boolean);
  const parent = parts.length >= 2 ? parts[parts.length - 2] : '';
  return parent ? tx(`${baseName}（${parent}）`, `${baseName} (${parent})`) : baseName;
}

function WorkspaceTypeSvg({ kind, size = 16 }: { kind: WorkspaceKind; size?: number }) {
  if (kind === 'group') {
    return (
      <svg
        width={size}
        height={size}
        viewBox="0 0 20 20"
        fill="none"
        aria-hidden="true"
      >
        <path
          d="M3.5 7.2L10 3.5L16.5 7.2L10 10.9L3.5 7.2Z"
          stroke="currentColor"
          strokeWidth="1.65"
          strokeLinejoin="round"
        />
        <path
          d="M3.5 10.8L10 14.5L16.5 10.8"
          stroke="currentColor"
          strokeWidth="1.65"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M3.5 14.1L10 17.4L16.5 14.1"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          opacity="0.7"
        />
      </svg>
    );
  }
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      aria-hidden="true"
    >
      <rect
        x="3.25"
        y="3.5"
        width="13.5"
        height="13"
        rx="2.6"
        stroke="currentColor"
        strokeWidth="1.65"
      />
      <path
        d="M3.5 7.5H16.5"
        stroke="currentColor"
        strokeWidth="1.5"
      />
      <circle cx="6.2" cy="5.5" r="0.85" fill="currentColor" />
      <circle cx="8.9" cy="5.5" r="0.85" fill="currentColor" />
      <path
        d="M7 11.2L9.2 13.4L13.3 9.7"
        stroke="currentColor"
        strokeWidth="1.65"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function ChevronDownSvg({ open }: { open: boolean }) {
  return (
    <svg
      className={`bw-project-chevron ${open ? 'is-open' : ''}`}
      width="14"
      height="14"
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M4.25 6.25L8 10L11.75 6.25"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function CheckSvg() {
  return (
    <svg
      className="bw-project-option-check"
      width="14"
      height="14"
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M3.5 8.4L6.6 11.4L12.6 4.9"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

interface SwitcherSection {
  key: string;
  label: string | null;
  items: WorkspaceSummary[];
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
  hasFederationGroup?: boolean;
  switchingWorkspace?: boolean;
  defaultSwitcherOpen?: boolean;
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
  hasFederationGroup = false,
  switchingWorkspace = false,
  defaultSwitcherOpen = false,
  onSelectTab,
  onSyncBranch,
  onSelectWorkspace,
  notification,
  children,
}: WorkbenchShellProps) {
  const { locale, setLocale, tx: t } = useI18n();
  const [switcherOpen, setSwitcherOpen] = useState(defaultSwitcherOpen);
  const switcherRef = useRef<HTMLDivElement | null>(null);
  const listboxId = useId();

  const runtimeBadgeLabel =
    runtimeMode === 'mcp-app'
      ? t('IDE 原生面板', 'IDE Native Panel')
      : runtimeMode === 'live'
        ? t('实时守护服务', 'Live Local Service')
        : t('离线只读快照', 'Offline Read-Only Snapshot');

  const canSwitchProject =
    (runtimeMode === 'mcp-app' || runtimeMode === 'live') &&
    Boolean(onSelectWorkspace) &&
    Array.isArray(workspaces) &&
    workspaces.length > 1;

  const activeWorkspaceSummary = useMemo(() => {
    if (!Array.isArray(workspaces) || workspaces.length === 0) return null;
    if (currentWorkspace) {
      const exact = workspaces.find((w) => w.path === currentWorkspace);
      if (exact) return exact;
    }
    return workspaces[0] || null;
  }, [workspaces, currentWorkspace]);

  const currentKind = resolveWorkspaceKind(activeWorkspaceSummary, hasFederationGroup);
  const currentKindText = activeWorkspaceSummary?.parentGroupPath && activeWorkspaceSummary?.groupName
    ? t(`${activeWorkspaceSummary.groupName} · 子仓`, `${activeWorkspaceSummary.groupName} · Sub-repo`)
    : workspaceKindLabel(currentKind, activeWorkspaceSummary);
  const activeGroupName = activeWorkspaceSummary?.groupName || activeWorkspaceSummary?.groupId || null;

  const sections = useMemo<SwitcherSection[]>(() => {
    const list = workspaces || [];
    if (list.length === 0) return [];
    const currentGroupWorkspaces = list.filter((w) => w.inCurrentGroup);
    const otherWorkspaces = list.filter((w) => !w.inCurrentGroup);
    if (currentGroupWorkspaces.length > 0) {
      const currentGroupLabel =
        currentGroupWorkspaces[0]?.groupName || currentGroupWorkspaces[0]?.groupId || t('关联项目', 'Linked Projects');
      const out: SwitcherSection[] = [
        {
          key: 'current-group',
          label: t(`当前仓库组 · ${currentGroupLabel}`, `Current Repo Group · ${currentGroupLabel}`),
          items: currentGroupWorkspaces,
        },
      ];
      if (otherWorkspaces.length > 0) {
        out.push({
          key: 'other-workspaces',
          label: t('其他已注册项目', 'Other Registered Projects'),
          items: otherWorkspaces,
        });
      }
      return out;
    }

    const namedGroups: Array<{ groupId: string; label: string; items: WorkspaceSummary[] }> = [];
    const standaloneWorkspaces: WorkspaceSummary[] = [];
    const byGid = new Map<string, { groupId: string; label: string; items: WorkspaceSummary[] }>();
    for (const ws of list) {
      if (ws.groupId) {
        let bucket = byGid.get(ws.groupId);
        if (!bucket) {
          bucket = {
            groupId: ws.groupId,
            label: ws.groupName || ws.groupId,
            items: [],
          };
          byGid.set(ws.groupId, bucket);
          namedGroups.push(bucket);
        }
        bucket.items.push(ws);
      } else {
        standaloneWorkspaces.push(ws);
      }
    }

    if (namedGroups.length > 0) {
      const out: SwitcherSection[] = [];
      if (standaloneWorkspaces.length > 0) {
        out.push({
          key: 'standalone',
          label: t('独立单仓', 'Standalone Repos'),
          items: standaloneWorkspaces,
        });
      }
      for (const grp of namedGroups) {
        out.push({
          key: `group-${grp.groupId}`,
          label: t(`仓库组 · ${grp.label}`, `Repo Group · ${grp.label}`),
          items: grp.items,
        });
      }
      return out;
    }

    return [{ key: 'all', label: null, items: list }];
  }, [workspaces, locale]);

  useEffect(() => {
    if (!switcherOpen) return;
    const handlePointerDown = (ev: MouseEvent) => {
      if (switcherRef.current && !switcherRef.current.contains(ev.target as Node)) {
        setSwitcherOpen(false);
      }
    };
    const handleKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        setSwitcherOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [switcherOpen]);

  useEffect(() => {
    if (!canSwitchProject && switcherOpen) {
      setSwitcherOpen(false);
    }
  }, [canSwitchProject, switcherOpen]);

  const activePath = currentWorkspace || workspaces?.[0]?.path || '';

  const handleChooseWorkspace = (nextPath: string) => {
    setSwitcherOpen(false);
    if (nextPath && nextPath !== currentWorkspace) {
      onSelectWorkspace?.(nextPath);
    }
  };

  return (
    <div className="bw-app-shell" id="workbench-shell">
      <header className="bw-topbar">
        <div className="bw-topbar-brand" ref={switcherRef}>
          {canSwitchProject && workspaces ? (
            <div className="bw-project-dropdown-wrap">
              <button
                type="button"
                className={`bw-project-trigger ${switcherOpen ? 'is-open' : ''}`}
                data-project-switcher
                aria-label={t('切换项目或仓库组', 'Switch project or repo group')}
                aria-haspopup="listbox"
                aria-expanded={switcherOpen}
                aria-controls={switcherOpen ? listboxId : undefined}
                disabled={switchingWorkspace}
                title={
                  activeGroupName
                    ? t(`${currentWorkspace || title}（所属仓库组：${activeGroupName}）`, `${currentWorkspace || title} (Repo group: ${activeGroupName})`)
                    : currentWorkspace || undefined
                }
                onClick={() => setSwitcherOpen((prev) => !prev)}
              >
                <span className={`bw-brand-icon kind-${currentKind}`} data-brand-icon={currentKind}>
                  <WorkspaceTypeSvg kind={currentKind} size={16} />
                </span>
                <span className="bw-project-title" data-project-title>
                  {title}
                </span>
                <span
                  className={`bw-workspace-kind-pill kind-${currentKind}`}
                  data-workspace-kind={currentKind}
                >
                  {currentKindText}
                </span>
                <ChevronDownSvg open={switcherOpen} />
              </button>

              {switcherOpen && (
                <div
                  id={listboxId}
                  className="bw-project-dropdown"
                  role="listbox"
                  aria-label={t('已注册工作区列表', 'Registered workspaces')}
                  data-project-switcher-menu
                >
                  {sections.map((section) => (
                    <div
                      key={section.key}
                      className="bw-project-dropdown-section"
                      role="group"
                      aria-label={section.label || t('已注册工作区', 'Registered workspaces')}
                      data-switcher-group={section.label || undefined}
                    >
                      {section.label && (
                        <div className="bw-project-dropdown-heading">{section.label}</div>
                      )}
                      {section.items.map((ws) => {
                        const itemKind = resolveWorkspaceKind(ws);
                        const isGroupChild = Boolean(ws.parentGroupPath && !ws.isGroupRoot);
                        const isSelected = ws.path === activePath;
                        const label = formatWorkspaceOptionLabel(ws, workspaces);
                        const metaParts: string[] = [];
                        if (ws.isGroupRoot) {
                          metaParts.push(
                            ws.memberCount && ws.memberCount > 0
                              ? t(`仓库组全景 · ${ws.memberCount} 个子仓`, `Repo Group Panorama · ${ws.memberCount} sub-repos`)
                              : t('仓库组全景', 'Repo Group Panorama'),
                          );
                        } else {
                          if (ws.groupName && !ws.inCurrentGroup && section.key === 'other-workspaces') {
                            metaParts.push(ws.groupName);
                          }
                          if (ws.branch) {
                            metaParts.push(ws.branch);
                          }
                        }
                        const badgeText = workspaceKindLabel(itemKind, ws);
                        const iconKind: WorkspaceKind = isGroupChild ? 'single' : itemKind;
                        return (
                          <button
                            key={ws.path}
                            type="button"
                            role="option"
                            aria-selected={isSelected}
                            className={`bw-project-option ${isSelected ? 'is-selected' : ''} ${
                              isGroupChild ? 'is-group-child' : ''
                            } ${ws.isGroupRoot ? 'is-group-root' : ''}`}
                            data-workspace-option={ws.path}
                            data-workspace-kind={itemKind}
                            data-group-root={ws.isGroupRoot ? 'true' : undefined}
                            data-group-child={isGroupChild ? 'true' : undefined}
                            title={ws.path}
                            onClick={() => handleChooseWorkspace(ws.path)}
                          >
                            {isGroupChild && (
                              <span className="bw-project-tree-branch" aria-hidden="true" />
                            )}
                            <span className={`bw-project-option-icon kind-${iconKind}`}>
                              <WorkspaceTypeSvg kind={iconKind} size={14} />
                            </span>
                            <span className="bw-project-option-main">
                              <span className="bw-project-option-name">{label}</span>
                              {metaParts.length > 0 && (
                                <span className="bw-project-option-meta">
                                  {metaParts.join(' · ')}
                                </span>
                              )}
                            </span>
                            <span className="bw-project-option-right">
                              <span
                                className={`bw-workspace-kind-pill is-compact kind-${
                                  isGroupChild ? 'child' : itemKind
                                }`}
                              >
                                {badgeText}
                              </span>
                              {isSelected && <CheckSvg />}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div
              className="bw-project-static"
              title={
                activeGroupName
                  ? t(`${currentWorkspace || title}（所属仓库组：${activeGroupName}）`, `${currentWorkspace || title} (Repo group: ${activeGroupName})`)
                  : currentWorkspace || undefined
              }
            >
              <span className={`bw-brand-icon kind-${currentKind}`} data-brand-icon={currentKind}>
                <WorkspaceTypeSvg kind={currentKind} size={16} />
              </span>
              <h1 className="bw-project-title" data-project-title>
                {title}
              </h1>
              <span
                className={`bw-workspace-kind-pill kind-${currentKind}`}
                data-workspace-kind={currentKind}
              >
                {currentKindText}
              </span>
            </div>
          )}
        </div>

        <nav className="bw-workspace-nav" id="workspace-tabs" aria-label={t('操作台视图切换', 'Workbench view switcher')}>
          <button
            type="button"
            data-workspace="blueprint"
            className={`bw-ws-tab ${activeTab === 'blueprint' ? 'is-active' : ''}`}
            onClick={() => onSelectTab('blueprint')}
          >
            <span>{t('全景蓝图', 'System Blueprint')}</span>
          </button>

          <button
            type="button"
            data-workspace="workboard"
            className={`bw-ws-tab ${activeTab === 'workboard' ? 'is-active' : ''}`}
            onClick={() => onSelectTab('workboard')}
          >
            <span>{t('演进看板', 'Evolution Workboard')}</span>
            {activeWorkpackCount > 0 && (
              <span className="bw-ws-count" data-workboard-count>
                {activeWorkpackCount}
              </span>
            )}
          </button>
        </nav>

        <div className="bw-topbar-controls">
          <div
            className="bw-lang-switch"
            role="group"
            aria-label={t('界面语言切换', 'Language switcher')}
            data-lang-switcher
          >
            <button
              type="button"
              className={`bw-lang-btn ${locale === 'zh' ? 'is-active' : ''}`}
              aria-pressed={locale === 'zh'}
              data-lang-option="zh"
              onClick={() => setLocale('zh')}
            >
              中文
            </button>
            <button
              type="button"
              className={`bw-lang-btn ${locale === 'en' ? 'is-active' : ''}`}
              aria-pressed={locale === 'en'}
              data-lang-option="en"
              onClick={() => setLocale('en')}
            >
              EN
            </button>
          </div>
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
