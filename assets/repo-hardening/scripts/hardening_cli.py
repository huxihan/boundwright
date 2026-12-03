#!/usr/bin/env python3
"""模块 5 仓库硬化统一命令行入口（hardening_cli.py）。

提供六大确定性子命令：
- plan:          消费模块 1 technical-profile 与模块 4 statechart-ir 生成并落盘 .boundwright/hardening/ 初始快照；
- verify:        执行静态范围、跨语言导入边界、模板新鲜度、三层测试覆盖对账、双粒度棘轮及可选实跑回执核验；
- route:         根据变更文件集或受控变更施工契约包计算最小必跑原生回归命令；
- record-run:    调用宿主原生测试与检查命令，采集退出码与工作区源码摘要封存入 run-receipts.json；
- tighten:       在违规计数下降后单向收紧双粒度存量豁免棘轮基线；
- audit-packet:  汇总全部验真结果、实跑回执与可选跨快照 blueprint-diff，导出无上下文独立 AI 盲审证据包。
"""
import argparse
import copy
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SCRIPTS_ROOT = THIS_DIR.parents[1]
sys.path.insert(0, str(THIS_DIR))
sys.path.insert(0, str(SCRIPTS_ROOT / 'understanding-model/scripts'))
sys.path.insert(0, str(SCRIPTS_ROOT / 'document-expression/scripts'))

from understanding_model_api import ModelError, digest, encode, now  # noqa: E402
from document_expression_api import blueprint_diff  # noqa: E402
from hardening_store import (  # noqa: E402
    HardeningError,
    aggregate_tree_digest,
    build_plan,
    load_hardening,
    save_hardening,
    verify_source_anchors_current,
)
from hardening_gates import (  # noqa: E402
    check_diff_scope,
    check_freshness_gates,
    check_ratchet,
    check_static_boundaries,
    tighten_ratchet,
)
from coverage_ledger import reconcile_coverage  # noqa: E402
from regression_router import _collect_all_active_commands, compute_minimal_route  # noqa: E402


def compute_workspace_digest(manifest: dict, workspace_root: Path) -> str:
    """计算当前硬化受控源码、已绑定原生测试文件与新鲜度监控路径的统一工作区摘要。"""
    tracked = set()
    for mod in manifest.get('modules', ()):
        if mod.get('mode') != 'active-hardening':
            continue
        tracked.update(mod.get('ownedPaths', ()))
        tracked.update(mod.get('pureKernelPaths', ()))
        tracked.update(mod.get('entangledPaths', ()))
    for z in manifest.get('protectedZones', ()):
        tracked.update(z.get('paths', ()))
    for group in ('tier1UnitMatrix', 'tier2BoundaryContracts', 'tier3TargetedSmoke'):
        for item in manifest.get('coverageLedger', {}).get(group, ()):
            if item.get('boundTestFile'):
                tracked.add(item['boundTestFile'])
    for gate in manifest.get('freshnessGates', ()):
        tracked.update(gate.get('sourcePaths', ()))
        if gate.get('targetPath'):
            tracked.add(gate['targetPath'])
    return aggregate_tree_digest(workspace_root, tracked)


def verify_runtime_receipts(manifest: dict, receipts_doc: dict, workspace_root: Path, *, required_commands=None):
    """核验必跑原生命令是否具备匹配当前 workspaceDigest 且 exitCode==0 的真实运行回执。"""
    if required_commands is None:
        required_entries = _collect_all_active_commands(manifest)
    else:
        required_entries = list(required_commands)

    ws_digest = compute_workspace_digest(manifest, workspace_root)
    latest_by_cmd = {}
    for rec in receipts_doc.get('receipts', ()):
        latest_by_cmd[rec['command']] = rec

    issues = []
    verified_cmds = []
    for req in required_entries:
        cmd = req['command']
        rec = latest_by_cmd.get(cmd)
        if rec is None:
            issues.append(dict(
                kind='missing-runtime-receipt',
                command=cmd,
                tier=req['tier'],
                reason=f'缺少宿主原生命令实跑回执: {cmd}',
            ))
            continue
        if rec.get('exitCode') != 0:
            issues.append(dict(
                kind='failed-runtime-receipt',
                command=cmd,
                tier=req['tier'],
                exitCode=rec.get('exitCode'),
                reason=f"宿主原生命令实跑未通过（exitCode={rec.get('exitCode')}）: {cmd}",
            ))
            continue
        if rec.get('workspaceDigest') != ws_digest:
            issues.append(dict(
                kind='stale-runtime-receipt',
                command=cmd,
                tier=req['tier'],
                receiptDigest=rec.get('workspaceDigest'),
                currentWorkspaceDigest=ws_digest,
                reason=f'实跑回执对应的源码/测试摘要已过期，须重新运行 record-run: {cmd}',
            ))
            continue
        verified_cmds.append(cmd)

    return dict(
        passed=not issues and (bool(verified_cmds) or not required_entries),
        workspaceDigest=ws_digest,
        requiredCount=len(required_entries),
        verifiedCount=len(verified_cmds),
        issues=issues,
    )


def run_verification(workspace_root: Path, hardening_dir: Path, *,
                     require_runtime: bool = False,
                     changed_files=None, added_files=None,
                     change_packet: dict | None = None,
                     current_ir: dict | None = None):
    """综合执行模块 5 静态检查与可选实跑回执核验。"""
    files, commit_meta = load_hardening(workspace_root, hardening_dir)
    manifest = json.loads(files['hardening-manifest.json'])
    ratchet = json.loads(files['ratchet-baseline.json'])
    receipts_doc = json.loads(files['run-receipts.json'])

    anchor_errors = []
    try:
        verify_source_anchors_current(manifest, workspace_root)
    except HardeningError as exc:
        anchor_errors.append(str(exc))

    scope_report = None
    if changed_files is not None or change_packet is not None:
        scope_target = change_packet if change_packet is not None else manifest
        scope_report = check_diff_scope(
            scope_target,
            changed_files=changed_files,
            added_files=added_files,
            workspace_root=workspace_root if changed_files is None else None,
        )

    entangled_baselines = {
        path: fcfg['baseline'].get('branchPoints', 0)
        for mod_cfg in ratchet.get('modules', {}).values()
        for path, fcfg in mod_cfg.get('fileMetrics', {}).items()
    }
    boundary_report = check_static_boundaries(manifest, workspace_root, baseline_branch_counts=entangled_baselines)
    freshness_report = check_freshness_gates(manifest, workspace_root)
    coverage_report = reconcile_coverage(manifest, workspace_root)
    ratchet_report = check_ratchet(manifest, ratchet, workspace_root, current_ir=current_ir)

    req_cmds = None
    if changed_files is not None or change_packet is not None:
        route_res = compute_minimal_route(
            manifest,
            change_packet=change_packet,
            changed_files=changed_files,
            added_files=added_files,
            workspace_root=workspace_root,
        )
        req_cmds = route_res['commands']
    runtime_report = verify_runtime_receipts(manifest, receipts_doc, workspace_root, required_commands=req_cmds)

    static_ok = (
        not anchor_errors
        and (scope_report is None or scope_report['passed'])
        and boundary_report['passed']
        and freshness_report['passed']
        and coverage_report['passed']
        and ratchet_report['passed']
    )
    overall_ok = static_ok and (runtime_report['passed'] if (require_runtime or manifest.get('verificationStatus') == 'runtime-verified') else True)

    return dict(
        passed=overall_ok,
        revision=commit_meta['revision'],
        manifestId=manifest['manifestId'],
        verificationStatus=manifest['verificationStatus'],
        sourceAnchors=dict(passed=not anchor_errors, errors=anchor_errors),
        diffScope=scope_report,
        staticBoundaries=boundary_report,
        freshnessGates=freshness_report,
        coverageLedger=coverage_report,
        ratchet=ratchet_report,
        runtimeReceipts=runtime_report,
    )


def _default_hardening_dir(workspace: Path, explicit: str | None) -> Path:
    return Path(explicit).resolve() if explicit else (workspace / '.boundwright/hardening').resolve()


def cmd_plan(args):
    ws = Path(args.workspace).resolve()
    hdir = _default_hardening_dir(ws, args.hardening_dir)
    ir = json.loads(Path(args.ir).read_text(encoding='utf-8'))
    invs = [json.loads(Path(p).read_text(encoding='utf-8')) for p in args.investigation]
    freshness = json.loads(Path(args.freshness_gates).read_text(encoding='utf-8')) if args.freshness_gates else []
    files = build_plan(
        ir,
        invs,
        workspace_root=ws,
        target_modules=args.module,
        allow_missing_sources=args.historical,
        freshness_gates=freshness,
    )
    commit_meta = save_hardening(
        ws,
        hdir,
        files,
        expected_revision=args.expected_revision,
        check_workspace=not args.historical,
    )
    manifest = json.loads(files['hardening-manifest.json'])
    print(json.dumps(dict(
        status='planned',
        revision=commit_meta['revision'],
        manifestId=manifest['manifestId'],
        hostStack=manifest['hostStack'],
        hardeningDir=str(hdir),
    ), ensure_ascii=False, indent=2))


def cmd_route(args):
    ws = Path(args.workspace).resolve()
    hdir = _default_hardening_dir(ws, args.hardening_dir)
    files, _ = load_hardening(ws, hdir)
    manifest = json.loads(files['hardening-manifest.json'])
    packet = json.loads(Path(args.packet).read_text(encoding='utf-8')) if args.packet else None
    route = compute_minimal_route(
        manifest,
        change_packet=packet,
        changed_files=args.changed,
        added_files=args.added,
        workspace_root=ws if args.changed is None else None,
        module_ids=args.module,
        base_ref=args.base_ref,
    )
    print(json.dumps(route, ensure_ascii=False, indent=2))
    raise SystemExit(0 if route['status'] == 'ready' else 1)


_WORKPACK_SLUG_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,62}$')


def _validate_workpack_slug(raw: str | None) -> str | None:
    if raw is None:
        return None
    name = str(raw).strip()
    if not name or not _WORKPACK_SLUG_RE.fullmatch(name):
        raise HardeningError(
            f'非法的工作包名称: {raw!r}（仅允许小写字母、数字和连字符，字母或数字开头，最长 63 位）'
        )
    return name


def _append_workpack_run_records(workspace: Path, records: list[dict]) -> None:
    if not records:
        return
    log_path = workspace / '.boundwright/workpacks/runs.jsonl'
    log_path.parent.mkdir(parents=True, exist_ok=True)
    payload = ''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in records).encode('utf-8')
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)


def _execute_host_command(ws: Path, cmd_str: str) -> tuple[int, int, str, str]:
    argv = shlex.split(cmd_str)
    if argv and argv[0] in ('python', 'python3'):
        argv[0] = sys.executable
    t0 = time.monotonic()
    try:
        proc = subprocess.run(argv, cwd=ws, capture_output=True, text=True)
        exit_code = proc.returncode
        out_tail = (proc.stdout or '')[-1000:]
        err_tail = (proc.stderr or '')[-1000:]
    except FileNotFoundError as exc:
        exit_code = 127
        out_tail = ''
        err_tail = str(exc)
    dur_ms = int((time.monotonic() - t0) * 1000)
    return exit_code, dur_ms, out_tail, err_tail


def cmd_record_run(args):
    ws = Path(args.workspace).resolve()
    wp_name = _validate_workpack_slug(getattr(args, 'workpack', None))
    explicit_cmds = [c.strip() for c in (getattr(args, 'command', None) or ()) if isinstance(c, str) and c.strip()]

    if explicit_cmds:
        new_receipts = []
        any_failed = False
        for idx, cmd_str in enumerate(explicit_cmds, start=1):
            exit_code, dur_ms, out_tail, err_tail = _execute_host_command(ws, cmd_str)
            if exit_code != 0:
                any_failed = True
            new_receipts.append(dict(
                receiptId=f'rcpt-cmd-{idx:03d}',
                command=cmd_str,
                tier='targeted',
                moduleIds=sorted(set(args.module or ())),
                exitCode=exit_code,
                executedAt=now(),
                durationMs=dur_ms,
                stdoutTail=out_tail,
                stderrTail=err_tail,
            ))
        if wp_name:
            wp_records = [
                dict(
                    type='receipt',
                    workpack=wp_name,
                    testId=r['command'],
                    command=r['command'],
                    tier=r['tier'],
                    moduleIds=r['moduleIds'],
                    exitCode=r['exitCode'],
                    at=r['executedAt'],
                    durationMs=r['durationMs'],
                )
                for r in new_receipts
            ]
            wp_records.append(dict(
                type='batch',
                workpack=wp_name,
                mode='command',
                passed=not any_failed,
                executedCommands=len(new_receipts),
                at=now(),
            ))
            _append_workpack_run_records(ws, wp_records)
        out_doc = dict(
            status='passed' if not any_failed else 'failed',
            mode='command',
            executedCommands=len(new_receipts),
            receipts=new_receipts,
        )
        if wp_name:
            out_doc['workpack'] = wp_name
        print(json.dumps(out_doc, ensure_ascii=False, indent=2))
        raise SystemExit(1 if any_failed else 0)

    hdir = _default_hardening_dir(ws, args.hardening_dir)
    files, commit_meta = load_hardening(ws, hdir)
    manifest = json.loads(files['hardening-manifest.json'])
    receipts_doc = json.loads(files['run-receipts.json'])
    packet = json.loads(Path(args.packet).read_text(encoding='utf-8')) if args.packet else None
    run_mode = 'all-tiers' if args.all_tiers else 'route'

    if args.all_tiers:
        commands = _collect_all_active_commands(manifest, module_filter=args.module)
    else:
        route = compute_minimal_route(
            manifest,
            change_packet=packet,
            changed_files=args.changed,
            added_files=args.added,
            workspace_root=ws if args.changed is None else None,
            module_ids=args.module,
        )
        if route['status'] != 'ready':
            if wp_name:
                _append_workpack_run_records(ws, [dict(
                    type='batch',
                    workpack=wp_name,
                    mode=run_mode,
                    passed=False,
                    executedCommands=0,
                    at=now(),
                )])
            print(json.dumps(route, ensure_ascii=False, indent=2))
            raise SystemExit(1)
        commands = route['commands']

    ws_digest = compute_workspace_digest(manifest, ws)
    new_receipts = []
    any_failed = False

    for idx, entry in enumerate(commands, start=1):
        cmd_str = entry['command']
        exit_code, dur_ms, out_tail, err_tail = _execute_host_command(ws, cmd_str)
        if exit_code != 0:
            any_failed = True
        rec = dict(
            receiptId=f"rcpt-{commit_meta['revision'] + 1}-{idx:03d}",
            command=cmd_str,
            tier=entry['tier'],
            moduleIds=entry['moduleIds'],
            exitCode=exit_code,
            workspaceDigest=ws_digest,
            executedAt=now(),
            durationMs=dur_ms,
            stdoutTail=out_tail,
            stderrTail=err_tail,
        )
        new_receipts.append(rec)

    by_cmd = {r['command']: r for r in receipts_doc['receipts']}
    for r in new_receipts:
        by_cmd[r['command']] = r
    receipts_doc['receipts'] = [by_cmd[k] for k in sorted(by_cmd)]

    # 判断最新整体状态：任何静态边界、三层覆盖账本或模板新鲜度门禁失败均不得保留 runtime-verified，且必须非零退出阻断通过
    cov = reconcile_coverage(manifest, ws)
    bounds = check_static_boundaries(manifest, ws)
    fresh = check_freshness_gates(manifest, ws)
    gate_errors = (
        [v['reason'] for v in bounds['violations']]
        + [v['reason'] for v in fresh['violations']]
        + [i['reason'] for i in cov['issues']]
    )
    gate_failed = bool(gate_errors)
    if any_failed:
        if any(r['exitCode'] == 127 for r in new_receipts):
            manifest['verificationStatus'] = 'partial-blocked-by-env'
        else:
            manifest['verificationStatus'] = 'plan-only' if gate_failed else 'static-verified'
    elif gate_failed:
        manifest['verificationStatus'] = 'plan-only'
    else:
        all_check = verify_runtime_receipts(manifest, receipts_doc, ws)
        manifest['verificationStatus'] = 'runtime-verified' if all_check['passed'] else 'static-verified'

    overall_failed = any_failed or gate_failed
    updated_files = dict(files)
    updated_files['hardening-manifest.json'] = encode(manifest)
    updated_files['run-receipts.json'] = encode(receipts_doc)
    expected_rev = args.expected_revision if args.expected_revision is not None else commit_meta['revision']
    saved = save_hardening(ws, hdir, updated_files, expected_revision=expected_rev, check_workspace=False)

    if wp_name:
        wp_records = [
            dict(
                type='receipt',
                workpack=wp_name,
                testId=r['command'],
                command=r['command'],
                tier=r['tier'],
                moduleIds=r['moduleIds'],
                exitCode=r['exitCode'],
                at=r['executedAt'],
                durationMs=r['durationMs'],
            )
            for r in new_receipts
        ]
        wp_records.append(dict(
            type='batch',
            workpack=wp_name,
            mode=run_mode,
            passed=not overall_failed,
            executedCommands=len(new_receipts),
            gateErrors=gate_errors,
            at=now(),
        ))
        _append_workpack_run_records(ws, wp_records)

    out_payload = dict(
        status='passed' if not overall_failed else 'failed',
        revision=saved['revision'],
        verificationStatus=manifest['verificationStatus'],
        executedCommands=len(new_receipts),
        gateErrors=gate_errors,
        receipts=new_receipts,
    )
    if wp_name:
        out_payload['workpack'] = wp_name
    print(json.dumps(out_payload, ensure_ascii=False, indent=2))
    raise SystemExit(1 if overall_failed else 0)


def cmd_verify(args):
    ws = Path(args.workspace).resolve()
    hdir = _default_hardening_dir(ws, args.hardening_dir)
    packet = json.loads(Path(args.packet).read_text(encoding='utf-8')) if args.packet else None
    cur_ir = json.loads(Path(args.current_ir).read_text(encoding='utf-8')) if args.current_ir else None
    report = run_verification(
        ws,
        hdir,
        require_runtime=args.require_runtime,
        changed_files=args.changed,
        added_files=args.added,
        change_packet=packet,
        current_ir=cur_ir,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report['passed'] else 1)


def cmd_tighten(args):
    ws = Path(args.workspace).resolve()
    hdir = _default_hardening_dir(ws, args.hardening_dir)
    files, commit_meta = load_hardening(ws, hdir)
    manifest = json.loads(files['hardening-manifest.json'])
    ratchet = json.loads(files['ratchet-baseline.json'])
    cur_ir = json.loads(Path(args.current_ir).read_text(encoding='utf-8')) if args.current_ir else None
    tightened, changes = tighten_ratchet(manifest, ratchet, ws, current_ir=cur_ir)
    if changes:
        updated_files = dict(files)
        updated_files['ratchet-baseline.json'] = encode(tightened)
        expected_rev = args.expected_revision if args.expected_revision is not None else commit_meta['revision']
        saved = save_hardening(ws, hdir, updated_files, expected_revision=expected_rev, check_workspace=False)
        rev = saved['revision']
    else:
        rev = commit_meta['revision']
    print(json.dumps(dict(status='tightened' if changes else 'unchanged', revision=rev, changes=changes), ensure_ascii=False, indent=2))


def cmd_audit_packet(args):
    ws = Path(args.workspace).resolve()
    hdir = _default_hardening_dir(ws, args.hardening_dir)
    packet_in = json.loads(Path(args.packet).read_text(encoding='utf-8')) if args.packet else None
    new_ir = json.loads(Path(args.new_ir).read_text(encoding='utf-8')) if args.new_ir else None
    old_ir = json.loads(Path(args.old_ir).read_text(encoding='utf-8')) if args.old_ir else None

    verification = run_verification(
        ws,
        hdir,
        require_runtime=True,
        changed_files=args.changed,
        added_files=args.added,
        change_packet=packet_in,
        current_ir=new_ir,
    )
    bp_diff = blueprint_diff(old_ir, new_ir) if (old_ir is not None and new_ir is not None) else None

    blockers = []
    if not verification['sourceAnchors']['passed']:
        blockers.extend(verification['sourceAnchors']['errors'])
    if verification['diffScope'] and not verification['diffScope']['passed']:
        blockers.extend(v['reason'] for v in verification['diffScope']['violations'])
    if not verification['staticBoundaries']['passed']:
        blockers.extend(v['reason'] for v in verification['staticBoundaries']['violations'])
    if not verification['freshnessGates']['passed']:
        blockers.extend(v['reason'] for v in verification['freshnessGates']['violations'])
    if not verification['coverageLedger']['passed']:
        blockers.extend(i['reason'] for i in verification['coverageLedger']['issues'])
    if not verification['ratchet']['passed']:
        blockers.extend(r['reason'] for r in verification['ratchet']['regressions'])
    if not verification['runtimeReceipts']['passed']:
        blockers.extend(i['reason'] for i in verification['runtimeReceipts']['issues'])
    if bp_diff is not None and bp_diff['hasRegression']:
        blockers.extend(r['detail'] for r in bp_diff['regressions'])

    audit = dict(
        auditPacketVersion='1.0',
        generatedAt=now(),
        status='ready-for-blind-audit' if not blockers else 'rejected',
        manifestId=verification['manifestId'],
        revision=verification['revision'],
        blockers=blockers,
        verification=verification,
        blueprintDiff=bp_diff,
        blindAuditInstructions=[
            '本证据包面向无主会话聊天上下文的独立只读审阅代理（research 子代理）。',
            '独立审阅代理须直接核查新增/修改的原生测试源码与纯核实现：拦截永真空断言、未绑定假测试、越界依赖与状态退步。',
        ],
    )
    out_path = Path(args.output).resolve()
    if out_path.suffix == '.json':
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(encode(audit))
    else:
        out_path.mkdir(parents=True, exist_ok=True)
        (out_path / 'audit-packet.json').write_bytes(encode(audit))
    print(json.dumps(dict(status=audit['status'], blockers=len(blockers), output=str(out_path)), ensure_ascii=False, indent=2))
    raise SystemExit(0 if not blockers else 1)


def register_hardening_subparsers(sub, *, handler=None):
    def _bind(parser_obj, fn):
        defaults = {'func': fn}
        if handler is not None:
            defaults['handler'] = handler
        parser_obj.set_defaults(**defaults)

    p_plan = sub.add_parser('plan', help='对齐模块 1 技术画像与模块 4 状态图生成初始硬化快照')
    p_plan.add_argument('--ir', required=True, help='模块 4 导出的 statechart-ir.json 路径')
    p_plan.add_argument('--investigation', action='append', required=True, help='模块 1 调查包或 technicalProfile JSON（可多次传入）')
    p_plan.add_argument('--workspace', default='.', help='目标仓库工作区根目录')
    p_plan.add_argument('--hardening-dir', help='硬化快照存储目录（默认 <workspace>/.boundwright/hardening）')
    p_plan.add_argument('--module', action='append', help='仅针对指定获批模块规划（可多次传入）')
    p_plan.add_argument('--freshness-gates', help='可选的派生资产新鲜度门禁 JSON 数组文件')
    p_plan.add_argument('--historical', action='store_true', help='历史只读快照离线规划模式（不强制要求工作区检出业务源码）')
    p_plan.add_argument('--expected-revision', type=int, default=0)
    p_plan.add_argument('--json', action='store_true', help='输出结构化 JSON')
    _bind(p_plan, cmd_plan)

    p_verify = sub.add_parser('verify', help='执行范围、跨语言边界、模板新鲜度、三层覆盖对账与双粒度棘轮核验')
    p_verify.add_argument('--workspace', default='.', help='目标仓库工作区根目录')
    p_verify.add_argument('--hardening-dir', help='硬化快照存储目录')
    p_verify.add_argument('--require-runtime', action='store_true', help='强制核验匹配当前源码摘要的绿灯实跑回执')
    p_verify.add_argument('--packet', help='可选受控变更施工契约包 JSON')
    p_verify.add_argument('--changed', action='append', help='显式变更文件列表（省略时按需使用 git diff）')
    p_verify.add_argument('--added', action='append', help='显式新增文件列表')
    p_verify.add_argument('--current-ir', help='可选最新 statechart-ir.json 用于模型级棘轮对账')
    p_verify.add_argument('--json', action='store_true', help='输出结构化 JSON')
    _bind(p_verify, cmd_verify)

    p_route = sub.add_parser('route', help='根据改动波及范围计算最小必跑原生回归命令')
    p_route.add_argument('--workspace', default='.', help='目标仓库工作区根目录')
    p_route.add_argument('--hardening-dir', help='硬化快照存储目录')
    p_route.add_argument('--packet', help='可选模块 4 change-control-packet.json')
    p_route.add_argument('--changed', action='append', help='显式变更文件列表')
    p_route.add_argument('--added', action='append', help='显式新增文件列表')
    p_route.add_argument('--module', action='append', help='限定目标模块')
    p_route.add_argument('--base-ref', help='git diff 基准引用（默认 HEAD）')
    p_route.add_argument('--json', action='store_true', help='输出结构化 JSON')
    _bind(p_route, cmd_route)

    p_run = sub.add_parser('record-run', help='执行宿主原生测试/检查命令并封存实跑回执')
    p_run.add_argument('--workspace', default='.', help='目标仓库工作区根目录')
    p_run.add_argument('--hardening-dir', help='硬化快照存储目录')
    p_run.add_argument('--packet', help='可选 change-control-packet.json')
    p_run.add_argument('--changed', action='append', help='显式变更文件列表')
    p_run.add_argument('--added', action='append', help='显式新增文件列表')
    p_run.add_argument('--module', action='append', help='限定目标模块')
    p_run.add_argument('--all-tiers', action='store_true', help='执行所有激活模块的静态检查与三层原生测试')
    p_run.add_argument('--workpack', help='将实跑回执与批次结果关联记录到指定工作包（写入 .boundwright/workpacks/runs.jsonl）')
    p_run.add_argument('--command', action='append', help='显式指定要实跑记录的宿主测试命令（可多次传入；适配红绿单测取证或未硬化工作区）')
    p_run.add_argument('--expected-revision', type=int, help='期望前置快照修订号')
    p_run.add_argument('--json', action='store_true', help='输出结构化 JSON')
    _bind(p_run, cmd_record_run)

    p_tighten = sub.add_parser('tighten', help='单向收紧已降低违规计数的双粒度存量豁免棘轮基线')
    p_tighten.add_argument('--workspace', default='.', help='目标仓库工作区根目录')
    p_tighten.add_argument('--hardening-dir', help='硬化快照存储目录')
    p_tighten.add_argument('--current-ir', help='可选最新 statechart-ir.json')
    p_tighten.add_argument('--expected-revision', type=int, help='期望前置快照修订号')
    p_tighten.add_argument('--json', action='store_true', help='输出结构化 JSON')
    _bind(p_tighten, cmd_tighten)

    p_audit = sub.add_parser('audit-packet', help='生成供无上下文独立 AI 审阅代理盲审的结构化验真证据包')
    p_audit.add_argument('--workspace', default='.', help='目标仓库工作区根目录')
    p_audit.add_argument('--hardening-dir', help='硬化快照存储目录')
    p_audit.add_argument('--output', required=True, help='输出 JSON 文件或目录路径')
    p_audit.add_argument('--old-ir', help='基线 statechart-ir.json（用于 blueprint-diff 退步核验）')
    p_audit.add_argument('--new-ir', help='最新 statechart-ir.json')
    p_audit.add_argument('--packet', help='可选 change-control-packet.json')
    p_audit.add_argument('--changed', action='append', help='显式变更文件列表')
    p_audit.add_argument('--added', action='append', help='显式新增文件列表')
    p_audit.add_argument('--json', action='store_true', help='输出结构化 JSON')
    _bind(p_audit, cmd_audit_packet)


def build_parser():
    parser = argparse.ArgumentParser(prog='hardening_cli.py', description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    register_hardening_subparsers(sub)
    return parser


def dispatch_hardening(args) -> int:
    try:
        args.func(args)
        return 0
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else (1 if exc.code else 0)
    except (HardeningError, ModelError) as exc:
        print(json.dumps(dict(status='error', error=str(exc)), ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    raise SystemExit(dispatch_hardening(args))


if __name__ == '__main__':
    main()
