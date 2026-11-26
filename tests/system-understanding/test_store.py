import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from test_contract import example
import understanding_store as store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.directory=self.root/'work'

    def save(self,b=None,version=0): return store.save(self.root,self.directory,b or example(),version)
    def load(self): return store.load(self.root,self.directory)

    def test_save_load_retains_old(self):
        first=self.save();second=copy.deepcopy(first);second['session']['goal']='继续核对';second=self.save(second,1)
        self.assertEqual(2,second['snapshotVersion']);self.assertEqual(1,second['previousVersion'])
        self.assertEqual(second,self.load());self.assertEqual(2,len(list((self.directory/'snapshots').glob('snapshot-*.json'))))

    def test_outside_authorized_root(self):
        with self.assertRaisesRegex(store.StoreError,'越界'): store.save(self.root,self.root.parent/'elsewhere',example(),0)

    def test_directory_link(self):
        target=self.root/'real';target.mkdir();self.directory.symlink_to(target,target_is_directory=True)
        with self.assertRaises(store.StoreError): self.save()
        self.assertEqual([],list(target.iterdir()))

    def test_sandbox_upper_ancestor_permission_and_inner_enforcement(self):
        real_open=os.open;top=self.root.parts[1]
        def restricted_open(path,flags,*args,**kwargs):
            if path in (top,'/'+top): raise PermissionError(1,'Operation not permitted',str(path))
            return real_open(path,flags,*args,**kwargs)
        with patch.object(store.os,'open',side_effect=restricted_open):
            saved=self.save()
            self.assertEqual(saved,self.load())
            link_root=self.root.parent/(self.root.name+'-link')
            link_root.symlink_to(self.root,target_is_directory=True)
            self.addCleanup(lambda: link_root.unlink(missing_ok=True))
            with self.assertRaises(store.StoreError):
                store.save(link_root,link_root/'work2',example(),0)
        def inner_denied(path,flags,*args,**kwargs):
            if path=='work': raise PermissionError(1,'Operation not permitted','work')
            return real_open(path,flags,*args,**kwargs)
        with patch.object(store.os,'open',side_effect=inner_denied):
            with self.assertRaises(store.StoreError): self.load()

    def test_snapshot_directory_link(self):
        self.directory.mkdir();target=self.root/'external';target.mkdir();(self.directory/'snapshots').symlink_to(target,target_is_directory=True)
        with self.assertRaises(store.StoreError): self.save()
        self.assertEqual([],list(target.iterdir()))

    def test_current_pointer_link(self):
        self.save();(self.directory/'CURRENT.json').unlink();outside=self.root/'outside';outside.write_text('{}')
        (self.directory/'CURRENT.json').symlink_to(outside)
        with self.assertRaises(store.StoreError): self.load()
        self.assertEqual('{}',outside.read_text())

    def test_hard_link_snapshot(self):
        self.save();name=self.directory/'snapshots/snapshot-00000001.json';os.link(name,self.root/'alias')
        with self.assertRaisesRegex(store.StoreError,'链接'): self.load()

    def test_conflict(self):
        b=self.save()
        with self.assertRaises(store.Conflict): self.save(b,0)
        self.assertEqual(1,self.load()['snapshotVersion'])

    def test_active_writer(self):
        self.save();(self.directory/'.writer.lock').write_text('other')
        with self.assertRaises(store.Conflict): self.save(self.load(),1)

    def test_invalid_save_keeps_previous(self):
        b=self.save();b['sources']=[]
        with self.assertRaises(store.StoreError): self.save(b,1)
        self.assertEqual(1,self.load()['snapshotVersion'])

    def test_historical_content_cannot_be_overwritten(self):
        b=self.save();b['entries'][0]['statement']='偷偷覆盖'
        with self.assertRaisesRegex(store.StoreError,'历史内容'): self.save(b,1)

    def test_corrupt_pointer_or_digest_never_falls_forward(self):
        self.save();p=self.directory/'snapshots/snapshot-00000001.json';p.write_text('{}')
        with self.assertRaisesRegex(store.StoreError,'摘要'): self.load()

    def test_pointer_target_traversal(self):
        self.save();p=self.directory/'CURRENT.json';data=json.loads(p.read_text());data['file']='../other';p.write_text(json.dumps(data))
        with self.assertRaisesRegex(store.StoreError,'越界'): self.load()

    def test_atomic_publish_failure_and_orphan_recovery(self):
        b=self.save();original=os.replace
        def interrupted(src,dst,**kwargs):
            if dst=='CURRENT.json': raise OSError('模拟指针写入中断')
            return original(src,dst,**kwargs)
        with patch.object(store.os,'replace',interrupted):
            with self.assertRaises(store.StoreError): self.save(b,1)
        self.assertEqual(1,self.load()['snapshotVersion'])
        self.assertTrue(list(self.directory.glob('.tmp-*')))
        self.assertTrue((self.directory/'snapshots/snapshot-00000002.json').exists())
        latest=self.save(b,1);self.assertEqual(3,latest['snapshotVersion']);self.assertEqual(1,latest['previousVersion'])

    def test_real_process_exit_before_pointer(self):
        self.save()
        script="""
import os,sys
sys.path.insert(0,sys.argv[1])
import understanding_store as s
root,directory=sys.argv[2:]
b=s.load(root,directory)
original=s.atomic_write
def stop(fd,name,data):
    if name=='CURRENT.json': os._exit(42)
    return original(fd,name,data)
s.atomic_write=stop
s.save(root,directory,b,1)
"""
        result=subprocess.run([sys.executable,'-c',script,str(Path(store.__file__).parent),str(self.root),str(self.directory)],capture_output=True)
        self.assertEqual(42,result.returncode,result.stderr)
        self.assertEqual(1,self.load()['snapshotVersion'])
        self.assertTrue((self.directory/'.writer.lock').exists())
        with self.assertRaises(store.Conflict): self.save(self.load(),1)

    def test_partial_temporary_file_not_adopted(self):
        self.save();(self.directory/'.tmp-broken').write_text('{')
        (self.directory/'snapshots/.tmp-broken').write_text('not json')
        self.assertEqual(1,self.load()['snapshotVersion'])

    def test_summaries_version_binding_and_rebuild(self):
        b=self.save();store.render(self.root,self.directory)
        self.assertTrue(all(store.summary_status(self.root,self.directory)['current'].values()))
        b['session']['goal']='新目标';self.save(b,1)
        self.assertFalse(any(store.summary_status(self.root,self.directory)['current'].values()))
        store.render(self.root,self.directory)
        self.assertTrue(all(store.summary_status(self.root,self.directory)['current'].values()))
        text=(self.directory/'overview.md').read_text();self.assertIn('版本 2',text);self.assertIn('cancel@1',text)

    def test_summary_link_rejected(self):
        self.save();outside=self.root/'outside';outside.write_text('原内容');(self.directory/'overview.md').symlink_to(outside)
        with self.assertRaises(store.StoreError): store.render(self.root,self.directory)
        self.assertEqual('原内容',outside.read_text())

    def test_malformed_record_reported_before_directory_creation(self):
        with self.assertRaises(store.StoreError): self.save({'contractVersion':'1.0'})
        self.assertFalse(self.directory.exists())

    def test_stale_record_cannot_claim_new_base(self):
        first=self.save();second=self.save(first,1)
        with self.assertRaises(store.Conflict): self.save(first,2)
        self.assertEqual(second,self.load())

    def test_rename_cannot_skip_mapping_history(self):
        b=self.save();b['modules'][0]['name']='另一个名字'
        with self.assertRaisesRegex(store.StoreError,'改名缺少'): self.save(b,1)

    def test_summaries_expose_three_deliverables_and_accurate_boundary(self):
        b=example()
        b['modules'].append(dict(id='payments',name='支付结算',purpose='处理退款与扣款',boundary='不负责订单取消资格判断',
            basis='按业务结果拆分',status='candidate',sourceRefs=[b['sources'][0]['id']],codeMapping=[],relatedModuleIds=['orders']))
        b['modules'][0]['relatedModuleIds']=['payments']
        base_entry=copy.deepcopy(b['entries'][0])
        conn=copy.deepcopy(base_entry)
        conn.update(id='cancel-refund-handoff',version=1,kind='connection',statement='订单取消后向支付模块发起退款交接',
            relatedModuleIds=['payments'],relatedEntryRefs=['cancel@1'],review=dict(status='proposed',sourceRefs=[]),freezeRefs=[])
        stage=copy.deepcopy(base_entry)
        stage.update(id='stage-1-core',version=1,kind='plan',statement='阶段一先交付订单取消与退款交接基础链路，批量退款进入条件待定',
            relatedModuleIds=['payments'],relatedEntryRefs=['cancel-refund-handoff@1'],review=dict(status='proposed',sourceRefs=[]),freezeRefs=[])
        b['entries'].extend([conn,stage])
        self.save(b,0);store.render(self.root,self.directory)
        overview=(self.directory/'overview.md').read_text(encoding='utf-8')
        handoff=(self.directory/'handoff.md').read_text(encoding='utf-8')
        self.assertIn('## 跨模块关联映射',overview)
        self.assertIn("cancel-refund-handoff@1 [connection] (主模块 orders；关联模块 ['payments']；关联条目 ['cancel@1'])",overview)
        self.assertIn('## 项目阶段与规划',overview)
        self.assertIn("stage-1-core@1 [plan] (主模块 orders；关联模块 ['payments']；关联条目 ['cancel-refund-handoff@1'])",overview)
        self.assertIn('校对 proposed',overview)
        self.assertIn('## 三项业务成果定位',handoff)
        self.assertIn("候选待校对 ['orders', 'payments']",handoff)
        self.assertIn('cancel-refund-handoff@1',handoff)
        self.assertIn('stage-1-core@1',handoff)
        self.assertIn('工作记录属于第二模块过程记录，不直接等同第三模块标准理解模型，也不自动批准第四模块正式文档表达。',handoff)
        self.assertNotIn('模块 3–5 待设计',handoff)
