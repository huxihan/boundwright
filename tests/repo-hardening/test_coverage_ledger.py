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
from coverage_ledger import bind_test_case, export_targets_and_vectors, reconcile_coverage  # noqa: E402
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


if __name__ == '__main__':
    unittest.main()
