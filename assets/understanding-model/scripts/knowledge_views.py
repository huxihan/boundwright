"""局部知识视图与第四模块单轨语义投影；只复制版本化含义，不添加布局或推论。"""
import copy
from model_common import ModelError, index, ref, require_contract
from context_package import make
from knowledge_index import RULE_VERSION


def view(model, target):
    obj = index(model).get(target)
    if obj is None:
        raise ModelError('视图引用不存在')
    name = obj.get('name') or obj.get('kind', target)
    result = make(model, '理解 ' + name, [target])
    result['kind'] = ('module-view' if 'coreRefs' in obj else 'state-machine-view' if 'states' in obj else
                      'scenario-view' if obj.get('kind') == 'scenario' else 'knowledge-view')
    return result


def classify(obj):
    if 'coreRefs' in obj:
        return 'modules'
    if 'statement' in obj:
        return 'claims'
    if 'states' in obj:
        return 'stateMachines'
    if 'locations' in obj:
        return 'architectureSmells'
    if 'fromRef' in obj:
        return 'relations'
    if obj.get('kind') == 'scenario':
        return 'scenarios'
    if obj.get('kind') == 'rule':
        return 'rules'
    return 'structure'


def projection(model, refs):
    """单轨 3.0 投影：完整承载状态机、代码三桶、四类病灶与缺口；消费方须拒绝其它契约版本。"""
    require_contract(model)
    context = make(model, '第四模块语义消费', refs, expand_modules=False)
    payload = context['payload'] or dict(objects=[], codeOwnership=dict(owned=[], sharedInfra=[], entangledDrift=[]),
                                         questions=[], evidence=None)
    values = [x['value'] for x in payload['objects']]
    groups = {k: [] for k in ('modules', 'claims', 'stateMachines', 'architectureSmells', 'relations', 'scenarios', 'rules', 'structure')}
    for obj in values:
        groups[classify(obj)].append(copy.deepcopy(obj))
    return dict(contractVersion=model['contractVersion'], projectionVersion=RULE_VERSION, model=context['model'],
                status=context['status'], includedRefs=context['includedRefs'], missing=context['missing'],
                modules=groups['modules'], codeOwnership=copy.deepcopy(payload['codeOwnership']),
                stateMachines=groups['stateMachines'], architectureSmells=groups['architectureSmells'],
                scenarios=groups['scenarios'], rules=groups['rules'], structure=groups['structure'],
                relations=groups['relations'], claims=groups['claims'],
                questions=copy.deepcopy(payload['questions']), evidence=copy.deepcopy(payload['evidence']),
                gaps=[dict(ref=ref(o), gaps=copy.deepcopy(o['gaps'])) for o in values if o['gaps']],
                limitations=['投影只表达模型语义，不包含布局坐标；不扁平化分支、未知汇合或禁止跃迁；就绪仍由当前选取范围单独判断。'])


def require_projection(value):
    """第四模块消费入口：只接受当前单轨契约投影。"""
    if not isinstance(value, dict) or value.get('contractVersion') != '3.0' or value.get('projectionVersion') != RULE_VERSION:
        raise ModelError('不支持的语义投影契约版本；第四模块只消费 3.0 单轨投影')
    return value
