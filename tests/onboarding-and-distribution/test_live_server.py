"""动态交互式蓝图服务（bw serve）、幂等复用、CSRF/Origin 防护、SSE 实时事件推送与离线 HTML 导出单测。"""
import contextlib
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright.git_watcher import sandbox_git_env  # noqa: E402
from boundwright.intent_store import append_live_event  # noqa: E402
from boundwright.paths import ensure_module_scripts_on_path  # noqa: E402
from boundwright.playground import initialize_playground  # noqa: E402
from boundwright.server import (  # noqa: E402
    BlueprintLiveServer,
    ensure_daemon_server,
    load_current_blueprint_payload,
    probe_running_server,
    render_clean_inspector_bytes,
    server_info_path,
    stop_running_server,
)


def _git(ws: Path, *args: str) -> str:
    env = dict(
        sandbox_git_env(),
        GIT_AUTHOR_NAME='Test User',
        GIT_AUTHOR_EMAIL='test@boundwright.local',
        GIT_COMMITTER_NAME='Test User',
        GIT_COMMITTER_EMAIL='test@boundwright.local',
    )
    proc = subprocess.run(['git', *args], cwd=ws, env=env, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


class _SocketpairHTTPConnection(http.client.HTTPConnection):
    def __init__(self, srv: BlueprintLiveServer) -> None:
        super().__init__('127.0.0.1', srv.port, timeout=8.0)
        self._srv = srv

    def connect(self) -> None:
        self.sock = self._srv.open_socketpair_connection()


def _srv_request(
    srv: BlueprintLiveServer,
    path: str,
    *,
    method: str = 'GET',
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    hdrs = {'Host': f'127.0.0.1:{srv.port}', 'Connection': 'close', **(headers or {})}
    raw_data = None
    if body is not None:
        hdrs['Content-Type'] = 'application/json'
        raw_data = json.dumps(body, ensure_ascii=False).encode('utf-8')
    url = f'{srv.url}{path}'
    req = urllib.request.Request(url, data=raw_data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()
    except (PermissionError, urllib.error.URLError) as exc:
        if isinstance(exc, urllib.error.URLError) and not isinstance(exc.reason, PermissionError):
            raise
        conn = _SocketpairHTTPConnection(srv)
        try:
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                conn.request(method, path, body=raw_data, headers=hdrs)
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()


def _http_json(
    srv: BlueprintLiveServer,
    path: str,
    *,
    method: str = 'GET',
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    hdrs = {'Accept': 'application/json', **(headers or {})}
    code, raw = _srv_request(srv, path, method=method, body=body, headers=hdrs)
    return code, json.loads(raw.decode('utf-8') or '{}')


def _open_sse_stream(srv: BlueprintLiveServer):
    """优先走真实回环 TCP 打开 SSE；沙箱禁连时自动回退至同一 HTTP 处理器的 socketpair 流。"""
    req = urllib.request.Request(f'{srv.url}/api/events', headers={'Accept': 'text/event-stream'})
    try:
        return urllib.request.urlopen(req, timeout=8.0), None
    except (PermissionError, urllib.error.URLError) as exc:
        if isinstance(exc, urllib.error.URLError) and not isinstance(exc.reason, PermissionError):
            raise
        conn = _SocketpairHTTPConnection(srv)
        conn.request('GET', '/api/events', headers={'Host': f'127.0.0.1:{srv.port}', 'Accept': 'text/event-stream'})
        resp = conn.getresponse()
        return resp, conn


class LiveBlueprintServerTests(unittest.TestCase):
    def test_idempotent_daemon_reuse_and_clean_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-daemon'
            initialize_playground(output=ws)
            try:
                first = ensure_daemon_server(ws)
                self.assertEqual('running', first['status'])
                self.assertFalse(first['reused'])
                self.assertNotIn('csrfToken', first)

                second = ensure_daemon_server(ws)
                self.assertTrue(second['reused'])
                self.assertEqual(first['port'], second['port'])
                self.assertEqual(first['pid'], second['pid'])
            finally:
                stopped = stop_running_server(ws)
                self.assertIn(stopped['status'], ('stopped', 'not-running'))
                self.assertIsNone(probe_running_server(ws))

    def test_csrf_origin_host_guards_sse_events_and_offline_export_check(self):
        # 复用 test_intent_store_and_apply 中的种子工作区构造器
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            '_intent_test_mod',
            ROOT / 'tests/onboarding-and-distribution/test_intent_store_and_apply.py',
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-live'
            initialize_playground(output=ws)
            cid = mod._seed_workspace_with_orphan_blueprint(ws)

            with BlueprintLiveServer(ws, poll_interval=0.08) as srv:
                meta = json.loads(server_info_path(ws).read_text(encoding='utf-8'))
                token = meta['csrfToken']

                # 1) GET / 注入在线桥接脚本，且 GET /api/state 返回 understanding 首屏投影
                html_code, html_raw = _srv_request(srv, '/')
                self.assertEqual(200, html_code)
                live_html = html_raw.decode('utf-8')
                self.assertIn('id="bw-live-runtime-bridge"', live_html)

                st_code, state_data = _http_json(srv, '/api/state')
                self.assertEqual(200, st_code)
                self.assertEqual(1, state_data['payload']['ir']['understanding']['summary']['orphanTodoCount'])

                # 2) 安全门禁：无 CSRF、恶意 Origin、非回环 Host 一律 403 拦截
                c_no_csrf, _ = _http_json(srv, '/api/intents', method='POST', body={'kind': 'scope-quickstart', 'payload': {'focus': 'orders'}})
                self.assertEqual(403, c_no_csrf)

                c_bad_origin, _ = _http_json(
                    srv,
                    '/api/intents',
                    method='POST',
                    body={'kind': 'scope-quickstart', 'payload': {'focus': 'orders'}},
                    headers={'X-BW-CSRF-Token': token, 'Origin': 'https://evil.example.com'},
                )
                self.assertEqual(403, c_bad_origin)

                c_bad_host, _ = _http_json(
                    srv,
                    '/api/state',
                    headers={'Host': 'attacker.dns-rebind.example.com'},
                )
                self.assertEqual(403, c_bad_host)

                # 3) 建立 SSE 实时监听，验证 snapshot.updated / agent.progress / git.changed 全链路推送
                received_events: list[tuple[str, dict]] = []
                sse_ready = threading.Event()
                stop_reader = threading.Event()

                def _read_sse():
                    stream, conn = _open_sse_stream(srv)
                    try:
                        cur_event = ''
                        while not stop_reader.is_set():
                            line = stream.readline().decode('utf-8')
                            if not line:
                                break
                            line = line.rstrip('\r\n')
                            if line.startswith('event:'):
                                cur_event = line.split(':', 1)[1].strip()
                            elif line.startswith('data:'):
                                data_obj = json.loads(line.split(':', 1)[1].strip())
                                received_events.append((cur_event, data_obj))
                                if cur_event == 'connected':
                                    sse_ready.set()
                    finally:
                        try:
                            stream.close()
                        except Exception:
                            pass
                        if conn is not None:
                            conn.close()

                reader_t = threading.Thread(target=_read_sse, daemon=True)
                reader_t.start()
                self.assertTrue(sse_ready.wait(timeout=3.0), 'SSE 初始连接未在超时内就绪')

                # 触发治理挡位决策 -> 推送 snapshot.updated
                dec_code, dec_res = _http_json(
                    srv,
                    '/api/decisions',
                    method='POST',
                    headers={'X-BW-CSRF-Token': token},
                    body={'decisions': [{'moduleId': 'orders', 'level': 'L2', 'owner': 'Owner', 'reason': '微创抽核'}]},
                )
                self.assertEqual(200, dec_code, dec_res)

                # 提交无主实现澄清意图单并 autoApply -> 闭合 ORPHAN_IMPL 并推送 intent.updated + snapshot.updated
                int_code, int_res = _http_json(
                    srv,
                    '/api/intents',
                    method='POST',
                    headers={'X-BW-CSRF-Token': token},
                    body={
                        'kind': 'clarify-understanding',
                        'targetModules': ['orders'],
                        'autoApply': True,
                        'payload': {
                            'clarifications': [
                                {
                                    'clusterId': cid,
                                    'moduleId': 'orders',
                                    'decision': 'adopt',
                                    'unitIds': ['vip-fast-pass'],
                                    'paths': ['demo_cli.py'],
                                }
                            ]
                        },
                    },
                )
                self.assertEqual(201, int_code, int_res)

                # 追加施工进度事件并切换 Git 分支 -> 推送 agent.progress 与 git.changed
                append_live_event(ws, 'agent.progress', module_ids=['orders'], paths=['orders/service.py'], step='editing', summary='修改订单服务')
                _git(ws, 'checkout', '-b', 'feat/sse-branch-test')
                srv.hub.git_watcher.poll_once(force=True)
                srv.hub.check_updates()

                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    seen_names = {name for name, _ in received_events}
                    if {'connected', 'snapshot.updated', 'intent.updated', 'agent.progress', 'git.changed'} <= seen_names:
                        break
                    time.sleep(0.05)
                stop_reader.set()

                seen_names = {name for name, _ in received_events}
                self.assertIn('snapshot.updated', seen_names)
                self.assertIn('intent.updated', seen_names)
                self.assertIn('agent.progress', seen_names)
                self.assertIn('git.changed', seen_names)

                # 4) 在线接口与 CLI 导出单文件离线 HTML，并通过 expression_check.check_offline_html 零外部请求校验
                out_html = ws / 'exported-offline.html'
                exp_code, exp_res = _http_json(
                    srv,
                    '/api/export-html',
                    method='POST',
                    headers={'X-BW-CSRF-Token': token},
                    body={'outputPath': str(out_html)},
                )
                self.assertEqual(200, exp_code, exp_res)
                self.assertTrue(out_html.is_file())
                raw_offline = out_html.read_text(encoding='utf-8')
                self.assertNotIn('id="bw-live-runtime-bridge"', raw_offline)
                self.assertNotIn(token, raw_offline)

                ensure_module_scripts_on_path('understanding-model', 'document-expression')
                from expression_check import check_offline_html
                offline_errs: list[str] = []
                check_offline_html(raw_offline, 'exported-offline.html', offline_errs)
                self.assertEqual([], offline_errs)

                cli_out = ws / 'cli-offline.html'
                self.assertEqual(0, bw_cli.main(['export-html', '--workspace', str(ws), '--output', str(cli_out), '--json']))
                self.assertTrue(cli_out.is_file())

    def test_blueprint_payload_hardening_summary_with_and_without_snapshot(self):
        import re

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-hardening-payload'
            initialize_playground(output=ws)

            # 1) 无硬化快照时省略 payload.workbench / hardening
            payload_plain, _ = load_current_blueprint_payload(ws)
            self.assertNotIn('workbench', payload_plain)
            html_plain = render_clean_inspector_bytes(payload_plain).decode('utf-8')
            m_plain = re.search(r'<script type="application/json" id="statechart-ir-data">(.*?)</script>', html_plain, re.S)
            self.assertIsNotNone(m_plain)
            self.assertNotIn('workbench', json.loads(m_plain.group(1)))

            # 2) 存在硬化快照（含 active-hardening 与 black-box 模块及运行回执）时注入 payload.workbench.hardening
            snap = ws / '.boundwright/hardening/snapshots/snapshot-00000001'
            snap.mkdir(parents=True)
            (ws / '.boundwright/hardening/CURRENT.json').write_text(
                json.dumps({'directory': 'snapshots/snapshot-00000001', 'revision': 1}),
                encoding='utf-8',
            )
            (snap / 'hardening-manifest.json').write_text(
                json.dumps(
                    {
                        'contractVersion': '1.0',
                        'manifestId': 'h-test',
                        'coverageLedger': {
                            'tier1UnitMatrix': [],
                            'tier2BoundaryContracts': [],
                            'tier3TargetedSmoke': [],
                            'regressionGuards': [
                                {
                                    'guardId': 'guard-orders-tail',
                                    'moduleId': 'orders',
                                    'status': 'active',
                                    'watchedPaths': ['orders/service.py'],
                                    'scenario': '尾差',
                                    'reason': '余数归末单',
                                    'boundTestFile': 'tests/test_orders.py',
                                    'boundCaseName': 'OrderTests.test_tail',
                                    'command': 'python3 -m unittest tests/test_orders.py',
                                }
                            ],
                        },
                        'modules': [
                            {
                                'moduleId': 'orders',
                                'mode': 'active-hardening',
                                'ownedPaths': ['orders/service.py'],
                                'testSuites': {'tier1Unit': ['python3 -m unittest tests/test_orders.py']},
                            },
                            {
                                'moduleId': 'coupons',
                                'mode': 'active-hardening',
                                'testSuites': {'tier1Unit': ['python3 -m unittest tests/test_coupons.py']},
                            },
                            {
                                'moduleId': 'shipping',
                                'mode': 'active-hardening',
                                'testSuites': {
                                    'tier1Unit': ['python3 -m unittest tests/test_shipping_core.py'],
                                    'tier2Contracts': [
                                        {
                                            'boundaryId': 'ship-handoff',
                                            'peerModuleIds': ['orders'],
                                            'command': 'python3 -m unittest tests/test_shipping_contract.py',
                                        }
                                    ],
                                },
                            },
                            {
                                'moduleId': 'shared',
                                'mode': 'black-box-protected-zone',
                                'testSuites': {},
                            },
                        ],
                    }
                ),
                encoding='utf-8',
            )
            (snap / 'run-receipts.json').write_text(
                json.dumps(
                    {
                        'receipts': [
                            {
                                'command': 'python3 -m unittest tests/test_orders.py',
                                'moduleIds': ['orders'],
                                'exitCode': 0,
                                'executedAt': '2026-12-01T08:00:00+00:00',
                            },
                            {
                                'command': 'python3 -m unittest tests/test_coupons.py',
                                'moduleIds': ['coupons'],
                                'exitCode': 1,
                                'executedAt': '2026-12-01T08:05:00+00:00',
                            },
                            {
                                'command': 'python3 -m unittest tests/test_shipping_core.py',
                                'moduleIds': ['shipping'],
                                'exitCode': 0,
                                'executedAt': '2026-12-01T08:06:00+00:00',
                            },
                        ]
                    }
                ),
                encoding='utf-8',
            )

            with BlueprintLiveServer(ws, poll_interval=0.2) as srv:
                code, state_data = _http_json(srv, '/api/state')
                self.assertEqual(200, code)
                h_map = state_data['payload']['workbench']['hardening']
                self.assertEqual(
                    {
                        'mode': 'active-hardening',
                        'lastRunPassed': True,
                        'lastRunAt': '2026-12-01T08:00:00+00:00',
                        'coreVerified': True,
                        'shellStatus': 'not-required',
                        'activeGuardCount': 1,
                    },
                    h_map['orders'],
                )
                self.assertEqual(
                    {
                        'mode': 'active-hardening',
                        'lastRunPassed': False,
                        'lastRunAt': '2026-12-01T08:05:00+00:00',
                        'coreVerified': False,
                        'shellStatus': 'not-required',
                        'activeGuardCount': 0,
                    },
                    h_map['coupons'],
                )
                # shipping 模块纯核通过但跨模块契约未实跑 → coreVerified=True, shellStatus='unverified', lastRunPassed=False
                self.assertEqual(
                    {
                        'mode': 'active-hardening',
                        'lastRunPassed': False,
                        'lastRunAt': '2026-12-01T08:06:00+00:00',
                        'coreVerified': True,
                        'shellStatus': 'unverified',
                        'activeGuardCount': 0,
                    },
                    h_map['shipping'],
                )
                self.assertEqual(
                    {
                        'mode': 'black-box-protected-zone',
                        'lastRunPassed': None,
                        'lastRunAt': None,
                        'coreVerified': False,
                        'shellStatus': 'not-required',
                        'activeGuardCount': 0,
                    },
                    h_map['shared'],
                )

                html_code, html_raw = _srv_request(srv, '/')
                self.assertEqual(200, html_code)
                m_live = re.search(
                    r'<script type="application/json" id="statechart-ir-data">(.*?)</script>',
                    html_raw.decode('utf-8'),
                    re.S,
                )
                self.assertIsNotNone(m_live)
                embedded = json.loads(m_live.group(1))
                self.assertTrue(embedded['workbench']['hardening']['orders']['lastRunPassed'])
                self.assertFalse(embedded['workbench']['hardening']['shipping']['lastRunPassed'])
                self.assertIsNone(embedded['workbench']['hardening']['shared']['lastRunPassed'])

            # 3) 若回执携带过期 workspaceDigest，则 coreVerified 与 lastRunPassed 均降为 False（防假绿灯）
            (snap / 'run-receipts.json').write_text(
                json.dumps(
                    {
                        'receipts': [
                            {
                                'command': 'python3 -m unittest tests/test_orders.py',
                                'moduleIds': ['orders'],
                                'exitCode': 0,
                                'workspaceDigest': 'f' * 64,
                                'executedAt': '2026-12-01T08:00:00+00:00',
                            }
                        ]
                    }
                ),
                encoding='utf-8',
            )
            stale_payload, _ = load_current_blueprint_payload(ws)
            self.assertFalse(stale_payload['workbench']['hardening']['orders']['coreVerified'])
            self.assertFalse(stale_payload['workbench']['hardening']['orders']['lastRunPassed'])

    def test_workpack_endpoints_csrf_confirm_launch_sse_watch_and_offline_export(self):
        import re
        from boundwright.workpacks import save_workpack_config

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-workpacks-live'
            initialize_playground(output=ws)
            save_workpack_config(ws, adapter='builtin')

            with BlueprintLiveServer(ws, poll_interval=0.08) as srv:
                meta = json.loads(server_info_path(ws).read_text(encoding='utf-8'))
                token = meta['csrfToken']
                csrf_hdr = {'X-BW-CSRF-Token': token}

                # 1) GET / 与 GET /api/state 包含 workpacks 与 workpackAdapter，桥接监听含 workpack.updated
                html_code, html_raw = _srv_request(srv, '/')
                self.assertEqual(200, html_code)
                html_txt = html_raw.decode('utf-8')
                self.assertIn('"workpack.updated"', html_txt)
                self.assertIn('"workpackAdapter"', html_txt)

                st_code, st_body = _http_json(srv, '/api/state')
                self.assertEqual(200, st_code)
                self.assertEqual([], st_body['workpacks'])
                self.assertEqual('builtin', st_body['workpackAdapter']['selected'])
                self.assertTrue(st_body['workpackAdapter']['configured'])
                self.assertIn('openspecAvailable', st_body['workpackAdapter'])

                # 2) 写接口缺失 CSRF 一律 403 拒绝
                self.assertEqual(
                    403,
                    _http_json(srv, '/api/workpacks', method='POST', body={'title': '无令牌', 'kind': 'fix'})[0],
                )
                self.assertEqual(
                    403,
                    _http_json(srv, '/api/workpacks/demo/confirm', method='POST', body={'gate': 'scope'})[0],
                )
                self.assertEqual(
                    403,
                    _http_json(srv, '/api/workpacks/demo/launch', method='POST', body={})[0],
                )

                # 建立 SSE 连接验证创建、确认与修改 tasks.md 均推送 workpack.updated
                received_wp_events: list[dict] = []
                sse_ready = threading.Event()
                stop_reader = threading.Event()

                def _read_sse():
                    stream, conn = _open_sse_stream(srv)
                    try:
                        cur_event = ''
                        while not stop_reader.is_set():
                            line = stream.readline().decode('utf-8')
                            if not line:
                                break
                            line = line.rstrip('\r\n')
                            if line.startswith('event:'):
                                cur_event = line.split(':', 1)[1].strip()
                            elif line.startswith('data:'):
                                data_obj = json.loads(line.split(':', 1)[1].strip())
                                if cur_event == 'connected':
                                    sse_ready.set()
                                elif cur_event == 'workpack.updated':
                                    received_wp_events.append(data_obj)
                    finally:
                        try:
                            stream.close()
                        except Exception:
                            pass
                        if conn is not None:
                            conn.close()

                reader_t = threading.Thread(target=_read_sse, daemon=True)
                reader_t.start()
                self.assertTrue(sse_ready.wait(timeout=3.0))

                # 3) 创建工作包（201）、非法参数（400）、重名冲突（409）
                c_bad, _ = _http_json(srv, '/api/workpacks', method='POST', headers=csrf_hdr, body={'title': '', 'kind': 'fix'})
                self.assertEqual(400, c_bad)

                c_ok, created_res = _http_json(
                    srv,
                    '/api/workpacks',
                    method='POST',
                    headers=csrf_hdr,
                    body={
                        'title': '修复订单重复退券',
                        'kind': 'fix',
                        'name': 'fix-refund-dup',
                        'origin': {'moduleIds': ['orders'], 'summary': '取消流转存在重复退券偏差'},
                    },
                )
                self.assertEqual(201, c_ok, created_res)
                self.assertEqual('created', created_res['status'])
                wp = created_res['workpack']
                self.assertEqual('assess', wp['stage'])

                c_dup, _ = _http_json(
                    srv,
                    '/api/workpacks',
                    method='POST',
                    headers=csrf_hdr,
                    body={'title': '同名', 'kind': 'fix', 'name': 'fix-refund-dup'},
                )
                self.assertEqual(409, c_dup)

                # 4) 门禁确认：不存在 404，前置不满足 409，补齐评估与规格后依次 200 通过
                self.assertEqual(
                    404,
                    _http_json(srv, '/api/workpacks/no-such-wp/confirm', method='POST', headers=csrf_hdr, body={'gate': 'scope'})[0],
                )
                c_pre, pre_body = _http_json(
                    srv,
                    '/api/workpacks/fix-refund-dup/confirm',
                    method='POST',
                    headers=csrf_hdr,
                    body={'gate': 'scope'},
                )
                self.assertEqual(409, c_pre)
                self.assertIn('影响评估', pre_body['error'])

                wp_dir = ws / wp['location']
                (wp_dir / 'brief.md').write_text('# 影响评估\n波及 `orders` 与退券流程。\n', encoding='utf-8')
                (wp_dir / 'spec.md').write_text('# 规格\n同一订单仅允许退券一次。\n', encoding='utf-8')

                c_scope, scope_res = _http_json(
                    srv,
                    '/api/workpacks/fix-refund-dup/confirm',
                    method='POST',
                    headers=csrf_hdr,
                    body={'gate': 'scope', 'by': 'owner'},
                )
                self.assertEqual(200, c_scope, scope_res)
                self.assertEqual('spec', scope_res['workpack']['stage'])

                c_spec, spec_res = _http_json(
                    srv,
                    '/api/workpacks/fix-refund-dup/confirm',
                    method='POST',
                    headers=csrf_hdr,
                    body={'gate': 'spec', 'by': 'owner'},
                )
                self.assertEqual(200, c_spec, spec_res)
                self.assertEqual('build', spec_res['workpack']['stage'])

                # 5) 拉起会话：无宿主凭证时回退返回可复制短指令 `/bw workpack fix-refund-dup`
                auth_file = ws / '.boundwright/runtime/host-auth.json'
                if auth_file.is_file():
                    auth_file.unlink()
                with mock.patch.dict(os.environ, {'ANTIGRAVITY_LS_ADDRESS': '', 'ANTIGRAVITY_CSRF_TOKEN': ''}, clear=False):
                    c_launch, launch_res = _http_json(
                        srv,
                        '/api/workpacks/fix-refund-dup/launch',
                        method='POST',
                        headers=csrf_hdr,
                        body={},
                    )
                self.assertEqual(200, c_launch, launch_res)
                self.assertFalse(launch_res['launched'])
                self.assertEqual('copy-command-fallback', launch_res['channel'])
                self.assertEqual('/bw workpack fix-refund-dup', launch_res['shortCommand'])

                # 6) 修改磁盘 tasks.md 后 BlueprintHub 自动轮询感知并广播 workpack.updated
                prev_count = len(received_wp_events)
                time.sleep(0.02)
                (wp_dir / 'tasks.md').write_text(
                    '# 任务\n- [x] 1.1 编写退券幂等测试\n- [ ] 1.2 实现幂等校验\n',
                    encoding='utf-8',
                )
                deadline = time.monotonic() + 3.0
                matched_update = None
                while time.monotonic() < deadline:
                    for ev_payload in received_wp_events[prev_count:]:
                        items = ev_payload.get('workpacks') or []
                        if items and items[0]['progress'] == {'tasksDone': 1, 'tasksTotal': 2}:
                            matched_update = items[0]
                            break
                    if matched_update is not None:
                        break
                    time.sleep(0.05)
                stop_reader.set()
                self.assertIsNotNone(matched_update, f'未收到 tasks.md 更新后的 workpack.updated 事件: {received_wp_events}')

                # 7) 创建 escaped 漏测快车道工作包并单次确认直达 build，同时验证 CLI `bw workpack new --escaped` 与 MCP `fixMode`
                c_esc, esc_res = _http_json(
                    srv,
                    '/api/workpacks',
                    method='POST',
                    headers=csrf_hdr,
                    body={
                        'title': '拆单尾差漏测修复',
                        'kind': 'fix',
                        'fixMode': 'escaped',
                        'name': 'fix-escaped-live',
                        'origin': {'moduleIds': ['orders'], 'summary': '线上拆单尾差'},
                    },
                )
                self.assertEqual(201, c_esc, esc_res)
                self.assertEqual('escaped', esc_res['workpack']['fixMode'])
                esc_dir = ws / esc_res['workpack']['location']
                (esc_dir / 'brief.md').write_text('# 漏测复盘\n现象：尾差；归类：防线；要点：末笔兜底。\n', encoding='utf-8')
                c_esc_cf, esc_cf = _http_json(
                    srv,
                    '/api/workpacks/fix-escaped-live/confirm',
                    method='POST',
                    headers=csrf_hdr,
                    body={'gate': 'scope', 'by': 'owner'},
                )
                self.assertEqual(200, c_esc_cf, esc_cf)
                self.assertEqual('build', esc_cf['workpack']['stage'])

                p_cli_esc = subprocess.run(
                    [
                        sys.executable, '-m', 'boundwright', 'workpack', 'new',
                        '--workspace', str(ws), '--title', 'CLI 漏测工作包', '--kind', 'fix',
                        '--escaped', '--name', 'fix-escaped-cli', '--module', 'orders', '--json',
                    ],
                    cwd=ROOT, capture_output=True, text=True,
                )
                self.assertEqual(0, p_cli_esc.returncode, p_cli_esc.stderr or p_cli_esc.stdout)
                self.assertEqual('escaped', json.loads(p_cli_esc.stdout)['workpack']['fixMode'])

                from boundwright.mcp_server import BoundwrightMcpDispatcher
                mcp_disp = BoundwrightMcpDispatcher(ws)
                mcp_resp = mcp_disp.handle_request({
                    'jsonrpc': '2.0',
                    'id': 1,
                    'method': 'tools/call',
                    'params': {
                        'name': 'bw_create_workpack',
                        'arguments': {
                            'workspace': str(ws),
                            'title': 'MCP 事后补录工作包',
                            'kind': 'fix',
                            'fixMode': 'post-hoc',
                            'name': 'fix-posthoc-mcp',
                        },
                    },
                })
                self.assertEqual('post-hoc', mcp_resp['result']['structuredContent']['workpack']['fixMode'])

                # 8) 离线 HTML 导出内嵌 payload.workbench.workpacks 并通过 check_offline_html 校验
                out_offline = ws / 'offline-with-workpacks.html'
                exp_code, exp_res = _http_json(
                    srv,
                    '/api/export-html',
                    method='POST',
                    headers=csrf_hdr,
                    body={'outputPath': str(out_offline)},
                )
                self.assertEqual(200, exp_code, exp_res)
                raw_offline = out_offline.read_text(encoding='utf-8')
                m_off = re.search(r'<script type="application/json" id="statechart-ir-data">(.*?)</script>', raw_offline, re.S)
                self.assertIsNotNone(m_off)
                off_payload = json.loads(m_off.group(1))
                self.assertIn('fix-refund-dup', [w['name'] for w in off_payload['workbench']['workpacks']])
                self.assertIn('fix-escaped-live', [w['name'] for w in off_payload['workbench']['workpacks']])

    def test_rationale_launch_endpoint_host_dispatch_fallback_and_csrf_protection(self):
        import io
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-rationale-launch'
            initialize_playground(output=ws)

            captured_reqs: list[dict] = []

            class _FakeResp:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def read(self) -> bytes:
                    return json.dumps({'conversation': {'id': 'conv-rationale-01'}}).encode('utf-8')

            def _fake_opener(req, timeout=5.0):
                captured_reqs.append({
                    'url': req.full_url,
                    'body': json.loads(req.data.decode('utf-8')),
                })
                return _FakeResp()

            with BlueprintLiveServer(ws, poll_interval=0.2, session_opener=_fake_opener) as srv:
                token = srv.hub.csrf_token
                csrf_hdr = {'X-BW-CSRF-Token': token}

                # 1) 缺 CSRF Token 或跨源 Origin 一律 403 拒绝
                c_no_csrf, _ = _http_json(srv, '/api/rationale/launch', method='POST', body={'moduleIds': ['orders']})
                self.assertEqual(403, c_no_csrf)
                c_bad_origin, _ = _http_json(
                    srv,
                    '/api/rationale/launch',
                    method='POST',
                    headers={**csrf_hdr, 'Origin': 'http://evil.example.com'},
                    body={'moduleIds': ['orders']},
                )
                self.assertEqual(403, c_bad_origin)

                # 2) 无宿主凭证时回退返回可复制短指令（集中对齐与指定模块两种形式）
                auth_file = ws / '.boundwright/runtime/host-auth.json'
                if auth_file.is_file():
                    auth_file.unlink()
                with mock.patch.dict(os.environ, {'ANTIGRAVITY_LS_ADDRESS': '', 'ANTIGRAVITY_CSRF_TOKEN': ''}, clear=False):
                    c_fb_all, res_fb_all = _http_json(srv, '/api/rationale/launch', method='POST', headers=csrf_hdr, body={})
                    c_fb_mod, res_fb_mod = _http_json(
                        srv, '/api/rationale/launch', method='POST', headers=csrf_hdr, body={'moduleIds': ['orders']}
                    )
                self.assertEqual(200, c_fb_all, res_fb_all)
                self.assertFalse(res_fb_all['launched'])
                self.assertEqual('copy-command-fallback', res_fb_all['channel'])
                self.assertEqual('/bw clarify', res_fb_all['shortCommand'])
                self.assertEqual(200, c_fb_mod, res_fb_mod)
                self.assertFalse(res_fb_mod['launched'])
                self.assertEqual('/bw clarify orders', res_fb_mod['shortCommand'])

                # 3) 存在宿主凭证时自动拉起会话并注入 `/bw clarify orders coupons`
                auth_file.parent.mkdir(parents=True, exist_ok=True)
                auth_file.write_text(
                    json.dumps({'lsAddress': '127.0.0.1:49999', 'csrfToken': 'ls-secret'}),
                    encoding='utf-8',
                )
                c_ok, res_ok = _http_json(
                    srv,
                    '/api/rationale/launch',
                    method='POST',
                    headers=csrf_hdr,
                    body={'moduleIds': ['orders', 'coupons']},
                )
                self.assertEqual(200, c_ok, res_ok)
                self.assertTrue(res_ok['launched'])
                self.assertEqual('conv-rationale-01', res_ok['conversationId'])
                self.assertEqual('/bw clarify orders coupons', res_ok['shortCommand'])
                self.assertEqual(1, len(captured_reqs))
                self.assertIn('/bw clarify orders coupons', json.dumps(captured_reqs[0]['body'], ensure_ascii=False))

    def test_hub_pool_whitelist_multi_tab_isolation_and_group_daemon_reuse(self):
        from boundwright.federation_kernel import write_group_manifest

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'
            suite = base / 'acme-group'
            web_ws = suite / 'acme-web'
            api_ws = suite / 'acme-api'
            secret_ws = base / 'unregistered-secret'
            initialize_playground(output=web_ws)
            initialize_playground(output=api_ws)
            secret_ws.mkdir(parents=True)

            write_group_manifest(
                suite,
                group_id='acme',
                name='Acme Suite',
                members=[
                    {'repo': 'acme-web', 'path': './acme-web', 'role': 'frontend'},
                    {'repo': 'acme-api', 'path': './acme-api', 'role': 'backend'},
                ],
            )

            with mock.patch.dict(os.environ, {'BOUNDWRIGHT_HOME': str(bw_home)}, clear=False):
                with BlueprintLiveServer(web_ws, poll_interval=0.12) as srv:
                    token = srv.hub.csrf_token
                    csrf_hdr = {'X-BW-CSRF-Token': token}

                    # 1) 默认读取 web_ws，同时返回项目组关联工作区列表
                    c_def, st_def = _http_json(srv, '/api/state')
                    self.assertEqual(200, c_def)
                    self.assertEqual(str(web_ws), st_def['workspace'])
                    in_grp = [w for w in st_def.get('workspaces', []) if w.get('inCurrentGroup')]
                    group_roots = [w for w in in_grp if w.get('isGroupRoot')]
                    self.assertEqual(1, len(group_roots))
                    ws_aliases = [w.get('alias') for w in in_grp if not w.get('isGroupRoot')]
                    self.assertEqual(['acme-web', 'acme-api'], ws_aliases)

                    # 2) 未注册路径不论 GET ?ws= 还是 POST X-BW-Workspace 一律 403 拦截
                    c_forbid_get, _ = _http_json(srv, f'/api/state?ws={secret_ws}')
                    self.assertEqual(403, c_forbid_get)
                    c_forbid_post, _ = _http_json(
                        srv,
                        '/api/sync-branch',
                        method='POST',
                        headers={**csrf_hdr, 'X-BW-Workspace': str(secret_ws)},
                        body={},
                    )
                    self.assertEqual(403, c_forbid_post)

                    # 3) 通过逻辑别名与规范路径均可独立请求，且不会改写默认/其他标签页工作区
                    c_api, st_api = _http_json(srv, '/api/state?ws=acme-api')
                    self.assertEqual(200, c_api, st_api)
                    self.assertEqual(str(api_ws), st_api['workspace'])

                    c_still_web, st_still_web = _http_json(srv, '/api/state')
                    self.assertEqual(200, c_still_web)
                    self.assertEqual(str(web_ws), st_still_web['workspace'])

                    # 4) 在线注入桥接包含 switchWorkspace，而静态离线渲染零注入
                    c_html, raw_html = _srv_request(srv, '/?ws=acme-api')
                    self.assertEqual(200, c_html)
                    html_str = raw_html.decode('utf-8')
                    self.assertIn('switchWorkspace', html_str)

                    # 5) 双标签页分别订阅 acme-web 与 acme-api 的 SSE，事件互不串台
                    conn_web = _SocketpairHTTPConnection(srv)
                    conn_api = _SocketpairHTTPConnection(srv)
                    try:
                        conn_web.request(
                            'GET',
                            '/api/events?ws=acme-web',
                            headers={'Host': f'127.0.0.1:{srv.port}', 'Accept': 'text/event-stream'},
                        )
                        resp_web = conn_web.getresponse()
                        conn_api.request(
                            'GET',
                            '/api/events?ws=acme-api',
                            headers={'Host': f'127.0.0.1:{srv.port}', 'Accept': 'text/event-stream'},
                        )
                        resp_api = conn_api.getresponse()

                        init_web = resp_web.fp.readline().decode('utf-8') + resp_web.fp.readline().decode('utf-8')
                        _ = resp_web.fp.readline()
                        init_api = resp_api.fp.readline().decode('utf-8') + resp_api.fp.readline().decode('utf-8')
                        _ = resp_api.fp.readline()
                        self.assertIn(str(web_ws), init_web)
                        self.assertIn(str(api_ws), init_api)

                        append_live_event(api_ws, 'agent.progress', step='api-only-step', summary='api event')
                        srv.pool.get_hub('acme-api').check_updates()
                        srv.pool.get_hub('acme-web').check_updates()

                        api_chunk = ''
                        for _ in range(3):
                            api_chunk += resp_api.fp.readline().decode('utf-8')
                        self.assertIn('api-only-step', api_chunk)
                    finally:
                        conn_web.close()
                        conn_api.close()

                    # 6) 同组子仓调用 ensure_daemon_server 幂等复用已存活实例并返回 ?ws=acme-api 深链
                    reused = ensure_daemon_server(api_ws)
                    self.assertTrue(reused['reused'])
                    self.assertEqual(srv.port, reused['port'])
                    self.assertIn('ws=acme-api', reused['url'])

    def test_symlink_escape_403_malformed_peers_resilience_sse_reconnect_and_alias_url_bridge(self):
        from boundwright.federation_kernel import write_group_manifest

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'
            suite = base / 'acme-group-sec'
            web_ws = suite / 'acme-web'
            api_ws = suite / 'acme-api'
            outside_ws = base / 'outside-secret'
            initialize_playground(output=web_ws)
            initialize_playground(output=api_ws)
            initialize_playground(output=outside_ws)

            write_group_manifest(
                suite,
                group_id='acme',
                name='Acme Suite',
                members=[
                    {'repo': 'acme-web', 'path': './acme-web'},
                    {'repo': 'acme-api', 'path': './acme-api'},
                ],
            )

            with mock.patch.dict(os.environ, {'BOUNDWRIGHT_HOME': str(bw_home)}, clear=False):
                with BlueprintLiveServer(web_ws, poll_interval=0.08) as srv:
                    # 1) 在线注入桥接切仓更新 URL 时必须优先映射逻辑别名（?ws=acme-api）而非暴露机器绝对路径
                    c_idx, raw_idx = _srv_request(srv, '/')
                    self.assertEqual(200, c_idx)
                    idx_html = raw_idx.decode('utf-8')
                    self.assertIn('matched.alias', idx_html)

                    # 2) 非默认工作区（acme-api）双连接并发退订/保持时，退订连接 A 不得掐断连接 B 的后台推送与 SSE 循环
                    conn_a = _SocketpairHTTPConnection(srv)
                    conn_b = _SocketpairHTTPConnection(srv)
                    try:
                        for c in (conn_a, conn_b):
                            c.request(
                                'GET',
                                '/api/events?ws=acme-api',
                                headers={'Host': f'127.0.0.1:{srv.port}', 'Accept': 'text/event-stream'},
                            )
                        resp_a = conn_a.getresponse()
                        resp_b = conn_b.getresponse()
                        for r in (resp_a, resp_b):
                            _ = r.fp.readline()
                            _ = r.fp.readline()
                            _ = r.fp.readline()

                        # 关闭连接 A 再立刻新建连接 C 并关闭连接 B，验证连接 C 仍由后台 monitor 线程实时收到新事件
                        conn_a.close()
                        time.sleep(0.05)
                        conn_c = _SocketpairHTTPConnection(srv)
                        try:
                            conn_c.request(
                                'GET',
                                '/api/events?ws=acme-api',
                                headers={'Host': f'127.0.0.1:{srv.port}', 'Accept': 'text/event-stream'},
                            )
                            resp_c = conn_c.getresponse()
                            _ = resp_c.fp.readline()
                            _ = resp_c.fp.readline()
                            _ = resp_c.fp.readline()
                            conn_b.close()
                            time.sleep(0.12)
                            append_live_event(api_ws, 'agent.progress', step='after-unsub-race', summary='still alive')
                            chunk_c = ''
                            for _ in range(3):
                                line = resp_c.fp.readline().decode('utf-8')
                                self.assertTrue(line, '活跃 SSE 连接在兄弟连接退订后不应被意外断开')
                                chunk_c += line
                            self.assertIn('after-unsub-race', chunk_c)
                        finally:
                            conn_c.close()
                    finally:
                        conn_a.close()
                        conn_b.close()

                    # 3) 磁盘 peers.json 被手工写坏时 /api/state 优雅降级返回 200 并附带校验错误，不崩溃 500
                    bad_peers_file = web_ws / '.boundwright/peers.json'
                    bad_peers_file.parent.mkdir(parents=True, exist_ok=True)
                    bad_peers_file.write_text('{"contractVersion": "1.0", "repoMap": ["/abs"]}', encoding='utf-8')
                    c_bad_peers, st_bad_peers = _http_json(srv, '/api/state?ws=acme-web')
                    self.assertEqual(200, c_bad_peers)
                    self.assertIn('error', st_bad_peers['payload']['workbench']['federation'])
                    bad_peers_file.unlink()

                    # 4) 项目组目录内篡改注入指向父目录外部的符号链接时，请求该别名与外部路径均必须 403 拒绝
                    (suite / 'escape-link').symlink_to(outside_ws, target_is_directory=True)
                    (suite / '.boundwright-group.json').write_text(
                        json.dumps({
                            'contractVersion': '1.0',
                            'groupId': 'acme',
                            'members': [
                                {'repo': 'acme-web', 'path': './acme-web'},
                                {'repo': 'escape', 'path': './escape-link'},
                            ],
                        }),
                        encoding='utf-8',
                    )
                    c_esc_alias, _ = _http_json(srv, '/api/state?ws=escape')
                    c_esc_path, _ = _http_json(srv, f'/api/state?ws={outside_ws}')
                    self.assertEqual(403, c_esc_alias)
                    self.assertEqual(403, c_esc_path)


if __name__ == '__main__':
    unittest.main()
