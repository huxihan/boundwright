import copy
import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import ModelError, ref, current  # noqa: E402
from knowledge_views import projection  # noqa: E402
from model_authoring import state, transition  # noqa: E402
from statechart_checker import check, build_ir, analyze_machine  # noqa: E402

EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'


def load(name):
    return json.loads((EXAMPLES / f'{name}.json').read_text())


def project(model):
    refs = sorted(ref(o) for g in ('modules', 'relations', 'stateMachines', 'architectureSmells') for o in current(model[g]))
    return projection(model, refs)


def machine(result, sid):
    return next(s for s in result['stateMachines'] if s['id'] == sid)


def edge(sm, tid):
    return next(t for t in sm['transitions'] if t['id'] == tid)


def cell(sm, sid, event):
    row = next(r for r in sm['matrix'] if r['stateId'] == sid)
    return next(c for c in row['cells'] if c['eventId'] == event)


class FourStateTests(unittest.TestCase):
    def setUp(self):
        self.community = load('community')
        self.result = check(project(self.community))

    def test_bypass_path_is_drift_and_normal_path_kept(self):
        sm = machine(self.result, 'post-lifecycle')
        self.assertEqual('VERIFIED', edge(sm, 'p-approve')['diagnosticStatus'])
        legacy = edge(sm, 'p-legacy')
        self.assertEqual('DRIFT', legacy['diagnosticStatus'])
        self.assertTrue(legacy['evidenceRefs'])
        self.assertTrue(edge(sm, 'p-approve')['evidenceRefs'])
        self.assertEqual('PLAN', edge(sm, 'p-schedule')['diagnosticStatus'])

    def test_new_project_design_only_is_all_plan(self):
        proj = project(self.community)
        for c in proj['claims']:
            c['kind'] = 'design-intent'
            c['implementation'] = dict(c['implementation'], value=None, sourceRefs=[], reason='新项目尚未实现')
        for sm in proj['stateMachines']:
            for t in sm['transitions']:
                t['conformance'] = dict(status='conforms', reason='', claimRefs=[])
                t['codeUnitRefs'] = []
        result = check(proj)
        statuses = {t['diagnosticStatus'] for sm in result['stateMachines'] for t in sm['transitions'] if not t['entry']}
        self.assertEqual({'PLAN', 'GAP'}, statuses)
        self.assertEqual('PLAN', edge(machine(result, 'post-lifecycle'), 'p-legacy')['diagnosticStatus'])
        self.assertNotIn('VERIFIED', statuses)
        self.assertNotIn('DRIFT', statuses)

    def test_unknown_branch_points_to_gap_node_with_question(self):
        sm = machine(check(project(load('snapshot-protocol'))), 'commit-protocol')
        failed = edge(sm, 't-cleanup-failed')
        self.assertEqual('GAP', failed['diagnosticStatus'])
        self.assertEqual('gap:t-cleanup-failed', failed['target'])
        self.assertTrue(failed['questions'])
        self.assertNotIn('rolled-back', failed['target'])

    def test_unconfirmed_observation_is_not_upgraded(self):
        proj = project(self.community)
        next(c for c in proj['claims'] if c['id'] == 'c-im-flow')['review'] = dict(status='proposed', sourceRefs=[])
        sm = machine(check(proj), 'connection-lifecycle')
        self.assertEqual('GAP', edge(sm, 'i-connect')['diagnosticStatus'])

    def test_boundaries_shared_infra_and_entangled_are_drift(self):
        b = {x['id']: x for x in self.result['boundaries']}
        self.assertEqual('VERIFIED', b['share-handoff']['diagnosticStatus'])
        self.assertEqual('DRIFT', b['diet-writes-post']['diagnosticStatus'])
        self.assertEqual('DRIFT', b['legacy-service']['diagnosticStatus'])
        self.assertEqual('DRIFT', b['db-middleware#reverse-0']['diagnosticStatus'])
        self.assertFalse(b['diet-tag-handoff']['aligned'])


class MatrixTests(unittest.TestCase):
    def test_inherited_rollback_is_not_unhandled(self):
        sm = machine(check(project(load('snapshot-protocol'))), 'commit-protocol')
        for child in ('writing', 'verifying', 'sealing'):
            c = cell(sm, child, 'stage-error')
            self.assertEqual('TRANSITION', c['result'])
            self.assertEqual('building', c['inheritedFrom'])
            self.assertEqual(['rollback'], c['targets'])
            self.assertEqual('FORBIDDEN', cell(sm, child, 'concurrent-submit')['result'])
        self.assertEqual('NOT_APPLICABLE', cell(sm, 'precheck', 'stage-error')['result'])
        self.assertEqual('UNHANDLED_GAP', cell(sm, 'publishing', 'concurrent-submit')['result'])
        self.assertEqual(['GAP'], cell(sm, 'rollback', 'cleanup-failed')['targets'])

    def test_resubmit_while_processing_is_unhandled_gap(self):
        sm = machine(check(project(load('community'))), 'post-lifecycle')
        self.assertEqual('UNHANDLED_GAP', cell(sm, 'reviewing', 'submit')['result'])
        self.assertFalse(sm['structurallyClean'])

    def test_nondeterministic_duplicates_reported(self):
        model = load('community')
        sm = next(s for s in model['stateMachines'] if s['id'] == 'connection-lifecycle')
        sm['transitions'].append(transition('dup', 'connecting', 'disconnected', 'handshake-ok', ['c-im-flow@1']))
        proj = project_unchecked(model)
        result = machine(check(proj), 'connection-lifecycle')
        self.assertEqual(1, len(result['nondeterminism']))
        self.assertEqual(['dup', 'i-ok'], result['nondeterminism'][0]['transitionIds'])


def project_unchecked(model):
    """测试变异体可能故意违反模型约束；直接从原始对象构造投影以检验检验器本身。"""
    proj = project(load('community'))
    proj['stateMachines'] = [copy.deepcopy(s) for s in current(model['stateMachines'])]
    return proj


class ExplorationTests(unittest.TestCase):
    def test_shortest_counterexample_for_guard_bypass(self):
        sm = machine(check(project(load('community'))), 'post-lifecycle')
        violations = sm['verification']['violations']
        self.assertEqual(1, len(violations))
        v = violations[0]
        self.assertEqual('inv-review-before-publish', v['invariantId'])
        self.assertEqual(['legacy-publish'], v['events'])
        self.assertEqual(['p-enter', 'p-legacy'], v['transitionIds'])
        self.assertEqual(['review-rule@1'], v['missingGuardRefs'])

    def test_deadlock_and_self_loop_and_unreachable(self):
        model = load('community')
        sm = copy.deepcopy(next(s for s in model['stateMachines'] if s['id'] == 'connection-lifecycle'))
        sm['transitions'] = [t for t in sm['transitions'] if t['id'] != 'i-exhausted']
        for t in sm['transitions']:
            if t['id'] == 'i-retry':
                t['toStateId'] = 'reconnecting'
        sm['states'].append(state('orphan', '孤立', claim_refs=['c-im-flow@1']))
        proj = project(model)
        claims = {ref(c): c for c in proj['claims']}
        result = analyze_machine(sm, claims, proj['codeOwnership'], proj['questions'])
        self.assertEqual(['reconnecting'], [d['stateId'] for d in result['verification']['deadlocks']])
        self.assertIn('orphan', result['verification']['unreachable'])
        self.assertFalse(result['structurallyClean'])

    def test_gap_limits_are_reported_not_full_proof(self):
        sm = machine(check(project(load('snapshot-protocol'))), 'commit-protocol')
        verification = sm['verification']
        self.assertFalse(verification['complete'])
        self.assertIn('不构成全状态空间完备证明', verification['statement'])
        self.assertTrue(any('t-cleanup-failed' in limit for limit in verification['limits']))
        self.assertEqual([], verification['violations'])

    def test_unreachable_state_invariant(self):
        model = load('community')
        sm = copy.deepcopy(next(s for s in model['stateMachines'] if s['id'] == 'post-lifecycle'))
        sm['invariants'] = [dict(id='never-archived', kind='unreachable-state', targetStateId='archived', requiredGuardRefs=[], claimRefs=['c-post-flow@1'])]
        proj = project(model)
        result = analyze_machine(sm, {ref(c): c for c in proj['claims']}, proj['codeOwnership'], proj['questions'])
        trace = result['verification']['violations'][0]
        # 实际可达图包含 DRIFT 边，最短反例经旧接口直发
        self.assertEqual(['legacy-publish', 'archive'], trace['events'])


class IrTests(unittest.TestCase):
    def test_deterministic_fast_and_bound_to_model(self):
        model = load('community')
        start = time.perf_counter()
        first = build_ir(model)
        elapsed = time.perf_counter() - start
        self.assertEqual(first, build_ir(model))
        self.assertLess(elapsed, 5)
        self.assertEqual(model['modelId'], first['model']['modelId'])
        self.assertEqual(64, len(first['model']['digest']))
        posts = next(m for m in first['modules'] if m['id'] == 'posts')
        self.assertEqual(1, posts['risk']['counterexamples'])

    def test_rejects_other_contract(self):
        model = load('community')
        model['contractVersion'] = '2.0'
        with self.assertRaisesRegex(ModelError, '不支持的契约版本'):
            build_ir(model)
        proj = project(load('community'))
        proj['contractVersion'] = '2.0'
        with self.assertRaisesRegex(ModelError, '3.0'):
            check(proj)

    def test_unready_modules_keep_only_l0(self):
        ir = build_ir(load('community'), module_ids=['im'])
        self.assertEqual(['connection-lifecycle'], [s['id'] for s in ir['stateMachines']])
        self.assertFalse(next(m for m in ir['modules'] if m['id'] == 'posts')['ready'])


if __name__ == '__main__':
    unittest.main()
