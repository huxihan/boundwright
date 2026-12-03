import copy
import json
from pathlib import Path
import unittest
from test_contract import example,validator
import test_io
from test_io import io

class ScopeResultTests(unittest.TestCase):
    def test_unrelated_history_does_not_block_new_goal(self):
        b=example('followup-round-2');b['investigation'].update(contractVersion='1.0',seriesResult='partial')
        b['request']['goal']=b['investigation']['goal']='本轮定向目标'
        g=dict(id='gap-old',question='历史未查范围',goal='上一轮全貌初查',requestIds=['request-1'],impact='只影响旧目标',next='单独补查',itemRefs=[],refs=[],resolutionRefs=[],status='open',blocking=True)
        b['gaps'].append(g);b['idRegistry'].append(g['id']);b['diagnostics'].append(dict(id='diagnostic-old',code='budget',reason='历史预算耗尽',severity='limitation',affectedGoal='上一轮全貌初查',round=1));b['idRegistry'].append('diagnostic-old')
        for f in b['technicalProfile']['facets']:f['round']=1
        self.assertEqual([],validator.validate(b))
        b['request']['followup'][0]['gapRefs']=['gap-old'];self.assertTrue(validator.validate(b))

class RunTests(unittest.TestCase):
    setUp=test_io.IOTests.setUp

    def start(self):
        from investigation_run import Run
        b=example('empty');b['roots']=copy.deepcopy(self.req['roots']);b['request']=copy.deepcopy(self.req)
        return Run.start(self.req,b)

    def test_read_and_confirmation_survive_restart(self):
        from investigation_run import Run
        (self.root/'file').write_text('one\ntwo\n')
        run=self.start();result=run.read('root-1','file');path=run.path;run.close()
        run=Run.open(path);self.addCleanup(run.close)
        self.assertEqual(result['receipt']['readId'],run.bundle['materials'][0]['reads'][0]['readId'])
        run.confirm(result['receipt']['readId']);count=run.session.processed;run.close()
        run=Run.open(path);self.addCleanup(run.close)
        self.assertEqual(count,run.session.processed);self.assertTrue(run.bundle['materials'][0]['reads'][0]['confirmedVisible'])

    def test_budget_survives_restart(self):
        from investigation_run import Run
        self.git_init();(self.root/'file').write_text('aaa\nbbb\n')
        self.req['policy']['budgets']['perFileBytes']=8
        run=self.start();run.read('root-1','file');path=run.path;run.close()
        run=Run.open(path);self.addCleanup(run.close);self.assertIsNone(run.read('root-1','file'));self.assertEqual(8,run.session.processed)

    def git_init(self):return test_io.IOTests.git(self,'init')

    def test_rejected_annotation_keeps_receipts(self):
        from investigation_run import Run
        (self.root/'file').write_text('safe\n');run=self.start();r=run.read('root-1','file');run.confirm(r['receipt']['readId']);path=run.path
        with self.assertRaises(io.BoundaryError):run.annotate({'observations':[dict(id='bad')]})
        run.close();run=Run.open(path);self.addCleanup(run.close);self.assertEqual(1,len(run.bundle['materials'][0]['reads']))

    def test_pending_operation_cannot_reset_budget(self):
        from investigation_run import Run
        run=self.start();path=run.path;run.state['pending']={'action':'read'};run.save();run.close()
        run=Run.open(path);self.addCleanup(run.close)
        with self.assertRaises(io.BoundaryError):run.read('root-1','file')
        draft=run.recover();self.assertEqual('draft',draft['investigation']['status']);self.assertIsNone(draft['coverage']['processedBytes']['value'])

if __name__=='__main__':unittest.main()


class DesignRationaleClueTests(unittest.TestCase):
    """设计意图与文档时效线索：文档声称、文档与实现差异、疑似旧方案残留，均不被记为实现事实。"""
    setUp=test_io.IOTests.setUp
    start=RunTests.start
    FIXTURE=Path(__file__).resolve().parent/'fixtures'/'design-rationale-repo'

    def collect(self):
        import shutil
        shutil.copytree(self.FIXTURE,self.root,dirs_exist_ok=True)
        run=self.start();self.addCleanup(run.close);reads={}
        for path,kind in [('docs/sync.md','documentation'),('docs/adr/0001-order-state.md','documentation'),
                          ('src/orders/payment_callback.py','code'),('src/orders/poll_job.py','code')]:
            result=run.read('root-1',path,material_type=kind);run.confirm(result['receipt']['readId'])
            reads[path]=result['receipt']['readId']
        return run,reads

    def annotations(self,reads):
        obs=lambda ident,statement,path:dict(id=ident,statement=statement,scope=f'root-1:{path}',readRefs=[reads[path]],validity='current')
        now='2026-11-04T00:00:00+08:00'
        return dict(
            observations=[obs('obs-doc-sync','文档声称：定时任务每 5 分钟轮询支付网关同步支付结果','docs/sync.md'),
                          obs('obs-adr','架构决策记录声称：订单状态只由订单模块自身回写（2025-03-01）','docs/adr/0001-order-state.md'),
                          obs('obs-callback','实现：支付回调按幂等键对账后回写订单状态','src/orders/payment_callback.py'),
                          obs('obs-deprecated','源码标注：poll_payment_results 带 @deprecated，说明已由回调取代','src/orders/poll_job.py')],
            context=[dict(id='ctx-doc-sync',kind='document-claim',source='docs/sync.md',date=now,statement='文档声称采用定时轮询同步',
                          representation='summary',confirmation='unknown',readRefs=[reads['docs/sync.md']]),
                     dict(id='ctx-adr',kind='document-claim',source='docs/adr/0001-order-state.md',date=now,
                          statement='ADR 声称订单状态只由订单模块回写；记录日期 2025-03-01',representation='summary',
                          confirmation='unknown',readRefs=[reads['docs/adr/0001-order-state.md']])],
            discrepancies=[dict(id='diff-sync',question='文档写定时轮询，已读实现为回调幂等对账，哪一方现行？',goal='系统全貌初查',
                                impact='方案环不能确认；可能有过期文档或旧方案残留',next='交由系统理解请负责人判定',
                                itemRefs=[],refs=['obs-doc-sync','obs-callback'],resolutionRefs=[],status='open',blocking=False)],
            leads=[dict(id='lead-residue',reason='疑似旧方案残留：同一职责存在轮询与回调两套入口，轮询入口带弃用标注且未读到调用方',
                        target='root-1:src/orders/poll_job.py',question='轮询入口是否仍被调度？',refs=['obs-deprecated','obs-callback'],
                        status='open',observationRefs=['obs-deprecated'])],
            items=[dict(id='item-callback-write',category='write',statement='回调入口回写订单状态',observationRefs=['obs-callback'],
                        leadRefs=[],relatedItemRefs=[],untraced=['store.save 的持久化实现未读'],validity='current')])

    def test_bundle_separates_doc_claims_discrepancies_and_residue_leads(self):
        run,reads=self.collect()
        run.annotate(self.annotations(reads))
        b=run.bundle
        doc_obs={o['id'] for o in b['observations'] if all(r in (reads['docs/sync.md'],reads['docs/adr/0001-order-state.md']) for r in o['readRefs'])}
        self.assertEqual({'obs-doc-sync','obs-adr'},doc_obs)
        self.assertEqual({'document-claim'},{c['kind'] for c in b['context']})
        diff=b['discrepancies'][0];self.assertEqual('open',diff['status']);self.assertEqual({'obs-doc-sync','obs-callback'},set(diff['refs']))
        self.assertIn('疑似旧方案残留',b['leads'][0]['reason']);self.assertEqual('open',b['leads'][0]['status'])
        # 实现事实调查项只来自代码读取；文档观察、弃用标注线索都不是实现事实。
        fact_obs={o for item in b['items'] for o in item['observationRefs']}
        self.assertFalse(fact_obs&doc_obs);self.assertNotIn('obs-deprecated',fact_obs)

    def test_doc_only_item_is_rejected(self):
        run,reads=self.collect();notes=self.annotations(reads)
        notes['items'].append(dict(id='item-poll',category='entry',statement='定时轮询入口',observationRefs=['obs-doc-sync'],
                                   leadRefs=[],relatedItemRefs=[],untraced=[],validity='current'))
        with self.assertRaises(io.BoundaryError):run.annotate(notes)
        from validate_investigation import validate
        candidate=copy.deepcopy(run.bundle)
        for k,v in notes.items():candidate[k]=v
        candidate['idRegistry']+=[x['id'] for g in notes.values() for x in g]
        self.assertTrue(any('文档声称不能作为实现事实' in e for e in validate(candidate)))

class DurableProcessTests(unittest.TestCase):
    setUp=test_io.IOTests.setUp
    start=RunTests.start
    git_init=RunTests.git_init
    def test_real_process_exit_between_io_and_checkpoint(self):
        import subprocess,sys
        from investigation_run import Run
        (self.root/'file').write_text('actual\n');run=self.start();path=run.path;run.close()
        program='''import sys,os
sys.path.insert(0,sys.argv[1])
from investigation_run import Run
run=Run.open(sys.argv[2])
def interrupted():
    run.session.read('root-1','file')
    os._exit(0)
run._perform('read',interrupted)
'''
        subprocess.run([sys.executable,'-c',program,str(test_io.ASSETS/'scripts'),path],check=True)
        run=Run.open(path);self.addCleanup(run.close)
        with self.assertRaises(io.BoundaryError):run.read('root-1','file')
        draft=run.export_draft();self.assertIsNone(draft['coverage']['processedBytes']['value'])
        self.assertFalse((self.out/'series-1/round-0001/bundle.json').exists())
        request=copy.deepcopy(self.req);request['requestId']='new-round';new=io.resume_bundle(draft,request)
        run.close();following=Run.start(request,new);self.addCleanup(following.close)
        self.assertEqual(2,following.bundle['investigation']['round']);self.assertIsNotNone(following.read('root-1','file'))

    def test_checkpoint_links_and_output_boundary(self):
        from investigation_run import Run
        run=self.start();path=run.path;run.close();state=Path(path)/'state.json';state.unlink();state.symlink_to(self.root/'outside')
        with self.assertRaises(io.BoundaryError):Run.open(path)
        self.assertFalse((self.root/'outside').exists())

    def test_current_error_still_blocks_completed(self):
        b=example('followup-round-2');b['investigation'].update(contractVersion='1.0',seriesResult='completed')
        for f in b['technicalProfile']['facets']:f['round']=1
        b['diagnostics']=[dict(id='diagnostic-new',code='read',reason='当前读取失败',severity='error',affectedGoal=b['investigation']['goal'],round=2)];b['idRegistry'].append('diagnostic-new')
        self.assertTrue(any('当前读取失败' in e for e in validator.validate(b)))

class PublicationRecoveryTests(unittest.TestCase):
    setUp=test_io.IOTests.setUp
    start=RunTests.start

    def test_exit_after_publication_restores_finalized_state(self):
        import subprocess,sys
        from investigation_run import Run
        run=self.start();path=run.path;run.close()
        program='''import sys,os
sys.path.insert(0,sys.argv[1])
from investigation_run import Run
import investigation_io as io
original=io.write_round
def interrupted(*a,**kw):
    original(*a,**kw)
    os._exit(0)
io.write_round=interrupted
with Run.open(sys.argv[2]) as run:run.finish()
'''
        subprocess.run([sys.executable,'-c',program,str(test_io.ASSETS/'scripts'),path],check=True)
        with Run.open(path) as recovered:
            self.assertEqual('finalized',recovered.bundle['investigation']['status']);self.assertTrue(recovered.state['published'])
            with self.assertRaises(io.BoundaryError):recovered.read('root-1','file')

    def test_failed_read_retains_processed_budget(self):
        (self.root/'file').write_text('a'*6000);s=test_io.IOTests.session(self)
        original=io.os.read;calls=0
        def interrupted(fd,n):
            nonlocal calls
            calls+=1
            if calls==2:raise OSError('合成读取失败')
            return original(fd,n)
        from unittest.mock import patch
        with patch.object(s,'ignored',return_value=False),patch.object(io.os,'read',side_effect=interrupted):self.assertIsNone(s.read('root-1','file'))
        self.assertEqual(4096,s.processed);self.assertEqual(4096,s.per_file[('root-1','file')])

class EmptyEntryTests(unittest.TestCase):
    setUp=test_io.IOTests.setUp

    def test_request_creates_empty_draft_without_synthetic_facts(self):
        from investigation_run import Run
        with Run.start(self.req,series_id='real-entry') as run:
            self.assertEqual([],run.bundle['observations']);self.assertEqual([],run.bundle['materials'])
            self.assertTrue(all(f['status']=='not-investigated' for f in run.bundle['technicalProfile']['facets']))
            self.assertEqual([],validator.validate(run.bundle))

    def test_active_budget_blocks_finish(self):
        from investigation_run import Run
        b=example('empty');b['roots']=copy.deepcopy(self.req['roots']);b['request']=copy.deepcopy(self.req)
        with Run.start(self.req,b) as run:
            run.session.started-=1000
            final=run.finish();self.assertEqual('partial',final['investigation']['result'])

class RoundSeriesIntegrationTests(unittest.TestCase):
    setUp=test_io.IOTests.setUp

    def test_partial_goal_persists_without_blocking_unrelated_completed_round(self):
        from investigation_run import Run
        b=example('empty');b['roots']=copy.deepcopy(self.req['roots']);b['request']=copy.deepcopy(self.req)
        with Run.start(self.req,b) as run:
            run.session.diag('read-error','本轮材料读取失败');first=run.finish()
            self.assertEqual('partial',first['investigation']['result']);self.assertTrue(first['gaps'][-1]['blocking'])
        request=copy.deepcopy(self.req);request.update(requestId='new-goal',goal='另一个独立目标')
        next_bundle=io.resume_bundle(first,request)
        with Run.start(request,next_bundle) as run:
            second=run.finish();self.assertEqual('completed',second['investigation']['result']);self.assertEqual('partial',second['investigation']['seriesResult'])
            self.assertEqual(first['gaps'],second['gaps'])

class DraftMetadataTests(unittest.TestCase):
    setUp=test_io.IOTests.setUp

    def test_published_v11_draft_has_no_series_result(self):
        from investigation_run import Run
        b=example('empty');b['roots']=copy.deepcopy(self.req['roots']);b['request']=copy.deepcopy(self.req)
        with Run.start(self.req,b) as run:run.finish()
        draft=json.loads((self.out/'series-1/round-0001/bundle.draft.json').read_text())
        self.assertEqual([],validator.validate(draft));self.assertIsNone(draft['investigation']['seriesResult'])
