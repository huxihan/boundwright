import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/repo-hardening/scripts'))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from statechart_checker import build_ir  # noqa: E402
from governance_planner import decision_for  # noqa: E402
from change_scope import compute  # noqa: E402
from hardening_gates import check_diff_scope, sandbox_git_env  # noqa: E402

UM_EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'


class DiffScopeGuardTests(unittest.TestCase):
    def setUp(self):
        self.model = json.loads((UM_EXAMPLES / 'community.json').read_text(encoding='utf-8'))
        # 模拟 L0 暂缓邻接模块（diet）尚未开展源码调查，其 owned paths 为空数组 []
        self.model['codeOwnership']['owned'] = [
            u for u in self.model['codeOwnership']['owned'] if u['moduleId'] != 'diet'
        ]
        self.model['semanticReviews'] = []
        draft_ir = build_ir(self.model, module_ids=['posts', 'im'])
        decisions = [
            decision_for(draft_ir, 'posts', 'L2', '负责人', '微创抽核'),
            decision_for(draft_ir, 'im', 'L1', '负责人', '零重构生芽'),
            decision_for(draft_ir, 'diet', 'L0', '负责人', '未展开源码调查的黑盒暂缓区'),
        ]
        self.ir = build_ir(self.model, module_ids=['posts', 'im'], decisions=decisions)
        self.packet = compute(
            self.ir,
            dict(
                moduleId='posts',
                summary='审核中重复提交幂等忽略',
                stateMachineId='post-lifecycle',
                newTransitions=[dict(id='p-idem', fromStateId='reviewing', toStateId='reviewing', eventId='submit')],
            ),
        )

    def test_blocks_touching_empty_path_l0_blackbox_neighbour_explicit_set(self):
        diet_zone = next(z for z in self.packet['protectedZones'] if z.get('moduleId') == 'diet')
        self.assertEqual('black-box', diet_zone['mode'])
        self.assertEqual([], diet_zone['paths'])

        # 顺手修改未列路径的 L0 黑盒邻接模块目录，默认拒绝门禁立即拦截
        res = check_diff_scope(
            self.packet,
            changed_files=['server/posts/service.py', 'server/diet/unlisted_helper.py'],
            added_files=[],
        )
        self.assertFalse(res['passed'])
        self.assertEqual(['server/posts/service.py'], res['allowedFiles'])
        self.assertEqual(1, len(res['violations']))
        self.assertEqual('out-of-scope-modification', res['violations'][0]['kind'])
        self.assertEqual('server/diet/unlisted_helper.py', res['violations'][0]['path'])

    def test_allows_owned_and_new_kernel_or_test_globs_in_sandbox_git_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            env = sandbox_git_env()
            subprocess.run(['git', 'init'], cwd=ws, env=env, check=True, capture_output=True)
            (ws / 'server/posts').mkdir(parents=True)
            (ws / 'server/diet').mkdir(parents=True)
            (ws / 'server/posts/service.py').write_text('x = 1\n', encoding='utf-8')
            (ws / 'server/diet/legacy.py').write_text('y = 1\n', encoding='utf-8')
            subprocess.run(['git', 'add', '.'], cwd=ws, env=env, check=True, capture_output=True)
            subprocess.run(
                ['git', '-c', 'user.name=test', '-c', 'user.email=test@example.com', 'commit', '-m', 'init'],
                cwd=ws, env=env, check=True, capture_output=True,
            )

            # 1) 合法修改 owned + 新建纯核与单测文件 → 通过
            (ws / 'server/posts/service.py').write_text('x = 2\n', encoding='utf-8')
            (ws / 'server/posts/post_kernel.py').write_text('def step(s, e): return s\n', encoding='utf-8')
            (ws / 'tests/posts').mkdir(parents=True)
            (ws / 'tests/posts/test_post_kernel.py').write_text('def test_ok(): assert True\n', encoding='utf-8')

            ok = check_diff_scope(self.packet, workspace_root=ws)
            self.assertTrue(ok['passed'], ok['violations'])
            self.assertEqual(
                ['server/posts/post_kernel.py', 'server/posts/service.py', 'tests/posts/test_post_kernel.py'],
                ok['allowedFiles'],
            )

            # 2) 越界修改 L0 邻接目录文件或新建无关模块文件 → 被机械拦截
            (ws / 'server/diet/legacy.py').write_text('y = 2\n', encoding='utf-8')
            (ws / 'server/billing_hack.py').write_text('z = 3\n', encoding='utf-8')
            bad = check_diff_scope(self.packet, workspace_root=ws)
            self.assertFalse(bad['passed'])
            bad_paths = {v['path']: v['kind'] for v in bad['violations']}
            self.assertEqual('out-of-scope-modification', bad_paths['server/diet/legacy.py'])
            self.assertEqual('unauthorized-new-file', bad_paths['server/billing_hack.py'])


if __name__ == '__main__':
    unittest.main()
