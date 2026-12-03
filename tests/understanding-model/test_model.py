import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import ModelError, digest, ref, current, closure, affected, reanchor_successors
from validate_model import validate, REVIEW_CHECKS
from model_work import start, receive, claim_from_entry, contribute, handoff_draft, feedback
from model_authoring import element, relation, gap, state_machine, state, transition, smell, conformance, rationale
from model_changes import revise, reanchor_evidence, resolve_impact
from semantic_review import record, applicable, covered

EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'


def example(name='snapshot-protocol'):
    return (json.loads((EXAMPLES / f'{name}.json').read_text()),
            json.loads((EXAMPLES / f'{name}-tasks.json').read_text()))


class Base(unittest.TestCase):
    name = 'snapshot-protocol'

    def setUp(self):
        self.m, self.t = example(self.name)

    def obj(self, oid):
        return next(o for g in ('claims', 'elements', 'relations', 'stateMachines', 'architectureSmells') for o in self.m[g] if o['id'] == oid)

    def sm(self, sid='commit-protocol'):
        return self.obj(sid)

    def reject(self, text, model=None):
        errors = validate(model or self.m, self.t)
        self.assertTrue(any(text in e for e in errors), errors)


class ContractTests(Base):
    def test_examples_valid(self):
        self.assertEqual([], validate(*example('snapshot-protocol')))
        self.assertEqual([], validate(*example('community')))

    def test_legacy_versions_and_fields_rejected(self):
        for version in ('0.9', '2.0', '3.0', None, '3.1'):
            m = copy.deepcopy(self.m)
            m['contractVersion'] = version
            errors = validate(m)
            self.assertEqual(1, len(errors))
            self.assertIn('不支持的契约版本', errors[0])
        for value in (None, [], {}):
            self.assertTrue(validate(value))
        m = copy.deepcopy(self.m)
        m['originModel'] = None
        self.reject('未定义字段', m)
        m = copy.deepcopy(self.m)
        m['elements'][0]['kind'] = 'state'
        self.reject('非法状态或类型', m)

    def test_compound_rollback_and_cleanup_gap(self):
        sm = self.sm()
        rollback = [t for t in sm['transitions'] if t['eventId'] == 'stage-error']
        self.assertIn('building', {t['fromStateId'] for t in rollback})
        self.assertEqual(1, sum(t['fromStateId'] == 'building' and t['eventId'] == 'stage-error' for t in sm['transitions']))
        failed = next(t for t in sm['transitions'] if t['id'] == 't-cleanup-failed')
        self.assertIsNone(failed['toStateId'])
        index = sm['transitions'].index(failed)
        g = next(g for g in sm['gaps'] if g['path'] == f'transitions.{index}.toStateId')
        self.assertEqual('unknown', g['status'])
        self.assertTrue(g['questionRefs'])
        self.assertFalse(any(s['kind'] == 'terminal' and 'reclaim' in s['id'] for s in sm['states']))

    def test_unknown_target_without_gap_rejected(self):
        sm = self.sm()
        sm['gaps'] = []
        self.reject('空语义项缺少 gap')

    def test_forbidden_transition_contract(self):
        sm = self.sm()
        forbidden = next(t for t in sm['transitions'] if t['id'] == 't-no-reuse')
        self.assertEqual('forbidden', forbidden['kind'])
        forbidden['toStateId'] = 'building'
        self.reject('forbidden 禁止跃迁的目标必须为 null')
        forbidden['toStateId'] = None
        forbidden['claimRefs'] = []
        self.reject('forbidden 必须绑定拒绝规则')

    def test_pure_computation_does_not_get_state_machine(self):
        with self.assertRaisesRegex(ModelError, '纯计算'):
            state_machine('calorie', 'calculation', '热量换算', ['snapshot'], ['c-flow@1'])
        m, _ = example('community')
        diet = next(x for x in m['modules'] if x['id'] == 'diet')
        self.assertEqual('not-applicable', diet['coverage']['stateMachines']['status'])
        self.assertFalse([s for s in m['stateMachines'] if 'diet' in s['moduleIds']])
        self.sm()['kind'] = 'calculation'
        self.reject('非法状态或类型')

    def test_structural_state_rules(self):
        cases = [
            (lambda sm: sm['states'].append(state('start2', '另一个开始', 'initial')), '顶层必须恰有一个初始伪态'),
            (lambda sm: [sm['states'].remove(s) for s in list(sm['states']) if s['id'] == 'b-start'], '复合状态（或其每个分区）必须恰有一个初始伪态'),
            (lambda sm: sm['transitions'][1].update(eventId='undeclared'), '迁移必须由已声明事件触发'),
            (lambda sm: sm['transitions'].append(transition('x', 'published', 'precheck', 'stage-error', ['c-flow@1'])), '终态不能有离开迁移'),
            (lambda sm: sm['states'][1].update(parentStateId='precheck'), '父状态必须是已声明的复合状态'),
            (lambda sm: sm['transitions'][1].update(toStateId='b-start'), '不能直接迁入初始伪态'),
            (lambda sm: sm['transitions'][1].update(codeUnitRefs=['missing-unit']), '代码单元引用不存在'),
        ]
        for mutate, text in cases:
            with self.subTest(text=text):
                m = copy.deepcopy(self.m)
                mutate(next(s for s in m['stateMachines'] if s['id'] == 'commit-protocol'))
                self.reject(text, m)

    def test_drift_requires_observed_implementation(self):
        m, t = example('community')
        legacy = next(x for x in next(s for s in m['stateMachines'] if s['id'] == 'post-lifecycle')['transitions'] if x['id'] == 'p-legacy')
        self.assertEqual('conflicts-intent', legacy['conformance']['status'])
        legacy['claimRefs'] = ['c-scheduled@1']
        errors = validate(m, t)
        self.assertTrue(any('漂移判定需要实现观察证据' in e for e in errors), errors)
        legacy['claimRefs'] = ['c-legacy-publish@1']
        legacy['conformance']['claimRefs'] = []
        self.assertTrue(any('引用被违背的意图断言' in e for e in validate(m, t)))

    def test_state_change_refs_point_to_state_machine_transitions(self):
        scene = self.obj('commit-scene')
        self.assertEqual(['commit-protocol@1#t-publish'], scene['details']['steps'][0]['stateChangeRefs'])
        self.assertIn('commit-protocol@1', closure(self.m, ['commit-scene@1']))
        scene['details']['steps'][0]['stateChangeRefs'] = ['commit-protocol@1#missing']
        self.reject('须引用状态机迁移')


class OwnershipAndSmellTests(Base):
    name = 'community'

    def test_entangled_file_keeps_both_modules(self):
        unit = self.m['codeOwnership']['entangledDrift'][0]
        self.assertEqual({'posts', 'im'}, set(unit['moduleIds']))
        unit['moduleIds'] = ['posts']
        self.reject('entangledDrift 必须关联至少两个业务模块')

    def test_same_path_cannot_be_clean_owned_by_two_buckets(self):
        own = self.m['codeOwnership']
        own['owned'][0]['paths'].append('server/services/legacy_service.py')
        self.reject('不能同时归入多个桶或模块')

    def test_shared_infra_reverse_dependency_recorded(self):
        infra = self.m['codeOwnership']['sharedInfra'][0]
        self.assertEqual('posts', infra['reverseDependencies'][0]['moduleId'])
        infra['reverseDependencies'][0]['moduleId'] = 'nowhere'
        self.reject('反向依赖指向不存在的模块')

    def test_four_smells_and_not_analyzed_review(self):
        kinds = {s['kind'] for s in self.m['architectureSmells']}
        self.assertEqual({'implicit-state-flags', 'io-entangled-decision', 'variation-branch-sprawl', 'cross-aggregate-mutation'}, kinds)
        im = next(x for x in self.m['modules'] if x['id'] == 'im')
        self.assertEqual('found', im['smellReview']['implicit-state-flags']['status'])
        self.assertEqual('not-analyzed', im['smellReview']['variation-branch-sprawl']['status'])

    def test_smell_requires_code_location_and_consistent_review(self):
        m = copy.deepcopy(self.m)
        m['architectureSmells'][0]['locations'] = []
        self.reject('病灶必须有本仓代码定位', m)
        m = copy.deepcopy(self.m)
        next(x for x in m['modules'] if x['id'] == 'im')['smellReview']['implicit-state-flags'] = dict(status='not-found', reason='看起来整洁', refs=['c-posts-scan@1'])
        self.reject('已记录同类病灶，排查结论只能为 found', m)
        m = copy.deepcopy(self.m)
        next(x for x in m['modules'] if x['id'] == 'im')['smellReview']['variation-branch-sprawl'] = dict(status='not-found', reason='目录整洁', refs=[])
        self.reject('未发现病灶也需排查依据', m)

    def test_contribution_merges_ownership_without_overwrite(self):
        m, t = self.m, self.t
        task = next(x for x in t['tasks'] if x['moduleId'] == 'im')
        inv = m['codeOwnership']['owned'][0]['sourceRefs']
        unit = dict(id='im-store', moduleId='im', paths=['app/im/store.ts'], symbols=[], sourceRefs=inv)
        m2, t2 = contribute(m, t, task['id'], {'codeOwnership': {'owned': [unit]}}, digest(m))
        self.assertIn('im-store', {u['id'] for u in m2['codeOwnership']['owned']})
        changed = dict(unit, paths=['app/im/other.ts'])
        m3, t3 = contribute(m2, t2, task['id'], {'codeOwnership': {'owned': [changed]}}, digest(m2))
        self.assertEqual(['app/im/store.ts'], next(u for u in m3['codeOwnership']['owned'] if u['id'] == 'im-store')['paths'])
        self.assertEqual('blocked', next(x for x in t3['tasks'] if x['moduleId'] == 'im')['status'])


class ChangeTests(Base):
    name = 'community'

    def test_reanchor_keeps_confirmation_for_pure_refactor(self):
        sm = next(s for s in self.m['stateMachines'] if s['id'] == 'post-lifecycle')
        moved = copy.deepcopy(sm['transitions'])
        for t in moved:
            if t['id'] == 'p-approve':
                t['codeUnitRefs'] = ['posts-kernel']
        inv = self.m['codeOwnership']['owned'][0]['sourceRefs']
        kernel = dict(id='posts-kernel', moduleId='posts', paths=['server/posts/state_kernel.py'], symbols=['transition'], sourceRefs=inv)
        m, t = reanchor_evidence(self.m, self.t, 'post-lifecycle@1', {'transitions': moved}, '审核迁移拆入纯状态函数文件',
                                 ownership={'owned': [kernel]})
        self.assertEqual([], validate(m, t))
        self.assertIn('post-lifecycle@2', {ref(s) for s in current(m['stateMachines'])})
        self.assertEqual('confirmed', next(c for c in m['claims'] if c['id'] == 'c-review-rule')['review']['status'])
        self.assertEqual({'post-lifecycle@1': 'post-lifecycle@2'}, reanchor_successors(m))
        self.assertFalse([i for i in m['impacts'] if 'post-lifecycle@2' in i['refs']])
        self.assertEqual('reanchor-', m['reanchors'][0]['id'][:9])

    def test_reanchor_rejects_guard_or_statement_change(self):
        sm = next(s for s in self.m['stateMachines'] if s['id'] == 'post-lifecycle')
        changed = copy.deepcopy(sm['transitions'])
        changed[2]['guardRefs'] = []
        changed[2]['codeUnitRefs'] = ['posts-core', 'legacy-service']
        with self.assertRaisesRegex(ModelError, '须走标准语义修订'):
            reanchor_evidence(self.m, self.t, 'post-lifecycle@1', {'transitions': changed}, '顺便改守卫')
        with self.assertRaisesRegex(ModelError, '须走标准语义修订'):
            reanchor_evidence(self.m, self.t, 'c-review-rule@1', {'statement': '审核可选'}, '改正文')

    def test_claim_evidence_reanchor_preserves_confirmation(self):
        claim = next(c for c in self.m['claims'] if c['id'] == 'c-review-rule')
        impl = dict(claim['implementation'], date='2026-11-24T00:00:00+08:00')
        m, t = reanchor_evidence(self.m, self.t, 'c-review-rule@1', {'implementation': impl}, '行号偏移后重新核查')
        self.assertEqual('confirmed', next(c for c in m['claims'] if ref(c) == 'c-review-rule@2')['review']['status'])
        self.assertEqual([], validate(m, t))
        forged = copy.deepcopy(m)
        forged['reanchors'][0]['beforeRef'] = 'c-legacy-publish@1'
        self.assertTrue(validate(forged, t))

    def test_semantic_revision_resets_review_and_marks_impacts(self):
        m, t = revise(self.m, self.t, 'c-review-rule@1', {'statement': '审核改为可选'}, '负责人调整审核规则')
        new = next(c for c in m['claims'] if ref(c) == 'c-review-rule@2')
        self.assertEqual('proposed', new['review']['status'])
        impact = m['impacts'][-1]
        self.assertIn('post-lifecycle@1', impact['refs'])
        self.assertEqual('review', impact['status'])
        self.assertEqual({}, reanchor_successors(m))
        self.assertFalse(applicable(m, m['semanticReviews'][0]))
        with self.assertRaisesRegex(ModelError, '确认断言'):
            resolve_impact(m, t, impact['id'], ['c-review-rule@2'])

    def test_state_machine_revision_marks_review(self):
        sm = next(s for s in self.m['stateMachines'] if s['id'] == 'post-lifecycle')
        changed = copy.deepcopy(sm['transitions'])
        changed[2]['toStateId'] = 'draft'
        m, t = revise(self.m, self.t, 'post-lifecycle@1', {'transitions': changed}, '审核结果改为退回草稿')
        self.assertEqual([], validate(m, t))
        self.assertIn('post-lifecycle@2', m['impacts'][-1]['refs'])
        self.assertEqual('in-progress', next(x for x in t['tasks'] if x['moduleId'] == 'posts')['status'])

    def test_affected_follows_state_machine_dependencies(self):
        impacted = affected(self.m, ['c-review-rule@1'])
        self.assertIn('post-lifecycle@1', impacted)
        self.assertNotIn('connection-lifecycle@1', impacted)


class WorkTests(unittest.TestCase):
    def test_start_receive_idempotent_and_preserve_input(self):
        path = EXAMPLES / 'snapshot-protocol-work.json'
        before = path.read_bytes()
        m, t = start(path, 'fresh')
        self.assertEqual(before, path.read_bytes())
        self.assertEqual('1.0', m['contractVersion'])
        self.assertEqual(1, len(t['tasks']))
        self.assertEqual((m, t), receive(m, t, path))
        module = m['modules'][0]
        self.assertTrue(all(v['status'] == 'not-analyzed' for v in module['smellReview'].values()))
        self.assertIn('stateMachines', module['coverage'])
        c = claim_from_entry(m, m['inputs'][0]['id'], 'verify@1', 'c-verify', kind='observed')
        self.assertEqual('confirmed', c['review']['status'])
        m, t = contribute(m, t, t['tasks'][0]['id'], {'claims': [c]}, digest(m))
        self.assertEqual([], validate(m, t))
        self.assertEqual('1.0', feedback(m, [])['contractVersion'] and m['contractVersion'])

    def test_candidate_partition_handoff_draft_without_fake_tasks(self):
        base = ROOT / 'assets/system-understanding/contracts/examples/minimal.json'
        work = json.loads(base.read_text(encoding='utf-8'))
        src_id = work['sources'][0]['id']
        work['modules'].append(dict(id='payments', name='支付候选', purpose='处理退款交接', boundary='不负责订单状态主判断',
                                    basis='按业务结果拆分', status='candidate', sourceRefs=[src_id], codeMapping=[],
                                    relatedModuleIds=['orders']))
        conn = copy.deepcopy(work['entries'][0])
        conn.update(id='cancel-refund', kind='connection', statement='取消订单后向支付候选发起退款请求，退款完成条件待核实',
                    relatedModuleIds=['payments'], relatedEntryRefs=['cancel@1'])
        plan = copy.deepcopy(work['entries'][0])
        plan.update(id='stage-1-plan', kind='plan', statement='阶段一覆盖订单取消与退款交接基础范围',
                    relatedModuleIds=['payments'], relatedEntryRefs=['cancel-refund@1'])
        work['entries'] += [conn, plan]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'all.json'
            path.write_text(json.dumps(work, ensure_ascii=False), encoding='utf-8')
            m, t = start(path, 'draft-all')
            self.assertEqual('pending', m['partition']['status'])
            self.assertEqual([], t['tasks'])
            iid = m['inputs'][0]['id']
            claims = [claim_from_entry(m, iid, e, 'c-' + e.split('@')[0]) for e in ('cancel@1', 'cancel-refund@1', 'stage-1-plan@1')]
            stage = element('stage-1', 'stage', '阶段一', ['orders', 'payments'], ['c-stage-1-plan@1'],
                            definition_refs=['c-stage-1-plan@1'],
                            details=dict(moduleScopes=[dict(moduleId='orders', scope='订单取消'), dict(moduleId='payments', scope='退款交接候选')],
                                         prerequisiteRefs=[], outcomeRefs=['c-cancel-refund@1'], unknowns=['结算排期待定']))
            handoff = relation('rel-cancel-refund', 'handoff', 'orders@1', 'payments@1', ['orders', 'payments'], ['c-cancel-refund@1'],
                               condition_refs=['c-cancel@1'], result_refs=['c-cancel-refund@1'],
                               roles=[dict(moduleId='orders', role='发起'), dict(moduleId='payments', role='接收（候选）')])
            m, t = handoff_draft(m, t, dict(claims=claims, elements=[stage], relations=[handoff]), digest(m))
            self.assertEqual([], validate(m, t))
            self.assertEqual([], t['tasks'])
            forged = copy.deepcopy(claims[1])
            forged.update(id='c-forged', review=dict(status='confirmed', sourceRefs=[f'{iid}#{src_id}']))
            with self.assertRaisesRegex(ModelError, '候选模块的草案断言不能标记 confirmed'):
                handoff_draft(m, t, dict(claims=[forged]), digest(m))


class ReviewTests(Base):
    def test_review_binding_and_in_place_change(self):
        self.assertTrue(applicable(self.m, self.m['semanticReviews'][0]))
        self.assertIn('commit-protocol@1', covered(self.m))
        m = copy.deepcopy(self.m)
        next(s for s in m['stateMachines'] if s['id'] == 'commit-protocol')['name'] = '改名'
        self.assertTrue(any('摘要改变' in e for e in validate(m)))

    def test_review_does_not_upgrade_claim(self):
        m = copy.deepcopy(self.m)
        m['semanticReviews'] = []
        m = record(m, 'check', ['commit-protocol@1'], executor=dict(kind='author', id='t'), status='passed',
                   checks={k: 'passed' for k in REVIEW_CHECKS}, source_refs=[m['claims'][0]['sourceRefs'][0]], reason='测试')
        self.assertEqual({'confirmed'}, {c['review']['status'] for c in m['claims']})
        bad = copy.deepcopy(m)
        bad['semanticReviews'][0]['checks']['flow'] = 'not-run'
        self.assertTrue(any('未完成' in e for e in validate(bad)))


class RationaleContractTests(Base):
    """设计脉络元素：可加性扩展，旧模型照常通过；引用与过期隔离受校验。"""

    def add_rationale(self, *, conflict=(), stale=(), scope='module', modules=None):
        claim = self.m['claims'][0]
        mids = modules if modules is not None else claim['moduleIds'][:1]
        obj = rationale('rationale-x', scope, 'design', '脉络', mids, [ref(claim)],
                        conflict_refs=conflict, stale_refs=stale)
        self.m['elements'].append(obj)
        return obj

    def doc_claim(self, cid, *, stale=False):
        doc = copy.deepcopy(self.m['claims'][0])
        doc.update(id=cid, version=1, review=dict(status='proposed', sourceRefs=[]), freezeRefs=[])
        if stale:
            doc['validity'] = dict(status='stale', reason='负责人判定文档过期')
        self.m['claims'].append(doc)
        return ref(doc)

    def test_legal_rationale_passes_and_old_examples_unchanged(self):
        self.assertEqual([], validate(*example('snapshot-protocol')))
        self.assertEqual([], validate(*example('community')))
        conflict = self.doc_claim('c-doc-claim')
        stale = self.doc_claim('c-doc-old', stale=True)
        self.add_rationale(conflict=[conflict], stale=[stale])
        self.assertEqual([], validate(self.m, self.t))
        self.assertEqual('1.0', self.m['contractVersion'])

    def test_dangling_rationale_refs_rejected(self):
        self.add_rationale(conflict=['ghost@1'])
        self.reject('悬空引用 ghost@1')

    def test_stale_refs_must_be_marked_stale(self):
        live = self.doc_claim('c-doc-live')
        self.add_rationale(stale=[live])
        self.reject('过期隔离的断言有效性必须为 stale')

    def test_scope_and_overlap_rules(self):
        obj = self.add_rationale()
        obj['details']['conflictClaimRefs'] = list(obj['claimRefs'])
        self.reject('采信、冲突与过期断言不能重叠')
        obj['details']['conflictClaimRefs'] = []
        obj['details']['layer'] = 'implementation'
        self.reject('非法状态或类型')

    def test_authoring_rejects_unknown_layer(self):
        with self.assertRaises(ModelError):
            rationale('r', 'module', 'implementation', '脉络', ['m'], ['c@1'])


class RationaleHandoffTests(unittest.TestCase):
    """模块 2 solution / design 条目经 handoff_draft 派生为 rationale 元素：推测、冲突、已确认与过期隔离。"""

    def draft(self):
        path = ROOT / 'assets/system-understanding/contracts/examples/design-rationale.json'
        m, t = start(path, 'rationale-draft')
        return handoff_draft(m, t, {}, digest(m))

    def element(self, m, eid):
        return next(e for e in current(m['elements']) if e['id'] == eid)

    def claim(self, m, key):
        return next(c for c in m['claims'] if ref(c) == key)

    def test_three_states_are_derived(self):
        m, t = self.draft()
        self.assertEqual([], validate(m, t))
        inferred = self.element(m, 'rationale-orders-design')
        self.assertEqual(('module', 'design'), (inferred['details']['scope'], inferred['details']['layer']))
        c = self.claim(m, inferred['claimRefs'][0])
        self.assertEqual(('inferred', 'proposed'), (c['kind'], c['review']['status']))
        self.assertTrue(c['reason'])

        conflict = self.element(m, 'rationale-orders-solution')
        code = self.claim(m, conflict['claimRefs'][0])
        doc = self.claim(m, conflict['details']['conflictClaimRefs'][0])
        self.assertIsNotNone(code['implementation']['value'])
        self.assertEqual('observed', doc['kind'])
        self.assertIn('轮询', doc['statement'])

        confirmed = self.element(m, 'rationale-project-solution')
        self.assertEqual('project', confirmed['details']['scope'])
        self.assertEqual(['orders'], confirmed['moduleIds'])
        self.assertEqual('confirmed', self.claim(m, confirmed['claimRefs'][0])['review']['status'])

        isolated = self.element(m, 'rationale-project-design')
        stale = self.claim(m, isolated['details']['staleClaimRefs'][0])
        self.assertEqual('stale', stale['validity']['status'])
        self.assertEqual('confirmed', self.claim(m, isolated['claimRefs'][0])['review']['status'])
        self.assertEqual([], isolated['details']['conflictClaimRefs'])

    def test_handoff_is_idempotent_and_versions_changes(self):
        m, t = self.draft()
        again, t2 = handoff_draft(m, t, {}, digest(m))
        self.assertEqual(m['elements'], again['elements'])
        self.assertEqual(m['claims'], again['claims'])
        task = t2['tasks'][0]
        self.assertIn('rationale-orders-design@1', task['modelRefs'])

    def test_owner_confirmation_versions_rationale(self):
        m, t = self.draft()
        path = ROOT / 'assets/system-understanding/contracts/examples/design-rationale.json'
        work = json.loads(path.read_text(encoding='utf-8'))
        work.update(snapshotVersion=2, previousVersion=1)
        e = next(x for x in work['entries'] if x['id'] == 'orders-design')
        e['review'] = dict(status='confirmed', sourceRefs=['owner-confirm'])
        with tempfile.TemporaryDirectory() as tmp:
            p2 = Path(tmp) / 'v2.json'
            p2.write_text(json.dumps(work, ensure_ascii=False), encoding='utf-8')
            m, t = receive(m, t, p2)
            m, t = handoff_draft(m, t, {}, digest(m))
        self.assertEqual([], validate(m, t))
        head = self.element(m, 'rationale-orders-design')
        self.assertEqual(2, head['version'])
        self.assertEqual('confirmed', self.claim(m, head['claimRefs'][0])['review']['status'])
        self.assertTrue(any(r['afterRef'] == 'rationale-orders-design@2' for r in m['revisions']))

    def test_explicit_rationale_wins_and_can_be_disabled(self):
        path = ROOT / 'assets/system-understanding/contracts/examples/design-rationale.json'
        m, t = start(path, 'rationale-off')
        off, _ = handoff_draft(m, t, {}, digest(m), derive_rationale=False)
        self.assertFalse([e for e in off['elements'] if e['kind'] == 'rationale'])


if __name__ == '__main__':
    unittest.main()
