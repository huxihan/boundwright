"""AI 提示词一键自举安装器与多工作区注册中心（boundwright/bootstrap.py）。

100% Python 3 标准库实现：
- `bw bootstrap [--workspace <dir>] [--auto-host] [--serve] [--json]`：
  1) 检查环境健康度（Python >= 3.10、Git、单文件蓝图模板）；
  2) 将目标仓库幂等注册入 `~/.boundwright/workspaces.json`（支持 `BOUNDWRIGHT_HOME` 沙箱重定向）；
  3) 自动探测宿主环境（如 Antigravity `~/.gemini/config/plugins/boundwright` 与工作区 `.agents/skills/bw`）
     执行非破坏性签名安装，绝不改写宿主非托管全局 `config.json` 或覆盖用户自定义技能；
  4) 按需启动或复用本机 `bw serve` 守护实例并返回实时协同 URL。
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

from .federation_kernel import (
    FederationError,
    GROUP_MANIFEST_FILENAME,
    discover_child_git_repos,
    is_multi_repo_parent,
    join_registry_group,
    list_grouped_workspaces,
    load_group_manifest,
    write_group_manifest,
)
from .git_watcher import branch_slot_dir, probe_git_state
from .installer import InstallerError, configure_workspace_onboarding, install_skills
from .server import (
    ServerError,
    capture_host_session_credentials,
    ensure_daemon_server,
    sync_current_branch_slot,
)
from .workpacks import WORKPACK_ADAPTERS
from .workspace_status import locate_latest_blueprint, run_doctor


class BootstrapError(RuntimeError):
    """一键自举环境或目录异常。"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_boundwright_home(explicit_home: Path | str | None = None) -> Path:
    if explicit_home is not None:
        return Path(explicit_home).expanduser().resolve()
    env_home = os.environ.get('BOUNDWRIGHT_HOME') or os.environ.get('BW_HOME')
    if env_home:
        return Path(env_home).expanduser().resolve()
    return (Path.home() / '.boundwright').resolve()


def workspaces_registry_path(explicit_home: Path | str | None = None) -> Path:
    return resolve_boundwright_home(explicit_home) / 'workspaces.json'


def load_registered_workspaces(explicit_home: Path | str | None = None) -> list[dict]:
    reg_file = workspaces_registry_path(explicit_home)
    try:
        if not reg_file.is_file():
            return []
        data = json.loads(reg_file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    items = data.get('workspaces') if isinstance(data, dict) else None
    return [x for x in items if isinstance(x, dict) and isinstance(x.get('path'), str)] if isinstance(items, list) else []


def list_available_workspaces(
    current_ws: Path | str | None = None,
    *,
    explicit_home: Path | str | None = None,
) -> list[dict]:
    """返回按当前项目组置顶及本机已登记顺序排列的有效工作区摘要列表。"""
    return list_grouped_workspaces(current_ws, explicit_home=explicit_home)


def register_workspace(
    workspace_root: Path | str,
    *,
    explicit_home: Path | str | None = None,
) -> dict:
    """将目标业务仓库幂等登记至 `~/.boundwright/workspaces.json`（保留既有项目组与别名元数据）。"""
    ws = Path(workspace_root).expanduser().resolve()
    if not ws.is_dir():
        raise BootstrapError(f'目标工作区目录不存在: {ws}')

    git_state = probe_git_state(ws)
    existing = load_registered_workspaces(explicit_home)
    prev = next((item for item in existing if Path(item['path']).expanduser().resolve() == ws), {})
    now = _utc_now()
    entry: dict = {
        **prev,
        'path': str(ws),
        'name': str(prev.get('name') or ws.name),
        'branch': git_state['branch'],
        'isGitRepo': git_state['isGitRepo'],
        'lastActiveAt': now,
    }
    filtered = [item for item in existing if Path(item['path']).expanduser().resolve() != ws]
    updated = [entry, *filtered]

    reg_file = workspaces_registry_path(explicit_home)
    reg_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = reg_file.parent / f'.tmp-workspaces-{uuid.uuid4().hex[:8]}.json'
    tmp.write_text(
        json.dumps({'version': '1.0', 'updatedAt': now, 'workspaces': updated}, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )
    os.replace(tmp, reg_file)
    return entry


def resolve_default_workspace(explicit: Path | str | None = None) -> Path:
    if explicit is not None and str(explicit).strip():
        cand = Path(str(explicit).strip()).expanduser().resolve()
        if cand.is_dir():
            return cand
    env_ws = os.environ.get('BW_WORKSPACE')
    if env_ws:
        cand = Path(env_ws).expanduser().resolve()
        if cand.is_dir():
            return cand
    cwd = Path.cwd().resolve()
    if (cwd / '.boundwright').is_dir() or (cwd / '.git').exists():
        return cwd
    registered = load_registered_workspaces()
    for item in registered:
        p = Path(item['path'])
        if p.is_dir():
            return p.resolve()
    return cwd


def is_self_checkout_workspace(ws: Path) -> bool:
    """判断目标工作区是否为 Boundwright 源码仓检出根目录。"""
    return (
        (ws / 'boundwright/__init__.py').is_file()
        and (ws / 'assets/repo-hardening/scripts/build_self_bootstrap.py').is_file()
    )


def run_bootstrap(
    workspace_root: Path | str = '.',
    *,
    auto_host: bool = True,
    start_server: bool = False,
    port: int = 0,
    workpack_adapter: str = 'auto',
    interactive: bool = False,
    input_fn=None,
    output_fn=None,
    explicit_home: Path | str | None = None,
    explicit_ag_plugins_dir: Path | str | None = None,
    install_openspec: bool = False,
    init_openspec: bool = False,
    install_plugin: bool = False,
    group_mode: bool = False,
    group_id: str | None = None,
    group_name: str | None = None,
) -> dict:
    """执行一键环境核验、多宿主非破坏性插件/技能挂载、工作区注册与按需服务拉起。"""
    ws = Path(workspace_root).expanduser().resolve()
    if not ws.is_dir():
        raise BootstrapError(f'目标工作区目录不存在: {ws}')
    workpack_adapter = (workpack_adapter or 'auto').strip().lower()
    if workpack_adapter not in ('auto', *WORKPACK_ADAPTERS):
        raise BootstrapError(f'不支持的工作包适配器: {workpack_adapter}')
    if install_plugin and not auto_host:
        raise BootstrapError('--install-plugin 需要启用宿主探测，请去掉 --no-auto-host')

    try:
        is_parent, detected_children = is_multi_repo_parent(ws)
    except FederationError as exc:
        raise BootstrapError(str(exc)) from exc

    if group_mode:
        manifest_file = ws / GROUP_MANIFEST_FILENAME
        try:
            if manifest_file.is_file() and not group_id:
                grp = load_group_manifest(manifest_file)
                if group_name:
                    grp = write_group_manifest(
                        ws,
                        group_id=grp['groupId'],
                        name=group_name,
                        members=[
                            {'repo': m['repo'], 'path': m['relPath'], **({'role': m['role']} if m.get('role') else {})}
                            for m in grp['members']
                        ],
                    )
            else:
                children = detected_children or discover_child_git_repos(ws)
                if not children:
                    raise BootstrapError(f'目录 {ws} 下未检测到独立 Git 子仓库，无法使用 --group 初始化项目组')
                fallback_gid = re.sub(r'[^A-Za-z0-9._-]+', '-', ws.name).strip('-._') or 'group'
                grp = write_group_manifest(
                    ws,
                    group_id=group_id or fallback_gid,
                    name=group_name or ws.name,
                    members=[{'repo': c['repo'], 'path': c['relPath']} for c in children],
                )
        except FederationError as exc:
            raise BootstrapError(str(exc)) from exc

        try:
            register_workspace(ws, explicit_home=explicit_home)
        except (BootstrapError, OSError) as exc:
            group_warnings.append(f'项目组根目录全局登记跳过: {exc}')

        member_results: list[dict] = []
        group_warnings: list[str] = []
        plugin_requested = install_plugin
        for m in grp['members']:
            if not m.get('exists'):
                group_warnings.append(f"项目组成员目录不存在，已跳过: {m['repo']} ({m['path']})")
                continue
            sub_res = run_bootstrap(
                m['path'],
                auto_host=auto_host,
                start_server=False,
                workpack_adapter=workpack_adapter,
                interactive=interactive,
                input_fn=input_fn,
                output_fn=output_fn,
                explicit_home=explicit_home,
                explicit_ag_plugins_dir=explicit_ag_plugins_dir,
                install_openspec=install_openspec,
                init_openspec=init_openspec,
                install_plugin=plugin_requested,
            )
            plugin_requested = False
            try:
                ws_meta = join_registry_group(
                    m['path'],
                    group_id=grp['groupId'],
                    alias=m['repo'],
                    group_name=grp['name'],
                    role=m.get('role'),
                    explicit_home=explicit_home,
                )
                sub_res['workspace'] = ws_meta
            except (FederationError, OSError) as exc:
                group_warnings.append(f"成员 {m['repo']} 全局编组登记跳过: {exc}")
            group_warnings.extend(sub_res.get('warnings') or ())
            member_results.append(sub_res)

        server_info = None
        if start_server and member_results:
            first_ws = member_results[0]['workspace']['path']
            try:
                server_info = ensure_daemon_server(first_ws, port=port)
            except ServerError as exc:
                group_warnings.append(f'项目组蓝图服务启动告警: {exc}')

        return {
            'status': 'bootstrapped-group',
            'healthy': all(r.get('healthy', True) for r in member_results),
            'group': load_group_manifest(manifest_file),
            'members': member_results,
            'registryPath': str(workspaces_registry_path(explicit_home)),
            'server': server_info,
            'warnings': group_warnings,
        }

    if is_parent:
        summary = ', '.join(f"{c['repo']} ({c['relPath']})" for c in detected_children)
        raise BootstrapError(
            f'检测到非 Git 父目录下包含多个独立 Git 子仓库 [{summary}]：'
            f'为保留各子仓独立的 Git 分支槽与最小回归，请附加 --group 初始化多仓项目组（bw bootstrap --group --workspace "{ws}"），'
            '或直接进入具体子仓库目录执行自举。'
        )

    host_mounts: list[dict] = []
    warnings: list[str] = []

    try:
        ws_entry = register_workspace(ws, explicit_home=explicit_home)
    except OSError as exc:
        git_state = probe_git_state(ws)
        ws_entry = {
            'path': str(ws),
            'name': ws.name,
            'branch': git_state['branch'],
            'isGitRepo': git_state['isGitRepo'],
            'lastActiveAt': _utc_now(),
        }
        warnings.append(f'全局工作区注册目录受沙箱权限限制已跳过落盘: {exc}')

    try:
        capture_host_session_credentials(ws)
    except OSError as exc:
        warnings.append(f'宿主会话凭证缓存跳过: {exc}')

    if auto_host:
        # 1) 工作区级 .agents/skills/bw 挂载（兼容所有通用 Agent 宿主，与第三方技能安全共存）
        try:
            ws_install = install_skills(workspace=ws, bind_local_checkout=True, configure_workpack=False)
            host_mounts.append({'target': 'workspace-skills', 'root': ws_install['targetRoot'], 'status': 'installed'})
        except InstallerError as exc:
            warnings.append(f'工作区技能挂载跳过（保留既有非托管配置）: {exc}')
            host_mounts.append({'target': 'workspace-skills', 'status': 'skipped-conflict', 'reason': str(exc)})
        except OSError as exc:
            warnings.append(f'工作区技能目录受权限限制跳过: {exc}')
            host_mounts.append({'target': 'workspace-skills', 'status': 'skipped-sandbox', 'reason': str(exc)})

    self_bootstrap_info = None
    if is_self_checkout_workspace(ws) and (
        locate_latest_blueprint(ws) is None
        or not (ws / '.boundwright/hardening/CURRENT.json').is_file()
    ):
        script_path = ws / 'assets/repo-hardening/scripts/build_self_bootstrap.py'
        proc = subprocess.run(
            [
                sys.executable,
                str(script_path),
                '--workspace',
                str(ws),
                '--skip-run',
                '--no-mount-skill',
            ],
            cwd=ws,
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            try:
                self_bootstrap_info = json.loads(proc.stdout)
            except ValueError:
                self_bootstrap_info = {'status': 'completed'}
        else:
            warnings.append(f'本仓按需自举快照初始化告警: {(proc.stderr or proc.stdout).strip()[:240]}')

    branch_sync_info = None
    slot_baseline_file = branch_slot_dir(ws) / 'BASELINE.json'
    if locate_latest_blueprint(ws) is not None and not slot_baseline_file.is_file():
        try:
            sync_res = sync_current_branch_slot(ws)
            branch_sync_info = sync_res.get('baseline')
        except OSError as exc:
            warnings.append(f'分支槽基准同步跳过: {exc}')
    elif slot_baseline_file.is_file():
        try:
            branch_sync_info = json.loads(slot_baseline_file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            branch_sync_info = None

    try:
        onboarding, wp_choice = configure_workspace_onboarding(
            ws, workpack_adapter, interactive=interactive, input_fn=input_fn, output_fn=output_fn,
            install_openspec=install_openspec, init_openspec=init_openspec, install_plugin=install_plugin,
            auto_host=auto_host, explicit_ag_plugins_dir=explicit_ag_plugins_dir,
        )
    except InstallerError as exc:
        raise BootstrapError(str(exc)) from exc
    plugin = onboarding['actions']['installPlugin']
    if auto_host and plugin.get('target'):
        host_mounts.append(plugin)
    warnings.extend(wp_choice.get('warnings') or ())

    doctor = run_doctor(ws)
    server_info = None
    if start_server:
        try:
            server_info = ensure_daemon_server(ws, port=port)
        except ServerError as exc:
            warnings.append(f'后台蓝图服务启动告警: {exc}')

    return {
        'status': 'bootstrapped',
        'healthy': doctor['healthy'],
        'workspace': ws_entry,
        'registryPath': str(workspaces_registry_path(explicit_home)),
        'hostMounts': host_mounts,
        'workpackAdapter': wp_choice,
        'onboarding': onboarding,
        'selfBootstrap': self_bootstrap_info,
        'branchBaseline': branch_sync_info,
        'server': server_info,
        'warnings': warnings,
    }
