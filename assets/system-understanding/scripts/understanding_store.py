#!/usr/bin/env python3
"""授权目录中的单写入版本快照；仅 Python 标准库，POSIX。"""
import argparse
import copy
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import uuid
from datetime import datetime, timezone
from validate_understanding import validate


class StoreError(ValueError): pass
class Conflict(StoreError): pass


def now(): return datetime.now(timezone.utc).isoformat()
def encode(obj): return (json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf-8')
def digest(data): return hashlib.sha256(data).hexdigest()
def checked(record):
    errors=validate(record)
    if errors: raise StoreError('\n'.join(errors))
    return record


def transition(old,new):
    """防止保存绕过追加历史 API；当前工作问题/模块可更新，旧快照仍保留。"""
    if old['recordId']!=new['recordId'] or old['project']['id']!=new['project']['id']: raise StoreError('工作系列身份不能更换')
    for name in ['inputs','sources','freezes','revisions','moduleMappings','decisions']:
        index={o['id']:o for o in new[name]}
        for obj in old[name]:
            if index.get(obj['id'])!=obj: raise StoreError(f"{obj['id']}: 历史 {name} 不得覆盖或删除")
    index={f"{e['id']}@{e['version']}":e for e in new['entries']}
    for e in old['entries']:
        key=f"{e['id']}@{e['version']}"; other=index.get(key)
        if not other: raise StoreError(key+': 旧条目版本丢失')
        a=copy.deepcopy(e); b=copy.deepcopy(other)
        old_review=a.pop('review'); new_review=b.pop('review')
        if not set(old_review['sourceRefs'])<=set(new_review['sourceRefs']): raise StoreError(key+': 校对来源不得丢失')
        if not set(a.pop('freezeRefs'))<=set(b.pop('freezeRefs')) or a!=b: raise StoreError(key+': 历史内容不得覆盖')
    for name in ['modules','questions','impacts','followups']:
        if not {x['id'] for x in old[name]}<={x['id'] for x in new[name]}: raise StoreError(name+': 不得删除历史对象')
    fresh_mappings=[m for m in new['moduleMappings'] if m['id'] not in {o['id'] for o in old['moduleMappings']}]
    modules={m['id']:m for m in new['modules']}
    for m in old['modules']:
        updated=modules[m['id']]
        if m['name']!=updated['name'] and not any(x['kind']=='rename' and x['fromIds']==[m['id']] and m['name'] in x['previousNames'] for x in fresh_mappings): raise StoreError(m['id']+': 改名缺少映射历史')
        if m['status']!='retired' and updated['status']=='retired' and not any(x['kind'] in ['split','merge'] and m['id'] in x['fromIds'] for x in fresh_mappings): raise StoreError(m['id']+': 退役缺少拆合映射')
    for name,mutable in [('impacts',{'status','resolutionSourceRefs'}),('followups',{'response','responseInputId'})]:
        index={x['id']:x for x in new[name]}
        for obj in old[name]:
            updated=index[obj['id']]
            if any(updated[k]!=v for k,v in obj.items() if k not in mutable): raise StoreError(obj['id']+': 历史关联不得覆盖')
            if name=='followups' and obj['response'] is not None and updated!=obj: raise StoreError(obj['id']+': 旧补查响应不得覆盖')
            if name=='impacts' and not set(obj['resolutionSourceRefs'])<=set(updated['resolutionSourceRefs']): raise StoreError(obj['id']+': 复核来源不得删除')


@contextmanager
def safe_directory(authorized_root,directory,create=False):
    """逐级 dir_fd + O_NOFOLLOW；兼容沙箱对授权根上层父目录的 open 限制。"""
    root=Path(authorized_root); target=Path(directory)
    if not root.is_absolute() or not target.is_absolute() or '..' in root.parts or '..' in target.parts: raise StoreError('输出必须是无 .. 的绝对路径')
    try: target.relative_to(root)
    except ValueError: raise StoreError('输出越界：不在授权根内') from None
    flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
    fd=os.open('/',flags); deferred=[]; cur=''
    try:
        for index,part in enumerate(target.parts[1:],start=1):
            cur+='/'+part
            if not deferred:
                try:
                    new=os.open(part,flags,dir_fd=fd); os.close(fd); fd=new; continue
                except FileNotFoundError:
                    # 授权根自身须存在，只允许在其内部创建。
                    if not create or index<len(root.parts): raise
                    os.mkdir(part,mode=0o700,dir_fd=fd); new=os.open(part,flags,dir_fd=fd); os.close(fd); fd=new; continue
                except PermissionError:
                    if index>=len(root.parts): raise
            if index>=len(root.parts): raise PermissionError(cur)
            st=os.lstat(cur)
            if not stat.S_ISDIR(st.st_mode): raise StoreError('输出目录/链接不可用：上层组件不是真实目录')
            try:
                new=os.open(cur,flags)
            except PermissionError:
                deferred.append(cur); continue
            if not os.path.samestat(st,os.fstat(new)) or any(not stat.S_ISDIR(os.lstat(p).st_mode) for p in deferred):
                os.close(new); raise StoreError('输出目录/链接不可用：上层组件发生变化')
            os.close(fd); fd=new; deferred.clear()
        if deferred: raise PermissionError(cur)
        yield fd
    except StoreError: raise
    except OSError as exc: raise StoreError('输出目录/链接不可用：'+str(exc)) from exc
    finally: os.close(fd)


def read_file(fd,name):
    try: handle=os.open(name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=fd)
    except OSError as exc: raise StoreError(name+': 文件或链接不可用') from exc
    with os.fdopen(handle,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1: raise StoreError(name+': 拒绝链接或非普通文件')
        return stream.read()


def reject_link(fd,name):
    try: info=os.stat(name,dir_fd=fd,follow_symlinks=False)
    except FileNotFoundError: return
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1: raise StoreError(name+': 拒绝链接或非普通文件')


def atomic_write(fd,name,data):
    reject_link(fd,name)
    temp='.tmp-'+uuid.uuid4().hex
    handle=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
    # 中断可能留下 .tmp；加载器从不读取它们。
    with os.fdopen(handle,'wb') as stream:
        stream.write(data);stream.flush();os.fsync(stream.fileno())
    os.replace(temp,name,src_dir_fd=fd,dst_dir_fd=fd)
    os.fsync(fd)


def snapshot_directory(fd,create=False):
    if create:
        try: os.mkdir('snapshots',mode=0o700,dir_fd=fd)
        except FileExistsError: pass
    return os.open('snapshots',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)


def load_at(fd):
    # 只认 CURRENT；孤立的完整快照也不自动提升为当前版本。
    try: os.stat('CURRENT.json',dir_fd=fd,follow_symlinks=False)
    except FileNotFoundError: return None,None
    try: pointer=json.loads(read_file(fd,'CURRENT.json'))
    except (ValueError,UnicodeError) as exc: raise StoreError('当前指针损坏') from exc
    if not isinstance(pointer,dict) or type(pointer.get('version')) is not int or pointer['version']<1: raise StoreError('非法当前指针')
    name=f"snapshot-{pointer['version']:08d}.json"
    if pointer.get('file')!=name: raise StoreError('指针目标越界或不匹配')
    snapshots=snapshot_directory(fd)
    try: data=read_file(snapshots,name)
    finally: os.close(snapshots)
    if digest(data)!=pointer.get('digest'): raise StoreError('快照摘要不匹配')
    try: record=checked(json.loads(data))
    except (ValueError,UnicodeError) as exc: raise StoreError('当前快照无效：'+str(exc)) from exc
    if record['snapshotVersion']!=pointer['version'] or record['recordId']!=pointer.get('recordId'): raise StoreError('快照身份/版本不匹配')
    return record,pointer


def load(authorized_root,directory):
    with safe_directory(authorized_root,directory) as fd:
        record,_=load_at(fd)
        if record is None: raise StoreError('没有已提交版本；临时文件不能作为恢复成果')
        return record


def save(authorized_root,directory,record,expected_version):
    checked(record)
    with safe_directory(authorized_root,directory,create=True) as fd:
        try: lock=os.open('.writer.lock',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
        except FileExistsError: raise Conflict('已有写入锁；先确认旧写入进程已结束，再人工移除锁') from None
        try:
            with os.fdopen(lock,'w') as stream:
                stream.write(str(os.getpid()));stream.flush();os.fsync(stream.fileno())
            old,_=load_at(fd);version=old['snapshotVersion'] if old else 0
            if type(expected_version) is not int or version!=expected_version: raise Conflict(f'版本冲突：期望 {expected_version}，当前 {version}')
            new=copy.deepcopy(record)
            if old and record['snapshotVersion']!=expected_version: raise Conflict('输入快照基准与写前版本不一致')
            if old: transition(old,new)
            elif record['snapshotVersion']!=1 or record['previousVersion'] is not None: raise StoreError('首次保存必须是独立初版')
            snapshots=snapshot_directory(fd,create=True)
            try:
                numbers=[int(m.group(1)) for name in os.listdir(snapshots) if (m:=re.fullmatch(r'snapshot-([0-9]+)\.json',name))]
                new['snapshotVersion']=max([version]+numbers)+1
                new['previousVersion']=version or None;new['savedAt']=now();checked(new)
                data=encode(new);name=f"snapshot-{new['snapshotVersion']:08d}.json"
                atomic_write(snapshots,name,data)
                # 写完后重新读取和校验，然后才发布指针。
                written=read_file(snapshots,name)
                if written!=data: raise StoreError('快照写入不完整')
                checked(json.loads(written))
            finally: os.close(snapshots)
            pointer=dict(file=name,version=new['snapshotVersion'],recordId=new['recordId'],digest=digest(data))
            atomic_write(fd,'CURRENT.json',encode(pointer))
            return new
        finally:
            os.unlink('.writer.lock',dir_fd=fd)
            os.fsync(fd)


def current_entries(record):
    result={}
    for e in record['entries']:
        if e['id'] not in result or e['version']>result[e['id']]['version']: result[e['id']]=e
    return list(result.values())


def summaries(record,sha):
    header=f"记录 {record['recordId']}；版本 {record['snapshotVersion']}；SHA-256 {sha}\n\n"
    goal=record['project']['goal']; goaltext=goal['value'] or ('未知：'+goal['reason'])
    entries=current_entries(record)
    connections=[e for e in entries if e['kind']=='connection']
    plans=[e for e in entries if e['kind']=='plan']
    review={ref for impact in record['impacts'] if impact['status']=='review' for ref in impact['entryRefs']}
    overview='# 项目工作摘要\n\n'+header+f"目标：{goaltext}；来源：{', '.join(goal['sourceRefs'])}\n\n当前目标：{record['session']['goal']}\n\n范围：{record['session']['scope']}\n\n"
    overview+='## 模块索引\n\n'
    active=record['session']['activeModuleIds']
    for m in record['modules']:
        rel=f"；关联模块：{m['relatedModuleIds']}" if m['relatedModuleIds'] else ''
        overview+=f"- {m['id']} / {m['name']} [{m['status']}] {'（当前）' if m['id'] in active else ''}：{m['purpose']}；边界：{m['boundary']}；依据：{m['basis']}{rel}\n"
    overview+='\n## 跨模块关联映射\n\n'
    if connections:
        for e in connections:
            key=f"{e['id']}@{e['version']}"
            overview+=f"- {key} [connection] (主模块 {e['moduleId']}；关联模块 {e['relatedModuleIds'] or '无'}；关联条目 {e['relatedEntryRefs'] or '无'}) {e['statement']}；范围 {e['scope']}；校对 {e['review']['status']}；来源 {e['sourceRefs']}{'；需复核' if key in review else ''}\n"
    else:
        overview+='- 暂无已记录的跨模块关联映射条目\n'
    overview+='\n## 项目阶段与规划\n\n'
    if plans:
        for e in plans:
            key=f"{e['id']}@{e['version']}"
            overview+=f"- {key} [plan] (主模块 {e['moduleId']}；关联模块 {e['relatedModuleIds'] or '无'}；关联条目 {e['relatedEntryRefs'] or '无'}) {e['statement']}；范围 {e['scope']}；校对 {e['review']['status']}；来源 {e['sourceRefs']}{'；需复核' if key in review else ''}\n"
    else:
        overview+='- 暂无已记录的项目阶段与规划条目\n'
    overview+='\n## 当前条目\n\n'
    for e in entries:
        key=f"{e['id']}@{e['version']}"
        overview+=f"- {key} [{e['kind']}] ({e['moduleId']}) {e['statement']}；关联模块 {e['relatedModuleIds'] or '无'}；关联条目 {e['relatedEntryRefs'] or '无'}；校对 {e['review']['status']}；来源 {e['validity']['status']}；冻结 {e['freezeRefs'] or '无'}{'；需复核' if key in review else ''}\n"
        for field,label in [('implementation','实现'),('usage','使用'),('planning','规划')]:
            value=e[field];overview+=f"  - {label}：{value['value'] or ('未知：'+value['reason'])}；范围 {value['scope']}；来源 {value['sourceRefs']}\n"
    handoff='# 接续入口\n\n'+header+f"项目：{record['project']['name']}\n\n当前目标：{record['session']['goal']}\n\n本轮交接范围：{record['handoff']['scope']}\n\n"
    handoff+='## 三项业务成果定位\n\n'
    agreed=[m['id'] for m in record['modules'] if m['status']=='agreed']
    candidates=[m['id'] for m in record['modules'] if m['status']=='candidate']
    retired=[m['id'] for m in record['modules'] if m['status']=='retired']
    conn_items=[f"{e['id']}@{e['version']} -> {[e['moduleId']]+e['relatedModuleIds']}" for e in connections]
    plan_items=[f"{e['id']}@{e['version']} -> {[e['moduleId']]+e['relatedModuleIds']} (前置/关联 {e['relatedEntryRefs'] or '无'})" for e in plans]
    handoff+=f"- 模块划分：已确定 {agreed or '无'}；候选待校对 {candidates or '无'}；已退役 {retired or '无'}\n"
    handoff+=f"- 跨模块关联映射：{conn_items or '无'}\n"
    handoff+=f"- 项目阶段与规划：{plan_items or '无'}\n\n"
    handoff+='## 已答与开放问题\n\n'
    for q in record['questions']:
        answer=q['answer'];handoff+=f"- {q['id']} [{q['status']}] {q['question']}；范围 {q['scope']}；答案 {answer['value'] or ('未知：'+answer['reason'])}；依据 {answer['sourceRefs']}；下一步 {q['next']}\n"
    handoff+='\n## 冻结基准（历史版本不等于当前有效）\n\n'
    for f in record['freezes']: handoff+=f"- {f['id']}：{f['entryRefs']}；确认 {f['confirmationRef']}；范围 {f['scope']}；限制 {f['limitations']}\n"
    handoff+='\n## 需复核\n\n'
    for impact in record['impacts']:
        if impact['status']=='review': handoff+=f"- {impact['id']}：{impact['entryRefs']}；{impact['reason']}；来源 {impact['sourceRefs']}\n"
    handoff+='\n## 输入定位与限制\n\n'
    for inp in record['inputs']: handoff+=f"- {inp['id']}：{inp['locator']}；{inp['identity']}；{inp['access']}/{inp['validity']['status']}；结果 {inp['result']}；限制 {inp['limitations']}\n"
    handoff+='\n## 下一步\n\n'+''.join('- '+s+'\n' for s in record['handoff']['next'])
    handoff+='\n## 限制与验收\n\n'+''.join('- '+s+'\n' for s in record['handoff']['limitations'])
    handoff+='- 工作记录属于第二模块过程记录，不直接等同第三模块标准理解模型，也不自动批准第四模块正式文档表达。\n'
    handoff+='- 合成角色：'+str(record['synthetic'])+'\n'
    for layer,check in record['checks'].items(): handoff+=f"- {layer}: {check['status']}；{check['source']}；{check['reason']}\n"
    return {'overview.md':overview,'handoff.md':handoff}


def render(authorized_root,directory):
    with safe_directory(authorized_root,directory) as fd:
        record,pointer=load_at(fd)
        if record is None: raise StoreError('没有已提交版本')
        result=summaries(record,pointer['digest'])
        for name,content in result.items(): atomic_write(fd,name,content.encode('utf-8'))
        return pointer


def summary_status(authorized_root,directory):
    with safe_directory(authorized_root,directory) as fd:
        record,pointer=load_at(fd)
        if record is None: raise StoreError('没有已提交版本')
        expected=summaries(record,pointer['digest']);status={}
        for name,content in expected.items():
            try: status[name]=read_file(fd,name)==content.encode('utf-8')
            except StoreError: status[name]=False
        return dict(version=record['snapshotVersion'],current=status)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['save','load','render','summary-status']);parser.add_argument('directory')
    parser.add_argument('--authorized-root',required=True);parser.add_argument('--record');parser.add_argument('--expected-version',type=int)
    args=parser.parse_args()
    try:
        if args.action=='save':
            if not args.record or args.expected_version is None: parser.error('save 需要 --record 和 --expected-version')
            record=json.loads(Path(args.record).read_text(encoding='utf-8'))
            result=save(args.authorized_root,args.directory,record,args.expected_version)
            result=dict(savedVersion=result['snapshotVersion'],recordId=result['recordId'])
        elif args.action=='load': result=load(args.authorized_root,args.directory)
        elif args.action=='render': result=render(args.authorized_root,args.directory)
        else: result=summary_status(args.authorized_root,args.directory)
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except (ValueError,OSError) as exc:
        print(json.dumps(dict(error=str(exc),saved=False,recovery='重新 load 确认最后持久版本；不采用临时文件'),ensure_ascii=False));return 1

if __name__=='__main__': raise SystemExit(main())
