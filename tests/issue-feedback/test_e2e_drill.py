"""全链路端到端隐私脱敏与众包反哺演练（test_e2e_drill.py）。

完整演练：
模拟含企业私有路径与中文业务状态名的外部仓库触发本工具内部异常
-> 默认 off 静默阻断核验
-> 显式勾选同意条款（preview-confirm 预览核准）
-> 内部故障分流（同时核验业务 DRIFT 不误报）
-> 阶段 A 白名单脱敏与匿名拓扑重映射
-> 阶段 B 二次反向扫描零私有词元放行
-> Mock gh 开放单查重与创建新 Issue（并验证二次同指纹冷却拦截）
-> ingest_regression.py 从生成的 Issue Markdown 导入回归夹具
-> 自动纳入 tests/crowdsourced-regressions 测试套件实跑通过。
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / 'assets/issue-feedback/scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from consent_store import CURRENT_TERMS_VERSION, grant_consent, load_terms_template  # noqa: E402
from ingest_regression import ingest_from_file  # noqa: E402
from issue_reporter import report_fault  # noqa: E402


class EndToEndSanitizedFeedbackDrillTests(unittest.TestCase):
    def test_full_pipeline_from_private_enterprise_crash_to_crowdsourced_regression_ratchet(self):
        with tempfile.TemporaryDirectory() as tmp:
            base_dir = Path(tmp).resolve()
            # 模拟企业私有业务仓库目录树与内网 Git 远端配置
            corp_ws = base_dir / 'starlight_fintech_settlement'
            for rel_file in (
                'apps/cross_border_pay/fx_freeze_engine.py',
                'apps/cross_border_pay/swift_channel_secret.py',
                'docs/internal_aml_policy.md',
            ):
                f = corp_ws / rel_file
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text('# confidential enterprise code\n', encoding='utf-8')
            (corp_ws / '.git').mkdir()
            (corp_ws / '.git/config').write_text(
                '[remote "origin"]\n\turl = git@git.starlight-bank.internal:core/fx-settlement.git\n',
                encoding='utf-8',
            )

            # 模拟包含中文业务状态名、私有文件路径与敏感凭据的业务模型切片
            private_model_slice = {
                'contractVersion': '3.0',
                'modules': [
                    {
                        'id': 'starlight-fx-clearing',
                        'name': '星光银行跨境外汇清分模块',
                        'purpose': '管控离岸商户实时结汇与反洗钱双人复核冻结',
                    }
                ],
                'stateMachines': [
                    {
                        'id': 'fx-order-settlement-sm',
                        'name': '跨境清分订单状态机',
                        'kind': 'coordination-protocol',
                        'moduleIds': ['starlight-fx-clearing'],
                        'states': [
                            {'id': 'fx-init', 'name': '初始化', 'kind': 'initial', 'parentStateId': None},
                            {'id': 'fx-review-compound', 'name': '风控审查复合区', 'kind': 'compound', 'parentStateId': None},
                            {'id': 'fx-sub-init', 'name': '审查子起点', 'kind': 'initial', 'parentStateId': 'fx-review-compound'},
                            {'id': 'fx-aml-frozen', 'name': '跨境清分冻结', 'kind': 'normal', 'parentStateId': 'fx-review-compound'},
                            {'id': 'fx-dual-review', 'name': '反洗钱人工双签待审', 'kind': 'normal', 'parentStateId': 'fx-review-compound'},
                            {'id': 'fx-payout-completed', 'name': '境外清算打款完成', 'kind': 'terminal', 'parentStateId': None},
                            {'id': 'fx-circuit-aborted', 'name': '高危商户熔断拒付', 'kind': 'terminal', 'parentStateId': None},
                        ],
                        'events': [
                            {'id': 'ev-trigger-aml', 'name': '命中制裁名单预警'},
                            {'id': 'ev-dual-approved', 'name': '合规官双签放行'},
                            {'id': 'ev-bypass-payout', 'name': '越权绕过风控直接出款'},
                            {'id': 'ev-abort-deal', 'name': '确认违规永久拒付'},
                        ],
                        'transitions': [
                            {'fromStateId': 'fx-init', 'toStateId': 'fx-review-compound', 'eventId': None, 'kind': 'allowed', 'entry': True},
                            {'fromStateId': 'fx-sub-init', 'toStateId': 'fx-aml-frozen', 'eventId': None, 'kind': 'allowed', 'entry': True},
                            {
                                'fromStateId': 'fx-aml-frozen',
                                'toStateId': 'fx-dual-review',
                                'eventId': 'ev-trigger-aml',
                                'kind': 'allowed',
                                'diagnosticStatus': 'VERIFIED',
                                'guardRefs': ['aml-sanction-hit-guard@1'],
                                'statement': '命中名单后进入双签待审',
                                'paths': ['/Users/linwei_ceo/starlight_fintech_settlement/apps/cross_border_pay/fx_freeze_engine.py'],
                            },
                            {
                                'fromStateId': 'fx-dual-review',
                                'toStateId': 'fx-payout-completed',
                                'eventId': 'ev-dual-approved',
                                'kind': 'allowed',
                                'diagnosticStatus': 'VERIFIED',
                                'guardRefs': ['chief-compliance-dual-sign@1'],
                            },
                            {
                                'fromStateId': 'fx-aml-frozen',
                                'toStateId': None,
                                'eventId': 'ev-bypass-payout',
                                'kind': 'forbidden',
                            },
                            {
                                'fromStateId': 'fx-review-compound',
                                'toStateId': 'fx-circuit-aborted',
                                'eventId': 'ev-abort-deal',
                                'kind': 'allowed',
                                'diagnosticStatus': 'DRIFT',
                            },
                        ],
                        'invariants': [
                            {
                                'id': 'inv-dual-sign-before-payout',
                                'kind': 'required-guard',
                                'targetStateId': 'fx-payout-completed',
                                'requiredGuardRefs': ['chief-compliance-dual-sign@1'],
                            }
                        ],
                    }
                ],
            }

            # 模拟本工具内部脚本在处理该模型时抛出夹带私有路径、中文业务状态名与 Token 的未捕获异常
            fake_aek = base_dir / 'fake_aek_install'
            internal_script = fake_aek / 'assets/document-expression/scripts/expression_visuals.py'
            internal_script.parent.mkdir(parents=True, exist_ok=True)
            internal_script.write_text(
                "def layout_statechart():\n"
                "    raise IndexError(\n"
                "        '/Users/linwei_ceo/starlight_fintech_settlement/apps/cross_border_pay/fx_freeze_engine.py '\n"
                "        'state=跨境清分冻结 token=ghp_EnterpriseSecretToken9876543210ZYXWVU'\n"
                "    )\n",
                encoding='utf-8',
            )
            ns: dict = {}
            exec(compile(internal_script.read_text(encoding='utf-8'), str(internal_script), 'exec'), ns)
            caught_exc = None
            try:
                ns['layout_statechart']()
            except IndexError as exc:
                caught_exc = exc
            self.assertIsNotNone(caught_exc)

            created_issues: list[dict] = []

            def mock_gh(argv: list[str]) -> dict:
                if argv[:3] == ['gh', 'auth', 'status']:
                    return {'returncode': 0, 'stdout': 'Logged in to github.com', 'stderr': ''}
                if argv[:3] == ['gh', 'issue', 'list']:
                    return {'returncode': 0, 'stdout': json.dumps(created_issues), 'stderr': ''}
                if argv[:3] == ['gh', 'issue', 'create']:
                    idx = argv.index('--title')
                    b_idx = argv.index('--body')
                    issue_obj = {
                        'number': 204,
                        'title': argv[idx + 1],
                        'body': argv[b_idx + 1],
                        'url': 'https://github.com/huxihan/boundwright/issues/204',
                    }
                    created_issues.append(issue_obj)
                    return {'returncode': 0, 'stdout': issue_obj['url'] + '\n', 'stderr': ''}
                raise AssertionError(f'Unexpected gh command: {argv}')

            sim_env = {'USER': 'linwei_ceo'}
            fixed_host_env = {
                'os': 'Darwin',
                'pythonVersion': '3.12',
                'nodeMajor': 'v22',
                'toolVersion': '1.0.0',
                'toolCommit': None,
            }

            # 步骤 1：初始默认 off 下静默跳过，零外部调用
            off_res = report_fault(
                caught_exc,
                workspace_root=corp_ws,
                model_slice=private_model_slice,
                environment=fixed_host_env,
                aek_root=fake_aek,
                gh_runner=mock_gh,
                env=sim_env,
            )
            self.assertEqual('blocked-consent-off', off_res['status'])
            self.assertEqual(0, len(created_issues))

            # 步骤 2：审阅同意条款并显式开启 preview-confirm 模式
            terms = load_terms_template()
            self.assertIn('零大模型参与', terms['text'])
            grant_consent(
                corp_ws,
                mode='preview-confirm',
                explicitly_agreed=True,
                terms_version=CURRENT_TERMS_VERSION,
            )

            # 步骤 2b：核验目标业务仓正常 DRIFT 治理结果绝不误报
            drift_res = report_fault(
                {'diagnosticStatus': 'DRIFT', 'reason': '跨境清分纠缠漂移'},
                workspace_root=corp_ws,
                aek_root=fake_aek,
                gh_runner=mock_gh,
                user_confirmed=True,
                env=sim_env,
            )
            self.assertEqual('ignored-domain-outcome', drift_res['status'])
            self.assertEqual(0, len(created_issues))

            # 步骤 3：生成预览草稿并经人工确认后提交至 Mock gh
            preview_res = report_fault(
                caught_exc,
                workspace_root=corp_ws,
                model_slice=private_model_slice,
                environment=fixed_host_env,
                aek_root=fake_aek,
                gh_runner=mock_gh,
                user_confirmed=None,
                now_epoch=1_750_000_000.0,
                env=sim_env,
            )
            self.assertEqual('preview-ready-awaiting-confirm', preview_res['status'])
            self.assertEqual(0, len(created_issues))

            submitted = report_fault(
                caught_exc,
                workspace_root=corp_ws,
                model_slice=private_model_slice,
                environment=fixed_host_env,
                aek_root=fake_aek,
                gh_runner=mock_gh,
                user_confirmed=True,
                now_epoch=1_750_000_010.0,
                env=sim_env,
            )
            self.assertEqual('created-issue', submitted['status'])
            self.assertEqual(204, submitted['issueNumber'])
            self.assertEqual(1, len(created_issues))

            # 步骤 4：严格核验生成的 GitHub Issue 标题与全文零私有词元残留
            issue_full_markdown = f"# {created_issues[0]['title']}\n\n{created_issues[0]['body']}"
            for secret_or_private in (
                'linwei_ceo',
                'starlight',
                'fintech',
                'cross_border_pay',
                'fx_freeze_engine',
                'swift_channel_secret',
                'git.starlight-bank.internal',
                '星光银行',
                '跨境清分冻结',
                '反洗钱人工双签待审',
                '境外清算打款完成',
                '高危商户熔断拒付',
                '命中制裁名单预警',
                '合规官双签放行',
                'aml-sanction-hit-guard',
                'chief-compliance-dual-sign',
                'ghp_EnterpriseSecretToken9876543210ZYXWVU',
            ):
                self.assertNotIn(secret_or_private, issue_full_markdown)

            # 步骤 5：维护者使用 ingest_regression.py 将该脱敏 Issue 固化为回归夹具并自动纳入测试套件实跑通过
            issue_md_file = base_dir / 'issue-204.md'
            issue_md_file.write_text(issue_full_markdown, encoding='utf-8')
            ingested_cases_dir = base_dir / 'ingested_cases'

            ingest_cli = ROOT / 'assets/issue-feedback/scripts/ingest_regression.py'
            p_ingest = subprocess.run(
                [
                    sys.executable,
                    str(ingest_cli),
                    '--from-file',
                    str(issue_md_file),
                    '--id',
                    '204',
                    '--output-dir',
                    str(ingested_cases_dir),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_ingest.returncode, p_ingest.stderr or p_ingest.stdout)
            ingest_meta = json.loads(p_ingest.stdout)
            self.assertEqual('ingested', ingest_meta['status'])
            self.assertTrue(Path(ingest_meta['caseFile']).is_file())

            p_suite = subprocess.run(
                [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests/crowdsourced-regressions'],
                cwd=ROOT,
                env=dict(os.environ, AEK_CROWDSOURCED_CASES_DIR=str(ingested_cases_dir)),
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_suite.returncode, p_suite.stderr or p_suite.stdout)
            self.assertIn('OK', p_suite.stderr + p_suite.stdout)


if __name__ == '__main__':
    unittest.main()
