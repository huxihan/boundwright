import copy
import json
from pathlib import Path
import tempfile
import unittest
from test_contract import ROOT,example
import understanding_investigation as bridge
from understanding_records import find
from understanding_store import StoreError
from validate_understanding import validate

M1=ROOT/'assets/repository-investigation/contracts/examples'
REAL=ROOT/'tests/system-understanding/fixtures'
ORIGINAL=json.loads((REAL/'round-0002/bundle.json').read_text())['request']['followup'][0]

def export_original(b,input_id='r1'):
    b['questions'][0]['question']=ORIGINAL['question']
    return bridge.export_followup(b,'batch-rules',input_id,ORIGINAL['requestId'],ORIGINAL['itemRefs'],ORIGINAL['gapRefs'],ORIGINAL['candidates'],ORIGINAL['desiredObservation'],ORIGINAL['priority'])


class InvestigationTests(unittest.TestCase):
    def question(self):
        b=example('mixed-maturity');b['questions'][0]['route']='evidence';return b

    def test_versions_partial_and_immutable(self):
        for path in [M1/'minimal.json',M1/'partial.json',REAL/'round-0001/bundle.json',REAL/'round-0002/bundle.json']:
            with self.subTest(path=path):
                before=path.read_bytes();b=bridge.receive(example(),path,'input-1');self.assertEqual(before,path.read_bytes())
                self.assertEqual(json.loads(before)['investigation']['result'],b['inputs'][0]['result'])
                self.assertEqual('not-revalidated',b['inputs'][0]['validity']['status'])

    def test_cross_package_same_object_id_not_same_source(self):
        b=bridge.receive(example(),REAL/'round-0001/bundle.json','r1');b=bridge.receive(b,REAL/'round-0002/bundle.json','r2')
        b=bridge.investigation_source(b,'r1','observation-1','首包历史观察','首包范围','source-one')
        b=bridge.investigation_source(b,'r2','observation-1','后包未重验观察','后包范围','source-two')
        self.assertNotEqual(b['sources'][-1]['inputRef'],b['sources'][-2]['inputRef'])
        self.assertEqual('not-revalidated',b['sources'][-1]['validity']['status'])

    def test_stale_and_inaccessible_retained(self):
        b=bridge.receive(example(),REAL/'round-0002/bundle.json','old',validity='stale',reason='范围已变化')
        b=bridge.investigation_source(b,'old','observation-8','过期参考','旧范围');self.assertEqual('stale',b['sources'][-1]['validity']['status'])
        b=bridge.unavailable(b,b['inputs'][0],'missing','材料不在当前宿主');self.assertEqual('inaccessible',b['inputs'][-1]['access'])
        b=bridge.investigation_source(b,'missing','observation-8','不能作为当前依据','旧范围');self.assertEqual('unknown',b['sources'][-1]['validity']['status'])

    def test_refuses_incompatible_and_unlocatable(self):
        b=example()
        with self.assertRaises(StoreError): bridge.investigation_source(b,'absent','observation-1','错误','范围')
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'unsupported.json';path.write_text(json.dumps(dict(investigation=dict(contractVersion='2.0'))))
            with self.assertRaisesRegex(StoreError,'不支持'): bridge.receive(b,path,'x')

    def test_followup_matches_module1_contract(self):
        b=bridge.receive(self.question(),REAL/'round-0001/bundle.json','r1')
        b,request=bridge.export_followup(b,'batch-rules','r1','new-request',['item-8'],['gap-1'],[dict(rootId='new-unauthorized-root',path='src/health.ts')],'读取成功与失败分支')
        # 交给模块 1 原验证器验证，未运行目标或访问新根。
        bundle=json.loads((REAL/'round-0001/bundle.json').read_text());bundle['request']['followup']=[request]
        bundle['investigation'].update(status='draft',result=None,seriesResult=None)
        self.assertEqual([],bridge.module1.validate(bundle));self.assertEqual('open',b['questions'][0]['status'])

    def test_module2_id_cannot_masquerade_as_item(self):
        b=bridge.receive(self.question(),REAL/'round-0001/bundle.json','r1')
        with self.assertRaisesRegex(StoreError,'不能使用模块 2'): bridge.export_followup(b,'batch-rules','r1','req',['batch@1'],desired_observation='验证规则')

    def test_processed_response_association_not_auto_answer(self):
        b=bridge.receive(self.question(),REAL/'round-0001/bundle.json','r1')
        req_id='independent-readiness-mechanism-20261103-v2'
        b,_=export_original(b)
        fid=b['followups'][0]['id'];b=bridge.receive(b,REAL/'round-0002/bundle.json','r2')
        b=bridge.associate_response(b,fid,'r2',REAL/'round-0002/bundle.json')
        self.assertEqual('processed',b['followups'][0]['response']['status']);self.assertEqual('open',b['questions'][0]['status'])

    def test_partial_unprocessed_keep_open(self):
        b=bridge.receive(self.question(),REAL/'round-0001/bundle.json','r1')
        for status in ['partial','unprocessed']:
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                bundle=json.loads((REAL/'round-0002/bundle.json').read_text());req_id='independent-readiness-mechanism-20261103-v2'
                response=bundle['handoff']['responses'][0];response.update(status=status,observationRefs=[],reason='没有权限读取其他根')
                bundle['investigation'].update(result='partial',seriesResult='partial');bundle['coverage']['limitations'].append('补查未完成')
                path=Path(directory)/'bundle.json';path.write_text(json.dumps(bundle))
                work,_=export_original(copy.deepcopy(b))
                work=bridge.receive(work,path,'response-input');work=bridge.associate_response(work,work['followups'][0]['id'],'response-input',path)
                self.assertEqual('open',work['questions'][0]['status']);self.assertEqual(status,work['followups'][0]['response']['status'])
                work['questions'][0].update(status='resolved',statusReason='误以为完成',resolutionSourceRefs=['owner-report'],answer=copy.deepcopy(work['project']['goal']))
                self.assertTrue(any('未完成补查' in e for e in validate(work)))

    def test_same_request_id_different_body_cannot_bind_response(self):
        b=bridge.receive(self.question(),REAL/'round-0001/bundle.json','r1');b,_=export_original(b)
        b=bridge.receive(b,REAL/'round-0002/bundle.json','r2')
        changes=dict(question='换了问题',itemRefs=['item-8'],gapRefs=[],candidates=[],desiredObservation='换了所需观察',priority='low')
        for field,value in changes.items():
            work=copy.deepcopy(b);work['followups'][0]['request'][field]=value
            with self.subTest(field=field),self.assertRaisesRegex(StoreError,'原请求正文'):
                bridge.associate_response(work,work['followups'][0]['id'],'r2',REAL/'round-0002/bundle.json')
