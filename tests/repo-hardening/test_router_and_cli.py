import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / 'assets/repo-hardening/scripts'))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import encode  # noqa: E402
from statechart_checker import build_ir  # noqa: E402
from governance_planner import decision_for  # noqa: E402
from change_scope import compute  # noqa: E402
from hardening_store import build_plan, load_hardening, save_hardening  # noqa: E402
from coverage_ledger import bind_test_case  # noqa: E402
from regression_router import compute_minimal_route  # noqa: E402
from test_store_and_precheck import make_synthetic_workspace  # noqa: E402

CLI = ROOT / 'assets/repo-hardening/scripts/hardening_cli.py'
UM_EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'


class RouterAndCliLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.model = json.loads((UM_EXAMPLES / 'community.json').read_text(encoding='utf-8'))

    def test_minimal_routing_escalation_and_cli_blocks_without_runtime_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.model)
            draft_ir = build_ir(self.model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L0', '负责人', '暂缓会话模块，边界契约隔离'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '暂缓饮食模块'),
            ]
            ir = build_ir(self.model, module_ids=['posts', 'im'], decisions=decisions)

            # 写入真实可运行的 Python unittest 模块单测、跨模块契约测试与协调链路冒烟测试
            (ws / 'tests/posts').mkdir(parents=True, exist_ok=True)
            unit_rel = 'tests/posts/test_post_unit.py'
            (ws / unit_rel).write_text(
                'import unittest\n\n'
                'class PostUnitTests(unittest.TestCase):\n'
                '    def test_submit(self): self.assertEqual(1 + 1, 2)\n'
                '    def test_approve(self): self.assertEqual("ok", "ok")\n'
                '    def test_reject(self): self.assertEqual("draft", "draft")\n'
                '    def test_archive(self): self.assertEqual("archived", "archived")\n'
                '    def test_legacy(self): self.assertEqual("drift", "drift")\n'
                '    @unittest.skip("PLAN")\n'
                '    def test_schedule(self): pass\n'
                '    @unittest.skip("PLAN")\n'
                '    def test_fire(self): pass\n',
                encoding='utf-8',
            )
            (ws / 'tests/contracts').mkdir(parents=True, exist_ok=True)
            contract_rel = 'tests/contracts/test_posts_share_contract.py'
            (ws / contract_rel).write_text(
                'import unittest\n\n'
                'class ShareContractTests(unittest.TestCase):\n'
                '    def test_share_contract(self): self.assertIn("id", {"id": 1})\n'
                '    def test_diet_write_gate(self): self.assertNotEqual("diet", "posts")\n',
                encoding='utf-8',
            )
            (ws / 'tests/e2e').mkdir(parents=True, exist_ok=True)
            smoke_rel = 'tests/e2e/test_posts_smoke.py'
            (ws / smoke_rel).write_text(
                'import unittest\n\n'
                'class PostSmokeTests(unittest.TestCase):\n'
                '    def test_smoke(self): self.assertTrue(len("smoke") > 0)\n',
                encoding='utf-8',
            )

            files = build_plan(ir, bundle, workspace_root=ws)
            manifest = json.loads(files['hardening-manifest.json'])
            posts_mod = next(m for m in manifest['modules'] if m['moduleId'] == 'posts')
            # models.py 设为模块内部实现，service.py 作为跨模块公开交接入口
            posts_mod['publicEntryPaths'] = ['server/posts/service.py']
            posts_mod['staticCheckCommands'] = []
            posts_mod['testSuites']['tier1Unit'] = [f'python3 -m unittest {unit_rel}']
            posts_mod['testSuites']['tier2Contracts'] = []
            posts_mod['testSuites']['tier3Smoke'] = [dict(stateMachineId='post-lifecycle', command=f'python3 -m unittest {smoke_rel}')]

            for tid, cname in [
                ('tier1:post-lifecycle#p-submit', 'PostUnitTests.test_submit'),
                ('tier1:post-lifecycle#p-approve', 'PostUnitTests.test_approve'),
                ('tier1:post-lifecycle#p-reject', 'PostUnitTests.test_reject'),
                ('tier1:post-lifecycle#p-archive', 'PostUnitTests.test_archive'),
                ('tier1:post-lifecycle#p-legacy', 'PostUnitTests.test_legacy'),
                ('tier1:post-lifecycle#p-schedule', 'PostUnitTests.test_schedule'),
                ('tier1:post-lifecycle#p-fire', 'PostUnitTests.test_fire'),
            ]:
                bind_test_case(manifest, target_id=tid, test_file=unit_rel, case_name=cname, command=f'python3 -m unittest {unit_rel}')
            bind_test_case(
                manifest,
                target_id='tier2:posts:share-handoff',
                test_file=contract_rel,
                case_name='ShareContractTests.test_share_contract',
                command=f'python3 -m unittest {contract_rel}',
            )
            bind_test_case(
                manifest,
                target_id='tier2:posts:diet-writes-post',
                test_file=contract_rel,
                case_name='ShareContractTests.test_diet_write_gate',
                command=f'python3 -m unittest {contract_rel}',
            )

            files['hardening-manifest.json'] = encode(manifest)
            hdir = ws / '.boundwright/hardening'
            save_hardening(ws, hdir, files, expected_revision=0)

            # A. 模块内部私有改动（models.py）→ Radius 1：仅路由 Tier 1 单测，不跑 Tier 2/Tier 3
            r_internal = compute_minimal_route(manifest, changed_files=['server/posts/models.py'])
            self.assertEqual('ready', r_internal['status'])
            self.assertEqual(1, r_internal['radius'])
            self.assertEqual(['tier1'], [c['tier'] for c in r_internal['commands']])
            self.assertEqual([f'python3 -m unittest {unit_rel}'], [c['command'] for c in r_internal['commands']])

            # B. 修改模块公开入口（service.py）→ Radius 2：自动升级加跑 Tier 2 契约测试与 Tier 3 定向冒烟
            r_escalated = compute_minimal_route(manifest, changed_files=['server/posts/service.py'])
            self.assertEqual('ready', r_escalated['status'])
            self.assertEqual(2, r_escalated['radius'])
            self.assertEqual(['tier1', 'tier2', 'tier3'], [c['tier'] for c in r_escalated['commands']])

            # B2. 传入 request.changesHandoff=True 的施工契约包（即使仅改模块内部文件）→ 同样触发 Radius 2 跨界升级
            handoff_packet = compute(
                ir,
                dict(
                    moduleId='posts',
                    summary='调整分享卡片交接字段',
                    boundaryIds=['share-handoff'],
                    changesHandoff=True,
                ),
            )
            r_pkt_handoff = compute_minimal_route(
                manifest,
                change_packet=handoff_packet,
                changed_files=['server/posts/models.py'],
            )
            self.assertEqual('ready', r_pkt_handoff['status'])
            self.assertEqual(2, r_pkt_handoff['radius'])
            self.assertTrue(any('changesHandoff=true' in x for x in r_pkt_handoff['escalationReasons']))

            # C. 触碰 L0 暂缓邻接模块（server/diet/adapter.py）→ Radius 0：直接拦截，不跑任何慢测试
            r_blocked = compute_minimal_route(manifest, changed_files=['server/diet/adapter.py'])
            self.assertEqual('blocked', r_blocked['status'])
            self.assertEqual(0, r_blocked['radius'])
            self.assertEqual([], r_blocked['commands'])

            # D. 仅落盘测试文件但尚未实跑（无绿灯回执）时，verify --require-runtime 与 audit-packet 均阻断验收
            v_no_run = subprocess.run(
                [sys.executable, str(CLI), 'verify', '--workspace', str(ws), '--require-runtime'],
                capture_output=True, text=True,
            )
            self.assertNotEqual(0, v_no_run.returncode)
            self.assertFalse(json.loads(v_no_run.stdout)['runtimeReceipts']['passed'])

            audit_dir = ws / 'audit-out'
            a_no_run = subprocess.run(
                [sys.executable, str(CLI), 'audit-packet', '--workspace', str(ws), '--output', str(audit_dir)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(0, a_no_run.returncode)
            self.assertEqual('rejected', json.loads((audit_dir / 'audit-packet.json').read_text())['status'])

            # E. 执行 record-run --all-tiers 真实运行原生测试并封存绿灯回执后，verify 与 audit-packet 通过
            rec_proc = subprocess.run(
                [sys.executable, str(CLI), 'record-run', '--workspace', str(ws), '--all-tiers'],
                capture_output=True, text=True,
            )
            self.assertEqual(0, rec_proc.returncode, rec_proc.stderr or rec_proc.stdout)

            v_ok = subprocess.run(
                [sys.executable, str(CLI), 'verify', '--workspace', str(ws), '--require-runtime'],
                capture_output=True, text=True,
            )
            self.assertEqual(0, v_ok.returncode, v_ok.stdout)
            self.assertTrue(json.loads(v_ok.stdout)['passed'])

            ir_old_path = ws / 'old-ir.json'
            ir_new_path = ws / 'new-ir.json'
            ir_old_path.write_bytes(encode(draft_ir))
            ir_new_path.write_bytes(encode(ir))
            a_ok = subprocess.run(
                [
                    sys.executable, str(CLI), 'audit-packet',
                    '--workspace', str(ws),
                    '--old-ir', str(ir_old_path),
                    '--new-ir', str(ir_new_path),
                    '--output', str(audit_dir),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(0, a_ok.returncode, a_ok.stdout + a_ok.stderr)
            audit_json = json.loads((audit_dir / 'audit-packet.json').read_text())
            self.assertEqual('ready-for-blind-audit', audit_json['status'])
            self.assertFalse(audit_json['blueprintDiff']['hasRegression'])

            # F. 实跑后若测试文件再次被修改而未重跑，回执因 workspaceDigest 过期失效，阻断验收
            (ws / unit_rel).write_text((ws / unit_rel).read_text(encoding='utf-8') + '\n# edited without rerun\n', encoding='utf-8')
            v_stale = subprocess.run(
                [sys.executable, str(CLI), 'verify', '--workspace', str(ws), '--require-runtime'],
                capture_output=True, text=True,
            )
            self.assertNotEqual(0, v_stale.returncode)
            self.assertEqual('stale-runtime-receipt', json.loads(v_stale.stdout)['runtimeReceipts']['issues'][0]['kind'])

            # G. 若存在新鲜度门禁失配（模拟前端源码修改未重编离线模板），record-run 在本地最小回归中立即阻断（exitCode!=0）并降级 verificationStatus
            (ws / 'ui_src.tsx').write_text('export const v = 1;\n', encoding='utf-8')
            (ws / 'tpl.html').write_text('<html>v1</html>\n', encoding='utf-8')
            files2, meta2 = load_hardening(ws, hdir)
            m2 = json.loads(files2['hardening-manifest.json'])
            from hardening_store import aggregate_tree_digest, sha256_path
            m2['freshnessGates'] = [dict(
                id='tpl-sync',
                moduleIds=['posts'],
                sourcePaths=['ui_src.tsx'],
                sourceAggregateDigest=aggregate_tree_digest(ws, ['ui_src.tsx']),
                targetPath='tpl.html',
                targetDigest=sha256_path(ws / 'tpl.html'),
                rebuildCommand='npm run build',
            )]
            # 恢复 unit_rel 与回执后再篡改 ui_src.tsx
            files2['hardening-manifest.json'] = encode(m2)
            save_hardening(ws, hdir, files2, expected_revision=meta2['revision'], check_workspace=False)
            (ws / 'ui_src.tsx').write_text('export const v = 2; // unsynced\n', encoding='utf-8')
            rec_unsynced = subprocess.run(
                [sys.executable, str(CLI), 'record-run', '--workspace', str(ws), '--changed', 'ui_src.tsx'],
                capture_output=True, text=True,
            )
            self.assertNotEqual(0, rec_unsynced.returncode)
            rec_unsynced_json = json.loads(rec_unsynced.stdout)
            self.assertEqual('failed', rec_unsynced_json['status'])
            self.assertEqual('plan-only', rec_unsynced_json['verificationStatus'])
            self.assertTrue(rec_unsynced_json['gateErrors'])

    def test_record_run_workpack_association_and_red_then_green_evidence(self):
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from boundwright.workpacks import (
            compute_evidence,
            confirm_gate,
            create_workpack,
            get_workpack,
            read_workpack_runs,
            save_workpack_config,
        )

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            save_workpack_config(ws, adapter='builtin')

            # 1) 非法工作包 slug 立即拒绝
            bad_proc = subprocess.run(
                [sys.executable, str(CLI), 'record-run', '--workspace', str(ws), '--workpack', '../bad', '--command', 'python3 -c "pass"'],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(0, bad_proc.returncode)

            # 2) 未硬化工作区先红后绿（通过 --workpack + --command 实跑记录，驱动工作包从 build 进入 verify）
            wp = create_workpack(ws, title='叠加计价规则', kind='feature', name='coupon-stacking')
            wp_dir = ws / wp['location']
            (wp_dir / 'brief.md').write_text('# 评估\n评估叠加计价波及范围。\n', encoding='utf-8')
            (wp_dir / 'spec.md').write_text('# 规格\n同单最多叠加两张折扣券。\n', encoding='utf-8')
            (wp_dir / 'tasks.md').write_text('# 任务\n- [x] 1.1 先写计价测试并实现\n', encoding='utf-8')
            confirm_gate(ws, 'coupon-stacking', 'scope')
            confirm_gate(ws, 'coupon-stacking', 'spec')

            (ws / 'pricing.py').write_text('def stack_price(base: int) -> int:\n    return base  # 尚未实现折扣\n', encoding='utf-8')
            (ws / 'test_pricing.py').write_text(
                'import unittest\nfrom pricing import stack_price\n\n'
                'class PricingTests(unittest.TestCase):\n'
                '    def test_stack(self):\n'
                '        self.assertEqual(80, stack_price(100))\n',
                encoding='utf-8',
            )
            test_cmd = 'python3 -m unittest test_pricing.py'

            # 红灯：实跑失败（exitCode != 0），工作包保持在 build
            red_proc = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'record-run', '--workspace', str(ws), '--workpack', 'coupon-stacking', '--command', test_cmd],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(0, red_proc.returncode)
            wp_after_red = get_workpack(ws, 'coupon-stacking')
            self.assertEqual('build', wp_after_red['stage'])
            self.assertEqual(1, len(wp_after_red['evidence']['red']))
            self.assertEqual([], wp_after_red['evidence']['green'])
            self.assertEqual([test_cmd], wp_after_red['evidence']['failingTestIds'])

            # 绿灯：实现代码后再次实跑同一测试通过，保留红灯历史并记录绿灯回执，工作包推进至 verify
            (ws / 'pricing.py').write_text('def stack_price(base: int) -> int:\n    return int(base * 0.8)\n', encoding='utf-8')
            green_proc = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'record-run', '--workspace', str(ws), '--workpack', 'coupon-stacking', '--command', test_cmd],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, green_proc.returncode, green_proc.stderr or green_proc.stdout)
            wp_after_green = get_workpack(ws, 'coupon-stacking')
            self.assertEqual('verify', wp_after_green['stage'])
            self.assertEqual(1, len(wp_after_green['evidence']['red']))
            self.assertEqual(1, len(wp_after_green['evidence']['green']))
            self.assertEqual([], wp_after_green['evidence']['failingTestIds'])
            self.assertEqual('passed', wp_after_green['evidence']['regression'])

            # 3) 已硬化工作区下：targeted command 仅记红绿证据（regression='none'），直到标准 route/all-tiers 批次通过才标为 passed
            ev_hardened_before_route = compute_evidence(read_workpack_runs(ws)['coupon-stacking'], hardened=True)
            self.assertEqual('none', ev_hardened_before_route['regression'])

        with tempfile.TemporaryDirectory() as tmp2:
            ws2 = Path(tmp2).resolve()
            bundle = make_synthetic_workspace(ws2, self.model)
            draft_ir = build_ir(self.model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L0', '负责人', '黑盒'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '黑盒'),
            ]
            ir = build_ir(self.model, module_ids=['posts', 'im'], decisions=decisions)
            (ws2 / 'tests/posts').mkdir(parents=True, exist_ok=True)
            unit_rel = 'tests/posts/test_post_wp.py'
            unit_cmd = f'python3 -m unittest {unit_rel}'
            # 先写一个带真实断言但初始失败的单测以模拟硬化仓 TDD 先红后绿
            def _write_post_test(pass_mode: bool) -> None:
                expected = '2' if pass_mode else '999'
                (ws2 / unit_rel).write_text(
                    'import unittest\n\n'
                    'class PostWpTests(unittest.TestCase):\n'
                    f'    def test_submit(self): self.assertEqual(1 + 1, {expected})\n'
                    '    def test_approve(self): self.assertEqual("ok", "ok")\n'
                    '    def test_reject(self): self.assertEqual("draft", "draft")\n'
                    '    def test_archive(self): self.assertEqual("archived", "archived")\n'
                    '    def test_legacy(self): self.assertEqual("drift", "drift")\n'
                    '    @unittest.skip("PLAN")\n'
                    '    def test_schedule(self): pass\n'
                    '    @unittest.skip("PLAN")\n'
                    '    def test_fire(self): pass\n',
                    encoding='utf-8',
                )

            _write_post_test(False)
            files = build_plan(ir, bundle, workspace_root=ws2)
            manifest = json.loads(files['hardening-manifest.json'])
            posts_mod = next(m for m in manifest['modules'] if m['moduleId'] == 'posts')
            posts_mod['staticCheckCommands'] = []
            posts_mod['testSuites'] = {'tier1Unit': [unit_cmd], 'tier2Contracts': [], 'tier3Smoke': []}
            for item in manifest['coverageLedger']['tier2BoundaryContracts']:
                item['required'] = False
            for item in manifest['coverageLedger']['tier3TargetedSmoke']:
                item['required'] = False
            for tid, cname in [
                ('tier1:post-lifecycle#p-submit', 'PostWpTests.test_submit'),
                ('tier1:post-lifecycle#p-approve', 'PostWpTests.test_approve'),
                ('tier1:post-lifecycle#p-reject', 'PostWpTests.test_reject'),
                ('tier1:post-lifecycle#p-archive', 'PostWpTests.test_archive'),
                ('tier1:post-lifecycle#p-legacy', 'PostWpTests.test_legacy'),
                ('tier1:post-lifecycle#p-schedule', 'PostWpTests.test_schedule'),
                ('tier1:post-lifecycle#p-fire', 'PostWpTests.test_fire'),
            ]:
                bind_test_case(manifest, target_id=tid, test_file=unit_rel, case_name=cname, command=unit_cmd)
            files['hardening-manifest.json'] = encode(manifest)
            save_hardening(ws2, ws2 / '.boundwright/hardening', files, expected_revision=0)

            r_fail = subprocess.run(
                [sys.executable, str(CLI), 'record-run', '--workspace', str(ws2), '--changed', 'server/posts/models.py', '--workpack', 'fix-posts'],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(0, r_fail.returncode)
            ev1 = compute_evidence(read_workpack_runs(ws2)['fix-posts'], hardened=True)
            self.assertEqual(1, len(ev1['red']))
            self.assertEqual([], ev1['green'])
            self.assertEqual('failed', ev1['regression'])

            _write_post_test(True)
            r_pass = subprocess.run(
                [sys.executable, str(CLI), 'record-run', '--workspace', str(ws2), '--changed', 'server/posts/models.py', '--workpack', 'fix-posts'],
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, r_pass.returncode, r_pass.stderr or r_pass.stdout)
            ev2 = compute_evidence(read_workpack_runs(ws2)['fix-posts'], hardened=True)
            self.assertEqual(1, len(ev2['red']))
            self.assertEqual(1, len(ev2['green']))
            self.assertEqual('passed', ev2['regression'])


if __name__ == '__main__':
    unittest.main()
