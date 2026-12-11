"""结构化操作意图单（ActionIntent）原子读写、三类核心意图执行、运行事件流与 Git 分支基准失配拦截单测。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright.git_watcher import probe_git_state, sandbox_git_env  # noqa: E402
from boundwright.intent_store import (  # noqa: E402
    BaselineMismatchError,
    IntentError,
    apply_intent,
    build_tolerant_readiness_request,
    create_intent,
    list_intents,
    list_rationale_items,
    load_intent,
    read_live_events,
    resolve_rationale_decisions_file,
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

    def _seed_rationale_elements_into_workspace(self, ws: Path) -> None:
        """在已初始化迷你工作区的模型与蓝图中补充推测、冲突两类设计脉络元素。"""
        ensure_module_scripts_on_path('system-understanding', 'understanding-model', 'document-expression')
        from understanding_model_api import (
            REVIEW_CHECKS,
            checked,
            current_refs,
            encode,
            index,
            load_model,
            rationale,
            receive_model_from_work,
            record_semantic_review,
            ref,
            save_model,
            claim_from_entry,
        )
        from document_expression_api import evaluate_readiness, generate, load_blueprint, save_blueprint

        docs_dir = ws / 'docs'
        docs_dir.mkdir(parents=True, exist_ok=True)
        (docs_dir / 'sync.md').write_text('# 旧版同步文档\n定时轮询支付结果。\n', encoding='utf-8')
        _git(ws, 'add', 'docs/sync.md')
        _git(ws, 'commit', '-m', 'chore: add legacy sync doc')

        bw_dir = ws / '.boundwright'
        model, tasks = load_model(ws, bw_dir / 'model')
        model_rev = model['revision']
        work = json.loads(model['inputs'][-1]['content'])
        stamp = work['savedAt']
        scope = work['handoff']['scope']

        work['sources'].extend([
            {
                'id': 'doc-sync', 'kind': 'investigation', 'actor': 'M1', 'date': stamp,
                'scope': 'docs/sync.md', 'statement': '文档声称：定时轮询同步支付状态',
                'representation': 'summary', 'synthetic': False, 'intent': 'report',
                'validity': {'status': 'current', 'reason': ''},
                'inputRef': {'inputId': 'inp-1', 'objectId': 'obs-1'}, 'sourceRefs': [],
            },
            {
                'id': 'doc-coupon', 'kind': 'investigation', 'actor': 'M1', 'date': stamp,
                'scope': 'docs/coupon-design.md', 'statement': '文档声称：优惠券仅允许通过钱包事件变更，禁止外部直改',
                'representation': 'summary', 'synthetic': False, 'intent': 'report',
                'validity': {'status': 'current', 'reason': ''},
                'inputRef': {'inputId': 'inp-1', 'objectId': 'obs-1'}, 'sourceRefs': [],
            },
            {
                'id': 'guess-src', 'kind': 'interpretation', 'actor': 'AI', 'date': stamp,
                'scope': scope, 'statement': '推演：依据守卫结构整理初稿',
                'representation': 'summary', 'synthetic': False, 'intent': 'report',
                'validity': {'status': 'current', 'reason': ''},
                'inputRef': None, 'sourceRefs': ['inv-1'],
            },
        ])

        def _entry(eid: str, mid: str | None, kind: str, stmt: str, srcs: list[str], *, impl: str | None = None, rel_mods: list[str] | None = None) -> dict:
            return {
                'id': eid, 'version': 1, 'moduleId': mid, 'kind': kind, 'statement': stmt, 'scope': scope,
                'sourceRefs': srcs,
                'implementation': {
                    'value': impl, 'reason': '' if impl else '脉络初稿',
                    'sourceRefs': ['inv-1'] if impl else [], 'scope': scope, 'date': stamp,
                },
                'usage': {'value': None, 'reason': '未统计', 'sourceRefs': [], 'scope': scope, 'date': stamp},
                'planning': {'value': None, 'reason': '非规划项', 'sourceRefs': [], 'scope': scope, 'date': stamp},
                'review': {'status': 'proposed', 'sourceRefs': []},
                'validity': {'status': 'current', 'reason': ''},
                'freezeRefs': [], 'relatedEntryRefs': [], 'relatedModuleIds': rel_mods or [],
            }

        work['entries'].extend([
            _entry('proj-sol', None, 'solution', '以订单状态流转为主干驱动优惠券联动', ['guess-src'], rel_mods=['orders', 'coupons']),
            _entry('ord-design', 'orders', 'design', '取消前校验支付状态防止已付订单误取消', ['guess-src']),
            _entry('ord-sol-code', 'orders', 'solution', '支付回调幂等对账更新订单', ['inv-1'], impl='orders/service.py'),
            _entry('ord-sol-doc', 'orders', 'solution', '定时轮询支付网关同步订单', ['doc-sync']),
            _entry('cpn-sol', 'coupons', 'solution', '优惠券按批次扣减', ['guess-src']),
            _entry('cpn-des-code', 'coupons', 'design', '旧钱包入口允许直接覆写券状态', ['inv-1'], impl='coupons/wallet.py'),
            _entry('cpn-des-doc', 'coupons', 'design', '优惠券状态只经事件核销变更', ['doc-coupon']),
        ])
        work['questions'].extend([
            {
                'id': 'q-ord-sol', 'question': '订单支付同步以代码还是文档为准？', 'reason': '文档与实现冲突',
                'impact': '方案待确认', 'neededFrom': '项目负责人', 'scope': scope, 'next': '对齐判定',
                'route': 'both', 'moduleIds': ['orders'], 'entryRefs': ['ord-sol-code@1', 'ord-sol-doc@1'],
                'sourceRefs': ['doc-sync', 'inv-1'], 'relatedQuestionIds': [],
                'answer': {'value': None, 'reason': '待负责人答复', 'sourceRefs': [], 'scope': scope, 'date': stamp},
                'status': 'open', 'statusReason': '', 'resolutionSourceRefs': [],
            },
            {
                'id': 'q-cpn-des', 'question': '优惠券设计以文档还是现存旧入口为准？', 'reason': '文档与实现冲突',
                'impact': '设计待确认', 'neededFrom': '项目负责人', 'scope': scope, 'next': '对齐判定',
                'route': 'both', 'moduleIds': ['coupons'], 'entryRefs': ['cpn-des-code@1', 'cpn-des-doc@1'],
                'sourceRefs': ['doc-coupon', 'inv-1'], 'relatedQuestionIds': [],
                'answer': {'value': None, 'reason': '待负责人答复', 'sourceRefs': [], 'scope': scope, 'date': stamp},
                'status': 'open', 'statusReason': '', 'resolutionSourceRefs': [],
            },
        ])
        work['previousVersion'] = work['snapshotVersion']
        work['snapshotVersion'] += 1
        work_path = bw_dir / 'work.json'
        work_path.write_bytes(encode(work))

        updated_m, updated_t = receive_model_from_work(model, tasks, work_path)
        iid = updated_m['inputs'][-1]['id']
        for eid, ckind in (
            ('proj-sol', 'inferred'),
            ('ord-design', 'inferred'),
            ('ord-sol-code', 'observed'),
            ('ord-sol-doc', 'observed'),
            ('cpn-sol', 'inferred'),
            ('cpn-des-code', 'observed'),
            ('cpn-des-doc', 'observed'),
        ):
            cl = claim_from_entry(updated_m, iid, f'{eid}@1', f'rc-{eid}', kind=ckind)
            if ckind == 'inferred':
                cl['reason'] = 'AI 依据实现结构推演'
            updated_m['claims'].append(cl)

        updated_m['elements'].extend([
            rationale('rationale-project-solution', 'project', 'solution', '项目·方案', ['orders', 'coupons'], ['rc-proj-sol@1']),
            rationale('rationale-orders-design', 'module', 'design', '订单·设计', ['orders'], ['rc-ord-design@1']),
            rationale('rationale-orders-solution', 'module', 'solution', '订单·方案', ['orders'], ['rc-ord-sol-code@1'], conflict_refs=['rc-ord-sol-doc@1']),
            rationale('rationale-coupons-solution', 'module', 'solution', '优惠券·方案', ['coupons'], ['rc-cpn-sol@1']),
            rationale('rationale-coupons-design', 'module', 'design', '优惠券·设计', ['coupons'], ['rc-cpn-des-code@1'], conflict_refs=['rc-cpn-des-doc@1']),
        ])
        for imp in updated_m['impacts']:
            imp['status'] = 'resolved'
            imp['resolutionRefs'] = [ref(updated_m['claims'][0])]
        for ti in updated_t['tasks']:
            ti['status'] = 'completed'
            ti['modelRefs'] = sorted(r for r, o in index(updated_m).items() if ti['moduleId'] in o.get('moduleIds', [o['id']]))
        updated_m = record_semantic_review(
            updated_m, 'rev-rationale-seed', sorted(current_refs(updated_m)),
            executor={'kind': 'author', 'id': 'seed'}, status='passed',
            checks={k: 'passed' for k in REVIEW_CHECKS},
            source_refs=[f'{iid}#owner-1'], reason='seed rationale', unmeasured=[],
        )
        checked(updated_m, updated_t)
        saved_m, _ = save_model(ws, bw_dir / 'model', updated_m, updated_t, model_rev)

        old_files, bp_meta = load_blueprint(ws, bw_dir / 'blueprint')
        cfg = json.loads(old_files['config.json'])
        readiness = [evaluate_readiness(saved_m, build_tolerant_readiness_request(saved_m, ['orders', 'coupons']))]
        bp_files = generate(saved_m, cfg, readiness, [])
        save_blueprint(ws, bw_dir / 'blueprint', bp_files, bp_meta['revision'])

    def test_rationale_decisions_all_modes_rejections_and_business_files_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-rationale'
            initialize_playground(output=ws)
            _seed_workspace_with_orphan_blueprint(ws)
            self._seed_rationale_elements_into_workspace(ws)

            def _business_snapshot() -> dict[str, bytes]:
                snap: dict[str, bytes] = {}
                for p in sorted(ws.rglob('*')):
                    if not p.is_file():
                        continue
                    rel = p.relative_to(ws).as_posix()
                    if rel.startswith(('.boundwright/', '.git/')):
                        continue
                    snap[rel] = p.read_bytes()
                return snap

            before_files = _business_snapshot()
            self.assertIn('docs/sync.md', before_files)
            self.assertIn('orders/service.py', before_files)
            self.assertIn('coupons/wallet.py', before_files)

            # 1) 拒绝路径校验：空载荷、冲突目标直接 confirm、对话通道缺 ownerReply、refine 缺 statement
            with self.assertRaisesRegex(IntentError, '至少包含'):
                create_intent(ws, kind='clarify-understanding', payload={})
            with self.assertRaisesRegex(IntentError, '不支持直接 confirm'):
                create_intent(
                    ws,
                    kind='clarify-understanding',
                    payload={'rationaleDecisions': [{'targetId': 'rationale-orders-solution', 'decision': 'confirm'}]},
                )
            with self.assertRaisesRegex(IntentError, 'ownerReply'):
                create_intent(
                    ws,
                    kind='clarify-understanding',
                    payload={
                        'channel': 'conversation',
                        'rationaleDecisions': [{'targetId': 'rationale-orders-design', 'decision': 'confirm'}],
                    },
                )
            with self.assertRaisesRegex(IntentError, 'ownerReply'):
                create_intent(
                    ws,
                    kind='clarify-understanding',
                    payload={
                        'rationaleDecisions': [{'targetId': 'rationale-orders-solution', 'decision': 'adopt-code'}],
                    },
                )
            with self.assertRaisesRegex(IntentError, 'statement'):
                create_intent(
                    ws,
                    kind='clarify-understanding',
                    payload={
                        'rationaleDecisions': [{
                            'targetId': 'rationale-coupons-solution',
                            'decision': 'refine',
                            'ownerReply': '改成预占锁',
                        }],
                    },
                )

            initial_list = list_rationale_items(ws, pending_only=True)
            self.assertEqual(5, initial_list['summary']['pendingCount'])

            # 2) defer 暂缓：记录暂缓原因但不改变脉络状态与待确认计数
            defer_intent = create_intent(
                ws,
                kind='clarify-understanding',
                payload={
                    'channel': 'conversation',
                    'rationaleDecisions': [{
                        'targetId': 'rationale-project-solution',
                        'decision': 'defer',
                        'ownerReply': '整体方案等架构评审后再定',
                    }],
                },
            )
            res_defer = apply_intent(ws, defer_intent['intentId'])
            self.assertEqual('completed', res_defer['status'])
            self.assertEqual(5, res_defer['result']['remainingPendingRationaleCount'])
            proj_after_defer = list_rationale_items(ws)['project']['approach']
            self.assertEqual('inferred', proj_after_defer['status'])

            # 3) UI 一键 confirm（推测项）：状态转 confirmed，待确认减少，推送 snapshot.updated
            confirm_intent = create_intent(
                ws,
                kind='clarify-understanding',
                payload={
                    'channel': 'ui',
                    'rationaleDecisions': [{'targetId': 'rationale-orders-design', 'decision': 'confirm'}],
                },
            )
            res_confirm = apply_intent(ws, confirm_intent['intentId'])
            self.assertEqual(4, res_confirm['result']['remainingPendingRationaleCount'])
            self.assertTrue(
                any(p['kind'] == 'rationale-confirmed' for p in res_confirm['result']['blueprintDiff']['progress'])
            )

            # 4) 对话通道集中回写 refine + adopt-code（标过期文档）+ adopt-doc（标计划清理代码单元）
            decisions_path = Path(tmp) / 'decisions.json'
            decisions_path.write_text(
                json.dumps([
                    {
                        'targetId': 'rationale-coupons-solution',
                        'decision': 'refine',
                        'statement': '优惠券核销采用预占锁加幂等扣减',
                        'ownerReply': '不是按批次，是预占锁加幂等扣减',
                    },
                    {
                        'targetId': 'rationale-orders-solution',
                        'decision': 'adopt-code',
                        'ownerReply': '现在走支付回调幂等对账，docs/sync.md 是老文档已过期',
                        'staleDocPaths': ['docs/sync.md'],
                    },
                    {
                        'targetId': 'rationale-coupons-design',
                        'decision': 'adopt-doc',
                        'ownerReply': '以文档设计为准，钱包旧直改分支准备清理',
                        'cleanupUnitIds': ['coupons-core'],
                    },
                ], ensure_ascii=False),
                encoding='utf-8',
            )
            res_batch = resolve_rationale_decisions_file(ws, decisions_path)
            self.assertEqual('completed', res_batch['status'])
            # 仅剩 1 条此前 defer 的项目方案保持待确认
            self.assertEqual(1, res_batch['result']['remainingPendingRationaleCount'])
            self.assertEqual(1, res_batch['result']['staleDocCount'])
            self.assertEqual(1, res_batch['result']['residueCount'])
            diff_kinds = {p['kind'] for p in res_batch['result']['blueprintDiff']['progress']}
            self.assertIn('doc-stale-isolated', diff_kinds)
            self.assertIn('rationale-confirmed', diff_kinds)

            final_rat = list_rationale_items(ws)
            mods_by_id = {m['moduleId']: m for m in final_rat['modules']}
            self.assertEqual('confirmed', mods_by_id['orders']['design']['status'])
            self.assertEqual('confirmed', mods_by_id['orders']['solution']['status'])
            self.assertEqual(['docs/sync.md'], [p for d in mods_by_id['orders']['implementation']['staleDocs'] for p in d['paths']])
            self.assertEqual('优惠券核销采用预占锁加幂等扣减', mods_by_id['coupons']['solution']['statement'])
            self.assertEqual('confirmed', mods_by_id['coupons']['design']['status'])
            self.assertIn('事件核销', mods_by_id['coupons']['design']['statement'])
            self.assertEqual(['coupons-core'], [r['unitId'] for r in mods_by_id['coupons']['implementation']['residues']])

            events = read_live_events(ws)
            self.assertTrue(any(e['type'] == 'snapshot.updated' for e in events))

            # 5) 定性与动刀分离：业务仓全部文件（含过期文档 docs/sync.md 与残留代码 coupons/wallet.py）逐字节不变
            self.assertEqual(before_files, _business_snapshot())

    def _rewrite_blueprint_with_legacy_template(self, ws: Path, marker: str = '<!-- legacy-template-v0.9 -->') -> int:
        """在受控旧版模板下生成并原子提交一份带有效 commit.json 摘要的历史蓝图快照。"""
        ensure_module_scripts_on_path('understanding-model', 'document-expression')
        import expression_visuals
        from document_expression_api import generate, save_blueprint

        bp_dir = ws / '.boundwright/blueprint'
        cur_ptr = json.loads((bp_dir / 'CURRENT.json').read_text(encoding='utf-8'))
        snap_dir = bp_dir / cur_ptr['directory']
        model = json.loads((snap_dir / 'model.json').read_text(encoding='utf-8'))
        cfg = json.loads((snap_dir / 'config.json').read_text(encoding='utf-8'))
        readiness = json.loads((snap_dir / 'readiness.json').read_text(encoding='utf-8'))
        decisions = json.loads((snap_dir / 'decisions.json').read_text(encoding='utf-8'))

        legacy_tpl = ws.parent / f'legacy-tpl-{cur_ptr["revision"]}.html'
        legacy_tpl.write_text(
            expression_visuals.TEMPLATE_PATH.read_text(encoding='utf-8') + f'\n{marker}\n',
            encoding='utf-8',
        )
        with mock.patch.object(expression_visuals, 'TEMPLATE_PATH', legacy_tpl):
            legacy_files = generate(model, cfg, readiness, decisions)
            meta = save_blueprint(ws, bp_dir, legacy_files, int(cur_ptr['revision']))
        return int(meta['revision'])

    def test_rationale_resolve_and_apply_succeed_on_legacy_template_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-legacy-upgrade'
            initialize_playground(output=ws)
            _seed_workspace_with_orphan_blueprint(ws)
            self._seed_rationale_elements_into_workspace(ws)
            legacy_rev = self._rewrite_blueprint_with_legacy_template(ws)

            # 1) 旧模板历史快照下执行 bw rationale resolve --json 必须无阻断通过并刷新至新模板快照
            decisions_path = Path(tmp) / 'legacy-rationale.json'
            decisions_path.write_text(
                json.dumps([
                    {
                        'targetId': 'rationale-orders-design',
                        'decision': 'confirm',
                        'ownerReply': '确认取消前校验支付状态设计',
                    },
                ], ensure_ascii=False),
                encoding='utf-8',
            )
            p_rat = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'rationale', 'resolve',
                    '--file', str(decisions_path), '--workspace', str(ws), '--json',
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_rat.returncode, p_rat.stdout + p_rat.stderr)
            rat_data = json.loads(p_rat.stdout)
            self.assertEqual('completed', rat_data['status'])
            self.assertGreater(rat_data['result']['blueprintRevision'], legacy_rev)

            # 2) 再次回置旧模板快照后执行 bw apply（approve-and-harden 写入治理挡位）也必须无阻断通过
            legacy_rev2 = self._rewrite_blueprint_with_legacy_template(ws, marker='<!-- legacy-template-v0.95 -->')
            gov_intent = create_intent(
                ws,
                kind='approve-and-harden',
                target_modules=['orders'],
                payload={
                    'decisions': [
                        {'moduleId': 'orders', 'level': 'L2', 'owner': 'Owner', 'reason': '升级订单硬化挡位'},
                    ],
                },
            )
            p_app = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'apply', gov_intent['intentId'],
                    '--workspace', str(ws), '--json',
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_app.returncode, p_app.stdout + p_app.stderr)
            app_data = json.loads(p_app.stdout)
            self.assertEqual('completed', app_data['status'])
            self.assertGreater(app_data['result']['executionPacket']['decisionsApplied']['blueprintRevision'], legacy_rev2)

    def test_model_error_marks_intent_failed_and_cli_json_returns_structured_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-model-err'
            initialize_playground(output=ws)
            _seed_workspace_with_orphan_blueprint(ws)
            self._seed_rationale_elements_into_workspace(ws)

            # 真实磁盘手改快照文件，触发底层 load_blueprint 抛出 ModelError
            bp_dir = ws / '.boundwright/blueprint'
            cur_ptr = json.loads((bp_dir / 'CURRENT.json').read_text(encoding='utf-8'))
            tampered_index = bp_dir / cur_ptr['directory'] / 'index.md'
            tampered_index.write_bytes(tampered_index.read_bytes() + b'\n<!-- tampered-on-disk -->\n')

            # 1) bw rationale resolve --json 遇 ModelError：意图单落盘为 failed，CLI 输出结构化 JSON 且无 Traceback
            decisions_path = Path(tmp) / 'tampered-rationale.json'
            decisions_path.write_text(
                json.dumps([
                    {
                        'targetId': 'rationale-orders-design',
                        'decision': 'confirm',
                        'ownerReply': '确认设计',
                    },
                ], ensure_ascii=False),
                encoding='utf-8',
            )
            p_rat = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'rationale', 'resolve',
                    '--file', str(decisions_path), '--workspace', str(ws), '--json',
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(1, p_rat.returncode, p_rat.stdout + p_rat.stderr)
            self.assertNotIn('Traceback', p_rat.stdout + p_rat.stderr)
            rat_err = json.loads(p_rat.stdout)
            self.assertEqual('error', rat_err['status'])
            self.assertIn('摘要改变', rat_err['error'])
            rat_intents = list_intents(ws)
            self.assertEqual(1, len(rat_intents))
            self.assertEqual('failed', rat_intents[0]['status'])
            self.assertIn('摘要改变', rat_intents[0].get('error', ''))

            # 2) bw apply --json 遇 _apply_decisions_to_blueprint 的 ModelError：意图单同样转为 failed 且返回结构化 JSON
            gov_intent = create_intent(
                ws,
                kind='approve-and-harden',
                target_modules=['orders'],
                payload={
                    'decisions': [
                        {'moduleId': 'orders', 'level': 'L2', 'owner': 'Owner', 'reason': '升级硬化'},
                    ],
                },
            )
            p_app = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'apply', gov_intent['intentId'],
                    '--workspace', str(ws), '--json',
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(1, p_app.returncode, p_app.stdout + p_app.stderr)
            self.assertNotIn('Traceback', p_app.stdout + p_app.stderr)
            app_err = json.loads(p_app.stdout)
            self.assertEqual('error', app_err['status'])
            self.assertIn('摘要改变', app_err['error'])
            reloaded = load_intent(ws, gov_intent['intentId'])
            self.assertEqual('failed', reloaded['status'])
            self.assertIn('摘要改变', reloaded.get('error', ''))


if __name__ == '__main__':
    unittest.main()
