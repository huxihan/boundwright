"""追加语义修订、证据重锚定、显式依赖影响与复核，不覆盖冻结基准。"""
import copy
from model_common import ModelError, ref, index, current_refs, affected, filename, group_of
from validate_model import checked, evidence_projection

REANCHOR_GROUPS = ('claims', 'stateMachines', 'architectureSmells')
RELOCATABLE = ('paths', 'symbols', 'sourceRefs')


def revise(model, tasks, key, changes, reason):
    """语义修订：生成新版本、断言重置为待核对，并沿显式依赖登记复核。"""
    checked(model, tasks)
    if key not in current_refs(model):
        raise ModelError('只能从当前语义版本修订')
    if not reason or set(changes) & {'id', 'version', 'review', 'freezeRefs'}:
        raise ModelError('修订须说明原因，不能覆盖身份或继承确认/冻结')
    m, t = copy.deepcopy(model), copy.deepcopy(tasks)
    group = group_of(m, key)
    old = next(o for o in m[group] if ref(o) == key)
    new = copy.deepcopy(old)
    new.update(copy.deepcopy(changes))
    new['version'] += 1
    if group == 'claims':
        new['review'] = dict(status='proposed', sourceRefs=[])
        new['freezeRefs'] = []
    impacted = affected(m, [key])
    m[group].append(new)
    m['revisions'].append(dict(id='revision-' + filename(ref(new)), beforeRef=key, afterRef=ref(new), reason=reason))
    m['impacts'].append(dict(id='impact-' + filename(ref(new)), refs=sorted(set(impacted + [ref(new)])),
                             reason=reason, status='review', resolutionRefs=[]))
    for task in t['tasks']:
        if task['status'] != 'retired' and (set(task['modelRefs'] + task['dependencyRefs']) & set(impacted)):
            task['status'] = 'in-progress'
            task['next'] = '核对修订和显式依赖；确认不自动继承'
    checked(m, t)
    return m, t


def reanchor_evidence(model, tasks, key, changes, reason, *, ownership=None):
    """证据重锚定：只替换实现观察定位与代码归属路径，保留业务确认；语义有任何变化即拒绝。

    `changes` 仅可修改 sourceRefs / implementation.sourceRefs / implementation.date / codeUnitRefs /
    病灶 locations；`ownership` 可按身份更新既有代码单元的 paths、symbols、sourceRefs，或新增
    owned / sharedInfra 单元（例如抽离出的纯状态函数文件），不能改桶、改模块或新增纠缠判定。
    """
    checked(model, tasks)
    if key not in current_refs(model):
        raise ModelError('只能从当前版本重锚定证据')
    if not reason or not reason.strip():
        raise ModelError('重锚定须说明原因')
    m = copy.deepcopy(model)
    group = group_of(m, key)
    if group not in REANCHOR_GROUPS:
        raise ModelError('只有断言、状态机与病灶可重锚定实现证据')
    old = next(o for o in m[group] if ref(o) == key)
    new = copy.deepcopy(old)
    for field, value in copy.deepcopy(changes).items():
        if field in ('id', 'version'):
            raise ModelError('重锚定不能改变身份或版本')
        new[field] = value
    if evidence_projection(old, group) != evidence_projection(new, group):
        raise ModelError('拒绝按重锚定处理：业务陈述、守卫、起止状态或适用范围发生变化，须走标准语义修订并重置为待校对')
    changed_paths = sorted(f for f in changes if old.get(f) != new.get(f))
    if group == 'claims' and old['implementation'] != new['implementation']:
        changed_paths = sorted(set(changed_paths) | {'implementation.sourceRefs'})
    units = {u['id']: (b, u) for b in ('owned', 'sharedInfra', 'entangledDrift') for u in m['codeOwnership'][b]}
    for bucket, items in (ownership or {}).items():
        if bucket not in ('owned', 'sharedInfra', 'entangledDrift'):
            raise ModelError('代码归属只有三桶')
        for unit in items:
            if unit['id'] in units:
                old_bucket, current_unit = units[unit['id']]
                fixed = {k: v for k, v in current_unit.items() if k not in RELOCATABLE}
                if old_bucket != bucket or fixed != {k: v for k, v in unit.items() if k not in RELOCATABLE}:
                    raise ModelError('重锚定不能改变代码单元的桶、模块归属或纠缠判定')
                current_unit.update({k: copy.deepcopy(unit[k]) for k in RELOCATABLE if k in unit})
            elif bucket == 'entangledDrift':
                raise ModelError('新增纠缠判定是语义变化，不能借重锚定写入')
            else:
                m['codeOwnership'][bucket].append(copy.deepcopy(unit))
            changed_paths.append(f'codeOwnership.{bucket}.{unit["id"]}')
    if not changed_paths:
        raise ModelError('没有可重锚定的证据变化')
    new['version'] += 1
    m[group].append(new)
    m['reanchors'].append(dict(id='reanchor-' + filename(ref(new)), beforeRef=key, afterRef=ref(new),
                               reason=reason, changedPaths=sorted(set(changed_paths))))
    t = copy.deepcopy(tasks)
    for task in t['tasks']:
        if key in task['modelRefs'] and ref(new) not in task['modelRefs']:
            task['modelRefs'].append(ref(new))
    checked(m, t)
    return m, t


def resolve_impact(model, tasks, impact_id, resolution_refs):
    m = copy.deepcopy(model)
    item = next((x for x in m['impacts'] if x['id'] == impact_id), None)
    objects = index(m)
    if not item or not resolution_refs or any(r not in objects for r in resolution_refs):
        raise ModelError('复核项或解决依据不存在')
    if any(objects[r].get('review', {}).get('status') != 'confirmed' for r in resolution_refs):
        raise ModelError('复核解决需有确认断言依据')
    item.update(status='resolved', resolutionRefs=list(resolution_refs))
    checked(m, tasks)
    return m, copy.deepcopy(tasks)
