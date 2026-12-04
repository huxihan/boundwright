"""代码净度（Unslop）静态体检、tune 基准度量记录与高风险跨模块工作包增量盲审单测。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/repo-hardening/scripts'))

import hardening_gates  # noqa: E402
from boundwright import cli as bw_cli  # noqa: E402
from boundwright import workpacks as wp_mod  # noqa: E402
from boundwright.git_watcher import sandbox_git_env  # noqa: E402
from boundwright.playground import initialize_playground  # noqa: E402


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


def _write_two_module_blueprint(ws: Path, revision: int) -> None:
    bp_root = ws / '.boundwright/blueprint'
    snap = bp_root / f'snapshots/snapshot-{revision:08d}'
    snap.mkdir(parents=True, exist_ok=True)
    ir = {
        'irVersion': '1.0',
        'contractVersion': '1.0',
        'model': {'modelId': 'model-demo', 'contractVersion': '1.0', 'revision': revision, 'digest': f'{revision:064x}'},
        'project': {'id': 'demo', 'name': 'Demo'},
        'scope': 'orders and shared',
        'synthetic': False,
        'readyModuleIds': ['orders', 'shared'],
        'modules': [
            {
                'id': 'orders',
                'ref': f'orders@{revision}',
                'name': '订单',
                'purpose': '订单处理',
                'boundary': '仅写订单',
                'status': 'agreed',
                'ready': True,
                'coverage': {},
                'smellReview': {},
                'stateMachineIds': [],
                'ownership': {
                    'owned': [{'id': 'u-orders', 'moduleId': 'orders', 'paths': ['orders/service.py', 'orders/fast_cache.py'], 'symbols': [], 'sourceRefs': []}],
                    'entangledDrift': [],
                    'sharedInfraReverse': [],
                },
                'smells': [],
                'risk': {'DRIFT': 0, 'GAP': 0, 'UNHANDLED_GAP': 0, 'counterexamples': 0, 'deadlocks': 0, 'unreachable': 0, 'smells': 0},
            },
            {
                'id': 'shared',
                'ref': f'shared@{revision}',
                'name': '共享底座',
                'purpose': '数据库访问',
                'boundary': '连接与事务',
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
                    'moduleId': 'shared',
                    'itemIds': [],
                    'bindingDigest': '2' * 64,
                    'recommendedLevel': 'L2',
                    'decision': {'status': 'approved', 'level': 'L2', 'owner': 'user', 'reason': 'ok', 'approvedDigest': '2' * 64},
                    'handoff': None,
                },
            ],
            'policy': 'ok',
        },
        'limitations': [],
    }
    (snap / 'statechart-ir.json').write_text(json.dumps(ir, ensure_ascii=False, indent=2), encoding='utf-8')
    (bp_root / 'CURRENT.json').write_text(
        json.dumps({'revision': revision, 'directory': f'snapshots/snapshot-{revision:08d}'}, ensure_ascii=False, indent=2),
        encoding='utf-8',
    )


def _write_two_module_hardening_manifest(ws: Path) -> None:
    h_root = ws / '.boundwright/hardening'
    snap = h_root / 'snapshots/snapshot-00000001'
    snap.mkdir(parents=True, exist_ok=True)
    manifest = {
        'contractVersion': '1.0',
        'manifestId': 'hardening-two-mod',
        'verificationStatus': 'runtime-verified',
        'protectedZones': [],
        'modules': [
            {
                'moduleId': 'orders',
                'mode': 'active-hardening',
                'governanceLevel': 'L2',
                'ownedPaths': ['orders/service.py', 'orders/fast_cache.py'],
                'pureKernelPaths': [],
                'entangledPaths': [],
                'publicEntryPaths': ['orders/service.py'],
                'allowedNewFileGlobs': ['orders/*_kernel.py'],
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


class HygieneMetricsAndBlindAuditTests(unittest.TestCase):
    def test_inspect_code_hygiene_detects_bare_except_trivial_wrapper_and_net_slimming(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            svc = ws / 'orders/service.py'
            orig_lines = [f'# legacy padding line {i}\n' for i in range(25)]
            svc.write_text(
                'def compute_fee(amount: int) -> int:\n'
                '    return max(0, amount)\n\n'
                + ''.join(orig_lines),
                encoding='utf-8',
            )
            _git(ws, 'add', 'orders/service.py')
            _git(ws, 'commit', '-m', 'seed baseline service')

            # 1) 引入裸吞异常 + 单次透传冗余包装函数 + >=5 层深层控制流嵌套
            svc.write_text(
                'def compute_fee(amount: int) -> int:\n'
                '    return max(0, amount)\n\n'
                'def passthrough_fee(amount: int) -> int:\n'
                '    return compute_fee(amount)\n\n'
                'def deeply_nested(a: int, b: int, c: int, d: int, e: int) -> int:\n'
                '    if a > 0:\n'
                '        if b > 0:\n'
                '            if c > 0:\n'
                '                if d > 0:\n'
                '                    if e > 0:\n'
                '                        return a + b + c + d + e\n'
                '    return 0\n\n'
                'def unsafe_sync(payload: dict) -> None:\n'
                '    try:\n'
                '        compute_fee(payload["amount"])\n'
                '    except Exception:\n'
                '        pass\n\n'
                + ''.join(orig_lines),
                encoding='utf-8',
            )
            dirty_report = hardening_gates.inspect_code_hygiene(ws)
            self.assertFalse(dirty_report['clean'])
            self.assertEqual(1, dirty_report['bareExceptCount'])
            self.assertEqual(1, dirty_report['trivialWrapperCount'])
            self.assertGreaterEqual(dirty_report['deepNestingCount'], 1)
            self.assertGreater(dirty_report['netLines'], 0)
            self.assertTrue(any('orders/service.py' in f['path'] for f in dirty_report['findings']))

            # 2) 执行减法去噪（Unslop），且工作区同时存在大量 OpenSpec / docs Markdown 文档行：验证非源码文档不污染 netLines
            os_doc = ws / 'openspec/changes/refactor-fee/proposal.md'
            os_doc.parent.mkdir(parents=True, exist_ok=True)
            os_doc.write_text(''.join(f'# OpenSpec planning line {i}\n' for i in range(45)), encoding='utf-8')
            (ws / 'docs').mkdir(parents=True, exist_ok=True)
            (ws / 'docs/architecture.md').write_text(''.join(f'doc line {i}\n' for i in range(30)), encoding='utf-8')
            svc.write_text(
                'def compute_fee(amount: int) -> int:\n'
                '    return max(0, amount)\n',
                encoding='utf-8',
            )
            clean_report = hardening_gates.inspect_code_hygiene(ws)
            self.assertTrue(clean_report['clean'])
            self.assertEqual(0, clean_report['bareExceptCount'])
            self.assertEqual(0, clean_report['trivialWrapperCount'])
            self.assertEqual(0, clean_report['deepNestingCount'])
            self.assertLess(clean_report['netLines'], -15)

    def test_tune_workpack_benchmark_metrics_and_rollback_counting(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            (ws / 'orders/fast_cache.py').write_text('def lookup(k: str) -> str:\n    return k\n', encoding='utf-8')
            (ws / 'tests').mkdir(parents=True, exist_ok=True)
            (ws / 'tests/test_cache.py').write_text(
                'import unittest\n'
                'class CacheTest(unittest.TestCase):\n'
                '    def test_ok(self):\n'
                '        self.assertEqual("a", "a")\n',
                encoding='utf-8',
            )
            _write_two_module_blueprint(ws, 1)
            _write_two_module_hardening_manifest(ws)
            wp_mod.save_workpack_config(ws, adapter='builtin')

            wp_tune = wp_mod.create_workpack(
                ws,
                title='订单查询缓存延迟优化',
                kind='tune',
                name='tune-order-cache',
                origin={'moduleIds': ['orders']},
            )
            self.assertEqual('cohesive', wp_tune['track'])
            self.assertEqual('build', wp_tune['stage'])

            # 第 1 轮：记录基线指标 120ms
            c1, _ = _run_cli_json([
                'record-run',
                '--workspace',
                str(ws),
                '--workpack',
                'tune-order-cache',
                '--metric',
                'p95_latency=120ms',
                '--json',
            ])
            self.assertEqual(0, c1)

            # 第 2 轮：某次劣化尝试上升至 150ms（应计为 1 次回滚轮次）
            c2, _ = _run_cli_json([
                'record-run',
                '--workspace',
                str(ws),
                '--workpack',
                'tune-order-cache',
                '--metric',
                'p95_latency=150ms',
                '--json',
            ])
            self.assertEqual(0, c2)

            # 第 3 轮：优化落地降至 72ms 并同跑单测绿灯回执
            c3, _ = _run_cli_json([
                'record-run',
                '--workspace',
                str(ws),
                '--workpack',
                'tune-order-cache',
                '--command',
                'python3 -m unittest tests/test_cache.py',
                '--metric',
                'p95_latency=72ms',
                '--json',
            ])
            self.assertEqual(0, c3)

            wp_after = wp_mod.get_workpack(ws, 'tune-order-cache')
            bench = wp_after['benchmark']
            self.assertIsNotNone(bench)
            self.assertEqual('p95_latency', bench['metricName'])
            self.assertEqual('ms', bench['unit'])
            self.assertEqual('lower', bench['direction'])
            self.assertEqual(120.0, bench['baselineValue'])
            self.assertEqual(72.0, bench['bestValue'])
            self.assertEqual(72.0, bench['latestValue'])
            self.assertAlmostEqual(-40.0, bench['deltaPct'], places=1)
            self.assertEqual(3, bench['rounds'])
            self.assertEqual(1, bench['rollbacks'])

            # 验证正向极性指标（如 QPS / throughput）、回归失败计入回滚，以及含 ops 子串的丢包/跳数/延迟指标绝不误判为 higher
            qps_agg = wp_mod._aggregate_benchmark([
                {'type': 'metric', 'metricName': 'feed_qps', 'value': 500, 'unit': 'req/s', 'regressionPassed': True},
                {'type': 'metric', 'metricName': 'feed_qps', 'value': 900, 'unit': 'req/s', 'regressionPassed': False},
                {'type': 'metric', 'metricName': 'feed_qps', 'value': 1250, 'unit': 'req/s', 'regressionPassed': True},
            ])
            self.assertEqual('higher', qps_agg['direction'])
            self.assertEqual(1250.0, qps_agg['bestValue'])
            self.assertAlmostEqual(150.0, qps_agg['deltaPct'], places=1)
            self.assertEqual(1, qps_agg['rollbacks'])

            for lower_metric in ('packet_drops', 'network_hops', 'mem_ops_latency'):
                low_agg = wp_mod._aggregate_benchmark([
                    {'type': 'metric', 'metricName': lower_metric, 'value': 20, 'unit': 'ms', 'regressionPassed': True},
                    {'type': 'metric', 'metricName': lower_metric, 'value': 8, 'unit': 'ms', 'regressionPassed': True},
                ])
                self.assertEqual('lower', low_agg['direction'], lower_metric)
                self.assertEqual(8.0, low_agg['bestValue'], lower_metric)

    def test_high_risk_cross_module_workpack_blind_audit_blocks_until_passed_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            _write_two_module_blueprint(ws, 1)
            _write_two_module_hardening_manifest(ws)
            wp_mod.save_workpack_config(ws, adapter='builtin')

            wp = wp_mod.create_workpack(
                ws,
                title='跨订单与共享底座的幂等扣款流转',
                kind='feature',
                name='cross-order-shared',
                origin={'moduleIds': ['orders', 'shared']},
            )
            wdir = ws / wp['location']
            (wdir / 'brief.md').write_text('# 评估\n同时修改 `orders` 与 `shared` 事务边界。\n', encoding='utf-8')
            (wdir / 'spec.md').write_text('# 规格\n保证重复请求幂等且事务原子提交。\n', encoding='utf-8')
            (wdir / 'tasks.md').write_text('# 任务\n- [x] 1.1 红绿单测与跨模块实现\n', encoding='utf-8')
            wp_mod.confirm_gate(ws, 'cross-order-shared', 'scope')
            wp_mod.confirm_gate(ws, 'cross-order-shared', 'spec')

            # 修改受控源码并记录红绿与最小回归通过 + 新蓝图快照
            (ws / 'orders/service.py').write_text(
                (ws / 'orders/service.py').read_text(encoding='utf-8') + '\n# idempotent token v1\n',
                encoding='utf-8',
            )
            wp_mod.runs_log_path(ws).parent.mkdir(parents=True, exist_ok=True)
            wp_mod.runs_log_path(ws).write_text(
                '\n'.join([
                    json.dumps({'type': 'receipt', 'workpack': 'cross-order-shared', 'testId': 't1', 'exitCode': 1, 'at': '2026-12-04T09:00:00+00:00'}),
                    json.dumps({'type': 'receipt', 'workpack': 'cross-order-shared', 'testId': 't1', 'exitCode': 0, 'at': '2026-12-04T09:01:00+00:00'}),
                    json.dumps({'type': 'batch', 'workpack': 'cross-order-shared', 'mode': 'route', 'passed': True, 'at': '2026-12-04T09:01:05+00:00'}),
                ]) + '\n',
                encoding='utf-8',
            )
            _write_two_module_blueprint(ws, 2)

            # 1) 跨模块工作包 requiresBlindAudit=True，未登记盲审回执前阻断 complete_workpack
            wp_verify = wp_mod.get_workpack(ws, 'cross-order-shared')
            self.assertEqual('verify', wp_verify['stage'])
            self.assertTrue(wp_verify['requiresBlindAudit'])
            self.assertTrue(any('盲审' in b for b in wp_verify['blockers']))
            with self.assertRaises(wp_mod.WorkpackError):
                wp_mod.complete_workpack(ws, 'cross-order-shared')

            # 2) 导出无主会话上下文污染的增量盲审包
            export_dir = ws / 'tmp-audit-export'
            exp_code, exp_res = _run_cli_json([
                'workpack',
                'audit',
                'cross-order-shared',
                '--export',
                str(export_dir),
                '--workspace',
                str(ws),
                '--json',
            ])
            self.assertEqual(0, exp_code)
            packet_file = Path(exp_res['packetPath'])
            self.assertTrue(packet_file.is_file())
            packet_doc = json.loads(packet_file.read_text(encoding='utf-8'))
            self.assertEqual('workpack-blind-audit-packet', packet_doc['kind'])
            self.assertIn('orders/service.py', packet_doc['changedFiles'])
            self.assertIn('hygiene', packet_doc)

            # 3) 登记 blocked 盲审结论 -> 继续阻断归档并显式呈现漏洞项
            blk_code, blk_res = _run_cli_json([
                'workpack',
                'audit',
                'cross-order-shared',
                '--verdict',
                'blocked',
                '--scenario',
                '并发重复扣款请求',
                '--finding',
                '空幂等键未拦截导致重复写库',
                '--workspace',
                str(ws),
                '--json',
            ])
            self.assertEqual(0, blk_code)
            self.assertEqual('blocked', blk_res['workpack']['blindAudit']['status'])
            self.assertTrue(any('空幂等键未拦截' in b for b in blk_res['workpack']['blockers']))
            with self.assertRaises(wp_mod.WorkpackError):
                wp_mod.complete_workpack(ws, 'cross-order-shared')

            # 4) 修复代码后刷新 passed 盲审回执 -> 允许完成验收归档
            (ws / 'orders/service.py').write_text(
                (ws / 'orders/service.py').read_text(encoding='utf-8') + '# non-empty key check added\n',
                encoding='utf-8',
            )
            pass_code, pass_res = _run_cli_json([
                'workpack',
                'audit',
                'cross-order-shared',
                '--verdict',
                'passed',
                '--scenario',
                '并发重复扣款请求',
                '--scenario',
                '空幂等键输入拒绝',
                '--summary',
                '两项跨模块边界场景均已覆盖强断言并通过核验',
                '--workspace',
                str(ws),
                '--json',
            ])
            self.assertEqual(0, pass_code)
            self.assertEqual('passed', pass_res['workpack']['blindAudit']['status'])
            self.assertTrue(pass_res['workpack']['blindAudit']['digestCurrent'])
            self.assertEqual([], pass_res['workpack']['blockers'])

            # 5) 盲审通过后若再次改动受控源码，既有回执自动降为 stale（digestCurrent=False）并阻断提前归档
            (ws / 'orders/service.py').write_text(
                (ws / 'orders/service.py').read_text(encoding='utf-8') + '# post-audit extra mutation\n',
                encoding='utf-8',
            )
            stale_wp = wp_mod.get_workpack(ws, 'cross-order-shared')
            self.assertEqual('stale', stale_wp['blindAudit']['status'])
            self.assertFalse(stale_wp['blindAudit']['digestCurrent'])
            self.assertTrue(any('源码已变动' in b for b in stale_wp['blockers']))
            with self.assertRaises(wp_mod.WorkpackError):
                wp_mod.complete_workpack(ws, 'cross-order-shared')

            # 6) 针对最新源码重新登记 passed 盲审回执后完成归档
            repass_code, _ = _run_cli_json([
                'workpack',
                'audit',
                'cross-order-shared',
                '--verdict',
                'passed',
                '--scenario',
                '并发重复扣款请求',
                '--scenario',
                '空幂等键输入拒绝',
                '--summary',
                '重审最新源码变更后确认边界断言完整通过',
                '--workspace',
                str(ws),
                '--json',
            ])
            self.assertEqual(0, repass_code)

            completed_wp = wp_mod.complete_workpack(ws, 'cross-order-shared')
            self.assertEqual('done', completed_wp['stage'])
            self.assertEqual('passed', completed_wp['blindAudit']['status'])


if __name__ == '__main__':
    unittest.main()
