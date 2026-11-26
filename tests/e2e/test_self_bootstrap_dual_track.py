"""本仓自举 Tier 3 定向协调与双轨渲染冒烟测试。

核验按需生成的 .boundwright/self-bootstrap/ 下单轨 3.0 理解模型与双轨 Statechart 蓝图（文本轨 + 单文件离线 inspector.html）
跨模块协调一致性；当环境变量 AEK_RUN_PLAYWRIGHT=1 时同步调用 Playwright Chromium 执行多视口渲染检验。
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
    @classmethod
    def setUpClass(cls):
        model_file = ROOT / '.boundwright/self-bootstrap/model/snapshots/snapshot-00000001/model.json'
        bp_file = ROOT / '.boundwright/self-bootstrap/blueprint/snapshots/snapshot-00000001/inspector.html'
        if not (model_file.is_file() and bp_file.is_file()):
            proc = subprocess.run(
                [sys.executable, 'assets/repo-hardening/scripts/build_self_bootstrap.py', '--skip-run'],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr or proc.stdout)

    def test_self_bootstrap_dual_track_smoke(self):
        model_snap = ROOT / '.boundwright/self-bootstrap/model/snapshots/snapshot-00000001'
        bp_snap = ROOT / '.boundwright/self-bootstrap/blueprint/snapshots/snapshot-00000001'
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

        inspector_html = (bp_snap / 'inspector.html').read_text(encoding='utf-8')
        self.assertIn('id="statechart-ir-data"', inspector_html)
        self.assertIn('atomic-snapshot-commit', inspector_html)
        self.assertIn('evidence-reanchor-lifecycle', inspector_html)
        self.assertIn('governance-approval-sync', inspector_html)

        if os.environ.get('BW_RUN_PLAYWRIGHT') == '1' or os.environ.get('AEK_RUN_PLAYWRIGHT') == '1':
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
