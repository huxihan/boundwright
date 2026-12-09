"""单模块极速破冰脚手架（boundwright/quickstart.py）。

100% Python 3 标准库实现：
- 校验用户指定的聚焦业务子目录 `--focus <subpath>`；
- 沿目录层级自动将其余未展开的兄弟业务目录切分为 `scope.peripheral`（后续建模自动映射为 `L0` 暂缓黑盒保护区）；
- 将聚焦目录与根级构建/依赖声明文件写入 `scope.declared` 与 `scope.focus`；
- 分配紧凑读取预算并落盘符合模块 1 `REQUEST` 契约的 `.boundwright/quickstart/request.json`。
"""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import subprocess

from .paths import ensure_module_scripts_on_path

ROOT_ID = 'workspace'
QUICKSTART_BUDGETS = {
    'candidates': 300,
    'perFileBytes': 65536,
    'totalBytes': 524288,
    'visibleBytes': 16384,
    'toolCalls': 40,
    'activeSeconds': 300,
}
ROOT_MANIFEST_CANDIDATES = (
    'pyproject.toml',
    'setup.py',
    'setup.cfg',
    'requirements.txt',
    'package.json',
    'pnpm-workspace.yaml',
    'tsconfig.json',
    'go.mod',
    'Cargo.toml',
    'pom.xml',
    'build.gradle',
    'Makefile',
    'README.md',
)
NON_BUSINESS_DIRS = frozenset({
    '.git',
    '.hg',
    '.svn',
    '.boundwright',
    '.agents',
    '.github',
    '.gitlab',
    '.vscode',
    '.idea',
    '.claude',
    '.codex',
    '.pnpm-store',
    'node_modules',
    '__pycache__',
    '.venv',
    'venv',
    'vendor',
    'dist',
    'build',
    'target',
    'coverage',
    '.pytest_cache',
    'playwright-report',
    'test-results',
    'tests',
    'test',
    '__tests__',
    'e2e',
    'docs',
    'doc',
    'openspec',
    'evals',
    'scripts',
})


class QuickstartError(ValueError):
    """聚焦子目录不合法、越界或非业务目录异常。"""


def _normalize_focus_subpath(workspace_root: Path, raw_focus: str) -> str:
    if not isinstance(raw_focus, str) or not raw_focus.strip():
        raise QuickstartError('必须通过 --focus 指定非空的业务子目录相对路径')
    cleaned = raw_focus.strip().replace('\\', '/').strip('/')
    if not cleaned or cleaned == '.':
        raise QuickstartError('--focus 必须指向具体业务子目录，不能为仓库根目录 "."（全仓盘点请直接使用 /bw）')
    parts = cleaned.split('/')
    if any(p in ('', '.', '..') for p in parts):
        raise QuickstartError(f'不安全的聚焦子目录相对路径: {raw_focus!r}')

    ws = workspace_root.resolve()
    cur = ws
    for seg in parts:
        nxt = cur / seg
        if nxt.is_symlink():
            raise QuickstartError(f'拒绝符号链接聚焦路径: {cleaned}')
        cur = nxt
    resolved = cur.resolve()
    try:
        rel = resolved.relative_to(ws).as_posix()
    except ValueError:
        raise QuickstartError(f'聚焦路径越界：不在工作区根目录内: {raw_focus!r}') from None

    if not resolved.exists():
        raise QuickstartError(f'聚焦子目录不存在: {rel}')
    if not resolved.is_dir():
        raise QuickstartError(f'--focus 必须指向目录而非单个文件: {rel}')
    if parts[0].lower() in {d.lower() for d in NON_BUSINESS_DIRS}:
        raise QuickstartError(f'聚焦路径不能指向工具、测试或隐藏元数据目录: {rel}')
    return rel


def _is_candidate_business_dir(entry: Path) -> bool:
    if not entry.is_dir() or entry.is_symlink():
        return False
    name = entry.name
    if name.startswith('.') or name.lower() in {d.lower() for d in NON_BUSINESS_DIRS}:
        return False
    return True


def _collect_peripheral_business_dirs(workspace_root: Path, focus_rel: str) -> list[str]:
    """沿根到聚焦目录父链逐层切分未展开的兄弟业务目录，构成无重叠的外围保护集合。"""
    ws = workspace_root.resolve()
    focus_parts = PurePosixPath(focus_rel).parts
    peripheral: list[str] = []

    cur_dir = ws
    for depth, target_part in enumerate(focus_parts):
        for child in sorted(cur_dir.iterdir(), key=lambda p: p.name):
            if not _is_candidate_business_dir(child):
                continue
            rel_child = child.relative_to(ws).as_posix()
            if child.name == target_part:
                continue
            peripheral.append(rel_child)
        cur_dir = cur_dir / target_part
        if depth == len(focus_parts) - 1:
            break

    return sorted(set(peripheral))


def _probe_git_head(workspace_root: Path) -> dict:
    if not (workspace_root / '.git').exists():
        return {'value': None, 'reason': '工作区尚未初始化 Git 仓库', 'refs': []}
    env = dict(
        os.environ,
        GIT_CONFIG_NOSYSTEM='1',
        GIT_CONFIG_GLOBAL='/dev/null',
        GIT_TERMINAL_PROMPT='0',
        GIT_OPTIONAL_LOCKS='0',
    )
    proc = subprocess.run(
        ['git', 'rev-parse', '--verify', 'HEAD'],
        cwd=workspace_root,
        env=env,
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        return {'value': proc.stdout.strip(), 'reason': '', 'refs': []}
    return {'value': None, 'reason': 'Git 仓库尚无初始 HEAD 提交或不可读', 'refs': []}


def _collect_peripheral_for_multiple_focus(workspace_root: Path, focus_rels: list[str]) -> list[str]:
    """收集未被任一聚焦路径覆盖的外围兄弟业务目录集合。"""
    ws = workspace_root.resolve()
    focus_set = set(focus_rels)
    all_candidates: set[str] = set()
    for focus_rel in focus_rels:
        for p in _collect_peripheral_business_dirs(ws, focus_rel):
            all_candidates.add(p)

    filtered: list[str] = []
    for cand in sorted(all_candidates):
        if cand in focus_set:
            continue
        if any(
            cand.startswith(f'{f}/') or f.startswith(f'{cand}/')
            for f in focus_set
        ):
            continue
        filtered.append(cand)
    return filtered


def initialize_quickstart(
    workspace_root: Path | str,
    *,
    focus: str | None = None,
    focus_modules: list[str] | None = None,
    request_id: str = 'req-quickstart-1',
) -> dict:
    """在 `<workspace>/.boundwright/quickstart/request.json` 生成单模块或多模块范围调查配置并校验契约合法性。"""
    ws = Path(workspace_root).resolve()
    if not ws.is_dir():
        raise QuickstartError(f'工作区目录不存在: {ws}')

    raw_targets: list[str] = []
    if isinstance(focus_modules, list) and focus_modules:
        raw_targets = [str(item) for item in focus_modules if isinstance(item, str) and item.strip()]
    elif isinstance(focus, str) and focus.strip():
        raw_targets = [focus]
    if not raw_targets:
        raise QuickstartError('必须通过 --focus 指定非空的业务子目录相对路径')

    focus_rels = list(dict.fromkeys(_normalize_focus_subpath(ws, item) for item in raw_targets))
    focus_rel = focus_rels[0]
    peripheral_dirs = _collect_peripheral_for_multiple_focus(ws, focus_rels)

    declared = [f'{ROOT_ID}:{rel}' for rel in focus_rels]
    for fname in ROOT_MANIFEST_CANDIDATES:
        candidate = ws / fname
        if candidate.is_file() and not candidate.is_symlink():
            declared.append(f'{ROOT_ID}:{fname}')

    for rel in focus_rels:
        focus_slug = PurePosixPath(rel).name
        for test_root_name in ('tests', 'test'):
            t_cand = ws / test_root_name / focus_slug
            if t_cand.is_dir() and not t_cand.is_symlink():
                declared.append(f'{ROOT_ID}:{test_root_name}/{focus_slug}')
            t_file = ws / test_root_name / f'test_{focus_slug.replace("-", "_")}.py'
            if t_file.is_file() and not t_file.is_symlink():
                declared.append(f'{ROOT_ID}:{test_root_name}/{t_file.name}')

    quickstart_dir = ws / '.boundwright/quickstart'
    quickstart_dir.mkdir(parents=True, exist_ok=True)

    focus_summary = '、'.join(focus_rels)
    is_multi_focus = len(focus_rels) > 1
    goal_text = (
        f'批量范围建图：聚焦 {focus_summary} 提取核心生命周期状态机、四类病灶与宿主测试栈画像，'
        '其余未选兄弟业务目录作为外围 L0 黑盒保护边界跳过深度展开'
        if is_multi_focus
        else (
            f'单模块极速破冰：聚焦 {focus_rel} 提取核心生命周期状态机、四类病灶与宿主测试栈画像，'
            '其余兄弟业务目录作为外围 L0 黑盒保护边界跳过深度展开'
        )
    )
    request = {
        'requestId': request_id,
        'goal': goal_text,
        'goalSource': 'user',
        'roots': [
            {
                'rootId': ROOT_ID,
                'path': str(ws),
                'projects': ['.'],
                'git': _probe_git_head(ws),
            }
        ],
        'scope': {
            'declared': sorted(dict.fromkeys(declared)),
            'peripheral': [f'{ROOT_ID}:{p}' for p in peripheral_dirs],
            'excluded': [],
            'focus': [f'{ROOT_ID}:{rel}' for rel in focus_rels],
            'actual': [],
        },
        'context': [],
        'policy': {
            'outputRoot': str(quickstart_dir),
            'authorizationSource': f'bw quickstart --focus {focus_rel}',
            'ignore': 'git' if (ws / '.git').exists() else 'conservative',
            'sensitiveRules': ['默认排除私钥、凭据与环境变量文件'],
            'links': 'reject',
            'budgets': dict(QUICKSTART_BUDGETS),
            'capabilities': ['Python 3 stdlib', 'scoped-quickstart'],
            'extraActions': [],
        },
        'previous': {'value': None, 'reason': '首次范围建图初始化', 'refs': []},
        'followup': [],
    }

    ensure_module_scripts_on_path('repository-investigation')
    import investigation_run  # noqa: WPS433

    req_errs = investigation_run.io.request_errors(request)
    if req_errs:
        raise QuickstartError('生成的调查请求未通过契约自检: ' + '; '.join(req_errs))

    req_path = quickstart_dir / 'request.json'
    req_path.write_text(json.dumps(request, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    return {
        'status': 'quickstart-initialized',
        'workspace': str(ws),
        'focusPath': focus_rel,
        'focusPaths': focus_rels,
        'peripheralPaths': peripheral_dirs,
        'declaredScope': request['scope']['declared'],
        'budgets': dict(QUICKSTART_BUDGETS),
        'requestPath': str(req_path),
        'nextStep': {
            'agentPrompt': f'使用 /bw 按 .boundwright/quickstart/request.json 完成 {focus_summary} 的蓝图建图（其余外围目录自动置为 L0 黑盒保护区）',
            'statusCommand': 'bw status --workspace .',
        },
    }
