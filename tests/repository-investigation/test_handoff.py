import copy
import json
from unittest.mock import patch
import unittest
from test_contract import example,validator
import test_io
from test_io import io

class HandoffTests(unittest.TestCase):
    setUp=test_io.IOTests.setUp
    session=test_io.IOTests.session

    def prepare(self):
        b=example();b['request']=copy.deepcopy(self.req);b['roots']=copy.deepcopy(self.req['roots'])
        request=copy.deepcopy(self.req);request['requestId']='request-2'
        return b,request

    def test_restore_independent_and_no_mutation(self):
        b,request=self.prepare();before=copy.deepcopy(b);new=io.resume_bundle(b,request)
        self.assertEqual(before,b);self.assertEqual(2,new['investigation']['round']);self.assertEqual(1,new['materials'][0]['reads'][0]['round'])
        self.assertEqual('not-revalidated',new['observations'][0]['validity']);self.assertEqual([],validator.validate(new))
        new['idRegistry'].append('observation-2');self.assertEqual('observation-3',io.allocate_id(new,'observation'))

    def test_explicit_move(self):
        b,request=self.prepare();request['roots'][0]['path']='/new-authorized-root'
        with self.assertRaises(io.BoundaryError):io.resume_bundle(b,request)
        new=io.resume_bundle(b,request,{'root-1':'/new-authorized-root'});self.assertEqual('root-1',new['roots'][0]['rootId']);self.assertEqual([],validator.validate(new))

    def test_unauthorized_followup_kept_separate(self):
        b,request=self.prepare();q=example('followup-round-2')['request']['followup'][0]
        request['followup']=[copy.deepcopy(q),copy.deepcopy(q)];request['followup'][1].update(requestId='new-root');request['followup'][1]['candidates']=[dict(rootId='not-authorized',path='file')]
        new=io.resume_bundle(b,request);self.assertEqual(2,len(new['handoff']['responses']));self.assertIn('新根授权',new['handoff']['responses'][1]['reason']);self.assertEqual([],validator.validate(new))

    def test_revalidate_changed_and_budget(self):
        b,request=self.prepare();(self.root/'cancel.py').write_text('changed\n');new=io.resume_bundle(b,request)
        with io.Session(request,2) as session:
            result=io.revalidate(session,new,'read-1');self.assertIsNotNone(result)
            self.assertEqual('stale',new['observations'][0]['validity']);self.assertEqual([],new['handoff']['observationRefs'])
            self.assertEqual(1,new['materials'][0]['reads'][0]['round']);self.assertEqual(2,new['materials'][0]['reads'][1]['round'])
            self.assertEqual(['read-2'],new['coverage']['currentReadIds']);self.assertGreater(session.processed,0)
            new['materials'][0]['reads'][1]=session.confirm('read-2');self.assertEqual([],validator.validate(new))

    def test_transitive_profile_expiry(self):
        b=example('technical-profile');b['materials'][0]['reads'][0]['validity']='stale';io.propagate(b)
        self.assertEqual('stale',b['technicalProfile']['entries'][1]['validity'])
        b['investigation']['result']='partial';self.assertEqual([],validator.validate(b))

    def test_changed_during_read(self):
        (self.root/'file').write_text('old\n');session=self.session();original=io.os.fstat;calls=0
        def fstat(fd):
            nonlocal calls
            result=original(fd);calls+=1
            # child() 本身会 fstat，第二次是读取前基准。
            if calls==2:(self.root/'file').write_text('new content\n')
            return result
        with patch.object(io.os,'fstat',side_effect=fstat):r=session.read('root-1','file')
        self.assertEqual('changed-during-read',r['receipt']['validity'])

    def test_result_and_summary(self):
        self.assertEqual('completed',io.result_for(empty=True)[0]);self.assertEqual('failed',io.result_for(empty=True,goal_kind='behavior')[0]);self.assertEqual('partial',io.result_for(limitations=['读取失败'])[0])
        b=example();summary=io.handoff_summary(b)
        self.assertIn(b['investigation']['goal'],summary);self.assertIn('observation-1',summary)

if __name__=='__main__':unittest.main()

class IntegrationTests(unittest.TestCase):
    setUp=test_io.IOTests.setUp

    def test_two_rounds_publish_and_recover(self):
        (self.root/'cancel.py').write_text('if state != "pending": raise ValueError("不可取消")\n')
        b=example();b['request']=copy.deepcopy(self.req);b['roots']=copy.deepcopy(self.req['roots'])
        with io.Session(self.req,1) as session:
            r=session.read('root-1','cancel.py');b['materials'][0]['reads']=[session.confirm(r['receipt']['readId'])];b['coverage']=session.coverage()
            b['investigation'].update(result='partial',resultReasons=['非 Git 忽略能力受限'])
            io.write_round(self.req,b,session.receipts)
        p=self.out/'series-1/round-0001/bundle.json';original=p.read_bytes()
        previous=json.loads(original);req=copy.deepcopy(self.req);req['requestId']='request-2'
        req['followup']=copy.deepcopy(example('followup-round-2')['request']['followup'])
        new=io.resume_bundle(previous,req)
        with io.Session(req,2) as session:
            r=io.revalidate(session,new,'read-1');new['materials'][0]['reads'][-1]=session.confirm(r['receipt']['readId'])
            o=copy.deepcopy(new['observations'][0]);o.update(id=io.allocate_id(new,'observation'),readRefs=[r['receipt']['readId']],validity='current');new['observations'].append(o)
            new['handoff']['observationRefs']=[o['id']];new['handoff']['responses']=[dict(requestId='question-1',status='processed',observationRefs=[o['id']],reason='定向补读失败条件')]
            new['investigation'].update(status='finalized',result='partial',resultReasons=['非 Git 根忽略能力受限'])
            self.assertEqual([],validator.validate(new));io.write_round(req,new,session.receipts)
        self.assertEqual(original,p.read_bytes());self.assertEqual(2,new['investigation']['round']);self.assertNotEqual(previous['investigation']['id'],new['investigation']['id'])
        self.assertTrue((self.out/'series-1/round-0002/bundle.json').exists())
