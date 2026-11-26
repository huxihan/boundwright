#!/usr/bin/env python3
"""零大模型参与的双阶段确定性物理脱敏器与反向敏感词元硬熔断门禁（feedback_scrubber.py）。

100% Python 3 标准库实现：
- 阶段 A（纯白名单构造）：
  1) 仅提取归属本工具 assets/ 或 ui/inspector/ 的相对路径栈帧（relPath, line, func），彻底丢弃 str(exc) 自由文本消息；
  2) 仅采集最小宿主环境版本摘要（OS 类别、Python 主次版本、可选 Node 主版本、AEK 版本）；
  3) 将关联模型 / statechart-ir / 状态机切片按确定性遍历顺序单向重映射为 M1..Mn / S1..Sn / E1..En / G1..Gn / I1..In，
     剥离一切 name、summary、statement、paths、evidenceRefs 等业务语义字段。
- 阶段 B（二次反向词元扫描与硬熔断）：
  1) 汇总目标业务仓库文件树词元、当前机器 HOME 用户名、OS 登录名、主机名、Git 远端特征、原始业务模型标识符及常见密钥/高熵凭据特征；
  2) 内置编程语言保留字与本工具公开术语白名单（避免目标仓含 state/model/error 目录时误熔断）；
  3) 对待发 Issue 标题与 Markdown 正文逐词/逐模式扫描，一旦检出 1 处私有词元或凭据残留，立即抛出 ScrubbingBreachError 硬熔断阻断外发。
"""
import argparse
import getpass
import json
import math
import os
from pathlib import Path, PurePosixPath
import platform
import re
import socket
import sys

THIS_DIR = Path(__file__).resolve().parent
DEFAULT_AEK_ROOT = THIS_DIR.parents[2]
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from fault_classifier import CLASSIFICATION_INTERNAL, classify_exception, classify_outcome  # noqa: E402
from validate_feedback import (  # noqa: E402
    ALLOWED_OS,
    ANON_ID_RE,
    CONTRACT_VERSION,
    DIAGNOSTIC_STATUSES,
    INVARIANT_KINDS,
    MACHINE_KINDS,
    REPRO_SCHEMA,
    SAFE_EXC_TYPE_RE,
    SAFE_FUNC_RE,
    SAFE_OPERATOR_RE,
    TOOL_VERSION,
    TOOL_VERSION_MAJOR,
    TRANSITION_KINDS,
    compute_fault_fingerprint,
    is_safe_aek_rel_path,
    require_valid_repro,
)

# 语言保留字、标准异常名与本工具自身固定契约术语白名单（防止目标仓同名通用目录误触发熔断）
_BASE_STANDARD_TERMS = {
    # 布尔/空值/基础类型与通用编程保留字
    'true', 'false', 'null', 'none', 'int', 'str', 'bool', 'float', 'list', 'dict', 'set', 'tuple',
    'class', 'def', 'return', 'import', 'from', 'in', 'to', 'by', 'on', 'or', 'and', 'not',
    'async', 'await', 'function', 'const', 'let', 'var',
    'type', 'interface', 'enum', 'struct', 'package', 'public', 'private', 'internal', 'static',
    # 标准异常类名
    'exception', 'baseexception', 'keyerror', 'indexerror', 'typeerror', 'valueerror',
    'zerodivisionerror', 'assertionerror', 'attributeerror', 'runtimeerror', 'recursionerror',
    'arithmeticerror', 'lookuperror', 'nameerror', 'unboundlocalerror', 'permissionerror',
    'oserror', 'ioerror', 'filenotfounderror', 'eoferror', 'unicodeerror', 'unicodedecodeerror',
    'contractselfcheckerror', 'layoutgeometrycollisionerror',
    # 宿主系统与运行时枚举
    'darwin', 'linux', 'windows', 'posix', 'unknown', 'python', 'pythonversion', 'nodemajor', 'os',
    'node', 'major', 'version', 'tool', 'commit',
    # 本工具自身契约 Schema 字段、子词、有限枚举与报告固定模板英文词汇
    'boundwright', 'bw', 'aek', 'repro', 'schema', 'contract', 'contractversion', 'toolversion', 'toolcommit',
    'fingerprint', 'fault', 'category', 'error', 'errors', 'errorcode', 'code',
    'entry', 'entryrelpath', 'entryfunc', 'rel', 'path', 'paths', 'relpath', 'line', 'func', 'frames', 'stack',
    'exceptiontype', 'operator', 'environment', 'topology', 'metrics',
    'module', 'modules', 'moduleid', 'moduleids', 'modulecount',
    'state', 'states', 'machine', 'machines', 'statemachine', 'statemachines', 'statecount',
    'parent', 'parentstateid', 'fromstateid', 'tostateid', 'target', 'targetstateid',
    'event', 'events', 'eventid', 'eventcount',
    'guard', 'guards', 'guardid', 'guardids', 'guardcount', 'guardrefs',
    'required', 'requiredguard', 'requiredguardids', 'requiredguardrefs',
    'invariant', 'invariants', 'invariantcount',
    'transition', 'transitions', 'transitioncount',
    'max', 'nesting', 'depth', 'maxdepth', 'maxnestingdepth', 'count', 'id', 'ids', 'ref', 'refs',
    'kind', 'status', 'diagnostic', 'diagnosticstatus',
    'initial', 'normal', 'compound', 'final', 'terminal', 'allowed', 'forbidden',
    'verified', 'plan', 'drift', 'gap',
    'entity', 'lifecycle', 'coordination', 'protocol',
    'unreachable', 'uncaught', 'runtime', 'self', 'check', 'failure',
    'layout', 'geometry', 'collision', 'sandbox', 'incompatibility',
    'sanitized', 'report', 'summary', 'minimal', 'reproduction', 'anonymous',
    'name', 'purpose', 'description', 'statement', 'codemapping', 'conformance', 'evidencerefs',
    'json', 'html', 'py', 'ts', 'tsx', 'js', 'mjs', 'cjs',
    # 通用工程顶层目录词（不含任何私有业务含义）
    'src', 'lib', 'app', 'apps', 'pkg', 'cmd', 'bin', 'out', 'dist', 'build',
    'test', 'tests', 'spec', 'specs', 'doc', 'docs', 'config', 'configs',
    'assets', 'scripts', 'contracts', 'templates', 'references', 'examples', 'ui', 'inspector',
    'index', 'main', 'init', 'common', 'core', 'utils', 'helper', 'helpers',
}
STANDARD_TERM_ALLOWLIST = frozenset(t.lower() for t in _BASE_STANDARD_TERMS)

SECRET_AND_PATH_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ('github-token', re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b|\bgithub_pat_[A-Za-z0-9_]{16,}\b')),
    ('api-secret-prefix', re.compile(r'\bsk-(?:proj-)?[A-Za-z0-9_-]{16,}\b|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{28,}\b|\bxox[baprs]-[A-Za-z0-9-]{16,}\b')),
    ('private-key-pem', re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----')),
    ('jwt-token', re.compile(r'\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b')),
    ('credential-kv', re.compile(r'(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|client[_-]?secret)\s*[:=]\s*["\']?[^\s"\']{6,}')),
    ('unix-private-path', re.compile(r'(?<![A-Za-z0-9])/(?:Users|home|root|private|var/folders|Volumes|opt|etc)/[^\s`"\')]+')),
    ('windows-abs-path', re.compile(r'\b[A-Za-z]:\\[^\s`"\')]+')),
    ('remote-url-or-git', re.compile(r'\b(?:https?|ssh|git)://[^\s`"\')]+|\bgit@[A-Za-z0-9._-]+:[^\s`"\')]+')),
    ('email-address', re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b')),
    ('cjk-business-text', re.compile(r'[\u4e00-\u9fff]{1,}')),
)

TOKEN_SPLIT_RE = re.compile(r'[^A-Za-z0-9]+')
CAMEL_BOUNDARY_RE = re.compile(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])')
CJK_RUN_RE = re.compile(r'[\u4e00-\u9fff]{2,}')
CANDIDATE_HIGH_ENTROPY_RE = re.compile(r'\b[A-Za-z0-9+/=_-]{24,}\b')

IGNORED_SCAN_DIRS = frozenset({
    '.git', 'node_modules', '__pycache__', '.boundwright', '.aek', '.venv', 'venv', 'dist', 'build', '.pytest_cache', '.mypy_cache'
})


class ScrubbingBreachError(RuntimeError):
    """阶段 B 二次反向扫描检出私有词元、主机身份或敏感凭据残留时抛出的硬熔断异常。"""

    def __init__(self, breaches: list[dict]):
        self.breaches = list(breaches)
        summary = ', '.join(f"{b['kind']}({b['masked']})" for b in self.breaches[:5])
        super().__init__(f'二次反向扫描触发安全硬熔断（共 {len(self.breaches)} 处敏感残留）: {summary}')


def _mask_token(raw: str) -> str:
    s = str(raw)
    if len(s) <= 4:
        return '***'
    return f'{s[:2]}***{s[-1:]}'


def _shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    length = len(text)
    counts: dict[str, int] = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    return -sum((cnt / length) * math.log2(cnt / length) for cnt in counts.values())


def _is_high_entropy_secret(token: str) -> bool:
    if len(token) < 24:
        return False
    # 24 位及以上纯十六进制摘要/密钥一律视为高熵敏感串（合法指纹仅 12 位 hex）
    if re.fullmatch(r'[0-9a-fA-F]{24,}', token):
        return True
    has_upper = any(c.isupper() for c in token)
    has_lower = any(c.islower() for c in token)
    has_digit = any(c.isdigit() for c in token)
    classes = int(has_upper) + int(has_lower) + int(has_digit)
    if classes >= 2 and _shannon_entropy(token) >= 3.85:
        return True
    return False


def _build_aek_own_vocabulary(aek_root: Path) -> set[str]:
    """提取本工具自身公开脚本路径词元，避免本工具栈帧函数/文件名被外部同名文件反向误伤。"""
    vocab = set(STANDARD_TERM_ALLOWLIST)
    for sub in ('assets', 'ui/inspector'):
        base = aek_root / sub
        if not base.is_dir():
            continue
        for p in base.rglob('*'):
            if '__pycache__' in p.parts or 'node_modules' in p.parts:
                continue
            for tok in _split_identifier_tokens(p.stem) + _split_identifier_tokens(p.name):
                vocab.add(tok.lower())
    return vocab


def _split_identifier_tokens(raw: str) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    for chunk in TOKEN_SPLIT_RE.split(raw):
        if not chunk:
            continue
        out.append(chunk)
        parts = CAMEL_BOUNDARY_RE.split(chunk)
        if len(parts) > 1:
            out.extend(p for p in parts if p)
    return out


def collect_host_environment(
    *,
    node_major: str | None = None,
    tool_version: str = TOOL_VERSION,
    tool_commit: str | None = None,
    os_override: str | None = None,
    python_version_override: str | None = None,
) -> dict:
    """采集最小宿主环境摘要（严禁读取主机名、内核构建号或环境变量全文）。"""
    sys_name = os_override if os_override is not None else platform.system()
    if sys_name not in ALLOWED_OS:
        sys_name = 'POSIX' if os.name == 'posix' else 'Unknown'
    py_ver = (
        python_version_override
        if python_version_override is not None
        else f'{sys.version_info.major}.{sys.version_info.minor}'
    )
    clean_node = None
    if node_major is not None:
        m = re.match(r'^v?(\d+)', str(node_major).strip())
        if m:
            clean_node = f'v{m.group(1)}'
    clean_commit = None
    if tool_commit is not None and re.fullmatch(r'[0-9a-f]{7,12}', str(tool_commit).strip()):
        clean_commit = str(tool_commit).strip()

    return {
        'os': sys_name,
        'pythonVersion': py_ver,
        'nodeMajor': clean_node,
        'toolVersion': tool_version,
        'toolCommit': clean_commit,
    }


def _collect_strings_recursive(obj, out: set[str]) -> None:
    if isinstance(obj, str):
        if obj.strip():
            out.add(obj.strip())
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k not in STANDARD_TERM_ALLOWLIST:
                out.add(k)
            _collect_strings_recursive(v, out)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _collect_strings_recursive(item, out)


def _normalize_state_kind(raw_kind: str | None) -> str:
    if raw_kind == 'terminal':
        return 'final'
    if raw_kind in ('initial', 'normal', 'compound', 'final'):
        return raw_kind
    return 'normal'


def _normalize_transition_diag(tr: dict) -> str | None:
    if tr.get('entry') or tr.get('kind') == 'forbidden':
        return None
    diag = tr.get('diagnosticStatus')
    if diag in DIAGNOSTIC_STATUSES:
        return diag
    conf = tr.get('conformance')
    if isinstance(conf, dict) and conf.get('status') not in (None, 'conforms'):
        return 'DRIFT'
    if tr.get('unknownRefs') or (tr.get('kind') == 'allowed' and tr.get('toStateId') is None):
        return 'GAP'
    return None


def _strip_ref_version(ref_str: str) -> str:
    return ref_str.split('@', 1)[0] if isinstance(ref_str, str) else str(ref_str)


def remap_topology_slice(model_or_slice: dict | None) -> tuple[dict, set[str]]:
    """将模型 / statechart-ir / 单个状态机单向重映射为 M1/S1/E1/G1/I1 纯匿名拓扑，并返回剥离的原始私有词集合。"""
    private_strings: set[str] = set()
    if not isinstance(model_or_slice, dict) or not model_or_slice:
        empty_topo = {
            'modules': [],
            'stateMachines': [],
            'metrics': {
                'moduleCount': 0,
                'stateCount': 0,
                'eventCount': 0,
                'transitionCount': 0,
                'guardCount': 0,
                'invariantCount': 0,
                'maxNestingDepth': 0,
            },
        }
        return empty_topo, private_strings

    _collect_strings_recursive(model_or_slice, private_strings)

    if 'stateMachines' in model_or_slice and isinstance(model_or_slice['stateMachines'], list):
        raw_machines = list(model_or_slice['stateMachines'])
        raw_modules = list(model_or_slice.get('modules') or ())
    elif 'states' in model_or_slice and 'transitions' in model_or_slice:
        raw_machines = [model_or_slice]
        raw_modules = [{'id': mid} for mid in (model_or_slice.get('moduleIds') or ['default-mod'])]
    else:
        raw_machines = []
        raw_modules = list(model_or_slice.get('modules') or ())

    mod_map: dict[str, str] = {}

    def _map_mod(orig_mid: str) -> str:
        key = _strip_ref_version(str(orig_mid))
        if key not in mod_map:
            mod_map[key] = f'M{len(mod_map) + 1}'
        return mod_map[key]

    for m in raw_modules:
        if isinstance(m, dict) and m.get('id'):
            _map_mod(m['id'])
    for sm in raw_machines:
        if isinstance(sm, dict):
            for mid in (sm.get('moduleIds') or ()):
                _map_mod(mid)

    state_counter = 0
    event_counter = 0
    guard_counter = 0
    inv_counter = 0
    max_depth = 0
    anon_machines: list[dict] = []

    for sm in raw_machines:
        if not isinstance(sm, dict):
            continue
        sm_mod_ids = [_map_mod(mid) for mid in (sm.get('moduleIds') or ())]
        if not sm_mod_ids:
            sm_mod_ids = [_map_mod('implicit-module')]
        # 去重保序
        sm_mod_ids = list(dict.fromkeys(sm_mod_ids))
        sm_kind = sm.get('kind') if sm.get('kind') in MACHINE_KINDS else 'entity-lifecycle'

        state_map: dict[str, str] = {}
        raw_states = [s for s in (sm.get('states') or ()) if isinstance(s, dict) and s.get('id')]
        for st in raw_states:
            orig_sid = str(st['id'])
            if orig_sid not in state_map:
                state_counter += 1
                state_map[orig_sid] = f'S{state_counter}'

        anon_states: list[dict] = []
        parent_lookup: dict[str, str | None] = {}
        for st in raw_states:
            orig_sid = str(st['id'])
            anon_sid = state_map[orig_sid]
            orig_parent = st.get('parentStateId')
            anon_parent = state_map.get(str(orig_parent)) if orig_parent is not None else None
            parent_lookup[anon_sid] = anon_parent
            anon_states.append({
                'id': anon_sid,
                'parentStateId': anon_parent,
                'kind': _normalize_state_kind(st.get('kind')),
            })

        for sid in parent_lookup:
            depth = 0
            cur = parent_lookup[sid]
            seen = {sid}
            while cur is not None and cur not in seen:
                seen.add(cur)
                depth += 1
                cur = parent_lookup.get(cur)
            if depth > max_depth:
                max_depth = depth

        event_map: dict[str, str] = {}
        anon_events: list[dict] = []
        for ev in (sm.get('events') or ()):
            orig_eid = ev.get('id') if isinstance(ev, dict) else ev
            if not orig_eid:
                continue
            orig_eid_s = str(orig_eid)
            if orig_eid_s not in event_map:
                event_counter += 1
                anon_eid = f'E{event_counter}'
                event_map[orig_eid_s] = anon_eid
                anon_events.append({'id': anon_eid})

        guard_map: dict[str, str] = {}
        anon_guards: list[dict] = []

        def _map_guard(raw_g: str) -> str:
            g_key = _strip_ref_version(str(raw_g))
            if g_key not in guard_map:
                nonlocal guard_counter
                guard_counter += 1
                anon_gid = f'G{guard_counter}'
                guard_map[g_key] = anon_gid
                anon_guards.append({'id': anon_gid})
            return guard_map[g_key]

        anon_transitions: list[dict] = []
        for tr in (sm.get('transitions') or ()):
            if not isinstance(tr, dict):
                continue
            orig_from = str(tr.get('fromStateId') or '')
            if orig_from not in state_map:
                continue
            orig_to = tr.get('toStateId')
            anon_to = state_map.get(str(orig_to)) if orig_to is not None else None
            orig_ev = tr.get('eventId')
            anon_ev = None
            if orig_ev is not None:
                orig_ev_s = str(orig_ev)
                if orig_ev_s not in event_map:
                    event_counter += 1
                    anon_eid = f'E{event_counter}'
                    event_map[orig_ev_s] = anon_eid
                    anon_events.append({'id': anon_eid})
                anon_ev = event_map[orig_ev_s]

            raw_grefs = tr.get('guardRefs') or tr.get('guardIds') or ()
            g_ids = list(dict.fromkeys(_map_guard(g) for g in raw_grefs if g))
            tr_kind = tr.get('kind') if tr.get('kind') in TRANSITION_KINDS else 'allowed'
            anon_transitions.append({
                'fromStateId': state_map[orig_from],
                'toStateId': anon_to,
                'eventId': anon_ev,
                'kind': tr_kind,
                'diagnosticStatus': _normalize_transition_diag(tr),
                'guardIds': g_ids,
            })

        anon_invariants: list[dict] = []
        for inv in (sm.get('invariants') or ()):
            if not isinstance(inv, dict):
                continue
            inv_counter += 1
            anon_iid = f'I{inv_counter}'
            inv_kind = inv.get('kind') if inv.get('kind') in INVARIANT_KINDS else 'required-guard'
            orig_tgt = inv.get('targetStateId')
            anon_tgt = state_map.get(str(orig_tgt)) if orig_tgt is not None else None
            req_guards = inv.get('requiredGuardRefs') or inv.get('requiredGuardIds') or ()
            anon_req_guards = list(dict.fromkeys(_map_guard(g) for g in req_guards if g))
            anon_invariants.append({
                'id': anon_iid,
                'kind': inv_kind,
                'targetStateId': anon_tgt,
                'requiredGuardIds': anon_req_guards,
            })

        anon_machines.append({
            'moduleIds': sm_mod_ids,
            'kind': sm_kind,
            'states': anon_states,
            'events': anon_events,
            'guards': anon_guards,
            'transitions': anon_transitions,
            'invariants': anon_invariants,
        })

    anon_modules = [{'id': mid} for mid in mod_map.values()]
    topology = {
        'modules': anon_modules,
        'stateMachines': anon_machines,
        'metrics': {
            'moduleCount': len(anon_modules),
            'stateCount': sum(len(m['states']) for m in anon_machines),
            'eventCount': sum(len(m['events']) for m in anon_machines),
            'transitionCount': sum(len(m['transitions']) for m in anon_machines),
            'guardCount': sum(len(m['guards']) for m in anon_machines),
            'invariantCount': sum(len(m['invariants']) for m in anon_machines),
            'maxNestingDepth': max_depth,
        },
    }
    return topology, private_strings


def _sanitize_func_name(raw_func: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9_.<>]', '_', str(raw_func or '<module>'))
    if not SAFE_FUNC_RE.match(cleaned):
        return 'anonymous_frame'
    return cleaned[:80]


def _sanitize_exc_type(raw_exc: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9_]', '', str(raw_exc or 'RuntimeError'))
    if not SAFE_EXC_TYPE_RE.match(cleaned):
        return 'RuntimeError'
    return cleaned[:60]


def build_stage_a_payload(
    classified_fault: dict,
    *,
    model_slice: dict | None = None,
    environment: dict | None = None,
) -> tuple[dict, set[str]]:
    """阶段 A：纯白名单构造 aek-repro-v1 载荷，物理剥离 str(exc)、外部栈帧与全部业务文本。"""
    if classified_fault.get('classification') != CLASSIFICATION_INTERNAL or not classified_fault.get('reportable'):
        raise ValueError('非工具内部可上报故障（USER_OR_DOMAIN_OUTCOME），禁止构造外发反馈载荷')

    raw_frames = classified_fault.get('frames') or []
    clean_frames: list[dict] = []
    for f in raw_frames:
        rel = f.get('relPath')
        if is_safe_aek_rel_path(rel):
            line_no = int(f.get('line') or 1)
            clean_frames.append({
                'relPath': rel,
                'line': max(1, min(line_no, 1_000_000)),
                'func': _sanitize_func_name(f.get('func', '<module>')),
            })

    entry_rel = classified_fault.get('entryRelPath')
    if not is_safe_aek_rel_path(entry_rel):
        if clean_frames:
            entry_rel = clean_frames[-1]['relPath']
        else:
            raise ValueError(f'故障入口路径不属于受控工具目录: {entry_rel!r}')

    entry_func = _sanitize_func_name(
        classified_fault.get('entryFunc') or (clean_frames[-1]['func'] if clean_frames else '<module>')
    )
    if not clean_frames:
        clean_frames = [{'relPath': entry_rel, 'line': 1, 'func': entry_func}]

    exc_type = _sanitize_exc_type(classified_fault.get('exceptionType') or 'RuntimeError')
    category = classified_fault['category']
    error_code = classified_fault['errorCode']
    raw_op = classified_fault.get('operator')
    operator = str(raw_op) if (raw_op is not None and SAFE_OPERATOR_RE.match(str(raw_op))) else None

    env_summary = environment if environment is not None else collect_host_environment()
    tool_major = str(env_summary.get('toolVersion', TOOL_VERSION)).split('.', 1)[0] or TOOL_VERSION_MAJOR
    fingerprint = compute_fault_fingerprint(tool_major, entry_rel, entry_func, exc_type, error_code)
    topology, model_private_terms = remap_topology_slice(model_slice)

    repro = {
        'schema': REPRO_SCHEMA,
        'contractVersion': CONTRACT_VERSION,
        'fingerprint': fingerprint,
        'fault': {
            'category': category,
            'errorCode': error_code,
            'entryRelPath': entry_rel,
            'entryFunc': entry_func,
            'exceptionType': exc_type,
            'operator': operator,
            'frames': clean_frames,
        },
        'environment': env_summary,
        'topology': topology,
    }
    require_valid_repro(repro)
    return repro, model_private_terms


def render_issue_markdown(repro: dict) -> tuple[str, str]:
    """基于已校验的 aek-repro-v1 对象渲染固定白名单模板的 GitHub Issue 标题与正文。"""
    require_valid_repro(repro)
    fp = repro['fingerprint']
    fault = repro['fault']
    env = repro['environment']
    metrics = repro['topology']['metrics']

    title = (
        f"[{fp}] {fault['category']}: "
        f"{fault['entryRelPath']}:{fault['entryFunc']} ({fault['exceptionType']})"
    )

    frame_lines = [
        f"- `{frame['relPath']}:{frame['line']}` in `{frame['func']}`"
        for frame in fault['frames']
    ]
    repro_json = json.dumps(repro, ensure_ascii=False, sort_keys=True, indent=2)

    body_lines = [
        '## AEK Sanitized Internal Fault Report',
        '',
        f"- **Fingerprint**: `{fp}`",
        f"- **Category**: `{fault['category']}`",
        f"- **Error Code**: `{fault['errorCode']}`",
        f"- **Entry**: `{fault['entryRelPath']}` (`{fault['entryFunc']}`)",
        f"- **Exception Type**: `{fault['exceptionType']}`",
        f"- **Environment**: `{env['os']}` / Python `{env['pythonVersion']}` / AEK `{env['toolVersion']}`",
        (
            '- **Topology Metrics**: '
            f"`modules={metrics['moduleCount']}, states={metrics['stateCount']}, "
            f"events={metrics['eventCount']}, transitions={metrics['transitionCount']}, "
            f"guards={metrics['guardCount']}, invariants={metrics['invariantCount']}, "
            f"maxDepth={metrics['maxNestingDepth']}`"
        ),
        '',
        '### Internal Stack Frames',
        '',
        *frame_lines,
        '',
        '### Anonymous Minimal Topology Reproduction',
        '',
        '```json aek-repro-v1',
        repro_json,
        '```',
        '',
    ]
    return title, '\n'.join(body_lines)


def collect_private_lexicon(
    *,
    target_workspace: Path | str | None = None,
    model_private_strings: set[str] | None = None,
    extra_sensitive_terms: set[str] | list[str] | None = None,
    aek_root: Path | None = None,
    env: dict | None = None,
    include_host_identity: bool = True,
) -> dict[str, set[str]]:
    """收集用于阶段 B 反向扫描的目标仓路径词元、主机用户名/主机名与业务原始标识符。"""
    root = (Path(aek_root) if aek_root is not None else DEFAULT_AEK_ROOT).resolve()
    allowlist = _build_aek_own_vocabulary(root)

    ascii_terms: set[str] = set()
    cjk_terms: set[str] = set()
    literal_phrases: set[str] = set()

    def _register_raw(raw: str) -> None:
        if not raw:
            return
        s = str(raw).strip()
        if not s or ANON_ID_RE.match(s):
            return
        for cjk in CJK_RUN_RE.findall(s):
            cjk_terms.add(cjk)
        for tok in _split_identifier_tokens(s):
            low = tok.lower()
            if len(low) >= 3 and not low.isdigit() and low not in allowlist and not ANON_ID_RE.match(tok):
                ascii_terms.add(low)

    # 1) 目标业务仓库文件树与 .git/config 远端信息
    if target_workspace is not None:
        ws = Path(target_workspace).resolve()
        if ws.exists() and ws != root:
            _register_raw(ws.name)
            for dirpath, dirnames, filenames in os.walk(ws):
                dirnames[:] = [d for d in dirnames if d not in IGNORED_SCAN_DIRS]
                for dname in dirnames:
                    _register_raw(dname)
                for fname in filenames:
                    stem = PurePosixPath(fname).stem
                    _register_raw(stem)
            git_cfg = ws / '.git/config'
            if git_cfg.is_file():
                try:
                    cfg_text = git_cfg.read_text(encoding='utf-8', errors='ignore')
                    for m in re.finditer(r'url\s*=\s*(\S+)', cfg_text):
                        url_val = m.group(1).strip()
                        literal_phrases.add(url_val)
                        _register_raw(url_val)
                except OSError:
                    pass

    # 2) 当前机器 HOME 用户名、登录账户与主机名
    if include_host_identity:
        active_env = os.environ if env is None else env
        candidates = [
            Path.home().name,
            active_env.get('USER'),
            active_env.get('USERNAME'),
            active_env.get('LOGNAME'),
        ]
        try:
            candidates.append(getpass.getuser())
        except Exception:
            pass
        for fn in (socket.gethostname, platform.node):
            try:
                host = fn()
                if host:
                    candidates.append(host)
                    candidates.append(host.split('.', 1)[0])
            except Exception:
                pass
        for item in candidates:
            if item and str(item).lower() not in ('localhost', 'local', 'root') and str(item).lower() not in allowlist:
                low = str(item).strip().lower()
                if len(low) >= 3:
                    ascii_terms.add(low)
            if item:
                _register_raw(str(item))

    # 3) 业务模型原始标识符与扩展敏感词
    for src_set in (model_private_strings or (), extra_sensitive_terms or ()):
        for item in src_set:
            _register_raw(str(item))

    return {
        'asciiTerms': ascii_terms,
        'cjkTerms': cjk_terms,
        'literalPhrases': literal_phrases,
    }


def scan_stage_b_leaks(
    title: str,
    body: str,
    *,
    lexicon: dict[str, set[str]] | None = None,
) -> list[dict]:
    """对待发标题与正文执行二次反向词元扫描及凭据/路径/高熵检测，返回全部违规项列表。"""
    combined = f'{title}\n{body}'
    breaches: list[dict] = []

    # 1) 固定正则特征（密钥前缀、私钥、JWT、绝对路径、URL、邮箱、中文残留）
    for kind, pattern in SECRET_AND_PATH_PATTERNS:
        for match in pattern.finditer(combined):
            hit = match.group(0)
            breaches.append({
                'kind': kind,
                'masked': _mask_token(hit),
            })

    # 2) 高熵 Base64 / Hex 密钥检测（排除 aek-fault:<12hex> 与路径斜杠外）
    without_fp = re.sub(r'\baek-fault:[0-9a-f]{12}\b', '', combined)
    for match in CANDIDATE_HIGH_ENTROPY_RE.finditer(without_fp):
        tok = match.group(0)
        if tok.lower() in STANDARD_TERM_ALLOWLIST:
            continue
        if _is_high_entropy_secret(tok):
            breaches.append({
                'kind': 'high-entropy-secret',
                'masked': _mask_token(tok),
            })

    # 3) 对照目标仓库路径词元表、机器用户名/主机名与模型原始业务词元逐词扫描
    if lexicon is not None:
        ascii_terms = lexicon.get('asciiTerms') or set()
        cjk_terms = lexicon.get('cjkTerms') or set()
        literal_phrases = lexicon.get('literalPhrases') or set()

        for phrase in sorted(literal_phrases):
            if phrase and phrase in combined:
                breaches.append({
                    'kind': 'private-literal-phrase',
                    'masked': _mask_token(phrase),
                })

        for cjk in sorted(cjk_terms):
            if cjk and cjk in combined:
                breaches.append({
                    'kind': 'private-cjk-term',
                    'masked': _mask_token(cjk),
                })

        if ascii_terms:
            seen_tokens: set[str] = set()
            for raw_tok in _split_identifier_tokens(combined):
                low = raw_tok.lower()
                if low in seen_tokens:
                    continue
                if ANON_ID_RE.match(raw_tok):
                    continue
                if low in ascii_terms:
                    seen_tokens.add(low)
                    breaches.append({
                        'kind': 'private-lexicon-token',
                        'masked': _mask_token(raw_tok),
                    })

    return breaches


def enforce_stage_b_gate(
    title: str,
    body: str,
    *,
    lexicon: dict[str, set[str]] | None = None,
) -> None:
    """一旦检出 >= 1 处敏感词元或凭据残留，立即触发 ScrubbingBreachError 硬熔断。"""
    breaches = scan_stage_b_leaks(title, body, lexicon=lexicon)
    if breaches:
        raise ScrubbingBreachError(breaches)


def scrub_fault_report(
    classified_fault: dict,
    *,
    model_slice: dict | None = None,
    target_workspace: Path | str | None = None,
    extra_sensitive_terms: set[str] | list[str] | None = None,
    environment: dict | None = None,
    aek_root: Path | None = None,
    env: dict | None = None,
) -> dict:
    """执行完整双阶段物理脱敏（阶段 A 白名单构造 + 阶段 B 反向词元硬熔断）。"""
    repro, model_private_terms = build_stage_a_payload(
        classified_fault,
        model_slice=model_slice,
        environment=environment,
    )
    title, body = render_issue_markdown(repro)
    lexicon = collect_private_lexicon(
        target_workspace=target_workspace,
        model_private_strings=model_private_terms,
        extra_sensitive_terms=extra_sensitive_terms,
        aek_root=aek_root,
        env=env,
    )
    enforce_stage_b_gate(title, body, lexicon=lexicon)
    return {
        'fingerprint': repro['fingerprint'],
        'title': title,
        'body': body,
        'repro': repro,
    }


def scrub_from_exception(
    exc: BaseException,
    tb=None,
    *,
    model_slice: dict | None = None,
    target_workspace: Path | str | None = None,
    extra_sensitive_terms: set[str] | list[str] | None = None,
    environment: dict | None = None,
    aek_root: Path | None = None,
    stage: str | None = None,
    operator: str | None = None,
    env: dict | None = None,
) -> dict | None:
    """从捕获异常一键执行分流 -> 阶段 A -> 阶段 B；若非工具内部故障则返回 None。"""
    classified = classify_exception(
        exc,
        tb=tb,
        aek_root=aek_root,
        stage=stage,
        operator=operator,
    )
    if not classified['reportable']:
        return None
    return scrub_fault_report(
        classified,
        model_slice=model_slice,
        target_workspace=target_workspace,
        extra_sensitive_terms=extra_sensitive_terms,
        environment=environment,
        aek_root=aek_root,
        env=env,
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='feedback_scrubber.py', description=__doc__)
    parser.add_argument('--fault', required=True, help='classified_fault JSON 文件路径')
    parser.add_argument('--model', help='可选的关联模型或状态机切片 JSON 文件路径')
    parser.add_argument('--workspace', help='可选的目标业务仓库根目录（用于阶段 B 路径词典构建）')
    args = parser.parse_args(argv)

    fault_obj = json.loads(Path(args.fault).read_text(encoding='utf-8'))
    if 'classification' not in fault_obj:
        fault_obj = classify_outcome(fault_obj)
    model_obj = json.loads(Path(args.model).read_text(encoding='utf-8')) if args.model else None
    try:
        result = scrub_fault_report(
            fault_obj,
            model_slice=model_obj,
            target_workspace=Path(args.workspace).resolve() if args.workspace else None,
        )
    except (ValueError, ScrubbingBreachError) as exc:
        print(json.dumps({'status': 'blocked', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    print(json.dumps({'status': 'scrubbed', **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
