"""零第三方依赖动态交互式蓝图守护服务（HTTP + SSE）与单文件离线 HTML 导出器（boundwright/server.py）。

100% Python 3 标准库实现：
- 基于 `http.server.ThreadingHTTPServer` 严格绑定本机回环 `127.0.0.1:<port>`；
- 在 `<workspace>/.boundwright/runtime/server.json` 维护存活元数据，支持多次 `bw serve` 幂等复用；
- 提供 `GET /` 动态运行时桥接注入、`GET /api/state`、`GET /api/events` SSE 实时推送、
  `POST /api/decisions`、`POST /api/intents`、`POST /api/intents/<id>/launch`、`POST /api/sync-branch`、`POST /api/export-html`；
- 全写接口强制校验本机 `Host`/`Origin` 与 `X-BW-CSRF-Token`，宿主会话凭证仅驻留后端进程内存或 `0600` 私有文件；
- `export_offline_html` 生成剥离一切运行时脚本与网络调用的单文件离线 HTML，并通过 `expression_check.check_offline_html` 校验。
"""
from __future__ import annotations

from datetime import datetime, timezone
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import secrets
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .git_watcher import (
    GitWorkspaceWatcher,
    branch_slot_dir,
    evaluate_git_and_workspace_sync,
    probe_git_state,
    record_branch_slot_baseline,
    resolve_workspace_paths,
)
from .intent_store import (
    IntentError,
    _apply_decisions_to_blueprint,
    apply_intent,
    create_intent,
    list_intents,
    load_intent,
    read_live_events,
)
from .paths import ensure_module_scripts_on_path
from .quickstart import _is_candidate_business_dir
from .workpacks import (
    DEFAULT_OFFLINE_INLINE_MAX_BYTES,
    WorkpackError,
    adapter_status,
    archive_workpack,
    confirm_gate,
    create_workpack,
    get_workpack,
    list_workpacks,
    sdd_config,
    update_sdd_config,
    update_workpack_context,
    workpack_watch_signature,
)
from .workspace_status import locate_latest_blueprint


class ServerError(RuntimeError):
    """蓝图守护服务启动、通信或导出失败异常。"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def runtime_dir(workspace_root: Path | str) -> Path:
    return Path(workspace_root).resolve() / '.boundwright/runtime'


def server_info_path(workspace_root: Path | str) -> Path:
    return runtime_dir(workspace_root) / 'server.json'


def host_auth_path(workspace_root: Path | str) -> Path:
    return runtime_dir(workspace_root) / 'host-auth.json'


def _write_private_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    tmp = path.parent / f'.tmp-{path.name}-{uuid.uuid4().hex[:10]}'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, raw)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def _read_json(path: Path) -> dict | None:
    try:
        if not path.is_file() or path.is_symlink():
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def capture_host_session_credentials(workspace_root: Path | str, env: dict[str, str] | None = None) -> dict | None:
    """从当前宿主环境捕获 Antigravity ConversationService 局部地址与令牌，以 `0600` 权限仅存后端本地私有目录。"""
    src = env if env is not None else os.environ
    ls_addr = (src.get('ANTIGRAVITY_LS_ADDRESS') or '').strip()
    csrf = (src.get('ANTIGRAVITY_CSRF_TOKEN') or '').strip()
    if not ls_addr or not csrf:
        return None
    creds = {
        'hostKind': 'antigravity',
        'lsAddress': ls_addr,
        'csrfToken': csrf,
        'projectId': (src.get('ANTIGRAVITY_PROJECT_ID') or '').strip() or None,
        'capturedAt': _utc_now(),
    }
    _write_private_json(host_auth_path(workspace_root), creds)
    return creds


def load_host_session_credentials(workspace_root: Path | str) -> dict | None:
    env_creds = capture_host_session_credentials(workspace_root)
    if env_creds is not None:
        return env_creds
    return _read_json(host_auth_path(workspace_root))


def _build_host_conversation_http_request(
    creds: dict,
    *,
    title: str,
    tags: list[str],
    prompt_text: str,
    model: str | None = None,
) -> tuple[str, dict[str, str], dict]:
    addr = creds['lsAddress'].removeprefix('http://').removeprefix('https://').rstrip('/')
    url = f'http://{addr}/product.v1.ConversationService/CreateConversation'
    headers = {
        'Content-Type': 'application/json',
        'Connect-Protocol-Version': '1',
        'x-antigravity-csrf-token': creds['csrfToken'],
    }
    body: dict = {
        'title': title[:80],
        'tags': list(tags),
        'prompt': [{'text': prompt_text}],
    }
    if creds.get('projectId'):
        body['projectId'] = creds['projectId']
    if model:
        body['model'] = model
    return url, headers, body


def _dispatch_host_conversation(
    workspace_root: Path | str,
    *,
    short_command: str,
    request_builder,
    creds: dict | None = None,
    opener=None,
) -> dict:
    ws = Path(workspace_root).resolve()
    active_creds = creds if creds is not None else load_host_session_credentials(ws)
    if not active_creds or not active_creds.get('lsAddress') or not active_creds.get('csrfToken'):
        return {
            'launched': False,
            'channel': 'copy-command-fallback',
            'shortCommand': short_command,
            'reason': '当前环境未检测到本地宿主 ConversationService 凭证，请复制短指令至任意代理会话执行',
        }
    url, headers, body = request_builder(active_creds)
    req = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
        headers=headers,
        method='POST',
    )
    do_open = opener or urllib.request.urlopen
    try:
        with do_open(req, timeout=5.0) as resp:
            resp_data = json.loads(resp.read().decode('utf-8') or '{}')
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return {
            'launched': False,
            'channel': 'copy-command-fallback',
            'shortCommand': short_command,
            'reason': f'连接本地宿主会话服务失败（{exc}），已回退为复制短指令执行',
        }
    conv = resp_data.get('conversation') if isinstance(resp_data, dict) else {}
    conv_id = conv.get('id') if isinstance(conv, dict) else None
    return {
        'launched': True,
        'channel': 'antigravity-conversation-service',
        'conversationId': conv_id,
        'shortCommand': short_command,
        'conversation': conv,
    }


def build_create_conversation_request(
    intent: dict,
    creds: dict,
    *,
    model: str | None = None,
) -> tuple[str, dict[str, str], dict]:
    """构造调用 Antigravity 本地 `product.v1.ConversationService/CreateConversation` 的 HTTP 请求三元组。"""
    prompt_text = f"使用 {intent['shortCommand']} 执行蓝图意图单（工作区：{intent['workspace']}）"
    return _build_host_conversation_http_request(
        creds,
        title=f"[Boundwright] {intent['intentId']} · {intent['title']}",
        tags=['boundwright', intent['kind']],
        prompt_text=prompt_text,
        model=model,
    )


def build_workpack_conversation_request(
    workpack: dict,
    creds: dict,
    *,
    model: str | None = None,
) -> tuple[str, dict[str, str], dict]:
    """构造面向工作包推进的 Antigravity `CreateConversation` 请求三元组。"""
    return _build_host_conversation_http_request(
        creds,
        title=f"[Boundwright] {workpack['title']}",
        tags=['boundwright', 'workpack', workpack['kind']],
        prompt_text=f"/bw workpack {workpack['name']}",
        model=model,
    )


def launch_host_conversation_for_intent(
    workspace_root: Path | str,
    intent: dict,
    *,
    creds: dict | None = None,
    opener=None,
) -> dict:
    """在支持本地 ConversationService 的宿主（Antigravity）中自动新建会话并注入 `/bw apply <id>` 提示词。"""
    return _dispatch_host_conversation(
        workspace_root,
        short_command=intent['shortCommand'],
        request_builder=lambda active_creds: build_create_conversation_request(intent, active_creds),
        creds=creds,
        opener=opener,
    )


def launch_host_conversation_for_workpack(
    workspace_root: Path | str,
    workpack: dict,
    *,
    creds: dict | None = None,
    opener=None,
) -> dict:
    """在支持本地 ConversationService 的宿主中自动新建会话并注入 `/bw workpack <name>`，否则回退复制短指令。"""
    short_cmd = f"/bw workpack {workpack['name']}"
    return _dispatch_host_conversation(
        workspace_root,
        short_command=short_cmd,
        request_builder=lambda active_creds: build_workpack_conversation_request(workpack, active_creds),
        creds=creds,
        opener=opener,
    )


def format_rationale_short_command(module_ids: list[str] | None = None) -> str:
    clean = [str(m).strip() for m in (module_ids or ()) if str(m).strip()]
    return f"/bw clarify {' '.join(clean)}" if clean else '/bw clarify'


def build_rationale_conversation_request(
    module_ids: list[str] | None,
    creds: dict,
    *,
    model: str | None = None,
) -> tuple[str, dict[str, str], dict]:
    """构造面向设计脉络对齐的 Antigravity `CreateConversation` 请求三元组。"""
    clean = [str(m).strip() for m in (module_ids or ()) if str(m).strip()]
    short_cmd = format_rationale_short_command(clean)
    title = (
        f"[Boundwright] 设计脉络对齐 · {', '.join(clean)}"
        if clean
        else '[Boundwright] 设计脉络集中对齐'
    )
    return _build_host_conversation_http_request(
        creds,
        title=title,
        tags=['boundwright', 'clarify-rationale', *clean],
        prompt_text=short_cmd,
        model=model,
    )


def launch_host_conversation_for_rationale(
    workspace_root: Path | str,
    module_ids: list[str] | None = None,
    *,
    creds: dict | None = None,
    opener=None,
) -> dict:
    """在支持本地 ConversationService 的宿主中新建会话并注入 `/bw clarify [模块…]`，不支持时回退短指令。"""
    clean = [str(m).strip() for m in (module_ids or ()) if str(m).strip()]
    short_cmd = format_rationale_short_command(clean)
    return _dispatch_host_conversation(
        workspace_root,
        short_command=short_cmd,
        request_builder=lambda active_creds: build_rationale_conversation_request(clean, active_creds),
        creds=creds,
        opener=opener,
    )


def _build_bootstrap_shell_payload(ws: Path) -> dict:
    """当目标仓库尚未生成正式蓝图快照时，构造零伪造事实的破冰引导空壳载荷供前端勾选聚焦目录。"""
    cand_dirs = [
        child.name
        for child in sorted(ws.iterdir(), key=lambda p: p.name)
        if _is_candidate_business_dir(child)
    ] if ws.is_dir() else []
    modules = [
        {
            'id': d,
            'ref': f'{d}@0',
            'name': d,
            'purpose': f'候选业务目录 `{d}/`（尚未执行模块 1–4 深度建图，可勾选启动单模块极速破冰）',
            'boundary': '待初始化扫描确认边界',
            'status': 'candidate',
            'ready': False,
            'coverage': {},
            'smellReview': {},
            'stateMachineIds': [],
            'ownership': {'owned': [{'id': f'cand-{d}', 'moduleId': d, 'paths': [d], 'symbols': [], 'sourceRefs': []}], 'entangledDrift': [], 'sharedInfraReverse': []},
            'smells': [],
            'risk': {'DRIFT': 0, 'GAP': 0, 'UNHANDLED_GAP': 0, 'counterexamples': 0, 'deadlocks': 0, 'unreachable': 0, 'smells': 0},
        }
        for d in cand_dirs
    ]
    ir = {
        'irVersion': '1.0',
        'contractVersion': '1.0',
        'model': {'modelId': 'uninitialized-bootstrap', 'contractVersion': '1.0', 'revision': 0, 'digest': '0' * 64},
        'project': {'id': ws.name or 'workspace', 'name': ws.name or '未初始化仓库'},
        'scope': '当前仓库尚未生成蓝图快照：请选择 1 个候选业务目录启动单模块极速破冰，或在代理中运行 /bw。',
        'synthetic': False,
        'readyModuleIds': [],
        'modules': modules,
        'boundaries': [],
        'sharedObjects': [],
        'stateMachines': [],
        'ownership': {'owned': [], 'sharedInfra': [], 'entangledDrift': []},
        'understanding': {
            'version': '1.0',
            'defaultEntryView': True,
            'projectGoal': {
                'statement': f'仓库 {ws.name} 待破冰建图：先锁定聚焦业务目录生成「需求 ↔ 实现」双向蓝图。',
                'reason': '尚未执行仓库调查',
                'confirmed': False,
            },
            'actors': [],
            'modules': [
                {
                    'moduleId': d,
                    'moduleName': d,
                    'purpose': f'候选目录 `{d}/`（点击下方或前往推进待办可创建单模块破冰意图单）',
                    'boundary': '其余兄弟目录将自动作为 L0 外围黑盒保护区隔离',
                    'ready': False,
                    'hasStateMachine': False,
                    'stateMachineIds': [],
                    'actors': [],
                    'objects': [],
                    'requirements': [],
                    'implementations': [],
                    'callEdges': [],
                    'orphanTodos': [],
                    'summary': {
                        'requirementCount': 0, 'implementationCount': 0, 'alignedCount': 0,
                        'driftCount': 0, 'unimplementedCount': 0, 'orphanCount': 0, 'cleanupPlannedCount': 0,
                    },
                }
                for d in cand_dirs
            ],
            'orphanTodos': [],
            'summary': {
                'totalRequirements': 0, 'totalImplementations': 0, 'orphanUnitCount': 0,
                'orphanTodoCount': 0, 'alignedRequirementCount': 0, 'unimplementedRequirementCount': 0,
            },
        },
        'governance': {
            'plannerVersion': '1.0',
            'smellToPattern': {},
            'sourceToPattern': {},
            'items': [],
            'rejected': [],
            'modules': [
                {
                    'moduleId': d,
                    'itemIds': [],
                    'bindingDigest': '0' * 64,
                    'recommendedLevel': 'L1',
                    'decision': {'status': 'draft', 'level': None, 'owner': None, 'reason': '待破冰建图后定挡', 'approvedDigest': None},
                    'handoff': None,
                }
                for d in cand_dirs
            ],
            'policy': '首次接入推荐单模块极速破冰。',
        },
        'limitations': ['当前为未初始化引导视图，完成极速破冰后将自动热刷新为正式蓝图。'],
    }
    config = {
        'contractVersion': '1.0',
        'id': 'bootstrap-shell',
        'title': f'{ws.name} · 交互式蓝图引导台',
        'audience': '项目负责人与研发工程师',
        'readerGoals': ['选择首个聚焦模块启动破冰'],
        'defaultFilter': 'all',
        'groups': [],
    }
    return {'ir': ir, 'config': config}


def _load_workbench_hardening_summary(ws: Path) -> dict[str, dict] | None:
    """从当前生效的硬化快照（hardening-manifest.json + run-receipts.json）提取各模块固化度摘要；无硬化快照时返回 None。"""
    resolved = resolve_workspace_paths(ws)
    candidates = [
        resolved['hardeningDir'],
        ws / '.boundwright/hardening',
        ws / '.boundwright/self-bootstrap/hardening',
    ]
    seen: set[Path] = set()
    manifest: dict | None = None
    receipts_doc: dict = {}
    for hdir in candidates:
        if hdir in seen:
            continue
        seen.add(hdir)
        ptr = _read_json(hdir / 'CURRENT.json')
        if not ptr:
            continue
        rel_dir = ptr.get('directory')
        if isinstance(rel_dir, str) and rel_dir and '..' not in Path(rel_dir).parts:
            snap = hdir / rel_dir
            m_data = _read_json(snap / 'hardening-manifest.json')
            if isinstance(m_data, dict):
                manifest = m_data
                receipts_doc = _read_json(snap / 'run-receipts.json') or {}
                break
    staged_guards_doc = _read_json(ws / '.boundwright/workpacks/guards.json')
    staged_active = [
        g
        for g in ((staged_guards_doc or {}).get('guards') or ())
        if isinstance(g, dict) and g.get('status') == 'active' and g.get('moduleId')
    ]
    if manifest is None:
        if not staged_active:
            return None
        staged_summary: dict[str, dict] = {}
        for g in staged_active:
            mid = str(g['moduleId'])
            item = staged_summary.setdefault(
                mid,
                {
                    'mode': 'staged-guards',
                    'lastRunPassed': None,
                    'lastRunAt': None,
                    'coreVerified': False,
                    'shellStatus': 'unverified',
                    'activeGuardCount': 0,
                },
            )
            item['activeGuardCount'] += 1
        return staged_summary

    raw_receipts = receipts_doc.get('receipts') if isinstance(receipts_doc.get('receipts'), list) else []
    by_cmd: dict[str, dict] = {}
    anon_receipts: list[dict] = []
    has_digest_field = False
    for rec in raw_receipts:
        if not isinstance(rec, dict):
            continue
        if rec.get('workspaceDigest'):
            has_digest_field = True
        cmd = rec.get('command')
        if isinstance(cmd, str) and cmd:
            by_cmd[cmd] = rec
        else:
            anon_receipts.append(rec)
    effective_receipts = list(by_cmd.values()) + anon_receipts

    current_ws_digest: str | None = None
    if has_digest_field:
        try:
            ensure_module_scripts_on_path('understanding-model', 'document-expression', 'repo-hardening')
            import hardening_cli  # noqa: WPS433

            current_ws_digest = hardening_cli.compute_workspace_digest(manifest, ws)
        except Exception:
            current_ws_digest = None

    def _matches_digest(rec_obj: dict) -> bool:
        rec_digest = rec_obj.get('workspaceDigest')
        if not rec_digest or current_ws_digest is None:
            return True
        return str(rec_digest) == current_ws_digest

    ledger = manifest.get('coverageLedger') if isinstance(manifest.get('coverageLedger'), dict) else {}
    all_guards = ledger.get('regressionGuards') if isinstance(ledger.get('regressionGuards'), list) else []

    summary: dict[str, dict] = {}
    for mod in manifest.get('modules') or ():
        if not isinstance(mod, dict) or not mod.get('moduleId'):
            continue
        mid = str(mod['moduleId'])
        mode = str(mod.get('mode') or 'unknown')
        if mode != 'active-hardening':
            summary[mid] = {
                'mode': mode,
                'lastRunPassed': None,
                'lastRunAt': None,
                'coreVerified': False,
                'shellStatus': 'not-required',
                'activeGuardCount': 0,
            }
            continue

        suites = mod.get('testSuites') if isinstance(mod.get('testSuites'), dict) else {}
        mod_guards = [
            g for g in all_guards if isinstance(g, dict) and g.get('moduleId') == mid and g.get('status') == 'active'
        ]
        known_guard_ids = {g.get('guardId') for g in mod_guards if g.get('guardId')}
        extra_staged = [g for g in staged_active if g.get('moduleId') == mid and g.get('guardId') not in known_guard_ids]
        active_guard_count = len(mod_guards) + len(extra_staged)

        core_cmds: list[str] = []
        for c in (*(mod.get('staticCheckCommands') or ()), *(suites.get('tier1Unit') or ())):
            if isinstance(c, str) and c and c not in core_cmds:
                core_cmds.append(c)
        for g in mod_guards:
            gc = g.get('command')
            if isinstance(gc, str) and gc and gc not in core_cmds:
                core_cmds.append(gc)

        shell_cmds: list[str] = []
        for item in (*(suites.get('tier2Contracts') or ()), *(suites.get('tier3Smoke') or ())):
            if isinstance(item, dict) and isinstance(item.get('command'), str) and item['command']:
                if item['command'] not in shell_cmds:
                    shell_cmds.append(item['command'])

        req_t1 = [
            e
            for e in (ledger.get('tier1UnitMatrix') or ())
            if isinstance(e, dict) and e.get('moduleId') == mid and e.get('required')
        ]
        has_unbound_core = any(not e.get('boundTestFile') or not e.get('boundCaseName') for e in req_t1)
        core_verified = bool(core_cmds) and not has_unbound_core and all(
            by_cmd.get(c) is not None and by_cmd[c].get('exitCode') == 0 and _matches_digest(by_cmd[c])
            for c in core_cmds
        )

        req_shell = [
            e
            for grp in ('tier2BoundaryContracts', 'tier3TargetedSmoke')
            for e in (ledger.get(grp) or ())
            if isinstance(e, dict) and e.get('moduleId') == mid and e.get('required')
        ]
        has_unbound_shell = any(not e.get('boundTestFile') or not e.get('boundCaseName') for e in req_shell)
        shell_recs = [by_cmd.get(c) for c in shell_cmds]

        if not shell_cmds and not req_shell:
            shell_status = 'not-required'
        elif (
            shell_cmds
            and not has_unbound_shell
            and all(r is not None and r.get('exitCode') == 0 and _matches_digest(r) for r in shell_recs)
        ):
            shell_status = 'verified'
        elif (
            any(r is not None and r.get('exitCode') == 127 for r in shell_recs)
            or manifest.get('verificationStatus') == 'partial-blocked-by-env'
        ):
            shell_status = 'blocked-by-env'
        elif (
            shell_cmds
            and not has_unbound_shell
            and all(r is not None and r.get('exitCode') == 0 for r in shell_recs)
            and any(not _matches_digest(r) for r in shell_recs if r is not None)
        ):
            shell_status = 'stale'
        else:
            shell_status = 'unverified'

        mod_cmds = set(core_cmds) | set(shell_cmds)
        mod_receipts = [
            r
            for r in effective_receipts
            if mid in (r.get('moduleIds') or ()) or (r.get('command') in mod_cmds)
        ]
        times = [str(r['executedAt']) for r in mod_receipts if r.get('executedAt')]
        last_at = max(times) if times else None
        if core_verified and shell_status in ('verified', 'not-required'):
            last_passed: bool | None = True
        elif not mod_receipts:
            last_passed = None
        else:
            last_passed = False

        summary[mid] = {
            'mode': mode,
            'lastRunPassed': last_passed,
            'lastRunAt': last_at,
            'coreVerified': core_verified,
            'shellStatus': shell_status,
            'activeGuardCount': active_guard_count,
        }
    return summary or None


def load_current_blueprint_payload(workspace_root: Path | str) -> tuple[dict, dict | None]:
    """加载目标工作区最新蓝图的 `{ir, config, workbench?}` 载荷与定位元数据；未初始化时回退引导空壳。"""
    ws = Path(workspace_root).resolve()
    bp_info = locate_latest_blueprint(ws)
    if bp_info and bp_info.get('statechartIr'):
        snap_dir = Path(bp_info['snapshotDir'])
        ir = json.loads(Path(bp_info['statechartIr']).read_text(encoding='utf-8'))
        cfg_path = snap_dir / 'config.json'
        config = (
            json.loads(cfg_path.read_text(encoding='utf-8'))
            if cfg_path.is_file()
            else {
                'contractVersion': '1.0',
                'id': 'blueprint-live',
                'title': f"{ir['project']['name']} · Statechart 蓝图",
                'audience': '接手维护者与项目负责人',
                'readerGoals': ['审阅需求实现对齐与状态风险'],
                'defaultFilter': 'all',
                'groups': [],
            }
        )
        # 若旧快照生成时尚未包含 understanding 段落，按模型即时补齐以保持首屏可用
        if 'understanding' not in ir and (snap_dir / 'model.json').is_file():
            ensure_module_scripts_on_path('understanding-model', 'document-expression')
            from document_expression_api import build_understanding
            model = json.loads((snap_dir / 'model.json').read_text(encoding='utf-8'))
            ir['understanding'] = build_understanding(model, ir)
        payload: dict = {'ir': ir, 'config': config}
        hardening_summary = _load_workbench_hardening_summary(ws)
        if hardening_summary:
            payload['workbench'] = {'hardening': hardening_summary}
        return payload, bp_info
    payload = _build_bootstrap_shell_payload(ws)
    hardening_summary = _load_workbench_hardening_summary(ws)
    if hardening_summary:
        payload['workbench'] = {'hardening': hardening_summary}
    return payload, None


def render_clean_inspector_bytes(payload: dict) -> bytes:
    """使用模块 4 同源渲染器生成纯静态零网络请求的 `inspector.html` 字节流。"""
    ensure_module_scripts_on_path('understanding-model', 'document-expression')
    from document_expression_api import inspector_html, svg_boundary, svg_statechart

    ir = payload['ir']
    config = payload['config']
    static_svgs = {
        'boundary': svg_boundary(ir),
        'machines': {sm['id']: svg_statechart(sm) for sm in ir.get('stateMachines', ())},
    }
    return inspector_html(ir, config, static_svgs, workbench=payload.get('workbench'))


def export_offline_html(workspace_root: Path | str, output_path: Path | str | None = None) -> dict:
    """将工作区当前最新蓝图导出为单文件离线 HTML，并执行 `expression_check.check_offline_html` 零外部请求校验。"""
    ws = Path(workspace_root).resolve()
    payload, bp_info = load_current_blueprint_payload(ws)
    workbench = dict(payload.get('workbench') or {})
    workbench['workpacks'] = list_workpacks(
        ws,
        include_attachment_data=True,
        max_inline_bytes=DEFAULT_OFFLINE_INLINE_MAX_BYTES,
    )
    workbench['sddConfig'] = sdd_config(ws)
    export_payload = {**payload, 'workbench': workbench}
    html_bytes = render_clean_inspector_bytes(export_payload)

    ensure_module_scripts_on_path('understanding-model', 'document-expression')
    from expression_check import check_offline_html

    errors: list[str] = []
    check_offline_html(html_bytes.decode('utf-8'), 'exported-inspector.html', errors)
    if errors:
        raise ServerError('离线 HTML 零外部请求校验未通过: ' + '; '.join(errors))

    dest = Path(output_path).resolve() if output_path else (ws / '.boundwright/exports/inspector-offline.html').resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f'.tmp-{dest.name}-{uuid.uuid4().hex[:8]}'
    tmp.write_bytes(html_bytes)
    os.replace(tmp, dest)
    return {
        'status': 'exported',
        'workspace': str(ws),
        'outputPath': str(dest),
        'bytes': len(html_bytes),
        'blueprintRevision': bp_info.get('revision') if bp_info else 0,
        'offlineVerified': True,
    }


def _build_live_runtime_script(csrf_token: str, initial_state: dict) -> str:
    """构建仅在 `bw serve` 在线 `GET /` 响应中动态注入的同源通信桥接脚本（绝不进入离线模板与导出文件）。"""
    safe_cfg = (
        json.dumps(
            {
                'mode': 'live',
                'csrfToken': csrf_token,
                'initialState': initial_state,
            },
            ensure_ascii=False,
        )
        .replace('<', '\\u003c')
        .replace('>', '\\u003e')
        .replace('&', '\\u0026')
    )
    return (
        '<script id="bw-live-runtime-bridge">'
        '(function(){'
        f'const cfg={safe_cfg};'
        'window.__BW_RUNTIME__={'
        'mode:"live",'
        'initialState:cfg.initialState,'
        'async request(path,opts){'
        'const method=(opts&&opts.method)||"GET";'
        'const headers={"Accept":"application/json","X-BW-CSRF-Token":cfg.csrfToken};'
        'let body=undefined;'
        'if(opts&&opts.body!==undefined){headers["Content-Type"]="application/json";body=JSON.stringify(opts.body);}'
        'const resp=await window.fetch(path,{method,headers,body,credentials:"same-origin"});'
        'const data=await resp.json().catch(()=>({}));'
        'if(!resp.ok){throw new Error((data&&data.error)||("HTTP "+resp.status));}'
        'return data;'
        '},'
        'subscribe(handler){'
        'const es=new window.EventSource("/api/events");'
        'const names=["connected","snapshot.updated","git.changed","agent.progress","intent.updated","workpack.updated"];'
        'names.forEach((n)=>es.addEventListener(n,(ev)=>{try{handler({type:n,payload:JSON.parse(ev.data)});}catch(_){}}));'
        'return ()=>es.close();'
        '}'
        '};'
        '})();'
        '</script>'
    )


def render_live_index_html(state_bundle: dict, csrf_token: str) -> bytes:
    base_html = render_clean_inspector_bytes(state_bundle['payload']).decode('utf-8')
    bridge_script = _build_live_runtime_script(
        csrf_token,
        {
            'blueprint': state_bundle['blueprint'],
            'gitSync': state_bundle['gitSync'],
            'intents': state_bundle['intents'],
            'recentEvents': state_bundle['recentEvents'],
            'blueprintDiff': state_bundle['blueprintDiff'],
            'capabilities': state_bundle['capabilities'],
            'workpacks': state_bundle['workpacks'],
            'workpackAdapter': state_bundle['workpackAdapter'],
            'sddConfig': state_bundle['sddConfig'],
        },
    )
    marker = '<script type="application/json" id="statechart-ir-data">'
    if marker in base_html:
        injected = base_html.replace(marker, bridge_script + '\n    ' + marker, 1)
    else:
        injected = base_html.replace('</body>', bridge_script + '\n</body>', 1)
    return injected.encode('utf-8')


def sync_current_branch_slot(workspace_root: Path | str) -> dict:
    """将当前参考蓝图/模型快照同步复制到当前 Git 分支槽位并记录当前 HEAD 基准，解除新分支分叉锁定。"""
    ws = Path(workspace_root).resolve()
    git_state = probe_git_state(ws)
    target_slot_dir = branch_slot_dir(ws, git_state['branch'])
    bp_info = locate_latest_blueprint(ws)

    controlled: list[str] = []
    protected: list[str] = []
    model_binding = None

    if bp_info:
        src_store = Path(bp_info['storeDir']).resolve()
        dst_bp = target_slot_dir / 'blueprint'
        if src_store != dst_bp and src_store.is_dir():
            if dst_bp.exists():
                shutil.rmtree(dst_bp)
            dst_bp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src_store, dst_bp)

        # 若上游同级或工作区 .boundwright 根目录存在 model / hardening / work.json，同步刷新至当前分支槽隔离维护
        src_parent = src_store.parent
        for sib in ('model', 'hardening', 'understanding', 'investigation'):
            d_dir = target_slot_dir / sib
            s_dir = None
            for cand_parent in (src_parent, ws / '.boundwright'):
                cand = cand_parent / sib
                if cand.is_dir() and cand.resolve() != d_dir.resolve():
                    s_dir = cand
                    break
            if s_dir is not None:
                if d_dir.exists():
                    shutil.rmtree(d_dir)
                d_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(s_dir, d_dir)
        dst_work = target_slot_dir / 'work.json'
        for cand_parent in (src_parent, ws / '.boundwright'):
            cand_work = cand_parent / 'work.json'
            if cand_work.is_file():
                if cand_work.resolve() != dst_work.resolve():
                    target_slot_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(cand_work, dst_work)
                break

        if bp_info.get('statechartIr') and Path(bp_info['statechartIr']).is_file():
            ir = json.loads(Path(bp_info['statechartIr']).read_text(encoding='utf-8'))
            model_binding = ir.get('model')
            gov_levels = {
                g['moduleId']: (g.get('decision') or {}).get('level')
                for g in ir.get('governance', {}).get('modules', ())
            }
            for mod in ir.get('modules', ()):
                own = mod.get('ownership') or {}
                m_paths = [p for b in ('owned', 'entangledDrift') for u in own.get(b, ()) for p in u.get('paths', ())]
                if gov_levels.get(mod['id']) == 'L0':
                    protected.extend(m_paths)
                else:
                    controlled.extend(m_paths)

    baseline = record_branch_slot_baseline(
        ws,
        branch=git_state['branch'],
        head_commit=git_state['headCommit'],
        model_binding=model_binding,
        controlled_paths=controlled,
        protected_paths=protected,
    )
    sync_state = evaluate_git_and_workspace_sync(ws)
    return {'status': 'synced', 'baseline': baseline, 'gitSync': sync_state}


class BlueprintHub:
    """管理单工作区动态状态聚合、SSE 订阅者广播以及蓝图快照/实时事件增量监听的核心协调器。"""

    def __init__(self, workspace_root: Path | str, *, poll_interval: float = 0.4, session_opener=None) -> None:
        self.workspace = Path(workspace_root).resolve()
        self.csrf_token = secrets.token_hex(24)
        self.poll_interval = max(0.08, float(poll_interval))
        self.session_opener = session_opener
        capture_host_session_credentials(self.workspace)

        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue] = set()
        self._stop_event = threading.Event()
        self._monitor_thread: threading.Thread | None = None

        payload, bp_info = load_current_blueprint_payload(self.workspace)
        self._last_ir: dict = payload['ir']
        self._last_snapshot_dir: str | None = bp_info.get('snapshotDir') if bp_info else None
        self._last_diff: dict | None = None
        existing_events = read_live_events(self.workspace)
        self._last_event_seq: int = existing_events[-1]['seq'] if existing_events else 0
        self._last_workpack_sig: tuple = workpack_watch_signature(self.workspace)

        self.git_watcher = GitWorkspaceWatcher(
            self.workspace,
            interval_sec=self.poll_interval,
            on_event=self._on_watcher_event,
        )

    def _on_watcher_event(self, ev: dict) -> None:
        self.broadcast(ev['type'], ev['payload'])
        # 若切换至已有缓存快照的分支，同步检查并广播目标分支对应的蓝图快照
        self.check_updates()

    def broadcast(self, event_type: str, payload: dict) -> None:
        msg = {'type': event_type, 'payload': payload}
        with self._lock:
            dead: list[queue.Queue] = []
            for q in self._subscribers:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subscribers.discard(q)

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=128)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def get_state_bundle(self) -> dict:
        payload, bp_info = load_current_blueprint_payload(self.workspace)
        git_sync = evaluate_git_and_workspace_sync(self.workspace)
        creds = load_host_session_credentials(self.workspace)
        return {
            'workspace': str(self.workspace),
            'payload': payload,
            'blueprint': bp_info,
            'gitSync': git_sync,
            'intents': list_intents(self.workspace),
            'workpacks': list_workpacks(self.workspace, include_attachment_data=True),
            'workpackAdapter': adapter_status(self.workspace),
            'sddConfig': sdd_config(self.workspace),
            'recentEvents': read_live_events(self.workspace, limit=50),
            'blueprintDiff': self._last_diff,
            'capabilities': {
                'mode': 'live',
                'canLaunchConversation': bool(creds and creds.get('lsAddress') and creds.get('csrfToken')),
                'hostKind': creds.get('hostKind') if creds else 'generic',
            },
        }

    def check_updates(self) -> None:
        """检查 `live-events.jsonl` 新增事件与最新蓝图快照切换，实时向 SSE 客户端推送。"""
        # 1) 增量运行事件流
        new_events = read_live_events(self.workspace, since_seq=self._last_event_seq)
        for ev in new_events:
            self._last_event_seq = max(self._last_event_seq, int(ev.get('seq', 0)))
            ev_type = ev.get('type', 'agent.progress')
            if ev_type in ('intent.created', 'intent.running', 'intent.completed', 'intent.blocked'):
                iid = ev.get('intentId')
                intent_obj = None
                if iid:
                    try:
                        intent_obj = load_intent(self.workspace, iid)
                    except IntentError:
                        intent_obj = None
                self.broadcast('intent.updated', {'event': ev, 'intent': intent_obj, 'intents': list_intents(self.workspace)})
            self.broadcast('agent.progress', ev)

        # 2) 检查蓝图快照是否更新（例如后台 Agent 生成了新快照，或分支热切换到了另一个槽位）
        payload, bp_info = load_current_blueprint_payload(self.workspace)
        cur_snap = bp_info.get('snapshotDir') if bp_info else None
        if cur_snap and cur_snap != self._last_snapshot_dir:
            new_ir = payload['ir']
            diff = None
            if self._last_ir and self._last_ir.get('model', {}).get('modelId') != 'uninitialized-bootstrap':
                try:
                    ensure_module_scripts_on_path('understanding-model', 'document-expression')
                    from document_expression_api import blueprint_diff
                    diff = blueprint_diff(self._last_ir, new_ir)
                except Exception:
                    diff = None
            self._last_ir = new_ir
            self._last_snapshot_dir = cur_snap
            if diff is not None:
                self._last_diff = diff
            self.broadcast(
                'snapshot.updated',
                {
                    'payload': payload,
                    'blueprint': bp_info,
                    'blueprintDiff': self._last_diff,
                },
            )

        # 3) 检查工作包注册表、各工作包文档与运行回执指纹是否更新
        cur_wp_sig = workpack_watch_signature(self.workspace)
        if cur_wp_sig != self._last_workpack_sig:
            self._last_workpack_sig = cur_wp_sig
            self.broadcast(
                'workpack.updated',
                {
                    'workpacks': list_workpacks(self.workspace, include_attachment_data=True),
                    'workpackAdapter': adapter_status(self.workspace),
                    'sddConfig': sdd_config(self.workspace),
                },
            )

    def start_background_monitors(self) -> None:
        self.git_watcher.start()
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            while not self._stop_event.wait(self.poll_interval):
                try:
                    self.git_watcher.poll_once()
                    self.check_updates()
                except Exception:  # pragma: no cover
                    continue

        self._monitor_thread = threading.Thread(target=_loop, name='bw-hub-monitor', daemon=True)
        self._monitor_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self.git_watcher.stop()
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=2.0)
        self._monitor_thread = None
        # 向阻塞中的 SSE 连接投递哨兵使其立即干净退出
        with self._lock:
            for q in list(self._subscribers):
                try:
                    q.put_nowait(None)
                except queue.Full:
                    pass
            self._subscribers.clear()


class _BlueprintRequestHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    @property
    def hub(self) -> BlueprintHub:
        return self.server.hub  # type: ignore[attr-defined]

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _allowed_loopback_host(self) -> bool:
        host_hdr = (self.headers.get('Host') or '').strip().lower()
        if not host_hdr:
            return False
        port = self.server.server_port
        return host_hdr in {f'127.0.0.1:{port}', f'localhost:{port}', '127.0.0.1', 'localhost'}

    def _verify_csrf_and_origin(self) -> str | None:
        if not self._allowed_loopback_host():
            return '拒绝非本机回环 Host 访问（防范 DNS Rebinding）'
        origin = (self.headers.get('Origin') or '').strip().lower()
        port = self.server.server_port
        if origin and origin not in {f'http://127.0.0.1:{port}', f'http://localhost:{port}'}:
            return f'拒绝跨源请求 Origin: {origin}'
        token = (self.headers.get('X-BW-CSRF-Token') or '').strip()
        if not token or not hmac.compare_digest(token, self.hub.csrf_token):
            return '缺少或无效的 X-BW-CSRF-Token'
        return None

    def _send_json(self, status: int, data: dict) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get('Content-Length') or '0')
        if length <= 0:
            return {}
        if length > 16 * 1024 * 1024:
            raise ValueError('请求体超过 16 MiB 上限')
        raw = self.rfile.read(length)
        parsed = json.loads(raw.decode('utf-8'))
        if not isinstance(parsed, dict):
            raise ValueError('JSON 请求体必须为对象')
        return parsed

    def do_GET(self) -> None:  # noqa: N802
        if not self._allowed_loopback_host():
            self._send_json(HTTPStatus.FORBIDDEN, {'error': '仅允许 127.0.0.1 / localhost 访问'})
            return

        path = self.path.split('?', 1)[0]
        if path == '/api/health':
            self._send_json(HTTPStatus.OK, {'ok': True, 'pid': os.getpid(), 'workspace': str(self.hub.workspace)})
            return

        if path in ('/', '/index.html'):
            bundle = self.hub.get_state_bundle()
            html_bytes = render_live_index_html(bundle, self.hub.csrf_token)
            self.send_response(HTTPStatus.OK)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(html_bytes)))
            self.end_headers()
            self.wfile.write(html_bytes)
            return

        if path == '/api/state':
            self._send_json(HTTPStatus.OK, self.hub.get_state_bundle())
            return

        if path == '/api/workpacks/config':
            self._send_json(
                HTTPStatus.OK,
                {
                    'status': 'ok',
                    'sddConfig': sdd_config(self.hub.workspace),
                    'workpackAdapter': adapter_status(self.hub.workspace),
                },
            )
            return

        if path == '/api/events':
            self.send_response(HTTPStatus.OK)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'keep-alive')
            self.end_headers()

            q = self.hub.subscribe()
            try:
                init_msg = json.dumps({'workspace': str(self.hub.workspace), 'gitSync': evaluate_git_and_workspace_sync(self.hub.workspace)}, ensure_ascii=False)
                self.wfile.write(f'event: connected\ndata: {init_msg}\n\n'.encode('utf-8'))
                self.wfile.flush()
                while not self.hub._stop_event.is_set():
                    try:
                        item = q.get(timeout=2.0)
                    except queue.Empty:
                        self.wfile.write(b': keepalive\n\n')
                        self.wfile.flush()
                        continue
                    if item is None:
                        break
                    ev_name = item['type']
                    ev_data = json.dumps(item['payload'], ensure_ascii=False)
                    self.wfile.write(f'event: {ev_name}\ndata: {ev_data}\n\n'.encode('utf-8'))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                self.hub.unsubscribe(q)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {'error': f'未知接口路径: {path}'})

    def do_POST(self) -> None:  # noqa: N802
        sec_err = self._verify_csrf_and_origin()
        if sec_err is not None:
            self._send_json(HTTPStatus.FORBIDDEN, {'error': sec_err})
            return

        path = self.path.split('?', 1)[0]
        try:
            body = self._read_json_body()
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {'error': str(exc)})
            return

        try:
            if path == '/api/decisions':
                decisions = body.get('decisions')
                if not isinstance(decisions, list) or not decisions:
                    self._send_json(HTTPStatus.BAD_REQUEST, {'error': 'decisions 必须为非空数组'})
                    return
                res = _apply_decisions_to_blueprint(self.hub.workspace, decisions)
                self.hub.check_updates()
                self._send_json(HTTPStatus.OK, {'status': 'ok', 'result': res, 'state': self.hub.get_state_bundle()})
                return

            if path == '/api/intents':
                git_sync = evaluate_git_and_workspace_sync(self.hub.workspace)
                kind = str(body.get('kind') or '')
                if git_sync['freezeActions'] and kind in ('approve-and-harden', 'implement-solutions'):
                    self._send_json(
                        HTTPStatus.CONFLICT,
                        {'error': f"当前分支处于异动保护冻结状态（{git_sync['mode']}）：{git_sync['message']}", 'gitSync': git_sync},
                    )
                    return
                intent = create_intent(
                    self.hub.workspace,
                    kind=kind,
                    title=str(body.get('title') or ''),
                    target_modules=body.get('targetModules'),
                    payload=body.get('payload'),
                    allowed_paths=body.get('allowedPaths'),
                    protected_paths=body.get('protectedPaths'),
                )
                applied = None
                if body.get('autoApply'):
                    applied = apply_intent(self.hub.workspace, intent['intentId'])
                    intent = applied['intent']
                launched = None
                if body.get('launchSession'):
                    launched = launch_host_conversation_for_intent(
                        self.hub.workspace,
                        intent,
                        opener=self.hub.session_opener,
                    )
                self.hub.check_updates()
                self._send_json(
                    HTTPStatus.CREATED,
                    {'status': 'created', 'intent': intent, 'applied': applied, 'launchedSession': launched},
                )
                return

            if path.startswith('/api/intents/') and path.endswith('/launch'):
                parts = path.strip('/').split('/')
                intent_id = parts[2] if len(parts) == 4 else ''
                intent = load_intent(self.hub.workspace, intent_id)
                launched = launch_host_conversation_for_intent(
                    self.hub.workspace,
                    intent,
                    opener=self.hub.session_opener,
                )
                self._send_json(HTTPStatus.OK, {'status': 'ok', 'intentId': intent_id, **launched})
                return

            if path == '/api/rationale/launch':
                raw_mods = body.get('moduleIds')
                if raw_mods is not None and not isinstance(raw_mods, list):
                    self._send_json(HTTPStatus.BAD_REQUEST, {'error': 'moduleIds 必须为字符串数组'})
                    return
                clean_mods = [str(m).strip() for m in (raw_mods or ()) if str(m).strip()]
                launched = launch_host_conversation_for_rationale(
                    self.hub.workspace,
                    clean_mods,
                    opener=self.hub.session_opener,
                )
                self._send_json(HTTPStatus.OK, {'status': 'ok', 'moduleIds': clean_mods, **launched})
                return

            if path == '/api/workpacks':
                wp = create_workpack(
                    self.hub.workspace,
                    title=str(body.get('title') or ''),
                    kind=str(body.get('kind') or ''),
                    name=body.get('name'),
                    origin=body.get('origin') if isinstance(body.get('origin'), dict) else None,
                    impact_module_ids=body.get('impactModuleIds') if isinstance(body.get('impactModuleIds'), list) else None,
                    adapter=body.get('adapter'),
                    fix_mode=body.get('fixMode'),
                    pain_point=body.get('painPoint'),
                    attachments=body.get('attachments') if isinstance(body.get('attachments'), list) else None,
                    blocked_by=body.get('blockedBy') if isinstance(body.get('blockedBy'), list) else None,
                    supersedes=body.get('supersedes') if isinstance(body.get('supersedes'), list) else None,
                    archive_superseded=bool(body.get('archiveSuperseded')),
                )
                self.hub.check_updates()
                rich_wp = get_workpack(self.hub.workspace, wp['name'], include_attachment_data=True)
                self._send_json(
                    HTTPStatus.CREATED,
                    {
                        'status': 'created',
                        'workpack': rich_wp,
                        'workpacks': list_workpacks(self.hub.workspace, include_attachment_data=True),
                    },
                )
                return

            if path == '/api/workpacks/config':
                res = update_sdd_config(
                    self.hub.workspace,
                    adapter=body.get('adapter') if isinstance(body.get('adapter'), str) else None,
                    root=body.get('root') if isinstance(body.get('root'), str) else None,
                    auto_sync_openspec=body.get('autoSyncOpenspec') if isinstance(body.get('autoSyncOpenspec'), bool) else None,
                    sync_openspec=bool(body.get('syncOpenspec')),
                    sync_guidance=bool(body.get('syncGuidance')),
                    role_models=body.get('roleModels') if isinstance(body.get('roleModels'), dict) else None,
                    source='ui',
                )
                self.hub.check_updates()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        **res,
                        'workpacks': list_workpacks(self.hub.workspace, include_attachment_data=True),
                    },
                )
                return

            if path.startswith('/api/workpacks/'):
                parts = path.strip('/').split('/')
                if len(parts) == 4 and parts[:2] == ['api', 'workpacks']:
                    wp_name = urllib.parse.unquote(parts[2])
                    action = parts[3]
                    if action == 'confirm':
                        wp = confirm_gate(
                            self.hub.workspace,
                            wp_name,
                            str(body.get('gate') or ''),
                            by=body.get('by'),
                        )
                        self.hub.check_updates()
                        rich_wp = get_workpack(self.hub.workspace, wp['name'], include_attachment_data=True)
                        self._send_json(HTTPStatus.OK, {'status': 'ok', 'workpack': rich_wp})
                        return
                    if action == 'context':
                        wp = update_workpack_context(
                            self.hub.workspace,
                            wp_name,
                            pain_point=body.get('painPoint') if 'painPoint' in body else None,
                            attachments=body.get('attachments') if isinstance(body.get('attachments'), list) else None,
                            blocked_by=body.get('blockedBy') if isinstance(body.get('blockedBy'), list) else None,
                        )
                        self.hub.check_updates()
                        rich_wp = get_workpack(self.hub.workspace, wp['name'], include_attachment_data=True)
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                'status': 'ok',
                                'workpack': rich_wp,
                                'workpacks': list_workpacks(self.hub.workspace, include_attachment_data=True),
                            },
                        )
                        return
                    if action == 'archive':
                        archived = archive_workpack(
                            self.hub.workspace,
                            wp_name,
                            resolution=str(body.get('resolution') or ''),
                            superseded_by=body.get('supersededBy'),
                            reason=body.get('reason'),
                            by=body.get('by'),
                        )
                        self.hub.check_updates()
                        rich_wp = get_workpack(self.hub.workspace, archived['name'], include_attachment_data=True)
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                'status': 'archived',
                                'workpack': rich_wp,
                                'workpacks': list_workpacks(self.hub.workspace, include_attachment_data=True),
                                'terminatedIntent': bool(archived.get('terminatedIntent')),
                                'hasDirtyWorkspace': bool(archived.get('hasDirtyWorkspace')),
                            },
                        )
                        return
                    if action == 'launch':
                        wp = get_workpack(self.hub.workspace, wp_name)
                        launched = launch_host_conversation_for_workpack(
                            self.hub.workspace,
                            wp,
                            opener=self.hub.session_opener,
                        )
                        self._send_json(HTTPStatus.OK, {'status': 'ok', 'name': wp['name'], **launched})
                        return

            if path == '/api/sync-branch':
                res = sync_current_branch_slot(self.hub.workspace)
                self.hub.broadcast('git.changed', res['gitSync'])
                self.hub.check_updates()
                self._send_json(HTTPStatus.OK, {**res, 'state': self.hub.get_state_bundle()})
                return

            if path == '/api/export-html':
                out = body.get('outputPath')
                exported = export_offline_html(self.hub.workspace, output_path=out)
                self._send_json(HTTPStatus.OK, exported)
                return

        except WorkpackError as exc:
            status_map = {
                'not-found': HTTPStatus.NOT_FOUND,
                'conflict': HTTPStatus.CONFLICT,
                'precondition': HTTPStatus.CONFLICT,
                'adapter': HTTPStatus.CONFLICT,
            }
            http_status = status_map.get(exc.code, HTTPStatus.BAD_REQUEST)
            self._send_json(http_status, {'error': str(exc), **exc.details})
            return
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {'error': str(exc)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {'error': f'未知接口路径: {path}'})


class _LoopbackThreadingHTTPServer(ThreadingHTTPServer):
    """本机回环专用 HTTPServer：跳过 `HTTPServer.server_bind` 中的 `socket.getfqdn` 反向 DNS 查询，避免云端 macOS Runner 阻塞超时。"""

    daemon_threads = True

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host or '127.0.0.1')
        self.server_port = int(port)


_LOOPBACK_HTTP_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class BlueprintLiveServer:
    """封装 `ThreadingHTTPServer` 与运行时元数据生命周期的本地守护服务实例。"""

    def __init__(
        self,
        workspace_root: Path | str,
        *,
        host: str = '127.0.0.1',
        port: int = 0,
        poll_interval: float = 0.4,
        session_opener=None,
    ) -> None:
        if host not in ('127.0.0.1', 'localhost'):
            raise ServerError('安全约束：蓝图动态守护服务仅允许绑定本机回环地址 127.0.0.1 / localhost')
        self.workspace = Path(workspace_root).resolve()
        self.hub = BlueprintHub(self.workspace, poll_interval=poll_interval, session_opener=session_opener)
        self.httpd = _LoopbackThreadingHTTPServer((host, int(port)), _BlueprintRequestHandler)
        self.httpd.hub = self.hub  # type: ignore[attr-defined]
        self.host = '127.0.0.1'
        self.port = int(self.httpd.server_port)
        self.url = f'http://{self.host}:{self.port}'
        self._serve_thread: threading.Thread | None = None

    def server_metadata(self) -> dict:
        return {
            'pid': os.getpid(),
            'host': self.host,
            'port': self.port,
            'url': self.url,
            'csrfToken': self.hub.csrf_token,
            'workspace': str(self.workspace),
            'startedAt': _utc_now(),
        }

    def _write_runtime_metadata(self) -> dict:
        meta = self.server_metadata()
        _write_private_json(server_info_path(self.workspace), meta)
        return meta

    def _remove_runtime_metadata(self) -> None:
        info_file = server_info_path(self.workspace)
        existing = _read_json(info_file)
        if existing and existing.get('pid') == os.getpid() and existing.get('port') == self.port:
            try:
                info_file.unlink()
            except OSError:
                pass

    def start_in_thread(self) -> dict:
        self.hub.start_background_monitors()
        meta = self._write_runtime_metadata()
        self._serve_thread = threading.Thread(target=self.httpd.serve_forever, name='bw-http-server', daemon=True)
        self._serve_thread.start()
        return meta

    def serve_forever(self) -> None:
        self.hub.start_background_monitors()
        self._write_runtime_metadata()
        try:
            self.httpd.serve_forever()
        finally:
            self.stop()

    def stop(self) -> None:
        self.hub.stop()
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        try:
            self.httpd.server_close()
        except Exception:
            pass
        if self._serve_thread is not None and self._serve_thread.is_alive():
            self._serve_thread.join(timeout=2.0)
        self._serve_thread = None
        self._remove_runtime_metadata()

    def open_socketpair_connection(self) -> socket.socket:
        """为禁外连网络沙箱环境提供直接接入同一 `ThreadingHTTPServer` 请求处理器的内存套接字通道。"""
        client_sock, server_sock = socket.socketpair()
        t = threading.Thread(
            target=self.httpd.process_request_thread,
            args=(server_sock, ('127.0.0.1', 0)),
            daemon=True,
        )
        t.start()
        return client_sock

    def __enter__(self) -> BlueprintLiveServer:
        self.start_in_thread()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()


def probe_running_server(workspace_root: Path | str) -> dict | None:
    """探测目标工作区是否已有存活的 `bw serve` 实例；若进程已退出或不可达则自动清理陈旧 `server.json`。"""
    ws = Path(workspace_root).resolve()
    info_file = server_info_path(ws)
    meta = _read_json(info_file)
    if not meta:
        return None
    pid = meta.get('pid')
    port = meta.get('port')
    if not isinstance(pid, int) or not isinstance(port, int):
        return None
    try:
        os.kill(pid, 0)
    except OSError:
        try:
            info_file.unlink()
        except OSError:
            pass
        return None

    health_url = f'http://127.0.0.1:{port}/api/health'
    try:
        req = urllib.request.Request(health_url, headers={'Host': f'127.0.0.1:{port}'}, method='GET')
        with _LOOPBACK_HTTP_OPENER.open(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data.get('ok') and Path(data.get('workspace', '')).resolve() == ws:
                return meta
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, PermissionError) and Path(meta.get('workspace', '')).resolve() == ws:
            return meta
    except PermissionError:
        if Path(meta.get('workspace', '')).resolve() == ws:
            return meta
    except (OSError, ValueError):
        pass
    return None


def stop_running_server(workspace_root: Path | str) -> dict:
    """安全终止目标工作区正在运行的后台 `bw serve` 守护进程。"""
    import signal

    ws = Path(workspace_root).resolve()
    meta = probe_running_server(ws)
    if meta is None:
        return {'status': 'not-running', 'workspace': str(ws)}
    pid = int(meta['pid'])
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    for _ in range(20):
        try:
            os.kill(pid, 0)
            time.sleep(0.05)
        except OSError:
            break
    info_file = server_info_path(ws)
    if info_file.is_file():
        try:
            info_file.unlink()
        except OSError:
            pass
    return {'status': 'stopped', 'pid': pid, 'workspace': str(ws)}


def ensure_daemon_server(workspace_root: Path | str, *, port: int = 0) -> dict:
    """幂等确保目标工作区拥有存活的后台 `bw serve` 守护实例：已存活直接复用，未运行则拉起子进程并等待就绪。"""
    ws = Path(workspace_root).resolve()
    capture_host_session_credentials(ws)
    existing = probe_running_server(ws)
    if existing is not None:
        public_meta = {k: v for k, v in existing.items() if k != 'csrfToken'}
        return {'status': 'running', 'reused': True, **public_meta}

    log_dir = runtime_dir(ws)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / 'server.log'
    cmd = [
        sys.executable,
        '-m',
        'boundwright',
        'serve',
        '--workspace',
        str(ws),
        '--port',
        str(port),
        '--foreground',
    ]
    pkg_parent = str(Path(__file__).resolve().parents[1])
    child_env = dict(os.environ)
    existing_py_path = child_env.get('PYTHONPATH', '')
    child_env['PYTHONPATH'] = (
        f'{pkg_parent}{os.pathsep}{existing_py_path}' if existing_py_path else pkg_parent
    )
    with open(log_path, 'ab') as log_stream:
        proc = subprocess.Popen(
            cmd,
            cwd=ws,
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=log_stream,
            stderr=log_stream,
            start_new_session=True,
        )

    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        if proc.poll() is not None and probe_running_server(ws) is None:
            break
        ready = probe_running_server(ws)
        if ready is not None:
            public_meta = {k: v for k, v in ready.items() if k != 'csrfToken'}
            return {'status': 'running', 'reused': False, **public_meta}
        time.sleep(0.08)

    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            proc.kill()
    log_tail = ''
    try:
        if log_path.is_file():
            log_tail = log_path.read_text(encoding='utf-8', errors='replace')[-600:].strip()
    except OSError:
        log_tail = ''
    detail = f'；日志摘要: {log_tail}' if log_tail else ''
    raise ServerError(f'后台启动 bw serve 超时，请检查日志: {log_path}{detail}')
