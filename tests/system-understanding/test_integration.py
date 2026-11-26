"""用合成两轮调查包贯通回答、冻结、补查、纠正、暂缓与无聊天恢复全流程单测。"""
import json
from pathlib import Path
import tempfile
import unittest

from test_contract import ROOT, example
from understanding_store import checked, load, now, render, save, summary_status
from understanding_records import add_source, answer_question, confirm, freeze, revise
from understanding_investigation import associate_response, export_followup, investigation_source, receive
from validate_understanding import validate

FIXTURES = ROOT / 'tests/system-understanding/fixtures'
B1 = FIXTURES / 'round-0001/bundle.json'
B2 = FIXTURES / 'round-0002/bundle.json'
ORIGINAL_REQUEST = json.loads(B2.read_text(encoding='utf-8'))['request']['followup'][0]


def _u(value=None, refs=None, reason='未调查或负责人未决定', scope='本轮就绪理解'):
    return dict(value=value, reason=reason if value is None else '', sourceRefs=refs or [], scope=scope, date=now())


def _owner(ident, text, intent='report'):
    return dict(
        id=ident, kind='owner', actor='预置合成负责人，非真实项目负责人', date=now(),
        scope='合成就绪校对场景', statement=text, representation='summary', synthetic=True,
        intent=intent, validity=dict(status='current', reason=''), inputRef=None, sourceRefs=[],
    )


def _entry(ident, text, refs, kind='rule'):
    return dict(
        id=ident, version=1, moduleId='readiness', kind=kind, statement=text,
        scope='合成调查范围，仅当前理解草案', sourceRefs=refs,
        implementation=_u(), usage=_u(reason='未见生产使用记录'), planning=_u(),
        review=dict(status='proposed', sourceRefs=[]),
        validity=dict(status='not-revalidated', reason='合成调查基线未重验生产'),
        freezeRefs=[], relatedEntryRefs=[], relatedModuleIds=[],
    )


def _question(ident, text, refs, route='owner', reason='存在理解缺口'):
    return dict(
        id=ident, question=text, reason=reason, impact='影响当前规则或边界解释',
        neededFrom='负责人' if route == 'owner' else '模块 1 观察', scope='本轮就绪理解',
        next='继续核对或定向补查', route=route, moduleIds=['readiness'], entryRefs=refs,
        sourceRefs=[], relatedQuestionIds=[], answer=_u(), status='open', statusReason='',
        resolutionSourceRefs=[],
    )


def run_synthetic_replay(output: Path):
    output = output.resolve()
    output.mkdir(parents=True)
    b = json.loads((ROOT / 'assets/system-understanding/contracts/examples/minimal.json').read_text(encoding='utf-8'))
    b.update(
        recordId='synthetic-commerce-understanding-replay',
        project=dict(id='commerce-api', name='commerce-api 限定范围理解', goal=_u(None, reason='调查仅覆盖启动与就绪线索')),
        session=dict(goal='理解并核对合成 readiness 行为', scope='合成调查包声明范围', activeModuleIds=[], round=1),
        sources=[
            _owner('replay-goal', '合成校对目标：先理解就绪判断；不代表真实产品目标'),
            _owner('owner-planning', '合成背景：未来增加降级方案；新功能规则尚未决定'),
        ],
        modules=[], entries=[], questions=[],
        handoff=dict(
            scope='合成材料上的局部校对',
            next=['与负责人核对运行就绪边界'],
            limitations=['全部负责人话语为预置合成角色', '影响只沿显式关系传播'],
        ),
    )
    b = receive(b, B1, 'initial')
    b = investigation_source(b, 'initial', 'observation-3', '顶层入口按 ready 返回 200/503，底层未读', '首轮入口范围', 'source-entry')
    b = investigation_source(b, 'initial', 'observation-5', '装配线索含数据库、Redis 与队列声明', '首轮装配范围', 'source-wiring')
    b['sources'].append(dict(
        id='hypothesis-rule', kind='interpretation', actor='当前 Agent', date=now(), scope='底层待补查的假设',
        statement='暂定三项依赖都需可用；不是已证实实现', representation='summary', synthetic=False, intent='report',
        validity=dict(status='not-revalidated', reason='依据是装配线索，非完整规则'), inputRef=None, sourceRefs=['source-wiring'],
    ))
    b['sources'].append(dict(
        id='hypothesis-caller', kind='interpretation', actor='当前 Agent', date=now(), scope='仅端点用途假设',
        statement='端点结果可能供调用者决定是否接入；没有实际策略证据', representation='summary', synthetic=False, intent='report',
        validity=dict(status='not-revalidated', reason='尚无实际调用者记录'), inputRef=None, sourceRefs=['source-entry'],
    ))
    for ident, name, boundary in [('readiness', '运行就绪', '就绪判断；告警处置责任待定'), ('business', '其他业务候选', '业务职责尚未调查')]:
        b['modules'].append(dict(
            id=ident, name=name, purpose='本轮拟定的能力边界' if ident == 'readiness' else '保留未调查范围',
            boundary=boundary, basis='按能力和调用关系提出，不把目录当确认模块', status='candidate',
            sourceRefs=['source-entry'],
            codeMapping=['apps/api/src/main.ts'] if ident == 'readiness' else ['packages/*'],
            relatedModuleIds=[],
        ))
    b['session']['activeModuleIds'] = ['readiness']
    b['entries'] = [
        _entry('response-mapping', '顶层 /ready 按就绪状态映射 200/503', ['source-entry']),
        _entry('rule', '待查假设：数据库、Redis、队列都须可用', ['hypothesis-rule']),
        _entry('dependent-scene', '场景假设：调用者可能依据就绪结果决定接入', ['hypothesis-caller'], 'scenario'),
        _entry('future-plan', '合成规划：未来增加降级方案', ['owner-planning'], 'plan'),
        _entry('open-feature', '新规则设计未定', ['owner-planning'], 'plan'),
    ]
    b['entries'][0]['implementation'] = _u('首包观察到入口响应分支', ['source-entry'], scope='首包读取范围')
    b['entries'][1]['implementation'] = _u(reason='首包未读底层规则，假设不等于实现')
    b['entries'][2]['relatedEntryRefs'] = ['rule@1']
    b['entries'][3]['planning'] = _u('合成规划：未来增加降级方案', ['owner-planning'])
    b['questions'] = [
        _question('question-boundary', '就绪判断和告警处置是否属于同一模块？', ['response-mapping@1']),
        _question('question-mechanism', ORIGINAL_REQUEST['question'], ['rule@1'], 'evidence', '首包 gap-1 未解决'),
        _question('question-rationale', '为什么选用这些中间件？', ['rule@1'], 'both', '已读包无决策记录'),
        _question('question-plan', '降级规划细节如何决定？', ['future-plan@1']),
        _question('question-new-rule', '新规则职责范围是什么？', ['open-feature@1']),
    ]
    directory = output / 'work'
    versions = []

    def checkpoint(record):
        expected = versions[-1] if versions else 0
        saved = save(output, directory, checked(record), expected)
        versions.append(saved['snapshotVersion'])
        return saved

    b = checkpoint(b)
    b = add_source(b, _owner('owner-boundary', '就绪判断单列；告警和其他业务边界以后确定', 'confirm'))
    b['modules'][0].update(status='agreed', sourceRefs=['source-entry', 'owner-boundary'])
    b = answer_question(b, 'question-boundary', _u('就绪判断单列，告警边界未定', ['owner-boundary']), 'resolved', ['owner-boundary'], '合成负责人限定范围确认', '同范围复用答案')
    b = add_source(b, _owner('owner-agreement', '仅认可已展示的 response-mapping@1', 'confirm'))
    b = confirm(b, ['response-mapping@1'], 'owner-agreement')
    b = add_source(b, _owner('owner-freeze', '明确冻结已展示 rule@1 理解基准和 future-plan@1 规划', 'freeze'))
    b = freeze(b, ['rule@1', 'future-plan@1'], 'owner-freeze', '已展示的两条精确版本', ['rule 是待查理解基准', '规划不表示实现', '新规则开放'])
    b = add_source(b, _owner('owner-unknown', '无历史决策记录'))
    b = answer_question(b, 'question-rationale', _u(reason='无历史决策记录', refs=['owner-unknown']), 'open', [], '保留未知', '有决策记录再补查')
    b = checkpoint(b)

    b, req = export_followup(
        b, 'question-mechanism', 'initial', ORIGINAL_REQUEST['requestId'],
        ORIGINAL_REQUEST['itemRefs'], ORIGINAL_REQUEST['gapRefs'], ORIGINAL_REQUEST['candidates'],
        ORIGINAL_REQUEST['desiredObservation'], priority=ORIGINAL_REQUEST['priority'],
    )
    assert req == ORIGINAL_REQUEST
    b = checkpoint(b)

    b = receive(b, B2, 'followup-input')
    b = associate_response(b, b['followups'][0]['id'], 'followup-input', B2)
    b['modules'][0]['codeMapping'].extend(['apps/api/src/shared/infra/health/health.service.ts'])
    b = investigation_source(b, 'followup-input', 'material-12', '后包定位 HealthService 实现文件', '代码映射范围', 'source-health-path')
    b['modules'][0]['sourceRefs'].append('source-health-path')
    for obj, source, text in [
        ('observation-8', 'source-checks', '数据库、Redis 及队列检查合取'),
        ('observation-10', 'source-exception', '超时 false；queueClient 为空时队列检查直接 true；真实注入未知'),
    ]:
        b = investigation_source(b, 'followup-input', obj, text, '补查所读分支', source)
    b = revise(
        b, 'rule@1',
        dict(
            statement='三项检查合取；queueClient 为空是代码例外；超时或失败导致不就绪',
            implementation=_u('补查支持合取、超时与空队列例外', ['source-checks', 'source-exception'], scope='已读源码分支'),
            validity=dict(status='not-revalidated', reason='合成补查基线'),
        ),
        ['source-checks', 'source-exception'],
        '补查揭示旧无例外假设不准确，需复核旧冻结及依赖场景',
    )
    b = answer_question(
        b, 'question-mechanism',
        _u('已定位三项合取、失败与超时，以及空队列例外；生产注入仍未知', ['source-checks', 'source-exception']),
        'resolved', ['source-checks', 'source-exception'], '限定为直接观察的代码规则', '真实配置注入需单独补查',
    )
    b = add_source(b, _owner('owner-correction', '纠正之前规划：优先级未定，先重新讨论'))
    b = revise(
        b, 'future-plan@1',
        dict(statement='降级方案优先级和规则待重新讨论', planning=_u(reason='负责人纠正后优先级尚未确定', refs=['owner-correction'])),
        ['owner-correction'],
        '合成负责人纠正已冻结规划，新版不自动冻结',
    )
    for q in b['questions']:
        for prior, cur in [('rule@1', 'rule@2'), ('future-plan@1', 'future-plan@2')]:
            if prior in q['entryRefs']:
                q['entryRefs'].append(cur)
    b['session']['round'] = 2
    b = checkpoint(b)

    b = add_source(b, _owner('owner-defer', '规划细节以后决定；新规则当前不回答，本轮结束'))
    b = answer_question(b, 'question-plan', _u(reason='负责人明确暂缓，细节未决定', refs=['owner-defer']), 'deferred', ['owner-defer'], '负责人明确以后决定', '不当作已解决')
    b['checks']['mechanical'] = dict(status='passed', source='合成 API 回放单测', date=now(), reason='仅验证机械记录与恢复能力')
    b = checkpoint(b)
    render(output, directory)
    return b


class IntegrationTests(unittest.TestCase):
    def test_synthetic_multi_round_replay_and_chat_free_recovery(self):
        b1_before = B1.read_bytes()
        b2_before = B2.read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory).resolve() / 'evaluation'
            record = run_synthetic_replay(out)
            self.assertEqual([], validate(record))
            self.assertEqual(5, record['snapshotVersion'])
            recovered = load(out, out / 'work')
            self.assertEqual(record, recovered)
            self.assertTrue(all(summary_status(out, out / 'work')['current'].values()))
            questions = {q['id']: q for q in recovered['questions']}
            self.assertEqual('resolved', questions['question-boundary']['status'])
            self.assertEqual('deferred', questions['question-plan']['status'])
            self.assertEqual('open', questions['question-new-rule']['status'])
            self.assertIsNone(questions['question-rationale']['answer']['value'])
            entries = {f"{e['id']}@{e['version']}": e for e in recovered['entries']}
            self.assertTrue(entries['rule@1']['freezeRefs'])
            self.assertFalse(entries['rule@2']['freezeRefs'])
            self.assertFalse(entries['response-mapping@1']['freezeRefs'])
            self.assertIsNone(entries['future-plan@2']['implementation']['value'])
            impacted = {ref for impact in recovered['impacts'] for ref in impact['entryRefs']}
            self.assertIn('dependent-scene@1', impacted)
            self.assertNotIn('response-mapping@1', impacted)
        self.assertEqual(b1_before, B1.read_bytes())
        self.assertEqual(b2_before, B2.read_bytes())

    def test_stale_cannot_be_upgraded_through_interpretation_or_entry(self):
        b = receive(example(), B2, 'stale-input', validity='stale', reason='范围已变化')
        b = investigation_source(b, 'stale-input', 'observation-8', '旧观察', '旧范围', 'stale-source')
        b['sources'][-1]['validity'] = dict(status='not-revalidated', reason='企图降格为未重验')
        self.assertTrue(any('不能升级来源' in e for e in validate(b)))
        b['sources'][-1]['validity'] = dict(status='stale', reason='范围变化')
        b['entries'][0]['implementation'].update(value='实现断言', reason='', sourceRefs=['stale-source'])
        self.assertTrue(any('不能升级条目' in e for e in validate(b)))

    def test_nested_malformed_references_are_errors_not_crashes(self):
        b = receive(example(), B1, 'input-one')
        b = investigation_source(b, 'input-one', 'observation-3', '入口观察', '旧范围', 'one-source')
        for value in [None, {}, 1, [], {'inputId': [], 'objectId': 'observation-3'}]:
            with self.subTest(value=value):
                b['sources'][-1]['inputRef'] = value
                self.assertTrue(validate(b))


if __name__ == '__main__':
    unittest.main()
