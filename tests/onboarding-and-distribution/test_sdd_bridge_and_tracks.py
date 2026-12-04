"""SDD 可视化配置器、OpenSpec 幂等自动扫描纳管、托管指引非破坏性注入与四轨道钩子门禁单测。"""
from __future__ import annotations

import contextlib
import http.client
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright import workpacks as wp_mod  # noqa: E402
from boundwright.hook_runner import evaluate_hook_event  # noqa: E402
from boundwright.mcp_server import BoundwrightMcpDispatcher  # noqa: E402
from boundwright.playground import initialize_playground  # noqa: E402
from boundwright.server import BlueprintLiveServer  # noqa: E402


class _SocketpairHTTPConnection(http.client.HTTPConnection):
    def __init__(self, srv: BlueprintLiveServer) -> None:
        super().__init__('127.0.0.1', srv.port, timeout=8.0)
        self._srv = srv

    def connect(self) -> None:
        self.sock = self._srv.open_socketpair_connection()


def _http_json(
    srv: BlueprintLiveServer,
    path: str,
    *,
    method: str = 'GET',
    body: dict | None = None,
) -> tuple[int, dict]:
    hdrs = {
        'Host': f'127.0.0.1:{srv.port}',
        'Accept': 'application/json',
        'Connection': 'close',
        'X-BW-CSRF-Token': srv.hub.csrf_token,
    }
    raw_data = None
    if body is not None:
        hdrs['Content-Type'] = 'application/json'
        raw_data = json.dumps(body, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(f'{srv.url}{path}', data=raw_data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8') or '{}')
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode('utf-8') or '{}')
    except (PermissionError, urllib.error.URLError) as exc:
        if isinstance(exc, urllib.error.URLError) and not isinstance(exc.reason, PermissionError):
            raise
        conn = _SocketpairHTTPConnection(srv)
        try:
            conn.request(method, path, body=raw_data, headers=hdrs)
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read().decode('utf-8') or '{}')
        finally:
            conn.close()


def _run_cli_json(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = bw_cli.main(argv)
        except SystemExit as exc:
            code = int(exc.code or 0)
    raw = out.getvalue().strip() or err.getvalue().strip() or '{}'
    return code, json.loads(raw)


def _write_minimal_blueprint(ws: Path) -> None:
    bp_root = ws / '.boundwright/blueprint'
    snap = bp_root / 'snapshots/snapshot-00000001'
    snap.mkdir(parents=True, exist_ok=True)
    ir = {
        'irVersion': '1.0',
        'contractVersion': '1.0',
        'model': {'modelId': 'model-demo', 'contractVersion': '1.0', 'revision': 1, 'digest': '1' * 64},
        'project': {'id': 'demo', 'name': 'Demo'},
        'scope': 'orders and coupons',
        'synthetic': False,
        'readyModuleIds': ['orders', 'coupons', 'shared'],
        'modules': [
            {
                'id': 'orders',
                'ref': 'orders@1',
                'name': '订单',
                'purpose': '订单流转',
                'boundary': '仅写订单',
                'status': 'agreed',
                'ready': True,
                'coverage': {},
                'smellReview': {},
                'stateMachineIds': [],
                'ownership': {
                    'owned': [{'id': 'u-orders', 'moduleId': 'orders', 'paths': ['orders/service.py'], 'symbols': [], 'sourceRefs': []}],
                    'entangledDrift': [],
                    'sharedInfraReverse': [],
                },
                'smells': [],
                'risk': {'DRIFT': 0, 'GAP': 0, 'UNHANDLED_GAP': 0, 'counterexamples': 0, 'deadlocks': 0, 'unreachable': 0, 'smells': 0},
            },
            {
                'id': 'coupons',
                'ref': 'coupons@1',
                'name': '优惠券',
                'purpose': '券包管理',
                'boundary': 'L0 保护',
                'status': 'agreed',
                'ready': True,
                'coverage': {},
                'smellReview': {},
                'stateMachineIds': [],
                'ownership': {
                    'owned': [{'id': 'u-coupons', 'moduleId': 'coupons', 'paths': ['coupons/wallet.py'], 'symbols': [], 'sourceRefs': []}],
                    'entangledDrift': [],
                    'sharedInfraReverse': [],
                },
                'smells': [],
                'risk': {'DRIFT': 0, 'GAP': 0, 'UNHANDLED_GAP': 0, 'counterexamples': 0, 'deadlocks': 0, 'unreachable': 0, 'smells': 0},
            },
            {
                'id': 'shared',
                'ref': 'shared@1',
                'name': '共享底座',
                'purpose': '连接与事务',
                'boundary': '共享存储',
                'status': 'agreed',
                'ready': True,
                'coverage': {},
                'smellReview': {},
                'stateMachineIds': [],
                'ownership': {
                    'owned': [{'id': 'u-shared', 'moduleId': 'shared', 'paths': ['shared/db.py'], 'symbols': [], 'sourceRefs': []}],
                    'entangledDrift': [],
                    'sharedInfraReverse': [],
                },
                'smells': [],
                'risk': {'DRIFT': 0, 'GAP': 0, 'UNHANDLED_GAP': 0, 'counterexamples': 0, 'deadlocks': 0, 'unreachable': 0, 'smells': 0},
            },
        ],
        'boundaries': [],
        'sharedObjects': [],
        'stateMachines': [],
        'ownership': {'owned': [], 'sharedInfra': [], 'entangledDrift': []},
        'governance': {
            'plannerVersion': '1.0',
            'smellToPattern': {},
            'sourceToPattern': {},
            'items': [],
            'rejected': [],
            'modules': [
                {
                    'moduleId': 'orders',
                    'itemIds': [],
                    'bindingDigest': '1' * 64,
                    'recommendedLevel': 'L2',
                    'decision': {'status': 'approved', 'level': 'L2', 'owner': 'user', 'reason': 'ok', 'approvedDigest': '1' * 64},
                    'handoff': None,
                },
                {
                    'moduleId': 'coupons',
                    'itemIds': [],
                    'bindingDigest': '2' * 64,
                    'recommendedLevel': 'L0',
                    'decision': {'status': 'deferred', 'level': 'L0', 'owner': 'user', 'reason': 'freeze', 'approvedDigest': '2' * 64},
                    'handoff': None,
                },
                {
                    'moduleId': 'shared',
                    'itemIds': [],
                    'bindingDigest': '3' * 64,
                    'recommendedLevel': 'L2',
                    'decision': {'status': 'approved', 'level': 'L2', 'owner': 'user', 'reason': 'ok', 'approvedDigest': '3' * 64},
                    'handoff': None,
                },
            ],
            'policy': 'ok',
        },
        'limitations': [],
    }
    (snap / 'statechart-ir.json').write_text(json.dumps(ir, ensure_ascii=False, indent=2), encoding='utf-8')
    (bp_root / 'CURRENT.json').write_text(
        json.dumps({'revision': 1, 'directory': 'snapshots/snapshot-00000001'}, ensure_ascii=False, indent=2),
        encoding='utf-8',
    )


class SddConfigAndOpenSpecAutoSyncTests(unittest.TestCase):
    def test_sdd_config_cli_http_and_mcp_switching_preserves_existing_workpacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            _write_minimal_blueprint(ws)
            wp_mod.save_workpack_config(ws, adapter='builtin')

            # 先在内置模式下立项一个工作包
            existing_builtin = wp_mod.create_workpack(
                ws,
                title='内置存量工作包',
                kind='feature',
                name='legacy-builtin',
                origin={'moduleIds': ['orders']},
            )
            self.assertEqual('builtin', existing_builtin['adapter'])

            # 准备一个未手工立项的 OpenSpec 变更目录
            os_change = ws / 'openspec/changes/direct-propose'
            os_change.mkdir(parents=True)
            (os_change / '.openspec.yaml').write_text('schema: spec-driven\n', encoding='utf-8')
            (os_change / 'proposal.md').write_text(
                '# Proposal: 订单批量导出\n\n## Why\n提升 `orders` 导出效率。\n',
                encoding='utf-8',
            )
            (os_change / 'tasks.md').write_text('# Tasks\n- [ ] 1.1 增加导出入口\n', encoding='utf-8')
            (ws / 'openspec/config.yaml').write_text(
                'schema: spec-driven\n\ncontext: |\n  Language: zh-CN\n',
                encoding='utf-8',
            )

            # 1) CLI 查询初始 SDD 配置
            code0, cfg0 = _run_cli_json(['workpack', 'config', '--workspace', str(ws), '--json'])
            self.assertEqual(0, code0)
            self.assertEqual('builtin', cfg0['sddConfig']['adapter'])
            self.assertTrue(cfg0['sddConfig']['autoSyncOpenspec'])
            self.assertIn('architect', cfg0['sddConfig']['roleModels'])

            # 2) CLI 切换适配器为 openspec、开启同步并注入托管指引
            code1, cfg1 = _run_cli_json([
                'workpack',
                'config',
                '--workspace',
                str(ws),
                '--adapter',
                'openspec',
                '--root',
                '.boundwright/custom-items',
                '--sync-openspec',
                '--sync-guidance',
                '--executor-model',
                'flash',
                '--json',
            ])
            self.assertEqual(0, code1)
            self.assertEqual('openspec', cfg1['sddConfig']['adapter'])
            self.assertEqual('.boundwright/custom-items', cfg1['sddConfig']['builtinRoot'])
            self.assertTrue(cfg1['sddConfig']['openspecGuidanceSynced'])
            synced_names = [w['name'] for w in cfg1['syncedWorkpacks']]
            self.assertIn('direct-propose', synced_names)

            # 既有内置工作包继续按原适配器目录正常读取
            loaded_builtin = wp_mod.get_workpack(ws, 'legacy-builtin')
            self.assertEqual('builtin', loaded_builtin['adapter'])
            self.assertEqual('.boundwright/workpacks/items/legacy-builtin', loaded_builtin['location'])

            # 3) HTTP `/api/state` 与 `POST /api/workpacks/config`
            with BlueprintLiveServer(ws) as srv:
                st_code, st_body = _http_json(srv, '/api/state')
                self.assertEqual(200, st_code)
                self.assertEqual('openspec', st_body['sddConfig']['adapter'])

                post_code, post_body = _http_json(
                    srv,
                    '/api/workpacks/config',
                    method='POST',
                    body={'adapter': 'builtin', 'autoSyncOpenspec': False},
                )
                self.assertEqual(200, post_code)
                self.assertEqual('builtin', post_body['sddConfig']['adapter'])
                self.assertFalse(post_body['sddConfig']['autoSyncOpenspec'])

            # 4) MCP `bw_configure_workpack`
            mcp = BoundwrightMcpDispatcher(ws)
            rpc_resp = mcp.handle_request({
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'tools/call',
                'params': {
                    'name': 'bw_configure_workpack',
                    'arguments': {'adapter': 'openspec', 'autoSyncOpenspec': True},
                },
            })
            self.assertFalse(rpc_resp['result']['isError'])
            self.assertEqual('openspec', rpc_resp['result']['structuredContent']['sddConfig']['adapter'])

    def test_openspec_changes_idempotent_auto_sync_active_escaped_and_archived(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            _write_minimal_blueprint(ws)

            # 活跃标准变更
            ch_feat = ws / 'openspec/changes/order-audit-log'
            (ch_feat / 'specs/audit').mkdir(parents=True)
            (ch_feat / '.openspec.yaml').write_text('schema: spec-driven\n', encoding='utf-8')
            (ch_feat / 'proposal.md').write_text(
                '# 订单审计日志落盘\n\n波及模块：`orders`。\n',
                encoding='utf-8',
            )
            (ch_feat / 'specs/audit/spec.md').write_text(
                '# Spec Delta\n\n### Requirement: 审计日志\n系统 SHALL 记录关键状态流转。\n',
                encoding='utf-8',
            )
            (ch_feat / 'design.md').write_text('# Design\n采用标准库追加写。\n', encoding='utf-8')
            (ch_feat / 'tasks.md').write_text('# Tasks\n- [ ] 1.1 写失败单测\n- [ ] 1.2 实现日志落盘\n', encoding='utf-8')

            # skip_specs: true 映射为 fix(escaped)
            ch_esc = ws / 'openspec/changes/fix-null-coupon'
            ch_esc.mkdir(parents=True)
            (ch_esc / '.openspec.yaml').write_text('schema: spec-driven\nskip_specs: true\n', encoding='utf-8')
            (ch_esc / 'proposal.md').write_text('# 空券码漏测止血\n\n复现现象：空串绕过校验。\n', encoding='utf-8')
            (ch_esc / 'tasks.md').write_text('# Tasks\n- [ ] 1.1 复现红灯并修复\n', encoding='utf-8')

            # archive/ 已归档变更自动纳管为 completed
            ch_arch = ws / 'openspec/changes/archive/2026-12-01-init-order-schema'
            ch_arch.mkdir(parents=True)
            (ch_arch / '.openspec.yaml').write_text('schema: spec-driven\n', encoding='utf-8')
            (ch_arch / 'proposal.md').write_text('# 初始化订单表结构\n\n已完成归档。\n', encoding='utf-8')

            # 无需手工 create_workpack，直接 list_workpacks 自动幂等纳管
            items = {w['name']: w for w in wp_mod.list_workpacks(ws)}
            self.assertIn('order-audit-log', items)
            self.assertIn('fix-null-coupon', items)
            self.assertIn('init-order-schema', items)

            feat_wp = items['order-audit-log']
            self.assertEqual('openspec', feat_wp['adapter'])
            self.assertEqual('feature', feat_wp['kind'])
            self.assertEqual('订单审计日志落盘', feat_wp['title'])
            self.assertEqual(['orders'], feat_wp['impactModuleIds'])
            self.assertEqual('assess', feat_wp['stage'])
            self.assertEqual(2, feat_wp['progress']['tasksTotal'])

            esc_wp = items['fix-null-coupon']
            self.assertEqual('fix', esc_wp['kind'])
            self.assertEqual('escaped', esc_wp['fixMode'])
            self.assertEqual('assess', esc_wp['stage'])

            arch_wp = items['init-order-schema']
            self.assertEqual('done', arch_wp['stage'])
            self.assertEqual('completed', arch_wp['resolution'])
            self.assertTrue(arch_wp['archived'])

            # 确认门禁、写入痛点与实跑回执后再次同步扫描，确保绝不重置既有记录
            wp_mod.update_workpack_context(ws, 'order-audit-log', pain_point='财务对账缺失操作人轨迹')
            wp_mod.confirm_gate(ws, 'order-audit-log', 'scope', by='lead')
            wp_confirmed = wp_mod.confirm_gate(ws, 'order-audit-log', 'spec', by='lead')
            self.assertEqual('build', wp_confirmed['stage'])
            exec_ref = wp_confirmed['executionRef']
            self.assertIsNotNone(exec_ref)

            wp_mod.runs_log_path(ws).parent.mkdir(parents=True, exist_ok=True)
            wp_mod.runs_log_path(ws).write_text(
                json.dumps({
                    'type': 'receipt',
                    'workpack': 'order-audit-log',
                    'testId': 'python3 -m unittest tests/test_audit.py',
                    'exitCode': 1,
                    'at': '2026-12-04T08:00:00+00:00',
                }) + '\n',
                encoding='utf-8',
            )

            sync_again = wp_mod.sync_openspec_changes(ws, force=True)
            self.assertEqual([], sync_again['added'])
            reloaded = wp_mod.get_workpack(ws, 'order-audit-log')
            self.assertEqual('build', reloaded['stage'])
            self.assertEqual('confirmed', reloaded['gateStatus']['scope'])
            self.assertEqual('confirmed', reloaded['gateStatus']['spec'])
            self.assertEqual(exec_ref, reloaded['executionRef'])
            self.assertEqual('财务对账缺失操作人轨迹', reloaded['painPoint'])
            self.assertEqual(1, len(reloaded['evidence']['red']))

            # 早鸟空目录场景：`openspec new change` 先创建空目录被首次扫描登记，随后补写 proposal.md 与 skip_specs: true
            early_dir = ws / 'openspec/changes/early-bird-escaped'
            early_dir.mkdir(parents=True)
            first_scan = {w['name']: w for w in wp_mod.list_workpacks(ws)}
            self.assertEqual('early bird escaped', first_scan['early-bird-escaped']['title'])
            self.assertEqual('feature', first_scan['early-bird-escaped']['kind'])

            (early_dir / '.openspec.yaml').write_text('schema: spec-driven\nskip_specs: true\n', encoding='utf-8')
            (early_dir / 'proposal.md').write_text('# 修复并发库存超扣漏测\n\n波及模块：`orders`。\n', encoding='utf-8')
            second_scan = {w['name']: w for w in wp_mod.list_workpacks(ws)}
            self.assertEqual('修复并发库存超扣漏测', second_scan['early-bird-escaped']['title'])
            self.assertEqual('fix', second_scan['early-bird-escaped']['kind'])
            self.assertEqual('escaped', second_scan['early-bird-escaped']['fixMode'])
            self.assertEqual(['orders'], second_scan['early-bird-escaped']['impactModuleIds'])

    def test_openspec_config_guidance_non_destructive_and_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            (ws / 'openspec').mkdir(parents=True)
            cfg_file = ws / 'openspec/config.yaml'

            # 场景 A：标准默认 openspec/config.yaml（无自定义 rules/operations）
            cfg_file.write_text(
                'schema: spec-driven\n\n'
                'context: |\n'
                '  Language: zh-CN\n'
                '  Keep custom convention alpha.\n',
                encoding='utf-8',
            )
            res1 = wp_mod.sync_openspec_config_guidance(ws)
            self.assertTrue(res1['changed'])
            txt1 = cfg_file.read_text(encoding='utf-8')
            self.assertIn('# >>> boundwright-sdd-guidance >>>', txt1)
            self.assertIn('# <<< boundwright-sdd-guidance <<<', txt1)
            self.assertIn('Keep custom convention alpha.', txt1)
            self.assertIn('confirmedRationale', txt1)
            self.assertIn('bw workpack confirm', txt1)
            self.assertIn('bw record-run', txt1)

            # 重复执行保持 100% 幂等
            res2 = wp_mod.sync_openspec_config_guidance(ws)
            self.assertFalse(res2['changed'])
            self.assertEqual(txt1, cfg_file.read_text(encoding='utf-8'))

            # 场景 B：已包含复杂自定义顶层 rules: 与 operations: 时不产生重复 YAML 键且不覆盖用户规则
            cfg_file.write_text(
                'schema: spec-driven\n\n'
                'context: |\n'
                '  Language: zh-CN\n'
                '  Team custom domain context.\n\n'
                'rules:\n'
                '  proposal:\n'
                '    - Keep proposals under 400 words\n\n'
                'operations:\n'
                '  apply:\n'
                '    guidance:\n'
                '      - Custom team apply rule\n',
                encoding='utf-8',
            )
            res3 = wp_mod.sync_openspec_config_guidance(ws)
            self.assertTrue(res3['changed'])
            txt3 = cfg_file.read_text(encoding='utf-8')
            self.assertIn('Team custom domain context.', txt3)
            self.assertIn('Keep proposals under 400 words', txt3)
            self.assertIn('Custom team apply rule', txt3)
            self.assertIn('# >>> boundwright-sdd-guidance >>>', txt3)
            self.assertIn('confirmedRationale', txt3)
            # 顶层 rules: 与 operations: 只出现各 1 次，避免非法重复键
            self.assertEqual(1, sum(1 for ln in txt3.splitlines() if ln.startswith('rules:')))
            self.assertEqual(1, sum(1 for ln in txt3.splitlines() if ln.startswith('operations:')))

            res4 = wp_mod.sync_openspec_config_guidance(ws)
            self.assertFalse(res4['changed'])
            self.assertEqual(txt3, cfg_file.read_text(encoding='utf-8'))

            # 场景 C：已包含自定义 rules: 且 context 为单行引号标量或带行尾注释的块标量，不产生第二个重复 context: 键
            cfg_file.write_text(
                'schema: spec-driven\n'
                'context: "Language: zh-CN"\n'
                'rules:\n'
                '  proposal:\n'
                '    - Custom proposal rule\n',
                encoding='utf-8',
            )
            res5 = wp_mod.sync_openspec_config_guidance(ws)
            self.assertTrue(res5['changed'])
            txt5 = cfg_file.read_text(encoding='utf-8')
            self.assertIn('Language: zh-CN', txt5)
            self.assertIn('Custom proposal rule', txt5)
            self.assertIn('confirmedRationale', txt5)
            self.assertEqual(1, sum(1 for ln in txt5.splitlines() if ln.startswith('context:')))
            self.assertEqual(1, sum(1 for ln in txt5.splitlines() if ln.startswith('rules:')))
            res6 = wp_mod.sync_openspec_config_guidance(ws)
            self.assertFalse(res6['changed'])
            self.assertEqual(txt5, cfg_file.read_text(encoding='utf-8'))

            cfg_file.write_text(
                'schema: spec-driven\n'
                'context: | # team inline comment\n'
                '  Existing multiline context\n'
                'rules:\n'
                '  tasks:\n'
                '    - Small atomic tasks\n',
                encoding='utf-8',
            )
            res7 = wp_mod.sync_openspec_config_guidance(ws)
            self.assertTrue(res7['changed'])
            txt7 = cfg_file.read_text(encoding='utf-8')
            self.assertEqual(1, sum(1 for ln in txt7.splitlines() if ln.startswith('context:')))
            self.assertIn('Existing multiline context', txt7)
            self.assertFalse(wp_mod.sync_openspec_config_guidance(ws)['changed'])


def _write_minimal_hardening_manifest(ws: Path) -> None:
    h_root = ws / '.boundwright/hardening'
    snap = h_root / 'snapshots/snapshot-00000001'
    snap.mkdir(parents=True, exist_ok=True)
    manifest = {
        'contractVersion': '1.0',
        'manifestId': 'hardening-demo',
        'verificationStatus': 'runtime-verified',
        'protectedZones': [
            {'moduleId': 'coupons', 'mode': 'black-box', 'paths': ['coupons/wallet.py']},
        ],
        'modules': [
            {
                'moduleId': 'orders',
                'mode': 'active-hardening',
                'governanceLevel': 'L2',
                'ownedPaths': ['orders/service.py', 'orders/pricing_helper.py'],
                'pureKernelPaths': [],
                'entangledPaths': [],
                'publicEntryPaths': ['orders/service.py'],
                'allowedNewFileGlobs': ['orders/*_kernel.py', 'orders/*_sprout.py'],
                'staticCheckCommands': [],
                'testSuites': {'tier1Unit': [], 'tier2Contracts': [], 'tier3Smoke': []},
            },
            {
                'moduleId': 'coupons',
                'mode': 'black-box-protected-zone',
                'governanceLevel': 'L0',
                'ownedPaths': ['coupons/wallet.py'],
                'pureKernelPaths': [],
                'entangledPaths': [],
                'publicEntryPaths': ['coupons/wallet.py'],
                'allowedNewFileGlobs': [],
                'staticCheckCommands': [],
                'testSuites': {'tier1Unit': [], 'tier2Contracts': [], 'tier3Smoke': []},
            },
            {
                'moduleId': 'shared',
                'mode': 'active-hardening',
                'governanceLevel': 'L2',
                'ownedPaths': ['shared/db.py'],
                'pureKernelPaths': [],
                'entangledPaths': [],
                'publicEntryPaths': ['shared/db.py'],
                'allowedNewFileGlobs': [],
                'staticCheckCommands': [],
                'testSuites': {'tier1Unit': [], 'tier2Contracts': [], 'tier3Smoke': []},
            },
        ],
        'coverageLedger': {
            'tier1UnitMatrix': [],
            'tier2BoundaryContracts': [],
            'tier3TargetedSmoke': [],
            'regressionGuards': [],
        },
        'freshnessGates': [],
    }
    (snap / 'hardening-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    (snap / 'ratchet-baseline.json').write_text(json.dumps({'modules': {}}, ensure_ascii=False, indent=2), encoding='utf-8')
    (snap / 'run-receipts.json').write_text(json.dumps({'receipts': []}, ensure_ascii=False, indent=2), encoding='utf-8')
    (h_root / 'CURRENT.json').write_text(
        json.dumps({'revision': 1, 'directory': 'snapshots/snapshot-00000001'}, ensure_ascii=False, indent=2),
        encoding='utf-8',
    )


class FourTrackRoutingAndPreToolHookTests(unittest.TestCase):
    def test_unconfirmed_openspec_change_blocks_direct_code_edit_with_micro_prescription(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            _write_minimal_blueprint(ws)
            _write_minimal_hardening_manifest(ws)

            # 模拟直接通过 /openspec-propose 创建了未确认门禁的变更目录（无手工立项、无 running ActionIntent）
            ch_dir = ws / 'openspec/changes/bypass-attempt'
            (ch_dir / 'specs/orders').mkdir(parents=True)
            (ch_dir / '.openspec.yaml').write_text('schema: spec-driven\n', encoding='utf-8')
            (ch_dir / 'proposal.md').write_text('# 订单取消校验增强\n\n波及模块：`orders`。\n', encoding='utf-8')
            (ch_dir / 'specs/orders/spec.md').write_text(
                '# Spec Delta\n\n### Requirement: 发货后禁止直接取消\n系统 SHALL 拦截已发货取消。\n',
                encoding='utf-8',
            )
            (ch_dir / 'design.md').write_text('# Design\n在 service 层校验状态。\n', encoding='utf-8')
            (ch_dir / 'tasks.md').write_text('# Tasks\n- [ ] 1.1 补测试并修改逻辑\n', encoding='utf-8')

            # 编辑 OpenSpec 规划文档、docs/ 设计文档与 .boundwright/ 运行态文件均允许放行
            for doc_target in (ch_dir / 'proposal.md', ws / 'docs/design-note.md', ws / '.boundwright/local-note.json'):
                allow_doc = evaluate_hook_event(
                    {
                        'hookEventName': 'PreToolUse',
                        'tool_name': 'edit_file',
                        'tool_input': {'Path': str(doc_target)},
                    },
                    explicit_workspace=str(ws),
                )
                self.assertEqual('allow', allow_doc['decision'], str(doc_target))

            # 直接运行 /openspec-apply-change 企图修改 orders/service.py 或跨模块修改另一受控业务源码 shared/db.py -> 均必须事前拒绝
            for code_target in (ws / 'orders/service.py', ws / 'shared/db.py'):
                deny_code = evaluate_hook_event(
                    {
                        'hookEventName': 'PreToolUse',
                        'tool_name': 'edit_file',
                        'tool_input': {'Path': str(code_target)},
                    },
                    explicit_workspace=str(ws),
                )
                self.assertEqual('deny', deny_code['decision'], str(code_target))
                self.assertIn('bypass-attempt', deny_code['reason'])
                self.assertIn('【纠偏处方】', deny_code['reason'])
                self.assertIn('bw workpack confirm bypass-attempt', deny_code['reason'])

            # 依次确认 scope 与 spec 门禁后自动绑定施工白名单，再次编辑 orders/service.py 放行
            wp_mod.confirm_gate(ws, 'bypass-attempt', 'scope', by='owner')
            wp_mod.confirm_gate(ws, 'bypass-attempt', 'spec', by='owner')
            allow_after_confirm = evaluate_hook_event(
                {
                    'hookEventName': 'PreToolUse',
                    'tool_name': 'edit_file',
                    'tool_input': {'Path': str(ws / 'orders/service.py')},
                },
                explicit_workspace=str(ws),
            )
            self.assertEqual('allow', allow_after_confirm['decision'])

    def test_cohesive_track_tune_and_refactor_admission_and_public_entry_escalation(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            (ws / 'orders/pricing_helper.py').write_text('def calc_discount(x: int) -> int:\n    return x\n', encoding='utf-8')
            _write_minimal_blueprint(ws)
            wp_mod.save_workpack_config(ws, adapter='builtin')

            # 0) 工作区尚未生成已激活 hardening-manifest.json 时，禁止进入零前置审批内聚演进轨
            with self.assertRaises(wp_mod.WorkpackError) as unhardened_err:
                wp_mod.create_workpack(
                    ws,
                    title='未硬化前尝试内聚调优',
                    kind='tune',
                    name='tune-before-hardening',
                    origin={'moduleIds': ['orders']},
                )
            self.assertEqual('precondition', unhardened_err.exception.code)

            _write_minimal_hardening_manifest(ws)

            # 0b) 模块存在未决设计脉络（conflict / inferred / pending）时阻断进入内聚演进轨
            ir_path = ws / '.boundwright/blueprint/snapshots/snapshot-00000001/statechart-ir.json'
            orig_ir = json.loads(ir_path.read_text(encoding='utf-8'))
            conflict_ir = json.loads(json.dumps(orig_ir))
            conflict_ir['understanding'] = {
                'rationale': {
                    'modules': [
                        {
                            'moduleId': 'orders',
                            'moduleName': '订单',
                            'requirement': {'status': 'confirmed', 'statement': 'ok'},
                            'solution': {'status': 'conflict', 'statement': '文档与代码冲突'},
                            'design': {'status': 'inferred', 'statement': '待确认推演'},
                        }
                    ]
                }
            }
            ir_path.write_text(json.dumps(conflict_ir, ensure_ascii=False, indent=2), encoding='utf-8')
            with self.assertRaises(wp_mod.WorkpackError) as rat_err:
                wp_mod.create_workpack(
                    ws,
                    title='含脉络冲突时尝试内聚重构',
                    kind='refactor',
                    name='refactor-rationale-blocked',
                    origin={'moduleIds': ['orders']},
                )
            self.assertEqual('precondition', rat_err.exception.code)
            self.assertIn('未决设计脉络', str(rat_err.exception))
            ir_path.write_text(json.dumps(orig_ir, ensure_ascii=False, indent=2), encoding='utf-8')

            # 1) 试图将 L0 黑盒模块 coupons 立项为 tune / refactor 零前置审批轨 -> 必须确定性阻断
            with self.assertRaises(wp_mod.WorkpackError) as l0_err:
                wp_mod.create_workpack(
                    ws,
                    title='调优黑盒优惠券查询',
                    kind='tune',
                    name='tune-coupons-blocked',
                    origin={'moduleIds': ['coupons']},
                )
            self.assertEqual('precondition', l0_err.exception.code)
            self.assertIn('coupons', str(l0_err.exception))

            # 2) 试图跨多个模块立项 refactor 内聚演进轨 -> 必须阻断
            with self.assertRaises(wp_mod.WorkpackError) as cross_err:
                wp_mod.create_workpack(
                    ws,
                    title='跨模块重构',
                    kind='refactor',
                    name='refactor-cross-blocked',
                    origin={'moduleIds': ['orders', 'coupons']},
                )
            self.assertEqual('precondition', cross_err.exception.code)

            # 3) 对单个已硬化模块 orders 立项 refactor -> 核定 cohesive 轨，免前置人工点击直达 build
            wp_ref = wp_mod.create_workpack(
                ws,
                title='收敛订单折扣私有辅助函数',
                kind='refactor',
                name='refactor-pricing',
                origin={'moduleIds': ['orders']},
            )
            self.assertEqual('cohesive', wp_ref['track'])
            self.assertEqual('build', wp_ref['stage'])
            self.assertFalse(wp_ref.get('escalatedToSpec'))
            self.assertIsNotNone(wp_ref['executionRef'])
            self.assertTrue(wp_ref['boundary']['active'])

            # 4) 修改模块私有实现文件 orders/pricing_helper.py -> 允许放行
            allow_priv = evaluate_hook_event(
                {
                    'hookEventName': 'PreToolUse',
                    'tool_name': 'edit_file',
                    'tool_input': {'Path': str(ws / 'orders/pricing_helper.py')},
                },
                explicit_workspace=str(ws),
            )
            self.assertEqual('allow', allow_priv['decision'])

            # 5) 施工中企图触碰模块公开交接入口 orders/service.py -> 立即拦截并自动升挡挂起至 spec
            deny_pub = evaluate_hook_event(
                {
                    'hookEventName': 'PreToolUse',
                    'tool_name': 'edit_file',
                    'tool_input': {'Path': str(ws / 'orders/service.py')},
                },
                explicit_workspace=str(ws),
            )
            self.assertEqual('deny', deny_pub['decision'])
            self.assertIn('orders/service.py', deny_pub['reason'])
            self.assertIn('【纠偏处方】', deny_pub['reason'])
            self.assertIn('bw workpack confirm refactor-pricing --gate spec', deny_pub['reason'])

            wp_escalated = wp_mod.get_workpack(ws, 'refactor-pricing')
            self.assertTrue(wp_escalated['escalatedToSpec'])
            self.assertEqual('standard', wp_escalated['track'])
            self.assertEqual('spec', wp_escalated['stage'])
            self.assertFalse(wp_escalated['boundary']['active'])
            self.assertIn('orders/service.py', wp_escalated['escalationReason'] or '')

            # 6) 补写接口变更规格（并在规格中增补跨模块 `shared`）经人工确认 spec 门禁后，恢复 build 并解锁公开入口与新模块路径
            spec_path = ws / wp_escalated['location'] / 'spec.md'
            spec_path.write_text(
                '# 规格：调整订单折扣公开入口参数\n\n波及模块：`orders` 与 `shared`。\n\n## 验收标准\n保持旧调用方默认兼容。\n',
                encoding='utf-8',
            )
            wp_unlocked = wp_mod.confirm_gate(ws, 'refactor-pricing', 'spec', by='owner')
            self.assertEqual('build', wp_unlocked['stage'])
            self.assertEqual(['orders', 'shared'], wp_unlocked['impactModuleIds'])
            self.assertTrue(wp_unlocked['boundary']['active'])

            for unlocked_target in (ws / 'orders/service.py', ws / 'shared/db.py'):
                allow_pub_after = evaluate_hook_event(
                    {
                        'hookEventName': 'PreToolUse',
                        'tool_name': 'edit_file',
                        'tool_input': {'Path': str(unlocked_target)},
                    },
                    explicit_workspace=str(ws),
                )
                self.assertEqual('allow', allow_pub_after['decision'], str(unlocked_target))


if __name__ == '__main__':
    unittest.main()
