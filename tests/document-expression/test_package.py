import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import ModelError, digest  # noqa: E402
from expression_readiness import evaluate, request_for  # noqa: E402
from expression_package import generate  # noqa: E402
from expression_check import validate, verify  # noqa: E402
from expression_store import save, load  # noqa: E402
from statechart_checker import build_ir  # noqa: E402
from governance_planner import decision_for  # noqa: E402
from test_readiness import load_example, default_config  # noqa: E402


def build_community_package(filter_mode='all'):
    m, _ = load_example('community')
    cfg = dict(default_config(), defaultFilter=filter_mode, groups=[dict(label='核心互动域', moduleIds=['posts', 'im'])])
    why = '饮食标签交接尚待负责人确认，不在本次已就绪范围'
    r_posts = evaluate(m, request_for(m, ['posts'], excluded=[('diet-tag-handoff@1', why), ('c-diet-handoff-plan@1', why)]))
    r_im = evaluate(m, request_for(m, ['im']))
    r_diet = evaluate(m, request_for(m, ['diet']))
    ir = build_ir(m, module_ids=['posts', 'im'])
    decisions = [
        decision_for(ir, 'posts', 'L2', '合成负责人', '核心发布模块微创抽核'),
        decision_for(ir, 'im', 'L1', '合成负责人', '零存量重构+旁路生芽'),
        decision_for(ir, 'diet', 'L0', '合成负责人', '待对齐暂缓'),
    ]
    return m, generate(m, cfg, [r_posts, r_im, r_diet], decisions)


class PackageTests(unittest.TestCase):
    def test_dual_track_generation_and_filter_preserves_semantics(self):
        m, all_files = build_community_package('all')
        _, risk_files = build_community_package('risk')
        self.assertEqual([], validate(all_files))
        self.assertEqual([], validate(risk_files))
        self.assertEqual(all_files['model.json'], risk_files['model.json'])
        self.assertEqual(all_files['statechart-ir.json'], risk_files['statechart-ir.json'])

        # 检查 L0、L1/L2 文本轨与 Mermaid 四态文字标签
        self.assertIn('L0 模块职责地盘与风险全景', all_files['index.md'].decode())
        self.assertIn('理解完善中', all_files['modules/diet/blueprint.md'].decode())
        self.assertNotIn('State x Event 完备性矩阵', all_files['modules/diet/blueprint.md'].decode())

        posts_md = all_files['modules/posts/blueprint.md'].decode()
        self.assertIn('最短不变量反例', posts_md)
        self.assertIn('inv-review-before-publish', posts_md)
        self.assertIn('State x Event 完备性矩阵', posts_md)
        self.assertIn('L2 迁移契约明细卡', posts_md)
        self.assertIn('L2 设计模式可控治理处方', posts_md)

        posts_mmd = all_files['modules/posts/post-lifecycle.mmd'].decode()
        self.assertIn('stateDiagram-v2', posts_mmd)
        for tag in ('[VERIFIED]', '[PLAN]', '[DRIFT]'):
            self.assertIn(tag, posts_mmd)

        # 独立跨模块关系页可读
        share_md = all_files['relations/share-handoff.md'].decode()
        self.assertIn('提供分享卡片', share_md)
        self.assertIn('只读展示，不改写帖子', share_md)

    def test_snapshot_protocol_compound_and_gap_in_text_and_inspector(self):
        m, _ = load_example('snapshot-protocol')
        cfg = default_config()
        r = evaluate(m, request_for(m, ['snapshot']))
        files = generate(m, cfg, [r])
        self.assertEqual([], validate(files))

        mmd = files['modules/snapshot/commit-protocol.mmd'].decode()
        self.assertIn('state "候选构建"', mmd)
        self.assertIn('[GAP]', mmd)
        self.assertIn('[FORBIDDEN]', mmd)

        bp = files['modules/snapshot/blueprint.md'].decode()
        self.assertIn('继承自 `building`', bp)
        self.assertIn('GAP', bp)
        self.assertIn('inspector.html', files['index.md'].decode())

    def test_stateless_module_renders_rule_cards_without_fake_statechart(self):
        m, _ = load_example('community')
        why = '未确认交接暂排除，只表达饮食适配内部换算规则'
        r_diet = evaluate(m, request_for(m, ['diet'], excluded=[('diet-tag-handoff@1', why), ('c-diet-handoff-plan@1', why)]))
        self.assertEqual('eligible', r_diet['status'], r_diet['blockers'])
        files = generate(m, default_config(), [r_diet])
        self.assertEqual([], validate(files))
        diet_bp = files['modules/diet/blueprint.md'].decode()
        self.assertIn('无状态机模块', diet_bp)
        self.assertFalse(any(k.startswith('modules/diet/') and k.endswith('.mmd') for k in files))

    def test_missing_image_bad_link_external_cdn_and_stub_fallback_caught(self):
        _, files = build_community_package()

        missing_svg = copy.deepcopy(files)
        del missing_svg['modules/posts/post-lifecycle.svg']
        errs = validate(missing_svg)
        self.assertTrue(any('post-lifecycle.svg' in e for e in errs), errs)
        # 即使静态图缺失，Markdown 中的完备性矩阵与契约卡仍完整保留
        self.assertIn('State x Event 完备性矩阵', missing_svg['modules/posts/blueprint.md'].decode())

        bad_link = copy.deepcopy(files)
        bad_link['index.md'] += '\n[外部资源](https://cdn.example.com/mermaid.js)\n'.encode()
        self.assertTrue(any('外部链接' in e for e in validate(bad_link)))

        bad_anchor = copy.deepcopy(files)
        bad_anchor['index.md'] += '\n[断锚](sources.md#missing-anchor)\n'.encode()
        self.assertTrue(any('目标锚点不存在' in e for e in validate(bad_anchor)))

        cdn_inspector = copy.deepcopy(files)
        cdn_inspector['inspector.html'] += b'<script src="https://unpkg.com/dagre.js"></script>'
        manifest = json.loads(cdn_inspector['manifest.json'])
        d = digest(cdn_inspector['inspector.html'])
        manifest['inspector']['digest'] = d
        for a in manifest['assets']:
            if a['path'] == 'inspector.html':
                a['digest'] = d
        cdn_inspector['manifest.json'] = json.dumps(manifest).encode()
        self.assertTrue(any('禁止引用外部网络资源' in e for e in validate(cdn_inspector)))

        stub_fallback = copy.deepcopy(files)
        stub_fallback['modules/posts/blueprint.md'] = b'# Stub\n\n![only image](post-lifecycle.svg)\n'
        self.assertTrue(any('静态兜底残缺' in e for e in validate(stub_fallback)))

        unreplaced_token = copy.deepcopy(files)
        unreplaced_token['inspector.html'] += b'<!-- __BW_TITLE__ __AEK_DATA__ -->'
        manifest2 = json.loads(unreplaced_token['manifest.json'])
        d2 = digest(unreplaced_token['inspector.html'])
        manifest2['inspector']['digest'] = d2
        for a in manifest2['assets']:
            if a['path'] == 'inspector.html':
                a['digest'] = d2
        unreplaced_token['manifest.json'] = json.dumps(manifest2).encode()
        self.assertTrue(any('未替换' in e for e in validate(unreplaced_token)))

    def test_legacy_profile_cli_flag_rejected(self):
        import subprocess
        for extra in (['--profile', 'c.json'], ['--config', 'c.json', '--profile', 'c.json']):
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / 'assets/document-expression/scripts/expression_package.py'),
                    '--model', 'm.json',
                    *extra,
                    '--readiness', 'r.json',
                    '--root', '.',
                    '--directory', 'out',
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(0, proc.returncode)
        self.assertIn('unrecognized arguments: --profile', proc.stderr)

    def test_atomic_export_and_handwritten_conflict_preserved(self):
        _, files = build_community_package()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            directory = root / 'blueprint'
            save(root, directory, files, 0)
            loaded, manifest = load(root, directory)
            self.assertEqual(1, manifest['revision'])
            self.assertEqual(files, loaded)

            edited = directory / 'snapshots/snapshot-00000001/index.md'
            edited.write_bytes(edited.read_bytes() + b'\n<!-- user note -->\n')
            with self.assertRaisesRegex(ModelError, '摘要改变'):
                save(root, directory, files, 1)
            self.assertTrue(edited.read_bytes().endswith(b'<!-- user note -->\n'))


if __name__ == '__main__':
    unittest.main()
