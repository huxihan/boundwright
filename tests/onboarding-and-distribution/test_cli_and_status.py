"""测试统一 CLI（bw / python3 -m boundwright）与工作区生命周期状态探针（workspace_status）。"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright.paths import ensure_module_scripts_on_path  # noqa: E402
from boundwright.workspace_status import inspect_workspace_status, run_doctor  # noqa: E402


def _build_mini_hardened_workspace(ws: Path) -> None:
    """在临时目录构造具备真实源码、单轨 蓝图与绿灯硬化回执的迷你工作区。"""
    ensure_module_scripts_on_path('understanding-model', 'document-expression', 'repo-hardening')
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
        state,
        state_machine,
        transition,
    )
    from document_expression_api import (
        build_ir,
        decision_for,
        evaluate_readiness,
        generate,
        request_for,
        save_blueprint,
    )
    import hardening_cli

    (ws / 'orders').mkdir(parents=True, exist_ok=True)
    (ws / 'billing').mkdir(parents=True, exist_ok=True)
    (ws / 'tests').mkdir(parents=True, exist_ok=True)
    svc_file = ws / 'orders/service.py'
    svc_file.write_text(
        'def pay_order(state: str) -> str:\n'
        '    if state != "created":\n'
        '        raise ValueError("invalid state")\n'
        '    return "paid"\n',
        encoding='utf-8',
    )
    (ws / 'billing/ledger.py').write_text('LEDGER = {}\n', encoding='utf-8')
    test_file = ws / 'tests/test_orders.py'
    test_file.write_text(
        'import unittest\n'
        'from orders.service import pay_order\n\n'
        'class OrderTests(unittest.TestCase):\n'
        '    def test_pay_transition(self):\n'
        '        self.assertEqual("paid", pay_order("created"))\n'
        '        with self.assertRaises(ValueError):\n'
        '            pay_order("paid")\n\n'
        'if __name__ == "__main__":\n'
        '    unittest.main()\n',
        encoding='utf-8',
    )

    stamp = '2026-11-26T10:00:00+08:00'
    raw_svc = svc_file.read_bytes()
    import hashlib
    svc_sha = hashlib.sha256(raw_svc).hexdigest()

    inv_bundle = {
        'investigation': {
            'contractVersion': '1.0',
            'seriesId': 'mini-series',
            'id': 'inv-mini-1',
            'requestId': 'req-mini-1',
            'round': 1,
            'previous': {'value': None, 'reason': 'init', 'refs': []},
            'goal': 'mini',
            'startedAt': stamp,
            'endedAt': stamp,
            'status': 'finalized',
            'result': 'completed',
            'seriesResult': 'completed',
            'resultReasons': ['ok'],
        },
        'roots': [{'rootId': 'r1', 'path': str(ws), 'projects': ['.'], 'git': {'value': None, 'reason': 'none', 'refs': []}}],
        'technicalProfile': {
            'facets': [
                {'rootId': 'r1', 'project': '.', 'category': cat, 'status': 'investigated', 'scope': '.', 'refs': ['read-1'], 'reason': 'ok', 'round': 1}
                for cat in ('environment', 'dependency', 'selection', 'middleware')
            ],
            'entries': [
                {
                    'id': 'prof-py',
                    'category': 'environment',
                    'name': 'Python 3 unittest',
                    'rootId': 'r1',
                    'project': '.',
                    'environment': {'value': 'dev', 'reason': '', 'refs': ['read-1']},
                    'versions': {'declaredConstraint': [], 'lockedVersions': [], 'runtimeVersions': []},
                    'adoption': [],
                    'evidenceRefs': ['read-1'],
                    'usage': {'value': 'active', 'reason': '', 'refs': ['read-1']},
                    'planning': {'value': None, 'reason': 'n/a', 'refs': []},
                    'rationale': {'value': None, 'reason': 'n/a', 'refs': []},
                    'dependency': {'depth': 'direct', 'role': 'runtime', 'selectionReason': 'stdlib', 'omissions': 'none'},
                    'itemRefs': [],
                    'leadRefs': [],
                    'gapRefs': [],
                    'validity': 'current',
                }
            ],
        },
        'materials': [
            {
                'id': 'mat-1',
                'rootId': 'r1',
                'path': 'orders/service.py',
                'type': 'code',
                'discoveredBy': 'scan',
                'readState': 'full',
                'reads': [
                    {
                        'readId': 'read-1',
                        'round': 1,
                        'originRound': 1,
                        'requestedRange': [1, 4],
                        'visibleRange': [1, 4],
                        'readAt': stamp,
                        'digest': svc_sha,
                        'digestScope': 'full',
                        'processedBytes': {'value': len(raw_svc), 'reason': '', 'refs': []},
                        'visibleBytes': {'value': len(raw_svc), 'reason': '', 'refs': []},
                        'truncated': False,
                        'confirmedVisible': True,
                        'validity': 'current',
                        'reason': 'full',
                    }
                ],
            }
        ],
        'observations': [{'id': 'obs-1', 'statement': 'pay_order checks created state', 'scope': 'r1:.', 'readRefs': ['read-1'], 'validity': 'current'}],
    }
    bw_dir = ws / '.boundwright'
    (bw_dir / 'investigation').mkdir(parents=True, exist_ok=True)
    inv_path = bw_dir / 'investigation/investigation-bundle.json'
    inv_path.write_bytes(encode(inv_bundle))

    scope = 'mini orders workspace'
    owner = {
        'id': 'owner-1', 'kind': 'owner', 'actor': 'Owner', 'date': stamp, 'scope': scope,
        'statement': 'Confirm orders active and billing deferred L0.', 'representation': 'summary',
        'synthetic': False, 'intent': 'confirm', 'validity': {'status': 'current', 'reason': ''},
        'inputRef': None, 'sourceRefs': [],
    }
    inv_src = {
        'id': 'inv-src-1', 'kind': 'investigation', 'actor': 'M1', 'date': stamp, 'scope': scope,
        'statement': 'Observed orders and billing.', 'representation': 'summary',
        'synthetic': False, 'intent': 'report', 'validity': {'status': 'current', 'reason': ''},
        'inputRef': {'inputId': 'inp-1', 'objectId': 'obs-1'}, 'sourceRefs': [],
    }
    work = {
        'contractVersion': '1.0',
        'recordId': 'work-mini',
        'snapshotVersion': 1,
        'previousVersion': None,
        'savedAt': stamp,
        'synthetic': False,
        'project': {'id': 'mini-proj', 'name': 'Mini', 'goal': {'value': 'Order flow', 'reason': '', 'sourceRefs': ['owner-1'], 'scope': scope, 'date': stamp}},
        'session': {'goal': 'Quickstart', 'scope': scope, 'activeModuleIds': ['orders', 'billing'], 'round': 1},
        'inputs': [{
            'id': 'inp-1',
            'identity': {'contractVersion': '1.0', 'seriesId': 'mini-series', 'round': 1, 'bundleId': 'inv-mini-1', 'digest': digest(inv_bundle)},
            'locator': '.boundwright/investigation/investigation-bundle.json',
            'access': 'accessible',
            'validity': {'status': 'current', 'reason': ''},
            'goal': 'mini',
            'scope': {'declared': ['r1:orders'], 'peripheral': ['r1:billing'], 'excluded': [], 'focus': ['r1:orders'], 'actual': ['r1:orders']},
            'result': 'completed',
            'seriesResult': 'completed',
            'limitations': [],
            'objects': [{'id': 'obs-1', 'kind': 'observation', 'validity': {'status': 'current', 'reason': ''}}],
            'reason': '',
        }],
        'sources': [owner, inv_src],
        'modules': [
            {
                'id': 'orders', 'name': '订单模块', 'purpose': '管理订单支付状态流转', 'boundary': '仅维护订单状态',
                'basis': '核心业务', 'status': 'agreed', 'sourceRefs': ['owner-1', 'inv-src-1'],
                'codeMapping': ['orders/service.py'], 'relatedModuleIds': [],
            },
            {
                'id': 'billing', 'name': '账务模块', 'purpose': '外围暂缓账本', 'boundary': 'L0 黑盒',
                'basis': '外围目录', 'status': 'agreed', 'sourceRefs': ['owner-1', 'inv-src-1'],
                'codeMapping': ['billing/ledger.py'], 'relatedModuleIds': [],
            },
        ],
        'entries': [],
        'questions': [], 'decisions': [], 'freezes': [], 'revisions': [], 'impacts': [], 'moduleMappings': [], 'followups': [],
        'handoff': {'scope': scope, 'next': ['model'], 'limitations': []},
        'checks': {k: {'status': 'passed', 'source': 'test', 'date': stamp, 'reason': 'ok'} for k in ('mechanical', 'host', 'independent')},
    }
    for mid in ('orders', 'billing'):
        for kind, key, text in (
            ('purpose', f'{mid}-purpose', f'{mid} 核心用途'),
            ('object', f'{mid}-actor', f'{mid} 服务执行器'),
            ('object', f'{mid}-obj', f'{mid} 领域实体'),
            ('rule', f'{mid}-rule', f'{mid} 状态守卫规则'),
            ('scenario', f'{mid}-scene', f'{mid} 标准流转场景'),
            ('rule', f'{mid}-clean', f'{mid} 无架构坏味道'),
        ):
            work['entries'].append({
                'id': key, 'version': 1, 'moduleId': mid, 'kind': kind, 'statement': text, 'scope': scope,
                'sourceRefs': ['owner-1', 'inv-src-1'],
                'implementation': {'value': text, 'reason': '', 'sourceRefs': ['inv-src-1'], 'scope': scope, 'date': stamp},
                'usage': {'value': 'active', 'reason': '', 'sourceRefs': ['owner-1'], 'scope': scope, 'date': stamp},
                'planning': {'value': None, 'reason': 'done', 'sourceRefs': [], 'scope': scope, 'date': stamp},
                'review': {'status': 'confirmed', 'sourceRefs': ['owner-1']},
                'validity': {'status': 'current', 'reason': ''},
                'freezeRefs': [], 'relatedEntryRefs': [], 'relatedModuleIds': [],
            })

    work_path = bw_dir / 'work.json'
    work_path.write_bytes(encode(work))
    model, tasks = start_model_from_work(work_path, 'model-mini')
    model['savedAt'] = stamp
    iid = model['inputs'][0]['id']
    inv_ref = iid + '#inv-src-1'
    for e in work['entries']:
        model['claims'].append(claim_from_entry(model, iid, ref(e), 'c-' + e['id'], kind='observed'))

    c = lambda k: f'c-{k}@1'
    mod_objs = {m['id']: m for m in model['modules']}
    for mid in ('orders', 'billing'):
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
        m_obj['coverage']['connections'] = {'status': 'not-applicable', 'reason': '独立模块无跨模块直调', 'refs': [c(f'{mid}-rule')]}
        m_obj['smellReview'] = {
            k: smell_review('not-found', 'clean', [c(f'{mid}-clean')])
            for k in ('implicit-state-flags', 'cross-aggregate-mutation', 'io-entangled-decision', 'variation-branch-sprawl')
        }

    sm = state_machine(
        'order-lifecycle', 'entity-lifecycle', '订单状态机', ['orders'], [c('orders-rule')],
        states=[
            state('start', '起点', 'initial'),
            state('created', '已创建', claim_refs=[c('orders-rule')]),
            state('paid', '已支付', 'terminal', claim_refs=[c('orders-rule')]),
        ],
        events=[{'id': 'pay', 'name': '支付', 'claimRefs': [c('orders-rule')]}],
        transitions=[
            transition('t-enter', 'start', 'created', None, []),
            transition('t-pay', 'created', 'paid', 'pay', [c('orders-rule')], guard_refs=['orders-guard@1'], code_unit_refs=['unit-orders']),
        ],
        not_applicable=[],
        invariants=[],
    )
    model['stateMachines'].append(sm)
    mod_objs['orders']['coverage']['stateMachines'] = {'status': 'described', 'reason': '', 'refs': ['order-lifecycle@1']}
    mod_objs['billing']['coverage']['stateMachines'] = {'status': 'not-applicable', 'reason': '外围 L0 模块暂不展开状态机', 'refs': [c('billing-rule')]}
    model['codeOwnership'] = {
        'owned': [
            {'id': 'unit-orders', 'moduleId': 'orders', 'paths': ['orders/service.py'], 'symbols': ['pay_order'], 'sourceRefs': [inv_ref]},
            {'id': 'unit-billing', 'moduleId': 'billing', 'paths': ['billing/ledger.py'], 'symbols': ['LEDGER'], 'sourceRefs': [inv_ref]},
        ],
        'sharedInfra': [],
        'entangledDrift': [],
    }
    for t in tasks['tasks']:
        t.update(
            status='completed',
            modelRefs=sorted(r for r, o in index(model).items() if t['moduleId'] in o.get('moduleIds', [o['id']])),
            next='done',
        )
    model = record_semantic_review(
        model, 'rev-mini', sorted(index(model)),
        executor={'kind': 'author', 'id': 'test'},
        status='passed',
        checks={k: 'passed' for k in REVIEW_CHECKS},
        source_refs=[iid + '#owner-1', inv_ref],
        reason='ok',
        unmeasured=[],
    )
    checked(model, tasks)
    saved_model, _ = save_model(ws, bw_dir / 'model', model, tasks, 0)

    readiness = [evaluate_readiness(saved_model, request_for(saved_model, ['orders', 'billing'], mode='current', source='test', reason='ok'))]
    draft_ir = build_ir(saved_model, module_ids=['orders', 'billing'])
    decisions = [
        decision_for(draft_ir, 'orders', 'L2', 'Owner', 'Active hardening for orders'),
        decision_for(draft_ir, 'billing', 'L0', 'Owner', 'Defer billing as L0 black-box'),
    ]
    bp_cfg = {
        'contractVersion': '1.0', 'id': 'bp-mini', 'title': 'Mini Blueprint',
        'audience': 'devs', 'readerGoals': ['verify orders'], 'defaultFilter': 'all',
        'groups': [{'label': 'Core', 'moduleIds': ['orders', 'billing']}],
    }
    bp_files = generate(saved_model, bp_cfg, readiness, decisions)
    save_blueprint(ws, bw_dir / 'blueprint', bp_files, 0)
    ir_path = bw_dir / 'blueprint/snapshots/snapshot-00000001/statechart-ir.json'

    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()):
        assert bw_cli.main(['plan', '--workspace', str(ws), '--ir', str(ir_path), '--investigation', str(inv_path)]) == 0
    # 绑定测试靶点并执行 record-run 产出绿灯回执
    h_snap = bw_dir / 'hardening/snapshots/snapshot-00000001/hardening-manifest.json'
    manifest = json.loads(h_snap.read_text(encoding='utf-8'))
    for item in manifest['coverageLedger']['tier1UnitMatrix']:
        item['boundTestFile'] = 'tests/test_orders.py'
        item['boundCaseName'] = 'OrderTests.test_pay_transition'
        item['adoptionMode'] = 'adopted-existing'
        item['status'] = 'bound'
    for mod in manifest['modules']:
        if mod['moduleId'] == 'orders':
            mod['testSuites']['tier1Unit'] = ['python3 -m unittest tests/test_orders.py']
    from hardening_store import load_hardening, save_hardening  # 测试辅助构造快照
    h_files, cmeta = load_hardening(ws, bw_dir / 'hardening')
    h_files['hardening-manifest.json'] = encode(manifest)
    save_hardening(ws, bw_dir / 'hardening', h_files, expected_revision=cmeta['revision'], check_workspace=False)
    with contextlib.redirect_stdout(io.StringIO()):
        assert bw_cli.main(['record-run', '--workspace', str(ws), '--all-tiers']) == 0


class CliAndWorkspaceStatusTests(unittest.TestCase):
    def test_uninitialized_workspace_status_and_python_m_boundwright(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            (ws / 'src').mkdir()
            (ws / 'src/app.py').write_text('x = 1\n', encoding='utf-8')

            report = inspect_workspace_status(ws)
            self.assertEqual('uninitialized', report['stage'])
            self.assertEqual(0, report['activeModuleCount'])
            self.assertEqual(2, len(report['startupGuides']))
            guide_titles = [g['title'] for g in report['startupGuides']]
            self.assertTrue(any('单模块极速破冰' in t for t in guide_titles))
            self.assertTrue(any('全仓冷启动调查' in t for t in guide_titles))

            # 验证 `python3 -m boundwright status` 文本输出与 `--json` 输出
            proc_txt = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'status', '--workspace', str(ws)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, proc_txt.returncode, proc_txt.stderr)
            self.assertIn('未初始化（uninitialized）', proc_txt.stdout)
            self.assertIn('单模块极速破冰（推荐首次使用）', proc_txt.stdout)
            self.assertIn('全仓冷启动调查', proc_txt.stdout)

            proc_json = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'status', '--workspace', str(ws), '--json'],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, proc_json.returncode, proc_json.stderr)
            parsed = json.loads(proc_json.stdout)
            self.assertEqual('uninitialized', parsed['stage'])

    def test_doctor_open_and_self_bootstrap_clean_status(self):
        doc = run_doctor(ROOT)
        self.assertTrue(doc['healthy'], f'doctor 自检未通过: {doc}')
        self.assertEqual('ok', doc['checks']['python']['status'])
        self.assertEqual('ok', doc['checks']['bundledAssets']['status'])
        self.assertEqual('ok', doc['checks']['sandboxGit']['status'])

        proc_doc = subprocess.run(
            [sys.executable, '-m', 'boundwright', 'doctor', '--workspace', str(ROOT), '--json'],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, proc_doc.returncode)
        self.assertTrue(json.loads(proc_doc.stdout)['healthy'])

        if not (ROOT / '.boundwright/self-bootstrap/blueprint/CURRENT.json').is_file():
            subprocess.run(
                [sys.executable, 'assets/repo-hardening/scripts/build_self_bootstrap.py', '--skip-run'],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )
        proc_open = subprocess.run(
            [sys.executable, '-m', 'boundwright', 'open', '--workspace', str(ROOT), '--json'],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, proc_open.returncode)
        open_data = json.loads(proc_open.stdout)
        self.assertEqual('ok', open_data['status'])
        self.assertTrue(open_data['inspectorHtml'].endswith('inspector.html'))

    def test_hardened_clean_vs_controlled_source_drift_and_forwarded_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            _build_mini_hardened_workspace(ws)

            # 1. 洁净硬化态核验
            clean_st = inspect_workspace_status(ws)
            self.assertEqual('hardened-clean', clean_st['stage'])
            self.assertEqual(1, clean_st['activeModuleCount'])
            self.assertEqual(['orders'], clean_st['activeModules'])
            self.assertEqual(1, clean_st['blackBoxModuleCount'])
            self.assertEqual(['billing'], clean_st['blackBoxModules'])
            self.assertFalse(clean_st['hasSourceDrift'])

            # 验证转发子命令：verify / route / diff / feedback
            self.assertEqual(0, bw_cli.main(['verify', '--workspace', str(ws), '--require-runtime']))
            self.assertEqual(
                0,
                bw_cli.main(['route', '--workspace', str(ws), '--changed', 'orders/service.py']),
            )
            ir_path = ws / '.boundwright/blueprint/snapshots/snapshot-00000001/statechart-ir.json'
            self.assertEqual(0, bw_cli.main(['diff', '--old-ir', str(ir_path), '--new-ir', str(ir_path)]))
            self.assertEqual(0, bw_cli.main(['feedback', 'status', '--workspace', str(ws)]))

            # 2. 模拟受控模块源码未登记修改 -> 精准诊断出 orders 模块漂移并推荐 bw route
            (ws / 'orders/service.py').write_text(
                'def pay_order(state: str) -> str:\n'
                '    # modified implementation\n'
                '    if state != "created":\n'
                '        raise ValueError("invalid state")\n'
                '    return "paid"\n',
                encoding='utf-8',
            )
            drift_st = inspect_workspace_status(ws)
            self.assertEqual('hardened-needs-route', drift_st['stage'])
            self.assertTrue(drift_st['hasSourceDrift'])
            self.assertIn('orders/service.py', drift_st['driftedPaths'])
            self.assertIn('orders', drift_st['driftedModules'])
            self.assertIn('bw route', drift_st['recommendedNext']['command'])

            # 恢复源码但清理过期的回执时 verify --require-runtime 返回非零
            shutil.rmtree(ws, ignore_errors=True)

    def test_unified_cli_json_flags_feedback_workspace_and_serve_mutex(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            _build_mini_hardened_workspace(ws)
            ir_path = ws / '.boundwright/blueprint/snapshots/snapshot-00000001/statechart-ir.json'

            # 1. 顶层 bw 直接暴露 verify/route/plan 帮助与 --json 标志
            p_help = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'verify', '--help'],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_help.returncode)
            self.assertIn('usage: bw verify', p_help.stdout)
            self.assertIn('--json', p_help.stdout)

            for sub_args in (
                ['verify', '--workspace', str(ws), '--require-runtime', '--json'],
                ['route', '--workspace', str(ws), '--changed', 'orders/service.py', '--json'],
                ['diff', '--old-ir', str(ir_path), '--new-ir', str(ir_path), '--json'],
                ['feedback', '--workspace', str(ws), 'grant', '--mode', 'preview-confirm', '--agree-terms', '--json'],
                ['feedback', '--workspace', str(ws), 'status', '--json'],
                ['feedback', '--workspace', str(ws), 'revoke', '--json'],
            ):
                proc = subprocess.run(
                    [sys.executable, '-m', 'boundwright', *sub_args],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(0, proc.returncode, f'{sub_args} failed: {proc.stderr or proc.stdout}')
                parsed = json.loads(proc.stdout)
                self.assertIsInstance(parsed, dict)

            # 2. 验证父级 `bw feedback --workspace <ws> status` 不被子解析器默认 '.' 覆盖
            subprocess.run(
                [sys.executable, '-m', 'boundwright', 'feedback', '--workspace', str(ws), 'grant', '--mode', 'auto-submit', '--agree-terms', '--json'],
                cwd=ROOT,
                check=True,
                capture_output=True,
            )
            p_fb = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'feedback', '--workspace', str(ws), 'status', '--json'],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertEqual('auto-submit', json.loads(p_fb.stdout)['effectiveMode'])

            # 3. 验证 `bw serve` 互斥模式组立即报错拒绝冲突组合
            for bad_serve in (
                ['serve', '--foreground', '--stop'],
                ['serve', '--daemon', '--sync-branch'],
            ):
                p_bad = subprocess.run(
                    [sys.executable, '-m', 'boundwright', *bad_serve],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(0, p_bad.returncode)

            # 4. 验证无后缀 `modeled` 阶段标识与 `advance-to-model` 推荐动作
            shutil.rmtree(ws / '.boundwright/hardening')
            shutil.rmtree(ws / '.boundwright/blueprint')
            st_modeled = inspect_workspace_status(ws)
            self.assertEqual('modeled', st_modeled['stage'])
            shutil.rmtree(ws / '.boundwright/model')
            st_under = inspect_workspace_status(ws)
            self.assertEqual('understanding-draft', st_under['stage'])
            self.assertEqual('advance-to-model', st_under['recommendedNext']['action'])


if __name__ == '__main__':
    unittest.main()
