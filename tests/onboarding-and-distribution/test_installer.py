"""测试 boundwright/installer.py：共存安装、非托管同名冲突阻断、全技能展开、插件包导出与无残留卸载。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli, installer  # noqa: E402
from boundwright.installer import MANIFEST_FILENAME, InstallerError, install_skills, uninstall_skills  # noqa: E402


class SkillAndPluginInstallerTests(unittest.TestCase):
    def test_confirmed_setup_installs_then_initializes_and_refreshes_managed_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / 'work'
            ws.mkdir()
            (ws / 'openspec').mkdir()
            openspec = base / 'openspec-cli'
            plugins = base / 'plugins'

            def setup(command, workspace):
                self.assertEqual(ws.resolve(), workspace)
                if command[0] == '/test/npm':
                    openspec.write_text('#!/bin/sh\necho 1.0.0\n', encoding='utf-8')
                    openspec.chmod(0o700)
                else:
                    self.assertEqual([str(openspec), 'init', '--tools', 'none', str(ws.resolve())], command)
                    (ws / 'openspec/changes').mkdir()
                return None

            with (
                mock.patch.dict(os.environ, {'BW_ANTIGRAVITY_PLUGINS_DIR': str(plugins)}),
                mock.patch('boundwright.workpacks.openspec_cli_path', side_effect=lambda: str(openspec) if openspec.exists() else None),
                mock.patch('boundwright.installer.shutil.which', return_value='/test/npm'),
                mock.patch('boundwright.installer._run_optional_setup', side_effect=setup) as execute,
            ):
                ask = mock.Mock(side_effect=['y', 'y'])
                installed = install_skills(workspace=ws, interactive=True, input_fn=ask)
                self.assertEqual(2, ask.call_count)
                self.assertEqual(2, execute.call_count)
                self.assertEqual('openspec', installed['workpackAdapter']['selected'])
                self.assertEqual('initialized', installed['onboarding']['actions']['initOpenSpec']['status'])
                self.assertTrue((plugins / 'boundwright/plugin.json').is_file())

                ask.reset_mock()
                repeated = install_skills(workspace=ws, interactive=True, input_fn=ask)
                ask.assert_not_called()
                self.assertEqual(2, execute.call_count)
                self.assertEqual('installed', repeated['onboarding']['actions']['installPlugin']['status'])

    def test_workspace_install_preserves_bound_plugin_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / 'repo'
            ws.mkdir()
            plugins = base / 'plugins'
            target = plugins / 'boundwright'
            install_skills(plugin_dir=target, bind_local_checkout=True)
            binding_path = target / '.bw-runtime-binding.json'
            expected = json.loads(binding_path.read_text(encoding='utf-8'))
            with mock.patch.dict(os.environ, {'BW_ANTIGRAVITY_PLUGINS_DIR': str(plugins)}):
                result = install_skills(workspace=ws)
            self.assertEqual('installed', result['onboarding']['actions']['installPlugin']['status'])
            self.assertEqual(expected, json.loads(binding_path.read_text(encoding='utf-8')))

    def test_concurrent_workspaces_serialize_host_plugin_install(self):
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=1) as pool:
            base = Path(tmp)
            first, second, plugins = (base / name for name in ('first', 'second', 'plugins'))
            first.mkdir()
            second.mkdir()
            started, finish = Event(), Event()
            write_managed = installer._write_managed_dir

            def write(target, files, *, role):
                if role == 'plugin-bundle' and not started.is_set():
                    started.set()
                    if not finish.wait(5):
                        raise TimeoutError('测试等待第二次安装超时')
                return write_managed(target, files, role=role)

            with (
                mock.patch.dict(os.environ, {'BW_ANTIGRAVITY_PLUGINS_DIR': str(plugins)}),
                mock.patch('boundwright.workpacks.openspec_cli_path', return_value=None),
                mock.patch('boundwright.installer._write_managed_dir', side_effect=write),
            ):
                running = pool.submit(install_skills, workspace=first, install_plugin=True)
                try:
                    self.assertTrue(started.wait(5))
                    competing = install_skills(workspace=second, install_plugin=True)
                    self.assertEqual('busy', competing['onboarding']['actions']['installPlugin']['status'])
                    self.assertTrue((second / '.agents/skills/bw-workpack/SKILL.md').is_file())
                finally:
                    finish.set()
                self.assertEqual('installed', running.result(timeout=5)['onboarding']['actions']['installPlugin']['status'])
            self.assertTrue((plugins / 'boundwright/skills/bw-workpack/SKILL.md').is_file())

    def test_first_install_racing_with_probe_is_busy_for_an_incomplete_bundle(self):
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
            base = Path(tmp).resolve()
            first, second, plugins = (base / name for name in ('first', 'second', 'plugins'))
            first.mkdir()
            second.mkdir()
            target = plugins / 'boundwright'
            probing, created, finish = Event(), Event(), Event()
            verify_target = installer._verify_can_write_managed_dir
            mkdir = Path.mkdir

            def verify(path):
                if path == target and not probing.is_set():
                    probing.set()
                    if not created.wait(5):
                        raise TimeoutError('插件目录未及时建立')
                return verify_target(path)

            def pause_after_mkdir(path, *args, **kwargs):
                mkdir(path, *args, **kwargs)
                if path == target:
                    created.set()
                    if not finish.wait(5):
                        raise TimeoutError('插件探测未及时结束')

            with (
                mock.patch.dict(os.environ, {'BW_ANTIGRAVITY_PLUGINS_DIR': str(plugins)}),
                mock.patch('boundwright.workpacks.openspec_cli_path', return_value=None),
                mock.patch.object(installer, '_verify_can_write_managed_dir', side_effect=verify),
                mock.patch.object(Path, 'mkdir', pause_after_mkdir),
            ):
                observer = pool.submit(install_skills, workspace=first, install_plugin=True)
                self.assertTrue(probing.wait(5))
                writer = pool.submit(install_skills, workspace=second, install_plugin=True)
                try:
                    observed = observer.result(timeout=5)
                    self.assertEqual('busy', observed['onboarding']['actions']['installPlugin']['status'])
                finally:
                    finish.set()
                self.assertEqual('installed', writer.result(timeout=5)['onboarding']['actions']['installPlugin']['status'])
            self.assertTrue((target / 'skills/bw-workpack/SKILL.md').is_file())

    def test_host_plugin_install_can_retry_after_process_exits(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / 'repo'
            workspace.mkdir()
            plugins = Path(tmp) / 'plugins'
            child = '''
import os
from pathlib import Path
import sys
from unittest import mock

from boundwright import installer

with mock.patch.object(installer, '_write_managed_dir', side_effect=lambda *args, **kwargs: os._exit(76)):
    installer.configure_workspace_onboarding(
        Path(sys.argv[1]), 'builtin', interactive=False, install_plugin=True,
        explicit_ag_plugins_dir=sys.argv[2],
    )
'''
            exited = subprocess.run(
                [sys.executable, '-c', child, str(workspace), str(plugins)], cwd=ROOT, timeout=20,
            )
            self.assertEqual(76, exited.returncode)
            self.assertEqual('missing', installer.probe_onboarding(workspace, explicit_ag_plugins_dir=plugins)['plugin']['status'])
            with mock.patch.dict(os.environ, {'BW_ANTIGRAVITY_PLUGINS_DIR': str(plugins)}):
                result = install_skills(workspace=workspace, install_plugin=True)
            self.assertEqual('installed', result['onboarding']['actions']['installPlugin']['status'])
            self.assertTrue((plugins / 'boundwright/skills/bw-workpack/SKILL.md').is_file())

    def test_install_failure_preserves_base_and_store_declaration_prevents_local_init(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            with (
                mock.patch('boundwright.workpacks.openspec_cli_path', return_value=None),
                mock.patch('boundwright.installer.shutil.which', return_value=None),
                mock.patch('boundwright.installer._run_optional_setup') as execute,
            ):
                failed = install_skills(workspace=ws, install_openspec=True, init_openspec=True)
                self.assertEqual('builtin', failed['workpackAdapter']['selected'])
                self.assertIn('npm', failed['onboarding']['actions']['installOpenSpec']['reason'])
                self.assertTrue((ws / '.agents/skills/bw/SKILL.md').is_file())
                self.assertFalse((ws / 'openspec').exists())
                execute.assert_not_called()

                config = ws / 'openspec/config.yaml'
                config.parent.mkdir()
                config.write_text('store: project-store\n', encoding='utf-8')
                result = install_skills(workspace=ws, init_openspec=True)
                self.assertEqual('unverified', result['onboarding']['actions']['initOpenSpec']['status'])
                self.assertEqual('store: project-store\n', config.read_text(encoding='utf-8'))
                execute.assert_not_called()

    def test_configured_project_respects_openspec_root_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            config = ws / 'openspec/config.yaml'
            config.parent.mkdir()
            config.write_text('  store: external\n', encoding='utf-8')
            external = {'root': None, 'status': [{'target': 'store.id', 'message': '外部 store 尚未注册'}]}
            with (
                mock.patch('boundwright.installer._probe_openspec_cli', return_value={'status': 'available', 'path': '/test/openspec'}),
                mock.patch('boundwright.installer.subprocess.run', return_value=mock.Mock(returncode=1, stdout=json.dumps(external), stderr='')) as cli,
            ):
                result = install_skills(workspace=ws, init_openspec=True)
            self.assertEqual('external-store', result['onboarding']['actions']['initOpenSpec']['status'])
            self.assertEqual('builtin', result['workpackAdapter']['selected'])
            self.assertEqual('  store: external\n', config.read_text(encoding='utf-8'))
            self.assertEqual([['/test/openspec', 'context', '--json']], [call.args[0] for call in cli.call_args_list])

    def test_invalid_openspec_context_preserves_base_install(self):
        for context in ({'root': {'path': 42}}, {'status': 42}):
            with self.subTest(context=context), tempfile.TemporaryDirectory() as tmp:
                workspace = Path(tmp)
                config = workspace / 'openspec/config.yaml'
                config.parent.mkdir()
                config.write_text('schema: spec-driven\n', encoding='utf-8')
                with (
                    mock.patch('boundwright.installer._probe_openspec_cli', return_value={'status': 'available', 'path': '/test/openspec'}),
                    mock.patch('boundwright.installer.subprocess.run', return_value=mock.Mock(returncode=0, stdout=json.dumps(context))),
                ):
                    result = install_skills(workspace=workspace, init_openspec=True)
                self.assertEqual('unavailable', result['onboarding']['actions']['initOpenSpec']['status'])
                self.assertEqual('builtin', result['workpackAdapter']['selected'])
                self.assertTrue((workspace / '.agents/skills/bw-workpack/SKILL.md').is_file())
                self.assertEqual('schema: spec-driven\n', config.read_text(encoding='utf-8'))

    def test_coexist_with_third_party_skills_portable_links_and_clean_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            third_party = ws / '.agents/skills/team-custom-linter'
            third_party.mkdir(parents=True)
            tp_file = third_party / 'SKILL.md'
            tp_file.write_text('---\nname: team-custom-linter\n---\nKeep me intact.\n', encoding='utf-8')

            res = install_skills(workspace=ws)
            self.assertEqual('installed', res['status'])
            self.assertEqual('workspace', res['mode'])

            bw_skill_dir = ws / '.agents/skills/bw'
            self.assertTrue((bw_skill_dir / 'SKILL.md').is_file())
            self.assertTrue((bw_skill_dir / 'SKILL.en.md').is_file())
            self.assertTrue((bw_skill_dir / MANIFEST_FILENAME).is_file())
            workpack_skill = ws / '.agents/skills/bw-workpack/SKILL.md'
            workpack_skill_en = ws / '.agents/skills/bw-workpack/SKILL.en.md'
            self.assertIn('--name fix-duplicate-order-submission', workpack_skill.read_text(encoding='utf-8'))
            self.assertIn('--name fix-duplicate-order-submission', workpack_skill_en.read_text(encoding='utf-8'))
            self.assertIn('## Command Binding (Portable Mode)', workpack_skill_en.read_text(encoding='utf-8'))
            self.assertFalse((ws / '.agents/skills/repo-hardening').exists())
            skill_text = (bw_skill_dir / 'SKILL.md').read_text(encoding='utf-8')
            skill_text_en = (bw_skill_dir / 'SKILL.en.md').read_text(encoding='utf-8')
            self.assertNotIn(str(ROOT), skill_text)
            self.assertIn('modules/repo-hardening/playbook.en.md', skill_text_en)
            self.assertIn('## Command Binding (Portable Mode)', skill_text_en)

            extra_skill_mds = list((bw_skill_dir / 'modules').rglob('SKILL.md'))
            self.assertEqual([], extra_skill_mds)
            for md in bw_skill_dir.rglob('*.md'):
                for m in re.finditer(r'\[([^\]]+)\]\(([^)]+)\)', md.read_text(encoding='utf-8')):
                    rel_link = m.group(2).split('#')[0]
                    if not rel_link or rel_link.startswith(('http://', 'https://')):
                        continue
                    self.assertTrue((md.parent / rel_link).is_file(), f'断链: {md} -> {rel_link}')

            un_res = uninstall_skills(workspace=ws)
            self.assertEqual('uninstalled', un_res['status'])
            self.assertFalse(bw_skill_dir.exists())
            self.assertFalse(workpack_skill.exists())
            self.assertTrue(tp_file.is_file())
            self.assertEqual('---\nname: team-custom-linter\n---\nKeep me intact.\n', tp_file.read_text(encoding='utf-8'))

    def test_unmanaged_conflict_and_hand_edited_managed_file_are_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            conflict_dir = ws / '.agents/skills/bw'
            conflict_dir.mkdir(parents=True)
            user_md = conflict_dir / 'SKILL.md'
            user_md.write_text('handwritten user skill\n', encoding='utf-8')

            with self.assertRaises(InstallerError) as ctx:
                install_skills(workspace=ws)
            self.assertIn(str(conflict_dir), str(ctx.exception))
            self.assertEqual('handwritten user skill\n', user_md.read_text(encoding='utf-8'))

            code = bw_cli.main(['install', '--workspace', str(ws), '--json'])
            self.assertEqual(1, code)
            self.assertEqual('handwritten user skill\n', user_md.read_text(encoding='utf-8'))

            un_res = uninstall_skills(workspace=ws)
            self.assertEqual([], un_res['removed'])
            self.assertTrue(user_md.is_file())

        with tempfile.TemporaryDirectory() as tmp2:
            ws2 = Path(tmp2).resolve()
            install_skills(workspace=ws2)
            install_skills(workspace=ws2)
            managed_md = ws2 / '.agents/skills/bw/SKILL.md'
            managed_md.write_text(managed_md.read_text(encoding='utf-8') + '\n# user note\n', encoding='utf-8')
            with self.assertRaises(InstallerError):
                install_skills(workspace=ws2)

    def test_global_all_skills_and_plugin_bundle_export_and_zero_residue_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()

            gdir = base / 'global-skills'
            code_in = bw_cli.main([
                'install', '--global', '--global-dir', str(gdir), '--all-skills', '--json',
            ])
            self.assertEqual(0, code_in)
            self.assertTrue((gdir / 'bw/SKILL.md').is_file())
            self.assertTrue((gdir / 'bw/SKILL.en.md').is_file())
            self.assertTrue((gdir / 'bw-workpack/SKILL.md').is_file())
            self.assertTrue((gdir / 'bw-workpack/SKILL.en.md').is_file())
            self.assertTrue((gdir / 'repo-hardening/SKILL.md').is_file())
            self.assertTrue((gdir / 'repo-hardening/SKILL.en.md').is_file())
            self.assertTrue((gdir / 'document-expression/SKILL.md').is_file())
            self.assertTrue((gdir / 'document-expression/SKILL.en.md').is_file())

            code_un = bw_cli.main(['uninstall', '--global', '--global-dir', str(gdir), '--json'])
            self.assertEqual(0, code_un)
            self.assertFalse(gdir.exists(), '空托管目录卸载后应无任何残留')

            pdir = base / 'exported-plugin/boundwright'
            p_in = bw_cli.main(['install', '--plugin-dir', str(pdir), '--json'])
            self.assertEqual(0, p_in)
            self.assertTrue((pdir / 'plugin.json').is_file())
            self.assertTrue((pdir / 'assets/logo.svg').is_file())
            self.assertTrue((pdir / 'skills/bw/SKILL.md').is_file())
            self.assertTrue((pdir / 'skills/bw/SKILL.en.md').is_file())
            self.assertTrue((pdir / 'skills/bw-workpack/SKILL.md').is_file())
            self.assertTrue((pdir / 'skills/bw-workpack/SKILL.en.md').is_file())
            skill_txt = (pdir / 'skills/bw/SKILL.md').read_text(encoding='utf-8')
            skill_txt_en = (pdir / 'skills/bw/SKILL.en.md').read_text(encoding='utf-8')
            self.assertIn('/bw clarify', skill_txt)
            self.assertIn('confirmedRationale', skill_txt)
            self.assertIn('--escaped', skill_txt)
            self.assertIn('bw guard add --post-hoc', skill_txt)
            self.assertIn('严禁预加载历史 `regressionGuards`', skill_txt)
            self.assertIn('/bw clarify', skill_txt_en)
            self.assertIn('confirmedRationale', skill_txt_en)
            self.assertIn('bw guard add --post-hoc', skill_txt_en)
            self.assertNotIn('严禁预加载历史', skill_txt_en)

            p_un = bw_cli.main(['uninstall', '--plugin-dir', str(pdir), '--json'])
            self.assertEqual(0, p_un)
            self.assertFalse(pdir.exists(), '插件包目录卸载后应无残留文件')

    def test_unmanaged_workpack_skill_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            custom = ws / '.agents/skills/bw-workpack/SKILL.md'
            custom.parent.mkdir(parents=True)
            custom.write_text('user-owned creation skill', encoding='utf-8')

            with self.assertRaisesRegex(InstallerError, 'bw-workpack'):
                install_skills(workspace=ws)
            self.assertFalse((ws / '.agents/skills/bw').exists())
            self.assertEqual([], uninstall_skills(workspace=ws)['removed'])
            self.assertEqual('user-owned creation skill', custom.read_text(encoding='utf-8'))

    def test_workpack_adapter_interactive_prompt_and_explicit_flag(self):
        import contextlib
        import io
        import json
        from unittest import mock
        from boundwright.workpacks import adapter_status

        # 两个 OpenSpec 步骤都缺失时只询问一次，跳过后使用内置模式。
        with tempfile.TemporaryDirectory() as tmp1:
            ws1 = Path(tmp1).resolve()
            prompts: list[str] = []
            with (
                mock.patch('boundwright.workpacks.openspec_cli_path', return_value=None),
                mock.patch('boundwright.installer.resolve_antigravity_plugins_dir', return_value=None),
            ):
                res1 = install_skills(
                    workspace=ws1,
                    interactive=True,
                    input_fn=lambda q: (prompts.append(q), '')[1],
                )
            self.assertEqual('installed', res1['status'])
            wp1 = res1['workpackAdapter']
            self.assertEqual('builtin', wp1['selected'])
            self.assertEqual(1, len(prompts))
            self.assertIn('安装 OpenSpec', prompts[0])
            self.assertIn('初始化', prompts[0])
            self.assertEqual('skipped', res1['onboarding']['actions']['installOpenSpec']['status'])
            self.assertFalse((ws1 / 'openspec').exists())
            cfg1 = json.loads((ws1 / '.boundwright/config.json').read_text(encoding='utf-8'))
            self.assertEqual('builtin', cfg1['workpack']['adapter'])

        # 场景 3：显式指定 `bw install --workpack-adapter builtin` -> 直接选用内置且不再提示推荐
        with tempfile.TemporaryDirectory() as tmp2:
            ws2 = Path(tmp2).resolve()
            buf = io.StringIO()
            with mock.patch('boundwright.workpacks.openspec_cli_path', return_value=None), contextlib.redirect_stdout(buf):
                code = bw_cli.main(['install', '--workspace', str(ws2), '--workpack-adapter', 'builtin'])
            self.assertEqual(0, code)
            out_txt = buf.getvalue()
            self.assertIn('工作包适配器: builtin', out_txt)
            self.assertNotIn('推荐安装 OpenSpec', out_txt)
            self.assertEqual('builtin', adapter_status(ws2)['selected'])
            self.assertTrue(adapter_status(ws2)['configured'])


if __name__ == '__main__':
    unittest.main()
