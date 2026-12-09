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

from boundwright.bootstrap import register_workspace  # noqa: E402
from boundwright.hook_runner import run_hook_cli  # noqa: E402
from boundwright.intent_store import create_intent, read_live_events  # noqa: E402
from boundwright.mcp_server import (  # noqa: E402
    BLUEPRINT_RESOURCE_URI,
    BoundwrightMcpDispatcher,
    MCP_APP_MIME_TYPE,
    serve_mcp_stdio,
)
from boundwright.playground import initialize_playground  # noqa: E402
from boundwright.server import (  # noqa: E402
    build_create_conversation_request,
    build_workpack_conversation_request,
    launch_host_conversation_for_intent,
    launch_host_conversation_for_workpack,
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
                {
                    'jsonrpc': '2.0',
                    'id': 6,
                    'method': 'tools/call',
                    'params': {
                        'name': 'bw_create_workpack',
                        'arguments': {
                            'title': '硬化订单模块测试',
                            'kind': 'harden',
                            'name': 'harden-orders-mcp',
                            'origin': {'moduleIds': ['orders'], 'summary': 'MCP 侧栏发起硬化'},
                            'adapter': 'builtin',
                        },
                    },
                },
                {
                    'jsonrpc': '2.0',
                    'id': 7,
                    'method': 'tools/call',
                    'params': {
                        'name': 'bw_confirm_workpack',
                        'arguments': {
                            'name': 'harden-orders-mcp',
                            'gate': 'scope',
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

            # open_blueprint 传空参数 {} 必须正常返回当前工作区状态（含 workpacks 与 workpackAdapter）
            open_sc = by_id[4]['result']['structuredContent']
            self.assertEqual('mcp-app', open_sc['capabilities']['mode'])
            self.assertEqual(1, open_sc['payload']['ir']['understanding']['summary']['orphanTodoCount'])
            self.assertEqual([], open_sc['workpacks'])
            self.assertIn('selected', open_sc['workpackAdapter'])
            self.assertIn('bw_create_workpack', tools)
            self.assertIn('bw_confirm_workpack', tools)

            # bw_create_intent autoApply 后闭合 ORPHAN_IMPL
            created_sc = by_id[5]['result']['structuredContent']
            self.assertEqual('completed', created_sc['intent']['status'])

            # bw_create_workpack 成功立项；尚未写评估时 bw_confirm_workpack 返回结构化错误
            wp_created = by_id[6]['result']['structuredContent']
            self.assertEqual('created', wp_created['status'])
            self.assertEqual('harden-orders-mcp', wp_created['workpack']['name'])
            self.assertTrue(by_id[7]['result']['isError'])

            # 写入评估文档后再次调用 bw_confirm_workpack 通过门禁
            wp_dir = ws / wp_created['workpack']['location']
            (wp_dir / 'brief.md').write_text('# 评估\n锁定 `orders` 模块单测。\n', encoding='utf-8')
            req2 = io.BytesIO(
                (
                    json.dumps(
                        {
                            'jsonrpc': '2.0',
                            'id': 8,
                            'method': 'tools/call',
                            'params': {
                                'name': 'bw_confirm_workpack',
                                'arguments': {'name': 'harden-orders-mcp', 'gate': 'scope', 'by': 'mcp-user'},
                            },
                        },
                        ensure_ascii=False,
                    )
                    + '\n'
                ).encode('utf-8')
            )
            out2 = io.BytesIO()
            self.assertEqual(0, serve_mcp_stdio(ws, stdin=req2, stdout=out2))
            resp8 = json.loads(out2.getvalue().decode('utf-8').strip())
            self.assertFalse(resp8['result']['isError'])
            self.assertEqual('spec', resp8['result']['structuredContent']['workpack']['stage'])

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

            # 验证工作包会话构造器与自动拉起（prompt=/bw workpack <name>, title=[Boundwright] <title>, tags 含 workpack + kind）
            wp_stub = {'name': 'fix-order-cancel', 'title': '修复订单越权取消', 'kind': 'fix'}
            wp_url, wp_hdrs, wp_body = build_workpack_conversation_request(wp_stub, creds)
            self.assertEqual(url, wp_url)
            self.assertEqual('[Boundwright] 修复订单越权取消', wp_body['title'])
            self.assertEqual(['boundwright', 'workpack', 'fix'], wp_body['tags'])
            self.assertEqual('/bw workpack fix-order-cancel', wp_body['prompt'][0]['text'])
            wp_launched = launch_host_conversation_for_workpack(
                ws,
                wp_stub,
                creds=creds,
                opener=lambda req, timeout=5.0: _FakeResp(),
            )
            self.assertTrue(wp_launched['launched'])
            self.assertEqual('conv-9988', wp_launched['conversationId'])
            self.assertEqual('/bw workpack fix-order-cancel', wp_launched['shortCommand'])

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
                'README.en.md',
                'pyproject.toml',
                'docs/design/notes.md',
                'openspec/changes/demo/tasks.md',
                '.agents/skills/custom/SKILL.md',
                'assets/bw/SKILL.en.md',
                'assets/bw/playground/PLAYGROUND.en.md',
                'assets/repo-hardening/contracts/hardening.en.md',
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

    def test_mcp_dispatcher_multi_workspace_registry_and_active_stickiness(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp).resolve()
            bw_home = tmp_root / 'bw-home'
            ws_a = tmp_root / 'project-alpha'
            ws_b = tmp_root / 'project-beta'
            initialize_playground(output=ws_a)
            initialize_playground(output=ws_b)

            register_workspace(ws_a, explicit_home=bw_home)
            register_workspace(ws_b, explicit_home=bw_home)

            # 全局插件无显式 workspace_root 启动：默认选中最近活跃登记的 project-beta，并返回两个已登记项目
            dispatcher = BoundwrightMcpDispatcher(None, explicit_home=bw_home)
            res_init = dispatcher.handle_request(
                {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'open_blueprint', 'arguments': {}}}
            )
            sc_init = res_init['result']['structuredContent']
            self.assertEqual(str(ws_b), sc_init['workspace'])
            self.assertEqual([str(ws_b), str(ws_a)], [w['path'] for w in sc_init['workspaces']])

            # 切换到 project-alpha 后，记忆当前激活工作区，后续无参调用保持在 project-alpha 不回跳
            res_sw = dispatcher.handle_request(
                {
                    'jsonrpc': '2.0',
                    'id': 2,
                    'method': 'tools/call',
                    'params': {'name': 'bw_get_state', 'arguments': {'workspace': str(ws_a)}},
                }
            )
            self.assertEqual(str(ws_a), res_sw['result']['structuredContent']['workspace'])

            res_poll = dispatcher.handle_request(
                {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'bw_get_state', 'arguments': {}}}
            )
            self.assertEqual(str(ws_a), res_poll['result']['structuredContent']['workspace'])

            # HTML 资源标题优先把当前项目名称放在最前
            res_html = dispatcher.handle_request(
                {'jsonrpc': '2.0', 'id': 4, 'method': 'resources/read', 'params': {'uri': BLUEPRINT_RESOURCE_URI}}
            )
            html_text = res_html['result']['contents'][0]['text']
            self.assertIn('<title>project-alpha', html_text)

    def test_mcp_create_intent_supports_rationale_decisions_schema_and_execution(self):
        mod = self._load_seed_helper()
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-mcp-rationale'
            initialize_playground(output=ws)
            mod._seed_workspace_with_orphan_blueprint(ws)
            mod.IntentStoreAndApplyTests()._seed_rationale_elements_into_workspace(ws)

            dispatcher = BoundwrightMcpDispatcher(ws)
            tools_res = dispatcher.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
            tools = {t['name']: t for t in tools_res['result']['tools']}
            payload_props = tools['bw_create_intent']['inputSchema']['properties']['payload']['properties']
            self.assertIn('rationaleDecisions', payload_props)
            self.assertEqual(
                ['confirm', 'refine', 'adopt-doc', 'adopt-code', 'defer'],
                payload_props['rationaleDecisions']['items']['properties']['decision']['enum'],
            )

            call_res = dispatcher.handle_request({
                'jsonrpc': '2.0',
                'id': 2,
                'method': 'tools/call',
                'params': {
                    'name': 'bw_create_intent',
                    'arguments': {
                        'kind': 'clarify-understanding',
                        'autoApply': True,
                        'payload': {
                            'channel': 'ui',
                            'rationaleDecisions': [
                                {'targetId': 'rationale-orders-design', 'decision': 'confirm'},
                            ],
                        },
                    },
                },
            })
            self.assertFalse(call_res['result']['isError'], call_res)
            sc = call_res['result']['structuredContent']
            self.assertEqual('completed', sc['intent']['status'])
            self.assertEqual(4, sc['applied']['result']['remainingPendingRationaleCount'])

    def test_mcp_state_bundle_exposes_project_group_and_federation_view(self):
        from boundwright.federation_kernel import (
            add_peer_link,
            join_registry_group,
            publish_peer_contract,
        )

        mod = self._load_seed_helper()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'
            web_ws = base / 'acme-web'
            api_ws = base / 'acme-api'
            initialize_playground(output=web_ws)
            initialize_playground(output=api_ws)
            mod._seed_workspace_with_orphan_blueprint(web_ws)
            mod._seed_workspace_with_orphan_blueprint(api_ws)

            join_registry_group(web_ws, group_id='acme', alias='acme-web', explicit_home=bw_home)
            join_registry_group(api_ws, group_id='acme', alias='acme-api', explicit_home=bw_home)
            publish_peer_contract(
                api_ws,
                contract_id='orders.pay.v1',
                module_id='orders',
                kind='http-api',
                title='订单支付接口',
            )
            add_peer_link(
                web_ws,
                local_module_id='orders',
                target_spec_or_repo='acme-api:orders#orders.pay.v1',
                title='调用支付服务',
                explicit_home=bw_home,
            )

            dispatcher = BoundwrightMcpDispatcher(web_ws, explicit_home=bw_home)
            res_web = dispatcher.handle_request({
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'tools/call',
                'params': {'name': 'bw_get_state', 'arguments': {}},
            })
            sc_web = res_web['result']['structuredContent']
            in_grp = [w for w in sc_web['workspaces'] if w.get('inCurrentGroup')]
            self.assertEqual(2, len(in_grp))
            self.assertTrue(all(w.get('workspaceKind') == 'group' for w in in_grp))
            fed_web = sc_web['payload']['workbench']['federation']
            self.assertEqual('RESOLVED', fed_web['peerLinks'][0]['status'])

            res_api = dispatcher.handle_request({
                'jsonrpc': '2.0',
                'id': 2,
                'method': 'tools/call',
                'params': {'name': 'bw_get_state', 'arguments': {'workspace': str(api_ws)}},
            })
            sc_api = res_api['result']['structuredContent']
            fed_api = sc_api['payload']['workbench']['federation']
            self.assertEqual('acme-web', fed_api['consumedByPeers'][0]['repo'])

    def test_mcp_quickstart_invalid_focus_returns_tool_error_and_single_workspace_kind(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bw_home = root / 'bw-home'
            ws = root / 'solo-app'
            (ws / 'src').mkdir(parents=True)
            (ws / 'src' / 'main.py').write_text('print("ok")\n', encoding='utf-8')
            dispatcher = BoundwrightMcpDispatcher(ws, explicit_home=bw_home)

            state_resp = dispatcher.handle_request({
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'tools/call',
                'params': {'name': 'bw_get_state', 'arguments': {}},
            })
            workspaces = state_resp['result']['structuredContent']['workspaces']
            self.assertEqual(1, len(workspaces))
            self.assertEqual('single', workspaces[0].get('workspaceKind'))

            bad_resp = dispatcher.handle_request({
                'jsonrpc': '2.0',
                'id': 2,
                'method': 'tools/call',
                'params': {
                    'name': 'bw_create_intent',
                    'arguments': {
                        'kind': 'scope-quickstart',
                        'autoApply': True,
                        'payload': {'focus': 'non-existent-dir'},
                    },
                },
            })
            self.assertIn('result', bad_resp)
            self.assertTrue(bad_resp['result']['isError'])
            self.assertIn('不存在', bad_resp['result']['structuredContent']['error'])

    def test_mcp_opening_unregistered_multi_repo_parent_persists_group_when_drilling_into_child(self) -> None:
        import importlib.util

        fed_test_path = Path(__file__).resolve().with_name('test_federation.py')
        spec = importlib.util.spec_from_file_location('bw_test_federation_helper', fed_test_path)
        assert spec and spec.loader
        fed_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fed_mod)
        _init_git_repo = fed_mod._init_git_repo
        _write_fake_blueprint_ir = fed_mod._write_fake_blueprint_ir

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bw_home = root / 'bw-home'
            suite = root / 'fresh-suite'
            child_a = suite / 'svc-a'
            child_b = suite / 'svc-b'
            _init_git_repo(child_a, branch='main')
            _init_git_repo(child_b, branch='main')
            _write_fake_blueprint_ir(child_a, 'svc-a', ['orders'])
            ir_file = child_a / '.boundwright/blueprint/snapshots/snapshot-00000001/statechart-ir.json'
            ir_doc = json.loads(ir_file.read_text(encoding='utf-8'))
            ir_doc['understanding'] = {'version': '1.0', 'defaultEntryView': True, 'projectGoal': {'statement': 'svc-a', 'reason': None, 'confirmed': True}, 'actors': [], 'modules': [], 'orphanTodos': [], 'summary': {'totalRequirements': 0, 'totalImplementations': 0, 'orphanUnitCount': 0, 'orphanTodoCount': 0, 'alignedRequirementCount': 0, 'unimplementedRequirementCount': 0}}
            ir_file.write_text(json.dumps(ir_doc), encoding='utf-8')

            # 全新未登记且无 .boundwright-group.json 的多子仓父目录
            dispatcher = BoundwrightMcpDispatcher(suite, explicit_home=bw_home)
            res_parent = dispatcher.handle_request({
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'tools/call',
                'params': {'name': 'bw_get_state', 'arguments': {'workspace': str(suite)}},
            })
            sc_parent = res_parent['result']['structuredContent']
            self.assertEqual('group-overview:fresh-suite', sc_parent['payload']['ir']['model']['modelId'])
            self.assertEqual(1, sc_parent['payload']['workbench']['groupOverview']['mappedRepos'])
            self.assertFalse((suite / '.boundwright').exists())

            # 切入子仓 svc-a 后，依然保留 fresh-suite 仓库组根节点与兄弟子仓归属
            res_child = dispatcher.handle_request({
                'jsonrpc': '2.0',
                'id': 2,
                'method': 'tools/call',
                'params': {'name': 'bw_get_state', 'arguments': {'workspace': str(child_a)}},
            })
            sc_child = res_child['result']['structuredContent']
            in_grp = [w for w in sc_child['workspaces'] if w.get('inCurrentGroup')]
            roots = [w for w in in_grp if w.get('isGroupRoot')]
            members = [w for w in in_grp if not w.get('isGroupRoot')]
            self.assertEqual(1, len(roots))
            self.assertEqual(suite.resolve(), Path(roots[0]['path']).resolve())
            self.assertEqual({'svc-a', 'svc-b'}, {m['name'] for m in members})


if __name__ == '__main__':
    unittest.main()
