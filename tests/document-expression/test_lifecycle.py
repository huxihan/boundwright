import copy
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import ModelError, digest  # noqa: E402
from model_store import save as save_model, load as load_model  # noqa: E402
from model_changes import revise, reanchor_evidence  # noqa: E402
from expression_readiness import evaluate, verify_readiness, request_for  # noqa: E402
from expression_package import generate  # noqa: E402
from expression_store import save as save_expression, load as load_expression  # noqa: E402
from expression_check import blueprint_diff, impact_report  # noqa: E402
import expression_visuals  # noqa: E402
from statechart_checker import build_ir  # noqa: E402
from governance_planner import decision_for  # noqa: E402
from test_readiness import load_example, default_config  # noqa: E402


class LifecycleAndDiffTests(unittest.TestCase):
    def test_saved_recovery_revision_impact_and_reanchor_non_disruption(self):
        m, t = load_example('community')
        cfg = default_config()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            saved_m, saved_t = save_model(root, root / 'model', m, t, 0)
            why = '饮食标签交接尚待确认'
            r_posts = evaluate(saved_m, request_for(saved_m, ['posts'], excluded=[('diet-tag-handoff@1', why), ('c-diet-handoff-plan@1', why)]))
            r_im = evaluate(saved_m, request_for(saved_m, ['im']))
            files = generate(saved_m, cfg, [r_posts, r_im])
            save_expression(root, root / 'expr', files, 0)

            # 1) 纯实现重构重锚定证据：既有蓝图页面与图不受语义失效影响
            claim = next(c for c in saved_m['claims'] if c['id'] == 'c-review-rule')
            reanchored_m, _ = reanchor_evidence(
                saved_m, saved_t, 'c-review-rule@1',
                dict(implementation=dict(claim['implementation'], date='2026-11-24T09:00:00+08:00')),
                '纯状态函数文件搬迁后重锚定行号',
            )
            reanchor_impact = impact_report(files, reanchored_m)
            self.assertEqual([], reanchor_impact['affectedPages'])
            self.assertEqual([], reanchor_impact['affectedDiagrams'])

            # 2) 语义修订：仅波及关联模块页面，已保存的旧表达快照保持不变
            revised_m, revised_t = revise(saved_m, saved_t, 'c-review-rule@1', dict(statement='改为双人复审通过后发布'), '强化审核规则')
            saved_m2, _ = save_model(root, root / 'model', revised_m, revised_t, 1)
            loaded_m2, _ = load_model(root, root / 'model')
            self.assertEqual(2, loaded_m2['revision'])
            with self.assertRaisesRegex(ModelError, 'outdated'):
                verify_readiness(loaded_m2, r_posts)

            rev_impact = impact_report(files, loaded_m2)
            self.assertEqual('outdated', rev_impact['readiness'])
            self.assertTrue(rev_impact['affectedPages'])
            self.assertTrue(rev_impact['unaffectedPages'])

            # 旧交付快照仍为版本 1 且可正常加载
            old_files, old_manifest = load_expression(root, root / 'expr')
            self.assertEqual(1, old_manifest['revision'])
            self.assertEqual(files['index.md'], old_files['index.md'])

    def test_impact_report_and_load_succeed_after_template_upgrade(self):
        m, t = load_example('community')
        cfg = default_config()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            saved_m, saved_t = save_model(root, root / 'model', m, t, 0)
            why = '饮食标签交接尚待确认'
            r_posts = evaluate(saved_m, request_for(saved_m, ['posts'], excluded=[('diet-tag-handoff@1', why), ('c-diet-handoff-plan@1', why)]))
            r_im = evaluate(saved_m, request_for(saved_m, ['im']))

            legacy_tpl = root / 'legacy-template.html'
            legacy_tpl.write_text(
                expression_visuals.TEMPLATE_PATH.read_text(encoding='utf-8') + '\n<!-- template-v0.9 -->\n',
                encoding='utf-8',
            )
            with mock.patch.object(expression_visuals, 'TEMPLATE_PATH', legacy_tpl):
                legacy_files = generate(saved_m, cfg, [r_posts, r_im])
                save_expression(root, root / 'expr', legacy_files, 0)

            # 模板升级后仍可加载历史快照并正确运行 impact_report（纯重锚定与语义修订）
            loaded_files, loaded_manifest = load_expression(root, root / 'expr')
            self.assertEqual(1, loaded_manifest['revision'])
            self.assertIn(b'<!-- template-v0.9 -->', loaded_files['inspector.html'])

            claim = next(c for c in saved_m['claims'] if c['id'] == 'c-review-rule')
            reanchored_m, _ = reanchor_evidence(
                saved_m, saved_t, 'c-review-rule@1',
                dict(implementation=dict(claim['implementation'], date='2026-11-24T09:00:00+08:00')),
                '重锚定行号',
            )
            reanchor_impact = impact_report(loaded_files, reanchored_m)
            self.assertEqual([], reanchor_impact['affectedPages'])
            self.assertEqual([], reanchor_impact['affectedDiagrams'])

            revised_m, _ = revise(saved_m, saved_t, 'c-review-rule@1', dict(statement='改为双人复审通过后发布'), '强化审核规则')
            rev_impact = impact_report(loaded_files, revised_m)
            self.assertEqual('outdated', rev_impact['readiness'])
            self.assertTrue(rev_impact['affectedPages'])
            self.assertTrue(rev_impact['unaffectedPages'])

    def test_blueprint_diff_positive_evolution_has_no_regression(self):
        m, _ = load_example('community')
        old_ir = build_ir(m)
        new_ir = copy.deepcopy(old_ir)

        # 1) PLAN -> VERIFIED (p-schedule 兑现实现)
        # 2) 移除 DRIFT 越权迁移 p-legacy 并消除不变量反例
        # 3) 闭合 reviewing x submit 的 UNHANDLED_GAP
        post_sm = next(sm for sm in new_ir['stateMachines'] if sm['id'] == 'post-lifecycle')
        post_sm['transitions'] = [t for t in post_sm['transitions'] if t['id'] != 'p-legacy']
        for t in post_sm['transitions']:
            if t['id'] == 'p-schedule':
                t['diagnosticStatus'] = 'VERIFIED'
        for row in post_sm['matrix']:
            if row['stateId'] == 'reviewing':
                for cell in row['cells']:
                    if cell['eventId'] == 'submit':
                        cell['result'] = 'FORBIDDEN'
        post_sm['verification']['violations'] = []

        # 4) 清除 entangled-drift 与治理升挡 draft -> L2
        new_ir['boundaries'] = [b for b in new_ir['boundaries'] if b['id'] != 'legacy-service']
        posts_gov = next(g for g in new_ir['governance']['modules'] if g['moduleId'] == 'posts')
        posts_gov['decision'] = dict(status='approved', level='L2', owner='合成负责人', reason='抽核完成', approvedDigest='x')

        diff = blueprint_diff(old_ir, new_ir)
        self.assertFalse(diff['hasRegression'], diff['regressions'])
        kinds = {item['kind'] for item in diff['progress']}
        self.assertTrue(
            {'plan-realized', 'drift-removed', 'unhandled-gap-closed', 'risk-eliminated', 'entangled-cleared', 'governance-upgraded'} <= kinds,
            kinds,
        )

    def test_blueprint_diff_detects_regressions_and_sets_red_gate(self):
        m, _ = load_example('community')
        base = build_ir(m)
        decisions = [decision_for(base, 'posts', 'L2', '合成负责人', '批准微创抽核')]
        old_ir = build_ir(m, decisions=decisions)
        new_ir = copy.deepcopy(old_ir)

        # 1) 原 VERIFIED 迁移退化为 DRIFT
        post_sm = next(sm for sm in new_ir['stateMachines'] if sm['id'] == 'post-lifecycle')
        for t in post_sm['transitions']:
            if t['id'] == 'p-approve':
                t['diagnosticStatus'] = 'DRIFT'
        # 2) 引入新的 UNHANDLED_GAP
        for row in post_sm['matrix']:
            if row['stateId'] == 'draft':
                for cell in row['cells']:
                    if cell['eventId'] == 'submit':
                        cell['result'] = 'UNHANDLED_GAP'
        # 3) 引入新的死锁状态
        post_sm['verification']['deadlocks'].append(dict(stateId='scheduled', reason='无出边'))
        # 4) 治理决策因漂移变为 needs-review
        posts_gov = next(g for g in new_ir['governance']['modules'] if g['moduleId'] == 'posts')
        posts_gov['decision']['status'] = 'needs-review'
        posts_gov['decision']['level'] = None

        diff = blueprint_diff(old_ir, new_ir)
        self.assertTrue(diff['hasRegression'])
        reg_kinds = {r['kind'] for r in diff['regressions']}
        self.assertTrue({'verified-degraded', 'new-unhandled-gap', 'new-deadlock', 'governance-degraded'} <= reg_kinds, reg_kinds)


if __name__ == '__main__':
    unittest.main()
