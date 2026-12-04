import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/repo-hardening/scripts'))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import ModelError  # noqa: E402
from model_changes import revise  # noqa: E402
from statechart_checker import build_ir  # noqa: E402
from governance_planner import decision_for  # noqa: E402
from hardening_store import (  # noqa: E402
    HardeningError,
    adopt_existing_test,
    build_plan,
    check_non_destructive_writes,
    load_hardening,
    load_staged_guards,
    save_hardening,
    save_staged_guards,
    validate_manifest,
)

UM_EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'
INV_EXAMPLES = ROOT / 'assets/repository-investigation/contracts/examples'
MINIMAL_MANIFEST = ROOT / 'assets/repo-hardening/contracts/examples/minimal-manifest.json'


def make_synthetic_workspace(root: Path, model_obj: dict) -> dict:
    """在隔离临时目录创建与 community.json 对应的最小受控源码、手写单测与模块 1 调查回执。"""
    source_files = {
        'server/posts/models.py': 'class Post:\n    status = "draft"\n',
        'server/posts/service.py': 'def submit_post(post):\n    return "reviewing"\n',
        'server/services/legacy_service.py': 'def legacy_publish(post):\n    return "published"\n',
        'app/im/useConnection.ts': 'export function useConnection() { return "idle"; }\n',
        'app/im/socket.ts': 'export function connectSocket() { return true; }\n',
        'server/diet/adapter.py': 'def adapt_for_crowd(kind):\n    return kind\n',
        'server/db/middleware.py': 'def connect():\n    return True\n',
        'tests/posts/test_existing_posts.py': 'import unittest\n\nclass ExistingPostTests(unittest.TestCase):\n    def test_submit(self):\n        self.assertTrue(True)\n',
    }
    materials = []
    for idx, (rel, body) in enumerate(sorted(source_files.items()), start=1):
        full = root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        raw = body.encode('utf-8')
        full.write_bytes(raw)
        sha = hashlib.sha256(raw).hexdigest()
        materials.append(dict(
            id=f'material-{idx}',
            rootId='root-1',
            path=rel,
            type='test-definition' if rel.startswith('tests/') else 'code',
            discoveredBy='synthetic-fixture',
            readState='full',
            reads=[dict(
                readId=f'read-{idx}',
                round=1,
                originRound=1,
                requestedRange=[1, len(body.splitlines())],
                visibleRange=[1, len(body.splitlines())],
                readAt='2026-11-25T00:00:00+00:00',
                digest=sha,
                digestScope='full',
                truncated=False,
                confirmedVisible=True,
                validity='current',
                reason='fixture',
            )],
        ))

    bundle = json.loads((INV_EXAMPLES / 'technical-profile.json').read_text(encoding='utf-8'))
    bundle['materials'] = materials
    return bundle


class StoreAndPrecheckTests(unittest.TestCase):
    def setUp(self):
        self.community_model = json.loads((UM_EXAMPLES / 'community.json').read_text(encoding='utf-8'))
        self.community_tasks = json.loads((UM_EXAMPLES / 'community-tasks.json').read_text(encoding='utf-8'))

    def test_minimal_manifest_example_passes_validator(self):
        manifest = json.loads(MINIMAL_MANIFEST.read_text(encoding='utf-8'))
        self.assertEqual([], validate_manifest(manifest))

    def test_plan_aligns_host_stack_and_commits_atomic_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.community_model)
            draft_ir = build_ir(self.community_model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L1', '负责人', '零重构生芽'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '暂缓黑盒隔离'),
            ]
            ir = build_ir(self.community_model, module_ids=['posts', 'im'], decisions=decisions)

            files = build_plan(ir, bundle, workspace_root=ws)
            self.assertIn('hardening-manifest.json', files)
            self.assertIn('ratchet-baseline.json', files)
            self.assertIn('matrix-vectors/post-lifecycle.json', files)

            manifest = json.loads(files['hardening-manifest.json'])
            self.assertEqual('unittest', manifest['hostStack']['unitRunner']['name'])
            self.assertIn('python', manifest['hostStack']['languages'])
            mods = {m['moduleId']: m for m in manifest['modules']}
            self.assertEqual('active-hardening', mods['posts']['mode'])
            self.assertEqual('black-box-protected-zone', mods['diet']['mode'])
            self.assertEqual([], mods['diet']['gates'])

            # 原子保存至 .boundwright/hardening/ 并重新读取校验
            commit_meta = save_hardening(ws, ws / '.boundwright/hardening', files, expected_revision=0)
            self.assertEqual(1, commit_meta['revision'])
            loaded_files, loaded_meta = load_hardening(ws, ws / '.boundwright/hardening')
            self.assertEqual(1, loaded_meta['revision'])
            self.assertEqual(files, loaded_files)

            # 手改快照文件时，保留手改并拒绝静默覆盖
            snap_manifest = ws / '.boundwright/hardening/snapshots/snapshot-00000001/hardening-manifest.json'
            snap_manifest.write_bytes(snap_manifest.read_bytes() + b'\n')
            with self.assertRaisesRegex(ModelError, '摘要改变'):
                load_hardening(ws, ws / '.boundwright/hardening')

    def test_draft_and_needs_review_modules_are_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.community_model)
            draft_ir = build_ir(self.community_model, module_ids=['posts', 'im'])
            # 1) 未拍板 draft 模块阻断
            with self.assertRaisesRegex(HardeningError, 'draft'):
                build_plan(draft_ir, bundle, workspace_root=ws)

            # 2) 模型状态机变更使原决策变为 needs-review 时阻断
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L1', '负责人', '零重构'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '暂缓'),
            ]
            sm = next(s for s in self.community_model['stateMachines'] if s['id'] == 'post-lifecycle')
            changed = copy.deepcopy(sm['transitions'])
            changed.append(dict(
                copy.deepcopy(next(t for t in changed if t['id'] == 'p-legacy')),
                id='p-legacy-extra',
                eventId='archive',
                fromStateId='reviewing',
            ))
            revised_model, _ = revise(self.community_model, self.community_tasks, 'post-lifecycle@1', {'transitions': changed}, '新增漂移边')
            stale_ir = build_ir(revised_model, module_ids=['posts', 'im'], decisions=decisions)
            with self.assertRaisesRegex(HardeningError, 'needs-review'):
                build_plan(stale_ir, bundle, workspace_root=ws)

    def test_source_sha256_drift_blocks_plan_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.community_model)
            draft_ir = build_ir(self.community_model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L1', '负责人', '零重构'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '暂缓'),
            ]
            ir = build_ir(self.community_model, module_ids=['posts', 'im'], decisions=decisions)

            # 规划成功后若业务源码在写前被私自改动，save_hardening 阻断破坏性写入
            files = build_plan(ir, bundle, workspace_root=ws)
            (ws / 'server/posts/service.py').write_text('def submit_post(post):\n    return "tampered"\n', encoding='utf-8')
            with self.assertRaisesRegex(HardeningError, 'server/posts/service.py'):
                save_hardening(ws, ws / '.boundwright/hardening', files, expected_revision=0)

            # 直接基于已漂移工作区执行 build_plan 同样阻断并列出具体漂移文件
            with self.assertRaisesRegex(HardeningError, 'server/posts/service.py'):
                build_plan(ir, bundle, workspace_root=ws)

    def test_handwritten_test_preserved_and_non_destructively_adopted(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.community_model)
            draft_ir = build_ir(self.community_model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L1', '负责人', '零重构'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '暂缓'),
            ]
            ir = build_ir(self.community_model, module_ids=['posts', 'im'], decisions=decisions)
            files = build_plan(ir, bundle, workspace_root=ws)
            manifest = json.loads(files['hardening-manifest.json'])

            handwritten_rel = 'tests/posts/test_existing_posts.py'
            before_bytes = (ws / handwritten_rel).read_bytes()
            self.assertTrue(any(x['path'] == handwritten_rel for x in manifest['existingHandwrittenTests']))

            # 试图直接覆写既有手写测试文件被拒绝
            with self.assertRaisesRegex(HardeningError, handwritten_rel):
                check_non_destructive_writes(ws, [handwritten_rel])

            # 非破坏性纳管既有测试文件中的用例，原文件内容逐字节保持不变
            adopt_existing_test(
                manifest,
                target_id='tier1:post-lifecycle#p-submit',
                test_file=handwritten_rel,
                case_name='ExistingPostTests.test_submit',
                workspace_root=ws,
            )
            bound = next(
                x for x in manifest['coverageLedger']['tier1UnitMatrix']
                if x['targetId'] == 'tier1:post-lifecycle#p-submit'
            )
            self.assertEqual('adopted-existing', bound['adoptionMode'])
            self.assertEqual('bound', bound['status'])
            self.assertEqual(before_bytes, (ws / handwritten_rel).read_bytes())

    def test_regression_guards_validation_subcase_token_and_staged_absorption(self):
        manifest = json.loads(MINIMAL_MANIFEST.read_text(encoding='utf-8'))
        manifest['coverageLedger']['tier1UnitMatrix'][0]['subcaseToken'] = 'submit_case'
        manifest['coverageLedger']['regressionGuards'] = [
            dict(
                guardId='guard-posts-penny-tail',
                moduleId='posts',
                status='active',
                watchedPaths=['server/posts/models.py'],
                scenario='3 件商品拆单尾差',
                reason='分摊余数须归入末笔记录',
                boundTestFile='tests/posts/test_post_kernel.py',
                boundCaseName='PostKernelTests.test_penny_tail',
                subcaseToken='penny_tail',
                command='python3 -m unittest tests/posts/test_post_kernel.py',
                originWorkpack='wp-20261203-a1b2',
                createdAt='2026-12-03T08:00:00+00:00',
                updatedAt='2026-12-03T08:00:00+00:00',
            )
        ]
        self.assertEqual([], validate_manifest(manifest))

        # 空 subcaseToken、越界 watchedPaths 与缺 supersededBy 均被拦截
        bad_tok = copy.deepcopy(manifest)
        bad_tok['coverageLedger']['tier1UnitMatrix'][0]['subcaseToken'] = '   '
        self.assertTrue(any('subcaseToken' in e for e in validate_manifest(bad_tok)))

        bad_watch = copy.deepcopy(manifest)
        bad_watch['coverageLedger']['regressionGuards'][0]['watchedPaths'] = ['outside/uncontrolled.py']
        self.assertTrue(any('watchedPaths' in e for e in validate_manifest(bad_watch)))

        bad_sup = copy.deepcopy(manifest)
        bad_sup['coverageLedger']['regressionGuards'][0]['status'] = 'superseded'
        self.assertTrue(any('supersededBy' in e for e in validate_manifest(bad_sup)))

        # 验证未硬化暂存防线（guards.json）及旧硬化快照防线在 build_plan 时被无损吸收
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            bundle = make_synthetic_workspace(ws, self.community_model)
            draft_ir = build_ir(self.community_model, module_ids=['posts', 'im'])
            decisions = [
                decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
                decision_for(draft_ir, 'im', 'L1', '负责人', '零重构生芽'),
                decision_for(draft_ir, 'diet', 'L0', '负责人', '暂缓黑盒隔离'),
            ]
            ir = build_ir(self.community_model, module_ids=['posts', 'im'], decisions=decisions)

            (ws / 'tests/posts/test_guard_tail.py').write_text(
                'import unittest\nclass GuardTests(unittest.TestCase):\n    def test_tail(self): self.assertEqual(1, 1)\n',
                encoding='utf-8',
            )
            save_staged_guards(ws, [
                dict(
                    guardId='guard-posts-staged',
                    moduleId='posts',
                    status='active',
                    watchedPaths=['server/posts/models.py'],
                    scenario='暂存漏测防线',
                    reason='防止尾差退化',
                    boundTestFile='tests/posts/test_guard_tail.py',
                    boundCaseName='GuardTests.test_tail',
                    command='python3 -m unittest tests/posts/test_guard_tail.py',
                    originWorkpack='fix-tail',
                    createdAt='2026-12-03T08:00:00+00:00',
                    updatedAt='2026-12-03T08:00:00+00:00',
                ),
                dict(
                    guardId='guard-diet-deferred',
                    moduleId='diet',
                    status='active',
                    watchedPaths=['server/diet/adapter.py'],
                    scenario='暂缓模块防线',
                    reason='暂缓模块尚未激活硬化，应继续保留在暂存表',
                    boundTestFile='tests/posts/test_guard_tail.py',
                    boundCaseName='GuardTests.test_tail',
                    command='python3 -m unittest tests/posts/test_guard_tail.py',
                    createdAt='2026-12-03T08:00:00+00:00',
                    updatedAt='2026-12-03T08:00:00+00:00',
                ),
            ])

            files1 = build_plan(ir, bundle, workspace_root=ws)
            m1 = json.loads(files1['hardening-manifest.json'])
            self.assertEqual(['guard-posts-staged'], [g['guardId'] for g in m1['coverageLedger']['regressionGuards']])
            self.assertEqual({'guard-posts-staged': ['server/posts/models.py']}, m1['routingIndex']['guardWatchPaths'])
            # L0 模块暂存项保留，active-hardening 模块暂存项已清理
            self.assertEqual(['guard-diet-deferred'], [g['guardId'] for g in load_staged_guards(ws)])

            save_hardening(ws, ws / '.boundwright/hardening', files1, expected_revision=0)
            # 再次执行 build_plan 时，上一版硬化快照中的生效防线不丢失
            files2 = build_plan(ir, bundle, workspace_root=ws)
            m2 = json.loads(files2['hardening-manifest.json'])
            self.assertEqual(['guard-posts-staged'], [g['guardId'] for g in m2['coverageLedger']['regressionGuards']])


if __name__ == '__main__':
    unittest.main()
