"""工作包统一契约、注册表原子写、四阶段确定性推断、门禁确认与执行边界绑定、双适配器及固化验收单测。"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright.git_watcher import sandbox_git_env  # noqa: E402
from boundwright.hook_runner import run_hook_cli  # noqa: E402
from boundwright.intent_store import _apply_decisions_to_blueprint, load_intent  # noqa: E402
from boundwright.paths import ensure_module_scripts_on_path  # noqa: E402
from boundwright.playground import initialize_playground  # noqa: E402
from boundwright.workpacks import (  # noqa: E402
    WorkpackError,
    _atomic_write_json,
    adapter_status,
    builtin_root,
    complete_workpack,
    compute_evidence,
    confirm_gate,
    create_workpack,
    get_workpack,
    list_workpacks,
    load_registry,
    parse_tasks,
    registry_path,
    runs_log_path,
    save_workpack_config,
    select_adapter,
    slugify_title,
    validate_name,
    workpack_watch_signature,
)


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


def _load_seed_helper():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        '_wp_intent_seed_mod',
        ROOT / 'tests/onboarding-and-distribution/test_intent_store_and_apply.py',
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_minimal_blueprint_snapshot(ws: Path, revision: int, *, transition_status: str = 'DRIFT') -> Path:
    """写入符合模块 4 契约最小结构的蓝图快照目录以验证快照对比与固化验收。"""
    bp_root = ws / '.boundwright/blueprint'
    snap = bp_root / f'snapshots/snapshot-{revision:08d}'
    snap.mkdir(parents=True, exist_ok=True)
    ir = {
        'irVersion': '1.0',
        'contractVersion': '1.0',
        'model': {
            'modelId': 'model-demo',
            'contractVersion': '1.0',
            'revision': revision,
            'digest': f'{revision:064x}',
        },
        'project': {'id': 'demo', 'name': 'Demo'},
        'scope': 'orders and coupons',
        'synthetic': False,
        'readyModuleIds': ['orders', 'coupons'],
        'modules': [
            {
                'id': 'orders',
                'ref': 'orders@1',
                'name': '订单',
                'purpose': '订单流转',
                'boundary': '仅写订单',
                'status': 'agreed',
                'ready': True,
                'coverage': {},
                'smellReview': {},
                'stateMachineIds': ['order-sm'],
                'ownership': {
                    'owned': [{'id': 'u-orders', 'moduleId': 'orders', 'paths': ['orders/service.py'], 'symbols': [], 'sourceRefs': []}],
                    'entangledDrift': [],
                    'sharedInfraReverse': [],
                },
                'smells': [],
                'risk': {'DRIFT': 1 if transition_status == 'DRIFT' else 0, 'GAP': 0, 'UNHANDLED_GAP': 0, 'counterexamples': 0, 'deadlocks': 0, 'unreachable': 0, 'smells': 0},
            },
            {
                'id': 'coupons',
                'ref': 'coupons@1',
                'name': '优惠券',
                'purpose': '券包管理',
                'boundary': 'L0 保护',
                'status': 'agreed',
                'ready': True,
                'coverage': {},
                'smellReview': {},
                'stateMachineIds': [],
                'ownership': {
                    'owned': [{'id': 'u-coupons', 'moduleId': 'coupons', 'paths': ['coupons/wallet.py'], 'symbols': [], 'sourceRefs': []}],
                    'entangledDrift': [],
                    'sharedInfraReverse': [],
                },
                'smells': [],
                'risk': {'DRIFT': 0, 'GAP': 0, 'UNHANDLED_GAP': 0, 'counterexamples': 0, 'deadlocks': 0, 'unreachable': 0, 'smells': 0},
            },
        ],
        'boundaries': [],
        'sharedObjects': [],
        'stateMachines': [
            {
                'id': 'order-sm',
                'name': '订单状态机',
                'moduleIds': ['orders'],
                'states': [
                    {'id': 's-init', 'name': '起点', 'kind': 'initial', 'parentStateId': None, 'regionId': None},
                    {'id': 's-shipped', 'name': '已发货', 'kind': 'normal', 'parentStateId': None, 'regionId': None},
                    {'id': 's-cancelled', 'name': '已取消', 'kind': 'terminal', 'parentStateId': None, 'regionId': None},
                ],
                'regions': [],
                'events': [{'id': 'ev-cancel', 'name': '取消订单'}],
                'transitions': [
                    {'id': 't-enter', 'fromStateId': 's-init', 'toStateId': 's-shipped', 'eventId': None, 'kind': 'allowed', 'entry': True, 'diagnosticStatus': 'VERIFIED', 'inheritedScope': False},
                    {
                        'id': 't-cancel-shipped',
                        'fromStateId': 's-shipped',
                        'toStateId': None if transition_status == 'FORBIDDEN' else 's-cancelled',
                        'eventId': 'ev-cancel',
                        'kind': 'forbidden' if transition_status == 'FORBIDDEN' else 'allowed',
                        'entry': False,
                        'diagnosticStatus': 'VERIFIED' if transition_status == 'FORBIDDEN' else transition_status,
                        'inheritedScope': False,
                    },
                ],
                'matrix': [
                    {
                        'stateId': 's-shipped',
                        'cells': [
                            {
                                'eventId': 'ev-cancel',
                                'result': 'FORBIDDEN' if transition_status == 'FORBIDDEN' else 'TRANSITION',
                                'targets': [] if transition_status == 'FORBIDDEN' else ['s-cancelled'],
                                'diagnostics': [transition_status],
                            }
                        ],
                    }
                ],
                'verification': {'deadlocks': [], 'unreachable': [], 'violations': []},
            }
        ],
        'ownership': {'owned': [], 'sharedInfra': [], 'entangledDrift': []},
        'governance': {
            'plannerVersion': '1.0',
            'smellToPattern': {},
            'sourceToPattern': {},
            'items': [],
            'rejected': [],
            'modules': [
                {'moduleId': 'orders', 'itemIds': [], 'bindingDigest': '1' * 64, 'recommendedLevel': 'L2', 'decision': {'status': 'approved', 'level': 'L2', 'owner': 'Owner', 'reason': '主力模块', 'approvedDigest': '1' * 64}, 'handoff': None},
                {'moduleId': 'coupons', 'itemIds': [], 'bindingDigest': '2' * 64, 'recommendedLevel': 'L0', 'decision': {'status': 'deferred', 'level': 'L0', 'owner': 'Owner', 'reason': '黑盒隔离', 'approvedDigest': '2' * 64}, 'handoff': None},
            ],
            'policy': 'ok',
        },
        'understanding': {
            'version': '1.0',
            'defaultEntryView': False,
            'projectGoal': {'statement': 'Demo', 'reason': '', 'confirmed': True},
            'actors': [],
            'modules': [],
            'orphanTodos': [],
            'summary': {'totalRequirements': 0, 'totalImplementations': 0, 'orphanUnitCount': 0, 'orphanTodoCount': 0, 'alignedRequirementCount': 0, 'unimplementedRequirementCount': 0},
        },
        'limitations': [],
    }
    (snap / 'statechart-ir.json').write_text(json.dumps(ir, ensure_ascii=False, indent=2), encoding='utf-8')
    (snap / 'config.json').write_text(
        json.dumps(
            {
                'contractVersion': '1.0',
                'id': 'bp-demo',
                'title': 'Demo Blueprint',
                'audience': 'devs',
                'readerGoals': ['verify'],
                'defaultFilter': 'all',
                'groups': [],
            }
        ),
        encoding='utf-8',
    )
    (bp_root / 'CURRENT.json').write_text(
        json.dumps({'directory': f'snapshots/snapshot-{revision:08d}', 'revision': revision}),
        encoding='utf-8',
    )
    return snap


def _append_run_record(ws: Path, record: dict) -> None:
    p = runs_log_path(ws)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + '\n')


class WorkpackRegistryAndSlugTests(unittest.TestCase):
    def test_slug_validation_registration_duplicate_rejection_and_atomic_write(self):
        # 2.2: slug 校验与标题生成
        self.assertEqual('support-coupon-stacking', validate_name('support-coupon-stacking'))
        self.assertEqual('fix-order-cancel-2', slugify_title('Fix Order Cancel #2!'))
        cjk_slug = slugify_title('支持优惠券叠加')
        self.assertEqual(cjk_slug, validate_name(cjk_slug))
        self.assertTrue(cjk_slug.startswith('wp-'))

        for bad_name in ('', '-leading', 'UpperCase', 'has_underscore', '../escape', 'a/b', 'x' * 64):
            with self.assertRaises(WorkpackError):
                validate_name(bad_name)

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            save_workpack_config(ws, adapter='builtin')

            wp = create_workpack(
                ws,
                title='支持优惠券叠加',
                kind='feature',
                name='support-coupon-stacking',
                origin={'moduleIds': ['orders'], 'refs': ['edge-1'], 'summary': '用户在订单模块发起叠加需求'},
            )
            self.assertEqual('1.0', wp['contractVersion'])
            self.assertEqual('support-coupon-stacking', wp['name'])
            self.assertEqual('feature', wp['kind'])
            self.assertEqual('builtin', wp['adapter'])
            self.assertEqual('assess', wp['stage'])
            self.assertTrue(registry_path(ws).is_file())

            # 重名立项拒绝（conflict）
            with self.assertRaises(WorkpackError) as dup_ctx:
                create_workpack(ws, title='重复名称', kind='fix', name='support-coupon-stacking')
            self.assertEqual('conflict', dup_ctx.exception.code)

            # 原子写中途异常不破坏原注册表且不遗留 .tmp 临时文件
            before_raw = registry_path(ws).read_text(encoding='utf-8')
            with mock.patch('os.replace', side_effect=OSError('simulated power loss')):
                with self.assertRaises(OSError):
                    _atomic_write_json(registry_path(ws), {'corrupted': True})
            self.assertEqual(before_raw, registry_path(ws).read_text(encoding='utf-8'))
            leftovers = list(registry_path(ws).parent.glob('.tmp-*'))
            self.assertEqual([], leftovers)
            self.assertEqual(['support-coupon-stacking'], [x['name'] for x in list_workpacks(ws)])


class WorkpackStageInferenceGatesAndAdaptersTests(unittest.TestCase):
    def test_builtin_adapter_custom_root_stage_boundaries_and_spec_edit_reverts_gate(self):
        # 2.3 + 3.1: 内置适配器默认根目录、自定义根目录覆盖、勾选解析与全阶段边界（含确认后改规格门禁失效）
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            _write_minimal_blueprint_snapshot(ws, 1, transition_status='DRIFT')

            # 默认根目录 .boundwright/workpacks/items/
            save_workpack_config(ws, adapter='builtin')
            wp_default = create_workpack(ws, title='Default Root Item', kind='fix')
            self.assertEqual('.boundwright/workpacks/items/default-root-item', wp_default['location'])
            for fname in ('brief.md', 'spec.md', 'tasks.md'):
                self.assertTrue((ws / wp_default['location'] / fname).is_file())

            # 非法越界根目录被拒绝
            with self.assertRaises(WorkpackError):
                save_workpack_config(ws, root='../outside')
            with self.assertRaises(WorkpackError):
                save_workpack_config(ws, root='/abs/path')

            # 自定义仓库内可见目录 workpacks/
            save_workpack_config(ws, adapter='builtin', root='workpacks')
            self.assertEqual(ws / 'workpacks', builtin_root(ws))

            wp = create_workpack(
                ws,
                title='修复已发货订单误取消',
                kind='fix',
                name='fix-shipped-cancel',
                origin={'moduleIds': ['orders'], 'summary': '已发货状态不应直接取消'},
            )
            self.assertEqual('workpacks/fix-shipped-cancel', wp['location'])
            wp_dir = ws / wp['location']

            # 阶段 1：初始模板仅含注释与标题 -> assess（还没有写影响评估），且不允许直接确认范围
            self.assertEqual('assess', wp['stage'])
            self.assertEqual({'assess': False, 'spec': False, 'tasks': False}, wp['docs'])
            self.assertIn('还没有写影响评估', wp['blockers'])
            with self.assertRaises(WorkpackError) as err_no_assess:
                confirm_gate(ws, 'fix-shipped-cancel', 'scope')
            self.assertEqual('precondition', err_no_assess.exception.code)

            # 写入影响评估正文（并反引号引用模块 coupons 检验影响模块自动提取）-> 仍处 assess（影响范围待确认）
            (wp_dir / 'brief.md').write_text(
                '# 影响评估\n\n## 要做什么\n拦截已发货取消请求，同时核对与 `coupons` 退券边界。\n',
                encoding='utf-8',
            )
            wp = get_workpack(ws, 'fix-shipped-cancel')
            self.assertEqual('assess', wp['stage'])
            self.assertEqual('pending', wp['gateStatus']['scope'])
            self.assertIn('影响范围待确认', wp['blockers'])
            self.assertEqual(['coupons', 'orders'], wp['impactModuleIds'])

            # 未确认 scope 前确认 spec 被拒绝
            (wp_dir / 'spec.md').write_text(
                '# 规格\n\n## 业务规则\n已发货订单调用取消接口直接抛出拒绝异常。\n',
                encoding='utf-8',
            )
            with self.assertRaises(WorkpackError):
                confirm_gate(ws, 'fix-shipped-cancel', 'spec')

            # 确认 scope -> 进入 spec（规格待确认）
            wp = confirm_gate(ws, 'fix-shipped-cancel', 'scope', by='alice')
            self.assertEqual('spec', wp['stage'])
            self.assertEqual('confirmed', wp['gateStatus']['scope'])
            self.assertEqual('alice', wp['gates']['scope']['by'])
            self.assertIn('规格待确认', wp['blockers'])

            # 确认 spec -> 进入 build，并记录摘要
            wp = confirm_gate(ws, 'fix-shipped-cancel', 'spec', by='alice')
            self.assertEqual('build', wp['stage'])
            self.assertEqual('confirmed', wp['gateStatus']['spec'])
            self.assertIsNotNone(wp['executionRef'])
            self.assertIn('还没有拆解任务', wp['blockers'])

            # 仅改动行尾空白与 CRLF 换行不会使规格门禁失效
            (wp_dir / 'spec.md').write_text(
                '\r\n# 规格   \r\n\r\n## 业务规则  \r\n已发货订单调用取消接口直接抛出拒绝异常。   \r\n\r\n',
                encoding='utf-8',
            )
            wp = get_workpack(ws, 'fix-shipped-cancel')
            self.assertEqual('confirmed', wp['gateStatus']['spec'])
            self.assertEqual('build', wp['stage'])

            # 实质修改规格内容 -> 门禁变为 stale，阶段回退到 spec，且写前钩子暂停业务代码改动！
            (wp_dir / 'spec.md').write_text(
                '# 规格\n\n## 业务规则\n已发货订单调用取消接口转入售后审批而非直接拒绝。\n',
                encoding='utf-8',
            )
            wp = get_workpack(ws, 'fix-shipped-cancel')
            self.assertEqual('stale', wp['gateStatus']['spec'])
            self.assertEqual('spec', wp['stage'])
            self.assertIn('规格已修改，需重新确认', wp['blockers'])

            # 验证写前钩子：此时改 workpacks/ 下的文档放行，改 orders/service.py 被暂停拦截
            _, allow_doc = run_hook_cli(
                event_name='PreToolUse',
                raw_stdin=json.dumps({
                    'workspacePaths': [str(ws)],
                    'hookEventName': 'PreToolUse',
                    'toolCall': {'name': 'edit_file', 'args': {'Path': str(wp_dir / 'spec.md')}},
                }),
            )
            self.assertEqual('allow', allow_doc['decision'])
            _, deny_code = run_hook_cli(
                event_name='PreToolUse',
                raw_stdin=json.dumps({
                    'workspacePaths': [str(ws)],
                    'hookEventName': 'PreToolUse',
                    'toolCall': {'name': 'edit_file', 'args': {'Path': str(ws / 'orders/service.py')}},
                }),
            )
            self.assertEqual('deny', deny_code['decision'])
            self.assertEqual(1, get_workpack(ws, 'fix-shipped-cancel')['boundary']['interceptCount'])

            # 重新确认规格 -> 恢复到 build
            wp = confirm_gate(ws, 'fix-shipped-cancel', 'spec', by='bob')
            self.assertEqual('build', wp['stage'])
            self.assertEqual('confirmed', wp['gateStatus']['spec'])
            self.assertEqual('bob', wp['gates']['spec']['by'])

            # 拆解任务（1 完成 / 2 总计）-> 仍在 build（还有 1 项任务未完成 + 缺少测试实跑证据）
            (wp_dir / 'tasks.md').write_text(
                '# 任务\n<!-- `- [ ] 注释中的示例不应计入` -->\n- [x] 1.1 编写已发货禁取消测试\n* [ ] 1.2 实现状态守卫\n',
                encoding='utf-8',
            )
            self.assertEqual(
                [{'text': '1.1 编写已发货禁取消测试', 'done': True}, {'text': '1.2 实现状态守卫', 'done': False}],
                parse_tasks((wp_dir / 'tasks.md').read_text(encoding='utf-8')),
            )
            wp = get_workpack(ws, 'fix-shipped-cancel')
            self.assertEqual('build', wp['stage'])
            self.assertEqual({'tasksDone': 1, 'tasksTotal': 2}, wp['progress'])
            self.assertIn('还有 1 项任务未完成', wp['blockers'])
            self.assertIn('缺少测试实跑证据', wp['blockers'])

            # 全部勾选但尚无绿灯回执 -> 仍在 build（缺少测试实跑证据）
            (wp_dir / 'tasks.md').write_text(
                '# 任务\n- [x] 1.1 编写已发货禁取消测试\n- [X] 1.2 实现状态守卫\n',
                encoding='utf-8',
            )
            wp = get_workpack(ws, 'fix-shipped-cancel')
            self.assertEqual('build', wp['stage'])
            self.assertEqual(['缺少测试实跑证据'], wp['blockers'])

            # 先红后绿运行回执（仅单测 command，未跑 route 回归，且快照尚未刷新）-> 进入 verify
            _append_run_record(ws, {
                'type': 'receipt',
                'workpack': 'fix-shipped-cancel',
                'testId': 'python3 -m unittest tests/test_orders.py',
                'exitCode': 1,
                'at': '2026-12-01T09:00:00+00:00',
            })
            _append_run_record(ws, {
                'type': 'receipt',
                'workpack': 'fix-shipped-cancel',
                'testId': 'python3 -m unittest tests/test_orders.py',
                'exitCode': 0,
                'at': '2026-12-01T09:05:00+00:00',
            })
            # 模拟硬化工作区需要最小回归批次
            (ws / '.boundwright/hardening').mkdir(parents=True, exist_ok=True)
            (ws / '.boundwright/hardening/CURRENT.json').write_text('{"revision": 1}', encoding='utf-8')
            wp = get_workpack(ws, 'fix-shipped-cancel')
            self.assertEqual('verify', wp['stage'])
            self.assertEqual(1, len(wp['evidence']['red']))
            self.assertEqual(1, len(wp['evidence']['green']))
            self.assertIn('还没有跑最小回归', wp['blockers'])
            self.assertIn('还没有生成新的蓝图快照', wp['blockers'])

    def test_gate_execution_boundary_allowed_paths_and_complete_workpack_pass_vs_regression(self):
        # 2.4 + 4.2: 规格确认绑定意图单（allowedPaths 来自影响模块 owned，L0 进入 protectedPaths），以及完成验收通过 vs 存在回退阻断
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            _write_minimal_blueprint_snapshot(ws, 1, transition_status='DRIFT')
            save_workpack_config(ws, adapter='builtin')

            # 1) harden 类型工作包 -> 创建 approve-and-harden 意图单且保持 running，allowedPaths 仅含 orders/service.py
            wp_harden = create_workpack(
                ws,
                title='硬化订单模块',
                kind='harden',
                name='harden-orders',
                origin={'moduleIds': ['orders']},
            )
            h_dir = ws / wp_harden['location']
            (h_dir / 'brief.md').write_text('# 评估\n锁定 `orders` 模块边界。\n', encoding='utf-8')
            (h_dir / 'spec.md').write_text('# 规格\n补齐订单状态流转单测。\n', encoding='utf-8')
            confirm_gate(ws, 'harden-orders', 'scope')
            wp_harden = confirm_gate(ws, 'harden-orders', 'spec', by='lead')

            intent_h = load_intent(ws, wp_harden['executionRef'])
            self.assertEqual('approve-and-harden', intent_h['kind'])
            self.assertEqual('running', intent_h['status'])
            self.assertEqual(['orders'], intent_h['targetModules'])
            self.assertEqual(['orders/service.py'], intent_h['allowedPaths'])
            self.assertEqual(['coupons/wallet.py'], intent_h['protectedPaths'])

            # 2) fix 类型工作包完整验收演练：先测试存在回退阻断，再测试消除偏差后归档为 done
            wp_fix = create_workpack(
                ws,
                title='消除已发货取消偏差',
                kind='fix',
                name='fix-drift',
                origin={'moduleIds': ['orders']},
            )
            f_dir = ws / wp_fix['location']
            (f_dir / 'brief.md').write_text('# 评估\n仅调整 `orders` 取消逻辑。\n', encoding='utf-8')
            (f_dir / 'spec.md').write_text('# 规格\n已发货状态禁止取消。\n', encoding='utf-8')
            (f_dir / 'tasks.md').write_text('# 任务\n- [x] 1.1 红绿测试与实现\n', encoding='utf-8')
            confirm_gate(ws, 'fix-drift', 'scope')

            # 把硬化工作包的旧意图单标为 completed，使当前分支活跃意图单唯一指向 fix-drift
            intent_h_path = ws / '.boundwright/intents' / f"{intent_h['intentId']}.json"
            intent_h_doc = json.loads(intent_h_path.read_text(encoding='utf-8'))
            intent_h_doc['status'] = 'completed'
            intent_h_path.write_text(json.dumps(intent_h_doc), encoding='utf-8')

            wp_fix = confirm_gate(ws, 'fix-drift', 'spec', by='lead')
            intent_f = load_intent(ws, wp_fix['executionRef'])
            self.assertEqual('implement-solutions', intent_f['kind'])
            self.assertEqual('running', intent_f['status'])
            self.assertEqual(['orders/service.py'], intent_f['allowedPaths'])

            # 验证越界修改另一非 L0 文件计数（或 L0 拦截），以及分支偏离触发 baselineChanged
            _git(ws, 'checkout', '-b', 'feat/diverged-branch')
            wp_div = get_workpack(ws, 'fix-drift')
            self.assertTrue(wp_div['boundary']['baselineChanged'])
            self.assertEqual('build', wp_div['stage'])
            self.assertIn('基准已变化', wp_div['blockers'])
            _git(ws, 'checkout', 'main')

            # 记录绿灯与最小回归通过
            _append_run_record(ws, {
                'type': 'receipt',
                'workpack': 'fix-drift',
                'testId': 'python3 -m unittest tests/test_orders.py',
                'exitCode': 0,
                'at': '2026-12-01T10:00:00+00:00',
            })
            _append_run_record(ws, {
                'type': 'batch',
                'workpack': 'fix-drift',
                'mode': 'route',
                'passed': True,
                'at': '2026-12-01T10:01:00+00:00',
            })

            # 情况 A：先将基线快照设为 VERIFIED，新快照退化为 DRIFT -> complete_workpack 拒绝归档并留在 verify
            _write_minimal_blueprint_snapshot(ws, 1, transition_status='VERIFIED')
            confirm_gate(ws, 'fix-drift', 'spec', by='lead')
            _write_minimal_blueprint_snapshot(ws, 2, transition_status='DRIFT')
            wp_reg = get_workpack(ws, 'fix-drift')
            self.assertEqual('verify', wp_reg['stage'])
            self.assertTrue(any('回退' in b for b in wp_reg['blockers']))
            with self.assertRaises(WorkpackError) as reg_err:
                complete_workpack(ws, 'fix-drift')
            self.assertEqual('precondition', reg_err.exception.code)
            after_fail = get_workpack(ws, 'fix-drift')
            self.assertEqual('verify', after_fail['stage'])
            self.assertFalse(after_fail['lastVerification']['passed'])

            # 情况 B：基线为 DRIFT（r2），重确认绑定 r2 基线后，新快照 r3 将 DRIFT 消除为 FORBIDDEN -> 验收通过进入 done！
            confirm_gate(ws, 'fix-drift', 'spec', by='lead')
            _write_minimal_blueprint_snapshot(ws, 3, transition_status='FORBIDDEN')
            done_wp = complete_workpack(ws, 'fix-drift')
            self.assertEqual('done', done_wp['stage'])
            self.assertEqual([], done_wp['blockers'])
            self.assertIsNotNone(done_wp['resultDiff'])
            self.assertFalse(done_wp['resultDiff']['hasRegression'])
            self.assertEqual(1, done_wp['resultDiff']['summary']['progressCount'])
            self.assertEqual('drift-removed', done_wp['resultDiff']['progress'][0]['kind'])
            self.assertEqual('completed', load_intent(ws, done_wp['executionRef'])['status'])

    def test_openspec_adapter_mapping_cli_creation_missing_cli_error_and_adapter_selection(self):
        # 3.2 + 3.3: OpenSpec 适配器目录映射、CLI 创建、缺失 CLI 明确报错、归档目录回退，以及三种适配器选择路径
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()

            # 3.3 路径 1：未配置且无 openspec/ 或无 CLI -> builtin
            with mock.patch('shutil.which', return_value=None):
                st1 = adapter_status(ws)
                self.assertEqual('builtin', st1['selected'])
                self.assertFalse(st1['configured'])
                self.assertEqual('builtin', select_adapter(ws).name)

            # 3.3 路径 2：未配置，存在 openspec/ 根且检测到 CLI -> 自动选用 openspec
            (ws / 'openspec/changes').mkdir(parents=True)
            with mock.patch('shutil.which', return_value='/usr/local/bin/openspec'):
                st2 = adapter_status(ws)
                self.assertEqual('openspec', st2['selected'])
                self.assertFalse(st2['configured'])
                self.assertTrue(st2['openspecAvailable'])
                self.assertEqual('openspec', select_adapter(ws).name)

            # 3.3 路径 3：.boundwright/config.json 显式配置优先（即便存在 openspec + CLI 也按配置选用 builtin）
            save_workpack_config(ws, adapter='builtin')
            with mock.patch('shutil.which', return_value='/usr/local/bin/openspec'):
                st3 = adapter_status(ws)
                self.assertEqual('builtin', st3['selected'])
                self.assertTrue(st3['configured'])
                self.assertEqual('config', st3['source'])

            # 切换显式配置为 openspec，模拟缺失 CLI 创建新变更 -> 返回 code='adapter' 的清晰人话错误
            save_workpack_config(ws, adapter='openspec')
            with mock.patch('shutil.which', return_value=None):
                with self.assertRaises(WorkpackError) as missing_cli_err:
                    create_workpack(ws, title='Need OpenSpec CLI', kind='feature', name='need-cli')
                self.assertEqual('adapter', missing_cli_err.exception.code)
                self.assertIn('openspec', str(missing_cli_err.exception))
                self.assertIn('builtin', str(missing_cli_err.exception))

            # 伪造可执行 openspec CLI 脚本验证 `openspec new change <name>` 调用
            fake_bin = ws / 'fake-bin'
            fake_bin.mkdir()
            fake_openspec = fake_bin / 'openspec'
            fake_openspec.write_text(
                f'#!{sys.executable}\n'
                'import pathlib, sys\n'
                'assert sys.argv[1:3] == ["new", "change"], sys.argv\n'
                'target = pathlib.Path.cwd() / "openspec/changes" / sys.argv[3]\n'
                'target.mkdir(parents=True, exist_ok=True)\n'
                '(target / ".openspec.yaml").write_text("schema: spec-driven\\n", encoding="utf-8")\n',
                encoding='utf-8',
            )
            fake_openspec.chmod(fake_openspec.stat().st_mode | stat.S_IXUSR)

            with mock.patch('boundwright.workpacks.openspec_cli_path', return_value=str(fake_openspec)):
                created = create_workpack(ws, title='Add Coupon Cap', kind='feature', name='add-coupon-cap')
            self.assertEqual('openspec', created['adapter'])
            self.assertEqual('openspec/changes/add-coupon-cap', created['location'])
            self.assertEqual('assess', created['stage'])

            # 以本仓库真实 OpenSpec 变更目录结构复制夹具，验证 proposal.md / specs/**/spec.md + design.md / tasks.md 映射
            real_change = ROOT / 'openspec/changes/redesign-workbench-blueprint-and-workboard'
            fixture_change = ws / 'openspec/changes/workbench-fixture'
            shutil.copytree(real_change, fixture_change)

            wp_os = create_workpack(ws, title='筑界操作台重构夹具', kind='feature', name='workbench-fixture')
            self.assertEqual('openspec', wp_os['adapter'])
            self.assertEqual({'assess': True, 'spec': True, 'tasks': True}, wp_os['docs'])
            self.assertEqual('assess', wp_os['stage'])
            self.assertGreater(wp_os['progress']['tasksTotal'], 10)
            self.assertTrue(wp_os['specSummary'])
            self.assertIn('Requirement:', wp_os['specText'])

            sig_before = workpack_watch_signature(ws)
            wp_os = confirm_gate(ws, 'workbench-fixture', 'scope', by='reviewer')
            self.assertEqual('spec', wp_os['stage'])
            wp_os = confirm_gate(ws, 'workbench-fixture', 'spec', by='reviewer')
            self.assertEqual('build', wp_os['stage'])
            self.assertNotEqual(sig_before, workpack_watch_signature(ws))

            # 修改 specs 子目录下的 delta spec -> 门禁自动失效回退至 spec
            sub_spec = fixture_change / 'specs/workpack-workflow/spec.md'
            sub_spec.write_text(sub_spec.read_text(encoding='utf-8') + '\n- 补充验收条款\n', encoding='utf-8')
            wp_stale = get_workpack(ws, 'workbench-fixture')
            self.assertEqual('stale', wp_stale['gateStatus']['spec'])
            self.assertEqual('spec', wp_stale['stage'])

            # 归档至 openspec/changes/archive/2026-12-01-workbench-fixture 后仍可正常读取且标记 archived=True
            archive_dst = ws / 'openspec/changes/archive/2026-12-01-workbench-fixture'
            archive_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(fixture_change), str(archive_dst))
            wp_archived = get_workpack(ws, 'workbench-fixture')
            self.assertTrue(wp_archived['archived'])
            self.assertTrue(wp_archived['docs']['spec'])


if __name__ == '__main__':
    unittest.main()
