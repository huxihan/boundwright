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
from regression_router import _collect_all_active_commands, compute_minimal_route  # noqa: E402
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

    def test_file_level_watched_paths_regression_guard_routing(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.model)
            draft_ir = build_ir(self.model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L0', '负责人', '黑盒'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '黑盒'),
            ]
            ir = build_ir(self.model, module_ids=['posts', 'im'], decisions=decisions)
            files = build_plan(ir, bundle, workspace_root=ws)
            manifest = json.loads(files['hardening-manifest.json'])
            posts_mod = next(m for m in manifest['modules'] if m['moduleId'] == 'posts')
            posts_mod['ownedPaths'] = [
                'server/posts/models.py',
                'server/posts/pricing.py',
                'server/posts/exporter.py',
                'server/posts/service.py',
            ]
            posts_mod['publicEntryPaths'] = ['server/posts/service.py']
            posts_mod['staticCheckCommands'] = ['python3 -m py_compile server/posts/models.py']
            posts_mod['testSuites']['tier1Unit'] = ['python3 -m unittest tests/posts/test_matrix.py']
            posts_mod['testSuites']['tier2Contracts'] = [
                dict(boundaryId='share-handoff', peerModuleIds=['im'], command='python3 -m unittest tests/contracts/test_share.py')
            ]
            posts_mod['testSuites']['tier3Smoke'] = [
                dict(stateMachineId='post-lifecycle', command='python3 -m unittest tests/e2e/test_smoke.py')
            ]
            manifest['coverageLedger']['regressionGuards'] = [
                dict(
                    guardId='guard-posts-pricing',
                    moduleId='posts',
                    status='active',
                    watchedPaths=['server/posts/pricing.py'],
                    scenario='拆单尾差',
                    reason='余数归末单',
                    boundTestFile='tests/posts/test_pricing_guard.py',
                    boundCaseName='PricingGuardTests.test_tail',
                    command='python3 -m unittest tests/posts/test_pricing_guard.py',
                    createdAt='2026-12-03T08:00:00+00:00',
                    updatedAt='2026-12-03T08:00:00+00:00',
                ),
                dict(
                    guardId='guard-posts-exporter',
                    moduleId='posts',
                    status='active',
                    watchedPaths=['server/posts/exporter.py'],
                    scenario='CSV 公式注入',
                    reason='转义前导等号',
                    boundTestFile='tests/posts/test_exporter_guard.py',
                    boundCaseName='ExporterGuardTests.test_csv_escape',
                    command='python3 -m unittest tests/posts/test_exporter_guard.py',
                    createdAt='2026-12-03T08:00:00+00:00',
                    updatedAt='2026-12-03T08:00:00+00:00',
                ),
                dict(
                    guardId='guard-posts-superseded',
                    moduleId='posts',
                    status='superseded',
                    supersededBy='guard-posts-pricing',
                    watchedPaths=['server/posts/pricing.py'],
                    scenario='旧尾差防线',
                    reason='已合并',
                    boundTestFile='tests/posts/test_old_pricing.py',
                    boundCaseName='OldPricingTests.test_old',
                    command='python3 -m unittest tests/posts/test_old_pricing.py',
                    createdAt='2026-12-03T08:00:00+00:00',
                    updatedAt='2026-12-03T08:00:00+00:00',
                ),
            ]

            # 1) 仅改 exporter.py → Radius 1：只触发 exporter 防线命令，跳过 pricing 防线与 superseded 旧防线
            r_exp = compute_minimal_route(manifest, changed_files=['server/posts/exporter.py'])
            self.assertEqual(1, r_exp['radius'])
            exp_cmds = [c['command'] for c in r_exp['commands']]
            self.assertIn('python3 -m unittest tests/posts/test_exporter_guard.py', exp_cmds)
            self.assertNotIn('python3 -m unittest tests/posts/test_pricing_guard.py', exp_cmds)
            self.assertNotIn('python3 -m unittest tests/posts/test_old_pricing.py', exp_cmds)
            guard_entry = next(c for c in r_exp['commands'] if c['tier'] == 'guard')
            self.assertEqual(['guard-posts-exporter'], guard_entry['guardIds'])

            # 2) 直接改 pricing 防线测试文件本身 → Radius 1：仅唤醒 pricing 防线命令
            r_test = compute_minimal_route(manifest, changed_files=['tests/posts/test_pricing_guard.py'])
            self.assertEqual(1, r_test['radius'])
            test_cmds = [c['command'] for c in r_test['commands']]
            self.assertIn('python3 -m unittest tests/posts/test_pricing_guard.py', test_cmds)
            self.assertNotIn('python3 -m unittest tests/posts/test_exporter_guard.py', test_cmds)

            # 3) 改同模块无关 models.py → Radius 1：两条源文件专属防线均被跳过
            r_mod = compute_minimal_route(manifest, changed_files=['server/posts/models.py'])
            self.assertEqual(1, r_mod['radius'])
            self.assertEqual(['static', 'tier1'], [c['tier'] for c in r_mod['commands']])

            # 4) 改公开入口 service.py → Radius 2 跨界升级保持不变
            r_pub = compute_minimal_route(manifest, changed_files=['server/posts/service.py'])
            self.assertEqual(2, r_pub['radius'])
            self.assertEqual({'static', 'tier1', 'tier2', 'tier3'}, {c['tier'] for c in r_pub['commands']})

            # 5) --all-tiers 全量收集包含全部 active 防线命令，但不含 superseded 防线
            all_cmds = [c['command'] for c in _collect_all_active_commands(manifest)]
            self.assertIn('python3 -m unittest tests/posts/test_pricing_guard.py', all_cmds)
            self.assertIn('python3 -m unittest tests/posts/test_exporter_guard.py', all_cmds)
            self.assertNotIn('python3 -m unittest tests/posts/test_old_pricing.py', all_cmds)

    def test_guard_lifecycle_post_hoc_merge_reanchor_and_retire(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.model)
            draft_ir = build_ir(self.model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L0', '负责人', '黑盒'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '黑盒'),
            ]
            ir = build_ir(self.model, module_ids=['posts', 'im'], decisions=decisions)
            files = build_plan(ir, bundle, workspace_root=ws)
            save_hardening(ws, ws / '.boundwright/hardening', files, expected_revision=0)

            (ws / 'tests/posts').mkdir(parents=True, exist_ok=True)
            g1_test = 'tests/posts/test_guard_one.py'
            (ws / g1_test).write_text(
                'import unittest\n\n'
                'class GuardOneTests(unittest.TestCase):\n'
                '    def test_weak(self):\n'
                '        res = {"v": 1}\n'
                '        self.assertIsNotNone(res)\n'
                '    def test_fail(self):\n'
                '        self.assertEqual(1, 2)\n'
                '    def test_tail_one(self):\n'
                '        self.assertEqual(100, 33 + 33 + 34)\n',
                encoding='utf-8',
            )

            # 1) 弱断言桩或实跑失败的用例在 --post-hoc 补录时被机械拦截
            p_weak = subprocess.run(
                [
                    sys.executable, str(CLI), 'guard', 'add', '--workspace', str(ws),
                    '--module', 'posts', '--watch', 'server/posts/models.py',
                    '--test-file', g1_test, '--case', 'GuardOneTests.test_weak',
                    '--scenario', '弱断言糊弄', '--reason', '拦截', '--post-hoc',
                ],
                capture_output=True, text=True,
            )
            self.assertNotEqual(0, p_weak.returncode)

            p_fail = subprocess.run(
                [
                    sys.executable, str(CLI), 'guard', 'add', '--workspace', str(ws),
                    '--module', 'posts', '--watch', 'server/posts/models.py',
                    '--test-file', g1_test, '--case', 'GuardOneTests.test_fail',
                    '--command', f'python3 -m unittest {g1_test}',
                    '--scenario', '失败用例', '--reason', '拦截', '--post-hoc',
                ],
                capture_output=True, text=True,
            )
            self.assertNotEqual(0, p_fail.returncode)

            # 修正移除失败用例后执行 --post-hoc 实跑入账两条防线
            (ws / g1_test).write_text(
                'import unittest\n\n'
                'class GuardOneTests(unittest.TestCase):\n'
                '    def test_tail_one(self):\n'
                '        self.assertEqual(100, 33 + 33 + 34)\n',
                encoding='utf-8',
            )
            g2_test = 'tests/posts/test_guard_two.py'
            (ws / g2_test).write_text(
                'import unittest\n\n'
                'class GuardTwoTests(unittest.TestCase):\n'
                '    def test_tail_two(self):\n'
                '        self.assertEqual(0, 100 - 100)\n',
                encoding='utf-8',
            )
            p_add1 = subprocess.run(
                [
                    sys.executable, str(CLI), 'guard', 'add', '--workspace', str(ws),
                    '--id', 'guard-posts-tail-1', '--module', 'posts', '--watch', 'server/posts/models.py',
                    '--test-file', g1_test, '--case', 'GuardOneTests.test_tail_one',
                    '--scenario', '三件尾差', '--reason', '余数归末笔', '--post-hoc',
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(0, p_add1.returncode, p_add1.stderr or p_add1.stdout)
            self.assertEqual('hardening', json.loads(p_add1.stdout)['storage'])

            p_add2 = subprocess.run(
                [
                    sys.executable, str(CLI), 'guard', 'add', '--workspace', str(ws),
                    '--id', 'guard-posts-tail-2', '--module', 'posts', '--watch', 'server/posts/models.py',
                    '--test-file', g2_test, '--case', 'GuardTwoTests.test_tail_two',
                    '--scenario', '整除零余数', '--reason', '不得多扣一分', '--post-hoc',
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(0, p_add2.returncode, p_add2.stderr or p_add2.stdout)

            # 2) 合并两条零散防线至表驱动新防线，旧防线标为 superseded 且不再重复调度
            merged_test = 'tests/posts/test_guard_table.py'
            (ws / merged_test).write_text(
                'import unittest\n\n'
                'class GuardTableTests(unittest.TestCase):\n'
                '    def test_all_tails(self):\n'
                '        for total, parts in [(100, [33, 33, 34]), (100, [50, 50])]:\n'
                '            self.assertEqual(total, sum(parts))\n',
                encoding='utf-8',
            )
            p_merge = subprocess.run(
                [
                    sys.executable, str(CLI), 'guard', 'merge', '--workspace', str(ws),
                    '--into', 'guard-posts-tail-table',
                    '--from', 'guard-posts-tail-1', '--from', 'guard-posts-tail-2',
                    '--test-file', merged_test, '--case', 'GuardTableTests.test_all_tails',
                    '--scenario', '合并尾差表驱动测试', '--reason', '统一校验拆单总和守恒',
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(0, p_merge.returncode, p_merge.stderr or p_merge.stdout)

            files_m, _ = load_hardening(ws, ws / '.boundwright/hardening')
            man_m = json.loads(files_m['hardening-manifest.json'])
            r_after_merge = compute_minimal_route(man_m, changed_files=['server/posts/models.py'])
            routed_cmds = [c['command'] for c in r_after_merge['commands']]
            self.assertIn(f'python3 -m unittest {merged_test}', routed_cmds)
            self.assertNotIn(f'python3 -m unittest {g1_test}', routed_cmds)
            self.assertNotIn(f'python3 -m unittest {g2_test}', routed_cmds)

            # 3) 受保护源文件拆分迁移后执行 reanchor 平移路径，随后执行 retire 退役
            split_rel = 'server/posts/pricing_kernel.py'
            (ws / split_rel).write_text('def split_amount(total): return [total]\n', encoding='utf-8')
            p_reanchor = subprocess.run(
                [
                    sys.executable, str(CLI), 'guard', 'reanchor', '--workspace', str(ws),
                    '--id', 'guard-posts-tail-table', '--watch', split_rel,
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(0, p_reanchor.returncode, p_reanchor.stderr or p_reanchor.stdout)
            self.assertEqual([split_rel], json.loads(p_reanchor.stdout)['guard']['watchedPaths'])

            p_retire = subprocess.run(
                [
                    sys.executable, str(CLI), 'guard', 'retire', '--workspace', str(ws),
                    '--id', 'guard-posts-tail-table', '--reason', '拆单业务已下线',
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(0, p_retire.returncode, p_retire.stderr or p_retire.stdout)
            p_active = subprocess.run(
                [sys.executable, str(CLI), 'guard', 'list', '--workspace', str(ws), '--active-only'],
                capture_output=True, text=True,
            )
            self.assertEqual(0, json.loads(p_active.stdout)['count'])

    def test_triggered_guards_on_red_run_and_core_vs_shell_layered_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.model)
            draft_ir = build_ir(self.model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L0', '负责人', '黑盒边界隔离'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '黑盒'),
            ]
            ir = build_ir(self.model, module_ids=['posts', 'im'], decisions=decisions)

            (ws / 'tests/posts').mkdir(parents=True, exist_ok=True)
            unit_rel = 'tests/posts/test_post_core.py'
            (ws / unit_rel).write_text(
                'import unittest\n\n'
                'class PostCoreTests(unittest.TestCase):\n'
                '    def test_submit(self): self.assertEqual(2, 1 + 1)\n'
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
            guard_rel = 'tests/posts/test_penny_guard.py'
            (ws / guard_rel).write_text(
                'import unittest\n\n'
                'class PennyGuardTests(unittest.TestCase):\n'
                '    def test_penny_remainder(self):\n'
                '        self.assertEqual(100, 99)  # 故意触发红灯\n',
                encoding='utf-8',
            )
            (ws / 'tests/contracts').mkdir(parents=True, exist_ok=True)
            contract_rel = 'tests/contracts/test_posts_contract.py'
            (ws / contract_rel).write_text(
                'import unittest\n\n'
                'class PostsContractTests(unittest.TestCase):\n'
                '    def test_share(self): self.assertEqual("card", "card")\n'
                '    def test_diet_gate(self): self.assertNotEqual("diet", "posts")\n',
                encoding='utf-8',
            )

            files = build_plan(ir, bundle, workspace_root=ws)
            manifest = json.loads(files['hardening-manifest.json'])
            posts_mod = next(m for m in manifest['modules'] if m['moduleId'] == 'posts')
            posts_mod['publicEntryPaths'] = ['server/posts/service.py']
            posts_mod['staticCheckCommands'] = []
            posts_mod['testSuites']['tier1Unit'] = [f'python3 -m unittest {unit_rel}']
            posts_mod['testSuites']['tier2Contracts'] = []
            posts_mod['testSuites']['tier3Smoke'] = []

            for tid, cname in [
                ('tier1:post-lifecycle#p-submit', 'PostCoreTests.test_submit'),
                ('tier1:post-lifecycle#p-approve', 'PostCoreTests.test_approve'),
                ('tier1:post-lifecycle#p-reject', 'PostCoreTests.test_reject'),
                ('tier1:post-lifecycle#p-archive', 'PostCoreTests.test_archive'),
                ('tier1:post-lifecycle#p-legacy', 'PostCoreTests.test_legacy'),
                ('tier1:post-lifecycle#p-schedule', 'PostCoreTests.test_schedule'),
                ('tier1:post-lifecycle#p-fire', 'PostCoreTests.test_fire'),
            ]:
                bind_test_case(manifest, target_id=tid, test_file=unit_rel, case_name=cname, command=f'python3 -m unittest {unit_rel}')
            bind_test_case(manifest, target_id='tier2:posts:share-handoff', test_file=contract_rel, case_name='PostsContractTests.test_share', command=f'python3 -m unittest {contract_rel}')
            bind_test_case(manifest, target_id='tier2:posts:diet-writes-post', test_file=contract_rel, case_name='PostsContractTests.test_diet_gate', command=f'python3 -m unittest {contract_rel}')

            manifest['coverageLedger']['regressionGuards'] = [
                dict(
                    guardId='guard-posts-penny',
                    moduleId='posts',
                    status='active',
                    watchedPaths=['server/posts/models.py'],
                    scenario='3 件商品用券拆单出现 0.01 元尾差',
                    reason='分摊余数必须归入末笔子单防止负退款',
                    boundTestFile=guard_rel,
                    boundCaseName='PennyGuardTests.test_penny_remainder',
                    command=f'python3 -m unittest {guard_rel}',
                    createdAt='2026-12-03T08:00:00+00:00',
                    updatedAt='2026-12-03T08:00:00+00:00',
                )
            ]
            files['hardening-manifest.json'] = encode(manifest)
            save_hardening(ws, ws / '.boundwright/hardening', files, expected_revision=0)

            # 1) 修改 models.py 触发防线测试失败 → 回执与输出携带 triggeredGuards 唤醒当年踩坑场景与原因
            p_red = subprocess.run(
                [sys.executable, str(CLI), 'record-run', '--workspace', str(ws), '--changed', 'server/posts/models.py', '--workpack', 'wp-red-guard'],
                capture_output=True, text=True,
            )
            self.assertNotEqual(0, p_red.returncode)
            red_json = json.loads(p_red.stdout)
            self.assertEqual('guard-posts-penny', red_json['triggeredGuards'][0]['guardId'])
            self.assertIn('0.01 元尾差', red_json['triggeredGuards'][0]['scenario'])
            self.assertIn('末笔子单', red_json['triggeredGuards'][0]['reason'])

            # 2) 修复防线测试并仅跑 Radius 1（模块内纯核 + 防线通过，但跨模块 Tier 2 契约尚未实跑）
            (ws / guard_rel).write_text(
                'import unittest\n\n'
                'class PennyGuardTests(unittest.TestCase):\n'
                '    def test_penny_remainder(self):\n'
                '        self.assertEqual(100, 33 + 33 + 34)\n',
                encoding='utf-8',
            )
            p_core_only = subprocess.run(
                [sys.executable, str(CLI), 'record-run', '--workspace', str(ws), '--changed', 'server/posts/models.py'],
                capture_output=True, text=True,
            )
            self.assertEqual(0, p_core_only.returncode, p_core_only.stderr or p_core_only.stdout)

            p_ver_partial = subprocess.run(
                [sys.executable, str(CLI), 'verify', '--workspace', str(ws), '--require-runtime'],
                capture_output=True, text=True,
            )
            self.assertNotEqual(0, p_ver_partial.returncode)
            ver_partial = json.loads(p_ver_partial.stdout)
            posts_layer = ver_partial['runtimeReceipts']['modules']['posts']
            self.assertTrue(posts_layer['coreVerified'])
            self.assertEqual('unverified', posts_layer['shellStatus'])
            self.assertFalse(posts_layer['lastRunPassed'])
            self.assertEqual(1, posts_layer['activeGuardCount'])
            self.assertIn('跨模块契约或外部环境验证尚未实跑', posts_layer['note'])

            # 3) 执行 --all-tiers 补齐跨模块契约实跑后，coreVerified=True 且 shellStatus=verified，lastRunPassed=True
            p_all = subprocess.run(
                [sys.executable, str(CLI), 'record-run', '--workspace', str(ws), '--all-tiers'],
                capture_output=True, text=True,
            )
            self.assertEqual(0, p_all.returncode, p_all.stderr or p_all.stdout)
            p_ver_full = subprocess.run(
                [sys.executable, str(CLI), 'verify', '--workspace', str(ws), '--require-runtime'],
                capture_output=True, text=True,
            )
            self.assertEqual(0, p_ver_full.returncode, p_ver_full.stdout)
            posts_full = json.loads(p_ver_full.stdout)['runtimeReceipts']['modules']['posts']
            self.assertTrue(posts_full['coreVerified'])
            self.assertEqual('verified', posts_full['shellStatus'])
            self.assertTrue(posts_full['lastRunPassed'])


if __name__ == '__main__':
    unittest.main()
