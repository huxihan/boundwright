"""只读校验单轨标准模型和 N 对 N 任务；不证明自然语言正确。"""
import argparse
import copy
import json
from model_common import (CONTRACT_VERSION, GROUPS, array, enum, nullable, shape, digest, ref, current, index,
                          dependencies, qualify, work_validator, check_stamp, at_path, sources)

DIMENSIONS = ('purpose', 'actors', 'objects', 'rules', 'scenarios', 'stateMachines', 'connections', 'technology', 'planning')
CORE_DIMENSIONS = ('purpose', 'actors', 'objects', 'rules', 'scenarios', 'stateMachines')
SMELL_KINDS = ('implicit-state-flags', 'cross-aggregate-mutation', 'io-entangled-decision', 'variation-branch-sprawl')
SM_KINDS = ('entity-lifecycle', 'coordination-protocol')
REVIEW_CHECKS = ('statement', 'terminology', 'qualifiers', 'flow', 'relations', 'boundaries')
NEW_RELATIONS = ('calls', 'owns-data', 'reads', 'writes', 'produces', 'consumes')
ACTORS = {'actor', 'runtime-participant', 'module'}
CALLABLES = ACTORS | {'code-unit', 'capability'}
RATIONALE_SCOPES = ('project', 'module')
RATIONALE_LAYERS = ('requirement', 'solution', 'design')

STRINGS = array(str)
VALIDITY = dict(status=enum('current', 'not-revalidated', 'stale', 'unknown'), reason=str)
VALUE = dict(value=nullable(str), reason=str, sourceRefs=STRINGS, scope=str, date=str)
CHECK = dict(status=enum('passed', 'failed', 'not-run'), source=str, reason=str)
GAP = dict(path=str, status=enum('unknown', 'not-analyzed', 'not-applicable'), reason=str,
           claimRefs=STRINGS, questionRefs=STRINGS)
ALIAS = dict(name=str, moduleIds=STRINGS, sourceRefs=STRINGS)
CONTEXT = dict(subjectRefs=STRINGS, scenarioRefs=STRINGS, conditionRefs=STRINGS, exceptionRefs=STRINGS, applicability=str)
CONFORMANCE = dict(status=enum('conforms', 'conflicts-intent', 'cleanup-planned'), reason=str, claimRefs=STRINGS)
SMELL_REVIEW = dict(status=enum('found', 'not-found', 'not-analyzed', 'not-applicable'), reason=str, refs=STRINGS)
MODULE = dict(id=str, version=int, name=str, status=enum('candidate', 'agreed', 'retired'), inputId=str,
              purpose=str, boundary=str, sourceRefs=STRINGS, coreRefs=STRINGS,
              coverage={k: dict(status=enum('described', 'unknown', 'not-analyzed', 'not-applicable'),
                                reason=str, refs=STRINGS) for k in DIMENSIONS},
              smellReview={k: SMELL_REVIEW for k in SMELL_KINDS}, aliases=array(ALIAS), gaps=array(GAP))
CLAIM = dict(id=str, version=int, moduleIds=STRINGS, statement=str, scope=str,
             kind=enum('observed', 'reported', 'design-intent', 'inferred', 'unknown'), reason=str,
             basis=array(dict(inputId=str, entryRef=str)), sourceRefs=STRINGS,
             implementation=VALUE, usage=VALUE, planning=VALUE,
             review=dict(status=enum('proposed', 'confirmed', 'disputed'), sourceRefs=STRINGS),
             validity=VALIDITY, freezeRefs=STRINGS, dependsOn=STRINGS, gaps=array(GAP), context=CONTEXT)
STEP = dict(id=str, actorRef=nullable(str), actionRef=nullable(str), inputRefs=STRINGS, outputRefs=STRINGS,
            stateChangeRefs=STRINGS, relationRefs=STRINGS)
LINK = dict(id=str, fromStepId=str, toStepId=nullable(str), outcomeRef=nullable(str),
            kind=enum('sequence', 'conditional', 'parallel', 'retry'), conditionRefs=STRINGS,
            claimRefs=STRINGS, parallelGroupId=nullable(str))
PARALLEL = dict(id=str, forkStepId=str, branchStepIds=STRINGS, joinStepId=nullable(str),
                conditionRefs=STRINGS, claimRefs=STRINGS)
DETAILS = {
    'scenario': dict(triggerRefs=STRINGS, actorRefs=STRINGS, preconditionRefs=STRINGS, entryStepIds=STRINGS,
                     steps=array(STEP), links=array(LINK), outcomeRefs=STRINGS, ruleRefs=STRINGS,
                     unknownRefs=STRINGS, parallelGroups=array(PARALLEL)),
    'rule': dict(conditionRefs=STRINGS, effectRefs=STRINGS, exceptionRefs=STRINGS, unknownRefs=STRINGS),
    'stage': dict(moduleScopes=array(dict(moduleId=str, scope=str)), prerequisiteRefs=STRINGS,
                  outcomeRefs=STRINGS, unknowns=STRINGS),
    # 设计脉络：claimRefs 为当前采信陈述；冲突与已隔离的过期文档断言分开登记，状态全部由此推导。
    'rationale': dict(scope=enum(*RATIONALE_SCOPES), layer=enum(*RATIONALE_LAYERS),
                      conflictClaimRefs=STRINGS, staleClaimRefs=STRINGS),
}
ELEMENT = dict(id=str, version=int, kind=enum('actor', 'capability', 'object', 'rule', 'scenario', 'technology',
               'stage', 'code-unit', 'runtime-participant', 'concept', 'event', 'rationale'), name=str,
               moduleIds=STRINGS, claimRefs=STRINGS, relatedRefs=STRINGS, details=dict,
               definitionRefs=STRINGS, aliases=array(ALIAS), gaps=array(GAP))
RELATION = dict(id=str, version=int, kind=enum('contains', 'uses', 'governs', 'operates-on', 'precedes', 'handoff',
                'depends-on', 'implements', *NEW_RELATIONS), fromRef=str, toRef=str,
                moduleIds=STRINGS, claimRefs=STRINGS, conditionRefs=STRINGS, resultRefs=STRINGS,
                roles=array(dict(moduleId=str, role=str)), triggerRefs=STRINGS, exceptionRefs=STRINGS,
                unknownRefs=STRINGS, conformance=CONFORMANCE, gaps=array(GAP))
SM_STATE = dict(id=str, name=str, kind=enum('initial', 'normal', 'compound', 'terminal'),
                parentStateId=nullable(str), regionId=nullable(str), claimRefs=STRINGS)
SM_TRANSITION = dict(id=str, fromStateId=str, toStateId=nullable(str), eventId=nullable(str),
                     kind=enum('allowed', 'forbidden'), guardRefs=STRINGS, effectRefs=STRINGS, claimRefs=STRINGS,
                     codeUnitRefs=STRINGS, unknownRefs=STRINGS, conformance=CONFORMANCE)
STATE_MACHINE = dict(id=str, version=int, kind=enum(*SM_KINDS), name=str, moduleIds=STRINGS, claimRefs=STRINGS,
                     subjectRef=nullable(str), states=array(SM_STATE),
                     regions=array(dict(id=str, parentStateId=str, name=str, claimRefs=STRINGS)),
                     events=array(dict(id=str, name=str, claimRefs=STRINGS)), transitions=array(SM_TRANSITION),
                     notApplicable=array(dict(stateId=str, eventId=str, claimRefs=STRINGS, reason=str)),
                     invariants=array(dict(id=str, kind=enum('required-guard', 'unreachable-state'),
                                           targetStateId=str, requiredGuardRefs=STRINGS, claimRefs=STRINGS)),
                     gaps=array(GAP))
SMELL = dict(id=str, version=int, kind=enum(*SMELL_KINDS), moduleIds=STRINGS, stateMachineRefs=STRINGS,
             locations=array(dict(path=str, symbol=str, sourceRefs=STRINGS)), heavyDependencies=STRINGS,
             claimRefs=STRINGS, description=str, gaps=array(GAP))
OWNERSHIP = dict(
    owned=array(dict(id=str, moduleId=str, paths=STRINGS, symbols=STRINGS, sourceRefs=STRINGS)),
    sharedInfra=array(dict(id=str, name=str, paths=STRINGS, sourceRefs=STRINGS,
                           reverseDependencies=array(dict(moduleId=str, path=str, sourceRefs=STRINGS, claimRefs=STRINGS)))),
    entangledDrift=array(dict(id=str, paths=STRINGS, moduleIds=STRINGS, sourceRefs=STRINGS, claimRefs=STRINGS, reason=str)))
REVIEW = dict(id=str, targetRefs=STRINGS,
              bindings=array(dict(kind=enum('object', 'question', 'source', 'entry', 'input', 'impact'), ref=str, digest=str)),
              sourceRefs=STRINGS, executor=dict(kind=enum('author', 'independent-ai', 'owner'), id=str),
              status=enum('passed', 'failed', 'not-run'),
              checks={k: enum('passed', 'failed', 'not-run') for k in REVIEW_CHECKS},
              reason=str, unmeasured=STRINGS)
MODEL = dict(contractVersion=str, modelId=str, revision=int, previousRevision=nullable(int), savedAt=str,
             synthetic=bool, project=dict, scope=str,
             inputs=array(dict(id=str, recordId=str, snapshotVersion=int, digest=str, locator=str, content=str)),
             partition=dict(id=str, version=int, inputId=str, scope=str, moduleIds=STRINGS,
                            candidateIds=STRINGS, retiredIds=STRINGS, status=enum('agreed', 'pending')),
             modules=array(MODULE), claims=array(CLAIM), elements=array(ELEMENT), relations=array(RELATION),
             stateMachines=array(STATE_MACHINE), architectureSmells=array(SMELL), codeOwnership=OWNERSHIP,
             questions=array(dict(id=str, moduleIds=STRINGS, refs=STRINGS, question=str, reason=str,
                        impact=str, route=enum('model', 'owner', 'evidence', 'both'),
                        status=enum('open', 'deferred', 'resolved'), next=str,
                        origin=nullable(dict(inputId=str, questionId=str)))),
             impacts=array(dict(id=str, refs=STRINGS, reason=str, status=enum('review', 'resolved'),
                                resolutionRefs=STRINGS)),
             revisions=array(dict(id=str, beforeRef=str, afterRef=str, reason=str)),
             reanchors=array(dict(id=str, beforeRef=str, afterRef=str, reason=str, changedPaths=STRINGS)),
             comparisons=array(dict(inputId=str, changedRefs=STRINGS, unchangedRefs=STRINGS, reason=str)),
             semanticReviews=array(REVIEW), limitations=STRINGS,
             checks={k: CHECK for k in ('mechanical', 'semantic', 'source', 'owner', 'continuation')})
TASKS = dict(contractVersion=str, modelId=str, revision=int, partitionRef=str,
             tasks=array(dict(id=str, moduleId=str, partitionRef=str, inputRefs=STRINGS, scope=str,
                         status=enum('pending', 'in-progress', 'blocked', 'completed', 'retired'),
                         modelRefs=STRINGS, questionRefs=STRINGS, dependencyRefs=STRINGS,
                         next=str, previousTaskIds=STRINGS)))
RANK = {'current': 0, 'not-revalidated': 1, 'unknown': 2, 'stale': 3}
EVIDENCE_KEYS = ('sourceRefs', 'codeUnitRefs', 'version')


def evidence_projection(obj, group):
    """去掉纯证据定位字段后的业务语义；证据重锚定必须保持该投影完全不变。"""
    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k not in EVIDENCE_KEYS}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value
    result = strip(copy.deepcopy(obj))
    if group == 'claims':
        result['implementation'].pop('date', None)
    if group == 'architectureSmells':
        result.pop('locations', None)
    return result


def ownership_units(model):
    own = model['codeOwnership']
    units = {}
    for bucket in ('owned', 'sharedInfra', 'entangledDrift'):
        for unit in own[bucket]:
            units.setdefault(unit['id'], []).append((bucket, unit))
    return units


def validate(model, tasks=None):
    if not isinstance(model, dict) or model.get('contractVersion') != CONTRACT_VERSION:
        version = model.get('contractVersion') if isinstance(model, dict) else None
        return [f'contractVersion: 不支持的契约版本 {version!r}；仅接受 {CONTRACT_VERSION}，旧版本不做兼容']
    errors = []
    shape(model, MODEL, 'model', errors)
    if tasks is not None:
        shape(tasks, TASKS, 'tasks', errors)
    if errors:
        return errors
    for e in model['elements']:
        shape(e['details'], DETAILS.get(e['kind'], {}), ref(e) + '.details', errors)
    if errors:
        return errors

    def fail(path, message):
        errors.append(f'{path}: {message}')

    def nonempty(value, path):
        if not value or (isinstance(value, str) and not value.strip()):
            fail(path, '不能为空')

    for field in ('modelId', 'scope'):
        nonempty(model[field], field)
    if model['revision'] < 1 or (model['previousRevision'] is not None and not 0 < model['previousRevision'] < model['revision']):
        fail('revision', '非法版本基准')
    if not check_stamp(model['savedAt']):
        fail('savedAt', '必须带时区')

    # —— 上游输入：只读承接模块 2 工作记录 ——
    works, source_map, entry_map, freeze_map, seen_inputs = {}, {}, {}, {}, {}
    for inp in model['inputs']:
        name = inp['id']
        if not name or '#' in name or name in works:
            fail('inputs', '非法或重复输入身份')
        if digest(inp['content'].encode()) != inp['digest']:
            fail(name, '输入摘要不匹配')
        try:
            work = json.loads(inp['content'])
            problems = work_validator()(work)
            if problems:
                fail(name, '无效上游工作记录: ' + '; '.join(problems[:3]))
                continue
        except (ValueError, TypeError, KeyError) as exc:
            fail(name, f'输入不可解析: {exc}')
            continue
        if (work['recordId'], work['snapshotVersion']) != (inp['recordId'], inp['snapshotVersion']):
            fail(name, '输入身份/版本不匹配')
        identity = (inp['recordId'], inp['snapshotVersion'])
        if identity in seen_inputs and seen_inputs[identity] != inp['digest']:
            fail(name, '同标识同版本不同摘要，需显式选择')
        seen_inputs[identity] = inp['digest']
        if work['project'].get('id') != model['project'].get('id'):
            fail(name, '项目身份不相容')
        if work['synthetic'] and not model['synthetic']:
            fail(name, '合成输入必须标记 synthetic')
        works[name] = work
        source_map.update({f'{name}#{s["id"]}': s for s in work['sources']})
        entry_map.update({(name, ref(e)): e for e in work['entries']})
        freeze_map.update({f'{name}#{f["id"]}': (name, f) for f in work['freezes']})
    if errors:
        return errors
    p = model['partition']
    if not p['id'] or p['version'] < 1 or p['inputId'] not in works:
        fail('partition', '划分基准无效')
    else:
        work = works[p['inputId']]
        for field, status in [('moduleIds', 'agreed'), ('candidateIds', 'candidate'), ('retiredIds', 'retired')]:
            expected = {m['id'] for m in work['modules'] if m['status'] == status}
            if set(p[field]) != expected or len(p[field]) != len(expected):
                fail('partition.' + field, '不是上游完整划分集合')
        if p['scope'] != work['handoff']['scope']:
            fail('partition.scope', '不能静默改变上游交接范围')
        expected = 'agreed' if p['moduleIds'] and not p['candidateIds'] else 'pending'
        if p['status'] != expected:
            fail('partition.status', '候选或空划分不能成为已确定')

    # —— 版本化对象身份 ——
    all_objects, ids, kinds = {}, {}, {}
    for group in GROUPS:
        for obj in model[group]:
            key = ref(obj)
            if not obj['id'] or obj['version'] < 1 or key in all_objects:
                fail(key, '非法或重复身份/版本')
            if obj['id'] in ids and ids[obj['id']] != group:
                fail(key, '跨类型身份冲突')
            ids[obj['id']] = group
            all_objects[key] = obj
            kinds[key] = {'modules': 'module', 'claims': 'claim', 'stateMachines': 'state-machine',
                          'architectureSmells': 'smell'}.get(group, obj.get('kind'))
    modules = {m['id']: m for m in current(model['modules'])}
    claims = {ref(c): c for c in model['claims']}
    question_ids = {q['id'] for q in model['questions']}
    if set(modules) != set(p['moduleIds'] + p['candidateIds'] + p['retiredIds']):
        fail('modules', '模块索引与划分不一致')

    def refs(values, domain, path):
        for value in values:
            if value not in domain:
                fail(path, '悬空引用 ' + value)

    def typed(values, allowed, path):
        for value in values:
            if value not in all_objects or kinds.get(value) not in allowed:
                fail(path, '引用类型错误或悬空引用 ' + value)

    def required(obj, path):
        if not at_path(obj, path) and not any(g['path'] == path for g in obj['gaps']):
            fail(ref(obj) + '.' + path, '空语义项缺少 gap，不能把未分析当作不存在')

    def has_gap(obj, path):
        return any(g['path'] == path and g['status'] != 'not-applicable' for g in obj['gaps'])

    reanchored = {r['afterRef'] for r in model['reanchors']}

    # —— 模块：上游语义、覆盖维度与病灶排查 ——
    smells_current = current(model['architectureSmells'])
    for module in model['modules']:
        key = ref(module)
        refs(module['sourceRefs'], source_map, key)
        refs(module['coreRefs'], claims, key)
        upstream = next((m for m in works.get(module['inputId'], {}).get('modules', []) if m['id'] == module['id']), None)
        if not upstream or any(module[k] != upstream[k] for k in ('name', 'purpose', 'boundary', 'status')):
            fail(key, '模块语义必须对应显式上游版本')
        elif module['sourceRefs'] != [f'{module["inputId"]}#{s}' for s in upstream['sourceRefs']]:
            fail(key, '模块来源不匹配')
        for dimension, coverage in module['coverage'].items():
            refs(coverage['refs'], all_objects, key + '.' + dimension)
            if coverage['status'] in ('described', 'not-applicable'):
                nonempty(coverage['refs'], key + '.' + dimension + '.refs')
            if coverage['status'] != 'described':
                nonempty(coverage['reason'], key + '.' + dimension + '.reason')
        sm_coverage = module['coverage']['stateMachines']
        if sm_coverage['status'] == 'described':
            typed(sm_coverage['refs'], {'state-machine'}, key + '.stateMachines')
        elif sm_coverage['status'] == 'not-applicable':
            typed(sm_coverage['refs'], {'claim'}, key + '.stateMachines')
        for c in module['coreRefs']:
            if c in claims and module['id'] not in claims[c]['moduleIds']:
                fail(key, '核心断言不属于本模块')
        if module in current(model['modules']):
            for kind, review in module['smellReview'].items():
                path = f'{key}.smellReview.{kind}'
                found = sorted(ref(s) for s in smells_current if s['kind'] == kind and module['id'] in s['moduleIds'])
                if review['status'] == 'found':
                    if not found or sorted(review['refs']) != found:
                        fail(path, 'found 必须精确列出本模块当前同类病灶')
                elif found:
                    fail(path, '已记录同类病灶，排查结论只能为 found')
                if review['status'] == 'not-found':
                    nonempty(review['reason'], path + '.reason')
                    typed(review['refs'], {'claim'}, path)
                    nonempty(review['refs'], path + '.refs（未发现病灶也需排查依据）')
                if review['status'] == 'not-applicable':
                    typed(review['refs'], {'claim'}, path)
                    nonempty(review['refs'], path + '.refs')
                if review['status'] == 'not-analyzed':
                    nonempty(review['reason'], path + '.reason')

    # —— 断言 ——
    for claim in model['claims']:
        key = ref(claim)
        for k in ('statement', 'scope', 'moduleIds', 'sourceRefs'):
            nonempty(claim[k], key + '.' + k)
        refs(claim['moduleIds'], modules, key)
        refs(claim['dependsOn'], all_objects, key)
        refs(claim['review']['sourceRefs'], source_map, key)
        all_sources = list(claim['sourceRefs'])
        if claim['kind'] in ('unknown', 'inferred'):
            nonempty(claim['reason'], key + '.reason')
        if claim['kind'] == 'inferred':
            nonempty(claim['basis'] or claim['dependsOn'], key + '.basis')
        for dim in ('implementation', 'usage', 'planning'):
            value = claim[dim]
            nonempty(value['scope'], key + '.' + dim + '.scope')
            if not check_stamp(value['date']):
                fail(key + '.' + dim, '时间必须带时区')
            nonempty(value['reason'] if value['value'] is None else value['sourceRefs'], key + '.' + dim)
            all_sources.extend(value['sourceRefs'])
        refs(all_sources, source_map, key)
        if claim['validity']['status'] != 'current':
            nonempty(claim['validity']['reason'], key + '.validity.reason')
        if any(RANK[claim['validity']['status']] < RANK[source_map[s]['validity']['status']] for s in all_sources if s in source_map):
            fail(key, '不能升级来源有效性')
        loose = key in reanchored

        def comparable(dim, value):
            if loose and dim == 'implementation':
                return {k: v for k, v in value.items() if k not in ('sourceRefs', 'date')}
            return value
        exact = []
        for basis in claim['basis']:
            entry = entry_map.get((basis['inputId'], basis['entryRef']))
            if entry is None:
                fail(key, '条目依据不可定位')
                continue
            same = claim['statement'] == entry['statement'] and claim['scope'] == entry['scope']
            same &= all(comparable(d, claim[d]) == comparable(d, qualify(entry[d], basis['inputId']))
                        for d in ('implementation', 'usage', 'planning'))
            if same:
                exact.append((basis['inputId'], entry))
        if claim['review']['status'] == 'confirmed':
            supported = {f'{i}#{s}' for i, e in exact if e['review']['status'] == 'confirmed' for s in e['review']['sourceRefs']}
            if not claim['review']['sourceRefs'] or not set(claim['review']['sourceRefs']) <= supported:
                fail(key, '无精确语义确认依据；新断言须返回模块 2')
        for freeze in claim['freezeRefs']:
            value = freeze_map.get(freeze)
            if not value or not any(i == value[0] and ref(e) in value[1]['entryRefs'] for i, e in exact):
                fail(key, '冻结缺少原条目精确版本')
        ctx = claim['context']
        typed(ctx['subjectRefs'], {'module', 'state-machine'} | {e['kind'] for e in model['elements']}, key + '.subjects')
        typed(ctx['scenarioRefs'], {'scenario'}, key + '.scenarios')
        typed(ctx['conditionRefs'] + ctx['exceptionRefs'], {'claim', 'rule'}, key + '.conditions')
        required(claim, 'context.subjectRefs')
        if not ctx['applicability'].strip():
            fail(key, '适用范围不能为空')
        if claim['kind'] == 'observed' and not any(source_map[s]['kind'] == 'investigation' for s in claim['sourceRefs'] if s in source_map):
            fail(key, 'observed 需要调查来源，不能将报告升级为观察')

    # —— 通用缺口与别名 ——
    for obj in all_objects.values():
        key = ref(obj)
        paths = set()
        for gap in obj['gaps']:
            path = gap['path']
            if not path or path in paths:
                fail(key, 'gap 路径为空或重复')
            paths.add(path)
            try:
                value = at_path(obj, path)
                if value not in (None, [], ''):
                    fail(key + '.' + path, 'gap 只能解释空字段')
            except (KeyError, IndexError, TypeError):
                fail(key, 'gap 路径不存在 ' + path)
            if not gap['reason'].strip():
                fail(key, 'gap 缺少原因')
            typed(gap['claimRefs'], {'claim'}, key + '.gap')
            if set(gap['questionRefs']) - question_ids:
                fail(key, 'gap 引用不存在的问题')
            if gap['status'] == 'not-applicable' and not gap['claimRefs']:
                fail(key, 'not-applicable 缺少支持断言')
        for alias in obj.get('aliases', []):
            ownership = {obj['id']} if kinds[key] == 'module' else set(obj['moduleIds'])
            if not alias['name'].strip() or not alias['moduleIds'] or not set(alias['moduleIds']) <= ownership:
                fail(key, '别名缺少名称或作用域超出对象归属')
            if not alias['sourceRefs'] or set(alias['sourceRefs']) - source_map.keys():
                fail(key, '别名缺少可定位来源')

    # —— 元素 ——
    for element in model['elements']:
        key, d, kind = ref(element), element['details'], element['kind']
        nonempty(element['name'], key + '.name')
        nonempty(element['claimRefs'], key + '.claimRefs')
        refs(element['moduleIds'], modules, key)
        refs(element['claimRefs'], claims, key)
        refs(element['relatedRefs'], all_objects, key)
        typed(element['definitionRefs'], {'claim'}, key + '.definitionRefs')
        required(element, 'definitionRefs')
        if kind in ('rule', 'scenario') and set(d['unknownRefs']) - question_ids:
            fail(key, 'unknownRefs 引用不存在的问题')
        if kind == 'rule':
            for field in ('conditionRefs', 'effectRefs', 'exceptionRefs'):
                typed(d[field], {'claim'}, key + '.' + field)
                required(element, 'details.' + field)
        elif kind == 'stage':
            nonempty(d['moduleScopes'], key + '.moduleScopes')
            scope_ids = [scope['moduleId'] for scope in d['moduleScopes']]
            if len(scope_ids) != len(set(scope_ids)):
                fail(key + '.moduleScopes', '重复声明同一模块范围')
            if set(scope_ids) != set(element['moduleIds']):
                fail(key + '.moduleScopes', '阶段归属与模块范围不一致')
            for scope in d['moduleScopes']:
                refs([scope['moduleId']], modules, key)
                nonempty(scope['scope'], key + '.scope')
            typed(d['prerequisiteRefs'] + d['outcomeRefs'], set(kinds.values()) - {'module'}, key + '.stageRefs')
            if any(not u.strip() for u in d['unknowns']):
                fail(key + '.unknowns', '阶段未知说明不能为空')
        elif kind == 'scenario':
            check_scenario(model, element, typed, required, fail, all_objects, kinds)
        elif kind == 'rationale':
            check_rationale(element, claims, typed, fail)
        refs(dependencies(element), all_objects, key)

    # —— 关系 ——
    graph = {}
    for relation in model['relations']:
        key, kind = ref(relation), relation['kind']
        nonempty(relation['claimRefs'], key + '.claimRefs')
        refs(relation['moduleIds'], modules, key)
        refs([relation['fromRef'], relation['toRef']], all_objects, key)
        refs(relation['claimRefs'] + relation['conditionRefs'] + relation['resultRefs'], claims, key)
        typed(relation['triggerRefs'] + relation['exceptionRefs'], {'claim'}, key)
        if set(relation['unknownRefs']) - question_ids:
            fail(key, '关系未知引用不存在的问题')
        for role in relation['roles']:
            refs([role['moduleId']], modules, key)
            nonempty(role['role'], key + '.role')
        if kind == 'handoff':
            if len(set(relation['moduleIds'])) < 2 or {r['moduleId'] for r in relation['roles']} != set(relation['moduleIds']):
                fail(key, '跨模块交接缺少参与方职责')
            nonempty(relation['conditionRefs'], key + '.conditionRefs')
            nonempty(relation['resultRefs'], key + '.resultRefs')
        elif kind == 'calls':
            typed([relation['fromRef'], relation['toRef']], CALLABLES, key)
        elif kind in ('owns-data', 'reads', 'writes'):
            typed([relation['fromRef']], CALLABLES, key)
            typed([relation['toRef']], {'object'}, key)
        elif kind in ('produces', 'consumes'):
            typed([relation['fromRef']], CALLABLES, key)
            typed([relation['toRef']], {'event'}, key)
        elif kind == 'governs':
            typed([relation['fromRef']], {'rule'}, key)
        if kind in NEW_RELATIONS:
            required(relation, 'conditionRefs')
        check_conformance(relation['conformance'], relation['claimRefs'], claims, typed, fail, key)
        if relation in current(model['relations']) and kind == 'contains':
            graph.setdefault(relation['fromRef'], []).append(relation['toRef'])
    visiting, visited = set(), set()

    def cycle(node):
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        found = any(cycle(n) for n in graph.get(node, []))
        visiting.remove(node)
        visited.add(node)
        return found
    if any(cycle(node) for node in list(graph) if node not in visited):
        fail('relations', '包含关系不能成环')

    # —— 代码归属三桶 ——
    units = check_ownership(model, modules, claims, source_map, typed, fail, nonempty)

    # —— 一等公民状态机 ——
    for sm in model['stateMachines']:
        check_state_machine(sm, modules, claims, units, question_ids, typed, refs, required, fail, nonempty, all_objects)

    # —— 四类架构病灶 ——
    for smell in model['architectureSmells']:
        key = ref(smell)
        nonempty(smell['moduleIds'], key + '.moduleIds')
        refs(smell['moduleIds'], modules, key)
        typed(smell['stateMachineRefs'], {'state-machine'}, key + '.stateMachineRefs')
        typed(smell['claimRefs'], {'claim'}, key + '.claimRefs')
        nonempty(smell['claimRefs'], key + '.claimRefs')
        nonempty(smell['description'], key + '.description')
        nonempty(smell['locations'], key + '.locations（病灶必须有本仓代码定位）')
        for loc in smell['locations']:
            nonempty(loc['path'], key + '.locations.path')
            nonempty(loc['sourceRefs'], key + '.locations.sourceRefs')
            refs(loc['sourceRefs'], source_map, key + '.locations')
        if any(not h.strip() for h in smell['heavyDependencies']):
            fail(key, '外部重依赖说明不能为空')

    # —— 事件、修订与重锚定 ——
    for group in ('questions', 'impacts', 'revisions', 'reanchors'):
        if len({o['id'] for o in model[group]}) != len(model[group]):
            fail(group, '事件身份重复')
        for obj in model[group]:
            nonempty(obj['reason'], obj['id'] + '.reason')
    for q in model['questions']:
        refs(q['moduleIds'], modules, q['id'])
        refs(q['refs'], all_objects, q['id'])
        for field in ('question', 'impact', 'next'):
            nonempty(q[field], q['id'] + '.' + field)
        origin = q['origin']
        old = next((x for x in works.get(origin['inputId'], {}).get('questions', []) if x['id'] == origin['questionId']), None) if origin else None
        if origin and old is None:
            fail(q['id'], '上游问题不可定位')
        if q['status'] == 'resolved' and (old is None or old['status'] != 'resolved'):
            fail(q['id'], '问题无上游解决依据')
    for impact in model['impacts']:
        refs(impact['refs'] + impact['resolutionRefs'], all_objects, impact['id'])
        if impact['status'] == 'resolved':
            nonempty(impact['resolutionRefs'], impact['id'] + '.resolutionRefs')
    for comparison in model['comparisons']:
        refs([comparison['inputId']], works, 'comparisons')
        refs(comparison['changedRefs'] + comparison['unchangedRefs'], all_objects, 'comparisons')
        if set(comparison['changedRefs']) & set(comparison['unchangedRefs']):
            fail('comparisons', '变化与不变引用不能重叠')
    continued = set()
    for change in model['revisions'] + model['reanchors']:
        before, after = all_objects.get(change['beforeRef']), all_objects.get(change['afterRef'])
        if not before or not after or before['id'] != after['id'] or after['version'] != before['version'] + 1:
            fail(change['id'], '修订前后不连续')
            continue
        if change['afterRef'] in continued:
            fail(change['id'], '同一版本不能有多条修订来源')
        continued.add(change['afterRef'])
    group_by_id = {o['id']: g for g in GROUPS for o in model[g]}
    for change in model['reanchors']:
        before, after = all_objects.get(change['beforeRef']), all_objects.get(change['afterRef'])
        if not before or not after:
            continue
        group = group_by_id[before['id']]
        if group not in ('claims', 'stateMachines', 'architectureSmells'):
            fail(change['id'], '只有断言、状态机与病灶可重锚定实现证据')
        elif evidence_projection(before, group) != evidence_projection(after, group):
            fail(change['id'], '重锚定改变了业务语义；须走标准语义修订并重置校对')
        if not change['changedPaths']:
            fail(change['id'], '重锚定须记录变更的证据路径')
    for key, obj in all_objects.items():
        if obj['version'] > 1 and key not in continued:
            fail(key, '缺少修订记录')

    # —— 任务 N 对 N ——
    if tasks is not None:
        if (tasks['contractVersion'], tasks['modelId'], tasks['revision'], tasks['partitionRef']) != ('1.0', model['modelId'], model['revision'], ref(p)):
            fail('tasks', '任务与模型/划分版本不匹配')
        active = [t['moduleId'] for t in tasks['tasks'] if t['status'] != 'retired']
        if len(active) != len(set(active)) or set(active) != set(p['moduleIds']):
            fail('tasks', 'N 对 N 不一致：缺失或重复任务')
        task_ids = {t['id'] for t in tasks['tasks']}
        if len(task_ids) != len(tasks['tasks']):
            fail('tasks', '任务身份重复')
        for task in tasks['tasks']:
            refs([task['moduleId']], modules, task['id'])
            refs(task['inputRefs'], works, task['id'])
            refs(task['modelRefs'] + task['dependencyRefs'], all_objects, task['id'])
            refs(task['questionRefs'], question_ids, task['id'])
            refs(task['previousTaskIds'], task_ids, task['id'])
            for field in ('scope', 'next', 'inputRefs'):
                nonempty(task[field], task['id'] + '.' + field)
            if task['status'] != 'retired' and task['partitionRef'] != ref(p):
                fail(task['id'], '当前任务划分版本不一致')
    if errors:
        return errors
    from semantic_review import validate_reviews
    return validate_reviews(model)


def check_rationale(element, claims, typed, fail):
    """设计脉络元素：作用范围与模块归属一致；冲突、过期断言可定位且彼此不重叠；过期断言必须已标 stale。"""
    key, d = ref(element), element['details']
    if d['scope'] == 'module' and len(set(element['moduleIds'])) != 1:
        fail(key + '.moduleIds', '模块级脉络必须恰好归属一个模块')
    if d['scope'] == 'project' and not element['moduleIds']:
        fail(key + '.moduleIds', '项目级脉络必须列出涉及模块')
    typed(element['claimRefs'], {'claim'}, key + '.claimRefs')
    typed(d['conflictClaimRefs'], {'claim'}, key + '.conflictClaimRefs')
    typed(d['staleClaimRefs'], {'claim'}, key + '.staleClaimRefs')
    adopted, conflict, stale = set(element['claimRefs']), set(d['conflictClaimRefs']), set(d['staleClaimRefs'])
    if adopted & conflict or adopted & stale or conflict & stale:
        fail(key + '.details', '采信、冲突与过期断言不能重叠')
    for claim_ref in d['staleClaimRefs']:
        claim = claims.get(claim_ref)
        if claim is not None and claim['validity']['status'] != 'stale':
            fail(key + '.staleClaimRefs', '过期隔离的断言有效性必须为 stale: ' + claim_ref)
    for claim_ref in element['claimRefs']:
        claim = claims.get(claim_ref)
        if claim is not None and claim['validity']['status'] == 'stale':
            fail(key + '.claimRefs', '已过期断言不能作为采信陈述: ' + claim_ref)


def check_conformance(value, claim_refs, claims, typed, fail, key):
    typed(value['claimRefs'], {'claim'}, key + '.conformance')
    if value['status'] == 'conforms':
        if value['claimRefs'] or value['reason']:
            fail(key + '.conformance', 'conforms 不应携带冲突说明')
        return
    if not value['reason'].strip() or not value['claimRefs']:
        fail(key + '.conformance', '漂移/计划清理须说明原因并引用被违背的意图断言')
    observed = [claims[c] for c in claim_refs if c in claims and
                (claims[c]['kind'] == 'observed' or claims[c]['implementation']['value'] is not None)]
    if not observed:
        fail(key + '.conformance', '漂移判定需要实现观察证据，不能凭推测标记')


def check_scenario(model, element, typed, required, fail, all_objects, kinds):
    key, d = ref(element), element['details']
    typed(d['triggerRefs'] + d['preconditionRefs'] + d['outcomeRefs'], {'claim'}, key + '.conditions/results')
    typed(d['actorRefs'], ACTORS, key + '.actors')
    typed(d['ruleRefs'], {'rule'}, key + '.rules')
    for field in ('triggerRefs', 'actorRefs', 'preconditionRefs', 'entryStepIds', 'steps', 'links', 'outcomeRefs'):
        required(element, 'details.' + field)
    steps = {s['id']: s for s in d['steps']}
    links = {s['id']: s for s in d['links']}
    groups = {g['id']: g for g in d['parallelGroups']}
    for label, values, indexed in [('steps', d['steps'], steps), ('links', d['links'], links), ('parallelGroups', d['parallelGroups'], groups)]:
        if len(values) != len(indexed) or any(not x['id'].strip() or '#' in x['id'] for x in values):
            fail(key, label + ' 局部身份为空或重复')
    if set(d['entryStepIds']) - steps.keys():
        fail(key, '场景入口指向不存在的步骤')
    sms = {ref(s): s for s in model['stateMachines']}
    for i, step in enumerate(d['steps']):
        for field, allowed in [('actorRef', ACTORS), ('actionRef', {'claim'})]:
            typed([step[field]] if step[field] else [], allowed, key + '.' + field)
            required(element, f'details.steps.{i}.{field}')
        typed(step['inputRefs'] + step['outputRefs'], {'object', 'event', 'concept', 'claim'}, key + '.io')
        for change in step['stateChangeRefs']:
            sm_ref, _, tid = change.partition('#')
            if sm_ref not in sms or tid not in {t['id'] for t in sms[sm_ref]['transitions']}:
                fail(key + '.stateChangeRefs', '须引用状态机迁移 sm@版本#迁移标识: ' + change)
        typed(step['relationRefs'], {r['kind'] for r in model['relations']}, key + '.relationRefs')
    graph = {s: set() for s in steps}
    for i, link in enumerate(d['links']):
        if link['fromStepId'] not in steps or (link['toStepId'] is not None and link['toStepId'] not in steps):
            fail(key, '连接指向不存在的步骤')
        if (link['toStepId'] is None) == (link['outcomeRef'] is None):
            fail(key, '连接目标步骤与结果必须二选一')
        if link['outcomeRef'] is not None and link['outcomeRef'] not in d['outcomeRefs']:
            fail(key, '连接结果未列入场景结果')
        typed(link['claimRefs'] + link['conditionRefs'], {'claim'}, key + '.link')
        if not link['claimRefs']:
            fail(key, '流程连接缺少支持断言')
        if link['kind'] in ('conditional', 'retry'):
            required(element, f'details.links.{i}.conditionRefs')
        if link['kind'] == 'parallel':
            if link['parallelGroupId'] not in groups:
                fail(key, '并行连接缺少分组')
        elif link['parallelGroupId'] is not None:
            fail(key, '非并行连接不能带并行组')
        if link['fromStepId'] in graph and link['toStepId'] in steps:
            graph[link['fromStepId']].add(link['toStepId'])

    def reaches(start, target):
        pending, seen = [start], set()
        while pending:
            node = pending.pop()
            if node == target:
                return True
            if node not in seen:
                seen.add(node)
                pending.extend(graph.get(node, ()))
        return False
    for i, group in enumerate(d['parallelGroups']):
        branches = group['branchStepIds']
        if len(branches) < 2 or len(branches) != len(set(branches)) or set(branches) - steps.keys() or group['forkStepId'] not in steps:
            fail(key, '并行分支/起点无效')
        edges = {x['toStepId'] for x in d['links'] if x['kind'] == 'parallel' and x['parallelGroupId'] == group['id'] and x['fromStepId'] == group['forkStepId']}
        if edges != set(branches):
            fail(key, '并行分组与连接不一致')
        typed(group['claimRefs'] + group['conditionRefs'], {'claim'}, key + '.parallel')
        if not group['claimRefs']:
            fail(key, '并行分组缺少依据')
        if group['joinStepId'] is None:
            required(element, f'details.parallelGroups.{i}.joinStepId')
        elif group['joinStepId'] not in steps or not all(reaches(b, group['joinStepId']) for b in branches):
            fail(key, '并行分支不能到达声明的汇合点')


def check_ownership(model, modules, claims, source_map, typed, fail, nonempty):
    own = model['codeOwnership']
    seen_ids, path_owner = set(), {}
    for bucket in ('owned', 'sharedInfra', 'entangledDrift'):
        for unit in own[bucket]:
            uid = unit['id']
            label = f'codeOwnership.{bucket}.{uid}'
            if not uid.strip() or uid in seen_ids:
                fail(label, '代码单元身份为空或重复')
            seen_ids.add(uid)
            nonempty(unit['paths'], label + '.paths')
            nonempty(unit['sourceRefs'], label + '.sourceRefs')
            for s in unit['sourceRefs']:
                if s not in source_map:
                    fail(label, '悬空来源 ' + s)
            for path in unit['paths']:
                if not path.strip() or path.startswith('/') or '..' in path.split('/'):
                    fail(label, '代码路径须为仓库内相对路径: ' + path)
                if path in path_owner and path_owner[path] != uid:
                    fail(label, f'同一代码单元 {path} 不能同时归入多个桶或模块；跨模块混杂须记为 entangledDrift')
                path_owner[path] = uid
            if bucket == 'owned':
                if unit['moduleId'] not in modules:
                    fail(label, '悬空模块 ' + unit['moduleId'])
            elif bucket == 'sharedInfra':
                nonempty(unit['name'], label + '.name')
                for dep in unit['reverseDependencies']:
                    if dep['moduleId'] not in modules:
                        fail(label, '反向依赖指向不存在的模块')
                    nonempty(dep['path'], label + '.reverseDependencies.path')
                    nonempty(dep['sourceRefs'], label + '.reverseDependencies.sourceRefs')
                    for s in dep['sourceRefs']:
                        if s not in source_map:
                            fail(label, '悬空来源 ' + s)
                    typed(dep['claimRefs'], {'claim'}, label)
            else:
                if len(set(unit['moduleIds'])) < 2:
                    fail(label, 'entangledDrift 必须关联至少两个业务模块')
                for mid in unit['moduleIds']:
                    if mid not in modules:
                        fail(label, '悬空模块 ' + mid)
                nonempty(unit['reason'], label + '.reason')
                typed(unit['claimRefs'], {'claim'}, label)
    return {u['id']: (bucket, u) for bucket in ('owned', 'sharedInfra', 'entangledDrift') for u in own[bucket]}


def check_state_machine(sm, modules, claims, units, question_ids, typed, refs, required, fail, nonempty, all_objects):
    key = ref(sm)
    nonempty(sm['name'], key + '.name')
    nonempty(sm['moduleIds'], key + '.moduleIds')
    refs(sm['moduleIds'], modules, key)
    typed(sm['claimRefs'], {'claim'}, key + '.claimRefs')
    nonempty(sm['claimRefs'], key + '.claimRefs')
    if sm['subjectRef'] is not None:
        typed([sm['subjectRef']], {'object', 'concept'}, key + '.subjectRef')
    if sm['kind'] == 'entity-lifecycle':
        required(sm, 'subjectRef')
    states = {s['id']: s for s in sm['states']}
    regions = {r['id']: r for r in sm['regions']}
    events = {e['id']: e for e in sm['events']}
    transitions = {t['id']: t for t in sm['transitions']}
    for label, values, indexed in [('states', sm['states'], states), ('regions', sm['regions'], regions),
                                   ('events', sm['events'], events), ('transitions', sm['transitions'], transitions),
                                   ('invariants', sm['invariants'], {i['id']: i for i in sm['invariants']})]:
        if len(values) != len(indexed) or any(not x['id'].strip() or '#' in x['id'] for x in values):
            fail(key, label + ' 局部身份为空或重复')
    for i, state in enumerate(sm['states']):
        path = f'{key}.states.{state["id"]}'
        nonempty(state['name'], path + '.name')
        typed(state['claimRefs'], {'claim'}, path)
        if state['kind'] != 'initial':
            required(sm, f'states.{i}.claimRefs')
        parent = state['parentStateId']
        if parent is not None and (parent not in states or states[parent]['kind'] != 'compound'):
            fail(path, '父状态必须是已声明的复合状态')
        if state['regionId'] is not None:
            region = regions.get(state['regionId'])
            if not region or region['parentStateId'] != parent:
                fail(path, '正交分区必须属于同一父复合状态')
    for region in sm['regions']:
        if region['parentStateId'] not in states or states[region['parentStateId']]['kind'] != 'compound':
            fail(f'{key}.regions.{region["id"]}', '分区必须挂在复合状态下')
        typed(region['claimRefs'], {'claim'}, key + '.regions')
    # 父链无环
    for sid in states:
        seen, node = set(), sid
        while node is not None and node in states:
            if node in seen:
                fail(key, '复合状态嵌套成环')
                break
            seen.add(node)
            node = states[node]['parentStateId']
    # 初始伪态：顶层恰一个；每个复合状态（或其每个分区）恰一个
    def initials(parent, region):
        return [s for s in sm['states'] if s['kind'] == 'initial' and s['parentStateId'] == parent and s['regionId'] == region]
    if len(initials(None, None)) != 1:
        fail(key, '顶层必须恰有一个初始伪态')
    for s in sm['states']:
        if s['kind'] == 'compound':
            own_regions = [r['id'] for r in sm['regions'] if r['parentStateId'] == s['id']]
            for region in own_regions or [None]:
                if len(initials(s['id'], region)) != 1:
                    fail(f'{key}.states.{s["id"]}', '复合状态（或其每个分区）必须恰有一个初始伪态')
    for event in sm['events']:
        nonempty(event['name'], f'{key}.events.{event["id"]}.name')
        typed(event['claimRefs'], {'claim'}, key + '.events')
    outgoing = {}
    for i, t in enumerate(sm['transitions']):
        path = f'{key}.transitions.{t["id"]}'
        src = states.get(t['fromStateId'])
        if src is None:
            fail(path, '起点状态不存在')
            continue
        outgoing.setdefault(t['fromStateId'], []).append(t)
        typed(t['guardRefs'], {'claim', 'rule'}, path + '.guardRefs')
        typed(t['effectRefs'] + t['claimRefs'], {'claim'}, path)
        if set(t['unknownRefs']) - question_ids:
            fail(path, '迁移未知引用不存在的问题')
        for unit in t['codeUnitRefs']:
            if unit not in units:
                fail(path, '代码单元引用不存在: ' + unit)
        if src['kind'] == 'terminal':
            fail(path, '终态不能有离开迁移')
        if src['kind'] == 'initial':
            if t['eventId'] is not None or t['kind'] != 'allowed' or t['toStateId'] is None:
                fail(path, '初始伪态只能有一条无事件的确定进入迁移')
        else:
            if t['eventId'] not in events:
                fail(path, '迁移必须由已声明事件触发')
            if not t['claimRefs']:
                fail(path, '迁移缺少支持断言')
        if t['toStateId'] is not None:
            target = states.get(t['toStateId'])
            if target is None:
                fail(path, '目标状态不存在')
            elif target['kind'] == 'initial':
                fail(path, '不能直接迁入初始伪态；请迁入其复合状态')
        if t['kind'] == 'forbidden':
            if t['toStateId'] is not None:
                fail(path, 'forbidden 禁止跃迁的目标必须为 null')
            if not t['claimRefs']:
                fail(path, 'forbidden 必须绑定拒绝规则或错误结果断言')
        elif t['toStateId'] is None:
            required(sm, f'transitions.{i}.toStateId')
        check_conformance(t['conformance'], t['claimRefs'], claims, typed, fail, path)
    for sid, s in states.items():
        if s['kind'] == 'initial' and len(outgoing.get(sid, [])) != 1:
            fail(f'{key}.states.{sid}', '初始伪态必须恰有一条进入迁移')
    seen_na = set()
    for item in sm['notApplicable']:
        path = f'{key}.notApplicable'
        if item['stateId'] not in states or item['eventId'] not in events:
            fail(path, '不适用声明指向不存在的状态或事件')
        if (item['stateId'], item['eventId']) in seen_na:
            fail(path, '重复的不适用声明')
        seen_na.add((item['stateId'], item['eventId']))
        typed(item['claimRefs'], {'claim'}, path)
        nonempty(item['claimRefs'], path + '.claimRefs')
        nonempty(item['reason'], path + '.reason')
    for inv in sm['invariants']:
        path = f'{key}.invariants.{inv["id"]}'
        if inv['targetStateId'] not in states:
            fail(path, '不变量目标状态不存在')
        typed(inv['claimRefs'], {'claim'}, path)
        typed(inv['requiredGuardRefs'], {'claim', 'rule'}, path)
        nonempty(inv['claimRefs'], path + '.claimRefs')
        if inv['kind'] == 'required-guard':
            nonempty(inv['requiredGuardRefs'], path + '.requiredGuardRefs')
        elif inv['requiredGuardRefs']:
            fail(path, 'unreachable-state 不使用必经守卫')


def checked(model, tasks=None):
    from model_common import ModelError
    errors = validate(model, tasks)
    if errors:
        raise ModelError('\n'.join(errors))
    return model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model')
    parser.add_argument('--tasks')
    args = parser.parse_args()
    try:
        with open(args.model, encoding='utf-8') as stream:
            model = json.load(stream)
        tasks = json.load(open(args.tasks, encoding='utf-8')) if args.tasks else None
        errors = validate(model, tasks)
    except (OSError, ValueError) as exc:
        errors = [str(exc)]
    print(json.dumps({'valid': not errors, 'errors': errors}, ensure_ascii=False, indent=2))
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
