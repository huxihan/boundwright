#!/usr/bin/env python3
"""模块 5 仓库硬化统一命令行入口（hardening_cli.py）。

提供六大确定性子命令：
- plan:          消费模块 1 technical-profile 与模块 4 statechart-ir 生成并落盘 .boundwright/hardening/ 初始快照；
- verify:        执行静态范围、跨语言导入边界、模板新鲜度、三层测试覆盖对账、双粒度棘轮及可选实跑回执核验；
- route:         根据变更文件集或受控变更施工契约包计算最小必跑原生回归命令；
- record-run:    调用宿主原生测试与检查命令，采集退出码与工作区源码摘要封存入 run-receipts.json；
- tighten:       在违规计数下降后单向收紧双粒度存量豁免棘轮基线；
- audit-packet:  汇总全部验真结果、实跑回执与可选跨快照 blueprint-diff，导出无上下文独立 AI 盲审证据包；
- guard:         管理代码级回归防线（list / add / merge / reanchor / retire，兼容硬化快照与未硬化暂存）。
"""
import argparse
import copy
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath

THIS_DIR = Path(__file__).resolve().parent
SCRIPTS_ROOT = THIS_DIR.parents[1]
sys.path.insert(0, str(THIS_DIR))
sys.path.insert(0, str(SCRIPTS_ROOT / 'understanding-model/scripts'))
sys.path.insert(0, str(SCRIPTS_ROOT / 'document-expression/scripts'))

from understanding_model_api import ModelError, digest, encode, now, relative_path  # noqa: E402
from document_expression_api import blueprint_diff  # noqa: E402
from hardening_store import (  # noqa: E402
    HardeningError,
    aggregate_tree_digest,
    build_plan,
    is_module_controlled_path,
    load_hardening,
    load_staged_guards,
    save_hardening,
    save_staged_guards,
    sha256_path,
    validate_regression_guard,
    verify_source_anchors_current,
)
from hardening_gates import (  # noqa: E402
    HARDENING_MICRO_PRESCRIPTIONS,
    check_diff_scope,
    check_freshness_gates,
    check_ratchet,
    check_static_boundaries,
    inspect_code_hygiene,
    tighten_ratchet,
)
from coverage_ledger import inspect_test_case, reconcile_coverage  # noqa: E402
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
    for guard in manifest.get('coverageLedger', {}).get('regressionGuards', ()):
        if guard.get('status') != 'active':
            continue
        tracked.update(guard.get('watchedPaths', ()))
        if guard.get('boundTestFile'):
            tracked.add(guard['boundTestFile'])
    for gate in manifest.get('freshnessGates', ()):
        tracked.update(gate.get('sourcePaths', ()))
        if gate.get('targetPath'):
            tracked.add(gate['targetPath'])
    return aggregate_tree_digest(workspace_root, tracked)


def compute_module_verification_layers(manifest: dict, receipts_doc: dict, workspace_root: Path, *,
                                       ws_digest: str | None = None) -> dict[str, dict]:
    """按模块拆分计算纯核单测验证（coreVerified）与跨模块契约/壳层冒烟验证状态（shellStatus）。"""
    cur_digest = ws_digest or compute_workspace_digest(manifest, workspace_root)
    latest_by_cmd = {rec['command']: rec for rec in receipts_doc.get('receipts', ()) if isinstance(rec, dict) and 'command' in rec}
    ledger = manifest.get('coverageLedger', {})
    all_guards = ledger.get('regressionGuards', ())
    result: dict[str, dict] = {}

    for mod in manifest.get('modules', ()):
        mid = mod['moduleId']
        if mod.get('mode') != 'active-hardening':
            result[mid] = dict(
                coreVerified=False,
                shellStatus='not-required',
                lastRunPassed=False,
                activeGuardCount=0,
                coreCommandCount=0,
                shellCommandCount=0,
                note='',
            )
            continue

        mod_guards = [g for g in all_guards if g.get('moduleId') == mid and g.get('status') == 'active']
        core_cmds: list[str] = []
        for sc in mod.get('staticCheckCommands', ()):
            if sc and sc not in core_cmds:
                core_cmds.append(sc)
        for uc in mod.get('testSuites', {}).get('tier1Unit', ()):
            if uc and uc not in core_cmds:
                core_cmds.append(uc)
        for g in mod_guards:
            gc = g.get('command')
            if gc and gc not in core_cmds:
                core_cmds.append(gc)

        req_t1 = [e for e in ledger.get('tier1UnitMatrix', ()) if e.get('moduleId') == mid and e.get('required')]
        has_unbound_core = any(not e.get('boundTestFile') or not e.get('boundCaseName') for e in req_t1)
        core_verified = bool(core_cmds) and not has_unbound_core and all(
            latest_by_cmd.get(c) is not None
            and latest_by_cmd[c].get('exitCode') == 0
            and latest_by_cmd[c].get('workspaceDigest') == cur_digest
            for c in core_cmds
        )

        shell_cmds: list[str] = []
        for citem in mod.get('testSuites', {}).get('tier2Contracts', ()):
            cc = citem.get('command') if isinstance(citem, dict) else None
            if cc and cc not in shell_cmds:
                shell_cmds.append(cc)
        for sitem in mod.get('testSuites', {}).get('tier3Smoke', ()):
            scmd = sitem.get('command') if isinstance(sitem, dict) else None
            if scmd and scmd not in shell_cmds:
                shell_cmds.append(scmd)

        req_shell_targets = [
            e
            for grp in ('tier2BoundaryContracts', 'tier3TargetedSmoke')
            for e in ledger.get(grp, ())
            if e.get('moduleId') == mid and e.get('required')
        ]
        has_unbound_shell = any(not e.get('boundTestFile') or not e.get('boundCaseName') for e in req_shell_targets)
        shell_recs = [latest_by_cmd.get(c) for c in shell_cmds]

        if not shell_cmds and not req_shell_targets:
            shell_status = 'not-required'
        elif (
            shell_cmds
            and not has_unbound_shell
            and all(r is not None and r.get('exitCode') == 0 and r.get('workspaceDigest') == cur_digest for r in shell_recs)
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
            and any(r.get('workspaceDigest') != cur_digest for r in shell_recs if r is not None)
        ):
            shell_status = 'stale'
        else:
            shell_status = 'unverified'

        last_run_passed = bool(core_verified and shell_status in ('verified', 'not-required'))
        note = ''
        if core_verified and shell_status not in ('verified', 'not-required'):
            if shell_status == 'blocked-by-env':
                note = '核心逻辑单测已通过，跨模块契约或外部环境验证受当前环境限制尚未实跑'
            elif shell_status == 'stale':
                note = '核心逻辑单测已通过，跨模块契约或外部环境验证结果已随代码变动过期'
            else:
                note = '核心逻辑单测已通过，跨模块契约或外部环境验证尚未实跑'

        result[mid] = dict(
            coreVerified=core_verified,
            shellStatus=shell_status,
            lastRunPassed=last_run_passed,
            activeGuardCount=len(mod_guards),
            coreCommandCount=len(core_cmds),
            shellCommandCount=len(shell_cmds),
            note=note,
        )
    return result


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
            issue = dict(
                kind='failed-runtime-receipt',
                command=cmd,
                tier=req['tier'],
                exitCode=rec.get('exitCode'),
                reason=f"宿主原生命令实跑未通过（exitCode={rec.get('exitCode')}）: {cmd}",
            )
            if rec.get('triggeredGuards'):
                issue['triggeredGuards'] = rec['triggeredGuards']
                guard_notes = '；'.join(
                    f"[{g['guardId']}] {g['scenario']}（{g['reason']}）"
                    for g in rec['triggeredGuards']
                )
                issue['reason'] += f' | 触发回归防线：{guard_notes}'
            issues.append(issue)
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

    module_layers = compute_module_verification_layers(manifest, receipts_doc, workspace_root, ws_digest=ws_digest)
    return dict(
        passed=not issues and (bool(verified_cmds) or not required_entries),
        workspaceDigest=ws_digest,
        requiredCount=len(required_entries),
        verifiedCount=len(verified_cmds),
        modules=module_layers,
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


def _collect_active_guards_for_lookup(ws: Path, manifest: dict | None = None) -> list[dict]:
    items = []
    seen = set()
    if manifest is not None:
        for g in manifest.get('coverageLedger', {}).get('regressionGuards', ()):
            if g.get('status') == 'active' and g.get('guardId') not in seen:
                seen.add(g['guardId'])
                items.append(g)
    else:
        hdir = ws / '.boundwright/hardening'
        if (hdir / 'CURRENT.json').is_file():
            try:
                files, _ = load_hardening(ws, hdir)
                man = json.loads(files['hardening-manifest.json'])
                for g in man.get('coverageLedger', {}).get('regressionGuards', ()):
                    if g.get('status') == 'active' and g.get('guardId') not in seen:
                        seen.add(g['guardId'])
                        items.append(g)
            except Exception:
                pass
    try:
        for g in load_staged_guards(ws):
            if g.get('status') == 'active' and g.get('guardId') not in seen:
                seen.add(g['guardId'])
                items.append(g)
    except Exception:
        pass
    return items


def _match_triggered_guards(cmd_str: str, active_guards: list[dict], explicit_guard_ids=()) -> list[dict]:
    explicit_set = set(explicit_guard_ids or ())
    try:
        tokens = set(shlex.split(cmd_str))
    except ValueError:
        tokens = set(cmd_str.split())
    matched = []
    for g in active_guards:
        gid = g.get('guardId')
        btf = g.get('boundTestFile')
        if gid in explicit_set or g.get('command') == cmd_str or (btf and btf in tokens):
            matched.append(dict(
                guardId=gid,
                moduleId=g.get('moduleId'),
                scenario=g.get('scenario', ''),
                reason=g.get('reason', ''),
                watchedPaths=list(g.get('watchedPaths', ())),
            ))
    return matched


def _staged_guard_commands_for_unhardened_workpack(ws: Path, wp_name: str, *, explicit_modules=(), changed_files=None) -> list[dict]:
    staged = [g for g in load_staged_guards(ws) if g.get('status') == 'active' and g.get('command')]
    if not staged:
        return []
    target_mods = set(explicit_modules or ())
    reg_file = ws / '.boundwright/workpacks/registry.json'
    if reg_file.is_file():
        try:
            reg = json.loads(reg_file.read_text(encoding='utf-8'))
            wp_entry = (reg.get('workpacks') or {}).get(wp_name) or {}
            target_mods.update(wp_entry.get('impactModuleIds') or ())
            target_mods.update((wp_entry.get('origin') or {}).get('moduleIds') or ())
        except Exception:
            pass
    changed_list = sorted(set(changed_files or ()))
    by_cmd: dict[str, dict] = {}
    ordered: list[dict] = []
    for g in staged:
        mid = g.get('moduleId')
        if target_mods and mid not in target_mods:
            continue
        if changed_list:
            matched_file = g.get('boundTestFile') in changed_list or any(
                rel == wp or rel.startswith(wp.rstrip('/') + '/')
                for rel in changed_list
                for wp in (g.get('watchedPaths') or ())
                if wp
            )
            if not matched_file:
                continue
        cmd = g['command'].strip()
        if cmd in by_cmd:
            by_cmd[cmd]['guardIds'].append(g['guardId'])
            continue
        entry = dict(command=cmd, tier='guard', moduleIds=[mid] if mid else [], guardIds=[g['guardId']])
        by_cmd[cmd] = entry
        ordered.append(entry)
    return ordered


_METRIC_SPEC_RE = re.compile(r'^\s*([A-Za-z0-9_.\-/]+)\s*=\s*([+-]?\d+(?:\.\d+)?)\s*([A-Za-z0-9_/%]*)\s*$')


def _parse_metric_specs(raw_metrics, wp_name: str | None) -> list[dict]:
    items = [str(m).strip() for m in (raw_metrics or ()) if isinstance(m, str) and str(m).strip()]
    if not items:
        return []
    if not wp_name:
        raise HardeningError('使用 --metric 记录调优基准指标时必须同时指定 --workpack <name>')
    parsed: list[dict] = []
    stamp = now()
    for raw in items:
        m = _METRIC_SPEC_RE.match(raw)
        if not m:
            raise HardeningError(
                f'非法的基准指标格式: {raw!r}（期望 <指标名>=<数值>[单位]，例如 p95_latency=72ms 或 qps=1800req/s）'
            )
        parsed.append(dict(
            type='metric',
            workpack=wp_name,
            metricName=m.group(1),
            value=float(m.group(2)),
            unit=m.group(3) or '',
            at=stamp,
        ))
    return parsed


def cmd_record_run(args):
    ws = Path(args.workspace).resolve()
    wp_name = _validate_workpack_slug(getattr(args, 'workpack', None))
    hdir = _default_hardening_dir(ws, args.hardening_dir)
    is_hardened = (hdir / 'CURRENT.json').is_file()
    explicit_cmds = [c.strip() for c in (getattr(args, 'command', None) or ()) if isinstance(c, str) and c.strip()]
    metric_records = _parse_metric_specs(getattr(args, 'metric', None), wp_name)

    if metric_records and not explicit_cmds and not getattr(args, 'all_tiers', False) and not getattr(args, 'packet', None) and not getattr(args, 'changed', None):
        _append_workpack_run_records(ws, metric_records)
        print(json.dumps(dict(
            status='recorded',
            mode='metric',
            workpack=wp_name,
            metrics=metric_records,
        ), ensure_ascii=False, indent=2))
        raise SystemExit(0)

    if explicit_cmds or (wp_name and not is_hardened):
        active_guards = _collect_active_guards_for_lookup(ws)
        run_entries: list[dict] = [
            dict(command=c, tier='targeted', moduleIds=sorted(set(args.module or ())), guardIds=[])
            for c in explicit_cmds
        ]
        batch_mode = 'command' if explicit_cmds else 'route'
        if wp_name and not is_hardened and not explicit_cmds:
            # 未硬化工作区无 --command 调用：汇总工作包已跑单测与触及模块的暂存回归防线一并实跑
            seen_c = set()
            runs_file = ws / '.boundwright/workpacks/runs.jsonl'
            if runs_file.is_file():
                for line in runs_file.read_text(encoding='utf-8').splitlines():
                    if not line.strip():
                        continue
                    try:
                        rec_item = json.loads(line)
                    except ValueError:
                        continue
                    if rec_item.get('workpack') == wp_name and rec_item.get('type', 'receipt') == 'receipt' and rec_item.get('command'):
                        c_str = str(rec_item['command']).strip()
                        if c_str and c_str not in seen_c:
                            seen_c.add(c_str)
                            run_entries.append(dict(
                                command=c_str,
                                tier=rec_item.get('tier', 'targeted'),
                                moduleIds=list(rec_item.get('moduleIds') or ()),
                                guardIds=[],
                            ))
            for g_entry in _staged_guard_commands_for_unhardened_workpack(
                ws,
                wp_name,
                explicit_modules=args.module or (),
                changed_files=args.changed,
            ):
                if g_entry['command'] not in seen_c:
                    seen_c.add(g_entry['command'])
                    run_entries.append(g_entry)

        new_receipts = []
        triggered_all = []
        seen_trig = set()
        any_failed = False
        for idx, item_spec in enumerate(run_entries, start=1):
            cmd_str = item_spec['command']
            exit_code, dur_ms, out_tail, err_tail = _execute_host_command(ws, cmd_str)
            rec = dict(
                receiptId=f'rcpt-cmd-{idx:03d}',
                command=cmd_str,
                tier=item_spec['tier'],
                moduleIds=item_spec['moduleIds'],
                exitCode=exit_code,
                executedAt=now(),
                durationMs=dur_ms,
                stdoutTail=out_tail,
                stderrTail=err_tail,
            )
            if exit_code != 0:
                any_failed = True
                trig = _match_triggered_guards(cmd_str, active_guards, explicit_guard_ids=item_spec.get('guardIds', ()))
                if trig:
                    rec['triggeredGuards'] = trig
                    for tg in trig:
                        if tg['guardId'] not in seen_trig:
                            seen_trig.add(tg['guardId'])
                            triggered_all.append(tg)
            new_receipts.append(rec)
        if wp_name:
            wp_records = []
            for r in new_receipts:
                wp_rec = dict(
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
                if r.get('triggeredGuards'):
                    wp_rec['triggeredGuards'] = r['triggeredGuards']
                wp_records.append(wp_rec)
            wp_records.append(dict(
                type='batch',
                workpack=wp_name,
                mode=batch_mode,
                passed=not any_failed and bool(new_receipts),
                executedCommands=len(new_receipts),
                at=now(),
            ))
            for mrec in metric_records:
                mrec['regressionPassed'] = not any_failed
                wp_records.append(mrec)
            _append_workpack_run_records(ws, wp_records)
        out_doc = dict(
            status='passed' if (not any_failed and bool(new_receipts)) else 'failed',
            mode=batch_mode,
            executedCommands=len(new_receipts),
            receipts=new_receipts,
        )
        if metric_records:
            out_doc['metrics'] = metric_records
        if triggered_all:
            out_doc['triggeredGuards'] = triggered_all
        if wp_name:
            out_doc['workpack'] = wp_name
        print(json.dumps(out_doc, ensure_ascii=False, indent=2))
        raise SystemExit(1 if (any_failed or not new_receipts) else 0)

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
    active_guards = _collect_active_guards_for_lookup(ws, manifest=manifest)
    new_receipts = []
    triggered_all = []
    seen_trig = set()
    any_failed = False

    for idx, entry in enumerate(commands, start=1):
        cmd_str = entry['command']
        exit_code, dur_ms, out_tail, err_tail = _execute_host_command(ws, cmd_str)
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
        if exit_code != 0:
            any_failed = True
            trig = _match_triggered_guards(cmd_str, active_guards, explicit_guard_ids=entry.get('guardIds', ()))
            if trig:
                rec['triggeredGuards'] = trig
                for tg in trig:
                    if tg['guardId'] not in seen_trig:
                        seen_trig.add(tg['guardId'])
                        triggered_all.append(tg)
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
        wp_records = []
        for r in new_receipts:
            wp_rec = dict(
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
            if r.get('triggeredGuards'):
                wp_rec['triggeredGuards'] = r['triggeredGuards']
            wp_records.append(wp_rec)
        wp_records.append(dict(
            type='batch',
            workpack=wp_name,
            mode=run_mode,
            passed=not overall_failed,
            executedCommands=len(new_receipts),
            gateErrors=gate_errors,
            at=now(),
        ))
        for mrec in metric_records:
            mrec['regressionPassed'] = not overall_failed
            wp_records.append(mrec)
        _append_workpack_run_records(ws, wp_records)

    out_payload = dict(
        status='passed' if not overall_failed else 'failed',
        revision=saved['revision'],
        verificationStatus=manifest['verificationStatus'],
        executedCommands=len(new_receipts),
        gateErrors=gate_errors,
        receipts=new_receipts,
    )
    if triggered_all:
        out_payload['triggeredGuards'] = triggered_all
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


def _slugify_guard_part(raw: str) -> str:
    tokens = re.findall(r'[a-z0-9]+', (raw or '').lower())
    joined = '-'.join(tokens).strip('-')
    return joined[:28].rstrip('-') if joined else 'case'


def _generate_guard_id(module_id: str, case_name: str, existing_ids: set[str]) -> str:
    mod_slug = _slugify_guard_part(module_id)
    case_tail = case_name.split('::')[-1].split('.')[-1]
    if case_tail.startswith('test_'):
        case_tail = case_tail[5:]
    case_slug = _slugify_guard_part(case_tail)
    base = f'guard-{mod_slug}-{case_slug}'
    if base not in existing_ids:
        return base
    idx = 2
    while f'{base}-{idx}' in existing_ids:
        idx += 1
    return f'{base}-{idx}'


def _default_guard_command(test_file: str, manifest: dict | None) -> str:
    if manifest is not None:
        tpl = (manifest.get('hostStack', {}).get('unitRunner') or {}).get('commandTemplate')
        if isinstance(tpl, str) and tpl.strip():
            return tpl.replace('{files}', test_file).replace('{pkgs}', test_file)
    suf = PurePosixPath(test_file).suffix.lower()
    if suf == '.py':
        return f'python3 -m unittest {test_file}'
    if suf == '.go':
        pkg_dir = posixpath.dirname(test_file) or '.'
        return f'go test ./{pkg_dir}'
    if suf == '.rs':
        return 'cargo test'
    if suf in ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs'):
        return f'npx vitest run {test_file}'
    raise HardeningError('无法根据测试文件后缀推导原生运行命令，请显式传入 --command')


def _verify_guard_test_binding(ws: Path, *, test_file: str, case_name: str,
                               subcase_token: str | None, existing_shared_items: list[dict],
                               exclude_guard_ids: set[str] | None = None) -> None:
    relative_path(test_file)
    inspected = inspect_test_case(ws, test_file, case_name, subcase_token=subcase_token)
    if not inspected.get('exists'):
        raise HardeningError(f'回归防线绑定的原生测试文件不存在: {test_file}')
    if inspected.get('error'):
        raise HardeningError(inspected['error'])
    if not inspected.get('found'):
        raise HardeningError(f'测试文件 {test_file} 中未找到用例 {case_name!r}')
    if inspected.get('isSkippedOrTodo'):
        raise HardeningError(f'回归防线绑定的用例 {test_file}::{case_name} 被标为 skip/todo，拒绝登记')
    if inspected.get('isWeakOnly'):
        raise HardeningError(f'回归防线绑定的用例 {test_file}::{case_name} 仅含判非空/已定义弱断言桩，拒绝登记')
    if inspected.get('isVacuous') or not inspected.get('hasRealAssertion'):
        raise HardeningError(f'回归防线绑定的用例 {test_file}::{case_name} 缺少有效强断言，拒绝登记')
    if subcase_token and not inspected.get('hasSubcaseToken', True):
        raise HardeningError(f'subcaseToken {subcase_token!r} 未出现在测试函数 {test_file}::{case_name} 体内')

    excluded = exclude_guard_ids or set()
    peers = [
        item for item in existing_shared_items
        if item.get('id') not in excluded
        and item.get('boundTestFile') == test_file
        and item.get('boundCaseName') == case_name
    ]
    if peers:
        if not subcase_token or not subcase_token.strip():
            raise HardeningError(
                f'用例 {test_file}::{case_name} 已被其他靶点/防线绑定，必须显式提供互不相同的 --subcase-token'
            )
        peer_tokens = [p.get('subcaseToken') for p in peers]
        if any(not isinstance(t, str) or not t.strip() for t in peer_tokens) or subcase_token.strip() in {
            t.strip() for t in peer_tokens if isinstance(t, str)
        }:
            raise HardeningError(
                f'用例 {test_file}::{case_name} 共绑靶点存在缺失或重复的 subcaseToken'
            )


def _sync_manifest_guard_index(manifest: dict, ws: Path) -> None:
    guards = manifest['coverageLedger'].setdefault('regressionGuards', [])
    manifest.setdefault('routingIndex', {})['guardWatchPaths'] = {
        g['guardId']: sorted(set(g['watchedPaths']))
        for g in guards
        if g.get('status') == 'active'
    }
    existing_map = {item['path']: item for item in manifest.get('existingHandwrittenTests', ())}
    for g in guards:
        if g.get('status') != 'active':
            continue
        tfile = g.get('boundTestFile')
        if tfile and tfile not in existing_map and (ws / tfile).is_file():
            existing_map[tfile] = dict(
                path=tfile,
                sha256=sha256_path(ws / tfile),
                discoveredFrom='regression-guard',
                protection='preserve-never-overwrite',
            )
    manifest['existingHandwrittenTests'] = [existing_map[k] for k in sorted(existing_map)]


def cmd_guard(args):
    ws = Path(args.workspace).resolve()
    hdir = _default_hardening_dir(ws, getattr(args, 'hardening_dir', None))
    is_hardened = (hdir / 'CURRENT.json').is_file()
    action = args.guard_action

    files = None
    commit_meta = None
    manifest = None
    receipts_doc = None
    if is_hardened:
        files, commit_meta = load_hardening(ws, hdir)
        manifest = json.loads(files['hardening-manifest.json'])
        receipts_doc = json.loads(files['run-receipts.json'])
        guards = list(manifest['coverageLedger'].get('regressionGuards', ()))
    else:
        guards = load_staged_guards(ws)

    def _shared_items():
        items = []
        if manifest is not None:
            for e in manifest['coverageLedger'].get('tier1UnitMatrix', ()):
                if e.get('required') and e.get('requiredAssertionKind') != 'native-todo-or-skip':
                    items.append(dict(
                        id=e['targetId'],
                        boundTestFile=e.get('boundTestFile'),
                        boundCaseName=e.get('boundCaseName'),
                        subcaseToken=e.get('subcaseToken'),
                    ))
        for g in guards:
            if g.get('status') == 'active':
                items.append(dict(
                    id=g['guardId'],
                    boundTestFile=g.get('boundTestFile'),
                    boundCaseName=g.get('boundCaseName'),
                    subcaseToken=g.get('subcaseToken'),
                ))
        return items

    def _persist(new_guards: list[dict], extra_receipt: dict | None = None):
        if is_hardened and manifest is not None and files is not None and commit_meta is not None and receipts_doc is not None:
            manifest['coverageLedger']['regressionGuards'] = new_guards
            _sync_manifest_guard_index(manifest, ws)
            if extra_receipt is not None:
                ws_digest = compute_workspace_digest(manifest, ws)
                extra_receipt['workspaceDigest'] = ws_digest
                by_cmd = {r['command']: r for r in receipts_doc['receipts']}
                by_cmd[extra_receipt['command']] = extra_receipt
                receipts_doc['receipts'] = [by_cmd[k] for k in sorted(by_cmd)]
            updated_files = dict(files)
            updated_files['hardening-manifest.json'] = encode(manifest)
            updated_files['run-receipts.json'] = encode(receipts_doc)
            saved = save_hardening(ws, hdir, updated_files, expected_revision=commit_meta['revision'], check_workspace=False)
            return 'hardening', saved['revision']
        save_staged_guards(ws, new_guards)
        return 'staged', None

    if action == 'list':
        mod_filter = set(args.module or ())
        status_filter = 'active' if getattr(args, 'active_only', False) else getattr(args, 'status', 'all')
        combined = list(guards)
        if is_hardened:
            staged_extra = load_staged_guards(ws)
            known_ids = {g['guardId'] for g in combined}
            for sg in staged_extra:
                if sg['guardId'] not in known_ids:
                    combined.append(sg)
        filtered = [
            g for g in combined
            if (not mod_filter or g.get('moduleId') in mod_filter)
            and (status_filter == 'all' or g.get('status') == status_filter)
        ]
        print(json.dumps(dict(
            status='ok',
            storage='hardening' if is_hardened else 'staged',
            workspace=str(ws),
            count=len(filtered),
            guards=filtered,
        ), ensure_ascii=False, indent=2))
        return

    if action in ('add', 'ingest'):
        watched = sorted({w.strip() for w in (args.watch or ()) if isinstance(w, str) and w.strip()})
        if not watched:
            raise HardeningError('必须通过 --watch 指定至少一条受保护源文件路径')
        for wp in watched:
            relative_path(wp)
            if not (ws / wp).exists():
                raise HardeningError(f'受保护源文件路径不存在: {wp}')

        mod_id = args.module.strip()
        if not mod_id:
            raise HardeningError('--module 必须为非空模块标识')
        mod_by_id = {m['moduleId']: m for m in manifest['modules']} if manifest is not None else None
        target_hardening = is_hardened and mod_by_id is not None and mod_by_id.get(mod_id, {}).get('mode') == 'active-hardening'
        if is_hardened and mod_by_id is not None:
            if mod_id not in mod_by_id:
                raise HardeningError(f'硬化清单中不存在模块: {mod_id}')
            if target_hardening:
                for wp in watched:
                    if not is_module_controlled_path(wp, mod_by_id[mod_id]):
                        raise HardeningError(f'受保护路径 {wp} 不在模块 {mod_id} 受控路径范围内')

        wp_slug = _validate_workpack_slug(getattr(args, 'workpack', None))
        sub_tok = args.subcase_token.strip() if getattr(args, 'subcase_token', None) else None
        test_file = args.test_file.strip()
        case_name = args.case.strip()
        _verify_guard_test_binding(
            ws,
            test_file=test_file,
            case_name=case_name,
            subcase_token=sub_tok,
            existing_shared_items=_shared_items(),
        )

        existing_ids = {g['guardId'] for g in guards}
        if not target_hardening and is_hardened:
            existing_ids |= {g['guardId'] for g in load_staged_guards(ws)}
        gid = args.id.strip() if getattr(args, 'id', None) else _generate_guard_id(mod_id, case_name, existing_ids)
        if gid in existing_ids:
            raise HardeningError(f'回归防线标识已存在: {gid}')

        cmd_str = args.command.strip() if getattr(args, 'command', None) else _default_guard_command(test_file, manifest)
        stamp = now()
        entry = dict(
            guardId=gid,
            moduleId=mod_id,
            status='active',
            watchedPaths=watched,
            scenario=args.scenario.strip(),
            reason=args.reason.strip(),
            boundTestFile=test_file,
            boundCaseName=case_name,
            command=cmd_str,
            createdAt=stamp,
            updatedAt=stamp,
        )
        if sub_tok:
            entry['subcaseToken'] = sub_tok
        if wp_slug:
            entry['originWorkpack'] = wp_slug

        v_errs = validate_regression_guard(entry, mod_by_id=mod_by_id if target_hardening else None)
        if v_errs:
            raise HardeningError('\n'.join(v_errs))

        post_hoc = bool(getattr(args, 'post_hoc', False)) or action == 'ingest'
        extra_receipt = None
        if post_hoc:
            exit_code, dur_ms, out_tail, err_tail = _execute_host_command(ws, cmd_str)
            if exit_code != 0:
                raise HardeningError(
                    f'事后补录回归防线实跑未通过 (exitCode={exit_code}): {cmd_str}\n{(err_tail or out_tail).strip()}'
                )
            extra_receipt = dict(
                receiptId=f"rcpt-guard-{(commit_meta['revision'] + 1) if commit_meta else 1}",
                command=cmd_str,
                tier='guard',
                moduleIds=[mod_id],
                exitCode=0,
                executedAt=now(),
                durationMs=dur_ms,
                stdoutTail=out_tail,
                stderrTail=err_tail,
            )
            if wp_slug:
                _append_workpack_run_records(ws, [
                    dict(
                        type='receipt',
                        workpack=wp_slug,
                        testId=cmd_str,
                        command=cmd_str,
                        tier='guard',
                        moduleIds=[mod_id],
                        exitCode=0,
                        at=extra_receipt['executedAt'],
                        durationMs=dur_ms,
                    ),
                    dict(
                        type='batch',
                        workpack=wp_slug,
                        mode='post-hoc-guard',
                        passed=True,
                        executedCommands=1,
                        at=now(),
                    ),
                ])

        if target_hardening:
            guards.append(entry)
            storage_used, rev = _persist(guards, extra_receipt=extra_receipt)
        else:
            staged_list = load_staged_guards(ws)
            staged_list.append(entry)
            save_staged_guards(ws, staged_list)
            storage_used, rev = 'staged', None

        out = dict(status='added', storage=storage_used, postHoc=post_hoc, guard=entry)
        if rev is not None:
            out['revision'] = rev
        if extra_receipt is not None:
            out['receipt'] = extra_receipt
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return

    if action == 'merge':
        into_id = args.into.strip()
        from_ids = [f.strip() for f in (args.from_ids or ()) if isinstance(f, str) and f.strip()]
        if not into_id or not from_ids:
            raise HardeningError('merge 需要同时指定 --into 与至少一个 --from 防线标识')
        if into_id in set(from_ids):
            raise HardeningError('--into 新防线标识不得包含在 --from 旧防线列表中')

        by_id = {g['guardId']: g for g in guards}
        missing_from = [fid for fid in from_ids if fid not in by_id]
        if missing_from:
            raise HardeningError('未找到待合并的旧防线: ' + ', '.join(missing_from))

        stamp = now()
        if into_id not in by_id:
            if not (getattr(args, 'test_file', None) and getattr(args, 'case', None)):
                raise HardeningError(
                    f'目标防线 {into_id} 尚未登记；请先通过 guard add 创建，或在 merge 时一并传入 --test-file 与 --case'
                )
            first_old = by_id[from_ids[0]]
            mod_id = (args.module or first_old['moduleId']).strip()
            merged_watch = sorted({
                w for w in (args.watch or [wp for fid in from_ids for wp in by_id[fid].get('watchedPaths', ())])
                if w
            })
            tfile = args.test_file.strip()
            cname = args.case.strip()
            sub_tok = args.subcase_token.strip() if getattr(args, 'subcase_token', None) else None
            _verify_guard_test_binding(
                ws,
                test_file=tfile,
                case_name=cname,
                subcase_token=sub_tok,
                existing_shared_items=_shared_items(),
                exclude_guard_ids=set(from_ids),
            )
            cmd_str = args.command.strip() if getattr(args, 'command', None) else _default_guard_command(tfile, manifest)
            new_into = dict(
                guardId=into_id,
                moduleId=mod_id,
                status='active',
                watchedPaths=merged_watch,
                scenario=(args.scenario or f"合并防线 ({', '.join(from_ids)})").strip(),
                reason=(args.reason or first_old['reason']).strip(),
                boundTestFile=tfile,
                boundCaseName=cname,
                command=cmd_str,
                createdAt=stamp,
                updatedAt=stamp,
            )
            if sub_tok:
                new_into['subcaseToken'] = sub_tok
            guards.append(new_into)
            by_id[into_id] = new_into
        else:
            into_guard = by_id[into_id]
            if into_guard.get('status') != 'active':
                raise HardeningError(f'目标防线 {into_id} 非 active 状态，无法作为合并接收方')
            _verify_guard_test_binding(
                ws,
                test_file=into_guard['boundTestFile'],
                case_name=into_guard['boundCaseName'],
                subcase_token=into_guard.get('subcaseToken'),
                existing_shared_items=_shared_items(),
                exclude_guard_ids={into_id, *from_ids},
            )

        for fid in from_ids:
            old_g = by_id[fid]
            old_g['status'] = 'superseded'
            old_g['supersededBy'] = into_id
            old_g['updatedAt'] = stamp

        storage_used, rev = _persist(guards)
        out = dict(status='merged', storage=storage_used, into=by_id[into_id], supersededIds=from_ids)
        if rev is not None:
            out['revision'] = rev
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return

    if action == 'reanchor':
        gid = args.id.strip()
        target = next((g for g in guards if g['guardId'] == gid), None)
        if target is None:
            raise HardeningError(f'未找到回归防线: {gid}')
        if target.get('status') != 'active':
            raise HardeningError(f'仅允许对 active 防线执行路径重锚（当前状态: {target.get("status")}）')

        new_watch = sorted({w.strip() for w in (args.watch or ()) if isinstance(w, str) and w.strip()})
        if not new_watch:
            raise HardeningError('reanchor 需要通过 --watch 提供至少一条新的受保护路径')
        for wp in new_watch:
            relative_path(wp)
            if not (ws / wp).exists():
                raise HardeningError(f'重锚目标受保护源文件不存在: {wp}')

        if is_hardened and manifest is not None:
            mod = next((m for m in manifest['modules'] if m['moduleId'] == target['moduleId']), None)
            if mod is None or mod.get('mode') != 'active-hardening':
                raise HardeningError(f"防线所属模块 {target['moduleId']} 非 active-hardening 状态")
            other_owned = {
                p
                for om in manifest['modules']
                if om['moduleId'] != target['moduleId']
                for p in list(om.get('ownedPaths', ())) + list(om.get('pureKernelPaths', ()))
            } | {
                p
                for z in manifest.get('protectedZones', ())
                for p in z.get('paths', ())
            }
            mod_dirs = {
                posixpath.dirname(p)
                for p in list(mod.get('ownedPaths', ())) + list(mod.get('pureKernelPaths', ()))
                if posixpath.dirname(p)
            }
            for wp in new_watch:
                if wp in other_owned or any(wp.startswith(op.rstrip('/') + '/') for op in other_owned if op):
                    raise HardeningError(f'禁止将防线重锚至其他模块或保护禁区路径: {wp}')
                if not is_module_controlled_path(wp, mod):
                    if any(wp.startswith(d + '/') for d in mod_dirs):
                        if wp not in mod.setdefault('pureKernelPaths', []):
                            mod['pureKernelPaths'].append(wp)
                            mod['pureKernelPaths'].sort()
                    else:
                        raise HardeningError(f'重锚路径 {wp} 不在模块 {target["moduleId"]} 受控目录范围内')

        new_tfile = args.test_file.strip() if getattr(args, 'test_file', None) else target['boundTestFile']
        new_case = args.case.strip() if getattr(args, 'case', None) else target['boundCaseName']
        new_tok = args.subcase_token.strip() if getattr(args, 'subcase_token', None) else target.get('subcaseToken')
        _verify_guard_test_binding(
            ws,
            test_file=new_tfile,
            case_name=new_case,
            subcase_token=new_tok,
            existing_shared_items=_shared_items(),
            exclude_guard_ids={gid},
        )
        target['watchedPaths'] = new_watch
        target['boundTestFile'] = new_tfile
        target['boundCaseName'] = new_case
        if new_tok:
            target['subcaseToken'] = new_tok
        if getattr(args, 'command', None):
            target['command'] = args.command.strip()
        elif getattr(args, 'test_file', None):
            target['command'] = _default_guard_command(new_tfile, manifest)
        target['updatedAt'] = now()

        storage_used, rev = _persist(guards)
        out = dict(status='reanchored', storage=storage_used, guard=target)
        if rev is not None:
            out['revision'] = rev
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return

    if action == 'retire':
        gid = args.id.strip()
        reason = (args.reason or '').strip()
        if not reason:
            raise HardeningError('retire 必须通过 --reason 提供非空退役原因')
        target = next((g for g in guards if g['guardId'] == gid), None)
        if target is None:
            raise HardeningError(f'未找到回归防线: {gid}')
        target['status'] = 'retired'
        target['retiredReason'] = reason
        target['updatedAt'] = now()
        storage_used, rev = _persist(guards)
        out = dict(status='retired', storage=storage_used, guard=target)
        if rev is not None:
            out['revision'] = rev
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return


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
    p_run.add_argument('--metric', action='append', help='记录调优工作包基准指标（格式 <label>=<number>[unit]，可多次传入）')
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

    p_guard = sub.add_parser('guard', help='管理代码级回归防线（list / add / merge / reanchor / retire）')
    p_guard.add_argument('--workspace', default='.', help='目标仓库工作区根目录')
    p_guard.add_argument('--hardening-dir', help='硬化快照存储目录')
    p_guard.add_argument('--json', action='store_true', help='输出结构化 JSON')
    g_sub = p_guard.add_subparsers(dest='guard_action', required=True)

    def _add_shared_guard_opts(gp):
        gp.add_argument('--workspace', default=argparse.SUPPRESS, help='目标仓库工作区根目录')
        gp.add_argument('--hardening-dir', default=argparse.SUPPRESS, help='硬化快照存储目录')
        gp.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    g_ls = g_sub.add_parser('list', help='查询当前已登记的代码级回归防线')
    g_ls.add_argument('--module', action='append', help='按模块 ID 筛选（可多次传入）')
    g_ls_mode = g_ls.add_mutually_exclusive_group()
    g_ls_mode.add_argument('--status', choices=('active', 'superseded', 'retired', 'all'), default='all', help='按状态筛选')
    g_ls_mode.add_argument('--active-only', action='store_true', help='仅列出 active 生效防线（与 --status 互斥）')
    _add_shared_guard_opts(g_ls)

    g_add = g_sub.add_parser('add', aliases=['ingest'], help='登记代码级回归防线（支持 --post-hoc 热修事后实跑补录）')
    g_add.add_argument('--id', help='显式指定防线 ID（省略时自动生成 guard-<module>-<slug>）')
    g_add.add_argument('--module', required=True, help='所属模块 ID')
    g_add.add_argument('--watch', action='append', required=True, help='受保护源文件路径（可多次传入）')
    g_add.add_argument('--test-file', required=True, help='绑定的宿主原生测试文件路径')
    g_add.add_argument('--case', required=True, help='绑定的测试用例名（如 ClassName.test_xxx）')
    g_add.add_argument('--subcase-token', help='与其他靶点共用参数化测试函数时的差异化标识')
    g_add.add_argument('--command', help='显式宿主测试运行命令（省略时按技术栈自动推导）')
    g_add.add_argument('--scenario', required=True, help='一句话真实漏测触发场景')
    g_add.add_argument('--reason', required=True, help='防护原因与业务不变量说明')
    g_add.add_argument('--workpack', help='关联来源工作包名称')
    g_add_mode = g_add.add_mutually_exclusive_group()
    g_add_mode.add_argument('--post-hoc', action='store_true', help='热修事后补录模式：自动实跑取证并校验零退出码后入账')
    g_add_mode.add_argument('--skip-run', action='store_true', help='仅做静态强断言核验，不在登记时自动运行测试（与 --post-hoc 互斥）')
    _add_shared_guard_opts(g_add)

    g_merge = g_sub.add_parser('merge', help='将多条零散防线合并提炼至新防线并标记旧项 superseded')
    g_merge.add_argument('--into', required=True, help='合并接收方新防线 ID')
    g_merge.add_argument('--from', dest='from_ids', action='append', required=True, help='被取代的旧防线 ID（可多次传入）')
    g_merge.add_argument('--module', help='内联创建新防线时的模块 ID')
    g_merge.add_argument('--watch', action='append', help='内联创建新防线时的受保护源文件路径')
    g_merge.add_argument('--test-file', help='内联创建新防线时的原生测试文件路径')
    g_merge.add_argument('--case', help='内联创建新防线时的用例名称')
    g_merge.add_argument('--subcase-token', help='可选参数化子例标识')
    g_merge.add_argument('--command', help='可选显式测试命令')
    g_merge.add_argument('--scenario', help='合并后的概括场景说明')
    g_merge.add_argument('--reason', help='合并后的防护原因')
    _add_shared_guard_opts(g_merge)

    g_reanchor = g_sub.add_parser('reanchor', help='在受保护源文件重构迁移后平移防线监控路径与测试绑定')
    g_reanchor.add_argument('--id', required=True, help='待重锚的防线 ID')
    g_reanchor.add_argument('--watch', action='append', required=True, help='迁移后的新受保护源文件路径（可多次传入）')
    g_reanchor.add_argument('--test-file', help='可选更新绑定的测试文件路径')
    g_reanchor.add_argument('--case', help='可选更新绑定的用例名')
    g_reanchor.add_argument('--subcase-token', help='可选更新参数化子例标识')
    g_reanchor.add_argument('--command', help='可选更新测试运行命令')
    _add_shared_guard_opts(g_reanchor)

    g_retire = g_sub.add_parser('retire', help='显式退役已随业务下线的历史回归防线')
    g_retire.add_argument('--id', required=True, help='待退役的防线 ID')
    g_retire.add_argument('--reason', required=True, help='退役原因说明')
    _add_shared_guard_opts(g_retire)

    _bind(p_guard, cmd_guard)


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
        out_stream = sys.stdout if getattr(args, 'json', False) else sys.stderr
        print(json.dumps(dict(status='error', error=str(exc)), ensure_ascii=False, indent=2), file=out_stream)
        return 1


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    raise SystemExit(dispatch_hardening(args))


if __name__ == '__main__':
    main()
