import copy
import json
import tempfile
import unittest
from pathlib import Path
from test_model import example
from model_common import ModelError, digest, ref
from model_changes import revise, reanchor_evidence
from knowledge_index import build, find
from context_package import make
from knowledge_views import view, projection, require_projection
from knowledge_package import artifacts, verify, save, load
import knowledge_reader as reader


def keys(value):
    if isinstance(value, dict):
        return set(value) | set().union(*(keys(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(keys(v) for v in value)) if value else set()
    return set()


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.m, self.t = example('community')

    def test_exact_query_state_machine_and_module_context(self):
        catalog = build(self.m)
        hit = find(catalog, '帖子生命周期')
        self.assertEqual('found', hit['status'])
        entry = hit['candidates'][0]
        self.assertEqual('state-machine', entry['kind'])
        self.assertTrue(entry['view'].startswith('state-machines/'))
        self.assertEqual('posts', entry['moduleContext'][0]['ref'].split('@')[0])
        self.assertEqual('not-found', find(catalog, '帖子生命')['status'])
        self.assertEqual('not-found', find(catalog, '帖子生命周期', module_id='im')['status'])
        self.assertTrue(any(e['kind'] == 'smell' for e in catalog['entries']))

    def test_state_machine_view_keeps_guards_unknowns_and_ownership(self):
        result = view(self.m, 'connection-lifecycle@1')
        self.assertEqual('state-machine-view', result['kind'])
        self.assertEqual('complete', result['status'])
        objects = {x['ref']: x['value'] for x in result['payload']['objects']}
        self.assertIn('retry-rule@1', objects)
        self.assertIn('im-session@1', objects)
        self.assertTrue(result['payload']['questions'])
        self.assertEqual(['im-client'], [u['id'] for u in result['payload']['codeOwnership']['owned']])
        self.assertIn('legacy-service', [u['id'] for u in result['payload']['codeOwnership']['entangledDrift']])

    def test_module_view_locates_state_machine_smells_and_ownership(self):
        result = view(self.m, 'im@1')
        refs = set(result['includedRefs'])
        self.assertTrue({'connection-lifecycle@1', 'im-flags@1', 'im-hooks@1'} <= refs)
        self.assertNotIn('post-lifecycle@1', refs)

    def test_budget_never_returns_partial_payload(self):
        full = make(self.m, '审核边界', ['post-lifecycle@1'])
        limited = make(self.m, '审核边界', ['post-lifecycle@1'], budget_bytes=2000)
        self.assertEqual('partial', limited['status'])
        self.assertIsNone(limited['payload'])
        self.assertEqual(full['requiredRefs'], limited['requiredRefs'])
        self.assertEqual('complete', make(self.m, '审核边界', ['post-lifecycle@1'], budget_bytes=full['budget']['measured'])['status'])

    def test_historical_and_reanchored_versions(self):
        changed, _ = revise(self.m, self.t, 'c-review-rule@1', dict(statement='审核可选'), '变更规则')
        self.assertEqual('partial', make(changed, '旧版不冒充当前', ['post-lifecycle@1'])['status'])
        claim = next(c for c in self.m['claims'] if c['id'] == 'c-review-rule')
        moved, _ = reanchor_evidence(self.m, self.t, 'c-review-rule@1',
                                     {'implementation': dict(claim['implementation'], date='2026-11-24T00:00:00+08:00')}, '行号偏移')
        result = make(moved, '重锚定后仍是当前语义', ['post-lifecycle@1'])
        self.assertEqual('complete', result['status'])
        self.assertIn('c-review-rule@2', result['includedRefs'])

    def test_projection_carries_state_machine_semantics_without_layout(self):
        p = projection(self.m, ['post-lifecycle@1', 'connection-lifecycle@1', 'im-flags@1', 'diet-write@1', 'diet-writes-post@1'])
        require_projection(p)
        self.assertEqual('complete', p['status'])
        sm = next(s for s in p['stateMachines'] if s['id'] == 'post-lifecycle')
        self.assertTrue(sm['invariants'])
        self.assertTrue(any(t['conformance']['status'] == 'conflicts-intent' for t in sm['transitions']))
        self.assertEqual({'im-flags', 'diet-write'}, {s['id'] for s in p['architectureSmells']})
        self.assertTrue(p['codeOwnership']['entangledDrift'])
        self.assertTrue(p['codeOwnership']['sharedInfra'])
        self.assertTrue(any(r['conformance']['status'] != 'conforms' for r in p['relations']))
        self.assertFalse(keys(p) & {'x', 'y', 'position', 'layout', 'width', 'height'})
        snapshot, _ = example('snapshot-protocol')
        q = projection(snapshot, ['commit-protocol@1'])
        sm = q['stateMachines'][0]
        self.assertTrue(any(s['kind'] == 'compound' for s in sm['states']))
        self.assertTrue(any(t['kind'] == 'forbidden' for t in sm['transitions']))
        self.assertTrue(any(g['path'].endswith('toStateId') for g in sm['gaps']))

    def test_projection_rejects_other_contract_versions(self):
        old = copy.deepcopy(self.m)
        old['contractVersion'] = '2.0'
        with self.assertRaisesRegex(ModelError, '不支持的契约版本'):
            projection(old, ['post-lifecycle@1'])
        p = projection(self.m, ['im@1'])
        for bad in (dict(p, contractVersion='2.0'), dict(p, projectionVersion='1.0'), None):
            with self.assertRaisesRegex(ModelError, '3.0'):
                require_projection(bad)

    def test_unready_module_does_not_block_ready_scope(self):
        p = projection(self.m, ['connection-lifecycle@1'])
        self.assertEqual('complete', p['status'])
        self.assertFalse([o for o in p['claims'] if 'diet' in o['moduleIds']])

    def test_json_only_package_and_tamper(self):
        files = artifacts(self.m, [dict(purpose='核对审核', selected_refs=['review-rule@1'])])
        verify(files)
        self.assertTrue(all(name.endswith('.json') for name in files))
        self.assertTrue(any(name.startswith('state-machines/') for name in files))
        self.assertFalse(any(b'```' in body for body in files.values()))
        bound = {json.loads(v)['model']['digest'] for k, v in files.items() if k.endswith('.json') and k not in ('model.json', 'requests.json')
                 and not k.startswith('consumer/evidence/') and 'model' in json.loads(v)}
        self.assertEqual({digest(self.m)}, bound)
        modified = dict(files)
        modified['index.json'] += b' '
        with self.assertRaises(ModelError):
            verify(modified)
        injected = dict(files, **{'index.md': b'# pseudo'})
        with self.assertRaisesRegex(ModelError, '纯 JSON'):
            verify(injected)

    def test_reader_lossless_and_evidence_binding(self):
        context = make(self.m, '会话', ['connection-lifecycle@1'])
        packet, docs = reader.from_context(context)
        self.assertTrue(packet['stateMachines'])
        self.assertEqual(context, reader.restore_context(packet, docs))
        key = next(iter(docs))
        broken = dict(docs)
        broken[key] = dict(docs[key], value='篡改')
        with self.assertRaisesRegex(ModelError, '摘要不匹配'):
            reader.restore_context(packet, broken)
        sources = packet['evidence']['sources']
        self.assertGreaterEqual(len(sources), 2)
        self.assertEqual(len(sources), len({k for k in sources}))

    def test_atomic_export_and_handwritten_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); directory = root / 'knowledge'
            first = save(root, directory, self.m)
            def interrupt():
                raise RuntimeError('interrupt')
            with self.assertRaises(RuntimeError):
                save(root, directory, self.m, expected_revision=1, before_publish=interrupt)
            self.assertEqual(first, load(root, directory))
            path = directory / 'snapshots/snapshot-00000001/index.json'
            path.write_bytes(path.read_bytes() + b' ')
            with self.assertRaisesRegex(ModelError, '摘要改变'):
                save(root, directory, self.m, expected_revision=1)
            self.assertTrue(path.read_bytes().endswith(b' '))


if __name__ == '__main__':
    unittest.main()
