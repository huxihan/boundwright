"""本仓自举 Tier 3 定向协调与双轨渲染冒烟测试。

核验按需生成的 .boundwright/self-bootstrap/ 下理解模型与双轨 Statechart 蓝图（文本轨 + 单文件离线 inspector.html）
跨模块协调一致性；当环境变量 BW_RUN_PLAYWRIGHT=1 时同步调用 Playwright Chromium 执行多视口渲染检验。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class SelfBootstrapDualTrackSmokeTests(unittest.TestCase):
    EXPECTED_MODULES = {
        'repository-investigation',
        'system-understanding',
        'understanding-model',
        'document-expression',
        'ui-inspector',
        'repo-hardening',
        'onboarding-and-distribution',
        'issue-feedback',
    }
    EXPECTED_MACHINES = {
        'atomic-snapshot-commit',
        'evidence-reanchor-lifecycle',
        'governance-approval-sync',
        'skill-mount-and-onboarding',
        'action-intent-lifecycle',
        'git-branch-slot-sync',
        'sanitized-feedback-pipeline',
    }

    @staticmethod
    def _current_snapshot(name):
        store = ROOT / '.boundwright/self-bootstrap' / name
        current = json.loads((store / 'CURRENT.json').read_text(encoding='utf-8'))
        return store / current['directory']

    @classmethod
    def setUpClass(cls):
        try:
            model_file = cls._current_snapshot('model') / 'model.json'
            bp_file = cls._current_snapshot('blueprint') / 'inspector.html'
            m_data = json.loads(model_file.read_text(encoding='utf-8'))
            sm_ids = {sm['id'] for sm in m_data.get('stateMachines', ())}
            needs_build = not bp_file.is_file() or sm_ids != cls.EXPECTED_MACHINES or m_data.get('contractVersion') != '1.0'
        except (OSError, ValueError, KeyError, TypeError):
            needs_build = True
        if needs_build:
            proc = subprocess.run(
                [sys.executable, 'assets/repo-hardening/scripts/build_self_bootstrap.py', '--skip-run', '--no-mount-skill'],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr or proc.stdout)

    def test_self_bootstrap_dual_track_smoke(self):
        model_snap = self._current_snapshot('model')
        bp_snap = self._current_snapshot('blueprint')
        self.assertTrue((model_snap / 'model.json').is_file(), '缺少本仓自举 model.json')
        self.assertTrue((bp_snap / 'inspector.html').is_file(), '缺少本仓自举 inspector.html')

        p_model = subprocess.run(
            [
                sys.executable,
                'assets/understanding-model/scripts/validate_model.py',
                str(model_snap / 'model.json'),
                '--tasks',
                str(model_snap / 'tasks.json'),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, p_model.returncode, p_model.stderr or p_model.stdout)

        p_bp = subprocess.run(
            [
                sys.executable,
                'assets/document-expression/scripts/expression_check.py',
                'validate',
                str(bp_snap),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, p_bp.returncode, p_bp.stderr or p_bp.stdout)
        self.assertTrue(json.loads(p_bp.stdout)['valid'])

        ir_data = json.loads((bp_snap / 'statechart-ir.json').read_text(encoding='utf-8'))
        self.assertEqual(self.EXPECTED_MODULES, {m['id'] for m in ir_data['modules']})
        self.assertEqual(self.EXPECTED_MACHINES, {sm['id'] for sm in ir_data['stateMachines']})
        for sm in ir_data['stateMachines']:
            self.assertTrue(sm['structurallyClean'], f"状态机存在结构缺陷: {sm['id']} -> {sm['summary']}")

        inspector_html = (bp_snap / 'inspector.html').read_text(encoding='utf-8')
        self.assertIn('id="statechart-ir-data"', inspector_html)
        for mid in self.EXPECTED_MODULES:
            self.assertIn(mid, inspector_html)
        for sm_id in self.EXPECTED_MACHINES:
            self.assertIn(sm_id, inspector_html)

        if os.environ.get('BW_RUN_PLAYWRIGHT') == '1':
            with tempfile.TemporaryDirectory() as tmp:
                p_pw = subprocess.run(
                    [
                        'node',
                        'tests/e2e/render_check.cjs',
                        '--inspector',
                        f'self-bootstrap={bp_snap / "inspector.html"}',
                        '--output',
                        tmp,
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(0, p_pw.returncode, p_pw.stderr or p_pw.stdout)


if __name__ == '__main__':
    unittest.main()
