"""AI 消费分组与按需依据（纯 JSON）；只重组数据，不归纳、补写或改变确认。"""
import copy
from model_common import ModelError, digest

PROFILE = 'reader-v1'
GROUPS = ('modules', 'stateMachines', 'scenarios', 'rules', 'conceptsAndObjects', 'architectureSmells', 'relations', 'claims')


def group_of(obj):
    return ('modules' if 'coreRefs' in obj else 'claims' if 'statement' in obj else
            'stateMachines' if 'states' in obj else 'architectureSmells' if 'locations' in obj else
            'relations' if 'fromRef' in obj else 'scenarios' if obj.get('kind') == 'scenario' else
            'rules' if obj.get('kind') == 'rule' else 'conceptsAndObjects')


def from_context(context):
    """返回消费视图与外置依据；所有对象原值保留，正文只按完全相同内容去重。"""
    overview = {k: copy.deepcopy(v) for k, v in context.items() if k != 'payload'}
    overview.update(readerProfile=PROFILE, executionOrder='场景 links 与状态机 transitions 表示执行连接；定义位置不表示调用时序。')
    result = dict(overview=overview)
    result.update({g: [] for g in GROUPS})
    documents = {}

    def external(value):
        key = 'evidence-' + digest(value)
        documents[key] = dict(kind='evidence', model=context['model'], value=copy.deepcopy(value))
        return key
    payload = context['payload']
    if payload is None:
        result.update(codeOwnership=None, questions=[], impacts=[], evidence=None)
        return result, documents
    for item in payload['objects']:
        result[group_of(item['value'])].append(copy.deepcopy(item))
    result.update(codeOwnership=copy.deepcopy(payload['codeOwnership']), questions=copy.deepcopy(payload['questions']),
                  impacts=copy.deepcopy(payload['impacts']))
    ev = copy.deepcopy(payload['evidence'])
    ev['entries'] = {key: dict(readRef=external(value)) for key, value in ev['entries'].items()}
    for item in ev['sources'].values():
        # 原始定位 JSON 也作为字符串保存，不猜测或改写其内容。
        statement = item['record'].pop('statement')
        item['statementRef'] = external(statement)
    result['evidence'] = ev
    return result, documents


def restore_context(reader, documents):
    overview = copy.deepcopy(reader['overview'])
    if overview.pop('readerProfile', None) != PROFILE:
        raise ModelError('不支持的消费视图版本')
    overview.pop('executionOrder')
    if reader['evidence'] is None:
        overview['payload'] = None
        return overview
    ev = copy.deepcopy(reader['evidence'])

    def resolve(key):
        doc = documents.get(key)
        if doc is None or doc['model'] != overview['model'] or key != 'evidence-' + digest(doc['value']):
            raise ModelError('依据身份或摘要不匹配')
        return copy.deepcopy(doc['value'])
    ev['entries'] = {key: resolve(item['readRef']) for key, item in ev['entries'].items()}
    for item in ev['sources'].values():
        item['record']['statement'] = resolve(item.pop('statementRef'))
    overview['payload'] = dict(objects=sorted([copy.deepcopy(x) for g in GROUPS for x in reader[g]], key=lambda x: x['ref']),
                               codeOwnership=copy.deepcopy(reader['codeOwnership']),
                               questions=copy.deepcopy(reader['questions']), impacts=copy.deepcopy(reader['impacts']), evidence=ev)
    return overview
