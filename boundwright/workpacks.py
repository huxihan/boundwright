"""工作包（Workpack）统一契约、注册表、适配器与确定性阶段推断（boundwright/workpacks.py）。

100% Python 3 标准库实现：
- `<workspace>/.boundwright/workpacks/registry.json` 原子登记工作包名称、类型、适配器、位置、来源、门禁确认与执行边界编号；
- 工作包文档由适配器读取：内置适配器（默认 `.boundwright/workpacks/items/<name>/`，可由
  `.boundwright/config.json` 的 `workpack.root` 覆盖）或 OpenSpec 适配器（`openspec/changes/<name>/`）；
- 阶段按「影响评估 → 规格设计 → 测试与施工 → 固化验收 → 已完成」确定性推断，规格摘要（SHA-256，
  行尾空白与换行规范化）与确认时不一致即门禁失效；
- 规格确认后以 `implement-solutions` / `approve-and-harden` 意图单绑定施工执行边界（`executionRef`，不对人展示）；
- 红绿证据读取 `bw record-run --workpack <name>` 写入的 `.boundwright/workpacks/runs.jsonl`；
- 完成验收复用 `apply_intent(..., complete=True)` 的快照对比，结果写入 `resultDiff`。
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

from .git_watcher import evaluate_git_and_workspace_sync, probe_git_state, resolve_workspace_paths
from .intent_store import (
    INTENT_STATUSES,
    IntentError,
    _atomic_write_json as _intent_atomic_write,
    append_live_event,
    apply_intent,
    create_intent,
    intents_dir,
    live_events_path,
    load_intent,
    read_live_events,
)
from .paths import ensure_module_scripts_on_path
from .workspace_status import locate_latest_blueprint

CONTRACT_VERSION = '1.0'
WORKPACK_KINDS = ('feature', 'fix', 'harden')
FIX_MODES = ('standard', 'escaped', 'post-hoc')
WORKPACK_ADAPTERS = ('openspec', 'builtin')
WORKPACK_STAGES = ('assess', 'spec', 'build', 'verify', 'done')
WORKPACK_GATES = ('scope', 'spec')
WORKPACK_RESOLUTIONS = ('completed', 'superseded', 'cancelled')
RESOLUTION_LABELS = {'completed': '已完成', 'superseded': '已并入', 'cancelled': '已关闭'}
ALLOWED_ATTACHMENT_MIMES = {
    'image/png': '.png',
    'image/jpeg': '.jpg',
    'image/webp': '.webp',
    'image/gif': '.gif',
}
EXT_TO_ATTACHMENT_MIME = {
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
    '.gif': 'image/gif',
}
MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024
MAX_ATTACHMENTS_PER_WORKPACK = 6
DEFAULT_OFFLINE_INLINE_MAX_BYTES = 256 * 1024
NAME_PATTERN = re.compile(r'^[a-z0-9][a-z0-9-]{0,62}$')
DEFAULT_BUILTIN_ROOT = '.boundwright/workpacks/items'
KIND_TO_INTENT = {
    'feature': 'implement-solutions',
    'fix': 'implement-solutions',
    'harden': 'approve-and-harden',
}
KIND_LABELS = {'feature': '新功能', 'fix': '偏差修复', 'harden': '模块硬化'}
STAGE_LABELS = {
    'assess': '影响评估',
    'spec': '规格设计',
    'build': '测试与施工',
    'verify': '固化验收',
    'done': '已完成',
}
OPENSPEC_INSTALL_HINT = 'npm install -g @fission-ai/openspec，然后在仓库根目录运行 openspec init'
REGRESSION_RUN_MODES = ('route', 'all-tiers')


class WorkpackError(ValueError):
    """工作包参数非法、重名、不存在、前置条件不满足或适配器不可用异常。

    `code` 取值：`invalid`（400）、`conflict`（409）、`not-found`（404）、`precondition`（409）、`adapter`（409）。
    """

    def __init__(self, message: str, *, code: str = 'invalid', details: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# 路径与原子读写
# ---------------------------------------------------------------------------


def workpacks_dir(workspace_root: Path | str) -> Path:
    return Path(workspace_root).resolve() / '.boundwright/workpacks'


def registry_path(workspace_root: Path | str) -> Path:
    return workpacks_dir(workspace_root) / 'registry.json'


def runs_log_path(workspace_root: Path | str) -> Path:
    return workpacks_dir(workspace_root) / 'runs.jsonl'


def staged_guards_path(workspace_root: Path | str) -> Path:
    return workpacks_dir(workspace_root) / 'guards.json'


def config_path(workspace_root: Path | str) -> Path:
    return Path(workspace_root).resolve() / '.boundwright/config.json'


def _atomic_write_json(path: Path, payload: dict) -> None:
    """同目录临时文件 + fsync + `os.replace` 原子替换，写入中途失败不破坏原文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    tmp = path.parent / f'.tmp-{path.name}-{uuid.uuid4().hex[:10]}'
    try:
        with open(tmp, 'wb') as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _read_json_dict(path: Path) -> dict | None:
    try:
        if not path.is_file() or path.is_symlink():
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _read_text(path: Path) -> str | None:
    try:
        if not path.is_file():
            return None
        return path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return None


_THREAD_LOCK = threading.RLock()


@contextmanager
def _registry_lock(ws: Path, timeout: float = 10.0):
    """进程内可重入锁 + 跨进程 `O_EXCL` 锁文件，避免 CLI 与 bw serve 并发改写注册表丢失更新。"""
    with _THREAD_LOCK:
        depth = getattr(_THREAD_LOCK_STATE, 'depth', 0)
        if depth:
            _THREAD_LOCK_STATE.depth = depth + 1
            try:
                yield
            finally:
                _THREAD_LOCK_STATE.depth -= 1
            return
        lock_file = workpacks_dir(ws) / '.registry.lock'
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout
        fd = None
        while fd is None:
            try:
                fd = os.open(lock_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                try:
                    if time.time() - lock_file.stat().st_mtime > 30:
                        lock_file.unlink()
                        continue
                except OSError:
                    continue
                if time.monotonic() > deadline:
                    raise WorkpackError('工作包登记表正被其他进程占用，请稍后重试', code='conflict')
                time.sleep(0.05)
        _THREAD_LOCK_STATE.depth = 1
        try:
            yield
        finally:
            _THREAD_LOCK_STATE.depth = 0
            os.close(fd)
            try:
                lock_file.unlink()
            except OSError:
                pass


_THREAD_LOCK_STATE = threading.local()


# ---------------------------------------------------------------------------
# 工作区配置（`.boundwright/config.json` 的 `workpack` 段）
# ---------------------------------------------------------------------------


def load_config(workspace_root: Path | str) -> dict:
    return _read_json_dict(config_path(workspace_root)) or {}


def workpack_config(workspace_root: Path | str) -> dict:
    wp = load_config(workspace_root).get('workpack')
    return wp if isinstance(wp, dict) else {}


def save_workpack_config(
    workspace_root: Path | str,
    *,
    adapter: str | None = None,
    root: str | None = None,
    source: str | None = None,
) -> dict:
    """合并写入工作区工作包配置（适配器与内置根目录），保留配置文件中的其他字段。"""
    ws = Path(workspace_root).resolve()
    if adapter is not None and adapter not in WORKPACK_ADAPTERS:
        raise WorkpackError(f'不支持的工作包适配器：{adapter}（可选 openspec / builtin）')
    cfg = load_config(ws)
    wp = dict(cfg.get('workpack') or {}) if isinstance(cfg.get('workpack'), dict) else {}
    if adapter is not None:
        wp['adapter'] = adapter
    if root is not None:
        _validate_relative_root(root)
        wp['root'] = root
    if source is not None:
        wp['selectedBy'] = source
    wp['updatedAt'] = _utc_now()
    cfg['workpack'] = wp
    _atomic_write_json(config_path(ws), cfg)
    return wp


def _validate_relative_root(raw: str) -> Path:
    cand = Path(str(raw).strip())
    if not str(raw).strip() or cand.is_absolute() or '..' in cand.parts:
        raise WorkpackError('workpack.root 必须是工作区内的相对路径')
    return cand


def builtin_root(workspace_root: Path | str) -> Path:
    ws = Path(workspace_root).resolve()
    raw = workpack_config(ws).get('root')
    if isinstance(raw, str) and raw.strip():
        try:
            return ws / _validate_relative_root(raw)
        except WorkpackError:
            pass
    return ws / DEFAULT_BUILTIN_ROOT


def openspec_cli_path() -> str | None:
    return shutil.which('openspec')


def openspec_root_present(workspace_root: Path | str) -> bool:
    return (Path(workspace_root).resolve() / 'openspec').is_dir()


def adapter_status(workspace_root: Path | str) -> dict:
    """返回 `{selected, configured, openspecAvailable, openspecRoot, source, builtinRoot}`。"""
    ws = Path(workspace_root).resolve()
    cfg = workpack_config(ws)
    raw = cfg.get('adapter')
    configured = raw in WORKPACK_ADAPTERS
    cli = openspec_cli_path() is not None
    root = openspec_root_present(ws)
    if configured:
        selected, source = raw, 'config'
    else:
        selected, source = ('openspec' if (cli and root) else 'builtin'), 'auto'
    try:
        root_rel = builtin_root(ws).relative_to(ws).as_posix()
    except ValueError:
        root_rel = DEFAULT_BUILTIN_ROOT
    return {
        'selected': selected,
        'configured': configured,
        'openspecAvailable': cli,
        'openspecRoot': root,
        'source': source,
        'builtinRoot': root_rel,
    }


def openspec_recommendation(status: dict) -> str:
    """生成面向人的 OpenSpec 推荐语（不联网安装、不阻断）。"""
    if status['openspecAvailable'] and status['openspecRoot']:
        return '检测到 OpenSpec，推荐用它管理工作包（放在 openspec/changes/ 下，可随 PR 审阅）。'
    if status['openspecAvailable']:
        return (
            '本机已装 OpenSpec，但本仓库还没初始化。可运行 `openspec init` 后执行 '
            '`bw install --workpack-adapter openspec` 切换；不切换也能用内置模式。'
        )
    return (
        f'推荐安装 OpenSpec 管理规格（{OPENSPEC_INSTALL_HINT}）。'
        '不装也没关系：内置模式功能完整，之后可随时切换。'
    )


def choose_workpack_adapter(
    workspace_root: Path | str,
    requested: str = 'auto',
    *,
    interactive: bool = False,
    input_fn=None,
    output_fn=None,
) -> dict:
    """安装 / 自举时选定工作包适配器并持久化；绝不联网安装或阻断。

    - 显式 `openspec` / `builtin`：直接选用，不再提示推荐；
    - `auto` 且已配置：沿用已有配置（幂等，不重复询问）；
    - `auto` 交互终端：输出推荐并询问；非交互：检测到 OpenSpec 则选用，否则内置，并在结果中返回推荐信息。
    """
    ws = Path(workspace_root).resolve()
    requested = (requested or 'auto').strip().lower()
    if requested not in ('auto', *WORKPACK_ADAPTERS):
        raise WorkpackError(f'不支持的工作包适配器：{requested}（可选 auto / openspec / builtin）')
    status = adapter_status(ws)
    warnings: list[str] = []
    recommendation: str | None = None
    prompted = False

    if requested in WORKPACK_ADAPTERS:
        selected, source = requested, 'explicit'
        if requested == 'openspec' and not status['openspecAvailable']:
            warnings.append(f'未找到 openspec 命令：创建工作包前请先安装（{OPENSPEC_INSTALL_HINT}）。')
    elif status['configured']:
        selected, source = status['selected'], 'existing'
    else:
        recommendation = openspec_recommendation(status)
        default_choice = 'openspec' if (status['openspecAvailable'] and status['openspecRoot']) else 'builtin'
        if interactive:
            prompted = True
            say = output_fn or (lambda msg: print(msg, flush=True))
            ask = input_fn or input
            say(recommendation)
            hint = '[O/b]' if default_choice == 'openspec' else '[o/B]'
            try:
                answer = str(ask(f'工作包用 OpenSpec（o）还是内置模式（b）？{hint} ') or '').strip().lower()
            except (EOFError, KeyboardInterrupt):
                answer = ''
            if answer in ('o', 'openspec'):
                selected = 'openspec'
            elif answer in ('b', 'builtin', '内置'):
                selected = 'builtin'
            else:
                selected = default_choice
            source = 'interactive'
            if selected == 'openspec' and not status['openspecAvailable']:
                warnings.append(f'已选 OpenSpec，但本机还没装：{OPENSPEC_INSTALL_HINT}。')
        else:
            selected, source = default_choice, 'auto'

    persisted = True
    try:
        if not (source == 'existing'):
            save_workpack_config(ws, adapter=selected, source=source)
    except OSError as exc:
        persisted = False
        warnings.append(f'工作包适配器配置未能写入（{exc}），本次按 {selected} 运行。')
    final = adapter_status(ws)
    return {
        'selected': selected,
        'configured': final['configured'],
        'persisted': persisted,
        'source': source,
        'prompted': prompted,
        'openspecAvailable': final['openspecAvailable'],
        'openspecRoot': final['openspecRoot'],
        'recommendation': recommendation,
        'warnings': warnings,
        'configPath': str(config_path(ws)),
    }


# ---------------------------------------------------------------------------
# 文档解析与摘要
# ---------------------------------------------------------------------------

_COMMENT_RE = re.compile(r'<!--.*?-->', re.S)
_TASK_RE = re.compile(r'^\s*[-*+]\s+\[( |x|X)\]\s+(.+?)\s*$')
_BACKTICK_RE = re.compile(r'`([^`\n]{1,120})`')


def normalize_doc(text: str) -> str:
    """规范化行尾空白与换行（CRLF / CR → LF，去除首尾空行），供摘要比对。"""
    lines = [ln.rstrip() for ln in text.replace('\r\n', '\n').replace('\r', '\n').split('\n')]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return '\n'.join(lines)


def doc_digest(parts: list[tuple[str, str]]) -> str | None:
    if not parts:
        return None
    h = hashlib.sha256()
    for rel, text in sorted(parts, key=lambda p: p[0]):
        h.update(rel.encode('utf-8') + b'\0' + normalize_doc(text).encode('utf-8') + b'\0')
    return h.hexdigest()


def content_lines(text: str | None) -> list[str]:
    """剔除 HTML 注释、标题、引用块与分隔线后的实质内容行（模板占位不计为内容）。"""
    if not text:
        return []
    out: list[str] = []
    for line in _COMMENT_RE.sub('', text).replace('\r\n', '\n').split('\n'):
        s = line.strip()
        if not s or s.startswith('#') or s.startswith('>') or set(s) <= {'-', '*', '_', '='}:
            continue
        out.append(s)
    return out


def has_content(text: str | None) -> bool:
    return bool(content_lines(text))


def _plain(line: str) -> str:
    s = re.sub(r'^\s*(?:[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+)', '', line)
    s = s.replace('**', '').replace('__', '')
    return s.strip()


def _trim_unclosed_backtick(text: str) -> str:
    if text.count('`') % 2 == 1:
        last_bt = text.rfind('`')
        text = text[:last_bt].rstrip(' \t，、；：,;:·-')
    return text


def summarize(text: str | None, *, max_lines: int = 6, max_chars: int = 360) -> str:
    lines = [_plain(ln) for ln in content_lines(text)]
    lines = [ln for ln in lines if ln][:max_lines]
    joined = ' '.join(lines)
    if len(joined) <= max_chars:
        return _trim_unclosed_backtick(joined)
    cut = _trim_unclosed_backtick(joined[: max_chars - 1].rstrip())
    return (cut + '…') if cut else ''


def parse_tasks(text: str | None) -> list[dict]:
    if not text:
        return []
    tasks: list[dict] = []
    for line in _COMMENT_RE.sub('', text).replace('\r\n', '\n').split('\n'):
        m = _TASK_RE.match(line)
        if m:
            tasks.append({'text': m.group(2).strip(), 'done': m.group(1).lower() == 'x'})
    return tasks


# ---------------------------------------------------------------------------
# 适配器
# ---------------------------------------------------------------------------


def _rel(ws: Path, target: Path) -> str:
    return target.resolve().relative_to(ws).as_posix()


class BuiltinAdapter:
    """零外部依赖的内置适配器：`<root>/<name>/{brief.md, spec.md, tasks.md}`。"""

    name = 'builtin'

    def detect(self, ws: Path) -> bool:
        return True

    def location_for(self, ws: Path, name: str) -> Path:
        return builtin_root(ws) / name

    def create(
        self,
        ws: Path,
        name: str,
        title: str,
        kind: str,
        origin: dict,
        *,
        fix_mode: str | None = None,
    ) -> str:
        target = self.location_for(ws, name)
        if target.exists():
            raise WorkpackError(f'工作包目录已存在：{_rel(ws, target)}', code='conflict')
        target.mkdir(parents=True)
        origin_line = f"> 来源：{origin['summary']}\n" if origin.get('summary') else ''
        modules = origin.get('moduleIds') or []
        module_lines = ''.join(f'> 关联模块：`{m}`\n' for m in modules)
        if kind == 'fix' and fix_mode == 'escaped':
            files = {
                'brief.md': (
                    f'# 漏测复盘：{title}\n\n'
                    f'> 类型：偏差修复（真实场景漏测）\n{origin_line}{module_lines}\n'
                    '<!-- 一页写清复现现象、分流去向（流转/契约回写 vs 代码级回归防线）与修复防线要点；人工确认一次即可直达测试与施工。 -->\n\n'
                    '## 复现现象\n\n## 分流归类\n\n## 修复与防线要点\n'
                ),
                'spec.md': (
                    f'# 规格：{title}\n\n'
                    '<!-- 漏测快车道默认复用 brief.md 复盘卡单次确认；若涉及复杂跨模块状态流转，也可在此补充规格细则。 -->\n'
                ),
                'tasks.md': (
                    f'# 任务：{title}\n\n'
                    f'<!-- 强制先红后绿：先编写复现漏测的失败测试并运行 `bw record-run --workpack {name}` 记录红灯，'
                    '再修复转绿，并完成模型回写或 `bw guard add --workpack '
                    f'{name}` 回归防线入账。 -->\n'
                ),
            }
        elif kind == 'fix' and fix_mode == 'post-hoc':
            files = {
                'brief.md': (
                    f'# 热修补录说明：{title}\n\n'
                    f'> 类型：偏差修复（热修事后补录）\n{origin_line}{module_lines}\n'
                    '<!-- 记录已提交线上热修的根因与需要补绑的回归防线范围；确认一次即可进入补测与防线入账。 -->\n\n'
                    '## 热修背景与根因\n\n## 受保护文件与回归防线\n'
                ),
                'spec.md': (
                    f'# 规格：{title}\n\n'
                    '<!-- 热修事后补录默认复用 brief.md 单次确认。 -->\n'
                ),
                'tasks.md': (
                    f'# 任务：{title}\n\n'
                    f'<!-- 热修事后补录免除前置红灯要求：补充强断言原生回归测试并运行 `bw guard add --post-hoc --workpack {name}` 入账。 -->\n'
                ),
            }
        else:
            files = {
                'brief.md': (
                    f'# 影响评估：{title}\n\n'
                    f'> 类型：{KIND_LABELS[kind]}\n{origin_line}{module_lines}\n'
                    '<!-- 写清这次要做什么、为什么做；波及哪些模块（用反引号写模块 ID）与状态；主要风险。写完后等人确认范围。 -->\n\n'
                    '## 要做什么\n\n## 影响模块\n\n## 涉及状态与流转\n\n## 风险\n'
                ),
                'spec.md': (
                    f'# 规格：{title}\n\n'
                    '<!-- 写清目标业务规则、状态流转变化与验收标准。写完后停下，等人确认规格。 -->\n\n'
                    '## 业务规则\n\n## 流转变化\n\n## 验收标准\n'
                ),
                'tasks.md': (
                    f'# 任务：{title}\n\n'
                    f'<!-- 测试先行：先写会失败的测试并运行 `bw record-run --workpack {name}` 记录红灯，'
                    '再实现并记录绿灯。每项写成 `- [ ] 任务`，完成后改为 `- [x]`。 -->\n'
                ),
            }
        for fname, body in files.items():
            (target / fname).write_text(body, encoding='utf-8')
        return _rel(ws, target)

    def resolve_dir(self, ws: Path, location: str) -> Path:
        return ws / location

    def read(self, ws: Path, location: str) -> dict:
        d = self.resolve_dir(ws, location)
        spec = _read_text(d / 'spec.md')
        return {
            'assessDoc': _read_text(d / 'brief.md'),
            'specDocs': [('spec.md', spec)] if spec is not None else [],
            'tasksDoc': _read_text(d / 'tasks.md'),
            'archived': False,
            'exists': d.is_dir(),
        }

    def watch_paths(self, ws: Path, location: str) -> list[Path]:
        return [self.resolve_dir(ws, location)]


class OpenSpecAdapter:
    """OpenSpec 适配器：`openspec/changes/<name>/` 的 proposal.md / specs/**/spec.md + design.md / tasks.md。"""

    name = 'openspec'

    def detect(self, ws: Path) -> bool:
        return openspec_root_present(ws) and openspec_cli_path() is not None

    def location_for(self, ws: Path, name: str) -> Path:
        return ws / 'openspec/changes' / name

    def create(
        self,
        ws: Path,
        name: str,
        title: str,
        kind: str,
        origin: dict,
        *,
        fix_mode: str | None = None,
    ) -> str:
        target = self.location_for(ws, name)
        if target.is_dir():
            # 已存在的 OpenSpec 变更直接纳管为工作包，不改动其文档格式
            return _rel(ws, target)
        cli = openspec_cli_path()
        if not cli:
            raise WorkpackError(
                '没有找到 openspec 命令，无法用 OpenSpec 创建工作包。'
                f'可先安装（{OPENSPEC_INSTALL_HINT}），或运行 `bw install --workpack-adapter builtin` 改用内置模式。',
                code='adapter',
            )
        try:
            proc = subprocess.run(
                [cli, 'new', 'change', name],
                cwd=ws,
                capture_output=True,
                text=True,
                timeout=120,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise WorkpackError(
                f'调用 openspec 创建工作包失败（{exc}）。可运行 `bw install --workpack-adapter builtin` 改用内置模式。',
                code='adapter',
            ) from exc
        if proc.returncode != 0 or not target.is_dir():
            tail = (proc.stderr or proc.stdout or '').strip().splitlines()[-1:] or ['未知错误']
            raise WorkpackError(
                f'OpenSpec 创建工作包失败：{tail[0][:200]}。可运行 `bw install --workpack-adapter builtin` 改用内置模式。',
                code='adapter',
            )
        if kind == 'fix' and fix_mode in ('escaped', 'post-hoc'):
            os_cfg = target / '.openspec.yaml'
            existing_yaml = _read_text(os_cfg) or 'schema: spec-driven\n'
            if 'skip_specs:' not in existing_yaml:
                os_cfg.write_text(existing_yaml.rstrip('\n') + '\nskip_specs: true\n', encoding='utf-8')
        return _rel(ws, target)

    def resolve_dir(self, ws: Path, location: str) -> Path:
        d = ws / location
        if d.is_dir():
            return d
        archive = ws / 'openspec/changes/archive'
        if archive.is_dir():
            hits = sorted(p for p in archive.glob(f'*-{Path(location).name}') if p.is_dir())
            if hits:
                return hits[-1]
        return d

    def read(self, ws: Path, location: str) -> dict:
        d = self.resolve_dir(ws, location)
        spec_docs: list[tuple[str, str]] = []
        if d.is_dir():
            for p in sorted(d.glob('specs/**/spec.md')):
                txt = _read_text(p)
                if txt is not None:
                    spec_docs.append((p.relative_to(d).as_posix(), txt))
        design = _read_text(d / 'design.md')
        if design is not None:
            spec_docs.append(('design.md', design))
        return {
            'assessDoc': _read_text(d / 'proposal.md'),
            'specDocs': spec_docs,
            'tasksDoc': _read_text(d / 'tasks.md'),
            'archived': d != ws / location and d.is_dir(),
            'exists': d.is_dir(),
        }

    def watch_paths(self, ws: Path, location: str) -> list[Path]:
        return [self.resolve_dir(ws, location)]


_ADAPTERS = {'builtin': BuiltinAdapter(), 'openspec': OpenSpecAdapter()}


def get_adapter(name: str):
    if name not in _ADAPTERS:
        raise WorkpackError(f'不支持的工作包适配器：{name}（可选 openspec / builtin）')
    return _ADAPTERS[name]


def select_adapter(workspace_root: Path | str):
    return get_adapter(adapter_status(workspace_root)['selected'])


# ---------------------------------------------------------------------------
# 注册表
# ---------------------------------------------------------------------------


def _empty_registry() -> dict:
    return {'contractVersion': CONTRACT_VERSION, 'workpacks': {}}


def load_registry(workspace_root: Path | str, *, strict: bool = False) -> dict:
    path = registry_path(workspace_root)
    if not path.exists():
        return _empty_registry()
    data = _read_json_dict(path)
    if data is None or not isinstance(data.get('workpacks'), dict):
        if strict:
            raise WorkpackError(f'工作包登记表已损坏，请检查：{path}', code='conflict')
        return _empty_registry()
    return data


def _save_registry(ws: Path, reg: dict) -> None:
    reg['contractVersion'] = CONTRACT_VERSION
    reg['updatedAt'] = _utc_now()
    _atomic_write_json(registry_path(ws), reg)


def validate_name(name: str) -> str:
    if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
        raise WorkpackError('工作包名称只能用小写字母、数字和连字符（字母或数字开头，最长 63 位）')
    return name


def slugify_title(title: str) -> str:
    """英文标题转 slug；含中文等非 ASCII 字符时回退 `wp-<yyyymmdd>-<4hex>`。"""
    if title and not re.search(r'[^\x00-\x7f]', title):
        s = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:63].rstrip('-')
        if len(s) >= 3 and NAME_PATTERN.fullmatch(s):
            return s
    return f"wp-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:4]}"


def _str_list(raw) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    return sorted({str(x).strip() for x in raw if str(x).strip()})


def _normalize_origin(origin) -> dict:
    o = origin if isinstance(origin, dict) else {}
    return {
        'moduleIds': _str_list(o.get('moduleIds')),
        'refs': _str_list(o.get('refs')),
        'summary': str(o.get('summary') or '').strip(),
    }


def _normalize_relations(raw) -> dict:
    r = raw if isinstance(raw, dict) else {}
    sup_by = str(r.get('supersededBy') or '').strip() or None
    return {
        'blockedBy': _str_list(r.get('blockedBy')),
        'supersedes': _str_list(r.get('supersedes')),
        'supersededBy': sup_by,
    }


def _is_entry_done(entry: dict, docs_archived: bool = False) -> bool:
    return bool(entry.get('completedAt') or entry.get('archivedAt') or entry.get('resolution') in WORKPACK_RESOLUTIONS or docs_archived)


def _effective_resolution(entry: dict, docs_archived: bool = False) -> str | None:
    raw = entry.get('resolution')
    if raw in WORKPACK_RESOLUTIONS:
        return str(raw)
    if entry.get('completedAt') or docs_archived:
        return 'completed'
    if entry.get('archivedAt'):
        return 'cancelled'
    return None


def _validate_no_blocked_by_cycle(reg_workpacks: dict, source_name: str, new_blocked_by: list[str]) -> None:
    for target in new_blocked_by:
        if target == source_name:
            raise WorkpackError('工作包不能将自身设为前置阻塞项')
        if target not in reg_workpacks or not isinstance(reg_workpacks.get(target), dict):
            raise WorkpackError(f'前置依赖工作包不存在：{target}', code='not-found')
    # 检测有向环：从 new_blocked_by 出发沿 blockedBy 遍历若能回到 source_name 则存在循环
    visited: set[str] = set()
    stack = list(new_blocked_by)
    while stack:
        cur = stack.pop()
        if cur == source_name:
            raise WorkpackError('前置阻塞关系存在循环依赖，无法建立', code='conflict')
        if cur in visited:
            continue
        visited.add(cur)
        cur_entry = reg_workpacks.get(cur)
        if isinstance(cur_entry, dict):
            cur_rel = _normalize_relations(cur_entry.get('relations'))
            stack.extend(cur_rel['blockedBy'])


def _decode_attachment_input(ws: Path, item: dict, index: int) -> tuple[str, str, bytes]:
    if not isinstance(item, dict):
        raise WorkpackError('截图附件格式非法：必须为对象')
    src_path_raw = item.get('sourcePath') or (item.get('path') if not item.get('dataBase64') and not item.get('dataUrl') else None)
    if isinstance(src_path_raw, str) and src_path_raw.strip():
        cand = Path(src_path_raw.strip()).expanduser()
        src_file = cand if cand.is_absolute() else (ws / cand)
        if not src_file.is_file() or src_file.is_symlink():
            raise WorkpackError(f'找不到截图文件：{src_path_raw}')
        ext = src_file.suffix.lower()
        mime = EXT_TO_ATTACHMENT_MIME.get(ext)
        if not mime:
            raise WorkpackError(f'不支持的截图格式：{ext or src_file.name}（仅支持 PNG/JPG/WEBP/GIF）')
        raw_bytes = src_file.read_bytes()
        raw_name = item.get('name') or src_file.name
    else:
        mime = str(item.get('mimeType') or '').strip().lower()
        b64_str = str(item.get('dataBase64') or '').strip()
        data_url = str(item.get('dataUrl') or '').strip()
        if not b64_str and data_url.startswith('data:'):
            head, _, tail = data_url.partition(',')
            if ';base64' in head:
                if not mime:
                    mime = head[5:].split(';', 1)[0].strip().lower()
                b64_str = tail.strip()
        if mime == 'image/jpg':
            mime = 'image/jpeg'
        if mime not in ALLOWED_ATTACHMENT_MIMES:
            raise WorkpackError(f'不支持的截图 MIME 类型：{mime or "未提供"}（仅支持 PNG/JPG/WEBP/GIF）')
        if not b64_str:
            raise WorkpackError('截图附件缺少图像内容')
        try:
            raw_bytes = base64.b64decode(b64_str, validate=False)
        except ValueError as exc:
            raise WorkpackError(f'截图 Base64 解码失败：{exc}') from exc
        raw_name = str(item.get('name') or f'screenshot-{index}{ALLOWED_ATTACHMENT_MIMES[mime]}')

    if len(raw_bytes) == 0:
        raise WorkpackError('截图附件内容为空')
    if len(raw_bytes) > MAX_ATTACHMENT_BYTES:
        raise WorkpackError('单张截图大小不能超过 2 MiB')

    base_name = Path(str(raw_name).replace('\\', '/')).name
    stem = re.sub(r'[^A-Za-z0-9._-]+', '-', Path(base_name).stem).strip('.-') or f'screenshot-{index}'
    ext = Path(base_name).suffix.lower()
    if ext not in EXT_TO_ATTACHMENT_MIME:
        ext = ALLOWED_ATTACHMENT_MIMES[mime]
    return f'{stem[:48]}{ext}', mime, raw_bytes


def _persist_attachments(ws: Path, wp_dir: Path, raw_attachments: list[dict] | None, existing_meta: list[dict] | None = None) -> list[dict]:
    meta_list = [dict(x) for x in (existing_meta or ()) if isinstance(x, dict) and x.get('name')]
    if not raw_attachments:
        return meta_list
    if not isinstance(raw_attachments, list):
        raise WorkpackError('attachments 必须为数组')
    att_dir = wp_dir / 'attachments'
    existing_disk_names = {
        p.name
        for p in (att_dir.iterdir() if att_dir.is_dir() else ())
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in EXT_TO_ATTACHMENT_MIME
    }
    known_names = {str(m['name']) for m in meta_list} | existing_disk_names
    if len(known_names) + len(raw_attachments) > MAX_ATTACHMENTS_PER_WORKPACK:
        raise WorkpackError(f'单个工作包最多附带 {MAX_ATTACHMENTS_PER_WORKPACK} 张现场截图')

    att_dir.mkdir(parents=True, exist_ok=True)
    for idx, item in enumerate(raw_attachments, start=len(known_names) + 1):
        safe_name, mime, raw_bytes = _decode_attachment_input(ws, item, idx)
        if safe_name in known_names:
            stem = Path(safe_name).stem
            ext = Path(safe_name).suffix
            seq = 2
            while f'{stem}-{seq}{ext}' in known_names:
                seq += 1
            safe_name = f'{stem}-{seq}{ext}'
        dest = att_dir / safe_name
        tmp = att_dir / f'.tmp-{safe_name}-{uuid.uuid4().hex[:8]}'
        tmp.write_bytes(raw_bytes)
        os.replace(tmp, dest)
        known_names.add(safe_name)
        meta_list.append({'name': safe_name, 'mimeType': mime, 'bytes': len(raw_bytes)})
    return meta_list


def _collect_attachments(
    ws: Path,
    wp_dir: Path,
    entry: dict,
    *,
    include_data: bool = False,
    max_inline_bytes: int | None = None,
) -> list[dict]:
    att_dir = wp_dir / 'attachments'
    if not att_dir.is_dir() or att_dir.is_symlink():
        return []
    ordered_names: list[str] = []
    seen: set[str] = set()
    for m in entry.get('attachments') or ():
        if isinstance(m, dict) and isinstance(m.get('name'), str):
            nm = Path(m['name']).name
            if nm and nm not in seen:
                seen.add(nm)
                ordered_names.append(nm)
    try:
        for child in sorted(att_dir.iterdir(), key=lambda p: p.name):
            if child.is_file() and not child.is_symlink() and not child.name.startswith('.'):
                if child.suffix.lower() in EXT_TO_ATTACHMENT_MIME and child.name not in seen:
                    seen.add(child.name)
                    ordered_names.append(child.name)
    except OSError:
        return []

    inline_cap = MAX_ATTACHMENT_BYTES if max_inline_bytes is None else max(0, int(max_inline_bytes))
    out: list[dict] = []
    for nm in ordered_names:
        fpath = att_dir / nm
        if not fpath.is_file() or fpath.is_symlink():
            continue
        ext = fpath.suffix.lower()
        mime = EXT_TO_ATTACHMENT_MIME.get(ext)
        if not mime:
            continue
        try:
            resolved = fpath.resolve()
            rel_path = resolved.relative_to(ws).as_posix()
            size = resolved.stat().st_size
        except (OSError, ValueError):
            continue
        rec: dict = {
            'name': nm,
            'path': rel_path,
            'mimeType': mime,
            'bytes': size,
        }
        if include_data:
            if 0 < size <= inline_cap:
                try:
                    rec['dataUrl'] = f"data:{mime};base64,{base64.b64encode(resolved.read_bytes()).decode('ascii')}"
                except OSError:
                    rec['dataUrl'] = None
            else:
                rec['dataUrl'] = None
        out.append(rec)
    return out


def _terminate_workpack_intent(ws: Path, entry: dict, reason: str) -> bool:
    ref = entry.get('executionRef')
    if not isinstance(ref, str) or not ref:
        return False
    try:
        intent = load_intent(ws, ref)
    except IntentError:
        return False
    if intent.get('status') in ('pending', 'running', 'blocked-baseline'):
        intent['status'] = 'failed'
        intent['updatedAt'] = _utc_now()
        intent['supersededReason'] = reason
        _intent_atomic_write(intents_dir(ws) / f'{ref}.json', intent)
        return True
    return False


# ---------------------------------------------------------------------------
# 证据、影响范围、执行边界与验收数据
# ---------------------------------------------------------------------------


def read_workpack_runs(workspace_root: Path | str) -> dict[str, list[dict]]:
    """读取 `runs.jsonl`，按工作包分组（保持记录顺序）。"""
    path = runs_log_path(workspace_root)
    grouped: dict[str, list[dict]] = {}
    if not path.is_file():
        return grouped
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return grouped
    for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and isinstance(item.get('workpack'), str):
            grouped.setdefault(item['workpack'], []).append(item)
    return grouped


def _item_triggered_guards(r: dict) -> list[dict]:
    raw = r.get('triggeredGuards')
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for g in raw:
        if isinstance(g, dict) and g.get('scenario'):
            out.append({
                'guardId': str(g.get('guardId') or ''),
                'moduleId': str(g.get('moduleId') or ''),
                'scenario': str(g.get('scenario') or ''),
                'reason': str(g.get('reason') or ''),
                'watchedPaths': [str(p) for p in (g.get('watchedPaths') or ()) if p],
            })
    return out


def compute_evidence(records: list[dict], *, hardened: bool) -> dict:
    """由工作包运行记录推导红绿证据、先红后绿时序与最小回归结果。

    - 红灯：同一测试标识在首次通过之前的失败回执（以及最近一次仍失败的回执）；
    - 绿灯：同一测试标识最近一次为通过的回执；
    - 先红后绿（redBeforeGreen）：存在至少一个当前通过的测试标识，其在通过前拥有时间不晚于绿灯的失败回执；
    - 最小回归：最近一次最小回归批次（`route` / `all-tiers`；工作区未硬化时取任意批次）的整体结果。
    """
    receipts = [r for r in records if r.get('type', 'receipt') == 'receipt' and r.get('testId')]
    batches = [r for r in records if r.get('type') == 'batch']

    def _item(r: dict) -> dict:
        item = {'testId': r['testId'], 'at': r.get('at'), 'exitCode': r.get('exitCode')}
        trig = _item_triggered_guards(r)
        if trig:
            item['triggeredGuards'] = trig
        return item

    by_test: dict[str, list[dict]] = {}
    for r in receipts:
        by_test.setdefault(str(r['testId']), []).append(r)
    red: list[dict] = []
    green: list[dict] = []
    failing: list[str] = []
    triggered_guards: list[dict] = []
    seen_trig: set[str] = set()
    red_before_green = False

    for tid, lst in by_test.items():
        seen_pass = False
        earliest_fail_at: str | None = None
        has_fail_before_pass = False
        for r in lst:
            if r.get('exitCode') == 0:
                seen_pass = True
                if earliest_fail_at is not None:
                    pass_at = str(r.get('at') or '')
                    if not earliest_fail_at or not pass_at or earliest_fail_at <= pass_at:
                        has_fail_before_pass = True
            else:
                fail_at = str(r.get('at') or '')
                if earliest_fail_at is None or (fail_at and fail_at < earliest_fail_at):
                    earliest_fail_at = fail_at
                if not seen_pass:
                    red.append(_item(r))
        last = lst[-1]
        if last.get('exitCode') == 0:
            green.append(_item(last))
            if has_fail_before_pass:
                last_at = str(last.get('at') or '')
                if earliest_fail_at is not None and (not earliest_fail_at or not last_at or earliest_fail_at <= last_at):
                    red_before_green = True
        else:
            failing.append(tid)
            if seen_pass:
                red.append(_item(last))
            for tg in _item_triggered_guards(last):
                key = tg['guardId'] or f"{tg['scenario']}:{tg['reason']}"
                if key not in seen_trig:
                    seen_trig.add(key)
                    triggered_guards.append(tg)
    reg_batches = [b for b in batches if b.get('mode') in REGRESSION_RUN_MODES] if hardened else batches
    if not reg_batches:
        regression = 'none'
    else:
        regression = 'passed' if reg_batches[-1].get('passed') else 'failed'
    order = lambda x: (str(x.get('at') or ''), x['testId'])  # noqa: E731
    return {
        'red': sorted(red, key=order),
        'green': sorted(green, key=order),
        'redBeforeGreen': red_before_green,
        'regression': regression,
        'failingTestIds': sorted(failing),
        'triggeredGuards': triggered_guards,
    }


_DIFF_CACHE: dict[tuple, dict | None] = {}


def _cached_blueprint_diff(old_ir_path: str, new_ir_path: str) -> dict | None:
    try:
        key = (old_ir_path, new_ir_path, Path(old_ir_path).stat().st_mtime_ns, Path(new_ir_path).stat().st_mtime_ns)
    except OSError:
        return None
    if key in _DIFF_CACHE:
        return _DIFF_CACHE[key]
    try:
        ensure_module_scripts_on_path('understanding-model', 'document-expression')
        from document_expression_api import blueprint_diff  # noqa: WPS433

        old_ir = json.loads(Path(old_ir_path).read_text(encoding='utf-8'))
        new_ir = json.loads(Path(new_ir_path).read_text(encoding='utf-8'))
        diff = blueprint_diff(old_ir, new_ir)
    except Exception:  # pragma: no cover - 快照损坏时退化为不可比对
        diff = None
    if len(_DIFF_CACHE) > 64:
        _DIFF_CACHE.clear()
    _DIFF_CACHE[key] = diff
    return diff


class _Context:
    """单次列表 / 查询内的惰性缓存（蓝图、Git、事件流、运行记录）。"""

    _MISSING = object()

    def __init__(
        self,
        ws: Path,
        *,
        reg_workpacks: dict | None = None,
        include_attachment_data: bool = False,
        max_inline_bytes: int | None = None,
    ) -> None:
        self.ws = ws
        self.reg_workpacks = reg_workpacks if isinstance(reg_workpacks, dict) else {}
        self.include_attachment_data = include_attachment_data
        self.max_inline_bytes = max_inline_bytes
        self._bp = self._MISSING
        self._ir = self._MISSING
        self._module_ids: set[str] | None = None
        self._git_state: dict | None = None
        self._events: list[dict] | None = None
        self._runs: dict[str, list[dict]] | None = None
        self._hardened: bool | None = None

    @property
    def bp_info(self) -> dict | None:
        if self._bp is self._MISSING:
            self._bp = locate_latest_blueprint(self.ws)
        return self._bp  # type: ignore[return-value]

    @property
    def latest_ir(self) -> dict | None:
        if self._ir is self._MISSING:
            bp = self.bp_info
            self._ir = _read_json_dict(Path(bp['statechartIr'])) if bp and bp.get('statechartIr') else None
        return self._ir  # type: ignore[return-value]

    @property
    def module_ids(self) -> set[str]:
        if self._module_ids is None:
            ir = self.latest_ir or {}
            self._module_ids = {str(m.get('id')) for m in ir.get('modules', ()) if isinstance(m, dict) and m.get('id')}
        return self._module_ids

    @property
    def git_state(self) -> dict:
        if self._git_state is None:
            try:
                self._git_state = probe_git_state(self.ws)
            except Exception:  # pragma: no cover
                self._git_state = {}
        return self._git_state

    @property
    def branch(self) -> str | None:
        return self.git_state.get('branch')

    @property
    def events(self) -> list[dict]:
        if self._events is None:
            self._events = read_live_events(self.ws, limit=0)
        return self._events

    @property
    def runs(self) -> dict[str, list[dict]]:
        if self._runs is None:
            self._runs = read_workpack_runs(self.ws)
        return self._runs

    @property
    def hardened(self) -> bool:
        if self._hardened is None:
            try:
                hdir = resolve_workspace_paths(self.ws)['hardeningDir']
            except Exception:  # pragma: no cover
                hdir = self.ws / '.boundwright/hardening'
            self._hardened = (hdir / 'CURRENT.json').is_file() or (self.ws / '.boundwright/hardening/CURRENT.json').is_file()
        return self._hardened


def _confirmed_rationale_for(impact_module_ids: list[str], ctx: _Context) -> list[dict]:
    """提取工作包影响模块的已确认设计脉络摘要，供评估阶段对照是否违背现行方案与设计。"""
    ir = ctx.latest_ir
    rat = ((ir.get('understanding') or {}).get('rationale')) if isinstance(ir, dict) else None
    if not isinstance(rat, dict) or not impact_module_ids:
        return []
    mset = set(impact_module_ids)
    result: list[dict] = []
    for mod in rat.get('modules') or ():
        if not isinstance(mod, dict):
            continue
        mid = str(mod.get('moduleId') or '')
        if mid not in mset:
            continue
        confirmed_layers: dict[str, str] = {}
        for k in ('requirement', 'solution', 'design'):
            layer = mod.get(k)
            if isinstance(layer, dict) and layer.get('status') == 'confirmed' and layer.get('statement'):
                confirmed_layers[k] = str(layer['statement'])
        if confirmed_layers:
            result.append({
                'moduleId': mid,
                'moduleName': mod.get('moduleName') or mid,
                **confirmed_layers,
            })
    return result


def _impact_modules(entry: dict, assess_text: str | None, ctx: _Context) -> list[str]:
    ids = set(entry.get('origin', {}).get('moduleIds') or ()) | set(entry.get('impactModuleIds') or ())
    known = ctx.module_ids
    if assess_text and known:
        for tok in _BACKTICK_RE.findall(_COMMENT_RE.sub('', assess_text)):
            if tok.strip() in known:
                ids.add(tok.strip())
    return sorted(ids)


def _boundary_for(entry: dict, ctx: _Context) -> dict:
    ref = entry.get('executionRef')
    result = {'baselineChanged': False, 'interceptCount': 0, 'active': False}
    if not ref:
        return result
    try:
        intent = load_intent(ctx.ws, ref)
    except IntentError:
        return result
    status = intent.get('status')
    result['active'] = status == 'running'
    git_base = intent.get('gitBaseline') or {}
    base_branch = git_base.get('branch')
    base_commit = git_base.get('headCommit')
    cur_commit = ctx.git_state.get('headCommit')
    if status in ('pending', 'running', 'blocked-baseline') and not _is_entry_done(entry):
        branch_changed = bool(base_branch and ctx.branch and ctx.branch != base_branch)
        commit_changed = bool(base_commit and cur_commit and cur_commit != base_commit)
        result['baselineChanged'] = status == 'blocked-baseline' or branch_changed or commit_changed
    result['interceptCount'] = sum(
        1
        for ev in ctx.events
        if ev.get('intentId') == ref and ev.get('status') == 'blocked' and str(ev.get('step') or '').startswith('pre-tool')
    )
    return result


def _load_active_guards_raw(ws: Path) -> tuple[list[dict], list[dict]]:
    """仅用于内部验收门禁与未硬化暂存回归（绝不注入工作包评估/规格视图）。返回 `(hardening_guards, staged_guards)`。"""
    hardening_guards: list[dict] = []
    staged_guards: list[dict] = []
    try:
        hdir = resolve_workspace_paths(ws)['hardeningDir']
    except Exception:
        hdir = ws / '.boundwright/hardening'
    for cand_hdir in (hdir, ws / '.boundwright/hardening'):
        ptr = _read_json_dict(cand_hdir / 'CURRENT.json')
        rel_dir = ptr.get('directory') if isinstance(ptr, dict) else None
        if isinstance(rel_dir, str) and rel_dir and '..' not in Path(rel_dir).parts:
            man = _read_json_dict(cand_hdir / rel_dir / 'hardening-manifest.json')
            if isinstance(man, dict):
                raw_g = (man.get('coverageLedger') or {}).get('regressionGuards')
                if isinstance(raw_g, list):
                    hardening_guards = [g for g in raw_g if isinstance(g, dict) and g.get('status') == 'active']
                break
    staged_doc = _read_json_dict(staged_guards_path(ws))
    if isinstance(staged_doc, dict) and isinstance(staged_doc.get('guards'), list):
        staged_guards = [g for g in staged_doc['guards'] if isinstance(g, dict) and g.get('status') == 'active']
    return hardening_guards, staged_guards


def _has_recorded_guard_for_workpack(ws: Path, wp_name: str) -> bool:
    h_guards, s_guards = _load_active_guards_raw(ws)
    return any(g.get('originWorkpack') == wp_name for g in (*h_guards, *s_guards))


def staged_guards_for_modules(ws: Path, module_ids: list[str]) -> list[dict]:
    """返回未硬化工作区中归属指定影响模块的生效暂存回归防线。"""
    _, s_guards = _load_active_guards_raw(ws)
    if not module_ids:
        return []
    mset = set(module_ids)
    return [g for g in s_guards if g.get('moduleId') in mset and isinstance(g.get('command'), str) and g['command'].strip()]


def _execute_unhardened_staged_guards_if_needed(ws: Path, wp_name: str, impact_module_ids: list[str], existing_records: list[dict]) -> list[dict]:
    """在未硬化工作区完成验收时，自动补跑触及模块尚未实跑的暂存回归防线命令并追加回执。"""
    import shlex

    matched = staged_guards_for_modules(ws, impact_module_ids)
    if not matched:
        return []
    ev = compute_evidence(existing_records, hardened=False)
    green_cmds = {item['testId'] for item in ev['green']}
    pending_by_cmd: dict[str, list[dict]] = {}
    for g in matched:
        cmd = g['command'].strip()
        if cmd not in green_cmds:
            pending_by_cmd.setdefault(cmd, []).append(g)
    if not pending_by_cmd:
        return []

    appended: list[dict] = []
    any_failed = False
    for cmd_str, guards_for_cmd in pending_by_cmd.items():
        argv = shlex.split(cmd_str)
        if argv and argv[0] in ('python', 'python3'):
            argv[0] = sys.executable
        t0 = time.monotonic()
        try:
            proc = subprocess.run(argv, cwd=ws, capture_output=True, text=True)
            exit_code = proc.returncode
        except FileNotFoundError:
            exit_code = 127
        dur_ms = int((time.monotonic() - t0) * 1000)
        rec = {
            'type': 'receipt',
            'workpack': wp_name,
            'testId': cmd_str,
            'command': cmd_str,
            'tier': 'guard',
            'moduleIds': sorted({str(g.get('moduleId') or '') for g in guards_for_cmd if g.get('moduleId')}),
            'exitCode': exit_code,
            'at': _utc_now(),
            'durationMs': dur_ms,
        }
        if exit_code != 0:
            any_failed = True
            rec['triggeredGuards'] = [
                {
                    'guardId': g.get('guardId', ''),
                    'moduleId': g.get('moduleId', ''),
                    'scenario': g.get('scenario', ''),
                    'reason': g.get('reason', ''),
                    'watchedPaths': list(g.get('watchedPaths') or ()),
                }
                for g in guards_for_cmd
            ]
        appended.append(rec)
    appended.append({
        'type': 'batch',
        'workpack': wp_name,
        'mode': 'route',
        'passed': not any_failed,
        'executedCommands': len(pending_by_cmd),
        'at': _utc_now(),
    })
    log_file = runs_log_path(ws)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    raw = ''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in appended).encode('utf-8')
    fd = os.open(log_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, raw)
    finally:
        os.close(fd)
    return appended


def _verification_for(entry: dict, ctx: _Context, evidence: dict) -> dict:
    baseline = entry.get('baseline') if isinstance(entry.get('baseline'), dict) else {}
    bp = ctx.bp_info
    cur_snap = bp.get('snapshotDir') if bp else None
    snapshot_changed = bool(cur_snap) and cur_snap != baseline.get('snapshotDir')
    diff = None
    if snapshot_changed and baseline.get('statechartIr') and bp and bp.get('statechartIr'):
        diff = _cached_blueprint_diff(baseline['statechartIr'], bp['statechartIr'])
    has_guard = _has_recorded_guard_for_workpack(ctx.ws, entry['name'])
    return {
        'regression': evidence['regression'],
        'snapshotChanged': snapshot_changed,
        'diff': diff,
        'hasGuardRecorded': has_guard,
    }


def _gate_status(gate, digest: str | None) -> str:
    if not isinstance(gate, dict) or not gate.get('confirmedAt'):
        return 'pending'
    if digest is None or gate.get('digest') != digest:
        return 'stale'
    return 'confirmed'


def _effective_fix_mode(kind: str, fix_mode: str | None) -> str | None:
    if kind != 'fix':
        return None
    return fix_mode if fix_mode in FIX_MODES else 'standard'


def is_single_gate_workpack(kind: str, fix_mode: str | None) -> bool:
    return kind == 'fix' and _effective_fix_mode(kind, fix_mode) in ('escaped', 'post-hoc')


def requires_red_before_green(kind: str, fix_mode: str | None) -> bool:
    if kind == 'feature':
        return True
    if kind == 'fix':
        return _effective_fix_mode(kind, fix_mode) in ('standard', 'escaped')
    return False


def infer_stage(
    *,
    has_assess: bool,
    has_spec: bool,
    gates: dict,
    digests: dict,
    tasks_done: int,
    tasks_total: int,
    evidence: dict,
    verification=None,
    completed: bool = False,
    baseline_changed: bool = False,
    kind: str = 'feature',
    fix_mode: str | None = None,
) -> tuple[str, dict, list[str]]:
    """确定性阶段推断，返回 `(stage, gateStatus, blockers)`；`verification` 可为字典或惰性可调用对象。"""
    eff_fix = _effective_fix_mode(kind, fix_mode)
    single_gate = is_single_gate_workpack(kind, eff_fix)
    gate_status = {g: _gate_status((gates or {}).get(g), (digests or {}).get(g)) for g in WORKPACK_GATES}
    if completed:
        return 'done', gate_status, []
    blockers: list[str] = []

    if not has_assess:
        return 'assess', gate_status, ['还没有写漏测复盘说明' if eff_fix == 'escaped' else '还没有写影响评估']
    if gate_status['scope'] == 'pending':
        return 'assess', gate_status, ['漏测复盘待确认' if eff_fix == 'escaped' else '影响范围待确认']
    if gate_status['scope'] == 'stale':
        return 'assess', gate_status, ['漏测复盘已修改，需重新确认' if eff_fix == 'escaped' else '影响评估已修改，需重新确认范围']

    if not single_gate:
        if not has_spec:
            return 'spec', gate_status, ['还没有写规格']
        if gate_status['spec'] == 'pending':
            return 'spec', gate_status, ['规格待确认']
        if gate_status['spec'] == 'stale':
            return 'spec', gate_status, ['规格已修改，需重新确认']
    elif gate_status['spec'] == 'stale':
        return 'assess', gate_status, ['漏测复盘已修改，需重新确认' if eff_fix == 'escaped' else '影响评估已修改，需重新确认范围']

    build_blockers: list[str] = []
    if baseline_changed:
        build_blockers.append('基准已变化')
    if tasks_total == 0:
        build_blockers.append('还没有拆解任务')
    elif tasks_done < tasks_total:
        build_blockers.append(f'还有 {tasks_total - tasks_done} 项任务未完成')
    if not evidence.get('green'):
        build_blockers.append('缺少测试实跑证据')
    elif evidence.get('failingTestIds'):
        build_blockers.append('有测试最近一次实跑未通过')
        for tg in evidence.get('triggeredGuards') or ():
            scen = str(tg.get('scenario') or '').strip()
            rsn = str(tg.get('reason') or '').strip()
            if scen and rsn:
                build_blockers.append(f'触发历史防线：{scen}（{rsn}）')
            elif scen:
                build_blockers.append(f'触发历史防线：{scen}')
    elif requires_red_before_green(kind, eff_fix) and not evidence.get('redBeforeGreen'):
        build_blockers.append('缺少先失败后通过的测试实跑证据')
    if build_blockers:
        return 'build', gate_status, build_blockers

    ver = verification() if callable(verification) else (verification or {})
    regression = ver.get('regression', evidence.get('regression', 'none'))
    if regression == 'none':
        blockers.append('还没有跑最小回归')
    elif regression != 'passed':
        blockers.append('最小回归未通过')

    diff = ver.get('diff')
    has_guard_recorded = bool(ver.get('hasGuardRecorded'))
    has_model_progress = bool(isinstance(diff, dict) and len(diff.get('progress') or ()) > 0)

    if eff_fix == 'escaped':
        if not ver.get('snapshotChanged') and not has_guard_recorded:
            blockers.append('尚未回写模型规则或登记回归防线')
        elif ver.get('snapshotChanged') and not has_model_progress and not has_guard_recorded:
            blockers.append('尚未回写模型规则或登记回归防线')
    elif eff_fix == 'post-hoc':
        if not ver.get('snapshotChanged') and not has_guard_recorded:
            blockers.append('尚未登记回归防线或刷新蓝图快照')
    else:
        if not ver.get('snapshotChanged'):
            blockers.append('还没有生成新的蓝图快照')

    if isinstance(diff, dict) and diff.get('hasRegression'):
        blockers.append(f"蓝图出现 {len(diff.get('regressions') or ())} 处回退")
    return 'verify', gate_status, blockers


_NEXT_STEPS = {
    'assess': '补全影响评估，然后确认范围',
    'spec': '写好规格后停下，等人确认',
    'build': '先写测试并记录红灯，再实现并记录绿灯',
    'verify': '跑最小回归并刷新蓝图快照，然后完成验收',
    'done': '已归档',
}


def _iso_mtime(paths: list[Path]) -> str | None:
    latest = 0.0
    for p in paths:
        try:
            if p.is_dir():
                for child in p.rglob('*'):
                    if child.is_file():
                        latest = max(latest, child.stat().st_mtime)
            elif p.is_file():
                latest = max(latest, p.stat().st_mtime)
        except OSError:
            continue
    return datetime.fromtimestamp(latest, timezone.utc).isoformat() if latest else None


def _build_view(ws: Path, entry: dict, ctx: _Context) -> tuple[dict, dict]:
    adapter = get_adapter(entry.get('adapter') or 'builtin')
    try:
        docs = adapter.read(ws, entry['location'])
    except OSError:
        docs = {'assessDoc': None, 'specDocs': [], 'tasksDoc': None, 'archived': False, 'exists': False}
    wp_kind = entry.get('kind') or 'feature'
    eff_fix = _effective_fix_mode(wp_kind, entry.get('fixMode'))
    single_gate = is_single_gate_workpack(wp_kind, eff_fix)

    assess_text = docs['assessDoc']
    spec_docs: list[tuple[str, str]] = docs['specDocs']
    has_assess = has_content(assess_text)
    raw_has_spec = any(has_content(t) for _, t in spec_docs)
    has_spec = (has_assess or raw_has_spec) if single_gate else raw_has_spec
    tasks = parse_tasks(docs['tasksDoc'])
    scope_digest = doc_digest([('assess', assess_text)]) if has_assess else None
    if single_gate:
        if raw_has_spec and has_assess:
            spec_digest = doc_digest([('assess', assess_text), *spec_docs])
        else:
            spec_digest = scope_digest
    else:
        spec_digest = doc_digest(spec_docs) if raw_has_spec else None
    digests = {
        'scope': scope_digest,
        'spec': spec_digest,
    }
    evidence = compute_evidence(ctx.runs.get(entry['name'], []), hardened=ctx.hardened)
    boundary = _boundary_for(entry, ctx)
    ver_cache: dict = {}

    def _lazy_verification() -> dict:
        if not ver_cache:
            ver_cache.update(_verification_for(entry, ctx, evidence))
        return ver_cache

    tasks_done = sum(1 for t in tasks if t['done'])
    docs_archived = bool(docs.get('archived'))
    is_done = bool(entry.get('completedAt') or entry.get('archivedAt') or entry.get('resolution') in WORKPACK_RESOLUTIONS)
    resolution = _effective_resolution(entry, docs_archived)
    relations = _normalize_relations(entry.get('relations'))
    stage, gate_status, blockers = infer_stage(
        has_assess=has_assess,
        has_spec=has_spec,
        gates=entry.get('gates') or {},
        digests=digests,
        tasks_done=tasks_done,
        tasks_total=len(tasks),
        evidence=evidence,
        verification=_lazy_verification,
        completed=is_done,
        baseline_changed=boundary['baselineChanged'],
        kind=wp_kind,
        fix_mode=eff_fix,
    )
    if stage != 'done' and relations['blockedBy'] and ctx.reg_workpacks:
        upstream_blockers: list[str] = []
        for b_name in relations['blockedBy']:
            b_entry = ctx.reg_workpacks.get(b_name)
            if isinstance(b_entry, dict) and not _is_entry_done(b_entry):
                upstream_blockers.append(f"等待前置工作包：{b_entry.get('title') or b_name}")
        if upstream_blockers:
            blockers = [*upstream_blockers, *blockers]

    next_step = _NEXT_STEPS[stage]
    if stage == 'done':
        if resolution == 'superseded':
            next_step = f"已并入工作包 {relations['supersededBy']}" if relations['supersededBy'] else '已并入其他工作包'
        elif resolution == 'cancelled':
            next_step = '已关闭归档'
        else:
            next_step = '已归档'
    elif stage == 'verify' and not blockers:
        next_step = f"可以完成验收：bw workpack complete {entry['name']}"
    elif stage == 'assess' and has_assess:
        next_step = '确认复盘并开工' if single_gate else '确认影响范围'
    elif stage == 'assess' and eff_fix == 'escaped':
        next_step = '补全漏测复盘卡（复现现象、分流归类、防线要点），确认一次即可开工'
    elif stage == 'spec' and has_spec:
        next_step = '确认规格'
    elif stage == 'build' and eff_fix == 'post-hoc':
        next_step = '补充强断言回归测试并通过 bw guard add --post-hoc 入账'

    spec_texts = [t for _, t in spec_docs if has_content(t)]
    if single_gate and not spec_texts and has_assess and assess_text:
        spec_texts = [assess_text]
    run_times = [str(r.get('at')) for r in ctx.runs.get(entry['name'], []) if r.get('at')]
    doc_mtime = _iso_mtime(adapter.watch_paths(ws, entry['location']))
    updated_at = max([x for x in (entry.get('updatedAt'), doc_mtime, *run_times) if x] or [entry.get('createdAt') or _utc_now()])
    origin = _normalize_origin(entry.get('origin'))
    wp_dir = adapter.resolve_dir(ws, entry['location'])
    attachments_view = _collect_attachments(
        ws,
        wp_dir,
        entry,
        include_data=ctx.include_attachment_data,
        max_inline_bytes=ctx.max_inline_bytes,
    )
    ev_out = {
        'red': evidence['red'],
        'green': evidence['green'],
        'redBeforeGreen': evidence['redBeforeGreen'],
        'regression': evidence['regression'],
        'failingTestIds': evidence['failingTestIds'],
    }
    if evidence.get('triggeredGuards'):
        ev_out['triggeredGuards'] = evidence['triggeredGuards']
    view = {
        'contractVersion': CONTRACT_VERSION,
        'name': entry['name'],
        'title': entry.get('title') or entry['name'],
        'kind': wp_kind,
        'fixMode': eff_fix,
        'adapter': adapter.name,
        'location': entry['location'],
        'origin': origin,
        'painPoint': str(entry.get('painPoint') or '').strip(),
        'attachments': attachments_view,
        'relations': relations,
        'resolution': resolution,
        'archiveReason': str(entry.get('archiveReason') or '').strip() or None,
        'stage': stage,
        'gates': {g: (entry.get('gates') or {}).get(g) for g in WORKPACK_GATES},
        'gateStatus': gate_status,
        'docs': {'assess': has_assess, 'spec': has_spec, 'tasks': bool(tasks)},
        'progress': {'tasksDone': tasks_done, 'tasksTotal': len(tasks)},
        'tasks': tasks,
        'evidence': ev_out,
        'impactModuleIds': (impact_mids := _impact_modules(entry, assess_text, ctx)),
        'confirmedRationale': _confirmed_rationale_for(impact_mids, ctx),
        'assessSummary': summarize(assess_text, max_lines=4, max_chars=240),
        'assessText': normalize_doc(assess_text) if (has_assess and assess_text) else '',
        'specSummary': summarize('\n'.join(spec_texts)),
        'specText': '\n\n---\n\n'.join(normalize_doc(t) for t in spec_texts),
        'blockers': blockers,
        'nextStep': next_step,
        'boundary': boundary,
        'executionRef': entry.get('executionRef'),
        'resultDiff': entry.get('resultDiff'),
        'lastVerification': entry.get('lastVerification'),
        'archived': bool(docs_archived or is_done),
        'shortCommand': f"/bw workpack {entry['name']}",
        'createdAt': entry.get('createdAt'),
        'updatedAt': updated_at,
    }
    internals = {'digests': digests, 'verification': ver_cache if ver_cache else None, 'lazyVerification': _lazy_verification}
    return view, internals


# ---------------------------------------------------------------------------
# 公共接口
# ---------------------------------------------------------------------------


def list_workpacks(
    workspace_root: Path | str,
    *,
    include_attachment_data: bool = False,
    max_inline_bytes: int | None = None,
) -> list[dict]:
    """列出全部工作包的统一契约视图（按创建时间倒序）。"""
    ws = Path(workspace_root).resolve()
    reg = load_registry(ws)
    ctx = _Context(
        ws,
        reg_workpacks=reg['workpacks'],
        include_attachment_data=include_attachment_data,
        max_inline_bytes=max_inline_bytes,
    )
    views: list[dict] = []
    for name in sorted(reg['workpacks']):
        entry = reg['workpacks'][name]
        if not isinstance(entry, dict) or not entry.get('location'):
            continue
        entry.setdefault('name', name)
        try:
            views.append(_build_view(ws, entry, ctx)[0])
        except WorkpackError:
            continue
    views.sort(key=lambda v: (str(v.get('createdAt') or ''), v['name']), reverse=True)
    return views


def get_workpack(
    workspace_root: Path | str,
    name: str,
    *,
    include_attachment_data: bool = False,
    max_inline_bytes: int | None = None,
) -> dict:
    ws = Path(workspace_root).resolve()
    validate_name(name)
    reg = load_registry(ws)
    entry = reg['workpacks'].get(name)
    if not isinstance(entry, dict):
        raise WorkpackError(f'找不到工作包：{name}', code='not-found')
    entry.setdefault('name', name)
    ctx = _Context(
        ws,
        reg_workpacks=reg['workpacks'],
        include_attachment_data=include_attachment_data,
        max_inline_bytes=max_inline_bytes,
    )
    return _build_view(ws, entry, ctx)[0]


def create_workpack(
    workspace_root: Path | str,
    *,
    title: str,
    kind: str,
    name: str | None = None,
    origin: dict | None = None,
    impact_module_ids: list[str] | None = None,
    adapter: str | None = None,
    fix_mode: str | None = None,
    pain_point: str | None = None,
    attachments: list[dict] | None = None,
    blocked_by: list[str] | None = None,
    supersedes: list[str] | None = None,
    archive_superseded: bool = False,
) -> dict:
    """立项工作包：校验名称与类型、调用适配器创建承载目录并原子登记，新工作包处于「影响评估」阶段。"""
    ws = Path(workspace_root).resolve()
    if not ws.is_dir():
        raise WorkpackError(f'工作区目录不存在：{ws}')
    clean_title = str(title or '').strip()
    if not clean_title:
        raise WorkpackError('请填写工作包标题')
    if kind not in WORKPACK_KINDS:
        raise WorkpackError('工作包类型只能是 feature（新功能）、fix（偏差修复）或 harden（模块硬化）')
    if fix_mode is not None:
        raw_fm = str(fix_mode).strip().lower() or 'standard'
        if raw_fm not in FIX_MODES:
            raise WorkpackError('修复模式只能是 standard、escaped（真实场景漏测）或 post-hoc（热修事后补录）')
        if raw_fm != 'standard' and kind != 'fix':
            raise WorkpackError('仅偏差修复（fix）工作包支持设置漏测快车道或热修事后补录模式')
        eff_fix = raw_fm if kind == 'fix' else None
    else:
        eff_fix = 'standard' if kind == 'fix' else None
    clean_name = validate_name(str(name).strip()) if name and str(name).strip() else slugify_title(clean_title)
    norm_origin = _normalize_origin(origin)
    clean_pain = str(pain_point or '').strip()
    clean_blocked_by = _str_list(blocked_by)
    clean_supersedes = _str_list(supersedes)
    adapter_name = adapter or adapter_status(ws)['selected']
    adp = get_adapter(adapter_name)
    archived_targets: list[str] = []
    with _registry_lock(ws):
        reg = load_registry(ws, strict=True)
        if clean_name in reg['workpacks']:
            raise WorkpackError(f'已存在同名工作包：{clean_name}', code='conflict')
        if clean_blocked_by:
            _validate_no_blocked_by_cycle(reg['workpacks'], clean_name, clean_blocked_by)
        for sup_name in clean_supersedes:
            if sup_name == clean_name:
                raise WorkpackError('工作包不能替代自身')
            sup_entry = reg['workpacks'].get(sup_name)
            if not isinstance(sup_entry, dict):
                raise WorkpackError(f'被替代的原工作包不存在：{sup_name}', code='not-found')
            if archive_superseded and _effective_resolution(sup_entry) == 'completed':
                raise WorkpackError(f'原工作包 {sup_name} 已正式验收完成，不能再次并入归档', code='precondition')

        location = adp.create(ws, clean_name, clean_title, kind, norm_origin, fix_mode=eff_fix)
        wp_dir = adp.resolve_dir(ws, location)
        saved_attachments = _persist_attachments(ws, wp_dir, attachments)
        now_ts = _utc_now()
        reg['workpacks'][clean_name] = {
            'name': clean_name,
            'title': clean_title,
            'kind': kind,
            'fixMode': eff_fix,
            'adapter': adp.name,
            'location': location,
            'origin': norm_origin,
            'painPoint': clean_pain,
            'attachments': saved_attachments,
            'relations': {
                'blockedBy': clean_blocked_by,
                'supersedes': clean_supersedes,
                'supersededBy': None,
            },
            'resolution': None,
            'archiveReason': None,
            'archivedAt': None,
            'impactModuleIds': _str_list(impact_module_ids),
            'gates': {'scope': None, 'spec': None},
            'executionRef': None,
            'baseline': None,
            'resultDiff': None,
            'lastVerification': None,
            'completedAt': None,
            'createdAt': now_ts,
            'updatedAt': now_ts,
        }
        for sup_name in clean_supersedes:
            sup_entry = reg['workpacks'][sup_name]
            sup_rel = _normalize_relations(sup_entry.get('relations'))
            sup_rel['supersededBy'] = clean_name
            sup_entry['relations'] = sup_rel
            if archive_superseded and not _is_entry_done(sup_entry):
                sup_entry['resolution'] = 'superseded'
                sup_entry['archivedAt'] = now_ts
                sup_entry['archiveReason'] = f'已并入替代工作包 {clean_name}'
                sup_entry['updatedAt'] = now_ts
                _terminate_workpack_intent(ws, sup_entry, f'原工作包已并入新工作包 {clean_name}')
                archived_targets.append(sup_name)
        _save_registry(ws, reg)
    append_live_event(
        ws,
        'workpack.created',
        module_ids=norm_origin['moduleIds'],
        step='workpack-created',
        status='pending',
        summary=f'已立项{KIND_LABELS[kind]}工作包「{clean_title}」',
        extra={'workpack': clean_name, **({'fixMode': eff_fix} if eff_fix else {})},
    )
    for sup_name in archived_targets:
        append_live_event(
            ws,
            'workpack.archived',
            step='workpack-superseded',
            status='completed',
            summary=f'工作包 {sup_name} 已并入「{clean_title}」并归档',
            extra={'workpack': sup_name, 'resolution': 'superseded', 'supersededBy': clean_name},
        )
    return get_workpack(ws, clean_name)


def update_workpack_context(
    workspace_root: Path | str,
    name: str,
    *,
    pain_point: str | None = None,
    attachments: list[dict] | None = None,
    blocked_by: list[str] | None = None,
) -> dict:
    """为活跃工作包补充痛点背景、上传/粘贴本地截图或更新前置阻塞依赖。"""
    ws = Path(workspace_root).resolve()
    validate_name(name)
    with _registry_lock(ws):
        reg = load_registry(ws, strict=True)
        entry = reg['workpacks'].get(name)
        if not isinstance(entry, dict):
            raise WorkpackError(f'找不到工作包：{name}', code='not-found')
        entry.setdefault('name', name)
        if _is_entry_done(entry):
            raise WorkpackError('工作包已归档，不能修改上下文与关联关系', code='precondition')
        if blocked_by is not None:
            clean_blocked = _str_list(blocked_by)
            _validate_no_blocked_by_cycle(reg['workpacks'], name, clean_blocked)
            rel = _normalize_relations(entry.get('relations'))
            rel['blockedBy'] = clean_blocked
            entry['relations'] = rel
        if pain_point is not None:
            entry['painPoint'] = str(pain_point).strip()
        if attachments:
            adp = get_adapter(entry.get('adapter') or 'builtin')
            wp_dir = adp.resolve_dir(ws, entry['location'])
            entry['attachments'] = _persist_attachments(ws, wp_dir, attachments, entry.get('attachments'))
        entry['updatedAt'] = _utc_now()
        _save_registry(ws, reg)
    return get_workpack(ws, name)


def archive_workpack(
    workspace_root: Path | str,
    name: str,
    *,
    resolution: str,
    superseded_by: str | None = None,
    reason: str | None = None,
    by: str | None = None,
) -> dict:
    """将未走完正式验收的工作包按 `superseded`（并入已有包）或 `cancelled`（直接关闭）归档，并自动终止悬挂施工意图单。"""
    ws = Path(workspace_root).resolve()
    validate_name(name)
    res_mode = str(resolution or '').strip().lower()
    if res_mode not in ('superseded', 'cancelled'):
        raise WorkpackError('归档方式只能是 superseded（并入已有工作包）或 cancelled（直接关闭）')
    clean_reason = str(reason or '').strip()
    target_name = str(superseded_by or '').strip() if superseded_by else ''
    if res_mode == 'superseded':
        if not target_name:
            raise WorkpackError('并入归档时必须指定承接的目标工作包（supersededBy）')
        validate_name(target_name)
        if target_name == name:
            raise WorkpackError('不能将工作包并入自身')
    else:
        if not clean_reason:
            raise WorkpackError('直接关闭工作包时请填写一句话关闭原因')

    who = str(by or '').strip() or 'user'
    terminated_intent = False
    with _registry_lock(ws):
        reg = load_registry(ws, strict=True)
        entry = reg['workpacks'].get(name)
        if not isinstance(entry, dict):
            raise WorkpackError(f'找不到工作包：{name}', code='not-found')
        entry.setdefault('name', name)
        cur_res = _effective_resolution(entry)
        if cur_res == 'completed':
            raise WorkpackError('工作包已正式通过验收完成，不能改为关闭或并入其他工作包', code='precondition')

        target_title = ''
        if res_mode == 'superseded':
            target_entry = reg['workpacks'].get(target_name)
            if not isinstance(target_entry, dict):
                raise WorkpackError(f'目标承接工作包不存在：{target_name}', code='not-found')
            target_res = _effective_resolution(target_entry)
            if target_res == 'cancelled':
                raise WorkpackError(f'目标工作包 {target_name} 已关闭，不能作为并入目标', code='precondition')
            target_rel = _normalize_relations(target_entry.get('relations'))
            if target_rel['supersededBy'] == name:
                raise WorkpackError('两个工作包不能互相并入形成循环替代', code='conflict')
            if name not in target_rel['supersedes']:
                target_rel['supersedes'] = sorted({*target_rel['supersedes'], name})
            target_entry['relations'] = target_rel
            target_entry['updatedAt'] = _utc_now()
            target_title = target_entry.get('title') or target_name

        now_ts = _utc_now()
        rel = _normalize_relations(entry.get('relations'))
        if res_mode == 'superseded':
            rel['supersededBy'] = target_name
            eff_reason = clean_reason or f'已并入工作包「{target_title}」（{target_name}）'
            intent_stop_msg = f'工作包 {name} 已并入 {target_name}，终止原独立施工边界'
        else:
            eff_reason = clean_reason
            intent_stop_msg = f'工作包 {name} 已关闭归档（{clean_reason}），终止施工边界'

        entry['relations'] = rel
        entry['resolution'] = res_mode
        entry['archiveReason'] = eff_reason
        entry['archivedAt'] = now_ts
        entry['archivedBy'] = who
        entry['updatedAt'] = now_ts
        terminated_intent = _terminate_workpack_intent(ws, entry, intent_stop_msg)
        _save_registry(ws, reg)

    try:
        gs = probe_git_state(ws)
        has_dirty = bool(gs.get('dirtyPaths'))
    except Exception:  # pragma: no cover
        has_dirty = False

    summary = (
        f"工作包「{entry.get('title') or name}」已并入「{target_title}」归档"
        if res_mode == 'superseded'
        else f"工作包「{entry.get('title') or name}」已关闭归档：{clean_reason}"
    )
    append_live_event(
        ws,
        'workpack.archived',
        intent_id=entry.get('executionRef'),
        module_ids=(entry.get('origin') or {}).get('moduleIds') or [],
        step=f'workpack-{res_mode}',
        status='completed',
        summary=summary,
        extra={
            'workpack': name,
            'resolution': res_mode,
            'supersededBy': target_name or None,
            'terminatedIntent': terminated_intent,
        },
    )
    out = get_workpack(ws, name)
    out['terminatedIntent'] = terminated_intent
    out['hasDirtyWorkspace'] = has_dirty
    return out


def _bind_execution_boundary(ws: Path, entry: dict, view: dict) -> None:
    """规格确认后创建并启动施工执行边界意图单，记录 `executionRef` 与验收基线快照。"""
    impact = view['impactModuleIds']
    intent_kind = KIND_TO_INTENT[entry['kind']]
    old_ref = entry.get('executionRef')
    reuse = None
    if old_ref:
        try:
            old = load_intent(ws, old_ref)
        except IntentError:
            old = None
        if old and old.get('status') in ('pending', 'running') and sorted(old.get('targetModules') or []) == impact:
            reuse = old
        elif old and old.get('status') in ('pending', 'running', 'blocked-baseline'):
            old['status'] = 'failed'
            old['updatedAt'] = _utc_now()
            old['supersededReason'] = '工作包规格重新确认，已被新的施工边界取代'
            _intent_atomic_write(intents_dir(ws) / f'{old_ref}.json', old)
    entry.pop('executionError', None)
    if reuse is None:
        try:
            intent = create_intent(
                ws,
                kind=intent_kind,
                title=f"工作包施工：{entry['title']}",
                target_modules=impact,
                payload={'workpack': entry['name'], 'workpackKind': entry['kind'], 'notes': view['specSummary'][:200]},
            )
        except IntentError as exc:
            raise WorkpackError(f'无法绑定施工边界：{exc}', code='precondition') from exc
    else:
        intent = reuse
    git_now = probe_git_state(ws)
    old_base = intent.get('gitBaseline') or {}
    need_rebind = (
        reuse is not None
        and (
            (old_base.get('branch') and old_base.get('branch') != git_now.get('branch'))
            or (old_base.get('headCommit') and old_base.get('headCommit') != git_now.get('headCommit'))
        )
    )
    if intent.get('status') == 'pending' or need_rebind:
        try:
            intent = apply_intent(ws, intent['intentId'], rebind_baseline=need_rebind)['intent']
        except IntentError as exc:
            entry['executionError'] = str(exc)
    entry['executionRef'] = intent['intentId']
    bp = locate_latest_blueprint(ws)
    entry['baseline'] = (
        {'snapshotDir': bp.get('snapshotDir'), 'statechartIr': bp.get('statechartIr'), 'revision': bp.get('revision')}
        if bp
        else None
    )
    if reuse is not None and bp and bp.get('statechartIr') and intent.get('startingIrPath') != bp.get('statechartIr'):
        intent['startingIrPath'] = bp['statechartIr']
        cur_ir = _read_json_dict(Path(bp['statechartIr']))
        if cur_ir and isinstance(cur_ir.get('model'), dict):
            intent['modelBinding'] = cur_ir['model']
        intent['updatedAt'] = _utc_now()
        _intent_atomic_write(intents_dir(ws) / f"{intent['intentId']}.json", intent)


def confirm_gate(workspace_root: Path | str, name: str, gate: str, *, by: str | None = None) -> dict:
    """人工确认 `scope` / `spec` 门禁，记录确认人、时间与文档摘要；规格确认或单门禁漏测复盘确认时绑定施工执行边界。"""
    ws = Path(workspace_root).resolve()
    validate_name(name)
    if gate not in WORKPACK_GATES:
        raise WorkpackError('门禁只能是 scope（确认范围）或 spec（确认规格）')
    who = str(by or '').strip() or 'user'
    bound_exec = False
    with _registry_lock(ws):
        reg = load_registry(ws, strict=True)
        entry = reg['workpacks'].get(name)
        if not isinstance(entry, dict):
            raise WorkpackError(f'找不到工作包：{name}', code='not-found')
        entry.setdefault('name', name)
        if _is_entry_done(entry):
            raise WorkpackError('工作包已归档，无需再确认', code='precondition')
        view, internals = _build_view(ws, entry, _Context(ws, reg_workpacks=reg['workpacks']))
        single_gate = is_single_gate_workpack(view['kind'], view.get('fixMode'))
        gates = dict(entry.get('gates') or {})
        stamp = _utc_now()
        if single_gate:
            if not view['docs']['assess']:
                raise WorkpackError('还没有写复盘说明，暂时不能确认开工', code='precondition')
            try:
                git_sync = evaluate_git_and_workspace_sync(ws)
            except Exception:  # pragma: no cover
                git_sync = {'freezeActions': False}
            if git_sync.get('freezeActions'):
                raise WorkpackError(
                    f"当前分支处于保护冻结状态，暂不能开工：{git_sync.get('message') or git_sync.get('mode')}",
                    code='precondition',
                )
            gates['scope'] = {'confirmedAt': stamp, 'by': who, 'digest': internals['digests']['scope']}
            gates['spec'] = {'confirmedAt': stamp, 'by': who, 'digest': internals['digests']['spec']}
            entry['gates'] = gates
            _bind_execution_boundary(ws, entry, view)
            bound_exec = True
        elif gate == 'scope':
            if not view['docs']['assess']:
                raise WorkpackError('还没有写影响评估，暂时不能确认范围', code='precondition')
            gates['scope'] = {'confirmedAt': stamp, 'by': who, 'digest': internals['digests']['scope']}
        else:
            if view['gateStatus']['scope'] != 'confirmed':
                raise WorkpackError('请先确认影响范围，再确认规格', code='precondition')
            if not view['docs']['spec']:
                raise WorkpackError('还没有写规格，暂时不能确认', code='precondition')
            try:
                git_sync = evaluate_git_and_workspace_sync(ws)
            except Exception:  # pragma: no cover
                git_sync = {'freezeActions': False}
            if git_sync.get('freezeActions'):
                raise WorkpackError(
                    f"当前分支处于保护冻结状态，暂不能开工：{git_sync.get('message') or git_sync.get('mode')}",
                    code='precondition',
                )
            gates['spec'] = {'confirmedAt': stamp, 'by': who, 'digest': internals['digests']['spec']}
            entry['gates'] = gates
            _bind_execution_boundary(ws, entry, view)
            bound_exec = True
        entry['gates'] = gates
        entry['updatedAt'] = stamp
        _save_registry(ws, reg)
    append_live_event(
        ws,
        'workpack.confirmed',
        intent_id=entry.get('executionRef') if bound_exec else None,
        module_ids=view['impactModuleIds'],
        step=f'{gate}-confirmed',
        status='completed',
        summary=f"已确认「{entry['title']}」的{'复盘并进入施工' if single_gate else ('影响范围' if gate == 'scope' else '规格')}",
        extra={'workpack': name, 'gate': gate},
    )
    return get_workpack(ws, name)


def complete_workpack(workspace_root: Path | str, name: str) -> dict:
    """固化验收：最小回归通过 + 资产入账/新快照 + `blueprint_diff` 无回退才归档，复用 `apply_intent(..., complete=True)`。"""
    ws = Path(workspace_root).resolve()
    validate_name(name)
    with _registry_lock(ws):
        reg = load_registry(ws, strict=True)
        entry = reg['workpacks'].get(name)
        if not isinstance(entry, dict):
            raise WorkpackError(f'找不到工作包：{name}', code='not-found')
        entry.setdefault('name', name)
        if entry.get('completedAt'):
            return get_workpack(ws, name)
        if _is_entry_done(entry):
            raise WorkpackError('工作包已合并或关闭归档，不能再执行完成验收', code='precondition')
        ctx = _Context(ws, reg_workpacks=reg['workpacks'])
        view, internals = _build_view(ws, entry, ctx)
        if not ctx.hardened and view['stage'] == 'verify':
            auto_ran = _execute_unhardened_staged_guards_if_needed(
                ws,
                name,
                view['impactModuleIds'],
                ctx.runs.get(name, []),
            )
            if auto_ran:
                ctx = _Context(ws, reg_workpacks=reg['workpacks'])
                view, internals = _build_view(ws, entry, ctx)
        if view['stage'] != 'verify':
            reason = '；'.join(view['blockers']) or '前置阶段未完成'
            raise WorkpackError(
                f"工作包还在「{STAGE_LABELS[view['stage']]}」阶段，不能验收：{reason}",
                code='precondition',
                details={'workpack': view},
            )
        verification = internals['lazyVerification']()
        diff = verification.get('diff')
        if view['blockers']:
            entry['lastVerification'] = {
                'at': _utc_now(),
                'passed': False,
                'reasons': view['blockers'],
                'blueprintDiff': diff,
            }
            entry['updatedAt'] = _utc_now()
            _save_registry(ws, reg)
            append_live_event(
                ws,
                'workpack.verify-failed',
                intent_id=entry.get('executionRef'),
                module_ids=view['impactModuleIds'],
                step='verify-failed',
                status='blocked',
                summary=f"「{entry['title']}」验收未通过：{'；'.join(view['blockers'])}",
                extra={'workpack': name},
            )
            raise WorkpackError(
                '验收未通过：' + '；'.join(view['blockers']),
                code='precondition',
                details={'workpack': get_workpack(ws, name), 'blueprintDiff': diff},
            )
        if entry.get('executionRef'):
            try:
                done = apply_intent(ws, entry['executionRef'], complete=True)
                diff = done.get('blueprintDiff') or diff
            except IntentError:
                pass
        now_ts = _utc_now()
        entry['resultDiff'] = diff
        entry['resolution'] = 'completed'
        entry['completedAt'] = now_ts
        entry['lastVerification'] = {'at': now_ts, 'passed': True, 'reasons': [], 'blueprintDiff': diff}
        entry['updatedAt'] = now_ts
        _save_registry(ws, reg)
    progress_n = len((diff or {}).get('progress') or ())
    append_live_event(
        ws,
        'workpack.completed',
        intent_id=entry.get('executionRef'),
        module_ids=view['impactModuleIds'],
        step='completed',
        status='completed',
        summary=f"「{entry['title']}」验收通过并归档（进展 {progress_n} 项，无回退）",
        extra={'workpack': name},
    )
    return get_workpack(ws, name)


def workpack_watch_signature(workspace_root: Path | str) -> tuple:
    """注册表、运行记录、各工作包目录与当前快照的 mtime 指纹，供 `bw serve` 轮询广播 `workpack.updated`。"""
    ws = Path(workspace_root).resolve()
    sig: list[tuple] = []

    def _stat(p: Path) -> None:
        try:
            st = p.stat()
            sig.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append((str(p), None, None))

    _stat(registry_path(ws))
    _stat(runs_log_path(ws))
    _stat(staged_guards_path(ws))
    reg = load_registry(ws)
    sig.append(('regUpdatedAt', reg.get('updatedAt')))
    for name in sorted(reg['workpacks']):
        entry = reg['workpacks'][name]
        if not isinstance(entry, dict) or not entry.get('location'):
            continue
        try:
            adp = get_adapter(entry.get('adapter') or 'builtin')
        except WorkpackError:
            continue
        for root in adp.watch_paths(ws, entry['location']):
            if root.is_dir():
                for child in sorted(root.rglob('*')):
                    if child.is_file():
                        _stat(child)
            else:
                _stat(root)
        ref = entry.get('executionRef')
        if isinstance(ref, str) and re.fullmatch(r'ACT-\d{4,}', ref):
            _stat(intents_dir(ws) / f'{ref}.json')
    if reg['workpacks']:
        _stat(live_events_path(ws))
        bp = locate_latest_blueprint(ws)
        sig.append(('snapshot', bp.get('snapshotDir') if bp else None))
        try:
            gs = probe_git_state(ws)
            sig.append(('git', gs.get('branch'), gs.get('headCommit')))
        except Exception:  # pragma: no cover
            pass
    return tuple(sig)


def workpack_status_line(view: dict) -> str:
    """CLI 文本输出的一行摘要。"""
    p = view['progress']
    stage_txt = STAGE_LABELS[view['stage']]
    if view['stage'] == 'done' and view.get('resolution') in RESOLUTION_LABELS:
        res_lbl = RESOLUTION_LABELS[view['resolution']]
        sup_by = (view.get('relations') or {}).get('supersededBy')
        stage_txt = f'{res_lbl} → {sup_by}' if (view['resolution'] == 'superseded' and sup_by) else res_lbl
    return (
        f"{view['name']}  [{KIND_LABELS.get(view['kind'], view['kind'])}] {view['title']} — "
        f"{stage_txt}（任务 {p['tasksDone']}/{p['tasksTotal']}）"
    )


__all__ = [
    'CONTRACT_VERSION',
    'DEFAULT_OFFLINE_INLINE_MAX_BYTES',
    'FIX_MODES',
    'INTENT_STATUSES',
    'KIND_LABELS',
    'RESOLUTION_LABELS',
    'STAGE_LABELS',
    'WORKPACK_ADAPTERS',
    'WORKPACK_GATES',
    'WORKPACK_KINDS',
    'WORKPACK_RESOLUTIONS',
    'WORKPACK_STAGES',
    'BuiltinAdapter',
    'OpenSpecAdapter',
    'WorkpackError',
    'adapter_status',
    'archive_workpack',
    'builtin_root',
    'choose_workpack_adapter',
    'complete_workpack',
    'compute_evidence',
    'confirm_gate',
    'create_workpack',
    'doc_digest',
    'get_adapter',
    'get_workpack',
    'infer_stage',
    'is_single_gate_workpack',
    'list_workpacks',
    'load_registry',
    'normalize_doc',
    'openspec_recommendation',
    'parse_tasks',
    'read_workpack_runs',
    'requires_red_before_green',
    'save_workpack_config',
    'select_adapter',
    'slugify_title',
    'staged_guards_for_modules',
    'staged_guards_path',
    'summarize',
    'update_workpack_context',
    'validate_name',
    'workpack_status_line',
    'workpack_watch_signature',
]

if sys.version_info < (3, 10):  # pragma: no cover
    raise RuntimeError('Boundwright 需要 Python 3.10+')
