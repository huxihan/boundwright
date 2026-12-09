"""面向 `.agents/skills/` 与原生 Agent 插件包的非破坏性安装与干净卸载器（boundwright/installer.py）。

100% Python 3 标准库实现：
- 支持工作区级挂载（`--workspace <repo>` -> `<repo>/.agents/skills/`）、全局级挂载（`--global` -> `~/.agents/skills/`）
  及原生插件包导出（`--plugin-dir <dir>` -> `plugin.json` + `assets/logo.svg` + `skills/`）；
- 默认安装 `/bw` 与工作包创建技能 `bw-workpack`（底层 6 模块规程内嵌为中英文 `modules/<mod>/playbook[.en].md`），
  加 `--all-skills` 可同时展开全部 6 个子模块独立技能目录；
- 每个托管目录写入 `.bw-skill-manifest.json`（含 `managedBy: "boundwright"` 与文件 SHA-256 列表）：
  遭遇非托管同名目录/文件或用户手改冲突时立即阻断报错，绝不静默覆盖；
- `uninstall` 严格核验托管签名后仅移除本工具托管条目，完整保留第三方或团队自研技能。
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

if os.name == 'nt':
    import msvcrt
else:
    import fcntl

from . import __version__, workpacks
from .paths import (
    CORE_MODULES,
    hooks_config_path,
    is_dev_checkout,
    logo_svg_path,
    mcp_config_path,
    module_dir,
    module_skill_path,
    plugin_manifest_path,
    plugin_runner_script_path,
    repo_root_or_none,
    top_skill_path,
)
from .workpacks import WORKPACK_ADAPTERS, WorkpackError, choose_workpack_adapter

MANIFEST_FILENAME = '.bw-skill-manifest.json'
MANAGED_BY = 'boundwright'


class InstallerError(ValueError):
    """安装或卸载冲突、路径不安全或托管校验失败异常。"""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encode_json(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def _read_manifest(target_dir: Path) -> dict | None:
    mpath = target_dir / MANIFEST_FILENAME
    if not mpath.is_file() or mpath.is_symlink():
        return None
    try:
        data = json.loads(mpath.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('managedBy') != MANAGED_BY:
        return None
    return data


def _verify_can_write_managed_dir(target_dir: Path) -> None:
    """写前冲突预检：拒绝符号链接、非托管同名目录或已被用户手改的托管文件。"""
    if target_dir.is_symlink():
        raise InstallerError(f'拒绝写入符号链接路径: {target_dir}')
    if not target_dir.exists():
        return
    if not target_dir.is_dir():
        raise InstallerError(f'安装冲突：目标路径已存在同名非目录文件: {target_dir}')

    manifest = _read_manifest(target_dir)
    if manifest is None:
        raise InstallerError(
            f'安装冲突：目标目录已存在且不含本工具托管标识（拒绝覆盖自定义技能）: {target_dir}'
        )

    recorded_files = manifest.get('files')
    if not isinstance(recorded_files, dict):
        raise InstallerError(f'安装冲突：托管清单格式异常，拒绝覆盖: {target_dir / MANIFEST_FILENAME}')

    for rel, expected_sha in recorded_files.items():
        fpath = target_dir / rel
        if fpath.is_file():
            actual_sha = _sha256_bytes(fpath.read_bytes())
            if actual_sha != expected_sha:
                raise InstallerError(
                    f'安装冲突：托管文件已被手工修改，拒绝静默覆盖: {fpath}'
                )


def _iter_doc_support_files(mod_root: Path):
    """收集模块规程配套的 references/ 与 contracts/ 文档资源（跳过 __pycache__ 与二进制锁）。"""
    for sub_name in ('references', 'contracts'):
        sub = mod_root / sub_name
        if not sub.is_dir():
            continue
        for p in sorted(sub.rglob('*')):
            if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts and not p.name.startswith('.'):
                rel = p.relative_to(mod_root).as_posix()
                yield rel, p.read_bytes()


def _sanitize_cross_repo_doc_links(raw_bytes: bytes, rel_path: str) -> bytes:
    """将安装到外部工作区的 Markdown 中指向源码仓 ../../docs/ 的开发态链接转为纯代码标注。"""
    if not rel_path.endswith('.md'):
        return raw_bytes
    text = raw_bytes.decode('utf-8')
    cleaned = re.sub(r'\[([^\]]+)\]\((?:\.\./)+docs/[^)]+\)', r'`\1`', text)
    return cleaned.encode('utf-8')


def _build_command_binding_block(
    *, bind_local: bool, include_module_index: bool = True, english: bool = False
) -> str:
    if not bind_local:
        if english:
            return (
                '\n## Command Binding (Portable Mode)\n\n'
                '- Prefer `bw <subcommand>` from the host `PATH`;\n'
                '- If `bw` is not installed globally, use `uvx --from boundwright bw <subcommand>` '
                'or ask the user to run `pipx install boundwright`.\n'
            )
        return (
            '\n## 命令调用绑定（可移植模式）\n\n'
            '- 优先直接调用宿主 `PATH` 中的 `bw <subcommand>`；\n'
            '- 若环境尚未全局安装 `bw`，可使用 `uvx --from boundwright bw <subcommand>` '
            '或提示用户执行 `pipx install boundwright`。\n'
        )

    py_exe = sys.executable
    repo_root = repo_root_or_none()
    if is_dev_checkout() and repo_root is not None:
        fallback_cmd = f'PYTHONPATH="{repo_root}" "{py_exe}" -m boundwright'
    else:
        fallback_cmd = f'"{py_exe}" -m boundwright'
    if english:
        binding = (
            '\n## Command Binding (Local Checkout Mode)\n\n'
            '- Prefer `bw <subcommand>`;\n'
            f'- If the current shell cannot resolve the global `bw`, use: `{fallback_cmd} <subcommand>`.\n'
        )
    else:
        binding = (
            '\n## 命令调用绑定（本机绑定模式）\n\n'
            '- 优先调用 `bw <subcommand>`；\n'
            f'- 若当前 Shell 未加载全局 `bw`，确定性回退命令为：`{fallback_cmd} <subcommand>`。\n'
        )
    if include_module_index:
        index_lines = []
        for mod in CORE_MODULES:
            skill_path = module_skill_path(mod)
            if english:
                skill_path = skill_path.with_name('SKILL.en.md')
            index_lines.append(f'- `{mod}`: `{skill_path}`')
        heading = '\n### Local Module Playbook Index\n\n' if english else '\n### 本机底层模块规程索引\n\n'
        binding += heading + '\n'.join(index_lines) + '\n'
    return binding


def _prepare_top_skill_files(*, all_skills: bool, bind_local: bool) -> dict[str, bytes]:
    """构建顶层 `bw` 技能目录的中英文文件集。"""
    top_path = top_skill_path()
    raw_top = top_path.read_text(encoding='utf-8')
    raw_top_en = top_path.with_name('SKILL.en.md').read_text(encoding='utf-8')
    files: dict[str, bytes] = {}

    if not all_skills:
        for mod in CORE_MODULES:
            raw_top = raw_top.replace(f'(../{mod}/SKILL.md)', f'(modules/{mod}/playbook.md)')
            raw_top_en = raw_top_en.replace(f'(../{mod}/SKILL.en.md)', f'(modules/{mod}/playbook.en.md)')
            mroot = module_dir(mod)
            raw_mod_skill = (mroot / 'SKILL.md').read_text(encoding='utf-8').replace(
                '(SKILL.en.md)', '(playbook.en.md)'
            )
            raw_mod_skill_en = (mroot / 'SKILL.en.md').read_text(encoding='utf-8').replace(
                '(SKILL.md)', '(playbook.md)'
            )
            files[f'modules/{mod}/playbook.md'] = _sanitize_cross_repo_doc_links(
                raw_mod_skill.encode('utf-8'), 'SKILL.md'
            )
            files[f'modules/{mod}/playbook.en.md'] = _sanitize_cross_repo_doc_links(
                raw_mod_skill_en.encode('utf-8'), 'SKILL.en.md'
            )
            for rel, payload in _iter_doc_support_files(mroot):
                files[f'modules/{mod}/{rel}'] = _sanitize_cross_repo_doc_links(payload, rel)

    final_top = raw_top.rstrip('\n') + '\n' + _build_command_binding_block(bind_local=bind_local)
    final_top_en = raw_top_en.rstrip('\n') + '\n' + _build_command_binding_block(
        bind_local=bind_local, english=True
    )
    files['SKILL.md'] = final_top.encode('utf-8')
    files['SKILL.en.md'] = final_top_en.encode('utf-8')
    return files


def _prepare_submodule_skill_files(mod: str) -> dict[str, bytes]:
    mroot = module_dir(mod)
    files: dict[str, bytes] = {
        'SKILL.md': _sanitize_cross_repo_doc_links((mroot / 'SKILL.md').read_bytes(), 'SKILL.md'),
        'SKILL.en.md': _sanitize_cross_repo_doc_links((mroot / 'SKILL.en.md').read_bytes(), 'SKILL.en.md'),
    }
    for rel, payload in _iter_doc_support_files(mroot):
        files[rel] = _sanitize_cross_repo_doc_links(payload, rel)
    return files


def _prepare_workpack_skill_files(*, bind_local: bool) -> dict[str, bytes]:
    skill_path = module_skill_path('bw-workpack')
    text = skill_path.read_text(encoding='utf-8')
    text_en = skill_path.with_name('SKILL.en.md').read_text(encoding='utf-8')
    binding = _build_command_binding_block(bind_local=bind_local, include_module_index=False)
    binding_en = _build_command_binding_block(bind_local=bind_local, include_module_index=False, english=True)
    return {
        'SKILL.md': (text.rstrip() + '\n' + binding).encode('utf-8'),
        'SKILL.en.md': (text_en.rstrip() + '\n' + binding_en).encode('utf-8'),
    }


def _write_managed_dir(target_dir: Path, files: dict[str, bytes], *, role: str) -> dict:
    if target_dir.exists():
        old_manifest = _read_manifest(target_dir) or {}
        for old_rel in (old_manifest.get('files') or {}):
            old_file = target_dir / old_rel
            if old_file.is_file():
                old_file.unlink()
                _prune_empty_parents(old_file.parent, target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    digests: dict[str, str] = {}
    for rel in sorted(files):
        payload = files[rel]
        dest = target_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(payload)
        digests[rel] = _sha256_bytes(payload)

    manifest = {
        'managedBy': MANAGED_BY,
        'role': role,
        'version': __version__,
        'installedAt': _utc_now(),
        'files': digests,
    }
    (target_dir / MANIFEST_FILENAME).write_bytes(_encode_json(manifest))
    return manifest


def resolve_global_skills_root(explicit_global_dir: Path | str | None = None) -> Path:
    if explicit_global_dir is not None:
        return Path(explicit_global_dir).resolve()
    env_override = os.environ.get('BW_GLOBAL_SKILLS_DIR')
    if env_override:
        return Path(env_override).resolve()
    return (Path.home() / '.agents/skills').resolve()


def resolve_antigravity_plugins_dir(explicit_dir: Path | str | None = None) -> Path | None:
    override = explicit_dir or os.environ.get('BW_ANTIGRAVITY_PLUGINS_DIR')
    if override:
        return Path(override).expanduser().resolve()
    config_root = Path.home() / '.gemini/config'
    if config_root.is_dir() or os.environ.get('ANTIGRAVITY_LS_ADDRESS') or os.environ.get('ANTIGRAVITY_CLI_ALIAS'):
        return (config_root / 'plugins').resolve()
    return None


def _probe_openspec_cli(workspace: Path) -> dict:
    path = workpacks.openspec_cli_path()
    if not path:
        return {'status': 'missing', 'path': None}
    try:
        result = subprocess.run(
            [path, '--version'], cwd=workspace, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, errors='replace', timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {'status': 'unavailable', 'path': path, 'reason': str(exc)}
    lines = (result.stdout or result.stderr or '').strip().splitlines()
    if result.returncode:
        return {
            'status': 'unavailable', 'path': path,
            'reason': (lines[-1] if lines else f'退出码 {result.returncode}'),
        }
    return {'status': 'available', 'path': path, 'version': lines[0] if lines else ''}


def _probe_openspec_project(workspace: Path, cli: dict) -> dict:
    root = workspace / 'openspec'
    result = {'status': 'uninitialized', 'path': str(root)}
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        return {**result, 'status': 'unavailable', 'reason': 'OpenSpec 路径不是本地项目目录'}
    has_config = any((root / filename).exists() for filename in ('config.yaml', 'config.yml'))
    if not has_config:
        initialized = any((root / name).is_dir() for name in ('changes', 'specs'))
        return {**result, 'status': 'ready' if initialized else 'uninitialized'}
    if cli['status'] != 'available':
        return {**result, 'status': 'unverified', 'reason': 'OpenSpec CLI 可用后才能确认现有项目配置'}
    try:
        proc = subprocess.run(
            [cli['path'], 'context', '--json'], cwd=workspace, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, errors='replace', timeout=10,
        )
        context = json.loads(proc.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {**result, 'status': 'unavailable', 'reason': f'无法读取 OpenSpec 项目状态: {exc}'}
    if not isinstance(context, dict):
        return {**result, 'status': 'unavailable', 'reason': 'OpenSpec 未返回有效的项目状态'}
    root_info = context.get('root')
    root_path = root_info.get('path') if isinstance(root_info, dict) else None
    if proc.returncode == 0 and isinstance(root_path, str) and root_path:
        try:
            resolved = (workspace / root_path).resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            return {**result, 'status': 'unavailable', 'reason': f'无法解析 OpenSpec 项目根目录: {exc}'}
        if resolved == workspace:
            return {**result, 'status': 'ready'}
        return {**result, 'status': 'external-store', 'reason': f'OpenSpec 使用其他规划根目录: {root_path}'}
    issues = context.get('status')
    if isinstance(issues, list):
        for issue in issues:
            message = issue.get('message') if isinstance(issue, dict) else None
            if isinstance(message, str) and message:
                status = 'external-store' if issue.get('target') == 'store.id' else 'unavailable'
                return {**result, 'status': status, 'reason': message}
    return {**result, 'status': 'unavailable', 'reason': 'OpenSpec 未解析出当前仓库的项目根目录'}


@contextmanager
def _host_plugin_lock(target: Path, *, create: bool = False):
    lock = target.with_name(f'.{target.name}-install.lock')
    flags = os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
    if create:
        flags |= os.O_CREAT
    try:
        fd = os.open(lock, flags, 0o600)
    except FileNotFoundError:
        if create:
            raise
        yield None
        return

    try:
        try:
            if os.name == 'nt':
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK):
                raise
            yield False
        else:
            yield True
    finally:
        # Closing releases the lock. Keep its inode so a competing opener uses the same file.
        os.close(fd)


def _busy_plugin(plugin: dict) -> dict:
    return {**plugin, 'status': 'busy', 'reason': '另一个安装进程正在处理此宿主插件，可稍后重试'}


def _probe_host_plugin(plugins_dir: Path | None) -> dict:
    if plugins_dir is None:
        return {'status': 'unsupported'}
    target = plugins_dir / 'boundwright'
    plugin = {'target': 'antigravity-plugin', 'root': str(target)}
    for attempt in range(2):
        acquired = False
        try:
            with _host_plugin_lock(target) as acquired:
                if acquired is False:
                    return _busy_plugin(plugin)
                _verify_can_write_managed_dir(target)
                return {**plugin, 'status': 'installed' if target.is_dir() else 'missing'}
        except (InstallerError, OSError) as exc:
            # The first installer may have created the lock after the probe found it absent.
            if acquired is not None or attempt == 1:
                return {**plugin, 'status': 'conflict', 'reason': str(exc)}


def probe_onboarding(workspace: Path, *, explicit_ag_plugins_dir: Path | str | None = None) -> dict:
    """只读检测首次工作区安装的三个可选步骤。"""
    cli = _probe_openspec_cli(workspace)
    return {
        'openspecCli': cli,
        'openspecProject': _probe_openspec_project(workspace, cli),
        'plugin': _probe_host_plugin(resolve_antigravity_plugins_dir(explicit_ag_plugins_dir)),
    }


def _ask_to_install(question: str, input_fn) -> bool:
    try:
        return str((input_fn or input)(f'{question} [y/N] ') or '').strip().lower() in ('y', 'yes', '是')
    except EOFError:
        return False


def _run_optional_setup(command: list[str], workspace: Path) -> str | None:
    try:
        result = subprocess.run(
            command, cwd=workspace, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, errors='replace', timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if result.returncode:
        lines = (result.stderr or result.stdout or '').strip().splitlines()
        return lines[-1][:240] if lines else f'退出码 {result.returncode}'
    return None


def _setup_openspec(
    ws: Path, state: dict, *, install_cli: bool, init_project: bool, ask: bool, input_fn,
) -> tuple[dict, bool]:
    cli = state['openspecCli']
    project = state['openspecProject']
    missing_cli = cli['status'] == 'missing'
    needs_init = project['status'] == 'uninitialized'
    prompt_init = needs_init and (missing_cli or cli['status'] == 'available')
    prompted = ask and (missing_cli or prompt_init)
    if prompted:
        question = '安装 OpenSpec CLI' if missing_cli else '使用 OpenSpec'
        if prompt_init:
            question = f'{question}并初始化当前仓库' if missing_cli else '初始化当前仓库的 OpenSpec'
        if _ask_to_install(f'{question}？', input_fn):
            install_cli = missing_cli
            init_project = prompt_init

    waiting = 'skipped' if prompted else 'pending-confirmation'
    install = {'status': waiting if missing_cli else cli['status']}
    if 'reason' in cli:
        install['reason'] = cli['reason']
    if install_cli and cli['status'] != 'available':
        npm = shutil.which('npm')
        error = _run_optional_setup([npm, 'install', '-g', '@fission-ai/openspec'], ws) if npm else '未找到 npm'
        cli = state['openspecCli'] = _probe_openspec_cli(ws)
        project = state['openspecProject'] = _probe_openspec_project(ws, cli)
        if error is None and cli['status'] != 'available':
            error = cli.get('reason') or '安装后在 PATH 中未找到可用的 OpenSpec CLI'
        install = {'status': 'failed', 'reason': error} if error else {'status': 'installed'}

    if init_project and project['status'] == 'uninitialized':
        project = state['openspecProject'] = _probe_openspec_project(ws, cli)
    init = {'status': waiting if prompt_init and project['status'] == 'uninitialized' else project['status']}
    if 'reason' in project:
        init['reason'] = project['reason']
    if init_project and project['status'] == 'uninitialized':
        if cli['status'] != 'available' or install['status'] == 'failed':
            init = {'status': 'failed', 'reason': '初始化需要可用的 OpenSpec CLI'}
        else:
            error = _run_optional_setup([cli['path'], 'init', '--tools', 'none', str(ws)], ws)
            project = state['openspecProject'] = _probe_openspec_project(ws, cli)
            if error is None and project['status'] != 'ready':
                error = project.get('reason') or '初始化后未找到本地 OpenSpec 项目'
            init = {'status': 'failed', 'reason': error} if error else {'status': 'initialized'}
    return {'installOpenSpec': install, 'initOpenSpec': init}, prompted


def _setup_host_plugin(
    plugin: dict, *, enabled: bool, install: bool, interactive: bool, input_fn,
    all_skills: bool,
) -> dict:
    if not enabled:
        return {**plugin, 'status': 'disabled'}
    if plugin['status'] == 'missing' and not install:
        if not interactive:
            return {**plugin, 'status': 'pending-confirmation'}
        if not _ask_to_install(f"为 Antigravity 安装Boundwright原生插件（含面板和钩子）到 {plugin['root']}？", input_fn):
            return {**plugin, 'status': 'skipped'}
    elif plugin['status'] not in ('missing', 'installed'):
        if install and plugin['status'] == 'unsupported':
            return {**plugin, 'reason': '未检测到可挂载Boundwright插件的宿主'}
        return plugin
    target = Path(plugin['root'])
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with _host_plugin_lock(target, create=True) as acquired:
            if not acquired:
                return _busy_plugin(plugin)
            install_skills(plugin_dir=target, all_skills=all_skills, bind_local_checkout=True)
    except (InstallerError, OSError) as exc:
        return {**plugin, 'status': 'failed', 'reason': str(exc)}
    return {**plugin, 'status': 'installed'}


def configure_workspace_onboarding(
    ws: Path, requested: str, *, interactive: bool, input_fn=None, output_fn=None,
    install_openspec: bool = False, init_openspec: bool = False, install_plugin: bool = False,
    auto_host: bool = True, all_skills: bool = False,
    explicit_ag_plugins_dir: Path | str | None = None,
) -> tuple[dict, dict]:
    state = probe_onboarding(ws, explicit_ag_plugins_dir=explicit_ag_plugins_dir)
    actions, prompted = _setup_openspec(
        ws, state, install_cli=install_openspec, init_project=init_openspec,
        ask=interactive and requested != 'builtin' and not (install_openspec or init_openspec), input_fn=input_fn,
    )
    actions['installPlugin'] = _setup_host_plugin(
        state['plugin'], enabled=auto_host, install=install_plugin, interactive=interactive,
        input_fn=input_fn, all_skills=all_skills,
    )
    if actions['installPlugin']['status'] == 'installed':
        state['plugin'] = actions['installPlugin'].copy()
    state['actions'] = actions
    failed = any(actions[key]['status'] == 'failed' for key in ('installOpenSpec', 'initOpenSpec'))
    ready = state['openspecCli']['status'] == 'available' and state['openspecProject']['status'] == 'ready'
    try:
        adapter = choose_workpack_adapter(ws, requested, openspec_ready=ready and not failed)
    except WorkpackError as exc:
        raise InstallerError(str(exc)) from exc
    adapter['prompted'] = prompted
    if failed or state['openspecCli']['status'] == 'unavailable' or state['openspecProject'].get('reason'):
        adapter['recommendation'] = None
    for action in actions.values():
        if reason := action.get('reason'):
            adapter['warnings'].append(reason)
            if output_fn is not None:
                output_fn(reason)
    return state, adapter


def install_skills(
    *,
    workspace: Path | str | None = None,
    global_install: bool = False,
    global_dir: Path | str | None = None,
    plugin_dir: Path | str | None = None,
    all_skills: bool = False,
    bind_local_checkout: bool = False,
    workpack_adapter: str = 'auto',
    configure_workpack: bool = True,
    interactive: bool = False,
    input_fn=None,
    output_fn=None,
    install_openspec: bool = False,
    init_openspec: bool = False,
    install_plugin: bool = False,
) -> dict:
    """将 Boundwright 技能集非破坏性安装至工作区 `.agents/skills/`、全局技能目录或原生插件包目录。"""
    req_adapter = (workpack_adapter or 'auto').strip().lower()
    if req_adapter not in ('auto', *WORKPACK_ADAPTERS):
        raise InstallerError(f'不支持的工作包适配器: {workpack_adapter}（可选 auto / openspec / builtin）')
    if (global_install or plugin_dir is not None or not configure_workpack) and (
        install_openspec or init_openspec or install_plugin
    ):
        raise InstallerError('OpenSpec 和宿主选项仅用于工作区安装')
    installed_targets: list[str] = []

    if plugin_dir is not None:
        pdir = Path(plugin_dir).resolve()
        _verify_can_write_managed_dir(pdir)
        skills_parent = pdir / 'skills'
        skill_plan: dict[Path, tuple[str, dict[str, bytes]]] = {
            skills_parent / 'bw': (
                'skill:bw',
                _prepare_top_skill_files(all_skills=all_skills, bind_local=bind_local_checkout),
            ),
            skills_parent / 'bw-workpack': (
                'skill:bw-workpack', _prepare_workpack_skill_files(bind_local=bind_local_checkout),
            ),
        }
        if all_skills:
            for mod in CORE_MODULES:
                skill_plan[skills_parent / mod] = (f'skill:{mod}', _prepare_submodule_skill_files(mod))

        for sdir in skill_plan:
            _verify_can_write_managed_dir(sdir)

        plugin_root_files = {
            'plugin.json': plugin_manifest_path().read_bytes(),
            'mcp_config.json': mcp_config_path().read_bytes(),
            'hooks.json': hooks_config_path().read_bytes(),
            'scripts/plugin_runner.py': plugin_runner_script_path().read_bytes(),
            'assets/logo.svg': logo_svg_path().read_bytes(),
        }
        if bind_local_checkout:
            binding_meta = {
                'pythonExecutable': sys.executable,
                'repoRoot': str(repo_root_or_none()) if is_dev_checkout() else None,
            }
            plugin_root_files['.bw-runtime-binding.json'] = _encode_json(binding_meta)
        for rel in plugin_root_files:
            existing_f = pdir / rel
            if existing_f.exists() and _read_manifest(pdir) is None:
                raise InstallerError(f'安装冲突：插件目录已存在非托管文件: {existing_f}')

        _write_managed_dir(pdir, plugin_root_files, role='plugin-bundle')
        for sdir, (role, sfiles) in skill_plan.items():
            _write_managed_dir(sdir, sfiles, role=role)
            installed_targets.append(str(sdir))

        return {
            'status': 'installed',
            'mode': 'plugin-dir',
            'targetRoot': str(pdir),
            'allSkills': all_skills,
            'installedSkills': installed_targets,
        }

    if global_install:
        skills_root = resolve_global_skills_root(global_dir)
        mode = 'global'
        bind_local = True
    else:
        ws = Path(workspace or '.').resolve()
        if not ws.is_dir():
            raise InstallerError(f'目标工作区目录不存在: {ws}')
        skills_root = ws / '.agents/skills'
        mode = 'workspace'
        bind_local = bool(bind_local_checkout)

    skill_plan = {
        skills_root / 'bw': (
            'skill:bw',
            _prepare_top_skill_files(all_skills=all_skills, bind_local=bind_local),
        ),
        skills_root / 'bw-workpack': (
            'skill:bw-workpack', _prepare_workpack_skill_files(bind_local=bind_local),
        ),
    }
    if all_skills:
        for mod in CORE_MODULES:
            skill_plan[skills_root / mod] = (f'skill:{mod}', _prepare_submodule_skill_files(mod))

    for sdir in skill_plan:
        _verify_can_write_managed_dir(sdir)

    for sdir, (role, sfiles) in skill_plan.items():
        _write_managed_dir(sdir, sfiles, role=role)
        installed_targets.append(str(sdir))

    out = {
        'status': 'installed',
        'mode': mode,
        'targetRoot': str(skills_root),
        'allSkills': all_skills,
        'bindLocalCheckout': bind_local,
        'installedSkills': installed_targets,
    }
    if mode == 'workspace' and configure_workpack:
        out['onboarding'], out['workpackAdapter'] = configure_workspace_onboarding(
            ws, req_adapter, interactive=interactive, input_fn=input_fn, output_fn=output_fn,
            install_openspec=install_openspec, init_openspec=init_openspec, install_plugin=install_plugin,
            all_skills=all_skills,
        )
    return out


def _prune_empty_parents(start_dir: Path, stop_at: Path) -> None:
    cur = start_dir
    while cur != stop_at and cur.exists():
        try:
            if any(cur.iterdir()):
                break
            cur.rmdir()
            cur = cur.parent
        except OSError:
            break


def uninstall_skills(
    *,
    workspace: Path | str | None = None,
    global_install: bool = False,
    global_dir: Path | str | None = None,
    plugin_dir: Path | str | None = None,
) -> dict:
    """严格校验 `.bw-skill-manifest.json` 后仅卸载本工具托管的技能或插件条目。"""
    removed: list[str] = []
    skipped_unmanaged: list[str] = []

    if plugin_dir is not None:
        pdir = Path(plugin_dir).resolve()
        if not pdir.exists():
            return {'status': 'uninstalled', 'mode': 'plugin-dir', 'targetRoot': str(pdir), 'removed': [], 'skippedUnmanaged': []}
        root_manifest = _read_manifest(pdir)
        if root_manifest is None:
            raise InstallerError(f'拒绝卸载：目标插件目录不含本工具托管标识: {pdir}')

        skills_parent = pdir / 'skills'
        if skills_parent.is_dir():
            for child in sorted(skills_parent.iterdir()):
                if child.is_dir() and _read_manifest(child) is not None:
                    shutil.rmtree(child)
                    removed.append(str(child))
                else:
                    skipped_unmanaged.append(str(child))
            _prune_empty_parents(skills_parent, pdir)

        for rel in (root_manifest.get('files') or {}):
            f = pdir / rel
            if f.is_file():
                f.unlink()
                _prune_empty_parents(f.parent, pdir)
        mfile = pdir / MANIFEST_FILENAME
        if mfile.is_file():
            mfile.unlink()
        removed.append(str(pdir))
        if not any(pdir.iterdir()):
            pdir.rmdir()
        return {
            'status': 'uninstalled',
            'mode': 'plugin-dir',
            'targetRoot': str(pdir),
            'removed': removed,
            'skippedUnmanaged': skipped_unmanaged,
        }

    if global_install:
        skills_root = resolve_global_skills_root(global_dir)
        stop_root = skills_root.parent
        mode = 'global'
    else:
        ws = Path(workspace or '.').resolve()
        skills_root = ws / '.agents/skills'
        stop_root = ws
        mode = 'workspace'

    if not skills_root.is_dir():
        return {
            'status': 'uninstalled',
            'mode': mode,
            'targetRoot': str(skills_root),
            'removed': [],
            'skippedUnmanaged': [],
        }

    for item in sorted(skills_root.iterdir()):
        if not item.is_dir():
            skipped_unmanaged.append(str(item))
            continue
        if _read_manifest(item) is not None:
            shutil.rmtree(item)
            removed.append(str(item))
        else:
            skipped_unmanaged.append(str(item))

    _prune_empty_parents(skills_root, stop_root)
    return {
        'status': 'uninstalled',
        'mode': mode,
        'targetRoot': str(skills_root),
        'removed': removed,
        'skippedUnmanaged': skipped_unmanaged,
    }
