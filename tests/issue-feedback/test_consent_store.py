"""consent_store.py 单元测试：默认 off、双挡切换、一键撤回、条款主版本失效、O_NOFOLLOW 防符号链接与环境变量硬锁。"""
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

from consent_store import (  # noqa: E402
    CURRENT_TERMS_VERSION,
    FORCE_OFF_ENV_VAR,
    ConsentError,
    get_effective_consent,
    grant_consent,
    load_terms_template,
    revoke_consent,
)


class ConsentStoreTests(unittest.TestCase):
    def test_default_off_without_creating_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            eff = get_effective_consent(ws, env={})
            self.assertFalse(eff['authorized'])
            self.assertEqual('off', eff['effectiveMode'])
            self.assertEqual('not-configured-default-off', eff['reason'])
            self.assertFalse((ws / '.boundwright').exists(), '只读检查默认状态不得产生任何磁盘目录副作用')

    def test_requires_explicit_agreement_to_enable(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            with self.assertRaises(ConsentError):
                grant_consent(ws, mode='preview-confirm', explicitly_agreed=False)
            self.assertFalse((ws / '.boundwright/feedback/consent.json').exists())

    def test_grant_switch_modes_and_revoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            terms = load_terms_template()
            self.assertEqual(64, len(terms['termsSha256']))

            rec1 = grant_consent(
                ws,
                mode='preview-confirm',
                explicitly_agreed=True,
                terms_version=CURRENT_TERMS_VERSION,
                timestamp='2026-11-25T10:00:00+00:00',
            )
            self.assertEqual('preview-confirm', rec1['mode'])
            self.assertEqual(terms['termsSha256'], rec1['termsSha256'])

            eff1 = get_effective_consent(ws, env={})
            self.assertTrue(eff1['authorized'])
            self.assertEqual('preview-confirm', eff1['effectiveMode'])

            rec2 = grant_consent(
                ws,
                mode='auto-submit',
                explicitly_agreed=True,
                terms_version=CURRENT_TERMS_VERSION,
                timestamp='2026-11-25T11:00:00+00:00',
            )
            self.assertEqual('auto-submit', rec2['mode'])
            self.assertEqual('2026-11-25T10:00:00+00:00', rec2['consentedAt'])

            eff2 = get_effective_consent(ws, env={})
            self.assertTrue(eff2['authorized'])
            self.assertEqual('auto-submit', eff2['effectiveMode'])

            revoked = revoke_consent(ws, timestamp='2026-11-25T12:00:00+00:00')
            self.assertEqual('off', revoked['mode'])
            self.assertFalse(revoked['explicitlyAgreed'])
            self.assertIsNone(revoked['termsVersion'])

            eff3 = get_effective_consent(ws, env={})
            self.assertFalse(eff3['authorized'])
            self.assertEqual('off', eff3['effectiveMode'])
            self.assertEqual('mode-off', eff3['reason'])

    def test_terms_major_version_upgrade_auto_invalidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            grant_consent(ws, mode='auto-submit', explicitly_agreed=True, terms_version='1.2')

            # 同主版本 1.x 下有效
            eff_same_major = get_effective_consent(ws, env={}, required_terms_major=1)
            self.assertTrue(eff_same_major['authorized'])
            self.assertEqual('auto-submit', eff_same_major['effectiveMode'])

            # 条款升级至主版本 2 后，旧 1.2 授权自动失效回退至 off
            eff_upgraded = get_effective_consent(ws, env={}, required_terms_major=2)
            self.assertFalse(eff_upgraded['authorized'])
            self.assertEqual('off', eff_upgraded['effectiveMode'])
            self.assertEqual('terms-major-version-outdated', eff_upgraded['reason'])

    def test_env_force_off_lock_overrides_active_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            grant_consent(ws, mode='auto-submit', explicitly_agreed=True, terms_version='1.0')
            eff = get_effective_consent(ws, env={FORCE_OFF_ENV_VAR: '1'})
            self.assertFalse(eff['authorized'])
            self.assertTrue(eff['forcedOff'])
            self.assertEqual('off', eff['effectiveMode'])
            self.assertEqual('auto-submit', eff['storedMode'])
            self.assertEqual('forced-off-by-env', eff['reason'])

    def test_o_nofollow_rejects_symlinked_feedback_dir_and_consent_file(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside_tmp:
            ws = Path(tmp).resolve()
            outside = Path(outside_tmp).resolve()

            # 1) 符号链接伪造的 .boundwright/feedback 目录必须被拦截
            (ws / '.boundwright').mkdir(parents=True)
            (ws / '.boundwright/feedback').symlink_to(outside)
            with self.assertRaises(ConsentError):
                grant_consent(ws, mode='preview-confirm', explicitly_agreed=True)
            (ws / '.boundwright/feedback').unlink()

            # 2) 正常建立目录后，将 consent.json 替换为符号链接必须被读写双双拦截
            grant_consent(ws, mode='preview-confirm', explicitly_agreed=True)
            consent_file = ws / '.boundwright/feedback/consent.json'
            secret_target = outside / 'hijack.json'
            secret_target.write_text('{}', encoding='utf-8')
            consent_file.unlink()
            consent_file.symlink_to(secret_target)

            eff = get_effective_consent(ws, env={})
            self.assertFalse(eff['authorized'])
            self.assertEqual('off', eff['effectiveMode'])
            self.assertEqual('invalid-consent-record-fail-closed', eff['reason'])
            with self.assertRaises(ConsentError):
                grant_consent(ws, mode='auto-submit', explicitly_agreed=True)

    def test_cli_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            cli = ROOT / 'assets/issue-feedback/scripts/consent_store.py'
            clean_env = {k: v for k, v in os.environ.items() if k != FORCE_OFF_ENV_VAR}

            p_grant = subprocess.run(
                [sys.executable, str(cli), 'grant', '--workspace', str(ws), '--mode', 'preview-confirm', '--agree-terms'],
                cwd=ROOT,
                env=clean_env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_grant.returncode, p_grant.stderr)
            out = json.loads(p_grant.stdout)
            self.assertTrue(out['effective']['authorized'])
            self.assertEqual('preview-confirm', out['effective']['effectiveMode'])

            p_rev = subprocess.run(
                [sys.executable, str(cli), 'revoke', '--workspace', str(ws)],
                cwd=ROOT,
                env=clean_env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, p_rev.returncode, p_rev.stderr)
            self.assertFalse(json.loads(p_rev.stdout)['effective']['authorized'])


if __name__ == '__main__':
    unittest.main()
