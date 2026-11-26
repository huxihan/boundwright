#!/usr/bin/env python3
"""持久调查入口：JSON 输入，不执行材料或字符串代码。"""
import argparse
import copy
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import uuid

import investigation_io as io
from validate_investigation import validate, completion_issues, series_result

ANNOTATIONS={'observations','leads','items','context','gaps','discrepancies','technicalProfile','tentativeInterpretations','handoff'}


def empty_bundle(request,series_id=None):
    """仅从显式请求建立空draft，不复用示例中的合成事实。"""
    date=io.now();inv=dict(contractVersion='1.1',seriesId=series_id or 'investigation-'+uuid.uuid4().hex[:12],id='investigation-1',requestId=request['requestId'],round=1,previous=io.known(reason='初查无前轮'),goal=request['goal'],startedAt=date,endedAt=date,status='draft',result=None,seriesResult=None,resultReasons=['调查尚未终结'])
    coverage=dict(budgets=copy.deepcopy(request['policy']['budgets']),currentReadIds=[],excluded=[],limitations=[],snapshot='non-atomic')
    for key in ['processedBytes','visibleBytes','candidateCount','toolCalls','activeSeconds']:coverage[key]=io.known(0)
    facets=[dict(rootId=r['rootId'],project=p,category=c,status='not-investigated',scope='等待本轮调查',refs=[],reason='尚未读取',round=1) for r in request['roots'] for p in r['projects'] for c in ['environment','dependency','selection','middleware']]
    b=dict(investigation=inv,request=copy.deepcopy(request),roots=copy.deepcopy(request['roots']),scope=copy.deepcopy(request['scope']),technicalProfile=dict(facets=facets,entries=[]),coverage=coverage,idRegistry=['investigation-1'],handoff=dict(observationRefs=[],itemRefs=[],blockingGapRefs=[],nonBlockingGapRefs=[],next=[],responses=[],checks={k:dict(status='not-run',source='尚无验收记录',date=date,reason='未执行该层') for k in ['mechanical','host','independent']}))
    for group in ['materials','observations','leads','items','context','gaps','discrepancies','diagnostics']:b[group]=[]
    return b


class Run:
    @classmethod
    def start(cls,request,bundle=None,series_id=None):
        if io.request_errors(request): raise io.BoundaryError('请求不符合契约')
        b=copy.deepcopy(bundle) if bundle is not None else empty_bundle(request,series_id);b['request']=copy.deepcopy(request);b['roots']=copy.deepcopy(request['roots']);b['scope']=copy.deepcopy(request['scope'])
        b['coverage']['budgets']=copy.deepcopy(request['policy']['budgets'])
        inv=b['investigation'];inv.update(contractVersion='1.1',status='draft',result=None,seriesResult=None,requestId=request['requestId'],goal=request['goal'])
        for d in b['diagnostics']: d.setdefault('round',inv['round'])
        for f in b['technicalProfile']['facets']: f.setdefault('round',inv['round'])
        if validate(b): raise io.BoundaryError('初始调查包不符合契约')
        series=inv['seriesId'];io.parts(series)
        if '/' in series: raise io.BoundaryError('系列标识必须为单组件')
        root=io.directory(request['policy']['outputRoot']);fd=root
        opened=[root]
        try:
            for component in ['.sessions',series]:
                try: os.mkdir(component,0o700,dir_fd=fd)
                except FileExistsError: pass
                fd=io.child(fd,component,True);opened.append(fd)
            name=f"round-{inv['round']:04d}"
            try: os.mkdir(name,0o700,dir_fd=fd)
            except FileExistsError: raise io.BoundaryError('会话轮次已存在，使用open恢复') from None
        finally:
            for f in reversed(opened):os.close(f)
        path=str(Path(request['policy']['outputRoot'])/'.sessions'/series/name)
        run=cls.__new__(cls);run.path=path;run.fd=io.directory(path);run.session=None;run.lock=None
        run._lock()
        run.state=dict(bundle=b,request=copy.deepcopy(request),pending=None,ledger=None,savedAt=io.now(),published=False,candidates=[])
        run.session=io.Session(request,inv['round']);run.save();return run

    @classmethod
    def open(cls,path):
        run=cls.__new__(cls);run.path=str(Path(path).absolute());run.fd=io.directory(run.path);run.session=None;run.lock=None
        try:
            run._lock();fd=io.child(run.fd,'state.json')
            with os.fdopen(fd,encoding='utf-8') as f:run.state=json.load(f)
            request=run.state['request'];inv=run.bundle['investigation']
            expected=str(Path(request['policy']['outputRoot'])/'.sessions'/inv['seriesId']/f"round-{inv['round']:04d}")
            if run.path!=expected:raise io.BoundaryError('检查点不属于声明输出位置')
            run.session=io.Session(request,inv['round']);ledger=run.state['ledger']
            for key,attribute in [('processed','processed'),('visible','visible'),('calls','calls'),('candidates','candidates')]:setattr(run.session,attribute,ledger[key])
            run.session.per_file={(r,p):n for r,p,n in ledger['perFile']};run.session.receipts=copy.deepcopy(ledger['receipts']);run.session.diagnostics=copy.deepcopy(ledger['diagnostics'])
            elapsed=max(0,(datetime.fromisoformat(io.now())-datetime.fromisoformat(run.state['savedAt'])).total_seconds())
            active=ledger['activeSeconds']+(0 if ledger.get('paused') or inv['status']=='finalized' else elapsed)
            run.session.started-=active
            if ledger.get('paused') or inv['status']=='finalized':run.session.pause()
            run._restore_publication()
            return run
        except BaseException:
            run.close(save=False);raise

    def _restore_publication(self):
        pending=self.state['pending']
        if not pending or pending.get('action')!='publish':return
        inv=self.bundle['investigation'];request=self.state['request']
        path=str(Path(request['policy']['outputRoot'])/inv['seriesId']/f"round-{inv['round']:04d}")
        try:fd=io.directory(path)
        except io.BoundaryError:return
        try:
            try:filefd=io.child(fd,'bundle.json')
            except io.BoundaryError:return
            with os.fdopen(filefd,encoding='utf-8') as f:published=json.load(f)
            if published!=pending['candidate'] or validate(published):raise io.BoundaryError('正式包与待发布候选不一致')
            self.state.update(bundle=published,published=True,pending=None);self.session.pause();self.save()
        finally:os.close(fd)

    @property
    def bundle(self):return self.state['bundle']

    def _lock(self):
        self.lock=os.open('lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600,dir_fd=self.fd)
        try:fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:os.close(self.lock);self.lock=None;os.close(self.fd);self.fd=None;raise io.BoundaryError('该轮已有操作进行中') from None

    def save(self):
        if self.session:
            s=self.session
            self.state['ledger']=dict(processed=s.processed,visible=s.visible,calls=s.calls,candidates=s.candidates,perFile=[[r,p,n] for (r,p),n in s.per_file.items()],receipts=s.receipts,diagnostics=s.diagnostics,activeSeconds=s.active(),paused=s.paused is not None)
        self.state['savedAt']=io.now()
        payload=json.dumps(self.state,ensure_ascii=False,indent=2)+'\n'
        if io.SECRET_CONTENT.search(payload.encode()):raise io.BoundaryError('检查点含疑似敏感内容，不写入')
        name='state-'+uuid.uuid4().hex+'.tmp'
        fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=self.fd)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(payload);f.flush();os.fsync(f.fileno())
            os.replace(name,'state.json',src_dir_fd=self.fd,dst_dir_fd=self.fd);os.fsync(self.fd)
        finally:
            try:os.unlink(name,dir_fd=self.fd)
            except FileNotFoundError:pass

    def close(self,save=True):
        if getattr(self,'fd',None) is None:return
        try:
            if save and getattr(self,'session',None):self.save()
        finally:
            if getattr(self,'session',None):self.session.close();self.session=None
            if getattr(self,'lock',None) is not None:os.close(self.lock);self.lock=None
            os.close(self.fd);self.fd=None

    def __enter__(self):return self
    def __exit__(self,*args):self.close()

    def _ready(self):
        if self.state['pending']:raise io.BoundaryError('存在未完成操作；先recover导出draft，再开启新轮')
        if self.bundle['investigation']['status']=='finalized':raise io.BoundaryError('本轮已终结，不能继续读取或整理')
        if self.session.paused is not None:raise io.BoundaryError('本轮暂停计时，先resume-time')

    def _sync(self):
        b=self.bundle
        if self.session.active()>self.session.budgets['activeSeconds'] and not any(d['code']=='active-budget' for d in self.session.diagnostics):self.session.diag('active-budget','主动调查时间预算耗尽')
        b['coverage']=self.session.coverage();current=b['investigation']['round']
        # 旧诊断保留原轮次，当前诊断从可信台账重新构造。
        existing={d['code']+d['reason']:d['id'] for d in b['diagnostics'] if d['round']==current}
        b['diagnostics']=[d for d in b['diagnostics'] if d['round']!=current]
        for d in {d['code']+d['reason']:d for d in self.session.diagnostics}.values():
            b['diagnostics'].append(dict(id=existing.get(d['code']+d['reason']) or io.allocate_id(b,'diagnostic'),round=current,**d,affectedGoal=b['investigation']['goal'],severity='limitation'))
        b['scope']['actual']=[m['rootId']+':'+m['path'] for m in b['materials'] if any(r['round']==current for r in m['reads'])]
        b['investigation']['endedAt']=io.now()

    def _perform(self,action,operation):
        self._ready();self.state['pending']={'action':action};self.save()
        try:
            result=operation();self._sync();self.state['pending']=None;self.save();return result
        except BaseException:
            # 已知的本进程异常可保存实际台账；硬终止保留pending，不猜已读量。
            self._sync();self.state['pending']=None;self.save();raise

    def read(self,root_id,path,start=1,end=None,material_type='code'):
        def perform():
            read_id=io.allocate_id(self.bundle,'read')
            result=self.session.read(root_id,path,start,end,read_id=read_id)
            if result:
                material=next((m for m in self.bundle['materials'] if m['rootId']==root_id and m['path']==path),None)
                if material is None:
                    material=dict(id=io.allocate_id(self.bundle,'material'),rootId=root_id,path=path,type=material_type,discoveredBy='调查目标、候选或已读引用',readState=result['readState'],reads=[]);self.bundle['materials'].append(material)
                material['reads'].append(result['receipt']);material['readState']=result['readState']
            return result
        return self._perform('read',perform)

    def recheck(self,read_id):return self._perform('recheck',lambda:io.revalidate(self.session,self.bundle,read_id))

    def confirm(self,read_id):
        self._ready();confirmed=self.session.confirm(read_id)
        for m in self.bundle['materials']:
            for i,r in enumerate(m['reads']):
                if r['readId']==read_id:m['reads'][i]=confirmed
        self.save();return confirmed

    def enumerate(self,root_id):
        def perform():
            candidates=self.session.enumerate(root_id);self.state['candidates']=candidates;return candidates
        return self._perform('enumerate',perform)

    def baseline(self,root_id):
        def perform():
            value=self.session.baseline(root_id)
            for roots in [self.bundle['roots'],self.bundle['request']['roots'],self.state['request']['roots']]:
                for root in roots:
                    if root['rootId']==root_id:root['git']=copy.deepcopy(value)
            return value
        if self.session.receipts:raise io.BoundaryError('Git基准须在首条材料读取前固定')
        return self._perform('baseline',perform)

    def annotate(self,annotations):
        try:return self._annotate(annotations)
        except (KeyError,TypeError,AttributeError):raise io.BoundaryError('整理字段格式错误；原状态完整保留') from None

    def _annotate(self,annotations):
        self._ready()
        if not isinstance(annotations,dict) or not set(annotations)<=ANNOTATIONS:raise io.BoundaryError('只接受规定的声明式整理字段')
        candidate=copy.deepcopy(self.bundle)
        for k,v in annotations.items():candidate[k]=copy.deepcopy(v)
        current=candidate['investigation']['round']
        for f in candidate['technicalProfile']['facets']:f.setdefault('round',current)
        # 新对象登记，已删除标识不可复用。现有对象可更新处理状态。
        def object_ids(b):
            ids=[]
            for group in ANNOTATIONS-{'technicalProfile','handoff'}:
                ids.extend(x.get('id') for x in b.get(group,[]) if isinstance(x,dict))
            ids.extend(x.get('id') for x in b['technicalProfile']['entries'] if isinstance(x,dict));return ids
        old=set(object_ids(self.bundle))
        for ident in object_ids(candidate):
            if not isinstance(ident,str) or not ident:raise io.BoundaryError('整理对象缺少有效标识')
            if ident in candidate['idRegistry'] and ident not in old:raise io.BoundaryError('禁止复用历史标识')
            if ident not in candidate['idRegistry']:candidate['idRegistry'].append(ident)
        io.propagate(candidate)
        errors=validate(candidate)
        if errors:raise io.BoundaryError('整理未通过结构与引用检查；原状态完整保留')
        self.state['bundle']=candidate;self.save()

    def recover(self):
        draft=copy.deepcopy(self.bundle);draft['investigation'].update(status='draft',result=None,seriesResult=None)
        if self.state['pending'] and self.state['pending'].get('action')!='publish':
            draft['coverage']['limitations'].append('未完成操作中断；统计不可确认，不允许继续同轮')
            for key in ['processedBytes','visibleBytes','toolCalls','activeSeconds','candidateCount']:
                draft['coverage'][key]=io.known(reason='操作中断，最终台账未知；先前已保存回执仍可用')
        return draft

    def export_draft(self):
        draft=self.recover();io.write_round(self.state['request'],draft,self.session.receipts,interrupted=True);return draft

    def finish(self,sufficient=True,trusted_scope=True):
        self._ready();self._sync();candidate=copy.deepcopy(self.bundle);io.propagate(candidate)
        inv=candidate['investigation'];issues=completion_issues(candidate)
        result,reasons=io.result_for(sufficient=sufficient,trusted_scope=trusted_scope,limitations=issues)
        if result!='completed':
            gap=dict(id=io.allocate_id(candidate,'gap'),question='本轮目标未完成：'+inv['goal'],goal=inv['goal'],requestIds=[candidate['request']['requestId']],impact='系列仍有本轮未完成项',next='在新轮显式处理这些原因：'+'；'.join(reasons),itemRefs=[],refs=[],resolutionRefs=[],status='open',blocking=True)
            candidate['gaps'].append(gap);candidate['handoff']['blockingGapRefs'].append(gap['id'])
        inv.update(status='finalized',result=result,resultReasons=reasons,seriesResult=series_result(candidate,result),endedAt=io.now())
        errors=validate(candidate)
        if errors:raise io.BoundaryError('交接未通过检查；已读材料和整理状态保留')
        self.state['pending']={'action':'publish','candidate':candidate};self.save()
        io.write_round(self.state['request'],candidate,self.session.receipts)
        self.state.update(bundle=candidate,published=True,pending=None);self.session.pause();self.save();return copy.deepcopy(candidate)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    start=sub.add_parser('start');start.add_argument('request');start.add_argument('bundle',nargs='?');start.add_argument('--series')
    for action in ['status','enumerate','baseline','read','confirm','recheck','annotate','finish','recover','pause','resume-time']:
        p=sub.add_parser(action);p.add_argument('run')
        if action in ['enumerate','baseline','read']:p.add_argument('rootId')
        if action=='read':
            p.add_argument('path');p.add_argument('--start',type=int,default=1);p.add_argument('--end',type=int);p.add_argument('--type',default='code')
        if action in ['confirm','recheck']:p.add_argument('readId')
        if action=='annotate':p.add_argument('annotations')
        if action=='status':p.add_argument('--full',action='store_true')
        if action=='finish':p.add_argument('--insufficient',action='store_true')
    args=parser.parse_args()
    def load(path):
        with open(path,encoding='utf-8') as f:return json.load(f)
    try:
        if args.action=='start':
            with Run.start(load(args.request),load(args.bundle) if args.bundle else None,args.series) as run:result={'run':run.path}
        else:
            with Run.open(args.run) as run:
                if args.action=='status':
                    result=dict(bundle=run.bundle,coverage=run.session.coverage(),pending=run.state['pending']) if args.full else dict(run=run.path,status=run.bundle['investigation']['status'],result=run.bundle['investigation']['result'],seriesResult=run.bundle['investigation'].get('seriesResult'),coverage=run.bundle['coverage'],pending=bool(run.state['pending']))
                elif args.action=='read':result=run.read(args.rootId,args.path,args.start,args.end,args.type)
                elif args.action in ['enumerate','baseline']:result=getattr(run,args.action)(args.rootId)
                elif args.action in ['confirm','recheck']:result=getattr(run,args.action)(args.readId)
                elif args.action=='annotate':run.annotate(load(args.annotations));result={'saved':True}
                elif args.action=='recover':result=run.export_draft()
                elif args.action=='finish':result=run.finish(sufficient=not args.insufficient)
                elif args.action=='pause':run.session.pause();run.save();result={'paused':True}
                else:run.session.resume();run.save();result={'paused':False}
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except (io.BoundaryError,OSError,ValueError,KeyError,TypeError):
        print(json.dumps({'error':'请求或操作未通过检查；已保存材料仍保留，请查看status或recover'},ensure_ascii=False));return 1

if __name__=='__main__':raise SystemExit(main())
