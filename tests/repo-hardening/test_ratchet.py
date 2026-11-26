import copy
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
from hardening_store import HardeningError, build_plan  # noqa: E402
from hardening_gates import check_ratchet, tighten_ratchet  # noqa: E402
from test_store_and_precheck import make_synthetic_workspace  # noqa: E402

UM_EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'


class DualGranularityRatchetTests(unittest.TestCase):
    def setUp(self):
        self.model = json.loads((UM_EXAMPLES / 'community.json').read_text(encoding='utf-8'))

    def test_blocks_increase_and_monotonically_tightens_preventing_backslide(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.model)

            # 在 posts 模块初始存在 2 条 DRIFT 迁移，文件存在 2 个控制流分支
            (ws / 'server/posts/service.py').write_text(
                'def submit_post(post, legacy=False, force=False):\n'
                '    if legacy:\n'
                '        return "published"\n'
                '    if force:\n'
                '        return "published"\n'
                '    return "reviewing"\n',
                encoding='utf-8',
            )
            # 同步更新调查材料中 service.py 哈希
            import hashlib
            svc_sha = hashlib.sha256((ws / 'server/posts/service.py').read_bytes()).hexdigest()
            for m in bundle['materials']:
                if m['path'] == 'server/posts/service.py':
                    m['reads'][-1]['digest'] = svc_sha

            model_two_drifts = copy.deepcopy(self.model)
            sm = next(s for s in model_two_drifts['stateMachines'] if s['id'] == 'post-lifecycle')
            sm['transitions'].append(dict(
                copy.deepcopy(next(t for t in sm['transitions'] if t['id'] == 'p-legacy')),
                id='p-legacy-2',
                fromStateId='reviewing',
                eventId='archive',
            ))
            model_two_drifts['semanticReviews'] = []

            draft_ir = build_ir(model_two_drifts, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L1', '负责人', '零重构'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '暂缓'),
            ]
            ir_two = build_ir(model_two_drifts, module_ids=['posts', 'im'], decisions=decisions)
            files = build_plan(ir_two, bundle, workspace_root=ws)
            manifest = json.loads(files['hardening-manifest.json'])
            ratchet = json.loads(files['ratchet-baseline.json'])

            self.assertEqual(2, ratchet['modules']['posts']['modelMetrics']['driftTransitions']['baseline'])
            self.assertEqual(2, ratchet['modules']['posts']['fileMetrics']['server/posts/service.py']['baseline']['branchPoints'])

            # 1) 基线持平时通过
            ok = check_ratchet(manifest, ratchet, ws, current_ir=ir_two)
            self.assertTrue(ok['passed'], ok['regressions'])
            self.assertEqual([], ok['tightenable'])

            # 2) 文件新增重依赖导入或分支膨胀时，文件级棘轮立即阻断，且拒绝 tighten
            (ws / 'server/posts/service.py').write_text(
                'import subprocess\n'
                'def submit_post(post, legacy=False, force=False):\n'
                '    if legacy:\n'
                '        return "published"\n'
                '    if force:\n'
                '        return "published"\n'
                '    return "reviewing"\n',
                encoding='utf-8',
            )
            reg = check_ratchet(manifest, ratchet, ws, current_ir=ir_two)
            self.assertFalse(reg['passed'])
            self.assertEqual('file', reg['regressions'][0]['granularity'])
            self.assertEqual('heavyImports', reg['regressions'][0]['metric'])
            with self.assertRaisesRegex(HardeningError, '严禁放宽基线'):
                tighten_ratchet(manifest, ratchet, ws, current_ir=ir_two)

            # 3) 修复 1 条历史 DRIFT 迁移（2 -> 1）并精简文件分支（2 -> 1）后执行单向收紧
            (ws / 'server/posts/service.py').write_text(
                'def submit_post(post, legacy=False):\n'
                '    if legacy:\n'
                '        return "published"\n'
                '    return "reviewing"\n',
                encoding='utf-8',
            )
            model_one_drift = copy.deepcopy(self.model)
            model_one_drift['semanticReviews'] = []
            draft_ir_one = build_ir(model_one_drift, module_ids=['posts', 'im'])
            decisions_one = [
                decision_for(draft_ir_one, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir_one, 'im', 'L1', '负责人', '零重构'),
                decision_for(draft_ir_one, 'diet', 'L0', '负责人', '暂缓'),
            ]
            ir_one = build_ir(model_one_drift, module_ids=['posts', 'im'], decisions=decisions_one)

            tightened, changes = tighten_ratchet(manifest, ratchet, ws, current_ir=ir_one)
            self.assertTrue(changes)
            self.assertEqual(1, tightened['modules']['posts']['modelMetrics']['driftTransitions']['baseline'])
            self.assertEqual(1, tightened['modules']['posts']['fileMetrics']['server/posts/service.py']['baseline']['branchPoints'])

            # 4) 防回潮验证：一旦回退到旧的 2 条 DRIFT 边，立即被收紧后的棘轮拦截
            backslide = check_ratchet(manifest, tightened, ws, current_ir=ir_two)
            self.assertFalse(backslide['passed'])
            self.assertEqual('model', backslide['regressions'][0]['granularity'])
            self.assertEqual('driftTransitions', backslide['regressions'][0]['metric'])
            self.assertEqual(1, backslide['regressions'][0]['baseline'])
            self.assertEqual(2, backslide['regressions'][0]['actual'])


if __name__ == '__main__':
    unittest.main()
