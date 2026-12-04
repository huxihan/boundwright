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
from build_self_bootstrap import (  # noqa: E402
    MODULE_OWNERSHIP,
    verify_clean_naming_and_versions,
    verify_repo_blind_scan_coverage,
)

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
EXPECTED_STATE_MACHINES = {
    'atomic-snapshot-commit',
    'evidence-reanchor-lifecycle',
    'governance-approval-sync',
    'skill-mount-and-onboarding',
    'action-intent-lifecycle',
    'git-branch-slot-sync',
    'sanitized-feedback-pipeline',
}


class SelfBootstrapHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        hardening_dir = ROOT / '.boundwright/hardening'
        needs_build = not (hardening_dir / 'CURRENT.json').is_file()
        if not needs_build:
            try:
                report = run_verification(ROOT, hardening_dir, require_runtime=True)
                files, _ = load_hardening(ROOT, hardening_dir)
                manifest = json.loads(files['hardening-manifest.json'])
                mids = {m['moduleId'] for m in manifest.get('modules', ())}
                needs_build = (not report['passed']) or (mids != EXPECTED_MODULES)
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
        blind = verify_repo_blind_scan_coverage(ROOT)
        self.assertTrue(blind['passed'])
        self.assertEqual([], blind['unclaimedCodeFiles'])
        self.assertEqual([], blind['unregisteredTestDirs'])

        self.assertEqual(EXPECTED_MODULES, {m['moduleId'] for m in self.manifest['modules']})
        for sm_id in EXPECTED_STATE_MACHINES:
            vec_key = f'matrix-vectors/{sm_id}.json'
            self.assertIn(vec_key, self.files, f'缺少状态机矩阵向量: {vec_key}')
            vec = json.loads(self.files[vec_key])
            self.assertEqual([], vec['counterexamples'])

        bound_files = {
            e['boundTestFile']
            for grp in ('tier1UnitMatrix', 'tier2BoundaryContracts', 'tier3TargetedSmoke')
            for e in self.manifest['coverageLedger'][grp]
            if e.get('boundTestFile')
        }
        self.assertTrue(any(f.startswith('tests/issue-feedback/') for f in bound_files))
        self.assertIn('tests/crowdsourced-regressions/test_crowdsourced_cases.py', bound_files)

        report = run_verification(ROOT, self.hardening_dir, require_runtime=True)
        self.assertTrue(report['passed'], json.dumps(report, ensure_ascii=False, indent=2))
        self.assertEqual('runtime-verified', report['verificationStatus'])
        self.assertEqual([], report['staticBoundaries']['violations'])
        self.assertEqual([], report['freshnessGates']['violations'])
        self.assertTrue(report['coverageLedger']['passed'])
        self.assertTrue(report['runtimeReceipts']['passed'])

    def test_self_bootstrap_minimal_regression_routing_by_radius(self):
        # 1) 仅修改模块 5 内部脚本（非公开入口）→ Radius 1：只跑模块 5 自身秒级 Tier 1 单测，跳过 regression_router.py 专属防线
        r_internal = compute_minimal_route(
            self.manifest,
            changed_files=['assets/repo-hardening/scripts/coverage_ledger.py'],
        )
        self.assertEqual('ready', r_internal['status'])
        self.assertEqual(1, r_internal['radius'])
        self.assertEqual(['repo-hardening'], r_internal['touchedModules'])
        self.assertEqual(['tier1'], [c['tier'] for c in r_internal['commands']])
        self.assertEqual(1, len(r_internal['commands']))

        # 1b) 修改绑定了源文件级回归防线的 regression_router.py → Radius 1：精准追加 guard 防线命令
        r_guarded = compute_minimal_route(
            self.manifest,
            changed_files=['assets/repo-hardening/scripts/regression_router.py'],
        )
        self.assertEqual('ready', r_guarded['status'])
        self.assertEqual(1, r_guarded['radius'])
        self.assertEqual(['tier1', 'guard'], [c['tier'] for c in r_guarded['commands']])
        guard_cmd = next(c for c in r_guarded['commands'] if c['tier'] == 'guard')
        self.assertIn('guard-repo-hardening-watched-path-router', guard_cmd['guardIds'])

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

        # 5) 修改 issue-feedback 内部实现脚本 → Radius 1：精准路由至 issue-feedback 与 crowdsourced-regressions 单测套件
        r_fb_internal = compute_minimal_route(
            self.manifest,
            changed_files=['assets/issue-feedback/scripts/feedback_scrubber.py'],
        )
        self.assertEqual('ready', r_fb_internal['status'])
        self.assertEqual(1, r_fb_internal['radius'])
        self.assertEqual(['issue-feedback'], r_fb_internal['touchedModules'])
        fb_cmds = [c['command'] for c in r_fb_internal['commands']]
        self.assertIn('python3 -m unittest discover -s tests/issue-feedback', fb_cmds)
        self.assertIn('python3 -m unittest discover -s tests/crowdsourced-regressions', fb_cmds)

        # 6) 修改 issue-feedback 公开入口 consent_store.py → Radius 2：自动升级覆盖跨模块契约与 E2E 演练
        r_fb_public = compute_minimal_route(
            self.manifest,
            changed_files=['assets/issue-feedback/scripts/consent_store.py'],
        )
        self.assertEqual('ready', r_fb_public['status'])
        self.assertEqual(2, r_fb_public['radius'])
        self.assertEqual({'tier1', 'tier2', 'tier3'}, {c['tier'] for c in r_fb_public['commands']})

        # 7) 修改内置迷你靶场模板源码 → Radius 1：纳管至 onboarding-and-distribution 而非误报越界阻断
        r_playground = compute_minimal_route(
            self.manifest,
            changed_files=['assets/bw/playground/orders/service.py'],
        )
        self.assertEqual('ready', r_playground['status'])
        self.assertEqual(1, r_playground['radius'])
        self.assertEqual(['onboarding-and-distribution'], r_playground['touchedModules'])
        self.assertIn(
            'python3 -m unittest discover -s tests/onboarding-and-distribution',
            [c['command'] for c in r_playground['commands']],
        )

        # 8) 修改受控模块设计文档 docs/design/document-expression.md 与配套文档单测 → Radius 1：纳管至 document-expression 而非误拦为越界
        self.assertIn(
            'docs/design/document-expression.md',
            MODULE_OWNERSHIP['document-expression']['owned'],
        )
        r_doc = compute_minimal_route(
            self.manifest,
            changed_files=[
                'docs/design/document-expression.md',
                'tests/document-expression/test_design_document.py',
            ],
            added_files=['tests/document-expression/test_design_document.py'],
        )
        self.assertEqual('ready', r_doc['status'])
        self.assertEqual(1, r_doc['radius'])
        self.assertEqual(['document-expression'], r_doc['touchedModules'])
        self.assertIn(
            'python3 -m unittest discover -s tests/document-expression',
            [c['command'] for c in r_doc['commands']],
        )

    def test_simulated_unclaimed_script_or_unregistered_test_dir_blocks_blind_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            overlay = Path(tmp).resolve()
            for cfg in MODULE_OWNERSHIP.values():
                for rel in cfg['owned']:
                    dst = overlay / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ROOT / rel, dst)
            (overlay / 'tests').mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / 'tests/run_all.py', overlay / 'tests/run_all.py')
            for sub in (
                'onboarding-and-distribution',
                'repository-investigation',
                'system-understanding',
                'understanding-model',
                'document-expression',
                'repo-hardening',
                'issue-feedback',
                'crowdsourced-regressions',
                'e2e',
            ):
                stub = overlay / 'tests' / sub / 'test_stub.py'
                stub.parent.mkdir(parents=True, exist_ok=True)
                stub.write_text('import unittest\n', encoding='utf-8')

            clean = verify_repo_blind_scan_coverage(overlay)
            self.assertTrue(clean['passed'])

            # 模拟新增未登记的生产脚本 → 盲扫立即报错阻断
            rogue_script = overlay / 'assets/issue-feedback/scripts/rogue_unclaimed.py'
            rogue_script.write_text('x = 1\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, 'rogue_unclaimed.py'):
                verify_repo_blind_scan_coverage(overlay)
            rogue_script.unlink()

            # 模拟新增未接入 tests/run_all.py SUITES 的测试套件目录 → 盲扫立即报错阻断
            rogue_test = overlay / 'tests/unregistered-module/test_forgotten.py'
            rogue_test.parent.mkdir(parents=True, exist_ok=True)
            rogue_test.write_text('import unittest\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, 'tests/unregistered-module'):
                verify_repo_blind_scan_coverage(overlay)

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

    def test_clean_naming_and_versions_gate_blocks_legacy_identifiers_flags_and_suffixes(self):
        clean_res = verify_clean_naming_and_versions(ROOT)
        self.assertTrue(clean_res['passed'])
        self.assertGreater(clean_res['scannedFiles'], 80)

        legacy_tok = 'a' + 'ek'
        legacy_opt = '--' + 'profile'
        legacy_suf = 'modeled-' + 'v3'
        versioned_doc = 'investigation-' + 'v1.md'

        with tempfile.TemporaryDirectory() as tmp:
            overlay = Path(tmp).resolve()
            (overlay / 'boundwright').mkdir(parents=True)
            sample_py = overlay / 'boundwright/sample.py'
            sample_py.write_text('CONTRACT_VERSION = "1.0"\n', encoding='utf-8')
            self.assertTrue(verify_clean_naming_and_versions(overlay)['passed'])

            for bad_snippet, expected_msg in (
                (f'x = "{legacy_tok}_root"\n', '残留历史旧命名标识'),
                (f'parser.add_argument("{legacy_opt}")\n', '残留已废弃参数别名'),
                ('CONTRACT_VERSION = "3.0"\n', '残留非 1.0 历史契约版本号'),
                (f'STAGE = "{legacy_suf}"\n', '残留内部多代迭代后缀'),
            ):
                sample_py.write_text(bad_snippet, encoding='utf-8')
                with self.assertRaisesRegex(RuntimeError, expected_msg):
                    verify_clean_naming_and_versions(overlay)
            sample_py.write_text('CONTRACT_VERSION = "1.0"\n', encoding='utf-8')

            # 契约文件名带迭代后缀立即拦截
            bad_contract = overlay / 'assets/demo/contracts' / versioned_doc
            bad_contract.parent.mkdir(parents=True, exist_ok=True)
            bad_contract.write_text('# Demo\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, '契约文档文件名禁止带历史迭代后缀'):
                verify_clean_naming_and_versions(overlay)
            bad_contract.unlink()

            # 主规格（openspec/specs/）出现旧命令名立即拦截
            spec_file = overlay / 'openspec/specs/demo/spec.md'
            spec_file.parent.mkdir(parents=True, exist_ok=True)
            spec_file.write_text(f'- **WHEN** 用户运行 `{legacy_tok} status`\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, '残留历史旧命名标识'):
                verify_clean_naming_and_versions(overlay)


if __name__ == '__main__':
    unittest.main()
