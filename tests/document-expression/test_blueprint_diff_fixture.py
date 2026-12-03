"""前后端 `blueprintDiff` 契约防漂移：以真实 `blueprint_diff` 产出生成并校验前端入库样例。

样例文件 `ui/inspector/tests/fixtures/blueprint-diff.sample.json` 供前端单测按同一份契约渲染
「进展与回退摘要」；如需在契约变更后刷新样例，设置环境变量 `BW_UPDATE_FIXTURES=1` 重新运行本测试。
"""
import copy
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from expression_check import blueprint_diff  # noqa: E402
from statechart_checker import build_ir  # noqa: E402
from test_readiness import load_example  # noqa: E402

FIXTURE = ROOT / 'ui/inspector/tests/fixtures/blueprint-diff.sample.json'
IR_FIXTURE = ROOT / 'ui/inspector/tests/fixtures/community-ir.sample.json'


def build_sample_ir():
    """社区样例的真实 statechart-ir（含无状态机的纯规则模块），供前端表达层单测使用。"""
    m, _ = load_example('community')
    return build_ir(m)


def build_sample_diff():
    """社区样例：同时包含进展（规划兑现、偏差清除、盲区闭合）与回退（核实流转退化、新增卡死）。"""
    m, _ = load_example('community')
    old_ir = build_ir(m)
    new_ir = copy.deepcopy(old_ir)
    new_ir['model'] = dict(new_ir['model'], revision=new_ir['model']['revision'] + 1)

    post_sm = next(sm for sm in new_ir['stateMachines'] if sm['id'] == 'post-lifecycle')
    post_sm['transitions'] = [t for t in post_sm['transitions'] if t['id'] != 'p-legacy']
    for t in post_sm['transitions']:
        if t['id'] == 'p-schedule':
            t['diagnosticStatus'] = 'VERIFIED'
        elif t['id'] == 'p-approve':
            t['diagnosticStatus'] = 'DRIFT'
    for row in post_sm['matrix']:
        if row['stateId'] == 'reviewing':
            for cell in row['cells']:
                if cell['eventId'] == 'submit':
                    cell['result'] = 'FORBIDDEN'
    post_sm['verification']['violations'] = []
    post_sm['verification']['deadlocks'].append(dict(stateId='scheduled', reason='无出边'))
    # 设计脉络：posts 设计环新增文档与代码冲突（回退），im 新隔离一份过期文档（进展）
    rationale = new_ir['understanding']['rationale']
    posts = next(x for x in rationale['modules'] if x['moduleId'] == 'posts')
    posts['design'] = dict(posts['design'], status='conflict', statement='发布前必须经审核守卫',
                           conflict=dict(doc='管理员可直接发布', code='发布前必须经审核守卫', docPaths=['docs/publish.md'],
                                         codePaths=[]))
    im = next(x for x in rationale['modules'] if x['moduleId'] == 'im')
    im['implementation']['staleDocs'].append(dict(targetId='rationale-im-solution', statement='旧文档：轮询拉取消息',
                                                  paths=['docs/im.md'], reason='负责人判定过期'))
    return blueprint_diff(old_ir, new_ir)


def encode_fixture(data, indent=2):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=indent) + '\n'


def check_fixture(case, path, expected):
    if os.environ.get('BW_UPDATE_FIXTURES') == '1':
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(expected, encoding='utf-8')
    case.assertTrue(path.is_file(), f'缺少前端契约样例：{path}（以 BW_UPDATE_FIXTURES=1 运行本测试生成）')
    case.assertEqual(
        expected,
        path.read_text(encoding='utf-8'),
        f'前端样例 {path.name} 与后端真实产出不一致，请以 BW_UPDATE_FIXTURES=1 重新生成并同步前端类型',
    )


class BlueprintDiffFixtureTests(unittest.TestCase):
    def test_sample_has_both_progress_and_regressions(self):
        diff = build_sample_diff()
        self.assertEqual(
            {'diffVersion', 'previousModel', 'currentModel', 'hasRegression', 'progress', 'regressions', 'summary'},
            set(diff),
        )
        self.assertTrue(diff['progress'])
        self.assertTrue(diff['regressions'])
        self.assertTrue(diff['hasRegression'])
        self.assertEqual(len(diff['progress']), diff['summary']['progressCount'])
        self.assertEqual(len(diff['regressions']), diff['summary']['regressionCount'])
        for item in diff['progress'] + diff['regressions']:
            self.assertEqual({'kind', 'scope', 'ref', 'before', 'after', 'detail'}, set(item))

    def test_frontend_fixture_matches_real_blueprint_diff_output(self):
        check_fixture(self, FIXTURE, encode_fixture(build_sample_diff()))

    def test_frontend_ir_fixture_matches_real_statechart_ir(self):
        check_fixture(self, IR_FIXTURE, encode_fixture(build_sample_ir(), indent=1))


def rationale_snapshots():
    """设计脉络合成示例前后两版：负责人确认一条推测脉络，并判定方案冲突中的文档过期。"""
    import tempfile
    from model_work import start, receive, handoff_draft
    from understanding_model_api import digest
    path = ROOT / 'assets/system-understanding/contracts/examples/design-rationale.json'
    m, t = start(path, 'rationale-diff')
    m, t = handoff_draft(m, t, {}, digest(m))
    old_ir = build_ir(m)
    work = json.loads(path.read_text(encoding='utf-8'))
    work.update(snapshotVersion=2, previousVersion=1)
    entries = {e['id']: e for e in work['entries']}
    entries['orders-design']['review'] = dict(status='confirmed', sourceRefs=['owner-confirm'])
    entries['orders-solution-code']['review'] = dict(status='confirmed', sourceRefs=['owner-judge'])
    stale = dict(status='stale', reason='负责人判定 docs/sync.md 描述已被替换的轮询方案')
    next(s for s in work['sources'] if s['id'] == 'doc-sync')['validity'] = stale
    entries['orders-solution-doc']['validity'] = dict(stale)
    q = next(x for x in work['questions'] if x['id'] == 'q-orders-solution')
    q.update(status='resolved', statusReason='负责人判定以代码为准', resolutionSourceRefs=['owner-judge'],
             answer=dict(value='以回调幂等对账为准，文档过期', reason='', sourceRefs=['owner-judge'],
                         scope='订单支付结果同步方案', date=q['answer']['date']))
    with tempfile.TemporaryDirectory() as tmp:
        p2 = Path(tmp) / 'v2.json'
        p2.write_text(json.dumps(work, ensure_ascii=False), encoding='utf-8')
        m, t = receive(m, t, p2)
        m, t = handoff_draft(m, t, {}, digest(m))
    return old_ir, build_ir(m)


class RationaleDiffTests(unittest.TestCase):
    def test_alignment_counts_progress_without_regression(self):
        old_ir, new_ir = rationale_snapshots()
        diff = blueprint_diff(old_ir, new_ir)
        kinds = sorted(x['kind'] for x in diff['progress'] if x['scope'] == 'understanding')
        self.assertEqual(['doc-stale-isolated', 'rationale-confirmed'], kinds)
        self.assertFalse([x for x in diff['regressions'] if x['scope'] == 'understanding'])
        self.assertEqual(1, new_ir['understanding']['rationale']['summary']['staleDocCount'] -
                         old_ir['understanding']['rationale']['summary']['staleDocCount'])
        self.assertEqual(0, new_ir['understanding']['rationale']['summary']['pendingCount'])

    def test_drift_and_new_conflict_are_regressions(self):
        _, ir = rationale_snapshots()
        new_ir = copy.deepcopy(ir)
        orders = new_ir['understanding']['rationale']['modules'][0]
        orders['implementation']['designDrift'].append(dict(kind='relation', id='rel-bypass', reason='支付模块直写订单表'))
        orders['design'] = dict(orders['design'], status='conflict')
        diff = blueprint_diff(ir, new_ir)
        self.assertTrue(diff['hasRegression'])
        self.assertEqual(['rationale-conflict-added', 'rationale-design-drift'], sorted(x['kind'] for x in diff['regressions']))

    def test_old_snapshot_without_projection_is_not_compared(self):
        old_ir, new_ir = rationale_snapshots()
        del old_ir['understanding']['rationale']
        diff = blueprint_diff(old_ir, new_ir)
        self.assertFalse([x for x in diff['progress'] + diff['regressions'] if x['kind'].startswith(('rationale', 'doc-stale'))])


if __name__ == '__main__':
    unittest.main()
