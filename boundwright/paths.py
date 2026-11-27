"""开发态源码树 `<repo-root>/assets/` 与已安装 wheel `boundwright/_bundled_assets/` 双模确定性资源寻址。"""
from __future__ import annotations

from pathlib import Path
import sys

PACKAGE_DIR = Path(__file__).resolve().parent
CORE_MODULES = (
    'repository-investigation',
    'system-understanding',
    'understanding-model',
    'document-expression',
    'repo-hardening',
    'issue-feedback',
)


def repo_root_or_none(*, package_dir: Path | None = None) -> Path | None:
    """若当前处于源码检出态（上层目录含 assets/ 核心模块规程），返回仓库根目录；否则返回 None。"""
    pkg = (package_dir or PACKAGE_DIR).resolve()
    candidate = pkg.parent
    dev_assets = candidate / 'assets'
    if (dev_assets / 'repository-investigation/SKILL.md').is_file() and (
        (candidate / 'pyproject.toml').is_file() or (candidate / '_bw_build_backend.py').is_file()
    ):
        return candidate
    return None


def is_dev_checkout(*, package_dir: Path | None = None) -> bool:
    """判断当前是否运行于源码开发检出目录。"""
    return repo_root_or_none(package_dir=package_dir) is not None


def resolve_assets_root(*, package_dir: Path | None = None) -> Path:
    """解析内置规程、契约、脚本与模板根目录：优先开发态 `<repo>/assets/`，回退 wheel 内 `boundwright/_bundled_assets/`。"""
    pkg = (package_dir or PACKAGE_DIR).resolve()
    repo = repo_root_or_none(package_dir=pkg)
    if repo is not None:
        return repo / 'assets'
    bundled = pkg / '_bundled_assets'
    if (bundled / 'repository-investigation/SKILL.md').is_file():
        return bundled
    raise FileNotFoundError(
        f'无法定位 Boundwright 资源目录（既未发现源码 <repo>/assets/，也未发现已打包 {bundled}）'
    )


def bw_code_root(*, package_dir: Path | None = None) -> Path:
    """返回用于内部故障栈帧归属判定的 Boundwright 代码根目录（开发态为仓库根，安装态为包目录）。"""
    pkg = (package_dir or PACKAGE_DIR).resolve()
    repo = repo_root_or_none(package_dir=pkg)
    return repo if repo is not None else pkg


aek_code_root = bw_code_root


def module_dir(module_name: str, *, package_dir: Path | None = None) -> Path:
    return resolve_assets_root(package_dir=package_dir) / module_name


def module_skill_path(module_name: str, *, package_dir: Path | None = None) -> Path:
    return module_dir(module_name, package_dir=package_dir) / 'SKILL.md'


def module_scripts_dir(module_name: str, *, package_dir: Path | None = None) -> Path:
    return module_dir(module_name, package_dir=package_dir) / 'scripts'


def inspector_template_path(*, package_dir: Path | None = None) -> Path:
    return resolve_assets_root(package_dir=package_dir) / 'document-expression/templates/inspector-template.html'


def top_skill_path(*, package_dir: Path | None = None) -> Path:
    return resolve_assets_root(package_dir=package_dir) / 'bw/SKILL.md'


def playground_template_dir(*, package_dir: Path | None = None) -> Path:
    return resolve_assets_root(package_dir=package_dir) / 'bw/playground'


def logo_svg_path(*, package_dir: Path | None = None) -> Path:
    return resolve_assets_root(package_dir=package_dir) / 'logo.svg'


def plugin_manifest_path(*, package_dir: Path | None = None) -> Path:
    pkg = (package_dir or PACKAGE_DIR).resolve()
    repo = repo_root_or_none(package_dir=pkg)
    if repo is not None and (repo / 'plugin.json').is_file():
        return repo / 'plugin.json'
    return resolve_assets_root(package_dir=pkg) / 'plugin.json'


def mcp_config_path(*, package_dir: Path | None = None) -> Path:
    pkg = (package_dir or PACKAGE_DIR).resolve()
    repo = repo_root_or_none(package_dir=pkg)
    if repo is not None and (repo / 'mcp_config.json').is_file():
        return repo / 'mcp_config.json'
    return resolve_assets_root(package_dir=pkg) / 'mcp_config.json'


def hooks_config_path(*, package_dir: Path | None = None) -> Path:
    pkg = (package_dir or PACKAGE_DIR).resolve()
    repo = repo_root_or_none(package_dir=pkg)
    if repo is not None and (repo / 'hooks.json').is_file():
        return repo / 'hooks.json'
    return resolve_assets_root(package_dir=pkg) / 'hooks.json'


def plugin_runner_script_path(*, package_dir: Path | None = None) -> Path:
    pkg = (package_dir or PACKAGE_DIR).resolve()
    repo = repo_root_or_none(package_dir=pkg)
    if repo is not None and (repo / 'scripts/plugin_runner.py').is_file():
        return repo / 'scripts/plugin_runner.py'
    return resolve_assets_root(package_dir=pkg) / 'scripts/plugin_runner.py'


def ensure_module_scripts_on_path(*module_names: str, package_dir: Path | None = None) -> list[Path]:
    """按顺序将指定模块的 scripts/ 目录幂等注入 sys.path，供 CLI 直接调用模块公开 Python 接口。"""
    added: list[Path] = []
    for name in module_names:
        scripts = module_scripts_dir(name, package_dir=package_dir)
        s_str = str(scripts)
        if s_str not in sys.path:
            sys.path.insert(0, s_str)
        added.append(scripts)
    return added
