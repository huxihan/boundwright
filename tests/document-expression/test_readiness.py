import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import ModelError, digest, ref, index  # noqa: E402
from model_changes import revise, reanchor_evidence  # noqa: E402
from model_work import start  # noqa: E402
from semantic_review import record  # noqa: E402
from validate_model import REVIEW_CHECKS  # noqa: E402
from expression_readiness import evaluate, verify_readiness, check_config, request_for  # noqa: E402

EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'
CONFIG_PATH = ROOT / 'assets/document-expression/contracts/examples/blueprint-config.json'


def load_example(name='community'):
    return (
        json.loads((EXAMPLES / f'{name}.json').read_text()),
        json.loads((EXAMPLES / f'{name}-tasks.json').read_text()),
    )


def default_config():
    return json.loads(CONFIG_PATH.read_text())


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.m, self.t = load_example('community')

    def test_snapshot_gap_does_not_block_and_records_limitation(self):
        sm_model, _ = load_example('snapshot-protocol')
        ready = evaluate(sm_model, request_for(sm_model, ['snapshot']))
        self.assertEqual('eligible', ready['status'], ready['blockers'])
        self.assertTrue(any('状态机显式缺口' in item for item in ready['limitations']))
        self.assertTrue(any('状态机未知去向' in item for item in ready['limitations']))

    def test_ready_modules_not_blocked_by_unaligned_neighbour(self):
        ready_im = evaluate(self.m, request_for(self.m, ['im']))
        self.assertEqual('eligible', ready_im['status'], ready_im['blockers'])
        self.assertTrue(any('尚未排查' in item for item in ready_im['limitations']))

        ready_diet = evaluate(self.m, request_for(self.m, ['diet']))
        self.assertEqual('blocked', ready_diet['status'])
        self.assertTrue(any('c-diet-handoff-plan@1' in b for b in ready_diet['blockers']))

        why = '饮食标签交接尚待负责人确认，暂不纳入帖子蓝图契约'
        ready_posts = evaluate(
            self.m,
            request_for(self.m, ['posts'], excluded=[('diet-tag-handoff@1', why), ('c-diet-handoff-plan@1', why)]),
        )
        self.assertEqual('eligible', ready_posts['status'], ready_posts['blockers'])

    def test_core_cannot_be_excluded_and_omission_requires_reason(self):
        req = request_for(self.m, ['im'])
        req['includeRefs'] = [r for r in req['includeRefs'] if r != 'c-im-purpose@1']
        req['excluded'] = [dict(ref='c-im-purpose@1', reason='尝试排除核心断言')]
        ready = evaluate(self.m, req)
        self.assertEqual('blocked', ready['status'])
        self.assertTrue(any('核心或所选依赖不能被排除' in b for b in ready['blockers']))

        req2 = request_for(self.m, ['im'])
        req2['includeRefs'] = [r for r in req2['includeRefs'] if r != 'im-hooks@1']
        # 未列入 excluded 时不得静默省略（除非经由模块结构自动纳入；这里验证排除无效引用同样被拦）
        req2['excluded'] = [dict(ref='non-existent@1', reason='不存在')]
        ready2 = evaluate(self.m, req2)
        self.assertEqual('blocked', ready2['status'])

    def test_current_mode_rejects_unimplemented_design_intent(self):
        why = '排除未确认交接'
        req = request_for(
            self.m, ['posts'], mode='current',
            excluded=[('diet-tag-handoff@1', why), ('c-diet-handoff-plan@1', why)],
        )
        ready = evaluate(self.m, req)
        self.assertEqual('blocked', ready['status'])
        self.assertTrue(any('没有当前实现依据' in b for b in ready['blockers']))

    def test_historical_mode_requires_as_of_and_allows_not_revalidated(self):
        m, _ = load_example('snapshot-protocol')
        req = request_for(m, ['snapshot'], mode='historical')
        self.assertEqual('blocked', evaluate(m, req)['status'])
        req['asOf'] = '2026-11-01'
        self.assertEqual('eligible', evaluate(m, req)['status'])

    def test_mechanical_alone_does_not_make_ready(self):
        req = request_for(self.m, ['im'])
        req['semanticReview']['status'] = 'not-run'
        ready = evaluate(self.m, req)
        self.assertEqual('blocked', ready['status'])
        self.assertTrue(any('语义范围核对' in b for b in ready['blockers']))

    def test_revision_invalidates_readiness_while_reanchor_preserves_confirmation(self):
        sm_model, sm_tasks = load_example('snapshot-protocol')
        ready = evaluate(sm_model, request_for(sm_model, ['snapshot']))
        self.assertEqual('eligible', ready['status'])

        revised, _ = revise(sm_model, sm_tasks, 'c-verify@1', dict(statement='改为抽样核对即可发布'), '修改发布规则')
        with self.assertRaisesRegex(ModelError, 'outdated'):
            verify_readiness(revised, ready)
        after = evaluate(revised, request_for(revised, ['snapshot']))
        self.assertEqual('blocked', after['status'])
        self.assertTrue(any('断言尚未对齐' in b or '尚待复核' in b for b in after['blockers']))

        claim = next(c for c in sm_model['claims'] if c['id'] == 'c-verify')
        reanchored, _ = reanchor_evidence(
            sm_model, sm_tasks, 'c-verify@1',
            dict(implementation=dict(claim['implementation'], date='2026-11-24T08:00:00+08:00')),
            '代码行号重锚定',
        )
        # 纯实现重构重锚定不破坏既有业务确认与语义覆盖，直接重新评估新摘要即保持 eligible
        self.assertEqual('eligible', evaluate(reanchored, request_for(reanchored, ['snapshot']))['status'])

    def test_pending_partition_blocks_expression(self):
        base = ROOT / 'assets/system-understanding/contracts/examples/minimal.json'
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'work.json'
            p.write_bytes(base.read_bytes())
            m, _ = start(p, 'pending-model')
            req = dict(
                moduleIds=['orders'], scope='草案范围', mode='design', asOf='',
                includeRefs=[], excluded=[], unresolved=[],
                semanticReview=dict(status='passed', modelDigest=digest(m), source='test', reason='test'),
            )
            ready = evaluate(m, req)
            self.assertEqual('blocked', ready['status'])
            self.assertTrue(any('业务划分尚未确定' in b for b in ready['blockers']))

    def test_single_track_config_validation(self):
        cfg = default_config()
        self.assertEqual([], check_config(cfg, self.m))
        old_cfg = dict(cfg, contractVersion='2.0')
        self.assertTrue(any('3.0' in e for e in check_config(old_cfg, self.m)))
        bad_group = dict(cfg, groups=[dict(label='不存在模块组', moduleIds=['ghost'])])
        self.assertTrue(any('已有模块' in e for e in check_config(bad_group, self.m)))


if __name__ == '__main__':
    unittest.main()
