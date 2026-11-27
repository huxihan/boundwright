"""测试纯标准库 MCP Server（含 aux_pane MCP App 资源）、本地会话创建连接器与生命周期 Hooks。"""
from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright.hook_runner import run_hook_cli  # noqa: E402
from boundwright.intent_store import create_intent, read_live_events  # noqa: E402
from boundwright.mcp_server import (  # noqa: E402
    BLUEPRINT_RESOURCE_URI,
    MCP_APP_MIME_TYPE,
    serve_mcp_stdio,
)
from boundwright.playground import initialize_playground  # noqa: E402
from boundwright.server import (  # noqa: E402
    build_create_conversation_request,
    launch_host_conversation_for_intent,
)


class McpAndLifecycleHooksTests(unittest.TestCase):
    def _load_seed_helper(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            '_intent_seed_mod',
            ROOT / 'tests/onboarding-and-distribution/test_intent_store_and_apply.py',
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_mcp_stdio_app_resource_and_tool_roundtrip(self):
        mod = self._load_seed_helper()
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-mcp'
            initialize_playground(output=ws)
            cid = mod._seed_workspace_with_orphan_blueprint(ws)

            requests = [
                {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-03-26'}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'resources/read', 'params': {'uri': BLUEPRINT_RESOURCE_URI}},
                {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'open_blueprint', 'arguments': {}}},
                {
                    'jsonrpc': '2.0',
                    'id': 5,
                    'method': 'tools/call',
                    'params': {
                        'name': 'bw_create_intent',
                        'arguments': {
                            'kind': 'clarify-understanding',
                            'targetModules': ['orders'],
                            'autoApply': True,
                            'payload': {
                                'clarifications': [
                                    {
                                        'clusterId': cid,
                                        'moduleId': 'orders',
                                        'decision': 'cleanup-planned',
                                        'unitIds': ['vip-fast-pass'],
                                        'paths': ['demo_cli.py'],
                                    }
                                ]
                            },
                        },
                    },
                },
            ]
            stdin_buf = io.BytesIO(
                ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in requests).encode('utf-8')
            )
            stdout_buf = io.BytesIO()
            code = serve_mcp_stdio(ws, stdin=stdin_buf, stdout=stdout_buf)
            self.assertEqual(0, code)

            responses = [
                json.loads(line)
                for line in stdout_buf.getvalue().decode('utf-8').splitlines()
                if line.strip()
            ]
            by_id = {r['id']: r for r in responses}
            self.assertEqual('boundwright', by_id[1]['result']['serverInfo']['name'])

            tools = {t['name']: t for t in by_id[2]['result']['tools']}
            self.assertIn('open_blueprint', tools)
            meta = tools['open_blueprint']['_meta']
            self.assertEqual(BLUEPRINT_RESOURCE_URI, meta['ui']['resourceUri'])
            entrypoints = meta['com.google.antigravity/ui']['entrypoints']
            self.assertTrue(any(ep['type'] == 'aux_pane' for ep in entrypoints))

            res_contents = by_id[3]['result']['contents'][0]
            self.assertEqual(MCP_APP_MIME_TYPE, res_contents['mimeType'])
            self.assertIn('data-bw-runtime="mcp-app"', res_contents['text'])

            # open_blueprint 传空参数 {} 必须正常返回当前工作区状态
            open_sc = by_id[4]['result']['structuredContent']
            self.assertEqual('mcp-app', open_sc['capabilities']['mode'])
            self.assertEqual(1, open_sc['payload']['ir']['understanding']['summary']['orphanTodoCount'])

            # bw_create_intent autoApply 后闭合 ORPHAN_IMPL
            created_sc = by_id[5]['result']['structuredContent']
            self.assertEqual('completed', created_sc['intent']['status'])

    def test_conversation_service_connector_and_lifecycle_hooks_guard_and_telemetry(self):
        mod = self._load_seed_helper()
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-hooks'
            initialize_playground(output=ws)
            mod._seed_workspace_with_orphan_blueprint(ws)

            # 将 coupons 设为 L0 黑盒保护区，orders 设为 L2 受控开发模块
            from boundwright.intent_store import _apply_decisions_to_blueprint
            _apply_decisions_to_blueprint(
                ws,
                [
                    {'moduleId': 'orders', 'level': 'L2', 'owner': 'Owner', 'reason': '主力迭代模块'},
                    {'moduleId': 'coupons', 'level': 'L0', 'owner': 'Owner', 'reason': '外围黑盒封禁'},
                ],
            )

            # 1) 验证 Antigravity ConversationService/CreateConversation 请求封装与模拟拉起
            intent = create_intent(
                ws,
                kind='implement-solutions',
                title='修复订单越权取消偏差',
                target_modules=['orders'],
                allowed_paths=['orders/service.py'],
                protected_paths=['coupons/wallet.py'],
            )
            creds = {
                'hostKind': 'antigravity',
                'lsAddress': '127.0.0.1:42100',
                'csrfToken': 'mock-csrf-secret',
                'projectId': 'proj-demo',
            }
            url, headers, payload = build_create_conversation_request(intent, creds)
            self.assertEqual('http://127.0.0.1:42100/product.v1.ConversationService/CreateConversation', url)
            self.assertEqual('1', headers['Connect-Protocol-Version'])
            self.assertEqual('mock-csrf-secret', headers['x-antigravity-csrf-token'])
            self.assertIn(f"/bw apply {intent['intentId']}", payload['prompt'][0]['text'])

            # 通过显式注入凭证与 mock opener 验证自动拉起新会话
            class _FakeResp:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return None

                def read(self):
                    return json.dumps({'conversation': {'id': 'conv-9988'}}).encode('utf-8')

            launched = launch_host_conversation_for_intent(
                ws,
                intent,
                creds=creds,
                opener=lambda req, timeout=5.0: _FakeResp(),
            )
            self.assertTrue(launched['launched'])
            self.assertEqual('conv-9988', launched['conversationId'])

            # 2) PreToolUse 钩子：写入 L0 黑盒模块 coupons/wallet.py 必须返回 decision="deny"
            _, deny_resp = run_hook_cli(
                event_name='PreToolUse',
                raw_stdin=json.dumps(
                    {
                        'workspacePaths': [str(ws)],
                        'hookEventName': 'PreToolUse',
                        'toolCall': {
                            'name': 'edit_file',
                            'args': {'Path': str(ws / 'coupons/wallet.py')},
                        },
                    }
                ),
            )
            self.assertEqual('deny', deny_resp['decision'])
            self.assertIn('coupons/wallet.py', deny_resp['reason'])

            # 写入受控模块 orders/service.py 返回 decision="allow"
            _, allow_resp = run_hook_cli(
                event_name='PreToolUse',
                raw_stdin=json.dumps(
                    {
                        'workspacePaths': [str(ws)],
                        'hookEventName': 'PreToolUse',
                        'toolCall': {
                            'name': 'edit_file',
                            'args': {'Path': str(ws / 'orders/service.py')},
                        },
                    }
                ),
            )
            self.assertEqual('allow', allow_resp['decision'])

            # 3) PostToolUse 与 Stop 钩子自动写入实时进度事件流
            _, post_resp = run_hook_cli(
                event_name='PostToolUse',
                raw_stdin=json.dumps(
                    {
                        'workspacePaths': [str(ws)],
                        'hookEventName': 'PostToolUse',
                        'toolCall': {
                            'name': 'edit_file',
                            'args': {'Path': str(ws / 'orders/service.py')},
                        },
                    }
                ),
            )
            self.assertEqual({}, post_resp)

            _, stop_resp = run_hook_cli(
                event_name='Stop',
                raw_stdin=json.dumps({'workspacePaths': [str(ws)], 'hookEventName': 'Stop'}),
            )
            self.assertEqual('allow', stop_resp['decision'])

            events = read_live_events(ws)
            ev_types = [e['type'] for e in events]
            self.assertIn('hook.blocked', ev_types)
            self.assertIn('agent.progress', ev_types)
            self.assertIn('agent.idle', ev_types)


if __name__ == '__main__':
    unittest.main()
