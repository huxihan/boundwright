import copy
import json
import tempfile
import unittest
from pathlib import Path
from test_model import example
from model_common import ModelError, encode
from model_store import save, load, summaries
from model_files import commit, load_files, StoreError
from model_changes import reanchor_evidence


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def test_roundtrip_and_interrupted_publish(self):
        directory = self.root / 'model'
        first = save(self.root, directory, *example(), 0)
        files, _ = load_files(self.root, directory, 'understanding-model')
        self.assertEqual({'model.json', 'tasks.json', 'handoff.md'}, set(files))
        self.assertNotIn(b'```', files['handoff.md'])
        def interrupt():
            raise RuntimeError('interrupted')
        with self.assertRaises(RuntimeError):
            save(self.root, directory, *first, 1, before_publish=interrupt)
        self.assertEqual(first, load(self.root, directory))
        self.assertEqual(3, save(self.root, directory, *first, 1)[0]['revision'])

    def test_history_and_reviews_cannot_be_rewritten(self):
        directory = self.root / 'model'
        m, t = save(self.root, directory, *example(), 0)
        bad = copy.deepcopy(m)
        bad['semanticReviews'][0]['reason'] += '改写'
        with self.assertRaisesRegex(ModelError, '历史内容'):
            save(self.root, directory, bad, t, 1)
        bad = copy.deepcopy(m)
        bad['stateMachines'][0]['name'] = '改写状态机'
        with self.assertRaises(ModelError):
            save(self.root, directory, bad, t, 1)

    def test_reanchor_survives_store(self):
        directory = self.root / 'community'
        m, t = save(self.root, directory, *example('community'), 0)
        sm = next(s for s in m['stateMachines'] if s['id'] == 'connection-lifecycle')
        moved = copy.deepcopy(sm['transitions'])
        for tr in moved:
            if tr['codeUnitRefs']:
                tr['codeUnitRefs'] = ['im-client']
        unit = next(u for u in m['codeOwnership']['owned'] if u['id'] == 'im-client')
        relocated = dict(unit, paths=['app/im/connection/useConnection.ts', 'app/im/socket.ts'])
        m2, t2 = reanchor_evidence(m, t, 'connection-lifecycle@1', {'transitions': moved}, '目录搬迁',
                                   ownership={'owned': [relocated]})
        m3, _ = save(self.root, directory, m2, t2, 1)
        self.assertEqual(2, m3['revision'])
        self.assertEqual(['app/im/connection/useConnection.ts', 'app/im/socket.ts'],
                         next(u for u in m3['codeOwnership']['owned'] if u['id'] == 'im-client')['paths'])

    def test_legacy_snapshot_package_is_rejected(self):
        directory = self.root / 'legacy'
        m, t = example()
        legacy = copy.deepcopy(m)
        legacy['contractVersion'] = '2.0'
        files = {'model.json': encode(legacy), 'tasks.json': encode(t), 'handoff.md': summaries(m, t)['handoff.md']}
        commit(self.root, directory, 'understanding-model', m['modelId'], 0, lambda v, old: files, lambda f: None)
        with self.assertRaisesRegex(ModelError, '不支持的契约版本'):
            load(self.root, directory)
        with self.assertRaisesRegex(ModelError, '不支持的契约版本'):
            save(self.root, self.root / 'other', legacy, t, 0)

    def test_corruption_detected(self):
        directory = self.root / 'model'
        save(self.root, directory, *example(), 0)
        path = directory / 'snapshots/snapshot-00000001/model.json'
        path.write_bytes(path.read_bytes() + b' ')
        with self.assertRaisesRegex(ModelError, '摘要改变'):
            load(self.root, directory)

    def test_output_boundary(self):
        with self.assertRaises((StoreError, ModelError)):
            save(self.root, self.root / '..' / 'escape', *example(), 0)

    def test_writer_lock_busy_forbidden(self):
        directory = self.root / 'locked-model'
        directory.mkdir(parents=True, exist_ok=True)
        (directory / '.writer.lock').write_text('99999', encoding='utf-8')
        with self.assertRaisesRegex(ModelError, '已有写入锁'):
            save(self.root, directory, *example(), 0)

    def test_orphan_snapshot_without_pointer_forbidden(self):
        directory = self.root / 'orphan-model'
        slot = directory / 'snapshots/snapshot-00000001'
        slot.mkdir(parents=True, exist_ok=True)
        (slot / 'commit.json').write_bytes(encode({'kind': 'understanding-model', 'revision': 1}))
        with self.assertRaisesRegex(ModelError, '没有已提交版本；不采用孤立快照'):
            load(self.root, directory)

    def test_precheck_revision_or_identity_conflict_aborts(self):
        directory = self.root / 'conflict-model'
        first = save(self.root, directory, *example(), 0)
        with self.assertRaisesRegex(ModelError, '写前版本或包身份冲突'):
            save(self.root, directory, *first, 0)
        with self.assertRaisesRegex(ModelError, '写前版本或包身份冲突'):
            commit(self.root, directory, 'understanding-model', 'other-model-id', 1, lambda v, old: {}, lambda f: None)


if __name__ == '__main__':
    unittest.main()
