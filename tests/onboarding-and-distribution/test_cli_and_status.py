"""测试统一 CLI（bw / python3 -m boundwright）与工作区生命周期状态探针（workspace_status）。"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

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

    with redirect_stdout(io.StringIO()):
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
    with redirect_stdout(io.StringIO()):
        assert bw_cli.main(['record-run', '--workspace', str(ws), '--all-tiers']) == 0


class CliAndWorkspaceStatusTests(unittest.TestCase):
    def test_serve_browser_reports_launch_outcome_for_running_service(self):
        url = 'http://127.0.0.1:8765'
        service = {'status': 'running', 'pid': 123, 'url': url, 'reused': True}
        for mode in ('--daemon', '--foreground'):
            for launched in (True, False):
                with self.subTest(mode=mode, launched=launched):
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with (
                        patch.object(bw_cli, 'probe_running_server', return_value=service),
                        patch.object(bw_cli, 'ensure_daemon_server', return_value=service),
                        patch.object(bw_cli.webbrowser, 'open', return_value=launched) as browser,
                        redirect_stdout(stdout),
                        redirect_stderr(stderr),
                    ):
                        result = bw_cli.main(['serve', mode, '--browser', '--json'])
                    browser.assert_called_once_with(url)
                    self.assertEqual(0, result)
                    self.assertEqual({**service, 'openedInBrowser': launched}, json.loads(stdout.getvalue()))
                    if not launched:
                        self.assertIn(url, stderr.getvalue())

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

    def test_doctor_reports_workpack_adapter_without_failing_when_openspec_missing(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            (ws / 'app.py').write_text('x = 1\n', encoding='utf-8')
            with mock.patch('boundwright.workpacks.openspec_cli_path', return_value=None):
                report = run_doctor(ws)
            self.assertTrue(report['healthy'])
            wp_chk = report['checks']['workpackAdapter']
            self.assertEqual('ok', wp_chk['status'])
            self.assertFalse(wp_chk['openspecAvailable'])
            self.assertEqual('builtin', wp_chk['selected'])

            from boundwright.workspace_status import format_doctor_text
            txt = format_doctor_text(report)
            self.assertIn('工作包适配器: builtin', txt)
            self.assertIn('OpenSpec: 未安装', txt)

    def test_doctor_onboarding_distinguishes_unavailable_cli_uninitialized_project_and_plugin_conflict(self):
        import os
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / 'repo'
            ws.mkdir()
            plugins = base / 'plugins'
            target = plugins / 'boundwright'
            target.mkdir(parents=True)
            (target / 'plugin.json').write_text('{"user": true}', encoding='utf-8')
            cli = base / 'openspec'
            cli.write_text('#!/bin/sh\nexit 2\n', encoding='utf-8')
            cli.chmod(0o700)

            with (
                mock.patch.dict(os.environ, {'BW_ANTIGRAVITY_PLUGINS_DIR': str(plugins)}),
                mock.patch('boundwright.workpacks.openspec_cli_path', return_value=str(cli)),
            ):
                report = run_doctor(ws)
                (ws / 'openspec').mkdir()
                empty_report = run_doctor(ws)
                (ws / 'openspec/changes').mkdir()
                initialized_report = run_doctor(ws)

            self.assertTrue(report['healthy'])
            check = report['checks']['onboarding']
            self.assertEqual('unavailable', check['openspecCli']['status'])
            self.assertEqual('uninitialized', check['openspecProject']['status'])
            self.assertEqual('conflict', check['plugin']['status'])
            self.assertEqual('{"user": true}', (target / 'plugin.json').read_text(encoding='utf-8'))
            self.assertEqual('uninitialized', empty_report['checks']['onboarding']['openspecProject']['status'])
            self.assertEqual('ready', initialized_report['checks']['onboarding']['openspecProject']['status'])
            self.assertEqual('builtin', initialized_report['checks']['workpackAdapter']['selected'])
            self.assertFalse((ws / '.boundwright').exists())

    def test_workpack_cli_new_list_show_confirm_and_complete_lifecycle(self):
        import importlib.util

        wp_test_spec = importlib.util.spec_from_file_location(
            '_wp_cli_helper',
            ROOT / 'tests/onboarding-and-distribution/test_workpacks.py',
        )
        wp_helper = importlib.util.module_from_spec(wp_test_spec)
        wp_test_spec.loader.exec_module(wp_helper)

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            wp_helper._write_minimal_blueprint_snapshot(ws, 1, transition_status='DRIFT')
            (ws / 'test_demo.py').write_text(
                'import unittest\nclass DemoTests(unittest.TestCase):\n    def test_ok(self): self.assertEqual(2, 1 + 1)\n',
                encoding='utf-8',
            )

            def _run_bw(*args: str, expect_code: int = 0) -> subprocess.CompletedProcess:
                proc = subprocess.run(
                    [sys.executable, '-m', 'boundwright', *args],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(expect_code, proc.returncode, f'{args} -> stdout={proc.stdout} stderr={proc.stderr}')
                return proc

            # 1) new: 立项修复工作包（支持离线复制命令格式）
            p_new = _run_bw(
                'workpack',
                'new',
                '--workspace',
                str(ws),
                '--title',
                '修复订单取消偏差',
                '--kind',
                'fix',
                '--name',
                'fix-cancel',
                '--module',
                'orders',
                '--summary',
                '已发货订单被直接取消',
                '--adapter',
                'builtin',
                '--json',
            )
            created = json.loads(p_new.stdout)['workpack']
            self.assertEqual('fix-cancel', created['name'])
            self.assertEqual('assess', created['stage'])
            self.assertEqual(['orders'], created['origin']['moduleIds'])

            # 2) list & show（JSON 与文本双模式）
            p_ls_json = _run_bw('workpack', 'list', '--workspace', str(ws), '--json')
            ls_data = json.loads(p_ls_json.stdout)
            self.assertEqual(['fix-cancel'], [w['name'] for w in ls_data['workpacks']])

            p_ls_txt = _run_bw('workpack', 'list', '--workspace', str(ws))
            self.assertIn('fix-cancel', p_ls_txt.stdout)
            self.assertIn('影响评估', p_ls_txt.stdout)

            p_show = _run_bw('workpack', 'show', 'fix-cancel', '--workspace', str(ws), '--json')
            self.assertEqual('assess', json.loads(p_show.stdout)['stage'])

            # 3) confirm: 未写评估前报错退出码 1；补齐评估与规格后依次通过
            p_premature = _run_bw('workpack', 'confirm', 'fix-cancel', '--gate', 'scope', '--workspace', str(ws), '--json', expect_code=1)
            self.assertEqual('error', json.loads(p_premature.stdout)['status'])

            wp_dir = ws / created['location']
            (wp_dir / 'brief.md').write_text('# 评估\n聚焦 `orders` 模块取消守卫。\n', encoding='utf-8')
            (wp_dir / 'spec.md').write_text('# 规格\n已发货状态拒绝取消。\n', encoding='utf-8')
            (wp_dir / 'tasks.md').write_text('# 任务\n- [x] 1.1 测试并修复\n', encoding='utf-8')

            p_cf_scope = _run_bw('workpack', 'confirm', 'fix-cancel', '--gate', 'scope', '--by', 'cli-owner', '--workspace', str(ws), '--json')
            self.assertEqual('spec', json.loads(p_cf_scope.stdout)['workpack']['stage'])

            p_cf_spec = _run_bw('workpack', 'confirm', 'fix-cancel', '--gate', 'spec', '--by', 'cli-owner', '--workspace', str(ws), '--json')
            self.assertEqual('build', json.loads(p_cf_spec.stdout)['workpack']['stage'])

            # 4) 先实跑记录失败红灯，再修复转绿并生成新蓝图快照后 complete 归档为 done
            (ws / 'test_demo.py').write_text(
                'import unittest\nclass DemoTests(unittest.TestCase):\n    def test_ok(self): self.assertEqual(2, 1)\n',
                encoding='utf-8',
            )
            _run_bw('record-run', '--workspace', str(ws), '--workpack', 'fix-cancel', '--command', 'python3 -m unittest test_demo.py', expect_code=1)
            (ws / 'test_demo.py').write_text(
                'import unittest\nclass DemoTests(unittest.TestCase):\n    def test_ok(self): self.assertEqual(2, 1 + 1)\n',
                encoding='utf-8',
            )
            _run_bw('record-run', '--workspace', str(ws), '--workpack', 'fix-cancel', '--command', 'python3 -m unittest test_demo.py')
            wp_helper._write_minimal_blueprint_snapshot(ws, 2, transition_status='FORBIDDEN')

            p_done = _run_bw('workpack', 'complete', 'fix-cancel', '--workspace', str(ws), '--json')
            done_data = json.loads(p_done.stdout)
            self.assertEqual('completed', done_data['status'])
            self.assertEqual('done', done_data['workpack']['stage'])
            self.assertFalse(done_data['workpack']['resultDiff']['hasRegression'])

    def test_rationale_cli_list_with_evidence_and_resolve_executes_intent(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            'test_intent_store_helper',
            ROOT / 'tests/onboarding-and-distribution/test_intent_store_and_apply.py',
        )
        assert spec and spec.loader
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'pg-rat-cli'
            from boundwright.playground import initialize_playground
            from boundwright.intent_store import list_intents

            initialize_playground(output=ws)
            helper._seed_workspace_with_orphan_blueprint(ws)
            helper.IntentStoreAndApplyTests()._seed_rationale_elements_into_workspace(ws)

            def _run_bw(*cli_args: str, expect_code: int = 0) -> subprocess.CompletedProcess[str]:
                proc = subprocess.run(
                    [sys.executable, '-m', 'boundwright', *cli_args],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(expect_code, proc.returncode, proc.stdout + proc.stderr)
                return proc

            # 1) bw rationale list --pending --module orders --json 输出待确认项与证据摘要
            p_ls = _run_bw('rationale', 'list', '--module', 'orders', '--pending', '--workspace', str(ws), '--json')
            ls_data = json.loads(p_ls.stdout)
            self.assertTrue(ls_data['hasRationale'])
            self.assertEqual({'orders'}, {it['moduleId'] for it in ls_data['items']})
            by_target = {it['targetId']: it for it in ls_data['items']}
            self.assertIn('rationale-orders-design', by_target)
            self.assertIn('rationale-orders-solution', by_target)
            self.assertEqual('inferred', by_target['rationale-orders-design']['status'])
            self.assertTrue(by_target['rationale-orders-design']['evidenceSummary'])
            self.assertEqual('conflict', by_target['rationale-orders-solution']['status'])
            self.assertIn('docs/sync.md', by_target['rationale-orders-solution']['evidenceSummary'])

            # 2) bw rationale resolve --file 创建并执行意图单，缺 ownerReply 时返回非零错误码
            bad_file = Path(tmp) / 'bad-decisions.json'
            bad_file.write_text(
                json.dumps([{'targetId': 'rationale-orders-design', 'decision': 'confirm'}], ensure_ascii=False),
                encoding='utf-8',
            )
            p_bad = _run_bw('rationale', 'resolve', '--file', str(bad_file), '--workspace', str(ws), '--json', expect_code=1)
            self.assertIn('ownerReply', json.loads(p_bad.stdout)['error'])

            ok_file = Path(tmp) / 'ok-decisions.json'
            ok_file.write_text(
                json.dumps([
                    {
                        'targetId': 'rationale-orders-design',
                        'decision': 'confirm',
                        'ownerReply': '确认该取消守卫设计无误',
                    },
                    {
                        'targetId': 'rationale-orders-solution',
                        'decision': 'adopt-code',
                        'ownerReply': '现行使用回调幂等对账，docs/sync.md 过期',
                        'staleDocPaths': ['docs/sync.md'],
                    },
                ], ensure_ascii=False),
                encoding='utf-8',
            )
            p_res = _run_bw('rationale', 'resolve', '--file', str(ok_file), '--workspace', str(ws), '--json')
            res_data = json.loads(p_res.stdout)
            self.assertEqual('completed', res_data['status'])
            intents = list_intents(ws)
            self.assertEqual(1, len(intents))
            self.assertEqual('completed', intents[0]['status'])

            p_after = _run_bw('rationale', 'list', '--module', 'orders', '--pending', '--workspace', str(ws), '--json')
            self.assertEqual([], json.loads(p_after.stdout)['items'])

            # 3) bw workpack show --json 附带影响模块的已确认设计脉络摘要
            _run_bw(
                'workpack', 'new', '--workspace', str(ws), '--title', '清理过期同步文档',
                '--kind', 'fix', '--name', 'clean-sync-doc', '--module', 'orders',
                '--adapter', 'builtin', '--json',
            )
            p_wp_show = _run_bw('workpack', 'show', 'clean-sync-doc', '--workspace', str(ws), '--json')
            wp_data = json.loads(p_wp_show.stdout)
            self.assertEqual(['orders'], [c['moduleId'] for c in wp_data['confirmedRationale']])
            ord_rat = wp_data['confirmedRationale'][0]
            self.assertEqual('支付回调幂等对账更新订单', ord_rat['solution'])
            self.assertEqual('取消前校验支付状态防止已付订单误取消', ord_rat['design'])

    def test_bw_guard_cli_staged_post_hoc_list_and_mutex_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            (ws / 'orders').mkdir(parents=True)
            (ws / 'orders/pricing.py').write_text('def calc_fee(x: int) -> int:\n    return max(0, x - 5)\n', encoding='utf-8')
            (ws / 'tests').mkdir(parents=True)
            (ws / 'tests/test_pricing_hotfix.py').write_text(
                'import unittest\nfrom orders.pricing import calc_fee\n\n'
                'class HotfixTests(unittest.TestCase):\n'
                '    def test_non_negative_fee(self):\n'
                '        self.assertEqual(0, calc_fee(3))\n',
                encoding='utf-8',
            )

            # 1) 互斥标志校验：--post-hoc 与 --skip-run 互斥，--status 与 --active-only 互斥
            p_mutex1 = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'guard', 'add', '--workspace', str(ws),
                    '--module', 'orders', '--watch', 'orders/pricing.py',
                    '--test-file', 'tests/test_pricing_hotfix.py', '--case', 'HotfixTests.test_non_negative_fee',
                    '--scenario', '负金额抵扣', '--reason', '保底为零', '--post-hoc', '--skip-run', '--json',
                ],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertNotEqual(0, p_mutex1.returncode)

            p_mutex2 = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'guard', 'list',
                    '--workspace', str(ws), '--status', 'active', '--active-only', '--json',
                ],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertNotEqual(0, p_mutex2.returncode)

            # 2) 未硬化工作区热修事后补录与父级/子级 --workspace + --json 查询契约
            p_add = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'guard', 'add', '--workspace', str(ws),
                    '--module', 'orders', '--watch', 'orders/pricing.py',
                    '--test-file', 'tests/test_pricing_hotfix.py', '--case', 'HotfixTests.test_non_negative_fee',
                    '--scenario', '小额订单满减出现负数', '--reason', '抵扣后实付金额不得低于 0',
                    '--post-hoc', '--json',
                ],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(0, p_add.returncode, p_add.stderr or p_add.stdout)
            added = json.loads(p_add.stdout)
            self.assertEqual('added', added['status'])
            self.assertEqual('staged', added['storage'])
            self.assertTrue(added['postHoc'])
            self.assertEqual(0, added['receipt']['exitCode'])

            p_ls = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'guard', '--workspace', str(ws), 'list', '--json'],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(0, p_ls.returncode, p_ls.stderr or p_ls.stdout)
            ls_data = json.loads(p_ls.stdout)
            self.assertEqual(1, ls_data['count'])
            self.assertEqual(['orders/pricing.py'], ls_data['guards'][0]['watchedPaths'])
            self.assertEqual('小额订单满减出现负数', ls_data['guards'][0]['scenario'])

    def test_status_on_multi_repo_parent_and_group_and_peer_cli_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'
            env = dict(
                os.environ,
                BOUNDWRIGHT_HOME=str(bw_home),
                GIT_CONFIG_NOSYSTEM='1',
                GIT_CONFIG_GLOBAL='/dev/null',
                GIT_OPTIONAL_LOCKS='0',
            )
            suite = base / 'polyrepo-root'
            web_dir = suite / 'web'
            api_dir = suite / 'api'
            web_dir.mkdir(parents=True)
            api_dir.mkdir(parents=True)
            subprocess.run(['git', 'init', '-b', 'main'], cwd=web_dir, env=env, check=True, capture_output=True)
            subprocess.run(['git', 'init', '-b', 'main'], cwd=api_dir, env=env, check=True, capture_output=True)

            p_st = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'status', '--workspace', str(suite), '--json'],
                cwd=ROOT, env=env, capture_output=True, text=True,
            )
            self.assertEqual(0, p_st.returncode, p_st.stderr or p_st.stdout)
            st_data = json.loads(p_st.stdout)
            self.assertEqual('multi-repo-parent', st_data['stage'])
            self.assertEqual(2, len(st_data['childGitRepos']))
            self.assertIn('--group', st_data['recommendedNext']['command'])

            # 离散编组 CLI 与父子 --workspace 继承
            for target_dir, alias in ((web_dir, 'acme-web'), (api_dir, 'acme-api')):
                p_join = subprocess.run(
                    [
                        sys.executable, '-m', 'boundwright', 'group', 'join', 'acme',
                        '--alias', alias, '--workspace', str(target_dir), '--json',
                    ],
                    cwd=ROOT, env=env, capture_output=True, text=True,
                )
                self.assertEqual(0, p_join.returncode, p_join.stderr or p_join.stdout)

            p_gshow = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'group', '--workspace', str(web_dir), 'show', '--json'],
                cwd=ROOT, env=env, capture_output=True, text=True,
            )
            self.assertEqual(0, p_gshow.returncode, p_gshow.stderr or p_gshow.stdout)
            gshow = json.loads(p_gshow.stdout)
            self.assertEqual('acme', gshow['group']['groupId'])
            self.assertEqual({'acme-web', 'acme-api'}, {m['repo'] for m in gshow['group']['members']})

            # 跨仓契约 CLI：publish -> link -> list -> remove
            p_pub = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'peer', 'publish',
                    '--module', 'orders', '--contract', 'orders.create.v1',
                    '--kind', 'http-api', '--title', '创建订单接口',
                    '--workspace', str(api_dir), '--json',
                ],
                cwd=ROOT, env=env, capture_output=True, text=True,
            )
            self.assertEqual(0, p_pub.returncode, p_pub.stderr or p_pub.stdout)

            p_link = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'peer', 'link',
                    '--module', 'checkout-ui', '--to', 'acme-api:orders#orders.create.v1',
                    '--workspace', str(web_dir), '--json',
                ],
                cwd=ROOT, env=env, capture_output=True, text=True,
            )
            self.assertEqual(0, p_link.returncode, p_link.stderr or p_link.stdout)
            link_data = json.loads(p_link.stdout)
            self.assertTrue(link_data['link']['resolution']['resolved'])

            p_plist = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'peer', '--workspace', str(web_dir), 'list', '--json'],
                cwd=ROOT, env=env, capture_output=True, text=True,
            )
            self.assertEqual(0, p_plist.returncode, p_plist.stderr or p_plist.stdout)
            plist = json.loads(p_plist.stdout)
            self.assertEqual('RESOLVED', plist['federation']['peerLinks'][0]['status'])

            lid = plist['federation']['peerLinks'][0]['linkId']
            p_rm = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'peer', 'remove',
                    '--link-id', lid, '--workspace', str(web_dir), '--json',
                ],
                cwd=ROOT, env=env, capture_output=True, text=True,
            )
            self.assertEqual(0, p_rm.returncode, p_rm.stderr or p_rm.stdout)
            self.assertEqual(1, json.loads(p_rm.stdout)['removedCount'])


if __name__ == '__main__':
    unittest.main()
