"""Boundwright（筑界）统一全局命令行入口（bw / boundwright）。

收敛分散的子目录脚本为直觉化顶层子命令：
- 上手与诊断组：doctor、status、open、install、uninstall、quickstart、playground
- 硬化与演进直达组：plan、route、record-run、verify、tighten、audit-packet、diff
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
from .hook_runner import main as hook_main
from .installer import InstallerError, install_skills, uninstall_skills
from .intent_store import BaselineMismatchError, IntentError, apply_intent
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
from .workspace_status import (
    format_doctor_text,
    format_status_text,
    inspect_workspace_status,
    locate_latest_blueprint,
    run_doctor,
)


def _cmd_install(args: argparse.Namespace) -> int:
    try:
        result = install_skills(
            workspace=args.workspace,
            global_install=args.global_install,
            global_dir=args.global_dir,
            plugin_dir=args.plugin_dir,
            all_skills=args.all_skills,
            bind_local_checkout=args.bind_local_checkout,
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
        opened = bool(webbrowser.open(Path(info['inspectorHtml']).resolve().as_uri()))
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
        print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stderr if not args.json else sys.stdout)
        return 1
    except IntentError as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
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
                if args.json:
                    print(json.dumps(out, ensure_ascii=False, indent=2))
                else:
                    print(f"复用已存活的交互式蓝图服务: {out['url']} (PID={out['pid']})")
                return 0
            srv = BlueprintLiveServer(ws, port=args.port)
            if args.browser:
                webbrowser.open(srv.url)
            if not args.json:
                print(f'Boundwright 交互式蓝图服务已启动: {srv.url} (按 Ctrl+C 停止)', flush=True)
            srv.serve_forever()
            return 0

        res = ensure_daemon_server(ws, port=args.port)
        if args.browser:
            webbrowser.open(res['url'])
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
        )
    except BootstrapError as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"已完成一键自举绑定: {res['workspace']['path']} (分支: {res['workspace']['branch']})")
        for m in res['hostMounts']:
            print(f"  + [{m['target']}] {m['status']} {m.get('root', '')}".rstrip())
        if res.get('server'):
            print(f"  + 交互式蓝图实时服务: {res['server']['url']}")
    return 0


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
        description='Boundwright（筑界）：零依赖 Statechart 蓝图、Mini-TLC 秒验与原生仓库硬化 CLI',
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
        help='自动探测并非破坏性安装宿主插件与工作区技能（默认开启，可用 --no-auto-host 关闭）',
    )
    p_boot.add_argument('--serve', action='store_true', help='同时在后台幂等启动或复用 bw serve 实时蓝图服务')
    p_boot.add_argument('--port', type=int, default=0, help='指定后台蓝图服务端口（默认自动分配）')
    p_boot.add_argument('--json', action='store_true', help='输出结构化 JSON')
    p_boot.set_defaults(handler=_cmd_bootstrap)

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
