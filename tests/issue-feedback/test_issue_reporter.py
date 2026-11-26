"""issue_reporter.py 单元测试：离线 Mock gh 桩覆盖默认阻断、preview-confirm 门控、新建、查重拦截、冷却跳过与断网降级。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / 'assets/issue-feedback/scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from consent_store import grant_consent  # noqa: E402
from issue_reporter import compute_fault_fingerprint, report_fault  # noqa: E402


class MockGhStub:
    """纯内存离线 gh CLI 模拟桩，记录全部命令调用并按预设场景返回响应。"""

    def __init__(self, *, auth_ok=True, open_issues=None, list_fail=False, create_fail=False, created_num=108):
        self.auth_ok = auth_ok
        self.open_issues = list(open_issues or [])
        self.list_fail = list_fail
        self.create_fail = create_fail
        self.created_num = created_num
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str]) -> dict:
        self.calls.append(list(argv))
        if argv[:3] == ['gh', 'auth', 'status']:
            return {'returncode': 0 if self.auth_ok else 1, 'stdout': 'Logged in' if self.auth_ok else '', 'stderr': ''}
        if argv[:3] == ['gh', 'issue', 'list']:
            if self.list_fail:
                return {'returncode': 1, 'stdout': '', 'stderr': 'network unreachable'}
            return {'returncode': 0, 'stdout': json.dumps(self.open_issues), 'stderr': ''}
        if argv[:3] == ['gh', 'issue', 'create']:
            if self.create_fail:
                return {'returncode': 1, 'stdout': '', 'stderr': '503 service unavailable'}
            return {
                'returncode': 0,
                'stdout': f'https://github.com/huxihan/boundwright/issues/{self.created_num}\n',
                'stderr': '',
            }
        raise AssertionError(f'未预期的 gh 命令调用: {argv}')


class IssueReporterTests(unittest.TestCase):
    def _sample_fault(self) -> dict:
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

    def _fixed_env_meta(self) -> dict:
        return {
            'os': 'Darwin',
            'pythonVersion': '3.12',
            'nodeMajor': None,
            'toolVersion': '1.0.0',
            'toolCommit': None,
        }

    def test_default_off_makes_zero_gh_calls_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            gh = MockGhStub()
            res = report_fault(
                self._sample_fault(),
                workspace_root=ws,
                environment=self._fixed_env_meta(),
                gh_runner=gh,
                env={},
            )
            self.assertEqual('blocked-consent-off', res['status'])
            self.assertEqual([], gh.calls)
            self.assertFalse((ws / '.boundwright').exists())

    def test_preview_confirm_requires_explicit_per_incident_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            grant_consent(ws, mode='preview-confirm', explicitly_agreed=True)
            gh = MockGhStub(created_num=55)

            # 1) 未传确认：仅返回待审预览草稿，不调用 gh
            draft = report_fault(
                self._sample_fault(),
                workspace_root=ws,
                environment=self._fixed_env_meta(),
                gh_runner=gh,
                user_confirmed=None,
                env={},
            )
            self.assertEqual('preview-ready-awaiting-confirm', draft['status'])
            self.assertIn('aek-repro-v1', draft['preview']['body'])
            self.assertEqual([], gh.calls)

            # 2) 用户拒绝：终止外发，不调用 gh
            declined = report_fault(
                self._sample_fault(),
                workspace_root=ws,
                environment=self._fixed_env_meta(),
                gh_runner=gh,
                user_confirmed=False,
                env={},
            )
            self.assertEqual('cancelled-by-user', declined['status'])
            self.assertEqual([], gh.calls)

            # 3) 用户明确核准：执行查重并创建新 Issue
            approved = report_fault(
                self._sample_fault(),
                workspace_root=ws,
                environment=self._fixed_env_meta(),
                gh_runner=gh,
                user_confirmed=True,
                now_epoch=1_700_000_000.0,
                env={},
            )
            self.assertEqual('created-issue', approved['status'])
            self.assertEqual(55, approved['issueNumber'])
            self.assertEqual(3, len(gh.calls))  # auth status + issue list + issue create

    def test_auto_submit_creates_issue_then_hits_local_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            grant_consent(ws, mode='auto-submit', explicitly_agreed=True)
            gh = MockGhStub(created_num=88)

            first = report_fault(
                self._sample_fault(),
                workspace_root=ws,
                environment=self._fixed_env_meta(),
                gh_runner=gh,
                now_epoch=1_700_000_000.0,
                cooldown_seconds=7 * 86400,
                env={},
            )
            self.assertEqual('created-issue', first['status'])
            self.assertEqual(88, first['issueNumber'])
            self.assertEqual('aek-fault:77aaf5125ccf', first['fingerprint'])

            # 冷却窗口内再次触发同一故障：本地直接跳过，零远端调用
            gh_second = MockGhStub(created_num=89)
            second = report_fault(
                self._sample_fault(),
                workspace_root=ws,
                environment=self._fixed_env_meta(),
                gh_runner=gh_second,
                now_epoch=1_700_000_000.0 + 3600,
                cooldown_seconds=7 * 86400,
                env={},
            )
            self.assertEqual('skipped-cooldown', second['status'])
            self.assertEqual(88, second['issueNumber'])
            self.assertEqual([], gh_second.calls)

            # 超过 7 天冷却期后允许重新发起远端检查
            gh_third = MockGhStub(created_num=90)
            third = report_fault(
                self._sample_fault(),
                workspace_root=ws,
                environment=self._fixed_env_meta(),
                gh_runner=gh_third,
                now_epoch=1_700_000_000.0 + 8 * 86400,
                cooldown_seconds=7 * 86400,
                env={},
            )
            self.assertEqual('created-issue', third['status'])
            self.assertEqual(90, third['issueNumber'])

    def test_remote_open_issue_deduplication_prevents_duplicate_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            grant_consent(ws, mode='auto-submit', explicitly_agreed=True)
            fp = compute_fault_fingerprint(
                '1',
                'assets/document-expression/scripts/statechart_checker.py',
                'analyze_machine',
                'KeyError',
                'AEK_INTERNAL_EXCEPTION',
            )
            gh = MockGhStub(
                open_issues=[
                    {
                        'number': 12,
                        'url': 'https://github.com/huxihan/boundwright/issues/12',
                        'title': f'[{fp}] uncaught-runtime-exception: statechart_checker.py',
                    }
                ]
            )
            res = report_fault(
                self._sample_fault(),
                workspace_root=ws,
                environment=self._fixed_env_meta(),
                gh_runner=gh,
                now_epoch=1_700_000_000.0,
                env={},
            )
            self.assertEqual('deduplicated-existing-issue', res['status'])
            self.assertEqual(12, res['issueNumber'])
            self.assertEqual('https://github.com/huxihan/boundwright/issues/12', res['issueUrl'])
            # 仅调用了 auth status 与 issue list，绝不调用 issue create
            self.assertEqual(['gh', 'auth', 'status'], gh.calls[0])
            self.assertEqual(['gh', 'issue', 'list'], gh.calls[1][:3])
            self.assertEqual(2, len(gh.calls))

    def test_unauthenticated_or_offline_falls_back_to_local_outbox(self):
        for scenario_name, stub in (
            ('unauthenticated', MockGhStub(auth_ok=False)),
            ('network-down-on-list', MockGhStub(auth_ok=True, list_fail=True)),
            ('network-down-on-create', MockGhStub(auth_ok=True, create_fail=True)),
        ):
            with self.subTest(scenario=scenario_name), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp).resolve()
                grant_consent(ws, mode='auto-submit', explicitly_agreed=True)
                res = report_fault(
                    self._sample_fault(),
                    workspace_root=ws,
                    environment=self._fixed_env_meta(),
                    gh_runner=stub,
                    now_epoch=1_700_000_000.0,
                    env={},
                )
                self.assertEqual('saved-offline-outbox', res['status'])
                outbox_file = Path(res['outboxPath'])
                self.assertTrue(outbox_file.is_file())
                content = outbox_file.read_text(encoding='utf-8')
                self.assertIn('aek-fault:77aaf5125ccf', content)
                self.assertIn('```json aek-repro-v1', content)


if __name__ == '__main__':
    unittest.main()
