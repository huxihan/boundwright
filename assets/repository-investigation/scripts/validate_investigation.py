#!/usr/bin/env python3
"""纯包检查；不访问包内路径，不执行目标材料。"""
import argparse
import json
import re
from datetime import datetime
from pathlib import PurePosixPath

CATEGORIES = 'environment dependency selection middleware'.split()
BUDGETS = dict(candidates=2000, perFileBytes=131072, totalBytes=2097152,
               visibleBytes=16384, toolCalls=120, activeSeconds=900)

# 小型字段描述器：对象必填字段、列表、枚举及基础类型。
def enum(*values): return ('enum', values)
def array(spec): return ('array', spec)
S = str
L = array(S)
U = {'value': object, 'reason': S, 'refs': L}
V = enum('current', 'not-revalidated', 'stale')
ROOT = {'rootId': S, 'path': S, 'projects': L, 'git': U}
SCOPE = {k: L for k in 'declared peripheral excluded focus actual'.split()}
POLICY = dict(outputRoot=S, authorizationSource=S, ignore=enum('git','host','conservative'),
              sensitiveRules=L, links=enum('reject'), budgets={k: (int,float) for k in BUDGETS},
              capabilities=L, extraActions=L)
QUESTION = dict(requestId=S, question=S, desiredObservation=S, priority=enum('high','normal','low'),
                itemRefs=L, gapRefs=L, candidates=array(dict(rootId=S,path=S)))
REQUEST = dict(requestId=S,goal=S,goalSource=enum('user','default'),roots=array(ROOT),scope=SCOPE,
               context=array(dict),policy=POLICY,previous=U,followup=array(QUESTION))
READ = dict(readId=S,round=int,originRound=int,requestedRange=array(int),visibleRange=array(int),
            readAt=S,digest=S,digestScope=enum('fragment','full'),processedBytes=U,visibleBytes=U,
            truncated=bool,confirmedVisible=bool,validity=enum('current','not-revalidated','stale','changed-during-read'),reason=S)
OBS = dict(id=S,statement=S,scope=S,readRefs=L,validity=V)
LEAD = dict(id=S,reason=S,target=S,question=S,refs=L,status=enum('open','resolved','deferred'),observationRefs=L)
ITEM = dict(id=S,category=enum('entry','condition','state','write','side-effect','failure','config','connection'),
            statement=S,observationRefs=L,leadRefs=L,relatedItemRefs=L,untraced=L,validity=V)
CONTEXT = dict(id=S,kind=enum('user-report','plan','document-claim','external-background'),source=S,date=S,
               statement=S,representation=enum('original','summary'),confirmation=enum('reported','confirmed','unknown'),readRefs=L)
GAP = dict(id=S,question=S,goal=S,impact=S,next=S,itemRefs=L,refs=L,resolutionRefs=L,
           status=enum('open','resolved','deferred'),blocking=bool)
FACET = dict(rootId=S,project=S,category=enum(*CATEGORIES),status=enum('investigated','not-found','not-investigated','not-applicable'),scope=S,refs=L,reason=S)
ENTRY = dict(id=S,category=enum(*CATEGORIES),name=S,rootId=S,project=S,environment=U,
             versions={k:array(U) for k in ['declaredConstraint','lockedVersions','runtimeVersions']},
             adoption=array(dict(status=enum('candidate','declared','integrated','runtime-recorded','unknown'),environment=U,date=U,refs=L)),
             evidenceRefs=L,usage=U,planning=U,rationale=U,
             dependency=dict(depth=enum('direct','transitive','summary','unknown'),role=enum('runtime','development','build','optional','unknown'),selectionReason=S,omissions=S),
             itemRefs=L,leadRefs=L,gapRefs=L,validity=V)
CHECK = dict(status=enum('passed','failed','not-run'),source=S,date=S,reason=S)
RESPONSE = dict(requestId=S,status=enum('processed','partial','unprocessed'),observationRefs=L,reason=S)
BUNDLE = dict(investigation=dict(contractVersion=S,seriesId=S,id=S,requestId=S,round=int,previous=U,goal=S,
              startedAt=S,endedAt=S,status=enum('draft','finalized'),result=object,resultReasons=L),
              request=REQUEST,roots=array(ROOT),scope=SCOPE,
              materials=array(dict(id=S,rootId=S,path=S,type=enum('code','config','schema','test-definition','runtime-record','documentation'),discoveredBy=S,readState=enum('unread','fragment','full','skipped','unknown'),reads=array(READ))),
              observations=array(OBS),leads=array(LEAD),items=array(ITEM),technicalProfile=dict(facets=array(FACET),entries=array(ENTRY)),context=array(CONTEXT),gaps=array(GAP),discrepancies=array(GAP),
              coverage=dict(budgets=POLICY['budgets'],processedBytes=U,visibleBytes=U,candidateCount=U,toolCalls=U,activeSeconds=U,currentReadIds=L,excluded=L,limitations=L,snapshot=enum('non-atomic')),
              diagnostics=array(dict(id=S,code=S,reason=S,affectedGoal=S,severity=enum('info','limitation','error'))),
              handoff=dict(observationRefs=L,itemRefs=L,blockingGapRefs=L,nonBlockingGapRefs=L,next=L,responses=array(RESPONSE),checks={k:CHECK for k in ['mechanical','host','independent']}),idRegistry=L)
INTERPRETATION = dict(id=S,statement=S,refs=L,counterexamples=L,unknowns=L,validity=V)


def current_gap(bundle, gap):
    request=bundle['request']
    requested={i for q in request['followup'] for i in q['gapRefs']}
    return (gap['id'] in requested or request['requestId'] in gap.get('requestIds',[]) or
            gap['goal']==bundle['investigation']['goal'])


def completion_issues(bundle):
    inv=bundle['investigation'];current=inv['round']
    scoped='seriesResult' in inv
    issues=['存在限制: '+x for x in bundle['coverage']['limitations']]
    for d in bundle['diagnostics']:
        if d['severity'] in ['error','limitation'] and (not scoped or d.get('round',current)==current): issues.append(d['reason'])
    for f in bundle['technicalProfile']['facets']:
        if f['status']=='not-investigated' and (not scoped or f.get('round',current)==current): issues.append('当前画像未调查')
    for g in bundle['gaps']:
        if g['blocking'] and g['status']!='resolved' and (not scoped or current_gap(bundle,g)): issues.append('仍有阻断缺口: '+g['id'])
    for m in bundle['materials']:
        for r in m['reads']:
            if (not scoped or r['round']==current) and (r['truncated'] or r['validity'] in ['stale','changed-during-read']): issues.append('有截断或失效读取: '+r['readId'])
    if scoped:
        responses={r['requestId']:r for r in bundle['handoff']['responses']}
        if any(q['requestId'] not in responses or responses[q['requestId']]['status']!='processed' for q in bundle['request']['followup']): issues.append('当前补查请求尚未完成')
    return list(dict.fromkeys(issues))


def series_result(bundle, result):
    if result=='failed': return 'failed'
    if result=='partial' or any(g['blocking'] and g['status']!='resolved' for g in bundle['gaps']): return 'partial'
    return 'completed'


def validate(bundle):
    """返回含对象定位及原因的错误列表；任何 JSON 值均可安全检查。"""
    errors = []
    def fail(path, reason): errors.append(f'{path}: {reason}')
    def shape(x, spec, path):
        if isinstance(spec, dict):
            if not isinstance(x, dict): fail(path,'应为对象'); return
            for key, child in spec.items():
                if key not in x: fail(path+'.'+key,'缺少必填字段')
                else: shape(x[key],child,path+'.'+key)
        elif isinstance(spec, tuple) and spec and spec[0] == 'enum':
            if x not in spec[1] or type(x) is not str: fail(path,'非法枚举')
        elif isinstance(spec, tuple) and spec and spec[0] == 'array':
            if not isinstance(x,list): fail(path,'应为数组'); return
            for i,y in enumerate(x): shape(y,spec[1],f'{path}[{i}]')
        elif spec is object: pass
        elif spec is int:
            if type(x) is not int: fail(path,'应为整数')
        elif spec == (int,float):
            if type(x) not in (int,float): fail(path,'应为数值')
        elif not isinstance(x,spec): fail(path,'字段类型错误')
    shape(bundle,BUNDLE,'bundle')
    if isinstance(bundle,dict) and 'tentativeInterpretations' in bundle:
        shape(bundle['tentativeInterpretations'],array(INTERPRETATION),'bundle.tentativeInterpretations')
    if errors: return errors
    b=bundle; inv=b['investigation']; current=inv['round']
    def nonempty(x,p):
        if not x: fail(p,'不能为空')
    def stamp(x,p):
        try:
            d=datetime.fromisoformat(x.replace('Z','+00:00'))
            if d.tzinfo is None: raise ValueError()
        except (ValueError,TypeError): fail(p,'需要带时区时间')
    def relative(x,p):
        if not x or x.startswith('/') or '\\' in x or any(t in ('','.','..') for t in x.split('/')): fail(p,'不安全的相对路径')
    def unknowns(x,p):
        if isinstance(x,dict):
            if 'value' in x:
                shape(x,U,p)
                if x.get('value') is None and not x.get('reason'): fail(p,'未知值必须提供原因')
            for k,v in x.items(): unknowns(v,p+'.'+k)
        elif isinstance(x,list):
            for i,v in enumerate(x): unknowns(v,f'{p}[{i}]')
    unknowns(b,'bundle')
    if inv['contractVersion'] != '1.0': fail('investigation.contractVersion','不支持的主版本或格式；仅接受 1.0')
    if current < 1: fail('investigation.round','必须从 1 开始')
    for k in ['startedAt','endedAt']: stamp(inv[k],'investigation.'+k)
    if inv['requestId'] != b['request']['requestId']: fail('investigation.requestId','请求标识不一致')
    if inv['goal'] != b['request']['goal']: fail('investigation.goal','请求目标不一致')
    if inv['status']=='draft':
        if inv['result'] is not None: fail('investigation.result','draft 不能有终结结果')
    elif inv['result'] not in ['completed','partial','failed']: fail('investigation.result','非法终结结果')
    nonempty(inv['resultReasons'],'investigation.resultReasons')
    for k,v in b['coverage']['budgets'].items():
        if v <= 0: fail('coverage.budgets.'+k,'预算必须为正数')
    if b['coverage']['budgets'] != b['request']['policy']['budgets']: fail('coverage.budgets','必须与请求预算相同')
    for key in ['processedBytes','visibleBytes','candidateCount','toolCalls','activeSeconds']:
        n=b['coverage'][key]['value']
        if n is not None and (type(n) not in (int,float) or n<0): fail('coverage.'+key,'统计必须为非负数或有原因的未知')
    roots={}
    for r in b['roots']:
        rid=r['rootId'];nonempty(rid,'rootId')
        if rid in roots: fail(rid,'重复 rootId')
        roots[rid]=r
        if not PurePosixPath(r['path']).is_absolute(): fail(rid,'根映射必须绝对路径')
        if not r['projects'] or len(r['projects'])!=len(set(r['projects'])): fail(rid,'组成项目为空或重复')
    if b['roots'] != b['request']['roots']: fail('roots','根映射与本轮请求不一致')
    if not PurePosixPath(b['request']['policy']['outputRoot']).is_absolute(): fail('policy.outputRoot','必须为绝对路径')
    objects={inv['id']:inv};reads={};observations={x['id']:x for x in b['observations']}
    def register(ident,x):
        nonempty(ident,'id')
        if ident in objects: fail(ident,'重复标识')
        objects[ident]=x
    for k in ['materials','observations','leads','items','context','gaps','discrepancies','diagnostics','tentativeInterpretations']:
        for x in b.get(k,[]): register(x['id'],x)
    for x in b['technicalProfile']['entries']: register(x['id'],x)
    positions=set()
    for m in b['materials']:
        mid=m['id'];relative(m['path'],mid+'.path')
        if m['rootId'] not in roots: fail(mid,'未知 rootId')
        pos=(m['rootId'],m['path'])
        if pos in positions: fail(mid,'材料位置重复')
        positions.add(pos)
        for r in m['reads']:
            rid=r['readId'];register(rid,r);reads[rid]=r
            stamp(r['readAt'],rid)
            if not 1 <= r['round'] <= current or r['originRound']!=r['round']: fail(rid,'原始读取轮次不一致')
            if r['round'] < current and r['validity']=='current': fail(rid,'历史读取必须标记未重验或失效')
            for key in ['requestedRange','visibleRange']:
                a=r[key]
                if a and (len(a)!=2 or a[0]<1 or a[1]<a[0]): fail(rid+'.'+key,'非法一基行范围')
            if len(r['visibleRange'])==2 and len(r['requestedRange'])==2 and ( r['visibleRange'][0]<r['requestedRange'][0] or r['visibleRange'][1]>r['requestedRange'][1]): fail(rid,'可见范围超出请求')
            if not re.fullmatch('[a-f0-9]{64}',r['digest']): fail(rid,'非法 SHA-256')
            if r['digestScope']=='full' and (r['truncated'] or not r['confirmedVisible']): fail(rid,'全文必须完整可见且未截断')
            for key in ['processedBytes','visibleBytes']:
                n=r[key]['value']
                if n is not None and (type(n) is not int or n<0): fail(rid+'.'+key,'字节统计必须为非负整数或未知')
            p,v=r['processedBytes']['value'],r['visibleBytes']['value']
            if p is not None and v is not None and v>p: fail(rid,'可见字节超过处理字节')
        if m['readState']=='full' and not any(r['digestScope']=='full' and r['confirmedVisible'] and not r['truncated'] for r in m['reads']): fail(mid,'全文状态无全文回执')
        if m['readState']=='fragment' and not m['reads']: fail(mid,'片段状态无回执')
        if m['readState'] in ['unread','skipped'] and m['reads']: fail(mid,'未读/跳过状态不应包含读取')
    registry=b['idRegistry']
    read_types={r['readId']:m['type'] for m in b['materials'] for r in m['reads']}
    if len(registry)!=len(set(registry)): fail('idRegistry','标识重复')
    for ident in objects:
        if ident not in registry: fail(ident,'未登记已分配标识')
    # 类型引用独立检查，避免把画像 id 当 readId 等。
    domains=dict(readRefs=reads,observationRefs=observations,itemRefs={x['id']:x for x in b['items']},relatedItemRefs={x['id']:x for x in b['items']},leadRefs={x['id']:x for x in b['leads']},gapRefs={x['id']:x for x in b['gaps']},blockingGapRefs={x['id']:x for x in b['gaps']},nonBlockingGapRefs={x['id']:x for x in b['gaps']})
    edges={i:[] for i in objects}
    def references(x,p,owner=None):
        if isinstance(x,dict):
            for k,v in x.items():
                if k in domains or k in ['refs','resolutionRefs','evidenceRefs']:
                    if isinstance(v,list):
                        for ident in v:
                            if not isinstance(ident,str) or ident not in domains.get(k,objects): fail(p+'.'+k,'悬空引用或引用类型错误: '+str(ident))
                            elif owner and k!='gapRefs': edges[owner].append(ident)
                else: references(v,p+'.'+k,owner)
        elif isinstance(x,list):
            for i,y in enumerate(x): references(y,f'{p}[{i}]',owner)
    # request 是输入历史上下文，不以其嵌入对象重建证据；包顶层 context 为权威来源。
    for ident,x in objects.items(): references(x,ident,ident)
    references(b['technicalProfile']['facets'],'facets')
    references(b['handoff'],'handoff')
    for o in b['observations']:
        nonempty(o['readRefs'],o['id']+'.readRefs');nonempty(o['scope'],o['id']+'.scope')
        for rid in o['readRefs']:
            if rid in reads and not reads[rid]['confirmedVisible']: fail(o['id'],'引用未经确认可见的读取')
    for item in b['items']:
        if not item['observationRefs'] and not item['leadRefs']: fail(item['id'],'调查项没有观察或线索')
        # 设计文档、ADR 与 README 只构成文档声称：仅由文档读取支撑的观察不能单独成为实现事实调查项。
        bases=[observations[o]['readRefs'] for o in item['observationRefs'] if o in observations]
        if bases and all(read_types.get(r)=='documentation' for refs in bases for r in refs): fail(item['id'],'文档声称不能作为实现事实调查项')
    for x in b['gaps']+b['discrepancies']+b['leads']:
        if x['status']=='resolved' and not x.get('resolutionRefs',x.get('observationRefs')): fail(x['id'],'resolved 缺少处理依据')
    for x in b['discrepancies']:
        if len(set(x['refs']))<2: fail(x['id'],'差异必须保留双方来源')
    for x in b['context']:
        stamp(x['date'],x['id']+'.date')
        if x['kind']=='document-claim' and not x['readRefs']: fail(x['id'],'文档声明必须引用实际读取')
        if x['kind']=='external-background':
            for k in ['url','applicableVersion']:
                if k not in x: fail(x['id'], '外部背景缺少 '+k)
                else: shape(x[k],U,x['id']+'.'+k)
    expected={(r['rootId'],p,c) for r in roots.values() for p in r['projects'] for c in CATEGORIES};seen=set()
    for f in b['technicalProfile']['facets']:
        key=(f['rootId'],f['project'],f['category'])
        if key in seen or key not in expected: fail('facets','重复或未知组成项目调查面')
        seen.add(key);nonempty(f['scope'],'facet.scope')
        if f['status']=='investigated' and not f['refs']: fail('facet','已调查缺少依据')
    if seen!=expected: fail('facets','每个组成项目必须有四类调查状态')
    for e in b['technicalProfile']['entries']:
        eid=e['id']
        if (e['rootId'],e['project'],e['category']) not in expected: fail(eid,'画像适用范围无效')
        nonempty(e['evidenceRefs'],eid+'.evidenceRefs')
        for field in ['usage','planning','rationale']:
            if e[field]['value'] is not None and not e[field]['refs']: fail(eid+'.'+field,'已知值无来源')
        for values in e['versions'].values():
            for v in values:
                if v['value'] is not None and not v['refs']: fail(eid,'版本缺少来源')
        for field,values in e['versions'].items():
            for v in values:
                if v['value'] is None: continue
                if field=='runtimeVersions':
                    runtime=v['value']
                    if not isinstance(runtime,dict) or not all(isinstance(runtime.get(k),str) and runtime[k] for k in ['version','environment','recordedAt']):
                        fail(eid,'运行版本必须保留版本、环境和记录时间')
                    else: stamp(runtime['recordedAt'],eid+'.runtimeVersions')
                elif not isinstance(v['value'],str) or not v['value']:
                    fail(eid,'声明约束和锁定版本必须为非空字符串')
        for a in e['adoption']:
            if a['status']!='unknown' and not a['refs']: fail(eid,'采用依据缺少来源')
            for ref in a['refs']:
                if ref in objects and objects[ref].get('kind')=='external-background': fail(eid,'外部背景不能证明项目采用')
    for x in b.get('tentativeInterpretations',[]):
        if not x['refs'] or not (x['counterexamples'] or x['unknowns']): fail(x['id'],'暂定解释须有依据和反例或未知')
    # 不动点传播检查，同时覆盖跨调查项的间接依赖和循环连接。
    rank={'current':0,'not-revalidated':1,'stale':2,'changed-during-read':2}
    required={i:rank.get(x.get('validity'),0) for i,x in objects.items()}
    for _ in range(len(objects)):
        changed=False
        for ident,refs in edges.items():
            n=max([required[ident]]+[required[r] for r in refs])
            if n>required[ident]: required[ident]=n;changed=True
        if not changed: break
    for ident,x in objects.items():
        if 'validity' in x and rank[x['validity']]<required[ident]: fail(ident,'失效或未重验状态未从来源传播')
    gaps={g['id']:g for g in b['gaps']}
    for key,blocking in [('blockingGapRefs',True),('nonBlockingGapRefs',False)]:
        for ident in b['handoff'][key]:
            if ident in gaps and gaps[ident]['blocking']!=blocking: fail('handoff.'+key,'缺口阻断分类不一致')
    for ident in b['handoff']['observationRefs']+b['handoff']['itemRefs']:
        if required.get(ident,0)>1: fail('handoff','失效对象不得作为有效依据: '+ident)
    for key in ['processedBytes','visibleBytes']:
        values=[r[key]['value'] for r in reads.values() if r['round']==current]
        n=b['coverage'][key]['value']
        # 总处理字节还可能包括无回执的敏感/不可定位读取，不得小于已有回执累计。
        if n is not None and all(v is not None for v in values) and n<sum(values): fail('coverage.'+key,'统计小于本轮回执累计')
    for group in ['followup']:
        ids=[q['requestId'] for q in b['request'][group]]
        if len(ids)!=len(set(ids)): fail('request.followup','问题标识重复')
    responses=[r['requestId'] for r in b['handoff']['responses']]
    if len(responses)!=len(set(responses)): fail('responses','响应标识重复')
    for layer,c in b['handoff']['checks'].items():
        for field in ['source','date','reason']: nonempty(c[field],'checks.'+layer+'.'+field)
        stamp(c['date'],'checks.'+layer+'.date')
    now={i for i,r in reads.items() if r['round']==current}
    if len(b['coverage']['currentReadIds'])!=len(set(b['coverage']['currentReadIds'])) or set(b['coverage']['currentReadIds'])!=now: fail('coverage.currentReadIds','本轮读取集合不一致或混入历史读取')
    for resp in b['handoff']['responses']:
        if resp['requestId'] not in {x['requestId'] for x in b['request']['followup']}: fail('response','未知补查请求')
        if resp['status']=='processed' and not resp['observationRefs']: fail('response','已处理无新增观察')
        for ident in resp['observationRefs']:
            if ident in observations and not set(observations[ident]['readRefs']) & now: fail('response','响应必须指向本轮新增读取观察')
    if 'seriesResult' in inv:
        expected=series_result(b,inv['result']) if inv['status']=='finalized' else None
        if inv.get('seriesResult')!=expected: fail('investigation.seriesResult','系列结果与未决缺口不一致')
        for d in b['diagnostics']:
            if type(d.get('round')) is not int or not 1<=d['round']<=current: fail(d['id'],'诊断必须保留有效原轮次')
        for f in b['technicalProfile']['facets']:
            if type(f.get('round')) is not int or not 1<=f['round']<=current: fail('facet.round','画像面必须保留有效原轮次')
    if inv['result']=='completed':
        for issue in completion_issues(b): fail('investigation.result',issue)
    return errors


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('bundle');args=parser.parse_args()
    try:
        with open(args.bundle,encoding='utf-8') as f: b=json.load(f)
        errors=validate(b)
    except (OSError,ValueError,RecursionError): errors=['输入: 无法读取有效 JSON（不回显输入内容）']
    print(json.dumps(dict(valid=not errors,errors=errors),ensure_ascii=False,indent=2))
    return bool(errors)

if __name__=='__main__': raise SystemExit(main())
