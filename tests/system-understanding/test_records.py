import copy
import unittest
from test_contract import example
from understanding_records import revise,freeze,confirm,rename_module,restructure,find
from understanding_store import transition,StoreError


class RecordTests(unittest.TestCase):
    def test_local_freeze_then_new_rule(self):
        b=example('partial-freeze');old=copy.deepcopy(b)
        # 场景显式依赖规则；其他批量规划没有该依赖。
        scene=copy.deepcopy(b['entries'][0]);scene.update(id='scene',kind='scenario',freezeRefs=[],relatedEntryRefs=['cancel@1'])
        b['entries'].append(scene)
        revised=revise(b,'cancel@1',dict(statement='取消新增条件'),['plan-confirm'],'负责人纠正规则')
        self.assertEqual(old['entries'][0],revised['entries'][0])
        latest=find(revised,'entries','cancel@2');self.assertEqual([],latest['freezeRefs']);self.assertEqual('proposed',latest['review']['status'])
        impact=revised['impacts'][-1]['entryRefs'];self.assertIn('scene@1',impact);self.assertNotIn('batch@1',impact)
        transition(b,revised)

    def test_frozen_plan_corrected_keeps_baseline(self):
        b=example('partial-freeze');b=freeze(b,['batch@1'],'freeze-owner','合成明确冻结规划',['实现未知'])
        revised=revise(b,'batch@1',dict(planning=dict(value=None,reason='负责人纠正：规则尚未决定',sourceRefs=['plan-confirm'],scope='批量规划',date=b['savedAt'])),['plan-confirm'],'纠正规划')
        self.assertTrue(find(revised,'entries','batch@1')['freezeRefs'])
        self.assertFalse(find(revised,'entries','batch@2')['freezeRefs'])
        self.assertEqual(b['freezes'],revised['freezes'])

    def test_ordinary_agreement_does_not_freeze(self):
        b=example('mixed-maturity');new=confirm(b,['cancel@1'],'plan-confirm');self.assertFalse(new['freezes'])
        self.assertEqual('confirmed',new['entries'][0]['review']['status']);transition(b,new)
        with self.assertRaises(StoreError): freeze(b,['cancel@1'],'plan-confirm','取消',['合成'])

    def test_cannot_revise_old_head(self):
        b=example('correction')
        with self.assertRaises(StoreError): revise(b,'cancel@1',dict(statement='覆盖旧版'),['owner-report'],'错误')

    def test_rename_preserves_id_freezes_questions(self):
        b=example('partial-freeze');new=rename_module(b,'orders','交易订单',['plan-confirm'],'负责人明确改名')
        self.assertEqual('orders',new['modules'][0]['id']);self.assertEqual(b['freezes'],new['freezes']);self.assertEqual(b['questions'],new['questions'])
        self.assertEqual(['订单'],new['moduleMappings'][0]['previousNames']);transition(b,new)

    def test_split_then_merge_keeps_history_and_open_question(self):
        b=example('partial-freeze')
        def module(ident):
            m=copy.deepcopy(b['modules'][0]);m.update(id=ident,name=ident);return m
        new=restructure(b,'split',['orders'],[module('single'),module('bulk')],{'cancel@1':'single','batch@1':'bulk'},['plan-confirm'],'职责拆分')
        self.assertEqual('retired',new['modules'][0]['status']);self.assertEqual(b['freezes'],new['freezes'])
        self.assertEqual('orders',find(new,'entries','cancel@1')['moduleId']);self.assertEqual('single',find(new,'entries','cancel@2')['moduleId'])
        self.assertEqual('open',new['questions'][0]['status']);self.assertEqual(['orders','single','bulk'],new['questions'][0]['moduleIds'])
        self.assertTrue(new['impacts']);transition(b,new)
        merged=restructure(new,'merge',['single','bulk'],[module('trade')],{'cancel@2':'trade','batch@2':'trade'},['plan-confirm'],'合并交易职责')
        self.assertEqual(2,len(merged['moduleMappings']));self.assertEqual(b['freezes'],merged['freezes']);transition(new,merged)
        self.assertEqual('proposed',find(merged,'entries','cancel@3')['review']['status'])

    def test_split_requires_complete_mapping(self):
        b=example('partial-freeze')
        with self.assertRaises(StoreError): restructure(b,'split',['orders'],[dict(id='a'),dict(id='b')],{},['owner-report'],'缺映射')

    def test_prior_response_cannot_be_overwritten_in_raw_record(self):
        from understanding_investigation import receive,export_followup,associate_response
        from test_contract import ROOT
        path=ROOT/'tests/system-understanding/fixtures'
        b=example('mixed-maturity');b['questions'][0]['route']='evidence'
        b=receive(b,path/'round-0001/bundle.json','r1')
        from test_investigation import export_original
        b,_=export_original(b)
        b=receive(b,path/'round-0002/bundle.json','r2');b=associate_response(b,b['followups'][0]['id'],'r2',path/'round-0002/bundle.json')
        modified=copy.deepcopy(b);modified['followups'][0]['response']['reason']='改写旧响应'
        with self.assertRaisesRegex(StoreError,'旧补查响应'): transition(b,modified)
