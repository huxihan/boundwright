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

    def test_pre_tool_use_dual_layer_default_deny_and_running_intent_whitelist(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()

            # 1) 未纳管普通代码仓库：零干扰放行且不创建 .boundwright 目录
            plain_ws = base / 'plain-unmanaged-repo'
            plain_ws.mkdir(parents=True)
            _, plain_resp = run_hook_cli(
                event_name='PreToolUse',
                raw_stdin=json.dumps(
                    {
                        'workspacePaths': [str(plain_ws)],
                        'hookEventName': 'PreToolUse',
                        'toolCall': {
                            'name': 'write_file',
                            'args': {'Path': str(plain_ws / 'src/anything.py')},
                        },
                    }
                ),
            )
            self.assertEqual('allow', plain_resp['decision'])
            self.assertFalse((plain_ws / '.boundwright').exists())

            # 2) 无 L0 黑盒模块的全激活硬化工作区：Default-Deny 拦截越界新建/修改未纳管代码，放行受控源码与合规文档配置
            ws = base / 'zero-l0-hardened'
            initialize_playground(output=ws)
            snap_dir = ws / '.boundwright/hardening/snapshots/snapshot-00000001'
            snap_dir.mkdir(parents=True)
            (ws / '.boundwright/hardening/CURRENT.json').write_text(
                json.dumps({'directory': 'snapshots/snapshot-00000001', 'revision': 1}),
                encoding='utf-8',
            )
            manifest = {
                'contractVersion': '1.0',
                'manifestId': 'hardening-demo',
                'modules': [
                    {
                        'moduleId': 'orders',
                        'mode': 'active-hardening',
                        'governanceLevel': 'L2',
                        'ownedPaths': ['orders/__init__.py', 'orders/service.py'],
                        'pureKernelPaths': [],
                        'entangledPaths': [],
                        'allowedNewFileGlobs': ['orders/**/*sprout*', 'orders/**/*kernel*', 'tests/orders/**'],
                        'testSuites': {'tier1Unit': ['python3 -m unittest discover -s tests/orders']},
                    },
                    {
                        'moduleId': 'coupons',
                        'mode': 'active-hardening',
                        'governanceLevel': 'L2',
                        'ownedPaths': ['coupons/__init__.py', 'coupons/wallet.py'],
                        'pureKernelPaths': [],
                        'entangledPaths': [],
                        'allowedNewFileGlobs': ['coupons/**/*sprout*'],
                        'testSuites': {'tier1Unit': []},
                    },
                ],
                'protectedZones': [],
                'coverageLedger': {'tier1UnitMatrix': [], 'tier2BoundaryContracts': [], 'tier3TargetedSmoke': []},
                'freshnessGates': [],
            }
            (snap_dir / 'hardening-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')

            def _pre_hook(rel_target: str, tool_name: str = 'write_file') -> dict:
                _, resp = run_hook_cli(
                    event_name='PreToolUse',
                    raw_stdin=json.dumps(
                        {
                            'workspacePaths': [str(ws)],
                            'hookEventName': 'PreToolUse',
                            'toolCall': {
                                'name': tool_name,
                                'args': {'Path': str(ws / rel_target)},
                            },
                        }
                    ),
                )
                return resp

            # 受控模块源码、允许新建的 Sprout 单元以及标准文档/OpenSpec/测试目录全部正常放行
            for ok_rel in (
                'orders/service.py',
                'coupons/wallet.py',
                'orders/cancel_sprout.py',
                'README.md',
                'pyproject.toml',
                'docs/design/notes.md',
                'openspec/changes/demo/tasks.md',
                '.agents/skills/custom/SKILL.md',
                'tests/orders/test_service.py',
                '.boundwright/runs/temp.json',
            ):
                resp = _pre_hook(ok_rel)
                self.assertEqual('allow', resp['decision'], f'合规路径被误拦截: {ok_rel} -> {resp}')

            # 只读工具即使指向未纳管路径也不应被写保护拦截
            self.assertEqual('allow', _pre_hook('payments/rogue.py', tool_name='read_file')['decision'])

            # 未纳管模块目录或不符合 allowedNewFileGlobs 的私自新建脚本被 Default-Deny 事前拒绝
            deny_unmanaged = _pre_hook('payments/rogue_gateway.py')
            self.assertEqual('deny', deny_unmanaged['decision'])
            self.assertIn('Default-Deny', deny_unmanaged['reason'])
            self.assertIn('payments/rogue_gateway.py', deny_unmanaged['reason'])

            deny_unregistered_in_mod = _pre_hook('orders/random_untracked_helper.py')
            self.assertEqual('deny', deny_unregistered_in_mod['decision'])

            # 3) 当前分支存在 running 态施工类 ActionIntent 时：跨模块顺手改另一已硬化模块源码被事前拦截
            intent = create_intent(
                ws,
                kind='implement-solutions',
                title='仅限 orders 模块修复越权取消',
                target_modules=['orders'],
                allowed_paths=['orders/service.py'],
            )
            intent_file = ws / '.boundwright/intents' / f"{intent['intentId']}.json"
            intent_doc = json.loads(intent_file.read_text(encoding='utf-8'))
            intent_doc['status'] = 'running'
            intent_file.write_text(json.dumps(intent_doc, ensure_ascii=False, indent=2), encoding='utf-8')

            self.assertEqual('allow', _pre_hook('orders/service.py', tool_name='edit_file')['decision'])
            self.assertEqual('allow', _pre_hook('orders/order_kernel.py', tool_name='write_file')['decision'])
            self.assertEqual('allow', _pre_hook('docs/design/orders.md', tool_name='write_file')['decision'])

            deny_cross_mod = _pre_hook('coupons/wallet.py', tool_name='edit_file')
            self.assertEqual('deny', deny_cross_mod['decision'])
            self.assertIn(intent['intentId'], deny_cross_mod['reason'])
            self.assertIn('coupons/wallet.py', deny_cross_mod['reason'])
            self.assertIn('--complete', deny_cross_mod['reason'])

            # 意图单完成后恢复两模块正常受控编辑
            intent_doc['status'] = 'completed'
            intent_file.write_text(json.dumps(intent_doc, ensure_ascii=False, indent=2), encoding='utf-8')
            self.assertEqual('allow', _pre_hook('coupons/wallet.py', tool_name='edit_file')['decision'])

            blocked_events = [e for e in read_live_events(ws) if e['type'] == 'hook.blocked']
            layers = {e.get('layer') for e in blocked_events}
            self.assertIn('manifest-default-deny', layers)
            self.assertIn('active-intent-whitelist', layers)


if __name__ == '__main__':
    unittest.main()
