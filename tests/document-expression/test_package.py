import copy
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import ModelError, digest  # noqa: E402
from expression_readiness import evaluate, request_for  # noqa: E402
from expression_package import generate  # noqa: E402
from expression_check import check_offline_html, validate, verify  # noqa: E402
from expression_store import save, load  # noqa: E402
import expression_visuals  # noqa: E402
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
    def rationale_community(self):
        """在社区示例上补充设计脉络：已确认方案、推测设计、文档与代码冲突、过期文档各一。"""
        from model_authoring import rationale
        m, _ = load_example('community')
        base = next(c for c in m['claims'] if c['id'] == 'c-review-rule')
        share = next(c for c in m['claims'] if c['id'] == 'c-share-handoff')

        def claim(cid, statement=None, origin=base, **changes):
            # 已确认断言必须与上游条目精确一致，故沿用原陈述；待确认断言可写新陈述。
            c = copy.deepcopy(origin)
            c.update(id=cid, version=1, statement=statement or origin['statement'], **changes)
            m['claims'].append(c)
            return f'{cid}@1'
        proposed = dict(review=dict(status='proposed', sourceRefs=[]), freezeRefs=[])
        approach = claim('rc-posts-solution')
        design = claim('rc-posts-design', '发布迁移必须经审核守卫，避免未审内容外发', kind='inferred',
                       reason='AI 依据迁移守卫推演', **proposed)
        doc_old = claim('rc-posts-doc-old', '旧文档：管理员可直接发布', validity=dict(status='stale', reason='负责人判定过期'),
                        **proposed)
        code = claim('rc-share-code', origin=share)
        doc = claim('rc-share-doc', '文档：会话可回写帖子评论数', origin=share, **proposed)
        m['elements'] += [
            rationale('rationale-posts-solution', 'module', 'solution', '帖子·方案', ['posts'], [approach], stale_refs=[doc_old]),
            rationale('rationale-posts-design', 'module', 'design', '帖子·设计', ['posts'], [design]),
            rationale('rationale-project-solution', 'project', 'solution', '项目·方案', ['posts', 'im'], [code], conflict_refs=[doc]),
        ]
        return m

    def test_index_rationale_chapter_matches_projection(self):
        m = self.rationale_community()
        cfg = dict(default_config(), groups=[dict(label='核心互动域', moduleIds=['posts', 'im'])])
        why = '饮食标签交接尚待负责人确认，不在本次已就绪范围'
        readiness = [evaluate(m, request_for(m, ['posts'], excluded=[('diet-tag-handoff@1', why), ('c-diet-handoff-plan@1', why)])),
                     evaluate(m, request_for(m, ['im']))]
        # 待确认与冲突的脉络不阻塞表达就绪
        self.assertEqual(['eligible', 'eligible'], [r['status'] for r in readiness], [r['blockers'] for r in readiness])
        files = generate(m, cfg, readiness)
        self.assertEqual([], validate(files))
        index = files['index.md'].decode()
        r = json.loads(files['statechart-ir.json'])['understanding']['rationale']
        self.assertIn('## 设计脉络导读', index)
        self.assertIn(f"{r['summary']['pendingCount']} 处设计脉络待确认（含 1 处文档与代码冲突）", index)
        posts = next(x for x in r['modules'] if x['moduleId'] == 'posts')
        self.assertIn(f"〔已确认〕{posts['solution']['statement']}", index)
        self.assertIn(f"〔推测脉络 · 待确认〕{posts['design']['statement']}", index)
        self.assertIn('〔文档与代码冲突 · 待确认〕文档：文档：会话可回写帖子评论数', index)
        self.assertIn('〔缺失〕', index)  # diet / im 无脉络元素
        self.assertIn('过期文档', index)
        self.assertIn('旧文档：管理员可直接发布', index)
        # 主干阶段只按阅读分组回退，名称来自分组，陈述仍全部来自模型
        self.assertEqual('groups', r['project']['stageSource'])
        self.assertIn('**核心互动域**', index)
        # 文本轨在禁用脚本场景下即完整可读：章节为纯 Markdown，不依赖 inspector.html
        chapter = index.split('## 设计脉络导读', 1)[1].split('\n## ', 1)[0]
        self.assertNotIn('<script', chapter)
        for label in ('已确认', '推测脉络 · 待确认', '文档与代码冲突 · 待确认', '缺失'):
            self.assertIn(f'〔{label}〕', chapter)
        # 重新生成逐字节一致
        self.assertEqual(files, generate(m, cfg, readiness))

    def test_config_cannot_supply_rationale(self):
        m = self.rationale_community()
        cfg = dict(default_config(), rationale=dict(posts='配置里另写的设计说明'))
        with self.assertRaises(ModelError):
            generate(m, cfg, [evaluate(m, request_for(m, ['posts']))])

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

    def test_check_offline_html_allows_js_url_and_blocks_remote_css_urls(self):
        # JS 中的 new URL("https://...") 与脚本内字符串不应被 CSS url(...) 规则误判
        safe_html = (
            '<!doctype html><html><head><style>'
            'body { background: url(data:image/svg+xml;base64,AAAA); color: #111; }'
            '</style></head><body>'
            '<div style="color: #222; background: none">ok</div>'
            '<script>'
            'const base = new URL("https://github.com/cfworker");'
            'const fakeCss = "<style>body{background:url(https://cdn.example.com/a.png)}</style>";'
            '</script></body></html>'
        )
        errs = []
        check_offline_html(safe_html, 'inspector.html', errs)
        self.assertEqual([], errs, errs)

        # <style> 块与内联 style= 属性中的远程资源仍必须拦截
        for label, bad_html in (
            ('style-url-https', '<style>body{background:url("https://cdn.example.com/bg.png")}</style>'),
            ('style-import-url', '<style>@import url("https://fonts.googleapis.com/css2?family=Inter");</style>'),
            ('style-import-str', '<style>@import "https://fonts.googleapis.com/css2?family=Inter";</style>'),
            ('inline-style-dq', '<div style="background-image: url(https://cdn.example.com/a.png)"></div>'),
            ('inline-style-sq', "<div style='background: url(//cdn.example.com/font.woff2)'></div>"),
        ):
            bad_errs = []
            check_offline_html(f'<!doctype html><html><body>{bad_html}</body></html>', 'inspector.html', bad_errs)
            self.assertTrue(
                any('禁止加载远程样式或字体' in e for e in bad_errs),
                f'{label} 未被拦截: {bad_errs}',
            )

        net_errs = []
        check_offline_html('<!doctype html><html><body><script>fetch("/api")</script></body></html>', 'inspector.html', net_errs)
        self.assertTrue(any('禁止发起运行时网络请求' in e for e in net_errs), net_errs)

    def test_save_rejects_forged_package_while_load_accepts_previous_template_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            directory = root / 'blueprint'
            legacy_tpl = root / 'legacy-inspector-template.html'
            legacy_tpl.write_text(
                expression_visuals.TEMPLATE_PATH.read_text(encoding='utf-8') + '\n<!-- legacy-template-v0.9 -->\n',
                encoding='utf-8',
            )

            # 1) 在旧版模板下生成并原子提交历史快照
            with mock.patch.object(expression_visuals, 'TEMPLATE_PATH', legacy_tpl):
                _, legacy_files = build_community_package()
                save(root, directory, legacy_files, 0)

            # 2) 退出旧模板上下文（模拟工具升级）：load() 仍可无阻断加载历史快照，且验证自包含完整性
            loaded, manifest = load(root, directory)
            self.assertEqual(1, manifest['revision'])
            self.assertEqual(legacy_files, loaded)
            self.assertEqual([], validate(legacy_files, check_regeneration=False))
            self.assertTrue(any('不一致' in e for e in validate(legacy_files)))

            # 3) save() 仍严格要求与当前生成器逐字节一致，拒绝写盘伪造/过期产物包
            with self.assertRaisesRegex(ModelError, '不一致'):
                save(root, directory, legacy_files, 1)

            forged = copy.deepcopy(legacy_files)
            forged['index.md'] += b'\n<!-- forged-in-memory -->\n'
            with self.assertRaisesRegex(ModelError, '不一致'):
                save(root, directory, forged, 1)

            # 4) 磁盘手改快照文件仍被 load() 的 commit.json SHA-256 验真拦截
            tampered = directory / 'snapshots/snapshot-00000001/index.md'
            tampered.write_bytes(tampered.read_bytes() + b'\n<!-- manual-disk-edit -->\n')
            with self.assertRaisesRegex(ModelError, '摘要改变'):
                load(root, directory)

    def test_optional_peers_additive_projection_and_byte_identical_default(self):
        m, _ = load_example('community')
        cfg = dict(default_config(), groups=[dict(label='核心互动域', moduleIds=['posts', 'im'])])
        why = '饮食标签交接尚待负责人确认，不在本次已就绪范围'
        readiness = [
            evaluate(m, request_for(m, ['posts'], excluded=[('diet-tag-handoff@1', why), ('c-diet-handoff-plan@1', why)])),
            evaluate(m, request_for(m, ['im'])),
        ]
        base_files = generate(m, cfg, readiness)
        self.assertEqual([], validate(base_files))
        self.assertNotIn('peers.json', base_files)
        base_ir = json.loads(base_files['statechart-ir.json'])
        self.assertNotIn('externalBoundaries', base_ir)

        peers = {
            'contractVersion': '1.0',
            'publishedContracts': [
                {
                    'contractId': 'posts.feed.v1',
                    'moduleId': 'posts',
                    'kind': 'http-api',
                    'title': '动态流查询公开接口',
                    'paths': ['server/posts/feed_api.py'],
                }
            ],
            'peerLinks': [
                {
                    'linkId': 'peer-im-auth',
                    'localModuleId': 'im',
                    'direction': 'consumes',
                    'title': '校验长连接会话令牌',
                    'peerRef': {
                        'repo': 'auth-svc',
                        'moduleId': 'tokens',
                        'contractId': 'jwt.verify.v1',
                    },
                }
            ],
        }
        peer_files = generate(m, cfg, readiness, peers=peers)
        self.assertEqual([], validate(peer_files))
        self.assertIn('peers.json', peer_files)
        peer_ir = json.loads(peer_files['statechart-ir.json'])
        self.assertEqual(2, len(peer_ir['externalBoundaries']))
        # 绝不混入模块规划需求或未实现需求计数
        self.assertEqual(base_ir['understanding']['summary'], peer_ir['understanding']['summary'])

        idx_md = peer_files['index.md'].decode('utf-8')
        self.assertIn('## L0 跨仓外部契约边界', idx_md)
        self.assertIn('posts.feed.v1', idx_md)
        self.assertIn('auth-svc:tokens#jwt.verify.v1', idx_md)

        # 未传 peers 重新生成仍与基准逐字节完全一致
        self.assertEqual(base_files, generate(m, cfg, readiness))

        # 引用不存在的本仓模块必须报错拒绝
        bad_peers = copy.deepcopy(peers)
        bad_peers['peerLinks'][0]['localModuleId'] = 'non-existent-mod'
        with self.assertRaises(ModelError):
            generate(m, cfg, readiness, peers=bad_peers)

        # 模块 4 生成与校验必须严格拒绝含本机绝对路径、~、盘符、父目录穿越或重复标识的 peers.json
        for mutator in (
            lambda d: d.update(repoMap={'auth-svc': '/Users/alice/auth-svc'}),
            lambda d: d.update(repoMap={'auth-svc': '~/auth-svc'}),
            lambda d: d.update(repoMap={'auth-svc': 'C:auth-svc'}),
            lambda d: d['publishedContracts'][0].update(paths=['/etc/passwd']),
            lambda d: d['publishedContracts'][0].update(paths=['../outside/api.py']),
            lambda d: d['publishedContracts'].append(copy.deepcopy(d['publishedContracts'][0])),
            lambda d: d['peerLinks'][0]['peerRef'].update(repo='/Users/alice/auth-svc'),
            lambda d: d['peerLinks'].append(copy.deepcopy(d['peerLinks'][0])),
        ):
            bad_case = copy.deepcopy(peers)
            mutator(bad_case)
            with self.assertRaises(ModelError, msg=f'expected ModelError for {bad_case}'):
                generate(m, cfg, readiness, peers=bad_case)


if __name__ == '__main__':
    unittest.main()
