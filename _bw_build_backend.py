"""树内零第三方依赖 PEP 517 / PEP 660 构建后端（100% Python 3 标准库）。

支持离线沙箱与标准构建工具（pip / uv / build）：
- build_wheel:    将 boundwright/ 与 assets/（映射至 boundwright/_bundled_assets/）及根级 plugin.json 打包进纯 Python wheel；
- build_editable: 生成指向当前工作树的 .pth 可编辑安装 wheel；
- build_sdist:    生成包含完整构建配置、boundwright/ 与 assets/ 的源码归档 .tar.gz。
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
from pathlib import Path
import tarfile
import zipfile

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 最小回退解析
    tomllib = None  # type: ignore[assignment]

EXCLUDED_NAMES = {'.DS_Store', '.writer.lock', '__pycache__'}
EXCLUDED_SUFFIXES = ('.pyc', '.pyo', '.pyd')


def _project_root() -> Path:
    return Path(__file__).resolve().parent


def _load_pyproject(root: Path) -> dict:
    raw = (root / 'pyproject.toml').read_bytes()
    if tomllib is not None:
        return tomllib.loads(raw.decode('utf-8'))
    text = raw.decode('utf-8')
    meta: dict = {'name': 'boundwright', 'version': '1.0.0', 'description': '', 'requires-python': '>=3.10'}
    for line in text.splitlines():
        stripped = line.strip()
        for key in ('name', 'version', 'description', 'requires-python'):
            if stripped.startswith(f'{key} ='):
                val = stripped.split('=', 1)[1].strip().strip('"').strip("'")
                meta[key] = val
    return {
        'project': meta,
        'project_scripts_fallback': {
            'bw': 'boundwright.cli:main',
            'boundwright': 'boundwright.cli:main',
        },
    }


def _dist_meta(root: Path) -> dict:
    data = _load_pyproject(root)
    proj = data.get('project') or {}
    name = str(proj.get('name') or 'boundwright')
    dist_name = name.replace('-', '_')
    version = str(proj.get('version') or '1.0.0')
    summary = str(proj.get('description') or '')
    requires_python = str(proj.get('requires-python') or '>=3.10')
    scripts = proj.get('scripts') or data.get('project_scripts_fallback') or {
        'bw': 'boundwright.cli:main',
        'boundwright': 'boundwright.cli:main',
    }
    readme_path = root / str(proj.get('readme') or 'README.md')
    readme_text = readme_path.read_text(encoding='utf-8') if readme_path.is_file() else ''
    return {
        'name': name,
        'dist_name': dist_name,
        'version': version,
        'summary': summary,
        'requires_python': requires_python,
        'scripts': dict(scripts),
        'readme': readme_text,
    }


def _should_skip(path: Path) -> bool:
    if any(part in EXCLUDED_NAMES for part in path.parts):
        return True
    if path.name.startswith('._') or path.name.endswith(EXCLUDED_SUFFIXES):
        return True
    return False


def _iter_tree_files(base: Path):
    if not base.is_dir():
        return
    for item in sorted(base.rglob('*')):
        rel = item.relative_to(base)
        if _should_skip(rel):
            continue
        if item.is_file() and not item.is_symlink():
            yield item, rel.as_posix()


def _metadata_bytes(meta: dict) -> bytes:
    lines = [
        'Metadata-Version: 2.1',
        f"Name: {meta['name']}",
        f"Version: {meta['version']}",
        f"Summary: {meta['summary']}",
        'License: MIT',
        f"Requires-Python: {meta['requires_python']}",
        'Description-Content-Type: text/markdown',
        '',
        meta['readme'].rstrip('\n'),
        '',
    ]
    return '\n'.join(lines).encode('utf-8')


def _wheel_bytes() -> bytes:
    return (
        'Wheel-Version: 1.0\n'
        'Generator: _bw_build_backend\n'
        'Root-Is-Purelib: true\n'
        'Tag: py3-none-any\n'
    ).encode('utf-8')


def _entry_points_bytes(scripts: dict) -> bytes:
    lines = ['[console_scripts]']
    for cmd, target in sorted(scripts.items()):
        lines.append(f'{cmd} = {target}')
    lines.append('')
    return '\n'.join(lines).encode('utf-8')


def _record_digest(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    encoded = base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')
    return f'sha256={encoded}'


def _write_dist_info_dir(target_parent: Path, meta: dict, root: Path) -> str:
    dist_info_name = f"{meta['dist_name']}-{meta['version']}.dist-info"
    dist_info = target_parent / dist_info_name
    dist_info.mkdir(parents=True, exist_ok=True)
    (dist_info / 'METADATA').write_bytes(_metadata_bytes(meta))
    (dist_info / 'WHEEL').write_bytes(_wheel_bytes())
    (dist_info / 'entry_points.txt').write_bytes(_entry_points_bytes(meta['scripts']))
    lic = root / 'LICENSE'
    if lic.is_file():
        lic_dir = dist_info / 'licenses'
        lic_dir.mkdir(parents=True, exist_ok=True)
        (lic_dir / 'LICENSE').write_bytes(lic.read_bytes())
    return dist_info_name


def get_requires_for_build_wheel(config_settings=None):
    return []


def get_requires_for_build_editable(config_settings=None):
    return []


def get_requires_for_build_sdist(config_settings=None):
    return []


def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None) -> str:
    root = _project_root()
    meta = _dist_meta(root)
    return _write_dist_info_dir(Path(metadata_directory), meta, root)


def prepare_metadata_for_build_editable(metadata_directory, config_settings=None) -> str:
    return prepare_metadata_for_build_wheel(metadata_directory, config_settings=config_settings)


def _build_wheel_archive(wheel_directory: Path, *, editable: bool) -> str:
    root = _project_root()
    meta = _dist_meta(root)
    wheel_directory.mkdir(parents=True, exist_ok=True)
    wheel_name = f"{meta['dist_name']}-{meta['version']}-py3-none-any.whl"
    wheel_path = wheel_directory / wheel_name
    dist_info = f"{meta['dist_name']}-{meta['version']}.dist-info"

    entries: list[tuple[str, bytes]] = []
    if editable:
        entries.append((f"{meta['dist_name']}.pth", (str(root) + '\n').encode('utf-8')))
    else:
        for src, rel_posix in _iter_tree_files(root / 'boundwright'):
            if rel_posix.startswith('_bundled_assets/'):
                continue
            entries.append((f'boundwright/{rel_posix}', src.read_bytes()))
        for src, rel_posix in _iter_tree_files(root / 'assets'):
            entries.append((f'boundwright/_bundled_assets/{rel_posix}', src.read_bytes()))
        for top_asset in ('plugin.json', 'mcp_config.json', 'hooks.json', 'scripts/plugin_runner.py'):
            src_f = root / top_asset
            if src_f.is_file():
                entries.append((f'boundwright/_bundled_assets/{top_asset}', src_f.read_bytes()))

    entries.append((f'{dist_info}/METADATA', _metadata_bytes(meta)))
    entries.append((f'{dist_info}/WHEEL', _wheel_bytes()))
    entries.append((f'{dist_info}/entry_points.txt', _entry_points_bytes(meta['scripts'])))
    lic = root / 'LICENSE'
    if lic.is_file():
        entries.append((f'{dist_info}/licenses/LICENSE', lic.read_bytes()))

    record_path = f'{dist_info}/RECORD'
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    for arcname, payload in entries:
        writer.writerow([arcname, _record_digest(payload), str(len(payload))])
    writer.writerow([record_path, '', ''])
    entries.append((record_path, buf.getvalue().encode('utf-8')))

    with zipfile.ZipFile(wheel_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, payload in entries:
            info = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, payload)

    return wheel_name


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None) -> str:
    return _build_wheel_archive(Path(wheel_directory), editable=False)


def build_editable(wheel_directory, config_settings=None, metadata_directory=None) -> str:
    return _build_wheel_archive(Path(wheel_directory), editable=True)


def build_sdist(sdist_directory, config_settings=None) -> str:
    root = _project_root()
    meta = _dist_meta(root)
    out_dir = Path(sdist_directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    base_name = f"{meta['dist_name']}-{meta['version']}"
    sdist_name = f'{base_name}.tar.gz'
    sdist_path = out_dir / sdist_name

    top_files = [
        'pyproject.toml',
        '_bw_build_backend.py',
        'LICENSE',
        'README.md',
        'README.en.md',
        'plugin.json',
        'mcp_config.json',
        'hooks.json',
        'scripts/plugin_runner.py',
        'skills/bw/SKILL.md',
        'skills/bw/SKILL.en.md',
        'skills/bw-workpack/SKILL.md',
        'skills/bw-workpack/SKILL.en.md',
    ]
    with tarfile.open(sdist_path, 'w:gz') as tf:
        pkg_info_bytes = _metadata_bytes(meta)
        ti = tarfile.TarInfo(f'{base_name}/PKG-INFO')
        ti.size = len(pkg_info_bytes)
        ti.mode = 0o644
        tf.addfile(ti, io.BytesIO(pkg_info_bytes))

        for fname in top_files:
            fpath = root / fname
            if fpath.is_file():
                tf.add(fpath, arcname=f'{base_name}/{fname}', recursive=False)
        for folder in ('boundwright', 'assets'):
            for src, rel_posix in _iter_tree_files(root / folder):
                if folder == 'boundwright' and rel_posix.startswith('_bundled_assets/'):
                    continue
                tf.add(src, arcname=f'{base_name}/{folder}/{rel_posix}', recursive=False)

    return sdist_name
