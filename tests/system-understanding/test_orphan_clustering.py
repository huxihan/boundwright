"""模块 2 无主实现（ORPHAN_IMPL）调用链聚类、基础推断与三选一问答沉淀单测。"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/system-understanding/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))

from orphan_clustering import (  # noqa: E402
    cluster_orphan_units,
    module_orphan_coverage,
    register_orphan_clusters,
    resolve_orphan_cluster,
)
from test_contract import example  # noqa: E402
from understanding_investigation import investigation_source, receive  # noqa: E402
from understanding_store import load, render, save, transition  # noqa: E402
from validate_understanding import validate  # noqa: E402
from understanding_model_api import claim_from_entry, start_model_from_work  # noqa: E402

B1 = ROOT / 'tests/system-understanding/fixtures/round-0001/bundle.json'


def _base_record():
    b = receive(example('minimal'), B1, 'inv-1')
    b = investigation_source(
        b,
        'inv-1',
        'observation-3',
        '扫描发现订单超时扫描入口、释放库存辅助函数与夜间对账定时任务均无对应需求文档',
        '订单模块存量代码观察',
        'src-orphan-obs',
    )
    b['modules'][0]['codeMapping'] = ['src/orders']
    return b


class OrphanClusteringTests(unittest.TestCase):
    def test_call_chain_and_scheduled_job_merge_into_single_candidate_question(self):
        b = _base_record()
        units = [
            dict(
                id='expire_handler',
                path='src/orders/auto_expire_controller.py',
                symbol='handle_expire_sweep',
                role='entrypoint',
                calls=['release_reserved_stock', 'write_expire_audit'],
                summary='扫描超时未支付订单并触发自动关单',
                sourceRefs=['src-orphan-obs'],
                writesState=True,
            ),
            dict(
                id='stock_helper',
                path='src/orders/auto_expire_helper.py',
                symbol='release_reserved_stock',
                role='helper',
                calls=['write_expire_audit'],
                summary='回补预占库存名额',
                sourceRefs=['src-orphan-obs'],
            ),
            dict(
                id='audit_helper',
                path='src/orders/auto_expire_audit.py',
                symbol='write_expire_audit',
                role='persistence-io',
                calls=[],
                summary='记录自动关单审计日志',
                sourceRefs=['src-orphan-obs'],
                writesState=True,
            ),
            dict(
                id='expire_cron',
                path='src/orders/auto_expire_cron.py',
                symbol='run_nightly_expire_job',
                role='scheduler',
                calls=['handle_expire_sweep'],
                summary='每 15 分钟定时巡检超时订单',
                sourceRefs=['src-orphan-obs'],
            ),
        ]
        clusters = cluster_orphan_units(units, modules=b['modules'])
        self.assertEqual(1, len(clusters))
        cluster = clusters[0]
        self.assertEqual('orders', cluster['moduleId'])
        self.assertEqual(
            {'expire_handler', 'stock_helper', 'audit_helper', 'expire_cron'},
            set(cluster['unitIds']),
        )
        self.assertEqual(['adopt', 'refine', 'cleanup-planned'], [o['key'] for o in cluster['options']])

        registered = register_orphan_clusters(b, clusters)
        self.assertEqual([], validate(registered))
        transition(b, registered)
        self.assertEqual(1, len(registered['questions']))
        q = registered['questions'][0]
        self.assertEqual('open', q['status'])
        self.assertEqual('owner', q['route'])
        self.assertIn('采纳为正式业务需求', q['question'])

        cov_before = module_orphan_coverage(registered, 'orders')
        self.assertEqual(1, cov_before['unresolvedCount'])

    def test_excess_orphan_chains_fold_within_per_module_cap_without_dropping_units(self):
        b = _base_record()
        units = [
            dict(
                id=f'orphan_fn_{idx}',
                path=f'src/orders/feature_{idx}/handler.py',
                symbol=f'run_feature_{idx}',
                role='entrypoint' if idx < 2 else 'helper',
                calls=[],
                summary=f'独立未挂靠分支 {idx}',
                sourceRefs=['src-orphan-obs'],
                chainKey=f'chain-{idx}',
            )
            for idx in range(5)
        ]
        clusters = cluster_orphan_units(units, modules=b['modules'], max_clusters_per_module=3)
        self.assertEqual(3, len(clusters))
        all_folded_units = {uid for c in clusters for uid in c['unitIds']}
        self.assertEqual({f'orphan_fn_{idx}' for idx in range(5)}, all_folded_units)
        self.assertTrue(any(c['foldedClusterCount'] >= 3 for c in clusters))

    def test_owner_resolution_precipitates_confirmed_requirement_or_cleanup_plan(self):
        b = _base_record()
        units = [
            dict(
                id='auto_cancel_entry',
                moduleId='orders',
                path='src/orders/auto_cancel.py',
                symbol='cancel_unpaid_orders',
                role='entrypoint',
                calls=['notify_cancel'],
                summary='超时 30 分钟未支付自动取消订单并释放库存',
                sourceRefs=['src-orphan-obs'],
                chainKey='auto-cancel',
                writesState=True,
            ),
            dict(
                id='notify_helper',
                moduleId='orders',
                path='src/orders/cancel_notify.py',
                symbol='notify_cancel',
                role='helper',
                calls=[],
                summary='发送自动取消通知',
                sourceRefs=['src-orphan-obs'],
                chainKey='auto-cancel',
            ),
            dict(
                id='v1_coupon_sync',
                moduleId='orders',
                path='src/orders/legacy_v1_sync.py',
                symbol='sync_v1_shadow_table',
                role='scheduler',
                calls=[],
                summary='双写旧版 v1 订单影子表',
                sourceRefs=['src-orphan-obs'],
                chainKey='legacy-v1',
                writesState=True,
            ),
        ]
        clusters = cluster_orphan_units(units, modules=b['modules'])
        self.assertEqual(2, len(clusters))
        by_unit = {uid: c['clusterId'] for c in clusters for uid in c['unitIds']}

        stage1 = register_orphan_clusters(b, clusters)
        stage2 = resolve_orphan_cluster(
            stage1,
            by_unit['auto_cancel_entry'],
            decision='refine',
            actor='合成负责人',
            statement='待支付订单满 30 分钟未付款自动关闭并回补预占库存。',
            entry_kind='rule',
            code_paths=['src/orders/auto_cancel.py', 'src/orders/cancel_notify.py'],
            synthetic=True,
        )
        stage3 = resolve_orphan_cluster(
            stage2,
            by_unit['v1_coupon_sync'],
            decision='cleanup-planned',
            actor='合成负责人',
            statement='旧版 v1 影子表双写已停用，下阶段清理下线。',
            code_paths=['src/orders/legacy_v1_sync.py'],
            synthetic=True,
        )
        self.assertEqual([], validate(stage3))
        transition(stage1, stage2)
        transition(stage2, stage3)

        cov = module_orphan_coverage(stage3, 'orders')
        self.assertEqual(0, cov['unresolvedCount'])
        self.assertEqual(1, len(cov['confirmedRequirementRefs']))
        self.assertEqual(1, len(cov['cleanupPlannedRefs']))
        self.assertEqual(1.0, cov['coverageRatio'])

        # 核验持久保存、加载与渲染，且历史残留清理条目仍如实保留代码观察证据
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            work_dir = root / 'work'
            s1 = save(root, work_dir, stage1, 0)
            stage3_to_save = dict(stage3, snapshotVersion=s1['snapshotVersion'])
            s2 = save(root, work_dir, stage3_to_save, s1['snapshotVersion'])
            render(root, work_dir)
            loaded = load(root, work_dir)
            self.assertEqual(s2, loaded)
            cleanup_entry = next(
                e for e in loaded['entries']
                if e['id'] == by_unit['v1_coupon_sync'] and e['version'] == 2
            )
            self.assertEqual('plan', cleanup_entry['kind'])
            self.assertEqual('confirmed', cleanup_entry['review']['status'])
            self.assertIsNotNone(cleanup_entry['implementation']['value'])

    def test_deferred_orphan_cluster_preserves_inferred_draft_for_downstream_handoff(self):
        b = _base_record()
        clusters = cluster_orphan_units([
            dict(
                id='mystery_rebate',
                moduleId='orders',
                path='src/orders/rebate_hook.py',
                symbol='apply_hidden_rebate',
                role='domain-core',
                calls=[],
                summary='特定渠道号自动扣减 5% 返利',
                sourceRefs=['src-orphan-obs'],
            )
        ], modules=b['modules'])
        cid = clusters[0]['clusterId']
        registered = register_orphan_clusters(b, clusters)
        deferred = resolve_orphan_cluster(
            registered,
            cid,
            decision='defer',
            actor='合成负责人',
            statement='渠道返利历史背景待核实，本轮暂缓敲定',
            synthetic=True,
        )
        self.assertEqual([], validate(deferred))
        transition(registered, deferred)

        q = next(item for item in deferred['questions'] if item['id'] == f'q-{cid}')
        self.assertEqual('deferred', q['status'])
        entry = next(item for item in deferred['entries'] if item['id'] == cid)
        self.assertEqual('proposed', entry['review']['status'])

        # 交接至模块 3 时，保持 inferred + proposed 草案，不伪造 confirmed，也不丢弃未决问题
        with tempfile.TemporaryDirectory() as tmp:
            work_path = Path(tmp).resolve() / 'work.json'
            saved_work = save(Path(tmp).resolve(), Path(tmp).resolve() / 'store', deferred, 0)
            work_path.write_text(
                (Path(tmp).resolve() / f"store/snapshots/snapshot-{saved_work['snapshotVersion']:08d}.json").read_text(encoding='utf-8'),
                encoding='utf-8',
            )
            model, _ = start_model_from_work(work_path, 'model-orphan-handoff')
            iid = model['inputs'][0]['id']
            claim = claim_from_entry(model, iid, f'{cid}@1', f'c-{cid}', kind='inferred')
            self.assertEqual('inferred', claim['kind'])
            self.assertEqual('proposed', claim['review']['status'])
            self.assertTrue(any(mq['origin']['questionId'] == f'q-{cid}' and mq['status'] == 'deferred' for mq in model['questions']))


if __name__ == '__main__':
    unittest.main()
