#!/usr/bin/env python3
"""Boundwright 原生插件统一标准库引导入口（支持 MCP Server 与生命周期 Hooks）。

兼容三种运行态：
1. 开发检出态（插件根目录自身包含 `boundwright/` 源码包）；
2. 本机绑定导出态（插件目录含 `.bw-runtime-binding.json`，记录安装时的 Python 与源码根）；
3. 全局包安装态（`boundwright` 已通过 pip / pipx / uv 安装至当前 Python 或系统 `bw` 命令）。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def _bootstrap_boundwright_import(plugin_root: Path) -> str | None:
    if (plugin_root / 'boundwright/__init__.py').is_file():
        if str(plugin_root) not in sys.path:
            sys.path.insert(0, str(plugin_root))
        return None

    binding_file = plugin_root / '.bw-runtime-binding.json'
    if binding_file.is_file():
        try:
            binding = json.loads(binding_file.read_text(encoding='utf-8'))
            repo_root = binding.get('repoRoot')
            py_exe = binding.get('pythonExecutable')
            if repo_root and Path(repo_root).is_dir() and str(repo_root) not in sys.path:
                sys.path.insert(0, str(repo_root))
            if py_exe and Path(py_exe).is_file() and Path(py_exe).resolve() != Path(sys.executable).resolve():
                try:
                    import boundwright  # noqa: F401
                except ModuleNotFoundError:
                    return str(py_exe)
        except (OSError, ValueError):
            pass
    return None


def main() -> int:
    plugin_root = Path(__file__).resolve().parents[1]
    alt_py = _bootstrap_boundwright_import(plugin_root)
    argv = sys.argv[1:]

    if alt_py:
        env = dict(os.environ)
        binding_file = plugin_root / '.bw-runtime-binding.json'
        if binding_file.is_file():
            try:
                repo_root = json.loads(binding_file.read_text(encoding='utf-8')).get('repoRoot')
                if repo_root:
                    cur = env.get('PYTHONPATH', '')
                    env['PYTHONPATH'] = f'{repo_root}{os.pathsep}{cur}' if cur else str(repo_root)
            except (OSError, ValueError):
                pass
        proc = subprocess.run([alt_py, '-m', 'boundwright', *argv], env=env)
        return proc.returncode

    try:
        from boundwright.cli import main as bw_main
        return int(bw_main(argv))
    except ModuleNotFoundError:
        bw_bin = shutil.which('bw')
        if bw_bin:
            return subprocess.run([bw_bin, *argv]).returncode
        sys.stderr.write('未找到 boundwright 运行环境，请执行 pipx install boundwright 或 bw bootstrap --auto-host\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
