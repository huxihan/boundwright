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
WORKPACK_KINDS = ('feature', 'fix', 'harden', 'tune', 'refactor')
WORKPACK_TRACKS = ('standard', 'escaped', 'cohesive', 'solidify')
FIX_MODES = ('standard', 'escaped', 'post-hoc')
WORKPACK_ADAPTERS = ('openspec', 'builtin')
WORKPACK_STAGES = ('assess', 'spec', 'build', 'verify', 'done')
WORKPACK_GATES = ('scope', 'spec')
WORKPACK_RESOLUTIONS = ('completed', 'superseded', 'cancelled')
RESOLUTION_LABELS = {'completed': '已完成', 'superseded': '已并入', 'cancelled': '已关闭'}
TRACK_LABELS = {
    'standard': '标准契约轨',
    'escaped': '漏测止血轨',
    'cohesive': '内聚演进轨',
    'solidify': '防线固化轨',
}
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
    'tune': 'implement-solutions',
    'refactor': 'implement-solutions',
}
KIND_LABELS = {
    'feature': '新功能',
    'fix': '偏差修复',
    'harden': '模块硬化',
    'tune': '性能调优',
    'refactor': '内聚重构',
}
STAGE_LABELS = {
    'assess': '影响评估',
    'spec': '规格设计',
    'build': '测试与施工',
    'verify': '固化验收',
    'done': '已完成',
}
OPENSPEC_INSTALL_HINT = 'npm install -g @fission-ai/openspec，然后在仓库根目录运行 openspec init'
REGRESSION_RUN_MODES = ('route', 'all-tiers')
DEFAULT_ROLE_MODELS = {
    'architect': 'inherit',
    'executor': 'flash',
    'auditor': 'inherit',
}
OPENSPEC_GUIDANCE_BEGIN = '# >>> boundwright-sdd-guidance >>>'
OPENSPEC_GUIDANCE_END = '# <<< boundwright-sdd-guidance <<<'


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


def audits_dir(workspace_root: Path | str) -> Path:
    return workpacks_dir(workspace_root) / 'audits'


def audit_receipt_path(workspace_root: Path | str, name: str) -> Path:
    return audits_dir(workspace_root) / f'{name}.json'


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
    auto_sync_openspec: bool | None = None,
    openspec_guidance_synced: bool | None = None,
    role_models: dict[str, str] | None = None,
) -> dict:
    """合并写入工作区工作包配置（适配器、内置根目录、OpenSpec 同步开关与子代理角色模型），保留配置文件中的其他字段。"""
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
    if auto_sync_openspec is not None:
        wp['autoSyncOpenspec'] = bool(auto_sync_openspec)
    if openspec_guidance_synced is not None:
        wp['openspecGuidanceSynced'] = bool(openspec_guidance_synced)
    if isinstance(role_models, dict):
        cur_roles = dict(DEFAULT_ROLE_MODELS)
        if isinstance(wp.get('roleModels'), dict):
            for rk in DEFAULT_ROLE_MODELS:
                rv = wp['roleModels'].get(rk)
                if isinstance(rv, str) and rv.strip():
                    cur_roles[rk] = rv.strip()
        for rk in DEFAULT_ROLE_MODELS:
            rv = role_models.get(rk)
            if isinstance(rv, str) and rv.strip():
                cur_roles[rk] = rv.strip()
        wp['roleModels'] = cur_roles
    wp['updatedAt'] = _utc_now()
    cfg['workpack'] = wp
    _atomic_write_json(config_path(ws), cfg)
    return wp


def openspec_config_path(workspace_root: Path | str) -> Path:
    ws = Path(workspace_root).resolve()
    yml = ws / 'openspec/config.yml'
    if yml.is_file():
        return yml
    return ws / 'openspec/config.yaml'


def has_openspec_config_guidance(workspace_root: Path | str) -> bool:
    txt = _read_text(openspec_config_path(workspace_root))
    return bool(txt and OPENSPEC_GUIDANCE_BEGIN in txt and OPENSPEC_GUIDANCE_END in txt)


def _effective_role_models(cfg: dict) -> dict[str, str]:
    roles = dict(DEFAULT_ROLE_MODELS)
    raw = cfg.get('roleModels')
    if isinstance(raw, dict):
        for rk in DEFAULT_ROLE_MODELS:
            rv = raw.get(rk)
            if isinstance(rv, str) and rv.strip():
                roles[rk] = rv.strip()
    return roles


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
    auto_sync = bool(cfg.get('autoSyncOpenspec', True))
    guidance_synced = has_openspec_config_guidance(ws)
    return {
        'selected': selected,
        'configured': configured,
        'openspecAvailable': cli,
        'openspecRoot': root,
        'source': source,
        'builtinRoot': root_rel,
        'autoSyncOpenspec': auto_sync,
        'openspecGuidanceSynced': guidance_synced,
        'roleModels': _effective_role_models(cfg),
    }


def sdd_config(workspace_root: Path | str) -> dict:
    """返回统一 SDD 框架配置状态视图（供 CLI / HTTP / MCP / 演进看板顶栏读取）。"""
    ws = Path(workspace_root).resolve()
    st = adapter_status(ws)
    os_cfg = openspec_config_path(ws)
    try:
        os_cfg_rel = os_cfg.relative_to(ws).as_posix()
    except ValueError:
        os_cfg_rel = 'openspec/config.yaml'
    return {
        'contractVersion': CONTRACT_VERSION,
        'adapter': st['selected'],
        'configured': st['configured'],
        'source': st['source'],
        'builtinRoot': st['builtinRoot'],
        'autoSyncOpenspec': st['autoSyncOpenspec'],
        'openspecAvailable': st['openspecAvailable'],
        'openspecRoot': st['openspecRoot'],
        'openspecConfigPath': os_cfg_rel if (st['openspecRoot'] or os_cfg.is_file()) else None,
        'openspecGuidanceSynced': st['openspecGuidanceSynced'],
        'roleModels': st['roleModels'],
        'recommendation': openspec_recommendation(st),
    }


_MANAGED_GUIDANCE_RE = re.compile(
    r'^[ \t]*# >>> boundwright-sdd-guidance >>>\n.*?^[ \t]*# <<< boundwright-sdd-guidance <<<[ \t]*\n?',
    re.M | re.S,
)


def _build_top_level_openspec_guidance_block() -> str:
    return (
        f'{OPENSPEC_GUIDANCE_BEGIN}\n'
        'rules:\n'
        '  proposal:\n'
        '    - "对照 `bw workpack show <name> --workspace . --json` 返回的 `confirmedRationale` 核验模块设计脉络一致性；冲突时先执行 `/bw clarify`"\n'
        '  tasks:\n'
        '    - "修改受控业务源码前须确认工作包门禁（`bw workpack confirm`），测试与最小回归通过 `bw record-run --workspace . --workpack <name>` 留存红绿回执"\n'
        'operations:\n'
        '  apply:\n'
        '    guidance:\n'
        '      - "实施业务源码改动前确保工作包已进入 `build` 阶段（门禁已确认），遵循先红后绿运行 `bw record-run --workspace . --workpack <name>`，收尾执行减法去噪（Unslop）自检"\n'
        '  archive:\n'
        '    guidance:\n'
        '      - "归档前运行 `bw route --workspace .`、`bw record-run --workspace . --workpack <name>` 与 `bw workpack complete <name> --workspace .` 完成Boundwright固化验收"\n'
        f'{OPENSPEC_GUIDANCE_END}\n'
    )


def _build_context_indented_guidance_block(indent: str = '  ') -> str:
    lines = (
        OPENSPEC_GUIDANCE_BEGIN,
        '[Boundwright SDD 协作指引]',
        '- 提案阶段对照 `bw workpack show <name> --workspace . --json` 的 `confirmedRationale` 核验模块设计脉络一致性（冲突先走 `/bw clarify`）。',
        '- 修改业务源码前须在看板或通过 `bw workpack confirm` 确认工作包门禁，避免被 PreToolUse 防绕过守卫拦截。',
        '- 测试与最小回归统一运行 `bw record-run --workspace . --workpack <name>` 记录实跑回执，归档前执行 `bw workpack complete <name> --workspace .`。',
        OPENSPEC_GUIDANCE_END,
    )
    return ''.join(f'{indent}{ln}\n' for ln in lines)


def _unquote_yaml_scalar(raw_val: str) -> str:
    val = raw_val.strip()
    if not val:
        return ''
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        inner = val[1:-1]
        if val[0] == '"':
            inner = inner.replace('\\"', '"').replace('\\n', '\n').replace('\\\\', '\\')
        else:
            inner = inner.replace("''", "'")
        return inner.strip()
    val = re.sub(r'[ \t]+#.*$', '', val).strip()
    return val


def sync_openspec_config_guidance(workspace_root: Path | str) -> dict:
    """向工作区 `openspec/config.yaml` 非破坏性、幂等注入Boundwright托管协作指引段落。"""
    ws = Path(workspace_root).resolve()
    os_root = ws / 'openspec'
    if not os_root.is_dir():
        raise WorkpackError('当前工作区尚未初始化 openspec/ 目录，请先运行 `openspec init`', code='precondition')
    cfg_file = openspec_config_path(ws)
    original = _read_text(cfg_file)
    base = (original if original is not None else 'schema: spec-driven\n').replace('\r\n', '\n').replace('\r', '\n')
    stripped = _MANAGED_GUIDANCE_RE.sub('', base)

    has_custom_top_keys = bool(re.search(r'^(?:rules|operations)\s*:', stripped, re.M))
    if not has_custom_top_keys:
        prefix = stripped.rstrip('\n')
        sep = '\n\n' if prefix else ''
        rendered = f'{prefix}{sep}{_build_top_level_openspec_guidance_block()}'
        mode = 'top-level-rules-operations'
    else:
        ctx_block_match = re.search(r'^context\s*:\s*[|>][-+]?[ \t]*(?:#[^\n]*)?\n', stripped, re.M)
        ctx_scalar_match = None if ctx_block_match else re.search(r'^context\s*:[ \t]*(.*)$', stripped, re.M)
        if ctx_block_match:
            after_pos = ctx_block_match.end()
            tail_lines = stripped[after_pos:].splitlines(keepends=True)
            block_end = after_pos
            indent = '  '
            found_indent = False
            for ln in tail_lines:
                if ln.strip() == '':
                    block_end += len(ln)
                    continue
                lead = len(ln) - len(ln.lstrip(' '))
                if lead > 0:
                    if not found_indent:
                        indent = ' ' * lead
                        found_indent = True
                    block_end += len(ln)
                else:
                    break
            head_part = stripped[:block_end].rstrip('\n') + '\n'
            rest_part = stripped[block_end:].lstrip('\n')
            injected = _build_context_indented_guidance_block(indent)
            rendered = head_part + injected + ('\n' + rest_part if rest_part else '')
            mode = 'context-append'
        elif ctx_scalar_match:
            scalar_raw = ctx_scalar_match.group(1)
            line_end = stripped.find('\n', ctx_scalar_match.start())
            after_pos = len(stripped) if line_end < 0 else line_end + 1
            tail_lines = stripped[after_pos:].splitlines(keepends=True)
            block_end = after_pos
            cont_lines: list[str] = []
            for ln in tail_lines:
                if ln.strip() == '':
                    if cont_lines:
                        cont_lines.append('')
                    block_end += len(ln)
                    continue
                lead = len(ln) - len(ln.lstrip(' '))
                if lead > 0:
                    cont_lines.append(ln.strip())
                    block_end += len(ln)
                else:
                    break
            while cont_lines and cont_lines[-1] == '':
                cont_lines.pop()
            existing_text = _unquote_yaml_scalar(scalar_raw)
            merged_user_lines: list[str] = []
            if existing_text and existing_text not in ('null', '~'):
                merged_user_lines.extend(existing_text.splitlines())
            merged_user_lines.extend(cont_lines)
            user_indented = ''.join(f'  {ul}\n' for ul in merged_user_lines)
            injected = _build_context_indented_guidance_block('  ')
            before_ctx = stripped[:ctx_scalar_match.start()]
            rest_part = stripped[block_end:].lstrip('\n')
            rendered = before_ctx + 'context: |\n' + user_indented + injected + ('\n' + rest_part if rest_part else '')
            mode = 'context-scalar-upgraded'
        else:
            prefix = stripped.rstrip('\n')
            sep = '\n\n' if prefix else ''
            ctx_block = (
                f'{OPENSPEC_GUIDANCE_BEGIN}\n'
                'context: |\n'
                f'{_build_context_indented_guidance_block("  ").splitlines(keepends=True)[1]}'
                f'{_build_context_indented_guidance_block("  ").splitlines(keepends=True)[2]}'
                f'{_build_context_indented_guidance_block("  ").splitlines(keepends=True)[3]}'
                f'{_build_context_indented_guidance_block("  ").splitlines(keepends=True)[4]}'
                f'{OPENSPEC_GUIDANCE_END}\n'
            )
            rendered = f'{prefix}{sep}{ctx_block}'
            mode = 'top-level-context'

    changed = original != rendered
    if changed:
        tmp = cfg_file.parent / f'.tmp-{cfg_file.name}-{uuid.uuid4().hex[:8]}'
        tmp.write_text(rendered, encoding='utf-8')
        os.replace(tmp, cfg_file)
    if (ws / '.boundwright').is_dir():
        save_workpack_config(ws, openspec_guidance_synced=True)
    return {
        'status': 'synced',
        'configPath': cfg_file.relative_to(ws).as_posix(),
        'changed': changed,
        'injectionMode': mode,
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
    openspec_ready: bool | None = None,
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
        if openspec_ready is None:
            openspec_ready = status['openspecAvailable'] and status['openspecRoot']
        default_choice = 'openspec' if openspec_ready else 'builtin'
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
        elif kind in ('tune', 'refactor'):
            mod_text = '、'.join(f'`{m}`' for m in modules) or '单模块内部'
            action_hint = (
                f'记录基线与调优后指标（`bw record-run --workpack {name} --metric <指标>=<数值>`）并保持最小回归绿灯'
                if kind == 'tune'
                else f'完成私有实现收敛瘦身并通过 `bw record-run --workpack {name}` 验证最小回归绿灯'
            )
            files = {
                'brief.md': (
                    f'# 内聚演进：{title}\n\n'
                    f'> 类型：{KIND_LABELS[kind]}（内聚演进零前置审批轨）\n{origin_line}{module_lines}\n'
                    f'在模块 {mod_text} 私有实现边界内开展契约不变演进，不修改公开交接入口（`publicEntryPaths`）与跨模块状态契约。\n'
                ),
                'spec.md': (
                    f'# 规格：{title}\n\n'
                    '<!-- 内聚演进轨默认免前置规格确认；若施工触碰公开交接入口触发自动升挡，请在此补充接口变更规格并请负责人确认。 -->\n'
                ),
                'tasks.md': (
                    f'# 任务：{title}\n\n'
                    f'- [ ] 1.1 在单模块私有实现白名单内完成{KIND_LABELS[kind]}，{action_hint}\n'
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
        if (kind == 'fix' and fix_mode in ('escaped', 'post-hoc')) or kind in ('tune', 'refactor'):
            os_cfg = target / '.openspec.yaml'
            existing_yaml = _read_text(os_cfg) or 'schema: spec-driven\n'
            if 'skip_specs:' not in existing_yaml:
                os_cfg.write_text(existing_yaml.rstrip('\n') + '\nskip_specs: true\n', encoding='utf-8')
        if kind in ('tune', 'refactor'):
            modules = origin.get('moduleIds') or []
            mod_text = '、'.join(f'`{m}`' for m in modules) or '单模块内部'
            prop_path = target / 'proposal.md'
            if not has_content(_read_text(prop_path)):
                prop_path.write_text(
                    f'# 内聚演进：{title}\n\n在模块 {mod_text} 私有实现边界内开展契约不变演进。\n',
                    encoding='utf-8',
                )
            tasks_path = target / 'tasks.md'
            if not parse_tasks(_read_text(tasks_path)):
                tasks_path.write_text(
                    f'# Tasks\n\n- [ ] 1.1 在单模块私有实现白名单内完成{KIND_LABELS[kind]}并跑通最小回归\n',
                    encoding='utf-8',
                )
        return _rel(ws, target)

    def resolve_dir(self, ws: Path, location: str) -> Path:
        d = ws / location
        if d.is_dir():
            return d
        archive = ws / 'openspec/changes/archive'
        if archive.is_dir():
            slug = Path(location).name
            direct = archive / slug
            if direct.is_dir():
                return direct
            hits = sorted(p for p in archive.glob(f'*-{slug}') if p.is_dir())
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


_HIGHER_IS_BETTER_WORDS = frozenset({'qps', 'tps', 'rps', 'throughput', 'fps', 'score', 'ops', 'iops', 'bandwidth'})
_LOWER_IS_BETTER_WORDS = frozenset({
    'latency', 'duration', 'elapsed', 'delay', 'time', 'timeout',
    'drops', 'drop', 'errors', 'error', 'loss', 'miss', 'misses',
    'hops', 'memory', 'mem', 'rss', 'bytes', 'alloc', 'size',
})


def _is_higher_better_metric(metric_name: str, unit: str) -> bool:
    probe_lbl = f'{metric_name} {unit}'.lower()
    if 'hit_rate' in probe_lbl or 'hitrate' in probe_lbl:
        return True
    words = set(re.findall(r'[a-z0-9]+', probe_lbl))
    if words & _LOWER_IS_BETTER_WORDS:
        return False
    return bool(words & _HIGHER_IS_BETTER_WORDS)


def _aggregate_benchmark(records: list[dict]) -> dict | None:
    metrics = [
        r
        for r in records
        if r.get('type') == 'metric' and isinstance(r.get('metricName'), str) and isinstance(r.get('value'), (int, float))
    ]
    if not metrics:
        return None
    primary_name = str(metrics[-1]['metricName'])
    series = [m for m in metrics if str(m['metricName']) == primary_name]
    vals = [float(m['value']) for m in series]
    unit = str(series[-1].get('unit') or series[0].get('unit') or '')
    higher_is_better = _is_higher_better_metric(primary_name, unit)
    baseline_val = vals[0]
    latest_val = vals[-1]
    best_val = max(vals) if higher_is_better else min(vals)
    delta_pct = round(((latest_val - baseline_val) / abs(baseline_val)) * 100.0, 2) if baseline_val != 0 else 0.0
    rollbacks = 0
    for idx in range(1, len(series)):
        prev_v = vals[idx - 1]
        cur_v = vals[idx]
        reg_ok = series[idx].get('regressionPassed', True)
        regressed = (cur_v < prev_v) if higher_is_better else (cur_v > prev_v)
        if regressed or reg_ok is False:
            rollbacks += 1
    return {
        'metricName': primary_name,
        'unit': unit,
        'direction': 'higher' if higher_is_better else 'lower',
        'baselineValue': baseline_val,
        'bestValue': best_val,
        'latestValue': latest_val,
        'deltaPct': delta_pct,
        'rounds': len(series),
        'rollbacks': rollbacks,
    }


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
    benchmark = _aggregate_benchmark(records)
    result = {
        'red': sorted(red, key=order),
        'green': sorted(green, key=order),
        'redBeforeGreen': red_before_green,
        'regression': regression,
        'failingTestIds': sorted(failing),
        'triggeredGuards': triggered_guards,
    }
    if benchmark is not None:
        result['benchmark'] = benchmark
    return result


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
        self._manifest = self._MISSING
        self._changed_files: list[str] | None = None
        self._hygiene = self._MISSING
        self._public_entries: set[str] | None = None
        self._l3_modules: set[str] | None = None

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

    @property
    def hardening_manifest(self) -> dict | None:
        if self._manifest is self._MISSING:
            self._manifest = _load_active_hardening_manifest_for_workpack(self.ws)
        return self._manifest  # type: ignore[return-value]

    @property
    def public_entry_paths(self) -> set[str]:
        if self._public_entries is None:
            pub: set[str] = set()
            man = self.hardening_manifest
            if isinstance(man, dict):
                for m in man.get('modules') or ():
                    if isinstance(m, dict):
                        pub.update(str(p) for p in (m.get('publicEntryPaths') or ()) if p)
            self._public_entries = pub
        return self._public_entries

    @property
    def l3_module_ids(self) -> set[str]:
        if self._l3_modules is None:
            l3: set[str] = set()
            ir = self.latest_ir
            if isinstance(ir, dict):
                for g in (ir.get('governance') or {}).get('modules', ()):
                    if isinstance(g, dict) and ((g.get('decision') or {}).get('level') == 'L3'):
                        if g.get('moduleId'):
                            l3.add(str(g['moduleId']))
            man = self.hardening_manifest
            if isinstance(man, dict):
                for m in man.get('modules') or ():
                    if isinstance(m, dict) and m.get('governanceLevel') == 'L3' and m.get('moduleId'):
                        l3.add(str(m['moduleId']))
            self._l3_modules = l3
        return self._l3_modules

    @property
    def changed_files(self) -> list[str]:
        if self._changed_files is None:
            try:
                ensure_module_scripts_on_path('understanding-model', 'document-expression', 'repo-hardening')
                import hardening_cli  # noqa: WPS433

                ch, _ = hardening_cli.check_diff_scope.__globals__['collect_git_changes'](self.ws)
                self._changed_files = [
                    p for p in ch if not p.startswith('.boundwright/') and not p.startswith('openspec/')
                ]
            except Exception:
                self._changed_files = []
        return self._changed_files

    @property
    def workspace_hygiene(self) -> dict | None:
        if self._hygiene is self._MISSING:
            try:
                ensure_module_scripts_on_path('understanding-model', 'document-expression', 'repo-hardening')
                import hardening_cli  # noqa: WPS433

                self._hygiene = hardening_cli.inspect_code_hygiene(self.ws)
            except Exception:
                self._hygiene = None
        return self._hygiene  # type: ignore[return-value]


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


def _impact_modules(
    entry: dict,
    assess_text: str | None,
    ctx: _Context,
    spec_texts: list[str] | None = None,
) -> list[str]:
    ids = set(entry.get('origin', {}).get('moduleIds') or ()) | set(entry.get('impactModuleIds') or ())
    known = ctx.module_ids
    if known:
        for raw_doc in (assess_text, *(spec_texts or ())):
            if not raw_doc:
                continue
            for tok in _BACKTICK_RE.findall(_COMMENT_RE.sub('', raw_doc)):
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


def derive_workpack_track(
    kind: str,
    fix_mode: str | None = None,
    *,
    escalated_to_spec: bool = False,
) -> str:
    """确定性推导工作包四轨道：`standard` / `escaped` / `cohesive` / `solidify`。"""
    if kind in ('tune', 'refactor'):
        return 'standard' if escalated_to_spec else 'cohesive'
    if kind == 'fix':
        eff = _effective_fix_mode(kind, fix_mode)
        if eff == 'escaped':
            return 'escaped'
        if eff == 'post-hoc':
            return 'solidify'
        return 'standard'
    if kind == 'harden':
        return 'solidify'
    return 'standard'


def is_single_gate_workpack(kind: str, fix_mode: str | None) -> bool:
    return kind == 'fix' and _effective_fix_mode(kind, fix_mode) in ('escaped', 'post-hoc')


def requires_red_before_green(kind: str, fix_mode: str | None) -> bool:
    if kind == 'feature':
        return True
    if kind == 'fix':
        return _effective_fix_mode(kind, fix_mode) in ('standard', 'escaped')
    return False


def _compute_workpack_source_digest(ws: Path, changed_files: list[str], fallback_digest: str | None) -> str:
    h = hashlib.sha256()
    code_files = sorted(
        p for p in set(changed_files) if p and not p.startswith('.boundwright/') and not p.startswith('openspec/')
    )
    for rel in code_files:
        fpath = ws / rel
        h.update(rel.encode('utf-8') + b'\0')
        if fpath.is_file() and not fpath.is_symlink():
            try:
                h.update(hashlib.sha256(fpath.read_bytes()).digest())
            except OSError:
                h.update(b'unreadable')
        else:
            h.update(b'deleted')
        h.update(b'\0')
    if not code_files and fallback_digest:
        h.update(fallback_digest.encode('utf-8'))
    return h.hexdigest()


def _blind_audit_for(
    ws: Path,
    entry: dict,
    *,
    required: bool,
    source_digest: str,
) -> dict | None:
    saved_final = entry.get('lastBlindAudit')
    if _is_entry_done(entry) and isinstance(saved_final, dict):
        return saved_final
    rpath = audit_receipt_path(ws, entry['name'])
    raw = _read_json_dict(rpath)
    if raw is None and not required:
        return None
    if raw is None:
        return {
            'required': True,
            'status': 'pending',
            'verdict': None,
            'digestCurrent': False,
            'sourceDigest': source_digest,
            'scenarios': [],
            'blockingFindings': [],
            'summary': None,
            'auditor': None,
            'auditedAt': None,
        }
    verdict = str(raw.get('verdict') or '').strip().lower()
    findings = [str(f).strip() for f in (raw.get('blockingFindings') or ()) if str(f).strip()]
    scenarios = [str(s).strip() for s in (raw.get('scenarios') or ()) if str(s).strip()]
    digest_current = bool(raw.get('sourceDigest') == source_digest)
    if verdict == 'blocked' or findings:
        status = 'blocked'
    elif verdict == 'passed' and digest_current:
        status = 'passed'
    elif verdict == 'passed' and not digest_current:
        status = 'stale'
    else:
        status = 'pending'
    return {
        'required': bool(required or raw is not None),
        'status': status,
        'verdict': verdict or None,
        'digestCurrent': digest_current,
        'sourceDigest': raw.get('sourceDigest'),
        'scenarios': scenarios,
        'blockingFindings': findings,
        'summary': str(raw.get('summary') or '').strip() or None,
        'auditor': str(raw.get('auditor') or '').strip() or None,
        'auditedAt': raw.get('auditedAt'),
    }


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
    escalated_to_spec: bool = False,
    blind_audit: dict | None = None,
) -> tuple[str, dict, list[str]]:
    """确定性阶段推断，返回 `(stage, gateStatus, blockers)`；`verification` 可为字典或惰性可调用对象。"""
    eff_fix = _effective_fix_mode(kind, fix_mode)
    track = derive_workpack_track(kind, eff_fix, escalated_to_spec=escalated_to_spec)
    single_gate = is_single_gate_workpack(kind, eff_fix)
    gate_status = {g: _gate_status((gates or {}).get(g), (digests or {}).get(g)) for g in WORKPACK_GATES}
    if completed:
        return 'done', gate_status, []
    blockers: list[str] = []

    if track == 'cohesive':
        pass
    elif kind in ('tune', 'refactor') and escalated_to_spec:
        if not has_spec:
            return 'spec', gate_status, ['内聚演进触碰公开入口或跨模块边界，请先补写接口变更规格']
        if gate_status['spec'] == 'pending':
            return 'spec', gate_status, ['内聚演进已升挡，规格待确认']
        if gate_status['spec'] == 'stale':
            return 'spec', gate_status, ['升挡规格已修改，需重新确认']
    else:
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
    elif track == 'cohesive':
        pass
    else:
        if not ver.get('snapshotChanged'):
            blockers.append('还没有生成新的蓝图快照')

    if isinstance(diff, dict) and diff.get('hasRegression'):
        blockers.append(f"蓝图出现 {len(diff.get('regressions') or ())} 处回退")
    if isinstance(blind_audit, dict) and blind_audit.get('required'):
        ba_status = blind_audit.get('status')
        if ba_status == 'blocked':
            detail = '；'.join(blind_audit.get('blockingFindings') or ()) or blind_audit.get('summary') or '存在未覆盖边界风险'
            blockers.append(f'独立盲审阻断：{detail}')
        elif ba_status == 'stale':
            blockers.append('独立盲审回执对应的源码已变动，需重新核验登记（bw workpack audit）')
        elif ba_status != 'passed':
            blockers.append('高风险跨模块变更尚未登记独立盲审通过回执（bw workpack audit）')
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
    escalated_to_spec = bool(entry.get('escalatedToSpec'))
    track = derive_workpack_track(wp_kind, eff_fix, escalated_to_spec=escalated_to_spec)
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
    is_done = _is_entry_done(entry, docs_archived)
    resolution = _effective_resolution(entry, docs_archived)
    relations = _normalize_relations(entry.get('relations'))
    impact_mids = _impact_modules(entry, assess_text, ctx, [t for _, t in spec_docs if t])
    changed_now = [] if is_done else ctx.changed_files
    requires_blind_audit = bool(
        track == 'standard'
        and (
            len(impact_mids) > 1
            or bool(set(impact_mids) & ctx.l3_module_ids)
            or bool(set(changed_now) & ctx.public_entry_paths)
            or audit_receipt_path(ws, entry['name']).is_file()
        )
    )
    src_digest = _compute_workpack_source_digest(ws, changed_now, spec_digest or scope_digest)
    blind_audit = _blind_audit_for(ws, entry, required=requires_blind_audit, source_digest=src_digest)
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
        escalated_to_spec=escalated_to_spec,
        blind_audit=blind_audit,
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
    elif stage == 'spec' and escalated_to_spec:
        next_step = '升挡确认规格' if has_spec else '补写接口变更规格后请负责人升挡确认'
    elif stage == 'assess' and has_assess:
        next_step = '确认复盘并开工' if single_gate else '确认影响范围'
    elif stage == 'assess' and eff_fix == 'escaped':
        next_step = '补全漏测复盘卡（复现现象、分流归类、防线要点），确认一次即可开工'
    elif stage == 'spec' and has_spec:
        next_step = '确认规格'
    elif stage == 'build' and track == 'cohesive':
        next_step = (
            '在单模块私有边界内演进，记录基准指标并跑通最小回归'
            if wp_kind == 'tune'
            else '在单模块私有边界内重构瘦身并跑通最小回归'
        )
    elif stage == 'build' and eff_fix == 'post-hoc':
        next_step = '补充强断言回归测试并通过 bw guard add --post-hoc 入账'
    elif stage == 'build' and wp_kind == 'harden':
        next_step = '绑定强断言原生测试并记录绿灯回执'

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
    if evidence.get('benchmark'):
        ev_out['benchmark'] = evidence['benchmark']
    hygiene_view = entry.get('lastHygiene') if is_done else (ctx.workspace_hygiene if stage in ('build', 'verify') else None)
    view = {
        'contractVersion': CONTRACT_VERSION,
        'name': entry['name'],
        'title': entry.get('title') or entry['name'],
        'kind': wp_kind,
        'fixMode': eff_fix,
        'track': track,
        'escalatedToSpec': escalated_to_spec,
        'escalationReason': entry.get('escalationReason'),
        'forbidPublicEntries': list(entry.get('forbidPublicEntries') or ()),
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
        'benchmark': evidence.get('benchmark'),
        'hygiene': hygiene_view,
        'requiresBlindAudit': bool(requires_blind_audit or (blind_audit and blind_audit.get('required'))),
        'blindAudit': blind_audit,
        'impactModuleIds': impact_mids,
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


_OPENSPEC_SYNC_CACHE: dict[str, tuple] = {}
_GENERIC_PROPOSAL_HEADINGS = frozenset({
    'proposal',
    'why',
    'what changes',
    'capabilities',
    'new capabilities',
    'modified capabilities',
    'impact',
    '提案',
    '动机',
    '变更内容',
    '影响范围',
})
_ARCHIVE_DATE_PREFIX_RE = re.compile(r'^\d{4}-\d{2}-\d{2}-(.+)$')


def _extract_openspec_proposal_title(proposal_text: str | None, slug: str) -> str:
    if proposal_text:
        cleaned = _COMMENT_RE.sub('', proposal_text).replace('\r\n', '\n')
        for raw_ln in cleaned.split('\n'):
            ln = raw_ln.strip()
            if not ln.startswith('#'):
                continue
            heading = ln.lstrip('#').strip()
            if not heading:
                continue
            pref_match = re.match(r'^(?:proposal|提案)\s*[:：\-—]\s*(.+)$', heading, re.I)
            if pref_match and pref_match.group(1).strip():
                return pref_match.group(1).strip()[:120]
            if heading.lower() not in _GENERIC_PROPOSAL_HEADINGS:
                return heading[:120]
    return slug.replace('-', ' ').strip() or slug


def _safe_mtime_ns(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns if path.is_file() else None
    except OSError:
        return None


def _openspec_sync_fingerprint(ws: Path) -> tuple | None:
    changes_dir = ws / 'openspec/changes'
    if not changes_dir.is_dir():
        return None
    try:
        ch_mtime = changes_dir.stat().st_mtime_ns
        active_items = tuple(
            (
                p.name,
                _safe_mtime_ns(p / 'proposal.md'),
                _safe_mtime_ns(p / '.openspec.yaml'),
            )
            for p in sorted(changes_dir.iterdir(), key=lambda x: x.name)
            if p.is_dir() and p.name != 'archive' and not p.name.startswith('.')
        )
    except OSError:
        return None
    arch_dir = changes_dir / 'archive'
    arch_mtime = None
    arch_names: tuple[str, ...] = ()
    if arch_dir.is_dir():
        try:
            arch_mtime = arch_dir.stat().st_mtime_ns
            arch_names = tuple(sorted(p.name for p in arch_dir.iterdir() if p.is_dir() and not p.name.startswith('.')))
        except OSError:
            arch_mtime = None
            arch_names = ()
    rpath = registry_path(ws)
    reg_mtime = _safe_mtime_ns(rpath)
    return (ch_mtime, active_items, arch_mtime, arch_names, reg_mtime)


def sync_openspec_changes(workspace_root: Path | str, *, force: bool = False) -> dict:
    """幂等扫描 `openspec/changes/*`（含 `archive/`）并登记入工作包注册表，保留已纳管条目的全部门禁与证据。"""
    ws = Path(workspace_root).resolve()
    cfg = workpack_config(ws)
    if not force and not bool(cfg.get('autoSyncOpenspec', True)):
        return {'synced': False, 'added': [], 'workpacks': []}
    changes_dir = ws / 'openspec/changes'
    if not changes_dir.is_dir():
        return {'synced': False, 'added': [], 'workpacks': []}

    ws_key = str(ws)
    fp = _openspec_sync_fingerprint(ws)
    if not force and fp is not None and _OPENSPEC_SYNC_CACHE.get(ws_key) == fp:
        return {'synced': True, 'cached': True, 'added': [], 'workpacks': []}

    discovered: dict[str, tuple[Path, bool]] = {}
    arch_dir = changes_dir / 'archive'
    if arch_dir.is_dir():
        try:
            arch_dirs = sorted(p for p in arch_dir.iterdir() if p.is_dir() and not p.name.startswith('.'))
        except OSError:
            arch_dirs = []
        for adir in arch_dirs:
            m = _ARCHIVE_DATE_PREFIX_RE.match(adir.name)
            slug = m.group(1) if m else adir.name
            if NAME_PATTERN.fullmatch(slug):
                discovered[slug] = (adir, True)

    try:
        active_dirs = sorted(
            p for p in changes_dir.iterdir() if p.is_dir() and p.name != 'archive' and not p.name.startswith('.')
        )
    except OSError:
        active_dirs = []
    for cdir in active_dirs:
        if NAME_PATTERN.fullmatch(cdir.name):
            discovered[cdir.name] = (cdir, False)

    if not discovered:
        if fp is not None:
            _OPENSPEC_SYNC_CACHE[ws_key] = fp
        return {'synced': True, 'added': [], 'workpacks': []}

    added: list[str] = []
    mutated = False
    with _registry_lock(ws):
        reg = load_registry(ws)
        ctx = _Context(ws, reg_workpacks=reg['workpacks'])
        known_mods = ctx.module_ids
        now_ts = _utc_now()
        for slug in sorted(discovered):
            cdir, is_arch = discovered[slug]
            proposal_txt = _read_text(cdir / 'proposal.md')
            os_yaml = _read_text(cdir / '.openspec.yaml') or ''
            skip_specs = bool(re.search(r'^\s*skip_specs\s*:\s*true\b', os_yaml, re.M | re.I))
            wp_kind = 'fix' if skip_specs else 'feature'
            wp_fix_mode = 'escaped' if skip_specs else None
            inferred_mods: set[str] = set()
            if proposal_txt and known_mods:
                for tok in _BACKTICK_RE.findall(_COMMENT_RE.sub('', proposal_txt)):
                    if tok.strip() in known_mods:
                        inferred_mods.add(tok.strip())
            mod_list = sorted(inferred_mods)
            extracted_title = _extract_openspec_proposal_title(proposal_txt, slug)
            created_ts = _iso_mtime([cdir]) or now_ts

            if slug in reg['workpacks']:
                existing = reg['workpacks'][slug]
                if not isinstance(existing, dict):
                    continue
                if is_arch and not _is_entry_done(existing):
                    existing['resolution'] = existing.get('resolution') or 'completed'
                    existing['archivedAt'] = existing.get('archivedAt') or created_ts
                    existing['completedAt'] = existing.get('completedAt') or created_ts
                    existing['updatedAt'] = now_ts
                    mutated = True
                    continue
                ex_gates = existing.get('gates') or {}
                unconfirmed_auto = (
                    bool(existing.get('autoSynced'))
                    and not _is_entry_done(existing)
                    and not ex_gates.get('scope')
                    and not ex_gates.get('spec')
                )
                if unconfirmed_auto:
                    degraded_titles = {slug, slug.replace('-', ' ').strip()}
                    if existing.get('title') in degraded_titles and extracted_title not in degraded_titles:
                        existing['title'] = extracted_title
                        mutated = True
                    if skip_specs and existing.get('kind') == 'feature' and not existing.get('fixMode'):
                        existing['kind'] = 'fix'
                        existing['fixMode'] = 'escaped'
                        mutated = True
                    if inferred_mods:
                        cur_mods = list(existing.get('impactModuleIds') or ())
                        merged = sorted(set(cur_mods) | inferred_mods)
                        if merged != cur_mods:
                            existing['impactModuleIds'] = merged
                            orig = dict(existing.get('origin') or {'moduleIds': [], 'refs': [], 'summary': ''})
                            orig['moduleIds'] = sorted(set(orig.get('moduleIds') or ()) | inferred_mods)
                            existing['origin'] = orig
                            mutated = True
                continue

            reg['workpacks'][slug] = {
                'name': slug,
                'title': extracted_title,
                'kind': wp_kind,
                'fixMode': wp_fix_mode,
                'adapter': 'openspec',
                'location': f'openspec/changes/{slug}',
                'origin': {'moduleIds': mod_list, 'refs': [], 'summary': ''},
                'painPoint': '',
                'attachments': [],
                'relations': {'blockedBy': [], 'supersedes': [], 'supersededBy': None},
                'resolution': 'completed' if is_arch else None,
                'archiveReason': None,
                'archivedAt': created_ts if is_arch else None,
                'impactModuleIds': mod_list,
                'gates': {'scope': None, 'spec': None},
                'executionRef': None,
                'baseline': None,
                'resultDiff': None,
                'lastVerification': None,
                'completedAt': created_ts if is_arch else None,
                'autoSynced': True,
                'createdAt': created_ts,
                'updatedAt': created_ts,
            }
            added.append(slug)
            mutated = True
        if mutated:
            _save_registry(ws, reg)

    new_fp = _openspec_sync_fingerprint(ws)
    if new_fp is not None:
        _OPENSPEC_SYNC_CACHE[ws_key] = new_fp
    return {'synced': True, 'added': added, 'workpacks': []}


def update_sdd_config(
    workspace_root: Path | str,
    *,
    adapter: str | None = None,
    root: str | None = None,
    auto_sync_openspec: bool | None = None,
    sync_openspec: bool = False,
    sync_guidance: bool = False,
    role_models: dict[str, str] | None = None,
    source: str | None = 'config',
) -> dict:
    """更新工作区 SDD 配置并按需执行 OpenSpec 存量纳管与 `openspec/config.yaml` 托管指引同步。"""
    ws = Path(workspace_root).resolve()
    if any(x is not None for x in (adapter, root, auto_sync_openspec, role_models)):
        save_workpack_config(
            ws,
            adapter=adapter,
            root=root,
            source=source if adapter is not None else None,
            auto_sync_openspec=auto_sync_openspec,
            role_models=role_models,
        )
    guidance_res = sync_openspec_config_guidance(ws) if sync_guidance else None
    cfg_after = sdd_config(ws)
    should_sync_os = bool(
        sync_openspec
        or (
            (ws / 'openspec/changes').is_dir()
            and cfg_after['autoSyncOpenspec']
            and (adapter == 'openspec' or auto_sync_openspec is True)
        )
    )
    sync_res = sync_openspec_changes(ws, force=True) if should_sync_os else {'synced': False, 'added': []}
    all_wps = list_workpacks(ws) if should_sync_os else []
    os_wps = [w for w in all_wps if w.get('adapter') == 'openspec']
    return {
        'status': 'ok',
        'workspace': str(ws),
        'sddConfig': sdd_config(ws),
        'workpackAdapter': adapter_status(ws),
        'syncedChanges': sync_res.get('added') or [],
        'syncedWorkpacks': os_wps,
        'guidance': guidance_res,
    }


def list_workpacks(
    workspace_root: Path | str,
    *,
    include_attachment_data: bool = False,
    max_inline_bytes: int | None = None,
) -> list[dict]:
    """列出全部工作包的统一契约视图（按创建时间倒序）。"""
    ws = Path(workspace_root).resolve()
    sync_openspec_changes(ws)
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
    if not isinstance(entry, dict) and (ws / 'openspec/changes').is_dir():
        sync_openspec_changes(ws)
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


def _load_active_hardening_manifest_for_workpack(ws: Path) -> dict | None:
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
                return man
    return None


def _validate_and_extract_cohesive_bounds(ws: Path, target_mods: list[str]) -> tuple[list[str], list[str]]:
    """立项 `tune` / `refactor` 时的确定性静态准入核验（脚本裁决，模型仅提名）。"""
    if not target_mods:
        raise WorkpackError(
            '内聚演进轨（tune / refactor）必须关联 1 个已纳管受控模块（请传入 --module <id>）',
            code='precondition',
        )
    if len(target_mods) > 1:
        raise WorkpackError(
            '内聚演进轨（tune / refactor）仅支持单模块私有实现演进；跨模块改动请改走 feature / fix 标准审批轨',
            code='precondition',
        )
    mid = target_mods[0]
    bp = locate_latest_blueprint(ws)
    latest_ir = _read_json_dict(Path(bp['statechartIr'])) if bp and bp.get('statechartIr') else None
    manifest = _load_active_hardening_manifest_for_workpack(ws)
    if not isinstance(manifest, dict):
        raise WorkpackError(
            f'当前工作区尚未建立激活的仓库硬化清单，模块 {mid} 不能进入零前置审批内聚演进轨；请先完成模块拍板硬化或改走标准审批流程',
            code='precondition',
        )

    all_owned: set[str] = set()
    forbid_public: set[str] = set()

    if isinstance(latest_ir, dict):
        ir_mods = {str(m.get('id')): m for m in latest_ir.get('modules', ()) if isinstance(m, dict) and m.get('id')}
        if mid not in ir_mods:
            raise WorkpackError(f'模块 {mid} 不在当前蓝图受控模块列表中，禁止进入内聚演进轨', code='precondition')
        if ir_mods[mid].get('ready') is False:
            raise WorkpackError(
                f'模块 {mid} 尚未完成理解定标就绪，禁止进入零前置审批内聚演进轨',
                code='precondition',
            )
        for g in (latest_ir.get('governance') or {}).get('modules', ()):
            if isinstance(g, dict) and g.get('moduleId') == mid:
                dec = g.get('decision') or {}
                if dec.get('level') == 'L0' or dec.get('status') == 'deferred':
                    raise WorkpackError(
                        f'模块 {mid} 处于 L0 黑盒保护状态，禁止进入零前置审批内聚演进轨；请先完成破冰定标或改走标准审批流程',
                        code='precondition',
                    )
                if dec.get('status') != 'approved' or dec.get('level') not in ('L1', 'L2', 'L3'):
                    raise WorkpackError(
                        f'模块 {mid} 治理决策尚未确认批准（当前状态：{dec.get("status") or "draft"}），禁止进入零前置审批内聚演进轨',
                        code='precondition',
                    )
        rat = ((latest_ir.get('understanding') or {}).get('rationale')) or {}
        for rmod in rat.get('modules') or ():
            if isinstance(rmod, dict) and rmod.get('moduleId') == mid:
                for layer_key in ('requirement', 'solution', 'design'):
                    layer_obj = rmod.get(layer_key)
                    if isinstance(layer_obj, dict) and layer_obj.get('status') in ('inferred', 'pending', 'conflict'):
                        raise WorkpackError(
                            f'模块 {mid} 仍存在未决设计脉络（{layer_key}: {layer_obj.get("status")}），请先执行 `/bw clarify {mid}` 对齐后再启动内聚演进',
                            code='precondition',
                        )
        own = ir_mods[mid].get('ownership') or {}
        for bucket in ('owned', 'entangledDrift'):
            for unit in own.get(bucket) or ():
                if isinstance(unit, dict):
                    all_owned.update(str(p) for p in (unit.get('paths') or ()) if p)

    for z in manifest.get('protectedZones') or ():
        if isinstance(z, dict) and z.get('moduleId') == mid:
            raise WorkpackError(
                f'模块 {mid} 处于 L0 黑盒保护状态，禁止进入零前置审批内聚演进轨；请先完成破冰定标或改走标准审批流程',
                code='precondition',
            )
    matched_hardened_mod = False
    for m in manifest.get('modules') or ():
        if isinstance(m, dict) and m.get('moduleId') == mid:
            if m.get('mode') == 'black-box-protected-zone' or m.get('governanceLevel') == 'L0':
                raise WorkpackError(
                    f'模块 {mid} 处于 L0 黑盒保护状态，禁止进入零前置审批内聚演进轨；请先完成破冰定标或改走标准审批流程',
                    code='precondition',
                )
            if m.get('mode') != 'active-hardening':
                raise WorkpackError(
                    f'模块 {mid} 尚未处于 active-hardening 激活硬化状态，禁止进入零前置审批内聚演进轨',
                    code='precondition',
                )
            matched_hardened_mod = True
            all_owned.update(str(p) for p in (m.get('ownedPaths') or ()) if p)
            all_owned.update(str(p) for p in (m.get('pureKernelPaths') or ()) if p)
            all_owned.update(str(p) for p in (m.get('entangledPaths') or ()) if p)
            forbid_public.update(str(p) for p in (m.get('publicEntryPaths') or ()) if p)
    if not matched_hardened_mod:
        raise WorkpackError(
            f'模块 {mid} 未登记在当前激活的仓库硬化清单中，禁止进入零前置审批内聚演进轨',
            code='precondition',
        )

    private_allowed = sorted(p for p in all_owned if p not in forbid_public)
    return private_allowed, sorted(forbid_public)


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
        raise WorkpackError(
            '工作包类型只能是 feature（新功能）、fix（偏差修复）、harden（模块硬化）、tune（性能调优）或 refactor（内聚重构）'
        )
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
    merged_impact = sorted(set(norm_origin['moduleIds']) | set(_str_list(impact_module_ids)))
    if kind in ('tune', 'refactor'):
        norm_origin['moduleIds'] = merged_impact
        cohesive_private_allowed, cohesive_forbid_public = _validate_and_extract_cohesive_bounds(ws, merged_impact)
        try:
            git_sync = evaluate_git_and_workspace_sync(ws)
        except Exception:  # pragma: no cover
            git_sync = {'freezeActions': False}
        if git_sync.get('freezeActions'):
            raise WorkpackError(
                f"当前分支处于保护冻结状态，暂不能启动内聚演进：{git_sync.get('message') or git_sync.get('mode')}",
                code='precondition',
            )
    else:
        cohesive_private_allowed, cohesive_forbid_public = [], []
    clean_pain = str(pain_point or '').strip()
    clean_blocked_by = _str_list(blocked_by)
    clean_supersedes = _str_list(supersedes)
    adapter_name = adapter or adapter_status(ws)['selected']
    adp = get_adapter(adapter_name)
    archived_targets: list[str] = []
    with _registry_lock(ws):
        reg = load_registry(ws, strict=True)
        existing_entry = reg['workpacks'].get(clean_name)
        if isinstance(existing_entry, dict):
            existing_gates = existing_entry.get('gates') or {}
            is_untouched_autosync = (
                bool(existing_entry.get('autoSynced'))
                and not existing_entry.get('executionRef')
                and not existing_gates.get('scope')
                and not existing_gates.get('spec')
                and not _is_entry_done(existing_entry)
            )
            if not is_untouched_autosync:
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
        init_track = derive_workpack_track(kind, eff_fix, escalated_to_spec=False)
        entry_doc = {
            'name': clean_name,
            'title': clean_title,
            'kind': kind,
            'fixMode': eff_fix,
            'track': init_track,
            'escalatedToSpec': False,
            'escalationReason': None,
            'forbidPublicEntries': cohesive_forbid_public,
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
            'impactModuleIds': merged_impact if kind in ('tune', 'refactor') else _str_list(impact_module_ids),
            'gates': {'scope': None, 'spec': None},
            'executionRef': None,
            'baseline': None,
            'resultDiff': None,
            'lastVerification': None,
            'completedAt': None,
            'createdAt': now_ts,
            'updatedAt': now_ts,
        }
        if init_track == 'cohesive':
            try:
                intent = create_intent(
                    ws,
                    kind=KIND_TO_INTENT[kind],
                    title=f'内聚演进：{clean_title}',
                    target_modules=merged_impact,
                    allowed_paths=cohesive_private_allowed,
                    payload={
                        'workpack': clean_name,
                        'workpackKind': kind,
                        'track': 'cohesive',
                        'forbidPublicEntries': cohesive_forbid_public,
                    },
                )
                intent = apply_intent(ws, intent['intentId'])['intent']
                entry_doc['executionRef'] = intent['intentId']
            except IntentError as exc:
                raise WorkpackError(f'无法绑定内聚演进边界：{exc}', code='precondition') from exc
            bp = locate_latest_blueprint(ws)
            entry_doc['baseline'] = (
                {'snapshotDir': bp.get('snapshotDir'), 'statechartIr': bp.get('statechartIr'), 'revision': bp.get('revision')}
                if bp
                else None
            )
        reg['workpacks'][clean_name] = entry_doc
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


def escalate_workpack_to_spec(
    workspace_root: Path | str,
    name: str,
    *,
    triggered_paths: list[str] | None = None,
    reason: str | None = None,
) -> dict:
    """将施工中触碰公开入口或跨模块边界的内聚演进轨工作包原子升挡挂起至 `spec` 待确认阶段。"""
    ws = Path(workspace_root).resolve()
    validate_name(name)
    paths_clean = sorted({str(p).strip() for p in (triggered_paths or ()) if str(p).strip()})
    eff_reason = (
        str(reason).strip()
        if reason and str(reason).strip()
        else f"施工触碰公开交接入口或跨模块路径：{', '.join(paths_clean) or '未知路径'}"
    )
    with _registry_lock(ws):
        reg = load_registry(ws, strict=True)
        entry = reg['workpacks'].get(name)
        if not isinstance(entry, dict):
            raise WorkpackError(f'找不到工作包：{name}', code='not-found')
        entry.setdefault('name', name)
        now_ts = _utc_now()
        entry['escalatedToSpec'] = True
        entry['track'] = 'standard'
        entry['escalatedAt'] = now_ts
        entry['escalationReason'] = eff_reason
        entry['triggeredEscalationPaths'] = paths_clean
        entry['updatedAt'] = now_ts
        _terminate_workpack_intent(ws, entry, eff_reason)
        _save_registry(ws, reg)
    append_live_event(
        ws,
        'workpack.escalated',
        module_ids=(entry.get('origin') or {}).get('moduleIds') or [],
        paths=paths_clean,
        step='cohesive-escalated-to-spec',
        status='blocked',
        summary=f"工作包「{entry.get('title') or name}」触碰公开入口自动升挡至规格待确认",
        extra={'workpack': name, 'reason': eff_reason, 'triggeredPaths': paths_clean},
    )
    return get_workpack(ws, name)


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
        is_escalated_cohesive = view['kind'] in ('tune', 'refactor') and bool(entry.get('escalatedToSpec'))
        if view.get('track') == 'cohesive' and not is_escalated_cohesive:
            raise WorkpackError('内聚演进轨工作包免前置人工审批，可直接开展施工与回归', code='precondition')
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
            if not is_escalated_cohesive and view['gateStatus']['scope'] != 'confirmed':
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
            if is_escalated_cohesive and internals['digests'].get('scope'):
                gates['scope'] = {'confirmedAt': stamp, 'by': who, 'digest': internals['digests']['scope']}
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


def export_workpack_audit_packet(
    workspace_root: Path | str,
    name: str,
    *,
    output_path: Path | str | None = None,
) -> dict:
    """导出剥离主对话上下文的高危工作包增量独立盲审包，供只读审阅子代理挑刺核验。"""
    ws = Path(workspace_root).resolve()
    validate_name(name)
    reg = load_registry(ws)
    entry = reg['workpacks'].get(name)
    if not isinstance(entry, dict):
        raise WorkpackError(f'找不到工作包：{name}', code='not-found')
    entry.setdefault('name', name)
    ctx = _Context(ws, reg_workpacks=reg['workpacks'])
    view, internals = _build_view(ws, entry, ctx)
    changed = ctx.changed_files
    src_digest = _compute_workpack_source_digest(
        ws,
        changed,
        internals['digests'].get('spec') or internals['digests'].get('scope'),
    )
    hygiene = ctx.workspace_hygiene
    packet = {
        'contractVersion': CONTRACT_VERSION,
        'kind': 'workpack-blind-audit-packet',
        'generatedAt': _utc_now(),
        'workpack': {
            'name': view['name'],
            'title': view['title'],
            'kind': view['kind'],
            'track': view['track'],
            'impactModuleIds': view['impactModuleIds'],
            'specSummary': view['specSummary'],
            'specText': view['specText'],
            'tasks': view['tasks'],
        },
        'changedFiles': changed,
        'sourceDigest': src_digest,
        'evidence': view['evidence'],
        'hygiene': hygiene,
        'auditChecklist': [
            '仅依据规格条款、变更源码文件与测试断言核验，不采信口头完成声明',
            '重点挑刺跨模块空输入/异常传播、并发或重复调用幂等性、以及未覆盖边界分支',
            '核验新增/修改单测是否具备真实业务断言而非形式化弱断言',
        ],
    }
    if output_path is not None:
        cand = Path(output_path).expanduser()
        dest = cand.resolve() if cand.is_absolute() else (ws / cand).resolve()
        if dest.is_dir() or (not dest.suffix and not dest.exists()):
            dest.mkdir(parents=True, exist_ok=True)
            dest = dest / f'{name}-blind-audit-packet.json'
    else:
        dest = audits_dir(ws) / f'{name}-blind-audit-packet.json'
    _atomic_write_json(dest, packet)
    return {
        'status': 'exported',
        'workpack': name,
        'packetPath': str(dest),
        'sourceDigest': src_digest,
        'changedFileCount': len(changed),
        'packet': packet,
    }


def record_workpack_audit(
    workspace_root: Path | str,
    name: str,
    *,
    verdict: str,
    scenarios: list[str] | None = None,
    blocking_findings: list[str] | None = None,
    summary: str | None = None,
    auditor: str | None = None,
) -> dict:
    """登记无上下文独立盲审子代理对工作包的挑刺核验回执（绑定当前变更源码摘要）。"""
    ws = Path(workspace_root).resolve()
    validate_name(name)
    clean_verdict = str(verdict or '').strip().lower()
    if clean_verdict not in ('passed', 'blocked'):
        raise WorkpackError('盲审结论（verdict）只能是 passed 或 blocked')
    clean_scenarios = [str(s).strip() for s in (scenarios or ()) if str(s).strip()]
    clean_findings = [str(f).strip() for f in (blocking_findings or ()) if str(f).strip()]
    clean_summary = str(summary or '').strip()
    clean_auditor = str(auditor or '').strip() or 'independent-auditor'

    if clean_verdict == 'passed':
        if clean_findings:
            raise WorkpackError('存在未解决的阻塞发现项时，盲审结论不能标记为 passed')
        if not clean_scenarios:
            raise WorkpackError('登记 passed 盲审回执时必须至少记录 1 条已核验的挑刺边界场景（--scenario）')
    elif not clean_findings and not clean_summary:
        raise WorkpackError('登记 blocked 盲审回执时必须提供至少 1 条阻塞发现项（--finding）或原因摘要（--summary）')

    with _registry_lock(ws):
        reg = load_registry(ws, strict=True)
        entry = reg['workpacks'].get(name)
        if not isinstance(entry, dict):
            raise WorkpackError(f'找不到工作包：{name}', code='not-found')
        entry.setdefault('name', name)
        ctx = _Context(ws, reg_workpacks=reg['workpacks'])
        view, internals = _build_view(ws, entry, ctx)
        src_digest = _compute_workpack_source_digest(
            ws,
            ctx.changed_files,
            internals['digests'].get('spec') or internals['digests'].get('scope'),
        )
        stamp = _utc_now()
        receipt = {
            'contractVersion': CONTRACT_VERSION,
            'workpack': name,
            'verdict': clean_verdict,
            'sourceDigest': src_digest,
            'scenarios': clean_scenarios,
            'blockingFindings': clean_findings,
            'summary': clean_summary or (
                f'已独立核验 {len(clean_scenarios)} 项边界场景并通过'
                if clean_verdict == 'passed'
                else '；'.join(clean_findings)
            ),
            'auditor': clean_auditor,
            'auditedAt': stamp,
        }
        _atomic_write_json(audit_receipt_path(ws, name), receipt)
        entry['updatedAt'] = stamp
        _save_registry(ws, reg)

    append_live_event(
        ws,
        'workpack.audited',
        intent_id=entry.get('executionRef'),
        module_ids=view['impactModuleIds'],
        step=f'blind-audit-{clean_verdict}',
        status='completed' if clean_verdict == 'passed' else 'blocked',
        summary=f"工作包「{entry.get('title') or name}」独立盲审结论：{clean_verdict}",
        extra={'workpack': name, 'verdict': clean_verdict, 'scenarioCount': len(clean_scenarios)},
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
        entry['lastHygiene'] = view.get('hygiene')
        entry['lastBlindAudit'] = view.get('blindAudit')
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

    _stat(config_path(ws))
    _stat(openspec_config_path(ws))
    _stat(ws / 'openspec/changes')
    _stat(ws / 'openspec/changes/archive')
    sync_openspec_changes(ws)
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
        _stat(audit_receipt_path(ws, name))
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
    'TRACK_LABELS',
    'WORKPACK_ADAPTERS',
    'WORKPACK_GATES',
    'WORKPACK_KINDS',
    'WORKPACK_RESOLUTIONS',
    'WORKPACK_STAGES',
    'WORKPACK_TRACKS',
    'BuiltinAdapter',
    'OpenSpecAdapter',
    'WorkpackError',
    'adapter_status',
    'archive_workpack',
    'audit_receipt_path',
    'audits_dir',
    'builtin_root',
    'choose_workpack_adapter',
    'complete_workpack',
    'compute_evidence',
    'confirm_gate',
    'create_workpack',
    'derive_workpack_track',
    'doc_digest',
    'escalate_workpack_to_spec',
    'export_workpack_audit_packet',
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
    'record_workpack_audit',
    'requires_red_before_green',
    'save_workpack_config',
    'sdd_config',
    'select_adapter',
    'slugify_title',
    'staged_guards_for_modules',
    'staged_guards_path',
    'summarize',
    'sync_openspec_changes',
    'sync_openspec_config_guidance',
    'update_sdd_config',
    'update_workpack_context',
    'validate_name',
    'workpack_status_line',
    'workpack_watch_signature',
]

if sys.version_info < (3, 10):  # pragma: no cover
    raise RuntimeError('Boundwright 需要 Python 3.10+')
