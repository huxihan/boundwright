import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import ModelError, ref, current  # noqa: E402
from model_changes import revise  # noqa: E402
from statechart_checker import build_ir  # noqa: E402
from governance_planner import (SMELL_TO_PATTERN, check_item, decision_for, make_item, plan)  # noqa: E402

EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'


def load(name):
    return (json.loads((EXAMPLES / f'{name}.json').read_text()), json.loads((EXAMPLES / f'{name}-tasks.json').read_text()))


def items_by_source(ir):
    return {i['source']['ref']: i for i in ir['governance']['items']}


class PrescriptionTests(unittest.TestCase):
    def setUp(self):
        self.model, self.tasks = load('community')
        self.ir = build_ir(self.model)

    def test_flags_and_hooks_map_to_state_kernel_and_seam(self):
        items = items_by_source(self.ir)
        flags, hooks = items['im-flags'], items['im-hooks']
        self.assertEqual('state-pattern-kernel', flags['pattern'])
        self.assertEqual('functional-core-imperative-shell', hooks['pattern'])
        for item in (flags, hooks):
            self.assertEqual(['app/im/useConnection.ts'], item['targetScope']['paths'])
            self.assertTrue(item['evidenceRefs'])
            self.assertTrue(item['pavedRoad'])
            self.assertEqual('no-increase', item['ratchetPolicy']['rule'])
            self.assertEqual([], check_item(item))

    def test_cross_aggregate_and_branch_sprawl_scoped_to_module(self):
        items = items_by_source(self.ir)
        self.assertEqual('bounded-context-write-gate', items['diet-write']['pattern'])
        self.assertEqual('strategy-policy-seam', items['diet-branches']['pattern'])
        self.assertEqual(['diet'], items['diet-branches']['targetScope']['moduleIds'])
        self.assertIn('server/diet/adapter.py', items['diet-write']['targetScope']['paths'])
        self.assertEqual(dict(SMELL_TO_PATTERN), self.ir['governance']['smellToPattern'])

    def test_drift_entangled_and_reverse_dependency_items(self):
        items = items_by_source(self.ir)
        legacy = items['post-lifecycle#p-legacy']
        self.assertEqual('state-pattern-kernel', legacy['pattern'])
        self.assertIn('server/services/legacy_service.py', legacy['levels']['L1']['sprout']['forbidInlineInto'])
        self.assertIn('legacy-service', items)
        self.assertIn('db-middleware#reverse-0', items)

    def test_no_evidence_no_dogma(self):
        model, _ = load('snapshot-protocol')
        model['architectureSmells'] = []
        module = model['modules'][0]
        module['smellReview']['io-entangled-decision'] = dict(status='not-analyzed', reason='未排查', refs=[])
        for review in model['semanticReviews']:
            review['bindings'] = [b for b in review['bindings'] if b['ref'] != 'commit-decision-io@1']
        model['semanticReviews'] = []
        ir = build_ir(model)
        self.assertEqual([], ir['governance']['items'])
        self.assertEqual('L0', ir['governance']['modules'][0]['recommendedLevel'])
        bare = make_item('smell', 'x', problem='教条', module_ids=['snapshot'], paths=['a.py'], evidence=[],
                         locations=[dict(path='a.py', symbol='')], smell='implicit-state-flags')
        self.assertTrue(any('缺少本仓证据' in e for e in check_item(bare)))
        bad = copy.deepcopy(bare)
        bad['evidenceRefs'] = ['x']
        bad['pattern'] = 'strategy-policy-seam'
        self.assertTrue(any('映射不符' in e for e in check_item(bad)))
        bad['pattern'] = 'state-pattern-kernel'
        del bad['levels']['L1']['sprout']
        self.assertTrue(any('旁路生芽' in e for e in check_item(bad)))

    def test_l1_sprout_constraint_present_in_every_item(self):
        for item in self.ir['governance']['items']:
            self.assertEqual({'L0', 'L1', 'L2', 'L3'}, set(item['levels']))
            self.assertIn('Sprout', item['levels']['L1']['sprout']['rule'])
            self.assertEqual('deferred', item['levels']['L0']['status'])
            self.assertEqual([], item['levels']['L0']['gates'])


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.model, self.tasks = load('community')
        self.ir = build_ir(self.model)

    def test_owner_chooses_l2_and_l0(self):
        decisions = [decision_for(self.ir, 'posts', 'L2', '合成负责人', '核心老模块微创抽核'),
                     decision_for(self.ir, 'diet', 'L0', '合成负责人', '边缘历史模块暂缓')]
        ir = build_ir(self.model, decisions=decisions)
        modules = {m['moduleId']: m for m in ir['governance']['modules']}
        posts, diet, im = modules['posts'], modules['diet'], modules['im']
        self.assertEqual('approved', posts['decision']['status'])
        self.assertEqual('L2', posts['handoff']['level'])
        self.assertTrue(posts['handoff']['seamExtraction'])
        self.assertTrue(posts['handoff']['ratchetBaselines'])
        self.assertTrue(posts['handoff']['allowedNewFileGlobs'])
        self.assertIn('server/posts/**/*kernel*', posts['handoff']['allowedNewFileGlobs'])
        self.assertIn('@prisma/client', posts['handoff']['forbiddenImports'])
        self.assertIn('subprocess', posts['handoff']['forbiddenImports'])
        share_target = next(c for c in posts['handoff']['contractTargets'] if c['boundaryId'] == 'share-handoff')
        self.assertTrue(share_target['required'])
        self.assertEqual(['im'], share_target['peerModuleIds'])
        self.assertEqual(1, posts['handoff']['modelMetrics']['driftTransitions']['baseline'])
        self.assertTrue(posts['handoff']['fileMetrics'])
        self.assertEqual('post-lifecycle', posts['handoff']['matrixTests'][0]['stateMachineId'])
        self.assertEqual('deferred', diet['decision']['status'])
        self.assertEqual([], diet['handoff']['gates'])
        self.assertNotIn('allowedNewFileGlobs', diet['handoff'])
        self.assertTrue(diet['decision']['reason'])
        self.assertEqual('draft', im['decision']['status'])
        self.assertIsNone(im['handoff'])

    def test_stale_decision_needs_review(self):
        decisions = [decision_for(self.ir, 'posts', 'L2', '合成负责人', '微创抽核')]
        sm = next(s for s in self.model['stateMachines'] if s['id'] == 'post-lifecycle')
        changed = copy.deepcopy(sm['transitions'])
        changed.append(dict(copy.deepcopy(next(t for t in changed if t['id'] == 'p-legacy')), id='p-legacy-2', eventId='archive', fromStateId='reviewing'))
        model, _ = revise(self.model, self.tasks, 'post-lifecycle@1', {'transitions': changed}, '新增旁路')
        ir = build_ir(model, decisions=decisions)
        posts = next(m for m in ir['governance']['modules'] if m['moduleId'] == 'posts')
        self.assertEqual('needs-review', posts['decision']['status'])
        self.assertEqual('L2', posts['decision']['previousLevel'])
        self.assertIsNone(posts['handoff'])

    def test_l1_handoff_requires_sprout_and_forbids_inline(self):
        ir = build_ir(self.model, decisions=[decision_for(self.ir, 'im', 'L1', '合成负责人', '零重构')])
        im = next(m for m in ir['governance']['modules'] if m['moduleId'] == 'im')
        self.assertEqual(['ratchet-no-increase', 'sprout-only-new-logic'], im['handoff']['gates'])
        self.assertIn('server/services/legacy_service.py', im['handoff']['sprout']['forbidInlineInto'])

    def test_invalid_decisions_rejected(self):
        good = decision_for(self.ir, 'posts', 'L2', 'o', 'r')
        for bad in (dict(good, level='L4'), dict(good, owner=''), dict(good, moduleId='ghost')):
            with self.assertRaises(ModelError):
                build_ir(self.model, decisions=[bad])
        with self.assertRaises(ModelError):
            build_ir(self.model, decisions=[good, good])


if __name__ == '__main__':
    unittest.main()
