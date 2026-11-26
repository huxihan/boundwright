"""合成多栈演练：基于 TypeScript/NestJS/pnpm/Jest 技术画像与单轨 3.0 statechart-ir，
在隔离临时目录执行 hardening_cli.py plan 与 route，验证宿主测试栈对齐、三层覆盖账本生成、
模型级棘轮基线与最小回归路由（Radius 1 / Radius 2 / Radius 0 / 前置阻断施工包拦截）。
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))

from understanding_model_api import (  # noqa: E402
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
    relation,
    smell,
    smell_review,
    start_model_from_work,
    state,
    state_machine,
    transition,
)
from document_expression_api import build_ir, decision_for, export_change_packet  # noqa: E402

CLI = ROOT / 'assets/repo-hardening/scripts/hardening_cli.py'
STAMP = '2026-11-25T10:00:00+08:00'


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _u(val=None, reason='合成案例未调查', refs=None):
    return dict(value=val, reason='' if val is not None else reason, refs=list(refs or []))


def _build_synthetic_ts_nestjs_inputs(tmp_dir: Path):
    """构造 100% 合成的 TypeScript/NestJS/pnpm Monorepo 调查包、单轨 3.0 状态图 IR 与阻断施工包。"""
    inv_bundle = dict(
        investigation=dict(
            contractVersion='1.1',
            seriesId='synthetic-ts-nestjs-series',
            id='inv-ts-1',
            requestId='req-ts-1',
            round=1,
            previous=_u(None, '首轮合成调查'),
            goal='合成 TypeScript/NestJS Monorepo 技术画像基线',
            startedAt=STAMP,
            endedAt=STAMP,
            status='finalized',
            result='completed',
            resultReasons=['合成技术画像完成'],
            seriesResult='completed',
        ),
        request=dict(
            requestId='req-ts-1',
            goal='合成 TypeScript/NestJS Monorepo 技术画像基线',
            goalSource='user',
            roots=[dict(rootId='commerce-mono', path='/synthetic/commerce-mono', projects=['.', 'apps/api'], git=_u(None, '合成无 Git'))],
            scope=dict(declared=['commerce-mono:.'], peripheral=[], excluded=[], focus=[], actual=[]),
            context=[],
            policy=dict(
                outputRoot='/synthetic/out',
                authorizationSource='合成测试授权',
                ignore='conservative',
                sensitiveRules=['默认敏感项'],
                links='reject',
                budgets=dict(candidates=2000, perFileBytes=131072, totalBytes=2097152, visibleBytes=16384, toolCalls=120, activeSeconds=900),
                capabilities=['synthetic'],
                extraActions=[],
            ),
            previous=_u(None, '首轮合成调查'),
            followup=[],
        ),
        roots=[dict(rootId='commerce-mono', path='/synthetic/commerce-mono', projects=['.', 'apps/api'], git=_u(None, '合成无 Git'))],
        scope=dict(declared=['commerce-mono:.'], peripheral=[], excluded=[], focus=[], actual=[]),
        materials=[
            dict(
                id='mat-pkg', rootId='commerce-mono', path='package.json', type='config', discoveredBy='synthetic', readState='full',
                reads=[dict(readId='read-pkg', round=1, originRound=1, requestedRange=[1, 20], visibleRange=[1, 20], readAt=STAMP,
                            digest=_sha('pkg'), digestScope='full', processedBytes=_u(256, ''), visibleBytes=_u(256, ''),
                            truncated=False, confirmedVisible=True, validity='current', reason='合成全文回执')],
            ),
            dict(
                id='mat-api-pkg', rootId='commerce-mono', path='apps/api/package.json', type='config', discoveredBy='synthetic', readState='full',
                reads=[dict(readId='read-api-pkg', round=1, originRound=1, requestedRange=[1, 30], visibleRange=[1, 30], readAt=STAMP,
                            digest=_sha('api-pkg'), digestScope='full', processedBytes=_u(512, ''), visibleBytes=_u(512, ''),
                            truncated=False, confirmedVisible=True, validity='current', reason='合成全文回执')],
            ),
            dict(
                id='mat-spec', rootId='commerce-mono', path='apps/api/src/modules/messaging/messaging.service.spec.ts', type='test-definition',
                discoveredBy='synthetic', readState='full',
                reads=[dict(readId='read-spec', round=1, originRound=1, requestedRange=[1, 20], visibleRange=[1, 20], readAt=STAMP,
                            digest=_sha('spec'), digestScope='full', processedBytes=_u(256, ''), visibleBytes=_u(256, ''),
                            truncated=False, confirmedVisible=True, validity='current', reason='合成全文回执')],
            ),
        ],
        observations=[],
        leads=[],
        items=[],
        technicalProfile=dict(
            facets=[
                dict(rootId='commerce-mono', project=proj, category=cat, status='investigated', scope='合成清单', refs=['read-pkg'], reason='合成声明', round=1)
                for proj in ('.', 'apps/api') for cat in ('environment', 'dependency', 'selection', 'middleware')
            ],
            entries=[
                dict(
                    id='tp-ts', category='environment', name='TypeScript', rootId='commerce-mono', project='apps/api',
                    environment=_u('development', '', ['read-api-pkg']),
                    versions=dict(declaredConstraint=[_u('^5.5.0', '', ['read-api-pkg'])], lockedVersions=[], runtimeVersions=[]),
                    adoption=[dict(status='declared', environment=_u('development', '', ['read-api-pkg']), date=_u(STAMP, '', ['read-api-pkg']), refs=['read-api-pkg'])],
                    evidenceRefs=['read-api-pkg'], usage=_u('API 主语言', '', ['read-api-pkg']), planning=_u(), rationale=_u(),
                    dependency=dict(depth='direct', role='build', selectionReason='合成主语言', omissions='无'),
                    itemRefs=[], leadRefs=[], gapRefs=[], validity='current',
                ),
                dict(
                    id='tp-pnpm', category='environment', name='pnpm', rootId='commerce-mono', project='.',
                    environment=_u('development', '', ['read-pkg']),
                    versions=dict(declaredConstraint=[_u('9.x', '', ['read-pkg'])], lockedVersions=[], runtimeVersions=[]),
                    adoption=[dict(status='declared', environment=_u('development', '', ['read-pkg']), date=_u(STAMP, '', ['read-pkg']), refs=['read-pkg'])],
                    evidenceRefs=['read-pkg'], usage=_u('Monorepo 包管理器', '', ['read-pkg']), planning=_u(), rationale=_u(),
                    dependency=dict(depth='direct', role='build', selectionReason='合成包管理', omissions='无'),
                    itemRefs=[], leadRefs=[], gapRefs=[], validity='current',
                ),
                dict(
                    id='tp-nestjs', category='selection', name='@nestjs/core (NestJS)', rootId='commerce-mono', project='apps/api',
                    environment=_u('runtime', '', ['read-api-pkg']),
                    versions=dict(declaredConstraint=[_u('^10.0.0', '', ['read-api-pkg'])], lockedVersions=[], runtimeVersions=[]),
                    adoption=[dict(status='integrated', environment=_u('runtime', '', ['read-api-pkg']), date=_u(STAMP, '', ['read-api-pkg']), refs=['read-api-pkg'])],
                    evidenceRefs=['read-api-pkg'], usage=_u('后端服务框架', '', ['read-api-pkg']), planning=_u(), rationale=_u(),
                    dependency=dict(depth='direct', role='runtime', selectionReason='合成框架', omissions='无'),
                    itemRefs=[], leadRefs=[], gapRefs=[], validity='current',
                ),
                dict(
                    id='tp-jest', category='dependency', name='jest', rootId='commerce-mono', project='apps/api',
                    environment=_u('development', '', ['read-api-pkg']),
                    versions=dict(declaredConstraint=[_u('^29.7.0', '', ['read-api-pkg'])], lockedVersions=[], runtimeVersions=[]),
                    adoption=[dict(status='declared', environment=_u('development', '', ['read-api-pkg']), date=_u(STAMP, '', ['read-api-pkg']), refs=['read-api-pkg'])],
                    evidenceRefs=['read-api-pkg', 'read-spec'], usage=_u('单元与集成测试运行器', '', ['read-api-pkg']), planning=_u(), rationale=_u(),
                    dependency=dict(depth='direct', role='development', selectionReason='合成测试框架', omissions='无'),
                    itemRefs=[], leadRefs=[], gapRefs=[], validity='current',
                ),
            ],
        ),
        context=[],
        gaps=[],
        discrepancies=[],
        coverage=dict(
            budgets=dict(candidates=2000, perFileBytes=131072, totalBytes=2097152, visibleBytes=16384, toolCalls=120, activeSeconds=900),
            processedBytes=_u(1024, ''), visibleBytes=_u(1024, ''), candidateCount=_u(3, ''), toolCalls=_u(3, ''), activeSeconds=_u(1, ''),
            currentReadIds=['read-pkg', 'read-api-pkg', 'read-spec'], excluded=[], limitations=[], snapshot='non-atomic',
        ),
        diagnostics=[],
        handoff=dict(
            observationRefs=[], itemRefs=[], blockingGapRefs=[], nonBlockingGapRefs=[], next=['合成多栈演练'], responses=[],
            checks={k: dict(status='not-run', source='合成基线', date=STAMP, reason='仅用于模块 5 单测') for k in ('mechanical', 'host', 'independent')},
        ),
        idRegistry=['inv-ts-1', 'mat-pkg', 'mat-api-pkg', 'mat-spec', 'read-pkg', 'read-api-pkg', 'read-spec', 'tp-ts', 'tp-pnpm', 'tp-nestjs', 'tp-jest'],
    )

    scope = '合成 TypeScript/NestJS 多模块演练'
    modules_spec = [
        ('messaging', '即时消息', '管理消息投递与会话状态同步', '仅经 messaging.controller 暴露公开入口'),
        ('readiness', '就绪探针', '聚合依赖健康状态并向网关返回就绪信号', '只读探测依赖，不修改业务表'),
        ('catalog', '商品目录', '管理商品条目展示', '暂缓展开 L0 外围模块'),
        ('billing', '账单结算', '管理结算流水', '暂缓展开 L0 外围模块'),
        ('profiles', '用户画像', '管理用户偏好配置', '暂缓展开 L0 外围模块'),
    ]
    owner = dict(
        id='owner-ts', kind='owner', actor='合成负责人', date=STAMP, scope=scope,
        statement='合成确认模块职责与状态规则', representation='summary', synthetic=True,
        intent='confirm', validity=dict(status='current', reason=''), inputRef=None, sourceRefs=[],
    )
    inv_src = dict(
        id='inv-ts', kind='investigation', actor='合成模块 1 调查包', date=STAMP, scope=scope,
        statement='合成代码定位', representation='summary', synthetic=True, intent='report',
        validity=dict(status='current', reason=''), inputRef=dict(inputId='in-inv', objectId='obs-1'), sourceRefs=[],
    )
    work = dict(
        contractVersion='1.0', recordId='work-ts-nestjs', snapshotVersion=1, previousVersion=None, savedAt=STAMP,
        synthetic=True,
        project=dict(id='commerce-mono', name='合成电商服务', goal=dict(value='验证多栈硬化规划与路由', reason='', sourceRefs=['owner-ts'], scope=scope, date=STAMP)),
        session=dict(goal='合成多栈 3.0 建模', scope=scope, activeModuleIds=[m[0] for m in modules_spec], round=1),
        inputs=[dict(
            id='in-inv', identity=dict(contractVersion='1.0', seriesId='s-ts', round=1, bundleId='b-ts', digest='a' * 64),
            locator='synthetic/inv', access='accessible', validity=dict(status='current', reason=''), goal='合成',
            scope=dict(declared=['commerce-mono:.'], peripheral=[], excluded=[], focus=[], actual=[]),
            result='completed', seriesResult=None, limitations=['合成测试'],
            objects=[dict(id='obs-1', kind='observation', validity=dict(status='current', reason=''))], reason='',
        )],
        sources=[owner, inv_src],
        modules=[
            dict(id=mid, name=mname, purpose=purp, boundary=bnd, basis='合成职责划分', status='agreed',
                 sourceRefs=['owner-ts'], codeMapping=[], relatedModuleIds=[])
            for mid, mname, purp, bnd in modules_spec
        ],
        entries=[], questions=[], decisions=[], freezes=[], revisions=[], impacts=[], moduleMappings=[], followups=[],
        handoff=dict(scope=scope, next=['构建 3.0 模型'], limitations=['合成测试']),
        checks={k: dict(status='not-run', source='合成', date=STAMP, reason='单测') for k in ('mechanical', 'host', 'independent')},
    )

    def add_e(eid, mid, kind, stmt, *, observed=True, confirmed=True, related=(), plan=None):
        impl = dict(value='合成观察：' + stmt, reason='', sourceRefs=['inv-ts'], scope=scope, date=STAMP) if observed else dict(value=None, reason='尚未实现', sourceRefs=[], scope=scope, date=STAMP)
        pl = dict(value=plan, reason='', sourceRefs=['owner-ts'], scope=scope, date=STAMP) if plan else dict(value=None, reason='无规划', sourceRefs=[], scope=scope, date=STAMP)
        work['entries'].append(dict(
            id=eid, version=1, moduleId=mid, kind=kind, statement=stmt, scope=scope,
            sourceRefs=['owner-ts', 'inv-ts'] if observed else ['owner-ts'],
            implementation=impl, usage=dict(value=None, reason='合成未查使用', sourceRefs=[], scope=scope, date=STAMP),
            planning=pl, review=dict(status='confirmed', sourceRefs=['owner-ts']) if confirmed else dict(status='proposed', sourceRefs=[]),
            validity=dict(status='current', reason=''), freezeRefs=[], relatedEntryRefs=[], relatedModuleIds=list(related),
        ))

    add_e('msg-purpose', 'messaging', 'purpose', '负责会话消息出箱投递与多端连接同步。')
    add_e('msg-actor', 'messaging', 'object', '消息分发器负责将待发消息投递至网关。')
    add_e('msg-obj', 'messaging', 'object', '出箱消息是持久生命周期投递聚合。')
    add_e('msg-rule', 'messaging', 'rule', '消息必须先通过连接就绪校验后才允许标记为已送达。')
    add_e('msg-flow', 'messaging', 'scenario', '消息入队后经派发进入已送达；失败进入重试队列。')
    add_e('msg-drift', 'messaging', 'rule', '旧版直推分支绕过连接就绪校验直接把排队消息置为已送达。')
    add_e('msg-plan', 'messaging', 'plan', '规划新增死信归档分支。', observed=False, plan='后续版本实现死信归档')
    add_e('msg-internal', 'messaging', 'rule', '投递事件仅在对应阶段触发。')
    add_e('msg-smell', 'messaging', 'rule', '分发逻辑内嵌于 WebSocket IO 回调中。')
    add_e('msg-clean', 'messaging', 'rule', '未见散装标志、跨聚合直写与变体堆叠。')
    add_e('ready-purpose', 'readiness', 'purpose', '探测底层存储与消息通道就绪状态。')
    add_e('ready-actor', 'readiness', 'object', '健康探针执行器。')
    add_e('ready-obj', 'readiness', 'object', '就绪快照。')
    add_e('ready-rule', 'readiness', 'rule', '全部核心依赖健康时返回 ready。')
    add_e('ready-flow', 'readiness', 'scenario', '收到探测请求后返回 ready 或 degraded。')
    add_e('ready-internal', 'readiness', 'rule', '探测结果只在探测中产生。')
    add_e('ready-clean', 'readiness', 'rule', '就绪模块结构清晰，无四类病灶。')
    add_e('gate-handoff', 'messaging', 'connection', '消息模块在派发前读取就绪探针状态门禁。', related=['readiness'])
    add_e('catalog-share-plan', 'messaging', 'connection', '商品卡片分享交接协议尚待双方负责人确认。',
          observed=False, confirmed=False, related=['catalog'], plan='待确认跨模块契约')
    for l0_mid in ('catalog', 'billing', 'profiles'):
        add_e(f'{l0_mid}-purpose', l0_mid, 'purpose', f'{l0_mid} 外围业务职责。')

    work_path = tmp_dir / 'work.json'
    work_path.write_bytes(encode(work))
    model, tasks = start_model_from_work(work_path, 'model-ts-nestjs')
    iid = model['inputs'][0]['id']
    inv_ref = iid + '#inv-ts'
    for e in work['entries']:
        kind = 'design-intent' if e['id'] in ('msg-plan', 'catalog-share-plan') else 'observed'
        model['claims'].append(claim_from_entry(model, iid, f"{e['id']}@1", f"c-{e['id']}", kind=kind))

    def c(k):
        return f'c-{k}@1'

    msg_actor = element('msg-dispatcher', 'runtime-participant', '消息分发器', ['messaging'], [c('msg-actor')], definition_refs=[c('msg-actor')])
    msg_obj = element('outbox-msg', 'object', '出箱消息', ['messaging'], [c('msg-obj')], definition_refs=[c('msg-obj')])
    msg_rule = element('ready-guard-rule', 'rule', '就绪校验规则', ['messaging'], [c('msg-rule')], definition_refs=[c('msg-rule')],
                       details=dict(conditionRefs=[c('msg-rule')], effectRefs=[c('msg-flow')], exceptionRefs=[], unknownRefs=[]),
                       gaps=[gap('details.exceptionRefs', '无额外例外', status='not-applicable', claim_refs=[c('msg-rule')])])
    msg_scene = element('msg-scene', 'scenario', '投递出箱消息', ['messaging'], [c('msg-flow')], definition_refs=[c('msg-flow')],
                        details=dict(triggerRefs=[c('msg-flow')], actorRefs=[ref(msg_actor)], preconditionRefs=[c('msg-flow')],
                                     entryStepIds=['s1'], steps=[dict(id='s1', actorRef=ref(msg_actor), actionRef=c('msg-flow'),
                                                                      inputRefs=[], outputRefs=[], stateChangeRefs=['outbox-delivery@1#t-deliver'], relationRefs=[])],
                                     links=[dict(id='l1', fromStepId='s1', toStepId=None, outcomeRef=c('msg-flow'), kind='sequence',
                                                 conditionRefs=[], claimRefs=[c('msg-flow')], parallelGroupId=None)],
                                     outcomeRefs=[c('msg-flow')], ruleRefs=[ref(msg_rule)], unknownRefs=[], parallelGroups=[]))

    r_actor = element('probe-runner', 'runtime-participant', '健康探针执行器', ['readiness'], [c('ready-actor')], definition_refs=[c('ready-actor')])
    r_obj = element('probe-snap', 'object', '就绪快照', ['readiness'], [c('ready-obj')], definition_refs=[c('ready-obj')])
    r_rule = element('probe-rule', 'rule', '依赖合取规则', ['readiness'], [c('ready-rule')], definition_refs=[c('ready-rule')],
                     details=dict(conditionRefs=[c('ready-rule')], effectRefs=[c('ready-flow')], exceptionRefs=[], unknownRefs=[]),
                     gaps=[gap('details.exceptionRefs', '无额外例外', status='not-applicable', claim_refs=[c('ready-rule')])])
    r_scene = element('probe-scene', 'scenario', '执行就绪探测', ['readiness'], [c('ready-flow')], definition_refs=[c('ready-flow')],
                      details=dict(triggerRefs=[c('ready-flow')], actorRefs=[ref(r_actor)], preconditionRefs=[c('ready-flow')],
                                   entryStepIds=['s1'], steps=[dict(id='s1', actorRef=ref(r_actor), actionRef=c('ready-flow'),
                                                                    inputRefs=[], outputRefs=[], stateChangeRefs=['readiness-probe@1#p-ok'], relationRefs=[])],
                                   links=[dict(id='l1', fromStepId='s1', toStepId=None, outcomeRef=c('ready-flow'), kind='sequence',
                                               conditionRefs=[], claimRefs=[c('ready-flow')], parallelGroupId=None)],
                                   outcomeRefs=[c('ready-flow')], ruleRefs=[ref(r_rule)], unknownRefs=[], parallelGroups=[]))
    model['elements'].extend([msg_actor, msg_obj, msg_rule, msg_scene, r_actor, r_obj, r_rule, r_scene])

    rel_gate = relation(
        'api-readiness-service-gate', 'handoff', 'readiness@1', 'messaging@1', ['readiness', 'messaging'], [c('gate-handoff')],
        condition_refs=[c('gate-handoff')], result_refs=[c('gate-handoff')],
        roles=[dict(moduleId='readiness', role='输出就绪快照'), dict(moduleId='messaging', role='派发前校验就绪门禁')],
    )
    rel_unaligned = relation(
        'catalog-share-handoff', 'handoff', 'catalog@1', 'messaging@1', ['catalog', 'messaging'], [c('catalog-share-plan')],
        condition_refs=[c('catalog-share-plan')], result_refs=[c('catalog-share-plan')],
        roles=[dict(moduleId='catalog', role='提供商品摘要'), dict(moduleId='messaging', role='渲染分享卡片')],
    )
    model['relations'].extend([rel_gate, rel_unaligned])

    # 6-file coarse codeUnit 'messaging-core' with exactly 1 DRIFT transition -> verifies model-level ratchet stays 1 (not 6)
    msg_paths = [
        'apps/api/src/modules/messaging/api/messaging.controller.ts',
        'apps/api/src/modules/messaging/application/messaging.service.ts',
        'apps/api/src/modules/messaging/domain/outbox.entity.ts',
        'apps/api/src/modules/messaging/infra/websocket-outbox.dispatcher.ts',
        'apps/api/src/modules/messaging/infra/outbox.repository.ts',
        'apps/api/src/modules/messaging/messaging.module.ts',
    ]
    sm_outbox = state_machine(
        'outbox-delivery', 'entity-lifecycle', '消息出箱投递', ['messaging'], [c('msg-flow')], subject_ref=ref(msg_obj),
        states=[
            state('start', '开始', 'initial'),
            state('queued', '排队待发', claim_refs=[c('msg-flow')]),
            state('delivered', '已送达', 'terminal', claim_refs=[c('msg-flow')]),
            state('dead-letter', '死信归档', 'terminal', claim_refs=[c('msg-plan')]),
        ],
        events=[
            dict(id='dispatch', name='标准派发', claimRefs=[c('msg-flow')]),
            dict(id='legacy-push', name='旧版直推', claimRefs=[c('msg-drift')]),
            dict(id='archive-dlq', name='归档死信', claimRefs=[c('msg-plan')]),
        ],
        transitions=[
            transition('t-enter', 'start', 'queued', None, []),
            transition('t-deliver', 'queued', 'delivered', 'dispatch', [c('msg-flow')], guard_refs=[ref(msg_rule)], code_unit_refs=['messaging-core']),
            transition('t-legacy-drift', 'queued', 'delivered', 'legacy-push', [c('msg-drift')], code_unit_refs=['messaging-core'],
                       drift=conformance('conflicts-intent', '旧版直推绕过就绪门禁直标已送达', [c('msg-rule')])),
            transition('t-dlq-plan', 'queued', 'dead-letter', 'archive-dlq', [c('msg-plan')]),
        ],
        not_applicable=[],
        invariants=[dict(id='inv-guard-before-deliver', kind='required-guard', targetStateId='delivered', requiredGuardRefs=[ref(msg_rule)], claimRefs=[c('msg-rule')])],
    )
    sm_sync = state_machine(
        'session-sync', 'coordination-protocol', '跨模块会话就绪协调', ['messaging', 'readiness'], [c('gate-handoff')],
        states=[
            state('start', '开始', 'initial'),
            state('checking', '门禁核查', claim_refs=[c('gate-handoff')]),
            state('synced', '允许派发', 'terminal', claim_refs=[c('gate-handoff')]),
        ],
        events=[dict(id='gate-ok', name='门禁放行', claimRefs=[c('gate-handoff')])],
        transitions=[
            transition('s-enter', 'start', 'checking', None, []),
            transition('s-ok', 'checking', 'synced', 'gate-ok', [c('gate-handoff')], guard_refs=[ref(r_rule)], code_unit_refs=['messaging-core']),
        ],
        not_applicable=[],
    )
    sm_probe = state_machine(
        'readiness-probe', 'coordination-protocol', '就绪探针协议', ['readiness'], [c('ready-flow')],
        states=[
            state('start', '开始', 'initial'),
            state('probing', '探测中', claim_refs=[c('ready-flow')]),
            state('ready', '已就绪', 'terminal', claim_refs=[c('ready-flow')]),
        ],
        events=[dict(id='all-healthy', name='依赖全部健康', claimRefs=[c('ready-rule')])],
        transitions=[
            transition('p-enter', 'start', 'probing', None, []),
            transition('p-ok', 'probing', 'ready', 'all-healthy', [c('ready-rule')], guard_refs=[ref(r_rule)], code_unit_refs=['readiness-core']),
        ],
        not_applicable=[],
    )
    model['stateMachines'].extend([sm_outbox, sm_sync, sm_probe])
    model['architectureSmells'].append(smell(
        'msg-io-entangled', 'io-entangled-decision', ['messaging'], [c('msg-smell')],
        [dict(path='apps/api/src/modules/messaging/infra/websocket-outbox.dispatcher.ts', symbol='dispatch', sourceRefs=[inv_ref])],
        '消息派发判断与 WebSocket IO 耦合。', state_machine_refs=['outbox-delivery@1'], heavy_dependencies=['WebSocket Gateway'],
    ))
    model['codeOwnership'] = dict(
        owned=[
            dict(id='messaging-core', moduleId='messaging', paths=msg_paths, symbols=['MessagingController'], sourceRefs=[inv_ref]),
            dict(id='readiness-core', moduleId='readiness', paths=[
                'apps/api/src/shared/infra/health/health.controller.ts',
                'apps/api/src/shared/infra/health/health.service.ts',
            ], symbols=['HealthController'], sourceRefs=[inv_ref]),
        ],
        sharedInfra=[],
        entangledDrift=[],
    )

    mods_by_id = {m['id']: m for m in model['modules']}
    mods_by_id['messaging']['coreRefs'] = [c('msg-purpose'), c('msg-rule'), c('msg-flow')]
    for dim, refs in [
        ('purpose', [c('msg-purpose')]), ('actors', [ref(msg_actor)]), ('objects', [ref(msg_obj)]),
        ('rules', [ref(msg_rule)]), ('scenarios', [ref(msg_scene)]),
        ('stateMachines', ['outbox-delivery@1', 'session-sync@1']), ('connections', [ref(rel_gate)]),
    ]:
        mods_by_id['messaging']['coverage'][dim] = dict(status='described', reason='', refs=refs)
    mods_by_id['messaging']['smellReview'] = {
        'implicit-state-flags': smell_review('not-found', '单一枚举状态', [c('msg-clean')]),
        'cross-aggregate-mutation': smell_review('not-found', '仅写本模块表', [c('msg-clean')]),
        'io-entangled-decision': smell_review('found', '', ['msg-io-entangled@1']),
        'variation-branch-sprawl': smell_review('not-found', '无变体堆叠', [c('msg-clean')]),
    }

    mods_by_id['readiness']['coreRefs'] = [c('ready-purpose'), c('ready-rule'), c('ready-flow')]
    for dim, refs in [
        ('purpose', [c('ready-purpose')]), ('actors', [ref(r_actor)]), ('objects', [ref(r_obj)]),
        ('rules', [ref(r_rule)]), ('scenarios', [ref(r_scene)]),
        ('stateMachines', ['readiness-probe@1', 'session-sync@1']), ('connections', [ref(rel_gate)]),
    ]:
        mods_by_id['readiness']['coverage'][dim] = dict(status='described', reason='', refs=refs)
    mods_by_id['readiness']['smellReview'] = {
        k: smell_review('not-found', '已排查无病灶', [c('ready-clean')])
        for k in ('implicit-state-flags', 'cross-aggregate-mutation', 'io-entangled-decision', 'variation-branch-sprawl')
    }

    for l0_mid in ('catalog', 'billing', 'profiles'):
        mods_by_id[l0_mid]['coreRefs'] = [c(f'{l0_mid}-purpose')]
        mods_by_id[l0_mid]['coverage']['purpose'] = dict(status='described', reason='', refs=[c(f'{l0_mid}-purpose')])

    for t in tasks['tasks']:
        if t['moduleId'] in ('messaging', 'readiness'):
            t.update(status='completed', modelRefs=sorted(r for r, o in index(model).items() if t['moduleId'] in o.get('moduleIds', [o['id']])), next='就绪')
    checked(model, tasks)
    reviewed_refs = sorted(
        r for r, o in index(model).items()
        if r != 'catalog-share-handoff@1' and r != 'c-catalog-share-plan@1'
    )
    model = record_semantic_review(
        model, 'ts-drill-review', reviewed_refs,
        executor=dict(kind='author', id='synthetic-drill'), status='passed',
        checks={k: 'passed' for k in REVIEW_CHECKS}, source_refs=[iid + '#owner-ts'],
        reason='合成多栈校验', unmeasured=['真实运行'],
    )
    checked(model, tasks)

    draft_ir = build_ir(model, module_ids=['messaging', 'readiness'])
    decisions = [
        decision_for(draft_ir, 'messaging', 'L2', '合成负责人', '微创剥离派发门禁纯核并挂载 Jest 矩阵单测'),
        decision_for(draft_ir, 'readiness', 'L2', '合成负责人', '挂载就绪探针契约测试'),
        decision_for(draft_ir, 'catalog', 'L0', '合成负责人', '外围商品模块暂缓展开，封为黑盒保护区'),
        decision_for(draft_ir, 'billing', 'L0', '合成负责人', '外围账单模块暂缓展开，封为黑盒保护区'),
        decision_for(draft_ir, 'profiles', 'L0', '合成负责人', '外围画像模块暂缓展开，封为黑盒保护区'),
    ]
    approved_ir = build_ir(model, module_ids=['messaging', 'readiness'], decisions=decisions)
    blocked_pkt_files = export_change_packet(
        approved_ir,
        dict(
            id='chg-blocked-catalog-share',
            moduleId='messaging',
            summary='修改未确认的跨模块商品分享卡片协议',
            boundaryIds=['catalog-share-handoff'],
            changesHandoff=True,
        ),
    )
    blocked_packet = json.loads(blocked_pkt_files['change-control-packet.json'])
    return inv_bundle, approved_ir, blocked_packet


class SyntheticTypeScriptNestJsDrillTests(unittest.TestCase):
    def test_isolated_ts_nestjs_plan_and_minimal_route_drill(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp).resolve()
            inv_bundle, approved_ir, blocked_packet = _build_synthetic_ts_nestjs_inputs(tmp_path)
            drill_ws = tmp_path / 'ts-nestjs-isolated-drill'
            inputs_dir = drill_ws / 'inputs'
            inputs_dir.mkdir(parents=True, exist_ok=True)
            local_inv = inputs_dir / 'bundle.json'
            local_ir = inputs_dir / 'statechart-ir.json'
            local_blocked = inputs_dir / 'blocked-packet.json'
            local_inv.write_text(json.dumps(inv_bundle, ensure_ascii=False, indent=2), encoding='utf-8')
            local_ir.write_text(json.dumps(approved_ir, ensure_ascii=False, indent=2), encoding='utf-8')
            local_blocked.write_text(json.dumps(blocked_packet, ensure_ascii=False, indent=2), encoding='utf-8')

            # 1) 执行 hardening_cli.py plan --historical
            p_plan = subprocess.run(
                [
                    sys.executable, str(CLI), 'plan',
                    '--ir', str(local_ir),
                    '--investigation', str(local_inv),
                    '--workspace', str(drill_ws),
                    '--historical',
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_plan.returncode, p_plan.stderr or p_plan.stdout)
            plan_out = json.loads(p_plan.stdout)
            self.assertEqual('planned', plan_out['status'])

            hs = plan_out['hostStack']
            self.assertEqual(['typescript'], hs['languages'])
            self.assertEqual('pnpm', hs['packageManager'])
            self.assertIn('apps/api', hs['monorepoProjects'])
            self.assertEqual('jest', hs['unitRunner']['name'])
            self.assertEqual('it.todo', hs['unitRunner']['todoSyntax'])
            self.assertEqual('jest-e2e', hs['smokeRunner']['name'])

            snap = drill_ws / '.boundwright/hardening/snapshots/snapshot-00000001'
            manifest = json.loads((snap / 'hardening-manifest.json').read_text(encoding='utf-8'))
            ratchet = json.loads((snap / 'ratchet-baseline.json').read_text(encoding='utf-8'))

            # 验证 L2 获批模块（messaging, readiness）激活硬化，3 个 L0 模块封为黑盒保护区
            mods = {m['moduleId']: m for m in manifest['modules']}
            self.assertEqual('active-hardening', mods['messaging']['mode'])
            self.assertEqual('active-hardening', mods['readiness']['mode'])
            for l0_id in ('catalog', 'billing', 'profiles'):
                self.assertEqual('black-box-protected-zone', mods[l0_id]['mode'])
                self.assertEqual([], mods[l0_id]['gates'])

            # 验证粗粒度 6 文件 messaging-core 的单条 DRIFT 边模型级棘轮基线精确为 1（不放大为 6）
            self.assertEqual(1, ratchet['modules']['messaging']['modelMetrics']['driftTransitions']['baseline'])

            # 验证三层测试对账单完整导出（Tier 1 矩阵 + Tier 2 跨模块门禁契约 + Tier 3 协调协议冒烟）
            ledger = manifest['coverageLedger']
            self.assertTrue(any(
                e['stateMachineId'] == 'outbox-delivery' and e['diagnosticStatus'] == 'PLAN'
                and e['requiredAssertionKind'] == 'native-todo-or-skip'
                for e in ledger['tier1UnitMatrix']
            ))
            self.assertTrue(any(
                e['boundaryId'] == 'api-readiness-service-gate' and e['required']
                for e in ledger['tier2BoundaryContracts']
            ))
            self.assertTrue(any(
                e['stateMachineId'] == 'session-sync' and e['required']
                for e in ledger['tier3TargetedSmoke']
            ))
            self.assertTrue((snap / 'matrix-vectors/outbox-delivery.json').is_file())
            self.assertTrue((snap / 'matrix-vectors/readiness-probe.json').is_file())

            # 2) Radius 1：仅修改 messaging 模块内部私有基础设施文件 → 仅路由静态检查 + Tier 1 Jest 单测
            p_r1 = subprocess.run(
                [
                    sys.executable, str(CLI), 'route',
                    '--workspace', str(drill_ws),
                    '--changed', 'apps/api/src/modules/messaging/infra/websocket-outbox.dispatcher.ts',
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_r1.returncode, p_r1.stderr or p_r1.stdout)
            r1 = json.loads(p_r1.stdout)
            self.assertEqual(1, r1['radius'])
            self.assertEqual(['messaging'], r1['touchedModules'])
            self.assertEqual(['static', 'tier1'], [c['tier'] for c in r1['commands']])
            self.assertTrue(any('pnpm --dir apps/api exec jest' in c['command'] for c in r1['commands']))

            # 3) Radius 2：修改 messaging 公开入口 messaging.controller.ts → 自动升级加跑 Tier 2 契约与 Tier 3 定向 E2E
            p_r2 = subprocess.run(
                [
                    sys.executable, str(CLI), 'route',
                    '--workspace', str(drill_ws),
                    '--changed', 'apps/api/src/modules/messaging/api/messaging.controller.ts',
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_r2.returncode, p_r2.stderr or p_r2.stdout)
            r2 = json.loads(p_r2.stdout)
            self.assertEqual(2, r2['radius'])
            self.assertEqual({'static', 'tier1', 'tier2', 'tier3'}, {c['tier'] for c in r2['commands']})

            # 4) Radius 0：越界修改未列路径的 L0 黑盒邻接模块（catalog）或传入前置阻断施工包 → 立即拦截
            p_r0 = subprocess.run(
                [
                    sys.executable, str(CLI), 'route',
                    '--workspace', str(drill_ws),
                    '--changed', 'apps/api/src/modules/catalog/catalog.service.ts',
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(0, p_r0.returncode)
            self.assertEqual(0, json.loads(p_r0.stdout)['radius'])

            p_blocked = subprocess.run(
                [
                    sys.executable, str(CLI), 'route',
                    '--workspace', str(drill_ws),
                    '--packet', str(local_blocked),
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(0, p_blocked.returncode)
            self.assertEqual('upstream-packet-blocked', json.loads(p_blocked.stdout)['classification'])


if __name__ == '__main__':
    unittest.main()
