import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from boundwright.bootstrap import register_workspace
from boundwright.federation_kernel import (
    FederationError,
    add_peer_link,
    build_federation_view,
    discover_child_git_repos,
    is_multi_repo_parent,
    join_registry_group,
    list_grouped_workspaces,
    load_group_manifest,
    load_peers_config,
    parse_peer_target_spec,
    publish_peer_contract,
    remove_peer_item,
    resolve_peer_repo,
    resolve_workspace_group,
    write_group_manifest,
)


def _init_git_repo(repo_dir: Path, branch: str = 'main', remote_url: str | None = None) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    env = {
        'PATH': '/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin',
        'GIT_CONFIG_NOSYSTEM': '1',
        'GIT_CONFIG_GLOBAL': '/dev/null',
        'GIT_OPTIONAL_LOCKS': '0',
    }
    subprocess.run(['git', 'init', '-b', branch], cwd=repo_dir, env=env, check=True, capture_output=True)
    if remote_url:
        subprocess.run(['git', 'remote', 'add', 'origin', remote_url], cwd=repo_dir, env=env, check=True, capture_output=True)


def _write_fake_blueprint_ir(repo_dir: Path, project_name: str, module_ids: list[str], model_digest: str = 'digest-v1') -> Path:
    snap = repo_dir / '.boundwright/blueprint/snapshots/snapshot-00000001'
    snap.mkdir(parents=True, exist_ok=True)
    (repo_dir / '.boundwright/blueprint/CURRENT.json').write_text(
        json.dumps({'directory': 'snapshots/snapshot-00000001', 'revision': 1, 'identity': project_name}),
        encoding='utf-8',
    )
    model_file = snap / 'model.json'
    model_payload = {
        'contractVersion': '1.0',
        'modelId': f'model-{project_name}',
        'revision': 1,
        'digest': model_digest,
    }
    model_file.write_text(json.dumps(model_payload, indent=2), encoding='utf-8')
    ir_payload = {
        'irVersion': '1.0',
        'contractVersion': '1.0',
        'model': model_payload,
        'project': {'id': project_name, 'name': project_name},
        'modules': [
            {
                'id': mid,
                'ref': f'{mid}@1',
                'name': mid,
                'purpose': f'{mid} purpose',
                'boundary': f'{mid} boundary',
                'status': 'confirmed',
                'ready': True,
                'stateMachineIds': [],
                'ownership': {'owned': [], 'entangledDrift': [], 'sharedInfraReverse': []},
                'smells': [],
                'risk': {'DRIFT': 0, 'GAP': 0, 'UNHANDLED_GAP': 0, 'counterexamples': 0, 'deadlocks': 0, 'unreachable': 0, 'smells': 0},
            }
            for mid in module_ids
        ],
        'boundaries': [],
        'stateMachines': [],
        'governance': {'items': [], 'modules': []},
        'limitations': [],
    }
    (snap / 'statechart-ir.json').write_text(json.dumps(ir_payload, indent=2), encoding='utf-8')
    return model_file


class FederationKernelTest(unittest.TestCase):
    def test_multi_repo_parent_discovery_ignores_single_git_repo_and_build_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp) / 'acme-suite'
            parent.mkdir()
            _init_git_repo(parent / 'acme-web', branch='feat/ui')
            _init_git_repo(parent / 'services/acme-api', branch='main')
            (parent / 'node_modules/fake-pkg/.git').mkdir(parents=True)

            is_parent, children = is_multi_repo_parent(parent)
            self.assertTrue(is_parent)
            aliases = [c['repo'] for c in children]
            self.assertEqual(aliases, ['acme-api', 'acme-web'])
            by_alias = {c['repo']: c for c in children}
            self.assertEqual(by_alias['acme-web']['relPath'], './acme-web')
            self.assertEqual(by_alias['acme-api']['relPath'], './services/acme-api')

            # 已经是独立 Git 仓库自身的目录绝不误判为 multi-repo-parent
            single_is_parent, _ = is_multi_repo_parent(parent / 'acme-web')
            self.assertFalse(single_is_parent)

    def test_group_manifest_validates_duplicate_aliases_and_rejects_absolute_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp) / 'suite'
            _init_git_repo(parent / 'web')
            _init_git_repo(parent / 'api')

            with self.assertRaises(FederationError):
                write_group_manifest(
                    parent,
                    group_id='acme',
                    members=[
                        {'repo': 'dup', 'path': './web'},
                        {'repo': 'dup', 'path': './api'},
                    ],
                )

            with self.assertRaises(FederationError):
                write_group_manifest(
                    parent,
                    group_id='acme',
                    members=[
                        {'repo': 'web', 'path': str((parent / 'web').resolve())},
                    ],
                )

            manifest = write_group_manifest(
                parent,
                group_id='acme',
                name='Acme 协同项目组',
                members=[
                    {'repo': 'acme-web', 'path': './web', 'role': 'frontend'},
                    {'repo': 'acme-api', 'path': './api', 'role': 'backend'},
                ],
            )
            self.assertEqual(manifest['groupId'], 'acme')
            loaded = load_group_manifest(parent / '.boundwright-group.json')
            self.assertEqual([m['repo'] for m in loaded['members']], ['acme-web', 'acme-api'])

    def test_discrete_registry_grouping_and_grouped_workspace_listing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bw_home = root / 'bw-home'
            repo_web = root / 'frontend/web-app'
            repo_api = root / 'backend/core-api'
            repo_other = root / 'unrelated/blog'
            _init_git_repo(repo_web, branch='main')
            _init_git_repo(repo_api, branch='develop')
            _init_git_repo(repo_other, branch='main')

            register_workspace(repo_other, explicit_home=bw_home)
            join_registry_group(repo_web, group_id='shop', alias='shop-web', role='frontend', explicit_home=bw_home)
            join_registry_group(repo_api, group_id='shop', alias='shop-api', role='backend', explicit_home=bw_home)

            # 同组不同路径使用重复别名应被拒绝
            with self.assertRaises(FederationError):
                join_registry_group(repo_other, group_id='shop', alias='shop-api', explicit_home=bw_home)

            grp = resolve_workspace_group(repo_web, explicit_home=bw_home)
            self.assertIsNotNone(grp)
            assert grp is not None
            self.assertEqual(grp['groupId'], 'shop')
            self.assertEqual({m['repo'] for m in grp['members']}, {'shop-web', 'shop-api'})

            grouped = list_grouped_workspaces(repo_web, explicit_home=bw_home)
            in_group = [w for w in grouped if w.get('inCurrentGroup')]
            others = [w for w in grouped if not w.get('inCurrentGroup')]
            self.assertEqual({w['alias'] for w in in_group}, {'shop-web', 'shop-api'})
            self.assertEqual([Path(w['path']).resolve() for w in others], [repo_other.resolve()])

    def test_peers_crud_preserves_model_and_resolves_across_three_tiers_and_reverse_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bw_home = root / 'bw-home'
            # 模拟第一台机器生成清单，第二台机器克隆到完全不同的根路径 checkout_b
            checkout_b = root / 'machine-b-work'
            web_dir = checkout_b / 'web'
            api_dir = checkout_b / 'api'
            auth_dir = root / 'shared-services/acme-auth-svc'
            _init_git_repo(web_dir)
            _init_git_repo(api_dir)
            _init_git_repo(auth_dir, remote_url='https://github.com/acme-corp/acme-auth.git')

            web_model_path = _write_fake_blueprint_ir(web_dir, 'acme-web', ['checkout-ui'])
            _write_fake_blueprint_ir(api_dir, 'acme-api', ['orders'])
            _write_fake_blueprint_ir(auth_dir, 'acme-auth', ['tokens'])
            web_model_before = web_model_path.read_bytes()

            write_group_manifest(
                checkout_b,
                group_id='acme',
                members=[
                    {'repo': 'acme-web', 'path': './web'},
                    {'repo': 'acme-api', 'path': './api'},
                ],
            )
            register_workspace(auth_dir, explicit_home=bw_home)

            # 上游 acme-api 声明公开契约面
            publish_peer_contract(
                api_dir,
                contract_id='orders.create.v1',
                module_id='orders',
                kind='http-api',
                title='创建订单 REST 契约',
                paths=['src/orders/router.py'],
            )

            # 下游 acme-web 单向声明消费链接：
            # 1) Tier 1 命中同项目组 acme-api
            parsed = parse_peer_target_spec('acme-api:orders#orders.create.v1')
            self.assertEqual(parsed, ('acme-api', 'orders', 'orders.create.v1'))
            add_peer_link(
                web_dir,
                local_module_id='checkout-ui',
                target_spec_or_repo='acme-api:orders#orders.create.v1',
                title='下单请求调用',
                explicit_home=bw_home,
            )
            # 2) Tier 3 命中本机注册表的 git remote origin 归一化别名 acme-auth
            add_peer_link(
                web_dir,
                local_module_id='checkout-ui',
                target_spec_or_repo='acme-auth:tokens',
                title='会话令牌校验',
                explicit_home=bw_home,
            )
            # 3) 未检出仓库 billing-svc 优雅降级为 UNRESOLVED_PEER
            add_peer_link(
                web_dir,
                local_module_id='checkout-ui',
                target_spec_or_repo='billing-svc:invoices#inv.v1',
                title='账单查询',
                explicit_home=bw_home,
            )
            # 拒绝将绝对路径作为对端 repo 别名写入
            with self.assertRaises(FederationError):
                add_peer_link(
                    web_dir,
                    local_module_id='checkout-ui',
                    target_spec_or_repo=f'{api_dir.resolve()}:orders',
                    explicit_home=bw_home,
                )

            # 验证 model.json 字节分毫未改
            self.assertEqual(web_model_path.read_bytes(), web_model_before)

            # Tier 2: repoMap 相对路径覆盖解析
            mapped_dir = root / 'custom-rel/payment'
            _init_git_repo(mapped_dir)
            _write_fake_blueprint_ir(mapped_dir, 'pay', ['charge'])
            add_peer_link(
                web_dir,
                local_module_id='checkout-ui',
                target_spec_or_repo='pay-core:charge',
                repo_rel_path='../../custom-rel/payment',
                explicit_home=bw_home,
            )
            tier2_res = resolve_peer_repo(web_dir, 'pay-core', explicit_home=bw_home)
            self.assertTrue(tier2_res['resolved'])
            self.assertEqual(tier2_res['via'], 'repo-map')
            self.assertEqual(Path(tier2_res['path']).resolve(), mapped_dir.resolve())

            web_fed = build_federation_view(web_dir, explicit_home=bw_home)
            statuses = {lk['peerRef']['repo']: lk['status'] for lk in web_fed['peerLinks']}
            self.assertEqual(statuses['acme-api'], 'RESOLVED')
            self.assertEqual(statuses['acme-auth'], 'RESOLVED')
            self.assertEqual(statuses['pay-core'], 'RESOLVED')
            self.assertEqual(statuses['billing-svc'], 'UNRESOLVED_PEER')

            # 上游 acme-api 无需手工回填，自动聚合反向消费方 acme-web -> checkout-ui
            api_fed = build_federation_view(api_dir, explicit_home=bw_home)
            self.assertEqual(len(api_fed['consumedByPeers']), 1)
            inbound = api_fed['consumedByPeers'][0]
            self.assertEqual(inbound['repo'], 'acme-web')
            self.assertEqual(inbound['callerModuleId'], 'checkout-ui')
            self.assertEqual(inbound['targetModuleId'], 'orders')
            self.assertEqual(inbound['contractId'], 'orders.create.v1')

            # 移除链接验证
            cfg_before = load_peers_config(web_dir)
            billing_id = next(x['linkId'] for x in cfg_before['peerLinks'] if x['peerRef']['repo'] == 'billing-svc')
            remove_peer_item(web_dir, link_id=billing_id)
            cfg_after = load_peers_config(web_dir)
            self.assertFalse(any(x['linkId'] == billing_id for x in cfg_after['peerLinks']))

    def test_group_manifest_symlink_escape_and_peers_disk_validation_rejected(self) -> None:
        from boundwright.federation_kernel import allowed_federated_workspaces, load_group_manifest, peers_config_path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            bw_home = root / 'bw-home'
            suite = root / 'suite'
            web_dir = suite / 'acme-web'
            outside_secret = root / 'unregistered-secret'
            _init_git_repo(web_dir)
            _init_git_repo(outside_secret)

            # 1) 项目组子路径包含指向父目录外部的符号链接时，load_group_manifest 与白名单均必须拒绝越界
            escape_link = suite / 'escape-link'
            escape_link.symlink_to(outside_secret, target_is_directory=True)
            mfile = suite / '.boundwright-group.json'
            mfile.write_text(
                json.dumps({
                    'contractVersion': '1.0',
                    'groupId': 'acme',
                    'members': [
                        {'repo': 'acme-web', 'path': './acme-web'},
                        {'repo': 'escape', 'path': './escape-link'},
                    ],
                }),
                encoding='utf-8',
            )
            with self.assertRaises(FederationError):
                load_group_manifest(mfile)
            allowed = allowed_federated_workspaces(web_dir, explicit_home=bw_home)
            self.assertNotIn('escape', allowed)
            self.assertNotIn(str(outside_secret), allowed)

            # .boundwright-group.json 自身为符号链接时也必须拒绝
            real_manifest = root / 'outside-manifest.json'
            real_manifest.write_text(
                json.dumps({
                    'contractVersion': '1.0',
                    'groupId': 'acme',
                    'members': [{'repo': 'acme-web', 'path': './acme-web'}],
                }),
                encoding='utf-8',
            )
            mfile.unlink()
            mfile.symlink_to(real_manifest)
            with self.assertRaises(FederationError):
                load_group_manifest(mfile)
            mfile.unlink()

            # 2) 磁盘 .boundwright/peers.json 手工写入绝对路径、盘符、重复别名/ID 时 load_peers_config 必须拦截
            pfile = peers_config_path(web_dir)
            pfile.parent.mkdir(parents=True, exist_ok=True)
            invalid_peers_cases = [
                {'contractVersion': '1.0', 'repoMap': ['/abs/path']},
                {'contractVersion': '1.0', 'repoMap': {'api': 'C:repo'}},
                {'contractVersion': '1.0', 'repoMap': {'api': '../a', ' api ': '../b'}},
                {
                    'contractVersion': '1.0',
                    'publishedContracts': [
                        {'contractId': 'c.v1', 'moduleId': 'orders', 'paths': ['/etc/passwd']},
                    ],
                },
                {
                    'contractVersion': '1.0',
                    'publishedContracts': [
                        {'contractId': 'c.v1', 'moduleId': 'orders', 'paths': ['../outside.py']},
                    ],
                },
                {
                    'contractVersion': '1.0',
                    'publishedContracts': [
                        {'contractId': 'dup.v1', 'moduleId': 'orders', 'paths': ['a.py']},
                        {'contractId': 'dup.v1', 'moduleId': 'orders', 'paths': ['b.py']},
                    ],
                },
                {
                    'contractVersion': '1.0',
                    'peerLinks': [
                        {'linkId': 'lk-1', 'localModuleId': 'orders', 'peerRef': {'repo': '/Users/a/api', 'moduleId': 'm'}},
                    ],
                },
                {
                    'contractVersion': '1.0',
                    'peerLinks': [
                        {'linkId': 'lk-dup', 'localModuleId': 'orders', 'peerRef': {'repo': 'api', 'moduleId': 'm1'}},
                        {'linkId': 'lk-dup', 'localModuleId': 'orders', 'peerRef': {'repo': 'api', 'moduleId': 'm2'}},
                    ],
                },
            ]
            for bad_doc in invalid_peers_cases:
                pfile.write_text(json.dumps(bad_doc), encoding='utf-8')
                with self.assertRaises(FederationError, msg=f'expected FederationError for {bad_doc}'):
                    load_peers_config(web_dir)

    def test_registered_multi_repo_parent_folds_child_repos_and_aggregates_existing_blueprints(self) -> None:
        from boundwright.server import load_current_blueprint_payload

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bw_home = root / 'bw-home'
            parent = root / 'pengcook'
            repo_ai = parent / 'pengcook-ai'
            repo_api = parent / 'pengcook-api'
            repo_docs = parent / 'pengcook-docs'
            solo = root / 'boundwright'

            _init_git_repo(repo_ai, branch='main')
            _init_git_repo(repo_api, branch='main')
            _init_git_repo(repo_docs, branch='main')
            _init_git_repo(solo, branch='main')

            # 模拟父目录残留 .boundwright/（如曾产生过意图单），但无 .git 与自身蓝图快照
            (parent / '.boundwright/intents').mkdir(parents=True, exist_ok=True)
            _write_fake_blueprint_ir(repo_ai, 'pengcook-ai', ['recipe-gen', 'prompt-eval'])
            _write_fake_blueprint_ir(repo_api, 'pengcook-api', ['orders', 'users', 'auth'])

            # 模拟历史已逐个登记父目录、子仓与独立仓
            register_workspace(solo, explicit_home=bw_home)
            register_workspace(repo_ai, explicit_home=bw_home)
            register_workspace(repo_api, explicit_home=bw_home)
            register_workspace(parent, explicit_home=bw_home)

            is_parent, children = is_multi_repo_parent(parent)
            self.assertTrue(is_parent)
            self.assertEqual({c['repo'] for c in children}, {'pengcook-ai', 'pengcook-api', 'pengcook-docs'})

            # 从父目录视角列出工作区：pengcook 为仓库组根节点，子仓自动融入 pengcook 仓库组，solo 保持单仓
            listed = list_grouped_workspaces(parent, explicit_home=bw_home)
            by_path = {Path(w['path']).resolve(): w for w in listed}
            self.assertEqual(by_path[parent.resolve()]['workspaceKind'], 'group')
            self.assertTrue(by_path[parent.resolve()]['isGroupRoot'])
            self.assertTrue(by_path[parent.resolve()]['inCurrentGroup'])
            for child in (repo_ai, repo_api, repo_docs):
                entry = by_path[child.resolve()]
                self.assertEqual(entry['groupId'], 'pengcook')
                self.assertEqual(entry['parentGroupPath'], str(parent.resolve()))
                self.assertTrue(entry['inCurrentGroup'])
                self.assertFalse(entry['isGroupRoot'])
            self.assertEqual(by_path[solo.resolve()]['workspaceKind'], 'single')
            self.assertIsNone(by_path[solo.resolve()]['groupId'])

            # 加载父目录蓝图载荷：自动聚合子仓已有蓝图，不把已建图的子仓误标为未建图
            payload, bp_info = load_current_blueprint_payload(parent, explicit_home=bw_home)
            self.assertIsNone(bp_info)
            self.assertEqual(payload['ir']['model']['modelId'], 'group-overview:pengcook')
            overview = payload['workbench']['groupOverview']
            self.assertEqual(overview['totalRepos'], 3)
            self.assertEqual(overview['mappedRepos'], 2)
            self.assertEqual(overview['unmappedRepos'], 1)
            repos_by_id = {r['id']: r for r in overview['repos']}
            self.assertTrue(repos_by_id['pengcook-ai']['hasBlueprint'])
            self.assertEqual(repos_by_id['pengcook-ai']['moduleCount'], 2)
            self.assertTrue(repos_by_id['pengcook-api']['hasBlueprint'])
            self.assertEqual(repos_by_id['pengcook-api']['moduleCount'], 3)
            self.assertFalse(repos_by_id['pengcook-docs']['hasBlueprint'])


if __name__ == '__main__':
    unittest.main()
