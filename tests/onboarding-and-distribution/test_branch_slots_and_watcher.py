"""本地按 Git 分支分槽快照隔离、热切槽位、新分支分叉预警与受控/黑盒源码漂移监听单测。"""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from boundwright.git_watcher import (
    GitWorkspaceWatcher,
    branch_slot_dir,
    branch_slot_name,
    evaluate_git_and_workspace_sync,
    probe_git_state,
    read_active_branch_pointer,
    record_branch_slot_baseline,
    resolve_workspace_paths,
    sandbox_git_env,
)
from boundwright.playground import initialize_playground
from boundwright.workspace_status import locate_latest_blueprint


def _git(ws: Path, *args: str) -> str:
    env = dict(
        sandbox_git_env(),
        GIT_AUTHOR_NAME='Test User',
        GIT_AUTHOR_EMAIL='test@boundwright.local',
        GIT_COMMITTER_NAME='Test User',
        GIT_COMMITTER_EMAIL='test@boundwright.local',
    )
    proc = subprocess.run(['git', *args], cwd=ws, env=env, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _seed_fake_blueprint_slot(ws: Path, branch: str, *, label: str) -> Path:
    sdir = branch_slot_dir(ws, branch)
    snap_dir = sdir / 'blueprint/snapshots/snapshot-00000001'
    snap_dir.mkdir(parents=True, exist_ok=True)
    ir = {
        'contractVersion': '3.0',
        'project': {'id': 'pg', 'name': label},
        'modules': [
            {
                'id': 'orders',
                'name': '订单',
                'ownership': {
                    'owned': [{'id': 'orders-svc', 'moduleId': 'orders', 'paths': ['orders/service.py'], 'symbols': [], 'sourceRefs': []}],
                    'entangledDrift': [],
                },
            },
            {
                'id': 'coupons',
                'name': '优惠券',
                'ownership': {
                    'owned': [{'id': 'coupons-wallet', 'moduleId': 'coupons', 'paths': ['coupons/wallet.py'], 'symbols': [], 'sourceRefs': []}],
                    'entangledDrift': [],
                },
            },
        ],
        'governance': {
            'modules': [
                {'moduleId': 'orders', 'decision': {'status': 'approved', 'level': 'L2'}},
                {'moduleId': 'coupons', 'decision': {'status': 'deferred', 'level': 'L0'}},
            ],
        },
        'stateMachines': [],
        'boundaries': [],
    }
    (snap_dir / 'statechart-ir.json').write_text(json.dumps(ir, ensure_ascii=False), encoding='utf-8')
    (snap_dir / 'inspector.html').write_text(f'<html><body>{label}</body></html>', encoding='utf-8')
    (snap_dir / 'index.md').write_text(f'# {label}\n', encoding='utf-8')
    (sdir / 'blueprint/CURRENT.json').write_text(
        json.dumps({'revision': 1, 'directory': 'snapshots/snapshot-00000001', 'identity': f'bp-{branch}'}, ensure_ascii=False),
        encoding='utf-8',
    )
    commit = probe_git_state(ws)['headCommit']
    record_branch_slot_baseline(
        ws,
        branch=branch,
        head_commit=commit,
        model_binding={'modelId': f'model-{branch}', 'revision': 1, 'digest': 'a' * 64},
        controlled_paths=['orders/service.py'],
        protected_paths=['coupons/wallet.py'],
    )
    return snap_dir


class BranchSlotsAndWatcherTests(unittest.TestCase):
    def test_slot_name_prevents_slash_dash_collision_and_legacy_fallback_works(self):
        self.assertNotEqual(branch_slot_name('feat/order-cancel'), branch_slot_name('feat-order/cancel'))
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'legacy-ws'
            initialize_playground(output=ws)
            legacy_snap = ws / '.boundwright/blueprint/snapshots/snapshot-00000001'
            legacy_snap.mkdir(parents=True)
            (legacy_snap / 'inspector.html').write_text('<html>legacy</html>', encoding='utf-8')
            (legacy_snap / 'statechart-ir.json').write_text('{}', encoding='utf-8')
            (ws / '.boundwright/blueprint/CURRENT.json').write_text(
                json.dumps({'revision': 1, 'directory': 'snapshots/snapshot-00000001'}),
                encoding='utf-8',
            )
            resolved = resolve_workspace_paths(ws)
            self.assertEqual('legacy-root', resolved['mode'])
            bp = locate_latest_blueprint(ws)
            self.assertIsNotNone(bp)
            self.assertEqual(str(legacy_snap), bp['snapshotDir'])

    def test_switch_between_cached_branches_hot_swaps_and_unsynced_branch_diverges(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'repo'
            initialize_playground(output=ws)
            main_branch = probe_git_state(ws)['branch']
            main_snap = _seed_fake_blueprint_slot(ws, main_branch, label='Main Blueprint')

            # 创建并切往第二个已建快照分支 feat/refactor
            _git(ws, 'checkout', '-b', 'feat/refactor')
            (ws / 'orders/service.py').write_text(
                (ws / 'orders/service.py').read_text(encoding='utf-8') + '\n# refactor branch note\n',
                encoding='utf-8',
            )
            _git(ws, 'add', 'orders/service.py')
            _git(ws, 'commit', '--no-gpg-sign', '-m', 'feat: update orders on branch')
            feat_snap = _seed_fake_blueprint_slot(ws, 'feat/refactor', label='Feat Blueprint')

            events: list[dict] = []
            watcher = GitWorkspaceWatcher(ws, interval_sec=0.1, on_event=events.append)
            init_state = watcher.current_state()
            self.assertEqual('clean', init_state['mode'])
            self.assertEqual('feat/refactor', init_state['branch'])
            self.assertEqual(str(feat_snap), locate_latest_blueprint(ws)['snapshotDir'])

            # 1) 切回已有快照的 main 分支 -> 自动热切槽位并推送 switched-clean
            _git(ws, 'checkout', main_branch)
            ev1 = watcher.poll_once()
            self.assertIsNotNone(ev1)
            self.assertEqual('git.changed', ev1['type'])
            self.assertEqual('switched-clean', ev1['payload']['mode'])
            self.assertFalse(ev1['payload']['freezeActions'])
            self.assertEqual(main_branch, read_active_branch_pointer(ws)['branch'])
            self.assertEqual(str(main_snap), locate_latest_blueprint(ws)['snapshotDir'])

            # 2) 切往尚未同步快照的全新分支 feat/unsynced -> 触发 diverged 分叉预警并冻结改造下发
            _git(ws, 'checkout', '-b', 'feat/unsynced')
            ev2 = watcher.poll_once()
            self.assertIsNotNone(ev2)
            self.assertEqual('diverged', ev2['payload']['mode'])
            self.assertTrue(ev2['payload']['freezeActions'])
            self.assertFalse(ev2['payload']['currentSlotSynced'])
            self.assertEqual(main_branch, ev2['payload']['baselineBranch'])

    def test_hand_editing_controlled_and_l0_protected_files_emits_drift_and_violation(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'repo'
            initialize_playground(output=ws)
            cur_branch = probe_git_state(ws)['branch']
            _seed_fake_blueprint_slot(ws, cur_branch, label='Main')

            watcher = GitWorkspaceWatcher(ws, interval_sec=0.1)
            self.assertEqual('clean', watcher.current_state()['mode'])

            # 1) 手改已激活受控模块 orders/service.py -> 检出 dirty 与 driftedModules=['orders']
            orig_orders = (ws / 'orders/service.py').read_text(encoding='utf-8')
            (ws / 'orders/service.py').write_text(orig_orders + '\n# dirty edit\n', encoding='utf-8')
            ev_dirty = watcher.poll_once()
            self.assertIsNotNone(ev_dirty)
            self.assertEqual('dirty', ev_dirty['payload']['mode'])
            self.assertIn('orders', ev_dirty['payload']['driftedModules'])
            self.assertIn('orders/service.py', ev_dirty['payload']['driftedPaths'])
            self.assertFalse(ev_dirty['payload']['freezeActions'])

            # 恢复受控文件，转而修改 L0 黑盒保护区 coupons/wallet.py -> 触发 protected-violation 并冻结下发
            (ws / 'orders/service.py').write_text(orig_orders, encoding='utf-8')
            watcher.poll_once()
            (ws / 'coupons/wallet.py').write_text(
                (ws / 'coupons/wallet.py').read_text(encoding='utf-8') + '\n# illegal L0 edit\n',
                encoding='utf-8',
            )
            ev_prot = watcher.poll_once()
            self.assertIsNotNone(ev_prot)
            self.assertEqual('protected-violation', ev_prot['payload']['mode'])
            self.assertIn('coupons/wallet.py', ev_prot['payload']['protectedZoneViolations'])
            self.assertTrue(ev_prot['payload']['freezeActions'])


if __name__ == '__main__':
    unittest.main()
