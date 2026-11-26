"""生成单轨 3.0 合成示例模型：快照提交协议与多模块社区业务；不是实际项目或负责人验收。

python3 tests/understanding-model/build_examples.py [输出目录]
默认写入 assets/understanding-model/contracts/examples/。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import encode, ref, index, work_validator  # noqa: E402
from model_work import start, claim_from_entry  # noqa: E402
from model_authoring import (  # noqa: E402
    element,
    relation,
    gap,
    conformance,
    state,
    transition,
    state_machine,
    smell,
    smell_review,
)
from validate_model import checked, REVIEW_CHECKS  # noqa: E402
from semantic_review import record  # noqa: E402

STAMP = '2026-11-23T00:00:00+08:00'
DIGEST = 'b' * 64


def work_base(record_id, project_id, name, goal, scope, modules, codemap):
    owner = dict(
        id='owner-report', kind='owner', actor='合成负责人，非真实项目负责人', date=STAMP, scope=scope,
        statement='合成角色确认以下业务边界、状态与禁令；只确认示例含义。', representation='summary',
        synthetic=True, intent='confirm', validity=dict(status='current', reason=''), inputRef=None, sourceRefs=[],
    )
    inv = dict(
        id='inv-code', kind='investigation', actor='模块 1 合成调查包', date=STAMP, scope=scope,
        statement='合成代码观察：记录文件与符号定位，不代表真实仓库重验。', representation='summary',
        synthetic=True, intent='report', validity=dict(status='current', reason=''),
        inputRef=dict(inputId='inv-1', objectId='obs-1'), sourceRefs=[],
    )
    inp = dict(
        id='inv-1',
        identity=dict(contractVersion='1.0', seriesId='series-' + project_id, round=1, bundleId='bundle-' + project_id, digest=DIGEST),
        locator='synthetic/' + project_id, access='accessible', validity=dict(status='current', reason=''),
        goal='合成代码观察', scope=dict(declared=['root-1:.'], peripheral=[], excluded=[], focus=[], actual=[]),
        result='completed', seriesResult=None, limitations=['合成材料，非真实调查'],
        objects=[dict(id='obs-1', kind='observation', validity=dict(status='current', reason=''))], reason='',
    )
    check = dict(status='not-run', source='合成示例', date=STAMP, reason='示例不是验收结果')
    return dict(
        contractVersion='1.0', recordId=record_id, snapshotVersion=1, previousVersion=None, savedAt=STAMP,
        synthetic=True,
        project=dict(id=project_id, name=name, goal=dict(value=goal, reason='', sourceRefs=['owner-report'], scope=scope, date=STAMP)),
        session=dict(goal='3.0 状态机契约示例', scope=scope, activeModuleIds=[m[0] for m in modules], round=1),
        inputs=[inp], sources=[owner, inv],
        modules=[
            dict(
                id=mid, name=mname, purpose=purpose, boundary=boundary, basis='按独立业务责任划分的合成案例',
                status='agreed', sourceRefs=['owner-report'], codeMapping=codemap.get(mid, []), relatedModuleIds=[],
            )
            for mid, mname, purpose, boundary in modules
        ],
        entries=[], questions=[], decisions=[], freezes=[], revisions=[], impacts=[], moduleMappings=[], followups=[],
        handoff=dict(scope=scope, next=['按模块深化单轨 3.0 理解'], limitations=['合成资料，非真实负责人或实现验收']),
        checks={k: dict(check) for k in ('mechanical', 'host', 'independent')},
    )


def add_entry(work, eid, mid, kind, statement, *, observed=True, confirmed=True, related=(), plan=None):
    scope = work['handoff']['scope']
    unknown = dict(value=None, reason='合成设计尚未实现', sourceRefs=[], scope=scope, date=STAMP)
    impl = dict(value='合成代码观察：' + statement, reason='', sourceRefs=['inv-code'], scope=scope, date=STAMP) if observed else unknown
    work['entries'].append(dict(
        id=eid, version=1, moduleId=mid, kind=kind, statement=statement, scope=scope,
        sourceRefs=['owner-report', 'inv-code'] if observed else ['owner-report'], implementation=impl,
        usage=dict(value=None, reason='合成案例未调查实际使用', sourceRefs=[], scope=scope, date=STAMP),
        planning=dict(value=plan, reason='', sourceRefs=['owner-report'], scope=scope, date=STAMP) if plan else
        dict(value=None, reason='无额外规划', sourceRefs=[], scope=scope, date=STAMP),
        review=dict(status='confirmed', sourceRefs=['owner-report']) if confirmed else dict(status='proposed', sourceRefs=[]),
        validity=dict(status='current', reason=''), freezeRefs=[], relatedEntryRefs=[], relatedModuleIds=list(related),
    ))


def add_question(work, qid, mids, question, impact):
    scope = work['handoff']['scope']
    work['questions'].append(dict(
        id=qid, question=question, reason='资料未约定', impact=impact, neededFrom='负责人', scope=scope,
        next='请负责人决定', route='owner', moduleIds=list(mids), entryRefs=[], sourceRefs=['owner-report'],
        relatedQuestionIds=[], answer=dict(value=None, reason='待决定', sourceRefs=[], scope=scope, date=STAMP),
        status='open', statusReason='', resolutionSourceRefs=[],
    ))


def materialize(path, work, model_id, kinds):
    assert not work_validator()(work), work_validator()(work)
    path.write_bytes(encode(work))
    model, tasks = start(path, model_id)
    model['savedAt'] = STAMP
    try:
        model['inputs'][0]['locator'] = str(path.resolve().relative_to(ROOT))
    except ValueError:
        pass
    iid = model['inputs'][0]['id']
    for entry in work['entries']:
        model['claims'].append(claim_from_entry(model, iid, ref(entry), 'c-' + entry['id'], kind=kinds(entry)))
    qid = {q['origin']['questionId']: q['id'] for q in model['questions']}
    return model, tasks, iid, qid


def c(key):
    return f'c-{key}@1'


def el(model, eid, kind, name, mids, key, details=None, gaps=()):
    obj = element(eid, kind, name, mids, [c(key)], definition_refs=[c(key)], details=details, gaps=gaps)
    model['elements'].append(obj)
    return obj


def simple_scene(model, eid, name, mid, actor, trigger, action, outcome, rule):
    steps = [dict(id='act', actorRef=actor, actionRef=c(action), inputRefs=[], outputRefs=[], stateChangeRefs=[], relationRefs=[])]
    links = [dict(id='done', fromStepId='act', toStepId=None, outcomeRef=c(outcome), kind='sequence',
                  conditionRefs=[], claimRefs=[c(action)], parallelGroupId=None)]
    return el(model, eid, 'scenario', name, [mid], action, dict(
        triggerRefs=[c(trigger)], actorRefs=[actor], preconditionRefs=[c(trigger)], entryStepIds=['act'], steps=steps,
        links=links, outcomeRefs=[c(outcome)], ruleRefs=[rule], unknownRefs=[], parallelGroups=[]))


def rule_el(model, eid, name, mid, key, effect):
    return el(model, eid, 'rule', name, [mid], key, dict(conditionRefs=[c(key)], effectRefs=[c(effect)], exceptionRefs=[], unknownRefs=[]),
              gaps=[gap('details.exceptionRefs', '合成示例未约定额外例外', status='not-applicable', claim_refs=[c(key)])])


def cover(module, **dims):
    for dim, refs in dims.items():
        module['coverage'][dim] = dict(status='described', reason='', refs=list(refs))


def finish(model, tasks, source, reason):
    for task in tasks['tasks']:
        task.update(status='completed', modelRefs=sorted(r for r, o in index(model).items()
                                                        if task['moduleId'] in o.get('moduleIds', [o['id']])),
                    next='按蓝图范围检查表达就绪')
    checked(model, tasks)
    model = record(model, 'author-review', sorted(index(model)),
                   executor=dict(kind='author', id='契约示例编写者'), status='passed',
                   checks={k: 'passed' for k in REVIEW_CHECKS}, source_refs=[source], reason=reason,
                   unmeasured=['实际实现', '真实负责人', '独立 AI'])
    checked(model, tasks)
    return model, tasks


def snapshot_protocol(output):
    scope = '合成快照提交协议（参照本仓 model_files 提交流程）；不代表生产行为'
    work = work_base('synthetic-snapshot-protocol', 'snapshot-protocol', '合成快照提交协议', '区分写前校验、候选构建、发布与回滚',
                     scope, [('snapshot', '快照提交', '在写入锁内构建候选快照、核对内容并原子发布当前指针',
                              '只描述提交协议，不规定孤立目录回收策略')],
                     {'snapshot': ['assets/understanding-model/scripts/model_files.py']})
    facts = [
        ('purpose', 'purpose', '快照提交模块负责在写入锁内构建候选快照、核对内容并原子发布当前指针。'),
        ('writer', 'object', '快照提交器是执行提交协议的运行参与者。'),
        ('snapshot-object', 'object', '候选快照是一次持久提交的目录；目录存在不代表已经生效。'),
        ('flow', 'scenario', '提交先取得写入锁并做写前版本校验；通过后依次写入文件、回读核对、写入提交清单，最后原子替换 CURRENT 指针。'),
        ('conflict', 'rule', '写前版本或包身份冲突时拒绝提交，不写入新快照。'),
        ('lock', 'rule', '写入锁由当前提交进程独占持有，其它写入者不得并行提交。'),
        ('verify', 'rule', '只有回读内容与候选摘要完全一致才允许写入提交清单并发布。'),
        ('rollback', 'rule', '候选构建任一子阶段或发布前发生异常时，统一释放写入锁并放弃发布，原当前指针保持不变。'),
        ('no-reuse', 'rule', '新快照槽位按已有最大编号加一分配，写前校验阶段禁止复用磁盘上残留的孤立快照目录。'),
        ('concurrent', 'rule', '已有写入锁时新的提交请求直接报错，不等待也不覆盖残锁。'),
        ('internal', 'rule', '各子阶段完成事件只由提交器在对应阶段内部产生，其它阶段不会收到。'),
        ('published', 'scenario', '指针替换后该快照成为当前读取入口。'),
        ('smell-scan', 'rule', '提交阶段由函数内顺序与异常控制流表达，未使用散装布尔标志、不跨聚合写入、无同构业务变体分支。'),
        ('decision-io', 'rule', '写前版本判断内嵌在持锁文件 IO 流程中，判断与文件副作用未分离。'),
    ]
    for key, kind, statement in facts:
        add_entry(work, key, 'snapshot', kind, statement)
    add_question(work, 'cleanup-unknown', ['snapshot'], '释放写入锁失败或残留孤立快照目录如何回收？', '回滚失败后的去向只能标为 GAP')
    model, tasks, iid, qid = materialize(output / 'snapshot-protocol-work.json', work, 'model-snapshot-protocol',
                                         lambda e: 'observed')
    writer = el(model, 'writer', 'runtime-participant', '快照提交器', ['snapshot'], 'writer')
    el(model, 'candidate', 'object', '候选快照', ['snapshot'], 'snapshot-object')
    verify = rule_el(model, 'verify-rule', '回读核对规则', 'snapshot', 'verify', 'published')
    lock = rule_el(model, 'lock-rule', '写入锁独占规则', 'snapshot', 'lock', 'flow')
    sm_id = 'commit-protocol@1'
    scene = simple_scene(model, 'commit-scene', '提交并发布快照', 'snapshot', ref(writer), 'flow', 'flow', 'published', ref(verify))
    scene['details']['steps'][0]['stateChangeRefs'] = [sm_id + '#t-publish']
    states = [state('start', '开始', 'initial'), state('precheck', '写前校验', claim_refs=[c('flow'), c('conflict')]),
              state('building', '候选构建', 'compound', claim_refs=[c('flow')]),
              state('b-start', '构建入口', 'initial', parent='building'),
              state('writing', '写入文件', parent='building', claim_refs=[c('flow')]),
              state('verifying', '回读核对', parent='building', claim_refs=[c('verify')]),
              state('sealing', '写入提交清单', parent='building', claim_refs=[c('flow')]),
              state('publishing', '原子发布指针', claim_refs=[c('flow')]),
              state('published', '已发布', 'terminal', claim_refs=[c('published')]),
              state('rejected', '已拒绝', 'terminal', claim_refs=[c('conflict')]),
              state('rollback', '回滚清理', claim_refs=[c('rollback')]),
              state('rolled-back', '已回滚', 'terminal', claim_refs=[c('rollback')])]
    events = [dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
        ('precheck-passed', '写前校验通过', 'flow'), ('revision-conflict', '版本冲突', 'conflict'),
        ('files-written', '文件写完', 'flow'), ('content-verified', '回读一致', 'verify'),
        ('manifest-sealed', '清单写入', 'flow'), ('pointer-replaced', '指针替换', 'published'),
        ('stage-error', '阶段异常', 'rollback'), ('cleanup-done', '清理完成', 'rollback'),
        ('cleanup-failed', '清理失败', 'rollback'), ('reuse-orphan', '复用孤立目录', 'no-reuse'),
        ('concurrent-submit', '并发提交', 'concurrent')]]
    unit = ['snapshot-store']
    transitions = [
        transition('t-enter', 'start', 'precheck', None, []),
        transition('t-pass', 'precheck', 'building', 'precheck-passed', [c('flow')], guard_refs=[ref(lock)], code_unit_refs=unit),
        transition('t-conflict', 'precheck', 'rejected', 'revision-conflict', [c('conflict')], code_unit_refs=unit),
        transition('t-no-reuse', 'precheck', None, 'reuse-orphan', [c('no-reuse')], kind='forbidden', code_unit_refs=unit),
        transition('t-lock-busy', 'precheck', None, 'concurrent-submit', [c('concurrent')], kind='forbidden', code_unit_refs=unit),
        transition('t-build', 'b-start', 'writing', None, []),
        transition('t-written', 'writing', 'verifying', 'files-written', [c('flow')], code_unit_refs=unit),
        transition('t-verified', 'verifying', 'sealing', 'content-verified', [c('verify')], guard_refs=[ref(verify)], code_unit_refs=unit),
        transition('t-sealed', 'sealing', 'publishing', 'manifest-sealed', [c('flow')], code_unit_refs=unit),
        transition('t-build-busy', 'building', None, 'concurrent-submit', [c('concurrent')], kind='forbidden', code_unit_refs=unit),
        transition('t-build-error', 'building', 'rollback', 'stage-error', [c('rollback')], code_unit_refs=unit),
        transition('t-publish', 'publishing', 'published', 'pointer-replaced', [c('published')], code_unit_refs=unit),
        transition('t-publish-error', 'publishing', 'rollback', 'stage-error', [c('rollback')], code_unit_refs=unit),
        transition('t-cleaned', 'rollback', 'rolled-back', 'cleanup-done', [c('rollback')], code_unit_refs=unit),
        transition('t-cleanup-failed', 'rollback', None, 'cleanup-failed', [c('rollback')], unknown_refs=[qid['cleanup-unknown']],
                   code_unit_refs=unit),
    ]
    handled = {(t['fromStateId'], t['eventId']) for t in transitions}
    internal = ['precheck-passed', 'revision-conflict', 'files-written', 'content-verified', 'manifest-sealed',
                'pointer-replaced', 'cleanup-done', 'cleanup-failed', 'reuse-orphan']
    parents = {'writing': 'building', 'verifying': 'building', 'sealing': 'building'}
    not_applicable = [dict(stateId=s, eventId=e, claimRefs=[c('internal')], reason='子阶段完成事件只在对应阶段内部产生')
                      for s in ('precheck', 'writing', 'verifying', 'sealing', 'publishing', 'rollback') for e in internal
                      if (s, e) not in handled and (parents.get(s), e) not in handled]
    not_applicable += [dict(stateId='precheck', eventId='stage-error', claimRefs=[c('conflict')], reason='写前校验失败以版本冲突结束，不进入回滚'),
                       dict(stateId='rollback', eventId='stage-error', claimRefs=[c('rollback')], reason='回滚阶段的异常以清理失败事件表达')]
    model['stateMachines'].append(state_machine(
        'commit-protocol', 'coordination-protocol', '快照提交协议', ['snapshot'], [c('flow')], states=states, events=events,
        transitions=transitions, not_applicable=not_applicable,
        invariants=[dict(id='inv-verified-before-publish', kind='required-guard', targetStateId='published',
                         requiredGuardRefs=[ref(verify)], claimRefs=[c('verify')])]))
    model['architectureSmells'].append(smell(
        'commit-decision-io', 'io-entangled-decision', ['snapshot'], [c('decision-io')],
        [dict(path='assets/understanding-model/scripts/model_files.py', symbol='commit', sourceRefs=[iid + '#inv-code'])],
        '写前版本判断与持锁目录创建、文件写入交织在同一函数中，决策无法脱离文件系统单测。',
        state_machine_refs=[sm_id], heavy_dependencies=['POSIX 文件系统与 os.open 目录句柄']))
    model['codeOwnership'] = dict(
        owned=[dict(id='snapshot-store', moduleId='snapshot', paths=['assets/understanding-model/scripts/model_files.py'],
                    symbols=['commit', 'load_at'], sourceRefs=[iid + '#inv-code'])],
        sharedInfra=[dict(id='boundary-primitives', name='安全目录与原子写原语', paths=['assets/system-understanding/scripts/understanding_store.py'],
                          sourceRefs=[iid + '#inv-code'], reverseDependencies=[])],
        entangledDrift=[])
    module = model['modules'][0]
    module['coreRefs'] = [c('purpose'), c('flow'), c('verify'), c('rollback')]
    cover(module, purpose=[c('purpose')], actors=[ref(writer)], objects=['candidate@1'], rules=[ref(verify), ref(lock)],
          scenarios=[ref(scene)], stateMachines=[sm_id])
    module['smellReview'] = {
        'implicit-state-flags': smell_review('not-found', '已排查：阶段以显式控制流表达', [c('smell-scan')]),
        'cross-aggregate-mutation': smell_review('not-found', '已排查：只写本模块快照目录', [c('smell-scan')]),
        'io-entangled-decision': smell_review('found', '', ['commit-decision-io@1']),
        'variation-branch-sprawl': smell_review('not-found', '已排查：无业务变体分支', [c('smell-scan')]),
    }
    return finish(model, tasks, iid + '#owner-report', '作者逐项对照合成协议：复合构建阶段统一回滚、清理失败去向未知、禁止复用孤立目录。')


def community(output):
    scope = '合成社区业务（帖子、会话、饮食适配）；纯合成多模块契约示例，不代表真实代码'
    work = work_base('synthetic-community', 'community', '合成社区业务', '让帖子、会话与饮食适配的边界与状态可独立核对', scope,
                     [('posts', '帖子', '管理帖子从草稿、审核到发布与下架的生命周期', '帖子存储只由帖子模块写入'),
                      ('im', '即时通讯', '管理会话连接与消息展示', '不改写帖子，只展示分享卡片'),
                      ('diet', '饮食适配', '按人群规则给帖子计算饮食适配标签', '标签应经帖子模块公开接口交接')],
                     {'posts': ['server/posts'], 'im': ['app/im'], 'diet': ['server/diet']})
    E = lambda *a, **k: add_entry(work, *a, **k)
    E('posts-purpose', 'posts', 'purpose', '帖子模块管理帖子从草稿、审核到发布与下架的生命周期。')
    E('post-object', 'posts', 'object', '帖子是发布内容的聚合根；帖子存储表只由帖子模块写入。')
    E('author', 'posts', 'object', '作者在帖子模块提交草稿并发起审核。')
    E('review-rule', 'posts', 'rule', '帖子必须经内容审核通过后才可发布。')
    E('post-flow', 'posts', 'scenario', '作者提交草稿后进入审核中；审核通过发布，审核驳回退回草稿；已发布帖子可下架。')
    E('legacy-publish', 'posts', 'rule', '旧版管理接口直接把草稿置为已发布，未经过内容审核。')
    E('scheduled', 'posts', 'plan', '计划支持定时发布：审核通过后可进入待定时发布，到点自动发布。', observed=False, plan='第二阶段实现定时发布')
    E('post-internal', 'posts', 'rule', '审核结果与定时事件只在审核中或待定时发布阶段产生；旧接口直发只对草稿生效。')
    E('posts-scan', 'posts', 'rule', '帖子状态以单一 status 枚举字段表达，未发现散装布尔标志或同构变体分支。')
    E('im-purpose', 'im', 'purpose', '即时通讯模块管理会话连接与消息展示。')
    E('im-session', 'im', 'object', '会话连接是客户端与消息服务之间的长连接对象。')
    E('im-user', 'im', 'object', '会话用户发起连接并收发消息。')
    E('im-flow', 'im', 'scenario', '会话从断开进入连接中，握手成功进入已连接；网络中断进入重连中，重连超限回到断开。')
    E('im-retry-rule', 'im', 'rule', '重连超过 5 次后回到断开状态。')
    E('im-internal', 'im', 'rule', '握手成功只在连接中产生，重试与重连超限只在重连中产生，网络中断只对已建立或建立中的连接产生。')
    E('im-flags', 'im', 'rule', '会话连接阶段由 isConnecting、isConnected、isRetrying 三个布尔标志组合表达。')
    E('im-hooks', 'im', 'rule', '连接状态转换写在界面 useEffect 钩子与 socket 异步回调中，判断与网络副作用交织。')
    E('share-handoff', 'posts', 'connection', '帖子模块提供分享卡片，会话模块接收并在会话内展示，不改写帖子。', related=['im'])
    E('diet-purpose', 'diet', 'purpose', '饮食适配模块按人群规则给帖子计算饮食适配标签。')
    E('diet-actor', 'diet', 'object', '饮食适配器是执行人群规则判断的服务能力。')
    E('diet-flow', 'diet', 'scenario', '帖子发布后饮食适配器按人群规则计算标签。')
    E('diet-branches', 'diet', 'rule', '饮食适配守卫函数按糖尿病、低脂、素食、孕期人群堆叠 if/else 分支。')
    E('diet-direct-write', 'diet', 'rule', '饮食适配流程末尾直接更新帖子存储表的推荐标签字段。', related=['posts'])
    E('diet-stateless', 'diet', 'rule', '饮食适配为无跨步状态保持的纯换算与规则判断，不建状态机。')
    E('diet-handoff-plan', 'diet', 'connection', '饮食适配结果应通过帖子模块公开的标签接口交接。', observed=False, confirmed=False,
      related=['posts'], plan='待负责人确认交接契约')
    E('legacy-service', 'posts', 'rule', 'legacy_service 同时修改帖子发布状态并直写会话内部消息表。', related=['im'])
    E('db-reverse', 'posts', 'technology', '公共数据库中间件直接引用帖子审核规则实现。')
    add_question(work, 'im-connecting-lost', ['im'], '连接中收到网络中断后进入哪个状态？', '连接中断线去向只能标为 GAP')
    kinds = lambda e: 'design-intent' if e['id'] in ('scheduled', 'diet-handoff-plan') else 'observed'
    model, tasks, iid, qid = materialize(output / 'community-work.json', work, 'model-community', kinds)
    inv = iid + '#inv-code'
    mods = {m['id']: m for m in model['modules']}
    author = el(model, 'author', 'actor', '作者', ['posts'], 'author')
    post = el(model, 'post', 'object', '帖子', ['posts', 'diet'], 'post-object')
    review = rule_el(model, 'review-rule', '内容审核规则', 'posts', 'review-rule', 'post-flow')
    post_scene = simple_scene(model, 'post-scene', '提交审核并发布', 'posts', ref(author), 'post-flow', 'post-flow', 'post-flow', ref(review))
    im_user = el(model, 'im-user', 'actor', '会话用户', ['im'], 'im-user')
    session = el(model, 'im-session', 'object', '会话连接', ['im'], 'im-session')
    retry = rule_el(model, 'retry-rule', '重连上限规则', 'im', 'im-retry-rule', 'im-flow')
    im_scene = simple_scene(model, 'im-scene', '建立并保持会话连接', 'im', ref(im_user), 'im-flow', 'im-flow', 'im-flow', ref(retry))
    adapter = el(model, 'diet-adapter', 'runtime-participant', '饮食适配器', ['diet'], 'diet-actor')
    diet_rule = rule_el(model, 'diet-rule', '人群适配规则', 'diet', 'diet-branches', 'diet-flow')
    diet_scene = simple_scene(model, 'diet-scene', '计算饮食标签', 'diet', ref(adapter), 'diet-flow', 'diet-flow', 'diet-flow', ref(diet_rule))
    share = relation('share-handoff', 'handoff', 'posts@1', 'im@1', ['posts', 'im'], [c('share-handoff')],
                     condition_refs=[c('share-handoff')], result_refs=[c('share-handoff')],
                     roles=[dict(moduleId='posts', role='提供分享卡片'), dict(moduleId='im', role='只读展示，不改写帖子')])
    diet_write = relation('diet-writes-post', 'writes', ref(adapter), ref(post), ['diet', 'posts'], [c('diet-direct-write')],
                          condition_refs=[c('diet-flow')],
                          drift=conformance('conflicts-intent', '帖子存储只由帖子模块写入，饮食适配越权直写', [c('post-object')]))
    diet_handoff = relation('diet-tag-handoff', 'handoff', 'diet@1', 'posts@1', ['diet', 'posts'], [c('diet-handoff-plan')],
                            condition_refs=[c('diet-handoff-plan')], result_refs=[c('diet-handoff-plan')],
                            roles=[dict(moduleId='diet', role='计算标签并调用公开接口'), dict(moduleId='posts', role='校验并写入标签')])
    model['relations'] += [share, diet_write, diet_handoff]
    post_units = ['posts-core']
    post_sm = state_machine('post-lifecycle', 'entity-lifecycle', '帖子生命周期', ['posts'], [c('post-flow')], subject_ref=ref(post),
        states=[state('start', '开始', 'initial'), state('draft', '草稿', claim_refs=[c('post-flow')]),
                state('reviewing', '审核中', claim_refs=[c('post-flow')]), state('published', '已发布', claim_refs=[c('post-flow')]),
                state('scheduled', '待定时发布', claim_refs=[c('scheduled')]), state('archived', '已下架', 'terminal', claim_refs=[c('post-flow')])],
        events=[dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
            ('submit', '提交审核', 'post-flow'), ('approve', '审核通过', 'review-rule'), ('reject', '审核驳回', 'post-flow'),
            ('archive', '下架', 'post-flow'), ('legacy-publish', '旧接口直发', 'legacy-publish'),
            ('schedule', '设置定时', 'scheduled'), ('fire', '定时到点', 'scheduled')]],
        transitions=[
            transition('p-enter', 'start', 'draft', None, []),
            transition('p-submit', 'draft', 'reviewing', 'submit', [c('post-flow')], code_unit_refs=post_units),
            transition('p-approve', 'reviewing', 'published', 'approve', [c('review-rule')], guard_refs=[ref(review)], code_unit_refs=post_units),
            transition('p-reject', 'reviewing', 'draft', 'reject', [c('post-flow')], code_unit_refs=post_units),
            transition('p-archive', 'published', 'archived', 'archive', [c('post-flow')], code_unit_refs=post_units),
            transition('p-legacy', 'draft', 'published', 'legacy-publish', [c('legacy-publish')], code_unit_refs=['legacy-service'],
                       drift=conformance('conflicts-intent', '绕过内容审核直达已发布', [c('review-rule')])),
            transition('p-schedule', 'reviewing', 'scheduled', 'schedule', [c('scheduled')], guard_refs=[ref(review)]),
            transition('p-fire', 'scheduled', 'published', 'fire', [c('scheduled')])],
        not_applicable=[dict(stateId=st, eventId=ev, claimRefs=[c('post-internal')], reason='该事件不会在此阶段产生')
                        for st, evs in [('draft', ('approve', 'reject', 'schedule', 'fire')), ('reviewing', ('legacy-publish', 'fire')),
                                        ('published', ('approve', 'reject', 'schedule', 'fire', 'legacy-publish')),
                                        ('scheduled', ('approve', 'reject', 'schedule', 'legacy-publish'))] for ev in evs],
        invariants=[dict(id='inv-review-before-publish', kind='required-guard', targetStateId='published',
                         requiredGuardRefs=[ref(review)], claimRefs=[c('review-rule')])])
    im_sm = state_machine('connection-lifecycle', 'entity-lifecycle', '会话连接生命周期', ['im'], [c('im-flow')], subject_ref=ref(session),
        states=[state('start', '开始', 'initial'), state('disconnected', '已断开', claim_refs=[c('im-flow')]),
                state('connecting', '连接中', claim_refs=[c('im-flow')]), state('connected', '已连接', claim_refs=[c('im-flow')]),
                state('reconnecting', '重连中', claim_refs=[c('im-flow')])],
        events=[dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
            ('connect', '发起连接', 'im-flow'), ('handshake-ok', '握手成功', 'im-flow'), ('network-lost', '网络中断', 'im-flow'),
            ('retry', '重试', 'im-flow'), ('retry-exhausted', '重连超限', 'im-retry-rule')]],
        transitions=[
            transition('i-enter', 'start', 'disconnected', None, []),
            transition('i-connect', 'disconnected', 'connecting', 'connect', [c('im-flow')], code_unit_refs=['im-client']),
            transition('i-ok', 'connecting', 'connected', 'handshake-ok', [c('im-flow')], code_unit_refs=['im-client']),
            transition('i-lost', 'connected', 'reconnecting', 'network-lost', [c('im-flow')], code_unit_refs=['im-client']),
            transition('i-retry', 'reconnecting', 'connecting', 'retry', [c('im-flow')], code_unit_refs=['im-client']),
            transition('i-exhausted', 'reconnecting', 'disconnected', 'retry-exhausted', [c('im-retry-rule')], guard_refs=[ref(retry)],
                       code_unit_refs=['im-client']),
            transition('i-connecting-lost', 'connecting', None, 'network-lost', [c('im-flow')], unknown_refs=[qid['im-connecting-lost']],
                       code_unit_refs=['im-client'])],
        not_applicable=[dict(stateId=st, eventId=ev, claimRefs=[c('im-internal')], reason='该事件不会在此阶段产生')
                        for st, evs in [('disconnected', ('handshake-ok', 'network-lost', 'retry', 'retry-exhausted')),
                                        ('connecting', ('retry', 'retry-exhausted')), ('connected', ('handshake-ok', 'retry', 'retry-exhausted')),
                                        ('reconnecting', ('handshake-ok', 'network-lost'))] for ev in evs])
    model['stateMachines'] += [post_sm, im_sm]
    loc = lambda path, symbol: [dict(path=path, symbol=symbol, sourceRefs=[inv])]
    model['architectureSmells'] += [
        smell('im-flags', 'implicit-state-flags', ['im'], [c('im-flags')], loc('app/im/useConnection.ts', 'useConnection'),
              '三个布尔标志组合表达连接阶段，存在非法组合。', state_machine_refs=['connection-lifecycle@1']),
        smell('im-hooks', 'io-entangled-decision', ['im'], [c('im-hooks')], loc('app/im/useConnection.ts', 'useEffect'),
              '状态判断嵌在 UI 钩子与 socket 回调内，无法脱离运行时单测。', state_machine_refs=['connection-lifecycle@1'],
              heavy_dependencies=['React 运行时', 'WebSocket']),
        smell('diet-branches', 'variation-branch-sprawl', ['diet'], [c('diet-branches')], loc('server/diet/adapter.py', 'adapt_for_crowd'),
              '同一守卫函数按人群堆叠长分支，新增人群需修改主流程。'),
        smell('diet-write', 'cross-aggregate-mutation', ['diet', 'posts'], [c('diet-direct-write')], loc('server/diet/adapter.py', 'save_tags'),
              '饮食适配直接更新帖子存储表，越过帖子聚合根。', heavy_dependencies=['帖子数据库表']),
    ]
    model['codeOwnership'] = dict(
        owned=[dict(id='posts-core', moduleId='posts', paths=['server/posts/service.py', 'server/posts/models.py'], symbols=['PostService'], sourceRefs=[inv]),
               dict(id='im-client', moduleId='im', paths=['app/im/useConnection.ts', 'app/im/socket.ts'], symbols=['useConnection'], sourceRefs=[inv]),
               dict(id='diet-core', moduleId='diet', paths=['server/diet/adapter.py'], symbols=['adapt_for_crowd'], sourceRefs=[inv])],
        sharedInfra=[dict(id='db-middleware', name='公共数据库中间件', paths=['server/db/middleware.py'], sourceRefs=[inv],
                          reverseDependencies=[dict(moduleId='posts', path='server/posts/review_rules.py', sourceRefs=[inv], claimRefs=[c('db-reverse')])])],
        entangledDrift=[dict(id='legacy-service', paths=['server/services/legacy_service.py'], moduleIds=['posts', 'im'],
                             sourceRefs=[inv], claimRefs=[c('legacy-service')], reason='同一文件混杂帖子发布与会话消息直写')])
    posts, im, diet = mods['posts'], mods['im'], mods['diet']
    posts['coreRefs'] = [c('posts-purpose'), c('review-rule'), c('post-flow')]
    cover(posts, purpose=[c('posts-purpose')], actors=[ref(author)], objects=[ref(post)], rules=[ref(review)],
          scenarios=[ref(post_scene)], stateMachines=['post-lifecycle@1'], connections=[ref(share)])
    posts['smellReview'] = {
        'implicit-state-flags': smell_review('not-found', '已排查单一枚举状态', [c('posts-scan')]),
        'cross-aggregate-mutation': smell_review('found', '', ['diet-write@1']),
        'io-entangled-decision': smell_review(),
        'variation-branch-sprawl': smell_review('not-found', '已排查无变体分支', [c('posts-scan')])}
    im['coreRefs'] = [c('im-purpose'), c('im-flow')]
    cover(im, purpose=[c('im-purpose')], actors=[ref(im_user)], objects=[ref(session)], rules=[ref(retry)],
          scenarios=[ref(im_scene)], stateMachines=['connection-lifecycle@1'], connections=[ref(share)])
    im['smellReview'] = {
        'implicit-state-flags': smell_review('found', '', ['im-flags@1']),
        'cross-aggregate-mutation': smell_review(),
        'io-entangled-decision': smell_review('found', '', ['im-hooks@1']),
        'variation-branch-sprawl': smell_review()}
    diet['coreRefs'] = [c('diet-purpose'), c('diet-branches')]
    cover(diet, purpose=[c('diet-purpose')], actors=[ref(adapter)], objects=[ref(post)], rules=[ref(diet_rule)],
          scenarios=[ref(diet_scene)], connections=[ref(diet_handoff)])
    diet['coverage']['stateMachines'] = dict(status='not-applicable', reason='纯换算与规则判断，无跨步状态保持', refs=[c('diet-stateless')])
    diet['smellReview'] = {
        'implicit-state-flags': smell_review('not-applicable', '无状态机', [c('diet-stateless')]),
        'cross-aggregate-mutation': smell_review('found', '', ['diet-write@1']),
        'io-entangled-decision': smell_review(),
        'variation-branch-sprawl': smell_review('found', '', ['diet-branches@1'])}
    return finish(model, tasks, iid + '#owner-report', '作者逐项对照合成社区业务：审核绕行、散装标志、跨聚合直写与变体堆叠均有代码定位。')


def main():
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'assets/understanding-model/contracts/examples'
    output.mkdir(parents=True, exist_ok=True)
    for name, build in [('snapshot-protocol', snapshot_protocol), ('community', community)]:
        model, tasks = build(output)
        (output / (name + '.json')).write_bytes(encode(model))
        (output / (name + '-tasks.json')).write_bytes(encode(tasks))
    print('3.0 合成示例生成且联合校验通过：快照提交协议、多模块社区业务。')


if __name__ == '__main__':
    main()
