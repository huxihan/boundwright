import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import ModelError, digest  # noqa: E402
from statechart_checker import build_ir  # noqa: E402
from governance_planner import decision_for  # noqa: E402
from change_scope import compute, export  # noqa: E402

EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'


def model():
    return json.loads((EXAMPLES / 'community.json').read_text())


class ChangeScopeTests(unittest.TestCase):
    def setUp(self):
        self.model = model()
        self.ir = build_ir(self.model)

    def test_single_module_plan_edge_exports_controlled_boundary(self):
        packet = compute(self.ir, dict(moduleId='posts', summary='审核中重复提交按幂等忽略', stateMachineId='post-lifecycle',
                                       newTransitions=[dict(id='p-resubmit-idempotent', fromStateId='reviewing', toStateId='reviewing', eventId='submit')]))
        self.assertEqual('ready', packet['status'])
        self.assertEqual(['server/posts/models.py', 'server/posts/service.py'], sorted(packet['allowedOwned'][0]['paths']))
        zones = {z.get('moduleId') or z.get('ref') or z.get('unitId'): z for z in packet['protectedZones']}
        self.assertEqual({'im', 'diet'}, set(packet['closure']['adjacentModuleIds']))
        self.assertEqual('public-contract-only', zones['im']['mode'])
        self.assertIn('post@1', zones)
        self.assertIn('db-middleware', zones)
        self.assertEqual(['inv-review-before-publish'], [i['id'] for i in packet['invariants']])
        self.assertTrue(packet['requiredPatterns'])
        precheck = packet['acceptance']['beforeCoding'][1]
        self.assertEqual('passed', precheck['status'])
        after = packet['acceptance']['afterCoding'][0]
        self.assertEqual(digest(self.ir), after['baselineIrDigest'])
        self.assertTrue(packet['sproutEntrance']['required'])
        self.assertIn('server/services/legacy_service.py', packet['sproutEntrance']['forbidInlineInto'])

    def test_l1_module_with_l0_neighbour_is_released_with_sprout(self):
        decisions = [decision_for(self.ir, 'im', 'L1', '合成负责人', '零存量重构'),
                     decision_for(self.ir, 'posts', 'L0', '合成负责人', '暂缓帖子改造')]
        ir = build_ir(self.model, decisions=decisions)
        packet = compute(ir, dict(moduleId='im', summary='重复发起连接时幂等忽略', stateMachineId='connection-lifecycle',
                                  newTransitions=[dict(id='i-connect-again', fromStateId='connecting', toStateId='connecting', eventId='connect')]))
        self.assertEqual('ready', packet['status'])
        self.assertEqual('L1', packet['scope']['governanceLevel'])
        self.assertTrue(packet['sproutEntrance']['required'])
        self.assertEqual(['server/services/legacy_service.py'], packet['sproutEntrance']['forbidInlineInto'])
        self.assertEqual('legacy-service', packet['restrictedEntangled'][0]['unitId'])
        posts = next(z for z in packet['protectedZones'] if z.get('moduleId') == 'posts')
        self.assertEqual('black-box', posts['mode'])
        self.assertFalse(posts['blocking'])
        self.assertEqual([], packet['blockers'])

    def test_unaligned_handoff_blocks(self):
        packet = compute(self.ir, dict(moduleId='diet', summary='饮食标签改走帖子公开接口', boundaryIds=['diet-tag-handoff'], changesHandoff=True))
        self.assertEqual('blocked', packet['status'])
        self.assertEqual('unaligned-handoff', packet['blockers'][0]['kind'])

    def test_blocking_gap_and_unready_module(self):
        packet = compute(self.ir, dict(moduleId='im', summary='连接中断线改为重连', stateMachineId='connection-lifecycle',
                                       transitionIds=['i-connecting-lost']))
        self.assertEqual('blocked', packet['status'])
        self.assertEqual('blocking-gap', packet['blockers'][0]['kind'])
        ir = build_ir(self.model, module_ids=['im'])
        packet = compute(ir, dict(moduleId='posts', summary='任意改动'))
        self.assertEqual('module-not-ready', packet['blockers'][0]['kind'])

    def test_precheck_reports_new_risks(self):
        packet = compute(self.ir, dict(moduleId='posts', summary='新增撤回事件', stateMachineId='post-lifecycle',
                                       newEvents=[dict(id='withdraw', name='撤回')],
                                       newTransitions=[dict(id='p-withdraw', fromStateId='reviewing', toStateId='draft', eventId='withdraw')]))
        precheck = packet['acceptance']['beforeCoding'][1]
        self.assertEqual('failed', precheck['status'])
        self.assertIn(dict(stateId='published', eventId='withdraw'), precheck['findings']['newUnhandledCells'])
        self.assertEqual('ready', packet['status'])

    def test_invalid_requests_rejected(self):
        for request in (dict(moduleId='ghost', summary='x'), dict(moduleId='posts', summary=''),
                        dict(moduleId='posts', summary='x', stateMachineId='post-lifecycle', transitionIds=['missing']),
                        dict(moduleId='posts', summary='x', invented=True),
                        dict(moduleId='posts', summary='x', stateMachineId='post-lifecycle',
                             newTransitions=[dict(id='bad', fromStateId='draft', toStateId='nowhere', eventId='submit')])):
            with self.assertRaises(ModelError):
                compute(self.ir, request)

    def test_export_json_and_markdown(self):
        files = export(self.ir, dict(moduleId='posts', summary='审核中重复提交按幂等忽略', stateMachineId='post-lifecycle',
                                     newTransitions=[dict(id='p-idem', fromStateId='reviewing', toStateId='reviewing', eventId='submit')]))
        self.assertEqual({'change-control-packet.json', 'change-control-packet.md'}, set(files))
        text = files['change-control-packet.md'].decode()
        for heading in ('允许修改', '允许新建路径模式', '纯核禁止引入依赖', '关联跨模块契约测试靶点', '保护禁区', '必守设计模式', '验收准星'):
            self.assertIn(heading, text)
        self.assertEqual('ready', json.loads(files['change-control-packet.json'])['status'])

    def test_l2_packet_exports_tiered_targets_and_uninflated_model_drift_baseline(self):
        # 构造粗粒度多文件 owned codeUnit（含 4 个源码文件），验证单条 DRIFT 迁移的模型级基线精确为 1 而不放大为文件数
        multi_file_model = copy.deepcopy(self.model)
        posts_unit = next(u for u in multi_file_model['codeOwnership']['owned'] if u['moduleId'] == 'posts')
        posts_unit['paths'] = [
            'server/posts/models.py',
            'server/posts/service.py',
            'server/posts/repository.py',
            'server/posts/serializer.py',
        ]
        post_sm = next(sm for sm in multi_file_model['stateMachines'] if sm['id'] == 'post-lifecycle')
        for tr in post_sm['transitions']:
            if tr['id'] == 'p-legacy':
                tr['codeUnitRefs'] = [posts_unit['id']]
        multi_file_model['semanticReviews'] = []
        draft_ir = build_ir(multi_file_model, module_ids=['posts', 'im'])
        decisions = [
            decision_for(draft_ir, 'posts', 'L2', '合成负责人', '微创抽核并锁死跨模块分享交接'),
            decision_for(draft_ir, 'im', 'L0', '合成负责人', '暂缓会话模块改造'),
        ]
        approved_ir = build_ir(multi_file_model, module_ids=['posts', 'im'], decisions=decisions)
        posts_handoff = next(m['handoff'] for m in approved_ir['governance']['modules'] if m['moduleId'] == 'posts')
        self.assertEqual(1, posts_handoff['modelMetrics']['driftTransitions']['baseline'])
        self.assertEqual(['post-lifecycle#p-legacy'], posts_handoff['modelMetrics']['driftTransitions']['refs'])
        self.assertGreaterEqual(len(posts_handoff['fileMetrics']), 4)

        packet = compute(
            approved_ir,
            dict(
                moduleId='posts',
                summary='审核中重复提交按幂等忽略',
                stateMachineId='post-lifecycle',
                newTransitions=[dict(id='p-idem-2', fromStateId='reviewing', toStateId='reviewing', eventId='submit')],
            ),
        )
        self.assertEqual('ready', packet['status'])
        self.assertEqual('L2', packet['scope']['governanceLevel'])
        self.assertIn('server/posts/**/*kernel*', packet['allowedNewFileGlobs'])
        self.assertIn('tests/posts/**', packet['allowedNewFileGlobs'])
        self.assertIn('@nestjs/*', packet['forbiddenImports'])
        self.assertEqual(1, packet['modelMetrics']['driftTransitions']['baseline'])
        self.assertEqual(posts_handoff['fileMetrics'], packet['fileMetrics'])

        tier1 = packet['testTargets']['tier1UnitMatrix'][0]
        self.assertEqual('post-lifecycle', tier1['stateMachineId'])
        self.assertTrue(tier1['required'])
        self.assertIn('p-legacy', tier1['driftTransitions'])
        self.assertTrue(tier1['verifiedTransitions'])

        share = next(c for c in packet['contractTargets'] if c['boundaryId'] == 'share-handoff')
        self.assertTrue(share['required'])
        self.assertEqual({'im': 'L0'}, share['peerGovernanceLevels'])


if __name__ == '__main__':
    unittest.main()
