"""面向 `.agents/skills/` 与原生 Agent 插件包的非破坏性安装与干净卸载器（boundwright/installer.py）。

100% Python 3 标准库实现：
- 支持工作区级挂载（`--workspace <repo>` -> `<repo>/.agents/skills/`）、全局级挂载（`--global` -> `~/.agents/skills/`）
  及原生插件包导出（`--plugin-dir <dir>` -> `plugin.json` + `assets/logo.svg` + `skills/`）；
- 默认安装精简单入口 `/bw`（底层 6 模块规程内嵌为 `modules/<mod>/playbook.md`，避免污染斜杠菜单），
  加 `--all-skills` 可同时展开全部 6 个子模块独立技能目录；
- 每个托管目录写入 `.bw-skill-manifest.json`（含 `managedBy: "boundwright"` 与文件 SHA-256 列表）：
  遭遇非托管同名目录/文件或用户手改冲突时立即阻断报错，绝不静默覆盖；
- `uninstall` 严格核验托管签名后仅移除本工具托管条目，完整保留第三方或团队自研技能。
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys

from . import __version__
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


def _build_command_binding_block(*, bind_local: bool) -> str:
    if not bind_local:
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
    index_lines = [
        f'- `{mod}`: `{module_skill_path(mod)}`'
        for mod in CORE_MODULES
    ]
    return (
        '\n## 命令调用绑定（本机绑定模式）\n\n'
        '- 优先调用 `bw <subcommand>`；\n'
        f'- 若当前 Shell 未加载全局 `bw`，确定性回退命令为：`{fallback_cmd} <subcommand>`。\n\n'
        '### 本机底层模块规程索引\n\n'
        + '\n'.join(index_lines)
        + '\n'
    )


def _prepare_top_skill_files(*, all_skills: bool, bind_local: bool) -> dict[str, bytes]:
    """构建顶层 `bw` 技能目录的文件集。"""
    raw_top = top_skill_path().read_text(encoding='utf-8')
    files: dict[str, bytes] = {}

    if not all_skills:
        for mod in CORE_MODULES:
            raw_top = raw_top.replace(f'(../{mod}/SKILL.md)', f'(modules/{mod}/playbook.md)')
            mroot = module_dir(mod)
            raw_mod_skill = (mroot / 'SKILL.md').read_bytes()
            files[f'modules/{mod}/playbook.md'] = _sanitize_cross_repo_doc_links(raw_mod_skill, 'SKILL.md')
            for rel, payload in _iter_doc_support_files(mroot):
                files[f'modules/{mod}/{rel}'] = _sanitize_cross_repo_doc_links(payload, rel)

    final_top = raw_top.rstrip('\n') + '\n' + _build_command_binding_block(bind_local=bind_local)
    files['SKILL.md'] = final_top.encode('utf-8')
    return files


def _prepare_submodule_skill_files(mod: str) -> dict[str, bytes]:
    mroot = module_dir(mod)
    files: dict[str, bytes] = {
        'SKILL.md': _sanitize_cross_repo_doc_links((mroot / 'SKILL.md').read_bytes(), 'SKILL.md'),
    }
    for rel, payload in _iter_doc_support_files(mroot):
        files[rel] = _sanitize_cross_repo_doc_links(payload, rel)
    return files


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
) -> dict:
    """将 Boundwright 技能集非破坏性安装至工作区 `.agents/skills/`、全局技能目录或原生插件包目录。"""
    req_adapter = (workpack_adapter or 'auto').strip().lower()
    if req_adapter not in ('auto', *WORKPACK_ADAPTERS):
        raise InstallerError(f'不支持的工作包适配器: {workpack_adapter}（可选 auto / openspec / builtin）')
    installed_targets: list[str] = []

    if plugin_dir is not None:
        pdir = Path(plugin_dir).resolve()
        _verify_can_write_managed_dir(pdir)
        skills_parent = pdir / 'skills'
        skill_plan: dict[Path, tuple[str, dict[str, bytes]]] = {
            skills_parent / 'bw': (
                'skill:bw',
                _prepare_top_skill_files(all_skills=all_skills, bind_local=bind_local_checkout),
            )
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
        )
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
        try:
            out['workpackAdapter'] = choose_workpack_adapter(
                ws,
                req_adapter,
                interactive=interactive,
                input_fn=input_fn,
                output_fn=output_fn,
            )
        except WorkpackError as exc:
            raise InstallerError(str(exc)) from exc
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
