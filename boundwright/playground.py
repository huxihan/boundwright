"""内置零外部依赖迷你存量靶场初始化器（boundwright/playground.py）。

100% Python 3 标准库实现：
- 支持在新建临时目录或用户指定的空目录 `--output <dir>` 释放迷你电商存量仓库；
- 若目标目录已存在且非空，立即拒绝写入并报错，严防污染既有业务项目源码；
- 使用沙箱兼容无全局配置环境变量执行 `git init` 与初始基准 `commit`。
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .paths import playground_template_dir


class PlaygroundError(ValueError):
    """靶场目标目录非空、越界或沙箱 Git 初始化失败异常。"""


def _sandbox_git_commit_env() -> dict[str, str]:
    return dict(
        os.environ,
        GIT_CONFIG_NOSYSTEM='1',
        GIT_CONFIG_GLOBAL='/dev/null',
        GIT_TERMINAL_PROMPT='0',
        GIT_OPTIONAL_LOCKS='0',
        GIT_AUTHOR_NAME='Boundwright Playground',
        GIT_AUTHOR_EMAIL='playground@boundwright.local',
        GIT_COMMITTER_NAME='Boundwright Playground',
        GIT_COMMITTER_EMAIL='playground@boundwright.local',
    )


def _prepare_target_directory(output: Path | str | None) -> Path:
    if output is None:
        return Path(tempfile.mkdtemp(prefix='boundwright-playground-')).resolve()

    raw = Path(output)
    if raw.is_symlink():
        raise PlaygroundError(f'拒绝向符号链接路径释放靶场: {raw}')
    target = raw.resolve()
    if target.exists():
        if not target.is_dir():
            raise PlaygroundError(f'目标路径已存在且不是目录，拒绝写入: {target}')
        if any(target.iterdir()):
            raise PlaygroundError(
                f'拒绝初始化靶场：目标目录非空（为防止污染既有项目源码，请指定全新或空目录）: {target}'
            )
    else:
        target.mkdir(parents=True, exist_ok=True)
    return target


def initialize_playground(*, output: Path | str | None = None) -> dict:
    """在空目录或新建临时目录释放内置迷你存量靶场并完成本地 Git 初始提交。"""
    src_root = playground_template_dir()
    if not src_root.is_dir() or not (src_root / 'PLAYGROUND.md').is_file():
        raise PlaygroundError(f'内置靶场模板资源缺失: {src_root}')

    target = _prepare_target_directory(output)

    copied_files: list[str] = []
    for item in sorted(src_root.rglob('*')):
        if '__pycache__' in item.parts or item.name.startswith('.') or item.name.endswith('.pyc'):
            continue
        if item.is_file() and not item.is_symlink():
            rel = item.relative_to(src_root).as_posix()
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dest)
            copied_files.append(rel)

    gitignore = target / '.gitignore'
    gitignore.write_text(
        '__pycache__/\n*.pyc\n.DS_Store\n**/.writer.lock\n.boundwright/cache/\n.boundwright/tmp/\n.boundwright/feedback/\n',
        encoding='utf-8',
    )
    copied_files.append('.gitignore')

    git_initialized = False
    initial_commit = None
    if shutil.which('git'):
        env = _sandbox_git_commit_env()
        init_proc = subprocess.run(
            ['git', '-c', 'init.defaultBranch=main', 'init'],
            cwd=target,
            env=env,
            capture_output=True,
            text=True,
        )
        if init_proc.returncode != 0:
            init_proc = subprocess.run(['git', 'init'], cwd=target, env=env, capture_output=True, text=True)
        if init_proc.returncode == 0:
            add_proc = subprocess.run(['git', 'add', '.'], cwd=target, env=env, capture_output=True, text=True)
            commit_proc = subprocess.run(
                ['git', 'commit', '--no-gpg-sign', '-m', 'chore: initialize Boundwright legacy order & coupon playground'],
                cwd=target,
                env=env,
                capture_output=True,
                text=True,
            )
            if add_proc.returncode == 0 and commit_proc.returncode == 0:
                git_initialized = True
                rev_proc = subprocess.run(
                    ['git', 'rev-parse', '--short', 'HEAD'],
                    cwd=target,
                    env=env,
                    capture_output=True,
                    text=True,
                )
                initial_commit = rev_proc.stdout.strip() if rev_proc.returncode == 0 else None

    return {
        'status': 'playground-ready',
        'outputDir': str(target),
        'guidePath': str(target / 'PLAYGROUND.md'),
        'demoScript': str(target / 'demo_cli.py'),
        'gitInitialized': git_initialized,
        'initialCommit': initial_commit,
        'files': sorted(copied_files),
        'nextCommands': [
            f'cd "{target}"',
            'python3 demo_cli.py',
            'bw status',
            'bw quickstart --focus orders',
        ],
    }
