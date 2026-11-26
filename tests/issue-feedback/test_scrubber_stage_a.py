"""feedback_scrubber.py 阶段 A 白名单构造器单测：内部栈帧提取、丢弃 str(exc)、环境摘要与匿名拓扑单向重映射。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / 'assets/issue-feedback/scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from fault_classifier import classify_exception  # noqa: E402
from feedback_scrubber import build_stage_a_payload, render_issue_markdown  # noqa: E402
from validate_feedback import validate_repro_bundle  # noqa: E402


class ScrubberStageATests(unittest.TestCase):
    def _sample_private_model(self) -> dict:
        return {
            'contractVersion': '3.0',
            'modules': [
                {
                    'id': 'cross-border-clearing',
                    'name': '跨境资金清分核心',
                    'purpose': '处理海豚集团境外商户 T+1 外汇清分与反洗钱冻结',
                    'codeMapping': ['/Users/alice/secret-corp/pay/order.ts', 'apps/pay/clearing_service.ts'],
                }
            ],
            'stateMachines': [
                {
                    'id': 'merchant-settlement-machine',
                    'name': '商户清分状态机',
                    'kind': 'entity-lifecycle',
                    'moduleIds': ['cross-border-clearing'],
                    'states': [
                        {'id': 'init-pseudo', 'name': '起点', 'kind': 'initial', 'parentStateId': None},
                        {'id': 'clearing-box', 'name': '清分处理中复合态', 'kind': 'compound', 'parentStateId': None},
                        {'id': 'clearing-sub-init', 'name': '子起点', 'kind': 'initial', 'parentStateId': 'clearing-box'},
                        {'id': 'aml-frozen', 'name': '跨境清分冻结', 'kind': 'normal', 'parentStateId': 'clearing-box'},
                        {'id': 'settled-done', 'name': '清分完结', 'kind': 'terminal', 'parentStateId': None},
                    ],
                    'events': [
                        {'id': 'evt-aml-release', 'name': '反洗钱解冻放行'},
                        {'id': 'evt-force-payout', 'name': '违规强行打款'},
                    ],
                    'transitions': [
                        {
                            'id': 'tr-0',
                            'fromStateId': 'init-pseudo',
                            'toStateId': 'clearing-box',
                            'eventId': None,
                            'kind': 'allowed',
                            'entry': True,
                        },
                        {
                            'id': 'tr-1',
                            'fromStateId': 'clearing-sub-init',
                            'toStateId': 'aml-frozen',
                            'eventId': None,
                            'kind': 'allowed',
                            'entry': True,
                        },
                        {
                            'id': 'tr-2',
                            'fromStateId': 'aml-frozen',
                            'toStateId': 'settled-done',
                            'eventId': 'evt-aml-release',
                            'kind': 'allowed',
                            'diagnosticStatus': 'VERIFIED',
                            'guardRefs': ['aml-officer-dual-sign@1'],
                            'statement': '双人复核签字后允许清分出款',
                            'evidenceRefs': ['input-secret#read-99'],
                            'paths': ['/Users/alice/secret-corp/pay/order.ts'],
                        },
                        {
                            'id': 'tr-3',
                            'fromStateId': 'aml-frozen',
                            'toStateId': None,
                            'eventId': 'evt-force-payout',
                            'kind': 'forbidden',
                            'guardRefs': [],
                        },
                    ],
                    'invariants': [
                        {
                            'id': 'inv-no-unapproved-settlement',
                            'kind': 'required-guard',
                            'targetStateId': 'settled-done',
                            'requiredGuardRefs': ['aml-officer-dual-sign@1'],
                            'statement': '进入完结态前必须通过反洗钱双签守卫',
                        }
                    ],
                }
            ],
        }

    def test_stage_a_strips_exception_message_paths_and_remaps_topology(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_aek = Path(tmp).resolve()
            internal_script = fake_aek / 'assets/document-expression/scripts/statechart_checker.py'
            internal_script.parent.mkdir(parents=True, exist_ok=True)
            internal_script.write_text(
                "def analyze_machine():\n"
                "    raise KeyError('/Users/alice/secret-corp/pay/order.ts :: 跨境清分冻结 :: sk-SecretKey1234567890ABCDEF')\n",
                encoding='utf-8',
            )
            ns: dict = {}
            exec(compile(internal_script.read_text(encoding='utf-8'), str(internal_script), 'exec'), ns)
            try:
                ns['analyze_machine']()
            except KeyError as exc:
                classified = classify_exception(exc, aek_root=fake_aek, operator='statechart_checker.analyze_machine')

            repro, extracted_private = build_stage_a_payload(
                classified,
                model_slice=self._sample_private_model(),
                environment={
                    'os': 'Darwin',
                    'pythonVersion': '3.12',
                    'nodeMajor': 'v22',
                    'toolVersion': '1.0.0',
                    'toolCommit': None,
                },
            )
            self.assertEqual([], validate_repro_bundle(repro))
            title, body = render_issue_markdown(repro)
            full_dump = json.dumps(repro, ensure_ascii=False) + '\n' + title + '\n' + body

            # 1) 验证原始异常消息、私有路径与业务描述 100% 物理剥离
            for forbidden in (
                '/Users/alice',
                'secret-corp',
                'order.ts',
                'clearing_service.ts',
                '跨境清分冻结',
                '跨境资金清分核心',
                '海豚集团',
                '反洗钱解冻放行',
                'cross-border-clearing',
                'merchant-settlement-machine',
                'aml-frozen',
                'evt-aml-release',
                'aml-officer-dual-sign',
                'inv-no-unapproved-settlement',
                'sk-SecretKey1234567890ABCDEF',
                'statement',
                'summary',
                'evidenceRefs',
            ):
                self.assertNotIn(forbidden, full_dump)

            # 2) 验证单向重映射拓扑结构与复合嵌套保留完整
            topo = repro['topology']
            self.assertEqual([{'id': 'M1'}], topo['modules'])
            sm = topo['stateMachines'][0]
            self.assertEqual(['M1'], sm['moduleIds'])
            self.assertEqual(['S1', 'S2', 'S3', 'S4', 'S5'], [s['id'] for s in sm['states']])
            # S3 与 S4 的复合父状态应重映射为 S2，S5 terminal 归一化为 final
            state_by_id = {s['id']: s for s in sm['states']}
            self.assertEqual('S2', state_by_id['S3']['parentStateId'])
            self.assertEqual('S2', state_by_id['S4']['parentStateId'])
            self.assertEqual('final', state_by_id['S5']['kind'])
            self.assertEqual([{'id': 'E1'}, {'id': 'E2'}], sm['events'])
            self.assertEqual([{'id': 'G1'}], sm['guards'])
            self.assertEqual('I1', sm['invariants'][0]['id'])
            self.assertEqual(['G1'], sm['invariants'][0]['requiredGuardIds'])
            self.assertEqual(1, topo['metrics']['maxNestingDepth'])

            # 3) 原始私有词集合已同步提取供阶段 B 反向扫描
            self.assertIn('跨境清分冻结', extracted_private)
            self.assertIn('cross-border-clearing', extracted_private)


if __name__ == '__main__':
    unittest.main()
