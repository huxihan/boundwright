"""feedback_scrubber.py 阶段 B 红蓝对抗测试集：验证残留 1 个私有词元/主机身份/高熵凭据即硬熔断，且通用保留词零误报。"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / 'assets/issue-feedback/scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from feedback_scrubber import (  # noqa: E402
    ScrubbingBreachError,
    collect_private_lexicon,
    enforce_stage_b_gate,
    scrub_fault_report,
)


class ScrubberAdversarialTests(unittest.TestCase):
    def _sample_internal_fault(self) -> dict:
        return {
            'classification': 'TOOL_INTERNAL_FAULT',
            'reportable': True,
            'category': 'uncaught-runtime-exception',
            'errorCode': 'AEK_INTERNAL_EXCEPTION',
            'exceptionType': 'KeyError',
            'entryRelPath': 'assets/document-expression/scripts/statechart_checker.py',
            'entryFunc': 'analyze_machine',
            'operator': 'statechart_checker.analyze_machine',
            'frames': [
                {
                    'relPath': 'assets/document-expression/scripts/statechart_checker.py',
                    'line': 144,
                    'func': 'analyze_machine',
                }
            ],
        }

    def test_clean_report_passes_even_when_target_repo_has_generic_dirs_like_state_model_error(self):
        with tempfile.TemporaryDirectory() as biz_tmp:
            biz_ws = Path(biz_tmp).resolve()
            # 模拟目标业务仓既有通用标准术语目录（state/model/error/events），又有专属私有业务目录（dolphin_forex/aml_vault）
            for rel in (
                'src/state/index.ts',
                'src/model/error.ts',
                'src/events/config.ts',
                'src/dolphin_forex/aml_vault/settlement_ledger.ts',
            ):
                p = biz_ws / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('export const x = 1;\n', encoding='utf-8')

            result = scrub_fault_report(
                self._sample_internal_fault(),
                model_slice={
                    'modules': [{'id': 'dolphin-forex', 'name': '海豚外汇清分'}],
                    'stateMachines': [
                        {
                            'kind': 'entity-lifecycle',
                            'moduleIds': ['dolphin-forex'],
                            'states': [
                                {'id': 'init', 'kind': 'initial', 'parentStateId': None},
                                {'id': 'frozen_vault', 'name': '金库风控冻结', 'kind': 'normal', 'parentStateId': None},
                            ],
                            'events': [{'id': 'audit_pass', 'name': '合规放行'}],
                            'transitions': [
                                {'fromStateId': 'init', 'toStateId': 'frozen_vault', 'eventId': None, 'kind': 'allowed', 'entry': True}
                            ],
                            'invariants': [],
                        }
                    ],
                },
                target_workspace=biz_ws,
                environment={
                    'os': 'Darwin',
                    'pythonVersion': '3.12',
                    'nodeMajor': None,
                    'toolVersion': '1.0.0',
                    'toolCommit': None,
                },
                env={'USER': 'alice_corp_sec'},
            )
            self.assertTrue(result['fingerprint'].startswith('aek-fault:'))
            self.assertIn('```json aek-repro-v1', result['body'])

    def test_adversarial_single_residual_token_triggers_hard_circuit_breaker(self):
        with tempfile.TemporaryDirectory() as biz_tmp:
            biz_ws = Path(biz_tmp).resolve()
            (biz_ws / 'apps/phoenix_billing').mkdir(parents=True)
            (biz_ws / 'apps/phoenix_billing/invoice_reconciler.py').write_text('x = 1\n', encoding='utf-8')
            (biz_ws / '.git').mkdir()
            (biz_ws / '.git/config').write_text(
                '[remote "origin"]\n\turl = git@gitlab.acmecorp.internal:finance/phoenix-ledger.git\n',
                encoding='utf-8',
            )

            clean = scrub_fault_report(
                self._sample_internal_fault(),
                target_workspace=biz_ws,
                environment={
                    'os': 'Linux',
                    'pythonVersion': '3.12',
                    'nodeMajor': None,
                    'toolVersion': '1.0.0',
                    'toolCommit': None,
                },
                env={'USER': 'zhangsan_vip'},
            )
            lexicon = collect_private_lexicon(
                target_workspace=biz_ws,
                model_private_strings={'merchant_ escrow_freeze', '跨境清分冻结', 'vipPayGate'},
                env={'USER': 'zhangsan_vip'},
            )

            # 红队逐项注入仅 1 个私有词元或凭据特征，验证 100% 触发 ScrubbingBreachError
            adversarial_injections = [
                ('单个目标仓私有目录名词元', 'phoenix'),
                ('单个目标仓文件名驼峰/下划线词元', 'reconciler'),
                ('机器登录用户名', 'zhangsan_vip'),
                ('模型驼峰业务词拆分词元', 'vipPayGate'),
                ('中文业务状态词', '跨境清分冻结'),
                ('Unix 绝对私有路径', '/Users/ceo/secret/app.py'),
                ('Windows 绝对私有路径', r'C:\Users\bob\pay\core.ts'),
                ('GitHub 个人访问令牌', 'ghp_1234567890abcdefghijklmnopqrstuv'),
                ('OpenAI 密钥前缀', 'sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz987654'),
                ('AWS Access Key', 'AKIAIOSFODNN7EXAMPLE'),
                ('高熵随机 Base64/Hex 凭据串', '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08'),
                ('私有 Git 远端地址', 'git@gitlab.acmecorp.internal:finance/phoenix-ledger.git'),
                ('企业内网邮箱', 'sec-ops@acmecorp.internal'),
            ]

            for case_label, injected in adversarial_injections:
                with self.subTest(case=case_label):
                    tampered_body = clean['body'] + f'\n<!-- residual: {injected} -->\n'
                    with self.assertRaises(ScrubbingBreachError, msg=f'{case_label} 未触发硬熔断: {injected}'):
                        enforce_stage_b_gate(clean['title'], tampered_body, lexicon=lexicon)
                    # 同时验证错误文本已对原始敏感值做掩码脱敏，不在报错中二次完整回显长密钥
                    try:
                        enforce_stage_b_gate(clean['title'], tampered_body, lexicon=lexicon)
                    except ScrubbingBreachError as err:
                        if len(injected) > 6:
                            self.assertNotIn(injected, str(err))


if __name__ == '__main__':
    unittest.main()
