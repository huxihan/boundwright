"""通用表驱动众包匿名拓扑回归测试运行器（test_crowdsourced_cases.py）。

自动扫描 cases/（或环境变量 AEK_CROWDSOURCED_CASES_DIR 指定目录）下的所有 issue-*.json 夹具：
1. 执行 aek-repro-v1 白名单契约、纯匿名标识符正则与阶段 B 零私有特征复核；
2. 将匿名拓扑重建为标准 3.0 状态机切片，驱动 Mini-TLC（analyze_machine）完成复合状态解析、完备性矩阵与 BFS 反例搜索；
3. 驱动双轨渲染器（mermaid_statechart + layout_statechart）核验生成的几何包围盒无 NaN/Infinity 且同级节点零重叠；
4. 核验脱敏器拓扑单向重映射在匿名夹具上的规模幂等性。
"""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
FEEDBACK_SCRIPTS = ROOT / 'assets/issue-feedback/scripts'
MODEL_SCRIPTS = ROOT / 'assets/understanding-model/scripts'
EXPR_SCRIPTS = ROOT / 'assets/document-expression/scripts'
for sdir in (FEEDBACK_SCRIPTS, MODEL_SCRIPTS, EXPR_SCRIPTS):
    if str(sdir) not in sys.path:
        sys.path.insert(0, str(sdir))

from expression_visuals import layout_statechart, mermaid_statechart  # noqa: E402
from fault_classifier import detect_layout_collisions  # noqa: E402
from feedback_scrubber import remap_topology_slice  # noqa: E402
from ingest_regression import validate_and_sanitize_repro_for_ingest  # noqa: E402
from statechart_checker import analyze_machine  # noqa: E402
from understanding_model_api import state, state_machine, transition  # noqa: E402
from validate_feedback import loads_strict_json  # noqa: E402

DEFAULT_CASES_DIR = Path(__file__).resolve().parent / 'cases'


def _synthetic_claims_and_ownership() -> tuple[dict, dict]:
    claims = {
        'c-verified@1': {
            'id': 'c-verified',
            'version': 1,
            'kind': 'observed',
            'statement': 'anon-verified',
            'sourceRefs': [],
            'implementation': {'value': 'observed', 'sourceRefs': []},
            'review': {'status': 'confirmed'},
        },
        'c-plan@1': {
            'id': 'c-plan',
            'version': 1,
            'kind': 'design-intent',
            'statement': 'anon-plan',
            'sourceRefs': [],
            'implementation': {'value': None, 'sourceRefs': []},
            'review': {'status': 'confirmed'},
        },
        'c-gap@1': {
            'id': 'c-gap',
            'version': 1,
            'kind': 'observed',
            'statement': 'anon-gap',
            'sourceRefs': [],
            'implementation': {'value': 'observed', 'sourceRefs': []},
            'review': {'status': 'unreviewed'},
        },
    }
    ownership = {'owned': [], 'sharedInfra': [], 'entangledDrift': []}
    return claims, ownership


def replay_anonymous_repro_case(bundle: dict) -> dict:
    """对单个众包 aek-repro-v1 夹具执行防投毒复验、Mini-TLC 引擎重放与布局无碰撞检验。"""
    validate_and_sanitize_repro_for_ingest(bundle)
    claims, ownership = _synthetic_claims_and_ownership()

    replayed_machines = 0
    for idx, anon_sm in enumerate(bundle['topology']['stateMachines'], start=1):
        sm_states = []
        for st in anon_sm['states']:
            raw_kind = 'terminal' if st['kind'] == 'final' else st['kind']
            sm_states.append(
                state(
                    st['id'],
                    st['id'],
                    raw_kind,
                    parent=st['parentStateId'],
                    claim_refs=[] if raw_kind == 'initial' else ['c-verified@1'],
                )
            )

        sm_events = [
            {'id': ev['id'], 'name': ev['id'], 'claimRefs': ['c-verified@1']}
            for ev in anon_sm['events']
        ]

        state_kind_by_id = {st['id']: st['kind'] for st in anon_sm['states']}
        sm_transitions = []
        for t_idx, tr in enumerate(anon_sm['transitions'], start=1):
            is_initial = state_kind_by_id.get(tr['fromStateId']) == 'initial'
            diag = tr['diagnosticStatus']
            if is_initial:
                crefs = []
            elif diag == 'GAP':
                crefs = ['c-gap@1']
            elif diag == 'PLAN' or diag is None:
                crefs = ['c-plan@1']
            else:
                crefs = ['c-verified@1']

            tr_obj = transition(
                f'T{t_idx}',
                tr['fromStateId'],
                tr['toStateId'],
                tr['eventId'],
                crefs,
                kind=tr['kind'],
                guard_refs=[f"{gid}@1" for gid in tr['guardIds']],
            )
            if diag == 'DRIFT':
                tr_obj['conformance'] = {'status': 'drift', 'reason': 'anon-drift'}
            sm_transitions.append(tr_obj)

        sm_invariants = [
            {
                'id': inv['id'],
                'kind': inv['kind'],
                'targetStateId': inv['targetStateId'],
                'requiredGuardRefs': [f"{gid}@1" for gid in inv['requiredGuardIds']],
                'claimRefs': ['c-verified@1'],
            }
            for inv in anon_sm['invariants']
        ]

        raw_machine = state_machine(
            f'SM{idx}',
            anon_sm['kind'],
            f'SM{idx}',
            anon_sm['moduleIds'],
            ['c-verified@1'],
            states=sm_states,
            events=sm_events,
            transitions=sm_transitions,
            not_applicable=[],
            invariants=sm_invariants,
        )

        analyzed = analyze_machine(raw_machine, claims, ownership)
        mmd_bytes = mermaid_statechart(analyzed)
        assert mmd_bytes.startswith(b'stateDiagram-v2'), 'Mermaid 状态图输出头部异常'

        layout = layout_statechart(analyzed)
        check_boxes = [
            {
                'id': b['id'],
                'parentId': b.get('parentStateId'),
                'x': b['x'],
                'y': b['y'],
                'width': b['w'],
                'height': b['h'],
            }
            for b in layout['boxes'].values()
            if b.get('kind') != 'region'
        ]
        collisions = detect_layout_collisions(check_boxes)
        if collisions:
            raise AssertionError(f'众包拓扑重放检出节点几何碰撞或非有限坐标: {collisions}')
        replayed_machines += 1

    remapped, _ = remap_topology_slice(bundle['topology'])
    if remapped['metrics'] != bundle['topology']['metrics']:
        raise AssertionError(
            f"匿名拓扑二次重映射规模指标不一致: {remapped['metrics']} != {bundle['topology']['metrics']}"
        )

    return {'replayedMachines': replayed_machines, 'fingerprint': bundle['fingerprint']}


class CrowdsourcedRegressionTests(unittest.TestCase):
    def test_all_ingested_crowdsourced_cases_replay_cleanly(self):
        override_dir = os.environ.get('AEK_CROWDSOURCED_CASES_DIR')
        cases_dir = Path(override_dir).resolve() if override_dir else DEFAULT_CASES_DIR
        self.assertTrue(cases_dir.is_dir(), f'众包回归目录不存在: {cases_dir}')

        case_files = sorted(cases_dir.glob('issue-*.json'))
        self.assertGreaterEqual(len(case_files), 1, f'众包回归目录中无测试夹具: {cases_dir}')

        for case_path in case_files:
            with self.subTest(case=case_path.name):
                bundle = loads_strict_json(case_path.read_text(encoding='utf-8'))
                result = replay_anonymous_repro_case(bundle)
                self.assertTrue(result['fingerprint'].startswith('aek-fault:'))


if __name__ == '__main__':
    unittest.main()
