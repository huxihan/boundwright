"""测试 boundwright/playground.py 与内置迷你存量靶场夹具：沙箱 Git 初始化、非空目录拒写与零依赖实跑。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright.playground import PlaygroundError, initialize_playground  # noqa: E402
from boundwright.quickstart import initialize_quickstart  # noqa: E402
from boundwright.workspace_status import inspect_workspace_status  # noqa: E402


class PlaygroundFixtureTests(unittest.TestCase):
    def test_empty_dir_sandbox_git_init_and_zero_dep_interactive_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty_target = Path(tmp).resolve() / 'sandbox-playground'
            empty_target.mkdir()

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = bw_cli.main(['playground', '--output', str(empty_target), '--json'])
            self.assertEqual(0, rc)
            res = json.loads(buf.getvalue())
            self.assertEqual('playground-ready', res['status'])
            self.assertTrue(res['gitInitialized'])
            self.assertTrue(bool(res['initialCommit']))
            self.assertTrue((empty_target / '.git').is_dir())
            self.assertTrue((empty_target / 'PLAYGROUND.md').is_file())
            self.assertTrue((empty_target / 'PLAYGROUND.en.md').is_file())
            self.assertTrue((empty_target / 'orders/service.py').is_file())
            self.assertTrue((empty_target / 'coupons/wallet.py').is_file())
            self.assertTrue((empty_target / 'shared/db.py').is_file())

            # 1. 在完全隔离（-I）无第三方包的 Python 解释器下直接实跑靶场业务脚本
            demo_proc = subprocess.run(
                [sys.executable, '-I', 'demo_cli.py', '--json'],
                cwd=empty_target,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, demo_proc.returncode, demo_proc.stderr or demo_proc.stdout)
            demo_out = json.loads(demo_proc.stdout)
            self.assertEqual(1500, demo_out['createdPayableCents'])
            self.assertTrue(demo_out['driftShippedAndCancelledSimultaneously'])
            self.assertGreaterEqual(demo_out['availableCouponsAfterDriftCancel'], 1)
            self.assertTrue(demo_out['gapStuckInRefundPendingAfterTimeout'])

            # 2. 立即可在靶场上运行 bw status 与 bw quickstart --focus orders
            st = inspect_workspace_status(empty_target)
            self.assertEqual('uninitialized', st['stage'])

            qs = initialize_quickstart(empty_target, focus='orders')
            self.assertEqual('orders', qs['focusPath'])
            self.assertEqual(['coupons', 'shared'], qs['peripheralPaths'])

    def test_refuses_non_empty_directory_without_polluting_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            non_empty = Path(tmp).resolve() / 'existing-project'
            non_empty.mkdir()
            sentinel = non_empty / 'important.py'
            sentinel.write_text('PRODUCTION_CODE = True\n', encoding='utf-8')

            with self.assertRaises(PlaygroundError):
                initialize_playground(output=non_empty)

            # CLI 同样报错退出且绝不新增或改动任何文件
            rc = bw_cli.main(['playground', '--output', str(non_empty), '--json'])
            self.assertEqual(1, rc)
            self.assertEqual(['important.py'], [p.name for p in non_empty.iterdir()])
            self.assertEqual('PRODUCTION_CODE = True\n', sentinel.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
