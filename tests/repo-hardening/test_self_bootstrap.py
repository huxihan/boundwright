import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/repo-hardening/scripts'))
from hardening_store import load_hardening  # noqa: E402
from hardening_gates import check_freshness_gates, check_static_boundaries  # noqa: E402
from regression_router import compute_minimal_route  # noqa: E402
from hardening_cli import run_verification  # noqa: E402


class SelfBootstrapHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        hardening_dir = ROOT / '.boundwright/hardening'
        needs_build = not (hardening_dir / 'CURRENT.json').is_file()
        if not needs_build:
            try:
                report = run_verification(ROOT, hardening_dir, require_runtime=True)
                needs_build = not report['passed']
            except Exception:
                needs_build = True
        if needs_build:
            proc = subprocess.run(
                [sys.executable, 'assets/repo-hardening/scripts/build_self_bootstrap.py'],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr or proc.stdout)

    def setUp(self):
        self.hardening_dir = ROOT / '.boundwright/hardening'
        self.files, self.commit_meta = load_hardening(ROOT, self.hardening_dir)
        self.manifest = json.loads(self.files['hardening-manifest.json'])

    def test_repo_self_bootstrap_verification_and_public_api_boundaries_green(self):
        report = run_verification(ROOT, self.hardening_dir, require_runtime=True)
        self.assertTrue(report['passed'], json.dumps(report, ensure_ascii=False, indent=2))
        self.assertEqual('runtime-verified', report['verificationStatus'])
        self.assertEqual([], report['staticBoundaries']['violations'])
        self.assertEqual([], report['freshnessGates']['violations'])
        self.assertTrue(report['coverageLedger']['passed'])
        self.assertTrue(report['runtimeReceipts']['passed'])

    def test_self_bootstrap_minimal_regression_routing_by_radius(self):
        # 1) 仅修改模块 5 内部脚本（非公开入口）→ Radius 1：只跑模块 5 自身秒级 Tier 1 单测
        r_internal = compute_minimal_route(
            self.manifest,
            changed_files=['assets/repo-hardening/scripts/coverage_ledger.py'],
        )
        self.assertEqual('ready', r_internal['status'])
        self.assertEqual(1, r_internal['radius'])
        self.assertEqual(['repo-hardening'], r_internal['touchedModules'])
        self.assertEqual(['tier1'], [c['tier'] for c in r_internal['commands']])
        self.assertEqual(1, len(r_internal['commands']))

        # 2) 修改模块 3 跨模块公开入口 understanding_model_api.py → Radius 2：自动升级加跑跨模块 Tier 2 契约与 Tier 3 双轨冒烟
        r_public = compute_minimal_route(
            self.manifest,
            changed_files=['assets/understanding-model/scripts/understanding_model_api.py'],
        )
        self.assertEqual('ready', r_public['status'])
        self.assertEqual(2, r_public['radius'])
        tiers = {c['tier'] for c in r_public['commands']}
        self.assertEqual({'tier1', 'tier2', 'tier3'}, tiers)

        # 3) 修改 ui/inspector/src 子目录组件或同步更新 inspector-template.html → Radius 2：不被误拦为越界，且触发新鲜度门禁与关联契约测试
        r_ui = compute_minimal_route(
            self.manifest,
            changed_files=[
                'ui/inspector/src/components/StatechartCanvas.tsx',
                'assets/document-expression/templates/inspector-template.html',
            ],
        )
        self.assertEqual('ready', r_ui['status'])
        self.assertEqual(2, r_ui['radius'])
        self.assertIn('inspector-offline-template-sync', r_ui['triggeredFreshnessGates'])
        self.assertIn('tier2', {c['tier'] for c in r_ui['commands']})

        # 4) 修改已绑定的 Tier 3 双轨冒烟测试文件本身同样在合法受控范围内
        r_e2e = compute_minimal_route(
            self.manifest,
            changed_files=['tests/e2e/test_self_bootstrap_dual_track.py'],
        )
        self.assertEqual('ready', r_e2e['status'])

    def test_simulated_frontend_source_edit_without_rebuilding_template_fails_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            overlay = Path(tmp).resolve()
            shutil.copytree(ROOT / 'ui/inspector/src', overlay / 'ui/inspector/src')
            for fname in ('index.html', 'package.json', 'tsconfig.json', 'vite.config.ts'):
                shutil.copy2(ROOT / 'ui/inspector' / fname, overlay / 'ui/inspector' / fname)
            tpl_dst = overlay / 'assets/document-expression/templates/inspector-template.html'
            tpl_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / 'assets/document-expression/templates/inspector-template.html', tpl_dst)

            # 未修改时新鲜度门禁通过
            clean = check_freshness_gates(self.manifest, overlay)
            self.assertTrue(clean['passed'], clean['violations'])

            # 模拟修改 ui/inspector/src/App.tsx 但未重新构建更新 inspector-template.html → 门禁立即阻断报错
            app_tsx = overlay / 'ui/inspector/src/App.tsx'
            app_tsx.write_text(app_tsx.read_text(encoding='utf-8') + '\n// unsynced UI tweak\n', encoding='utf-8')
            dirty = check_freshness_gates(self.manifest, overlay)
            self.assertFalse(dirty['passed'])
            self.assertEqual('freshness-digest-mismatch', dirty['violations'][0]['kind'])
            self.assertEqual('inspector-offline-template-sync', dirty['violations'][0]['gateId'])
            self.assertIn('pnpm --dir ui/inspector run build', dirty['violations'][0]['reason'])

    def test_simulated_private_cross_module_import_caught_by_self_bootstrap_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            overlay = Path(tmp).resolve()
            for mod in self.manifest['modules']:
                for rel in mod['ownedPaths']:
                    dst = overlay / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ROOT / rel, dst)

            # 模拟模块 5 绕过 understanding_model_api.py 私自直引模块 3 内部 knowledge_refs.py
            rogue = overlay / 'assets/repo-hardening/scripts/hardening_cli.py'
            rogue.write_text(
                rogue.read_text(encoding='utf-8') + '\nfrom knowledge_refs import question_refs\n',
                encoding='utf-8',
            )
            res = check_static_boundaries(self.manifest, overlay)
            self.assertFalse(res['passed'])
            self.assertTrue(any(v['kind'] == 'cross-module-private-import' for v in res['violations']))


if __name__ == '__main__':
    unittest.main()
