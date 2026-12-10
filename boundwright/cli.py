"""Boundwright统一全局命令行入口（bw / boundwright）。

收敛分散的子目录脚本为直觉化顶层子命令：
- 上手与诊断组：doctor、status、open、install、uninstall、quickstart、playground
- 硬化与演进直达组：plan、route、record-run、verify、tighten、audit-packet、guard、diff
- 脱敏反馈组：feedback（status / terms / grant / revoke / report）
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import webbrowser

from . import __version__
from .bootstrap import BootstrapError, run_bootstrap
from .federation_kernel import (
    CONTRACT_KINDS,
    FederationError,
    add_peer_link,
    build_federation_view,
    discover_child_git_repos,
    join_registry_group,
    publish_peer_contract,
    remove_peer_item,
    resolve_workspace_group,
    write_group_manifest,
)
from .hook_runner import main as hook_main
from .installer import InstallerError, install_skills, uninstall_skills
from .intent_store import (
    BaselineMismatchError,
    IntentError,
    apply_intent,
    list_rationale_items,
    resolve_rationale_decisions_file,
)
from .mcp_server import main as mcp_main
from .paths import ensure_module_scripts_on_path
from .playground import PlaygroundError, initialize_playground
from .quickstart import QuickstartError, initialize_quickstart
from .server import (
    BlueprintLiveServer,
    ServerError,
    ensure_daemon_server,
    export_offline_html,
    probe_running_server,
    stop_running_server,
    sync_current_branch_slot,
)
from .workpacks import (
    FIX_MODES,
    WORKPACK_ADAPTERS,
    WORKPACK_GATES,
    WORKPACK_KINDS,
    WorkpackError,
    adapter_status,
    archive_workpack,
    complete_workpack,
    confirm_gate,
    create_workpack,
    export_workpack_audit_packet,
    get_workpack,
    list_workpacks,
    record_workpack_audit,
    sdd_config,
    update_sdd_config,
    update_workpack_context,
    workpack_status_line,
)
from .workspace_status import (
    format_doctor_text,
    format_status_text,
    inspect_workspace_status,
    locate_latest_blueprint,
    run_doctor,
)


def _is_interactive_tty(args: argparse.Namespace) -> bool:
    if getattr(args, 'json', False):
        return False
    in_tty = bool(getattr(sys.stdin, 'isatty', lambda: False)())
    out_tty = bool(getattr(sys.stdout, 'isatty', lambda: False)())
    return in_tty and out_tty


def _cmd_install(args: argparse.Namespace) -> int:
    try:
        result = install_skills(
            workspace=args.workspace,
            global_install=args.global_install,
            global_dir=args.global_dir,
            plugin_dir=args.plugin_dir,
            all_skills=args.all_skills,
            bind_local_checkout=args.bind_local_checkout,
            workpack_adapter=args.workpack_adapter,
            interactive=_is_interactive_tty(args),
            install_openspec=args.install_openspec,
            init_openspec=args.init_openspec,
            install_plugin=args.install_plugin,
        )
    except InstallerError as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"已安装至 ({result['mode']}): {result['targetRoot']}")
        for item in result['installedSkills']:
            print(f'  + {item}')
        optional = (result.get('onboarding') or {}).get('actions', {})
        for key, label in (('installOpenSpec', 'OpenSpec CLI'), ('initOpenSpec', 'OpenSpec 工作区'), ('installPlugin', '原生插件')):
            step = optional.get(key, {})
            if step.get('status') in ('installed', 'initialized'):
                print(f"  + {label}: {'已安装' if step['status'] == 'installed' else '已初始化'}")
        wp = result.get('workpackAdapter')
        if isinstance(wp, dict):
            print(f"  工作包适配器: {wp['selected']}")
            if not wp.get('prompted') and wp.get('recommendation'):
                print(f"  提示: {wp['recommendation']}")
            for w in wp.get('warnings') or ():
                print(f'  告警: {w}')
    return 0


def _cmd_uninstall(args: argparse.Namespace) -> int:
    try:
        result = uninstall_skills(
            workspace=args.workspace,
            global_install=args.global_install,
            global_dir=args.global_dir,
            plugin_dir=args.plugin_dir,
        )
    except InstallerError as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"已完成托管卸载 ({result['mode']}): 移除 {len(result['removed'])} 项，保留非托管 {len(result['skippedUnmanaged'])} 项")
    return 0


def _cmd_playground(args: argparse.Namespace) -> int:
    try:
        result = initialize_playground(output=args.output)
    except PlaygroundError as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"已在空目录初始化迷你存量靶场: {result['outputDir']}")
        print(f"  Git 初始提交: {result['initialCommit'] or '未启用'}")
        print(f"  实操导览手册: {result['guidePath']}")
        print('  立即体验三步曲:')
        for step in result['nextCommands']:
            print(f'    $ {step}')
    return 0


def _cmd_quickstart(args: argparse.Namespace) -> int:
    try:
        result = initialize_quickstart(Path(args.workspace), focus=args.focus)
    except QuickstartError as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"已初始化单模块极速破冰配置: {result['requestPath']}")
        print(f"  聚焦模块路径: {result['focusPath']}")
        periph = ', '.join(result['peripheralPaths']) if result['peripheralPaths'] else '（无其余顶层业务目录）'
        print(f'  自动隔离外围目录 (后续默认 L0 黑盒保护): {periph}')
        print(f"  下一步推荐提示词: {result['nextStep']['agentPrompt']}")
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    report = run_doctor(Path(args.workspace))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_doctor_text(report))
    return 0 if report['healthy'] else 1


def _cmd_status(args: argparse.Namespace) -> int:
    hdir = Path(args.hardening_dir) if args.hardening_dir else None
    bdir = Path(args.blueprint_dir) if args.blueprint_dir else None
    report = inspect_workspace_status(Path(args.workspace), hardening_dir=hdir, blueprint_dir=bdir)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_status_text(report))
    return 0


def _open_in_browser(url: str) -> bool:
    try:
        if webbrowser.open(url):
            return True
    except (webbrowser.Error, OSError):
        pass
    print(f'无法调用默认浏览器，请手动打开: {url}', file=sys.stderr)
    return False


def _cmd_open(args: argparse.Namespace) -> int:
    bdir = Path(args.blueprint_dir) if args.blueprint_dir else None
    info = locate_latest_blueprint(Path(args.workspace), explicit_dir=bdir)
    if info is None:
        payload = {
            'status': 'not-found',
            'workspace': str(Path(args.workspace).resolve()),
            'error': '当前工作区尚未生成 Statechart 蓝图快照（请先运行 bw quickstart 或 /bw 生成蓝图）',
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(payload['error'], file=sys.stderr)
        return 1

    opened = False
    if args.browser and info.get('inspectorHtml'):
        opened = _open_in_browser(Path(info['inspectorHtml']).resolve().as_uri())
    payload = {'status': 'ok', 'openedInBrowser': opened, **info}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"蓝图快照目录: {info['snapshotDir']}")
        if info.get('inspectorHtml'):
            print(f"离线把关台 (inspector.html): {info['inspectorHtml']}")
        if info.get('indexMd'):
            print(f"全景索引页 (index.md): {info['indexMd']}")
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    ensure_module_scripts_on_path('understanding-model', 'document-expression')
    from document_expression_api import blueprint_diff  # noqa: WPS433
    from understanding_model_api import ModelError  # noqa: WPS433

    try:
        old_ir = json.loads(Path(args.old_ir).read_text(encoding='utf-8'))
        new_ir = json.loads(Path(args.new_ir).read_text(encoding='utf-8'))
        diff = blueprint_diff(old_ir, new_ir)
    except (OSError, ValueError, ModelError) as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    print(json.dumps(diff, ensure_ascii=False, indent=2))
    return 1 if diff['hasRegression'] else 0


def _cmd_apply(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, 'json', False))
    ensure_module_scripts_on_path('understanding-model')
    from understanding_model_api import ModelError  # noqa: WPS433

    try:
        result = apply_intent(
            Path(args.workspace),
            args.intent_id,
            rebind_baseline=args.rebind_baseline,
            complete=args.complete,
        )
    except BaselineMismatchError as exc:
        payload = {
            'status': 'blocked-baseline',
            'intentId': args.intent_id,
            'error': str(exc),
            'baselineCheck': exc.details,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stdout if as_json else sys.stderr)
        return 1
    except (IntentError, ModelError) as exc:
        payload = {'status': 'error', 'intentId': args.intent_id, 'error': str(exc)}
        print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stdout if as_json else sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        intent = result['intent']
        print(f"意图单 {intent['intentId']} ({intent['kind']}): 状态={result['status']}")
        print(f"  标题: {intent['title']}")
        if isinstance(result.get('result'), dict) and result['result'].get('executionPacketPath'):
            print(f"  受控施工包: {result['result']['executionPacketPath']}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    ws = Path(args.workspace).resolve()
    try:
        if args.stop:
            res = stop_running_server(ws)
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                print(f"蓝图服务状态: {res['status']} ({ws})")
            return 0

        if args.sync_branch:
            sync_res = sync_current_branch_slot(ws)
            if args.json:
                print(json.dumps(sync_res, ensure_ascii=False, indent=2))
            else:
                print(f"已同步当前分支槽位: {sync_res['baseline']['branch']} ({sync_res['baseline']['slot']})")
            return 0

        if args.foreground:
            existing = probe_running_server(ws)
            if existing is not None:
                pub = {k: v for k, v in existing.items() if k != 'csrfToken'}
                out = {'status': 'running', 'reused': True, **pub}
                if args.browser:
                    out['openedInBrowser'] = _open_in_browser(out['url'])
                if args.json:
                    print(json.dumps(out, ensure_ascii=False, indent=2))
                else:
                    print(f"复用已存活的交互式蓝图服务: {out['url']} (PID={out['pid']})")
                return 0
            srv = BlueprintLiveServer(ws, port=args.port)
            if args.browser:
                _open_in_browser(srv.url)
            if not args.json:
                print(f'Boundwright 交互式蓝图服务已启动: {srv.url} (按 Ctrl+C 停止)', flush=True)
            srv.serve_forever()
            return 0

        res = ensure_daemon_server(ws, port=args.port)
        if args.browser:
            res = {**res, 'openedInBrowser': _open_in_browser(res['url'])}
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            tag = '复用已有实例' if res['reused'] else '新启动守护进程'
            print(f"交互式蓝图服务就绪 ({tag}): {res['url']} (PID={res['pid']})")
        return 0
    except (ServerError, OSError) as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


def _cmd_export_html(args: argparse.Namespace) -> int:
    try:
        res = export_offline_html(Path(args.workspace), output_path=args.output)
    except (ServerError, OSError) as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"已导出单文件零外部请求离线蓝图: {res['outputPath']} ({res['bytes']} bytes)")
    return 0


def _cmd_bootstrap(args: argparse.Namespace) -> int:
    try:
        res = run_bootstrap(
            Path(args.workspace),
            auto_host=bool(args.auto_host),
            start_server=args.serve,
            port=args.port,
            workpack_adapter=args.workpack_adapter,
            interactive=_is_interactive_tty(args),
            install_openspec=args.install_openspec,
            init_openspec=args.init_openspec,
            install_plugin=args.install_plugin,
            group_mode=bool(getattr(args, 'group', False)),
            group_id=getattr(args, 'group_id', None),
            group_name=getattr(args, 'group_name', None),
        )
    except BootstrapError as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif res.get('status') == 'bootstrapped-group':
        grp = res['group']
        print(f"已完成多仓项目组自举: {grp['name']} ({grp['groupId']}) · 成员 {len(res['members'])} 个")
        for m_res in res['members']:
            w = m_res['workspace']
            print(f"  + [{w.get('alias') or w['name']}] {w['path']} (分支: {w.get('branch')})")
        if res.get('server'):
            print(f"  + 交互式蓝图实时服务: {res['server']['url']}")
        for warning in res['warnings']:
            print(f'  告警: {warning}')
    else:
        print(f"已完成一键自举绑定: {res['workspace']['path']} (分支: {res['workspace']['branch']})")
        for m in res['hostMounts']:
            print(f"  + [{m['target']}] {m['status']} {m.get('root', '')}".rstrip())
        actions = res['onboarding']['actions']
        if actions['installOpenSpec']['status'] == 'installed':
            print('  + OpenSpec CLI: 已安装')
        if actions['initOpenSpec']['status'] == 'initialized':
            print('  + OpenSpec 工作区: 已初始化')
        wp = res.get('workpackAdapter')
        if isinstance(wp, dict):
            print(f"  + 工作包适配器: {wp['selected']}")
            if not wp.get('prompted') and wp.get('recommendation'):
                print(f"    提示: {wp['recommendation']}")
        if res.get('server'):
            print(f"  + 交互式蓝图实时服务: {res['server']['url']}")
        for warning in res['warnings']:
            print(f'  告警: {warning}')
    return 0


def _cmd_workpack(args: argparse.Namespace) -> int:
    ws = Path(args.workspace).resolve()
    action = args.workpack_action or 'list'
    as_json = bool(getattr(args, 'json', False))
    try:
        if action == 'list':
            items = list_workpacks(ws)
            adp = adapter_status(ws)
            sdd = sdd_config(ws)
            if as_json:
                print(
                    json.dumps(
                        {
                            'status': 'ok',
                            'workspace': str(ws),
                            'workpackAdapter': adp,
                            'sddConfig': sdd,
                            'workpacks': items,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print(f"工作包适配器: {adp['selected']} ({ws})")
                if not items:
                    print('暂无已立项工作包')
                for item in items:
                    print('  ' + workpack_status_line(item))
            return 0

        if action == 'config':
            role_models: dict[str, str] = {}
            for rk, attr in (
                ('architect', 'architect_model'),
                ('executor', 'executor_model'),
                ('auditor', 'auditor_model'),
            ):
                rv = getattr(args, attr, None)
                if isinstance(rv, str) and rv.strip():
                    role_models[rk] = rv.strip()
            has_mutation = any([
                getattr(args, 'adapter', None) is not None,
                getattr(args, 'root', None) is not None,
                getattr(args, 'auto_sync_openspec', None) is not None,
                bool(getattr(args, 'sync_openspec', False)),
                bool(getattr(args, 'sync_guidance', False)),
                bool(role_models),
            ])
            if has_mutation:
                res = update_sdd_config(
                    ws,
                    adapter=getattr(args, 'adapter', None),
                    root=getattr(args, 'root', None),
                    auto_sync_openspec=getattr(args, 'auto_sync_openspec', None),
                    sync_openspec=bool(getattr(args, 'sync_openspec', False)),
                    sync_guidance=bool(getattr(args, 'sync_guidance', False)),
                    role_models=role_models or None,
                    source='cli',
                )
            else:
                res = {
                    'status': 'ok',
                    'workspace': str(ws),
                    'sddConfig': sdd_config(ws),
                    'workpackAdapter': adapter_status(ws),
                    'syncedChanges': [],
                    'syncedWorkpacks': [],
                    'guidance': None,
                }
            if as_json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                sc = res['sddConfig']
                print(f"SDD 适配器: {sc['adapter']} (来源: {sc['source']}, 工作区: {ws})")
                print(f"  内置承载根目录: {sc['builtinRoot']}")
                print(f"  OpenSpec 自动纳管: {'开启' if sc['autoSyncOpenspec'] else '关闭'}")
                print(f"  OpenSpec 托管指引: {'已同步' if sc['openspecGuidanceSynced'] else '未同步'}")
                if res.get('syncedChanges'):
                    print(f"  本次新纳管变更: {', '.join(res['syncedChanges'])}")
                if isinstance(res.get('guidance'), dict):
                    print(f"  指引同步文件: {res['guidance']['configPath']}")
            return 0

        if action == 'show':
            wp = get_workpack(ws, args.name)
            if as_json:
                print(json.dumps(wp, ensure_ascii=False, indent=2))
            else:
                print(workpack_status_line(wp))
                print(f"  位置: {wp['location']} (适配器: {wp['adapter']})")
                print(f"  影响模块: {', '.join(wp['impactModuleIds']) or '未指定'}")
                if wp.get('painPoint'):
                    print(f"  痛点原声: {wp['painPoint']}")
                if wp.get('attachments'):
                    print(f"  现场截图: {', '.join(a['path'] for a in wp['attachments'])}")
                rel = wp.get('relations') or {}
                if rel.get('blockedBy'):
                    print(f"  前置阻塞: {', '.join(rel['blockedBy'])}")
                if rel.get('supersedes'):
                    print(f"  替代自: {', '.join(rel['supersedes'])}")
                if rel.get('supersededBy'):
                    print(f"  已并入: {rel['supersededBy']}")
                if wp.get('archiveReason'):
                    print(f"  归档说明: {wp['archiveReason']}")
                if wp.get('confirmedRationale'):
                    for cr in wp['confirmedRationale']:
                        parts = [f"{k}={cr[k]}" for k in ('solution', 'design') if cr.get(k)]
                        if parts:
                            print(f"  已确认脉络 ({cr['moduleName']}): {'；'.join(parts)}")
                if wp['blockers']:
                    print(f"  待处理: {'；'.join(wp['blockers'])}")
                print(f"  下一步: {wp['nextStep']}")
            return 0

        if action == 'new':
            origin = {
                'moduleIds': args.module or [],
                'refs': args.ref or [],
                'summary': args.summary or '',
            }
            fix_mode = (
                'escaped'
                if getattr(args, 'escaped', False)
                else ('post-hoc' if getattr(args, 'post_hoc', False) else getattr(args, 'fix_mode', None))
            )
            att_inputs = [{'sourcePath': p} for p in (getattr(args, 'attachment', None) or ())]
            wp = create_workpack(
                ws,
                title=args.title,
                kind=args.kind,
                name=args.name,
                origin=origin,
                impact_module_ids=args.module,
                adapter=args.adapter,
                fix_mode=fix_mode,
                pain_point=getattr(args, 'pain_point', None),
                attachments=att_inputs or None,
                blocked_by=getattr(args, 'blocked_by', None),
                supersedes=getattr(args, 'supersedes', None),
                archive_superseded=bool(getattr(args, 'archive_superseded', False)),
            )
            if as_json:
                print(json.dumps({'status': 'created', 'workpack': wp}, ensure_ascii=False, indent=2))
            else:
                print('已立项: ' + workpack_status_line(wp))
                print(f"  位置: {wp['location']}")
                print(f"  下一步: {wp['nextStep']}")
            return 0

        if action == 'context':
            att_inputs = [{'sourcePath': p} for p in (getattr(args, 'attachment', None) or ())]
            blocked_arg = [] if getattr(args, 'clear_blocked_by', False) else getattr(args, 'blocked_by', None)
            wp = update_workpack_context(
                ws,
                args.name,
                pain_point=getattr(args, 'pain_point', None),
                attachments=att_inputs or None,
                blocked_by=blocked_arg,
            )
            if as_json:
                print(json.dumps({'status': 'ok', 'workpack': wp}, ensure_ascii=False, indent=2))
            else:
                print('已更新工作包上下文: ' + workpack_status_line(wp))
            return 0

        if action == 'archive':
            res_mode = 'superseded' if getattr(args, 'into', None) else 'cancelled'
            wp = archive_workpack(
                ws,
                args.name,
                resolution=res_mode,
                superseded_by=getattr(args, 'into', None),
                reason=getattr(args, 'reason', None),
                by=getattr(args, 'by', None),
            )
            if as_json:
                print(json.dumps({'status': 'archived', 'workpack': wp}, ensure_ascii=False, indent=2))
            else:
                print('已归档工作包: ' + workpack_status_line(wp))
                if wp.get('archiveReason'):
                    print(f"  说明: {wp['archiveReason']}")
            return 0

        if action == 'confirm':
            wp = confirm_gate(ws, args.name, args.gate, by=args.by)
            if as_json:
                print(json.dumps({'status': 'ok', 'workpack': wp}, ensure_ascii=False, indent=2))
            else:
                print(f"已确认门禁 ({args.gate}): " + workpack_status_line(wp))
                print(f"  下一步: {wp['nextStep']}")
            return 0

        if action == 'complete':
            wp = complete_workpack(ws, args.name)
            if as_json:
                print(json.dumps({'status': 'completed', 'workpack': wp}, ensure_ascii=False, indent=2))
            else:
                print('已完成验收归档: ' + workpack_status_line(wp))
            return 0

        if action == 'audit':
            if getattr(args, 'export', None) is not None:
                exp_arg = None if args.export == '__default__' else args.export
                exp_res = export_workpack_audit_packet(ws, args.name, output_path=exp_arg)
                if as_json:
                    print(json.dumps(exp_res, ensure_ascii=False, indent=2))
                else:
                    print(f"已导出工作包增量盲审包: {exp_res['packetPath']} (变更文件 {exp_res['changedFileCount']} 个)")
                return 0
            if getattr(args, 'verdict', None):
                wp = record_workpack_audit(
                    ws,
                    args.name,
                    verdict=args.verdict,
                    scenarios=getattr(args, 'scenario', None),
                    blocking_findings=getattr(args, 'finding', None),
                    summary=getattr(args, 'summary', None),
                    auditor=getattr(args, 'auditor', None),
                )
                if as_json:
                    print(json.dumps({'status': 'recorded', 'workpack': wp}, ensure_ascii=False, indent=2))
                else:
                    ba = wp.get('blindAudit') or {}
                    print(f"已登记独立盲审回执 ({ba.get('status')}): " + workpack_status_line(wp))
                return 0
            wp = get_workpack(ws, args.name)
            if as_json:
                print(
                    json.dumps(
                        {
                            'status': 'ok',
                            'workpack': wp['name'],
                            'requiresBlindAudit': wp.get('requiresBlindAudit'),
                            'blindAudit': wp.get('blindAudit'),
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                ba = wp.get('blindAudit')
                print(f"工作包 {wp['name']} 盲审状态: {(ba or {}).get('status') or '无需盲审'}")
            return 0
    except WorkpackError as exc:
        err_payload = {'status': 'error', 'code': exc.code, 'error': str(exc), **exc.details}
        print(
            json.dumps(err_payload, ensure_ascii=False, indent=2),
            file=sys.stdout if as_json else sys.stderr,
        )
        return 1
    return 1


def _cmd_rationale(args: argparse.Namespace) -> int:
    ws = Path(args.workspace).resolve()
    action = args.rationale_action or 'list'
    as_json = bool(getattr(args, 'json', False))
    ensure_module_scripts_on_path('understanding-model')
    from understanding_model_api import ModelError  # noqa: WPS433
    try:
        if action == 'list':
            report = list_rationale_items(
                ws,
                module_ids=getattr(args, 'module', None),
                pending_only=bool(getattr(args, 'pending', False)),
            )
            if as_json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                if not report['hasRationale']:
                    print(f'当前工作区尚未建立设计脉络投影 ({ws})')
                    return 0
                s = report['summary']
                print(
                    f"设计脉络摘要: 待确认 {s.get('pendingCount', 0)} "
                    f"(推测 {s.get('inferredCount', 0)} / 冲突 {s.get('conflictCount', 0)}) · "
                    f"过期文档 {s.get('staleDocCount', 0)} · 旧方案残留 {s.get('residueCount', 0)}"
                )
                for item in report['items']:
                    print(
                        f"  [{item['status']}] {item['moduleName']}·{item['layer']} "
                        f"({item['targetId'] or 'default'}): {item['statement'] or item['missingReason'] or ''}"
                    )
                    if item['evidenceSummary']:
                        print(f"    证据: {item['evidenceSummary']}")
            return 0

        if action == 'resolve':
            applied = resolve_rationale_decisions_file(ws, args.file)
            if as_json:
                print(json.dumps(applied, ensure_ascii=False, indent=2))
            else:
                res = applied.get('result') or {}
                print(
                    f"已执行设计脉络对齐意图单 {applied['intent']['intentId']}: "
                    f"蓝图 r{res.get('blueprintRevision')} · 剩余待确认 {res.get('remainingPendingRationaleCount', 0)}"
                )
            return 0
    except BaselineMismatchError as exc:
        err_payload = {
            'status': 'blocked-baseline',
            'error': str(exc),
            'baselineCheck': exc.details,
        }
        print(
            json.dumps(err_payload, ensure_ascii=False, indent=2),
            file=sys.stdout if as_json else sys.stderr,
        )
        return 1
    except (IntentError, ModelError) as exc:
        err_payload = {'status': 'error', 'error': str(exc)}
        print(
            json.dumps(err_payload, ensure_ascii=False, indent=2),
            file=sys.stdout if as_json else sys.stderr,
        )
        return 1
    return 1


def _cmd_group(args: argparse.Namespace) -> int:
    ws = Path(args.workspace).resolve()
    action = args.group_action or 'show'
    as_json = bool(getattr(args, 'json', False))
    try:
        if action == 'show':
            grp = resolve_workspace_group(ws)
            payload = {'status': 'ok', 'workspace': str(ws), 'group': grp}
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            elif grp is None:
                print(f'当前工作区尚未加入任何项目组: {ws}')
            else:
                print(f"项目组: {grp['name']} ({grp['groupId']}, 来源: {grp['source']})")
                for m in grp['members']:
                    print(f"  - {m['repo']}: {m['path']} (分支: {m.get('branch') or '未知'})")
            return 0

        if action == 'init':
            children = discover_child_git_repos(ws)
            if not children:
                raise FederationError(f'在目录 {ws} 下未发现独立 Git 子仓库')
            gid = args.group_id or ws.name
            grp = write_group_manifest(
                ws,
                group_id=gid,
                name=args.name or gid,
                members=[{'repo': c['repo'], 'path': c['relPath']} for c in children],
            )
            for m in grp['members']:
                if m.get('exists'):
                    join_registry_group(m['path'], group_id=grp['groupId'], alias=m['repo'], group_name=grp['name'])
            payload = {'status': 'initialized', 'group': grp}
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"已初始化项目组清单: {grp['manifestPath']} ({len(grp['members'])} 个子仓库)")
            return 0

        if action == 'join':
            entry = join_registry_group(
                ws,
                group_id=args.group_id,
                alias=args.alias,
                group_name=args.name,
                role=args.role,
            )
            grp = resolve_workspace_group(ws)
            payload = {'status': 'joined', 'workspace': entry, 'group': grp}
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"已将 {ws} 编入项目组 {entry['groupId']}（别名: {entry['alias']}）")
            return 0
    except FederationError as exc:
        err = {'status': 'error', 'error': str(exc)}
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stdout if as_json else sys.stderr)
        return 1
    return 1


def _cmd_peer(args: argparse.Namespace) -> int:
    ws = Path(args.workspace).resolve()
    action = args.peer_action or 'list'
    as_json = bool(getattr(args, 'json', False))
    try:
        if action == 'list':
            view = build_federation_view(ws)
            payload = {'status': 'ok', 'workspace': str(ws), 'federation': view}
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(
                    f"跨仓契约视图 ({view['repo']}): "
                    f"公开契约 {len(view['publishedContracts'])} 项 · "
                    f"消费对端 {len(view['peerLinks'])} 项 · "
                    f"下游消费方 {len(view['consumedByPeers'])} 项"
                )
                for lk in view['peerLinks']:
                    pref = lk['peerRef']
                    target_str = f"{pref['repo']}:{pref['moduleId']}" + (f"#{pref['contractId']}" if pref.get('contractId') else '')
                    print(f"  -> [{lk['status']}] {lk['localModuleId']} 消费 {target_str} ({lk['linkId']})")
                for cb in view['consumedByPeers']:
                    print(f"  <- 被下游 {cb['repo']}:{cb['callerModuleId']} 消费本仓模块 {cb['targetModuleId']}")
            return 0

        if action == 'publish':
            contract = publish_peer_contract(
                ws,
                contract_id=args.contract,
                module_id=args.module,
                kind=args.kind,
                title=args.title or '',
                paths=args.path,
                summary=args.summary or '',
            )
            payload = {'status': 'published', 'workspace': str(ws), 'contract': contract}
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"已登记公开契约面: {contract['contractId']} (所属模块: {contract['moduleId']})")
            return 0

        if action == 'link':
            link = add_peer_link(
                ws,
                local_module_id=args.module,
                target_spec_or_repo=args.to,
                title=args.title or '',
                link_id=args.link_id,
                repo_rel_path=args.repo_path,
            )
            payload = {'status': 'linked', 'workspace': str(ws), 'link': link}
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"已登记跨仓消费链接: {link['linkId']} -> {args.to}")
            return 0

        if action == 'remove':
            res = remove_peer_item(ws, link_id=args.link_id, contract_id=args.contract_id)
            payload = {'status': 'removed', 'workspace': str(ws), 'removedCount': res['removedCount']}
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"已移除跨仓配置项 {res['removedCount']} 条")
            return 0
    except FederationError as exc:
        err = {'status': 'error', 'error': str(exc)}
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stdout if as_json else sys.stderr)
        return 1
    return 1


def _cmd_mcp_serve(args: argparse.Namespace) -> int:
    argv = ['--workspace', args.workspace] if args.workspace else []
    return int(mcp_main(argv))


def _cmd_hook(args: argparse.Namespace) -> int:
    argv: list[str] = []
    if args.event:
        argv.append(args.event)
    if args.workspace:
        argv.extend(['--workspace', args.workspace])
    return int(hook_main(argv))


def _cmd_hardening(args: argparse.Namespace) -> int:
    ensure_module_scripts_on_path('understanding-model', 'document-expression', 'repo-hardening')
    import hardening_cli  # noqa: WPS433

    return int(hardening_cli.dispatch_hardening(args))


def _cmd_feedback(args: argparse.Namespace) -> int:
    ensure_module_scripts_on_path('issue-feedback')
    import consent_store  # noqa: WPS433
    import issue_reporter  # noqa: WPS433

    action = args.feedback_action or 'status'
    json_flag = ['--json'] if getattr(args, 'json', False) else []
    if action == 'report':
        argv: list[str] = ['--workspace', args.workspace, '--fault', args.fault, *json_flag]
        if args.model:
            argv.extend(['--model', args.model])
        if args.confirm:
            argv.extend(['--confirm', args.confirm])
        if args.cooldown_seconds is not None:
            argv.extend(['--cooldown-seconds', str(args.cooldown_seconds)])
        return int(issue_reporter.main(argv))

    if action == 'terms':
        return int(consent_store.main(['terms', *json_flag]))
    if action == 'status':
        return int(consent_store.main(['status', '--workspace', args.workspace, *json_flag]))
    if action == 'grant':
        argv = [
            'grant',
            '--workspace',
            args.workspace,
            '--mode',
            args.mode,
            '--terms-version',
            args.terms_version,
            '--target-repo',
            args.target_repo,
            *json_flag,
        ]
        if args.agree_terms:
            argv.append('--agree-terms')
        return int(consent_store.main(argv))
    if action == 'revoke':
        return int(consent_store.main(['revoke', '--workspace', args.workspace, *json_flag]))
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='bw',
        description='Boundwright：零依赖 Statechart 蓝图、Mini-TLC 秒验与原生仓库硬化 CLI',
    )
    parser.add_argument('--version', action='version', version=f'bw {__version__}')
    sub = parser.add_subparsers(dest='command', required=True)

    p_inst = sub.add_parser('install', help='将技能集非破坏性安装至工作区 .agents/skills/、全局目录或原生插件包目录')
    p_inst.add_argument('--workspace', default='.', help='目标业务仓库根目录（默认当前目录）')
    p_inst.add_argument('--global', dest='global_install', action='store_true', help='安装至用户全局 ~/.agents/skills/ 目录')
    p_inst.add_argument('--global-dir', help='覆盖全局技能目录路径（测试或自定义宿主目录）')
    p_inst.add_argument('--plugin-dir', help='导出完整原生 Agent 插件包（含 plugin.json 与 assets/logo.svg）至目标目录')
    p_inst.add_argument('--all-skills', action='store_true', help='同时展开全部 6 个底层子模块为独立技能目录')
    p_inst.add_argument('--bind-local-checkout', action='store_true', help='写入本机 Python 解释器与源码绝对回退路径（适合本机个人开发）')
    p_inst.add_argument(
        '--workpack-adapter',
        choices=('auto', *WORKPACK_ADAPTERS),
        default='auto',
        help='工作包承载适配器：auto（自动检测并推荐 OpenSpec）/ openspec / builtin',
    )
    p_inst.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_inst.set_defaults(handler=_cmd_install)

    p_uninst = sub.add_parser('uninstall', help='校验托管签名后安全移除 Boundwright 技能目录，完整保留第三方自定义技能')
    p_uninst.add_argument('--workspace', default='.', help='目标业务仓库根目录')
    p_uninst.add_argument('--global', dest='global_install', action='store_true', help='从全局 ~/.agents/skills/ 卸载')
    p_uninst.add_argument('--global-dir', help='覆盖全局技能目录路径')
    p_uninst.add_argument('--plugin-dir', help='卸载已导出的原生插件包目录')
    p_uninst.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_uninst.set_defaults(handler=_cmd_uninstall)

    p_doc = sub.add_parser('doctor', help='检查 Python 版本、沙箱 Git、离线把关台模板与技能挂载健康度')
    p_doc.add_argument('--workspace', default='.', help='目标工作区根目录（默认当前目录）')
    p_doc.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_doc.set_defaults(handler=_cmd_doctor)

    p_st = sub.add_parser('status', help='探测目标工作区所处生命周期阶段、漂移模块与唯一推荐下一步')
    p_st.add_argument('--workspace', default='.', help='目标工作区根目录（默认当前目录）')
    p_st.add_argument('--hardening-dir', help='显式指定硬化快照目录')
    p_st.add_argument('--blueprint-dir', help='显式指定蓝图快照目录')
    p_st.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_st.set_defaults(handler=_cmd_status)

    p_pg = sub.add_parser('playground', help='在空目录一键初始化零依赖迷你存量靶场（含 Git 基准提交与 3 分钟实操手册）')
    p_pg.add_argument('--output', help='指定空目录路径（省略时自动创建系统临时目录）')
    p_pg.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_pg.set_defaults(handler=_cmd_playground)

    p_qs = sub.add_parser('quickstart', help='锁定单一业务子目录生成紧凑预算破冰配置，自动隔离外围目录为 L0 黑盒')
    p_qs.add_argument('--focus', required=True, help='聚焦的单个业务子目录相对路径（如 orders 或 src/orders）')
    p_qs.add_argument('--workspace', default='.', help='目标业务仓库根目录（默认当前目录）')
    p_qs.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_qs.set_defaults(handler=_cmd_quickstart)

    p_open = sub.add_parser('open', help='定位（或可选调用浏览器打开）最新离线把关台 inspector.html 与 index.md')
    p_open.add_argument('--workspace', default='.', help='目标工作区根目录')
    p_open.add_argument('--blueprint-dir', help='显式指定蓝图快照目录')
    p_open.add_argument('--browser', action='store_true', help='同时调用宿主默认浏览器打开 inspector.html')
    p_open.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_open.set_defaults(handler=_cmd_open)

    p_diff = sub.add_parser('diff', help='对比两份 statechart-ir.json 的演进进展与架构退步账单')
    p_diff.add_argument('--old-ir', required=True, help='基线 statechart-ir.json 路径')
    p_diff.add_argument('--new-ir', required=True, help='最新 statechart-ir.json 路径')
    p_diff.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_diff.set_defaults(handler=_cmd_diff)

    p_apply = sub.add_parser('apply', help='校验 Git 分支与源码基准后受控执行蓝图操作意图单（ACT-xxxx）')
    p_apply.add_argument('intent_id', help='意图单标识（如 ACT-0001）')
    p_apply.add_argument('--workspace', default='.', help='目标业务仓库根目录（默认当前目录）')
    p_apply.add_argument('--rebind-baseline', action='store_true', help='经用户确认后将意图单重绑至当前分支与源码基准再执行')
    p_apply.add_argument('--complete', action='store_true', help='编码与最小回归完成后封存意图单并生成转绿演进战报')
    p_apply.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_apply.set_defaults(handler=_cmd_apply)

    p_serve = sub.add_parser('serve', help='启动或幂等复用本机零依赖动态交互式蓝图守护服务（HTTP + SSE）')
    p_serve.add_argument('--workspace', default='.', help='目标业务仓库根目录（默认当前目录）')
    p_serve.add_argument('--port', type=int, default=0, help='指定本机监听端口（默认 0 自动分配空闲端口）')
    serve_mode = p_serve.add_mutually_exclusive_group()
    serve_mode.add_argument('--daemon', action='store_true', help='以独立后台守护进程启动并立即返回（默认行为）')
    serve_mode.add_argument('--foreground', action='store_true', help='在前台阻塞运行服务')
    serve_mode.add_argument('--stop', action='store_true', help='停止当前工作区存活的后台蓝图服务')
    serve_mode.add_argument('--sync-branch', action='store_true', help='将蓝图快照同步绑定至当前 Git 分支槽位')
    p_serve.add_argument('--browser', action='store_true', help='启动后自动调用系统默认浏览器打开')
    p_serve.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_serve.set_defaults(handler=_cmd_serve)

    p_exp = sub.add_parser('export-html', help='将最新蓝图快照编译导出为零外部网络请求的单文件离线 HTML')
    p_exp.add_argument('--workspace', default='.', help='目标业务仓库根目录（默认当前目录）')
    p_exp.add_argument('--output', help='离线 HTML 输出路径（默认 .boundwright/exports/inspector-offline.html）')
    p_exp.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_exp.set_defaults(handler=_cmd_export_html)

    p_boot = sub.add_parser('bootstrap', help='一键自检环境、自动探测宿主挂载原生插件/技能并注册当前业务仓库')
    p_boot.add_argument('--workspace', default='.', help='目标业务仓库根目录（默认当前目录）')
    p_boot.add_argument(
        '--auto-host',
        action=argparse.BooleanOptionalAction,
        default=True,
        help='探测宿主并安装工作区技能。首次挂载原生插件需另外确认（默认开启）',
    )
    p_boot.add_argument(
        '--workpack-adapter',
        choices=('auto', *WORKPACK_ADAPTERS),
        default='auto',
        help='工作包承载适配器：auto（自动检测并推荐 OpenSpec）/ openspec / builtin',
    )
    p_boot.add_argument('--serve', action='store_true', help='同时在后台幂等启动或复用 bw serve 实时蓝图服务')
    p_boot.add_argument('--port', type=int, default=0, help='指定后台蓝图服务端口（默认自动分配）')
    p_boot.add_argument('--group', action='store_true', help='针对含多个独立 Git 子仓库的父目录初始化项目组并逐子仓独立自举')
    p_boot.add_argument('--group-id', help='项目组逻辑标识（配合 --group 使用，默认取父目录名）')
    p_boot.add_argument('--group-name', help='项目组显示名称（配合 --group 使用）')
    p_boot.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_boot.set_defaults(handler=_cmd_bootstrap)

    for setup_parser in (p_inst, p_boot):
        setup_parser.add_argument('--install-openspec', action='store_true', help='确认安装 OpenSpec CLI')
        setup_parser.add_argument('--init-openspec', action='store_true', help='确认在目标仓库初始化 OpenSpec')
        setup_parser.add_argument('--install-plugin', action='store_true', help='确认挂载受支持宿主的Boundwright原生插件')

    p_wp = sub.add_parser(
        'workpack',
        help='管理 SDD + TDD 工作包与轨道演进（list / show / config / new / context / confirm / complete / archive）',
    )
    p_wp.add_argument('--workspace', default='.', help='目标业务仓库根目录（默认当前目录）')
    p_wp.add_argument('--json', action='store_true', help='输出结构化 JSON')
    wp_sub = p_wp.add_subparsers(dest='workpack_action', required=True)

    wp_ls = wp_sub.add_parser('list', help='列出当前工作区全部工作包及所处阶段')
    wp_ls.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    wp_ls.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    wp_cfg = wp_sub.add_parser('config', help='查看或配置工作区 SDD 适配器、OpenSpec 自动纳管与协作指引同步')
    wp_cfg.add_argument('--adapter', choices=WORKPACK_ADAPTERS, help='切换工作区工作包适配器：openspec / builtin')
    wp_cfg.add_argument('--root', help='配置内置工作包承载相对根目录（如 .boundwright/workpacks/items）')
    wp_cfg.add_argument(
        '--auto-sync-openspec',
        action=argparse.BooleanOptionalAction,
        default=None,
        help='开启或关闭 openspec/changes/* 自动幂等纳管（默认开启）',
    )
    wp_cfg.add_argument('--sync-openspec', action='store_true', help='立即扫描并幂等纳管存量 openspec/changes/* 变更')
    wp_cfg.add_argument(
        '--sync-guidance',
        '--inject-guidance',
        dest='sync_guidance',
        action='store_true',
        help='向 openspec/config.yaml 非破坏性注入Boundwright托管协作指引',
    )
    wp_cfg.add_argument('--architect-model', help='可选：评估/规格架构子代理推荐模型（如 inherit / pro）')
    wp_cfg.add_argument('--executor-model', help='可选：测试与施工执行子代理推荐模型（如 flash / inherit）')
    wp_cfg.add_argument('--auditor-model', help='可选：无上下文独立盲审子代理推荐模型（如 inherit / pro）')
    wp_cfg.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    wp_cfg.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    wp_show = wp_sub.add_parser('show', help='查看单个工作包的阶段、门禁、任务进度与证据详情')
    wp_show.add_argument('name', help='工作包名称（slug）')
    wp_show.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    wp_show.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    wp_new = wp_sub.add_parser('new', help='立项新功能、偏差修复、模块硬化、性能调优或内聚重构工作包')
    wp_new.add_argument('--title', required=True, help='工作包面向人的标题')
    wp_new.add_argument('--kind', choices=WORKPACK_KINDS, required=True, help='工作包类型：feature / fix / harden / tune / refactor')
    wp_new_mode = wp_new.add_mutually_exclusive_group()
    wp_new_mode.add_argument('--escaped', action='store_true', help='将 fix 工作包标记为真实场景漏测（启用单次确认快车道与资产入账校验）')
    wp_new_mode.add_argument('--post-hoc', action='store_true', help='将 fix 工作包标记为热修事后补录（免除前置红灯要求）')
    wp_new_mode.add_argument('--fix-mode', choices=FIX_MODES, help='显式指定 fix 子模式：standard / escaped / post-hoc')
    wp_new.add_argument('--name', help='显式工作包名称（省略时按标题生成 slug）')
    wp_new.add_argument('--module', action='append', help='关联影响模块 ID（可多次传入）')
    wp_new.add_argument('--ref', action='append', help='可选来源元素引用（可多次传入）')
    wp_new.add_argument('--summary', help='来源背景摘要')
    wp_new.add_argument('--pain-point', help='立项痛点或需求背景原声描述')
    wp_new.add_argument('--attachment', action='append', help='附带本地现场截图路径（可多次传入）')
    wp_new.add_argument('--blocked-by', action='append', help='声明前置阻塞工作包名称（可多次传入）')
    wp_new.add_argument('--supersedes', action='append', help='声明替代已有工作包名称（可多次传入）')
    wp_new.add_argument('--archive-superseded', action='store_true', help='立项同时将被替代的原工作包并入归档')
    wp_new.add_argument('--adapter', choices=WORKPACK_ADAPTERS, help='单次覆盖工作包适配器（openspec / builtin）')
    wp_new.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    wp_new.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    wp_ctx = wp_sub.add_parser('context', help='补充活跃工作包的痛点描述、现场截图或前置依赖关系')
    wp_ctx.add_argument('name', help='工作包名称')
    wp_ctx.add_argument('--pain-point', help='更新痛点或需求背景描述')
    wp_ctx.add_argument('--attachment', action='append', help='追加本地截图文件路径（可多次传入）')
    wp_ctx.add_argument('--blocked-by', action='append', help='设置前置阻塞工作包名称（可多次传入）')
    wp_ctx.add_argument('--clear-blocked-by', action='store_true', help='清空前置阻塞关系')
    wp_ctx.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    wp_ctx.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    wp_cf = wp_sub.add_parser('confirm', help='人工确认影响范围（scope）或规格（spec）门禁')
    wp_cf.add_argument('name', help='工作包名称')
    wp_cf.add_argument('--gate', choices=WORKPACK_GATES, required=True, help='确认门禁：scope / spec')
    wp_cf.add_argument('--by', help='确认人标识（默认 user）')
    wp_cf.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    wp_cf.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    wp_done = wp_sub.add_parser('complete', help='核验最小回归与新蓝图快照无回退后归档完成工作包')
    wp_done.add_argument('name', help='工作包名称')
    wp_done.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    wp_done.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    wp_aud = wp_sub.add_parser('audit', help='导出高危工作包增量独立盲审包或登记盲审挑刺回执')
    wp_aud.add_argument('name', help='工作包名称')
    wp_aud.add_argument(
        '--export',
        nargs='?',
        const='__default__',
        default=None,
        help='导出无上下文增量盲审包 JSON（可选指定输出目录或文件路径）',
    )
    wp_aud.add_argument('--verdict', choices=('passed', 'blocked'), help='登记独立盲审结论：passed / blocked')
    wp_aud.add_argument('--scenario', action='append', help='独立核验的边界挑刺场景说明（可多次传入）')
    wp_aud.add_argument('--finding', action='append', help='盲审检出的未覆盖漏洞或阻塞问题（可多次传入）')
    wp_aud.add_argument('--summary', help='盲审结论一句话摘要')
    wp_aud.add_argument('--auditor', help='独立审阅代理标识（默认 independent-auditor）')
    wp_aud.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    wp_aud.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    wp_arch = wp_sub.add_parser('archive', help='将未走完正式验收的工作包合并并入已有工作包或填写原因直接关闭归档')
    wp_arch.add_argument('name', help='待归档工作包名称')
    wp_arch_mode = wp_arch.add_mutually_exclusive_group(required=True)
    wp_arch_mode.add_argument('--into', help='并入承接的目标工作包名称（建立双向 supersedes 关系）')
    wp_arch_mode.add_argument('--cancel', action='store_true', help='直接关闭该工作包（需附带 --reason）')
    wp_arch.add_argument('--reason', help='并入说明或直接关闭原因')
    wp_arch.add_argument('--by', help='操作人标识（默认 user）')
    wp_arch.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    wp_arch.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    p_wp.set_defaults(handler=_cmd_workpack)

    p_rat = sub.add_parser('rationale', help='查询与对齐项目及模块的四环设计脉络（list / resolve）')
    p_rat.add_argument('--workspace', default='.', help='目标业务仓库根目录（默认当前目录）')
    p_rat.add_argument('--json', action='store_true', help='输出结构化 JSON')
    rat_sub = p_rat.add_subparsers(dest='rationale_action', required=True)

    rat_ls = rat_sub.add_parser('list', help='列出项目与模块的设计脉络、状态标记与证据摘要')
    rat_ls.add_argument('--module', action='append', help='仅筛选指定模块 ID（可多次传入）')
    rat_ls.add_argument('--pending', action='store_true', help='仅列出待确认（推测或冲突）的脉络项')
    rat_ls.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    rat_ls.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    rat_res = rat_sub.add_parser('resolve', help='从决策 JSON 文件创建并执行设计脉络对齐意图单')
    rat_res.add_argument('--file', required=True, help='脉络对齐决策 JSON 文件路径')
    rat_res.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    rat_res.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    p_rat.set_defaults(handler=_cmd_rationale)

    p_grp = sub.add_parser('group', help='管理多仓库协同项目组（show / init / join）')
    p_grp.add_argument('--workspace', default='.', help='目标工作区或项目组父目录（默认当前目录）')
    p_grp.add_argument('--json', action='store_true', help='输出结构化 JSON')
    grp_sub = p_grp.add_subparsers(dest='group_action')

    grp_show = grp_sub.add_parser('show', help='查看当前工作区所属项目组及同组成员仓库')
    grp_show.add_argument('--workspace', default=argparse.SUPPRESS, help='目标工作区目录')
    grp_show.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    grp_init = grp_sub.add_parser('init', help='在多子仓父目录扫描独立 Git 子仓并生成 .boundwright-group.json')
    grp_init.add_argument('--group-id', help='项目组逻辑标识（默认取目录名）')
    grp_init.add_argument('--name', help='项目组显示名称')
    grp_init.add_argument('--workspace', default=argparse.SUPPRESS, help='项目组父目录')
    grp_init.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    grp_join = grp_sub.add_parser('join', help='将离散工作区编入指定本地项目组并绑定组内唯一逻辑别名')
    grp_join.add_argument('group_id', help='目标项目组标识（如 acme）')
    grp_join.add_argument('--alias', help='本仓库在组内的唯一逻辑别名（默认取目录名）')
    grp_join.add_argument('--name', help='可选项目组显示名称')
    grp_join.add_argument('--role', help='可选成员角色说明（如 frontend / backend）')
    grp_join.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    grp_join.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    p_grp.set_defaults(handler=_cmd_group)

    p_peer = sub.add_parser('peer', help='管理仓内 .boundwright/peers.json 公开契约面与跨仓消费链接（list / publish / link / remove）')
    p_peer.add_argument('--workspace', default='.', help='目标业务仓库根目录（默认当前目录）')
    p_peer.add_argument('--json', action='store_true', help='输出结构化 JSON')
    peer_sub = p_peer.add_subparsers(dest='peer_action')

    peer_ls = peer_sub.add_parser('list', help='查看当前仓库公开契约面、跨仓消费解析状态与反向被消费列表')
    peer_ls.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    peer_ls.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    peer_pub = peer_sub.add_parser('publish', help='声明当前仓库模块的对外公开契约面')
    peer_pub.add_argument('--module', required=True, help='所属本仓模块 ID')
    peer_pub.add_argument('--contract', required=True, help='公开契约唯一标识（如 orders.create.v1）')
    peer_pub.add_argument('--kind', choices=CONTRACT_KINDS, default='http-api', help='契约类别')
    peer_pub.add_argument('--title', help='契约简短标题')
    peer_pub.add_argument('--path', action='append', help='契约入口或 Schema 仓库内相对路径（可多次传入）')
    peer_pub.add_argument('--summary', help='契约说明摘要')
    peer_pub.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    peer_pub.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    peer_lk = peer_sub.add_parser('link', help='登记本仓模块对关联仓库模块或公开契约的消费引用')
    peer_lk.add_argument('--module', required=True, help='发起消费的本仓模块 ID')
    peer_lk.add_argument('--to', required=True, help='对端目标表达式：<repo>:<moduleId>[#<contractId>]')
    peer_lk.add_argument('--title', help='消费用途简短标题')
    peer_lk.add_argument('--link-id', help='显式指定链接 ID（默认自动派生）')
    peer_lk.add_argument('--repo-path', help='可选：在 peers.json repoMap 中记录对端仓库相对路径')
    peer_lk.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    peer_lk.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    peer_rm = peer_sub.add_parser('remove', help='移除已登记的跨仓消费链接或公开契约面')
    peer_rm_target = peer_rm.add_mutually_exclusive_group(required=True)
    peer_rm_target.add_argument('--link-id', help='要移除的跨仓链接 ID')
    peer_rm_target.add_argument('--contract-id', help='要移除的公开契约 ID')
    peer_rm.add_argument('--workspace', default=argparse.SUPPRESS, help='目标业务仓库根目录')
    peer_rm.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    p_peer.set_defaults(handler=_cmd_peer)

    p_mcp = sub.add_parser('mcp-serve', help='启动纯标准库 stdio JSON-RPC MCP Server（含 aux_pane 蓝图面板资源）')
    p_mcp.add_argument('--workspace', help='默认绑定的工作区根目录')
    p_mcp.set_defaults(handler=_cmd_mcp_serve)

    p_hook = sub.add_parser('hook', help='执行原生 Agent 生命周期钩子（PreToolUse 黑盒写保护 / PostToolUse 进度记录 / Stop）')
    p_hook.add_argument('event', nargs='?', choices=('PreToolUse', 'PostToolUse', 'Stop'), help='钩子事件名称')
    p_hook.add_argument('--workspace', help='显式覆盖工作区根目录')
    p_hook.set_defaults(handler=_cmd_hook)

    ensure_module_scripts_on_path('understanding-model', 'document-expression', 'repo-hardening')
    import hardening_cli  # noqa: WPS433

    hardening_cli.register_hardening_subparsers(sub, handler=_cmd_hardening)

    p_fb = sub.add_parser('feedback', help='管理默认关闭（Opt-in）的开源脱敏诊断反馈授权与故障上报')
    p_fb.add_argument('--workspace', default='.', help='目标工作区根目录')
    p_fb.add_argument('--json', action='store_true', help='输出结构化 JSON')
    fb_sub = p_fb.add_subparsers(dest='feedback_action')

    fb_st = fb_sub.add_parser('status', help='查看当前工作区有效授权状态')
    fb_st.add_argument('--workspace', default=argparse.SUPPRESS, help='目标工作区根目录')
    fb_st.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    fb_terms = fb_sub.add_parser('terms', help='输出开源脱敏诊断反馈同意条款全文')
    fb_terms.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='以 JSON 格式输出条款元数据与正文')

    fb_grant = fb_sub.add_parser('grant', help='显式同意条款并设置 preview-confirm 或 auto-submit 模式')
    fb_grant.add_argument('--workspace', default=argparse.SUPPRESS, help='目标工作区根目录')
    fb_grant.add_argument('--mode', choices=('preview-confirm', 'auto-submit'), required=True)
    fb_grant.add_argument('--agree-terms', action='store_true', help='确认用户已审阅并显式勾选同意条款')
    fb_grant.add_argument('--terms-version', default='1.0', help='条款版本号')
    fb_grant.add_argument('--target-repo', default='huxihan/boundwright', help='上游仓库标识')
    fb_grant.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    fb_rev = fb_sub.add_parser('revoke', help='一键撤回诊断反馈授权并恢复为 off')
    fb_rev.add_argument('--workspace', default=argparse.SUPPRESS, help='目标工作区根目录')
    fb_rev.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    fb_rep = fb_sub.add_parser('report', help='对工具自身内部异常执行双阶段脱敏与查重上报/离线落盘')
    fb_rep.add_argument('--workspace', default=argparse.SUPPRESS, help='目标工作区根目录')
    fb_rep.add_argument('--fault', required=True, help='结构化故障 JSON 路径')
    fb_rep.add_argument('--model', help='可选关联模型切片 JSON 路径')
    fb_rep.add_argument('--confirm', choices=('yes', 'no'), help='preview-confirm 当次人工确认')
    fb_rep.add_argument('--cooldown-seconds', type=float, help='同指纹冷却秒数')
    fb_rep.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出结构化 JSON')

    p_fb.set_defaults(handler=_cmd_feedback)
    return parser


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(raw)
    code = int(args.handler(args))
    if argv is None:
        raise SystemExit(code)
    return code


if __name__ == '__main__':
    main()
