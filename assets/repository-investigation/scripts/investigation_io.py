#!/usr/bin/env python3
"""有预算的本地材料 IO；从不执行目标项目。Python 标准库，POSIX 宿主。"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import PurePosixPath
import re
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from validate_investigation import BUDGETS, REQUEST, validate

class BoundaryError(ValueError):
    pass


def known(value=None, reason='无法确认'):
    return dict(value=value,reason=reason if value is None else '',refs=[])


def request_errors(value, spec=REQUEST, path='request'):
    errors=[]
    if isinstance(spec,dict):
        if not isinstance(value,dict): return [path+': 应为对象']
        for k,v in spec.items():
            if k not in value: errors.append(path+'.'+k+': 缺少字段')
            else: errors.extend(request_errors(value[k],v,path+'.'+k))
    elif isinstance(spec,tuple) and spec[0]=='array':
        if not isinstance(value,list): return [path+': 应为数组']
        for i,v in enumerate(value): errors.extend(request_errors(v,spec[1],path+f'[{i}]'))
    elif isinstance(spec,tuple) and spec[0]=='enum':
        if value not in spec[1]: errors.append(path+': 非法枚举')
    elif spec is object: pass
    elif spec==(int,float):
        if type(value) not in (int,float): errors.append(path+': 应为数值')
    elif not isinstance(value,spec): errors.append(path+': 字段类型错误')
    return errors


def now(): return datetime.now(timezone.utc).isoformat()


def parts(path, absolute=False):
    if not isinstance(path,str) or '\\' in path or '\x00' in path:
        raise BoundaryError('路径格式不安全')
    if path.startswith('/') != absolute:
        raise BoundaryError('绝对/相对路径类型不符')
    components=path.split('/')[1:] if absolute else path.split('/')
    if any(c in ('','.','..') for c in components):
        raise BoundaryError('拒绝空组件或路径穿越')
    return components


def capability():
    return os.name=='posix' and hasattr(os,'O_NOFOLLOW') and os.open in os.supports_dir_fd


def directory(path):
    """逐级核对不跟随符号链接并固定目录句柄；兼容沙箱对上层父目录的 open 限制。"""
    if not capability(): raise BoundaryError('宿主不能确认不跟随链接的目录能力')
    flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
    fd=os.open('/',flags);deferred=[];cur=''
    try:
        for c in parts(path,True):
            cur+='/'+c
            if not deferred:
                try:
                    nxt=os.open(c,flags,dir_fd=fd);os.close(fd);fd=nxt;continue
                except PermissionError:
                    pass
            st=os.lstat(cur)
            if not stat.S_ISDIR(st.st_mode): raise BoundaryError('根或目录组件不可安全打开')
            try:
                nxt=os.open(cur,flags)
            except PermissionError:
                deferred.append(cur);continue
            if not os.path.samestat(st,os.fstat(nxt)) or any(not stat.S_ISDIR(os.lstat(p).st_mode) for p in deferred):
                os.close(nxt);raise BoundaryError('根或目录组件不可安全打开')
            os.close(fd);fd=nxt;deferred.clear()
        if deferred: raise BoundaryError('根或目录组件不可安全打开')
        return fd
    except (OSError,ValueError):
        os.close(fd);raise BoundaryError('根或目录组件不可安全打开') from None


def child(fd,path,directory_only=False):
    """返回独立 fd；逐组件 nofollow，拒绝设备、管道等非普通文件。"""
    components=parts(path);cur=os.dup(fd)
    try:
        for c in components[:-1]:
            nxt=os.open(c,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=cur)
            os.close(cur);cur=nxt
        flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
        if directory_only: flags|=os.O_DIRECTORY
        out=os.open(components[-1],flags,dir_fd=cur)
        mode=os.fstat(out).st_mode
        if not (stat.S_ISDIR(mode) if directory_only else stat.S_ISREG(mode)):
            os.close(out);raise BoundaryError('对象类型不受支持')
        return out
    except OSError:
        raise BoundaryError('组件为链接、不可访问或对象已变化') from None
    finally: os.close(cur)


EXCLUDED={'.git','.hg','.svn','node_modules','.venv','venv','vendor','__pycache__','.cache','dist','build','target','.boundwright','.aek','.aws','.ssh','.gnupg','.azure','.kube'}
SECRET_NAMES={'.env','.npmrc','.pypirc','.netrc','credentials','id_rsa','id_ed25519','authorized_keys','secrets.json'}
SECRET_CONTENT=re.compile(rb'-----BEGIN (?:[A-Z ]*PRIVATE KEY)|(?:api[_-]?key|password|secret|token)[\"\']?\s*[=:]\s*["\']?[^\s"\'<>]{8,}|[a-z]+://[^\s/:]+:[^\s/@]+@',re.I)


def excluded(path):
    components=path.lower().split('/')
    if any(components[i] in {'.claude','.codex'} and components[i+1]=='worktrees' for i in range(len(components)-1)): return True
    for c in path.split('/'):
        low=c.lower()
        if low in EXCLUDED or low in SECRET_NAMES or low.endswith(('.pem','.key','.p12','.pfx')): return True
        if low.startswith('.env.') and not low.endswith(('.example','.sample','.template')): return True
    return False


class Session:
    """一个实例对应一轮，等待用户时用 pause/resume 排除等待时间。"""
    def __init__(self, request, round_number=1):
        # 以合成空包借用公共字段检查器前，独立检查请求必要结构。
        if request_errors(request): raise BoundaryError('请求字段或类型不符合契约')
        if not request['roots']: raise BoundaryError('请求必须明确至少一个根')
        for key in ['declared','peripheral','excluded']:
            for entry in request['scope'][key]:
                if ':' not in entry: raise BoundaryError('范围必须带 rootId')
                rid,p=entry.split(':',1)
                if rid not in {r['rootId'] for r in request['roots']}: raise BoundaryError('范围引用未知根')
                if p!='.': parts(p)
        self.request=copy.deepcopy(request);self.round=round_number
        self.budgets=dict(BUDGETS);self.budgets.update(request['policy']['budgets'])
        if set(self.budgets)!=set(BUDGETS) or any(type(v) not in (int,float) or v<=0 for v in self.budgets.values()): raise BoundaryError('预算必须为明确正数')
        self.roots={};self.diagnostics=[];self.receipts=[];self.per_file={};self.processed=0;self.visible=0;self.calls=0;self.candidates=0
        self.started=time.monotonic();self.waiting=0.;self.paused=None
        self.output=request['policy']['outputRoot'];out=directory(self.output);os.close(out)
        if not request['policy']['authorizationSource'] or request['policy']['links']!='reject': raise BoundaryError('缺少授权来源或不支持的链接策略')
        for r in request['roots']:
            if r['rootId'] in self.roots: raise BoundaryError('重复 rootId')
            try: self.roots[r['rootId']]=directory(r['path'])
            except BoundaryError: self.diag('root-unavailable','根边界无法确认，停止依赖该根的部分')
        self.root_paths={r['rootId']:r['path'] for r in request['roots']}

    def close(self):
        for fd in self.roots.values(): os.close(fd)
        self.roots={}

    def __enter__(self): return self
    def __exit__(self,*args): self.close()

    def diag(self,code,reason):
        # 错误不回显内容或敏感路径。
        self.diagnostics.append(dict(code=code,reason=reason))

    def pause(self):
        if self.paused is None: self.paused=time.monotonic()

    def resume(self):
        if self.paused is not None: self.waiting+=time.monotonic()-self.paused;self.paused=None

    def active(self): return (self.paused or time.monotonic())-self.started-self.waiting

    def tick(self):
        if self.calls>=self.budgets['toolCalls'] or self.active()>=self.budgets['activeSeconds']:
            self.diag('budget','工具调用或主动时间预算耗尽');return False
        self.calls+=1;return True

    def allowed(self,rid,path):
        parts(path)
        if rid not in self.roots: raise BoundaryError('根未授权或不可用')
        if excluded(path): return False
        absolute=self.root_paths[rid]+'/'+path
        if absolute==self.output or absolute.startswith(self.output+'/'): return False
        scope=self.request['scope']
        def match(spec):
            prefix=rid+':'
            if not spec.startswith(prefix): return False
            p=spec[len(prefix):]
            return p=='.' or path==p or path.startswith(p+'/')
        return any(match(x) for x in scope['declared']+scope['peripheral']) and not any(match(x) for x in scope['excluded'])

    def git(self,rid,args,input_data=None):
        if not self.tick(): return None
        fd=self.roots[rid]
        env=dict(os.environ,GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null',GIT_TERMINAL_PROMPT='0',GIT_OPTIONAL_LOCKS='0')
        try:
            result=subprocess.run([sys.executable,'-c',"import os,sys; os.fchdir(int(sys.argv[1])); os.execvp('git',['git',*sys.argv[2:]])",str(fd),'-c','core.fsmonitor=false','-c','core.untrackedCache=false',*args],input=input_data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,pass_fds=(fd,),env=env,timeout=max(.1,min(10,self.budgets['activeSeconds']-self.active())))
            if result.returncode not in (0,1): return None
            return result.returncode,result.stdout
        except (OSError,subprocess.TimeoutExpired): return None

    def baseline(self,rid):
        if rid not in self.roots: return known(reason='根不可用')
        head=self.git(rid,['rev-parse','--verify','HEAD'])
        if not head or head[0]: return known(reason='非 Git 根、空 Git 根或 Git 不可用')
        branch=self.git(rid,['symbolic-ref','--short','-q','HEAD'])
        state=self.git(rid,['status','--porcelain','-z','--untracked-files=all'])
        # 状态仅计数，不输出可能敏感的路径。
        return known(dict(commit=head[1].decode().strip(),branch=known(branch[1].decode().strip()) if branch and branch[0]==0 else known(reason='detached 或未知'),dirty=known(bool(state[1])) if state else known(reason='Git 状态不可用')))

    def ignored(self,rid,path):
        result=self.git(rid,['check-ignore','--no-index','-q','--',path])
        if result is None:
            self.diag('ignore-unavailable','不能可靠执行嵌套忽略，采用显式保守排除，结果至少 partial')
            return False
        return result[0]==0

    def scope_allows(self,rid,path,descend=False):
        scope=self.request['scope']
        def relation(spec,include=False):
            prefix=rid+':'
            if not spec.startswith(prefix): return False
            p=spec[len(prefix):]
            return p=='.' or path==p or path.startswith(p+'/') or (include and descend and p.startswith(path+'/'))
        return (not any(relation(x) for x in scope['excluded']) and
                any(relation(x,True) for x in scope['declared']+scope['peripheral']))

    def enumerate(self,rid):
        if rid not in self.roots: self.diag('root-unavailable','无法枚举该根');return []
        if not self.tick(): return []
        from collections import deque
        directories=deque(['']);pool=[];candidates=[];stopped=False
        def exhausted():
            nonlocal stopped
            if stopped:return True
            if self.candidates>=self.budgets['candidates']:
                self.diag('budget','候选预算已达上限；实际总数未知');stopped=True
            elif self.calls>=self.budgets['toolCalls'] or self.active()>=self.budgets['activeSeconds']:
                self.diag('budget','工具调用或主动时间预算耗尽');stopped=True
            return stopped
        def flush():
            if not pool or exhausted():return
            group=pool[:];pool.clear()
            result=self.git(rid,['check-ignore','--no-index','--stdin','-z'],b''.join(os.fsencode(p)+b'\0' for p,_ in group))
            if result is None:
                self.diag('ignore-unavailable','不能可靠执行嵌套忽略，采用显式保守排除，结果至少 partial');ignored=set()
            else:ignored={os.fsdecode(p) for p in result[1].split(b'\0') if p}
            for path,is_dir in group:
                if exhausted():return
                if path in ignored:continue
                if is_dir:directories.append(path)
                elif self.allowed(rid,path):candidates.append(dict(rootId=rid,path=path));self.candidates+=1
        while (directories or pool) and not exhausted():
            if not directories:
                flush();continue
            prefix=directories.popleft();fd=None
            try:
                fd=os.dup(self.roots[rid]) if not prefix else child(self.roots[rid],prefix,True)
                with os.scandir(fd) as entries:
                    for entry in entries:
                        if exhausted():break
                        path=prefix+'/'+entry.name if prefix else entry.name
                        if excluded(path):continue
                        absolute=self.root_paths[rid]+'/'+path
                        if absolute==self.output or absolute.startswith(self.output+'/'):continue
                        is_dir=entry.is_dir(follow_symlinks=False)
                        if not self.scope_allows(rid,path,is_dir):continue
                        if entry.is_symlink():self.diag('link','跳过链接组件');continue
                        if is_dir or entry.is_file(follow_symlinks=False):pool.append((path,is_dir))
                        if len(pool)==64:flush()
            except BoundaryError:self.diag('path','目录组件无法安全核对')
            except OSError:self.diag('enumeration','枚举失败，保留已发现部分')
            finally:
                if fd is not None:os.close(fd)
        return candidates

    def read(self,rid,path,start=1,end=None,read_id=None):
        if type(start) is not int or start<1 or (end is not None and (type(end) is not int or end<start)): raise BoundaryError('非法读取行范围')
        if not self.allowed(rid,path): self.diag('excluded','材料被范围或敏感策略排除');return None
        if self.ignored(rid,path): self.diag('ignored','材料被 Git 忽略');return None
        if not self.tick(): return None
        key=(rid,path);used=self.per_file.get(key,0)
        remaining=int(min(self.budgets['perFileBytes']-used,self.budgets['totalBytes']-self.processed))
        if remaining<=0: self.diag('budget','文件累计或总读取预算耗尽');return None
        try:
            fd=child(self.roots[rid],path)
            try:
                before=os.fstat(fd)
                # 读取请求前缀也计入处理预算，不使用 seek 绕过计量。
                chunks=[];raw_count=0;line_count=0
                while raw_count<remaining:
                    chunk=os.read(fd,min(4096,remaining-raw_count))
                    if not chunk: break
                    chunks.append(chunk);raw_count+=len(chunk);line_count+=chunk.count(b'\n')
                    self.processed+=len(chunk);self.per_file[key]=used+raw_count
                    if end is not None and line_count>=end: break
                raw=b''.join(chunks);after=os.fstat(fd)
            finally: os.close(fd)
        except BoundaryError:
            self.diag('path','拒绝链接、边界不确定或不可读取材料');return None
        except OSError:
            self.diag('read-error','读取失败，保留其他有效材料');return None
        if SECRET_CONTENT.search(raw): self.diag('sensitive','意外发现疑似敏感内容，停止该材料，不产生摘要或回执');return None
        try:
            if b'\x00' in raw: raise UnicodeError()
            text=raw.decode('utf-8')
        except UnicodeError:
            self.diag('unlocatable','非 UTF-8、二进制或预算在多字节字符中截断，不能可靠定位');return None
        lines=text.splitlines(keepends=True)
        # 未读到 EOF 的末行可能不完整，不作为完整可见行返回。
        eof=len(raw)==before.st_size
        if not eof and lines and not lines[-1].endswith(('\n','\r')): lines.pop()
        chosen=[];size=0;actual_end=start-1
        for i,line in enumerate(lines,start=1):
            if i<start: continue
            if end is not None and i>end: break
            n=len(line.encode())
            if size+n>self.budgets['visibleBytes']: break
            chosen.append(line);size+=n;actual_end=i
        visible=''.join(chosen);vr=[start,actual_end] if chosen else []
        full=eof and start==1 and (end is None or end>=len(lines)) and size==len(raw)
        truncated=not full and (not eof and (end is None or len(lines)<end) or size<sum(len(l.encode()) for l in lines[start-1:end]))
        if not visible and before.st_size: self.diag('unlocatable','无完整可见行，可能超长行或范围不在已读内容');return None
        changed=(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
        receipt=dict(readId=read_id or 'read-'+str(len(self.receipts)+1),round=self.round,originRound=self.round,
                     requestedRange=[start,end if end is not None else max(start,len(lines))],visibleRange=vr,readAt=now(),
                     digest=hashlib.sha256(visible.encode()).hexdigest(),digestScope='full' if full else 'fragment',
                     processedBytes=known(len(raw)),visibleBytes=known(size),truncated=bool(truncated),confirmedVisible=False,
                     validity='changed-during-read' if changed else 'current',reason='待宿主确认实际可见范围')
        self.visible+=size
        self.receipts.append(dict(rootId=rid,path=path,receipt=receipt))
        if truncated or changed: self.diag('partial-read','内容截断或读取期间变化，需受限交接')
        return dict(content=visible,receipt=copy.deepcopy(receipt),rootId=rid,path=path,readState='full' if full else 'fragment')

    def confirm(self,read_id):
        for row in self.receipts:
            if row['receipt']['readId']==read_id:
                row['receipt']['confirmedVisible']=True;row['receipt']['reason']='宿主已确认回执范围完整可见'
                return copy.deepcopy(row['receipt'])
        raise BoundaryError('不存在的读取标识')

    def coverage(self):
        return dict(budgets=self.budgets,processedBytes=known(self.processed),visibleBytes=known(self.visible),candidateCount=known(self.candidates),toolCalls=known(self.calls),activeSeconds=known(self.active()),currentReadIds=[r['receipt']['readId'] for r in self.receipts],excluded=['默认目录、敏感项、显式范围及输出根'],limitations=[d['reason'] for d in self.diagnostics],snapshot='non-atomic')


def allocate_id(bundle, prefix):
    parts(prefix)
    if '/' in prefix: raise BoundaryError('标识前缀不合法')
    used=set(bundle['idRegistry']);i=1
    while f'{prefix}-{i}' in used: i+=1
    ident=f'{prefix}-{i}';bundle['idRegistry'].append(ident);return ident


def propagate(bundle):
    """失效及未重验状态沿来源传播，不更改旧定位、摘要或读取轮次。"""
    objects={}
    for group in ['observations','items','leads','gaps','discrepancies','context','tentativeInterpretations']:
        for x in bundle.get(group,[]): objects[x['id']]=x
    for x in bundle['technicalProfile']['entries']: objects[x['id']]=x
    for m in bundle['materials']:
        for r in m['reads']: objects[r['readId']]=r
    def refs(x):
        found=[]
        if isinstance(x,dict):
            for k,v in x.items():
                if (k.endswith('Refs') and k!='gapRefs') or k=='refs': found.extend(i for i in v if i in objects)
                else: found.extend(refs(v))
        elif isinstance(x,list):
            for v in x: found.extend(refs(v))
        return found
    ranks={'current':0,'not-revalidated':1,'stale':2,'changed-during-read':2}
    levels={i:ranks.get(x.get('validity'),0) for i,x in objects.items()}
    for _ in objects:
        changed=False
        for ident,x in objects.items():
            level=max([levels[ident]]+[levels[i] for i in refs(x)])
            if level>levels[ident]: levels[ident]=level;changed=True
        if not changed: break
    for ident,x in objects.items():
        if 'validity' in x and ranks[x['validity']]<levels[ident]: x['validity']='stale' if levels[ident]==2 else 'not-revalidated'
    for field in ['observationRefs','itemRefs']:
        bundle['handoff'][field]=[i for i in bundle['handoff'][field] if levels.get(i,2)<2]


def resume_bundle(previous, request, mappings=None):
    if validate(previous): raise BoundaryError('前包无效，停止恢复')
    if request_errors(request): raise BoundaryError('新请求无效')
    mappings=mappings or {};b=copy.deepcopy(previous)
    old={r['rootId']:r for r in b['roots']};new={r['rootId']:r for r in request['roots']}
    for rid,r in old.items():
        if rid not in new: raise BoundaryError('历史根必须显式保留或重绑定')
        if r['path']!=new[rid]['path'] and mappings.get(rid)!=new[rid]['path']: raise BoundaryError('根搬迁缺少显式映射')
    for d in b['diagnostics']: d.setdefault('round',b['investigation']['round'])
    for f in b['technicalProfile']['facets']: f.setdefault('round',b['investigation']['round'])
    b['request']=copy.deepcopy(request);b['roots']=copy.deepcopy(request['roots']);b['scope']=copy.deepcopy(request['scope'])
    inv=b['investigation'];old_id=inv['id']
    if old_id not in b['idRegistry']: b['idRegistry'].append(old_id)
    inv['rootMappings']=[dict(rootId=rid,previousPath=old[rid]['path'],path=new[rid]['path']) for rid in mappings if rid in old and rid in new]
    inv.update(id=allocate_id(b,'investigation'),round=inv['round']+1,previous=known(old_id),requestId=request['requestId'],goal=request['goal'],startedAt=now(),endedAt=now(),status='draft',result=None,resultReasons=['补查尚未终结'])
    if inv['contractVersion']!='1.0': inv['seriesResult']=None
    for m in b['materials']:
        for r in m['reads']:
            if r['validity']=='current': r['validity']='not-revalidated'
    propagate(b)
    for key in ['processedBytes','visibleBytes','candidateCount','toolCalls','activeSeconds']: b['coverage'][key]=known(0)
    b['coverage'].update(currentReadIds=[],budgets=copy.deepcopy(request['policy']['budgets']),limitations=[])
    b['handoff']['responses']=[]
    for q in request['followup']:
        unauthorized=any(c['rootId'] not in new for c in q['candidates'])
        b['handoff']['responses'].append(dict(requestId=q['requestId'],status='unprocessed',observationRefs=[],reason='需要新根授权，其他独立补查可继续' if unauthorized else '等待本轮实际读取'))
    # 新组成项目不可借用根级画像。
    existing={(f['rootId'],f['project'],f['category']) for f in b['technicalProfile']['facets']}
    for r in new.values():
        for project in r['projects']:
            for category in ['environment','dependency','selection','middleware']:
                if (r['rootId'],project,category) not in existing:
                    b['technicalProfile']['facets'].append(dict(rootId=r['rootId'],project=project,category=category,status='not-investigated',round=inv['round'],scope='新授权项目待调查',refs=[],reason='尚未读取'))
    return b


def revalidate(session, bundle, read_id):
    for m in bundle['materials']:
        old=next((r for r in m['reads'] if r['readId']==read_id),None)
        if old is None: continue
        if not old['visibleRange']:
            start,end=1,None
        else: start,end=old['visibleRange']
        ident=allocate_id(bundle,'read')
        result=session.read(m['rootId'],m['path'],start,end,read_id=ident)
        if result is None:
            old['validity']='stale';old['reason']='本轮无法复核，保留原始定位与摘要'
        else:
            m['reads'].append(result['receipt'])
            if result['receipt']['digest']!=old['digest'] or result['receipt']['visibleRange']!=old['visibleRange'] or result['receipt']['validity']=='changed-during-read':
                old['validity']='stale';old['reason']='新轮复读发现内容变化或不一致'
        propagate(bundle);bundle['coverage']=session.coverage()
        if old['validity']=='stale': bundle['coverage']['limitations'].append('历史来源失效，关联内容需重查')
        return result
    raise BoundaryError('不存在的历史读取')


def result_for(*, trusted_scope=True, sufficient=True, limitations=(), empty=False, goal_kind='initial'):
    if not trusted_scope: return 'failed',['不能建立可信根或范围']
    if not sufficient or (empty and goal_kind=='behavior'): return 'failed',['没有足够材料满足既有行为解释目标']
    if limitations: return 'partial',list(limitations)
    return 'completed',['空目录初查完成，无实现' if empty else '本轮声明目标按计划完成']


def handoff_summary(bundle):
    return '\n'.join([bundle['investigation']['goal'],str(bundle['investigation']['result']),
        *bundle['investigation']['resultReasons'],*bundle['handoff']['observationRefs'],
        *bundle['handoff']['itemRefs'],*bundle['handoff']['blockingGapRefs'],
        *bundle['handoff']['nonBlockingGapRefs'],*bundle['handoff']['next']])+'\n'


def write_round(request, bundle, receipts, interrupted=False):
    """在允许输出根下独占创建新轮目录，保留 draft，正式包不覆盖。"""
    if request_errors(request): raise BoundaryError('请求无效')
    inv=bundle['investigation']
    series=inv['seriesId'];parts(series)
    if '/' in series or type(inv['round']) is not int or inv['round']<1: raise BoundaryError('系列或轮次非法')
    rootfd=directory(request['policy']['outputRoot'])
    seriesfd=roundfd=None
    try:
        try: os.mkdir(series,mode=0o700,dir_fd=rootfd)
        except FileExistsError: pass
        seriesfd=child(rootfd,series,True)
        name=f"round-{inv['round']:04d}"
        try: os.mkdir(name,mode=0o700,dir_fd=seriesfd)
        except FileExistsError: raise BoundaryError('轮次已存在，不覆盖') from None
        roundfd=child(seriesfd,name,True)
        def write(name,data):
            fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=roundfd)
            try:
                with os.fdopen(fd,'w',encoding='utf-8') as f:
                    f.write(data);f.flush();os.fsync(f.fileno())
            except BaseException: raise
        def encode(x): return json.dumps(x,ensure_ascii=False,indent=2)+'\n'
        # 写入前拒绝疑似秘密，错误不回显内容或摘要。
        payload=encode(dict(request=request,bundle=bundle,receipts=receipts))
        if SECRET_CONTENT.search(payload.encode()): raise BoundaryError('候选含疑似敏感内容，停止写入')
        draft=copy.deepcopy(bundle);draft['investigation'].update(status='draft',result=None)
        if 'seriesResult' in draft['investigation']: draft['investigation']['seriesResult']=None
        write('request.json',encode(request));write('reads.jsonl',''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in receipts))
        write('bundle.draft.json',encode(draft))
        if interrupted:
            write('diagnostic.json',encode(dict(reason='中断，只有 draft 可恢复')));return name
        errors=validate(bundle)
        if errors:
            write('diagnostic.json',encode(dict(reason='候选未通过纯包检查，保留 draft')))
            raise BoundaryError('候选未通过检查，不标 finalized')
        if inv['status']!='finalized': raise BoundaryError('正式包必须 finalized')
        write('bundle.candidate.json',encode(bundle))
        # 同一目录硬链接独占发布，不替换已有文件。
        summary=handoff_summary(bundle)
        write('handoff.md',summary)
        os.link('bundle.candidate.json','bundle.json',src_dir_fd=roundfd,dst_dir_fd=roundfd,follow_symlinks=False)
        os.unlink('bundle.candidate.json',dir_fd=roundfd)
        os.fsync(roundfd)
        return name
    except OSError: raise BoundaryError('输出目录或文件无法安全创建') from None
    finally:
        for fd in [roundfd,seriesfd,rootfd]:
            if fd is not None: os.close(fd)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('request');p.add_argument('action',choices=['enumerate','read']);p.add_argument('rootId');p.add_argument('--path');p.add_argument('--start',type=int,default=1);p.add_argument('--end',type=int)
    args=p.parse_args()
    try:
        with open(args.request,encoding='utf-8') as f: request=json.load(f)
        with Session(request) as session:
            result=session.enumerate(args.rootId) if args.action=='enumerate' else session.read(args.rootId,args.path,args.start,args.end)
            print(json.dumps(dict(result=result,coverage=session.coverage(),diagnostics=session.diagnostics),ensure_ascii=False,indent=2))
    except (ValueError,OSError,KeyError,TypeError):
        print(json.dumps(dict(error='请求或路径无法安全处理；未回显材料'),ensure_ascii=False));return 1
    return 0

if __name__=='__main__': raise SystemExit(main())
