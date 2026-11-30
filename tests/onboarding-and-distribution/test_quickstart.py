"""测试 boundwright/quickstart.py：聚焦作用域切分、模块 1 会话契约兼容及外围 L0 黑盒目录越界修改机械拦截。"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright.paths import ensure_module_scripts_on_path  # noqa: E402
from boundwright.quickstart import QuickstartError, initialize_quickstart  # noqa: E402
from boundwright.workspace_status import inspect_workspace_status  # noqa: E402


class ScopedQuickstartTests(unittest.TestCase):
    def test_rejects_invalid_focus_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            (ws / 'README.md').write_text('# Demo\n', encoding='utf-8')
            (ws / 'tests').mkdir()

            with self.assertRaises(QuickstartError):
                initialize_quickstart(ws, focus='.')
            with self.assertRaises(QuickstartError):
                initialize_quickstart(ws, focus='../outside')
            with self.assertRaises(QuickstartError):
                initialize_quickstart(ws, focus='missing_dir')
            with self.assertRaises(QuickstartError):
                initialize_quickstart(ws, focus='README.md')
            with self.assertRaises(QuickstartError):
                initialize_quickstart(ws, focus='tests')

    def test_nested_focus_partitions_siblings_into_peripheral_and_blocks_out_of_scope_edits(self):
        ensure_module_scripts_on_path(
            'repository-investigation',
            'understanding-model',
            'document-expression',
            'repo-hardening',
        )
        import investigation_run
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

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            (ws / 'src/orders').mkdir(parents=True)
            (ws / 'src/billing').mkdir(parents=True)
            (ws / 'src/inventory').mkdir(parents=True)
            (ws / 'workers').mkdir(parents=True)
            (ws / 'tests').mkdir(parents=True)

            (ws / 'pyproject.toml').write_text('[project]\nname = "shop"\nversion = "0.1.0"\n', encoding='utf-8')
            orders_py = ws / 'src/orders/service.py'
            orders_py.write_text(
                'def confirm_order(status: str) -> str:\n'
                '    if status != "pending":\n'
                '        raise ValueError("bad status")\n'
                '    return "confirmed"\n',
                encoding='utf-8',
            )
            billing_py = ws / 'src/billing/invoice.py'
            billing_py.write_text('def charge():\n    return True\n', encoding='utf-8')
            (ws / 'src/inventory/stock.py').write_text('STOCK = {}\n', encoding='utf-8')
            (ws / 'workers/cron.py').write_text('CRON = True\n', encoding='utf-8')
            test_py = ws / 'tests/test_orders.py'
            test_py.write_text(
                'import unittest\n'
                'from src.orders.service import confirm_order\n\n'
                'class QuickstartOrderTests(unittest.TestCase):\n'
                '    def test_confirm(self):\n'
                '        self.assertEqual("confirmed", confirm_order("pending"))\n',
                encoding='utf-8',
            )

            # 1. 调用 CLI 初始化 quickstart --focus src/orders
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = bw_cli.main(['quickstart', '--focus', 'src/orders', '--workspace', str(ws), '--json'])
            self.assertEqual(0, rc)
            res = json.loads(buf.getvalue())
            self.assertEqual('src/orders', res['focusPath'])
            self.assertEqual(['src/billing', 'src/inventory', 'workers'], res['peripheralPaths'])

            req_path = ws / '.boundwright/quickstart/request.json'
            self.assertTrue(req_path.is_file())
            req = json.loads(req_path.read_text(encoding='utf-8'))
            self.assertEqual(['workspace:src/orders'], req['scope']['focus'])
            self.assertIn('workspace:src/orders', req['scope']['declared'])
            self.assertIn('workspace:pyproject.toml', req['scope']['declared'])
            self.assertEqual(
                ['workspace:src/billing', 'workspace:src/inventory', 'workspace:workers'],
                req['scope']['peripheral'],
            )
            self.assertEqual(300, req['policy']['budgets']['candidates'])
            self.assertEqual(524288, req['policy']['budgets']['totalBytes'])

            # 状态探针识别为 quickstart-ready 且统计 3 个外围隔离项
            st = inspect_workspace_status(ws)
            self.assertEqual('quickstart-ready', st['stage'])
            self.assertEqual(3, st['blackBoxModuleCount'])

            # 验证生成的 request.json 可直接被模块 1 Run.start 零报错消费启动
            run = investigation_run.Run.start(req, series_id='qs-orders')
            run.close()

            # 2. 基于该单模块范围完成定标硬化（src/orders 拍板 L2，外围 src/billing 拍板 L0 黑盒禁区）
            stamp = '2026-11-26T10:30:00+08:00'
            raw_ord = orders_py.read_bytes()
            ord_sha = hashlib.sha256(raw_ord).hexdigest()
            inv_bundle = {
                'investigation': {
                    'contractVersion': '1.0', 'seriesId': 'qs-orders', 'id': 'inv-qs-1', 'requestId': req['requestId'],
                    'round': 1, 'previous': {'value': None, 'reason': 'init', 'refs': []}, 'goal': req['goal'],
                    'startedAt': stamp, 'endedAt': stamp, 'status': 'finalized', 'result': 'completed',
                    'seriesResult': 'completed', 'resultReasons': ['ok'],
                },
                'roots': req['roots'],
                'technicalProfile': {
                    'facets': [
                        {'rootId': 'workspace', 'project': '.', 'category': cat, 'status': 'investigated', 'scope': 'src/orders', 'refs': ['r-1'], 'reason': 'ok', 'round': 1}
                        for cat in ('environment', 'dependency', 'selection', 'middleware')
                    ],
                    'entries': [{
                        'id': 'p-py', 'category': 'environment', 'name': 'Python 3 unittest', 'rootId': 'workspace', 'project': '.',
                        'environment': {'value': 'dev', 'reason': '', 'refs': ['r-1']},
                        'versions': {'declaredConstraint': [], 'lockedVersions': [], 'runtimeVersions': []},
                        'adoption': [], 'evidenceRefs': ['r-1'],
                        'usage': {'value': 'active', 'reason': '', 'refs': ['r-1']},
                        'planning': {'value': None, 'reason': 'n/a', 'refs': []},
                        'rationale': {'value': None, 'reason': 'n/a', 'refs': []},
                        'dependency': {'depth': 'direct', 'role': 'runtime', 'selectionReason': 'stdlib', 'omissions': 'none'},
                        'itemRefs': [], 'leadRefs': [], 'gapRefs': [], 'validity': 'current',
                    }],
                },
                'materials': [{
                    'id': 'm-1', 'rootId': 'workspace', 'path': 'src/orders/service.py', 'type': 'code', 'discoveredBy': 'qs', 'readState': 'full',
                    'reads': [{
                        'readId': 'r-1', 'round': 1, 'originRound': 1, 'requestedRange': [1, 4], 'visibleRange': [1, 4],
                        'readAt': stamp, 'digest': ord_sha, 'digestScope': 'full',
                        'processedBytes': {'value': len(raw_ord), 'reason': '', 'refs': []},
                        'visibleBytes': {'value': len(raw_ord), 'reason': '', 'refs': []},
                        'truncated': False, 'confirmedVisible': True, 'validity': 'current', 'reason': 'ok',
                    }],
                }],
                'observations': [{'id': 'o-1', 'statement': 'confirm_order checks pending', 'scope': 'workspace:src/orders', 'readRefs': ['r-1'], 'validity': 'current'}],
            }
            inv_file = ws / '.boundwright/quickstart/investigation-bundle.json'
            inv_file.write_bytes(encode(inv_bundle))

            scope_txt = 'Scoped quickstart src/orders'
            owner = {
                'id': 'own-1', 'kind': 'owner', 'actor': 'Owner', 'date': stamp, 'scope': scope_txt,
                'statement': 'Approve orders L2 and lock peripheral billing as L0.', 'representation': 'summary',
                'synthetic': False, 'intent': 'confirm', 'validity': {'status': 'current', 'reason': ''},
                'inputRef': None, 'sourceRefs': [],
            }
            inv_s = {
                'id': 'invs-1', 'kind': 'investigation', 'actor': 'M1', 'date': stamp, 'scope': scope_txt,
                'statement': 'Scoped read of src/orders.', 'representation': 'summary',
                'synthetic': False, 'intent': 'report', 'validity': {'status': 'current', 'reason': ''},
                'inputRef': {'inputId': 'in-1', 'objectId': 'o-1'}, 'sourceRefs': [],
            }
            work = {
                'contractVersion': '1.0', 'recordId': 'w-qs', 'snapshotVersion': 1, 'previousVersion': None,
                'savedAt': stamp, 'synthetic': False,
                'project': {'id': 'shop', 'name': 'Shop', 'goal': {'value': 'Orders', 'reason': '', 'sourceRefs': ['own-1'], 'scope': scope_txt, 'date': stamp}},
                'session': {'goal': 'Quickstart', 'scope': scope_txt, 'activeModuleIds': ['orders', 'billing'], 'round': 1},
                'inputs': [{
                    'id': 'in-1',
                    'identity': {'contractVersion': '1.0', 'seriesId': 'qs-orders', 'round': 1, 'bundleId': 'inv-qs-1', 'digest': digest(inv_bundle)},
                    'locator': '.boundwright/quickstart/investigation-bundle.json', 'access': 'accessible',
                    'validity': {'status': 'current', 'reason': ''}, 'goal': req['goal'], 'scope': req['scope'],
                    'result': 'completed', 'seriesResult': 'completed', 'limitations': [],
                    'objects': [{'id': 'o-1', 'kind': 'observation', 'validity': {'status': 'current', 'reason': ''}}], 'reason': '',
                }],
                'sources': [owner, inv_s],
                'modules': [
                    {'id': 'orders', 'name': '订单', 'purpose': '订单确认', 'boundary': 'src/orders', 'basis': 'focus', 'status': 'agreed', 'sourceRefs': ['own-1', 'invs-1'], 'codeMapping': ['src/orders/service.py'], 'relatedModuleIds': []},
                    {'id': 'billing', 'name': '账单', 'purpose': '外围黑盒', 'boundary': 'src/billing', 'basis': 'peripheral', 'status': 'agreed', 'sourceRefs': ['own-1', 'invs-1'], 'codeMapping': ['src/billing/invoice.py'], 'relatedModuleIds': []},
                ],
                'entries': [], 'questions': [], 'decisions': [], 'freezes': [], 'revisions': [], 'impacts': [], 'moduleMappings': [], 'followups': [],
                'handoff': {'scope': scope_txt, 'next': ['model'], 'limitations': []},
                'checks': {k: {'status': 'passed', 'source': 'qs', 'date': stamp, 'reason': 'ok'} for k in ('mechanical', 'host', 'independent')},
            }
            for mid in ('orders', 'billing'):
                for kind, key, txt in (
                    ('purpose', f'{mid}-p', f'{mid} 用途'),
                    ('object', f'{mid}-a', f'{mid} 执行器'),
                    ('object', f'{mid}-o', f'{mid} 实体'),
                    ('rule', f'{mid}-r', f'{mid} 规则'),
                    ('scenario', f'{mid}-s', f'{mid} 场景'),
                    ('rule', f'{mid}-c', f'{mid} 无坏味道'),
                ):
                    work['entries'].append({
                        'id': key, 'version': 1, 'moduleId': mid, 'kind': kind, 'statement': txt, 'scope': scope_txt,
                        'sourceRefs': ['own-1', 'invs-1'],
                        'implementation': {'value': txt, 'reason': '', 'sourceRefs': ['invs-1'], 'scope': scope_txt, 'date': stamp},
                        'usage': {'value': 'active', 'reason': '', 'sourceRefs': ['own-1'], 'scope': scope_txt, 'date': stamp},
                        'planning': {'value': None, 'reason': 'done', 'sourceRefs': [], 'scope': scope_txt, 'date': stamp},
                        'review': {'status': 'confirmed', 'sourceRefs': ['own-1']},
                        'validity': {'status': 'current', 'reason': ''},
                        'freezeRefs': [], 'relatedEntryRefs': [], 'relatedModuleIds': [],
                    })

            work_file = ws / '.boundwright/work.json'
            work_file.write_bytes(encode(work))
            model, tasks = start_model_from_work(work_file, 'model-shop')
            model['savedAt'] = stamp
            iid = model['inputs'][0]['id']
            inv_ref = iid + '#invs-1'
            for e in work['entries']:
                model['claims'].append(claim_from_entry(model, iid, ref(e), 'c-' + e['id'], kind='observed'))

            c = lambda k: f'c-{k}@1'
            mod_objs = {m['id']: m for m in model['modules']}
            for mid in ('orders', 'billing'):
                act = element(f'{mid}-act', 'runtime-participant', f'{mid}-act', [mid], [c(f'{mid}-a')], definition_refs=[c(f'{mid}-a')])
                obj = element(f'{mid}-obj', 'object', f'{mid}-obj', [mid], [c(f'{mid}-o')], definition_refs=[c(f'{mid}-o')])
                rul = element(
                    f'{mid}-rul', 'rule', f'{mid}-rul', [mid], [c(f'{mid}-r')], definition_refs=[c(f'{mid}-r')],
                    details={'conditionRefs': [c(f'{mid}-r')], 'effectRefs': [c(f'{mid}-s')], 'exceptionRefs': [], 'unknownRefs': []},
                    gaps=[gap('details.exceptionRefs', 'n/a', status='not-applicable', claim_refs=[c(f'{mid}-r')])],
                )
                scn = element(
                    f'{mid}-scn', 'scenario', f'{mid}-scn', [mid], [c(f'{mid}-s')], definition_refs=[c(f'{mid}-s')],
                    details={
                        'triggerRefs': [c(f'{mid}-s')], 'actorRefs': [ref(act)], 'preconditionRefs': [c(f'{mid}-r')],
                        'entryStepIds': ['s1'],
                        'steps': [{'id': 's1', 'actorRef': ref(act), 'actionRef': c(f'{mid}-s'), 'inputRefs': [], 'outputRefs': [], 'stateChangeRefs': [], 'relationRefs': []}],
                        'links': [{'id': 'l1', 'fromStepId': 's1', 'toStepId': None, 'outcomeRef': c(f'{mid}-s'), 'kind': 'sequence', 'conditionRefs': [], 'claimRefs': [c(f'{mid}-s')], 'parallelGroupId': None}],
                        'outcomeRefs': [c(f'{mid}-s')], 'ruleRefs': [ref(rul)], 'unknownRefs': [], 'parallelGroups': [],
                    },
                )
                model['elements'].extend([act, obj, rul, scn])
                mo = mod_objs[mid]
                mo['coreRefs'] = [c(f'{mid}-p'), c(f'{mid}-r'), c(f'{mid}-s')]
                mo['coverage']['purpose'] = {'status': 'described', 'reason': '', 'refs': [c(f'{mid}-p')]}
                mo['coverage']['actors'] = {'status': 'described', 'reason': '', 'refs': [ref(act)]}
                mo['coverage']['objects'] = {'status': 'described', 'reason': '', 'refs': [ref(obj)]}
                mo['coverage']['rules'] = {'status': 'described', 'reason': '', 'refs': [ref(rul)]}
                mo['coverage']['scenarios'] = {'status': 'described', 'reason': '', 'refs': [ref(scn)]}
                mo['coverage']['connections'] = {'status': 'not-applicable', 'reason': 'none', 'refs': [c(f'{mid}-r')]}
                mo['smellReview'] = {
                    k: smell_review('not-found', 'ok', [c(f'{mid}-c')])
                    for k in ('implicit-state-flags', 'cross-aggregate-mutation', 'io-entangled-decision', 'variation-branch-sprawl')
                }

            model['stateMachines'].append(state_machine(
                'orders-sm', 'entity-lifecycle', '订单流转', ['orders'], [c('orders-r')],
                states=[
                    state('start', '起点', 'initial'),
                    state('pending', '待确认', claim_refs=[c('orders-r')]),
                    state('confirmed', '已确认', 'terminal', claim_refs=[c('orders-r')]),
                ],
                events=[{'id': 'confirm', 'name': '确认', 'claimRefs': [c('orders-r')]}],
                transitions=[
                    transition('t0', 'start', 'pending', None, []),
                    transition('t1', 'pending', 'confirmed', 'confirm', [c('orders-r')], guard_refs=['orders-rul@1'], code_unit_refs=['u-orders']),
                ],
                not_applicable=[], invariants=[],
            ))
            mod_objs['orders']['coverage']['stateMachines'] = {'status': 'described', 'reason': '', 'refs': ['orders-sm@1']}
            mod_objs['billing']['coverage']['stateMachines'] = {'status': 'not-applicable', 'reason': 'L0 peripheral', 'refs': [c('billing-r')]}
            model['codeOwnership'] = {
                'owned': [
                    {'id': 'u-orders', 'moduleId': 'orders', 'paths': ['src/orders/service.py'], 'symbols': ['confirm_order'], 'sourceRefs': [inv_ref]},
                    {'id': 'u-billing', 'moduleId': 'billing', 'paths': ['src/billing/invoice.py'], 'symbols': ['charge'], 'sourceRefs': [inv_ref]},
                ],
                'sharedInfra': [], 'entangledDrift': [],
            }
            for t in tasks['tasks']:
                t.update(status='completed', modelRefs=sorted(r for r, o in index(model).items() if t['moduleId'] in o.get('moduleIds', [o['id']])), next='done')
            model = record_semantic_review(
                model, 'rev-qs', sorted(index(model)), executor={'kind': 'author', 'id': 'qs'},
                status='passed', checks={k: 'passed' for k in REVIEW_CHECKS},
                source_refs=[iid + '#own-1', inv_ref], reason='ok', unmeasured=[],
            )
            checked(model, tasks)
            saved_m, _ = save_model(ws, ws / '.boundwright/model', model, tasks, 0)
            readiness = [evaluate_readiness(saved_m, request_for(saved_m, ['orders', 'billing'], mode='current', source='qs', reason='ok'))]
            draft_ir = build_ir(saved_m, module_ids=['orders', 'billing'])
            decisions = [
                decision_for(draft_ir, 'orders', 'L2', 'Owner', 'Focus module active'),
                decision_for(draft_ir, 'billing', 'L0', 'Owner', 'Peripheral black-box'),
            ]
            bp_files = generate(saved_m, {
                'contractVersion': '1.0', 'id': 'bp-shop', 'title': 'Shop', 'audience': 'dev',
                'readerGoals': ['orders'], 'defaultFilter': 'all',
                'groups': [{'label': 'Shop', 'moduleIds': ['orders', 'billing']}],
            }, readiness, decisions)
            save_blueprint(ws, ws / '.boundwright/blueprint', bp_files, 0)
            ir_path = ws / '.boundwright/blueprint/snapshots/snapshot-00000001/statechart-ir.json'

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, bw_cli.main(['plan', '--workspace', str(ws), '--ir', str(ir_path), '--investigation', str(inv_file)]))

            # 3. 验证硬化门禁：修改受控的 src/orders/service.py 被路由放行，而触碰外围 L0 的 src/billing/invoice.py 被机械阻断
            out_ok = io.StringIO()
            with contextlib.redirect_stdout(out_ok):
                rc_ok = bw_cli.main(['route', '--workspace', str(ws), '--changed', 'src/orders/service.py'])
            self.assertEqual(0, rc_ok)

            out_block = io.StringIO()
            with contextlib.redirect_stdout(out_block):
                rc_block = bw_cli.main(['route', '--workspace', str(ws), '--changed', 'src/billing/invoice.py'])
            self.assertEqual(1, rc_block)
            block_payload = json.loads(out_block.getvalue())
            self.assertEqual('blocked', block_payload['status'])
            self.assertTrue(any('billing' in v['reason'] or 'src/billing/invoice.py' == v['path'] for v in block_payload['violations']))

            out_ver_block = io.StringIO()
            with contextlib.redirect_stdout(out_ver_block):
                rc_ver = bw_cli.main(['verify', '--workspace', str(ws), '--changed', 'src/billing/invoice.py'])
            self.assertEqual(1, rc_ver)
            ver_payload = json.loads(out_ver_block.getvalue())
            self.assertFalse(ver_payload['diffScope']['passed'])


if __name__ == '__main__':
    unittest.main()
