"""测试 boundwright/installer.py：共存安装、非托管同名冲突阻断、全技能展开、插件包导出与无残留卸载。"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boundwright import cli as bw_cli  # noqa: E402
from boundwright.installer import MANIFEST_FILENAME, InstallerError, install_skills, uninstall_skills  # noqa: E402


class SkillAndPluginInstallerTests(unittest.TestCase):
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
            self.assertTrue((bw_skill_dir / MANIFEST_FILENAME).is_file())
            self.assertFalse((ws / '.agents/skills/repo-hardening').exists())
            skill_text = (bw_skill_dir / 'SKILL.md').read_text(encoding='utf-8')
            self.assertNotIn(str(ROOT), skill_text)

            extra_skill_mds = list((bw_skill_dir / 'modules').rglob('SKILL.md'))
            self.assertEqual([], extra_skill_mds)
            for m in re.finditer(r'\[([^\]]+)\]\(([^)]+)\)', skill_text):
                rel_link = m.group(2).split('#')[0]
                if rel_link.startswith(('http://', 'https://')):
                    continue
                self.assertTrue((bw_skill_dir / rel_link).is_file(), f'断链: {rel_link}')

            un_res = uninstall_skills(workspace=ws)
            self.assertEqual('uninstalled', un_res['status'])
            self.assertFalse(bw_skill_dir.exists())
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
            self.assertTrue((gdir / 'repo-hardening/SKILL.md').is_file())
            self.assertTrue((gdir / 'document-expression/SKILL.md').is_file())

            code_un = bw_cli.main(['uninstall', '--global', '--global-dir', str(gdir), '--json'])
            self.assertEqual(0, code_un)
            self.assertFalse(gdir.exists(), '空托管目录卸载后应无任何残留')

            pdir = base / 'exported-plugin/boundwright'
            p_in = bw_cli.main(['install', '--plugin-dir', str(pdir), '--json'])
            self.assertEqual(0, p_in)
            self.assertTrue((pdir / 'plugin.json').is_file())
            self.assertTrue((pdir / 'assets/logo.svg').is_file())
            self.assertTrue((pdir / 'skills/bw/SKILL.md').is_file())
            skill_txt = (pdir / 'skills/bw/SKILL.md').read_text(encoding='utf-8')
            self.assertIn('/bw clarify', skill_txt)
            self.assertIn('confirmedRationale', skill_txt)
            self.assertIn('--escaped', skill_txt)
            self.assertIn('bw guard add --post-hoc', skill_txt)
            self.assertIn('严禁预加载历史 `regressionGuards`', skill_txt)

            p_un = bw_cli.main(['uninstall', '--plugin-dir', str(pdir), '--json'])
            self.assertEqual(0, p_un)
            self.assertFalse(pdir.exists(), '插件包目录卸载后应无残留文件')

    def test_workpack_adapter_interactive_prompt_and_explicit_flag(self):
        import contextlib
        import io
        import json
        from unittest import mock
        from boundwright.workpacks import adapter_status

        # 场景 1：交互式安装且未检测到 OpenSpec -> 推荐 OpenSpec 及安装方式、询问选择，选内置后持久化并正常结束
        with tempfile.TemporaryDirectory() as tmp1:
            ws1 = Path(tmp1).resolve()
            prompts: list[str] = []
            outputs: list[str] = []
            with mock.patch('boundwright.workpacks.openspec_cli_path', return_value=None):
                res1 = install_skills(
                    workspace=ws1,
                    interactive=True,
                    input_fn=lambda q: (prompts.append(q), 'b')[1],
                    output_fn=outputs.append,
                )
            self.assertEqual('installed', res1['status'])
            wp1 = res1['workpackAdapter']
            self.assertTrue(wp1['prompted'])
            self.assertEqual('builtin', wp1['selected'])
            self.assertTrue(any('OpenSpec' in msg and 'npm install -g @fission-ai/openspec' in msg for msg in outputs))
            self.assertEqual(1, len(prompts))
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
