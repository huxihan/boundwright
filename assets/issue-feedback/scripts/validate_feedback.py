#!/usr/bin/env python3
"""开源脱敏诊断反馈契约（feedback-v1 / aek-repro-v1 / consent-v1）严格白名单校验器。

100% Python 3 标准库实现；拒绝未知字段、非匿名业务标识符、路径遍历片段与非标准 JSON 常量（NaN/Infinity）。
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys

CONTRACT_VERSION = '1.0'
REPRO_SCHEMA = 'aek-repro-v1'
TOOL_VERSION = '1.0.0'
TOOL_VERSION_MAJOR = '1'

CONSENT_MODES = ('off', 'preview-confirm', 'auto-submit')
FAULT_CATEGORIES = (
    'uncaught-runtime-exception',
    'contract-self-check-failure',
    'layout-geometry-collision',
    'sandbox-io-incompatibility',
)
ERROR_CODES = (
    'AEK_INTERNAL_EXCEPTION',
    'AEK_CONTRACT_SELF_CHECK',
    'AEK_LAYOUT_COLLISION',
    'AEK_SANDBOX_IO',
)
ALLOWED_OS = ('Darwin', 'Linux', 'Windows', 'POSIX', 'Unknown')
MACHINE_KINDS = ('entity-lifecycle', 'coordination-protocol')
STATE_KINDS = ('initial', 'normal', 'compound', 'final', 'terminal')
TRANSITION_KINDS = ('allowed', 'forbidden')
DIAGNOSTIC_STATUSES = ('VERIFIED', 'PLAN', 'DRIFT', 'GAP')
INVARIANT_KINDS = ('required-guard', 'unreachable-state', 'forbidden-state')

FINGERPRINT_RE = re.compile(r'^aek-fault:[0-9a-f]{12}$')
ANON_ID_RE = re.compile(r'^(M|S|E|G|I)[1-9]\d*$')
MODULE_ID_RE = re.compile(r'^M[1-9]\d*$')
STATE_ID_RE = re.compile(r'^S[1-9]\d*$')
EVENT_ID_RE = re.compile(r'^E[1-9]\d*$')
GUARD_ID_RE = re.compile(r'^G[1-9]\d*$')
INVARIANT_ID_RE = re.compile(r'^I[1-9]\d*$')

AEK_REL_PATH_RE = re.compile(
    r'^(?:assets|ui/inspector)/[A-Za-z0-9_./-]+\.(?:py|ts|tsx|js|mjs|cjs|html)$'
)
SAFE_FUNC_RE = re.compile(r'^[A-Za-z_<][A-Za-z0-9_.<>]{0,80}$')
SAFE_EXC_TYPE_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,60}$')
SAFE_OPERATOR_RE = re.compile(r'^[A-Za-z0-9_.-]{1,80}$')
PYTHON_VER_RE = re.compile(r'^\d+\.\d+$')
NODE_MAJOR_RE = re.compile(r'^v?\d+$')
SEMVER_RE = re.compile(r'^\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?$')
SHORT_COMMIT_RE = re.compile(r'^[0-9a-f]{7,12}$')
TERMS_VER_RE = re.compile(r'^\d+\.\d+$')
HEX64_RE = re.compile(r'^[0-9a-f]{64}$')
REPO_SLUG_RE = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')


class FeedbackContractError(ValueError):
    """契约白名单结构或匿名标识符校验失败。"""


def _is_strict_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def loads_strict_json(raw: str):
    """严格解析 JSON，禁止 NaN / Infinity / -Infinity 非标准常量。"""
    def _reject_constant(token: str):
        raise FeedbackContractError(f'禁止非标准 JSON 数值常量: {token}')

    try:
        return json.loads(raw, parse_constant=_reject_constant)
    except FeedbackContractError:
        raise
    except ValueError as exc:
        raise FeedbackContractError(f'JSON 解析失败: {exc}') from exc


def compute_fault_fingerprint(
    tool_version_major: str,
    aek_rel_file: str,
    func_name: str,
    exc_type: str,
    error_code: str,
) -> str:
    """对 (tool_version_major, aek_rel_file, func_name, exc_type, error_code) 计算规范化 SHA-256 前 12 位指纹。"""
    canonical = json.dumps(
        [
            str(tool_version_major).strip(),
            str(aek_rel_file).strip(),
            str(func_name).strip(),
            str(exc_type).strip(),
            str(error_code).strip(),
        ],
        ensure_ascii=False,
        separators=(',', ':'),
    ).encode('utf-8')
    return 'aek-fault:' + hashlib.sha256(canonical).hexdigest()[:12]


def _check_exact_keys(obj, expected_keys: set, path: str, errors: list) -> bool:
    if not isinstance(obj, dict):
        errors.append(f'{path}: 必须为 JSON 对象')
        return False
    actual = set(obj.keys())
    missing = sorted(expected_keys - actual)
    extra = sorted(actual - expected_keys)
    if missing:
        errors.append(f'{path}: 缺少必填字段 {", ".join(missing)}')
    if extra:
        errors.append(f'{path}: 存在未授权字段 {", ".join(extra)}')
    return not missing and not extra


def is_safe_aek_rel_path(value) -> bool:
    if not isinstance(value, str) or not AEK_REL_PATH_RE.match(value):
        return False
    if '//' in value or '\\' in value:
        return False
    parts = PurePosixPath(value).parts
    return bool(parts) and '..' not in parts and '.' not in parts


def validate_consent_record(record) -> list[str]:
    errors: list[str] = []
    expected = {
        'contractVersion',
        'mode',
        'explicitlyAgreed',
        'termsVersion',
        'termsSha256',
        'consentedAt',
        'updatedAt',
        'targetRepo',
    }
    if not _check_exact_keys(record, expected, 'consent', errors):
        return errors

    if record['contractVersion'] != CONTRACT_VERSION:
        errors.append(f"consent.contractVersion: 仅支持 {CONTRACT_VERSION!r}")
    if record['mode'] not in CONSENT_MODES:
        errors.append(f"consent.mode: 非法模式 {record['mode']!r}")
    if not isinstance(record['explicitlyAgreed'], bool):
        errors.append('consent.explicitlyAgreed: 必须为布尔值')
    if record['mode'] != 'off' and record['explicitlyAgreed'] is not True:
        errors.append('consent: 启用上报模式时 explicitlyAgreed 必须为 true')

    tv = record['termsVersion']
    if tv is not None and (not isinstance(tv, str) or not TERMS_VER_RE.match(tv)):
        errors.append('consent.termsVersion: 必须为 <major>.<minor> 字符串或 null')
    if record['mode'] != 'off' and tv is None:
        errors.append('consent.termsVersion: 启用上报模式时不得为 null')

    tsha = record['termsSha256']
    if tsha is not None and (not isinstance(tsha, str) or not HEX64_RE.match(tsha)):
        errors.append('consent.termsSha256: 必须为 64 位小写 hex 或 null')
    if record['mode'] != 'off' and tsha is None:
        errors.append('consent.termsSha256: 启用上报模式时不得为 null')

    if record['consentedAt'] is not None and (not isinstance(record['consentedAt'], str) or not record['consentedAt'].strip()):
        errors.append('consent.consentedAt: 必须为非空时间戳字符串或 null')
    if record['mode'] != 'off' and record['consentedAt'] is None:
        errors.append('consent.consentedAt: 启用上报模式时不得为 null')

    if not isinstance(record['updatedAt'], str) or not record['updatedAt'].strip():
        errors.append('consent.updatedAt: 必须为非空时间戳字符串')
    if not isinstance(record['targetRepo'], str) or not REPO_SLUG_RE.match(record['targetRepo']):
        errors.append('consent.targetRepo: 必须为 <owner>/<repo> 格式')
    return errors


def _validate_topology(topology, errors: list[str]) -> None:
    if not _check_exact_keys(topology, {'modules', 'stateMachines', 'metrics'}, 'topology', errors):
        return

    modules = topology['modules']
    machines = topology['stateMachines']
    metrics = topology['metrics']
    if not isinstance(modules, list):
        errors.append('topology.modules: 必须为数组')
        return
    if not isinstance(machines, list):
        errors.append('topology.stateMachines: 必须为数组')
        return

    metric_keys = {
        'moduleCount',
        'stateCount',
        'eventCount',
        'transitionCount',
        'guardCount',
        'invariantCount',
        'maxNestingDepth',
    }
    if not _check_exact_keys(metrics, metric_keys, 'topology.metrics', errors):
        return
    for mk in sorted(metric_keys):
        if not _is_strict_int(metrics[mk]) or metrics[mk] < 0:
            errors.append(f'topology.metrics.{mk}: 必须为非负整数')

    mod_ids: set[str] = set()
    for idx, mod in enumerate(modules):
        p = f'topology.modules[{idx}]'
        if not _check_exact_keys(mod, {'id'}, p, errors):
            continue
        mid = mod['id']
        if not isinstance(mid, str) or not MODULE_ID_RE.match(mid) or not ANON_ID_RE.match(mid):
            errors.append(f'{p}.id: 必须匹配匿名模块正则 ^M[1-9]\\d*$，实际为 {mid!r}')
        elif mid in mod_ids:
            errors.append(f'{p}.id: 重复的模块 ID {mid}')
        else:
            mod_ids.add(mid)

    total_states = 0
    total_events = 0
    total_transitions = 0
    total_guards = 0
    total_invariants = 0
    max_depth = 0

    for m_idx, sm in enumerate(machines):
        mp = f'topology.stateMachines[{m_idx}]'
        sm_keys = {'moduleIds', 'kind', 'states', 'events', 'guards', 'transitions', 'invariants'}
        if not _check_exact_keys(sm, sm_keys, mp, errors):
            continue
        if sm['kind'] not in MACHINE_KINDS:
            errors.append(f"{mp}.kind: 非法状态机类型 {sm['kind']!r}")
        if not isinstance(sm['moduleIds'], list) or not sm['moduleIds']:
            errors.append(f'{mp}.moduleIds: 必须为非空数组')
        else:
            for mid in sm['moduleIds']:
                if not isinstance(mid, str) or mid not in mod_ids:
                    errors.append(f'{mp}.moduleIds: 引用了未声明的匿名模块 {mid!r}')

        if not all(isinstance(sm[k], list) for k in ('states', 'events', 'guards', 'transitions', 'invariants')):
            errors.append(f'{mp}: states/events/guards/transitions/invariants 均须为数组')
            continue

        state_map: dict[str, dict] = {}
        for s_idx, st in enumerate(sm['states']):
            sp = f'{mp}.states[{s_idx}]'
            if not _check_exact_keys(st, {'id', 'parentStateId', 'kind'}, sp, errors):
                continue
            sid = st['id']
            if not isinstance(sid, str) or not STATE_ID_RE.match(sid) or not ANON_ID_RE.match(sid):
                errors.append(f'{sp}.id: 必须匹配匿名状态正则 ^S[1-9]\\d*$，实际为 {sid!r}')
            elif sid in state_map:
                errors.append(f'{sp}.id: 重复的状态 ID {sid}')
            else:
                state_map[sid] = st
            if st['kind'] not in STATE_KINDS:
                errors.append(f"{sp}.kind: 非法状态类型 {st['kind']!r}")
            pid = st['parentStateId']
            if pid is not None and (not isinstance(pid, str) or not STATE_ID_RE.match(pid)):
                errors.append(f'{sp}.parentStateId: 必须为 null 或匿名状态 ID，实际为 {pid!r}')

        for sid, st in state_map.items():
            pid = st['parentStateId']
            depth = 0
            seen = {sid}
            while pid is not None:
                if pid not in state_map:
                    errors.append(f'{mp}.states({sid}): parentStateId {pid!r} 不存在')
                    break
                if pid in seen:
                    errors.append(f'{mp}.states({sid}): parentStateId 存在环路')
                    break
                seen.add(pid)
                depth += 1
                pid = state_map[pid]['parentStateId']
            if depth > max_depth:
                max_depth = depth

        event_ids: set[str] = set()
        for e_idx, ev in enumerate(sm['events']):
            ep = f'{mp}.events[{e_idx}]'
            if not _check_exact_keys(ev, {'id'}, ep, errors):
                continue
            eid = ev['id']
            if not isinstance(eid, str) or not EVENT_ID_RE.match(eid) or not ANON_ID_RE.match(eid):
                errors.append(f'{ep}.id: 必须匹配匿名事件正则 ^E[1-9]\\d*$，实际为 {eid!r}')
            elif eid in event_ids:
                errors.append(f'{ep}.id: 重复的事件 ID {eid}')
            else:
                event_ids.add(eid)

        guard_ids: set[str] = set()
        for g_idx, gd in enumerate(sm['guards']):
            gp = f'{mp}.guards[{g_idx}]'
            if not _check_exact_keys(gd, {'id'}, gp, errors):
                continue
            gid = gd['id']
            if not isinstance(gid, str) or not GUARD_ID_RE.match(gid) or not ANON_ID_RE.match(gid):
                errors.append(f'{gp}.id: 必须匹配匿名守卫正则 ^G[1-9]\\d*$，实际为 {gid!r}')
            elif gid in guard_ids:
                errors.append(f'{gp}.id: 重复的守卫 ID {gid}')
            else:
                guard_ids.add(gid)

        for t_idx, tr in enumerate(sm['transitions']):
            tp = f'{mp}.transitions[{t_idx}]'
            tr_keys = {'fromStateId', 'toStateId', 'eventId', 'kind', 'diagnosticStatus', 'guardIds'}
            if not _check_exact_keys(tr, tr_keys, tp, errors):
                continue
            if tr['fromStateId'] not in state_map:
                errors.append(f"{tp}.fromStateId: 未声明的匿名状态 {tr['fromStateId']!r}")
            if tr['toStateId'] is not None and tr['toStateId'] not in state_map:
                errors.append(f"{tp}.toStateId: 未声明的匿名状态 {tr['toStateId']!r}")
            if tr['eventId'] is not None and tr['eventId'] not in event_ids:
                errors.append(f"{tp}.eventId: 未声明的匿名事件 {tr['eventId']!r}")
            if tr['kind'] not in TRANSITION_KINDS:
                errors.append(f"{tp}.kind: 非法迁移类型 {tr['kind']!r}")
            if tr['diagnosticStatus'] is not None and tr['diagnosticStatus'] not in DIAGNOSTIC_STATUSES:
                errors.append(f"{tp}.diagnosticStatus: 非法四态枚举 {tr['diagnosticStatus']!r}")
            if not isinstance(tr['guardIds'], list):
                errors.append(f'{tp}.guardIds: 必须为数组')
            else:
                for gid in tr['guardIds']:
                    if gid not in guard_ids:
                        errors.append(f'{tp}.guardIds: 未声明的匿名守卫 {gid!r}')

        inv_ids: set[str] = set()
        for i_idx, inv in enumerate(sm['invariants']):
            ip = f'{mp}.invariants[{i_idx}]'
            inv_keys = {'id', 'kind', 'targetStateId', 'requiredGuardIds'}
            if not _check_exact_keys(inv, inv_keys, ip, errors):
                continue
            iid = inv['id']
            if not isinstance(iid, str) or not INVARIANT_ID_RE.match(iid) or not ANON_ID_RE.match(iid):
                errors.append(f'{ip}.id: 必须匹配匿名不变量正则 ^I[1-9]\\d*$，实际为 {iid!r}')
            elif iid in inv_ids:
                errors.append(f'{ip}.id: 重复的不变量 ID {iid}')
            else:
                inv_ids.add(iid)
            if inv['kind'] not in INVARIANT_KINDS:
                errors.append(f"{ip}.kind: 非法不变量类型 {inv['kind']!r}")
            if inv['targetStateId'] is not None and inv['targetStateId'] not in state_map:
                errors.append(f"{ip}.targetStateId: 未声明的匿名状态 {inv['targetStateId']!r}")
            if not isinstance(inv['requiredGuardIds'], list):
                errors.append(f'{ip}.requiredGuardIds: 必须为数组')
            else:
                for gid in inv['requiredGuardIds']:
                    if gid not in guard_ids:
                        errors.append(f'{ip}.requiredGuardIds: 未声明的匿名守卫 {gid!r}')

        total_states += len(state_map)
        total_events += len(event_ids)
        total_transitions += len(sm['transitions'])
        total_guards += len(guard_ids)
        total_invariants += len(inv_ids)

    expected_metrics = {
        'moduleCount': len(mod_ids),
        'stateCount': total_states,
        'eventCount': total_events,
        'transitionCount': total_transitions,
        'guardCount': total_guards,
        'invariantCount': total_invariants,
        'maxNestingDepth': max_depth,
    }
    for k, exp_val in expected_metrics.items():
        if _is_strict_int(metrics.get(k)) and metrics[k] != exp_val:
            errors.append(f'topology.metrics.{k}: 统计值 {metrics[k]} 与实际拓扑计数 {exp_val} 不一致')


def validate_repro_bundle(bundle, *, verify_fingerprint: bool = True) -> list[str]:
    """严格白名单校验 aek-repro-v1 匿名最小拓扑复现包。返回错误列表（空列表表示通过）。"""
    errors: list[str] = []
    top_keys = {'schema', 'contractVersion', 'fingerprint', 'fault', 'environment', 'topology'}
    if not _check_exact_keys(bundle, top_keys, 'repro', errors):
        return errors

    if bundle['schema'] != REPRO_SCHEMA:
        errors.append(f"repro.schema: 必须为 {REPRO_SCHEMA!r}，实际为 {bundle['schema']!r}")
    if bundle['contractVersion'] != CONTRACT_VERSION:
        errors.append(f"repro.contractVersion: 必须为 {CONTRACT_VERSION!r}，实际为 {bundle['contractVersion']!r}")

    fp = bundle['fingerprint']
    if not isinstance(fp, str) or not FINGERPRINT_RE.match(fp):
        errors.append(f'repro.fingerprint: 必须匹配 ^aek-fault:[0-9a-f]{{12}}$，实际为 {fp!r}')

    fault = bundle['fault']
    fault_keys = {'category', 'errorCode', 'entryRelPath', 'entryFunc', 'exceptionType', 'operator', 'frames'}
    if _check_exact_keys(fault, fault_keys, 'repro.fault', errors):
        if fault['category'] not in FAULT_CATEGORIES:
            errors.append(f"repro.fault.category: 非法故障类别 {fault['category']!r}")
        if fault['errorCode'] not in ERROR_CODES:
            errors.append(f"repro.fault.errorCode: 非法错误码 {fault['errorCode']!r}")
        if not is_safe_aek_rel_path(fault['entryRelPath']):
            errors.append(f"repro.fault.entryRelPath: 必须为安全工具内部相对路径，实际为 {fault['entryRelPath']!r}")
        if not isinstance(fault['entryFunc'], str) or not SAFE_FUNC_RE.match(fault['entryFunc']):
            errors.append(f"repro.fault.entryFunc: 非法函数标识符 {fault['entryFunc']!r}")
        if not isinstance(fault['exceptionType'], str) or not SAFE_EXC_TYPE_RE.match(fault['exceptionType']):
            errors.append(f"repro.fault.exceptionType: 非法异常类型名 {fault['exceptionType']!r}")
        if fault['operator'] is not None and (
            not isinstance(fault['operator'], str) or not SAFE_OPERATOR_RE.match(fault['operator'])
        ):
            errors.append(f"repro.fault.operator: 非法算子名 {fault['operator']!r}")
        if not isinstance(fault['frames'], list) or not fault['frames']:
            errors.append('repro.fault.frames: 必须为非空内部栈帧数组')
        else:
            for idx, frame in enumerate(fault['frames']):
                fp_path = f'repro.fault.frames[{idx}]'
                if not _check_exact_keys(frame, {'relPath', 'line', 'func'}, fp_path, errors):
                    continue
                if not is_safe_aek_rel_path(frame['relPath']):
                    errors.append(f"{fp_path}.relPath: 非法或越界栈帧路径 {frame['relPath']!r}")
                if not _is_strict_int(frame['line']) or frame['line'] < 1 or frame['line'] > 1_000_000:
                    errors.append(f"{fp_path}.line: 行号必须为正整数，实际为 {frame['line']!r}")
                if not isinstance(frame['func'], str) or not SAFE_FUNC_RE.match(frame['func']):
                    errors.append(f"{fp_path}.func: 非法栈帧函数名 {frame['func']!r}")

    env = bundle['environment']
    env_keys = {'os', 'pythonVersion', 'nodeMajor', 'toolVersion', 'toolCommit'}
    if _check_exact_keys(env, env_keys, 'repro.environment', errors):
        if env['os'] not in ALLOWED_OS:
            errors.append(f"repro.environment.os: 非法操作系统枚举 {env['os']!r}")
        if not isinstance(env['pythonVersion'], str) or not PYTHON_VER_RE.match(env['pythonVersion']):
            errors.append(f"repro.environment.pythonVersion: 必须为主次版本号如 '3.12'，实际为 {env['pythonVersion']!r}")
        if env['nodeMajor'] is not None and (
            not isinstance(env['nodeMajor'], str) or not NODE_MAJOR_RE.match(env['nodeMajor'])
        ):
            errors.append(f"repro.environment.nodeMajor: 非法 Node 主版本号 {env['nodeMajor']!r}")
        if not isinstance(env['toolVersion'], str) or not SEMVER_RE.match(env['toolVersion']):
            errors.append(f"repro.environment.toolVersion: 非法工具版本号 {env['toolVersion']!r}")
        if env['toolCommit'] is not None and (
            not isinstance(env['toolCommit'], str) or not SHORT_COMMIT_RE.match(env['toolCommit'])
        ):
            errors.append(f"repro.environment.toolCommit: 必须为 null 或 7-12 位小写 hex，实际为 {env['toolCommit']!r}")

    _validate_topology(bundle['topology'], errors)

    if verify_fingerprint and not errors:
        tool_major = env['toolVersion'].split('.', 1)[0]
        expected_fp = compute_fault_fingerprint(
            tool_major,
            fault['entryRelPath'],
            fault['entryFunc'],
            fault['exceptionType'],
            fault['errorCode'],
        )
        if fp != expected_fp:
            errors.append(f'repro.fingerprint: 指纹 {fp} 与五元组重算结果 {expected_fp} 不匹配')

    return errors


def require_valid_repro(bundle, *, verify_fingerprint: bool = True) -> dict:
    errors = validate_repro_bundle(bundle, verify_fingerprint=verify_fingerprint)
    if errors:
        raise FeedbackContractError('; '.join(errors))
    return bundle


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', help='待校验的 JSON 文件路径')
    parser.add_argument(
        '--kind',
        choices=('repro', 'consent'),
        default='repro',
        help='契约对象种类（默认 repro 即 aek-repro-v1）',
    )
    parser.add_argument(
        '--skip-fingerprint-match',
        action='store_true',
        help='仅校验指纹格式，不强制核对五元组重算一致性',
    )
    args = parser.parse_args(argv)
    target = Path(args.file)
    try:
        raw = target.read_text(encoding='utf-8')
        data = loads_strict_json(raw)
    except (OSError, FeedbackContractError) as exc:
        print(json.dumps({'valid': False, 'errors': [str(exc)]}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    if args.kind == 'consent':
        errors = validate_consent_record(data)
    else:
        errors = validate_repro_bundle(data, verify_fingerprint=not args.skip_fingerprint_match)

    if errors:
        print(json.dumps({'valid': False, 'errors': errors}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    print(json.dumps({'valid': True, 'kind': args.kind, 'file': str(target)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
