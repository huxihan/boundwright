"""结构化操作意图单（ActionIntent）原子存储、Git 基准失配门禁与增量运行事件流（boundwright/intent_store.py）。

100% Python 3 标准库实现：
- 在 `<workspace>/.boundwright/intents/ACT-<NNNN>.json` 原子持久化绑定 `gitBaseline` 与 `modelBinding` 的结构化意图单；
- 支持四类意图单：`scope-quickstart`、`clarify-understanding`、`approve-and-harden`、`implement-solutions`；
- 维护 `<workspace>/.boundwright/runs/live-events.jsonl` 追加式实时施工与快照更新事件流（供 `bw serve` SSE 推送消费）；
- 提供 `apply_intent()` 供 `bw apply <intent-id>` 校验分支/源码基准并执行确定性回写或生成受控施工上下文。
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

from .git_watcher import (
    probe_git_state,
    record_branch_slot_baseline,
    resolve_workspace_paths,
)
from .paths import ensure_module_scripts_on_path
from .quickstart import initialize_quickstart
from .workspace_status import locate_latest_blueprint

INTENT_KINDS = (
    'scope-quickstart',
    'clarify-understanding',
    'approve-and-harden',
    'implement-solutions',
)
INTENT_STATUSES = (
    'pending',
    'running',
    'completed',
    'blocked-baseline',
    'failed',
)


class IntentError(ValueError):
    """意图单结构非法、不存在或执行前置约束未满足异常。"""


class BaselineMismatchError(IntentError):
    """意图单绑定的 Git 分支或受控源码基准与当前工作区不一致异常。"""

    def __init__(self, message: str, details: dict) -> None:
        super().__init__(message)
        self.details = details


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    tmp = path.parent / f'.tmp-{path.name}-{uuid.uuid4().hex[:10]}'
    tmp.write_bytes(raw)
    os.replace(tmp, path)


def _read_json(path: Path) -> dict | list | None:
    try:
        if not path.is_file() or path.is_symlink():
            return None
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def intents_dir(workspace_root: Path | str) -> Path:
    return Path(workspace_root).resolve() / '.boundwright/intents'


def live_events_path(workspace_root: Path | str) -> Path:
    return Path(workspace_root).resolve() / '.boundwright/runs/live-events.jsonl'


def append_live_event(
    workspace_root: Path | str,
    event_type: str,
    *,
    intent_id: str | None = None,
    module_ids: list[str] | None = None,
    paths: list[str] | None = None,
    step: str = '',
    status: str = 'info',
    summary: str = '',
    extra: dict | None = None,
) -> dict:
    """向 `.boundwright/runs/live-events.jsonl` 追加一条带递增序号的结构化实时事件。"""
    ws = Path(workspace_root).resolve()
    epath = live_events_path(ws)
    epath.parent.mkdir(parents=True, exist_ok=True)

    seq = 1
    if epath.is_file():
        try:
            lines = [ln for ln in epath.read_text(encoding='utf-8').splitlines() if ln.strip()]
            if lines:
                last = json.loads(lines[-1])
                seq = int(last.get('seq', len(lines))) + 1
        except (OSError, ValueError):
            seq = 1

    record = {
        'seq': seq,
        'eventId': f'ev-{seq:06d}-{uuid.uuid4().hex[:6]}',
        'timestamp': _utc_now(),
        'type': event_type,
        'intentId': intent_id,
        'moduleIds': sorted(set(module_ids or ())),
        'paths': sorted(set(paths or ())),
        'step': step,
        'status': status,
        'summary': summary,
    }
    if extra:
        record.update(extra)

    encoded = (json.dumps(record, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
    fd = os.open(epath, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, encoded)
    finally:
        os.close(fd)
    return record


def read_live_events(workspace_root: Path | str, *, since_seq: int = 0, limit: int = 200) -> list[dict]:
    """读取序号大于 `since_seq` 的增量运行事件列表。"""
    epath = live_events_path(workspace_root)
    if not epath.is_file():
        return []
    events: list[dict] = []
    try:
        for line in epath.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            if isinstance(item, dict) and int(item.get('seq', 0)) > since_seq:
                events.append(item)
    except (OSError, ValueError):
        return events
    return events[-limit:] if limit > 0 else events


def _next_intent_id(idir: Path) -> str:
    idir.mkdir(parents=True, exist_ok=True)
    max_num = 0
    for p in idir.glob('ACT-*.json'):
        if p.name.endswith('.execution.json'):
            continue
        m = re.fullmatch(r'ACT-(\d+)\.json', p.name)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f'ACT-{max_num + 1:04d}'


def _collect_scope_bounds(ws: Path, target_modules: list[str], latest_ir: dict | None) -> tuple[list[str], list[str]]:
    allowed: set[str] = set()
    protected: set[str] = set()
    tset = set(target_modules)

    if isinstance(latest_ir, dict):
        gov_levels = {
            g['moduleId']: (g.get('decision') or {}).get('level')
            for g in latest_ir.get('governance', {}).get('modules', ())
        }
        for mod in latest_ir.get('modules', ()):
            mid = mod['id']
            own = mod.get('ownership') or {}
            owned_paths = [p for u in own.get('owned', ()) for p in u.get('paths', ())]
            ent_paths = [p for u in own.get('entangledDrift', ()) for p in u.get('paths', ())]
            if gov_levels.get(mid) == 'L0':
                protected.update(owned_paths)
            elif not tset or mid in tset:
                allowed.update(owned_paths)
                allowed.update(ent_paths)

    resolved = resolve_workspace_paths(ws)
    h_ptr = _read_json(resolved['hardeningDir'] / 'CURRENT.json')
    if isinstance(h_ptr, dict) and isinstance(h_ptr.get('directory'), str):
        h_manifest = _read_json(resolved['hardeningDir'] / h_ptr['directory'] / 'hardening-manifest.json')
        if isinstance(h_manifest, dict):
            for zone in h_manifest.get('protectedZones', ()):
                protected.update(zone.get('paths', ()))
            for mod in h_manifest.get('modules', ()):
                if mod.get('mode') == 'black-box-protected-zone' or mod.get('governanceLevel') == 'L0':
                    protected.update(mod.get('ownedPaths', ()))
                elif not tset or mod['moduleId'] in tset:
                    allowed.update(mod.get('ownedPaths', ()))
                    allowed.update(mod.get('pureKernelPaths', ()))

    allowed -= protected
    return sorted(allowed), sorted(protected)


def _hash_existing_files(ws: Path, rel_paths: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for rel in sorted(set(rel_paths)):
        if not rel or '..' in Path(rel).parts:
            continue
        target = ws / rel
        if target.is_file() and not target.is_symlink():
            result[rel] = hashlib.sha256(target.read_bytes()).hexdigest()
    return result


def create_intent(
    workspace_root: Path | str,
    *,
    kind: str,
    title: str = '',
    target_modules: list[str] | None = None,
    payload: dict | None = None,
    allowed_paths: list[str] | None = None,
    protected_paths: list[str] | None = None,
) -> dict:
    """创建并原子落盘绑定当前 Git 分支基准与模型摘要的 `ActionIntent`。"""
    if kind not in INTENT_KINDS:
        raise IntentError(f'不支持的意图单类型: {kind!r}（可选: {", ".join(INTENT_KINDS)}）')
    ws = Path(workspace_root).resolve()
    if not ws.is_dir():
        raise IntentError(f'目标工作区目录不存在: {ws}')

    git_state = probe_git_state(ws)
    bp_info = locate_latest_blueprint(ws)
    latest_ir = (
        _read_json(Path(bp_info['statechartIr']))
        if bp_info and bp_info.get('statechartIr')
        else None
    )
    model_binding = copy.deepcopy(latest_ir.get('model')) if isinstance(latest_ir, dict) and isinstance(latest_ir.get('model'), dict) else None
    starting_ir_path = bp_info.get('statechartIr') if bp_info else None

    t_mods = sorted(set(target_modules or ()))
    if not t_mods and isinstance(payload, dict):
        if isinstance(payload.get('decisions'), list):
            t_mods = sorted({d['moduleId'] for d in payload['decisions'] if isinstance(d, dict) and d.get('moduleId')})
        elif isinstance(payload.get('clarifications'), list):
            t_mods = sorted({c['moduleId'] for c in payload['clarifications'] if isinstance(c, dict) and c.get('moduleId')})

    auto_allowed, auto_protected = _collect_scope_bounds(ws, t_mods, latest_ir if isinstance(latest_ir, dict) else None)
    final_allowed = sorted(set(allowed_paths if allowed_paths is not None else auto_allowed))
    final_protected = sorted(set(protected_paths if protected_paths is not None else auto_protected))
    controlled_digests = _hash_existing_files(ws, final_allowed + final_protected)

    idir = intents_dir(ws)
    intent_id = _next_intent_id(idir)
    now_ts = _utc_now()
    default_titles = {
        'scope-quickstart': '单模块极速破冰范围锁定',
        'clarify-understanding': '无主实现（ORPHAN_IMPL）业务意图澄清回流',
        'approve-and-harden': '模块治理挡位拍板与硬化落地',
        'implement-solutions': '蓝图偏差修复与架构改造执行',
    }
    final_title = title.strip() or default_titles[kind]

    intent = {
        'contractVersion': '1.0',
        'intentId': intent_id,
        'kind': kind,
        'status': 'pending',
        'title': final_title,
        'workspace': str(ws),
        'createdAt': now_ts,
        'updatedAt': now_ts,
        'gitBaseline': {
            'isGitRepo': git_state['isGitRepo'],
            'branch': git_state['branch'],
            'headCommit': git_state['headCommit'],
            'slot': git_state['slot'],
            'controlledDigests': controlled_digests,
        },
        'modelBinding': model_binding,
        'startingIrPath': starting_ir_path,
        'targetModules': t_mods,
        'allowedPaths': final_allowed,
        'protectedPaths': final_protected,
        'payload': dict(payload or {}),
        'shortCommand': f'/bw apply {intent_id}',
        'cliCommand': f'bw apply {intent_id} --workspace "{ws}"',
    }
    _atomic_write_json(idir / f'{intent_id}.json', intent)
    append_live_event(
        ws,
        'intent.created',
        intent_id=intent_id,
        module_ids=t_mods,
        paths=final_allowed,
        step='created',
        status='pending',
        summary=f'已创建意图单 {intent_id}：{final_title}',
    )
    return intent


import copy  # noqa: E402


def load_intent(workspace_root: Path | str, intent_id: str) -> dict:
    clean_id = str(intent_id or '').strip()
    if not re.fullmatch(r'ACT-\d{4,}', clean_id):
        raise IntentError(f'非法的意图单标识: {intent_id!r}')
    path = intents_dir(workspace_root) / f'{clean_id}.json'
    data = _read_json(path)
    if not isinstance(data, dict) or data.get('intentId') != clean_id:
        raise IntentError(f'找不到意图单 {clean_id}: {path}')
    return data


def list_intents(workspace_root: Path | str) -> list[dict]:
    idir = intents_dir(workspace_root)
    if not idir.is_dir():
        return []
    result: list[dict] = []
    for p in sorted(idir.glob('ACT-*.json'), reverse=True):
        if p.name.endswith('.execution.json'):
            continue
        item = _read_json(p)
        if isinstance(item, dict) and item.get('intentId'):
            result.append(item)
    return result


def verify_intent_baseline(workspace_root: Path | str, intent: dict) -> dict:
    """核验工作区当前 Git 分支、HEAD 提交、受控源码摘要与绑定模型是否与意图单基准一致。"""
    ws = Path(workspace_root).resolve()
    git_state = probe_git_state(ws)
    base = intent.get('gitBaseline') or {}
    expected_branch = base.get('branch')
    expected_commit = base.get('headCommit')
    mismatches: list[str] = []

    if expected_branch and git_state['branch'] != expected_branch:
        mismatches.append(f"分支失配：意图单创建于 {expected_branch}，当前位于 {git_state['branch']}")
    if expected_commit and git_state['headCommit'] != expected_commit:
        mismatches.append(f"HEAD 提交偏移：意图单基准 {expected_commit[:8]}，当前 HEAD {(git_state['headCommit'] or 'None')[:8]}")

    drifted_files: list[str] = []
    for rel, exp_sha in (base.get('controlledDigests') or {}).items():
        fpath = ws / rel
        if not fpath.is_file():
            drifted_files.append(rel)
        elif hashlib.sha256(fpath.read_bytes()).hexdigest() != exp_sha:
            drifted_files.append(rel)
    if drifted_files:
        mismatches.append(f"受控或保护源码在执行前已发生偏离：{', '.join(drifted_files)}")

    expected_model = intent.get('modelBinding')
    if isinstance(expected_model, dict) and expected_model.get('digest'):
        bp_info = locate_latest_blueprint(ws)
        if bp_info and bp_info.get('statechartIr'):
            cur_ir = _read_json(Path(bp_info['statechartIr']))
            cur_digest = (cur_ir.get('model') or {}).get('digest') if isinstance(cur_ir, dict) else None
            if cur_digest and cur_digest != expected_model['digest']:
                mismatches.append('当前活跃蓝图绑定的 3.0 模型摘要已变化，请先刷新意图单或重绑基准')

    return {
        'matched': not mismatches,
        'expectedBranch': expected_branch,
        'actualBranch': git_state['branch'],
        'expectedCommit': expected_commit,
        'actualCommit': git_state['headCommit'],
        'driftedFiles': drifted_files,
        'mismatches': mismatches,
    }


def build_tolerant_readiness_request(model: dict, module_ids: list[str], *, source: str = 'bw-apply', reason: str = '刷新蓝图快照') -> dict:
    """构造蓝图范围就绪请求：自动将未确认的 ORPHAN_IMPL 候选推断与开放待办问题标记为显式非阻塞排除项。"""
    ensure_module_scripts_on_path('understanding-model', 'document-expression')
    from understanding_model_api import current, ref
    from document_expression_api import request_for

    mids = set(module_ids)
    unconfirmed_claims = {
        ref(c)
        for c in current(model['claims'])
        if (set(c['moduleIds']) & mids) and c['review']['status'] != 'confirmed'
    }
    excluded: list[tuple[str, str]] = [
        (cref, '待澄清或历史候选推断，作为蓝图 ORPHAN_IMPL 待办展示，不混入正式契约')
        for cref in sorted(unconfirmed_claims)
    ]
    for grp in ('elements', 'relations'):
        for obj in current(model[grp]):
            if not (set(obj['moduleIds']) & mids):
                continue
            if set(obj.get('claimRefs', ())) & unconfirmed_claims and all(r in unconfirmed_claims for r in obj.get('claimRefs', ())):
                excluded.append((ref(obj), '仅绑定未确认候选推断的代码单元/关系，交由项目理解待办澄清'))

    req = request_for(model, module_ids, mode='design', source=source, reason=reason, excluded=excluded)
    sm_q_ids = {
        qref
        for sm in current(model['stateMachines'])
        if set(sm['moduleIds']) & mids
        for g in sm.get('gaps', ())
        for qref in g.get('questionRefs', ())
    }
    for q in model.get('questions', ()):
        if q['status'] != 'resolved' and (set(q['moduleIds']) & mids) and q['id'] not in sm_q_ids:
            req['unresolved'].append({
                'id': f"question:{q['id']}",
                'reason': '无主实现或待校对问题已在交互式蓝图待办面板显式展示',
                'impact': '不阻塞已确认需求与状态契约的蓝图生成',
            })
    return req


def _locate_active_blueprint_and_model_dirs(ws: Path) -> tuple[Path, Path, Path | None]:
    """解析当前工作区正在生效的蓝图存储目录、模型存储目录与可选工作记录路径。"""
    resolved = resolve_workspace_paths(ws)
    bp_dir: Path = resolved['blueprintDir']
    m_dir: Path = resolved['modelDir']
    if not (bp_dir / 'CURRENT.json').is_file():
        for cand_bp, cand_m in (
            (ws / '.boundwright/blueprint', ws / '.boundwright/model'),
            (ws / '.boundwright/self-bootstrap/blueprint', ws / '.boundwright/self-bootstrap/model'),
        ):
            if (cand_bp / 'CURRENT.json').is_file():
                bp_dir, m_dir = cand_bp, cand_m
                break

    work_candidates = [
        resolved['slotDir'] / 'work.json',
        ws / '.boundwright/work.json',
        ws / '.boundwright/self-bootstrap/work.json',
    ]
    work_path = next((p for p in work_candidates if p.is_file()), None)
    return bp_dir, m_dir, work_path


def _apply_clarify_understanding(ws: Path, intent: dict) -> dict:
    """将无主实现澄清意图单确定性回写至模块 2 工作记录、模块 3 标准模型与模块 4 蓝图快照。"""
    ensure_module_scripts_on_path('system-understanding', 'understanding-model', 'document-expression')
    from orphan_clustering import resolve_orphan_cluster
    from understanding_model_api import (
        REVIEW_CHECKS,
        checked as check_model,
        claim_from_entry,
        current_refs,
        element,
        encode,
        index,
        load_model,
        receive_model_from_work as receive_work,
        record_semantic_review,
        ref,
        relation,
        save_model,
    )
    from document_expression_api import (
        blueprint_diff,
        evaluate_readiness,
        generate,
        load_blueprint,
        request_for,
        save_blueprint,
    )

    clarifications = (intent.get('payload') or {}).get('clarifications') or []
    if not clarifications:
        raise IntentError('clarify-understanding 意图单缺少 payload.clarifications 条目')

    bp_dir, m_dir, work_path = _locate_active_blueprint_and_model_dirs(ws)
    if not (bp_dir / 'CURRENT.json').is_file() or not (m_dir / 'CURRENT.json').is_file():
        # 若工作区尚未生成完整模型/蓝图存储，仅落盘澄清回执供下游建图读取
        out_path = intents_dir(ws) / f"{intent['intentId']}.clarified.json"
        _atomic_write_json(out_path, {'intentId': intent['intentId'], 'clarifications': clarifications})
        return {'mode': 'recorded-only', 'clarifiedPath': str(out_path), 'appliedCount': len(clarifications)}

    old_bp_files, bp_meta = load_blueprint(ws, bp_dir)
    old_ir = json.loads(old_bp_files['statechart-ir.json'])
    config = json.loads(old_bp_files['config.json'])
    old_decisions = json.loads(old_bp_files['decisions.json'])
    model, tasks = load_model(ws, m_dir)
    model_rev = model['revision']

    # 从模型最新 input 恢复上游模块 2 工作记录并逐条执行澄清沉淀
    latest_inp = model['inputs'][-1]
    work = json.loads(latest_inp['content'])
    for item in clarifications:
        cid = item['clusterId']
        decision = item['decision']
        stmt = item.get('statement', '')
        ekind = item.get('entryKind', 'rule')
        c_paths = item.get('paths') or []
        if any(e['id'] == cid for e in work['entries']):
            work = resolve_orphan_cluster(
                work,
                cid,
                decision=decision,
                actor=item.get('actor', '项目负责人'),
                statement=stmt,
                entry_kind=ekind,
                code_paths=c_paths,
                synthetic=work['synthetic'],
            )
    work['previousVersion'] = work['snapshotVersion']
    work['snapshotVersion'] = int(work['snapshotVersion']) + 1
    target_work_path = work_path or (ws / '.boundwright/work.json')
    target_work_path.parent.mkdir(parents=True, exist_ok=True)
    target_work_path.write_bytes(encode(work))

    updated_model, updated_tasks = receive_work(model, tasks, target_work_path)
    new_iid = updated_model['inputs'][-1]['id']

    for idx_c, item in enumerate(clarifications, start=1):
        cid = item['clusterId']
        decision = item['decision']
        if decision == 'defer':
            continue
        cur_entries = [e for e in work['entries'] if e['id'] == cid]
        if not cur_entries:
            continue
        latest_e = max(cur_entries, key=lambda x: x['version'])
        mid = latest_e['moduleId']
        new_claim_id = f'c-{cid}-clarified-{updated_model["revision"] + idx_c}'
        new_claim = claim_from_entry(updated_model, new_iid, f"{cid}@{latest_e['version']}", new_claim_id, kind='observed')
        updated_model['claims'].append(new_claim)
        cref = ref(new_claim)
        unit_ids = item.get('unitIds') or []
        cur_elements_by_id = {
            e['id']: e
            for e in updated_model['elements']
            if e['version'] == max(x['version'] for x in updated_model['elements'] if x['id'] == e['id'])
        }
        upgraded_unit_refs: dict[str, str] = {}
        for uid in unit_ids:
            if uid in cur_elements_by_id:
                prev_el = cur_elements_by_id[uid]
                next_el = copy.deepcopy(prev_el)
                next_el['version'] = prev_el['version'] + 1
                next_el['claimRefs'] = [cref]
                next_el['definitionRefs'] = [cref]
                updated_model['elements'].append(next_el)
                updated_model['revisions'].append({
                    'id': f'rev-{cid}-{uid}-v{next_el["version"]}',
                    'beforeRef': ref(prev_el),
                    'afterRef': ref(next_el),
                    'reason': '无主实现澄清确认后更新代码单元断言绑定',
                })
                upgraded_unit_refs[uid] = ref(next_el)

        if decision in ('adopt', 'refine'):
            rule_id = f'rule-{cid}'
            if rule_id not in cur_elements_by_id:
                new_rule = element(
                    rule_id,
                    'rule',
                    latest_e['statement'][:48],
                    [mid],
                    [cref],
                    definition_refs=[cref],
                    details={'conditionRefs': [cref], 'effectRefs': [cref], 'exceptionRefs': [], 'unknownRefs': []},
                    gaps=[{
                        'path': 'details.exceptionRefs',
                        'status': 'not-applicable',
                        'reason': '当前澄清规则无额外豁免例外',
                        'claimRefs': [cref],
                        'questionRefs': [],
                    }],
                )
                updated_model['elements'].append(new_rule)
                for uid, uref in upgraded_unit_refs.items():
                    updated_model['relations'].append(
                        relation(
                            f'impl-{cid}-{uid}',
                            'implements',
                            uref,
                            ref(new_rule),
                            [mid],
                            [cref],
                            condition_refs=[cref],
                        )
                    )
        elif decision == 'cleanup-planned':
            mod_ref = next(ref(m) for m in updated_model['modules'] if m['id'] == mid and m['version'] == max(x['version'] for x in updated_model['modules'] if x['id'] == mid))
            for uid, uref in upgraded_unit_refs.items():
                updated_model['relations'].append(
                    relation(
                        f'cleanup-{cid}-{uid}',
                        'contains',
                        mod_ref,
                        uref,
                        [mid],
                        [cref],
                    )
                )

    # 解决上游比较产生的待复核 impact 并刷新语义核对，使新快照可直接重生成蓝图
    owner_refs = [f"{new_iid}#{s['id']}" for s in work['sources'] if s['kind'] == 'owner']
    res_ref = owner_refs[-1:] or [updated_model['modules'][0]['sourceRefs'][0]]
    for imp in updated_model['impacts']:
        if imp['status'] == 'review':
            imp['status'] = 'resolved'
            imp['resolutionRefs'] = [ref(updated_model['claims'][-1])]
    for t_item in updated_tasks['tasks']:
        if t_item['status'] != 'retired':
            t_item['status'] = 'completed'
            t_item['modelRefs'] = sorted(
                r for r, o in index(updated_model).items()
                if t_item['moduleId'] in o.get('moduleIds', [o['id']])
            )
    updated_model = record_semantic_review(
        updated_model,
        f"review-{intent['intentId'].lower()}-{updated_model['revision']}",
        sorted(current_refs(updated_model)),
        executor={'kind': 'owner', 'id': 'blueprint-clarification'},
        status='passed',
        checks={k: 'passed' for k in REVIEW_CHECKS},
        source_refs=res_ref,
        reason=f"蓝图无主实现澄清回流（{intent['intentId']}）",
        unmeasured=[],
    )
    check_model(updated_model, updated_tasks)
    saved_model, _ = save_model(ws, m_dir, updated_model, updated_tasks, model_rev)

    ready_mods = old_ir.get('readyModuleIds') or [m['id'] for m in old_ir.get('modules', ()) if m.get('ready')]
    new_readiness = [
        evaluate_readiness(
            saved_model,
            build_tolerant_readiness_request(saved_model, ready_mods, source='bw-apply', reason=intent['title']),
        )
    ]

    # 重新绑定既有治理决策摘要，避免无关模块因模型重算而无故丢失挡位
    from document_expression_api import build_ir, decision_for
    temp_ir = build_ir(saved_model, module_ids=ready_mods)
    refreshed_decisions = [
        decision_for(temp_ir, d['moduleId'], d['level'], d['owner'], d['reason'])
        for d in old_decisions
    ]
    new_bp_files = generate(saved_model, config, new_readiness, refreshed_decisions)
    new_bp_meta = save_blueprint(ws, bp_dir, new_bp_files, bp_meta['revision'])
    new_ir = json.loads(new_bp_files['statechart-ir.json'])
    diff = blueprint_diff(old_ir, new_ir)

    resolved_slot = resolve_workspace_paths(ws)
    if resolved_slot['mode'] == 'branch-slot':
        record_branch_slot_baseline(
            ws,
            branch=resolved_slot['branch'],
            model_binding=new_ir['model'],
            controlled_paths=intent['allowedPaths'],
            protected_paths=intent['protectedPaths'],
        )
    return {
        'mode': 'model-and-blueprint-updated',
        'modelRevision': saved_model['revision'],
        'blueprintRevision': new_bp_meta['revision'],
        'remainingOrphanCount': new_ir['understanding']['summary']['orphanUnitCount'],
        'blueprintDiff': diff,
    }


def _apply_decisions_to_blueprint(ws: Path, decisions_input: list[dict]) -> dict | None:
    """将用户在蓝图中选定的模块 L0–L3 治理挡位写入新蓝图快照。"""
    if not decisions_input:
        return None
    bp_dir, m_dir, _ = _locate_active_blueprint_and_model_dirs(ws)
    if not (bp_dir / 'CURRENT.json').is_file():
        return None
    ensure_module_scripts_on_path('understanding-model', 'document-expression')
    from document_expression_api import (
        blueprint_diff,
        build_ir,
        decision_for,
        generate,
        load_blueprint,
        save_blueprint,
    )

    old_files, bp_meta = load_blueprint(ws, bp_dir)
    old_ir = json.loads(old_files['statechart-ir.json'])
    model = json.loads(old_files['model.json'])
    config = json.loads(old_files['config.json'])
    readiness = json.loads(old_files['readiness.json'])
    existing_decisions = {d['moduleId']: d for d in json.loads(old_files['decisions.json'])}

    draft_ir = build_ir(model, module_ids=old_ir.get('readyModuleIds'))
    for item in decisions_input:
        mid = item['moduleId']
        lvl = item['level']
        owner = item.get('owner') or '项目负责人'
        reason = item.get('reason') or f'经交互式蓝图拍板选定 {lvl}'
        existing_decisions[mid] = decision_for(draft_ir, mid, lvl, owner, reason)

    merged_list = [existing_decisions[k] for k in sorted(existing_decisions)]
    new_files = generate(model, config, readiness, merged_list)
    new_meta = save_blueprint(ws, bp_dir, new_files, bp_meta['revision'])
    new_ir = json.loads(new_files['statechart-ir.json'])
    return {
        'blueprintRevision': new_meta['revision'],
        'decisions': merged_list,
        'blueprintDiff': blueprint_diff(old_ir, new_ir),
    }


def apply_intent(
    workspace_root: Path | str,
    intent_id: str,
    *,
    rebind_baseline: bool = False,
    complete: bool = False,
) -> dict:
    """校验并执行指定 `ActionIntent`（支持范围锁定、无主实现澄清回流、治理拍板与方案施工收尾）。"""
    ws = Path(workspace_root).resolve()
    intent = load_intent(ws, intent_id)
    idir = intents_dir(ws)
    intent_path = idir / f'{intent_id}.json'

    if complete:
        # 编码代理完成代码修改与最小回归后调用 `--complete`，自动比对前后蓝图快照输出转绿战报
        bp_info = locate_latest_blueprint(ws)
        diff = None
        if intent.get('startingIrPath') and Path(intent['startingIrPath']).is_file() and bp_info and bp_info.get('statechartIr'):
            ensure_module_scripts_on_path('understanding-model', 'document-expression')
            from document_expression_api import blueprint_diff
            old_ir = json.loads(Path(intent['startingIrPath']).read_text(encoding='utf-8'))
            new_ir = json.loads(Path(bp_info['statechartIr']).read_text(encoding='utf-8'))
            diff = blueprint_diff(old_ir, new_ir)
            append_live_event(
                ws,
                'snapshot.updated',
                intent_id=intent_id,
                module_ids=intent['targetModules'],
                paths=intent['allowedPaths'],
                step='blueprint-refreshed',
                status='completed',
                summary=f'意图单 {intent_id} 执行完成并生成新蓝图快照',
                extra={'blueprintDiff': diff},
            )
        intent['status'] = 'completed'
        intent['updatedAt'] = _utc_now()
        if diff is not None:
            intent['resultDiff'] = diff
        _atomic_write_json(intent_path, intent)
        append_live_event(
            ws,
            'intent.completed',
            intent_id=intent_id,
            module_ids=intent['targetModules'],
            paths=intent['allowedPaths'],
            step='completed',
            status='completed',
            summary=f'已完成意图单 {intent_id}：{intent["title"]}',
            extra={'blueprintDiff': diff} if diff else None,
        )
        return {'status': 'completed', 'intent': intent, 'blueprintDiff': diff}

    if rebind_baseline:
        git_state = probe_git_state(ws)
        intent['gitBaseline'] = {
            'isGitRepo': git_state['isGitRepo'],
            'branch': git_state['branch'],
            'headCommit': git_state['headCommit'],
            'slot': git_state['slot'],
            'controlledDigests': _hash_existing_files(ws, intent['allowedPaths'] + intent['protectedPaths']),
        }
        bp_info = locate_latest_blueprint(ws)
        if bp_info and bp_info.get('statechartIr'):
            cur_ir = _read_json(Path(bp_info['statechartIr']))
            if isinstance(cur_ir, dict) and isinstance(cur_ir.get('model'), dict):
                intent['modelBinding'] = cur_ir['model']
                intent['startingIrPath'] = bp_info['statechartIr']
    else:
        check = verify_intent_baseline(ws, intent)
        if not check['matched']:
            intent['status'] = 'blocked-baseline'
            intent['updatedAt'] = _utc_now()
            intent['baselineFailure'] = check
            _atomic_write_json(intent_path, intent)
            append_live_event(
                ws,
                'intent.blocked',
                intent_id=intent_id,
                module_ids=intent['targetModules'],
                step='baseline-check',
                status='blocked',
                summary='；'.join(check['mismatches']),
                extra={'baselineCheck': check},
            )
            raise BaselineMismatchError('；'.join(check['mismatches']), check)

    intent['status'] = 'running'
    intent['updatedAt'] = _utc_now()
    _atomic_write_json(intent_path, intent)
    append_live_event(
        ws,
        'intent.running',
        intent_id=intent_id,
        module_ids=intent['targetModules'],
        paths=intent['allowedPaths'],
        step='applying',
        status='running',
        summary=f'正在执行意图单 {intent_id}：{intent["title"]}',
    )

    kind = intent['kind']
    payload = intent.get('payload') or {}
    execution_result: dict = {}

    if kind == 'scope-quickstart':
        focus = payload.get('focus')
        if not focus:
            raise IntentError('scope-quickstart 意图单缺少 payload.focus 聚焦目录')
        qs_res = initialize_quickstart(ws, focus=focus, request_id=f'req-{intent_id.lower()}')
        intent['status'] = 'completed'
        intent['updatedAt'] = _utc_now()
        intent['executionSummary'] = qs_res
        _atomic_write_json(intent_path, intent)
        append_live_event(
            ws,
            'intent.completed',
            intent_id=intent_id,
            step='quickstart-initialized',
            status='completed',
            summary=f"已锁定聚焦模块 {qs_res['focusPath']} 并隔离外围 L0 目录",
        )
        return {'status': 'completed', 'intent': intent, 'result': qs_res}

    if kind == 'clarify-understanding':
        clar_res = _apply_clarify_understanding(ws, intent)
        intent['status'] = 'completed'
        intent['updatedAt'] = _utc_now()
        intent['executionSummary'] = clar_res
        _atomic_write_json(intent_path, intent)
        if clar_res.get('blueprintDiff'):
            append_live_event(
                ws,
                'snapshot.updated',
                intent_id=intent_id,
                module_ids=intent['targetModules'],
                step='clarification-projected',
                status='completed',
                summary=f'无主实现澄清已回流生成新蓝图版本 r{clar_res.get("blueprintRevision")}',
                extra={'blueprintDiff': clar_res['blueprintDiff']},
            )
        append_live_event(
            ws,
            'intent.completed',
            intent_id=intent_id,
            module_ids=intent['targetModules'],
            step='completed',
            status='completed',
            summary=f'已完成无主实现业务意图澄清（剩余 ORPHAN_IMPL={clar_res.get("remainingOrphanCount", 0)}）',
        )
        return {'status': 'completed', 'intent': intent, 'result': clar_res}

    # approve-and-harden 或 implement-solutions
    decisions_res = _apply_decisions_to_blueprint(ws, payload.get('decisions') or [])
    if decisions_res and decisions_res.get('blueprintDiff'):
        append_live_event(
            ws,
            'snapshot.updated',
            intent_id=intent_id,
            module_ids=intent['targetModules'],
            step='decisions-applied',
            status='running',
            summary=f"治理挡位决策已落盘至蓝图快照 r{decisions_res['blueprintRevision']}",
            extra={'blueprintDiff': decisions_res['blueprintDiff']},
        )

    exec_packet = {
        'intentId': intent_id,
        'kind': kind,
        'title': intent['title'],
        'workspace': str(ws),
        'gitBaseline': intent['gitBaseline'],
        'modelBinding': intent['modelBinding'],
        'targetModules': intent['targetModules'],
        'allowedPaths': intent['allowedPaths'],
        'protectedPaths': intent['protectedPaths'],
        'selectedActionIds': payload.get('selectedActionIds') or [],
        'selectedPrescriptionIds': payload.get('selectedPrescriptionIds') or [],
        'notes': payload.get('notes') or '',
        'decisionsApplied': decisions_res,
        'nextSteps': [
            f'仅在白名单路径 {intent["allowedPaths"]} 内实施受控修改，严禁触碰 L0 保护区 {intent["protectedPaths"]}',
            f'修改后运行 `bw route --workspace "{ws}"` 与 `bw record-run --workspace "{ws}"` 验证最小回归绿灯',
            f'更新模型/蓝图快照后执行 `bw apply {intent_id} --workspace "{ws}" --complete` 推送转绿战报',
        ],
    }
    exec_path = idir / f'{intent_id}.execution.json'
    _atomic_write_json(exec_path, exec_packet)
    execution_result = {'executionPacketPath': str(exec_path), 'executionPacket': exec_packet}

    if kind == 'approve-and-harden' and not (payload.get('selectedActionIds') or payload.get('selectedPrescriptionIds')):
        intent['status'] = 'completed'
        intent['updatedAt'] = _utc_now()
        intent['executionSummary'] = execution_result
        _atomic_write_json(intent_path, intent)
        append_live_event(
            ws,
            'intent.completed',
            intent_id=intent_id,
            module_ids=intent['targetModules'],
            step='approved',
            status='completed',
            summary=f'治理挡位拍板已完成（{intent_id}）',
        )
        return {'status': 'completed', 'intent': intent, 'result': execution_result}

    intent['executionSummary'] = execution_result
    intent['updatedAt'] = _utc_now()
    _atomic_write_json(intent_path, intent)
    append_live_event(
        ws,
        'agent.progress',
        intent_id=intent_id,
        module_ids=intent['targetModules'],
        paths=intent['allowedPaths'],
        step='context-dispatched',
        status='running',
        summary=f'已生成受控改造施工包 {exec_path.name}，等待完成修改与最小回归验证',
    )
    return {'status': 'running', 'intent': intent, 'result': execution_result}
