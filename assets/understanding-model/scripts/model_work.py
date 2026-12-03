"""模块 2 的只读接入、任务恢复和 Agent 显式语义映射（单轨契约）。"""
import argparse
import copy
import json
from pathlib import Path
from model_common import (CONTRACT_VERSION, SEMANTIC_GROUPS, ModelError, digest, now, ref, current, filename,
                          records, qualify, work_validator, affected)
from validate_model import DIMENSIONS, SMELL_KINDS, checked
from model_authoring import smell_review, rationale

CONTRIBUTION_KEYS = set(SEMANTIC_GROUPS) | {'codeOwnership'}
BUCKETS = ('owned', 'sharedInfra', 'entangledDrift')


def input_record(path, expected_digest=None):
    path = Path(path)
    if path.is_symlink():
        raise ModelError('输入快照不能是符号链接')
    raw = path.read_bytes()
    sha = digest(raw)
    if expected_digest is not None and sha != expected_digest:
        raise ModelError('输入摘要不匹配')
    work = json.loads(raw)
    errors = work_validator()(work)
    if errors:
        raise ModelError('无效上游工作记录: ' + '\n'.join(errors))
    return dict(id='input-' + sha[:24], recordId=work['recordId'], snapshotVersion=work['snapshotVersion'],
                digest=sha, locator=str(path.absolute()), content=raw.decode('utf-8')), work


def empty_coverage():
    return {d: dict(status='not-analyzed', reason='尚未按此维度整理理解', refs=[]) for d in DIMENSIONS}


def empty_smell_review():
    return {k: smell_review() for k in SMELL_KINDS}


def start(path, model_id, expected_digest=None):
    inp, work = input_record(path, expected_digest)
    model = dict(contractVersion=CONTRACT_VERSION, modelId=model_id, revision=1, previousRevision=None,
                 savedAt=now(), synthetic=work['synthetic'], project=copy.deepcopy(work['project']),
                 scope=work['handoff']['scope'], inputs=[], partition={}, modules=[], claims=[], elements=[],
                 relations=[], stateMachines=[], architectureSmells=[],
                 codeOwnership=dict(owned=[], sharedInfra=[], entangledDrift=[]),
                 questions=[], impacts=[], revisions=[], reanchors=[], comparisons=[], semanticReviews=[],
                 limitations=['仅沿显式引用检查影响；未重验原仓库。'],
                 checks={k: dict(status='not-run', source='', reason='尚未执行该层验证')
                         for k in ('mechanical', 'semantic', 'source', 'owner', 'continuation')})
    tasks = dict(contractVersion='1.0', modelId=model_id, revision=1, partitionRef='', tasks=[])
    return _receive(model, tasks, inp, work)


def receive(model, tasks, path, expected_digest=None):
    checked(model, tasks)
    inp, work = input_record(path, expected_digest)
    return _receive(model, tasks, inp, work)


def _receive(model, tasks, inp, work):
    m, t = copy.deepcopy(model), copy.deepcopy(tasks)
    if any(i['digest'] == inp['digest'] for i in m['inputs']):
        return m, t
    if work['project']['id'] != m['project']['id']:
        raise ModelError('项目身份不相容')
    for old in m['inputs']:
        if old['recordId'] == inp['recordId']:
            if old['snapshotVersion'] == inp['snapshotVersion']:
                raise ModelError('同标识同版本不同摘要；请显式选择输入建立独立模型，不能混合')
            if old['snapshotVersion'] > inp['snapshotVersion']:
                raise ModelError('不能用旧工作快照回退当前划分')
    old_partition = copy.deepcopy(m['partition'])
    old_modules = {x['id']: x for x in current(m['modules'])}
    old_works = records(m)
    m['inputs'].append(inp)
    m['synthetic'] |= work['synthetic']
    m['partition'] = dict(id='partition-' + filename(m['modelId']),
                          version=old_partition.get('version', 0) + 1, inputId=inp['id'],
                          scope=work['handoff']['scope'],
                          moduleIds=[x['id'] for x in work['modules'] if x['status'] == 'agreed'],
                          candidateIds=[x['id'] for x in work['modules'] if x['status'] == 'candidate'],
                          retiredIds=[x['id'] for x in work['modules'] if x['status'] == 'retired'],
                          status='agreed' if any(x['status'] == 'agreed' for x in work['modules']) and
                          not any(x['status'] == 'candidate' for x in work['modules']) else 'pending')
    changed, unchanged = [], []
    for module in work['modules']:
        previous = old_modules.get(module['id'])
        fields = {k: module[k] for k in ('id', 'name', 'status', 'purpose', 'boundary')}
        if previous and all(previous[k] == value for k, value in fields.items()):
            unchanged.append(ref(previous))
            continue
        obj = dict(fields, version=previous['version'] + 1 if previous else 1, inputId=inp['id'],
                   sourceRefs=[f'{inp["id"]}#{s}' for s in module['sourceRefs']],
                   coreRefs=copy.deepcopy(previous['coreRefs']) if previous else [],
                   coverage=copy.deepcopy(previous['coverage']) if previous else empty_coverage(),
                   smellReview=copy.deepcopy(previous['smellReview']) if previous else empty_smell_review(),
                   aliases=copy.deepcopy(previous['aliases']) if previous else [], gaps=[])
        m['modules'].append(obj)
        if previous:
            changed.append(ref(previous))
            m['revisions'].append(dict(id='revision-' + filename(ref(obj)), beforeRef=ref(previous),
                                       afterRef=ref(obj), reason='模块 2 划分/名称变更'))
            m['impacts'].append(dict(id='impact-' + filename(ref(obj)), refs=affected(m, [ref(previous)]),
                                     reason='上游模块名称、职责或状态变化，须复核相应表达', status='review', resolutionRefs=[]))
    if set(old_modules) - {x['id'] for x in work['modules']}:
        raise ModelError('上游丢失模块历史；拆合应保留 retired 模块')
    # 比较已绑定条目的内容及状态。新快照未改变的条目可以继续引用旧输入。
    fresh_entries = {e['id']: e for e in current(work['entries'])}
    for claim in current(m['claims']):
        stale = compared = False
        for basis in claim['basis']:
            old = old_works.get(basis['inputId'])
            if not old or old['recordId'] != work['recordId']:
                continue
            previous = next(e for e in old['entries'] if ref(e) == basis['entryRef'])
            compared = True
            if fresh_entries.get(previous['id']) != previous:
                stale = True
        if compared:
            (changed if stale else unchanged).append(ref(claim))
    if changed:
        m['impacts'].append(dict(id='impact-input-' + inp['id'], refs=affected(m, changed),
                                 reason='显式输入比较发现变化，旧确认不能代表新语义', status='review', resolutionRefs=[]))
    if old_partition:
        m['comparisons'].append(dict(inputId=inp['id'], changedRefs=sorted(set(changed)),
                                     unchangedRefs=sorted(set(unchanged) - set(changed)),
                                     reason='只比较已引用条目与模块字段，不等同源码重验'))
    for q in work['questions']:
        qid = 'question-' + filename(work['recordId'] + '#' + q['id'])
        previous = next((item for item in m['questions'] if item['id'] == qid), None)
        obj = dict(id=qid, moduleIds=list(q['moduleIds']), refs=previous['refs'] if previous else [],
                   question=q['question'], reason=q['reason'], impact=q['impact'], route=q['route'],
                   status=q['status'], next=q['next'], origin=dict(inputId=inp['id'], questionId=q['id']))
        if previous:
            m['questions'][m['questions'].index(previous)] = obj
        else:
            m['questions'].append(obj)
    p = m['partition']
    active = set(p['moduleIds'])
    for task in t['tasks']:
        if task['moduleId'] not in active:
            task['status'] = 'retired'
            task['next'] = '保留历史；按新划分任务接续'
        else:
            task['partitionRef'] = ref(p)
            if inp['id'] not in task['inputRefs']:
                task['inputRefs'].append(inp['id'])
            if set(task['modelRefs']) & set(affected(m, changed)):
                task['status'] = 'in-progress'
                task['next'] = '复核上游变化及有关语义'
    for mid in p['moduleIds']:
        if not any(x['moduleId'] == mid and x['status'] != 'retired' for x in t['tasks']):
            from_ids = {x for mapping in work['moduleMappings'] if mid in mapping['toIds'] for x in mapping['fromIds'] if x != mid}
            t['tasks'].append(dict(id='task-' + filename(mid), moduleId=mid, partitionRef=ref(p), inputRefs=[inp['id']],
                                   scope=work['handoff']['scope'], status='pending', modelRefs=[], questionRefs=[],
                                   dependencyRefs=[], next='按九类语义维度整理现有依据与缺口，并逐类排查四类架构病灶',
                                   previousTaskIds=[x['id'] for x in t['tasks'] if x['moduleId'] in from_ids]))
    for task in t['tasks']:
        task['questionRefs'] = [q['id'] for q in m['questions'] if task['moduleId'] in q['moduleIds']]
    t['partitionRef'] = ref(p)
    checked(m, t)
    return m, t


def claim_from_entry(model, input_id, entry_ref, claim_id, *, kind='reported'):
    work = records(model)[input_id]
    entry = next((e for e in work['entries'] if ref(e) == entry_ref), None)
    if entry is None:
        raise ModelError('条目依据不可定位')
    claim = dict(id=claim_id, version=1,
                 moduleIds=list(dict.fromkeys(m for m in [entry['moduleId']] + entry['relatedModuleIds'] if m)),
                 statement=entry['statement'], scope=entry['scope'], kind=kind, reason='',
                 basis=[dict(inputId=input_id, entryRef=entry_ref)],
                 sourceRefs=[f'{input_id}#{s}' for s in entry['sourceRefs']],
                 **{k: qualify(entry[k], input_id) for k in ('implementation', 'usage', 'planning', 'review')},
                 validity=copy.deepcopy(entry['validity']), freezeRefs=[f'{input_id}#{f}' for f in entry['freezeRefs']],
                 dependsOn=[], gaps=[])
    subjects = [ref(m) for m in current(model['modules']) if m['id'] in claim['moduleIds']]
    claim['context'] = dict(subjectRefs=subjects, scenarioRefs=[], conditionRefs=[], exceptionRefs=[],
                            applicability=entry['scope'])
    return claim


def _rewrite(remap):
    def rewrite(value, key=''):
        if isinstance(value, dict):
            return {k: rewrite(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [rewrite(v, key) for v in value]
        if isinstance(value, str) and (key.endswith('Ref') or key.endswith('Refs') or key == 'dependsOn'):
            base, sep, local = value.partition('#')
            return remap.get(base, base) + sep + local if base in remap else remap.get(value, value)
        return value
    return rewrite


def _merge_ownership(m, additions, allowed_modules, conflicts):
    """代码归属只按身份追加；同一身份内容不同说明需要重锚定或负责人对齐，不静默覆盖。"""
    if set(additions) - set(BUCKETS):
        raise ModelError('代码归属只有 owned / sharedInfra / entangledDrift 三桶')
    for bucket in BUCKETS:
        for unit in additions.get(bucket, []):
            mids = {unit['moduleId']} if bucket == 'owned' else set(unit.get('moduleIds', [])) or \
                {d['moduleId'] for d in unit.get('reverseDependencies', [])}
            if bucket != 'sharedInfra' and not mids & allowed_modules:
                raise ModelError('代码归属超出任务模块；纠缠代码应明确参与模块')
            old = next((u for b in BUCKETS for u in m['codeOwnership'][b] if u['id'] == unit['id']), None)
            if old is None:
                m['codeOwnership'][bucket].append(copy.deepcopy(unit))
            elif old != unit:
                conflicts.append(unit['id'])


def _apply(m, candidates, module_ids, allowed, *, draft=False):
    remap, questions = {}, []
    candidate_ids = set(m['partition']['candidateIds'])
    for group in SEMANTIC_GROUPS:
        for obj in candidates.get(group, []):
            mids = obj.get('moduleIds', [])
            if not mids or not set(mids) <= allowed or not (set(mids) & module_ids):
                raise ModelError('贡献超出任务模块；共享对象应明确参与模块' if not draft else
                                 '草案承接只能关联当前已确定或候选模块，不能仅挂退役或未知模块')
            if draft and group == 'claims' and (set(mids) & candidate_ids):
                if obj['review']['status'] == 'confirmed' or obj['freezeRefs']:
                    raise ModelError('涉及候选模块的草案断言不能标记 confirmed 或携带冻结引用')
            old = next((x for x in m[group] if ref(x) == ref(obj)), None)
            if old and old != obj:
                old_ref = ref(obj)
                obj['id'] += '-alternative-' + digest(obj)[:12]
                obj['version'] = 1
                if group == 'claims':
                    obj['review'] = dict(status='proposed', sourceRefs=[])
                    obj['freezeRefs'] = []
                remap[old_ref] = ref(obj)
                qid = 'conflict-' + filename(ref(obj))
                m['questions'].append(dict(id=qid, moduleIds=list(mids), refs=[old_ref, ref(obj)],
                                           question='同一语义对象出现不同候选，哪一解释适用？',
                                           reason='贡献与既有内容不一致', impact='相关关系不能按已对齐表达',
                                           route='both', status='open',
                                           next='向模块 2 提交双方来源和含义，保留候选', origin=None))
                questions.append((qid, mids))
    rewrite, added = _rewrite(remap), []
    for group in SEMANTIC_GROUPS:
        for obj in candidates.get(group, []):
            obj = rewrite(obj)
            if not any(ref(x) == ref(obj) for x in m[group]):
                m[group].append(obj)
            added.append(obj)
    return added, questions


def contribute(model, tasks, task_id, contribution, expected_digest):
    checked(model, tasks)
    if digest(model) != expected_digest:
        raise ModelError('贡献基准版本冲突；原候选仍由调用者保留')
    m, t = copy.deepcopy(model), copy.deepcopy(tasks)
    task = next((x for x in t['tasks'] if x['id'] == task_id and x['status'] != 'retired'), None)
    if not task:
        raise ModelError('当前任务不存在')
    if set(contribution) - CONTRIBUTION_KEYS:
        raise ModelError('贡献不能修改划分或覆盖工作记录')
    candidates = copy.deepcopy(contribution)
    p = m['partition']
    added, questions = _apply(m, candidates, {task['moduleId']}, set(p['moduleIds']) | set(p['candidateIds']))
    conflicts = []
    _merge_ownership(m, candidates.get('codeOwnership', {}), {task['moduleId']}, conflicts)
    for uid in conflicts:
        qid = 'conflict-ownership-' + filename(uid + digest(candidates))
        m['questions'].append(dict(id=qid, moduleIds=[task['moduleId']], refs=[], question=f'代码单元 {uid} 的归属出现不同候选，哪一桶适用？',
                                   reason='贡献与既有代码归属不一致', impact='边界诊断与施工范围不能按已对齐表达',
                                   route='both', status='open', next='重查代码证据；纯搬迁请走证据重锚定', origin=None))
        questions.append((qid, [task['moduleId']]))
    for qid, _ in questions:
        task['questionRefs'].append(qid)
        task['status'] = 'blocked'
    for obj in added:
        if ref(obj) not in task['modelRefs']:
            task['modelRefs'].append(ref(obj))
    if task['status'] != 'blocked':
        task['status'] = 'in-progress'
    task['next'] = '复核新贡献的语义、覆盖、状态机缺口与病灶排查'
    checked(m, t)
    return m, t


RATIONALE_KINDS = ('solution', 'design')
RATIONALE_LABELS = {'solution': '方案', 'design': '设计'}
INFERRED_REASON = 'AI 依据已调查的实现结构推演，尚待负责人确认'


def _rationale_claim_kind(work, entry):
    kinds = {s['kind'] for s in work['sources'] if s['id'] in entry['sourceRefs']}
    if 'interpretation' in kinds:
        return 'inferred'
    if 'investigation' in kinds:
        return 'observed'
    return 'reported'


def rationale_contribution(model):
    """从当前划分所据的模块 2 记录派生设计脉络（纯函数）。

    - 推演条目（interpretation 来源）→ `inferred` 断言，保持 `proposed`；文档线索（investigation 来源）→ `observed` 断言。
    - 同组条目被未决问题同时引用即为文档与代码冲突：有实现值的一方为采信陈述，另一方登记为冲突。
    - 有效性已为 `stale` 的条目登记为过期隔离；没有任何采信陈述的组不生成元素（投影为缺失）。
    """
    p = model['partition']
    input_id = p['inputId']
    work = records(model)[input_id]
    allowed, candidates = set(p['moduleIds']) | set(p['candidateIds']), set(p['candidateIds'])
    names = {x['id']: x['name'] for x in work['modules']}
    groups = {}
    for entry in current(work['entries']):
        if entry['kind'] not in RATIONALE_KINDS:
            continue
        if entry['moduleId'] is None:
            mids = [x for x in entry['relatedModuleIds'] if x in allowed]
            key = ('project', None, entry['kind'])
        else:
            mids = [entry['moduleId']] if entry['moduleId'] in allowed else []
            key = ('module', entry['moduleId'], entry['kind'])
        if mids:
            groups.setdefault(key, dict(moduleIds=set(), entries=[]))
            groups[key]['moduleIds'].update(mids)
            groups[key]['entries'].append(entry)
    pending = [{r.split('@', 1)[0] for r in q['entryRefs']} for q in work['questions'] if q['status'] != 'resolved']
    claims, elements = [], []
    for (scope, mid, layer), group in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1] or '', kv[0][2])):
        ids = {e['id'] for e in group['entries']}
        disputed = set().union(*[q & ids for q in pending if len(q & ids) >= 2]) if pending else set()
        by_id = {}
        for entry in group['entries']:
            kind = _rationale_claim_kind(work, entry)
            claim = claim_from_entry(model, input_id, ref(entry), 'rc-' + entry['id'], kind=kind)
            if kind == 'inferred':
                claim['reason'] = INFERRED_REASON
            if set(claim['moduleIds']) & candidates and (claim['review']['status'] == 'confirmed' or claim['freezeRefs']):
                claim['review'], claim['freezeRefs'] = dict(status='proposed', sourceRefs=[]), []
            claims.append(claim)
            by_id[entry['id']] = (entry, ref(claim))
        stale = [c for e, c in by_id.values() if e['validity']['status'] == 'stale']
        live = [(e, c) for e, c in by_id.values() if e['validity']['status'] != 'stale']
        contested = [(e, c) for e, c in live if e['id'] in disputed]
        code_side = [x for x in contested if x[0]['implementation']['value'] is not None] or contested[:1]
        conflict = [c for e, c in contested if (e, c) not in code_side]
        adopted = [c for e, c in live if e['id'] not in disputed] + [c for _, c in code_side]
        if not adopted:
            continue
        owner = '项目' if scope == 'project' else names.get(mid, mid)
        eid = f'rationale-project-{layer}' if scope == 'project' else f'rationale-{mid}-{layer}'
        elements.append(rationale(eid, scope, layer, f'{owner}·{RATIONALE_LABELS[layer]}', sorted(group['moduleIds']),
                                  adopted, conflict_refs=conflict, stale_refs=stale))
    return dict(claims=claims, elements=elements)


def _merge_rationale(m, derived, *, skip_element_ids=()):
    """按身份追加派生脉络；同身份内容变化时追加新版本并记录修订，旧版本保留不覆盖。"""
    remap, added = {}, []

    def merge(group, obj):
        heads = {x['id']: x for x in current(m[group])}
        old = heads.get(obj['id'])
        if old is not None:
            same = {k: v for k, v in old.items() if k != 'version'} == {k: v for k, v in obj.items() if k != 'version'}
            if same:
                remap[ref(obj)] = ref(old)
                return
            obj['version'] = old['version'] + 1
            m['revisions'].append(dict(id='revision-' + filename(ref(obj)), beforeRef=ref(old), afterRef=ref(obj),
                                       reason='模块 2 设计脉络条目或校对状态变化'))
        m[group].append(obj)
        added.append(obj)

    for claim in derived['claims']:
        original = ref(claim)
        merge('claims', copy.deepcopy(claim))
        latest = next(x for x in current(m['claims']) if x['id'] == claim['id'])
        remap[original] = ref(latest)
    for obj in derived['elements']:
        if obj['id'] in skip_element_ids:
            continue
        obj = copy.deepcopy(obj)
        obj['claimRefs'] = [remap.get(r, r) for r in obj['claimRefs']]
        obj['definitionRefs'] = [remap.get(r, r) for r in obj['definitionRefs']]
        for field in ('conflictClaimRefs', 'staleClaimRefs'):
            obj['details'][field] = [remap.get(r, r) for r in obj['details'][field]]
        merge('elements', obj)
    return added


def handoff_draft(model, tasks, contribution, expected_digest, *, derive_rationale=True):
    """在候选或混合划分下承接上游模块说明、跨模块交接与项目阶段草案，不为候选模块创建子任务。

    默认同时把模块 2 的 solution / design 条目、未决冲突问题与过期来源转换为 `rationale` 元素及其断言；
    调用者在本次贡献中显式提供的同标识脉络元素优先，不被派生结果覆盖。
    """
    checked(model, tasks)
    if digest(model) != expected_digest:
        raise ModelError('承接基准版本冲突；原候选仍由调用者保留')
    if set(contribution) - set(SEMANTIC_GROUPS):
        raise ModelError('草案承接不能修改划分、创建子任务或覆盖工作记录')
    m, t = copy.deepcopy(model), copy.deepcopy(tasks)
    p = m['partition']
    allowed = set(p['moduleIds']) | set(p['candidateIds'])
    active_tasks = {x['moduleId']: x for x in t['tasks'] if x['status'] != 'retired'}
    added, questions = _apply(m, copy.deepcopy(contribution), allowed, allowed, draft=True)
    if derive_rationale:
        explicit = {obj['id'] for obj in contribution.get('elements', []) if obj.get('kind') == 'rationale'}
        added += _merge_rationale(m, rationale_contribution(m), skip_element_ids=explicit)
    for qid, mids in questions:
        for mid in mids:
            if mid in active_tasks and qid not in active_tasks[mid]['questionRefs']:
                active_tasks[mid]['questionRefs'].append(qid)
    for obj in added:
        for mid in obj['moduleIds']:
            if mid in active_tasks and ref(obj) not in active_tasks[mid]['modelRefs']:
                active_tasks[mid]['modelRefs'].append(ref(obj))
    checked(m, t)
    return m, t


def feedback(model, question_ids):
    checked(model)
    questions = {q['id']: q for q in model['questions']}
    if set(question_ids) - questions.keys():
        raise ModelError('反馈问题不存在')
    return dict(contractVersion='1.0', modelId=model['modelId'], revision=model['revision'], digest=digest(model),
                destination='module-2', questions=[copy.deepcopy(questions[q]) for q in question_ids],
                next='模块 2 追加问题与回答；证据问题沿原模块 1 契约补查，不扩大授权范围')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input')
    parser.add_argument('--model-id', required=True)
    parser.add_argument('--root', required=True, help='显式授权的输出根')
    parser.add_argument('--output', required=True, help='新的模型存储目录')
    args = parser.parse_args()
    model, tasks = start(args.input, args.model_id)
    from model_store import save
    model, tasks = save(args.root, args.output, model, tasks, 0)
    print(json.dumps({'directory': args.output, 'revision': model['revision'], 'tasks': len(tasks['tasks'])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
