"""动态交互式蓝图服务（bw serve）、幂等复用、CSRF/Origin 防护、SSE 实时事件推送与离线 HTML 导出单测。"""
import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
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
    probe_running_server,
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


if __name__ == '__main__':
    unittest.main()
