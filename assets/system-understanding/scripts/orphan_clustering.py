#!/usr/bin/env python3
"""模块 2 无主实现（ORPHAN_IMPL）调用链聚类、候选业务意图基础推断与低负担问答沉淀辅助工具。

只消费显式传入的调查线索与模块 2 工作记录副本；不扫描未授权路径、不调用外部模型服务。
"""
import argparse
from collections import defaultdict, deque
import copy
import json
import posixpath
from pathlib import Path
import re

from understanding_records import add_source, answer_question, confirm, find, ident, revise
from understanding_store import StoreError, checked, current_entries, now
from validate_understanding import entry_key

MAX_CLUSTERS_PER_MODULE = 3
ROLE_PRIORITY = {
    'entrypoint': 4,
    'scheduler': 4,
    'domain-core': 2,
    'persistence-io': 1,
    'helper': 0,
    'shared-infra': 0,
}
VALIDITY_RANK = {'current': 0, 'not-revalidated': 1, 'unknown': 2, 'stale': 3}
DECISION_CHOICES = ('adopt', 'refine', 'cleanup-planned', 'defer')


def _slug(value):
    cleaned = re.sub(r'[^A-Za-z0-9_-]+', '-', str(value or '')).strip('-_').lower()
    return cleaned[:32] or 'cluster'


def _stem_group(path):
    directory = posixpath.dirname(str(path or '')).strip('./')
    stem = Path(str(path or 'unit')).stem.lower()
    tokens = [t for t in re.split(r'[_\-.]+', stem) if t and t not in {'helper', 'helpers', 'util', 'utils', 'internal', 'impl', 'job', 'task', 'handler', 'controller', 'service'}]
    prefix = tokens[0] if tokens else (stem or 'misc')
    return f'{directory}:{prefix}'


def _infer_module_id(unit, modules):
    explicit = str(unit.get('moduleId') or '').strip()
    if explicit:
        return explicit
    unit_path = str(unit.get('path') or '').strip('/')
    best_mid, best_len = 'unassigned', -1
    for mod in modules or ():
        for prefix in mod.get('codeMapping', ()):
            norm = str(prefix).rstrip('/*').strip('/')
            if norm and (unit_path == norm or unit_path.startswith(norm + '/')) and len(norm) > best_len:
                best_mid, best_len = mod['id'], len(norm)
    if best_mid != 'unassigned':
        return best_mid
    return modules[0]['id'] if modules else 'default'


def _conservative_validity(record, source_refs):
    sources = {s['id']: s for s in record['sources']}
    worst_status = 'current'
    reasons = []
    for ref_id in source_refs:
        if ref_id not in sources:
            raise StoreError(f'sources: 找不到 {ref_id}')
        st = sources[ref_id]['validity']['status']
        if VALIDITY_RANK[st] > VALIDITY_RANK[worst_status]:
            worst_status = st
        if sources[ref_id]['validity']['reason']:
            reasons.append(sources[ref_id]['validity']['reason'])
    reason = '' if worst_status == 'current' else ('；'.join(dict.fromkeys(reasons)) or '继承调查依据保守有效性，未经负责人确认')
    return dict(status=worst_status, reason=reason)


def _default_options(inferred_purpose):
    return [
        dict(key='adopt', label='采纳为正式业务需求', description=f'确认「{inferred_purpose}」属于当前有效业务规则/场景并纳入正式理解'),
        dict(key='refine', label='一句话微调后采纳', description='补充或修正真实业务意图后沉淀为正式需求条目'),
        dict(key='cleanup-planned', label='标为历史废弃待清理', description='确认为历史残留或不再使用的实现，保留代码观察并记入清理计划'),
    ]


def _synthesize_cluster(module_id, index, member_units):
    ordered = sorted(
        member_units,
        key=lambda u: (-ROLE_PRIORITY.get(u.get('role', 'helper'), 1), str(u.get('path', '')), str(u.get('symbol', '')), str(u['id'])),
    )
    lead = ordered[0]
    cid = _slug(lead.get('clusterId') or f"{module_id}-{lead.get('symbol') or lead['id']}")
    cluster_id = cid if cid.startswith('orphan-') else f'orphan-{cid}'
    if index > 0 and not lead.get('clusterId'):
        cluster_id = f'{cluster_id}-{index + 1}'

    unit_ids = [u['id'] for u in ordered]
    paths = sorted({u['path'] for u in ordered if u.get('path')})
    symbols = [u['symbol'] for u in ordered if u.get('symbol')]
    source_refs = sorted({r for u in ordered for r in u.get('sourceRefs', ())})
    summaries = [str(u.get('summary') or '').strip() for u in ordered if str(u.get('summary') or '').strip()]

    explicit_hyp = str(lead.get('hypothesis') or '').strip()
    if explicit_hyp:
        inferred_purpose = explicit_hyp
    elif summaries:
        inferred_purpose = '；'.join(dict.fromkeys(summaries[:2]))
    else:
        sym_txt = ' → '.join(symbols[:3]) or '、'.join(unit_ids[:3])
        inferred_purpose = f'围绕 {sym_txt} 的未挂靠业务处理链路'

    chain_parts = [f"{u.get('symbol') or u['id']} ({u.get('role', 'code-unit')})" for u in ordered]
    evidence_summary = (
        f"归并 {len(unit_ids)} 个关联实现单元（{' -> '.join(chain_parts[:4])}"
        + (' 等' if len(chain_parts) > 4 else '')
        + f"），涉及路径：{', '.join(paths) or '未提供路径'}"
    )
    hypothesis = dict(
        inferredPurpose=inferred_purpose,
        evidenceSummary=evidence_summary,
        confidenceNote='基于调用链路与代码观察自动聚类生成的基础推断，未经负责人确认前不视为正式业务需求。',
        callChain=chain_parts,
    )
    impact_score = (
        max(ROLE_PRIORITY.get(u.get('role', 'helper'), 1) for u in ordered) * 10
        + sum(2 for u in ordered if u.get('writesState'))
        + len(ordered)
    )
    return dict(
        clusterId=cluster_id,
        moduleId=module_id,
        entryKind=lead.get('entryKind') if lead.get('entryKind') in ('rule', 'scenario', 'capability') else 'rule',
        rootUnitIds=[u['id'] for u in ordered if ROLE_PRIORITY.get(u.get('role', 'helper'), 1) >= 2] or [lead['id']],
        unitIds=unit_ids,
        paths=paths,
        symbols=symbols,
        sourceRefs=source_refs,
        hypothesis=hypothesis,
        options=_default_options(inferred_purpose),
        foldedClusterCount=1,
        _impactScore=impact_score,
    )


def _merge_excess_clusters(module_id, clusters, max_clusters):
    if len(clusters) <= max_clusters:
        return clusters
    ranked = sorted(clusters, key=lambda c: (-c['_impactScore'], c['clusterId']))
    kept = list(ranked[: max(0, max_clusters - 1)])
    overflow = ranked[max(0, max_clusters - 1):]
    merged_unit_ids = list(dict.fromkeys(uid for c in overflow for uid in c['unitIds']))
    merged_roots = list(dict.fromkeys(uid for c in overflow for uid in c['rootUnitIds']))
    merged_paths = sorted({p for c in overflow for p in c['paths']})
    merged_symbols = list(dict.fromkeys(sym for c in overflow for sym in c['symbols']))
    merged_sources = sorted({r for c in overflow for r in c['sourceRefs']})
    merged_purposes = '；'.join(dict.fromkeys(c['hypothesis']['inferredPurpose'] for c in overflow[:3]))
    if len(overflow) > 3:
        merged_purposes += f'（另含 {len(overflow) - 3} 组同模块零散实现）'
    merged_chain = list(dict.fromkeys(step for c in overflow for step in c['hypothesis']['callChain']))
    folded = dict(
        clusterId=f'orphan-{_slug(module_id)}-consolidated',
        moduleId=module_id,
        entryKind='capability',
        rootUnitIds=merged_roots,
        unitIds=merged_unit_ids,
        paths=merged_paths,
        symbols=merged_symbols,
        sourceRefs=merged_sources,
        hypothesis=dict(
            inferredPurpose=merged_purposes,
            evidenceSummary=f"折叠归并同模块 {len(overflow)} 组共 {len(merged_unit_ids)} 个未挂靠实现单元，路径：{', '.join(merged_paths)}",
            confidenceNote='为避免逐函数追问造成信息过载，已将低优先级无主分支合并为单条候选推断；未丢弃任何底层定位。',
            callChain=merged_chain,
        ),
        options=_default_options(merged_purposes),
        foldedClusterCount=len(overflow),
        _impactScore=max(c['_impactScore'] for c in overflow),
    )
    return kept + [folded]


def cluster_orphan_units(units, *, modules=(), max_clusters_per_module=MAX_CLUSTERS_PER_MODULE):
    """按模块、调用链路与目录业务词干归并无主实现单元，生成每模块不超过上限的候选意图推断簇。"""
    if max_clusters_per_module < 1:
        raise StoreError('max_clusters_per_module 必须 >= 1')
    by_module = defaultdict(list)
    seen_ids = set()
    for raw in units or ():
        if not isinstance(raw, dict) or not str(raw.get('id') or '').strip():
            raise StoreError('无主实现单元必须包含非空 id')
        uid = str(raw['id']).strip()
        if uid in seen_ids:
            raise StoreError(f'重复的无主实现单元 id: {uid}')
        seen_ids.add(uid)
        item = copy.deepcopy(raw)
        item['id'] = uid
        item['moduleId'] = _infer_module_id(item, modules)
        by_module[item['moduleId']].append(item)

    all_clusters = []
    used_cluster_ids = set()
    for module_id in sorted(by_module):
        mod_units = by_module[module_id]
        unit_by_id = {u['id']: u for u in mod_units}
        lookup = {}
        for u in mod_units:
            lookup[u['id']] = u['id']
            if u.get('symbol'):
                lookup.setdefault(u['symbol'], u['id'])
            if u.get('path') and u.get('symbol'):
                lookup[f"{u['path']}:{u['symbol']}"] = u['id']

        adj = defaultdict(set)
        undirected = defaultdict(set)
        indeg = {u['id']: 0 for u in mod_units}
        for u in mod_units:
            caller = u['id']
            for target in u.get('calls', ()):
                callee = lookup.get(str(target))
                if callee and callee != caller and callee not in adj[caller]:
                    adj[caller].add(callee)
                    indeg[callee] += 1
                    undirected[caller].add(callee)
                    undirected[callee].add(caller)

        # 将同一业务词干（如入口 + 配套定时任务 + 内部辅助函数）建立弱关联，避免同一链路下的定时补偿与主入口被拆碎。
        stem_buckets = defaultdict(list)
        for u in mod_units:
            key = str(u.get('chainKey') or '').strip() or _stem_group(u.get('path', ''))
            stem_buckets[key].append(u['id'])
        for members in stem_buckets.values():
            if len(members) > 1:
                head = members[0]
                for other in members[1:]:
                    undirected[head].add(other)
                    undirected[other].add(head)

        visited = set()
        raw_groups = []
        # 优先从入口/定时任务或入度为 0 的根节点出发归并连通分量
        seed_order = sorted(
            mod_units,
            key=lambda u: (
                0 if indeg[u['id']] == 0 or u.get('role') in ('entrypoint', 'scheduler') else 1,
                -ROLE_PRIORITY.get(u.get('role', 'helper'), 1),
                u['id'],
            ),
        )
        for seed in seed_order:
            sid = seed['id']
            if sid in visited:
                continue
            comp = []
            queue = deque([sid])
            visited.add(sid)
            while queue:
                cur = queue.popleft()
                comp.append(unit_by_id[cur])
                for nxt in sorted(undirected[cur] | adj[cur]):
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append(nxt)
            raw_groups.append(comp)

        mod_clusters = [_synthesize_cluster(module_id, idx, grp) for idx, grp in enumerate(raw_groups)]
        mod_clusters = _merge_excess_clusters(module_id, mod_clusters, max_clusters_per_module)
        for item in mod_clusters:
            item.pop('_impactScore', None)
            base_cid = item['clusterId']
            suffix = 2
            while item['clusterId'] in used_cluster_ids:
                item['clusterId'] = f'{base_cid}-{suffix}'
                suffix += 1
            used_cluster_ids.add(item['clusterId'])
            all_clusters.append(item)
    return all_clusters


def register_orphan_clusters(record, clusters, *, actor='当前 Agent', synthetic=None):
    """将聚类后的无主实现候选推断写入模块 2 工作记录（proposed 条目 + 单簇合并校对问题）。"""
    b = copy.deepcopy(record)
    is_synthetic = b['synthetic'] if synthetic is None else bool(synthetic)
    stamp = now()
    for cluster in clusters or ():
        cid = cluster['clusterId']
        mid = cluster['moduleId']
        find(b, 'modules', mid)
        source_refs = list(cluster.get('sourceRefs') or ())
        if not source_refs:
            raise StoreError(f'{cid}: 候选推断必须绑定至少一条调查或既有来源引用')
        validity = _conservative_validity(b, source_refs)
        interp_id = f'interp-{cid}'
        if any(s['id'] == interp_id for s in b['sources']):
            raise StoreError(f'{interp_id}: 候选推断来源已存在')
        hyp = cluster['hypothesis']
        scope = f"模块 {mid} 无主实现聚类（{', '.join(cluster['paths']) or cid}）"
        b = add_source(b, dict(
            id=interp_id,
            kind='interpretation',
            actor=actor,
            date=stamp,
            scope=scope,
            statement=(
                f"[ORPHAN_IMPL 候选推断] {hyp['inferredPurpose']}｜依据：{hyp['evidenceSummary']}｜"
                f"说明：{hyp['confidenceNote']}"
            ),
            representation='summary',
            synthetic=is_synthetic,
            intent='report',
            validity=validity,
            inputRef=None,
            sourceRefs=source_refs,
        ))
        if any(e['id'] == cid for e in b['entries']):
            raise StoreError(f'{cid}: 候选推断条目已存在')
        entry = dict(
            id=cid,
            version=1,
            moduleId=mid,
            kind=cluster.get('entryKind', 'rule'),
            statement=f"候选推断（待确认）：{hyp['inferredPurpose']}",
            scope=scope,
            sourceRefs=[interp_id] + source_refs,
            implementation=dict(
                value=hyp['evidenceSummary'],
                reason='',
                sourceRefs=source_refs,
                scope=scope,
                date=stamp,
            ),
            usage=dict(
                value=None,
                reason='尚未经负责人确认该无主实现的当前业务使用范围',
                sourceRefs=[],
                scope=scope,
                date=stamp,
            ),
            planning=dict(
                value=None,
                reason='待负责人选择采纳为正式需求、微调或标记历史废弃清理',
                sourceRefs=[],
                scope=scope,
                date=stamp,
            ),
            review=dict(status='proposed', sourceRefs=[]),
            validity=copy.deepcopy(validity),
            freezeRefs=[],
            relatedEntryRefs=[],
            relatedModuleIds=[],
        )
        b['entries'].append(entry)
        qid = f'q-{cid}'
        if any(q['id'] == qid for q in b['questions']):
            raise StoreError(f'{qid}: 校对问题已存在')
        option_labels = ' / '.join(f"{idx + 1}.{opt['label']}({opt['key']})" for idx, opt in enumerate(cluster['options']))
        b['questions'].append(dict(
            id=qid,
            question=f"无主实现簇「{hyp['inferredPurpose']}」应如何定性？（选项：{option_labels}）",
            reason=f"调查发现 {len(cluster['unitIds'])} 个关联代码单元（{', '.join(cluster['unitIds'])}）尚未挂靠已知业务需求",
            impact='未敲定前保持 ORPHAN_IMPL 待澄清状态，不伪造为已确认正式需求',
            neededFrom='项目负责人',
            scope=scope,
            next='请负责人一键确认采纳、一句话修正真实意图，或标记为计划清理的历史残留',
            route='owner',
            moduleIds=[mid],
            entryRefs=[entry_key(entry)],
            sourceRefs=[interp_id],
            relatedQuestionIds=[],
            answer=dict(value=None, reason='待负责人校对敲定', sourceRefs=[], scope=scope, date=stamp),
            status='open',
            statusReason='',
            resolutionSourceRefs=[],
        ))
    return checked(b)


def resolve_orphan_cluster(
    record,
    cluster_id,
    *,
    decision,
    actor='项目负责人',
    statement='',
    entry_kind='rule',
    code_paths=(),
    synthetic=None,
):
    """按负责人在问答环节或蓝图回流中的选择敲定/暂缓无主实现候选簇。"""
    if decision not in DECISION_CHOICES:
        raise StoreError(f'不支持的无主实现裁决动作: {decision}')
    b = copy.deepcopy(record)
    is_synthetic = b['synthetic'] if synthetic is None else bool(synthetic)
    cur_map = {e['id']: e for e in current_entries(b)}
    if cluster_id not in cur_map:
        raise StoreError(f'entries: 找不到无主实现候选簇 {cluster_id}')
    cur_entry = cur_map[cluster_id]
    cur_key = entry_key(cur_entry)
    qid = f'q-{cluster_id}'
    q_obj = find(b, 'questions', qid)
    mod = find(b, 'modules', cur_entry['moduleId'])
    stamp = now()
    scope = cur_entry['scope']
    raw_core = re.sub(r'^候选推断（待确认）：\s*', '', cur_entry['statement']).strip()
    clean_statement = str(statement or '').strip()

    source_id = ident('owner-orphan')
    intent = 'report' if decision == 'defer' else 'confirm'
    owner_text = clean_statement or (
        f'暂缓敲定无主实现簇 {cluster_id}，保留候选推断待后续澄清'
        if decision == 'defer'
        else f'确认采纳候选业务需求：{raw_core}'
        if decision == 'adopt'
        else f'确认无主实现簇 {cluster_id} 属于待清理的历史残留：{raw_core}'
    )
    b = add_source(b, dict(
        id=source_id,
        kind='owner',
        actor=actor,
        date=stamp,
        scope=scope,
        statement=owner_text,
        representation='summary',
        synthetic=is_synthetic,
        intent=intent,
        validity=dict(status='current', reason=''),
        inputRef=None,
        sourceRefs=[],
    ))

    if decision == 'defer':
        b = answer_question(
            b,
            qid,
            dict(value=None, reason=owner_text, sourceRefs=[source_id], scope=scope, date=stamp),
            'deferred',
            [source_id],
            '负责人明确暂缓敲定，保留未决状态与候选基础推断向下游交接',
            '在后续问答或蓝图澄清待办卡中继续敲定',
        )
        return checked(b)

    if decision in ('adopt', 'refine'):
        if decision == 'refine' and not clean_statement:
            raise StoreError('refine 裁决需要提供补充或修正后的需求说明 statement')
        final_kind = entry_kind if entry_kind in ('rule', 'scenario', 'capability', 'purpose', 'object') else 'rule'
        final_statement = clean_statement if decision == 'refine' or clean_statement else raw_core
        changes = dict(
            kind=final_kind,
            statement=final_statement,
            usage=dict(value='负责人确认为当前有效业务能力', reason='', sourceRefs=[source_id], scope=scope, date=stamp),
            planning=dict(value='纳入正式需求基线持续维护', reason='', sourceRefs=[source_id], scope=scope, date=stamp),
        )
        reason_txt = '负责人确认无主实现为正式业务需求并沉淀进系统理解'
    else:
        cleanup_plan = clean_statement or f'计划清理废弃无主实现：{raw_core}'
        changes = dict(
            kind='plan',
            statement=cleanup_plan,
            usage=dict(value='当前业务不再使用（历史残留实现）', reason='', sourceRefs=[source_id], scope=scope, date=stamp),
            planning=dict(value=cleanup_plan, reason='', sourceRefs=[source_id], scope=scope, date=stamp),
        )
        reason_txt = '负责人确认无主实现为历史残留，保留代码观察并沉淀为计划清理条目'

    existing_sources = list(dict.fromkeys(cur_entry['sourceRefs'] + [source_id]))
    b = revise(b, cur_key, changes, existing_sources, reason_txt)
    new_entry = next(e for e in current_entries(b) if e['id'] == cluster_id)
    new_key = entry_key(new_entry)
    b = confirm(b, [new_key], source_id)

    # 当前负责人已对该簇修订直接拍板确认，仅当新建 impact 仅含本簇自身版本时直接闭环标记 resolved
    last_impact = b['impacts'][-1]
    if set(last_impact['entryRefs']) <= {cur_key, new_key}:
        last_impact['status'] = 'resolved'
        last_impact['resolutionSourceRefs'] = [source_id]

    for q in b['questions']:
        if q['id'] == qid and new_key not in q['entryRefs']:
            q['entryRefs'].append(new_key)

    b = answer_question(
        b,
        qid,
        dict(value=new_entry['statement'], reason='', sourceRefs=[source_id], scope=scope, date=stamp),
        'resolved',
        [source_id],
        reason_txt,
        '同步投影至模块 3 标准理解模型与模块 4 项目理解蓝图',
    )
    b['decisions'].append(dict(
        id=ident('decision-orphan'),
        statement=new_entry['statement'],
        reason=reason_txt,
        scope=scope,
        date=stamp,
        questionIds=[q_obj['id']],
        entryRefs=[new_key],
        sourceRefs=[source_id],
    ))
    mod = find(b, 'modules', cur_entry['moduleId'])
    for p in code_paths or ():
        if p and p not in mod['codeMapping']:
            mod['codeMapping'].append(p)
    if source_id not in mod['sourceRefs']:
        mod['sourceRefs'].append(source_id)
    return checked(b)


def module_orphan_coverage(record, module_id):
    """统计指定模块内正式确认条目、计划清理条目与仍待澄清的无主实现候选簇覆盖度。"""
    find(record, 'modules', module_id)
    entries = [e for e in current_entries(record) if e['moduleId'] == module_id]
    open_q_refs = {
        ref_id
        for q in record['questions']
        if module_id in q['moduleIds'] and q['status'] in ('open', 'deferred')
        for ref_id in q['entryRefs']
    }
    confirmed_reqs = [
        entry_key(e)
        for e in entries
        if e['review']['status'] == 'confirmed' and e['kind'] in ('purpose', 'capability', 'object', 'rule', 'scenario', 'connection')
    ]
    cleanup_planned = [
        entry_key(e)
        for e in entries
        if e['review']['status'] == 'confirmed' and e['kind'] == 'plan' and '清理' in (e['planning']['value'] or e['statement'])
    ]
    unresolved_orphans = [
        entry_key(e)
        for e in entries
        if e['review']['status'] != 'confirmed' and (e['id'].startswith('orphan-') or entry_key(e) in open_q_refs)
    ]
    total = len(confirmed_reqs) + len(cleanup_planned) + len(unresolved_orphans)
    ratio = 1.0 if total == 0 else round((len(confirmed_reqs) + len(cleanup_planned)) / total, 4)
    return dict(
        moduleId=module_id,
        confirmedRequirementRefs=sorted(confirmed_reqs),
        cleanupPlannedRefs=sorted(cleanup_planned),
        unresolvedOrphanRefs=sorted(unresolved_orphans),
        resolvedCount=len(confirmed_reqs) + len(cleanup_planned),
        unresolvedCount=len(unresolved_orphans),
        coverageRatio=ratio,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p_cluster = sub.add_parser('cluster', help='对调查发现的无主实现单元执行调用链聚类与候选推断组装')
    p_cluster.add_argument('units_json', help='无主实现单元数组 JSON 文件路径')
    p_cluster.add_argument('--max-per-module', type=int, default=MAX_CLUSTERS_PER_MODULE)
    args = parser.parse_args()
    units = json.loads(Path(args.units_json).read_text(encoding='utf-8'))
    clusters = cluster_orphan_units(units, max_clusters_per_module=args.max_per_module)
    print(json.dumps(dict(clusters=clusters, count=len(clusters)), ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
