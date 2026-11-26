"""Mini-TLC：纯 Python 标准库的状态机四态诊断、State x Event 完备性矩阵与有界 BFS 反例检验。

只消费模块 3 的单轨 3.0 语义投影，不猜测或补造业务语义；检验结论绑定模型摘要。
"""
import argparse
import copy
import json
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'understanding-model/scripts'))
from understanding_model_api import (ModelError, current, digest, encode, projection, ref,  # noqa: E402
                                     require_contract, require_projection)

IR_VERSION = '1.0'
STATUSES = ('VERIFIED', 'PLAN', 'DRIFT', 'GAP')
TRAVERSABLE = ('VERIFIED', 'PLAN', 'DRIFT')
MAX_CONFIGURATIONS = 20000
BUCKETS = ('owned', 'sharedInfra', 'entangledDrift')


def unit_index(ownership):
    return {u['id']: (bucket, u) for bucket in BUCKETS for u in ownership[bucket]}


def observed(claims):
    return any(c['kind'] == 'observed' or c['implementation']['value'] is not None for c in claims)


def evidence_refs(claims):
    result = []
    for c in claims:
        result += c['sourceRefs'] + c['implementation']['sourceRefs']
    return sorted(set(result))


def classify(claim_refs, claims, *, gaps=(), unknown=(), unknown_target=False, conformance=None, units=()):
    """四态确定性派生：GAP > DRIFT > VERIFIED > PLAN；不升级状态，不掩盖冲突。"""
    found = [claims[r] for r in claim_refs if r in claims]
    missing = [r for r in claim_refs if r not in claims]
    reasons = []
    if unknown_target:
        reasons.append('触发结果未知，指向显式缺口伪节点')
    reasons += ['未决缺口 ' + g['path'] for g in gaps if g['status'] != 'not-applicable']
    reasons += ['关联未决问题 ' + q for q in unknown]
    reasons += ['支持断言不在投影范围 ' + r for r in missing]
    if reasons:
        return 'GAP', reasons
    if conformance and conformance['status'] != 'conforms':
        return 'DRIFT', [f"{conformance['status']}：{conformance['reason']}"]
    drift_units = [u['id'] for bucket, u in units if bucket == 'entangledDrift']
    if drift_units:
        return 'DRIFT', ['实现位于跨模块纠缠单元 ' + '、'.join(drift_units)]
    if observed(found):
        if found and all(c['review']['status'] == 'confirmed' for c in found):
            return 'VERIFIED', ['已确认意图且具当前实现依据']
        return 'GAP', ['实现观察尚未经负责人确认，不能升级为 VERIFIED']
    return 'PLAN', ['已记录目标设计，尚无当前实现依据']


def text_of(value):
    return value.get('statement') or value.get('name') or value.get('description') or value.get('id')


class Machine:
    def __init__(self, sm):
        self.sm = sm
        self.states = {s['id']: s for s in sm['states']}
        self.events = [e['id'] for e in sm['events']]
        self.transitions = sm['transitions']
        self.children = {}
        for s in sm['states']:
            self.children.setdefault(s['parentStateId'], []).append(s)

    def ancestors(self, sid):
        result, node = [], self.states[sid]['parentStateId']
        while node is not None:
            result.append(node)
            node = self.states[node]['parentStateId']
        return result

    def descendants(self, sid):
        result, pending = set(), [sid]
        while pending:
            for child in self.children.get(pending.pop(), []):
                result.add(child['id'])
                pending.append(child['id'])
        return result

    def atomic(self):
        return [s['id'] for s in self.sm['states'] if s['kind'] in ('normal', 'terminal')]

    def rows(self):
        return [s['id'] for s in self.sm['states'] if s['kind'] == 'normal']

    def entry(self, initial_id):
        return next(t for t in self.transitions if t['fromStateId'] == initial_id)

    def initials(self, parent):
        regions = [r['id'] for r in self.sm['regions'] if r['parentStateId'] == parent] or [None]
        return [s['id'] for region in regions for s in self.children.get(parent, [])
                if s['kind'] == 'initial' and s['regionId'] == region]

    def resolve(self, target, seen=None):
        """进入目标：复合状态经各分区初始伪态落到原子状态；返回 (原子状态, 进入路径迁移)。"""
        seen = set() if seen is None else seen
        if target in seen:
            return []
        seen.add(target)
        state = self.states[target]
        if state['kind'] in ('normal', 'terminal'):
            return [(target, [])]
        if state['kind'] == 'initial':
            t = self.entry(target)
            return [(a, [t['id']] + path) for a, path in self.resolve(t['toStateId'], seen)]
        result = []
        for initial in self.initials(target):
            result += self.resolve(initial, seen)
        return result

    def effective(self, sid, event):
        """子状态显式声明优先，否则沿 parentStateId 向上继承复合状态的统一迁移或禁令。"""
        for level, node in enumerate([sid] + self.ancestors(sid)):
            found = [t for t in self.transitions if t['fromStateId'] == node and t['eventId'] == event]
            if found:
                return node, found
        return None, []


def analyze_machine(sm, claims, ownership, questions=(), objects=None):
    m = Machine(sm)
    object_map = objects or {}
    units = unit_index(ownership)
    question_ids = {q['id'] for q in questions}
    gaps_by_index = {}
    for g in sm['gaps']:
        parts = g['path'].split('.')
        if parts[0] == 'transitions' and len(parts) > 1 and parts[1].isdigit():
            gaps_by_index.setdefault(int(parts[1]), []).append(g)
    transitions = []
    diag = {}
    for i, t in enumerate(sm['transitions']):
        source = m.states[t['fromStateId']]
        if source['kind'] == 'initial':
            status, reasons = None, ['初始伪态进入']
        else:
            status, reasons = classify(t['claimRefs'], claims, gaps=gaps_by_index.get(i, ()), unknown=t['unknownRefs'],
                                       unknown_target=t['kind'] == 'allowed' and t['toStateId'] is None,
                                       conformance=t['conformance'], units=[units[u] for u in t['codeUnitRefs'] if u in units])
        diag[t['id']] = status
        related = [claims[r] for r in t['claimRefs'] + t['effectRefs'] if r in claims]
        transitions.append(dict(
            id=t['id'], fromStateId=t['fromStateId'], toStateId=t['toStateId'],
            target=t['toStateId'] if t['toStateId'] is not None or t['kind'] == 'forbidden' else 'gap:' + t['id'],
            eventId=t['eventId'], kind=t['kind'], diagnosticStatus=status, reasons=reasons,
            entry=source['kind'] == 'initial', inheritedScope=sorted(m.descendants(t['fromStateId'])) if source['kind'] == 'compound' else [],
            guardRefs=list(t['guardRefs']), effectRefs=list(t['effectRefs']), claimRefs=list(t['claimRefs']),
            guards=[dict(ref=r, text=text_of(claims.get(r) or object_map.get(r) or {'id': r})) for r in t['guardRefs']],
            claims=[dict(ref=ref(c), statement=c['statement'], kind=c['kind'], review=c['review']['status']) for c in related],
            evidenceRefs=evidence_refs(related), conformance=copy.deepcopy(t['conformance']),
            codeUnits=[dict(id=u, bucket=units[u][0], paths=list(units[u][1]['paths'])) for u in t['codeUnitRefs'] if u in units],
            gaps=copy.deepcopy(gaps_by_index.get(i, [])),
            questions=[q for q in t['unknownRefs'] if q in question_ids] + [q for g in gaps_by_index.get(i, []) for q in g['questionRefs']]))
    matrix, conflicts = completeness(m, diag)
    verification = explore(m, diag)
    summary = {s: sum(t['diagnosticStatus'] == s for t in transitions if not t['entry']) for s in STATUSES}
    summary['FORBIDDEN'] = sum(t['kind'] == 'forbidden' for t in transitions)
    cells = [c for row in matrix for c in row['cells']]
    summary['UNHANDLED_GAP'] = sum(c['result'] == 'UNHANDLED_GAP' for c in cells)
    summary.update(deadlocks=len(verification['deadlocks']), unreachable=len(verification['unreachable']),
                   counterexamples=len(verification['violations']), nondeterminism=len(conflicts))
    clean = not (summary['deadlocks'] or summary['unreachable'] or summary['counterexamples'] or summary['UNHANDLED_GAP'] or conflicts)
    return dict(id=sm['id'], ref=ref(sm), name=sm['name'], kind=sm['kind'], moduleIds=list(sm['moduleIds']),
                subjectRef=sm['subjectRef'], states=copy.deepcopy(sm['states']), regions=copy.deepcopy(sm['regions']),
                events=copy.deepcopy(sm['events']), transitions=transitions, invariants=copy.deepcopy(sm['invariants']),
                notApplicable=copy.deepcopy(sm['notApplicable']), gaps=copy.deepcopy(sm['gaps']),
                matrix=matrix, nondeterminism=conflicts, verification=verification, summary=summary,
                structurallyClean=clean)


def completeness(m, diag):
    rows, conflicts = [], []
    na = {(x['stateId'], x['eventId']): x for x in m.sm['notApplicable']}
    for sid in m.rows():
        cells = []
        for event in m.events:
            node, found = m.effective(sid, event)
            inherited = node if node not in (None, sid) else None
            if found:
                allowed = [t for t in found if t['kind'] == 'allowed']
                forbidden = [t for t in found if t['kind'] == 'forbidden']
                guards = {}
                for t in allowed:
                    guards.setdefault(tuple(sorted(t['guardRefs'])), []).append(t['id'])
                for key, ids in guards.items():
                    if len(ids) > 1:
                        conflicts.append(dict(stateId=sid, eventId=event, transitionIds=sorted(ids), guardRefs=list(key),
                                              reason='同一 (状态, 事件) 存在守卫完全相同或均无守卫的多条迁移'))
                if allowed and forbidden:
                    conflicts.append(dict(stateId=sid, eventId=event, transitionIds=sorted(t['id'] for t in found),
                                          guardRefs=[], reason='同一层级同时声明允许与禁止'))
                cells.append(dict(eventId=event, result='TRANSITION' if allowed else 'FORBIDDEN',
                                  transitionIds=[t['id'] for t in found],
                                  targets=[t['toStateId'] if t['toStateId'] is not None else 'GAP' for t in allowed],
                                  guardRefs=sorted({g for t in found for g in t['guardRefs']}),
                                  diagnostics=[diag[t['id']] for t in found], inheritedFrom=inherited))
                continue
            chain = [sid] + m.ancestors(sid)
            hit = next(((n, na[(n, event)]) for n in chain if (n, event) in na), None)
            if hit:
                cells.append(dict(eventId=event, result='NOT_APPLICABLE', transitionIds=[], targets=[], guardRefs=[],
                                  diagnostics=[], inheritedFrom=hit[0] if hit[0] != sid else None,
                                  claimRefs=list(hit[1]['claimRefs']), reason=hit[1]['reason']))
            else:
                cells.append(dict(eventId=event, result='UNHANDLED_GAP', transitionIds=[], targets=[], guardRefs=[],
                                  diagnostics=[], inheritedFrom=None))
        rows.append(dict(stateId=sid, cells=cells))
    return rows, conflicts


def explore(m, diag):
    """有界 BFS：(原子状态, 已满足守卫集合) 去重，字典序确定最短路径。"""
    watched = sorted({g for inv in m.sm['invariants'] for g in inv['requiredGuardRefs']})
    limits = []
    if m.sm['regions']:
        limits.append('正交分区按区域独立展开，不构造乘积状态空间；跨分区组合约束未检验')
    gap_edges = sorted(t['id'] for t in m.transitions if diag.get(t['id']) == 'GAP')
    if gap_edges:
        limits.append('存在 GAP 迁移，未知去向之后的状态空间未检验：' + '、'.join(gap_edges))
    top = [s['id'] for s in m.children.get(None, []) if s['kind'] == 'initial']
    if len(top) != 1:
        raise ModelError(m.sm['id'] + ': 缺少唯一初始伪态')
    starts = m.resolve(top[0])
    queue, parent, seen = deque(), {}, set()
    for atomic, path in sorted(starts):
        key = (atomic, frozenset())
        if key not in seen:
            seen.add(key)
            parent[key] = (None, dict(transitionIds=path, eventId=None, from_=top[0], to=atomic))
            queue.append(key)
    violations, violated = [], set()
    bounded = False

    def trace(key):
        steps = []
        while key is not None:
            prev, step = parent[key]
            steps.append(dict(transitionIds=step['transitionIds'], eventId=step['eventId'], fromStateId=step['from_'],
                              toStateId=step['to'], diagnostics=[diag.get(t) for t in step['transitionIds']]))
            key = prev
        return list(reversed(steps))

    def check(key):
        atomic, mask = key
        lineage = {atomic} | set(m.ancestors(atomic))
        for inv in m.sm['invariants']:
            if inv['id'] in violated or inv['targetStateId'] not in lineage:
                continue
            missing = [] if inv['kind'] == 'unreachable-state' else [g for g in inv['requiredGuardRefs'] if g not in mask]
            if inv['kind'] == 'unreachable-state' or missing:
                violated.add(inv['id'])
                steps = trace(key)
                violations.append(dict(invariantId=inv['id'], kind=inv['kind'], targetStateId=inv['targetStateId'],
                                       missingGuardRefs=missing, claimRefs=list(inv['claimRefs']),
                                       shortestCounterexample=steps,
                                       transitionIds=[t for s in steps for t in s['transitionIds']],
                                       events=[s['eventId'] for s in steps if s['eventId']]))
    while queue:
        key = queue.popleft()
        check(key)
        atomic, mask = key
        if m.states[atomic]['kind'] == 'terminal':
            continue
        for event in m.events:
            _, found = m.effective(atomic, event)
            for t in sorted(found, key=lambda x: x['id']):
                if t['kind'] != 'allowed' or diag.get(t['id']) not in TRAVERSABLE or t['toStateId'] is None:
                    continue
                gained = mask | {g for g in t['guardRefs'] if g in watched}
                for target, path in sorted(m.resolve(t['toStateId'])):
                    nxt = (target, frozenset(gained))
                    if nxt in seen:
                        continue
                    if len(seen) >= MAX_CONFIGURATIONS:
                        bounded = True
                        continue
                    seen.add(nxt)
                    parent[nxt] = (key, dict(transitionIds=[t['id']] + path, eventId=event, from_=atomic, to=target))
                    queue.append(nxt)
    if bounded:
        limits.append(f'超过 {MAX_CONFIGURATIONS} 个配置上限，搜索被截断')
    reached = {a for a, _ in seen}
    unreachable = sorted(s for s in m.atomic() if s not in reached)
    deadlocks = []
    for sid in sorted(reached):
        if m.states[sid]['kind'] != 'normal':
            continue
        exits = [t for e in m.events for t in m.effective(sid, e)[1]
                 if t['kind'] == 'allowed' and t['toStateId'] != sid]
        if not exits:
            deadlocks.append(dict(stateId=sid, reason='可达的非终态没有任何离开迁移（或仅含自环）'))
    complete = not limits
    if violations or deadlocks or unreachable:
        statement = '发现结构风险；见反例、死锁与不可达状态'
    elif complete:
        statement = '在有界状态空间内未发现死锁、不可达状态或不变量反例'
    else:
        statement = '在已知迁移范围内未发现反例；检验受限，不构成全状态空间完备证明'
    return dict(engine='mini-tlc-bfs', bound=MAX_CONFIGURATIONS, explored=len(seen), reachable=sorted(reached),
                unreachable=unreachable, deadlocks=deadlocks, violations=violations, complete=complete,
                limits=limits, statement=statement)


def boundaries(proj, claims, module_status):
    """跨模块边界关系与代码归属漂移的四态诊断。"""
    result = []
    objects = {ref(o): o for group in ('modules', 'structure', 'scenarios', 'rules') for o in proj[group]}
    for r in proj['relations']:
        if len(set(r['moduleIds'])) < 2 and r['kind'] not in ('handoff', 'writes', 'reads', 'calls', 'owns-data'):
            continue
        status, reasons = classify(r['claimRefs'], claims, gaps=r['gaps'], unknown=r['unknownRefs'], conformance=r['conformance'])
        related = [claims[c] for c in r['claimRefs'] + r['conditionRefs'] + r['resultRefs'] if c in claims]
        aligned = all(c['review']['status'] == 'confirmed' for c in related) and \
            all(module_status.get(mid) == 'agreed' for mid in r['moduleIds']) and status != 'GAP'
        source, target = objects.get(r['fromRef'], {}), objects.get(r['toRef'], {})
        result.append(dict(
            id=r['id'], ref=ref(r), kind='relation', relationKind=r['kind'], moduleIds=list(r['moduleIds']),
            fromModuleIds=source.get('moduleIds', [source.get('id')]) if source else [],
            toModuleIds=target.get('moduleIds', [target.get('id')]) if target else [],
            fromRef=r['fromRef'], toRef=r['toRef'], fromName=text_of(source) if source else r['fromRef'],
            toName=text_of(target) if target else r['toRef'], diagnosticStatus=status, reasons=reasons, aligned=aligned,
            roles=copy.deepcopy(r['roles']), conformance=copy.deepcopy(r['conformance']),
            claims=[dict(ref=ref(c), statement=c['statement'], kind=c['kind'], review=c['review']['status']) for c in related],
            conditionRefs=list(r['conditionRefs']), resultRefs=list(r['resultRefs']), evidenceRefs=evidence_refs(related),
            gaps=copy.deepcopy(r['gaps'])))
    own = proj['codeOwnership']
    for infra in own['sharedInfra']:
        for i, dep in enumerate(infra['reverseDependencies']):
            result.append(dict(
                id=f'{infra["id"]}#reverse-{i}', ref=None, kind='shared-infra-reverse', relationKind='depends-on',
                moduleIds=[dep['moduleId']], fromModuleIds=[], toModuleIds=[dep['moduleId']], fromRef=infra['id'], toRef=dep['moduleId'],
                fromName=infra['name'], toName=dep['moduleId'], diagnosticStatus='DRIFT',
                reasons=['共享底座反向依赖业务模块，违反单向依赖'], aligned=True, roles=[], conformance=None,
                claims=[dict(ref=c, statement=claims[c]['statement'], kind=claims[c]['kind'], review=claims[c]['review']['status'])
                        for c in dep['claimRefs'] if c in claims],
                conditionRefs=[], resultRefs=[], evidenceRefs=sorted(set(dep['sourceRefs'])), paths=list(infra['paths']) + [dep['path']], gaps=[]))
    for unit in own['entangledDrift']:
        result.append(dict(
            id=unit['id'], ref=None, kind='entangled-drift', relationKind='entangled', moduleIds=list(unit['moduleIds']),
            fromModuleIds=list(unit['moduleIds']), toModuleIds=list(unit['moduleIds']), fromRef=unit['id'], toRef=unit['id'],
            fromName=unit['id'], toName=unit['id'], diagnosticStatus='DRIFT', reasons=['跨模块职责纠缠：' + unit['reason']],
            aligned=True, roles=[], conformance=None,
            claims=[dict(ref=c, statement=claims[c]['statement'], kind=claims[c]['kind'], review=claims[c]['review']['status'])
                    for c in unit['claimRefs'] if c in claims],
            conditionRefs=[], resultRefs=[], evidenceRefs=sorted(set(unit['sourceRefs'])), paths=list(unit['paths']), gaps=[]))
    return sorted(result, key=lambda x: x['id'])


def check(proj):
    """对一份 3.0 投影执行全部检验；返回模块、边界与状态机分析（不含治理）。"""
    require_projection(proj)
    claims = {ref(c): c for c in proj['claims']}
    objects = {ref(o): o for group in ('modules', 'structure', 'scenarios', 'rules') for o in proj[group]}
    module_status = {m['id']: m['status'] for m in proj['modules']}
    machines = [analyze_machine(sm, claims, proj['codeOwnership'], proj['questions'], objects=objects)
                for sm in sorted(proj['stateMachines'], key=lambda s: s['id'])]
    return dict(stateMachines=machines, boundaries=boundaries(proj, claims, module_status))


def binding(model):
    return dict(modelId=model['modelId'], contractVersion=model['contractVersion'], revision=model['revision'], digest=digest(model))


def build_ir(model, *, module_ids=None, decisions=()):
    """从模型确定性生成 statechart-ir：四态诊断、完备性矩阵、Mini-TLC 结果、L0 边界与治理处方/挡位。"""
    require_contract(model)
    modules = [m for m in current(model['modules']) if m['status'] != 'retired']
    ready = {m['id'] for m in modules} if module_ids is None else set(module_ids)
    refs = sorted(ref(o) for g in ('modules', 'relations', 'stateMachines', 'architectureSmells') for o in current(model[g]))
    proj = projection(model, refs)
    result = check(proj)
    machines = [sm for sm in result['stateMachines'] if set(sm['moduleIds']) & ready]
    objects = [dict(ref=ref(o), id=o['id'], name=o['name'], moduleIds=list(o['moduleIds']))
               for o in current(model['elements']) if o['kind'] in ('object', 'concept') and len(set(o['moduleIds'])) > 1]
    own = model['codeOwnership']
    ir = dict(irVersion=IR_VERSION, contractVersion=model['contractVersion'], model=binding(model),
              project=dict(id=model['project']['id'], name=model['project']['name']), scope=model['scope'],
              synthetic=model['synthetic'], readyModuleIds=sorted(ready), modules=[], boundaries=result['boundaries'],
              sharedObjects=objects, stateMachines=machines,
              ownership=copy.deepcopy(own),
              limitations=['四态诊断只来自模型显式断言、确认、缺口与 conformance；检验器不猜测业务语义。',
                           'Mini-TLC 为有界 BFS；存在 GAP 或正交分区时结论受限，不构成全状态空间完备证明。'])
    smells = current(model['architectureSmells'])
    for m in modules:
        mine = [sm for sm in result['stateMachines'] if m['id'] in sm['moduleIds']]
        edges = [b for b in result['boundaries'] if m['id'] in b['moduleIds']]
        ir['modules'].append(dict(
            id=m['id'], ref=ref(m), name=m['name'], purpose=m['purpose'], boundary=m['boundary'], status=m['status'],
            ready=m['id'] in ready, coverage=copy.deepcopy(m['coverage']), smellReview=copy.deepcopy(m['smellReview']),
            stateMachineIds=[sm['id'] for sm in mine],
            ownership=dict(owned=[u for u in own['owned'] if u['moduleId'] == m['id']],
                           entangledDrift=[u for u in own['entangledDrift'] if m['id'] in u['moduleIds']],
                           sharedInfraReverse=[d for u in own['sharedInfra'] for d in u['reverseDependencies'] if d['moduleId'] == m['id']]),
            smells=[dict(id=s['id'], ref=ref(s), kind=s['kind'], description=s['description'],
                         locations=copy.deepcopy(s['locations']), heavyDependencies=list(s['heavyDependencies']))
                    for s in smells if m['id'] in s['moduleIds']],
            risk=dict(DRIFT=sum(sm['summary']['DRIFT'] for sm in mine) + sum(b['diagnosticStatus'] == 'DRIFT' for b in edges),
                      GAP=sum(sm['summary']['GAP'] for sm in mine) + sum(b['diagnosticStatus'] == 'GAP' for b in edges),
                      UNHANDLED_GAP=sum(sm['summary']['UNHANDLED_GAP'] for sm in mine),
                      counterexamples=sum(sm['summary']['counterexamples'] for sm in mine),
                      deadlocks=sum(sm['summary']['deadlocks'] for sm in mine),
                      unreachable=sum(sm['summary']['unreachable'] for sm in mine),
                      smells=sum(1 for s in smells if m['id'] in s['moduleIds']))))
    from governance_planner import plan
    ir['governance'] = plan(ir, proj, decisions)
    return ir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model')
    parser.add_argument('--decisions', help='负责人治理决策 JSON 数组')
    parser.add_argument('--output')
    args = parser.parse_args()
    model = json.loads(Path(args.model).read_text())
    decisions = json.loads(Path(args.decisions).read_text()) if args.decisions else []
    ir = build_ir(model, decisions=decisions)
    raw = encode(ir)
    if args.output:
        Path(args.output).write_bytes(raw)
    summary = {sm['id']: sm['summary'] for sm in ir['stateMachines']}
    print(json.dumps(dict(model=ir['model'], stateMachines=summary), ensure_ascii=False))


if __name__ == '__main__':
    main()
