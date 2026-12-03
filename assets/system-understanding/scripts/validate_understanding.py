#!/usr/bin/env python3
"""只读检查模块 2 工作 JSON；不打开记录中的任何路径。"""
import argparse
import json
import re
from datetime import datetime


def enum(*values): return ('enum', values)
def array(spec): return ('array', spec)
S = str
L = array(S)
V = dict(status=enum('current', 'not-revalidated', 'stale', 'unknown'), reason=S)
U = dict(value=object, reason=S, sourceRefs=L, scope=S, date=S)
CHECK = dict(status=enum('passed', 'failed', 'not-run'), source=S, date=S, reason=S)
QUESTION = dict(requestId=S, question=S, desiredObservation=S, priority=enum('high','normal','low'),
                itemRefs=L, gapRefs=L, candidates=array(dict(rootId=S, path=S)))
RESPONSE = dict(requestId=S, status=enum('processed','partial','unprocessed'), observationRefs=L, reason=S)
SCHEMA = dict(contractVersion=S, recordId=S, snapshotVersion=int, previousVersion=object,
    savedAt=S, synthetic=bool, project=dict(id=S, name=S, goal=U),
    session=dict(goal=S, scope=S, activeModuleIds=L, round=int),
    inputs=array(dict(id=S, identity=dict(contractVersion=S, seriesId=S, round=int, bundleId=S, digest=S),
        locator=S, access=enum('accessible','inaccessible'), validity=V, goal=S, scope={k:L for k in ['declared','peripheral','excluded','focus','actual']},
        result=object, seriesResult=object, limitations=L,
        objects=array(dict(id=S, kind=S, validity=V)), reason=S)),
    sources=array(dict(id=S, kind=enum('investigation','owner','interpretation'), actor=S, date=S,
        scope=S, statement=S, representation=enum('original','summary'), synthetic=bool,
        intent=enum('report','confirm','freeze'), validity=V, inputRef=object, sourceRefs=L)),
    modules=array(dict(id=S, name=S, purpose=S, boundary=S, basis=S,
        status=enum('candidate','agreed','retired'), sourceRefs=L, codeMapping=L, relatedModuleIds=L)),
    entries=array(dict(id=S, version=int, moduleId=object,
        kind=enum('purpose','capability','object','rule','scenario','connection','technology','plan','solution','design'),
        statement=S, scope=S, sourceRefs=L, implementation=U, usage=U, planning=U,
        review=dict(status=enum('proposed','confirmed','disputed'), sourceRefs=L), validity=V,
        freezeRefs=L, relatedEntryRefs=L, relatedModuleIds=L)),
    questions=array(dict(id=S, question=S, reason=S, impact=S, neededFrom=S, scope=S, next=S,
        route=enum('evidence','owner','both'), moduleIds=L, entryRefs=L, sourceRefs=L,
        relatedQuestionIds=L, answer=U, status=enum('open','resolved','deferred'), statusReason=S,
        resolutionSourceRefs=L)),
    decisions=array(dict(id=S, statement=S, reason=S, scope=S, date=S, questionIds=L, entryRefs=L, sourceRefs=L)),
    freezes=array(dict(id=S, entryRefs=L, confirmationRef=S, date=S, scope=S, limitations=L, sourceRefs=L)),
    revisions=array(dict(id=S, beforeRefs=L, afterRefs=L, sourceRefs=L, reason=S, impactRefs=L)),
    impacts=array(dict(id=S, entryRefs=L, sourceRefs=L, reason=S, status=enum('review','resolved'), resolutionSourceRefs=L)),
    moduleMappings=array(dict(id=S, kind=enum('rename','split','merge'), fromIds=L, toIds=L,
        entryRefs=L, questionIds=L, sourceRefs=L, reason=S, date=S, previousNames=L)),
    followups=array(dict(id=S, questionId=S, inputId=S, request=QUESTION, responseInputId=object, response=object)),
    handoff=dict(scope=S, next=L, limitations=L), checks={k:CHECK for k in ['mechanical','host','independent']})


PROJECT_LEVEL_KINDS = ('solution', 'design')


def entry_key(entry): return f"{entry['id']}@{entry['version']}"


def validate(record):
    errors = []
    def fail(path, reason): errors.append(f'{path}: {reason}')
    def shape(value, schema, path):
        if isinstance(schema, dict):
            if not isinstance(value, dict): fail(path, '应为对象'); return
            for k, s in schema.items():
                if k not in value: fail(path+'.'+k, '缺少必填字段')
                else: shape(value[k], s, path+'.'+k)
        elif isinstance(schema, tuple):
            if schema[0]=='enum':
                if type(value) is not str or value not in schema[1]: fail(path, '非法状态或枚举')
            elif not isinstance(value, list): fail(path, '应为数组')
            else:
                for i, v in enumerate(value): shape(v, schema[1], f'{path}[{i}]')
        elif schema is not object and type(value) is not schema: fail(path, '字段类型错误')
    shape(record, SCHEMA, 'work')
    if errors: return errors
    b = record
    if b['contractVersion']!='1.0': fail('contractVersion','不支持的契约版本')
    for k in ['snapshotVersion']:
        if b[k]<1: fail(k,'必须为正整数')
    pv=b['previousVersion']
    if pv is not None and (type(pv) is not int or not 0<pv<b['snapshotVersion']): fail('previousVersion','非法前版')
    if b['session']['round']<1: fail('session.round','必须为正整数')
    def nonempty(v,p):
        if not v or (isinstance(v,str) and not v.strip()): fail(p,'不能为空')
    def stamp(v,p):
        try:
            if datetime.fromisoformat(v.replace('Z','+00:00')).tzinfo is None: raise ValueError()
        except (ValueError, TypeError): fail(p,'需要带时区时间')
    stamp(b['savedAt'],'savedAt')
    domains={}
    global_ids=set()
    for name in ['inputs','sources','modules','questions','decisions','freezes','revisions','impacts','moduleMappings','followups']:
        domains[name]={}
        for obj in b[name]:
            ident=obj['id']; nonempty(ident,name+'.id')
            if ident in global_ids: fail(ident,'重复标识')
            global_ids.add(ident); domains[name][ident]=obj
    entries={}
    for e in b['entries']:
        key=entry_key(e)
        if e['moduleId'] is None:
            # 仅项目级设计脉络（方案 / 设计）允许不归属单一模块，但必须列出涉及模块。
            if e['kind'] not in PROJECT_LEVEL_KINDS: fail(key+'.moduleId','仅方案或设计条目可为项目级（moduleId 为 null）')
            elif not e['relatedModuleIds']: fail(key+'.relatedModuleIds','项目级脉络条目必须列出涉及模块')
        elif type(e['moduleId']) is not str: fail(key+'.moduleId','字段类型错误')
        if not re.fullmatch(r'[A-Za-z0-9_-]+',e['id']) or e['version']<1: fail(key,'非法条目标识或版本')
        if e['id'] in global_ids or key in entries: fail(key,'重复标识或条目版本')
        entries[key]=e
    domains['entries']=entries
    for ident in {e['id'] for e in b['entries']}:
        versions=sorted(e['version'] for e in b['entries'] if e['id']==ident)
        if versions!=list(range(1,len(versions)+1)): fail(ident,'条目版本缺失')
    fields={'sourceRefs':'sources','resolutionSourceRefs':'sources','moduleId':'modules','moduleIds':'modules',
        'activeModuleIds':'modules','relatedModuleIds':'modules','fromIds':'modules','toIds':'modules',
        'entryRefs':'entries','relatedEntryRefs':'entries','beforeRefs':'entries','afterRefs':'entries',
        'freezeRefs':'freezes','confirmationRef':'sources','impactRefs':'impacts','questionId':'questions',
        'questionIds':'questions','relatedQuestionIds':'questions','inputId':'inputs','responseInputId':'inputs'}
    def walk(obj,path):
        if isinstance(obj,dict):
            if set(U)<=obj.keys():
                if obj['value'] is None: nonempty(obj['reason'],path+'.reason（未知原因）')
                elif type(obj['value']) is not str: fail(path+'.value','必须为字符串或 null')
                else:
                    nonempty(obj['value'],path+'.value'); nonempty(obj['sourceRefs'],path+'.sourceRefs')
                nonempty(obj['scope'],path+'.scope'); stamp(obj['date'],path+'.date')
            if set(V)==obj.keys():
                if obj['status']!='current': nonempty(obj['reason'],path+'.reason')
            for k,v in obj.items():
                if k in fields and v is not None:
                    for ref in v if isinstance(v,list) else [v]:
                        if not isinstance(ref,str) or ref not in domains[fields[k]]: fail(path+'.'+k,f'悬空引用 {ref}')
                if k=='date': stamp(v,path+'.date')
                walk(v,path+'.'+k)
        elif isinstance(obj,list):
            for i,v in enumerate(obj): walk(v,f'{path}[{i}]')
    walk(b,'work')
    if errors: return errors
    for value,path in [(b['recordId'],'recordId'),(b['project']['id'],'project.id'),(b['project']['name'],'project.name'),(b['session']['goal'],'session.goal'),(b['session']['scope'],'session.scope'),(b['handoff']['scope'],'handoff.scope')]: nonempty(value,path)
    sources=domains['sources']; inputs=domains['inputs']
    def owner(refs,intent=None):
        return any(r in sources and sources[r]['kind']=='owner' and sources[r]['intent'] in (['freeze'] if intent=='freeze' else ['confirm','freeze']) for r in refs)
    for inp in b['inputs']:
        p=inp['id']; identity=inp['identity']
        if identity['contractVersion'] != '1.0': fail(p,'不支持的调查包版本')
        if not re.fullmatch('[a-f0-9]{64}',identity['digest']): fail(p,'非法包摘要')
        if identity['round']<1: fail(p,'非法轮次')
        for k in ['result','seriesResult']:
            if inp[k] not in [None,'completed','partial','failed']: fail(p+'.'+k,'非法调查结果')
        if len({o['id'] for o in inp['objects']})!=len(inp['objects']): fail(p,'调查对象重复')
        if inp['access']=='inaccessible':
            nonempty(inp['reason'],p+'.reason')
            if inp['validity']['status']=='current': fail(p,'不可访问来源不能 current')
    for s in b['sources']:
        p=s['id']
        for k in ['actor','scope','statement']: nonempty(s[k],p+'.'+k)
        if s['synthetic'] and not b['synthetic']: fail(p,'合成来源必须标记工作包 synthetic')
        if s['kind']=='investigation':
            ref=s['inputRef']
            if not isinstance(ref,dict) or set(ref)!=set(['inputId','objectId']): fail(p,'调查来源缺少包身份和对象引用'); continue
            if not all(type(ref[k]) is str for k in ['inputId','objectId']): fail(p,'调查来源引用必须为字符串'); continue
            inp=inputs.get(ref['inputId'])
            obj=next((o for o in inp['objects'] if o['id']==ref['objectId']),None) if inp else None
            if not obj: fail(p,'包内对象引用不可定位'); continue
            states=[inp['validity']['status'],obj['validity']['status']]
            rank={'current':0,'not-revalidated':1,'unknown':2,'stale':3}
            if rank[s['validity']['status']]<max(rank[v] for v in states): fail(p,'不能升级来源有效性')
        elif s['inputRef'] is not None: fail(p,'非调查来源不能伪装包引用')
        if s['kind']=='interpretation':
            nonempty(s['sourceRefs'],p+'.sourceRefs')
            rank={'current':0,'not-revalidated':1,'unknown':2,'stale':3}
            if any(rank[s['validity']['status']]<rank[sources[r]['validity']['status']] for r in s['sourceRefs'] if r in sources): fail(p,'解释不能升级依据有效性')
    for m in b['modules']:
        for k in ['name','purpose','boundary','basis']: nonempty(m[k],m['id']+'.'+k)
        if m['status']=='agreed' and not owner(m['sourceRefs']): fail(m['id'],'模块拟定没有负责人确认来源')
    for e in b['entries']:
        p=entry_key(e); nonempty(e['sourceRefs'],p+'.sourceRefs')
        if e['review']['status']=='confirmed' and not owner(e['review']['sourceRefs']): fail(p,'认可缺少负责人来源')
        rank={'current':0,'not-revalidated':1,'unknown':2,'stale':3}
        refs=e['sourceRefs']+e['implementation']['sourceRefs']+e['usage']['sourceRefs']+e['planning']['sourceRefs']
        if any(rank[e['validity']['status']]<rank[sources[r]['validity']['status']] for r in refs if r in sources): fail(p,'不能升级条目有效性')
        expected={f['id'] for f in b['freezes'] if p in f['entryRefs']}
        if set(e['freezeRefs'])!=expected: fail(p,'冻结引用与精确版本不一致')
    for f in b['freezes']:
        if not owner([f['confirmationRef']], 'freeze'): fail(f['id'],'冻结缺少明确负责人确认来源')
        nonempty(f['entryRefs'],f['id']+'.entryRefs'); nonempty(f['sourceRefs'],f['id']+'.sourceRefs'); nonempty(f['scope'],f['id']+'.scope')
    for q in b['questions']:
        for k in ['reason','impact','neededFrom','scope','next','question']: nonempty(q[k],q['id']+'.'+k)
        if q['status'] in ['resolved','deferred']:
            nonempty(q['statusReason'],q['id']+'.statusReason'); nonempty(q['resolutionSourceRefs'],q['id']+'.resolutionSourceRefs')
        if q['status']=='resolved' and q['answer']['value'] is None: fail(q['id'],'未知答案不能解决问题')
    for name in ['decisions','revisions','impacts','moduleMappings']:
        for obj in b[name]:
            nonempty(obj['sourceRefs'],obj['id']+'.sourceRefs'); nonempty(obj['reason'],obj['id']+'.reason')
    for r in b['revisions']:
        nonempty(r['beforeRefs'],r['id']+'.beforeRefs'); nonempty(r['afterRefs'],r['id']+'.afterRefs')
        for after in r['afterRefs']:
            if after in entries and not any(before in entries and entries[before]['id']==entries[after]['id'] and entries[before]['version']+1==entries[after]['version'] for before in r['beforeRefs']): fail(r['id'],'修订前后版本不连续')
    revised={ref for r in b['revisions'] for ref in r['afterRefs']}
    for key,e in entries.items():
        if e['version']>1 and key not in revised: fail(key,'缺少修订轨迹')
    for impact in b['impacts']:
        nonempty(impact['entryRefs'],impact['id']+'.entryRefs')
        if impact['status']=='resolved': nonempty(impact['resolutionSourceRefs'],impact['id']+'.resolutionSourceRefs')
    for m in b['moduleMappings']:
        nonempty(m['fromIds'],m['id']+'.fromIds'); nonempty(m['toIds'],m['id']+'.toIds')
        if m['kind']=='rename' and (m['fromIds']!=m['toIds'] or len(m['fromIds'])!=1 or not m['previousNames']): fail(m['id'],'改名必须保留身份和旧名')
        if m['kind']!='rename':
            if set(m['fromIds']) & set(m['toIds']): fail(m['id'],'拆合必须创建新身份')
            if any(domains['modules'][i]['status']!='retired' for i in m['fromIds'] if i in domains['modules']): fail(m['id'],'拆合须保留退役模块')
    for f in b['followups']:
        inp=inputs.get(f['inputId']); req=f['request']
        for field in ['requestId','question','desiredObservation']: nonempty(req[field],f['id']+'.request.'+field)
        question=domains['questions'].get(f['questionId'])
        if question and question['route']=='owner': fail(f['id'],'负责人判断不能伪装实现调查')
        index={o['id']:o['kind'] for o in inp['objects']} if inp else {}
        for field,kind in [('itemRefs','item'),('gapRefs','gap')]:
            for ref in req[field]:
                if index.get(ref)!=kind: fail(f['id'],f'{field} 必须是输入调查包的 {kind}，不能使用模块 2 id')
        for candidate in req['candidates']:
            path=candidate['path']
            if not path or path.startswith('/') or '\\' in path or any(p in ['','.','..'] for p in path.split('/')): fail(f['id'],'不安全的候选路径')
        if f['response'] is not None:
            count=len(errors)
            shape(f['response'],RESPONSE,f['id']+'.response')
            if len(errors)>count: continue
            response=f['response']
            if not isinstance(response,dict) or not set(RESPONSE)<=response.keys(): continue
            if response['requestId']!=req['requestId']: fail(f['id'],'响应 requestId 不匹配')
            out=inputs.get(f['responseInputId'])
            obs={o['id'] for o in out['objects'] if o['kind']=='observation'} if out else set()
            if not out or any(r not in obs for r in response['observationRefs']): fail(f['id'],'响应依据不可定位')
            if response['status']=='processed' and not response['observationRefs']: fail(f['id'],'processed 必须有观察')
            q=domains['questions'].get(f['questionId'])
            latest=next((item for item in reversed(b['followups']) if item['questionId']==f['questionId']),None)
            if latest is f and response['status']!='processed' and q and q['status']=='resolved': fail(f['id'],'未完成补查不能解决问题')
        elif f['responseInputId'] is not None: fail(f['id'],'响应包缺少响应')
    return errors


def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('record'); args=parser.parse_args()
    try:
        with open(args.record,encoding='utf-8') as stream: errors=validate(json.load(stream))
    except (OSError,ValueError) as exc: errors=[str(exc)]
    print(json.dumps(dict(valid=not errors,errors=errors),ensure_ascii=False,indent=2))
    return bool(errors)

if __name__=='__main__': raise SystemExit(main())
