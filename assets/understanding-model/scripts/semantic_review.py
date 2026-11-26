"""记录执行者明确提交的核对结果；只验证绑定，不自动认定理解正确。"""
import copy
from model_common import (ModelError, ref, digest, index, records, sources, closure, current_refs,
                          require_contract, reanchor_successors)
from knowledge_refs import related_questions


def binding_values(model):
    result = {('object', key): obj for key, obj in index(model).items()}
    for group, kind in [('questions', 'question'), ('impacts', 'impact'), ('inputs', 'input')]:
        result.update({(kind, obj['id']): obj for obj in model[group]})
    result.update({('source', key): obj for key, obj in sources(model).items()})
    for iid, work in records(model).items():
        result.update({('entry', iid + '#' + ref(e)): e for e in work['entries']})
    return result


def scope_bindings(model, targets, review_sources=()):
    selected = closure(model, targets)
    objects, values = index(model), binding_values(model)
    wanted = {('object', r) for r in selected}
    wanted.update(('question', q['id']) for q in related_questions(model, selected))
    wanted.update(('impact', i['id']) for i in model['impacts'] if set(i['refs']) & selected)
    source_refs = set(review_sources)
    def collect(value):
        if isinstance(value, dict):
            source_refs.update(value.get('sourceRefs', ()))
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)
    for r in selected:
        obj = objects[r]
        collect(obj)
        if obj.get('inputId'):
            wanted.add(('input', obj['inputId']))
        for basis in obj.get('basis', ()):
            wanted.add(('entry', basis['inputId'] + '#' + basis['entryRef']))
            wanted.add(('input', basis['inputId']))
    source_map = sources(model)
    pending = list(source_refs)
    while pending:
        source = pending.pop()
        if source not in source_map:
            raise ModelError('核对来源不存在: ' + source)
        wanted.add(('source', source))
        iid = source.split('#', 1)[0]
        wanted.add(('input', iid))
        for parent in source_map[source]['sourceRefs']:
            parent = parent if '#' in parent else iid + '#' + parent
            if parent not in source_refs:
                source_refs.add(parent)
                pending.append(parent)
    return [dict(kind=kind, ref=key, digest=digest(values[(kind, key)])) for kind, key in sorted(wanted)]


def record(model, review_id, targets, *, executor, status, checks, source_refs, reason, unmeasured=()):
    require_contract(model)
    if any(r['id'] == review_id for r in model['semanticReviews']):
        raise ModelError('核对记录不可覆盖')
    result = copy.deepcopy(model)
    result['semanticReviews'].append(dict(id=review_id, targetRefs=list(targets), bindings=scope_bindings(model, targets, source_refs),
        sourceRefs=list(source_refs), executor=copy.deepcopy(executor), status=status, checks=copy.deepcopy(checks),
        reason=reason, unmeasured=list(unmeasured)))
    from validate_model import checked
    checked(result)
    return result


def applicable(model, review):
    latest = current_refs(model) | set(reanchor_successors(model))
    object_refs = {b['ref'] for b in review['bindings'] if b['kind'] == 'object'}
    if review['status'] != 'passed' or not (set(review['targetRefs']) | object_refs) <= latest:
        return False
    try:
        return review['bindings'] == scope_bindings(model, review['targetRefs'], review['sourceRefs'])
    except ModelError:
        return False


def covered(model):
    result = set()
    successors = reanchor_successors(model)
    for review in model.get('semanticReviews', ()):
        if applicable(model, review):
            refs = closure(model, review['targetRefs'])
            result.update(refs | {successors[r] for r in refs if r in successors})
    return result


def validate_reviews(model):
    from validate_model import REVIEW_CHECKS
    errors, ids = [], set()
    objects, values, src = index(model), binding_values(model), sources(model)
    for review in model['semanticReviews']:
        key = review['id']
        if not key.strip() or key in ids:
            errors.append('semanticReviews: 核对身份为空或重复')
        ids.add(key)
        if not review['targetRefs'] or set(review['targetRefs']) - objects.keys():
            errors.append(key + ': 核对目标缺失或不存在')
            continue
        if len(review['targetRefs']) != len(set(review['targetRefs'])):
            errors.append(key + ': 核对目标重复')
        if not review['reason'].strip() or not review['executor']['id'].strip():
            errors.append(key + ': 核对缺少执行者或理由')
        if not review['sourceRefs'] or set(review['sourceRefs']) - src.keys():
            errors.append(key + ': 核对来源不存在')
        if review['status'] == 'passed' and any(review['checks'][k] != 'passed' for k in REVIEW_CHECKS):
            errors.append(key + ': 未完成所有语义检查不能通过')
        bindings = {(b['kind'], b['ref']): b for b in review['bindings']}
        if len(bindings) != len(review['bindings']):
            errors.append(key + ': 核对绑定重复')
        for identity, item in bindings.items():
            if identity not in values or len(item['digest']) != 64 or any(c not in '0123456789abcdef' for c in item['digest']):
                errors.append(key + ': 核对绑定不可定位或摘要无效')
            elif identity[0] in ('object', 'entry', 'input', 'source') and digest(values[identity]) != item['digest']:
                errors.append(key + ': 核对的不可变内容摘要改变')
        # 历史问题/影响记录可演进；旧核对不会被当作当前核对。
        required = {('object', r) for r in review['targetRefs']}
        if not required <= bindings.keys():
            errors.append(key + ': 核对缺少目标绑定')
    return errors
