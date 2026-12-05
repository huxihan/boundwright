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

            # 记录先红后绿与最小回归通过
            _append_run_record(ws, {
                'type': 'receipt',
                'workpack': 'fix-drift',
                'testId': 'python3 -m unittest tests/test_orders.py',
                'exitCode': 1,
                'at': '2026-12-01T09:58:00+00:00',
            })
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

            # 构造完整 OpenSpec 变更目录夹具（独立于被 .gitignore 忽略的本地 openspec/），验证 proposal.md / specs/**/spec.md + design.md / tasks.md 映射
            fixture_change = ws / 'openspec/changes/workbench-fixture'
            (fixture_change / 'specs/workpack-workflow').mkdir(parents=True, exist_ok=True)
            (fixture_change / '.openspec.yaml').write_text('schema: spec-driven\n', encoding='utf-8')
            (fixture_change / 'proposal.md').write_text(
                '# Proposal\n\n## Why\n收敛操作台视图并统一工作包演进流程。\n\n## What Changes\n- 重构双视图操作台与工作包适配器。\n',
                encoding='utf-8',
            )
            (fixture_change / 'design.md').write_text(
                '# Design\n\n## Context\n保持前后端契约一致与零外部运行时依赖。\n',
                encoding='utf-8',
            )
            (fixture_change / 'specs/workpack-workflow/spec.md').write_text(
                '# Spec Delta\n\n## ADDED Requirements\n\n### Requirement: 工作包四阶段 SDD + TDD 标准\n每个工作包 SHALL 依次经历评估、规格、施工与验收。\n',
                encoding='utf-8',
            )
            (fixture_change / 'tasks.md').write_text(
                '# Tasks\n\n' + '\n'.join(f'- [ ] 1.{idx} 完成子任务 {idx}' for idx in range(1, 13)) + '\n',
                encoding='utf-8',
            )

            with mock.patch('boundwright.workpacks.openspec_cli_path', return_value=str(fake_openspec)):
                wp_os = create_workpack(ws, title='操作台重构夹具', kind='feature', name='workbench-fixture')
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


class EscapedDefectFastLaneAndRedGreenGateTests(unittest.TestCase):
    def test_escaped_single_gate_red_before_green_asset_gate_staged_regression_and_zero_preload(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=ws)
            _write_minimal_blueprint_snapshot(ws, 1, transition_status='VERIFIED')
            save_workpack_config(ws, adapter='builtin')

            # 非 fix 类型禁止传入 escaped / post-hoc
            with self.assertRaises(WorkpackError):
                create_workpack(ws, title='Bad Mode', kind='feature', fix_mode='escaped')

            # 1) 真实漏测快车道（fixMode='escaped'）：单份复盘说明 1 次确认直达 build 并绑定施工边界
            wp_esc = create_workpack(
                ws,
                title='拆单分摊尾差漏测修复',
                kind='fix',
                fix_mode='escaped',
                name='fix-penny-tail',
                origin={'moduleIds': ['orders']},
            )
            self.assertEqual('escaped', wp_esc['fixMode'])
            self.assertEqual('assess', wp_esc['stage'])
            esc_dir = ws / wp_esc['location']
            (esc_dir / 'brief.md').write_text(
                '# 漏测复盘：拆单分摊尾差\n\n'
                '## 复现现象\n3 件商品拆单出现 0.01 元负余数。\n\n'
                '## 分流归类\n微观数据边界，登记为 `orders` 代码级回归防线。\n\n'
                '## 修复与防线要点\n余数统一归入末笔子单并绑定单测防线。\n',
                encoding='utf-8',
            )
            (esc_dir / 'tasks.md').write_text('# 任务\n- [x] 1.1 先复现尾差红灯再修复转绿并入账防线\n', encoding='utf-8')

            # 单次确认 scope 即直接进入 build（无需写 spec.md 或第二次确认），且已绑定 executionRef
            wp_esc = confirm_gate(ws, 'fix-penny-tail', 'scope', by='owner')
            self.assertEqual('build', wp_esc['stage'])
            self.assertEqual('confirmed', wp_esc['gateStatus']['scope'])
            self.assertEqual('confirmed', wp_esc['gateStatus']['spec'])
            self.assertIsNotNone(wp_esc['executionRef'])

            # 若事后修改复盘说明，摘要失配自动退回 assess 待确认
            (esc_dir / 'brief.md').write_text(
                (esc_dir / 'brief.md').read_text(encoding='utf-8') + '\n补充：末笔子单为空时顺延。\n',
                encoding='utf-8',
            )
            self.assertEqual('assess', get_workpack(ws, 'fix-penny-tail')['stage'])
            wp_esc = confirm_gate(ws, 'fix-penny-tail', 'scope', by='owner')
            self.assertEqual('build', wp_esc['stage'])

            # 2) 仅记录绿灯回执而无前置红灯 → 被先红后绿门禁拦截在 build
            (ws / 'tests').mkdir(parents=True, exist_ok=True)
            guard_test_rel = 'tests/test_penny_tail.py'
            (ws / guard_test_rel).write_text(
                'import unittest\n\n'
                'class PennyTailTests(unittest.TestCase):\n'
                '    def test_remainder(self):\n'
                '        self.assertEqual(100, 33 + 33 + 34)\n',
                encoding='utf-8',
            )
            guard_cmd = f'python3 -m unittest {guard_test_rel}'
            _append_run_record(ws, {
                'type': 'receipt',
                'workpack': 'fix-penny-tail',
                'testId': guard_cmd,
                'command': guard_cmd,
                'exitCode': 0,
                'at': '2026-12-03T10:00:00+00:00',
            })
            _append_run_record(ws, {
                'type': 'batch',
                'workpack': 'fix-penny-tail',
                'mode': 'command',
                'passed': True,
                'at': '2026-12-03T10:00:01+00:00',
            })
            wp_no_red = get_workpack(ws, 'fix-penny-tail')
            self.assertEqual('build', wp_no_red['stage'])
            self.assertFalse(wp_no_red['evidence']['redBeforeGreen'])
            self.assertIn('缺少先失败后通过的测试实跑证据', wp_no_red['blockers'])

            # 补入时间更早的红灯 + 更新绿灯回执 → 进入 verify，但因尚未回写模型或登记回归防线而阻断归档
            _append_run_record(ws, {
                'type': 'receipt',
                'workpack': 'fix-penny-tail',
                'testId': 'python3 -m unittest tests/test_repro_red_green.py',
                'exitCode': 1,
                'at': '2026-12-03T10:01:00+00:00',
            })
            _append_run_record(ws, {
                'type': 'receipt',
                'workpack': 'fix-penny-tail',
                'testId': 'python3 -m unittest tests/test_repro_red_green.py',
                'exitCode': 0,
                'at': '2026-12-03T10:02:00+00:00',
            })
            wp_verify_blocked = get_workpack(ws, 'fix-penny-tail')
            self.assertEqual('verify', wp_verify_blocked['stage'])
            self.assertTrue(wp_verify_blocked['evidence']['redBeforeGreen'])
            self.assertIn('尚未回写模型规则或登记回归防线', wp_verify_blocked['blockers'])
            with self.assertRaises(WorkpackError):
                complete_workpack(ws, 'fix-penny-tail')

            # 登记代码级回归防线（未硬化暂存至 guards.json）后，无需新建空白蓝图快照即可归档完成！
            p_guard = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'guard', 'add', '--workspace', str(ws),
                    '--id', 'guard-orders-penny-tail', '--module', 'orders', '--watch', 'orders/service.py',
                    '--test-file', guard_test_rel, '--case', 'PennyTailTests.test_remainder',
                    '--scenario', '拆单 0.01 元尾差', '--reason', '余数归入末笔子单',
                    '--workpack', 'fix-penny-tail', '--json',
                ],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(0, p_guard.returncode, p_guard.stderr or p_guard.stdout)
            done_esc = complete_workpack(ws, 'fix-penny-tail')
            self.assertEqual('done', done_esc['stage'])

            # 3) 验证后续新建功能工作包：评估上下文不预加载历史 regressionGuards，但固化验收时自动实跑暂存防线！
            wp_feat = create_workpack(
                ws,
                title='新增满减优惠',
                kind='feature',
                name='feat-discount',
                origin={'moduleIds': ['orders']},
            )
            feat_view = get_workpack(ws, 'feat-discount')
            self.assertNotIn('regressionGuards', feat_view)
            self.assertNotIn('guard-orders-penny-tail', json.dumps(feat_view, ensure_ascii=False))

            feat_dir = ws / wp_feat['location']
            (feat_dir / 'brief.md').write_text('# 评估\n在 `orders` 增加满减。\n', encoding='utf-8')
            (feat_dir / 'spec.md').write_text('# 规格\n满 100 减 10。\n', encoding='utf-8')
            (feat_dir / 'tasks.md').write_text('# 任务\n- [x] 1.1 满减测试与实现\n', encoding='utf-8')
            confirm_gate(ws, 'feat-discount', 'scope')
            confirm_gate(ws, 'feat-discount', 'spec')
            _append_run_record(ws, {
                'type': 'receipt',
                'workpack': 'feat-discount',
                'testId': 'python3 -m unittest tests/test_discount.py',
                'exitCode': 1,
                'at': '2026-12-03T11:00:00+00:00',
            })
            _append_run_record(ws, {
                'type': 'receipt',
                'workpack': 'feat-discount',
                'testId': 'python3 -m unittest tests/test_discount.py',
                'exitCode': 0,
                'at': '2026-12-03T11:01:00+00:00',
            })
            _append_run_record(ws, {
                'type': 'batch',
                'workpack': 'feat-discount',
                'mode': 'command',
                'passed': True,
                'at': '2026-12-03T11:01:05+00:00',
            })
            _write_minimal_blueprint_snapshot(ws, 2, transition_status='VERIFIED')

            # 故意破坏历史暂存防线测试 → complete_workpack 自动补跑暂存防线并唤醒踩坑原因阻断归档！
            (ws / guard_test_rel).write_text(
                'import unittest\n\n'
                'class PennyTailTests(unittest.TestCase):\n'
                '    def test_remainder(self):\n'
                '        self.assertEqual(100, 99)\n',
                encoding='utf-8',
            )
            with self.assertRaises(WorkpackError) as broken_guard_err:
                complete_workpack(ws, 'feat-discount')
            self.assertIn('拆单 0.01 元尾差', str(broken_guard_err.exception))
            wp_feat_after = get_workpack(ws, 'feat-discount')
            self.assertEqual('build', wp_feat_after['stage'])
            self.assertEqual('guard-orders-penny-tail', wp_feat_after['evidence']['triggeredGuards'][0]['guardId'])

            # 修复防线后重新跑通并归档通过
            (ws / guard_test_rel).write_text(
                'import unittest\n\n'
                'class PennyTailTests(unittest.TestCase):\n'
                '    def test_remainder(self):\n'
                '        self.assertEqual(100, 33 + 33 + 34)\n'
                '    def test_hotfix_floor(self):\n'
                '        self.assertEqual(0, max(0, -5))\n',
                encoding='utf-8',
            )
            p_rerun = subprocess.run(
                [sys.executable, '-m', 'boundwright', 'record-run', '--workspace', str(ws), '--workpack', 'feat-discount', '--command', guard_cmd],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(0, p_rerun.returncode, p_rerun.stderr or p_rerun.stdout)
            self.assertEqual('done', complete_workpack(ws, 'feat-discount')['stage'])

            # 4) 验证 harden 与 fix(post-hoc) 免除前置红灯要求，直接绿灯回执即可进入 verify
            wp_post = create_workpack(
                ws,
                title='热修后补录防线',
                kind='fix',
                fix_mode='post-hoc',
                name='hotfix-post-hoc',
                origin={'moduleIds': ['orders']},
            )
            post_dir = ws / wp_post['location']
            (post_dir / 'brief.md').write_text('# 热修说明\n线上已紧急修复，事后补录回归防线。\n', encoding='utf-8')
            (post_dir / 'tasks.md').write_text('# 任务\n- [x] 1.1 补录回归防线\n', encoding='utf-8')
            confirm_gate(ws, 'hotfix-post-hoc', 'scope')
            p_ph = subprocess.run(
                [
                    sys.executable, '-m', 'boundwright', 'guard', 'add', '--workspace', str(ws),
                    '--id', 'guard-orders-hotfix', '--module', 'orders', '--watch', 'orders/service.py',
                    '--test-file', guard_test_rel, '--case', 'PennyTailTests.test_hotfix_floor',
                    '--scenario', '热修边界', '--reason', '保底非负',
                    '--workpack', 'hotfix-post-hoc', '--post-hoc', '--json',
                ],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(0, p_ph.returncode, p_ph.stderr or p_ph.stdout)
            wp_post_verify = get_workpack(ws, 'hotfix-post-hoc')
            self.assertEqual('verify', wp_post_verify['stage'])
            self.assertFalse(wp_post_verify['evidence']['redBeforeGreen'])
            self.assertEqual('done', complete_workpack(ws, 'hotfix-post-hoc')['stage'])


class WorkpackInteractionOptimizationTests(unittest.TestCase):
    """覆盖 wp-20261203-9702：全文直达与安全截断、痛点与本地截图、关联阻塞联动、合并/关闭归档及防裂变门禁。"""

    def test_assess_text_full_delivery_and_balanced_backtick_summary(self):
        from boundwright import workpacks as wp_mod

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=str(ws))
            wp = create_workpack(ws, title='修复说明页截断', kind='fix', name='wp-assess-full', origin={'moduleIds': ['orders']})
            self.assertEqual('', wp.get('assessText'))
            self.assertFalse(wp['docs']['assess'])

            assess_body = (
                '# 影响评估：修复说明页截断\n\n'
                '> 类型：偏差修复\n\n'
                '## 要做什么\n\n'
                '修订 `README.md` 中已过期的把关台首屏说明：不再描述为默认打开独立的 `项目理解对照页`，'
                '而是与现行实现一致，说明操作台由「全景蓝图 + 演进看板」双视图组成，默认进入全景蓝图，'
                '并可按需切换演进看板；保留项目理解双向锚定、`ORPHAN_IMPL` 认领与 L0 黑盒防线说明。\n'
            )
            (ws / wp['location'] / 'brief.md').write_text(assess_body, encoding='utf-8')
            refreshed = get_workpack(ws, 'wp-assess-full')
            self.assertIn('## 要做什么', refreshed.get('assessText', ''))
            self.assertIn('`项目理解对照页`', refreshed.get('assessText', ''))
            # 截断边界即便恰好切在反引号词中间，摘要中也绝不残留孤立奇数个反引号（如 `OR…）
            for max_c in range(60, 190, 5):
                s = wp_mod.summarize(assess_body, max_lines=4, max_chars=max_c)
                self.assertEqual(0, s.count('`') % 2, f'max_chars={max_c} 残留未闭合反引号: {s!r}')

    def test_pain_point_attachments_auto_discovery_and_offline_size_tiers(self):
        import base64
        from boundwright import workpacks as wp_mod
        from boundwright.server import export_offline_html

        tiny_png = base64.b64encode(
            b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89'
            b'\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
        ).decode('ascii')

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=str(ws))
            _write_minimal_blueprint_snapshot(ws, 1)

            wp = create_workpack(
                ws,
                title='看板立项带痛点与截图',
                kind='feature',
                name='wp-pain-shot',
                origin={'moduleIds': ['orders']},
                pain_point='点击确认范围前看不到完整评估正文，且反引号吃词',
                attachments=[
                    {
                        'name': 'paste-shot.png',
                        'mimeType': 'image/png',
                        'dataBase64': tiny_png,
                    }
                ],
            )
            # 写入痛点原声与截图不伪造正式评估正文，仍处于等待 Agent 起草评估状态
            self.assertEqual('assess', wp['stage'])
            self.assertFalse(wp['docs']['assess'])
            self.assertEqual('点击确认范围前看不到完整评估正文，且反引号吃词', wp['painPoint'])
            self.assertEqual(1, len(wp['attachments']))
            self.assertEqual('paste-shot.png', wp['attachments'][0]['name'])
            self.assertTrue(wp['attachments'][0]['path'].endswith('attachments/paste-shot.png'))
            # CLI 默认不夹带 base64 dataUrl，避免污染 Agent 终端上下文
            self.assertIsNone(wp['attachments'][0].get('dataUrl'))
            self.assertTrue((ws / wp['attachments'][0]['path']).is_file())

            # 手工放入 >256KiB 的截图文件：自动扫描发现，在线状态带 dataUrl，离线导出自动降级为路径（零外连审计通过）
            att_dir = ws / wp['location'] / 'attachments'
            big_jpg_bytes = b'\xff\xd8\xff\xe0' + (b'\x00' * (300 * 1024)) + b'\xff\xd9'
            (att_dir / 'manual-large.jpg').write_bytes(big_jpg_bytes)

            live_list = list_workpacks(ws, include_attachment_data=True)
            live_wp = next(x for x in live_list if x['name'] == 'wp-pain-shot')
            by_name_live = {a['name']: a for a in live_wp['attachments']}
            self.assertTrue(str(by_name_live['paste-shot.png'].get('dataUrl') or '').startswith('data:image/png;base64,'))
            self.assertTrue(str(by_name_live['manual-large.jpg'].get('dataUrl') or '').startswith('data:image/jpeg;base64,'))

            offline_list = list_workpacks(ws, include_attachment_data=True, max_inline_bytes=256 * 1024)
            off_wp = next(x for x in offline_list if x['name'] == 'wp-pain-shot')
            by_name_off = {a['name']: a for a in off_wp['attachments']}
            self.assertTrue(str(by_name_off['paste-shot.png'].get('dataUrl') or '').startswith('data:image/png;base64,'))
            self.assertIsNone(by_name_off['manual-large.jpg'].get('dataUrl'))
            self.assertTrue(by_name_off['manual-large.jpg']['path'].endswith('attachments/manual-large.jpg'))

            exported = export_offline_html(ws)
            self.assertTrue(exported['offlineVerified'])

            # 增量补充痛点与校验 >2MiB 拒绝及路径穿越净化
            updated = wp_mod.update_workpack_context(
                ws,
                'wp-pain-shot',
                pain_point='补充：切回插件页签时还需立即刷新状态',
                attachments=[{'name': '../extra.png', 'mimeType': 'image/png', 'dataBase64': tiny_png}],
            )
            self.assertIn('立即刷新状态', updated['painPoint'])
            self.assertTrue(any(a['name'] == 'extra.png' for a in updated['attachments']))

            oversized_b64 = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\x00' * (2 * 1024 * 1024 + 32)).decode('ascii')
            with self.assertRaises(WorkpackError):
                wp_mod.update_workpack_context(
                    ws,
                    'wp-pain-shot',
                    attachments=[{'name': 'huge.png', 'mimeType': 'image/png', 'dataBase64': oversized_b64}],
                )

    def test_relations_archive_resolutions_intent_termination_and_anti_fission_hook(self):
        from boundwright import cli as bw_cli
        from boundwright import workpacks as wp_mod
        from boundwright.mcp_server import BoundwrightMcpDispatcher

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            initialize_playground(output=str(ws))
            _write_minimal_blueprint_snapshot(ws, 1)
            _git(ws, 'add', '-A')
            _git(ws, 'commit', '-m', 'seed snapshot')

            # 1) 前置阻塞与防循环校验
            wp_pre = create_workpack(ws, title='前置契约修复', kind='fix', name='wp-pre', origin={'moduleIds': ['orders']})
            wp_main = create_workpack(
                ws,
                title='主流程改造',
                kind='feature',
                name='wp-main',
                origin={'moduleIds': ['orders']},
                blocked_by=['wp-pre'],
            )
            self.assertEqual(['wp-pre'], wp_main['relations']['blockedBy'])
            self.assertTrue(any('前置契约修复' in b for b in wp_main['blockers']))
            with self.assertRaises(WorkpackError):
                wp_mod.update_workpack_context(ws, 'wp-pre', blocked_by=['wp-main'])

            # 2) 旧工作包确认规格绑定 running 意图单后：越界拦截提示原地扩权（禁裂变），并入归档后自动终止悬挂意图单
            wp_dup = create_workpack(ws, title='走偏裂变的旧包', kind='feature', name='wp-dup', origin={'moduleIds': ['orders']})
            dup_dir = ws / wp_dup['location']
            (dup_dir / 'brief.md').write_text('# 评估\n修改 `orders`。\n', encoding='utf-8')
            (dup_dir / 'spec.md').write_text('# 规格\n只改订单。\n', encoding='utf-8')
            (dup_dir / 'tasks.md').write_text('# 任务\n- [ ] 改订单\n', encoding='utf-8')
            confirm_gate(ws, 'wp-dup', 'scope')
            dup_confirmed = confirm_gate(ws, 'wp-dup', 'spec')
            exec_ref = dup_confirmed['executionRef']
            self.assertTrue(exec_ref and exec_ref.startswith('ACT-'))
            self.assertEqual('running', load_intent(ws, exec_ref)['status'])

            # 触发跨范围越界写入 shared/db.py（第二层白名单）与 coupons/wallet.py（第一层 L0）：均提示原地增补范围，严禁擅自裂变
            code, hook_resp = run_hook_cli(
                event_name='PreToolUse',
                workspace=str(ws),
                raw_stdin=json.dumps({'toolName': 'edit_file', 'tool_input': {'Path': str(ws / 'shared/db.py')}}),
            )
            self.assertEqual(0, code)
            self.assertEqual('deny', hook_resp.get('decision'))
            self.assertIn('wp-dup', hook_resp.get('reason', ''))
            self.assertIn('增补影响范围', hook_resp.get('reason', ''))
            self.assertIn('bw workpack new', hook_resp.get('reason', ''))

            code_l0, hook_l0 = run_hook_cli(
                event_name='PreToolUse',
                workspace=str(ws),
                raw_stdin=json.dumps({'toolName': 'edit_file', 'tool_input': {'Path': str(ws / 'coupons/wallet.py')}}),
            )
            self.assertEqual(0, code_l0)
            self.assertEqual('deny', hook_l0.get('decision'))
            self.assertIn('wp-dup', hook_l0.get('reason', ''))
            self.assertEqual(2, get_workpack(ws, 'wp-dup')['boundary']['interceptCount'])

            # 将 wp-dup 并入 wp-main 归档：双端建立关系 + 悬挂意图单终止为 failed + 越界幽灵拦截解除
            archived_dup = wp_mod.archive_workpack(
                ws,
                'wp-dup',
                resolution='superseded',
                superseded_by='wp-main',
                reason='范围与主流程合并推进',
            )
            self.assertEqual('done', archived_dup['stage'])
            self.assertTrue(archived_dup['archived'])
            self.assertEqual('superseded', archived_dup['resolution'])
            self.assertEqual('wp-main', archived_dup['relations']['supersededBy'])
            self.assertEqual('failed', load_intent(ws, exec_ref)['status'])

            refreshed_main = get_workpack(ws, 'wp-main')
            self.assertIn('wp-dup', refreshed_main['relations']['supersedes'])

            # 3) 关闭归档必须填原因；前置包关闭/归档后主包前置阻塞解除
            with self.assertRaises(WorkpackError):
                wp_mod.archive_workpack(ws, 'wp-pre', resolution='cancelled', reason='   ')

            # 通过 CLI 执行关闭归档
            rc = bw_cli.main(['workpack', 'archive', 'wp-pre', '--cancel', '--reason', '前置问题已在主干消除', '--workspace', str(ws), '--json'])
            self.assertEqual(0, rc)
            pre_done = get_workpack(ws, 'wp-pre')
            self.assertEqual('done', pre_done['stage'])
            self.assertEqual('cancelled', pre_done['resolution'])
            self.assertEqual('前置问题已在主干消除', pre_done['archiveReason'])

            main_unblocked = get_workpack(ws, 'wp-main')
            self.assertFalse(any('前置契约修复' in b for b in main_unblocked['blockers']))

            # 4) MCP 新建替代包勾选 archiveSuperseded 一键归档原包 + 存量旧 registry 向后兼容
            mcp = BoundwrightMcpDispatcher(ws)
            mcp_res = mcp.handle_request({
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'tools/call',
                'params': {
                    'name': 'bw_create_workpack',
                    'arguments': {
                        'workspace': str(ws),
                        'title': '统一订单重构包',
                        'kind': 'feature',
                        'name': 'wp-unified',
                        'painPoint': '合并此前分散的订单需求',
                        'supersedes': ['wp-main'],
                        'archiveSuperseded': True,
                    },
                },
            })
            self.assertFalse(mcp_res['result']['isError'], mcp_res)
            self.assertEqual('superseded', get_workpack(ws, 'wp-main')['resolution'])
            self.assertEqual('wp-unified', get_workpack(ws, 'wp-main')['relations']['supersededBy'])
            self.assertIn('wp-main', get_workpack(ws, 'wp-unified')['relations']['supersedes'])

            # 模拟缺少新字段的历史已归档记录 -> 默认 resolution == "completed"
            reg = load_registry(ws)
            reg['workpacks']['wp-legacy-done'] = {
                'name': 'wp-legacy-done',
                'title': '历史已完成包',
                'kind': 'fix',
                'adapter': 'builtin',
                'location': wp_pre['location'],
                'origin': {'moduleIds': ['orders'], 'refs': [], 'summary': ''},
                'gates': {'scope': None, 'spec': None},
                'completedAt': '2026-11-01T00:00:00+00:00',
                'createdAt': '2026-11-01T00:00:00+00:00',
                'updatedAt': '2026-11-01T00:00:00+00:00',
            }
            _atomic_write_json(registry_path(ws), reg)
            legacy_view = get_workpack(ws, 'wp-legacy-done')
            self.assertEqual('done', legacy_view['stage'])
            self.assertEqual('completed', legacy_view['resolution'])
            self.assertEqual({'blockedBy': [], 'supersedes': [], 'supersededBy': None}, legacy_view['relations'])


if __name__ == '__main__':
    unittest.main()
