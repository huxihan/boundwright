"""测试一键自举安装器（boundwright/bootstrap.py）与原生 Agent 插件全家桶清单合法性。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright.bootstrap import BootstrapError, load_registered_workspaces, register_workspace, run_bootstrap  # noqa: E402
from boundwright.installer import install_skills, uninstall_skills  # noqa: E402
from boundwright.playground import initialize_playground  # noqa: E402
from boundwright.workspace_status import run_doctor  # noqa: E402

ALLOWED_PLUGIN_MANIFEST_KEYS = {
    'name',
    'description',
    'logo',
    'suggestedPrompts',
    'displayName',
    'version',
    'author',
    'homepage',
    'repository',
    'disabled',
}


class BootstrapAndPluginBundleTests(unittest.TestCase):
    def test_repo_root_and_exported_plugin_manifests_follow_strict_schema(self):
        root_plugin = json.loads((ROOT / 'plugin.json').read_text(encoding='utf-8'))
        self.assertTrue(set(root_plugin.keys()) <= ALLOWED_PLUGIN_MANIFEST_KEYS)
        self.assertLessEqual(len(root_plugin.get('suggestedPrompts', [])), 3)
        self.assertTrue((ROOT / 'mcp_config.json').is_file())
        self.assertTrue((ROOT / 'hooks.json').is_file())
        self.assertTrue((ROOT / 'skills/bw/SKILL.md').is_file())
        self.assertTrue((ROOT / 'skills/bw/SKILL.en.md').is_file())
        root_workpack_skill = ROOT / 'skills/bw-workpack/SKILL.md'
        self.assertTrue(root_workpack_skill.with_name('SKILL.en.md').is_file())
        self.assertIn('name: bw-workpack', root_workpack_skill.read_text(encoding='utf-8'))
        self.assertTrue((root_workpack_skill.parent / '../../assets/bw-workpack/SKILL.md').is_file())
        self.assertTrue((ROOT / 'scripts/plugin_runner.py').is_file())

        hooks_cfg = json.loads((ROOT / 'hooks.json').read_text(encoding='utf-8'))
        self.assertIn('boundwright-guard', hooks_cfg)
        grp = hooks_cfg['boundwright-guard']
        self.assertIn('PreToolUse', grp)
        self.assertIn('PostToolUse', grp)
        self.assertIn('Stop', grp)
        self.assertIsInstance(grp['PreToolUse'][0]['hooks'], list)
        self.assertIsInstance(grp['Stop'], list)

        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp).resolve() / 'boundwright-plugin'
            res = install_skills(plugin_dir=pdir, bind_local_checkout=True)
            self.assertEqual('installed', res['status'])
            for required in (
                'plugin.json',
                'mcp_config.json',
                'hooks.json',
                'scripts/plugin_runner.py',
                'assets/logo.svg',
                'skills/bw/SKILL.md',
                'skills/bw/SKILL.en.md',
                'skills/bw-workpack/SKILL.en.md',
            ):
                self.assertTrue((pdir / required).is_file(), f'缺失插件打包文件: {required}')

            un = uninstall_skills(plugin_dir=pdir)
            self.assertEqual('uninstalled', un['status'])
            self.assertFalse(pdir.exists())

    def test_idempotent_bootstrap_registers_workspaces_and_preserves_unmanaged_configs(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'
            ag_plugins = base / 'gemini-config/plugins'
            ag_config_json = base / 'gemini-config/config.json'
            ag_config_json.parent.mkdir(parents=True, exist_ok=True)
            ag_config_json.write_text('{"userSetting": "never-touch"}\n', encoding='utf-8')

            # 预置非托管第三方插件与自定义工作区技能，验证零覆盖
            other_plugin = ag_plugins / 'custom-user-plugin'
            other_plugin.mkdir(parents=True)
            (other_plugin / 'plugin.json').write_text('{"name": "custom"}\n', encoding='utf-8')

            ws1 = base / 'repo-alpha'
            ws2 = base / 'repo-beta'
            initialize_playground(output=ws1)
            initialize_playground(output=ws2)

            unmanaged_bw = ws2 / '.agents/skills/bw'
            unmanaged_bw.mkdir(parents=True)
            (unmanaged_bw / 'SKILL.md').write_text('custom user bw skill\n', encoding='utf-8')

            with mock.patch.dict(
                os.environ,
                {
                    'BOUNDWRIGHT_HOME': str(bw_home),
                    'BW_ANTIGRAVITY_PLUGINS_DIR': str(ag_plugins),
                },
                clear=False,
            ):
                r1 = run_bootstrap(ws1, auto_host=True, start_server=False)
                self.assertEqual('bootstrapped', r1['status'])
                self.assertTrue((ws1 / '.agents/skills/bw/SKILL.md').is_file())
                self.assertTrue((ws1 / '.agents/skills/bw-workpack/SKILL.md').is_file())
                self.assertEqual('pending-confirmation', r1['onboarding']['actions']['installPlugin']['status'])
                self.assertFalse((ag_plugins / 'boundwright').exists())
                code = bw_cli.main(['bootstrap', '--workspace', str(ws1), '--install-plugin', '--json'])
                self.assertEqual(0, code)
                self.assertTrue((ag_plugins / 'boundwright/plugin.json').is_file())
                self.assertTrue((ag_plugins / 'boundwright/mcp_config.json').is_file())
                self.assertTrue((ag_plugins / 'boundwright/hooks.json').is_file())

                # 再次对同一仓库与存在非托管同名目录的第二仓库执行 CLI bootstrap，验证幂等且绝不破坏非托管文件
                code = bw_cli.main(['bootstrap', '--workspace', str(ws1), '--auto-host', '--json'])
                self.assertEqual(0, code)
                r2 = run_bootstrap(ws2, auto_host=True, start_server=False)
                self.assertEqual('bootstrapped', r2['status'])
                self.assertTrue(any('保留既有非托管配置' in w for w in r2['warnings']))
                self.assertEqual('custom user bw skill\n', (unmanaged_bw / 'SKILL.md').read_text(encoding='utf-8'))
                self.assertEqual('{"userSetting": "never-touch"}\n', ag_config_json.read_text(encoding='utf-8'))
                self.assertTrue((other_plugin / 'plugin.json').is_file())

                reg = load_registered_workspaces(bw_home)
                self.assertEqual([str(ws2), str(ws1)], [item['path'] for item in reg])

    def test_workspace_skill_coexists_with_openspec_and_degrades_gracefully_in_restricted_sandbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            ws = base / 'repo-self-dogfood'
            initialize_playground(output=ws)

            # 预置多个第三方/工作流技能（模拟 .agents/skills/openspec-*）
            openspec_apply = ws / '.agents/skills/openspec-apply-change/SKILL.md'
            openspec_propose = ws / '.agents/skills/openspec-propose/SKILL.md'
            openspec_apply.parent.mkdir(parents=True, exist_ok=True)
            openspec_propose.parent.mkdir(parents=True, exist_ok=True)
            openspec_apply.write_text('# openspec-apply-change\n', encoding='utf-8')
            openspec_propose.write_text('# openspec-propose\n', encoding='utf-8')

            # 模拟沙箱禁止写入宿主全局主目录（BOUNDWRIGHT_HOME 与 BW_ANTIGRAVITY_PLUGINS_DIR 均无写权限）
            readonly_root = base / 'sandbox-readonly-home'
            readonly_root.mkdir(parents=True)
            os.chmod(readonly_root, 0o555)
            try:
                with mock.patch.dict(
                    os.environ,
                    {
                        'BOUNDWRIGHT_HOME': str(readonly_root / 'bw-home'),
                        'BW_ANTIGRAVITY_PLUGINS_DIR': str(readonly_root / 'gemini/plugins'),
                    },
                    clear=False,
                ):
                    res = run_bootstrap(ws, auto_host=True, start_server=False, install_plugin=True)
                    self.assertEqual('bootstrapped', res['status'])
                    self.assertTrue(res['healthy'])

                    # 宿主全局路径受限仅产生降级告警，不中断工作区级技能幂等挂载
                    ws_mounts = [m for m in res['hostMounts'] if m['target'] == 'workspace-skills']
                    ag_mounts = [m for m in res['hostMounts'] if m['target'] == 'antigravity-plugin']
                    self.assertEqual('installed', ws_mounts[0]['status'])
                    self.assertEqual('failed', ag_mounts[0]['status'])
                    self.assertTrue(any('受沙箱权限限制' in w for w in res['warnings']))

                    # 第三方 openspec-* 技能毫发无损，且托管 /bw 技能安装就绪并支持二次幂等刷新
                    self.assertEqual('# openspec-apply-change\n', openspec_apply.read_text(encoding='utf-8'))
                    self.assertEqual('# openspec-propose\n', openspec_propose.read_text(encoding='utf-8'))
                    self.assertTrue((ws / '.agents/skills/bw/SKILL.md').is_file())
                    self.assertTrue((ws / '.agents/skills/bw/.bw-skill-manifest.json').is_file())

                    res_again = run_bootstrap(ws, auto_host=True, start_server=False)
                    self.assertEqual('bootstrapped', res_again['status'])
                    doc = run_doctor(ws)
                    self.assertTrue(doc['healthy'])
                    self.assertEqual('installed', doc['checks']['skillsMount']['workspaceSkill']['status'])
            finally:
                os.chmod(readonly_root, 0o755)

    def test_fresh_self_checkout_without_boundwright_dir_auto_initializes_snapshots(self):
        import shutil
        import subprocess
        from boundwright.git_watcher import branch_slot_dir

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'
            clone_ws = base / 'boundwright-fresh-clone'
            clone_ws.mkdir()

            for item in ROOT.iterdir():
                if item.name in {'.git', '.boundwright', '.agents', 'openspec', 'evals', 'docs', '__pycache__'}:
                    continue
                dst = clone_ws / item.name
                if item.is_dir():
                    shutil.copytree(
                        item,
                        dst,
                        ignore=shutil.ignore_patterns('node_modules', 'dist', 'dist-test', '__pycache__', '*.pyc'),
                    )
                elif item.is_file():
                    shutil.copy2(item, dst)

            git_env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null')
            subprocess.run(['git', 'init', '-b', 'main'], cwd=clone_ws, env=git_env, check=True, capture_output=True)
            subprocess.run(['git', 'config', 'user.email', 'test@example.com'], cwd=clone_ws, env=git_env, check=True, capture_output=True)
            subprocess.run(['git', 'config', 'user.name', 'Test'], cwd=clone_ws, env=git_env, check=True, capture_output=True)
            subprocess.run(['git', 'add', '-A'], cwd=clone_ws, env=git_env, check=True, capture_output=True)
            subprocess.run(['git', 'commit', '-m', 'fresh clone'], cwd=clone_ws, env=git_env, check=True, capture_output=True)

            self.assertFalse((clone_ws / '.boundwright').exists())
            with mock.patch.dict(os.environ, {'BOUNDWRIGHT_HOME': str(bw_home)}, clear=False):
                res = run_bootstrap(clone_ws, auto_host=False, start_server=False)

            self.assertEqual('bootstrapped', res['status'])
            self.assertTrue((clone_ws / '.boundwright/self-bootstrap/blueprint/CURRENT.json').is_file())
            self.assertTrue((clone_ws / '.boundwright/hardening/CURRENT.json').is_file())
            self.assertTrue((branch_slot_dir(clone_ws) / 'BASELINE.json').is_file())
            self.assertIsNotNone(res['selfBootstrap'])
            self.assertIsNotNone(res['branchBaseline'])

    def test_noninteractive_bootstrap_auto_selects_workpack_adapter_with_recommendation(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'

            # 1) 无 OpenSpec 时自动选用 builtin，不等待输入，结构化输出含推荐信息
            ws_no_os = base / 'repo-without-openspec'
            initialize_playground(output=ws_no_os)
            with (
                mock.patch.dict(os.environ, {'BOUNDWRIGHT_HOME': str(bw_home)}, clear=False),
                mock.patch('boundwright.workpacks.openspec_cli_path', return_value=None),
            ):
                r_builtin = run_bootstrap(ws_no_os, auto_host=False, start_server=False)
            self.assertEqual('bootstrapped', r_builtin['status'])
            self.assertEqual('builtin', r_builtin['workpackAdapter']['selected'])
            self.assertFalse(r_builtin['workpackAdapter']['prompted'])
            self.assertIn('OpenSpec', r_builtin['workpackAdapter']['recommendation'])
            cfg_no_os = json.loads((ws_no_os / '.boundwright/config.json').read_text(encoding='utf-8'))
            self.assertEqual('builtin', cfg_no_os['workpack']['adapter'])

            # 2) 存在 openspec/ 且检测到 CLI 时自动选用 openspec，结构化输出同样含推荐信息
            ws_with_os = base / 'repo-with-openspec'
            initialize_playground(output=ws_with_os)
            (ws_with_os / 'openspec/changes').mkdir(parents=True)
            with (
                mock.patch.dict(os.environ, {'BOUNDWRIGHT_HOME': str(bw_home)}, clear=False),
                mock.patch('boundwright.workpacks.openspec_cli_path', return_value='/usr/local/bin/openspec'),
                mock.patch('subprocess.run', return_value=mock.Mock(returncode=0, stdout='1.0.0\n', stderr='')),
            ):
                r_os = run_bootstrap(ws_with_os, auto_host=False, start_server=False)
            self.assertEqual('bootstrapped', r_os['status'])
            self.assertEqual('openspec', r_os['workpackAdapter']['selected'])
            self.assertFalse(r_os['workpackAdapter']['prompted'])
            self.assertIn('OpenSpec', r_os['workpackAdapter']['recommendation'])
            cfg_os = json.loads((ws_with_os / '.boundwright/config.json').read_text(encoding='utf-8'))
            self.assertEqual('openspec', cfg_os['workpack']['adapter'])

    def test_multi_repo_parent_blocks_plain_bootstrap_and_bootstraps_children_with_group_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            bw_home = base / 'bw-home'
            suite = base / 'acme-platform'
            web_ws = suite / 'acme-web'
            api_ws = suite / 'acme-api'
            initialize_playground(output=web_ws)
            initialize_playground(output=api_ws)

            with mock.patch.dict(os.environ, {'BOUNDWRIGHT_HOME': str(bw_home)}, clear=False):
                with self.assertRaises(BootstrapError) as ctx:
                    run_bootstrap(suite, auto_host=False, start_server=False, explicit_home=bw_home)
                self.assertIn('--group', str(ctx.exception))
                self.assertFalse((suite / '.boundwright').exists())

                res = run_bootstrap(
                    suite,
                    auto_host=False,
                    start_server=False,
                    group_mode=True,
                    group_id='acme-platform',
                    group_name='Acme 平台组',
                    explicit_home=bw_home,
                )
                self.assertEqual('bootstrapped-group', res['status'])
                self.assertTrue((suite / '.boundwright-group.json').is_file())
                self.assertFalse((suite / '.boundwright').exists())
                self.assertEqual(2, len(res['members']))

                # 再次对单个已编组子仓执行 register_workspace 不丢失 groupId / alias
                reg_after = register_workspace(web_ws, explicit_home=bw_home)
                self.assertEqual('acme-platform', reg_after.get('groupId'))
                self.assertEqual('acme-web', reg_after.get('alias'))

                # bootstrap --group 自动将项目组根目录纳入注册表且不污染父目录 .boundwright
                from boundwright.bootstrap import list_available_workspaces
                listed = list_available_workspaces(web_ws, explicit_home=bw_home)
                roots = [w for w in listed if w.get('inCurrentGroup') and w.get('isGroupRoot')]
                self.assertEqual(1, len(roots))
                self.assertEqual(suite.resolve(), Path(roots[0]['path']).resolve())


if __name__ == '__main__':
    unittest.main()
