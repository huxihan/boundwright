#!/usr/bin/env python3
"""基于稳定故障指纹的 gh 查重限流、双挡门控与离线优雅降级上报器（issue_reporter.py）。

100% Python 3 标准库实现：
- 默认 off / 条款过期 / BW_FEEDBACK_FORCE_OFF=1 时静默阻断外发，零网络调用、零磁盘副作用；
- 确定性故障指纹 bw-fault:<12hex> 与本地冷却缓存（.boundwright/feedback/reported-cache.json，默认冷却 7 天）；
- preview-confirm 模式下必须取得当次人工确认才允许调用远端提交，未确认或拒绝时零外发；
- 提交前通过可注入 gh 执行器调用 `gh auth status` 与 `gh issue list --state open --search ...` 精确查重，
  命中已有同指纹开放 Issue 时直接复用单号并更新冷却表，严禁重复刷屏开单；
- 宿主机未安装 gh、未登录或网络不可达时优雅降级落盘至 `.boundwright/feedback/outbox/fault-<12hex>.md`，主流程退出码保持 0。
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Callable

THIS_DIR = Path(__file__).resolve().parent
DEFAULT_BW_ROOT = THIS_DIR.parents[2]
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from consent_store import (  # noqa: E402
    CONSENT_REL_DIR,
    REQUIRED_TERMS_MAJOR,
    ConsentError,
    atomic_write_in_dir,
    encode_json,
    get_effective_consent,
    read_regular_file_in_dir,
    safe_feedback_dir,
    utc_now_iso,
)
from fault_classifier import CLASSIFICATION_INTERNAL, classify_exception, classify_outcome  # noqa: E402
from feedback_scrubber import ScrubbingBreachError, scrub_fault_report  # noqa: E402
from validate_feedback import (  # noqa: E402
    CONTRACT_VERSION,
    FeedbackContractError,
    compute_fault_fingerprint,
    loads_strict_json,
)

DEFAULT_COOLDOWN_SECONDS = 7 * 86400
REPORTED_CACHE_FILENAME = 'reported-cache.json'
OUTBOX_SUBDIR = 'outbox'
ISSUE_URL_RE = re.compile(r'https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/(\d+)')


def _default_gh_runner(argv: list[str]) -> dict:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=15)
        return {
            'returncode': proc.returncode,
            'stdout': proc.stdout or '',
            'stderr': proc.stderr or '',
        }
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return {
            'returncode': 127,
            'stdout': '',
            'stderr': str(exc),
        }


def _normalize_runner_result(res) -> dict:
    if isinstance(res, dict):
        return {
            'returncode': int(res.get('returncode', 1)),
            'stdout': str(res.get('stdout') or ''),
            'stderr': str(res.get('stderr') or ''),
        }
    return {
        'returncode': int(getattr(res, 'returncode', 1)),
        'stdout': str(getattr(res, 'stdout', '') or ''),
        'stderr': str(getattr(res, 'stderr', '') or ''),
    }


def _feedback_dir_for(workspace_root: Path, feedback_dir: Path | None = None) -> Path:
    return feedback_dir if feedback_dir is not None else (workspace_root / CONSENT_REL_DIR)


def load_reported_cache(workspace_root: Path, *, feedback_dir: Path | None = None) -> dict:
    fdir = _feedback_dir_for(workspace_root, feedback_dir)
    try:
        with safe_feedback_dir(workspace_root, fdir, create=False) as fd:
            raw = read_regular_file_in_dir(fd, REPORTED_CACHE_FILENAME)
    except (FileNotFoundError, ConsentError):
        return {'contractVersion': CONTRACT_VERSION, 'entries': {}}

    try:
        data = loads_strict_json(raw.decode('utf-8'))
        if isinstance(data, dict) and isinstance(data.get('entries'), dict):
            return data
    except (UnicodeDecodeError, FeedbackContractError):
        pass
    return {'contractVersion': CONTRACT_VERSION, 'entries': {}}


def save_reported_cache(workspace_root: Path, cache: dict, *, feedback_dir: Path | None = None) -> None:
    fdir = _feedback_dir_for(workspace_root, feedback_dir)
    payload = encode_json(cache)
    with safe_feedback_dir(workspace_root, fdir, create=True) as fd:
        atomic_write_in_dir(fd, REPORTED_CACHE_FILENAME, payload)


def check_local_cooldown(
    cache: dict,
    fingerprint: str,
    *,
    now_epoch: float,
    cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
) -> dict | None:
    entry = (cache.get('entries') or {}).get(fingerprint)
    if not isinstance(entry, dict):
        return None
    last_epoch = entry.get('lastReportedEpoch')
    if not isinstance(last_epoch, (int, float)):
        return None
    elapsed = now_epoch - float(last_epoch)
    if 0 <= elapsed < cooldown_seconds:
        return entry
    return None


def _record_cooldown_entry(
    workspace_root: Path,
    cache: dict,
    *,
    fingerprint: str,
    now_epoch: float,
    resolution: str,
    issue_number: int | None,
    issue_url: str | None,
    feedback_dir: Path | None = None,
) -> None:
    entries = dict(cache.get('entries') or {})
    entries[fingerprint] = {
        'fingerprint': fingerprint,
        'lastReportedEpoch': float(now_epoch),
        'lastReportedAt': datetime.fromtimestamp(now_epoch, tz=timezone.utc).isoformat(),
        'resolution': resolution,
        'issueNumber': issue_number,
        'issueUrl': issue_url,
    }
    save_reported_cache(
        workspace_root,
        {'contractVersion': CONTRACT_VERSION, 'entries': entries},
        feedback_dir=feedback_dir,
    )


def save_offline_outbox(
    workspace_root: Path,
    *,
    fingerprint: str,
    title: str,
    body: str,
    target_repo: str,
    fallback_reason: str,
    feedback_dir: Path | None = None,
) -> dict:
    """将已通过阶段 B 反向熔断门禁的脱敏报告安全写入本地 .boundwright/feedback/outbox/。"""
    hex12 = fingerprint.split(':', 1)[1]
    filename = f'fault-{hex12}.md'
    fdir = _feedback_dir_for(workspace_root, feedback_dir)
    outbox_dir = fdir / OUTBOX_SUBDIR

    doc = f'# {title}\n\n{body.rstrip()}\n'
    with safe_feedback_dir(workspace_root, outbox_dir, create=True) as fd:
        atomic_write_in_dir(fd, filename, doc.encode('utf-8'))

    outbox_file = outbox_dir / filename
    try:
        rel_outbox = outbox_file.relative_to(workspace_root).as_posix()
    except ValueError:
        rel_outbox = str(outbox_file)

    manual_cmd = (
        f'gh issue create --repo {target_repo} '
        f'--title "{title}" --body-file "{rel_outbox}"'
    )
    return {
        'status': 'saved-offline-outbox',
        'fingerprint': fingerprint,
        'title': title,
        'outboxPath': str(outbox_file),
        'outboxRelPath': rel_outbox,
        'fallbackReason': fallback_reason,
        'manualCommand': manual_cmd,
        'networkCalled': True,
    }


def report_fault(
    fault_or_exc,
    *,
    workspace_root: Path | str,
    tb=None,
    model_slice: dict | None = None,
    extra_sensitive_terms: set[str] | list[str] | None = None,
    environment: dict | None = None,
    bw_root: Path | None = None,
    stage: str | None = None,
    operator: str | None = None,
    user_confirmed: bool | None = None,
    confirm_callback: Callable[[str, str], bool] | None = None,
    gh_runner: Callable[[list[str]], dict | subprocess.CompletedProcess] | None = None,
    cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
    now_epoch: float | None = None,
    required_terms_major: int = REQUIRED_TERMS_MAJOR,
    feedback_dir: Path | None = None,
    env: dict | None = None,
) -> dict:
    """统一执行：授权门控 -> 故障分流 -> 阶段 A/B 物理脱敏与反向熔断 -> 冷却/gh 查重 -> 提单或离线落盘。"""
    ws = Path(workspace_root).resolve()
    current_epoch = float(now_epoch if now_epoch is not None else time.time())

    # 1. 核查显式授权与强制关闭锁（未授权默认 off 时零网络、零落盘、零打扰）
    consent = get_effective_consent(
        ws,
        env=env,
        required_terms_major=required_terms_major,
        feedback_dir=feedback_dir,
    )
    if not consent['authorized']:
        return {
            'status': 'blocked-consent-off',
            'reason': consent['reason'],
            'effectiveMode': consent['effectiveMode'],
            'networkCalled': False,
        }

    # 2. 确定性故障分流（阻断业务 GAP/DRIFT/门禁拦截/用户输入错误）
    if isinstance(fault_or_exc, BaseException):
        classified = classify_exception(
            fault_or_exc,
            tb=tb,
            bw_root=bw_root,
            stage=stage,
            operator=operator,
        )
    elif isinstance(fault_or_exc, dict) and 'classification' in fault_or_exc:
        classified = fault_or_exc
    else:
        classified = classify_outcome(fault_or_exc, bw_root=bw_root)

    if classified.get('classification') != CLASSIFICATION_INTERNAL or not classified.get('reportable'):
        return {
            'status': 'ignored-domain-outcome',
            'reason': classified.get('reason', 'non-internal-outcome'),
            'networkCalled': False,
        }

    # 3. 双阶段物理脱敏 + 二次反向词元硬熔断
    try:
        scrubbed = scrub_fault_report(
            classified,
            model_slice=model_slice,
            target_workspace=ws,
            extra_sensitive_terms=extra_sensitive_terms,
            environment=environment,
            bw_root=bw_root,
            env=env,
        )
    except ScrubbingBreachError as exc:
        return {
            'status': 'aborted-scrubbing-breach',
            'reason': str(exc),
            'breachCount': len(exc.breaches),
            'breaches': exc.breaches,
            'networkCalled': False,
        }

    fingerprint = scrubbed['fingerprint']
    title = scrubbed['title']
    body = scrubbed['body']
    repro = scrubbed['repro']
    target_repo = consent['targetRepo']

    # 4. 本地同指纹冷却时间窗校验（防重复打扰与防刷屏）
    cache = load_reported_cache(ws, feedback_dir=feedback_dir)
    cooled = check_local_cooldown(cache, fingerprint, now_epoch=current_epoch, cooldown_seconds=cooldown_seconds)
    if cooled is not None:
        return {
            'status': 'skipped-cooldown',
            'fingerprint': fingerprint,
            'issueNumber': cooled.get('issueNumber'),
            'issueUrl': cooled.get('issueUrl'),
            'lastReportedAt': cooled.get('lastReportedAt'),
            'networkCalled': False,
        }

    # 5. preview-confirm 双挡人工核准门控
    if consent['effectiveMode'] == 'preview-confirm':
        if confirm_callback is not None:
            approved = bool(confirm_callback(title, body))
        else:
            approved = user_confirmed

        if approved is None:
            return {
                'status': 'preview-ready-awaiting-confirm',
                'fingerprint': fingerprint,
                'preview': {'title': title, 'body': body, 'repro': repro},
                'networkCalled': False,
            }
        if approved is False:
            return {
                'status': 'cancelled-by-user',
                'fingerprint': fingerprint,
                'preview': {'title': title, 'body': body},
                'networkCalled': False,
            }

    # 6. 通过可注入 gh 执行器检查登录态、开放 Issue 指纹查重并提交（异常时优雅降级落盘）
    runner = gh_runner if gh_runner is not None else _default_gh_runner

    auth_res = _normalize_runner_result(runner(['gh', 'auth', 'status']))
    if auth_res['returncode'] != 0:
        return save_offline_outbox(
            ws,
            fingerprint=fingerprint,
            title=title,
            body=body,
            target_repo=target_repo,
            fallback_reason='gh-unauthenticated-or-missing',
            feedback_dir=feedback_dir,
        )

    search_query = f'{fingerprint} in:title,body'
    list_cmd = [
        'gh', 'issue', 'list',
        '--repo', target_repo,
        '--state', 'open',
        '--search', search_query,
        '--json', 'number,url,title',
    ]
    list_res = _normalize_runner_result(runner(list_cmd))
    if list_res['returncode'] != 0:
        return save_offline_outbox(
            ws,
            fingerprint=fingerprint,
            title=title,
            body=body,
            target_repo=target_repo,
            fallback_reason='gh-search-failed-or-offline',
            feedback_dir=feedback_dir,
        )

    try:
        open_issues = loads_strict_json(list_res['stdout'] or '[]')
        if not isinstance(open_issues, list):
            raise FeedbackContractError('gh issue list 返回非数组')
    except FeedbackContractError:
        return save_offline_outbox(
            ws,
            fingerprint=fingerprint,
            title=title,
            body=body,
            target_repo=target_repo,
            fallback_reason='gh-search-invalid-json',
            feedback_dir=feedback_dir,
        )

    matched_existing = None
    for item in open_issues:
        if isinstance(item, dict):
            item_title = str(item.get('title') or '')
            if fingerprint in item_title or open_issues:
                matched_existing = item
                if fingerprint in item_title:
                    break

    if matched_existing is not None:
        existing_num = matched_existing.get('number')
        existing_url = matched_existing.get('url')
        _record_cooldown_entry(
            ws,
            cache,
            fingerprint=fingerprint,
            now_epoch=current_epoch,
            resolution='deduplicated-existing-issue',
            issue_number=int(existing_num) if isinstance(existing_num, int) else None,
            issue_url=str(existing_url) if existing_url else None,
            feedback_dir=feedback_dir,
        )
        return {
            'status': 'deduplicated-existing-issue',
            'fingerprint': fingerprint,
            'issueNumber': existing_num,
            'issueUrl': existing_url,
            'existingTitle': matched_existing.get('title'),
            'networkCalled': True,
        }

    create_cmd = [
        'gh', 'issue', 'create',
        '--repo', target_repo,
        '--title', title,
        '--body', body,
    ]
    create_res = _normalize_runner_result(runner(create_cmd))
    if create_res['returncode'] != 0:
        return save_offline_outbox(
            ws,
            fingerprint=fingerprint,
            title=title,
            body=body,
            target_repo=target_repo,
            fallback_reason='gh-create-failed-or-offline',
            feedback_dir=feedback_dir,
        )

    created_url = create_res['stdout'].strip().splitlines()[-1].strip() if create_res['stdout'].strip() else None
    created_num = None
    if created_url:
        m = ISSUE_URL_RE.search(created_url)
        if m:
            created_num = int(m.group(1))

    _record_cooldown_entry(
        ws,
        cache,
        fingerprint=fingerprint,
        now_epoch=current_epoch,
        resolution='created-issue',
        issue_number=created_num,
        issue_url=created_url,
        feedback_dir=feedback_dir,
    )
    return {
        'status': 'created-issue',
        'fingerprint': fingerprint,
        'title': title,
        'body': body,
        'repro': repro,
        'issueNumber': created_num,
        'issueUrl': created_url,
        'networkCalled': True,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='issue_reporter.py', description=__doc__)
    parser.add_argument('--workspace', default='.', help='目标业务仓库根目录')
    parser.add_argument('--fault', required=True, help='结构化故障事件 JSON 文件路径')
    parser.add_argument('--model', help='可选的关联模型或状态机切片 JSON 文件路径')
    parser.add_argument('--confirm', choices=('yes', 'no'), help='preview-confirm 模式下的当次人工确认结果')
    parser.add_argument('--cooldown-seconds', type=float, default=DEFAULT_COOLDOWN_SECONDS)
    parser.add_argument('--json', action='store_true', help='输出结构化 JSON')
    args = parser.parse_args(argv)

    fault_data = json.loads(Path(args.fault).read_text(encoding='utf-8'))
    model_data = json.loads(Path(args.model).read_text(encoding='utf-8')) if args.model else None
    confirmed = None if args.confirm is None else (args.confirm == 'yes')

    result = report_fault(
        fault_data,
        workspace_root=Path(args.workspace).resolve(),
        model_slice=model_data,
        user_confirmed=confirmed,
        cooldown_seconds=args.cooldown_seconds,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    # 契约约束：上报链路（包括未授权跳过、查重跳过或离线降级落盘）绝不污染主任务退出码
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
