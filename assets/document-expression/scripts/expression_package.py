"""同源生成三层渐进缩放 Statechart 蓝图交付包（L0–L2 Git 文本轨 + 单文件离线 inspector.html）。

只消费单轨标准模型与 eligible 范围；缺事实保持显式 GAP 或退回上游，不在文案或图表中补造。
"""
import argparse
import html
import json
import posixpath
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'understanding-model/scripts'))
from understanding_model_api import (ModelError, current, digest, encode, filename, index, ref,  # noqa: E402
                                     require_contract)
from expression_readiness import check_config, verify_readiness, binding  # noqa: E402
from statechart_checker import build_ir  # noqa: E402
from expression_visuals import (mermaid_boundary, svg_boundary, mermaid_statechart, svg_statechart,  # noqa: E402
                                inspector_html)


def esc(value):
    return html.escape(str(value)).replace('|', '&#124;').replace('\n', '<br>')


def slug(value):
    return value if re.fullmatch(r'[A-Za-z0-9_-]+', str(value)) else filename(str(value))


def rel_link(origin, destination):
    return posixpath.relpath(destination, posixpath.dirname(origin) or '.')


def source_anchor(claim_ref):
    return 'source-' + filename(claim_ref)


def edge_anchor(sm_id, tid):
    return f'edge-{slug(sm_id)}-{slug(tid)}'


def gov_anchor(item_id):
    return 'gov-' + filename(item_id)


RATIONALE_LABELS = {
    'confirmed': '已确认',
    'inferred': '推测脉络 · 待确认',
    'conflict': '文档与代码冲突 · 待确认',
    'pending': '待确认',
    'missing': '缺失',
}


def rationale_cell(layer):
    """文本轨单元格：一句陈述 + 文字状态标签，使不执行脚本时也能读到同样的状态。"""
    label = RATIONALE_LABELS[layer['status']]
    if layer['status'] == 'missing':
        return f"〔{label}〕{esc(layer['missingReason'])}"
    if layer['status'] == 'conflict' and layer['conflict']:
        c = layer['conflict']
        return f"〔{label}〕文档：{esc(c['doc'])}；代码：{esc(c['code'])}"
    return f"〔{label}〕{esc(layer['statement'])}"


def rationale_section(rationale, module_paths):
    """index.md「设计脉络导读」章节：内容只来自模型投影，配置不提供任何陈述。"""
    s = rationale['summary']
    lines = ['## 设计脉络导读（需求 → 方案 → 设计 → 实现）', '']
    if s['pendingCount']:
        lines += [f"> {s['pendingCount']} 处设计脉络待确认"
                  + (f"（含 {s['conflictCount']} 处文档与代码冲突）" if s['conflictCount'] else '')
                  + '；可在把关台交由 AI 集中对齐，或执行 `/bw clarify`。', '']
    p = rationale['project']
    lines += [f"- **核心问题：** {rationale_cell(p['problem'])}",
              f"- **整体方案：** {rationale_cell(p['approach'])}",
              f"- **关键设计：** {rationale_cell(p['design'])}", '']
    if p['stages']:
        names = {m['moduleId']: m['moduleName'] for m in rationale['modules']}
        lines += ['### 主干阶段', '']
        for i, stage in enumerate(p['stages'], 1):
            mods = '、'.join(esc(names.get(mid, mid)) for mid in stage['moduleIds'])
            summary = f"：{esc(stage['summary'])}" if stage['summary'] else ''
            lines.append(f"{i}. **{esc(stage['name'])}**{summary}（涉及：{mods}）")
        lines.append('')
    lines += ['### 模块脉络', '',
              '| 模块 | 解决什么（需求） | 核心思路（方案） | 为什么这么设计（设计） | 实现与自查 |',
              '| --- | --- | --- | --- | --- |']
    for m in rationale['modules']:
        impl = m['implementation']
        checks = [f"承接代码单元 {impl['alignedCount']}/{impl['unitCount']}"]
        if impl['residues']:
            checks.append(f"{len(impl['residues'])} 处旧方案残留待清理")
        if impl['staleDocs']:
            checks.append(f"{len(impl['staleDocs'])} 份过期文档")
        if impl['designDrift']:
            checks.append(f"{len(impl['designDrift'])} 处偏离已确认设计")
        name = f"[{esc(m['moduleName'])}]({module_paths[m['moduleId']]})" if m['moduleId'] in module_paths else esc(m['moduleName'])
        lines.append(f"| {name} | {rationale_cell(m['requirement'])} | {rationale_cell(m['solution'])} | "
                     f"{rationale_cell(m['design'])} | {'；'.join(checks)} |")
    lines.append('')
    stale = list(p['staleDocs']) + [d for m in rationale['modules'] for d in m['implementation']['staleDocs']]
    residues = [(m['moduleName'], r) for m in rationale['modules'] for r in m['implementation']['residues']]
    if stale or residues:
        lines += ['### 过期文档与旧方案残留', '']
        for d in stale:
            where = '、'.join(f"`{esc(x)}`" for x in d['paths']) or '位置未记录'
            lines.append(f"- 过期文档 {where}：{esc(d['statement'])}" + (f"（{esc(d['reason'])}）" if d['reason'] else ''))
        for module_name, r in residues:
            where = '、'.join(f"`{esc(x)}`" for x in r['paths']) or esc(r['name'])
            lines.append(f"- 旧方案残留（{esc(module_name)}）：{where}，待清理工作包处理")
        lines += ['', '以上仅为定性结果；业务仓库文件未被改动，删改须经清理工作包。', '']
    return lines


def external_boundaries_section(ext_boundaries, module_paths, ir_modules):
    """index.md 可选跨仓外部契约边界表（仅在提供 peers 输入时输出，保持既有单仓包逐字节零变化）。"""
    lines = [
        '## L0 跨仓外部契约边界（Multi-Repo External Contracts）',
        '',
        '| 方向 | 本仓模块 | 契约 / 链接标识 | 对端目标 | 类型与状态 | 说明 |',
        '| --- | --- | --- | --- | --- | --- |',
    ]
    if not ext_boundaries:
        lines.append('| `—` | `—` | `—` | 无外部跨仓绑定 | `NONE` | 已提供 peers 配置但尚未登记跨仓条目 |')
        lines.append('')
        return lines
    for item in ext_boundaries:
        mid = item['localModuleId']
        m_name = ir_modules[mid]['name'] if mid in ir_modules else mid
        mod_cell = f"[{esc(m_name)} (`{esc(mid)}`)]({module_paths[mid]})" if mid in module_paths else f"`{esc(mid)}`"
        direction_label = '对外公开（publishes）' if item['direction'] == 'publishes' else '跨仓消费（consumes）'
        pref = item.get('peerRef')
        if isinstance(pref, dict):
            target = f"`{esc(pref['repo'])}:{esc(pref['moduleId'])}" + (
                f"#{esc(pref['contractId'])}`" if pref.get('contractId') else '`'
            )
        else:
            target = '（供关联下游仓引用）'
        id_cell = f"`{esc(item.get('contractId') or item['id'])}`"
        paths_note = '、'.join(f"`{esc(p)}`" for p in item.get('paths') or ())
        desc = esc(item['title']) + (f' · 入口：{paths_note}' if paths_note else '')
        lines.append(
            f"| {direction_label} | {mod_cell} | {id_cell} | {target} | "
            f"`{esc(item['kind'])}` · `{esc(item['status'])}` | {desc} |"
        )
    lines.append('')
    return lines


def generate(model, config, readiness, decisions=(), *, peers=None):
    require_contract(model)
    errors = check_config(config, model)
    if errors:
        raise ModelError('\n'.join(errors))
    if not isinstance(readiness, list) or not readiness:
        raise ModelError('readiness 必须为非空就绪记录数组')
    for ready in readiness:
        verify_readiness(model, ready)
    eligible = [r for r in readiness if r['status'] == 'eligible']
    if not eligible:
        raise ModelError('没有已就绪的表达范围')

    decisions = list(decisions or ())
    ready_modules = {mid for item in eligible for mid in item['request']['moduleIds']}
    modules = [m for m in current(model['modules']) if m['status'] != 'retired']
    allowed = {r for item in eligible for r in item['includedRefs']} | {ref(m) for m in modules}
    objects = index(model)

    ir = build_ir(model, module_ids=sorted(ready_modules), decisions=decisions, groups=config['groups'], peers=peers)
    ir_modules = {m['id']: m for m in ir['modules']}
    ir_machines = {sm['id']: sm for sm in ir['stateMachines']}
    ir_gov_modules = {g['moduleId']: g for g in ir['governance']['modules']}

    files = {
        'model.json': encode(model),
        'config.json': encode(config),
        'readiness.json': encode(readiness),
        'decisions.json': encode(decisions),
        'statechart-ir.json': encode(ir),
    }
    delivery_seed = digest(model) + digest(config) + digest(readiness) + digest(decisions)
    if peers is not None:
        files['peers.json'] = encode(peers)
        delivery_seed += digest(peers)
    manifest = dict(
        contractVersion='1.0',
        deliveryId='delivery-' + filename(delivery_seed),
        model=binding(model),
        configId=config['id'],
        readinessIds=[r['id'] for r in readiness],
        statechartIr=dict(path='statechart-ir.json', digest=digest(files['statechart-ir.json'])),
        inspector=dict(path='inspector.html', digest=''),
        pages=[],
        diagrams=[],
        assets=[],
        checks={k: dict(status='not-run', source='', reason='尚未执行该层检查')
                for k in ('mechanical', 'rendering', 'semantic', 'reader')},
    )
    if peers is not None:
        manifest['peers'] = dict(path='peers.json', digest=digest(files['peers.json']))

    module_paths = {m['id']: f'modules/{slug(m["id"])}/blueprint.md' for m in modules}
    cross_relations = [
        r for r in current(model['relations'])
        if ref(r) in allowed and (len(set(r['moduleIds'])) >= 2 or r['kind'] in ('handoff', 'writes', 'reads', 'calls', 'owns-data'))
    ]
    relation_paths = {r['id']: f'relations/{slug(r["id"])}.md' for r in cross_relations}

    def add_page(path, layer, title, mids, refs_list, body, anchors=None):
        valid_refs = sorted({r for r in refs_list if r in allowed})
        files[path] = f'# {esc(title)}\n\n{body.rstrip()}\n'.encode('utf-8')
        manifest['pages'].append(dict(
            id='page-' + filename(path), path=path, layer=layer, title=title,
            moduleIds=list(mids), modelRefs=valid_refs, anchors=anchors or []
        ))

    def register_diagram(did, kind, mids, mmd_path, svg_path, fallback, refs_list):
        valid_refs = sorted({r for r in refs_list if r in allowed})
        manifest['diagrams'].append(dict(
            id=did, kind=kind, moduleIds=list(mids), sourcePath=mmd_path,
            imagePath=svg_path, fallbackPath=fallback, modelRefs=valid_refs
        ))
        manifest['assets'].append(dict(
            path=mmd_path, digest=digest(files[mmd_path]), mediaType='text/plain', fallbackPath=fallback
        ))
        manifest['assets'].append(dict(
            path=svg_path, digest=digest(files[svg_path]), mediaType='image/svg+xml', fallbackPath=fallback
        ))

    # —— L0 边界契约图与 index.md ——
    b_mmd_path, b_svg_path = 'assets/boundary-map.mmd', 'assets/boundary-map.svg'
    files[b_mmd_path] = mermaid_boundary(ir)
    files[b_svg_path] = svg_boundary(ir)

    static_machine_svgs = {}
    for sm in ir['stateMachines']:
        static_machine_svgs[sm['id']] = svg_statechart(sm)

    l0_refs = [ref(m) for m in modules] + [ref(r) for r in cross_relations]
    l0 = [
        f"**项目目标：** {esc(model['project']['goal']['value'] or '目标未知')}",
        '',
        f"**蓝图范围：** {esc(model['scope'])} · **读者对象：** {esc(config['audience'])} · "
        f"**合成材料：** `{model['synthetic']}`（设计意图不等于已验证实现）",
        '',
        f"👉 **[打开单文件离线把关台 `inspector.html`](inspector.html)** · "
        f"[查看检验与治理中间表示 `statechart-ir.json`](statechart-ir.json) · "
        f"[断言、来源与限制 `sources.md`](sources.md)",
        '',
        '## L0 模块职责地盘与风险全景（Feature & Boundary Map）',
        '',
        f'![L0 模块职责与跨模块边界契约图]({b_svg_path})',
        '',
        f'[标准 Mermaid 边界图源]({b_mmd_path})',
        '',
        '| 模块 | 状态 | 职责地盘 | 禁写与职责边界 | 风险计数（DRIFT / GAP / 盲区 / 反例 / 病灶） | 治理挡位 |',
        '| --- | --- | --- | --- | --- | --- |',
    ]
    for m in modules:
        im = ir_modules[m['id']]
        rk = im['risk']
        mg = ir_gov_modules[m['id']]
        dec = mg['decision']
        gov_str = f"{dec['level'] or '草案'} ({dec['status']}，建议 {mg['recommendedLevel']})"
        status_str = '已就绪' if m['id'] in ready_modules else '理解完善中'
        risk_str = f"{rk['DRIFT']} / {rk['GAP']} / {rk['UNHANDLED_GAP']} / {rk['counterexamples']} / {rk['smells']}"
        l0.append(
            f"| [{esc(m['name'])} (`{esc(m['id'])}`)]({module_paths[m['id']]}) | {status_str} | "
            f"{esc(m['purpose'])} | {esc(m['boundary'])} | {risk_str} | {esc(gov_str)} |"
        )
    l0.append('')
    l0 += rationale_section(ir['understanding']['rationale'], module_paths)

    for grp in config['groups']:
        l0 += [f"### {esc(grp['label'])}（阅读分组，不改变业务模块边界）", '']
        for mid in grp['moduleIds']:
            if mid in module_paths:
                mod_name = ir_modules[mid]['name']
                l0.append(f"- [{esc(mod_name)}]({module_paths[mid]})")
        l0.append('')

    l0 += [
        '## L0 跨模块调用与数据读写禁令契约',
        '',
        '| 诊断 | 类型 | 起点 → 终点 | 对齐状态 | 说明与契约入口 |',
        '| --- | --- | --- | --- | --- |',
    ]
    if ir['boundaries']:
        for b in ir['boundaries']:
            detail = '；'.join(b['reasons'])
            if b['id'] in relation_paths:
                entry = f"{esc(detail)} · [查看独立关系契约]({relation_paths[b['id']]})"
            elif b['ref'] and b['ref'] not in allowed:
                entry = f"{esc(detail)}（尚未纳入已就绪范围，待模块 2/3 对齐）"
            else:
                paths_txt = '、'.join(f"`{esc(p)}`" for p in b.get('paths', ()))
                entry = esc(detail) + (f" · 定位：{paths_txt}" if paths_txt else '')
            l0.append(
                f"| `[{b['diagnosticStatus']}]` | `{esc(b['relationKind'])}` | "
                f"{esc(b['fromName'])} → {esc(b['toName'])} | {'已对齐' if b['aligned'] else '待校对'} | {entry} |"
            )
    else:
        l0.append('| `[VERIFIED]` | 无跨模块边 | 单模块独立范围 | 已对齐 | 当前范围无跨模块调用或共享写入 |')
    l0.append('')
    if peers is not None:
        l0 += external_boundaries_section(ir.get('externalBoundaries') or (), module_paths, ir_modules)

    add_page('index.md', 'L0', f"{config['title']} · {model['project']['name']}", [m['id'] for m in modules], l0_refs, '\n'.join(l0))
    register_diagram('boundary-map', 'boundary-map', [m['id'] for m in modules], b_mmd_path, b_svg_path, 'index.md', l0_refs)

    # —— L1 + L2 模块蓝图 modules/<id>/blueprint.md ——
    for m in modules:
        mid = m['id']
        path = module_paths[mid]
        im = ir_modules[mid]
        back_index = rel_link(path, 'index.md')
        back_inspector = rel_link(path, 'inspector.html')
        back_sources = rel_link(path, 'sources.md')

        header_lines = [
            f"[← 返回 L0 系统全景]({back_index}) · [在离线把关台 `inspector.html` 中检视]({back_inspector})",
            '',
            f"**模块职责：** {esc(m['purpose'])}",
            '',
            f"**禁写与职责边界：** {esc(m['boundary'])}",
            '',
        ]
        if mid not in ready_modules:
            body = '\n'.join(header_lines + [
                '> **理解完善中：** 本模块尚未通过范围就绪检查，未对齐的状态机、守卫规则与跨模块草案不作为正式蓝图契约展示；请回模块 2/3 完成校对后重新生成。',
            ])
            add_page(path, 'L1', f"{m['name']}（理解完善中）", [mid], [ref(m)], body)
            continue

        anchors = []
        page_refs = [ref(m)]
        lines = list(header_lines)

        # 代码归属三桶摘要
        own = im['ownership']
        lines += [
            '## 代码归属三桶（Code Ownership）',
            '',
            '- **`owned`（模块专属）：** ' + ('；'.join(f"`{u['id']}` ({', '.join(u['paths'])})" for u in own['owned']) or '无'),
            '- **`entangledDrift`（跨模块职责纠缠脏单元）：** ' + (
                '；'.join(f"`{u['id']}` ({', '.join(u['paths'])} — {esc(u['reason'])})" for u in own['entangledDrift']) or '无'
            ),
            '- **`sharedInfra` 反向依赖违规：** ' + (
                '；'.join(f"`{esc(d['path'])}`" for d in own['sharedInfraReverse']) or '无'
            ),
            '',
        ]

        machines = [ir_machines[sid] for sid in im['stateMachineIds'] if sid in ir_machines]
        for s_item in im['smells']:
            if s_item['ref'] in allowed:
                page_refs.append(s_item['ref'])

        # L1 置顶风险切片
        lines += ['## L1 置顶风险切片（Mini-TLC 模型秒验）', '']
        rk = im['risk']
        lines.append(
            f"- **模块风险汇总：** `DRIFT={rk['DRIFT']}` · `GAP={rk['GAP']}` · "
            f"`UNHANDLED_GAP={rk['UNHANDLED_GAP']}` · `最短反例={rk['counterexamples']}` · "
            f"`死锁={rk['deadlocks']}` · `不可达={rk['unreachable']}` · `架构病灶={rk['smells']}`"
        )
        for sm in machines:
            v = sm['verification']
            lines.append(f"- **状态机 `{esc(sm['name'])}`（`{esc(sm['id'])}`）：** {esc(v['statement'])}（已探索配置数：{v['explored']}）")
            for lim in v['limits']:
                lines.append(f"  - 受限说明：{esc(lim)}")
            for viol in v['violations']:
                steps_txt = ' → '.join(
                    f"`{st['fromStateId']}` --`{st['eventId'] or 'entry'}`({','.join(st['transitionIds'])})--> `{st['toStateId']}`"
                    for st in viol['shortestCounterexample']
                )
                last_tid = viol['transitionIds'][-1]
                lines.append(
                    f"  - 🚨 **最短不变量反例 `{esc(viol['invariantId'])}`**：违背必经守卫 `{esc(', '.join(viol['missingGuardRefs']))}` "
                    f"直达 `{esc(viol['targetStateId'])}`；路径：{steps_txt} · [定位问题迁移](#{edge_anchor(sm['id'], last_tid)})"
                )
            for dl in v['deadlocks']:
                lines.append(f"  - 🚨 **非终态死锁 `{esc(dl['stateId'])}`**：{esc(dl['reason'])}")
            for ur in v['unreachable']:
                lines.append(f"  - ⚠️ **不可达孤立状态**：`{esc(ur)}`")
            for nd in sm['nondeterminism']:
                lines.append(f"  - ⚠️ **非确定性迁移冲突** `({esc(nd['stateId'])}, {esc(nd['eventId'])})`：{esc(nd['reason'])}")
        if not machines:
            sm_cov = m['coverage']['stateMachines']
            lines.append(f"- **无状态机说明：** `stateMachines={sm_cov['status']}` — {esc(sm_cov['reason'])}（不虚构伪状态节点）")
        lines.append('')

        # L1 状态图主干 或 精简规则摘要
        if machines:
            lines += ['## L1 分层复合状态图（Statechart）', '']
            for sm in machines:
                page_refs.append(sm['ref'])
                sm_slug = slug(sm['id'])
                mmd_rel = f'{sm_slug}.mmd'
                svg_rel = f'{sm_slug}.svg'
                mmd_full = f'modules/{slug(mid)}/{mmd_rel}'
                svg_full = f'modules/{slug(mid)}/{svg_rel}'
                files[mmd_full] = mermaid_statechart(sm)
                files[svg_full] = static_machine_svgs[sm['id']]

                sm_refs = [sm['ref']] + [
                    c_item['ref'] for tr in sm['transitions'] for c_item in tr['claims'] if c_item['ref'] in allowed
                ] + [g['ref'] for tr in sm['transitions'] for g in tr['guards'] if g['ref'] in allowed]
                page_refs.extend(sm_refs)
                register_diagram(
                    f'statechart-{slug(mid)}-{sm_slug}', 'statechart', [mid],
                    mmd_full, svg_full, path, sm_refs
                )

                lines += [
                    f"### {esc(sm['name'])}（`{esc(sm['id'])}` · `{esc(sm['kind'])}`）",
                    '',
                    f"![{esc(sm['name'])}]({svg_rel})",
                    '',
                    f"[标准 Mermaid `stateDiagram-v2` 可编辑图源]({mmd_rel}) · [在离线把关台中交互检视]({back_inspector})",
                    '',
                ]
        else:
            lines += ['## L1 边界与精简规则卡（无状态机模块）', '']
            mod_elements = [o for o in current(model['elements']) if mid in o['moduleIds'] and ref(o) in allowed]
            for el_obj in mod_elements:
                page_refs.append(ref(el_obj))
                lines.append(f"- **{esc(el_obj['name'])}**（`{esc(el_obj['kind'])}` · `{ref(el_obj)}`）：断言 `{', '.join(el_obj['claimRefs'])}`")
            lines.append('')

        # L2 完备性矩阵与迁移契约卡
        for sm in machines:
            state_names = {s['id']: s['name'] for s in sm['states']}
            event_names = {e['id']: e['name'] for e in sm['events']}
            lines += [
                f"## L2 State x Event 完备性矩阵：{esc(sm['name'])}",
                '',
                '| 原子状态 \\ 事件 | ' + ' | '.join(f"{esc(e['name'])} (`{esc(e['id'])}`)" for e in sm['events']) + ' |',
                '| --- | ' + ' | '.join('---' for _ in sm['events']) + ' |',
            ]
            for row in sm['matrix']:
                cells_md = [f"**{esc(state_names.get(row['stateId'], row['stateId']))}** (`{esc(row['stateId'])}`)"]
                for cell in row['cells']:
                    inh = f"（继承自 `{esc(cell['inheritedFrom'])}`）" if cell.get('inheritedFrom') else ''
                    if cell['result'] == 'TRANSITION':
                        diag = '/'.join(filter(None, cell['diagnostics'])) or 'PLAN'
                        targets = '、'.join(state_names.get(t, t) for t in cell['targets'])
                        first_tid = cell['transitionIds'][0]
                        cells_md.append(f"[`[{diag}]` → {esc(targets)}](#{edge_anchor(sm['id'], first_tid)}){inh}")
                    elif cell['result'] == 'FORBIDDEN':
                        first_tid = cell['transitionIds'][0]
                        cells_md.append(f"[⊘ `[FORBIDDEN]`](#{edge_anchor(sm['id'], first_tid)}){inh}")
                    elif cell['result'] == 'NOT_APPLICABLE':
                        cells_md.append(f"— `NOT_APPLICABLE`{inh}")
                    else:
                        cells_md.append('**？ `UNHANDLED_GAP`**')
                lines.append('| ' + ' | '.join(cells_md) + ' |')
            lines.append('')

            lines += [f"## L2 迁移契约明细卡：{esc(sm['name'])}", '']
            for tr in sm['transitions']:
                if tr['entry']:
                    continue
                anc = edge_anchor(sm['id'], tr['id'])
                tr_refs = [sm['ref']] + [x['ref'] for x in tr['claims'] if x['ref'] in allowed] + [
                    g['ref'] for g in tr['guards'] if g['ref'] in allowed
                ]
                page_refs.extend(tr_refs)
                anchors.append(dict(id=anc, modelRefs=sorted(set(tr_refs))))
                badge = '[FORBIDDEN]' if tr['kind'] == 'forbidden' else f"[{tr['diagnosticStatus']}]"
                ev_txt = f"{event_names.get(tr['eventId'], tr['eventId'])} (`{tr['eventId']}`)"
                dst_txt = '禁止跃迁 (`null`)' if tr['kind'] == 'forbidden' else (
                    f"`GAP` 显式缺口伪节点 (`{tr['target']}`)" if tr['toStateId'] is None else
                    f"{state_names.get(tr['toStateId'], tr['toStateId'])} (`{tr['toStateId']}`)"
                )
                lines += [
                    f'<a id="{anc}"></a>',
                    '',
                    f"### `{badge}` `{esc(tr['id'])}`：{esc(state_names.get(tr['fromStateId'], tr['fromStateId']))} (`{esc(tr['fromStateId'])}`) → {esc(dst_txt)}",
                    '',
                    f"- **触发事件：** {esc(ev_txt)}",
                    f"- **诊断依据：** {esc('；'.join(tr['reasons']) or '显式禁止跃迁')}",
                ]
                if tr['inheritedScope']:
                    lines.append(f"- **复合状态统一逃生覆盖子状态：** `{', '.join(tr['inheritedScope'])}`")
                if tr['guards']:
                    lines.append('- **守卫规则：** ' + '；'.join(f"`{esc(g['ref'])}` {esc(g['text'])}" for g in tr['guards']))
                else:
                    lines.append('- **守卫规则：** 无前置守卫引用')
                if tr['claims']:
                    claim_links = '；'.join(
                        f"[{esc(c_it['ref'])}]({back_sources}#{source_anchor(c_it['ref'])})（{esc(c_it['statement'])}）"
                        if c_it['ref'] in allowed else f"`{esc(c_it['ref'])}`（{esc(c_it['statement'])}）"
                        for c_it in tr['claims']
                    )
                    lines.append(f"- **支撑断言与来源：** {claim_links}")
                if tr['codeUnits']:
                    lines.append('- **代码归属定位：** ' + '；'.join(
                        f"`{u['id']}` [`{u['bucket']}`: {', '.join(u['paths'])}]" for u in tr['codeUnits']
                    ))
                if tr['gaps'] or tr['questions']:
                    gap_txt = '；'.join(f"`{g['path']}` [{g['status']}] {esc(g['reason'])}" for g in tr['gaps'])
                    q_txt = '、'.join(f"`{q}`" for q in tr['questions'])
                    lines.append(f"- **未决缺口 / 关联问题：** {gap_txt or '无'} {('· 问题 ' + q_txt) if q_txt else ''}".strip())
                lines.append('')

        # L2 可控治理建议卡
        mg = ir_gov_modules[mid]
        gov_items = [it for it in ir['governance']['items'] if mid in it['targetScope']['moduleIds']]
        lines += [
            '## L2 设计模式可控治理处方与 L0–L3 硬化梯度',
            '',
            f"- **负责人决策状态：** `{mg['decision']['status']}` · **当前获批挡位：** `{mg['decision']['level'] or '未拍板'}` · "
            f"**系统建议挡位：** `{mg['recommendedLevel']}` · **模块治理绑定摘要：** `{mg['bindingDigest']}`",
            f"- **决策说明：** {esc(mg['decision']['reason'])}",
            '',
        ]
        if gov_items:
            for item in gov_items:
                g_anc = gov_anchor(item['id'])
                anchors.append(dict(id=g_anc, modelRefs=[ref(m)]))
                lines += [
                    f'<a id="{g_anc}"></a>',
                    '',
                    f"### 处方 `{esc(item['id'])}`：{esc(item['patternName'])}（`{esc(item['pattern'])}`）",
                    '',
                    f"- **问题与病灶源：** `{esc(item['source']['kind'])}` / `{esc(item['source']['ref'])}` — {esc(item['problem'])}",
                    f"- **本仓证据引用：** {', '.join(f'`{e}`' for e in item['evidenceRefs'])}",
                    f"- **精确受控作用域：** 模块 `{', '.join(item['targetScope']['moduleIds'])}` · 路径 {', '.join(f'`{p}`' for p in item['targetScope']['paths'])}",
                    f"- **标准设计模式铺装路（Paved Road）：** {esc(item['pavedRoad'])}",
                    f"- **存量豁免棘轮（Ratchet）：** 指标 `{item['ratchetPolicy']['metric']}` 冻结基线 `{item['ratchetPolicy']['baseline']}`（`{item['ratchetPolicy']['rule']}`：{esc(item['ratchetPolicy']['exemption'])}）",
                    '',
                    '| 挡位 | 定位 | 可控改造动作与旁路生芽（Sprout）约束 | 门禁要求 |',
                    '| --- | --- | --- | --- |',
                    f"| `L0` | {esc(item['levels']['L0']['label'])} | {esc(item['levels']['L0']['action'])} | 无强制门禁（`deferred`） |",
                    f"| `L1` | {esc(item['levels']['L1']['label'])} | {esc(item['levels']['L1']['action'])}；**Sprout：** {esc(item['levels']['L1']['sprout']['rule'])}（禁内联：`{', '.join(item['levels']['L1']['sprout']['forbidInlineInto']) or '无'}`） | `{', '.join(item['levels']['L1']['gates'])}` |",
                    f"| `L2` | {esc(item['levels']['L2']['label'])} | {esc(item['levels']['L2']['action'])} | `{', '.join(item['levels']['L2']['gates'])}` |",
                    f"| `L3` | {esc(item['levels']['L3']['label'])} | {esc(item['levels']['L3']['action'])} | `{', '.join(item['levels']['L3']['gates'])}` |",
                    '',
                ]
        else:
            lines += ['当前模块无已识别架构病灶或 DRIFT 路径，无需额外生成模式处方。', '']

        # 模块内断言与来源速查（确保所有纳入就绪范围的模块断言均可追溯）
        mod_claims = [c_obj for c_obj in current(model['claims']) if mid in c_obj['moduleIds'] and ref(c_obj) in allowed]
        for c_obj in mod_claims:
            page_refs.append(ref(c_obj))
        mod_elements_all = [e_obj for e_obj in current(model['elements']) if mid in e_obj['moduleIds'] and ref(e_obj) in allowed]
        for e_obj in mod_elements_all:
            page_refs.append(ref(e_obj))
        lines += ['## 关联跨模块契约与断言回查', '']
        mod_rels = [r for r in cross_relations if mid in r['moduleIds']]
        for r in mod_rels:
            page_refs.append(ref(r))
            lines.append(f"- 跨模块契约 `[{r['kind']}]`：[{esc(r['id'])}]({rel_link(path, relation_paths[r['id']])})")
        for c_obj in mod_claims:
            ckey = ref(c_obj)
            lines.append(f"- 断言 [`{ckey}`]({back_sources}#{source_anchor(ckey)}) `[{c_obj['kind']}/{c_obj['review']['status']}]`：{esc(c_obj['statement'])}")
        lines.append('')

        lines += ['## 范围限制与显式排除项', '']
        for ready in eligible:
            if mid in ready['request']['moduleIds']:
                for lim in ready['limitations']:
                    lines.append(f"- 限制：{esc(lim)}")
                for ex in ready['excluded']:
                    lines.append(f"- 显式排除：`{esc(ex['ref'])}` — {esc(ex['reason'])}")
        lines.append('')

        add_page(path, 'L1-L2', f"{m['name']} · Statechart 蓝图", [mid], page_refs, '\n'.join(lines), anchors)

    # —— 跨模块关系独立页 relations/<id>.md ——
    ir_bounds_by_id = {b['id']: b for b in ir['boundaries']}
    for r in cross_relations:
        rkey = ref(r)
        rpath = relation_paths[r['id']]
        b_info = ir_bounds_by_id.get(r['id'])
        diag_badge = b_info['diagnosticStatus'] if b_info else 'VERIFIED'
        back_idx = rel_link(rpath, 'index.md')
        back_src = rel_link(rpath, 'sources.md')
        r_refs = [rkey] + r['claimRefs'] + r['conditionRefs'] + r['resultRefs'] + r['triggerRefs'] + r['exceptionRefs']

        rlines = [
            f"[← 返回 L0 系统全景]({back_idx})",
            '',
            f"- **关系标识：** `{esc(rkey)}` · **类型：** `{esc(r['kind'])}` · **脚手架诊断：** `[{diag_badge}]`",
            f"- **边界合规性（Conformance）：** `{r['conformance']['status']}`" + (
                f" — {esc(r['conformance']['reason'])}" if r['conformance']['reason'] else '（符合已确认模块边界）'
            ),
            '',
            '## 参与模块与职责约束',
            '',
        ]
        if r['roles']:
            for role in r['roles']:
                m_obj = ir_modules.get(role['moduleId'])
                m_name = m_obj['name'] if m_obj else role['moduleId']
                m_link = rel_link(rpath, module_paths[role['moduleId']]) if role['moduleId'] in module_paths else '#'
                rlines.append(f"- [{esc(m_name)} (`{esc(role['moduleId'])}`)]({m_link})：{esc(role['role'])}")
        else:
            for mid in r['moduleIds']:
                m_obj = ir_modules.get(mid)
                m_name = m_obj['name'] if m_obj else mid
                rlines.append(f"- [{esc(m_name)} (`{esc(mid)}`)]({rel_link(rpath, module_paths[mid])})：参与边界约束 `{esc(r['fromRef'])} -> {esc(r['toRef'])}`")
        rlines.append('')

        for section_title, ref_list in [
            ('交接与读写约束说明', r['claimRefs']),
            ('触发与前置条件', r['conditionRefs'] + r['triggerRefs']),
            ('可见结果与禁止越界要求', r['resultRefs'] + r['conformance']['claimRefs']),
        ]:
            rlines += [f'## {section_title}', '']
            if ref_list:
                for cref in dict.fromkeys(ref_list):
                    if cref in objects and 'statement' in objects[cref]:
                        link_part = f"[`{cref}`]({back_src}#{source_anchor(cref)})" if cref in allowed else f"`{cref}`"
                        rlines.append(f"- {link_part}：{esc(objects[cref]['statement'])}")
            else:
                rlines.append('- 无单独附加条目（见上方约束说明）')
            rlines.append('')

        add_page(rpath, 'L0-L2', f"跨模块边界契约：{r['id']}", r['moduleIds'], r_refs, '\n'.join(rlines))

    # —— 来源、状态与限制回查页 sources.md ——
    s_lines = [
        '[← 返回 L0 系统全景](index.md) · [打开离线把关台 `inspector.html`](inspector.html)',
        '',
        '## 机器可读权威产物入口',
        '',
        '- [标准理解模型 `model.json`](model.json) · [状态图检验与治理中间表示 `statechart-ir.json`](statechart-ir.json) · '
        '[蓝图配置 `config.json`](config.json) · [范围就绪记录 `readiness.json`](readiness.json) · [治理拍板记录 `decisions.json`](decisions.json)',
        '',
        '## 已纳入范围断言与三维状态核查',
        '',
    ]
    s_anchors = []
    s_refs = []
    for claim in current(model['claims']):
        ckey = ref(claim)
        if ckey not in allowed:
            continue
        anc = source_anchor(ckey)
        s_anchors.append(dict(id=anc, modelRefs=[ckey]))
        s_refs.append(ckey)
        s_lines += [
            f'<a id="{anc}"></a>',
            '',
            f"### `{esc(ckey)}` `[{claim['kind']} / {claim['review']['status']} / {claim['validity']['status']}]`",
            '',
            esc(claim['statement']),
            '',
            '| 维度 | 记录值或未知原因 | 来源引用 |',
            '| --- | --- | --- |',
        ]
        for dim, label in [('implementation', '实现观察'), ('usage', '实际使用'), ('planning', '规划意图')]:
            val = claim[dim]
            txt = val['value'] if val['value'] is not None else f"未知：{val['reason']}"
            s_lines.append(f"| {label} | {esc(txt)} | `{', '.join(val['sourceRefs']) or '—'}` |")
        s_lines += [
            '',
            f"- **上游条目依据：** `{esc(json.dumps(claim['basis'], ensure_ascii=False))}` · **冻结：** `{', '.join(claim['freezeRefs']) or '无'}`",
            '',
        ]
    s_lines += ['## 模型与检验限制', '']
    for lim in list(model['limitations']) + list(ir['limitations']):
        s_lines.append(f"- {esc(lim)}")
    s_lines.append('\n机械校验与有界状态检验通过不证明自然语言业务含义正确；真实负责人与读者验收须分层记录。')
    add_page('sources.md', 'L2', '断言、来源与限制回查', [], s_refs, '\n'.join(s_lines), s_anchors)

    # —— 单文件离线把关台 inspector.html ——
    insp_bytes = inspector_html(ir, config, dict(boundary=files[b_svg_path], machines=static_machine_svgs))
    files['inspector.html'] = insp_bytes
    manifest['inspector']['digest'] = digest(insp_bytes)
    manifest['assets'].append(dict(
        path='inspector.html', digest=manifest['inspector']['digest'], mediaType='text/html', fallbackPath='index.md'
    ))

    files['manifest.json'] = encode(manifest)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True)
    parser.add_argument('--config', required=True)
    parser.add_argument('--readiness', required=True)
    parser.add_argument('--decisions')
    parser.add_argument('--peers', help='可选跨仓对端声明 peers.json 路径')
    parser.add_argument('--root', required=True)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--expected-revision', type=int, default=0)
    args = parser.parse_args()
    model = json.loads(Path(args.model).read_text())
    config = json.loads(Path(args.config).read_text())
    readiness = json.loads(Path(args.readiness).read_text())
    decisions = json.loads(Path(args.decisions).read_text()) if args.decisions else []
    peers = json.loads(Path(args.peers).read_text()) if args.peers else None
    files = generate(model, config, readiness, decisions, peers=peers)
    from expression_store import save
    result = save(args.root, args.directory, files, args.expected_revision)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
