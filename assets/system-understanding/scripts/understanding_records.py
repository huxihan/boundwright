"""模块 2 的显式记录操作；纯内存副本，调用者须 save 后才能宣称已保存。"""
import copy
import uuid
from understanding_store import checked, current_entries, now, StoreError
from validate_understanding import entry_key


def ident(prefix): return prefix+'-'+uuid.uuid4().hex[:12]
def find(record,collection,key):
    for obj in record[collection]:
        if (entry_key(obj) if collection=='entries' else obj['id'])==key: return obj
    raise StoreError(f'{collection}: 找不到 {key}')


def add_source(record,source):
    b=copy.deepcopy(record)
    if any(s['id']==source['id'] for s in b['sources']): raise StoreError('来源 id 已存在')
    b['sources'].append(copy.deepcopy(source));b['synthetic'] |= source['synthetic']
    return checked(b)


def affected(record,entry_refs):
    """只传播显式依赖；未知连接由 Agent 记录限制。"""
    result=set(entry_refs)
    while True:
        previous=set(result)
        for e in current_entries(record):
            if set(e['relatedEntryRefs']) & result: result.add(entry_key(e))
        if result==previous: return sorted(result)


def mark_impact(record,entry_refs,source_refs,reason):
    b=copy.deepcopy(record)
    b['impacts'].append(dict(id=ident('impact'),entryRefs=affected(b,entry_refs),sourceRefs=list(source_refs),
        reason=reason,status='review',resolutionSourceRefs=[]))
    return checked(b)


def revise(record,key,changes,source_refs,reason):
    b=copy.deepcopy(record);old=find(b,'entries',key)
    if any(e['id']==old['id'] and e['version']>old['version'] for e in b['entries']): raise StoreError('只能从当前条目版本修订')
    forbidden=set(changes)&set(['id','version','freezeRefs'])
    if forbidden: raise StoreError('修订不能覆盖身份、版本或继承冻结')
    new=copy.deepcopy(old);new.update(copy.deepcopy(changes));new['version']+=1
    new['freezeRefs']=[];new['sourceRefs']=list(source_refs)
    new['review']=copy.deepcopy(changes.get('review',dict(status='proposed',sourceRefs=[])))
    b['entries'].append(new)
    impacted=affected(b,[key])+[entry_key(new)]
    impact=dict(id=ident('impact'),entryRefs=sorted(set(impacted)),sourceRefs=list(source_refs),reason=reason,status='review',resolutionSourceRefs=[])
    b['impacts'].append(impact)
    b['revisions'].append(dict(id=ident('revision'),beforeRefs=[key],afterRefs=[entry_key(new)],sourceRefs=list(source_refs),reason=reason,impactRefs=[impact['id']]))
    return checked(b)


def confirm(record,entry_refs,source_ref):
    b=copy.deepcopy(record);source=find(b,'sources',source_ref)
    if source['kind']!='owner' or source['intent'] not in ['confirm','freeze']: raise StoreError('认可需要负责人确认来源')
    for ref in entry_refs:
        e=find(b,'entries',ref);e['review']['status']='confirmed'
        e['review']['sourceRefs']=list(dict.fromkeys(e['review']['sourceRefs']+[source_ref]))
    return checked(b)


def freeze(record,entry_refs,confirmation_ref,scope,limitations):
    b=confirm(record,entry_refs,confirmation_ref);source=find(b,'sources',confirmation_ref)
    if source['intent']!='freeze': raise StoreError('普通认可不构成冻结意图')
    if not entry_refs: raise StoreError('必须明确冻结范围及版本')
    f=dict(id=ident('freeze'),entryRefs=list(entry_refs),confirmationRef=confirmation_ref,date=source['date'],scope=scope,
           limitations=list(limitations),sourceRefs=list(dict.fromkeys([confirmation_ref]+[r for ref in entry_refs for r in find(b,'entries',ref)['sourceRefs']])))
    b['freezes'].append(f)
    for ref in entry_refs: find(b,'entries',ref)['freezeRefs'].append(f['id'])
    return checked(b)


def rename_module(record,module_id,new_name,source_refs,reason):
    b=copy.deepcopy(record);module=find(b,'modules',module_id);old=module['name'];module['name']=new_name
    b['moduleMappings'].append(dict(id=ident('mapping'),kind='rename',fromIds=[module_id],toIds=[module_id],entryRefs=[],
        questionIds=[q['id'] for q in b['questions'] if module_id in q['moduleIds']],sourceRefs=list(source_refs),reason=reason,date=now(),previousNames=[old]))
    return checked(b)


def restructure(record,kind,from_ids,new_modules,assignments,source_refs,reason):
    """assignments: 当前条目 key -> 新 moduleId，须覆盖所有被退役模块的当前条目。"""
    if kind not in ['split','merge']: raise StoreError('仅支持 split/merge')
    if kind=='split' and (len(from_ids)!=1 or len(new_modules)<2): raise StoreError('拆分需要一个旧模块及至少两个新模块')
    if kind=='merge' and (len(from_ids)<2 or len(new_modules)!=1): raise StoreError('合并需要至少两个旧模块及一个新模块')
    b=copy.deepcopy(record);old_ids={m['id'] for m in b['modules']};to_ids=[m['id'] for m in new_modules]
    if old_ids & set(to_ids) or len(set(to_ids))!=len(to_ids): raise StoreError('拆合必须分配新的模块身份')
    targets=[e for e in current_entries(b) if e['moduleId'] in from_ids]
    if set(assignments)!={entry_key(e) for e in targets} or any(v not in to_ids for v in assignments.values()): raise StoreError('必须明确所有当前条目的新归属')
    for module_id in from_ids:
        module=find(b,'modules',module_id)
        if module['status']=='retired': raise StoreError('不能重复拆合退役模块')
        module['status']='retired'
    b['modules'].extend(copy.deepcopy(new_modules))
    # 先保留有效过渡记录，再对每个条目建立修订。
    for e in targets: b=revise(b,entry_key(e),dict(moduleId=assignments[entry_key(e)]),source_refs,reason)
    question_ids=[]
    for q in b['questions']:
        if set(q['moduleIds']) & set(from_ids):
            question_ids.append(q['id']);q['moduleIds']=list(dict.fromkeys(q['moduleIds']+to_ids))
    b['session']['activeModuleIds']=list(dict.fromkeys([m for m in b['session']['activeModuleIds'] if m not in from_ids]+to_ids))
    b['moduleMappings'].append(dict(id=ident('mapping'),kind=kind,fromIds=list(from_ids),toIds=to_ids,
        entryRefs=[entry_key(e) for e in targets],questionIds=question_ids,sourceRefs=list(source_refs),reason=reason,date=now(),previousNames=[]))
    return checked(b)


def answer_question(record,question_id,answer,status,source_refs,reason,next_step):
    b=copy.deepcopy(record);q=find(b,'questions',question_id)
    q.update(answer=copy.deepcopy(answer),status=status,resolutionSourceRefs=list(source_refs),statusReason=reason,next=next_step)
    return checked(b)
