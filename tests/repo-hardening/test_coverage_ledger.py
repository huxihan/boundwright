import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / 'assets/repo-hardening/scripts'))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from statechart_checker import build_ir  # noqa: E402
from governance_planner import decision_for  # noqa: E402
from hardening_store import build_plan  # noqa: E402
from coverage_ledger import (  # noqa: E402
    bind_test_case,
    export_targets_and_vectors,
    inspect_test_case,
    reconcile_coverage,
)
from test_store_and_precheck import make_synthetic_workspace  # noqa: E402

UM_EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'


class CoverageLedgerTests(unittest.TestCase):
    def setUp(self):
        self.model = json.loads((UM_EXAMPLES / 'community.json').read_text(encoding='utf-8'))

    def test_exports_vectors_and_catches_unbound_vacuous_and_fake_plan_gap_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.model)
            draft_ir = build_ir(self.model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L0', '负责人', '暂缓会话模块，要求交接边界建契约测试隔离'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '暂缓饮食模块'),
            ]
            ir = build_ir(self.model, module_ids=['posts', 'im'], decisions=decisions)
            files = build_plan(ir, bundle, workspace_root=ws)
            manifest = json.loads(files['hardening-manifest.json'])

            exported = export_targets_and_vectors(ir, manifest['hostStack'])
            self.assertIn('matrix-vectors/post-lifecycle.json', exported['matrixVectorFiles'])
            vec = json.loads(exported['matrixVectorFiles']['matrix-vectors/post-lifecycle.json'])
            by_tid = {t['transitionId']: t for t in vec['transitions']}
            self.assertEqual('positive-assertion', by_tid['p-submit']['requiredAssertionKind'])
            self.assertEqual('drift-regression-anchor', by_tid['p-legacy']['requiredAssertionKind'])
            self.assertEqual('native-todo-or-skip', by_tid['p-schedule']['requiredAssertionKind'])

            # 1) 初始全部未绑定时，对账器报错列出缺失的 Tier 1 迁移与 Tier 2 跨模块边界（含 L0 邻接隔离）
            initial_rep = reconcile_coverage(manifest, ws)
            self.assertFalse(initial_rep['passed'])
            missing_ids = {i['targetId'] for i in initial_rep['issues']}
            self.assertIn('tier1:post-lifecycle#p-submit', missing_ids)
            self.assertIn('tier2:posts:share-handoff', missing_ids)

            # 2) 编写测试文件：故意把 PLAN 迁移 p-schedule 写成普通通过用例（假通过），并把 p-approve 写成 assertTrue(True) 空壳断言
            bad_test_rel = 'tests/posts/test_post_matrix.py'
            (ws / 'tests/posts').mkdir(parents=True, exist_ok=True)
            (ws / bad_test_rel).write_text(
                'import unittest\n\n'
                'class PostMatrixTests(unittest.TestCase):\n'
                '    def test_submit(self):\n'
                '        self.assertEqual("reviewing", "reviewing")\n'
                '    def test_approve_vacuous(self):\n'
                '        self.assertTrue(True)\n'
                '    def test_reject(self):\n'
                '        self.assertEqual("draft", "draft")\n'
                '    def test_archive(self):\n'
                '        self.assertEqual("archived", "archived")\n'
                '    def test_legacy_drift_anchor(self):\n'
                '        self.assertEqual("published", "published")\n'
                '    def test_schedule_fake_pass(self):\n'
                '        self.assertEqual("scheduled", "scheduled")\n'
                '    @unittest.skip("PLAN: 待二期实现定时触发")\n'
                '    def test_fire_todo(self):\n'
                '        pass\n',
                encoding='utf-8',
            )
            contract_rel = 'tests/contracts/test_posts_share.py'
            (ws / 'tests/contracts').mkdir(parents=True, exist_ok=True)
            (ws / contract_rel).write_text(
                'import unittest\n\n'
                'class ShareContractTests(unittest.TestCase):\n'
                '    def test_share_readonly(self):\n'
                '        card = {"postId": "1", "readonly": True}\n'
                '        self.assertTrue(card["readonly"])\n'
                '    def test_diet_write_gate(self):\n'
                '        allowed_writers = {"posts"}\n'
                '        self.assertNotIn("diet", allowed_writers)\n',
                encoding='utf-8',
            )

            mapping = {
                'tier1:post-lifecycle#p-submit': (bad_test_rel, 'PostMatrixTests.test_submit'),
                'tier1:post-lifecycle#p-approve': (bad_test_rel, 'PostMatrixTests.test_approve_vacuous'),
                'tier1:post-lifecycle#p-reject': (bad_test_rel, 'PostMatrixTests.test_reject'),
                'tier1:post-lifecycle#p-archive': (bad_test_rel, 'PostMatrixTests.test_archive'),
                'tier1:post-lifecycle#p-legacy': (bad_test_rel, 'PostMatrixTests.test_legacy_drift_anchor'),
                'tier1:post-lifecycle#p-schedule': (bad_test_rel, 'PostMatrixTests.test_schedule_fake_pass'),
                'tier1:post-lifecycle#p-fire': (bad_test_rel, 'PostMatrixTests.test_fire_todo'),
                'tier2:posts:share-handoff': (contract_rel, 'ShareContractTests.test_share_readonly'),
                'tier2:posts:diet-writes-post': (contract_rel, 'ShareContractTests.test_diet_write_gate'),
            }
            for tid, (tfile, cname) in mapping.items():
                bind_test_case(manifest, target_id=tid, test_file=tfile, case_name=cname)

            bad_rep = reconcile_coverage(manifest, ws)
            self.assertFalse(bad_rep['passed'])
            issue_kinds = {i['targetId']: i['kind'] for i in bad_rep['issues']}
            self.assertEqual('vacuous-assertion-stub', issue_kinds['tier1:post-lifecycle#p-approve'])
            self.assertEqual('fake-pass-for-plan-or-gap', issue_kinds['tier1:post-lifecycle#p-schedule'])

            # 3) 修正为真实正例断言 + PLAN 显式 @unittest.skip 后，三层对账全绿通过
            (ws / bad_test_rel).write_text(
                'import unittest\n\n'
                'class PostMatrixTests(unittest.TestCase):\n'
                '    def test_submit(self):\n'
                '        self.assertEqual("reviewing", "reviewing")\n'
                '    def test_approve_vacuous(self):\n'
                '        state = "published"\n'
                '        self.assertEqual("published", state)\n'
                '    def test_reject(self):\n'
                '        self.assertEqual("draft", "draft")\n'
                '    def test_archive(self):\n'
                '        self.assertEqual("archived", "archived")\n'
                '    def test_legacy_drift_anchor(self):\n'
                '        self.assertEqual("published", "published")\n'
                '    @unittest.skip("PLAN: 待二期实现定时排期")\n'
                '    def test_schedule_fake_pass(self):\n'
                '        pass\n'
                '    @unittest.skip("PLAN: 待二期实现定时触发")\n'
                '    def test_fire_todo(self):\n'
                '        pass\n',
                encoding='utf-8',
            )
            good_rep = reconcile_coverage(manifest, ws)
            self.assertTrue(good_rep['passed'], good_rep['issues'])
            self.assertEqual(7, good_rep['summary']['tier1VerifiedBindings'])
            self.assertEqual(2, good_rep['summary']['tier2VerifiedBindings'])

    def test_polyglot_single_function_weak_assertions_and_skip_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            # Python: is not None / assertIsNotNone 判为 weak，is_valid(order) is True 判为 strong
            (ws / 'test_py_weak.py').write_text(
                'import unittest\n\n'
                'class PyWeakTests(unittest.TestCase):\n'
                '    def test_only_not_none(self):\n'
                '        res = {"ok": True}\n'
                '        assert res is not None\n'
                '        self.assertIsNotNone(res)\n'
                '    def test_bool_predicate_strong(self):\n'
                '        assert (lambda x: True)(1) is True\n',
                encoding='utf-8',
            )
            py_weak = inspect_test_case(ws, 'test_py_weak.py', 'PyWeakTests.test_only_not_none')
            self.assertTrue(py_weak['isWeakOnly'])
            self.assertFalse(py_weak['hasRealAssertion'])
            py_strong = inspect_test_case(ws, 'test_py_weak.py', 'PyWeakTests.test_bool_predicate_strong')
            self.assertFalse(py_strong['isWeakOnly'])
            self.assertTrue(py_strong['hasRealAssertion'])

            # TypeScript: toBeDefined / toBeTruthy 判为 weak，toBe(false) 判为 strong
            (ws / 'order.spec.ts').write_text(
                'describe("order", () => {\n'
                '  it("weak defined only", () => {\n'
                '    expect(order).toBeDefined();\n'
                '    expect(order).not.toBeNull();\n'
                '  });\n'
                '  it("strong bool", () => {\n'
                '    expect(canCancel(order)).toBe(false);\n'
                '  });\n'
                '});\n',
                encoding='utf-8',
            )
            ts_weak = inspect_test_case(ws, 'order.spec.ts', 'weak defined only')
            self.assertTrue(ts_weak['isWeakOnly'])
            self.assertFalse(ts_weak['hasRealAssertion'])
            ts_strong = inspect_test_case(ws, 'order.spec.ts', 'strong bool')
            self.assertFalse(ts_strong['isWeakOnly'])
            self.assertTrue(ts_strong['hasRealAssertion'])

            # Go: 单函数花括号体隔离（同文件其它函数的 t.Skip 与 assert.Equal 不污染目标空壳/弱断言函数）
            (ws / 'order_test.go').write_text(
                'package order\n'
                'import "testing"\n'
                'func TestSkippedOther(t *testing.T) { t.Skip("later") }\n'
                'func TestWeakOnly(t *testing.T) { assert.NotNil(t, res) }\n'
                'func TestEmpty(t *testing.T) {}\n'
                'func TestStrong(t *testing.T) { if got != "paid" { t.Fatalf("bad: %s", got) } }\n',
                encoding='utf-8',
            )
            self.assertTrue(inspect_test_case(ws, 'order_test.go', 'TestSkippedOther')['isSkippedOrTodo'])
            go_weak = inspect_test_case(ws, 'order_test.go', 'TestWeakOnly')
            self.assertFalse(go_weak['isSkippedOrTodo'])
            self.assertTrue(go_weak['isWeakOnly'])
            go_empty = inspect_test_case(ws, 'order_test.go', 'TestEmpty')
            self.assertTrue(go_empty['isVacuous'])
            self.assertTrue(inspect_test_case(ws, 'order_test.go', 'TestStrong')['hasRealAssertion'])

            # Java / Kotlin / Rust: 单函数级 @Disabled / #[ignore] 与弱断言识别
            (ws / 'OrderTest.java').write_text(
                'class OrderTest {\n'
                '  @Disabled void ignoredCase() { assertEquals(1, 1); }\n'
                '  void weakCase() { assertNotNull(result); }\n'
                '  void strongCase() { assertEquals("PAID", result.status()); }\n'
                '}\n',
                encoding='utf-8',
            )
            self.assertTrue(inspect_test_case(ws, 'OrderTest.java', 'OrderTest.ignoredCase')['isSkippedOrTodo'])
            self.assertTrue(inspect_test_case(ws, 'OrderTest.java', 'OrderTest.weakCase')['isWeakOnly'])
            self.assertFalse(inspect_test_case(ws, 'OrderTest.java', 'OrderTest.weakCase')['isSkippedOrTodo'])
            self.assertTrue(inspect_test_case(ws, 'OrderTest.java', 'OrderTest.strongCase')['hasRealAssertion'])

            (ws / 'OrderSpec.kt').write_text(
                'class OrderSpec {\n'
                '  fun weakKt() { assertNotNull(res) }\n'
                '  fun strongKt() { assertEquals(200, res.code) }\n'
                '}\n',
                encoding='utf-8',
            )
            self.assertTrue(inspect_test_case(ws, 'OrderSpec.kt', 'weakKt')['isWeakOnly'])
            self.assertTrue(inspect_test_case(ws, 'OrderSpec.kt', 'strongKt')['hasRealAssertion'])

            (ws / 'order_rs.rs').write_text(
                '#[ignore]\n'
                'fn test_ignored_other() { assert_eq!(1, 1); }\n'
                'fn test_weak_some() { assert!(res.is_some()); }\n'
                'fn test_strong_eq() { assert_eq!(res.unwrap(), 42); }\n',
                encoding='utf-8',
            )
            self.assertTrue(inspect_test_case(ws, 'order_rs.rs', 'test_ignored_other')['isSkippedOrTodo'])
            self.assertTrue(inspect_test_case(ws, 'order_rs.rs', 'test_weak_some')['isWeakOnly'])
            self.assertFalse(inspect_test_case(ws, 'order_rs.rs', 'test_weak_some')['isSkippedOrTodo'])
            self.assertTrue(inspect_test_case(ws, 'order_rs.rs', 'test_strong_eq')['hasRealAssertion'])

    def test_shared_case_subcase_tokens_and_regression_guard_reconciliation(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.model)
            draft_ir = build_ir(self.model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L0', '负责人', '暂缓'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '暂缓'),
            ]
            ir = build_ir(self.model, module_ids=['posts', 'im'], decisions=decisions)
            files = build_plan(ir, bundle, workspace_root=ws)
            manifest = json.loads(files['hardening-manifest.json'])
            for item in manifest['coverageLedger']['tier2BoundaryContracts']:
                item['required'] = False

            tfile = 'tests/posts/test_table_driven.py'
            (ws / 'tests/posts').mkdir(parents=True, exist_ok=True)
            (ws / tfile).write_text(
                'import unittest\n\n'
                'class TableTests(unittest.TestCase):\n'
                '    def test_lifecycle_table(self):\n'
                '        # fake_comment_token 不得算作有效 subcaseToken\n'
                '        cases = {"case_submit": "reviewing", "case_approve": "published", "case_reject": "draft"}\n'
                '        self.assertEqual("reviewing", cases["case_submit"])\n'
                '        self.assertEqual("published", cases["case_approve"])\n'
                '        self.assertEqual("draft", cases["case_reject"])\n'
                '    def test_archive_weak(self):\n'
                '        res = {"state": "archived"}\n'
                '        self.assertIsNotNone(res)\n'
                '    def test_legacy(self):\n'
                '        self.assertEqual("published", "published")\n'
                '    def test_guard_tail(self):\n'
                '        self.assertEqual(100, 33 + 33 + 34)\n'
                '    @unittest.skip("PLAN")\n'
                '    def test_schedule(self): pass\n'
                '    @unittest.skip("PLAN")\n'
                '    def test_fire(self): pass\n',
                encoding='utf-8',
            )

            # 1) 未声明 subcaseToken 将 p-submit 与 p-approve 混绑到同一函数 + p-archive 使用弱断言
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-submit', test_file=tfile, case_name='TableTests.test_lifecycle_table')
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-approve', test_file=tfile, case_name='TableTests.test_lifecycle_table')
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-reject', test_file=tfile, case_name='TableTests.test_lifecycle_table', subcase_token='fake_comment_token')
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-archive', test_file=tfile, case_name='TableTests.test_archive_weak')
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-legacy', test_file=tfile, case_name='TableTests.test_legacy')
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-schedule', test_file=tfile, case_name='TableTests.test_schedule')
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-fire', test_file=tfile, case_name='TableTests.test_fire')

            manifest['coverageLedger']['regressionGuards'] = [
                dict(
                    guardId='guard-posts-missing-watch',
                    moduleId='posts',
                    status='active',
                    watchedPaths=['server/posts/deleted_file.py'],
                    scenario='尾差边界',
                    reason='防止尾差丢失',
                    boundTestFile=tfile,
                    boundCaseName='TableTests.test_guard_tail',
                    command=f'python3 -m unittest {tfile}',
                    createdAt='2026-12-03T08:00:00+00:00',
                    updatedAt='2026-12-03T08:00:00+00:00',
                ),
                dict(
                    guardId='guard-posts-retired',
                    moduleId='posts',
                    status='retired',
                    watchedPaths=['server/posts/removed_old.py'],
                    scenario='旧逻辑退役',
                    reason='模块重写已移除',
                    retiredReason='功能下线',
                    boundTestFile='tests/posts/nonexistent.py',
                    boundCaseName='OldTests.test_gone',
                    command='python3 -m unittest tests/posts/nonexistent.py',
                    createdAt='2026-12-03T08:00:00+00:00',
                    updatedAt='2026-12-03T08:00:00+00:00',
                ),
            ]

            rep1 = reconcile_coverage(manifest, ws)
            self.assertFalse(rep1['passed'])
            by_tid = {(i['targetId'], i['kind']) for i in rep1['issues']}
            self.assertIn(('tier1:post-lifecycle#p-submit', 'undeclared-shared-test-case'), by_tid)
            self.assertIn(('tier1:post-lifecycle#p-approve', 'undeclared-shared-test-case'), by_tid)
            self.assertIn(('tier1:post-lifecycle#p-reject', 'undeclared-shared-test-case'), by_tid)
            self.assertIn(('tier1:post-lifecycle#p-archive', 'weak-assertion-stub'), by_tid)
            self.assertIn(('guard-posts-missing-watch', 'stale-guard-watched-path'), by_tid)
            # retired 防线不阻塞对账
            self.assertFalse(any(i['targetId'] == 'guard-posts-retired' for i in rep1['issues']))

            # 2) 补齐真实存在于函数体内的差异化 subcaseToken、修正强断言并重锚有效 watchedPaths 后全绿通过
            (ws / tfile).write_text(
                (ws / tfile).read_text(encoding='utf-8').replace(
                    'self.assertIsNotNone(res)',
                    'self.assertEqual("archived", res["state"])',
                ),
                encoding='utf-8',
            )
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-submit', test_file=tfile, case_name='TableTests.test_lifecycle_table', subcase_token='case_submit')
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-approve', test_file=tfile, case_name='TableTests.test_lifecycle_table', subcase_token='case_approve')
            bind_test_case(manifest, target_id='tier1:post-lifecycle#p-reject', test_file=tfile, case_name='TableTests.test_lifecycle_table', subcase_token='case_reject')
            manifest['coverageLedger']['regressionGuards'][0]['watchedPaths'] = ['server/posts/models.py']

            rep2 = reconcile_coverage(manifest, ws)
            self.assertTrue(rep2['passed'], rep2['issues'])
            self.assertEqual(1, rep2['summary']['activeGuards'])
            self.assertEqual(1, rep2['summary']['verifiedGuards'])


if __name__ == '__main__':
    unittest.main()
