"""Mini-TLC：纯 Python 标准库的状态机四态诊断、State x Event 完备性矩阵与有界 BFS 反例检验。

只消费模块 3 的单轨语义投影，不猜测或补造业务语义；检验结论绑定模型摘要。
"""
import argparse
import copy
import json
import os
import re
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'understanding-model/scripts'))
from understanding_model_api import (ModelError, current, digest, encode, projection, ref,  # noqa: E402
                                     require_contract, require_projection)

IR_VERSION = '1.0'
STATUSES = ('VERIFIED', 'PLAN', 'DRIFT', 'GAP')
ALIGNMENT_STATUSES = ('ALIGNED', 'DRIFT', 'UNIMPLEMENTED', 'ORPHAN_IMPL', 'CLEANUP_PLANNED')
IMPL_ROLES = ('entrypoint', 'domain-core', 'persistence-io', 'shared-infra')
TRAVERSABLE = ('VERIFIED', 'PLAN', 'DRIFT')
MAX_CONFIGURATIONS = 20000
MAX_PINNED_ORPHANS_PER_MODULE = 3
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
        if r['kind'] == 'precedes' and source.get('kind') == 'stage' and target.get('kind') == 'stage':
            continue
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
    """对一份单轨投影执行全部检验；返回模块、边界与状态机分析（不含治理）。"""
    require_projection(proj)
    claims = {ref(c): c for c in proj['claims']}
    objects = {ref(o): o for group in ('modules', 'structure', 'scenarios', 'rules') for o in proj[group]}
    module_status = {m['id']: m['status'] for m in proj['modules']}
    machines = [analyze_machine(sm, claims, proj['codeOwnership'], proj['questions'], objects=objects)
                for sm in sorted(proj['stateMachines'], key=lambda s: s['id'])]
    return dict(stateMachines=machines, boundaries=boundaries(proj, claims, module_status))


def binding(model):
    return dict(modelId=model['modelId'], contractVersion=model['contractVersion'], revision=model['revision'], digest=digest(model))


def _infer_impl_role(unit_id, paths, symbols, bucket, explicit_role=None):
    if bucket == 'sharedInfra':
        return 'shared-infra'
    if explicit_role in IMPL_ROLES:
        return explicit_role
    joined = ' '.join([str(unit_id)] + [str(p) for p in paths] + [str(s) for s in symbols]).lower()
    if any(tok in joined for tok in ('cli', 'controller', 'handler', 'route', 'endpoint', 'server', 'main', 'view', 'app.tsx', 'mcp', 'hook', 'bootstrap')):
        return 'entrypoint'
    if any(tok in joined for tok in ('store', 'db', 'repo', 'dao', 'persist', 'storage', 'files', 'sqlite', 'cache', 'ledger')):
        return 'persistence-io'
    return 'domain-core'


def _is_cleanup_claim(claim):
    if not claim or claim['review']['status'] != 'confirmed':
        return False
    plan_val = str(claim['planning']['value'] or '').lower()
    stmt = str(claim['statement'] or '').lower()
    usage_val = str(claim['usage']['value'] or '').lower()
    plan_or_usage = f'{plan_val} {usage_val}'
    if any(kw in plan_or_usage for kw in ('清理', '废弃', '下线', '历史残留', '旧方案残留', '不再使用', 'cleanup', 'deprecated')):
        return True
    return any(kw in stmt for kw in ('待清理', '计划清理', '清理计划', '历史残留', '旧方案残留', '废弃', '下线', 'cleanup-planned', 'deprecated'))


def _orphan_options(purpose):
    return [
        dict(key='adopt', label='采纳为正式业务需求', description=f'确认「{purpose}」属于有效业务需求并纳入模块理解'),
        dict(key='refine', label='一句话微调后采纳', description='补充或修正真实业务意图后转为正式场景或规则'),
        dict(key='cleanup-planned', label='标为历史废弃待清理', description='确认为待下线的历史残留实现，保留代码定位并纳入清理计划'),
    ]


def build_understanding(model, ir, *, groups=None):
    """在不改动模块 3 单轨契约的前提下，确定性组装「先需求、后实现、双向锚定」投影与 ORPHAN_IMPL 待办。

    被设计脉络元素引用的断言只进入 `rationale` 投影，不参与需求追溯、实现锚定与计数。
    """
    rationale_refs = rationale_claim_refs(model)
    rationale_only = rationale_only_claim_refs(model)
    claims_map = {ref(c): c for c in current(model['claims'])}
    elements = current(model['elements'])
    elements_map = {ref(e): e for e in elements}
    relations = current(model['relations'])
    smells = current(model['architectureSmells'])
    questions = model.get('questions', [])
    ir_machines = {sm['id']: sm for sm in ir['stateMachines']}
    all_machines = {sm['id']: sm for sm in current(model['stateMachines'])}
    own = model['codeOwnership']

    # 汇总全局参与角色
    actors = []
    for el_obj in sorted(elements, key=lambda x: x['id']):
        if el_obj['kind'] in ('actor', 'runtime-participant'):
            desc_claims = [claims_map[r]['statement'] for r in el_obj['claimRefs'] if r in claims_map]
            actors.append(dict(
                id=el_obj['id'],
                ref=ref(el_obj),
                kind=el_obj['kind'],
                name=el_obj['name'],
                moduleIds=list(el_obj['moduleIds']),
                description=desc_claims[0] if desc_claims else el_obj['name'],
            ))

    # 收集代码单元（三桶 + 可选 code-unit 元素补充元数据）
    code_unit_elements = {e['id']: e for e in elements if e['kind'] == 'code-unit'}
    raw_units_by_id = {}
    for bucket in BUCKETS:
        for u in own[bucket]:
            el_meta = code_unit_elements.get(u['id'], {})
            details = el_meta.get('details') if isinstance(el_meta.get('details'), dict) else {}
            mids = (
                [u['moduleId']] if bucket == 'owned'
                else list(u['moduleIds']) if bucket == 'entangledDrift'
                else sorted({d['moduleId'] for d in u.get('reverseDependencies', ())})
            )
            paths = list(u.get('paths', ()))
            symbols = list(u.get('symbols', ()))
            role = _infer_impl_role(u['id'], paths, symbols, bucket, details.get('role'))
            raw_units_by_id[u['id']] = dict(
                id=u['id'],
                name=u.get('name') or el_meta.get('name') or (symbols[0] if symbols else u['id']),
                bucket=bucket,
                role=role,
                moduleIds=mids,
                paths=paths,
                symbols=symbols,
                sourceRefs=list(u.get('sourceRefs', ())),
                claimRefs=list(u.get('claimRefs', ())) + list(el_meta.get('claimRefs', ())),
                reason=u.get('reason', ''),
                reverseDependencies=list(u.get('reverseDependencies', ())),
                calls=list(details.get('calls', ())),
            )
    for eid, el_meta in sorted(code_unit_elements.items()):
        if eid in raw_units_by_id:
            continue
        details = el_meta.get('details') if isinstance(el_meta.get('details'), dict) else {}
        paths = list(details.get('paths', ()))
        symbols = list(details.get('symbols', ()))
        raw_units_by_id[eid] = dict(
            id=eid,
            name=el_meta['name'],
            bucket='owned',
            role=_infer_impl_role(eid, paths, symbols, 'owned', details.get('role')),
            moduleIds=list(el_meta['moduleIds']),
            paths=paths,
            symbols=symbols,
            sourceRefs=[],
            claimRefs=list(el_meta['claimRefs']),
            reason='',
            reverseDependencies=[],
            calls=list(details.get('calls', ())),
        )

    module_projections = []
    global_orphan_todos = []
    ready_set = set(ir['readyModuleIds'])

    for mod in ir['modules']:
        mid = mod['id']
        mod_claims = [c for k, c in claims_map.items() if mid in c['moduleIds'] and k not in rationale_only]
        mod_elements = [e for e in elements if mid in e['moduleIds']]
        mod_machines = [all_machines[sid] for sid in mod['stateMachineIds'] if sid in all_machines]
        mod_ir_machines = [ir_machines[sid] for sid in mod['stateMachineIds'] if sid in ir_machines]
        mod_smells = [s for s in smells if mid in s['moduleIds']]
        mod_relations = [r for r in relations if mid in r['moduleIds']]

        # 识别该模块内的实现单元（含模块专属、跨模块纠缠以及与本模块发生关联或共享支撑的底座单元）
        mod_units = [
            copy.deepcopy(u)
            for u in raw_units_by_id.values()
            if mid in u['moduleIds'] or (u['bucket'] == 'sharedInfra' and (not u['moduleIds'] or mid in u['moduleIds']))
        ]
        mod_unit_ids = {u['id'] for u in mod_units}
        owned_mod_units = [u for u in mod_units if u['bucket'] == 'owned' and mid in u['moduleIds']]

        # 1) 构建需求侧条目（goal -> scenario -> rule -> plan），排除未确认的候选推断（inferred/proposed 不冒充正式需求）
        requirements = []
        req_by_id = {}
        claim_to_req_ids = {}

        def _register_req(req_obj, c_refs):
            requirements.append(req_obj)
            req_by_id[req_obj['id']] = req_obj
            for cref in c_refs:
                claim_to_req_ids.setdefault(cref, []).append(req_obj['id'])

        purpose_claims = [
            claims_map[r]
            for r in mod['coverage'].get('purpose', {}).get('refs', ())
            if r in claims_map and claims_map[r]['kind'] != 'inferred'
        ]
        goal_req_id = f'goal:{mid}'
        _register_req(
            dict(
                id=goal_req_id,
                ref=mod['ref'],
                moduleId=mid,
                kind='goal',
                title=f"{mod['name']} · 模块职责目标",
                statement=purpose_claims[0]['statement'] if purpose_claims else mod['purpose'],
                steps=[],
                guardsAndExceptions=[f"职责边界：{mod['boundary']}"],
                stateMachineRefs=list(mod['stateMachineIds']),
                transitionRefs=[],
                implementedByUnitIds=[],
                alignmentStatus='ALIGNED',
                evidenceRefs=evidence_refs(purpose_claims),
                _confirmedObserved=observed(purpose_claims) and all(c['review']['status'] == 'confirmed' for c in purpose_claims) if purpose_claims else False,
            ),
            [ref(c) for c in purpose_claims],
        )

        # 场景需求（scenario 元素）
        for sc in sorted((e for e in mod_elements if e['kind'] == 'scenario'), key=lambda x: x['id']):
            sc_claims = [claims_map[r] for r in sc['claimRefs'] if r in claims_map]
            if sc_claims and all(c['kind'] == 'inferred' and c['review']['status'] != 'confirmed' for c in sc_claims):
                continue
            det = sc.get('details') or {}
            steps_out = []
            sm_refs_set = set()
            tr_refs_set = set()
            for step in det.get('steps', ()):
                actor_el = elements_map.get(step.get('actorRef', ''))
                action_cl = claims_map.get(step.get('actionRef', ''))
                sc_changes = list(step.get('stateChangeRefs', ()))
                step_sms, step_trs = [], []
                for sc_ref in sc_changes:
                    sm_part, _, tr_part = sc_ref.partition('#')
                    sm_id = sm_part.split('@')[0]
                    if sm_id:
                        sm_refs_set.add(sm_id)
                        step_sms.append(sm_id)
                    if tr_part:
                        tr_refs_set.add(tr_part)
                        step_trs.append(tr_part)
                steps_out.append(dict(
                    id=step['id'],
                    actorName=actor_el['name'] if actor_el else (step.get('actorRef') or mod['name']),
                    statement=action_cl['statement'] if action_cl else sc['name'],
                    stateChangeRefs=sc_changes,
                    stateMachineIds=step_sms,
                    transitionIds=step_trs,
                ))
            for sm in mod_machines:
                if set(sm['claimRefs']) & set(sc['claimRefs']):
                    sm_refs_set.add(sm['id'])
                    for tr in sm['transitions']:
                        if set(tr['claimRefs']) & set(sc['claimRefs']):
                            tr_refs_set.add(tr['id'])
            rule_titles = [
                elements_map[rr]['name']
                for rr in det.get('ruleRefs', ())
                if rr in elements_map
            ]
            has_obs = observed(sc_claims)
            is_conf = bool(sc_claims) and all(c['review']['status'] == 'confirmed' for c in sc_claims)
            _register_req(
                dict(
                    id=sc['id'],
                    ref=ref(sc),
                    moduleId=mid,
                    kind='scenario',
                    title=sc['name'],
                    statement=sc_claims[0]['statement'] if sc_claims else sc['name'],
                    steps=steps_out,
                    guardsAndExceptions=[f'关联规则：{t}' for t in rule_titles],
                    stateMachineRefs=sorted(sm_refs_set),
                    transitionRefs=sorted(tr_refs_set),
                    implementedByUnitIds=[],
                    alignmentStatus='ALIGNED' if (has_obs and is_conf) else 'UNIMPLEMENTED',
                    evidenceRefs=evidence_refs(sc_claims),
                    _confirmedObserved=has_obs and is_conf,
                ),
                list(sc['claimRefs']),
            )

        # 业务规则需求（rule 元素）
        for rl in sorted((e for e in mod_elements if e['kind'] == 'rule'), key=lambda x: x['id']):
            rl_claims = [claims_map[r] for r in rl['claimRefs'] if r in claims_map]
            if rl_claims and all(c['kind'] == 'inferred' and c['review']['status'] != 'confirmed' for c in rl_claims):
                continue
            det = rl.get('details') or {}
            guards_txt = []
            for label, field in (('触发/前置条件', 'conditionRefs'), ('规则结果', 'effectRefs'), ('适用例外', 'exceptionRefs')):
                for cref in det.get(field, ()):
                    if cref in claims_map:
                        guards_txt.append(f"{label}：{claims_map[cref]['statement']}")
                    elif cref in elements_map:
                        guards_txt.append(f"{label}：{elements_map[cref]['name']}")
            sm_refs_set, tr_refs_set = set(), set()
            rl_ref = ref(rl)
            for sm in mod_machines:
                for tr in sm['transitions']:
                    if rl_ref in tr['guardRefs'] or (set(tr['claimRefs']) & set(rl['claimRefs'])):
                        sm_refs_set.add(sm['id'])
                        tr_refs_set.add(tr['id'])
            has_obs = observed(rl_claims)
            is_conf = bool(rl_claims) and all(c['review']['status'] == 'confirmed' for c in rl_claims)
            _register_req(
                dict(
                    id=rl['id'],
                    ref=ref(rl),
                    moduleId=mid,
                    kind='rule',
                    title=rl['name'],
                    statement=rl_claims[0]['statement'] if rl_claims else rl['name'],
                    steps=[],
                    guardsAndExceptions=guards_txt,
                    stateMachineRefs=sorted(sm_refs_set),
                    transitionRefs=sorted(tr_refs_set),
                    implementedByUnitIds=[],
                    alignmentStatus='ALIGNED' if (has_obs and is_conf) else 'UNIMPLEMENTED',
                    evidenceRefs=evidence_refs(rl_claims),
                    _confirmedObserved=has_obs and is_conf,
                ),
                list(rl['claimRefs']),
            )

        # 补充尚未被元素包裹的规划/设计意图断言（如定时发布 PLAN 或已确认清理计划）
        covered_claim_refs = set(claim_to_req_ids)
        for cl in sorted(mod_claims, key=lambda x: x['id']):
            ckey = ref(cl)
            if ckey in covered_claim_refs or ckey in rationale_refs:
                continue
            if cl['kind'] == 'inferred' and cl['review']['status'] != 'confirmed':
                continue
            if _is_cleanup_claim(cl):
                _register_req(
                    dict(
                        id=f"plan:{cl['id']}",
                        ref=ckey,
                        moduleId=mid,
                        kind='plan',
                        title=f"清理计划 · {cl['id']}",
                        statement=cl['statement'],
                        steps=[],
                        guardsAndExceptions=[cl['planning']['value'] or '计划下线清理历史残留实现'],
                        stateMachineRefs=[],
                        transitionRefs=[],
                        implementedByUnitIds=[],
                        alignmentStatus='CLEANUP_PLANNED',
                        evidenceRefs=evidence_refs([cl]),
                        _confirmedObserved=False,
                    ),
                    [ckey],
                )
            elif cl['kind'] == 'design-intent' or cl['planning']['value'] is not None:
                sm_refs_set, tr_refs_set = set(), set()
                for sm in mod_machines:
                    for tr in sm['transitions']:
                        if ckey in tr['claimRefs']:
                            sm_refs_set.add(sm['id'])
                            tr_refs_set.add(tr['id'])
                _register_req(
                    dict(
                        id=f"plan:{cl['id']}",
                        ref=ckey,
                        moduleId=mid,
                        kind='plan',
                        title=cl['planning']['value'] or f"规划需求 · {cl['id']}",
                        statement=cl['statement'],
                        steps=[],
                        guardsAndExceptions=[],
                        stateMachineRefs=sorted(sm_refs_set),
                        transitionRefs=sorted(tr_refs_set),
                        implementedByUnitIds=[],
                        alignmentStatus='ALIGNED' if (observed([cl]) and cl['review']['status'] == 'confirmed') else 'UNIMPLEMENTED',
                        evidenceRefs=evidence_refs([cl]),
                        _confirmedObserved=observed([cl]) and cl['review']['status'] == 'confirmed',
                    ),
                    [ckey],
                )

        # 2) 建立双向锚定（Requirement <-> CodeUnit）与识别未确认推断 / 清理标记
        unit_reqs = {u['id']: set() for u in mod_units}
        unit_sms = {u['id']: set() for u in mod_units}
        unit_trs = {u['id']: set() for u in mod_units}
        unit_drift_reasons = {u['id']: [] for u in mod_units}
        unit_cleanup = {u['id']: False for u in mod_units}
        unit_inferred_claims = {u['id']: [] for u in mod_units}

        def _link_unit_to_claims(uid, c_refs, *, via_conformance=None):
            if uid not in unit_reqs:
                return
            for cref in c_refs:
                cl = claims_map.get(cref)
                if not cl or cref in rationale_only:
                    continue
                if cl['kind'] == 'inferred' or cl['review']['status'] != 'confirmed':
                    unit_inferred_claims[uid].append(cl)
                    continue
                if _is_cleanup_claim(cl):
                    unit_cleanup[uid] = True
                for rid in claim_to_req_ids.get(cref, ()):
                    unit_reqs[uid].add(rid)
            if via_conformance and via_conformance.get('status') == 'cleanup-planned':
                unit_cleanup[uid] = True
            elif via_conformance and via_conformance.get('status') == 'conflicts-intent':
                unit_drift_reasons[uid].append(f"违背需求契约：{via_conformance['reason']}")

        # 2a) 状态机迁移锚定
        ir_tr_diag = {
            (sm['id'], tr['id']): tr['diagnosticStatus']
            for sm in mod_ir_machines
            for tr in sm['transitions']
        }
        for sm in mod_machines:
            for tr in sm['transitions']:
                for uid in tr['codeUnitRefs']:
                    if uid not in unit_reqs:
                        continue
                    unit_sms[uid].add(sm['id'])
                    unit_trs[uid].add(tr['id'])
                    _link_unit_to_claims(uid, tr['claimRefs'], via_conformance=tr['conformance'])
                    for gref in tr['guardRefs']:
                        if gref in elements_map:
                            rl_id = elements_map[gref]['id']
                            if rl_id in req_by_id and req_by_id[rl_id]['_confirmedObserved']:
                                unit_reqs[uid].add(rl_id)
                        elif gref in claim_to_req_ids:
                            _link_unit_to_claims(uid, [gref])
                    # 若场景引用了本状态机或迁移，则同步建立反向锚定
                    for req_obj in requirements:
                        if req_obj['kind'] == 'scenario' and req_obj['_confirmedObserved']:
                            if sm['id'] in req_obj['stateMachineRefs'] or tr['id'] in req_obj['transitionRefs']:
                                unit_reqs[uid].add(req_obj['id'])
                    if ir_tr_diag.get((sm['id'], tr['id'])) == 'DRIFT':
                        unit_drift_reasons[uid].append(f"迁移 {sm['id']}#{tr['id']} 存在实现偏差")

        # 2b) 显式关系（implements/governs/operates-on/calls/writes/reads）锚定
        el_ref_to_unit_id = {
            ref(e): e['id']
            for e in mod_elements
            if e['kind'] == 'code-unit' and e['id'] in unit_reqs
        }
        for rel_obj in mod_relations:
            matched_uids = set()
            for endpoint in (rel_obj['fromRef'], rel_obj['toRef']):
                if endpoint in el_ref_to_unit_id:
                    matched_uids.add(el_ref_to_unit_id[endpoint])
                bare = endpoint.split('@')[0]
                if bare in unit_reqs:
                    matched_uids.add(bare)
            for uid in matched_uids:
                _link_unit_to_claims(uid, rel_obj['claimRefs'], via_conformance=rel_obj['conformance'])
                for endpoint in (rel_obj['fromRef'], rel_obj['toRef']):
                    if endpoint in elements_map and elements_map[endpoint]['id'] in req_by_id:
                        target_req = req_by_id[elements_map[endpoint]['id']]
                        if target_req['_confirmedObserved']:
                            unit_reqs[uid].add(target_req['id'])

        # 2c) 代码单元自身 claimRefs、病灶路径/符号与断言实现文本定位匹配
        for u in mod_units:
            uid = u['id']
            _link_unit_to_claims(uid, u['claimRefs'])
            u_paths = set(u['paths'])
            u_syms = {s for s in u['symbols'] if s}
            for sm_obj in mod_smells:
                loc_paths = {loc['path'] for loc in sm_obj['locations']}
                loc_syms = {loc['symbol'] for loc in sm_obj['locations'] if loc.get('symbol')}
                if (u_paths & loc_paths) or (u_syms and (u_syms & loc_syms)):
                    _link_unit_to_claims(uid, sm_obj['claimRefs'])
                    if sm_obj['kind'] == 'cross-aggregate-mutation':
                        unit_drift_reasons[uid].append(f"跨模块越权直写：{sm_obj['description']}")
            for cl in mod_claims:
                impl_txt = str(cl['implementation']['value'] or '')
                stmt_txt = str(cl['statement'] or '')
                combined_txt = f'{impl_txt} {stmt_txt}'
                if any(p and p in combined_txt for p in u_paths) or any(len(s) >= 3 and s in combined_txt for s in u_syms):
                    _link_unit_to_claims(uid, [ref(cl)])
                elif cl['id'].endswith(uid) or uid.endswith(cl['id'].replace('c-', '')):
                    _link_unit_to_claims(uid, [ref(cl)])

        # 2d) 单单元纯规则/无状态机模块：若模块唯一的 owned 单元无任何未确认推断，且模块已有已确认并具同源实现证据的业务规则/场景，则自动承接模块确认需求
        if len(owned_mod_units) == 1:
            sole = owned_mod_units[0]
            suid = sole['id']
            if not unit_reqs[suid] and not unit_inferred_claims[suid] and not unit_cleanup[suid]:
                confirmed_obs_reqs = [
                    r['id'] for r in requirements
                    if r['kind'] in ('scenario', 'rule') and r['_confirmedObserved']
                    and (not sole['sourceRefs'] or (set(sole['sourceRefs']) & set(r['evidenceRefs'])))
                ]
                if confirmed_obs_reqs:
                    unit_reqs[suid].update(confirmed_obs_reqs)
                    unit_reqs[suid].add(goal_req_id)

        # 凡已锚定任意业务场景或规则的模块专属单元，沿模块内部 calls 调用链向下游被调单元传播需求锚点，并同步归属本模块 goal
        intra_calls = {}
        for u in mod_units:
            intra_calls.setdefault(u['id'], set()).update(t for t in u['calls'] if t in mod_unit_ids)
        for rel_obj in mod_relations:
            if rel_obj['kind'] in ('calls', 'writes', 'reads', 'uses'):
                f_b = rel_obj['fromRef'].split('@')[0]
                t_b = rel_obj['toRef'].split('@')[0]
                if f_b in mod_unit_ids and t_b in mod_unit_ids and f_b != t_b:
                    intra_calls.setdefault(f_b, set()).add(t_b)
                    for u in mod_units:
                        if u['id'] == f_b and t_b not in u['calls']:
                            u['calls'].append(t_b)

        changed_prop = True
        while changed_prop:
            changed_prop = False
            for caller_id, callees in intra_calls.items():
                if not unit_reqs.get(caller_id):
                    continue
                for callee_id in callees:
                    callee_u = raw_units_by_id.get(callee_id)
                    if not callee_u or callee_u['bucket'] != 'owned' or unit_cleanup.get(callee_id):
                        continue
                    # 仅当下游没有独立的未确认推断，或下游未确认推断完全隶属上游同一澄清簇时向下传播已确认需求锚点
                    caller_inf = {ref(c) for c in unit_inferred_claims.get(caller_id, ())}
                    callee_inf = {ref(c) for c in unit_inferred_claims.get(callee_id, ())}
                    if not callee_inf or callee_inf <= caller_inf:
                        before_len = len(unit_reqs[callee_id])
                        unit_reqs[callee_id].update(unit_reqs[caller_id])
                        if len(unit_reqs[callee_id]) > before_len:
                            changed_prop = True

        for u in owned_mod_units:
            if unit_reqs[u['id']]:
                unit_reqs[u['id']].add(goal_req_id)

        # 纠缠单元与共享底座反向依赖标记 DRIFT
        for u in mod_units:
            uid = u['id']
            if u['bucket'] == 'entangledDrift':
                unit_drift_reasons[uid].append(f"跨模块职责纠缠：{u['reason']}")
            elif u['bucket'] == 'sharedInfra' and any(d['moduleId'] == mid for d in u['reverseDependencies']):
                unit_drift_reasons[uid].append('共享底座反向依赖业务模块')

        # 3) 计算每个实现单元的 AlignmentStatus 并反向回填需求 implementedByUnitIds
        implementations = []
        orphan_units = []
        role_rank = {r: idx for idx, r in enumerate(IMPL_ROLES)}
        for u in sorted(mod_units, key=lambda item: (role_rank.get(item['role'], 9), item['id'])):
            uid = u['id']
            req_ids = sorted(unit_reqs[uid])
            for rid in req_ids:
                if rid in req_by_id and uid not in req_by_id[rid]['implementedByUnitIds']:
                    req_by_id[rid]['implementedByUnitIds'].append(uid)

            if u['bucket'] == 'sharedInfra':
                align_status = 'DRIFT' if unit_drift_reasons[uid] else 'ALIGNED'
            elif unit_cleanup[uid]:
                align_status = 'CLEANUP_PLANNED'
            elif unit_drift_reasons[uid] and (req_ids or u['bucket'] == 'entangledDrift'):
                align_status = 'DRIFT'
            elif req_ids and not unit_inferred_claims[uid]:
                align_status = 'ALIGNED'
            elif req_ids and any(r != goal_req_id for r in req_ids):
                align_status = 'ALIGNED'
            else:
                align_status = 'ORPHAN_IMPL'

            reasons = list(dict.fromkeys(unit_drift_reasons[uid]))
            if align_status == 'ORPHAN_IMPL':
                reasons.append('该业务实现单元尚未挂靠任何经负责人确认的业务场景或规则')
            elif align_status == 'CLEANUP_PLANNED':
                reasons.append('负责人已确认为待下线的历史残留实现并纳入清理计划')
            elif align_status == 'ALIGNED':
                reasons.append('已锚定确认的业务需求或提供合规共享基础设施支撑')

            summary_txt = (
                unit_inferred_claims[uid][0]['statement']
                if unit_inferred_claims[uid]
                else u['reason'] or f"{u['role']} 代码单元（{', '.join(u['paths']) or uid}）"
            )
            impl_entry = dict(
                id=uid,
                moduleId=mid,
                name=u['name'],
                role=u['role'],
                bucket=u['bucket'],
                paths=list(u['paths']),
                symbols=list(u['symbols']),
                summary=summary_txt,
                callsUnitIds=[target for target in u['calls'] if target in mod_unit_ids],
                dataRefs=[],
                stateMachineIds=sorted(unit_sms[uid]),
                transitionIds=sorted(unit_trs[uid]),
                fulfillsRequirementIds=req_ids,
                alignmentStatus=align_status,
                reasons=reasons,
                orphanClusterId=None,
            )
            implementations.append(impl_entry)
            if align_status == 'ORPHAN_IMPL':
                orphan_units.append((impl_entry, unit_inferred_claims[uid]))

        # 更新需求侧最终 AlignmentStatus
        impl_status_by_id = {im['id']: im['alignmentStatus'] for im in implementations}
        for req_obj in requirements:
            req_obj.pop('_confirmedObserved', None)
            req_obj['implementedByUnitIds'] = sorted(req_obj['implementedByUnitIds'])
            if req_obj['alignmentStatus'] == 'CLEANUP_PLANNED':
                continue
            if any(impl_status_by_id.get(uid) == 'DRIFT' for uid in req_obj['implementedByUnitIds']):
                req_obj['alignmentStatus'] = 'DRIFT'
            elif req_obj['implementedByUnitIds']:
                req_obj['alignmentStatus'] = 'ALIGNED'
            elif req_obj['kind'] == 'goal' and any(r['alignmentStatus'] == 'ALIGNED' for r in requirements if r['kind'] != 'goal'):
                req_obj['alignmentStatus'] = 'ALIGNED'
            elif req_obj['alignmentStatus'] != 'ALIGNED':
                req_obj['alignmentStatus'] = 'UNIMPLEMENTED'

        # 4) 组装调用与数据流图连线（callEdges）
        call_edges = []
        seen_edges = set()

        def _add_edge(fid, tid, ekind, label, status):
            if not fid or not tid or fid == tid or (fid, tid, ekind) in seen_edges:
                return
            seen_edges.add((fid, tid, ekind))
            call_edges.append(dict(
                id=f'edge:{mid}:{fid}->{tid}:{ekind}',
                fromId=fid,
                toId=tid,
                kind=ekind,
                label=label,
                alignmentStatus=status,
            ))

        for im in implementations:
            for callee_id in im['callsUnitIds']:
                edge_st = 'ORPHAN_IMPL' if 'ORPHAN_IMPL' in (im['alignmentStatus'], impl_status_by_id.get(callee_id)) else (
                    'DRIFT' if 'DRIFT' in (im['alignmentStatus'], impl_status_by_id.get(callee_id)) else 'ALIGNED'
                )
                _add_edge(im['id'], callee_id, 'calls', '调用', edge_st)
                if callee_id not in im['callsUnitIds']:
                    im['callsUnitIds'].append(callee_id)

        for rel_obj in mod_relations:
            if rel_obj['kind'] in ('calls', 'writes', 'reads', 'handoff', 'uses', 'operates-on'):
                f_bare = rel_obj['fromRef'].split('@')[0]
                t_bare = rel_obj['toRef'].split('@')[0]
                f_id = f_bare if f_bare in impl_status_by_id else rel_obj['fromRef']
                t_id = t_bare if t_bare in impl_status_by_id else rel_obj['toRef']
                endpoint_statuses = {impl_status_by_id.get(f_id), impl_status_by_id.get(t_id)}
                if 'ORPHAN_IMPL' in endpoint_statuses:
                    st = 'ORPHAN_IMPL'
                elif rel_obj['conformance']['status'] != 'conforms' or 'DRIFT' in endpoint_statuses:
                    st = 'DRIFT'
                else:
                    st = 'ALIGNED'
                _add_edge(f_id, t_id, rel_obj['kind'], rel_obj['kind'], st)

        # 按角色分层串联同模块内部入口 -> 领域核心 -> 持久化/共享底座的默认承接链路（仅针对已对齐或漂移单元，不捏造无主实现边）
        non_orphan_by_role = {
            r: [im['id'] for im in implementations if im['role'] == r and im['alignmentStatus'] != 'ORPHAN_IMPL']
            for r in IMPL_ROLES
        }
        for up_role, down_role, rel_label in (
            ('entrypoint', 'domain-core', '调度核心逻辑'),
            ('domain-core', 'persistence-io', '读写持久层'),
            ('domain-core', 'shared-infra', '依赖公共底座'),
            ('persistence-io', 'shared-infra', '复用底座原语'),
        ):
            for up_id in non_orphan_by_role[up_role]:
                for down_id in non_orphan_by_role[down_role]:
                    _add_edge(up_id, down_id, 'calls', rel_label, 'ALIGNED')

        # 5) 将本模块 ORPHAN_IMPL 按调用边与候选推断归并为澄清待办（置顶最多 3 簇，其余折叠二级抽屉）
        orphan_ids = {im['id'] for im, _ in orphan_units}
        orphan_adj = {uid: set() for uid in orphan_ids}
        for im, _ in orphan_units:
            for callee in im['callsUnitIds']:
                if callee in orphan_ids:
                    orphan_adj[im['id']].add(callee)
                    orphan_adj[callee].add(im['id'])
        # 共享同一条候选推断 claim 的单元合并入同一待办簇
        claim_groups = {}
        for im, inf_claims in orphan_units:
            for cl in inf_claims:
                claim_groups.setdefault(ref(cl), []).append(im['id'])
        for members in claim_groups.values():
            for other in members[1:]:
                orphan_adj[members[0]].add(other)
                orphan_adj[other].add(members[0])

        visited_orphans = set()
        orphan_map = {im['id']: (im, inf_claims) for im, inf_claims in orphan_units}
        mod_orphan_todos = []
        for im, _ in orphan_units:
            seed_id = im['id']
            if seed_id in visited_orphans:
                continue
            comp_ids = []
            q_bfs = deque([seed_id])
            visited_orphans.add(seed_id)
            while q_bfs:
                cur = q_bfs.popleft()
                comp_ids.append(cur)
                for nxt in sorted(orphan_adj[cur]):
                    if nxt not in visited_orphans:
                        visited_orphans.add(nxt)
                        q_bfs.append(nxt)
            comp_impls = [orphan_map[cid][0] for cid in comp_ids]
            comp_claims = [cl for cid in comp_ids for cl in orphan_map[cid][1]]
            unique_claims = list({ref(cl): cl for cl in comp_claims}.values())
            paths = sorted({p for item in comp_impls for p in item['paths']})
            symbols = list(dict.fromkeys(s for item in comp_impls for s in item['symbols']))

            if unique_claims:
                lead_cl = unique_claims[0]
                raw_stmt = lead_cl['statement'].replace('候选推断（待确认）：', '').strip()
                inferred_purpose = raw_stmt
                ev_summary = lead_cl['implementation']['value'] or f"关联代码单元：{', '.join(comp_ids)}（{', '.join(paths)}）"
                cluster_id = lead_cl['id'][2:] if lead_cl['id'].startswith('c-') else f"orphan-{mid}-{comp_ids[0]}"
            else:
                sym_desc = ' -> '.join(symbols[:3]) or ', '.join(comp_ids)
                inferred_purpose = f"模块「{mod['name']}」中围绕 {sym_desc} 的存量实现尚未挂靠已知需求"
                ev_summary = f"涉及代码单元 {', '.join(comp_ids)}，路径：{', '.join(paths) or '未登记路径'}"
                cluster_id = f"orphan-{mid}-{comp_ids[0]}"

            matched_q = next(
                (
                    q['id']
                    for q in questions
                    if mid in q['moduleIds']
                    and q['status'] in ('open', 'deferred')
                    and (
                        (q.get('origin') and cluster_id in str(q['origin'].get('questionId', '')))
                        or any(cref in q.get('refs', ()) for cref in [ref(c) for c in unique_claims])
                    )
                ),
                None,
            )
            pinned = len(mod_orphan_todos) < MAX_PINNED_ORPHANS_PER_MODULE
            for item in comp_impls:
                item['orphanClusterId'] = cluster_id
            todo = dict(
                clusterId=cluster_id,
                moduleId=mid,
                moduleName=mod['name'],
                title=inferred_purpose,
                unitIds=comp_ids,
                paths=paths,
                symbols=symbols,
                pinned=pinned,
                questionId=matched_q,
                claimRefs=[ref(c) for c in unique_claims],
                hypothesis=dict(
                    inferredPurpose=inferred_purpose,
                    evidenceSummary=ev_summary,
                    confidenceNote='系统机械检出该实现单元缺少已确认需求锚点；以上为基础推断选项，请确认真实业务意图或标记清理。',
                ),
                options=_orphan_options(inferred_purpose),
            )
            mod_orphan_todos.append(todo)
            global_orphan_todos.append(todo)

        mod_actors = [a for a in actors if mid in a['moduleIds']]
        mod_objects = [
            dict(id=e['id'], ref=ref(e), name=e['name'], kind=e['kind'])
            for e in sorted(mod_elements, key=lambda x: x['id'])
            if e['kind'] in ('object', 'concept')
        ]
        module_projections.append(dict(
            moduleId=mid,
            moduleName=mod['name'],
            purpose=mod['purpose'],
            boundary=mod['boundary'],
            ready=mid in ready_set,
            hasStateMachine=bool(mod_ir_machines),
            stateMachineIds=[sm['id'] for sm in mod_ir_machines],
            actors=mod_actors,
            objects=mod_objects,
            requirements=requirements,
            implementations=implementations,
            callEdges=call_edges,
            orphanTodos=mod_orphan_todos,
            summary=dict(
                requirementCount=len(requirements),
                implementationCount=len(implementations),
                alignedCount=sum(r['alignmentStatus'] == 'ALIGNED' for r in requirements),
                driftCount=sum(im['alignmentStatus'] == 'DRIFT' for im in implementations),
                unimplementedCount=sum(r['alignmentStatus'] == 'UNIMPLEMENTED' for r in requirements),
                orphanCount=sum(im['alignmentStatus'] == 'ORPHAN_IMPL' for im in implementations),
                cleanupPlannedCount=sum(im['alignmentStatus'] == 'CLEANUP_PLANNED' for im in implementations),
            ),
        ))

    return dict(
        version='1.0',
        defaultEntryView=True,
        projectGoal=dict(
            statement=model['project']['goal']['value'] or '',
            reason=model['project']['goal']['reason'],
            confirmed=bool(model['project']['goal']['value']),
        ),
        actors=actors,
        modules=module_projections,
        orphanTodos=global_orphan_todos,
        rationale=build_rationale(model, ir, module_projections, groups=groups),
        summary=dict(
            totalRequirements=sum(m['summary']['requirementCount'] for m in module_projections),
            totalImplementations=sum(m['summary']['implementationCount'] for m in module_projections),
            orphanUnitCount=sum(m['summary']['orphanCount'] for m in module_projections),
            orphanTodoCount=len(global_orphan_todos),
            alignedRequirementCount=sum(m['summary']['alignedCount'] for m in module_projections),
            unimplementedRequirementCount=sum(m['summary']['unimplementedCount'] for m in module_projections),
        ),
    )


# —— 设计脉络投影（understanding.rationale）——
# 状态完全由模型推导、不另存：confirmed（采信断言均经负责人确认）、conflict（存在未判定的冲突断言）、
# inferred（含未确认的 AI 推演，即「推测脉络 · 待确认」）、pending（仅有未确认的文档声称或源码标注）、missing（无对应元素）。
# 蓝图配置只在阶段回退时提供阅读分组顺序，不新增或覆盖任何脉络陈述。
RATIONALE_LAYERS = ('requirement', 'solution', 'design')
RATIONALE_PENDING = ('inferred', 'conflict', 'pending')
DOC_SUFFIXES = ('.md', '.markdown', '.rst', '.txt', '.adoc', '.org')
PATH_PATTERN = re.compile(r'(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.[A-Za-z0-9]{1,8})(?![\w/-])')
RATIONALE_MISSING = {
    'requirement': '尚未记录这部分要解决的业务问题',
    'solution': '仓库中未找到方案线索，已调查材料也不足以推演核心思路',
    'design': '仓库中未找到设计线索，已调查材料也不足以推演关键约束',
}


def rationale_claim_refs(model):
    """被设计脉络元素引用的全部断言（采信、冲突与过期）；需求追溯与计数须排除它们。"""
    result = set()
    for e in current(model['elements']):
        if e['kind'] == 'rationale':
            d = e.get('details') or {}
            result.update(e['claimRefs'])
            result.update(d.get('conflictClaimRefs', ()))
            result.update(d.get('staleClaimRefs', ()))
    return result


def rationale_only_claim_refs(model):
    """只被设计脉络引用、未被其他语义对象使用的断言；它们不参与实现锚定，避免脉络陈述改变诊断。"""
    from understanding_model_api import required_refs
    used = set()
    for group in ('elements', 'relations', 'stateMachines', 'architectureSmells'):
        for obj in current(model[group]):
            if obj.get('kind') != 'rationale':
                used |= required_refs(obj)
    for bucket in BUCKETS:
        for unit in model['codeOwnership'][bucket]:
            used.update(unit.get('claimRefs', ()))
            for dep in unit.get('reverseDependencies', ()):
                used.update(dep.get('claimRefs', ()))
    return rationale_claim_refs(model) - used


def _text_paths(*texts):
    found = []
    for text in texts:
        for match in PATH_PATTERN.findall(str(text or '')):
            if '/' in match or match.lower().endswith(DOC_SUFFIXES):
                found.append(match)
    return list(dict.fromkeys(found))


def _is_doc_path(path):
    lower = path.lower()
    return lower.endswith(DOC_SUFFIXES) or lower.startswith(('docs/', 'doc/', 'design/', 'adr/')) or '/adr/' in lower


class _RationaleContext:
    def __init__(self, model):
        self.claims = {ref(c): c for c in model['claims']}
        self.sources = {}
        for inp in model.get('inputs', ()):
            try:
                work = json.loads(inp['content'])
            except (ValueError, TypeError, KeyError):
                continue
            for s in work.get('sources', ()):
                self.sources[f"{inp['id']}#{s['id']}"] = s

    def claim_sources(self, claim):
        refs = list(claim['sourceRefs']) + list(claim['implementation']['sourceRefs'])
        return [self.sources[r] for r in dict.fromkeys(refs) if r in self.sources]

    def source_kinds(self, claim):
        kinds = []
        for s in self.claim_sources(claim):
            if s['kind'] == 'interpretation':
                kinds.append('inference')
            elif s['kind'] == 'owner':
                kinds.append('owner')
            elif claim['implementation']['value'] is not None:
                kinds.append('code')
            else:
                paths = _text_paths(s.get('scope'), s.get('statement'))
                kinds.append('doc' if not paths or any(_is_doc_path(p) for p in paths) else 'comment')
        if claim['review']['status'] == 'confirmed':
            kinds.append('owner')
        return list(dict.fromkeys(kinds))

    def claim_paths(self, claim):
        """只从调查来源（及推演所据的调查来源）提取仓库路径；负责人陈述中的路径不作为证据定位。"""
        found = []
        refs = list(dict.fromkeys(list(claim['sourceRefs']) + list(claim['implementation']['sourceRefs'])))
        for key in refs:
            s = self.sources.get(key)
            if not s:
                continue
            if s['kind'] == 'interpretation':
                prefix = key.split('#', 1)[0]
                basis = [self.sources.get(f'{prefix}#{r}') for r in s.get('sourceRefs', ())]
                found += [x for b in basis if b and b['kind'] == 'investigation' for x in (b.get('scope'), b.get('statement'))]
            elif s['kind'] == 'investigation':
                found += [s.get('scope'), s.get('statement')]
        paths = _text_paths(*found)
        if not paths and claim['validity']['status'] == 'stale':
            paths = _text_paths(claim.get('statement'), claim['validity'].get('reason'))
        return paths

    def confirmation(self, claims):
        for claim in claims:
            for r in claim['review']['sourceRefs']:
                s = self.sources.get(r)
                if s and s['kind'] == 'owner':
                    return dict(actor=s['actor'], date=s['date'])
        return None


def _rationale_layer(ctx, element):
    d = element.get('details') or {}
    adopted = [ctx.claims[r] for r in element['claimRefs'] if r in ctx.claims]
    conflicts = [ctx.claims[r] for r in d.get('conflictClaimRefs', ()) if r in ctx.claims]
    if not adopted:
        return None
    kinds = list(dict.fromkeys(k for c in adopted for k in ctx.source_kinds(c)))
    if conflicts:
        status = 'conflict'
    elif all(c['review']['status'] == 'confirmed' for c in adopted):
        status = 'confirmed'
    elif any(c['kind'] == 'inferred' for c in adopted):
        status = 'inferred'
    else:
        status = 'pending'
    lead = adopted[0]
    if status == 'inferred':
        basis = next((s['statement'] for c in adopted for s in ctx.claim_sources(c) if s['kind'] == 'interpretation'),
                     lead.get('reason') or '')
    elif 'doc' in kinds and 'code' in kinds:
        basis = '文档与代码一致'
    elif status == 'pending':
        basis = next((s['statement'] for c in adopted for s in ctx.claim_sources(c)), '')
    elif status == 'confirmed':
        basis = '负责人已确认'
    else:
        basis = '文档与代码描述了两种不同方案，需负责人判定现行方案'
    layer = dict(targetId=element['id'], statement=lead['statement'], status=status, sourceKinds=kinds, basis=basis,
                 paths=list(dict.fromkeys(p for c in adopted for p in ctx.claim_paths(c))),
                 confirmation=ctx.confirmation(adopted) if status == 'confirmed' else None, conflict=None,
                 missingReason=None)
    if conflicts:
        doc = conflicts[0]
        layer['conflict'] = dict(doc=doc['statement'], code=lead['statement'], docPaths=ctx.claim_paths(doc),
                                 codePaths=ctx.claim_paths(lead))
    return layer


def _rationale_fixed(statement, status, kinds, basis):
    return dict(targetId=None, statement=statement, status=status, sourceKinds=list(kinds), basis=basis, paths=[],
                confirmation=None, conflict=None, missingReason=None)


def _rationale_missing(layer_name, reason=None):
    return dict(targetId=None, statement='', status='missing', sourceKinds=[], basis='', paths=[], confirmation=None,
                conflict=None, missingReason=reason or RATIONALE_MISSING[layer_name])


def _rationale_stale(ctx, element):
    result = []
    for r in (element.get('details') or {}).get('staleClaimRefs', ()):
        claim = ctx.claims.get(r)
        if claim:
            result.append(dict(targetId=element['id'], statement=claim['statement'], paths=ctx.claim_paths(claim),
                               reason=claim['validity']['reason']))
    return result


def _ordered_stages(stages, relations):
    keys = {ref(s): s for s in stages}
    edges = {k: set() for k in keys}
    indegree = {k: 0 for k in keys}
    for r in relations:
        if r['kind'] == 'precedes' and r['fromRef'] in keys and r['toRef'] in keys and r['toRef'] not in edges[r['fromRef']]:
            edges[r['fromRef']].add(r['toRef'])
            indegree[r['toRef']] += 1
    ready = sorted((k for k, n in indegree.items() if n == 0), key=lambda k: keys[k]['id'])
    ordered = []
    while ready:
        key = ready.pop(0)
        ordered.append(keys[key])
        for nxt in edges[key]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
        ready.sort(key=lambda k: keys[k]['id'])
    ordered += sorted((keys[k] for k in keys if keys[k] not in ordered), key=lambda s: s['id'])
    return ordered


def _handoff_stages(module_ids, names, relations):
    """无阶段元素与阅读分组时按模块交接拓扑分层；只用模块名，不编造阶段名称与说明。"""
    edges = set()
    for r in relations:
        if r['kind'] != 'handoff':
            continue
        src, dst = r['fromRef'].split('@')[0], r['toRef'].split('@')[0]
        if src in names and dst in names and src != dst:
            edges.add((src, dst))
    nodes = sorted({m for e in edges for m in e}, key=module_ids.index)
    indegree = {n: sum(1 for _, d in edges if d == n) for n in nodes}
    layers, placed = [], set()
    while len(placed) < len(nodes):
        layer = [n for n in nodes if n not in placed and indegree[n] == 0] or [n for n in nodes if n not in placed]
        layers.append(layer)
        placed.update(layer)
        for s, d in edges:
            if s in layer and d not in placed:
                indegree[d] -= 1
    return [dict(name='、'.join(names[m] for m in layer), summary='', moduleIds=layer) for layer in layers]


def build_rationale(model, ir, module_projections, *, groups=None):
    """确定性投影项目与各模块四环设计脉络、主干阶段、过期文档与旧方案残留清单。"""
    ctx = _RationaleContext(model)
    elements = current(model['elements'])
    relations = current(model['relations'])
    machines = current(model['stateMachines'])
    module_ids = [m['id'] for m in ir['modules']]
    by_id = {m['id']: m for m in ir['modules']}
    names = {m['id']: m['name'] for m in ir['modules']}
    scoped = {}
    for e in sorted((e for e in elements if e['kind'] == 'rationale'), key=lambda x: x['id']):
        d = e['details']
        key = ('project', None, d['layer']) if d['scope'] == 'project' else ('module', e['moduleIds'][0], d['layer'])
        scoped.setdefault(key, e)

    def layer_for(scope, mid, name):
        element = scoped.get((scope, mid, name))
        return (_rationale_layer(ctx, element) if element else None), element

    goal = model['project']['goal']
    problem, _ = layer_for('project', None, 'requirement')
    if problem is None:
        problem = (_rationale_fixed(goal['value'], 'confirmed', ['owner'], '项目目标') if goal.get('value')
                   else _rationale_missing('requirement', goal.get('reason') or None))
    approach, approach_el = layer_for('project', None, 'solution')
    project_design, project_design_el = layer_for('project', None, 'design')
    approach = approach or _rationale_missing('solution')
    project_design = project_design or _rationale_missing('design')
    project_stale = [x for el in (approach_el, project_design_el) if el for x in _rationale_stale(ctx, el)]

    stage_elements = [e for e in elements if e['kind'] == 'stage' and set(e['moduleIds']) & set(module_ids)]
    if stage_elements:
        stages = []
        for s in _ordered_stages(stage_elements, relations):
            refs = list(s.get('definitionRefs') or ()) + list(s['claimRefs'])
            summary = next((ctx.claims[r]['statement'] for r in refs if r in ctx.claims), '')
            stages.append(dict(name=s['name'], summary=summary, moduleIds=[m for m in s['moduleIds'] if m in names]))
        stage_source = 'stages'
    elif groups and any(m in names for g in groups for m in g.get('moduleIds', ())):
        stages = [dict(name=g['label'], summary='', moduleIds=[m for m in g['moduleIds'] if m in names])
                  for g in groups if any(m in names for m in g['moduleIds'])]
        stage_source = 'groups'
    else:
        stages = _handoff_stages(module_ids, names, relations)
        stage_source = 'handoff' if stages else 'none'

    projections = {p['moduleId']: p for p in module_projections}
    modules = []
    for mid in module_ids:
        requirement, _ = layer_for('module', mid, 'requirement')
        if requirement is None:
            purpose = by_id[mid]['purpose']
            agreed = by_id[mid]['status'] == 'agreed'
            requirement = (_rationale_fixed(purpose, 'confirmed' if agreed else 'pending',
                                            ['owner'] if agreed else ['inference'],
                                            '模块职责已由负责人认可' if agreed else '模块划分仍为候选，职责待负责人认可')
                           if purpose else _rationale_missing('requirement'))
        solution, solution_el = layer_for('module', mid, 'solution')
        design, design_el = layer_for('module', mid, 'design')
        stale_docs = [x for el in (solution_el, design_el) if el for x in _rationale_stale(ctx, el)]
        proj = projections.get(mid, {})
        impls = proj.get('implementations', ())
        residues = [dict(unitId=im['id'], name=im['name'], paths=list(im['paths']))
                    for im in impls if im['alignmentStatus'] == 'CLEANUP_PLANNED']
        confirmed_design = set()
        for el, layer in ((design_el, design), (project_design_el, project_design)):
            if el and layer and layer['status'] == 'confirmed' and mid in el['moduleIds']:
                confirmed_design.update(el['claimRefs'])
        drift = []
        if confirmed_design:
            for r in sorted((r for r in relations if mid in r['moduleIds']), key=lambda x: x['id']):
                c = r['conformance']
                if c['status'] == 'conflicts-intent' and set(c['claimRefs']) & confirmed_design:
                    drift.append(dict(kind='relation', id=r['id'], reason=c['reason']))
            for sm in sorted((s for s in machines if mid in s['moduleIds']), key=lambda x: x['id']):
                for t in sm['transitions']:
                    c = t['conformance']
                    if c['status'] == 'conflicts-intent' and set(c['claimRefs']) & confirmed_design:
                        drift.append(dict(kind='transition', id=f"{sm['id']}#{t['id']}", reason=c['reason']))
        modules.append(dict(
            moduleId=mid, moduleName=names[mid], requirement=requirement,
            solution=solution or _rationale_missing('solution'), design=design or _rationale_missing('design'),
            implementation=dict(unitCount=len(impls),
                                alignedCount=sum(1 for im in impls if im['alignmentStatus'] == 'ALIGNED'),
                                residues=residues, staleDocs=stale_docs, designDrift=drift)))

    layers = [problem, approach, project_design] + [m[k] for m in modules for k in RATIONALE_LAYERS]
    return dict(
        project=dict(problem=problem, approach=approach, design=project_design, stages=stages,
                     stageSource=stage_source, staleDocs=project_stale),
        modules=modules,
        summary=dict(
            pendingCount=sum(1 for x in layers if x['status'] in RATIONALE_PENDING),
            inferredCount=sum(1 for x in layers if x['status'] == 'inferred'),
            conflictCount=sum(1 for x in layers if x['status'] == 'conflict'),
            confirmedCount=sum(1 for x in layers if x['status'] == 'confirmed'),
            missingCount=sum(1 for x in layers if x['status'] == 'missing'),
            staleDocCount=len(project_stale) + sum(len(m['implementation']['staleDocs']) for m in modules),
            residueCount=sum(len(m['implementation']['residues']) for m in modules),
            driftCount=sum(len(m['implementation']['designDrift']) for m in modules)))


_PEER_ALIAS_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$')


def _validate_m4_peer_alias(value, label):
    clean = str(value or '').strip()
    if not _PEER_ALIAS_RE.fullmatch(clean):
        raise ModelError(f'{label}: 跨仓逻辑别名格式非法 ({value!r})，禁止写入路径或特殊字符')
    return clean


def _validate_m4_peer_rel_path(value, *, allow_parent, label):
    if not isinstance(value, str) or not value.strip():
        raise ModelError(f'{label}: 路径必须为非空相对路径字符串')
    clean = value.strip()
    if (
        clean.startswith('~')
        or os.path.isabs(clean)
        or re.match(r'^[A-Za-z]:', clean)
        or clean.startswith('\\\\')
    ):
        raise ModelError(f'{label}: 禁止使用本机绝对路径、~ 或盘符路径 ({value!r})')
    posix_str = clean.replace('\\', '/')
    if posix_str.startswith('/'):
        raise ModelError(f'{label}: 必须使用相对路径 ({value!r})')
    parts = [p for p in posix_str.split('/') if p not in ('', '.')]
    if not parts:
        raise ModelError(f'{label}: 相对路径不能为空 ({value!r})')
    if not allow_parent and '..' in parts:
        raise ModelError(f'{label}: 仓内契约路径禁止使用 .. 越出仓库根目录 ({value!r})')
    return '/'.join(parts)


def build_external_boundaries(peers, valid_module_ids):
    """将可选跨仓对端配置（peers.json）确定性投影为 externalBoundaries，不混入规划需求且不执行任何跨仓 IO。"""
    if not isinstance(peers, dict) or peers.get('contractVersion') != '1.0':
        raise ModelError('peers: 不支持的契约版本；第四模块只接受 contractVersion="1.0"')
    raw_repo_map = peers.get('repoMap')
    if raw_repo_map is not None:
        if not isinstance(raw_repo_map, dict):
            raise ModelError('peers.repoMap: 必须为对象')
        seen_map_aliases = set()
        for k, v in raw_repo_map.items():
            if not isinstance(k, str):
                raise ModelError('peers.repoMap: 别名键必须为字符串')
            alias = _validate_m4_peer_alias(k, 'peers.repoMap')
            if alias in seen_map_aliases:
                raise ModelError(f'peers.repoMap: 存在重复别名 {alias}')
            seen_map_aliases.add(alias)
            _validate_m4_peer_rel_path(v, allow_parent=True, label=f'peers.repoMap[{alias}]')

    raw_pubs = peers.get('publishedContracts')
    if raw_pubs is not None and not isinstance(raw_pubs, list):
        raise ModelError('peers.publishedContracts: 必须为数组')
    raw_links = peers.get('peerLinks')
    if raw_links is not None and not isinstance(raw_links, list):
        raise ModelError('peers.peerLinks: 必须为数组')

    out = []
    seen_cids = set()
    for c in raw_pubs or ():
        if not isinstance(c, dict) or not str(c.get('contractId') or '').strip() or not str(c.get('moduleId') or '').strip():
            raise ModelError('peers.publishedContracts: 缺少 contractId 或 moduleId')
        cid_str = str(c['contractId']).strip()
        if cid_str in seen_cids:
            raise ModelError(f'peers.publishedContracts: 存在重复 contractId {cid_str}')
        seen_cids.add(cid_str)
        mid = str(c['moduleId']).strip()
        if mid not in valid_module_ids:
            raise ModelError(f'peers.publishedContracts: 引用了未知的本仓模块 {mid}')
        raw_cpaths = c.get('paths')
        if raw_cpaths is not None and not isinstance(raw_cpaths, list):
            raise ModelError(f'peers.publishedContracts[{cid_str}].paths: 必须为数组')
        clean_paths = [
            _validate_m4_peer_rel_path(p, allow_parent=False, label=f'peers.publishedContracts[{cid_str}].paths')
            for p in (raw_cpaths or ())
        ]
        out.append(dict(
            id=f'pub:{cid_str}',
            direction='publishes',
            localModuleId=mid,
            contractId=cid_str,
            kind=str(c.get('kind') or 'http-api'),
            title=str(c.get('title') or cid_str),
            peerRef=None,
            status='PUBLISHED',
            paths=clean_paths,
        ))
    seen_lids = set()
    for lk in raw_links or ():
        if not isinstance(lk, dict) or not isinstance(lk.get('peerRef'), dict):
            raise ModelError('peers.peerLinks: 条目缺少 peerRef 对象')
        mid = str(lk.get('localModuleId') or '').strip()
        if mid not in valid_module_ids:
            raise ModelError(f'peers.peerLinks: 引用了未知的本仓模块 {mid}')
        pref = lk['peerRef']
        repo = _validate_m4_peer_alias(pref.get('repo'), 'peers.peerLinks.peerRef.repo')
        pmod = str(pref.get('moduleId') or '').strip()
        if not pmod:
            raise ModelError('peers.peerLinks.peerRef: 缺少 moduleId')
        cid = str(pref['contractId']).strip() if pref.get('contractId') else None
        lid = str(lk.get('linkId') or '').strip() or f'peer:{mid}:{repo}:{pmod}'
        if lid in seen_lids:
            raise ModelError(f'peers.peerLinks: 存在重复 linkId {lid}')
        seen_lids.add(lid)
        clean_ref = dict(repo=repo, moduleId=pmod)
        if cid:
            clean_ref['contractId'] = cid
        out.append(dict(
            id=lid,
            direction='consumes',
            localModuleId=mid,
            contractId=cid,
            kind=str(lk.get('kind') or 'external-contract'),
            title=str(lk.get('title') or cid or f'{repo}:{pmod}'),
            peerRef=clean_ref,
            status=str(lk.get('status') or 'DECLARED'),
            paths=[],
        ))
    return out


def build_ir(model, *, module_ids=None, decisions=(), groups=None, peers=None):
    """从模型确定性生成 statechart-ir：四态诊断、完备性矩阵、Mini-TLC 结果、L0 边界与治理处方/挡位。

    `groups` 为蓝图配置的阅读分组，仅在模型没有阶段元素时作为主干阶段的展示回退顺序。
    """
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
    ir['understanding'] = build_understanding(model, ir, groups=groups)
    from governance_planner import plan
    ir['governance'] = plan(ir, proj, decisions)
    if peers is not None:
        ir['externalBoundaries'] = build_external_boundaries(peers, {m['id'] for m in modules})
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
