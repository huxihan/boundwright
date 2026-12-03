"""双轨可视化渲染器：标准 Mermaid 图源、纯 Python 便携静态 SVG 与单文件离线交互把关台 inspector.html。

严格同源于 statechart-ir.json，不新增业务事实，运行时不依赖任何外部网络请求。
交互式 inspector.html 基于预编译的 React + @xyflow/react + ELKjs 单文件离线模板（templates/inspector-template.html）注入生成；
无脚本模式自动回退至内置静态复合 SVG 与完备性核对表。
"""
import html
import json
from pathlib import Path
import re
from collections import defaultdict, deque

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / 'templates/inspector-template.html'

STYLES = {
    'VERIFIED': dict(stroke='#0f766e', fill='#f0fdfa', text='#115e59', dash='', badge='', short='已核实', line='实线'),
    'PLAN': dict(stroke='#2563eb', fill='#eff6ff', text='#1e40af', dash='7,4', badge='规划 · ', short='待实现规划', line='虚线'),
    'DRIFT': dict(stroke='#dc2626', fill='#fef2f2', text='#991b1b', dash='', badge='偏差 · ', short='实现偏差', line='双线告警'),
    'GAP': dict(stroke='#d97706', fill='#fffbeb', text='#92400e', dash='3,4', badge='待查 · ', short='待查明', line='点线缺口'),
    'FORBIDDEN': dict(stroke='#7c3aed', fill='#f5f3ff', text='#5b21b6', dash='2,3', badge='禁止 · ', short='防呆拦截', line='禁令'),
}


def esc(value, quote=False):
    return html.escape(str(value), quote=quote)


def text_px(text, cjk_px=13.5, ascii_px=7.5):
    return int(sum(cjk_px if ord(ch) > 255 else ascii_px for ch in str(text or '')) + 0.99)


def m_id(prefix, raw):
    clean = re.sub(r'[^A-Za-z0-9_]', '_', raw)
    return f'{prefix}_{clean}'


def m_text(value):
    text = str(value).replace('"', "'").replace('\n', ' ')
    return re.sub(r'[;#{}]', ' ', text).strip()


def wrap_lines(text, width=16, max_lines=3):
    raw = str(text or '')
    if not raw:
        return ['']
    lines = [raw[i:i + width] for i in range(0, len(raw), width)]
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:-1] + '…'
    return lines


def draw_styled_path(d, status, marker_prefix='arrow'):
    st = STYLES.get(status, STYLES['VERIFIED'])
    dash = f' stroke-dasharray="{st["dash"]}"' if st['dash'] else ''
    marker = f'url(#{marker_prefix}-{status})'
    if status == 'DRIFT':
        return (
            f'<path d="{d}" fill="none" stroke="{st["stroke"]}" stroke-width="5" stroke-linecap="round"/>'
            f'<path d="{d}" fill="none" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round"/>'
            f'<path d="{d}" fill="none" stroke="{st["stroke"]}" stroke-width="1.2" marker-end="{marker}"/>'
        )
    return f'<path d="{d}" fill="none" stroke="{st["stroke"]}" stroke-width="2"{dash} marker-end="{marker}"/>'


def svg_defs(prefix='arrow'):
    parts = ['<defs>']
    for status, st in STYLES.items():
        parts.append(
            f'<marker id="{prefix}-{status}" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto">'
            f'<path d="M0,0.5 L8,4.5 L0,8.5 Z" fill="{st["stroke"]}"/></marker>'
        )
    parts.append('</defs>')
    return ''.join(parts)


def svg_legend(x, y):
    items = [
        ('VERIFIED', '已核实流转'),
        ('DRIFT', '实现偏差'),
        ('PLAN', '待实现规划'),
        ('GAP', '待查明去向'),
    ]
    out = [f'<g transform="translate({x},{y})" font-family="system-ui,-apple-system,sans-serif" font-size="11.5">']
    cx = 0
    for status, label in items:
        st = STYLES[status]
        out.append(f'<rect x="{cx}" y="0" width="146" height="24" rx="6" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="1"/>')
        line_y = 12
        d = f'M{cx + 10},{line_y} L{cx + 38},{line_y}'
        out.append(draw_styled_path(d, status))
        out.append(f'<text x="{cx + 46}" y="16" fill="{st["text"]}" font-weight="600">{esc(label)}</text>')
        cx += 156
    out.append('</g>')
    return ''.join(out)


def mermaid_boundary(ir):
    lines = ['flowchart LR']
    mod_ids = {}
    for mod in ir['modules']:
        nid = m_id('mod', mod['id'])
        mod_ids[mod['id']] = nid
        state_tag = '已就绪' if mod['ready'] else '理解完善中'
        risk = mod['risk']
        risk_tag = f"DRIFT:{risk['DRIFT']} GAP:{risk['GAP']}"
        lines.append(f'  {nid}["{m_text(mod["name"])} ({state_tag} | {risk_tag})"]')
    for b in ir['boundaries']:
        status = b['diagnosticStatus']
        prefix = f'[{status}]'
        if b['kind'] == 'relation':
            srcs = b['fromModuleIds'] or b['moduleIds'][:1]
            dsts = b['toModuleIds'] or b['moduleIds'][1:2] or srcs
            for s in srcs:
                for t in dsts:
                    if s in mod_ids and t in mod_ids:
                        arrow = '-.->' if status in ('PLAN', 'GAP') else ('==>' if status == 'DRIFT' else '-->')
                        lines.append(f'  {mod_ids[s]} {arrow}|"{prefix} {m_text(b["relationKind"])}"| {mod_ids[t]}')
        elif b['kind'] == 'entangled-drift':
            eid = m_id('ent', b['id'])
            lines.append(f'  {eid}[/"[DRIFT] 纠缠单元: {m_text(b["id"])}"\\]')
            for mid in b['moduleIds']:
                if mid in mod_ids:
                    lines.append(f'  {eid} ==>|"[DRIFT] 混杂职责"| {mod_ids[mid]}')
        elif b['kind'] == 'shared-infra-reverse':
            iid = m_id('infra', b['id'])
            lines.append(f'  {iid}[["[DRIFT] 底座反向依赖: {m_text(b["fromName"])}"]]')
            for mid in b['moduleIds']:
                if mid in mod_ids:
                    lines.append(f'  {iid} ==>|"[DRIFT] 反向依赖"| {mod_ids[mid]}')
    return ('\n'.join(lines) + '\n').encode('utf-8')


def svg_boundary(ir):
    modules = ir['modules']
    extra_nodes = [b for b in ir['boundaries'] if b['kind'] in ('entangled-drift', 'shared-infra-reverse')]
    cols = 2 if len(modules) > 1 else 1
    card_w, card_h = 310, 108
    gap_x, gap_y = 104, 62
    pad_x, top_y = 28, 64
    width = max(720, pad_x * 2 + cols * card_w + (cols - 1) * gap_x)
    mod_pos = {}
    for idx, mod in enumerate(modules):
        col = idx % cols
        row = idx // cols
        x = pad_x + col * (card_w + gap_x)
        y = top_y + row * (card_h + gap_y)
        mod_pos[mod['id']] = (x, y, card_w, card_h)
    mod_rows = (len(modules) + cols - 1) // cols if modules else 1
    extra_y = top_y + mod_rows * (card_h + gap_y)
    extra_pos = {}
    for idx, b in enumerate(extra_nodes):
        col = idx % cols
        row = idx // cols
        x = pad_x + col * (card_w + gap_x)
        y = extra_y + row * (82 + 36)
        extra_pos[b['id']] = (x, y, card_w, 78)
    extra_rows = (len(extra_nodes) + cols - 1) // cols if extra_nodes else 0
    rel_edges = [b for b in ir['boundaries'] if b['kind'] == 'relation']
    strip_h = max(0, len(rel_edges) * 28 + 20) if rel_edges else 0
    height = (extra_y + extra_rows * 114 if extra_rows else top_y + mod_rows * (card_h + gap_y)) + strip_h + 24

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" style="max-width:100%;height:auto;display:block" role="img">',
        f'<title>{esc(ir["project"]["name"])} · 系统模块全景图</title>',
        svg_defs('b-arrow'),
        f'<rect width="{width}" height="{height}" rx="12" fill="#f8fafc" stroke="#e2e8f0"/>',
        svg_legend(pad_x, 18),
    ]
    edge_idx = 0
    for b in ir['boundaries']:
        status = b['diagnosticStatus']
        if b['kind'] == 'relation':
            srcs = b['fromModuleIds'] or b['moduleIds'][:1]
            dsts = b['toModuleIds'] or b['moduleIds'][1:2] or srcs
            s_id, t_id = (srcs[0] if srcs else None), (dsts[0] if dsts else None)
            if s_id in mod_pos and t_id in mod_pos:
                sx, sy, sw, sh = mod_pos[s_id]
                tx, ty, tw, th = mod_pos[t_id]
                offset = (edge_idx % 3 - 1) * 18
                if sx == tx and sy == ty:
                    d = f'M{sx + sw},{sy + 34} C{sx + sw + 44},{sy + 14} {sx + sw + 44},{sy + 74} {sx + sw},{sy + 58}'
                    lx, ly = sx + sw + 12, sy + 48
                elif sx < tx:
                    y1, y2 = sy + sh // 2 + offset, ty + th // 2 + offset
                    mx = (sx + sw + tx) // 2
                    d = f'M{sx + sw},{y1} L{mx},{y1} L{mx},{y2} L{tx},{y2}'
                    lx, ly = mx, (y1 + y2) // 2 - 8
                elif sx > tx:
                    y1, y2 = sy + sh // 2 + offset, ty + th // 2 + offset
                    mx = (tx + tw + sx) // 2
                    d = f'M{sx},{y1} L{mx},{y1} L{mx},{y2} L{tx + tw},{y2}'
                    lx, ly = mx, (y1 + y2) // 2 - 8
                else:
                    x1 = sx + sw // 2 + offset
                    y1 = sy + sh if sy < ty else sy
                    y2 = ty if sy < ty else ty + th
                    d = f'M{x1},{y1} L{x1},{y2}'
                    lx, ly = x1, (y1 + y2) // 2
                out.append(draw_styled_path(d, status, 'b-arrow'))
                st = STYLES[status]
                label = f'{st["badge"]}{b["relationKind"]}'
                lw = max(72, text_px(label, 12, 7) + 18)
                out.append(f'<rect x="{lx - lw // 2}" y="{ly - 13}" width="{lw}" height="20" rx="10" fill="#ffffff" stroke="{st["stroke"]}" stroke-width="1"/>')
                out.append(f'<text x="{lx}" y="{ly + 1}" text-anchor="middle" font-family="system-ui,sans-serif" font-size="11" font-weight="600" fill="{st["text"]}">{esc(label)}</text>')
                edge_idx += 1
        elif b['id'] in extra_pos:
            ex, ey, ew, eh = extra_pos[b['id']]
            for mid in b['moduleIds']:
                if mid in mod_pos:
                    mx, my, mw, mh = mod_pos[mid]
                    d = f'M{ex + ew // 2},{ey} L{mx + mw // 2},{my + mh}'
                    out.append(draw_styled_path(d, 'DRIFT', 'b-arrow'))

    for mod in modules:
        x, y, w, h = mod_pos[mod['id']]
        risk = mod['risk']
        has_drift = risk['DRIFT'] > 0 or risk['counterexamples'] > 0
        border = '#dc2626' if has_drift else ('#0f766e' if mod['ready'] else '#94a3b8')
        bg = '#ffffff' if mod['ready'] else '#f8fafc'
        dash = '' if mod['ready'] else ' stroke-dasharray="5,4"'
        out.append(f'<g id="mod-{esc(mod["id"], True)}">')
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{bg}" stroke="{border}" stroke-width="1.8"{dash}/>')
        badge = '已核实' if mod['ready'] else '待深化保护边界'
        out.append(f'<text x="{x + 14}" y="{y + 25}" font-family="system-ui,sans-serif" font-size="14.5" font-weight="700" fill="#0f172a">{esc(mod["name"])}</text>')
        out.append(f'<text x="{x + w - 14}" y="{y + 24}" text-anchor="end" font-family="system-ui,sans-serif" font-size="11" font-weight="600" fill="{border}">{badge}</text>')
        for idx, line in enumerate(wrap_lines(mod['purpose'], 20, 2)):
            out.append(f'<text x="{x + 14}" y="{y + 47 + idx * 17}" font-family="system-ui,sans-serif" font-size="12" fill="#334155">{esc(line)}</text>')
        risk_line = f"偏差:{risk['DRIFT']} · 待查:{risk['GAP']} · 未定义:{risk['UNHANDLED_GAP']}"
        out.append(f'<text x="{x + 14}" y="{y + h - 12}" font-family="system-ui,sans-serif" font-size="11" fill="#64748b">{esc(risk_line)}</text>')
        out.append('</g>')

    for b in extra_nodes:
        x, y, w, h = extra_pos[b['id']]
        st = STYLES['DRIFT']
        kind_label = '跨模块职责混杂' if b['kind'] == 'entangled-drift' else '底座反向依赖'
        out.append(f'<g id="drift-{esc(b["id"], True)}">')
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="1.8"/>')
        out.append(f'<text x="{x + 12}" y="{y + 22}" font-family="system-ui,sans-serif" font-size="12" font-weight="700" fill="{st["text"]}">⚠ {kind_label}：{esc(b["fromName"])}</text>')
        for idx, line in enumerate(wrap_lines('；'.join(b['reasons']), 21, 2)):
            out.append(f'<text x="{x + 12}" y="{y + 42 + idx * 16}" font-family="system-ui,sans-serif" font-size="11" fill="#7f1d1d">{esc(line)}</text>')
        out.append('</g>')

    if rel_edges:
        sy = height - strip_h
        out.append(f'<text x="{pad_x}" y="{sy + 14}" font-family="system-ui,sans-serif" font-size="12" font-weight="700" fill="#334155">跨模块协作摘要：</text>')
        for i, b in enumerate(rel_edges):
            st = STYLES[b['diagnosticStatus']]
            summary = f'{st["short"]} · {b["fromName"]} → {b["toName"]}（{"边界已确认" if b["aligned"] else "待双方确认"}）'
            out.append(f'<text x="{pad_x + 12}" y="{sy + 34 + i * 22}" font-family="system-ui,sans-serif" font-size="11.5" fill="{st["text"]}">{esc(summary)}</text>')

    out.append('</svg>\n')
    return '\n'.join(out).encode('utf-8')


def mermaid_statechart(sm):
    states = {s['id']: s for s in sm['states']}
    events = {e['id']: e['name'] for e in sm['events']}
    children = defaultdict(list)
    for s in sm['states']:
        children[s['parentStateId']].append(s)
    regions_by_parent = defaultdict(list)
    for r in sm['regions']:
        regions_by_parent[r['parentStateId']].append(r)

    lines = ['stateDiagram-v2']

    def emit_scope(parent_id, region_id, indent):
        pad = '  ' * indent
        for s in children.get(parent_id, []):
            if s['regionId'] != region_id or s['kind'] == 'initial':
                continue
            sid = m_id('st', s['id'])
            suffix = ' [终态]' if s['kind'] == 'terminal' else ''
            label = m_text(s['name'] + suffix)
            if s['kind'] == 'compound':
                lines.append(f'{pad}state "{label}" as {sid} {{')
                regs = regions_by_parent.get(s['id'], [])
                if regs:
                    for idx, reg in enumerate(regs):
                        if idx > 0:
                            lines.append(f'{pad}  --')
                        lines.append(f'{pad}  %% 分区: {m_text(reg["name"])}')
                        emit_scope(s['id'], reg['id'], indent + 1)
                else:
                    emit_scope(s['id'], None, indent + 1)
                lines.append(f'{pad}}}')
            else:
                lines.append(f'{pad}state "{label}" as {sid}')
        for t in sm['transitions']:
            src = states[t['fromStateId']]
            if src['kind'] == 'initial' and src['parentStateId'] == parent_id and src['regionId'] == region_id:
                lines.append(f'{pad}[*] --> {m_id("st", t["toStateId"])}')

    emit_scope(None, None, 1)

    gap_nodes = set()
    for t in sm['transitions']:
        if t['entry']:
            continue
        src_id = m_id('st', t['fromStateId'])
        ev_name = m_text(events.get(t['eventId'], t['eventId'] or ''))
        if t['kind'] == 'forbidden':
            lines.append(f'  note right of {src_id} : [FORBIDDEN] {ev_name}')
            continue
        status = t['diagnosticStatus'] or 'PLAN'
        if t['toStateId'] is None:
            gid = m_id('gap', t['id'])
            if gid not in gap_nodes:
                gap_nodes.add(gid)
                lines.append(f'  state "GAP: 去向待定 ({m_text(t["id"])})" as {gid}')
            dst_id = gid
        else:
            dst_id = m_id('st', t['toStateId'])
        lines.append(f'  {src_id} --> {dst_id} : [{status}] {ev_name}')

    for s in sm['states']:
        if s['kind'] == 'terminal' and s['parentStateId'] is None:
            lines.append(f'  {m_id("st", s["id"])} --> [*]')
    return ('\n'.join(lines) + '\n').encode('utf-8')


def layout_statechart(sm):
    """确定性层次嵌套布局（用于静态 SVG 与禁 JS 兜底）：真实中英文宽度测量 + 标签防重叠排布。"""
    states = {s['id']: s for s in sm['states']}
    events = {e['id']: e['name'] for e in sm['events']}
    children = defaultdict(list)
    for s in sm['states']:
        children[s['parentStateId']].append(s)
    regions_by_parent = defaultdict(list)
    for r in sm['regions']:
        regions_by_parent[r['parentStateId']].append(r)

    def top_ancestor(sid):
        cur = sid
        while states[cur]['parentStateId'] is not None:
            cur = states[cur]['parentStateId']
        return cur

    gap_x, gap_y = 88, 72
    boxes = {}

    def node_size_for(s):
        if s['kind'] == 'initial':
            return dict(w=32, h=32)
        if s['kind'] == 'gap':
            return dict(w=156, h=56)
        w = max(168, min(264, text_px(s['name'], 14, 8) + 36))
        return dict(w=w, h=60)

    def rank_nodes(nodes, edges):
        ids = [n['id'] for n in nodes]
        id_set = set(ids)
        adj = defaultdict(list)
        indeg = {i: 0 for i in ids}
        initials = [n['id'] for n in nodes if n['kind'] == 'initial']
        for a, b in edges:
            if a in id_set and b in id_set and a != b:
                adj[a].append(b)
                indeg[b] += 1
        ranks = {}
        q = deque()
        for ini in initials:
            ranks[ini] = 0
            q.append(ini)
        for nid in ids:
            if indeg[nid] == 0 and nid not in ranks:
                ranks[nid] = 0
                q.append(nid)
        while q:
            cur = q.popleft()
            for nxt in adj.get(cur, ()):
                if nxt not in ranks:
                    ranks[nxt] = ranks[cur] + 1
                    q.append(nxt)
        for nid in ids:
            if nid not in ranks:
                ranks[nid] = (max(ranks.values()) + 1) if ranks else 0
        by_rank = defaultdict(list)
        for nid in ids:
            by_rank[ranks[nid]].append(nid)
        return [by_rank[r] for r in sorted(by_rank)]

    local_edges = defaultdict(list)
    for t in sm['transitions']:
        if t['toStateId'] is None:
            continue
        a, b = t['fromStateId'], t['toStateId']
        pa, pb = states[a]['parentStateId'], states[b]['parentStateId']
        if pa == pb and states[a]['regionId'] == states[b]['regionId']:
            local_edges[(pa, states[a]['regionId'])].append((a, b))
        elif pa is None or pb is None:
            local_edges[(None, None)].append((top_ancestor(a), top_ancestor(b)))

    def measure_scope(parent_id, region_id):
        scope_nodes = [s for s in children.get(parent_id, []) if s['regionId'] == region_id]
        gap_items = []
        if parent_id is None and region_id is None:
            for t in sm['transitions']:
                if t['kind'] == 'allowed' and t['toStateId'] is None and not t['entry']:
                    gid = 'gap:' + t['id']
                    gap_items.append(dict(id=gid, name='待查明去向', kind='gap', parentStateId=None, regionId=None))
                    local_edges[(None, None)].append((top_ancestor(t['fromStateId']), gid))
        all_nodes = scope_nodes + gap_items
        if not all_nodes:
            return dict(w=220, h=96, layers=[], sizes={})
        sizes = {}
        for s in all_nodes:
            if s['kind'] == 'compound':
                sizes[s['id']] = measure_compound(s)
            else:
                sizes[s['id']] = node_size_for(s)
        layers = rank_nodes(all_nodes, local_edges[(parent_id, region_id)])
        wrapped = []
        for layer in layers:
            for i in range(0, len(layer), 3):
                wrapped.append(layer[i:i + 3])
        row_heights = [max(sizes[nid]['h'] for nid in row) for row in wrapped]
        row_widths = [sum(sizes[nid]['w'] for nid in row) + gap_x * (len(row) - 1) for row in wrapped]
        w = max(row_widths) if row_widths else 180
        h = sum(row_heights) + gap_y * (len(wrapped) - 1)
        return dict(w=w, h=h, layers=wrapped, row_heights=row_heights, sizes=sizes, nodes={n['id']: n for n in all_nodes})

    def measure_compound(comp):
        regs = regions_by_parent.get(comp['id'], [])
        pad = 28
        header = 42
        title_min_w = text_px('阶段组 · ' + comp['name'], 14, 8) + 48
        if regs:
            measured = [(reg, measure_scope(comp['id'], reg['id'])) for reg in regs]
            w = max(m['w'] + 36 for _, m in measured) + pad * 2
            h = header + pad + sum(m['h'] + 44 for _, m in measured) + 20 * (len(measured) - 1)
            return dict(w=max(280, title_min_w, w), h=h, regions=measured, scope=None)
        sc = measure_scope(comp['id'], None)
        return dict(w=max(280, title_min_w, sc['w'] + pad * 2), h=header + sc['h'] + pad * 2, regions=None, scope=sc)

    def place_scope(measured, ox, oy):
        cy = oy
        for row, rh in zip(measured['layers'], measured['row_heights']):
            rw = sum(measured['sizes'][nid]['w'] for nid in row) + gap_x * (len(row) - 1)
            cx = ox + (measured['w'] - rw) / 2
            for nid in row:
                sz = measured['sizes'][nid]
                node = measured['nodes'][nid]
                ny = cy + (rh - sz['h']) / 2 if node['kind'] != 'compound' else cy
                boxes[nid] = dict(id=nid, name=node['name'], kind=node['kind'], x=cx, y=ny, w=sz['w'], h=sz['h'],
                                  parentStateId=node.get('parentStateId'))
                if node['kind'] == 'compound':
                    place_compound(node, sz, cx, ny)
                cx += sz['w'] + gap_x
            cy += rh + gap_y

    def place_compound(comp, sz, x, y):
        pad = 28
        cy = y + 42 + 12
        if sz['regions']:
            for reg, m in sz['regions']:
                rw = sz['w'] - pad * 2
                rh = m['h'] + 36
                boxes['region:' + reg['id']] = dict(id='region:' + reg['id'], name=reg['name'], kind='region',
                                                    x=x + pad, y=cy, w=rw, h=rh, parentStateId=comp['id'])
                place_scope(m, x + pad + (rw - m['w']) / 2, cy + 28)
                cy += rh + 20
        else:
            sc = sz['scope']
            place_scope(sc, x + (sz['w'] - sc['w']) / 2, cy)

    root = measure_scope(None, None)
    margin_x, top_y = 48, 74
    canvas_w = max(760, int(root['w'] + margin_x * 2 + 80))
    place_scope(root, (canvas_w - root['w']) / 2, top_y)

    forbidden = [t for t in sm['transitions'] if t['kind'] == 'forbidden']
    forb_h = (len(forbidden) * 24 + 34) if forbidden else 0
    canvas_h = int(top_y + root['h'] + 56 + forb_h)

    obstacles = []
    for b in boxes.values():
        if b['kind'] == 'compound':
            obstacles.append((b['x'], b['y'], b['w'], 40))
        elif b['kind'] != 'region':
            obstacles.append((b['x'], b['y'], b['w'], b['h']))

    def overlaps(rx, ry, rw, rh, others, pad=4):
        for ox, oy, ow, oh in others:
            if not (rx + rw + pad <= ox or ox + ow + pad <= rx or ry + rh + pad <= oy or oy + oh + pad <= ry):
                return True
        return False

    edges = []
    placed_labels = []
    pair_counts = defaultdict(int)
    for t in sm['transitions']:
        if t['kind'] == 'forbidden':
            continue
        dst_key = t['toStateId'] if t['toStateId'] is not None else 'gap:' + t['id']
        if t['fromStateId'] not in boxes or dst_key not in boxes:
            continue
        sb, tb = boxes[t['fromStateId']], boxes[dst_key]
        pair_key = tuple(sorted((t['fromStateId'], dst_key)))
        idx = pair_counts[pair_key]
        pair_counts[pair_key] += 1
        shift = (idx - 0.5 if idx else 0) * 24
        scx, scy = sb['x'] + sb['w'] / 2, sb['y'] + sb['h'] / 2
        tcx, tcy = tb['x'] + tb['w'] / 2, tb['y'] + tb['h'] / 2
        if t['fromStateId'] == dst_key:
            x0, y0 = sb['x'] + sb['w'] * 0.3, sb['y']
            x1, y1 = sb['x'] + sb['w'] * 0.7, sb['y']
            loop_y = max(46, sb['y'] - 34)
            d = f'M{x0:.1f},{y0:.1f} L{x0:.1f},{loop_y:.1f} L{x1:.1f},{loop_y:.1f} L{x1:.1f},{y1:.1f}'
            lx, ly = scx, loop_y - 8
        elif abs(scy - tcy) <= 36:
            if scx < tcx:
                x0, x1 = sb['x'] + sb['w'], tb['x']
            else:
                x0, x1 = sb['x'], tb['x'] + tb['w']
            y0, y1 = scy + shift, tcy + shift
            mx = (x0 + x1) / 2
            d = f'M{x0:.1f},{y0:.1f} L{mx:.1f},{y0:.1f} L{mx:.1f},{y1:.1f} L{x1:.1f},{y1:.1f}'
            lx, ly = mx, (y0 + y1) / 2 - 12
        elif scy < tcy:
            x0, y0 = scx + shift, sb['y'] + sb['h']
            x1, y1 = tcx + shift, tb['y']
            my = (y0 + y1) / 2 + shift * 0.4
            d = f'M{x0:.1f},{y0:.1f} L{x0:.1f},{my:.1f} L{x1:.1f},{my:.1f} L{x1:.1f},{y1:.1f}'
            lx, ly = (x0 + x1) / 2, my - 6
        else:
            side = max(sb['x'] + sb['w'], tb['x'] + tb['w']) + 42 + idx * 24
            x0, y0 = sb['x'] + sb['w'], scy
            x1, y1 = tb['x'] + tb['w'], tcy
            d = f'M{x0:.1f},{y0:.1f} L{side:.1f},{y0:.1f} L{side:.1f},{y1:.1f} L{x1:.1f},{y1:.1f}'
            lx, ly = side, (y0 + y1) / 2
        ev_label = events.get(t['eventId'], t['eventId'] or '')
        if len(ev_label) > 15:
            ev_label = ev_label[:14] + '…'
        status = 'VERIFIED' if t['entry'] else (t['diagnosticStatus'] or 'PLAN')
        label = '' if t['entry'] else f'{STYLES[status]["badge"]}{ev_label}'
        lw = max(68, text_px(label, 11.5, 6.8) + 18) if label else 0
        lh = 20
        if label:
            best_x = min(max(10, lx - lw / 2), canvas_w - lw - 10)
            best_y = max(48, min(ly - lh / 2, canvas_h - lh - 14))
            for dy in (0, -24, 24, -46, 46, -68, 68):
                for dx in (0, -36, 36, -72, 72):
                    cx_cand = min(max(10, lx - lw / 2 + dx), canvas_w - lw - 10)
                    cy_cand = max(48, min(ly - lh / 2 + dy, canvas_h - lh - 14))
                    if not overlaps(cx_cand, cy_cand, lw, lh, obstacles, 3) and not overlaps(cx_cand, cy_cand, lw, lh, placed_labels, 5):
                        best_x, best_y = cx_cand, cy_cand
                        break
                else:
                    continue
                break
            placed_labels.append((best_x, best_y, lw, lh))
            lx, ly = best_x, best_y
        edges.append(dict(id=t['id'], d=d, lx=lx, ly=ly, lw=lw, lh=lh, status=status, label=label, entry=t['entry']))

    return dict(w=canvas_w, h=canvas_h, boxes=boxes, edges=edges, forbidden=forbidden, events=events)


def svg_statechart(sm):
    geo = layout_statechart(sm)
    w, h = geo['w'], geo['h']
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'style="max-width:100%;height:auto;display:block" role="img">',
        f'<title>{esc(sm["name"])} · 业务流转图</title>',
        svg_defs('s-arrow'),
        f'<rect width="{w}" height="{h}" rx="12" fill="#f8fafc" stroke="#e2e8f0"/>',
        svg_legend(24, 18),
    ]
    order = {'compound': 0, 'region': 1, 'initial': 3, 'normal': 3, 'terminal': 3, 'gap': 3}
    for b in sorted(geo['boxes'].values(), key=lambda item: order.get(item['kind'], 2)):
        if b['kind'] == 'compound':
            out.append(f'<g id="state-{esc(b["id"], True)}">')
            out.append(f'<rect x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="14" fill="#f1f5f9" fill-opacity="0.7" stroke="#94a3b8" stroke-width="1.6" stroke-dasharray="6,4"/>')
            out.append(f'<text x="{b["x"] + 14:.1f}" y="{b["y"] + 25:.1f}" font-family="system-ui,sans-serif" font-size="12.5" font-weight="700" fill="#1e293b">阶段组 · {esc(b["name"])}</text>')
            out.append('</g>')
        elif b['kind'] == 'region':
            out.append(f'<g id="{esc(b["id"], True)}">')
            out.append(f'<rect x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="8" fill="#ffffff" fill-opacity="0.6" stroke="#94a3b8" stroke-dasharray="5,4"/>')
            out.append(f'<text x="{b["x"] + 10:.1f}" y="{b["y"] + 18:.1f}" font-family="system-ui,sans-serif" font-size="11" font-weight="600" fill="#475569">并行区：{esc(b["name"])}</text>')
            out.append('</g>')

    for e in geo['edges']:
        out.append(draw_styled_path(e['d'], e['status'], 's-arrow'))

    for b in geo['boxes'].values():
        if b['kind'] in ('compound', 'region'):
            continue
        x, y, bw, bh = b['x'], b['y'], b['w'], b['h']
        out.append(f'<g id="state-{esc(b["id"], True)}">')
        if b['kind'] == 'initial':
            cx, cy = x + bw / 2, y + bh / 2
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="9" fill="#0f172a"/>')
        elif b['kind'] == 'terminal':
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="12" fill="#f0fdfa" stroke="#0f766e" stroke-width="2"/>')
            out.append(f'<text x="{x + bw / 2:.1f}" y="{y + 27:.1f}" text-anchor="middle" font-family="system-ui,sans-serif" font-size="13" font-weight="700" fill="#0f172a">{esc(b["name"])}</text>')
            out.append(f'<text x="{x + bw / 2:.1f}" y="{y + 45:.1f}" text-anchor="middle" font-family="system-ui,sans-serif" font-size="10.5" font-weight="600" fill="#0f766e">结束状态</text>')
        elif b['kind'] == 'gap':
            st = STYLES['GAP']
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="12" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="1.8" stroke-dasharray="4,3"/>')
            out.append(f'<text x="{x + bw / 2:.1f}" y="{y + 33:.1f}" text-anchor="middle" font-family="system-ui,sans-serif" font-size="12" font-weight="700" fill="{st["text"]}">❓ 待查明去向</text>')
        else:
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="12" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.8"/>')
            out.append(f'<text x="{x + bw / 2:.1f}" y="{y + 35:.1f}" text-anchor="middle" font-family="system-ui,sans-serif" font-size="13" font-weight="700" fill="#0f172a">{esc(b["name"])}</text>')
        out.append('</g>')

    for e in geo['edges']:
        if not e['label']:
            continue
        st = STYLES[e['status']]
        lx, ly, lw, lh = e['lx'], e['ly'], e['lw'], e['lh']
        out.append(f'<rect x="{lx:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="10" fill="#ffffff" fill-opacity="0.96" stroke="{st["stroke"]}" stroke-width="1"/>')
        out.append(f'<text x="{lx + lw / 2:.1f}" y="{ly + 14:.1f}" text-anchor="middle" font-family="system-ui,sans-serif" font-size="11" font-weight="600" fill="{st["text"]}">{esc(e["label"])}</text>')

    if geo['forbidden']:
        fy = h - (len(geo['forbidden']) * 24 + 26)
        st = STYLES['FORBIDDEN']
        out.append(f'<text x="24" y="{fy}" font-family="system-ui,sans-serif" font-size="12" font-weight="700" fill="{st["text"]}">防呆拦截规则：</text>')
        states = {s['id']: s['name'] for s in sm['states']}
        for idx, t in enumerate(geo['forbidden']):
            ev = geo['events'].get(t['eventId'], t['eventId'] or '')
            scope_note = '（含阶段组子状态）' if t['inheritedScope'] else ''
            line = f'🛡 {states.get(t["fromStateId"], t["fromStateId"])}{scope_note} 收到「{ev}」时直接拦截拒绝'
            out.append(f'<text x="34" y="{fy + 20 + idx * 22}" font-family="system-ui,sans-serif" font-size="11.5" fill="{st["text"]}">{esc(line)}</text>')

    out.append('</svg>\n')
    return '\n'.join(out).encode('utf-8')


def _static_matrix_html(sm):
    states = {s['id']: s['name'] for s in sm['states']}
    headers = ''.join(f'<th>{esc(e["name"])}</th>' for e in sm['events'])
    rows = []
    for row in sm['matrix']:
        cells = [f'<td><strong>{esc(states.get(row["stateId"], row["stateId"]))}</strong></td>']
        for c in row['cells']:
            inh = f'（沿用 {esc(states.get(c["inheritedFrom"], c["inheritedFrom"]))}）' if c.get('inheritedFrom') else ''
            if c['result'] == 'TRANSITION':
                diag = next((d for d in c['diagnostics'] if d), 'PLAN')
                tag = '' if diag == 'VERIFIED' else f'（{STYLES[diag]["short"]}）'
                targets = '、'.join('待查明去向' if t == 'GAP' else states.get(t, t) for t in c['targets'])
                cells.append(f'<td>→ {esc(targets)}{esc(tag)}{inh}</td>')
            elif c['result'] == 'FORBIDDEN':
                cells.append(f'<td>🛡 拦截拒绝{inh}</td>')
            elif c['result'] == 'NOT_APPLICABLE':
                cells.append('<td>—</td>')
            else:
                cells.append('<td><strong>❓ 未定义</strong></td>')
        rows.append('<tr>' + ''.join(cells) + '</tr>')
    return (
        '<div class="table-scroll"><table class="matrix-table">'
        f'<thead><tr><th>当前状态 \\ 触发动作</th>{headers}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def inspector_html(ir, config, static_svgs, workbench=None):
    """基于预编译 React + @xyflow/react + ELKjs 离线模板生成单文件 inspector.html。"""
    if not TEMPLATE_PATH.exists():
        raise RuntimeError(f'缺少预编译前端模板：{TEMPLATE_PATH}；请先执行 pnpm --dir ui/inspector build')
    payload = dict(ir=ir, config=config)
    if isinstance(workbench, dict) and workbench:
        payload['workbench'] = workbench
    safe_json = (json.dumps(payload, ensure_ascii=False, sort_keys=True)
                 .replace('<', '\\u003c')
                 .replace('>', '\\u003e')
                 .replace('&', '\\u0026'))

    fallback_parts = [
        '<section id="static-fallback" class="fallback-section">',
        '<div class="card"><h2>系统模块全景与协作边界（静态视图）</h2>',
        '<p>当前浏览器未启用脚本，已自动展示静态流转图与完整状态核对表。</p>',
        '<div class="svg-wrap">' + static_svgs['boundary'].decode('utf-8') + '</div></div>',
    ]
    for sm in ir['stateMachines']:
        svg_markup = static_svgs['machines'][sm['id']].decode('utf-8')
        fallback_parts.append(
            f'<div class="card"><h2>{esc(sm["name"])}</h2>'
            f'<div class="svg-wrap">{svg_markup}</div>'
            f'<h3>状态 × 触发动作核对表</h3>{_static_matrix_html(sm)}</div>'
        )
    fallback_parts.append('</section>')
    fallback_html = '\n'.join(fallback_parts)

    proj_name = str((ir.get('project') or {}).get('name') or '').strip()
    cfg_title = str(config.get('title') or '').strip()
    if proj_name and cfg_title and proj_name != cfg_title:
        title = esc(f'{proj_name} · {cfg_title}')
    else:
        title = esc(proj_name or cfg_title or 'Boundwright')
    template = TEMPLATE_PATH.read_text(encoding='utf-8')
    rendered = (template
                .replace('__BW_TITLE__', title)
                .replace('__BW_FALLBACK__', fallback_html)
                .replace('__BW_DATA__', safe_json))
    return rendered.encode('utf-8')
