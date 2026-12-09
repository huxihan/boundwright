"""交互式理解驱动蓝图与编码代理闭环端到端冒烟测试（tests/e2e/test_interactive_blueprint_loop.py）。

完整串联并验证以下闭环：
1. `bw bootstrap --auto-host --install-plugin` 绑定靶场仓库、登记工作区并挂载已确认的原生插件；
2. 构建包含状态偏差（`DRIFT`）、存量无主实现（`ORPHAN_IMPL`）与外围 `L0` 黑盒模块（`coupons`）的初始蓝图，启动 `bw serve`；
3. 校验首屏「项目理解」（`ir["understanding"]`）需求↔实现双向投影，在线提交 `clarify-understanding` 意图单闭合无主实现；
4. 验证 `PreToolUse` 钩子事前拦截 `L0` 黑盒写入，提交 `implement-solutions` 改造意图单并执行 `bw apply`，修复偏差后验证 SSE 实时推送施工进度与 `VERIFIED` 转绿战报；
5. 执行 `git checkout -b` 切换新分支，验证 `GitWorkspaceWatcher` 即时检出分支分叉（`diverged`）并冻结改造下发，调用一键分支同步后恢复就绪；
6. 执行 `bw export-html` 导出单文件离线 HTML，通过 `expression_check.check_offline_html` 零外部请求校验。
"""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright.bootstrap import BootstrapError, load_registered_workspaces, run_bootstrap  # noqa: E402
from boundwright.git_watcher import branch_slot_dir, record_branch_slot_baseline, sandbox_git_env  # noqa: E402
from boundwright.hook_runner import run_hook_cli  # noqa: E402
from boundwright.paths import ensure_module_scripts_on_path  # noqa: E402
from boundwright.playground import initialize_playground  # noqa: E402
from boundwright.server import BlueprintLiveServer, ensure_daemon_server, server_info_path  # noqa: E402


def _git(ws: Path, *args: str) -> str:
    env = dict(
        sandbox_git_env(),
        GIT_AUTHOR_NAME='E2E Tester',
        GIT_AUTHOR_EMAIL='e2e@boundwright.local',
        GIT_COMMITTER_NAME='E2E Tester',
        GIT_COMMITTER_EMAIL='e2e@boundwright.local',
    )
    proc = subprocess.run(['git', *args], cwd=ws, env=env, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


class _SocketpairHTTPConnection(http.client.HTTPConnection):
    def __init__(self, srv: BlueprintLiveServer) -> None:
        super().__init__('127.0.0.1', srv.port, timeout=8.0)
        self._srv = srv

    def connect(self) -> None:
        self.sock = self._srv.open_socketpair_connection()


def _http_json(
    srv: BlueprintLiveServer,
    path: str,
    *,
    method: str = 'GET',
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    hdrs = {'Host': f'127.0.0.1:{srv.port}', 'Accept': 'application/json', 'Connection': 'close', **(headers or {})}
    raw_data = None
    if body is not None:
        hdrs['Content-Type'] = 'application/json'
        raw_data = json.dumps(body, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(f'{srv.url}{path}', data=raw_data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8') or '{}')
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode('utf-8') or '{}')
    except (PermissionError, urllib.error.URLError) as exc:
        if isinstance(exc, urllib.error.URLError) and not isinstance(exc.reason, PermissionError):
            raise
        conn = _SocketpairHTTPConnection(srv)
        try:
            conn.request(method, path, body=raw_data, headers=hdrs)
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read().decode('utf-8') or '{}')
        finally:
            conn.close()


def _open_sse(srv: BlueprintLiveServer):
    req = urllib.request.Request(f'{srv.url}/api/events', headers={'Accept': 'text/event-stream'})
    try:
        return urllib.request.urlopen(req, timeout=8.0), None
    except (PermissionError, urllib.error.URLError) as exc:
        if isinstance(exc, urllib.error.URLError) and not isinstance(exc.reason, PermissionError):
            raise
        conn = _SocketpairHTTPConnection(srv)
        conn.request('GET', '/api/events', headers={'Host': f'127.0.0.1:{srv.port}', 'Accept': 'text/event-stream'})
        return conn.getresponse(), conn


def _seed_playground_with_drift_and_orphan(ws: Path) -> str:
    """在靶场工作区构建包含 orders 状态机（含 DRIFT 跃迁 + ORPHAN_IMPL 单元）与 coupons（L0 黑盒）的模型和蓝图。"""
    ensure_module_scripts_on_path('system-understanding', 'understanding-model', 'document-expression')
    from orphan_clustering import cluster_orphan_units, register_orphan_clusters
    from understanding_model_api import (
        REVIEW_CHECKS,
        checked,
        claim_from_entry,
        conformance,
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
        save_blueprint,
    )
    from boundwright.intent_store import build_tolerant_readiness_request

    stamp = '2026-11-27T12:00:00+08:00'
    scope = 'playground 订单与优惠券双模块闭环验证'
    chk = {'status': 'passed', 'source': 'e2e', 'date': stamp, 'reason': 'ok'}
    work = {
        'contractVersion': '1.0',
        'recordId': 'work-pg-e2e',
        'snapshotVersion': 1,
        'previousVersion': None,
        'savedAt': stamp,
        'synthetic': True,
        'project': {
            'id': 'playground-e2e',
            'name': 'Playground E2E',
            'goal': {'value': '验证订单履约状态守卫与存量无主实现闭环治理', 'reason': '', 'sourceRefs': ['owner-1'], 'scope': scope, 'date': stamp},
        },
        'session': {'goal': '破冰建图', 'scope': scope, 'activeModuleIds': ['orders', 'coupons'], 'round': 1},
        'inputs': [{
            'id': 'inp-1',
            'identity': {'contractVersion': '1.0', 'seriesId': 's-e2e', 'round': 1, 'bundleId': 'b-e2e', 'digest': 'd' * 64},
            'locator': 'synthetic', 'access': 'accessible', 'validity': {'status': 'current', 'reason': ''},
            'goal': 'scan', 'scope': {'declared': ['r:orders'], 'peripheral': ['r:coupons'], 'excluded': [], 'focus': ['r:orders'], 'actual': ['r:orders']},
            'result': 'completed', 'seriesResult': 'completed', 'limitations': [],
            'objects': [{'id': 'obs-1', 'kind': 'observation', 'validity': {'status': 'current', 'reason': ''}}],
            'reason': '',
        }],
        'sources': [
            {
                'id': 'owner-1', 'kind': 'owner', 'actor': 'Owner', 'date': stamp, 'scope': scope,
                'statement': '已发货订单严禁直接取消；优惠券模块暂划为外围黑盒保护区。',
                'representation': 'summary', 'synthetic': True, 'intent': 'confirm',
                'validity': {'status': 'current', 'reason': ''}, 'inputRef': None, 'sourceRefs': [],
            },
            {
                'id': 'inv-1', 'kind': 'investigation', 'actor': 'Investigator', 'date': stamp, 'scope': scope,
                'statement': '读取 orders/service.py、demo_cli.py 与 coupons/wallet.py。',
                'representation': 'summary', 'synthetic': True, 'intent': 'report',
                'validity': {'status': 'current', 'reason': ''},
                'inputRef': {'inputId': 'inp-1', 'objectId': 'obs-1'}, 'sourceRefs': [],
            },
        ],
        'modules': [
            {
                'id': 'orders', 'name': '订单服务', 'purpose': '管理订单支付、发货与取消生命周期', 'boundary': '专属 orders/ 目录',
                'basis': '核心聚焦模块', 'status': 'agreed', 'sourceRefs': ['owner-1', 'inv-1'],
                'codeMapping': ['orders/service.py', 'demo_cli.py'], 'relatedModuleIds': [],
            },
            {
                'id': 'coupons', 'name': '优惠券钱包', 'purpose': '管理优惠券核销账本', 'boundary': '外围 L0 黑盒保护',
                'basis': '外围隔离模块', 'status': 'agreed', 'sourceRefs': ['owner-1', 'inv-1'],
                'codeMapping': ['coupons/wallet.py'], 'relatedModuleIds': [],
            },
        ],
        'entries': [],
        'questions': [],
        'decisions': [],
        'freezes': [],
        'revisions': [],
        'impacts': [],
        'moduleMappings': [],
        'followups': [],
        'handoff': {'scope': scope, 'next': ['建模与出图'], 'limitations': []},
        'checks': {k: dict(chk) for k in ('mechanical', 'host', 'independent')},
    }

    for mid in ('orders', 'coupons'):
        for suffix, kind, stmt in (
            ('purpose', 'purpose', f'{mid} 核心业务使命'),
            ('actor', 'object', f'{mid} 业务操作角色'),
            ('entity', 'object', f'{mid} 领域实体'),
            ('rule', 'rule', '已发货状态严禁直接执行取消退款' if mid == 'orders' else '优惠券账本一致性规则'),
            ('flow', 'scenario', f'{mid} 标准业务推进流程'),
            ('clean', 'rule', f'{mid} 结构复核基线'),
        ):
            work['entries'].append({
                'id': f'{mid}-{suffix}', 'version': 1, 'moduleId': mid, 'kind': kind, 'statement': stmt, 'scope': scope,
                'sourceRefs': ['owner-1', 'inv-1'],
                'implementation': {'value': f'源码定位 {mid}', 'reason': '', 'sourceRefs': ['inv-1'], 'scope': scope, 'date': stamp},
                'usage': {'value': '生产运行', 'reason': '', 'sourceRefs': ['owner-1'], 'scope': scope, 'date': stamp},
                'planning': {'value': None, 'reason': '已落地', 'sourceRefs': [], 'scope': scope, 'date': stamp},
                'review': {'status': 'confirmed', 'sourceRefs': ['owner-1']},
                'validity': {'status': 'current', 'reason': ''},
                'freezeRefs': [], 'relatedEntryRefs': [], 'relatedModuleIds': [],
            })
    work['entries'].append({
        'id': 'orders-drift-obs', 'version': 1, 'moduleId': 'orders', 'kind': 'rule',
        'statement': '现存 cancel_order 缺少发货状态守卫，已发货订单仍被错误取消（实现偏差）',
        'scope': scope, 'sourceRefs': ['owner-1', 'inv-1'],
        'implementation': {'value': 'orders/service.py:cancel_order 未检查 is_shipped', 'reason': '', 'sourceRefs': ['inv-1'], 'scope': scope, 'date': stamp},
        'usage': {'value': '存量缺陷', 'reason': '', 'sourceRefs': ['inv-1'], 'scope': scope, 'date': stamp},
        'planning': {'value': '修复发货后取消守卫', 'reason': '待收口', 'sourceRefs': ['owner-1'], 'scope': scope, 'date': stamp},
        'review': {'status': 'confirmed', 'sourceRefs': ['owner-1']},
        'validity': {'status': 'current', 'reason': ''},
        'freezeRefs': [], 'relatedEntryRefs': [], 'relatedModuleIds': [],
    })

    clusters = cluster_orphan_units(
        [
            {
                'id': 'vip-audit-skip',
                'moduleId': 'orders',
                'path': 'demo_cli.py',
                'symbol': 'run_vip_shortcut',
                'sourceRefs': ['inv-1'],
                'hint': '内测演示脚本快捷跳过风控校验逻辑',
            }
        ],
        modules=work['modules'],
    )
    work = register_orphan_clusters(work, clusters, synthetic=True)
    cid = clusters[0]['clusterId']

    slot_dir = branch_slot_dir(ws, 'main')
    slot_dir.mkdir(parents=True, exist_ok=True)
    work_path = slot_dir / 'work.json'
    work_path.write_bytes(encode(work))

    model, tasks = start_model_from_work(work_path, 'model-pg-e2e')
    iid = model['inputs'][0]['id']
    inv_ref = f'{iid}#inv-1'

    for entry in work['entries']:
        is_inf = entry['review']['status'] != 'confirmed'
        cl = claim_from_entry(
            model,
            iid,
            ref(entry),
            f"c-{entry['id']}",
            kind='inferred' if is_inf else 'observed',
        )
        if entry['moduleId'] == 'orders':
            cl['context']['subjectRefs'] = ['orders-obj-el@1']
        if is_inf:
            cl['reason'] = '存量无主实现候选推断待确认'
        model['claims'].append(cl)

    c = lambda k: f'c-{k}@1'
    mod_map = {m['id']: m for m in model['modules']}
    no_shipped_rule_ref = ''

    for mid in ('orders', 'coupons'):
        actor_el = element(f'{mid}-actor-el', 'runtime-participant', f'{mid}-actor', [mid], [c(f'{mid}-actor')], definition_refs=[c(f'{mid}-actor')])
        obj_el = element(f'{mid}-obj-el', 'object', f'{mid}-entity', [mid], [c(f'{mid}-entity')], definition_refs=[c(f'{mid}-entity')])
        rule_el = element(
            f'{mid}-guard-el', 'rule', f'{mid} 核心守卫规则', [mid], [c(f'{mid}-rule')], definition_refs=[c(f'{mid}-rule')],
            details={'conditionRefs': [c(f'{mid}-rule')], 'effectRefs': [c(f'{mid}-flow')], 'exceptionRefs': [], 'unknownRefs': []},
            gaps=[gap('details.exceptionRefs', '无例外', status='not-applicable', claim_refs=[c(f'{mid}-rule')])],
        )
        if mid == 'orders':
            no_shipped_rule_ref = ref(rule_el)
        sc_el = element(
            f'{mid}-scene-el', 'scenario', f'{mid} 核心场景', [mid], [c(f'{mid}-flow')], definition_refs=[c(f'{mid}-flow')],
            details={
                'triggerRefs': [c(f'{mid}-flow')], 'actorRefs': [ref(actor_el)], 'preconditionRefs': [c(f'{mid}-rule')],
                'entryStepIds': ['s1'],
                'steps': [{'id': 's1', 'actorRef': ref(actor_el), 'actionRef': c(f'{mid}-flow'), 'inputRefs': [], 'outputRefs': [], 'stateChangeRefs': [], 'relationRefs': []}],
                'links': [{'id': 'l1', 'fromStepId': 's1', 'toStepId': None, 'outcomeRef': c(f'{mid}-flow'), 'kind': 'sequence', 'conditionRefs': [], 'claimRefs': [c(f'{mid}-flow')], 'parallelGroupId': None}],
                'outcomeRefs': [c(f'{mid}-flow')], 'ruleRefs': [ref(rule_el)], 'unknownRefs': [], 'parallelGroups': [],
            },
        )
        u_path = 'orders/service.py' if mid == 'orders' else 'coupons/wallet.py'
        unit_el = element(f'{mid}-core', 'code-unit', f'{mid}-core', [mid], [c(f'{mid}-flow')], definition_refs=[c(f'{mid}-flow')])
        model['elements'].extend([actor_el, obj_el, rule_el, sc_el, unit_el])

        m_obj = mod_map[mid]
        m_obj['coreRefs'] = [c(f'{mid}-purpose'), c(f'{mid}-rule'), c(f'{mid}-flow')]
        m_obj['coverage']['purpose'] = {'status': 'described', 'reason': '', 'refs': [c(f'{mid}-purpose')]}
        m_obj['coverage']['actors'] = {'status': 'described', 'reason': '', 'refs': [ref(actor_el)]}
        m_obj['coverage']['objects'] = {'status': 'described', 'reason': '', 'refs': [ref(obj_el)]}
        m_obj['coverage']['rules'] = {'status': 'described', 'reason': '', 'refs': [ref(rule_el)]}
        m_obj['coverage']['scenarios'] = {'status': 'described', 'reason': '', 'refs': [ref(sc_el)]}
        m_obj['coverage']['connections'] = {'status': 'not-applicable', 'reason': '独立模块验证', 'refs': [c(f'{mid}-clean')]}
        m_obj['smellReview'] = {
            k: smell_review('not-found', 'ok', [c(f'{mid}-clean')])
            for k in ('implicit-state-flags', 'cross-aggregate-mutation', 'io-entangled-decision', 'variation-branch-sprawl')
        }

    # 为 orders 添加含 DRIFT 跃迁（shipped -> cancelled 违背守卫）的状态机
    sm_states = [
        state('start', '起点', 'initial'),
        state('paid', '已支付', claim_refs=[c('orders-flow')]),
        state('shipped', '已发货', claim_refs=[c('orders-flow')]),
        state('cancelled', '已取消', 'terminal', claim_refs=[c('orders-rule')]),
        state('completed', '已完成', 'terminal', claim_refs=[c('orders-flow')]),
    ]
    sm_events = [
        {'id': 'ship', 'name': '仓库发货', 'claimRefs': [c('orders-flow')]},
        {'id': 'confirm-receipt', 'name': '确认收货', 'claimRefs': [c('orders-flow')]},
        {'id': 'cancel', 'name': '申请取消', 'claimRefs': [c('orders-rule')]},
    ]
    sm_tr = [
        transition('t-enter', 'start', 'paid', None, []),
        transition('t-ship', 'paid', 'shipped', 'ship', [c('orders-flow')], code_unit_refs=['orders-core']),
        transition('t-cancel-paid', 'paid', 'cancelled', 'cancel', [c('orders-rule')], guard_refs=[no_shipped_rule_ref], code_unit_refs=['orders-core']),
        transition(
            't-cancel-shipped-drift',
            'shipped',
            'cancelled',
            'cancel',
            [c('orders-drift-obs')],
            drift=conformance('conflicts-intent', '已发货订单缺失拦截守卫被错误取消', [c('orders-rule')]),
            code_unit_refs=['orders-core'],
        ),
        transition('t-complete', 'shipped', 'completed', 'confirm-receipt', [c('orders-flow')], code_unit_refs=['orders-core']),
    ]
    sm_na = [
        {'stateId': 'paid', 'eventId': 'confirm-receipt', 'claimRefs': [c('orders-flow')], 'reason': '未发货不可确认收货'},
        {'stateId': 'shipped', 'eventId': 'ship', 'claimRefs': [c('orders-flow')], 'reason': '已发货无需重复发货'},
    ]
    sm_orders = state_machine(
        'order-lifecycle',
        'entity-lifecycle',
        '订单履约状态机',
        ['orders'],
        [c('orders-flow'), c('orders-rule')],
        subject_ref='orders-obj-el@1',
        states=sm_states,
        events=sm_events,
        transitions=sm_tr,
        not_applicable=sm_na,
        invariants=[{
            'id': 'inv-no-cancel-after-ship',
            'kind': 'required-guard',
            'targetStateId': 'cancelled',
            'requiredGuardRefs': [no_shipped_rule_ref],
            'claimRefs': [c('orders-rule')],
        }],
    )
    model['stateMachines'].append(sm_orders)
    mod_map['orders']['coverage']['stateMachines'] = {'status': 'described', 'reason': '', 'refs': [ref(sm_orders)]}
    mod_map['coupons']['coverage']['stateMachines'] = {'status': 'not-applicable', 'reason': '外围黑盒暂不展开', 'refs': [c('coupons-clean')]}

    orphan_el = element('vip-audit-skip', 'code-unit', 'run_vip_shortcut', ['orders'], [c(cid)], definition_refs=[c(cid)])
    model['elements'].append(orphan_el)

    model['codeOwnership'] = {
        'owned': [
            {'id': 'orders-core', 'moduleId': 'orders', 'paths': ['orders/service.py'], 'symbols': ['OrderService'], 'sourceRefs': [inv_ref]},
            {'id': 'vip-audit-skip', 'moduleId': 'orders', 'paths': ['demo_cli.py'], 'symbols': ['run_vip_shortcut'], 'sourceRefs': [inv_ref]},
            {'id': 'coupons-core', 'moduleId': 'coupons', 'paths': ['coupons/wallet.py'], 'symbols': ['CouponWallet'], 'sourceRefs': [inv_ref]},
        ],
        'sharedInfra': [],
        'entangledDrift': [],
    }

    for t_item in tasks['tasks']:
        t_item.update(
            status='completed',
            modelRefs=sorted(r for r, o in index(model).items() if t_item['moduleId'] in o.get('moduleIds', [o['id']])),
            next='ready',
        )
    model = record_semantic_review(
        model,
        'rev-e2e-init',
        sorted(index(model)),
        executor={'kind': 'author', 'id': 'e2e'},
        status='passed',
        checks={k: 'passed' for k in REVIEW_CHECKS},
        source_refs=[f'{iid}#owner-1', inv_ref],
        reason='初始建图复核',
        unmeasured=[],
    )
    checked(model, tasks)
    saved_model, _ = save_model(ws, slot_dir / 'model', model, tasks, 0)

    readiness = [
        evaluate_readiness(
            saved_model,
            build_tolerant_readiness_request(saved_model, ['orders', 'coupons'], source='e2e', reason='init'),
        )
    ]
    draft_ir = build_ir(saved_model, module_ids=['orders', 'coupons'])
    decisions = [
        decision_for(draft_ir, 'orders', 'L2', 'Owner', '主力改造模块'),
        decision_for(draft_ir, 'coupons', 'L0', 'Owner', '外围黑盒保护模块'),
    ]
    bp_cfg = {
        'contractVersion': '1.0',
        'id': 'pg-e2e-bp',
        'title': 'Playground 交互式蓝图',
        'audience': '项目负责人与研发工程师',
        'readerGoals': ['审阅需求实现对照与状态偏差'],
        'defaultFilter': 'all',
        'groups': [],
    }
    bp_files = generate(saved_model, bp_cfg, readiness, decisions)
    save_blueprint(ws, slot_dir / 'blueprint', bp_files, 0)

    head_sha = _git(ws, 'rev-parse', 'HEAD')
    record_branch_slot_baseline(
        ws,
        branch='main',
        head_commit=head_sha,
        model_binding=draft_ir['model'],
        controlled_paths=['orders/service.py', 'demo_cli.py'],
        protected_paths=['coupons/wallet.py'],
    )
    return cid


def _upgrade_drift_to_verified(ws: Path) -> None:
    """模拟编码代理完成 orders/service.py 守卫修复后更新理解模型与蓝图快照，使 DRIFT 跃迁转绿为 VERIFIED。"""
    ensure_module_scripts_on_path('understanding-model', 'document-expression')
    from understanding_model_api import (
        REVIEW_CHECKS,
        checked,
        current_refs,
        index,
        load_model,
        record_semantic_review,
        ref,
        save_model,
    )
    from document_expression_api import evaluate_readiness, generate, load_blueprint, save_blueprint
    from boundwright.intent_store import build_tolerant_readiness_request

    slot_dir = branch_slot_dir(ws, 'main')
    model, tasks = load_model(ws, slot_dir / 'model')
    old_bp, bp_meta = load_blueprint(ws, slot_dir / 'blueprint')
    bp_cfg = json.loads(old_bp['config.json'])
    old_decisions = json.loads(old_bp['decisions.json'])

    import copy
    cur_sm = max((sm for sm in model['stateMachines'] if sm['id'] == 'order-lifecycle'), key=lambda x: x['version'])
    next_sm = copy.deepcopy(cur_sm)
    next_sm['version'] = cur_sm['version'] + 1
    guard_ref = next(ref(e) for e in model['elements'] if e['id'] == 'orders-guard-el')
    for tr in next_sm['transitions']:
        if tr['id'] == 't-cancel-shipped-drift':
            tr['kind'] = 'forbidden'
            tr['toStateId'] = None
            tr['claimRefs'] = ['c-orders-rule@1']
            tr['guardRefs'] = [guard_ref]
            tr['conformance'] = {'status': 'conforms', 'reason': '', 'claimRefs': []}
    model['stateMachines'].append(next_sm)
    model['revisions'].append({
        'id': f'rev-sm-v{next_sm["version"]}',
        'beforeRef': ref(cur_sm),
        'afterRef': ref(next_sm),
        'reason': '补齐发货状态取消拦截守卫，消除 DRIFT 反例',
    })

    cur_mod = max((m for m in model['modules'] if m['id'] == 'orders'), key=lambda x: x['version'])
    next_mod = copy.deepcopy(cur_mod)
    next_mod['version'] = cur_mod['version'] + 1
    next_mod['coverage']['stateMachines']['refs'] = [ref(next_sm)]
    model['modules'].append(next_mod)
    model['revisions'].append({
        'id': f'rev-orders-v{next_mod["version"]}',
        'beforeRef': ref(cur_mod),
        'afterRef': ref(next_mod),
        'reason': '绑定更新后的订单状态机版本',
    })

    cur_claims = [
        cl for cl in model['claims']
        if cl['version'] == max(x['version'] for x in model['claims'] if x['id'] == cl['id'])
        and ref(cur_mod) in cl.get('context', {}).get('subjectRefs', ())
    ]
    for cl_prev in cur_claims:
        cl_next = copy.deepcopy(cl_prev)
        cl_next['version'] = cl_prev['version'] + 1
        cl_next['context']['subjectRefs'] = [
            ref(next_mod) if s == ref(cur_mod) else s
            for s in cl_prev['context']['subjectRefs']
        ]
        model['claims'].append(cl_next)
        model['revisions'].append({
            'id': f'rev-cl-{cl_next["id"]}-v{cl_next["version"]}',
            'beforeRef': ref(cl_prev),
            'afterRef': ref(cl_next),
            'reason': '同步升级模块主体引用',
        })
        for el in [e for e in model['elements'] if e['version'] == max(x['version'] for x in model['elements'] if x['id'] == e['id'])]:
            if ref(cl_prev) in el.get('claimRefs', ()) or ref(cl_prev) in el.get('definitionRefs', ()):
                el_next = copy.deepcopy(el)
                el_next['version'] = el['version'] + 1
                el_next['claimRefs'] = [ref(cl_next) if r == ref(cl_prev) else r for r in el_next['claimRefs']]
                el_next['definitionRefs'] = [ref(cl_next) if r == ref(cl_prev) else r for r in el_next['definitionRefs']]
                model['elements'].append(el_next)
                model['revisions'].append({
                    'id': f'rev-el-{el_next["id"]}-v{el_next["version"]}',
                    'beforeRef': ref(el),
                    'afterRef': ref(el_next),
                    'reason': '同步升级元素断言引用',
                })

    cur_el_map = {
        e['id']: ref(e)
        for e in model['elements']
        if e['version'] == max(x['version'] for x in model['elements'] if x['id'] == e['id'])
    }
    cur_cl_map = {
        cl['id']: ref(cl)
        for cl in model['claims']
        if cl['version'] == max(x['version'] for x in model['claims'] if x['id'] == cl['id'])
    }
    cur_rels = [
        r for r in model['relations']
        if r['version'] == max(x['version'] for x in model['relations'] if x['id'] == r['id'])
    ]
    for r_prev in cur_rels:
        f_id = r_prev['fromRef'].split('@')[0]
        t_id = r_prev['toRef'].split('@')[0]
        new_from = ref(next_mod) if r_prev['fromRef'] == ref(cur_mod) else cur_el_map.get(f_id, r_prev['fromRef'])
        new_to = ref(next_mod) if r_prev['toRef'] == ref(cur_mod) else cur_el_map.get(t_id, r_prev['toRef'])
        new_crefs = [cur_cl_map.get(cr.split('@')[0], cr) for cr in r_prev['claimRefs']]
        if (new_from, new_to, new_crefs) != (r_prev['fromRef'], r_prev['toRef'], r_prev['claimRefs']):
            r_next = copy.deepcopy(r_prev)
            r_next['version'] = r_prev['version'] + 1
            r_next['fromRef'] = new_from
            r_next['toRef'] = new_to
            r_next['claimRefs'] = new_crefs
            model['relations'].append(r_next)
            model['revisions'].append({
                'id': f'rev-rel-{r_next["id"]}-v{r_next["version"]}',
                'beforeRef': ref(r_prev),
                'afterRef': ref(r_next),
                'reason': '同步升级关系端点与断言引用',
            })

    for t_item in tasks['tasks']:
        if t_item['status'] != 'retired':
            t_item['status'] = 'completed'
            t_item['modelRefs'] = sorted(
                r for r, o in index(model).items()
                if t_item['moduleId'] in o.get('moduleIds', [o['id']])
            )
    owner_src = model['modules'][0]['sourceRefs'][0]
    model = record_semantic_review(
        model,
        f'rev-fix-{model["revision"] + 1}',
        sorted(current_refs(model)),
        executor={'kind': 'author', 'id': 'agent-loop'},
        status='passed',
        checks={k: 'passed' for k in REVIEW_CHECKS},
        source_refs=[owner_src],
        reason='验证订单守卫修复转绿',
        unmeasured=[],
    )
    old_rev = model['revision']
    checked(model, tasks)
    saved_model, _ = save_model(ws, slot_dir / 'model', model, tasks, old_rev)

    readiness = [
        evaluate_readiness(
            saved_model,
            build_tolerant_readiness_request(saved_model, ['orders', 'coupons'], source='bw-apply', reason='verified'),
        )
    ]
    new_bp = generate(saved_model, bp_cfg, readiness, old_decisions)
    save_blueprint(ws, slot_dir / 'blueprint', new_bp, bp_meta['revision'])


class InteractiveBlueprintEndToEndLoopTests(unittest.TestCase):
    def test_full_bootstrap_serve_clarify_apply_sse_branch_and_offline_export_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'
            ag_plugins = base / 'ag-config/plugins'
            ws = base / 'playground-repo'
            initialize_playground(output=ws)

            with mock.patch.dict(
                os.environ,
                {
                    'BOUNDWRIGHT_HOME': str(bw_home),
                    'BW_ANTIGRAVITY_PLUGINS_DIR': str(ag_plugins),
                },
                clear=False,
            ):
                # 1) 一键自举绑定靶场仓库并验证多仓库注册与插件全家桶落盘
                boot = run_bootstrap(ws, auto_host=True, start_server=False, install_plugin=True)
                self.assertEqual('bootstrapped', boot['status'])
                self.assertTrue((ag_plugins / 'boundwright/plugin.json').is_file())
                self.assertTrue((ag_plugins / 'boundwright/mcp_config.json').is_file())
                self.assertTrue((ag_plugins / 'boundwright/hooks.json').is_file())
                self.assertEqual(str(ws), load_registered_workspaces(bw_home)[0]['path'])

                # 2) 初始化含 DRIFT + ORPHAN_IMPL + L0 黑盒的分支槽快照并启动 bw serve
                orphan_cid = _seed_playground_with_drift_and_orphan(ws)

                with BlueprintLiveServer(ws, poll_interval=0.08) as srv:
                    token = json.loads(server_info_path(ws).read_text(encoding='utf-8'))['csrfToken']
                    sse_events: list[tuple[str, dict]] = []
                    sse_connected = threading.Event()
                    stop_sse = threading.Event()

                    def _sse_worker():
                        stream, conn = _open_sse(srv)
                        try:
                            ev_name = ''
                            while not stop_sse.is_set():
                                raw_line = stream.readline().decode('utf-8')
                                if not raw_line:
                                    break
                                line = raw_line.rstrip('\r\n')
                                if line.startswith('event:'):
                                    ev_name = line.split(':', 1)[1].strip()
                                elif line.startswith('data:'):
                                    sse_events.append((ev_name, json.loads(line.split(':', 1)[1].strip())))
                                    if ev_name == 'connected':
                                        sse_connected.set()
                        finally:
                            try:
                                stream.close()
                            except Exception:
                                pass
                            if conn is not None:
                                conn.close()

                    t = threading.Thread(target=_sse_worker, daemon=True)
                    t.start()
                    self.assertTrue(sse_connected.wait(timeout=3.0))

                    # 3) 校验首屏「先需求、后实现」投影与无主实现澄清回流闭环
                    st_code, st_init = _http_json(srv, '/api/state')
                    self.assertEqual(200, st_code)
                    und_init = st_init['payload']['ir']['understanding']
                    self.assertTrue(und_init['defaultEntryView'])
                    self.assertEqual(1, und_init['summary']['orphanTodoCount'])
                    self.assertEqual(1, st_init['payload']['ir']['stateMachines'][0]['summary']['DRIFT'])

                    c_code, c_res = _http_json(
                        srv,
                        '/api/intents',
                        method='POST',
                        headers={'X-BW-CSRF-Token': token},
                        body={
                            'kind': 'clarify-understanding',
                            'targetModules': ['orders'],
                            'autoApply': True,
                            'payload': {
                                'clarifications': [
                                    {
                                        'clusterId': orphan_cid,
                                        'moduleId': 'orders',
                                        'decision': 'cleanup-planned',
                                        'unitIds': ['vip-audit-skip'],
                                        'paths': ['demo_cli.py'],
                                    }
                                ]
                            },
                        },
                    )
                    self.assertEqual(201, c_code, c_res)
                    _, st_after_clarify = _http_json(srv, '/api/state')
                    self.assertEqual(0, st_after_clarify['payload']['ir']['understanding']['summary']['orphanTodoCount'])

                    # 4) 验证 PreToolUse 钩子拦截 L0 黑盒写入 -> 提交改造意图单 -> 执行 bw apply 并实时推送转绿战报
                    _, hook_deny = run_hook_cli(
                        event_name='PreToolUse',
                        raw_stdin=json.dumps({
                            'workspacePaths': [str(ws)],
                            'hookEventName': 'PreToolUse',
                            'toolCall': {'name': 'edit_file', 'args': {'Path': str(ws / 'coupons/wallet.py')}},
                        }),
                    )
                    self.assertEqual('deny', hook_deny['decision'])

                    sol_code, sol_res = _http_json(
                        srv,
                        '/api/intents',
                        method='POST',
                        headers={'X-BW-CSRF-Token': token},
                        body={
                            'kind': 'implement-solutions',
                            'title': '修复订单已发货误取消 DRIFT',
                            'targetModules': ['orders'],
                            'allowedPaths': ['orders/service.py'],
                            'protectedPaths': ['coupons/wallet.py'],
                            'payload': {'solutions': [{'id': 'sol-drift-order-lifecycle', 'moduleId': 'orders'}]},
                        },
                    )
                    self.assertEqual(201, sol_code, sol_res)
                    act_id = sol_res['intent']['intentId']

                    self.assertEqual(0, bw_cli.main(['apply', act_id, '--workspace', str(ws), '--json']))

                    # 模拟代理修改受控文件、触发 PostToolUse 钩子、重生成转绿蓝图并封存意图单
                    svc_file = ws / 'orders/service.py'
                    svc_file.write_text(svc_file.read_text(encoding='utf-8') + '\n# guarded cancel\n', encoding='utf-8')
                    run_hook_cli(
                        event_name='PostToolUse',
                        raw_stdin=json.dumps({
                            'workspacePaths': [str(ws)],
                            'hookEventName': 'PostToolUse',
                            'toolCall': {'name': 'edit_file', 'args': {'Path': str(svc_file)}},
                        }),
                    )
                    _upgrade_drift_to_verified(ws)
                    self.assertEqual(0, bw_cli.main(['apply', act_id, '--workspace', str(ws), '--rebind-baseline', '--complete', '--json']))
                    srv.hub.check_updates()

                    _, st_green = _http_json(srv, '/api/state')
                    self.assertEqual(0, st_green['payload']['ir']['stateMachines'][0]['summary']['DRIFT'])
                    self.assertIsNotNone(st_green['blueprintDiff'])
                    self.assertGreaterEqual(len(st_green['blueprintDiff'].get('progress', [])), 1)

                    # 5) 切换 Git 新分支 -> 验证立即检出 diverged 冻结改造下发 -> 一键同步当前分支恢复就绪
                    _git(ws, ' add', '-A') if False else _git(ws, 'add', '-A')
                    _git(ws, 'commit', '-m', 'fix order cancel guard')
                    _git(ws, 'checkout', '-b', 'feat/next-iteration')
                    srv.hub.git_watcher.poll_once(force=True)
                    srv.hub.check_updates()

                    _, st_div = _http_json(srv, '/api/state')
                    self.assertEqual('diverged', st_div['gitSync']['mode'])
                    self.assertTrue(st_div['gitSync']['freezeActions'])

                    blocked_code, _ = _http_json(
                        srv,
                        '/api/intents',
                        method='POST',
                        headers={'X-BW-CSRF-Token': token},
                        body={'kind': 'implement-solutions', 'title': '分叉态应被拦截', 'targetModules': ['orders']},
                    )
                    self.assertEqual(409, blocked_code)

                    sync_code, sync_res = _http_json(
                        srv,
                        '/api/sync-branch',
                        method='POST',
                        headers={'X-BW-CSRF-Token': token},
                        body={},
                    )
                    self.assertEqual(200, sync_code, sync_res)
                    self.assertFalse(sync_res['gitSync']['freezeActions'])
                    self.assertTrue((branch_slot_dir(ws, 'feat/next-iteration') / 'BASELINE.json').is_file())

                    # 确认 SSE 全程收到了 snapshot.updated、agent.progress 与 git.changed
                    deadline = time.monotonic() + 2.5
                    while time.monotonic() < deadline:
                        ev_set = {n for n, _ in sse_events}
                        if {'snapshot.updated', 'agent.progress', 'git.changed'} <= ev_set:
                            break
                        time.sleep(0.05)
                    stop_sse.set()
                    ev_set = {n for n, _ in sse_events}
                    self.assertIn('snapshot.updated', ev_set)
                    self.assertIn('agent.progress', ev_set)
                    self.assertIn('git.changed', ev_set)

                    # 6) 导出单文件离线 HTML 并通过零外部请求审计
                    offline_out = ws / 'release-blueprint-offline.html'
                    self.assertEqual(
                        0,
                        bw_cli.main(['export-html', '--workspace', str(ws), '--output', str(offline_out), '--json']),
                    )
                    self.assertTrue(offline_out.is_file())
                    ensure_module_scripts_on_path('understanding-model', 'document-expression')
                    from expression_check import check_offline_html
                    errs: list[str] = []
                    check_offline_html(offline_out.read_text(encoding='utf-8'), offline_out.name, errs)
                    self.assertEqual([], errs)

    def test_shell_unverified_summary_and_escaped_defect_fast_lane_to_guard_ledger_loop(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            '_cli_status_helper',
            ROOT / 'tests/onboarding-and-distribution/test_cli_and_status.py',
        )
        assert spec and spec.loader
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)

        ensure_module_scripts_on_path('understanding-model', 'document-expression', 'repo-hardening')
        from hardening_cli import compute_workspace_digest
        from hardening_store import load_hardening, save_hardening
        from understanding_model_api import encode

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'escaped-e2e'
            ws.mkdir(parents=True)
            _git(ws, 'init', '-b', 'main')
            (ws / '.gitignore').write_text('.boundwright/\n__pycache__/\n', encoding='utf-8')
            helper._build_mini_hardened_workspace(ws)
            _git(ws, 'add', '-A')
            _git(ws, 'commit', '-m', 'init hardened mini workspace')

            self.assertEqual(
                0,
                bw_cli.main(['install', '--workspace', str(ws), '--workpack-adapter', 'builtin', '--json']),
            )

            (ws / 'tests/test_orders_contract.py').write_text(
                'import unittest\nfrom orders.service import pay_order\n\n'
                'class OrdersBillingContractTests(unittest.TestCase):\n'
                '    def test_contract_state(self):\n'
                '        self.assertEqual("paid", pay_order("created"))\n',
                encoding='utf-8',
            )
            _git(ws, 'add', 'tests/test_orders_contract.py')
            _git(ws, 'commit', '-m', 'add shell contract test file')

            # 为 orders 注入尚未实跑的跨模块契约命令，并刷新既有纯核单测回执摘要
            h_dir = ws / '.boundwright/hardening'
            h_files, h_meta = load_hardening(ws, h_dir)
            manifest = json.loads(h_files['hardening-manifest.json'])
            receipts_doc = json.loads(h_files['run-receipts.json'])
            for mod in manifest['modules']:
                if mod['moduleId'] == 'orders':
                    mod['publicEntryPaths'] = ['orders/service.py']
                    mod['testSuites']['tier2Contracts'] = [
                        {
                            'boundaryId': 'orders-billing',
                            'peerModuleIds': ['billing'],
                            'command': 'python3 -m unittest tests/test_orders_contract.py',
                        }
                    ]
            manifest['routingIndex']['publicEntryPaths'] = {'orders': ['orders/service.py'], 'billing': []}
            fresh_digest = compute_workspace_digest(manifest, ws)
            for r in receipts_doc['receipts']:
                r['workspaceDigest'] = fresh_digest
            h_files['hardening-manifest.json'] = encode(manifest)
            h_files['run-receipts.json'] = encode(receipts_doc)
            save_hardening(ws, h_dir, h_files, expected_revision=h_meta['revision'], check_workspace=False)

            def _run_bw(*args: str, expect_code: int = 0) -> subprocess.CompletedProcess[str]:
                proc = subprocess.run(
                    [sys.executable, '-m', 'boundwright', *args],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(expect_code, proc.returncode, f'{args} -> stdout={proc.stdout}\nstderr={proc.stderr}')
                return proc

            with BlueprintLiveServer(ws, poll_interval=0.08) as srv:
                token = json.loads(server_info_path(ws).read_text(encoding='utf-8'))['csrfToken']

                # 1) 纯核单测通过但跨模块契约未实跑时：coreVerified=True, shellStatus='unverified', lastRunPassed=False
                st_code, st_shell = _http_json(srv, '/api/state')
                self.assertEqual(200, st_code)
                ord_summary = st_shell['payload']['workbench']['hardening']['orders']
                self.assertTrue(ord_summary['coreVerified'])
                self.assertEqual('unverified', ord_summary['shellStatus'])
                self.assertFalse(ord_summary['lastRunPassed'])
                self.assertEqual(0, ord_summary['activeGuardCount'])

                # 2) 在线创建真实漏测工作包（escaped）-> 评估上下文零防线预加载 -> 单次确认直达 build
                cr_code, cr_res = _http_json(
                    srv,
                    '/api/workpacks',
                    method='POST',
                    headers={'X-BW-CSRF-Token': token},
                    body={
                        'title': '修复拆单优惠券分摊尾差',
                        'kind': 'fix',
                        'fixMode': 'escaped',
                        'name': 'escaped-penny-e2e',
                        'origin': {'moduleIds': ['orders'], 'refs': [], 'summary': '联调发现余数丢失'},
                    },
                )
                self.assertEqual(201, cr_code, cr_res)
                wp_created = cr_res['workpack']
                self.assertEqual('escaped', wp_created['fixMode'])
                self.assertEqual('assess', wp_created['stage'])
                self.assertNotIn('regressionGuards', wp_created)

                wp_show = json.loads(
                    _run_bw('workpack', 'show', 'escaped-penny-e2e', '--workspace', str(ws), '--json').stdout
                )
                self.assertNotIn('regressionGuards', wp_show)

                wp_dir = ws / wp_created['location']
                (wp_dir / 'brief.md').write_text(
                    '# 漏测复盘：修复拆单优惠券分摊尾差\n\n'
                    '## 复现现象\n100 分拆 3 单丢失 1 分余数。\n\n'
                    '## 分流归类\n局部计价边界，登记代码级回归防线。\n\n'
                    '## 修复与防线要点\n余数归入末笔子单并绑定 `orders/service.py`。\n',
                    encoding='utf-8',
                )
                (wp_dir / 'tasks.md').write_text(
                    '# 任务\n\n- [x] 1.1 复现尾差红灯并修复沉淀回归防线\n',
                    encoding='utf-8',
                )

                cf_code, cf_res = _http_json(
                    srv,
                    '/api/workpacks/escaped-penny-e2e/confirm',
                    method='POST',
                    headers={'X-BW-CSRF-Token': token},
                    body={'gate': 'scope', 'by': 'Owner'},
                )
                self.assertEqual(200, cf_code, cf_res)
                self.assertEqual('build', cf_res['workpack']['stage'])
                self.assertEqual('confirmed', cf_res['workpack']['gateStatus']['scope'])
                self.assertEqual('confirmed', cf_res['workpack']['gateStatus']['spec'])
                self.assertTrue(cf_res['workpack']['executionRef'])

                # 3) 先复现红灯、再改码转绿；未登记防线前拒绝归档，登记防线并实跑后成功归档为 done
                svc_path = ws / 'orders/service.py'
                base_svc = svc_path.read_text(encoding='utf-8')
                svc_path.write_text(
                    base_svc
                    + '\ndef split_penny_shares(total_cents: int, count: int) -> list[int]:\n'
                    + '    return [total_cents // count] * count\n',
                    encoding='utf-8',
                )
                (ws / 'tests/test_penny_tail.py').write_text(
                    'import unittest\nfrom orders.service import split_penny_shares\n\n'
                    'class PennyTailE2ETests(unittest.TestCase):\n'
                    '    def test_split_remainder(self):\n'
                    '        self.assertEqual([33, 33, 34], split_penny_shares(100, 3))\n',
                    encoding='utf-8',
                )

                _run_bw(
                    'record-run',
                    '--workspace',
                    str(ws),
                    '--workpack',
                    'escaped-penny-e2e',
                    '--command',
                    'python3 -m unittest tests/test_penny_tail.py',
                    expect_code=1,
                )

                svc_path.write_text(
                    base_svc
                    + '\ndef split_penny_shares(total_cents: int, count: int) -> list[int]:\n'
                    + '    q, r = divmod(total_cents, count)\n'
                    + '    shares = [q] * count\n'
                    + '    shares[-1] += r\n'
                    + '    return shares\n',
                    encoding='utf-8',
                )
                _run_bw(
                    'record-run',
                    '--workspace',
                    str(ws),
                    '--workpack',
                    'escaped-penny-e2e',
                    '--command',
                    'python3 -m unittest tests/test_penny_tail.py',
                )
                _run_bw('record-run', '--workspace', str(ws), '--workpack', 'escaped-penny-e2e', '--all-tiers')

                p_block_asset = _run_bw(
                    'workpack', 'complete', 'escaped-penny-e2e', '--workspace', str(ws), '--json', expect_code=1
                )
                self.assertIn('尚未回写模型规则或登记回归防线', p_block_asset.stdout)

                p_guard = _run_bw(
                    'guard',
                    'add',
                    '--workspace',
                    str(ws),
                    '--workpack',
                    'escaped-penny-e2e',
                    '--module',
                    'orders',
                    '--watch',
                    'orders/service.py',
                    '--test-file',
                    'tests/test_penny_tail.py',
                    '--case',
                    'PennyTailE2ETests.test_split_remainder',
                    '--scenario',
                    '3 件商品用券拆单出现 0.01 元尾差',
                    '--reason',
                    '余数归入末笔子单防止少退',
                    '--post-hoc',
                    '--json',
                )
                self.assertEqual('added', json.loads(p_guard.stdout)['status'])

                _run_bw('record-run', '--workspace', str(ws), '--workpack', 'escaped-penny-e2e', '--all-tiers')
                p_done = _run_bw('workpack', 'complete', 'escaped-penny-e2e', '--workspace', str(ws), '--json')
                self.assertEqual('done', json.loads(p_done.stdout)['workpack']['stage'])

                # 4) 壳层契约与防线全部实跑有效后：lastRunPassed=True, shellStatus='verified', activeGuardCount=1
                _, st_locked = _http_json(srv, '/api/state')
                ord_locked = st_locked['payload']['workbench']['hardening']['orders']
                self.assertTrue(ord_locked['coreVerified'])
                self.assertEqual('verified', ord_locked['shellStatus'])
                self.assertTrue(ord_locked['lastRunPassed'])
                self.assertEqual(1, ord_locked['activeGuardCount'])

                # 5) 破坏受保护文件 orders/service.py 并按变更路由实跑 -> 失败回执精准唤醒 triggeredGuards
                svc_path.write_text(
                    base_svc
                    + '\ndef split_penny_shares(total_cents: int, count: int) -> list[int]:\n'
                    + '    return [0] * count\n',
                    encoding='utf-8',
                )
                p_wake = _run_bw(
                    'record-run', '--workspace', str(ws), '--changed', 'orders/service.py', expect_code=1
                )
                wake_data = json.loads(p_wake.stdout)
                self.assertEqual('failed', wake_data['status'])
                self.assertEqual(1, len(wake_data.get('triggeredGuards', [])))
                self.assertEqual('3 件商品用券拆单出现 0.01 元尾差', wake_data['triggeredGuards'][0]['scenario'])
                self.assertEqual('余数归入末笔子单防止少退', wake_data['triggeredGuards'][0]['reason'])

    def test_multi_repo_group_federation_and_cross_repo_hook_isolation(self):
        ensure_module_scripts_on_path('understanding-model', 'document-expression')
        from expression_check import check_offline_html

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'
            suite = base / 'acme-suite'
            api_ws = suite / 'acme-api'
            web_ws = suite / 'acme-web'
            initialize_playground(output=api_ws)
            initialize_playground(output=web_ws)

            with mock.patch.dict(os.environ, {'BOUNDWRIGHT_HOME': str(bw_home)}, clear=False):
                # 1) 非 Git 多子仓父目录无 --group 防呆拦截，显式 --group 批量独立自举且父目录零 .boundwright 污染
                with self.assertRaises(BootstrapError):
                    run_bootstrap(suite, auto_host=False, start_server=False, install_plugin=False)
                self.assertFalse((suite / '.boundwright').exists())

                boot = run_bootstrap(
                    suite,
                    auto_host=False,
                    start_server=False,
                    install_plugin=False,
                    group_mode=True,
                    group_id='acme-platform',
                    group_name='Acme Platform',
                )
                self.assertEqual('bootstrapped-group', boot['status'])
                self.assertTrue((suite / '.boundwright-group.json').is_file())
                self.assertFalse((suite / '.boundwright').exists())
                self.assertTrue((api_ws / '.boundwright').is_dir())
                self.assertTrue((web_ws / '.boundwright').is_dir())

                _seed_playground_with_drift_and_orphan(api_ws)
                _seed_playground_with_drift_and_orphan(web_ws)

                web_model_ptr = json.loads(
                    (branch_slot_dir(web_ws, 'main') / 'model/CURRENT.json').read_text(encoding='utf-8')
                )['directory']
                web_model_file = branch_slot_dir(web_ws, 'main') / 'model' / web_model_ptr / 'model.json'
                web_model_bytes_before = web_model_file.read_bytes()

                # 2) 上游发布契约、下游单向链接（含 1 条已检出 RESOLVED 与 1 条缺仓降级 UNRESOLVED_PEER），且单仓 model.json 零篡改
                self.assertEqual(
                    0,
                    bw_cli.main([
                        'peer', 'publish',
                        '--workspace', str(api_ws),
                        '--module', 'orders',
                        '--contract', 'orders.create.v1',
                        '--kind', 'http-api',
                        '--summary', '创建履约订单接口',
                        '--path', 'orders/service.py',
                        '--json',
                    ]),
                )
                self.assertEqual(
                    0,
                    bw_cli.main([
                        'peer', 'link',
                        '--workspace', str(web_ws),
                        '--module', 'orders',
                        '--to', 'acme-api:orders#orders.create.v1',
                        '--title', '前端结算台下单调用',
                        '--json',
                    ]),
                )
                self.assertEqual(
                    0,
                    bw_cli.main([
                        'peer', 'link',
                        '--workspace', str(web_ws),
                        '--module', 'orders',
                        '--to', 'missing-auth:sso#sso.token.v1',
                        '--title', '未检出认证服务只读降级',
                        '--json',
                    ]),
                )
                self.assertEqual(web_model_bytes_before, web_model_file.read_bytes())

                # 3) 单守护端口同时服务双仓、复用存活端口深链、自动聚合反向消费并拦截未注册路径
                with BlueprintLiveServer(web_ws, poll_interval=0.08) as srv:
                    reused = ensure_daemon_server(api_ws)
                    self.assertTrue(reused['reused'])
                    self.assertEqual(srv.port, reused['port'])
                    self.assertTrue(reused['url'].endswith('/?ws=acme-api'), reused)

                    c_web, st_web = _http_json(srv, '/api/state?ws=acme-web')
                    self.assertEqual(200, c_web)
                    self.assertEqual(str(web_ws), st_web['workspace'])
                    ws_by_alias = {w.get('alias'): w for w in st_web['workspaces']}
                    self.assertEqual('acme-platform', ws_by_alias['acme-api']['groupId'])
                    self.assertEqual('acme-platform', ws_by_alias['acme-web']['groupId'])

                    fed_web = st_web['payload']['workbench']['federation']
                    links_by_repo = {lnk['peerRef']['repo']: lnk for lnk in fed_web['peerLinks']}
                    self.assertEqual('RESOLVED', links_by_repo['acme-api']['status'])
                    self.assertEqual(str(api_ws), links_by_repo['acme-api']['targetWorkspacePath'])
                    self.assertEqual('orders', links_by_repo['acme-api']['peerRef']['moduleId'])
                    self.assertEqual('UNRESOLVED_PEER', links_by_repo['missing-auth']['status'])
                    self.assertEqual(2, len(st_web['payload']['ir']['externalBoundaries']))

                    c_api, st_api = _http_json(srv, '/api/state?ws=acme-api')
                    self.assertEqual(200, c_api)
                    self.assertEqual(str(api_ws), st_api['workspace'])
                    fed_api = st_api['payload']['workbench']['federation']
                    self.assertEqual(1, len(fed_api['publishedContracts']))
                    self.assertEqual(1, len(fed_api['consumedByPeers']))
                    inbound = fed_api['consumedByPeers'][0]
                    self.assertEqual('acme-web', inbound['repo'])
                    self.assertEqual(str(web_ws), inbound['workspacePath'])
                    self.assertEqual('orders', inbound['callerModuleId'])
                    self.assertEqual('orders', inbound['targetModuleId'])
                    self.assertEqual('orders.create.v1', inbound['contractId'])

                    c_unreg, _ = _http_json(srv, f'/api/state?ws={base}')
                    self.assertEqual(403, c_unreg)

                # 4) PreToolUse 严格隔离单会话写边界：允许跨仓只读与仓外临时草稿，无条件拦截跨目录修改兄弟子仓文件
                _, cross_read = run_hook_cli(
                    event_name='PreToolUse',
                    raw_stdin=json.dumps({
                        'workspacePaths': [str(web_ws)],
                        'hookEventName': 'PreToolUse',
                        'toolCall': {'name': 'read_file', 'args': {'Path': str(api_ws / 'orders/service.py')}},
                    }),
                )
                self.assertEqual('allow', cross_read['decision'])

                _, scratch_write = run_hook_cli(
                    event_name='PreToolUse',
                    raw_stdin=json.dumps({
                        'workspacePaths': [str(web_ws)],
                        'hookEventName': 'PreToolUse',
                        'toolCall': {'name': 'write_file', 'args': {'Path': str(base / 'scratch-note.md')}},
                    }),
                )
                self.assertEqual('allow', scratch_write['decision'])

                _, cross_write = run_hook_cli(
                    event_name='PreToolUse',
                    raw_stdin=json.dumps({
                        'workspacePaths': [str(web_ws)],
                        'hookEventName': 'PreToolUse',
                        'toolCall': {'name': 'edit_file', 'args': {'Path': '../acme-api/orders/service.py'}},
                    }),
                )
                self.assertEqual('deny', cross_write['decision'])
                self.assertIn('acme-api', cross_write.get('reason', ''))

                # 5) 含 UNRESOLVED_PEER 缺仓链接时离线 HTML 导出依然畅通且满足零外部网络请求不变量
                offline_out = web_ws / 'web-federation-offline.html'
                self.assertEqual(
                    0,
                    bw_cli.main(['export-html', '--workspace', str(web_ws), '--output', str(offline_out), '--json']),
                )
                html_text = offline_out.read_text(encoding='utf-8')
                errs: list[str] = []
                check_offline_html(html_text, offline_out.name, errs)
                self.assertEqual([], errs)
                self.assertIn('orders.create.v1', html_text)
                self.assertIn('UNRESOLVED_PEER', html_text)


if __name__ == '__main__':
    unittest.main()
