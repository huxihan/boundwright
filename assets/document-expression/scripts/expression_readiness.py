"""范围就绪与单轨蓝图配置检查；复用已有确认，不执行用户审批。"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'understanding-model/scripts'))
from understanding_model_api import (CORE_DIMENSIONS, ModelError, array, checked, closure, covered,  # noqa: E402
                                     current, current_refs, digest, enum, filename, index, question_refs,
                                     reanchor_successors, ref, related_questions, require_contract, shape)

STRINGS = array(str)
CONFIG = dict(contractVersion=str, id=str, title=str, audience=str, readerGoals=STRINGS,
              defaultFilter=enum('all', 'risk', 'compare'), groups=array(dict(label=str, moduleIds=STRINGS)))
REQUEST = dict(moduleIds=STRINGS, scope=str, mode=enum('design', 'current', 'historical'), asOf=str,
               includeRefs=STRINGS, excluded=array(dict(ref=str, reason=str)),
               unresolved=array(dict(id=str, reason=str, impact=str)),
               semanticReview=dict(status=enum('passed', 'failed', 'not-run'), modelDigest=str, source=str, reason=str))


def binding(model):
    return dict(modelId=model['modelId'], contractVersion=model['contractVersion'], revision=model['revision'], digest=digest(model))


def rationale_scope(model):
    """设计脉络元素及只被脉络引用的断言：描述理解完整度，独立投影与确认，不进入表达就绪的门禁范围。

    待确认或冲突的脉络长期保持待确认并在导读中可见，但不阻塞蓝图生成与其他工作。
    """
    from statechart_checker import rationale_only_claim_refs
    return {ref(e) for e in current(model['elements']) if e['kind'] == 'rationale'} | rationale_only_claim_refs(model)


def _is_rationale_question(model, question, rationale_refs):
    if question['refs'] and set(question['refs']) <= rationale_refs:
        return True
    origin = question.get('origin')
    if origin and origin.get('inputId') and origin.get('questionId'):
        import json
        inp = next((i for i in model.get('inputs', ()) if i.get('id') == origin['inputId']), None)
        if inp and inp.get('content'):
            work = json.loads(inp['content'])
            entries = {e['id']: e for e in work.get('entries', ())}
            wq = next((x for x in work.get('questions', ()) if x['id'] == origin['questionId']), None)
            if wq and wq.get('entryRefs'):
                eids = [r.split('@', 1)[0] for r in wq['entryRefs']]
                if all(entries.get(eid, {}).get('kind') in ('solution', 'design') for eid in eids):
                    return True
    return False


def check_config(config, model):
    """单轨配置只切换展示焦点；分组不能写回为业务模块边界。"""
    errors = []
    shape(config, CONFIG, 'config', errors)
    if errors:
        return errors
    if config['contractVersion'] != '1.0':
        errors.append('config: 不支持的契约版本；只接受 1.0 单轨蓝图配置')
    if not config['id'].strip() or not config['title'].strip() or not config['audience'].strip() or not config['readerGoals']:
        errors.append('config: 标识、标题、读者及阅读任务不能为空')
    module_ids = {m['id'] for m in current(model['modules'])}
    for group in config['groups']:
        if not group['label'].strip() or not group['moduleIds'] or set(group['moduleIds']) - module_ids:
            errors.append('config.groups: 阅读分组必须引用已有模块')
    return errors


def evaluate(model, request):
    require_contract(model)
    checked(model)
    errors = []
    shape(request, REQUEST, 'request', errors)
    if errors:
        raise ModelError('\n'.join(errors))
    objects, latest = index(model), current_refs(model)
    successors = reanchor_successors(model)
    modules = {m['id']: m for m in current(model['modules'])}
    if not request['moduleIds'] or len(set(request['moduleIds'])) != len(request['moduleIds']) or set(request['moduleIds']) - modules.keys():
        raise ModelError('表达模块为空、重复或不存在')
    if not request['scope'].strip():
        raise ModelError('表达范围不能为空')
    if request['mode'] == 'historical' and not request['asOf'].strip():
        errors.append('历史范围须明确 asOf')
    if model['partition']['status'] != 'agreed':
        errors.append('目标范围的业务划分尚未确定')
    mids = set(request['moduleIds'])
    rationale = rationale_scope(model)
    core = {r for mid in request['moduleIds'] for r in modules[mid]['coreRefs']}
    module_refs = {ref(modules[mid]) for mid in request['moduleIds']}
    structure = {ref(o) for g in ('stateMachines', 'architectureSmells') for o in current(model[g]) if set(o['moduleIds']) & mids}
    for mid in request['moduleIds']:
        if modules[mid]['status'] != 'agreed':
            errors.append(f'{mid}: 模块不是已确定状态')
        if not modules[mid]['coreRefs']:
            errors.append(f'{mid}: 缺少核心理解清单')
    selected = closure(model, core | module_refs | structure | (set(request['includeRefs']) - rationale))
    selected |= closure(model, {successors[k] for k in selected if k in successors})
    selected -= rationale
    for key in sorted(selected - latest):
        if key not in successors:
            errors.append(key + ': 引用旧版本，须复核当前语义')
    exclusions = {e['ref']: e['reason'] for e in request['excluded']}
    if len(exclusions) != len(request['excluded']):
        errors.append('排除项重复')
    for key, reason in exclusions.items():
        if key not in latest or not reason.strip():
            errors.append(key + ': 排除引用或原因无效')
        if key in selected:
            errors.append(key + ': 核心或所选依赖不能被排除')
    dispositions = {x['id']: x for x in request['unresolved']}
    if len(dispositions) != len(request['unresolved']):
        errors.append('未决项处理重复')
    valid_dispositions, limitations = set(), []

    def nonblocking(key, context):
        valid_dispositions.add(key)
        item = dispositions.get(key)
        if not item or not item['reason'].strip() or not item['impact'].strip():
            errors.append(key + ': 未说明不阻塞当前范围的理由和影响')
        else:
            limitations.append(context + '；' + item['reason'] + '；' + item['impact'])
    for mid in request['moduleIds']:
        module = modules[mid]
        for dimension, coverage in module['coverage'].items():
            if coverage['status'] not in ('described', 'not-applicable'):
                key = f'coverage:{mid}:{dimension}'
                valid_dispositions.add(key)
                if dimension in CORE_DIMENSIONS:
                    errors.append(key + ': 核心理解维度未完成')
                else:
                    nonblocking(key, coverage['reason'])
        for kind, review in module['smellReview'].items():
            if review['status'] == 'not-analyzed':
                limitations.append(f'{mid}：病灶 {kind} 尚未排查，不宣称整洁或可零依赖秒级验证')
    machine_refs = {ref(o) for o in model['stateMachines']}
    for key in sorted(selected):
        obj = objects[key]
        for gap in obj['gaps']:
            if gap['status'] == 'not-applicable':
                continue
            if key in machine_refs:
                limitations.append(f'{key}:{gap["path"]}：状态机显式缺口，蓝图画为 GAP（{gap["reason"]}）')
            else:
                errors.append(key + ':' + gap['path'] + ': 所选必要语义仍有缺口')
        if 'statement' in obj:
            if obj['review']['status'] != 'confirmed':
                errors.append(key + ': 断言尚未对齐')
            validity = obj['validity']['status']
            allowed = ('current', 'not-revalidated') if request['mode'] == 'historical' else ('current',)
            if validity not in allowed:
                errors.append(key + ': 来源不适用于所声明范围')
            if validity == 'not-revalidated':
                limitations.append(key + '：历史来源未重验，仅用于 ' + request['asOf'])
            if obj['kind'] == 'unknown':
                errors.append(key + ': 核心或所选内容仍未知')
            if request['mode'] == 'current' and obj['implementation']['value'] is None:
                errors.append(key + ': 没有当前实现依据，不能宣称实际功能')
        if obj.get('kind') in ('handoff', 'stage'):
            for mid in obj['moduleIds']:
                if modules[mid]['status'] != 'agreed':
                    errors.append(key + ': 参与模块边界未确定')
    sm_questions = {q for r in selected & machine_refs for q in question_refs(objects[r])}
    blocking_ids = {q['id'] for q in related_questions(model, selected - machine_refs)}
    for question in model['questions']:
        if question['status'] == 'resolved':
            continue
        if set(question['refs']) & selected or question['id'] in blocking_ids:
            errors.append(question['id'] + ': 未决问题影响所选内容')
        elif question['id'] in sm_questions:
            limitations.append(question['id'] + '：状态机未知去向，蓝图画为 GAP 并关联本问题')
        elif _is_rationale_question(model, question, rationale):
            valid_dispositions.add('question:' + question['id'])
            limitations.append(question['id'] + '：设计脉络待确认（' + question['question'] + '）')
        elif set(question['moduleIds']) & mids:
            nonblocking('question:' + question['id'], question['question'])
    for impact in model['impacts']:
        if impact['status'] == 'review' and set(impact['refs']) & selected:
            errors.append(impact['id'] + ': 内容变化尚待复核')
    for key in dispositions.keys() - valid_dispositions:
        errors.append(key + ': 非当前范围的未决项或已解决项')
    # 同模块中未展示的语义不能悄悄消失，必须明确范围和理由。
    applicable = {ref(o) for group in ('claims', 'elements', 'relations', 'stateMachines', 'architectureSmells')
                  for o in current(model[group]) if set(o['moduleIds']) & mids}
    for key in sorted(applicable - selected - exclusions.keys() - rationale):
        errors.append(key + ': 省略内容须有范围说明')
    review = request['semanticReview']
    if review['status'] != 'passed' or review['modelDigest'] != digest(model) or not review['source'].strip() or not review['reason'].strip():
        errors.append('缺少绑定当前模型的语义范围核对；机械检查不能证明无遗漏')
    reviewed = covered(model)
    for key in sorted(selected & latest - reviewed):
        errors.append(key + ': 缺少当前适用的 semanticReviews')
    return dict(contractVersion='1.0', id='ready-' + filename(digest(model) + digest(request)),
                model=binding(model), request=copy.deepcopy(request), status='blocked' if errors else 'eligible',
                includedRefs=sorted(selected), coreRefs=sorted(core), excluded=copy.deepcopy(request['excluded']),
                limitations=sorted(set(limitations)), blockers=sorted(set(errors)))


def verify_readiness(model, readiness):
    if not isinstance(readiness, dict) or readiness.get('contractVersion') != '1.0' or readiness.get('model') != binding(model):
        raise ModelError('outdated: 就绪记录与模型版本、摘要或契约不匹配')
    expected = evaluate(model, readiness.get('request'))
    if expected != readiness:
        raise ModelError('就绪记录被改写或已过期')
    return readiness


def request_for(model, module_ids, *, mode='design', source='作者范围核对', reason='逐项核对所选模块的状态机、边界与缺口',
                excluded=()):
    """便捷构造：纳入所选模块全部当前语义并绑定当前模型摘要；仍须作者实际执行范围核对。

    `excluded` 为 [(ref, 原因)]，只能排除非核心、非必要依赖的内容（例如尚未对齐的跨模块交接）。
    """
    mids = set(module_ids)
    skip = {r for r, _ in excluded} | rationale_scope(model)
    include = sorted(ref(o) for g in ('claims', 'elements', 'relations', 'stateMachines', 'architectureSmells')
                     for o in current(model[g]) if set(o['moduleIds']) & mids and ref(o) not in skip)
    unresolved = []
    for module in current(model['modules']):
        if module['id'] in mids:
            for dim, cov in module['coverage'].items():
                if dim not in CORE_DIMENSIONS and cov['status'] not in ('described', 'not-applicable'):
                    unresolved.append(dict(id=f'coverage:{module["id"]}:{dim}', reason=f'{dim} 维度不在本次蓝图范围', impact='不影响状态机与边界蓝图'))
    return dict(moduleIds=list(module_ids), scope='、'.join(module_ids) + ' 的状态机与边界蓝图', mode=mode, asOf='',
                includeRefs=include, excluded=[dict(ref=r, reason=why) for r, why in excluded], unresolved=unresolved,
                semanticReview=dict(status='passed', modelDigest=digest(model), source=source, reason=reason))
