"""合成正反例，不表示真实项目或独立接续验收。"""
import copy
import importlib.util
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
ASSETS=ROOT/'assets/repository-investigation'
spec=importlib.util.spec_from_file_location('validate_investigation',ASSETS/'scripts/validate_investigation.py')
validator=importlib.util.module_from_spec(spec);spec.loader.exec_module(validator)

def example(name='minimal'):
    return json.loads((ASSETS/'contracts/examples'/f'{name}.json').read_text())

class ContractTests(unittest.TestCase):
    def reject(self,b,fragment):
        errors=validator.validate(b)
        self.assertTrue(errors)
        self.assertTrue(any(fragment in e for e in errors),errors)

    def test_examples(self):
        for path in (ASSETS/'contracts/examples').glob('*.json'):
            with self.subTest(path=path.name): self.assertEqual([],validator.validate(json.loads(path.read_text())))

    def test_missing_fields(self):
        for k in validator.BUNDLE:
            b=example();del b[k]
            with self.subTest(field=k): self.reject(b,'缺少必填')

    def test_types(self):
        for val in [None,[],4,'text',True]:
            with self.subTest(value=val): self.reject(val,'应为对象')
        b=example();b['materials'][0]['reads'][0]['round']=True;self.reject(b,'整数')

    def test_version(self):
        for v in ['1.1','2.0','1','garbage']:
            b=example();b['investigation']['contractVersion']=v;self.reject(b,'不支持')

    def test_unknown_reason(self):
        b=example();b['roots'][0]['git']['reason']='';self.reject(b,'未知值')

    def test_result_and_draft(self):
        b=example();b['investigation']['result']='success';self.reject(b,'非法终结')
        b=example();b['investigation']['status']='draft';self.reject(b,'draft')
        b['investigation']['result']=None;self.assertEqual([],validator.validate(b))

    def test_duplicate_and_registry(self):
        b=example();b['observations'].append(copy.deepcopy(b['observations'][0]));self.reject(b,'重复标识')
        b=example();b['idRegistry']=[];self.reject(b,'未登记')
        b=example();b['roots'].append(copy.deepcopy(b['roots'][0]));self.reject(b,'重复 rootId')

    def test_paths(self):
        for path in ['../private','/etc/passwd','x//y','x/./y','x/../y','x\\y']:
            b=example();b['materials'][0]['path']=path;self.reject(b,'相对路径')

    def test_ranges_and_digest(self):
        for val in [[0,1],[2,1],[1],[1,2,3]]:
            b=example();b['materials'][0]['reads'][0]['visibleRange']=val;self.reject(b,'范围')
        b=example();b['materials'][0]['reads'][0]['digest']='not-a-hash';self.reject(b,'SHA-256')

    def test_full_requires_receipt(self):
        b=example();b['materials'][0]['reads']=[];self.reject(b,'全文状态')
        b=example();b['materials'][0]['reads'][0]['truncated']=True;self.reject(b,'全文必须')

    def test_four_facets(self):
        b=example();b['technicalProfile']['facets'].pop();self.reject(b,'四类')

    def test_limited_not_completed(self):
        b=example();b['coverage']['limitations']=['读取受限'];self.reject(b,'限制')

    def test_dangling_and_unread(self):
        b=example();b['observations'][0]['readRefs']=['missing'];self.reject(b,'observation-1.readRefs')
        b=example();b['observations'][0]['readRefs']=[];self.reject(b,'不能为空')
        b=example();b['materials'][0]['reads'][0]['confirmedVisible']=False;self.reject(b,'未经确认')

    def test_resolved_needs_evidence(self):
        b=example();b['leads']=[dict(id='lead-1',reason='发现目录',target='service',question='是否接入',refs=[],status='resolved',observationRefs=[])];b['idRegistry'].append('lead-1');self.reject(b,'resolved')

    def test_stale_propagates(self):
        b=example();b['materials'][0]['reads'][0]['validity']='stale';self.reject(b,'observation-1: 失效')
        b['observations'][0]['validity']='stale';self.reject(b,'失效对象')
        b['handoff']['observationRefs']=[];b['investigation']['result']='partial';self.assertEqual([],validator.validate(b))

    def test_history_not_current(self):
        b=example('followup-round-2');b['coverage']['currentReadIds'].append('read-1');self.reject(b,'混入历史')
        b=example('followup-round-2');b['materials'][0]['reads'][0]['round']=2;self.reject(b,'原始读取轮次')
        b=example('followup-round-2');b['observations'][0]['validity']='current';self.reject(b,'未重验')

    def test_no_target_io(self):
        # 故意使用不存在的根，纯包检查不应尝试打开它。
        b=example();b['roots'][0]['path']='/never-exists-bw';b['request']['roots']=copy.deepcopy(b['roots'])
        self.assertEqual([],validator.validate(b))

if __name__=='__main__':unittest.main()

class ProfileTests(unittest.TestCase):
    def test_versions_and_usage_coexist(self):
        b=example('technical-profile');e=b['technicalProfile']['entries'][1]
        self.assertEqual('>=1,<3',e['versions']['declaredConstraint'][0]['value']);self.assertEqual('2.1',e['versions']['lockedVersions'][0]['value']);self.assertEqual('2.0',e['versions']['runtimeVersions'][0]['value']['version'])
        self.assertEqual('integrated',e['adoption'][1]['status']);self.assertIn('未启用',e['usage']['value']);self.assertIsNone(e['rationale']['value']);self.assertEqual([],validator.validate(b))

    def test_profile_sources_and_ranges(self):
        for field in ['usage','planning','rationale']:
            b=example('technical-profile');b['technicalProfile']['entries'][0][field]=dict(value='未经证实',reason='',refs=[])
            self.assertTrue(any('已知值无来源' in e for e in validator.validate(b)))
        b=example('technical-profile');b['technicalProfile']['entries'][0]['project']='unknown-project';self.assertTrue(validator.validate(b))
        b=example('technical-profile');b['technicalProfile']['facets'].pop();self.assertTrue(validator.validate(b))

    def test_external_background_not_adoption(self):
        b=example('technical-profile');c=copy.deepcopy(b['context'][0]);c.update(id='external-1',kind='external-background',source='合成官方说明',statement='产品支持持久化',url=dict(value='https://example.invalid/fictional',reason='',refs=[]),applicableVersion=dict(value=None,reason='合成资料版本未知',refs=[]));b['context'].append(c);b['idRegistry'].append(c['id']);b['technicalProfile']['entries'][0]['adoption'][0]['refs']=['external-1']
        self.assertTrue(any('外部背景不能' in e for e in validator.validate(b)))

    def test_statistics_cannot_underreport(self):
        b=example();b['coverage']['processedBytes']['value']=0;self.assertTrue(any('回执累计' in e for e in validator.validate(b)))


class AdditionalContractTests(unittest.TestCase):
    def test_runtime_version_requires_environment_and_time(self):
        b=example('technical-profile');b['technicalProfile']['entries'][1]['versions']['runtimeVersions'][0]['value']='2.0'
        self.assertTrue(any('运行版本必须' in e for e in validator.validate(b)))

    def test_gap_handoff_classification(self):
        b=example('technical-profile');b['handoff']['blockingGapRefs']=['gap-1'];b['handoff']['nonBlockingGapRefs']=[]
        self.assertTrue(any('阻断分类' in e for e in validator.validate(b)))
