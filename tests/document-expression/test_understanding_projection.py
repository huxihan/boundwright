"""模块 4「先需求后实现」双向理解投影、纯规则模块视图与 ORPHAN_IMPL 澄清闭环单测。"""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/system-understanding/scripts'))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))

from orphan_clustering import (  # noqa: E402
    cluster_orphan_units,
    register_orphan_clusters,
    resolve_orphan_cluster,
)
from document_expression_api import (  # noqa: E402
    ALIGNMENT_STATUSES,
    IMPL_ROLES,
    blueprint_diff,
    build_ir,
    evaluate_readiness,
    generate,
    request_for,
    validate,
)
from model_work import receive as receive_work  # noqa: E402
from understanding_model_api import (  # noqa: E402
    checked as check_model,
    claim_from_entry,
    element,
    encode,
    ref,
    relation,
)

EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'


def _load(stem):
    model = json.loads((EXAMPLES / f'{stem}.json').read_text(encoding='utf-8'))
    tasks = json.loads((EXAMPLES / f'{stem}-tasks.json').read_text(encoding='utf-8'))
    return model, tasks


class UnderstandingProjectionTests(unittest.TestCase):
    def test_aligned_stateful_module_bidirectional_links_and_3_0_compatibility(self):
        model, tasks = _load('snapshot-protocol')
        check_model(model, tasks)
        ir = build_ir(model)
        self.assertEqual('1.0', ir['contractVersion'])
        self.assertIn('understanding', ir)
        u = ir['understanding']
        self.assertTrue(u['defaultEntryView'])
        self.assertTrue(u['projectGoal']['confirmed'])
        self.assertEqual(0, u['summary']['orphanUnitCount'])
        self.assertEqual([], u['orphanTodos'])

        snap_mod = next(m for m in u['modules'] if m['moduleId'] == 'snapshot')
        self.assertTrue(snap_mod['hasStateMachine'])
        self.assertEqual(['commit-protocol'], snap_mod['stateMachineIds'])

        reqs = {r['id']: r for r in snap_mod['requirements']}
        self.assertIn('goal:snapshot', reqs)
        self.assertIn('commit-scene', reqs)
        self.assertIn('verify-rule', reqs)
        self.assertEqual('ALIGNED', reqs['commit-scene']['alignmentStatus'])
        self.assertIn('snapshot-store', reqs['commit-scene']['implementedByUnitIds'])
        self.assertIn('t-publish', reqs['commit-scene']['transitionRefs'])

        impls = {im['id']: im for im in snap_mod['implementations']}
        self.assertIn('snapshot-store', impls)
        self.assertIn(impls['snapshot-store']['role'], IMPL_ROLES)
        self.assertEqual('ALIGNED', impls['snapshot-store']['alignmentStatus'])
        self.assertIn('commit-scene', impls['snapshot-store']['fulfillsRequirementIds'])
        self.assertIn('verify-rule', impls['snapshot-store']['fulfillsRequirementIds'])
        self.assertEqual('shared-infra', impls['boundary-primitives']['role'])
        self.assertEqual('ALIGNED', impls['boundary-primitives']['alignmentStatus'])

    def test_stateless_rule_only_module_projects_full_requirements_and_implementations(self):
        model, _ = _load('community')
        # 构造无跨模块直写病灶的纯规则模块切片以验证纯规则 ALIGNED 与既有社区模型 DRIFT 均完整展示
        ir = build_ir(model)
        diet = next(m for m in ir['understanding']['modules'] if m['moduleId'] == 'diet')
        self.assertFalse(diet['hasStateMachine'])
        self.assertEqual([], diet['stateMachineIds'])
        req_kinds = [r['kind'] for r in diet['requirements']]
        self.assertIn('goal', req_kinds)
        self.assertIn('scenario', req_kinds)
        self.assertIn('rule', req_kinds)
        diet_rule = next(r for r in diet['requirements'] if r['id'] == 'diet-rule')
        self.assertIn('diet-core', diet_rule['implementedByUnitIds'])
        self.assertTrue(diet_rule['guardsAndExceptions'])

        # 同时核验 posts 模块中未实现的定时发布（scheduled）投影为 UNIMPLEMENTED，纠缠单元 legacy-service 为 DRIFT
        posts = next(m for m in ir['understanding']['modules'] if m['moduleId'] == 'posts')
        sched_req = next(r for r in posts['requirements'] if r['id'] == 'plan:c-scheduled')
        self.assertEqual('UNIMPLEMENTED', sched_req['alignmentStatus'])
        legacy_impl = next(im for im in posts['implementations'] if im['id'] == 'legacy-service')
        self.assertEqual('DRIFT', legacy_impl['alignmentStatus'])

    def test_orphan_impl_detected_with_hypothesis_and_closed_after_clarification(self):
        base_model, base_tasks = _load('snapshot-protocol')
        base_work = json.loads((EXAMPLES / 'snapshot-protocol-work.json').read_text(encoding='utf-8'))

        # 经模块 2 聚类并注册未决 ORPHAN_IMPL 候选推断，再承接至模块 3 标准模型
        clusters = cluster_orphan_units([
            dict(
                id='shadow-export-entry',
                moduleId='snapshot',
                clusterId='orphan-shadow-export',
                path='assets/understanding-model/scripts/shadow_export_cli.py',
                symbol='export_shadow_archive',
                role='entrypoint',
                calls=['shadow-export-store'],
                summary='提交快照后异步写入外部审计归档目录',
                sourceRefs=['inv-code'],
                writesState=True,
            ),
            dict(
                id='shadow-export-store',
                moduleId='snapshot',
                path='assets/understanding-model/scripts/shadow_export_store.py',
                symbol='write_archive_tar',
                role='persistence-io',
                calls=[],
                summary='封存 tar 审计包',
                sourceRefs=['inv-code'],
            ),
        ], modules=base_work['modules'])
        cid = clusters[0]['clusterId']
        work_v2 = register_orphan_clusters(base_work, clusters, synthetic=True)
        work_v2['snapshotVersion'] = 2
        work_v2['previousVersion'] = 1

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp).resolve()
            w2_path = tmp_dir / 'work-rev2.json'
            w2_path.write_bytes(encode(work_v2))
            model, tasks = receive_work(base_model, base_tasks, w2_path)
            iid_v2 = model['inputs'][-1]['id']
            inferred_claim = claim_from_entry(model, iid_v2, f'{cid}@1', f'c-{cid}', kind='inferred')
            inferred_claim['reason'] = '基于调用链自动聚类的候选推断草案，尚待负责人确认'
            model['claims'].append(inferred_claim)
            model['codeOwnership']['owned'].extend([
                dict(
                    id='shadow-export-entry',
                    moduleId='snapshot',
                    paths=['assets/understanding-model/scripts/shadow_export_cli.py'],
                    symbols=['export_shadow_archive'],
                    sourceRefs=[f'{iid_v2}#inv-code'],
                ),
                dict(
                    id='shadow-export-store',
                    moduleId='snapshot',
                    paths=['assets/understanding-model/scripts/shadow_export_store.py'],
                    symbols=['write_archive_tar'],
                    sourceRefs=[f'{iid_v2}#inv-code'],
                ),
            ])
            model['elements'].extend([
                element(
                    'shadow-export-entry',
                    'code-unit',
                    '审计归档导出入口',
                    ['snapshot'],
                    [f'c-{cid}@1'],
                    definition_refs=[f'c-{cid}@1'],
                ),
                element(
                    'shadow-export-store',
                    'code-unit',
                    '审计归档写盘器',
                    ['snapshot'],
                    [f'c-{cid}@1'],
                    definition_refs=[f'c-{cid}@1'],
                ),
            ])
            model['relations'].append(
                relation(
                    'call-shadow-export',
                    'calls',
                    'shadow-export-entry@1',
                    'shadow-export-store@1',
                    ['snapshot'],
                    [f'c-{cid}@1'],
                    condition_refs=[f'c-{cid}@1'],
                )
            )
            check_model(model, tasks)

            old_ir = build_ir(model)
            u_old = old_ir['understanding']
            self.assertEqual(2, u_old['summary']['orphanUnitCount'])
            # 同一候选推断与调用链下的两个无主单元归并为 1 条待办卡片
            self.assertEqual(1, len(u_old['orphanTodos']))
            todo = u_old['orphanTodos'][0]
            self.assertEqual({'shadow-export-entry', 'shadow-export-store'}, set(todo['unitIds']))
            self.assertIn('异步写入外部审计归档目录', todo['hypothesis']['inferredPurpose'])
            self.assertEqual(['adopt', 'refine', 'cleanup-planned'], [o['key'] for o in todo['options']])

            snap_mod = u_old['modules'][0]
            impls_old = {im['id']: im for im in snap_mod['implementations']}
            self.assertEqual('ORPHAN_IMPL', impls_old['shadow-export-entry']['alignmentStatus'])
            self.assertEqual('ORPHAN_IMPL', impls_old['shadow-export-store']['alignmentStatus'])
            self.assertTrue(all(im['alignmentStatus'] in ALIGNMENT_STATUSES for im in snap_mod['implementations']))
            self.assertTrue(any(
                e['fromId'] == 'shadow-export-entry' and e['toId'] == 'shadow-export-store' and e['alignmentStatus'] == 'ORPHAN_IMPL'
                for e in snap_mod['callEdges']
            ))

            # 分支 A：负责人在蓝图中确认采纳回流至模块 2/3 -> 转为 ALIGNED 且闭合 ORPHAN_IMPL
            work_adopt = resolve_orphan_cluster(
                work_v2,
                cid,
                decision='refine',
                actor='合成负责人',
                statement='提交快照后必须同步导出外部审计归档包。',
                entry_kind='rule',
                synthetic=True,
            )
            work_adopt['snapshotVersion'] = 3
            work_adopt['previousVersion'] = 2
            w_adopt_path = tmp_dir / 'work-adopt.json'
            w_adopt_path.write_bytes(encode(work_adopt))

            adopted_model, adopted_tasks = receive_work(model, tasks, w_adopt_path)
            iid_adopt = adopted_model['inputs'][-1]['id']
            confirmed_claim = claim_from_entry(adopted_model, iid_adopt, f'{cid}@2', f'c-{cid}-confirmed', kind='observed')
            adopted_model['claims'].append(confirmed_claim)
            crefs = [ref(confirmed_claim)]
            new_rule = element(
                'shadow-export-rule',
                'rule',
                '外部审计归档规则',
                ['snapshot'],
                crefs,
                definition_refs=crefs,
                details=dict(conditionRefs=crefs, effectRefs=crefs, exceptionRefs=[], unknownRefs=[]),
            )
            adopted_model['elements'].append(new_rule)
            adopted_model['relations'].append(
                relation(
                    'impl-shadow-export',
                    'implements',
                    'shadow-export-entry@1',
                    ref(new_rule),
                    ['snapshot'],
                    crefs,
                    condition_refs=crefs,
                )
            )
            check_model(adopted_model, adopted_tasks)

            adopted_ir = build_ir(adopted_model)
            self.assertEqual(0, adopted_ir['understanding']['summary']['orphanUnitCount'])
            self.assertEqual([], adopted_ir['understanding']['orphanTodos'])
            impls_adopted = {im['id']: im for im in adopted_ir['understanding']['modules'][0]['implementations']}
            self.assertEqual('ALIGNED', impls_adopted['shadow-export-entry']['alignmentStatus'])
            self.assertEqual('ALIGNED', impls_adopted['shadow-export-store']['alignmentStatus'])
            diff_adopt = blueprint_diff(old_ir, adopted_ir)
            self.assertFalse(diff_adopt['hasRegression'])
            self.assertTrue(any(p['kind'] == 'orphan-clarified' and p['after'] == 'ALIGNED' for p in diff_adopt['progress']))

            # 分支 B：负责人标记为历史废弃待清理 -> 转为 CLEANUP_PLANNED 且闭合 ORPHAN_IMPL
            work_cleanup = resolve_orphan_cluster(
                work_v2,
                cid,
                decision='cleanup-planned',
                actor='合成负责人',
                statement='计划清理历史残留实现：旧外部审计归档导出脚本',
                synthetic=True,
            )
            work_cleanup['snapshotVersion'] = 3
            work_cleanup['previousVersion'] = 2
            w_clean_path = tmp_dir / 'work-cleanup.json'
            w_clean_path.write_bytes(encode(work_cleanup))

            cleanup_model, cleanup_tasks = receive_work(model, tasks, w_clean_path)
            iid_clean = cleanup_model['inputs'][-1]['id']
            cleanup_claim = claim_from_entry(cleanup_model, iid_clean, f'{cid}@2', f'c-{cid}-cleanup', kind='observed')
            cleanup_model['claims'].append(cleanup_claim)
            cleanup_model['relations'].append(
                relation(
                    'cleanup-shadow-export',
                    'contains',
                    'snapshot@1',
                    'shadow-export-entry@1',
                    ['snapshot'],
                    [ref(cleanup_claim)],
                )
            )
            cleanup_model['relations'].append(
                relation(
                    'cleanup-shadow-store',
                    'contains',
                    'snapshot@1',
                    'shadow-export-store@1',
                    ['snapshot'],
                    [ref(cleanup_claim)],
                )
            )
            check_model(cleanup_model, cleanup_tasks)

            cleanup_ir = build_ir(cleanup_model)
            self.assertEqual(0, cleanup_ir['understanding']['summary']['orphanUnitCount'])
            self.assertEqual([], cleanup_ir['understanding']['orphanTodos'])
            impls_cleanup = {im['id']: im for im in cleanup_ir['understanding']['modules'][0]['implementations']}
            self.assertEqual('CLEANUP_PLANNED', impls_cleanup['shadow-export-entry']['alignmentStatus'])
            self.assertEqual('CLEANUP_PLANNED', impls_cleanup['shadow-export-store']['alignmentStatus'])
            diff_cleanup = blueprint_diff(old_ir, cleanup_ir)
            self.assertTrue(any(p['kind'] == 'orphan-clarified' and 'CLEANUP_PLANNED' in p['after'] for p in diff_cleanup['progress']))

    def test_full_blueprint_package_validation_still_passes(self):
        model, _ = _load('snapshot-protocol')
        cfg = json.loads((ROOT / 'assets/document-expression/contracts/examples/blueprint-config.json').read_text(encoding='utf-8'))
        cfg = dict(cfg, groups=[dict(label='核心提交域', moduleIds=['snapshot'])])
        ready = evaluate_readiness(model, request_for(model, ['snapshot']))
        files = generate(model, cfg, [ready])
        self.assertEqual([], validate(files))


def rationale_model():
    """以模块 2 设计脉络合成示例承接得到的模型：推测、冲突、已确认与过期隔离各一。"""
    from model_work import start, handoff_draft
    from understanding_model_api import digest
    m, t = start(ROOT / 'assets/system-understanding/contracts/examples/design-rationale.json', 'rationale-ir')
    return handoff_draft(m, t, {}, digest(m))


class RationaleProjectionTests(unittest.TestCase):
    def test_four_states_are_derived_from_model(self):
        model, tasks = rationale_model()
        r = build_ir(model)['understanding']['rationale']
        orders = r['modules'][0]
        self.assertEqual('confirmed', r['project']['approach']['status'])
        self.assertEqual({'actor', 'date'}, set(r['project']['approach']['confirmation']))
        self.assertEqual('conflict', orders['solution']['status'])
        self.assertIn('轮询', orders['solution']['conflict']['doc'])
        self.assertEqual(['docs/sync.md'], orders['solution']['conflict']['docPaths'])
        self.assertEqual('inferred', orders['design']['status'])
        self.assertTrue(orders['design']['basis'])
        self.assertEqual(['inference'], orders['design']['sourceKinds'])
        self.assertEqual('confirmed', orders['requirement']['status'])
        # 过期文档隔离在项目设计环下列出，采信陈述仍为已确认
        self.assertEqual('confirmed', r['project']['design']['status'])
        self.assertEqual(['docs/architecture.md'], [p for d in r['project']['staleDocs'] for p in d['paths']])
        self.assertEqual(dict(pendingCount=2, inferredCount=1, conflictCount=1, staleDocCount=1),
                         {k: r['summary'][k] for k in ('pendingCount', 'inferredCount', 'conflictCount', 'staleDocCount')})
        # 缺失：没有脉络元素的模型给出缺失原因，不填充猜测文字
        plain, _ = _load('snapshot-protocol')
        snap = build_ir(plain)['understanding']['rationale']['modules'][0]
        self.assertEqual(('missing', ''), (snap['solution']['status'], snap['solution']['statement']))
        self.assertTrue(snap['solution']['missingReason'])

    def test_doc_claim_only_is_pending(self):
        model, _ = rationale_model()
        claim = next(c for c in model['claims'] if c['id'] == 'rc-orders-solution-doc')
        el = next(e for e in model['elements'] if e['id'] == 'rationale-orders-solution')
        el['claimRefs'] = [ref(claim)]
        el['definitionRefs'] = [ref(claim)]
        el['details']['conflictClaimRefs'] = []
        layer = build_ir(model)['understanding']['rationale']['modules'][0]['solution']
        self.assertEqual('pending', layer['status'])
        self.assertEqual(['doc'], layer['sourceKinds'])

    def test_stage_fallback_three_levels(self):
        model, tasks = _load('community')
        # 第三级：无阶段元素、无阅读分组 → 按交接拓扑分层，只用模块名不编造说明
        r = build_ir(model)['understanding']['rationale']['project']
        self.assertEqual('handoff', r['stageSource'])
        self.assertEqual([['diet'], ['posts'], ['im']], [s['moduleIds'] for s in r['stages']])
        self.assertEqual({''}, {s['summary'] for s in r['stages']})
        # 第二级：阅读分组
        groups = [dict(label='核心互动域', moduleIds=['posts', 'im']), dict(label='标签', moduleIds=['diet'])]
        r = build_ir(model, groups=groups)['understanding']['rationale']['project']
        self.assertEqual(('groups', ['核心互动域', '标签']), (r['stageSource'], [s['name'] for s in r['stages']]))
        # 第一级：模型阶段元素按 precedes 排序，并优先于分组
        claim = model['claims'][0]
        late = element('stage-late', 'stage', '互动阶段', ['posts', 'im'], [ref(claim)], definition_refs=[ref(claim)],
                       details=dict(moduleScopes=[dict(moduleId='posts', scope='发帖'), dict(moduleId='im', scope='私信')],
                                    prerequisiteRefs=[], outcomeRefs=[], unknowns=[]))
        early = element('stage-early', 'stage', '打标阶段', ['diet'], [ref(claim)], definition_refs=[ref(claim)],
                        details=dict(moduleScopes=[dict(moduleId='diet', scope='标签')], prerequisiteRefs=[],
                                     outcomeRefs=[], unknowns=[]))
        model['elements'] += [late, early]
        model['relations'].append(relation('stage-order', 'precedes', 'stage-early@1', 'stage-late@1', ['diet', 'posts', 'im'],
                                           [ref(claim)]))
        r = build_ir(model, groups=groups)['understanding']['rationale']['project']
        self.assertEqual('stages', r['stageSource'])
        self.assertEqual(['打标阶段', '互动阶段'], [s['name'] for s in r['stages']])
        self.assertEqual(claim['statement'], r['stages'][0]['summary'])

    def test_rationale_claims_never_count_as_planned_requirements(self):
        model, _ = rationale_model()
        base = build_ir(model)['understanding']
        intent = copy.deepcopy(next(c for c in model['claims'] if c['id'] == 'rc-orders-design'))
        intent.update(id='rc-intent', kind='design-intent', reason='')
        model['claims'].append(intent)
        free = build_ir(model)['understanding']
        self.assertIn('plan:rc-intent', [r['id'] for m in free['modules'] for r in m['requirements']])
        el = next(e for e in model['elements'] if e['id'] == 'rationale-orders-design')
        el['claimRefs'].append(ref(intent))
        bound = build_ir(model)['understanding']
        self.assertNotIn('plan:rc-intent', [r['id'] for m in bound['modules'] for r in m['requirements']])
        self.assertEqual(base['summary'], bound['summary'])

    def test_active_rule_with_cleanup_verb_not_flagged_as_residue(self):
        from model_work import handoff_draft, start
        from statechart_checker import _is_cleanup_claim
        from understanding_model_api import digest

        base_model, _ = _load('snapshot-protocol')
        raw_content = base_model['inputs'][0]['content']
        work = json.loads(raw_content) if isinstance(raw_content, str) else copy.deepcopy(raw_content)
        stmt = '托管技能目录卸载时仅清理验签通过的托管条目并保留第三方技能。'
        target_entry = next(
            e for e in work['entries']
            if e['review']['status'] == 'confirmed' and e['implementation']['value']
        )
        target_entry['statement'] = stmt
        target_entry['planning'] = dict(target_entry['planning'], value=None, reason='已落地生效')
        target_entry['usage'] = dict(
            target_entry['usage'],
            value='本仓日常开发与 CI 全量运行',
            sourceRefs=target_entry['usage'].get('sourceRefs') or list(target_entry['review']['sourceRefs']),
        )
        with tempfile.TemporaryDirectory() as td:
            work_path = Path(td) / 'work-cleanup-verb.json'
            work_path.write_bytes(encode(work))
            m, t = start(work_path, 'cleanup-verb-ir')
            model, _ = handoff_draft(m, t, {}, digest(m))

        active_rule = claim_from_entry(
            model,
            model['inputs'][0]['id'],
            f"{target_entry['id']}@{target_entry['version']}",
            'c-active-cleanup-verb',
            kind='observed',
        )
        model['claims'].append(active_rule)
        self.assertFalse(_is_cleanup_claim(active_rule))

        ir = build_ir(model)
        mod = ir['understanding']['modules'][0]
        for impl in mod['implementations']:
            self.assertNotEqual('CLEANUP_PLANNED', impl['alignmentStatus'])
        rationale = ir['understanding']['rationale']
        self.assertEqual(0, rationale['summary']['residueCount'])
        self.assertEqual([], rationale['modules'][0]['implementation']['residues'])

        # 真实待清理/历史残留声明仍必须识别为待清理
        plan_cleanup = copy.deepcopy(active_rule)
        plan_cleanup['planning'] = dict(plan_cleanup['planning'], value='计划清理历史旧路由')
        self.assertTrue(_is_cleanup_claim(plan_cleanup))

        unused_residue = copy.deepcopy(active_rule)
        unused_residue['usage'] = dict(unused_residue['usage'], value='当前业务不再使用（历史残留实现）')
        self.assertTrue(_is_cleanup_claim(unused_residue))

        stmt_residue = copy.deepcopy(active_rule)
        stmt_residue['statement'] = '确认该旧实现属于待清理的历史残留'
        self.assertTrue(_is_cleanup_claim(stmt_residue))


if __name__ == '__main__':
    unittest.main()
