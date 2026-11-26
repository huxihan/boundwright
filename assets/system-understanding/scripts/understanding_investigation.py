"""显式调查包接收和补查关联；不读取 roots、候选路径或执行模块 1 调查。"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
from understanding_records import find,ident
from understanding_store import checked,StoreError,now

SCRIPT=Path(__file__).resolve().parents[2]/'repository-investigation/scripts/validate_investigation.py'
spec=importlib.util.spec_from_file_location('_module1_validator',SCRIPT)
module1=importlib.util.module_from_spec(spec);spec.loader.exec_module(module1)


def read_bundle(path):
    data=Path(path).read_bytes();bundle=json.loads(data)
    version=bundle.get('investigation',{}).get('contractVersion') if isinstance(bundle,dict) else None
    if version not in ['1.0','1.1']: raise StoreError('不支持的调查包版本；不得将不兼容包解释为空实现')
    errors=module1.validate(bundle)
    if errors: raise StoreError('输入调查包无效：\n'+'\n'.join(errors))
    if bundle['investigation']['status']!='finalized': raise StoreError('草稿未终结；只能作为缺口线索，不能接收为正式输入')
    return bundle,hashlib.sha256(data).hexdigest()


def object_index(bundle):
    result=[]
    def add(obj,kind):
        status=obj.get('validity','unknown')
        if status=='changed-during-read': status='stale'
        result.append(dict(id=obj.get('id',obj.get('readId')),kind=kind,
            validity=dict(status=status,reason='' if status=='current' else ('原包状态：'+status+'；未重新核对原仓库'))))
    for field,kind in [('materials','material'),('observations','observation'),('items','item'),('leads','lead'),('context','context'),('gaps','gap'),('discrepancies','discrepancy'),('tentativeInterpretations','interpretation'),('diagnostics','diagnostic')]:
        for obj in bundle.get(field,[]): add(obj,kind)
    for obj in bundle['technicalProfile']['entries']: add(obj,'profile')
    for material in bundle['materials']:
        for read in material['reads']: add(read,'read')
    return result


def receive(record,path,input_id,validity='not-revalidated',reason='复用历史调查包，未重验原仓库现状'):
    bundle,sha=read_bundle(path);b=copy.deepcopy(record);inv=bundle['investigation']
    if any(i['id']==input_id for i in b['inputs']): raise StoreError('输入 id 已存在；变化须新分配 id，不能覆盖原包身份')
    b['inputs'].append(dict(id=input_id,identity=dict(contractVersion=inv['contractVersion'],seriesId=inv['seriesId'],round=inv['round'],bundleId=inv['id'],digest=sha),
        locator=str(path),access='accessible',validity=dict(status=validity,reason=reason),goal=inv['goal'],scope=copy.deepcopy(bundle['scope']),
        result=inv['result'],seriesResult=inv.get('seriesResult'),limitations=list(bundle['coverage']['limitations'])+list(bundle['handoff']['next']),
        objects=object_index(bundle),reason='接收仅核对包格式和摘要，不重新读取调查根'))
    return checked(b)


def unavailable(record,known_input,new_id,reason):
    """从显式历史元数据保留不可访问状态，不尝试任何路径探测。"""
    b=copy.deepcopy(record);inp=copy.deepcopy(known_input);inp.update(id=new_id,access='inaccessible',validity=dict(status='unknown',reason=reason),reason=reason)
    b['inputs'].append(inp);return checked(b)


def investigation_source(record,input_id,object_id,statement,scope,source_id=None):
    b=copy.deepcopy(record);inp=find(b,'inputs',input_id)
    obj=next((o for o in inp['objects'] if o['id']==object_id),None)
    if obj is None: raise StoreError('包内对象不可定位')
    states=[inp['validity']['status'],obj['validity']['status']]
    status=next((s for s in ['stale','unknown','not-revalidated'] if s in states),'current')
    source=dict(id=source_id or ident('source'),kind='investigation',actor='模块 1 调查包',date=now(),scope=scope,
        statement=statement,representation='summary',synthetic=False,intent='report',validity=dict(status=status,reason='' if status=='current' else '保留输入包/对象有效性；未重验仓库'),
        inputRef=dict(inputId=input_id,objectId=object_id),sourceRefs=[])
    b['sources'].append(source);return checked(b)


def export_followup(record,question_id,input_id,request_id,item_refs=None,gap_refs=None,candidates=None,desired_observation='',priority='normal'):
    b=copy.deepcopy(record);q=find(b,'questions',question_id)
    if q['route']=='owner': raise StoreError('负责人判断问题不能伪装实现调查')
    if any(f['request']['requestId']==request_id for f in b['followups']): raise StoreError('补查 requestId 已存在')
    request=dict(requestId=request_id,question=q['question'],desiredObservation=desired_observation,priority=priority,
        itemRefs=list(item_refs or []),gapRefs=list(gap_refs or []),candidates=copy.deepcopy(candidates or []))
    if not desired_observation.strip(): raise StoreError('必须写明所需观察')
    b['followups'].append(dict(id=ident('followup'),questionId=question_id,inputId=input_id,request=request,responseInputId=None,response=None))
    checked(b)
    return b,copy.deepcopy(request)


def associate_response(record,followup_id,response_input_id,path):
    b=copy.deepcopy(record);followup=find(b,'followups',followup_id);inp=find(b,'inputs',response_input_id)
    bundle,sha=read_bundle(path)
    if sha!=inp['identity']['digest']: raise StoreError('响应包摘要与已接收输入不一致')
    original=next((q for q in bundle['request']['followup'] if q['requestId']==followup['request']['requestId']),None)
    if original!=followup['request']: raise StoreError('响应包的原请求正文与导出请求不一致；不能仅凭 requestId 关联')
    response=next((r for r in bundle['handoff']['responses'] if r['requestId']==followup['request']['requestId']),None)
    if response is None: raise StoreError('响应包没有匹配 requestId')
    if followup['response'] is not None: raise StoreError('已有响应不可覆盖；另建补查轮次')
    followup['responseInputId']=response_input_id;followup['response']=copy.deepcopy(response)
    # processed 只表示模块 1 处理；是否回答本地问题由 Agent 核对并显式记录答案。
    return checked(b)
