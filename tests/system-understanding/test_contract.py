"""记录的结构与错误诊断；不以格式证明语义。"""
import copy
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'assets/system-understanding/scripts'))
from validate_understanding import validate


def example(name='minimal'):
    return json.loads((ROOT/'assets/system-understanding/contracts/examples'/f'{name}.json').read_text())


class ContractTests(unittest.TestCase):
    def reject(self,b,text):
        errors=validate(b)
        self.assertTrue(any(text in e for e in errors),errors)
        self.assertTrue(all(': ' in e for e in errors))

    def test_legal_examples(self):
        for path in (ROOT/'assets/system-understanding/contracts/examples').glob('*.json'):
            with self.subTest(path=path): self.assertEqual([],validate(json.loads(path.read_text())))

    def test_dangling_typed_reference(self):
        b=example();b['entries'][0]['sourceRefs']=['cancel@1'];self.reject(b,'悬空引用')

    def test_unknown_requires_reason(self):
        b=example();b['entries'][0]['implementation']['reason']='';self.reject(b,'未知原因')

    def test_illegal_state(self):
        b=example();b['entries'][0]['review']['status']='frozen';self.reject(b,'非法状态')

    def test_freeze_requires_explicit_owner(self):
        b=example('partial-freeze');b['sources'][-1]['intent']='confirm';self.reject(b,'冻结缺少明确负责人')

    def test_freeze_version_missing(self):
        b=example('partial-freeze');b['freezes'][0]['entryRefs']=['cancel@2'];self.reject(b,'悬空引用 cancel@2')

    def test_unsupported_version(self):
        b=example();b['contractVersion']='2.0';self.reject(b,'不支持的契约')

    def test_confirmation_not_implementation(self):
        b=example('mixed-maturity');self.assertEqual([],validate(b))
        self.assertIsNone(b['entries'][1]['implementation']['value'])
        self.assertFalse(b['entries'][1]['freezeRefs'])

    def test_revision_history_required(self):
        b=example('correction');b['revisions']=[];self.reject(b,'缺少修订轨迹')

    def test_synthetic_not_real(self):
        b=example();b['synthetic']=False;self.reject(b,'合成来源')

    def test_arbitrary_json_does_not_crash(self):
        for value in [None,True,3,[],{},'text']:
            with self.subTest(value=value): self.assertTrue(validate(value))

    def test_unknown_not_resolved(self):
        b=example('mixed-maturity');q=b['questions'][0];q.update(status='resolved',statusReason='不知道',resolutionSourceRefs=['plan-confirm']);self.reject(b,'未知答案不能解决')

    def test_duplicate_id(self):
        b=example();b['sources'].append(copy.deepcopy(b['sources'][0]));self.reject(b,'重复标识')

    def rationale_entry(self,b,**changes):
        e=copy.deepcopy(b['entries'][0]);e.update(id='rationale-solution',version=1,kind='solution',freezeRefs=[],
            statement='以回调幂等对账处理支付结果',review=dict(status='proposed',sourceRefs=[]))
        e.update(changes);return e

    def test_solution_and_design_kinds_pass(self):
        b=example();mid=b['modules'][0]['id']
        b['entries'].append(self.rationale_entry(b,moduleId=mid))
        b['entries'].append(self.rationale_entry(b,id='rationale-design',kind='design',moduleId=mid,statement='取消前必须校验支付状态'))
        self.assertEqual([],validate(b))

    def test_project_level_rationale_requires_related_modules(self):
        b=example();mid=b['modules'][0]['id']
        ok=self.rationale_entry(b,moduleId=None,relatedModuleIds=[mid]);b['entries'].append(ok)
        self.assertEqual([],validate(b))
        ok['relatedModuleIds']=[];self.reject(b,'项目级脉络条目必须列出涉及模块')

    def test_only_rationale_kinds_may_be_project_level(self):
        b=example();mid=b['modules'][0]['id']
        b['entries'].append(self.rationale_entry(b,id='rule-x',kind='rule',moduleId=None,relatedModuleIds=[mid]))
        self.reject(b,'仅方案或设计条目可为项目级')

    def test_rationale_module_must_exist(self):
        b=example();b['entries'].append(self.rationale_entry(b,moduleId='ghost'));self.reject(b,'悬空引用 ghost')
