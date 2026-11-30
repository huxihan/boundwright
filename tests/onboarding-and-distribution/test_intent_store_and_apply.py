"""结构化操作意图单（ActionIntent）原子读写、三类核心意图执行、运行事件流与 Git 分支基准失配拦截单测。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright.git_watcher import probe_git_state, sandbox_git_env  # noqa: E402
from boundwright.intent_store import (  # noqa: E402
    BaselineMismatchError,
    apply_intent,
    build_tolerant_readiness_request,
    create_intent,
    list_intents,
    load_intent,
    read_live_events,
)
from boundwright.paths import ensure_module_scripts_on_path  # noqa: E402
from boundwright.playground import initialize_playground  # noqa: E402


def _git(ws: Path, *args: str) -> str:
    env = dict(
        sandbox_git_env(),
        GIT_AUTHOR_NAME='Test User',
        GIT_AUTHOR_EMAIL='test@boundwright.local',
        GIT_COMMITTER_NAME='Test User',
        GIT_COMMITTER_EMAIL='test@boundwright.local',
    )
    proc = subprocess.run(['git', *args], cwd=ws, env=env, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _seed_workspace_with_orphan_blueprint(ws: Path) -> str:
    """构造含真实 Git 仓库、模块 2/3/4 存储以及 1 项未决 ORPHAN_IMPL 的迷你工作区。"""
    ensure_module_scripts_on_path('system-understanding', 'understanding-model', 'document-expression')
    from orphan_clustering import cluster_orphan_units, register_orphan_clusters
    from understanding_model_api import (
        REVIEW_CHECKS,
        checked,
        claim_from_entry,
        digest,
        element,
        encode,
        gap,
        index,
        record_semantic_review,
        ref,
        save_model,
        smell_review,
        start_model_from_work,
    )
    from document_expression_api import (
        evaluate_readiness,
        generate,
        request_for,
        save_blueprint,
    )

    stamp = '2026-11-26T12:00:00+08:00'
    scope = 'playground orders & coupons'
    owner = {
        'id': 'owner-1', 'kind': 'owner', 'actor': 'Owner', 'date': stamp, 'scope': scope,
        'statement': '确认订单基础职责', 'representation': 'summary', 'synthetic': False,
        'intent': 'confirm', 'validity': {'status': 'current', 'reason': ''}, 'inputRef': None, 'sourceRefs': [],
    }
    inv_src = {
        'id': 'inv-1', 'kind': 'investigation', 'actor': 'M1', 'date': stamp, 'scope': scope,
        'statement': '读取 orders 与 coupons 代码', 'representation': 'summary', 'synthetic': False,
        'intent': 'report', 'validity': {'status': 'current', 'reason': ''},
        'inputRef': {'inputId': 'inp-1', 'objectId': 'obs-1'}, 'sourceRefs': [],
    }
    work = {
        'contractVersion': '1.0',
        'recordId': 'work-pg',
        'snapshotVersion': 1,
        'previousVersion': None,
        'savedAt': stamp,
        'synthetic': False,
        'project': {'id': 'pg', 'name': 'Playground', 'goal': {'value': '验证订单与优惠券流程', 'reason': '', 'sourceRefs': ['owner-1'], 'scope': scope, 'date': stamp}},
        'session': {'goal': 'Clarify orphan', 'scope': scope, 'activeModuleIds': ['orders', 'coupons'], 'round': 1},
        'inputs': [{
            'id': 'inp-1',
            'identity': {'contractVersion': '1.0', 'seriesId': 's-1', 'round': 1, 'bundleId': 'b-1', 'digest': 'c' * 64},
            'locator': 'synthetic', 'access': 'accessible', 'validity': {'status': 'current', 'reason': ''},
            'goal': 'scan', 'scope': {'declared': ['r:orders'], 'peripheral': ['r:coupons'], 'excluded': [], 'focus': ['r:orders'], 'actual': ['r:orders']},
            'result': 'completed', 'seriesResult': 'completed', 'limitations': [],
            'objects': [{'id': 'obs-1', 'kind': 'observation', 'validity': {'status': 'current', 'reason': ''}}],
            'reason': '',
        }],
        'sources': [owner, inv_src],
        'modules': [
            {'id': 'orders', 'name': '订单', 'purpose': '管理订单支付与取消', 'boundary': '仅写订单表', 'basis': '核心模块', 'status': 'agreed', 'sourceRefs': ['owner-1', 'inv-1'], 'codeMapping': ['orders/service.py'], 'relatedModuleIds': []},
            {'id': 'coupons', 'name': '优惠券', 'purpose': '管理券包状态', 'boundary': 'L0 暂缓', 'basis': '外围模块', 'status': 'agreed', 'sourceRefs': ['owner-1', 'inv-1'], 'codeMapping': ['coupons/wallet.py'], 'relatedModuleIds': []},
        ],
        'entries': [],
        'questions': [], 'decisions': [], 'freezes': [], 'revisions': [], 'impacts': [], 'moduleMappings': [], 'followups': [],
        'handoff': {'scope': scope, 'next': ['model'], 'limitations': []},
        'checks': {k: {'status': 'passed', 'source': 'test', 'date': stamp, 'reason': 'ok'} for k in ('mechanical', 'host', 'independent')},
    }
    for mid in ('orders', 'coupons'):
        for kind, key, txt in (
            ('purpose', f'{mid}-purpose', f'{mid} 职责'),
            ('object', f'{mid}-actor', f'{mid} 执行器'),
            ('object', f'{mid}-obj', f'{mid} 对象'),
            ('rule', f'{mid}-rule', f'{mid} 核心守卫规则'),
            ('scenario', f'{mid}-scene', f'{mid} 核心业务场景'),
            ('rule', f'{mid}-clean', f'{mid} 整洁排查'),
        ):
            work['entries'].append({
                'id': key, 'version': 1, 'moduleId': mid, 'kind': kind, 'statement': txt, 'scope': scope,
                'sourceRefs': ['owner-1', 'inv-1'],
                'implementation': {'value': txt, 'reason': '', 'sourceRefs': ['inv-1'], 'scope': scope, 'date': stamp},
                'usage': {'value': 'active', 'reason': '', 'sourceRefs': ['owner-1'], 'scope': scope, 'date': stamp},
                'planning': {'value': None, 'reason': 'done', 'sourceRefs': [], 'scope': scope, 'date': stamp},
                'review': {'status': 'confirmed', 'sourceRefs': ['owner-1']},
                'validity': {'status': 'current', 'reason': ''},
                'freezeRefs': [], 'relatedEntryRefs': [], 'relatedModuleIds': [],
            })

    clusters = cluster_orphan_units([
        {
            'id': 'vip-fast-pass',
            'moduleId': 'orders',
            'clusterId': 'orphan-vip-pass',
            'path': 'orders/service.py',
            'symbol': 'apply_vip_fast_pass',
            'role': 'domain-core',
            'calls': [],
            'summary': 'VIP 订单跳过风控人工复核直接放行',
            'sourceRefs': ['inv-1'],
            'writesState': True,
        }
    ], modules=work['modules'])
    cid = clusters[0]['clusterId']
    work = register_orphan_clusters(work, clusters, synthetic=False)

    bw_dir = ws / '.boundwright'
    bw_dir.mkdir(parents=True, exist_ok=True)
    work_path = bw_dir / 'work.json'
    work_path.write_bytes(encode(work))

    model, tasks = start_model_from_work(work_path, 'model-pg')
    model['savedAt'] = stamp
    iid = model['inputs'][0]['id']
    inv_ref = f'{iid}#inv-1'
    for e in work['entries']:
        ckind = 'inferred' if e['id'] == cid else 'observed'
        cl = claim_from_entry(model, iid, ref(e), 'c-' + e['id'], kind=ckind)
        if ckind == 'inferred':
            cl['reason'] = '未挂靠已知需求的候选业务意图推断'
        model['claims'].append(cl)

    c = lambda k: f'c-{k}@1'
    mod_objs = {m['id']: m for m in model['modules']}
    for mid in ('orders', 'coupons'):
        act = element(f'{mid}-runner', 'runtime-participant', f'{mid}-runner', [mid], [c(f'{mid}-actor')], definition_refs=[c(f'{mid}-actor')])
        obj = element(f'{mid}-entity', 'object', f'{mid}-entity', [mid], [c(f'{mid}-obj')], definition_refs=[c(f'{mid}-obj')])
        rul = element(
            f'{mid}-guard', 'rule', f'{mid}-guard', [mid], [c(f'{mid}-rule')], definition_refs=[c(f'{mid}-rule')],
            details={'conditionRefs': [c(f'{mid}-rule')], 'effectRefs': [c(f'{mid}-scene')], 'exceptionRefs': [], 'unknownRefs': []},
            gaps=[gap('details.exceptionRefs', '无豁免', status='not-applicable', claim_refs=[c(f'{mid}-rule')])],
        )
        scn = element(
            f'{mid}-flow', 'scenario', f'{mid}-flow', [mid], [c(f'{mid}-scene')], definition_refs=[c(f'{mid}-scene')],
            details={
                'triggerRefs': [c(f'{mid}-scene')], 'actorRefs': [ref(act)], 'preconditionRefs': [c(f'{mid}-rule')],
                'entryStepIds': ['s1'],
                'steps': [{'id': 's1', 'actorRef': ref(act), 'actionRef': c(f'{mid}-scene'), 'inputRefs': [], 'outputRefs': [], 'stateChangeRefs': [], 'relationRefs': []}],
                'links': [{'id': 'l1', 'fromStepId': 's1', 'toStepId': None, 'outcomeRef': c(f'{mid}-scene'), 'kind': 'sequence', 'conditionRefs': [], 'claimRefs': [c(f'{mid}-scene')], 'parallelGroupId': None}],
                'outcomeRefs': [c(f'{mid}-scene')], 'ruleRefs': [ref(rul)], 'unknownRefs': [], 'parallelGroups': [],
            },
        )
        model['elements'].extend([act, obj, rul, scn])
        m_obj = mod_objs[mid]
        m_obj['coreRefs'] = [c(f'{mid}-purpose'), c(f'{mid}-rule'), c(f'{mid}-scene')]
        m_obj['coverage']['purpose'] = {'status': 'described', 'reason': '', 'refs': [c(f'{mid}-purpose')]}
        m_obj['coverage']['actors'] = {'status': 'described', 'reason': '', 'refs': [ref(act)]}
        m_obj['coverage']['objects'] = {'status': 'described', 'reason': '', 'refs': [ref(obj)]}
        m_obj['coverage']['rules'] = {'status': 'described', 'reason': '', 'refs': [ref(rul)]}
        m_obj['coverage']['scenarios'] = {'status': 'described', 'reason': '', 'refs': [ref(scn)]}
        m_obj['coverage']['connections'] = {'status': 'not-applicable', 'reason': '独立演示', 'refs': [c(f'{mid}-rule')]}
        m_obj['coverage']['stateMachines'] = {'status': 'not-applicable', 'reason': '聚焦规则与无主实现澄清测试', 'refs': [c(f'{mid}-rule')]}
        m_obj['smellReview'] = {
            k: smell_review('not-found', 'clean', [c(f'{mid}-clean')])
            for k in ('implicit-state-flags', 'cross-aggregate-mutation', 'io-entangled-decision', 'variation-branch-sprawl')
        }

    model['elements'].append(
        element('vip-fast-pass', 'code-unit', 'VIP 快速放行分支', ['orders'], [c(cid)], definition_refs=[c(cid)])
    )
    model['codeOwnership'] = {
        'owned': [
            {'id': 'orders-core', 'moduleId': 'orders', 'paths': ['orders/service.py'], 'symbols': ['OrderService'], 'sourceRefs': [inv_ref]},
            {'id': 'vip-fast-pass', 'moduleId': 'orders', 'paths': ['demo_cli.py'], 'symbols': ['apply_vip_fast_pass'], 'sourceRefs': [inv_ref]},
            {'id': 'coupons-core', 'moduleId': 'coupons', 'paths': ['coupons/wallet.py'], 'symbols': ['CouponWallet'], 'sourceRefs': [inv_ref]},
        ],
        'sharedInfra': [],
        'entangledDrift': [],
    }
    # 让 orders-core 明确实现 orders-guard，从而 vip-fast-pass 成为唯一未锚定 ORPHAN_IMPL
    from understanding_model_api import relation
    model['elements'].append(
        element('orders-core', 'code-unit', '订单主服务', ['orders'], [c('orders-rule')], definition_refs=[c('orders-rule')])
    )
    model['relations'].append(
        relation('impl-orders-core', 'implements', 'orders-core@1', 'orders-guard@1', ['orders'], [c('orders-rule')], condition_refs=[c('orders-rule')])
    )
    # 排空模块开放问题对 readiness 的阻塞：将 q-orphan 置于 deferred 但不关联 includedRefs 核心元素
    for t_item in tasks['tasks']:
        t_item.update(
            status='completed',
            modelRefs=sorted(r for r, o in index(model).items() if t_item['moduleId'] in o.get('moduleIds', [o['id']])),
            next='ready',
        )
    model = record_semantic_review(
        model, 'rev-init', sorted(index(model)),
        executor={'kind': 'author', 'id': 'seed'},
        status='passed',
        checks={k: 'passed' for k in REVIEW_CHECKS},
        source_refs=[f'{iid}#owner-1', inv_ref],
        reason='seed',
        unmeasured=[],
    )
    checked(model, tasks)
    saved_model, _ = save_model(ws, bw_dir / 'model', model, tasks, 0)

    readiness = [
        evaluate_readiness(
            saved_model,
            build_tolerant_readiness_request(saved_model, ['orders', 'coupons'], source='seed', reason='seed'),
        )
    ]
    cfg = {
        'contractVersion': '1.0', 'id': 'bp-pg', 'title': 'Playground Blueprint',
        'audience': 'devs', 'readerGoals': ['clarify'], 'defaultFilter': 'all',
        'groups': [{'label': 'All', 'moduleIds': ['orders', 'coupons']}],
    }
    bp_files = generate(saved_model, cfg, readiness, [])
    save_blueprint(ws, bw_dir / 'blueprint', bp_files, 0)
    return cid


class IntentStoreAndApplyTests(unittest.TestCase):
    def test_scope_quickstart_intent_atomic_roundtrip_and_cli_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-qs'
            initialize_playground(output=ws)

            intent = create_intent(
                ws,
                kind='scope-quickstart',
                title='锁定 orders 极速破冰',
                target_modules=['orders'],
                payload={'focus': 'orders'},
            )
            self.assertEqual('ACT-0001', intent['intentId'])
            self.assertEqual('/bw apply ACT-0001', intent['shortCommand'])
            self.assertEqual(probe_git_state(ws)['headCommit'], intent['gitBaseline']['headCommit'])
            self.assertEqual([intent['intentId']], [x['intentId'] for x in list_intents(ws)])

            code = bw_cli.main(['apply', 'ACT-0001', '--workspace', str(ws), '--json'])
            self.assertEqual(0, code)
            reloaded = load_intent(ws, 'ACT-0001')
            self.assertEqual('completed', reloaded['status'])
            self.assertTrue((ws / '.boundwright/quickstart/request.json').is_file())

    def test_clarify_understanding_and_governance_implementation_intents_with_live_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-full'
            initialize_playground(output=ws)
            cid = _seed_workspace_with_orphan_blueprint(ws)

            # 1) 提交无主实现澄清回流意图单并执行 -> ORPHAN_IMPL 闭合为 ALIGNED 且生成 snapshot.updated 事件
            clar_intent = create_intent(
                ws,
                kind='clarify-understanding',
                target_modules=['orders'],
                payload={
                    'clarifications': [
                        {
                            'clusterId': cid,
                            'moduleId': 'orders',
                            'decision': 'refine',
                            'statement': 'VIP 订单在实名且信用分达标时自动放行无需人工复审。',
                            'entryKind': 'rule',
                            'unitIds': ['vip-fast-pass'],
                            'paths': ['demo_cli.py'],
                        }
                    ]
                },
            )
            res_clar = apply_intent(ws, clar_intent['intentId'])
            self.assertEqual('completed', res_clar['status'])
            self.assertEqual(0, res_clar['result']['remainingOrphanCount'])
            self.assertTrue(any(p['kind'] == 'orphan-clarified' for p in res_clar['result']['blueprintDiff']['progress']))

            # 2) 提交治理挡位拍板与改进方案意图单 -> 落盘 decisions 并导出受控 execution.json
            impl_intent = create_intent(
                ws,
                kind='implement-solutions',
                target_modules=['orders'],
                payload={
                    'decisions': [
                        {'moduleId': 'orders', 'level': 'L2', 'owner': 'Owner', 'reason': '微创抽核订单状态机'},
                        {'moduleId': 'coupons', 'level': 'L0', 'owner': 'Owner', 'reason': '暂缓优惠券外围黑盒'},
                    ],
                    'selectedActionIds': ['act-orders-1'],
                    'notes': '抽离订单状态转换纯函数',
                },
            )
            res_impl = apply_intent(ws, impl_intent['intentId'])
            self.assertEqual('running', res_impl['status'])
            pkt = res_impl['result']['executionPacket']
            self.assertIn('orders/service.py', pkt['allowedPaths'])
            self.assertEqual(0, bw_cli.main(['apply', impl_intent['intentId'], '--workspace', str(ws), '--complete', '--json']))
            self.assertEqual('completed', load_intent(ws, impl_intent['intentId'])['status'])

            events = read_live_events(ws)
            event_types = [e['type'] for e in events]
            self.assertIn('intent.created', event_types)
            self.assertIn('snapshot.updated', event_types)
            self.assertIn('agent.progress', event_types)
            self.assertIn('intent.completed', event_types)

    def test_branch_or_source_baseline_mismatch_blocks_blind_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-mismatch'
            initialize_playground(output=ws)
            intent = create_intent(
                ws,
                kind='implement-solutions',
                target_modules=['orders'],
                allowed_paths=['orders/service.py'],
                protected_paths=['coupons/wallet.py'],
                payload={'selectedActionIds': ['fix-1']},
            )
            # 切换至新分支并产生新提交 -> 偏离意图单绑定的分支基准
            _git(ws, 'checkout', '-b', 'feat/other-branch')
            with self.assertRaises(BaselineMismatchError) as ctx:
                apply_intent(ws, intent['intentId'])
            self.assertIn('分支失配', str(ctx.exception))
            self.assertEqual('blocked-baseline', load_intent(ws, intent['intentId'])['status'])

            # CLI 调用同样返回非零退出码并报告失配详情
            code = bw_cli.main(['apply', intent['intentId'], '--workspace', str(ws), '--json'])
            self.assertEqual(1, code)

            # 用户显式确认 --rebind-baseline 后可重绑当前分支基准继续执行
            code_rebind = bw_cli.main(['apply', intent['intentId'], '--workspace', str(ws), '--rebind-baseline', '--json'])
            self.assertEqual(0, code_rebind)
            self.assertEqual('running', load_intent(ws, intent['intentId'])['status'])


if __name__ == '__main__':
    unittest.main()
