"""标准模型类型化引用：必要语义与浏览关联分开，局部步骤/状态/迁移属于其容器对象。"""


def local_ref(value):
    """场景步骤可引用状态机迁移 `sm@v#transitionId`；依赖指向状态机对象本身。"""
    return value.split('#', 1)[0]


def _conformance(obj):
    value = obj.get('conformance')
    return set(value['claimRefs']) if isinstance(value, dict) else set()


def required_refs(obj):
    result = set(obj.get('dependsOn', ()))
    for field in ('claimRefs', 'definitionRefs', 'conditionRefs', 'resultRefs', 'triggerRefs', 'exceptionRefs',
                  'stateMachineRefs'):
        result.update(obj.get(field, ()))
    for field in ('fromRef', 'toRef', 'subjectRef'):
        if obj.get(field):
            result.add(obj[field])
    result |= _conformance(obj)
    ctx = obj.get('context', {})
    for field in ('subjectRefs', 'conditionRefs', 'exceptionRefs'):
        result.update(ctx.get(field, ()))
    for gap in obj.get('gaps', ()):
        result.update(gap['claimRefs'])
    for state in obj.get('states', ()):
        result.update(state['claimRefs'])
    for region in obj.get('regions', ()):
        result.update(region['claimRefs'])
    for event in obj.get('events', ()):
        result.update(event['claimRefs'])
    for t in obj.get('transitions', ()):
        result.update(t['guardRefs'] + t['effectRefs'] + t['claimRefs'])
        result |= _conformance(t)
    for item in obj.get('notApplicable', ()):
        result.update(item['claimRefs'])
    for inv in obj.get('invariants', ()):
        result.update(inv['claimRefs'] + inv['requiredGuardRefs'])
    d = obj.get('details', {})
    kind = obj.get('kind')
    fields = {
        'scenario': ('triggerRefs', 'actorRefs', 'preconditionRefs', 'outcomeRefs', 'ruleRefs'),
        'rule': ('conditionRefs', 'effectRefs', 'exceptionRefs'),
        'stage': ('prerequisiteRefs', 'outcomeRefs'),
        'rationale': ('conflictClaimRefs', 'staleClaimRefs'),
    }.get(kind, ())
    for field in fields:
        result.update(d.get(field, ()))
    if kind == 'scenario':
        for step in d.get('steps', ()):
            result.update(step[field] for field in ('actorRef', 'actionRef') if step.get(field))
            for field in ('inputRefs', 'outputRefs', 'relationRefs'):
                result.update(step[field])
            result.update(local_ref(r) for r in step['stateChangeRefs'])
        for link in d.get('links', ()):
            result.update(link['conditionRefs'] + link['claimRefs'])
            if link['outcomeRef']:
                result.add(link['outcomeRef'])
        for group in d.get('parallelGroups', ()):
            result.update(group['conditionRefs'] + group['claimRefs'])
    return result


def question_refs(obj):
    result = set(obj.get('unknownRefs', ())) | set(obj.get('details', {}).get('unknownRefs', ()))
    for t in obj.get('transitions', ()):
        result.update(t['unknownRefs'])
    for gap in obj.get('gaps', ()):
        result.update(gap['questionRefs'])
    return result


def constraints(model):
    from model_common import current, ref
    result = {}
    for relation in current(model['relations']):
        if relation['kind'] == 'governs':
            result.setdefault(relation['toRef'], set()).add(ref(relation))
    return result


def related_questions(model, selected):
    from model_common import index
    objects = index(model)
    explicit = set().union(*(question_refs(objects[r]) for r in selected)) if selected else set()
    return [q for q in model['questions'] if q['id'] in explicit or set(q['refs']) & set(selected)]
