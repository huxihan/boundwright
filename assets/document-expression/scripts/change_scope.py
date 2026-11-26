"""需求变更波及闭包与《受控变更施工契约包（change-control-packet）》导出。

沿 statechart-ir 中的显式跨模块关系、代码三桶归属、共享对象与状态机不变量计算确定性波及闭包；
未对齐交接或阻断 GAP 前置阻塞；L0 暂缓的邻接模块只封为黑盒禁区，不阻塞当前模块单点增量施工。
"""
import argparse
import copy
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'understanding-model/scripts'))
from understanding_model_api import ModelError, digest, encode  # noqa: E402
from governance_planner import (allowed_new_file_globs, build_test_targets, contract_targets,  # noqa: E402
                                forbidden_imports, ratchet_metadata)
from statechart_checker import Machine, completeness, explore  # noqa: E402

PACKET_VERSION = '1.0'
REQUEST_KEYS = {'id', 'moduleId', 'summary', 'stateMachineId', 'transitionIds', 'newTransitions', 'newEvents',
                'boundaryIds', 'changesHandoff'}


def module_level(ir, module_id):
    entry = next((m for m in ir['governance']['modules'] if m['moduleId'] == module_id), None)
    if not entry:
        return None, 'draft'
    decision = entry['decision']
    return decision['level'], decision['status']


def simulate(sm, new_transitions, new_events):
    """写码前 Mini-TLC：把新增迁移按 PLAN 叠加到当前状态机后重新检验，与基线比较新增风险。"""
    base = dict(copy.deepcopy(sm), transitions=copy.deepcopy(sm['transitions']))
    staged = copy.deepcopy(base)
    staged['events'] = staged['events'] + [dict(id=e['id'], name=e.get('name', e['id']), claimRefs=[]) for e in new_events]
    diag = {t['id']: t['diagnosticStatus'] for t in staged['transitions']}
    states = {s['id'] for s in staged['states']}
    events = {e['id'] for e in staged['events']}
    for t in new_transitions:
        if t['id'] in diag or t['fromStateId'] not in states or t.get('toStateId') not in states or t['eventId'] not in events:
            raise ModelError('新增迁移的身份重复，或起止状态/事件不存在：' + t['id'])
        staged['transitions'].append(dict(id=t['id'], fromStateId=t['fromStateId'], toStateId=t['toStateId'],
                                          eventId=t['eventId'], kind='allowed', guardRefs=list(t.get('guardRefs', []))))
        diag[t['id']] = 'PLAN'
    before = explore(Machine(base), {t['id']: t['diagnosticStatus'] for t in base['transitions']})
    after = explore(Machine(staged), diag)
    matrix, conflicts = completeness(Machine(staged), diag)
    old_unhandled = {(r['stateId'], c['eventId']) for r in sm['matrix'] for c in r['cells'] if c['result'] == 'UNHANDLED_GAP'}
    new_unhandled = sorted({(r['stateId'], c['eventId']) for r in matrix for c in r['cells'] if c['result'] == 'UNHANDLED_GAP'} - old_unhandled)
    findings = dict(
        newDeadlocks=sorted({d['stateId'] for d in after['deadlocks']} - {d['stateId'] for d in before['deadlocks']}),
        newViolations=sorted({v['invariantId'] for v in after['violations']} - {v['invariantId'] for v in before['violations']}),
        newUnreachable=sorted(set(after['unreachable']) - set(before['unreachable'])),
        newUnhandledCells=[dict(stateId=s, eventId=e) for s, e in new_unhandled],
        nondeterminism=[c for c in conflicts if set(c['transitionIds']) & {t['id'] for t in new_transitions}])
    failed = any(findings.values())
    return dict(check='mini-tlc', stateMachineId=sm['id'], status='failed' if failed else 'passed', findings=findings,
                limits=after['limits'], statement=after['statement'])


def compute(ir, request):
    unknown = set(request) - REQUEST_KEYS
    if unknown:
        raise ModelError('变更请求含未定义字段: ' + ', '.join(sorted(unknown)))
    req = dict(id=request.get('id') or 'chg-' + digest(request)[:12], summary=request.get('summary', ''),
               moduleId=request['moduleId'], stateMachineId=request.get('stateMachineId'),
               transitionIds=list(request.get('transitionIds', [])), newTransitions=copy.deepcopy(request.get('newTransitions', [])),
               newEvents=copy.deepcopy(request.get('newEvents', [])), boundaryIds=list(request.get('boundaryIds', [])),
               changesHandoff=bool(request.get('changesHandoff', False)))
    modules = {m['id']: m for m in ir['modules']}
    target = modules.get(req['moduleId'])
    if target is None:
        raise ModelError('变更目标模块不存在')
    if not req['summary'].strip():
        raise ModelError('变更请求须说明需求摘要')
    blockers = []
    if not target['ready']:
        blockers.append(dict(kind='module-not-ready', ref=target['id'], reason='模块理解尚未就绪，须先回模块 2/3 对齐'))
    machines = {sm['id']: sm for sm in ir['stateMachines'] if target['id'] in sm['moduleIds']}
    touched_sm = req['stateMachineId']
    if (req['transitionIds'] or req['newTransitions']) and touched_sm not in machines:
        raise ModelError('修改或新增迁移须指明目标模块内的状态机')
    sm = machines.get(touched_sm)
    if sm:
        edges = {t['id']: t for t in sm['transitions']}
        for tid in req['transitionIds']:
            if tid not in edges:
                raise ModelError('拟修改的迁移不存在: ' + tid)
            if edges[tid]['diagnosticStatus'] == 'GAP':
                blockers.append(dict(kind='blocking-gap', ref=f'{sm["id"]}#{tid}',
                                     reason='拟修改迁移仍为 GAP：' + '；'.join(edges[tid]['reasons'])))
    boundaries = {b['id']: b for b in ir['boundaries']}
    for bid in req['boundaryIds']:
        b = boundaries.get(bid)
        if b is None:
            raise ModelError('拟触及的跨模块关系不存在: ' + bid)
        if req['changesHandoff'] and (not b['aligned'] or b['diagnosticStatus'] == 'GAP'):
            blockers.append(dict(kind='unaligned-handoff', ref=bid, reason='修改尚未对齐或含阻断 GAP 的跨模块交接，须先经模块 2 校对：'
                                 + '；'.join(b['reasons'])))
    # —— 波及闭包 ——
    related = [b for b in ir['boundaries'] if target['id'] in b['moduleIds']]
    adjacent = sorted({mid for b in related for mid in b['moduleIds'] if mid != target['id']} |
                      {mid for o in ir['sharedObjects'] if target['id'] in o['moduleIds'] for mid in o['moduleIds'] if mid != target['id']})
    own = ir['ownership']
    allowed = [dict(unitId=u['id'], paths=list(u['paths']), symbols=list(u['symbols'])) for u in own['owned'] if u['moduleId'] == target['id']]
    entangled = [u for u in own['entangledDrift'] if target['id'] in u['moduleIds']]
    restricted = [dict(unitId=u['id'], paths=list(u['paths']), moduleIds=list(u['moduleIds']),
                       rule='禁止向该纠缠单元内联扩写新业务分支；只允许单行接入旁路纯单元（Sprout）') for u in entangled]
    zones = []
    for mid in adjacent:
        level, status = module_level(ir, mid)
        black_box = level == 'L0' or status == 'deferred'
        zones.append(dict(kind='module', moduleId=mid, name=modules[mid]['name'] if mid in modules else mid,
                          paths=sorted({p for u in own['owned'] if u['moduleId'] == mid for p in u['paths']}),
                          governanceLevel=level, governanceStatus=status, mode='black-box' if black_box else 'public-contract-only',
                          blocking=False,
                          reason=('L0 暂缓的未改造邻接模块：黑盒禁碰，不阻塞本次单点增量施工' if black_box else
                                  '邻接模块保护区：只能经既有公开交接契约交互，禁止越权直写其存储')))
    for o in ir['sharedObjects']:
        if target['id'] in o['moduleIds']:
            zones.append(dict(kind='shared-object', ref=o['ref'], name=o['name'], moduleIds=list(o['moduleIds']), mode='public-contract-only',
                              blocking=False, reason='共享核心对象：只经归属方聚合根公开入口修改'))
    for u in own['sharedInfra']:
        zones.append(dict(kind='shared-infra', unitId=u['id'], name=u['name'], paths=list(u['paths']), mode='call-only', blocking=False,
                          reason='共享技术底座：业务模块可单向调用，禁止在底座中引用业务实现'))
    level, status = module_level(ir, target['id'])
    gov_entry = next((m for m in ir['governance']['modules'] if m['moduleId'] == target['id']), None)
    effective_level = level or (gov_entry['recommendedLevel'] if gov_entry else 'L1')
    peer_levels = {mid: module_level(ir, mid)[0] for mid in adjacent}
    items = [i for i in ir['governance']['items'] if target['id'] in i['targetScope']['moduleIds']]
    mod_handoff = gov_entry['handoff'] if gov_entry and gov_entry.get('handoff') and level != 'L0' else None
    if mod_handoff is not None:
        new_globs = copy.deepcopy(mod_handoff['allowedNewFileGlobs'])
        banned_imports = copy.deepcopy(mod_handoff['forbiddenImports'])
        c_targets = copy.deepcopy(mod_handoff['contractTargets'])
        t_targets = copy.deepcopy(mod_handoff['testTargets'])
        model_metrics = copy.deepcopy(mod_handoff['modelMetrics'])
        file_metrics = copy.deepcopy(mod_handoff['fileMetrics'])
    else:
        new_globs = allowed_new_file_globs(target)
        banned_imports = forbidden_imports(target)
        c_targets = contract_targets(target, related, ir.get('sharedObjects', ()),
                                     level=effective_level, peer_levels=peer_levels)
        t_targets = build_test_targets(list(machines.values()), c_targets, effective_level)
        model_metrics, file_metrics = ratchet_metadata(target, items, list(machines.values()), related)
    patterns = [dict(itemId=i['id'], pattern=i['pattern'], patternName=i['patternName'], pavedRoad=i['pavedRoad']) for i in items]
    sprout_required = bool(entangled) or level == 'L1'
    sprout = dict(required=sprout_required,
                  rule='增量逻辑写入新的零依赖纯单元（Sprout），由原调用点单行接入；纯单元配毫秒级矩阵测试' if sprout_required else
                  '可在 owned 白名单内直接实现，仍须遵守模式铺装路',
                  forbidInlineInto=sorted({p for u in entangled for p in u['paths']}))
    invariants = [dict(stateMachineId=s['id'], **copy.deepcopy(inv)) for s in machines.values() for inv in s['invariants']
                  if not touched_sm or s['id'] == touched_sm]
    before = []
    if sm is not None:
        before.append(simulate(sm, req['newTransitions'], req['newEvents']))
    irdigest = digest(ir)
    acceptance = dict(
        beforeCoding=[dict(check='mini-tlc', rule='新增/修改迁移后零新增死锁、零新增不变量反例、零新增 UNHANDLED_GAP 与非确定性冲突')] + before,
        afterCoding=[dict(check='blueprint-diff', baselineIrDigest=irdigest, baselineModelDigest=ir['model']['digest'],
                          rule='新快照 statechart-ir 与基线对比 hasRegression=false（无 VERIFIED 降级、无新增越界、死锁或反例）')])
    packet = dict(packetVersion=PACKET_VERSION, kind='change-control-packet', id=req['id'], request=req,
                  ir=dict(irVersion=ir['irVersion'], model=copy.deepcopy(ir['model']), digest=irdigest),
                  status='blocked' if blockers else 'ready', blockers=blockers,
                  scope=dict(moduleId=target['id'], moduleName=target['name'], governanceLevel=level, governanceStatus=status,
                             stateMachineIds=sorted(machines) if not touched_sm else [touched_sm],
                             transitionIds=req['transitionIds'] + [t['id'] for t in req['newTransitions']]),
                  closure=dict(adjacentModuleIds=adjacent, boundaryIds=sorted(b['id'] for b in related),
                               sharedObjects=[o['ref'] for o in ir['sharedObjects'] if target['id'] in o['moduleIds']]),
                  allowedOwned=allowed, allowedNewFileGlobs=new_globs, forbiddenImports=banned_imports,
                  contractTargets=c_targets, testTargets=t_targets,
                  modelMetrics=model_metrics, fileMetrics=file_metrics,
                  restrictedEntangled=restricted, protectedZones=zones,
                  requiredPatterns=patterns, sproutEntrance=sprout, invariants=invariants, acceptance=acceptance,
                  limitations=['波及闭包只沿模型显式关系、代码归属与不变量计算；隐式耦合须另行补查。',
                               'blocked 表示须先对齐跨模块交接或补查阻断缺口，不能作为无风险单模块施工单下发。'])
    return packet


def esc(value):
    return html.escape(str(value)).replace('|', '&#124;')


def render_markdown(packet):
    p = packet
    lines = [f"# 受控变更施工契约包：{esc(p['request']['summary'])}", '',
             f"- 状态：**{p['status']}**；目标模块：{esc(p['scope']['moduleName'])}（{p['scope']['moduleId']}）；治理挡位：{p['scope']['governanceLevel'] or '未拍板'}",
             f"- 绑定模型 {p['ir']['model']['modelId']}@{p['ir']['model']['revision']}；IR 摘要 `{p['ir']['digest']}`", '']
    if p['blockers']:
        lines += ['## 前置阻塞', ''] + [f"- [{b['kind']}] {esc(b['ref'])}：{esc(b['reason'])}" for b in p['blockers']] + ['']
    lines += ['## 允许修改（owned 白名单）', ''] + [f"- {u['unitId']}：" + '、'.join(f'`{x}`' for x in u['paths']) for u in p['allowedOwned']] + ['']
    lines += ['## 允许新建路径模式（allowedNewFileGlobs）', ''] + ([f"- `{esc(g)}`" for g in p['allowedNewFileGlobs']] or ['- 无']) + ['']
    lines += ['## 纯核禁止引入依赖（forbiddenImports）', ''] + ['- ' + '、'.join(f'`{esc(dep)}`' for dep in p['forbiddenImports'])] + ['']
    lines += ['## 关联跨模块契约测试靶点（contractTargets）', ''] + (
        [f"- `{esc(c['boundaryId'])}`（`{esc(c['relationKind'])}` · 对端 `{', '.join(c['peerModuleIds'])}` · "
         f"`{c['diagnosticStatus']}` · {'必建契约测试' if c['required'] else '待对齐/按需'}）" for c in p['contractTargets']]
        or ['- 无跨模块交接关系']
    ) + ['']
    lines += ['## 受限纠缠单元（禁止内联扩写）', ''] + ([f"- {u['unitId']}：" + '、'.join(f'`{x}`' for x in u['paths']) + '；' + u['rule'] for u in p['restrictedEntangled']] or ['- 无']) + ['']
    lines += ['## 保护禁区', '', '| 类型 | 对象 | 模式 | 说明 |', '| --- | --- | --- | --- |']
    for z in p['protectedZones']:
        lines.append(f"| {z['kind']} | {esc(z.get('name') or z.get('moduleId'))} | {z['mode']} | {esc(z['reason'])} |")
    lines += ['', '## 必守设计模式与旁路生芽', '']
    lines += [f"- {esc(x['patternName'])}（{x['pattern']}）：{esc(x['pavedRoad'])}" for x in p['requiredPatterns']] or ['- 无已识别病灶处方']
    lines += [f"- Sprout：{'必须' if p['sproutEntrance']['required'] else '可选'}；{esc(p['sproutEntrance']['rule'])}"]
    lines += ['', '## 必守不变量', ''] + ([f"- {i['stateMachineId']}#{i['id']}（{i['kind']}）→ {i['targetStateId']}" for i in p['invariants']] or ['- 无']) + ['']
    lines += ['## 验收准星', '']
    for item in p['acceptance']['beforeCoding'] + p['acceptance']['afterCoding']:
        lines.append(f"- {item['check']}：{esc(item.get('rule') or item.get('statement') or item.get('status'))}" +
                     (f"（预检 {item['status']}）" if 'status' in item else ''))
    lines += ['', '## 限制', ''] + ['- ' + esc(x) for x in p['limitations']]
    return ('\n'.join(lines) + '\n').encode()


def export(ir, request):
    packet = compute(ir, request)
    return {'change-control-packet.json': encode(packet), 'change-control-packet.md': render_markdown(packet)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', required=True)
    parser.add_argument('--ir')
    parser.add_argument('--model')
    parser.add_argument('--decisions')
    parser.add_argument('--output', required=True, help='新的输出目录（必须不存在）')
    args = parser.parse_args()
    if args.ir:
        ir = json.loads(Path(args.ir).read_text())
    elif args.model:
        from statechart_checker import build_ir
        decisions = json.loads(Path(args.decisions).read_text()) if args.decisions else []
        ir = build_ir(json.loads(Path(args.model).read_text()), decisions=decisions)
    else:
        parser.error('需要 --ir 或 --model')
    files = export(ir, json.loads(Path(args.request).read_text()))
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    for name, body in files.items():
        (out / name).write_bytes(body)
    packet = json.loads(files['change-control-packet.json'])
    print(json.dumps(dict(status=packet['status'], blockers=len(packet['blockers']), output=str(out)), ensure_ascii=False))


if __name__ == '__main__':
    main()
