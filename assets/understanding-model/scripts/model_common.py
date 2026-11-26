"""模型与表达共用的纯数据操作；不沿数据中的 locator 自动读取。"""
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

CONTRACT_VERSION = '3.0'
# 版本化、只追加的语义对象分组；其余分组为事件或可更新索引。
GROUPS = ('modules', 'claims', 'elements', 'relations', 'stateMachines', 'architectureSmells')
SEMANTIC_GROUPS = GROUPS[1:]


class ModelError(ValueError):
    pass


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else encode(value)).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def ref(obj):
    return f"{obj['id']}@{obj['version']}"


def current(objects):
    latest = {}
    for obj in objects:
        if obj['id'] not in latest or obj['version'] > latest[obj['id']]['version']:
            latest[obj['id']] = obj
    return list(latest.values())


def index(model):
    return {ref(obj): obj for group in GROUPS for obj in model[group]}


def current_refs(model):
    return {ref(obj) for group in GROUPS for obj in current(model[group])}


def group_of(model, key):
    return next((g for g in GROUPS if any(ref(o) == key for o in model[g])), None)


def reanchor_successors(model):
    """仅沿证据重锚定链把旧版本映射到当前等价版本；遇到语义修订即停止，不越过业务复核。"""
    step = {r['beforeRef']: r['afterRef'] for r in model.get('reanchors', ())}
    latest = current_refs(model)
    result = {}
    for start in step:
        node, seen = start, set()
        while node in step and node not in seen:
            seen.add(node)
            node = step[node]
        if node in latest:
            result[start] = node
    return result


def require_contract(model):
    """单轨契约：遇到非 3.0 输入立即拒绝，不做任何兼容适配。"""
    version = model.get('contractVersion') if isinstance(model, dict) else None
    if version != CONTRACT_VERSION:
        raise ModelError(f'不支持的契约版本 {version!r}；仅接受 {CONTRACT_VERSION}，旧版本不做兼容')


def filename(value):
    """业务身份不是文件路径；文件名始终由内容摘要产生。"""
    return hashlib.sha256(value.encode('utf-8')).hexdigest()[:24]


@lru_cache()
def work_validator():
    path = Path(__file__).resolve().parents[2] / 'system-understanding/scripts/validate_understanding.py'
    spec = importlib.util.spec_from_file_location('aek_work_validator', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.validate


def records(model):
    return {i['id']: json.loads(i['content']) for i in model['inputs']}


def sources(model):
    return {f'{input_id}#{s["id"]}': s for input_id, work in records(model).items() for s in work['sources']}


def qualify(value, input_id):
    """只给来源引用加包身份，保留其余语义。"""
    if isinstance(value, list):
        return [qualify(v, input_id) for v in value]
    if isinstance(value, dict):
        return {k: [f'{input_id}#{r}' for r in v] if k == 'sourceRefs' else qualify(v, input_id)
                for k, v in value.items()}
    return value


def dependencies(obj):
    """显式语义依赖；模块内容索引不把无关知识连成全局依赖。"""
    from knowledge_refs import required_refs
    return required_refs(obj)


def stage_module_refs(model, obj):
    if obj.get('kind') != 'stage':
        return set()
    modules = {m['id']: ref(m) for m in current(model['modules'])}
    return {
        modules[s['moduleId']]
        for s in obj.get('details', {}).get('moduleScopes', ())
        if s.get('moduleId') in modules
    }


def closure(model, refs):
    from knowledge_refs import constraints
    objects = index(model)
    result = set(refs)
    pending = list(refs)
    reverse = constraints(model)
    while pending:
        key = pending.pop()
        if key not in objects:
            raise ModelError(f'悬空模型引用: {key}')
        for dep in (dependencies(objects[key]) | stage_module_refs(model, objects[key]) | reverse.get(key, set())) - result:
            result.add(dep)
            pending.append(dep)
    return result


def affected(model, refs):
    from knowledge_refs import constraints
    result = set(refs)
    objects = [obj for group in SEMANTIC_GROUPS for obj in current(model[group])]
    reverse = constraints(model)
    while True:
        expanded = result | {ref(o) for o in objects if (dependencies(o) | reverse.get(ref(o), set())) & result}
        if expanded == result:
            return sorted(result)
        result = expanded


def shape(value, schema, path, errors):
    """小型严格结构校验：字典必填且无额外键；枚举/数组/可空显式声明。"""
    def fail(message):
        errors.append(f'{path}: {message}')
    if isinstance(schema, dict):
        if not isinstance(value, dict):
            fail('应为对象')
            return
        for key in value.keys() - schema.keys():
            errors.append(f'{path}.{key}: 未定义字段')
        for key, child in schema.items():
            if key not in value:
                errors.append(f'{path}.{key}: 缺少字段')
            else:
                shape(value[key], child, f'{path}.{key}', errors)
    elif isinstance(schema, tuple):
        kind, child = schema
        if kind == 'enum':
            if type(value) is not str or value not in child:
                fail('非法状态或类型')
        elif kind == 'nullable':
            if value is not None:
                shape(value, child, path, errors)
        elif type(value) is not list:
            fail('应为数组')
        else:
            for i, item in enumerate(value):
                shape(item, child, f'{path}[{i}]', errors)
    elif schema is not object and type(value) is not schema:
        fail('类型错误')


def array(schema):
    return ('array', schema)


def enum(*values):
    return ('enum', values)


def nullable(schema):
    return ('nullable', schema)


def check_stamp(value):
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).tzinfo is not None
    except (ValueError, TypeError, AttributeError):
        return False


def at_path(obj, path):
    value = obj
    for part in path.split('.'):
        if isinstance(value, list) and part.isdigit():
            value = value[int(part)]
        elif isinstance(value, dict):
            value = value[part]
        else:
            raise KeyError(path)
    return value
