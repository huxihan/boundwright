"""构建单轨 3.0 Statechart 蓝图与受控变更施工契约包端到端样板；不伪造真实负责人或读者验收。

涵盖两套试金石案例：
1. 快照提交协议（snapshot-protocol）：含复合候选构建状态统一异常回滚门、cleanup-unknown 显式 GAP 缺口、FORBIDDEN 负向防呆与决策/IO 纠缠抽核处方；
2. 多模块社区业务（community）：含跨模块禁写边界 DRIFT、四类业务架构病灶标准设计模式处方、L0–L3 分挡拍板、受控变更施工契约包（L1+Sprout 放行与未对齐交接阻塞）及跨快照 blueprint_diff 正向演进核验。
"""
import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
from model_common import encode, digest  # noqa: E402
from expression_readiness import evaluate, request_for  # noqa: E402
from expression_package import generate  # noqa: E402
from expression_check import verify, blueprint_diff  # noqa: E402
from expression_store import save, load  # noqa: E402
from statechart_checker import build_ir  # noqa: E402
from governance_planner import decision_for  # noqa: E402
from change_scope import export as export_change_packet  # noqa: E402

EXAMPLES = ROOT / 'assets/understanding-model/contracts/examples'
CONFIG_PATH = ROOT / 'assets/document-expression/contracts/examples/blueprint-config.json'


def write_packet(directory, files):
    directory.mkdir(parents=True, exist_ok=False)
    for name, body in files.items():
        (directory / name).write_bytes(body)
    return json.loads(files['change-control-packet.json'])


def build_snapshot_demo(output, config):
    case_dir = output / 'snapshot-protocol'
    case_dir.mkdir(parents=True, exist_ok=False)
    model = json.loads((EXAMPLES / 'snapshot-protocol.json').read_text(encoding='utf-8'))
    before = digest(model)

    req = request_for(
        model, ['snapshot'],
        source='tests/document-expression/build_demo.py；合成协议作者自查',
        reason='核对复合构建阶段统一回滚、清理失败 GAP 与禁止复用孤立目录约束',
    )
    ready = evaluate(model, req)
    assert ready['status'] == 'eligible', ready['blockers']

    draft_ir = build_ir(model, module_ids=['snapshot'])
    decisions = [
        decision_for(draft_ir, 'snapshot', 'L2', '合成负责人（演示角色）', '保留 POSIX 持锁外壳，原位剥离写前版本比较纯函数接缝并挂载矩阵测试')
    ]
    files = generate(model, config, [ready], decisions)
    verify(files)
    manifest = save(case_dir, case_dir / 'blueprint', files, 0)
    loaded_files, _ = load(case_dir, case_dir / 'blueprint')
    assert loaded_files == files

    approved_ir = json.loads(files['statechart-ir.json'])
    packet = write_packet(
        case_dir / 'change-packet-publish-guard',
        export_change_packet(
            approved_ir,
            dict(
                id='chg-snapshot-busy-publish',
                moduleId='snapshot',
                summary='明确原子发布阶段收到并发提交时按 FORBIDDEN 拒绝，闭合矩阵盲区',
                stateMachineId='commit-protocol',
                newTransitions=[
                    dict(id='t-publish-busy-check', fromStateId='publishing', toStateId='publishing', eventId='concurrent-submit')
                ],
            ),
        ),
    )

    (case_dir / 'request.json').write_bytes(encode(req))
    (case_dir / 'readiness.json').write_bytes(encode([ready]))
    (case_dir / 'decisions.json').write_bytes(encode(decisions))
    assert before == digest(model)
    return dict(
        modelDigest=before,
        readiness=ready['status'],
        packageRevision=manifest['revision'],
        stateMachineSummary=approved_ir['stateMachines'][0]['summary'],
        governanceLevel=approved_ir['governance']['modules'][0]['decision']['level'],
        changePacketStatus=packet['status'],
    )


def build_community_demo(output, config):
    case_dir = output / 'community'
    case_dir.mkdir(parents=True, exist_ok=False)
    model = json.loads((EXAMPLES / 'community.json').read_text(encoding='utf-8'))
    before = digest(model)

    why = '饮食标签跨模块交接尚处于候选待确认（proposed），本次仅发布已对齐的帖子与会话蓝图，饮食模块保留 L0 待对齐状态'
    r_posts = evaluate(
        model,
        request_for(
            model, ['posts'],
            source='tests/document-expression/build_demo.py；合成业务作者自查',
            reason='核对帖子审核发布状态机、旧接口绕行 DRIFT 反例与跨模块禁写边界',
            excluded=[('diet-tag-handoff@1', why), ('c-diet-handoff-plan@1', why)],
        ),
    )
    r_im = evaluate(
        model,
        request_for(
            model, ['im'],
            source='tests/document-expression/build_demo.py；合成业务作者自查',
            reason='核对会话连接状态机、连接中断线 GAP 与散装标志/副作用钩子病灶',
        ),
    )
    r_diet = evaluate(model, request_for(model, ['diet']))
    assert r_posts['status'] == 'eligible', r_posts['blockers']
    assert r_im['status'] == 'eligible', r_im['blockers']
    assert r_diet['status'] == 'blocked'

    draft_ir = build_ir(model, module_ids=['posts', 'im'])
    decisions = [
        decision_for(draft_ir, 'posts', 'L2', '合成负责人（演示角色）', '核心内容发布模块：微创抽离状态模式纯核并封堵旧直发绕行'),
        decision_for(draft_ir, 'im', 'L1', '合成负责人（演示角色）', '零存量重构：冻结存量钩子棘轮，新需求一律以 Sprout 纯单元旁路生芽'),
        decision_for(draft_ir, 'diet', 'L0', '合成负责人（演示角色）', '跨模块交接未确认前显式暂缓 deferred，作为黑盒禁碰保护区'),
    ]
    community_cfg = dict(config, groups=[dict(label='内容与实时互动域', moduleIds=['posts', 'im'])])
    files = generate(model, community_cfg, [r_posts, r_im, r_diet], decisions)
    verify(files)
    manifest = save(case_dir, case_dir / 'blueprint', files, 0)
    loaded_files, _ = load(case_dir, case_dir / 'blueprint')
    assert loaded_files == files

    approved_ir = json.loads(files['statechart-ir.json'])

    ready_packet = write_packet(
        case_dir / 'change-packet-im-sprout',
        export_change_packet(
            approved_ir,
            dict(
                id='chg-im-idempotent-connect',
                moduleId='im',
                summary='连接中重复点击发起连接按幂等保持处理（L1 旁路 Sprout 生芽）',
                stateMachineId='connection-lifecycle',
                newTransitions=[
                    dict(id='i-connect-idempotent', fromStateId='connecting', toStateId='connecting', eventId='connect')
                ],
            ),
        ),
    )
    assert ready_packet['status'] == 'ready', ready_packet['blockers']
    assert ready_packet['sproutEntrance']['required'] is True

    blocked_packet = write_packet(
        case_dir / 'change-packet-blocked-handoff',
        export_change_packet(
            approved_ir,
            dict(
                id='chg-diet-handoff',
                moduleId='posts',
                summary='修改饮食标签跨模块写入交接协议',
                boundaryIds=['diet-tag-handoff'],
                changesHandoff=True,
            ),
        ),
    )
    assert blocked_packet['status'] == 'blocked'

    evolved_ir = copy.deepcopy(approved_ir)
    post_sm = next(s for s in evolved_ir['stateMachines'] if s['id'] == 'post-lifecycle')
    post_sm['transitions'] = [t for t in post_sm['transitions'] if t['id'] != 'p-legacy']
    for t in post_sm['transitions']:
        if t['id'] in ('p-schedule', 'p-fire'):
            t['diagnosticStatus'] = 'VERIFIED'
    post_sm['verification']['violations'] = []
    diff = blueprint_diff(draft_ir, evolved_ir)
    assert diff['hasRegression'] is False, diff['regressions']

    (case_dir / 'readiness.json').write_bytes(encode([r_posts, r_im, r_diet]))
    (case_dir / 'decisions.json').write_bytes(encode(decisions))
    (case_dir / 'evolution-diff.json').write_bytes(encode(diff))
    assert before == digest(model)
    return dict(
        modelDigest=before,
        readiness=dict(posts=r_posts['status'], im=r_im['status'], diet=r_diet['status']),
        packageRevision=manifest['revision'],
        governancePatterns=sorted({it['pattern'] for it in approved_ir['governance']['items']}),
        changePackets=dict(imSprout=ready_packet['status'], unalignedHandoff=blocked_packet['status']),
        evolutionDiff=diff['summary'],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='新的空输出目录')
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f'输出目录非空：{output}')
    output.mkdir(parents=True, exist_ok=True)

    config = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
    results = dict(
        contractVersion='3.0',
        snapshotProtocol=build_snapshot_demo(output, config),
        community=build_community_demo(output, config),
        verificationLayers=dict(
            mechanical='passed',
            miniTlc='passed',
            realOwner='not-run',
            independentAi='not-run',
            realReader='not-run',
        ),
    )
    (output / 'result.json').write_bytes(encode(results))
    print(json.dumps(dict(output=str(output), cases=['snapshot-protocol', 'community'], status='passed'), ensure_ascii=False))


if __name__ == '__main__':
    main()
