"""测试零依赖 PEP 517 构建后端与 boundwright/paths.py 开发态/安装态双模资源寻址。"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import _bw_build_backend as backend  # noqa: E402
from boundwright import paths as bw_paths  # noqa: E402


class PackagingAndPathsTests(unittest.TestCase):
    def test_dev_checkout_path_resolution(self):
        self.assertTrue(bw_paths.is_dev_checkout())
        self.assertEqual(ROOT, bw_paths.repo_root_or_none())
        self.assertEqual(ROOT / 'assets', bw_paths.resolve_assets_root())

        tpl = bw_paths.inspector_template_path()
        self.assertTrue(tpl.is_file(), f'缺少离线模板: {tpl}')
        self.assertGreater(tpl.stat().st_size, 1024)

        for mod in bw_paths.CORE_MODULES:
            skill = bw_paths.module_skill_path(mod)
            scripts = bw_paths.module_scripts_dir(mod)
            self.assertTrue(skill.is_file(), f'模块 {mod} 缺少 SKILL.md')
            self.assertTrue(skill.with_name('SKILL.en.md').is_file(), f'模块 {mod} 缺少 SKILL.en.md')
            self.assertTrue(scripts.is_dir(), f'模块 {mod} 缺少 scripts/ 目录')

    def test_bilingual_skill_and_support_document_pairs(self):
        for mod in (*bw_paths.CORE_MODULES, 'bw', 'bw-workpack'):
            canonical = bw_paths.module_skill_path(mod)
            english = canonical.with_name('SKILL.en.md')
            canonical_text = canonical.read_text(encoding='utf-8')
            english_text = english.read_text(encoding='utf-8')
            self.assertIn('[English](SKILL.en.md)', canonical_text)
            self.assertIn('For English, read and follow [SKILL.en.md](SKILL.en.md)', canonical_text)
            self.assertIn('[中文](SKILL.md)', english_text)
            canonical_name = next(line for line in canonical_text.splitlines() if line.startswith('name:'))
            self.assertIn(canonical_name, english_text.split('---', 2)[1])

        for folder in ('references', 'contracts'):
            for canonical in (ROOT / 'assets').glob(f'*/{folder}/*.md'):
                if canonical.name == 'terms.md' or canonical.stem.endswith('.en'):
                    continue
                english = canonical.with_name(f'{canonical.stem}.en.md')
                self.assertTrue(english.is_file(), f'缺少英文支持文档: {english}')
                self.assertIn(f']({english.name})', canonical.read_text(encoding='utf-8'))
                self.assertIn(f'[中文]({canonical.name})', english.read_text(encoding='utf-8'))

    def test_pep517_zero_requires_and_metadata(self):
        self.assertEqual([], backend.get_requires_for_build_wheel())
        self.assertEqual([], backend.get_requires_for_build_editable())
        self.assertEqual([], backend.get_requires_for_build_sdist())

        with tempfile.TemporaryDirectory() as tmp:
            meta_dir = Path(tmp) / 'meta'
            meta_dir.mkdir()
            dist_info_name = backend.prepare_metadata_for_build_wheel(str(meta_dir))
            dist_info = meta_dir / dist_info_name
            self.assertTrue((dist_info / 'METADATA').is_file())
            self.assertTrue((dist_info / 'WHEEL').is_file())
            self.assertTrue((dist_info / 'entry_points.txt').is_file())
            self.assertTrue((dist_info / 'licenses/LICENSE').is_file())
            entry_txt = (dist_info / 'entry_points.txt').read_text(encoding='utf-8')
            self.assertIn('bw = boundwright.cli:main', entry_txt)
            self.assertIn('boundwright = boundwright.cli:main', entry_txt)

    def test_offline_wheel_build_record_integrity_and_bundled_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp).resolve()
            wheel_dir = tmp_path / 'dist'
            wheel_name = backend.build_wheel(str(wheel_dir))
            wheel_file = wheel_dir / wheel_name
            self.assertTrue(wheel_file.is_file())

            with zipfile.ZipFile(wheel_file, 'r') as zf:
                names = set(zf.namelist())
                for bad in names:
                    self.assertNotIn('__pycache__', bad)
                    self.assertFalse(bad.endswith(('.pyc', '.writer.lock')))

                self.assertIn('boundwright/paths.py', names)
                self.assertIn('boundwright/_bundled_assets/document-expression/templates/inspector-template.html', names)
                tpl_text = zf.read('boundwright/_bundled_assets/document-expression/templates/inspector-template.html').decode('utf-8')
                self.assertFalse('modulepreload' in tpl_text, 'wheel 内置模板仍包含 Vite modulepreload polyfill')
                self.assertIsNone(re.search(r'\bfetch\s*\(', tpl_text), 'wheel 内置模板仍包含 fetch( 调用')
                self.assertFalse('(void 0)(' in tpl_text, 'wheel 内置模板仍包含破坏性 (void 0)( 正则补丁')
                self.assertFalse('new URL("data:,")' in tpl_text, 'wheel 内置模板仍包含破坏性 new URL("data:,") 正则补丁')
                bw_paths.ensure_module_scripts_on_path('understanding-model', 'document-expression')
                from expression_check import check_offline_html  # noqa: WPS433

                rendered_tpl = (
                    tpl_text
                    .replace('__BW_TITLE__', 'Wheel Offline Audit')
                    .replace('__BW_FALLBACK__', '<section></section>')
                    .replace('__BW_DATA__', '{}')
                )
                offline_errs: list[str] = []
                check_offline_html(rendered_tpl, 'inspector-template.html', offline_errs)
                self.assertEqual([], offline_errs, offline_errs)
                self.assertIn('boundwright/_bundled_assets/bw-workpack/SKILL.md', names)
                self.assertIn('boundwright/_bundled_assets/bw-workpack/SKILL.en.md', names)
                for mod in bw_paths.CORE_MODULES:
                    self.assertIn(f'boundwright/_bundled_assets/{mod}/SKILL.md', names)
                    self.assertIn(f'boundwright/_bundled_assets/{mod}/SKILL.en.md', names)

                rec_name = next(n for n in names if n.endswith('.dist-info/RECORD'))
                rec_text = zf.read(rec_name).decode('utf-8')
                rows = list(csv.reader(io.StringIO(rec_text)))
                recorded_files = set()
                for arcname, hash_spec, size_str in rows:
                    recorded_files.add(arcname)
                    if arcname == rec_name:
                        self.assertEqual('', hash_spec)
                        continue
                    payload = zf.read(arcname)
                    self.assertEqual(int(size_str), len(payload))
                    expected_b64 = base64.urlsafe_b64encode(hashlib.sha256(payload).digest()).rstrip(b'=').decode('ascii')
                    self.assertEqual(f'sha256={expected_b64}', hash_spec)
                self.assertEqual(names, recorded_files)

            site_dir = tmp_path / 'isolated-site'
            site_dir.mkdir()
            pip_probe = subprocess.run([sys.executable, '-m', 'pip', '--version'], capture_output=True, text=True)
            if pip_probe.returncode == 0:
                inst = subprocess.run(
                    [
                        sys.executable,
                        '-m',
                        'pip',
                        'install',
                        '--no-index',
                        '--no-deps',
                        '--no-compile',
                        '--target',
                        str(site_dir),
                        str(wheel_file),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(0, inst.returncode, inst.stderr or inst.stdout)
                self.assertTrue((site_dir / 'bin/bw').is_file() or (site_dir / 'Scripts/bw.exe').is_file())
            else:
                with zipfile.ZipFile(wheel_file, 'r') as zf:
                    zf.extractall(site_dir)

            ext_cwd = tmp_path / 'external-workspace'
            ext_cwd.mkdir()
            verify_code = (
                'import json, sys\n'
                f'sys.path = [{str(site_dir)!r}] + [p for p in sys.path if {str(ROOT)!r} not in p]\n'
                'from boundwright import paths\n'
                'from boundwright.installer import install_skills\n'
                'from pathlib import Path\n'
                'install_skills(workspace=Path.cwd(), configure_workpack=False)\n'
                'tpl = paths.inspector_template_path()\n'
                'mods = {m: paths.module_skill_path(m).is_file() for m in paths.CORE_MODULES}\n'
                'print(json.dumps({\n'
                '  "isDev": paths.is_dev_checkout(),\n'
                '  "assetsRoot": str(paths.resolve_assets_root()),\n'
                '  "tplExists": tpl.is_file(),\n'
                '  "tplBytes": tpl.stat().st_size,\n'
                '  "mods": mods,\n'
                '}))\n'
            )
            proc = subprocess.run(
                [sys.executable, '-I', '-c', verify_code],
                cwd=ext_cwd,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, proc.returncode, proc.stderr or proc.stdout)
            payload = json.loads(proc.stdout)
            self.assertFalse(payload['isDev'])
            self.assertTrue(payload['assetsRoot'].endswith('boundwright/_bundled_assets'))
            self.assertTrue(payload['tplExists'])
            self.assertGreater(payload['tplBytes'], 1024)
            self.assertTrue(all(payload['mods'].values()), f"部分模块规程不可读: {payload['mods']}")
            self.assertIn('--name', (ext_cwd / '.agents/skills/bw-workpack/SKILL.md').read_text(encoding='utf-8'))
            workpack_en = (ext_cwd / '.agents/skills/bw-workpack/SKILL.en.md').read_text(encoding='utf-8')
            self.assertIn('--name', workpack_en)
            self.assertIn('## Command Binding (Portable Mode)', workpack_en)

    def test_sdist_and_editable_wheel_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp).resolve()
            sdist_name = backend.build_sdist(str(tmp_path))
            sdist_file = tmp_path / sdist_name
            self.assertTrue(sdist_file.is_file())
            with tarfile.open(sdist_file, 'r:gz') as tf:
                members = tf.getnames()
                self.assertTrue(any(m.endswith('/PKG-INFO') for m in members))
                self.assertTrue(any(m.endswith('/pyproject.toml') for m in members))
                self.assertTrue(any(m.endswith('/boundwright/paths.py') for m in members))
                self.assertTrue(any(m.endswith('/README.en.md') for m in members))
                self.assertTrue(any(m.endswith('/skills/bw/SKILL.en.md') for m in members))
                self.assertTrue(any(m.endswith('/skills/bw-workpack/SKILL.md') for m in members))
                self.assertTrue(any(m.endswith('/skills/bw-workpack/SKILL.en.md') for m in members))
                self.assertTrue(
                    any(m.endswith('/assets/document-expression/templates/inspector-template.html') for m in members)
                )

            edit_dir = tmp_path / 'editable'
            edit_name = backend.build_editable(str(edit_dir))
            with zipfile.ZipFile(edit_dir / edit_name, 'r') as zf:
                pth_names = [n for n in zf.namelist() if n.endswith('.pth')]
                self.assertEqual(1, len(pth_names))
                self.assertEqual(str(ROOT), zf.read(pth_names[0]).decode('utf-8').strip())

    def test_five_end_semantic_versions_aligned_to_1_0_0(self):
        import boundwright

        meta = backend._dist_meta(ROOT)
        self.assertEqual('1.0.0', meta['version'])
        pyproject_txt = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertIn('Development Status :: 5 - Production/Stable', pyproject_txt)

        self.assertEqual('1.0.0', boundwright.__version__)
        ver_proc = subprocess.run(
            [sys.executable, '-m', 'boundwright', '--version'],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, ver_proc.returncode)
        self.assertEqual('bw 1.0.0', ver_proc.stdout.strip())

        plugin_meta = json.loads((ROOT / 'plugin.json').read_text(encoding='utf-8'))
        self.assertEqual('1.0.0', plugin_meta['version'])

        ui_pkg = json.loads((ROOT / 'ui/inspector/package.json').read_text(encoding='utf-8'))
        self.assertEqual('@boundwright/blueprint-inspector', ui_pkg['name'])
        self.assertEqual('1.0.0', ui_pkg['version'])

        mcp_adapter = (ROOT / 'ui/inspector/src/runtime/McpAppAdapter.ts').read_text(encoding='utf-8')
        self.assertIn("version: '1.0.0'", mcp_adapter)


if __name__ == '__main__':
    unittest.main()
