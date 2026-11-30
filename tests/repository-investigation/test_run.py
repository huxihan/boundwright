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
