"""显式创建知识候选；空字段只产生未分析缺口，不产生业务事实。"""
import copy
from validate_model import DETAILS, NEW_RELATIONS, SMELL_KINDS
from model_common import ModelError, at_path


def gap(path, reason='此项尚未整理，不能解释为不存在', *, status='not-analyzed', claim_refs=(), question_refs=()):
    return dict(path=path, status=status, reason=reason, claimRefs=list(claim_refs), questionRefs=list(question_refs))


def conformance(status='conforms', reason='', claim_refs=()):
    return dict(status=status, reason=reason, claimRefs=list(claim_refs))


def element(eid, kind, name, module_ids, claim_refs, *, definition_refs=(), details=None, aliases=(), gaps=()):
    if details is None:
        if kind == 'stage':
            raise ModelError('阶段需要显式 moduleScopes，不能推定范围')
        details = {key: [] for key in DETAILS.get(kind, {})}
    obj = dict(id=eid, version=1, kind=kind, name=name, moduleIds=list(module_ids),
               claimRefs=list(claim_refs), definitionRefs=list(definition_refs), details=copy.deepcopy(details),
               aliases=copy.deepcopy(list(aliases)), relatedRefs=[], gaps=copy.deepcopy(list(gaps)))
    required = ['definitionRefs']
    required += ['details.' + p for p in {
        'scenario': ('triggerRefs', 'actorRefs', 'preconditionRefs', 'entryStepIds', 'steps', 'links', 'outcomeRefs'),
        'rule': ('conditionRefs', 'effectRefs', 'exceptionRefs'),
    }.get(kind, ())]
    for path in required:
        if not at_path(obj, path) and not any(g['path'] == path for g in obj['gaps']):
            obj['gaps'].append(gap(path, '规则适用的例外或豁免尚未整理；此字段不描述程序抛出的异常类型，不能据此推断程序错误未知' if kind == 'rule' and path == 'details.exceptionRefs' else '此项尚未整理，不能解释为不存在'))
    return obj


def relation(rid, kind, from_ref, to_ref, module_ids, claim_refs, *, condition_refs=(), result_refs=(),
             trigger_refs=(), exception_refs=(), unknown_refs=(), roles=(), gaps=(), drift=None):
    obj = dict(id=rid, version=1, kind=kind, fromRef=from_ref, toRef=to_ref, moduleIds=list(module_ids),
               claimRefs=list(claim_refs), conditionRefs=list(condition_refs), resultRefs=list(result_refs),
               triggerRefs=list(trigger_refs), exceptionRefs=list(exception_refs), unknownRefs=list(unknown_refs),
               roles=copy.deepcopy(list(roles)), conformance=copy.deepcopy(drift or conformance()),
               gaps=copy.deepcopy(list(gaps)))
    if kind in NEW_RELATIONS and not obj['conditionRefs'] and not any(g['path'] == 'conditionRefs' for g in obj['gaps']):
        obj['gaps'].append(gap('conditionRefs'))
    return obj


def state(sid, name, kind='normal', *, parent=None, region=None, claim_refs=()):
    return dict(id=sid, name=name, kind=kind, parentStateId=parent, regionId=region, claimRefs=list(claim_refs))


def transition(tid, source, target, event, claim_refs, *, kind='allowed', guard_refs=(), effect_refs=(),
               code_unit_refs=(), unknown_refs=(), drift=None):
    return dict(id=tid, fromStateId=source, toStateId=target, eventId=event, kind=kind, guardRefs=list(guard_refs),
                effectRefs=list(effect_refs), claimRefs=list(claim_refs), codeUnitRefs=list(code_unit_refs),
                unknownRefs=list(unknown_refs), conformance=copy.deepcopy(drift or conformance()))


def state_machine(sid, kind, name, module_ids, claim_refs, *, subject_ref=None, states=(), regions=(), events=(),
                  transitions=(), not_applicable=(), invariants=(), gaps=()):
    """仅允许生命周期实体与高风险协调协议；空目标迁移自动登记未知缺口，不补造去向。"""
    if kind not in ('entity-lifecycle', 'coordination-protocol'):
        raise ModelError('状态机只用于持久生命周期实体或高风险协调协议；纯计算请记为规则或动作断言')
    obj = dict(id=sid, version=1, kind=kind, name=name, moduleIds=list(module_ids), claimRefs=list(claim_refs),
               subjectRef=subject_ref, states=copy.deepcopy(list(states)), regions=copy.deepcopy(list(regions)),
               events=copy.deepcopy(list(events)), transitions=copy.deepcopy(list(transitions)),
               notApplicable=copy.deepcopy(list(not_applicable)), invariants=copy.deepcopy(list(invariants)),
               gaps=copy.deepcopy(list(gaps)))
    paths = {g['path'] for g in obj['gaps']}
    for i, t in enumerate(obj['transitions']):
        path = f'transitions.{i}.toStateId'
        if t['kind'] == 'allowed' and t['toStateId'] is None and path not in paths:
            obj['gaps'].append(gap(path, '迁移结果尚未查明，不能画入正式路径', status='unknown', question_refs=t['unknownRefs']))
    if kind == 'entity-lifecycle' and subject_ref is None and 'subjectRef' not in paths:
        obj['gaps'].append(gap('subjectRef', '生命周期实体对象尚未建模'))
    return obj


def smell(sid, kind, module_ids, claim_refs, locations, description, *, state_machine_refs=(), heavy_dependencies=()):
    if kind not in SMELL_KINDS:
        raise ModelError('未知架构病灶类型')
    return dict(id=sid, version=1, kind=kind, moduleIds=list(module_ids), stateMachineRefs=list(state_machine_refs),
                locations=copy.deepcopy(list(locations)), heavyDependencies=list(heavy_dependencies),
                claimRefs=list(claim_refs), description=description, gaps=[])


def smell_review(status='not-analyzed', reason='尚未逐类排查该病灶，不能推定代码整洁或可轻量化验证', refs=()):
    return dict(status=status, reason=reason, refs=list(refs))


def rationale(eid, scope, layer, name, module_ids, claim_refs, *, conflict_refs=(), stale_refs=()):
    """设计脉络一环：claimRefs 为当前采信陈述；冲突与过期断言分开登记，状态由模型推导而非另存。"""
    if scope not in ('project', 'module') or layer not in ('requirement', 'solution', 'design'):
        raise ModelError('设计脉络只区分 project/module 作用范围与 requirement/solution/design 三环')
    return element(eid, 'rationale', name, module_ids, claim_refs, definition_refs=claim_refs,
                   details=dict(scope=scope, layer=layer, conflictClaimRefs=list(conflict_refs),
                                staleClaimRefs=list(stale_refs)))
