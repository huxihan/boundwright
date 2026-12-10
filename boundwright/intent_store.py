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
from .quickstart import QuickstartError, initialize_quickstart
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
RATIONALE_DECISIONS = (
    'confirm',
    'refine',
    'adopt-doc',
    'adopt-code',
    'defer',
)
RATIONALE_CHANNELS = ('ui', 'conversation')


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


def _ir_rationale_targets(latest_ir: dict | None) -> tuple[set[str], dict[str, list[str]]]:
    """从最新蓝图 IR 提取冲突态脉络目标集合及 targetId -> moduleIds 映射。"""
    conflicts: set[str] = set()
    target_modules: dict[str, list[str]] = {}
    if not isinstance(latest_ir, dict):
        return conflicts, target_modules
    rat = ((latest_ir.get('understanding') or {}).get('rationale')) or {}
    all_mids = [str(m['id']) for m in latest_ir.get('modules', ()) if isinstance(m, dict) and m.get('id')]
    proj = rat.get('project') or {}
    for k in ('problem', 'approach', 'design'):
        layer = proj.get(k)
        if isinstance(layer, dict) and layer.get('targetId'):
            tid = str(layer['targetId'])
            target_modules[tid] = list(all_mids)
            if layer.get('status') == 'conflict':
                conflicts.add(tid)
    for mod in rat.get('modules') or ():
        if not isinstance(mod, dict) or not mod.get('moduleId'):
            continue
        mid = str(mod['moduleId'])
        for k in ('requirement', 'solution', 'design'):
            layer = mod.get(k)
            if isinstance(layer, dict) and layer.get('targetId'):
                tid = str(layer['targetId'])
                target_modules[tid] = [mid]
                if layer.get('status') == 'conflict':
                    conflicts.add(tid)
    return conflicts, target_modules


def _validate_clarify_payload(payload: dict | None, *, latest_ir: dict | None = None) -> tuple[list[dict], list[dict]]:
    """校验 clarify-understanding 载荷（支持 clarifications 与 rationaleDecisions，至少含一类）。"""
    if not isinstance(payload, dict):
        raise IntentError('clarify-understanding 意图单缺少有效 payload 对象')
    raw_clar = payload.get('clarifications')
    raw_rat = payload.get('rationaleDecisions')
    if raw_clar is not None and not isinstance(raw_clar, list):
        raise IntentError('payload.clarifications 必须为数组')
    if raw_rat is not None and not isinstance(raw_rat, list):
        raise IntentError('payload.rationaleDecisions 必须为数组')
    clarifications = list(raw_clar or ())
    rationale_decisions = list(raw_rat or ())
    if not clarifications and not rationale_decisions:
        raise IntentError('clarify-understanding 意图单须至少包含 payload.clarifications 或 payload.rationaleDecisions 条目')

    default_channel = payload.get('channel')
    if default_channel is not None and default_channel not in RATIONALE_CHANNELS:
        raise IntentError(f'不支持的设计脉络确认通道: {default_channel!r}')

    ir_conflicts, _ = _ir_rationale_targets(latest_ir)
    for idx, item in enumerate(rationale_decisions):
        if not isinstance(item, dict):
            raise IntentError(f'payload.rationaleDecisions[{idx}] 必须为对象')
        tid = str(item.get('targetId') or '').strip()
        if not tid:
            raise IntentError(f'payload.rationaleDecisions[{idx}] 缺少 targetId')
        dec = str(item.get('decision') or '').strip()
        if dec not in RATIONALE_DECISIONS:
            raise IntentError(
                f"不支持的设计脉络决策类型: {dec!r}（可选: {', '.join(RATIONALE_DECISIONS)}）"
            )
        ch = item.get('channel') or default_channel
        if ch is not None and ch not in RATIONALE_CHANNELS:
            raise IntentError(f'不支持的设计脉络确认通道: {ch!r}')
        owner_reply = str(item.get('ownerReply') or '').strip()
        # 对话通道决策（显式 channel=conversation，或需 AI 归纳的 refine / adopt-doc / adopt-code）必须附负责人原话
        if (ch == 'conversation' or dec in ('refine', 'adopt-doc', 'adopt-code')) and not owner_reply:
            raise IntentError(
                f'对话通道的设计脉络决策（{tid}: {dec}）必须附带负责人原话 ownerReply'
            )
        if dec == 'refine' and not str(item.get('statement') or '').strip():
            raise IntentError(f'脉络项 {tid} 的 refine 决策必须提供修正后的陈述 statement')
        if dec == 'confirm' and tid in ir_conflicts:
            raise IntentError(
                f'脉络项 {tid} 存在文档与代码冲突，不支持直接 confirm，须经对齐判定 adopt-doc 或 adopt-code'
            )
    return clarifications, rationale_decisions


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
    if kind == 'clarify-understanding':
        _validate_clarify_payload(payload, latest_ir=latest_ir if isinstance(latest_ir, dict) else None)

    model_binding = copy.deepcopy(latest_ir.get('model')) if isinstance(latest_ir, dict) and isinstance(latest_ir.get('model'), dict) else None
    starting_ir_path = bp_info.get('statechartIr') if bp_info else None

    t_mods = sorted(set(target_modules or ()))
    if not t_mods and isinstance(payload, dict):
        inferred_mods: set[str] = set()
        if isinstance(payload.get('decisions'), list):
            inferred_mods.update(d['moduleId'] for d in payload['decisions'] if isinstance(d, dict) and d.get('moduleId'))
        if isinstance(payload.get('clarifications'), list):
            inferred_mods.update(c['moduleId'] for c in payload['clarifications'] if isinstance(c, dict) and c.get('moduleId'))
        if isinstance(payload.get('rationaleDecisions'), list):
            _, target_mod_map = _ir_rationale_targets(latest_ir if isinstance(latest_ir, dict) else None)
            for item in payload['rationaleDecisions']:
                if not isinstance(item, dict):
                    continue
                if item.get('moduleId'):
                    inferred_mods.add(str(item['moduleId']))
                tid = str(item.get('targetId') or '').strip()
                inferred_mods.update(target_mod_map.get(tid, ()))
        t_mods = sorted(inferred_mods)

    auto_allowed, auto_protected = _collect_scope_bounds(ws, t_mods, latest_ir if isinstance(latest_ir, dict) else None)
    final_allowed = sorted(set(allowed_paths if allowed_paths is not None else auto_allowed))
    final_protected = sorted(set(protected_paths if protected_paths is not None else auto_protected))
    controlled_digests = _hash_existing_files(ws, final_allowed + final_protected)

    idir = intents_dir(ws)
    intent_id = _next_intent_id(idir)
    now_ts = _utc_now()
    has_rationale_only = bool(
        kind == 'clarify-understanding'
        and isinstance(payload, dict)
        and payload.get('rationaleDecisions')
        and not payload.get('clarifications')
    )
    default_titles = {
        'scope-quickstart': '单模块极速破冰范围锁定',
        'clarify-understanding': (
            '设计脉络确认与三方对账回流' if has_rationale_only else '无主实现（ORPHAN_IMPL）业务意图澄清回流'
        ),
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
                mismatches.append('当前活跃蓝图绑定的模型摘要已变化，请先刷新意图单或重绑基准')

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
    from document_expression_api import rationale_scope, request_for

    mids = set(module_ids)
    rat_scope = rationale_scope(model)
    unconfirmed_claims = {
        ref(c)
        for c in current(model['claims'])
        if ref(c) not in rat_scope and (set(c['moduleIds']) & mids) and c['review']['status'] != 'confirmed'
    }
    excluded: list[tuple[str, str]] = [
        (cref, '待澄清或历史候选推断，作为蓝图 ORPHAN_IMPL 待办展示，不混入正式契约')
        for cref in sorted(unconfirmed_claims)
    ]
    for grp in ('elements', 'relations'):
        for obj in current(model[grp]):
            if ref(obj) in rat_scope or not (set(obj['moduleIds']) & mids):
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


def _ownership_unit_map(model: dict) -> dict[str, tuple[str, dict]]:
    own = model.get('codeOwnership') or {}
    units: dict[str, tuple[str, dict]] = {}
    for bucket in ('owned', 'sharedInfra', 'entangledDrift'):
        for u in own.get(bucket) or ():
            if isinstance(u, dict) and u.get('id'):
                units[str(u['id'])] = (bucket, u)
    return units


def _prepare_rationale_work_updates(
    model: dict,
    work: dict,
    rationale_decisions: list[dict],
    *,
    model_rev: int,
) -> list[dict]:
    """在 `receive_work` 之前校验并把设计脉络决策写入模块 2 `work` 记录，返回供模型层回写的执行计划。"""
    from understanding_model_api import current, ref
    from document_expression_api import rationale_only_claim_refs

    if not rationale_decisions:
        return []

    cur_rationale = {
        e['id']: e
        for e in current(model['elements'])
        if e.get('kind') == 'rationale'
    }
    cur_claims = {c['id']: c for c in current(model['claims'])}
    claims_by_ref = {ref(c): c for c in model['claims']}
    own_units = _ownership_unit_map(model)
    rat_only_refs = rationale_only_claim_refs(model)
    shared_entry_ids = {
        b['entryRef'].split('@', 1)[0]
        for c in current(model['claims'])
        if ref(c) not in rat_only_refs
        for b in c.get('basis', ())
    }

    # 先完整校验所有决策，确保任一非法输入都不会污染 work/model
    for item in rationale_decisions:
        tid = str(item['targetId']).strip()
        dec = str(item['decision']).strip()
        if tid not in cur_rationale:
            raise IntentError(f'找不到设计脉络目标元素: {tid}')
        el = cur_rationale[tid]
        conflict_refs = list((el.get('details') or {}).get('conflictClaimRefs') or ())
        if dec == 'confirm' and conflict_refs:
            raise IntentError(
                f'脉络项 {tid} 存在文档与代码冲突，不支持直接 confirm，须经对齐判定 adopt-doc 或 adopt-code'
            )
        if dec == 'adopt-doc' and not conflict_refs and not el.get('claimRefs'):
            raise IntentError(f'脉络项 {tid} 缺少可采信的文档陈述')
        for uid in item.get('cleanupUnitIds') or ():
            if str(uid) not in own_units:
                raise IntentError(f'找不到待清理代码单元: {uid}')

    def _latest_work_entry(eid: str) -> dict | None:
        cands = [e for e in work['entries'] if e['id'] == eid]
        return max(cands, key=lambda x: x['version']) if cands else None

    val_rank = {'current': 0, 'not-revalidated': 1, 'unknown': 2, 'stale': 3}
    work_sources = {s['id']: s for s in work['sources']}
    stamp = _utc_now()
    ops: list[dict] = []

    def _ensure_confirmed_entry(
        old_cl: dict,
        *,
        src_id: str,
        layer: str,
        scope: str,
        mids: list[str],
        new_stmt: str | None,
        idx_tag: str,
    ) -> str:
        dedicated_e: dict | None = None
        if old_cl.get('basis'):
            cand_eid = old_cl['basis'][0]['entryRef'].split('@', 1)[0]
            cand_e = _latest_work_entry(cand_eid)
            if cand_e is not None and (cand_e['kind'] in ('solution', 'design') or cand_eid not in shared_entry_ids):
                dedicated_e = cand_e

        orig_src_ids = [
            r.split('#', 1)[-1]
            for r in old_cl.get('sourceRefs', ())
            if r.split('#', 1)[-1] in work_sources
            and work_sources[r.split('#', 1)[-1]]['validity']['status'] != 'stale'
        ]
        if dedicated_e is not None:
            if new_stmt is None and dedicated_e['validity']['status'] != 'stale':
                dedicated_e['sourceRefs'] = list(dict.fromkeys([*dedicated_e['sourceRefs'], src_id]))
                dedicated_e['review'] = {
                    'status': 'confirmed',
                    'sourceRefs': list(dict.fromkeys([*dedicated_e['review']['sourceRefs'], src_id])),
                }
                return ref(dedicated_e)
            next_e = copy.deepcopy(dedicated_e)
            next_e['version'] = dedicated_e['version'] + 1
            if new_stmt is not None:
                next_e['statement'] = new_stmt
            next_e['sourceRefs'] = list(dict.fromkeys([*orig_src_ids, src_id]))
            next_e['review'] = {'status': 'confirmed', 'sourceRefs': [src_id]}
            next_e['freezeRefs'] = []
            all_refs = (
                next_e['sourceRefs']
                + next_e['implementation']['sourceRefs']
                + next_e['usage']['sourceRefs']
                + next_e['planning']['sourceRefs']
            )
            worst = max(
                (work_sources[s] for s in all_refs if s in work_sources),
                key=lambda s: val_rank[s['validity']['status']],
                default=None,
            )
            next_e['validity'] = (
                copy.deepcopy(worst['validity'])
                if worst and worst['validity']['status'] != 'current'
                else {'status': 'current', 'reason': ''}
            )
            work['entries'].append(next_e)
            work['revisions'].append({
                'id': f"wrev-{dedicated_e['id']}-v{next_e['version']}-{idx_tag}",
                'beforeRefs': [ref(dedicated_e)],
                'afterRefs': [ref(next_e)],
                'sourceRefs': [src_id],
                'reason': '负责人在设计脉络对齐中修正或确认陈述',
                'impactRefs': [],
            })
            return ref(next_e)

        eid = f"re-{old_cl['id']}"
        prev_e = _latest_work_entry(eid)
        ekind = 'solution' if layer == 'solution' else ('design' if layer == 'design' else 'purpose')
        raw_impl_srcs = [
            r.split('#', 1)[-1]
            for r in old_cl['implementation'].get('sourceRefs', ())
            if r.split('#', 1)[-1] in work_sources
            and work_sources[r.split('#', 1)[-1]]['validity']['status'] != 'stale'
        ]
        keep_impl = old_cl['implementation'].get('value') is not None and bool(raw_impl_srcs) and new_stmt is None
        impl_u = (
            {
                'value': old_cl['implementation']['value'],
                'reason': '',
                'sourceRefs': raw_impl_srcs,
                'scope': old_cl['implementation']['scope'],
                'date': old_cl['implementation']['date'],
            }
            if keep_impl
            else {
                'value': None,
                'reason': '设计脉络陈述由负责人确认',
                'sourceRefs': [],
                'scope': old_cl['scope'],
                'date': stamp,
            }
        )
        e_srcs = list(dict.fromkeys([*orig_src_ids, src_id]))
        worst = max(
            (work_sources[s] for s in [*e_srcs, *raw_impl_srcs] if s in work_sources),
            key=lambda s: val_rank[s['validity']['status']],
            default=None,
        )
        new_e = {
            'id': eid,
            'version': (prev_e['version'] + 1) if prev_e else 1,
            'moduleId': mids[0] if scope == 'module' else None,
            'kind': ekind,
            'statement': new_stmt if new_stmt is not None else old_cl['statement'],
            'scope': old_cl['scope'],
            'sourceRefs': e_srcs,
            'implementation': impl_u,
            'usage': {'value': None, 'reason': '设计脉络不单独统计生产运行态', 'sourceRefs': [], 'scope': old_cl['scope'], 'date': stamp},
            'planning': {'value': None, 'reason': '非未实现规划需求', 'sourceRefs': [], 'scope': old_cl['scope'], 'date': stamp},
            'review': {'status': 'confirmed', 'sourceRefs': [src_id]},
            'validity': (
                copy.deepcopy(worst['validity'])
                if worst and worst['validity']['status'] != 'current'
                else {'status': 'current', 'reason': ''}
            ),
            'freezeRefs': [],
            'relatedEntryRefs': [],
            'relatedModuleIds': [] if scope == 'module' else list(mids),
        }
        work['entries'].append(new_e)
        if prev_e is not None:
            work['revisions'].append({
                'id': f"wrev-{eid}-v{new_e['version']}-{idx_tag}",
                'beforeRefs': [ref(prev_e)],
                'afterRefs': [ref(new_e)],
                'sourceRefs': [src_id],
                'reason': '负责人在设计脉络对齐中更新陈述',
                'impactRefs': [],
            })
        return ref(new_e)

    for idx_r, item in enumerate(rationale_decisions, start=1):
        tid = str(item['targetId']).strip()
        dec = str(item['decision']).strip()
        el = cur_rationale[tid]
        det = el.get('details') or {}
        scope = str(det['scope'])
        layer = str(det['layer'])
        mids = list(el['moduleIds'])
        actor = str(item.get('actor') or '项目负责人').strip() or '项目负责人'
        owner_reply = str(item.get('ownerReply') or '').strip()
        src_id = f'owner-rationale-r{model_rev}-{idx_r}'

        el_claim_objs = [
            claims_by_ref[r]
            for r in [*el.get('claimRefs', ()), *det.get('conflictClaimRefs', ())]
            if r in claims_by_ref
        ]
        el_entry_ids = {
            b['entryRef'].split('@', 1)[0]
            for cl in el_claim_objs
            for b in cl.get('basis', ())
        }

        if dec == 'defer':
            defer_reason = str(item.get('reason') or item.get('statement') or owner_reply or '负责人暂不确定，保持待确认').strip()
            src_stmt = f"暂缓确认脉络 {el['name']}：{defer_reason}"
            if owner_reply and owner_reply not in src_stmt:
                src_stmt += f'｜负责人原话：{owner_reply}'
            src_obj = {
                'id': src_id,
                'kind': 'owner',
                'actor': actor,
                'date': stamp,
                'scope': el['name'],
                'statement': src_stmt,
                'representation': 'summary' if owner_reply else 'original',
                'synthetic': bool(work['synthetic']),
                'intent': 'report',
                'validity': {'status': 'current', 'reason': ''},
                'inputRef': None,
                'sourceRefs': [],
            }
            work['sources'].append(src_obj)
            work_sources[src_id] = src_obj

            matched_q = next(
                (
                    q for q in work['questions']
                    if q['status'] != 'resolved'
                    and ({r.split('@', 1)[0] for r in q.get('entryRefs', ())} & el_entry_ids or q['id'] == f'q-defer-{tid}')
                ),
                None,
            )
            if matched_q is not None:
                matched_q['status'] = 'deferred'
                matched_q['statusReason'] = defer_reason
                matched_q['resolutionSourceRefs'] = list(dict.fromkeys([*matched_q.get('resolutionSourceRefs', ()), src_id]))
            else:
                work['questions'].append({
                    'id': f'q-defer-{tid}',
                    'question': f"设计脉络「{el['name']}」待确认",
                    'reason': defer_reason,
                    'impact': '保持原待确认状态，不改变现有模型结论',
                    'neededFrom': '项目负责人',
                    'scope': el['name'],
                    'next': '待负责人后续对齐确认',
                    'route': 'owner',
                    'moduleIds': list(mids),
                    'entryRefs': [ref(e) for eid in sorted(el_entry_ids) for e in [_latest_work_entry(eid)] if e is not None],
                    'sourceRefs': [src_id],
                    'relatedQuestionIds': [],
                    'answer': {'value': None, 'reason': defer_reason, 'sourceRefs': [src_id], 'scope': el['name'], 'date': stamp},
                    'status': 'deferred',
                    'statusReason': defer_reason,
                    'resolutionSourceRefs': [src_id],
                })
            ops.append({'decision': 'defer', 'targetId': tid})
            continue

        new_stmt = str(item.get('statement') or '').strip() if dec == 'refine' else None
        summary_txt = new_stmt or (claims_by_ref[el['claimRefs'][0]]['statement'] if el.get('claimRefs') else el['name'])
        src_stmt = (
            f'AI 归纳负责人脉络决策（{dec}）：{summary_txt}｜负责人原话：{owner_reply}'
            if owner_reply
            else f'负责人在蓝图中一键确认设计脉络：{summary_txt}'
        )
        src_obj = {
            'id': src_id,
            'kind': 'owner',
            'actor': actor,
            'date': stamp,
            'scope': el['name'],
            'statement': src_stmt,
            'representation': 'summary' if owner_reply else 'original',
            'synthetic': bool(work['synthetic']),
            'intent': 'confirm',
            'validity': {'status': 'current', 'reason': ''},
            'inputRef': None,
            'sourceRefs': [],
        }
        work['sources'].append(src_obj)
        work_sources[src_id] = src_obj

        adopted_refs = list(el.get('claimRefs') or ())
        conflict_refs = list(det.get('conflictClaimRefs') or ())
        if dec == 'adopt-doc':
            chosen_refs = conflict_refs or adopted_refs
            stale_claim_targets: list[str] = []
        elif dec == 'adopt-code':
            chosen_refs = adopted_refs
            stale_claim_targets = list(conflict_refs)
        elif dec == 'refine':
            chosen_refs = adopted_refs[:1]
            stale_claim_targets = list(conflict_refs) if item.get('staleDocPaths') else []
        else:  # confirm
            chosen_refs = adopted_refs
            stale_claim_targets = []

        confirmed_plan: list[tuple[str, str, str | None]] = []
        for cref in chosen_refs:
            cl_id = cref.split('@', 1)[0]
            old_cl = cur_claims[cl_id]
            eref = _ensure_confirmed_entry(
                old_cl,
                src_id=src_id,
                layer=layer,
                scope=scope,
                mids=mids,
                new_stmt=new_stmt,
                idx_tag=str(idx_r),
            )
            confirmed_plan.append((cl_id, eref, new_stmt))

        stale_reason = f"负责人判定文档过期：{owner_reply or '现行实现已变更'}"
        stale_claim_ids: list[str] = []
        for dref in stale_claim_targets:
            doc_id = dref.split('@', 1)[0]
            stale_claim_ids.append(doc_id)
            doc_cl = cur_claims[doc_id]
            if doc_cl.get('basis'):
                de_id = doc_cl['basis'][0]['entryRef'].split('@', 1)[0]
                de = _latest_work_entry(de_id)
                if de is not None and de_id not in shared_entry_ids:
                    de['validity'] = {'status': 'stale', 'reason': stale_reason}

        extra_stale_entries: list[tuple[str, str]] = []
        explicit_stale_paths = [str(p).strip() for p in (item.get('staleDocPaths') or ()) if str(p).strip()]
        covered_doc_parts: list[str] = []
        for cid in stale_claim_ids:
            covered_doc_parts.append(cur_claims[cid]['statement'])
            for sref in cur_claims[cid].get('sourceRefs', ()):
                s_obj = work_sources.get(sref.split('#', 1)[-1])
                if s_obj:
                    covered_doc_parts.extend([s_obj.get('scope', ''), s_obj.get('statement', '')])
        covered_doc_text = ' '.join(covered_doc_parts)
        for p_idx, doc_path in enumerate(explicit_stale_paths, start=1):
            # 若工作记录中已有指向该文档路径的调查来源且未被现行有效条目使用，同步标为 stale
            for s in work['sources']:
                if s['kind'] == 'investigation' and (doc_path in s.get('scope', '') or doc_path in s.get('statement', '')):
                    used_elsewhere = any(
                        s['id'] in (e['sourceRefs'] + e['implementation']['sourceRefs'])
                        for e in work['entries']
                        if e['validity']['status'] != 'stale'
                    )
                    if not used_elsewhere:
                        s['validity'] = {'status': 'stale', 'reason': stale_reason}
            if doc_path in covered_doc_text and stale_claim_ids:
                continue
            se_id = f'stale-doc-r{model_rev}-{idx_r}-{p_idx}'
            ekind = 'solution' if layer == 'solution' else 'design'
            work['entries'].append({
                'id': se_id,
                'version': 1,
                'moduleId': mids[0] if scope == 'module' else None,
                'kind': ekind,
                'statement': f'过期文档 `{doc_path}`：已由负责人判定过期并隔离',
                'scope': doc_path,
                'sourceRefs': [src_id],
                'implementation': {'value': None, 'reason': '已判定为过期文档声称', 'sourceRefs': [], 'scope': doc_path, 'date': stamp},
                'usage': {'value': None, 'reason': '过期文档不再采信', 'sourceRefs': [], 'scope': doc_path, 'date': stamp},
                'planning': {'value': None, 'reason': '待清理工作包更新或移除文档', 'sourceRefs': [], 'scope': doc_path, 'date': stamp},
                'review': {'status': 'proposed', 'sourceRefs': []},
                'validity': {'status': 'stale', 'reason': f'{stale_reason}（{doc_path}）'},
                'freezeRefs': [],
                'relatedEntryRefs': [],
                'relatedModuleIds': [] if scope == 'module' else list(mids),
            })
            extra_stale_entries.append((f'rc-{se_id}', f'{se_id}@1'))

        # 对已被标为 stale 的条目，若其独占调查来源未被任何现行条目或解释来源引用，也将该调查来源标为 stale
        live_used_srcs = {
            r
            for e in work['entries']
            if e['validity']['status'] != 'stale'
            for r in (e['sourceRefs'] + e['implementation']['sourceRefs'] + e['usage']['sourceRefs'] + e['planning']['sourceRefs'])
        } | {
            r
            for s in work['sources']
            if s['kind'] == 'interpretation' and s['validity']['status'] != 'stale'
            for r in s.get('sourceRefs', ())
        }
        for cid in stale_claim_ids:
            for sref in cur_claims[cid].get('sourceRefs', ()):
                raw_sid = sref.split('#', 1)[-1]
                s_obj = work_sources.get(raw_sid)
                if s_obj and s_obj['kind'] == 'investigation' and raw_sid not in live_used_srcs:
                    s_obj['validity'] = {'status': 'stale', 'reason': stale_reason}

        cleanup_entries: list[tuple[str, str, str, list[str]]] = []
        for uid in item.get('cleanupUnitIds') or ():
            uid_s = str(uid)
            bucket, unit = own_units[uid_s]
            u_mid = (
                unit['moduleId']
                if bucket == 'owned'
                else ([m for m in unit.get('moduleIds', ()) if m in mids] or list(unit.get('moduleIds', ())) or mids)[0]
            )
            u_paths = list(unit.get('paths') or ())
            ce_id = f'cleanup-rationale-{uid_s}-r{model_rev}-{idx_r}'
            work['entries'].append({
                'id': ce_id,
                'version': 1,
                'moduleId': u_mid,
                'kind': 'plan',
                'statement': f"历史废弃待清理：代码单元 {uid_s}（{', '.join(u_paths) or uid_s}）属于旧方案残留，待清理",
                'scope': el['name'],
                'sourceRefs': [src_id],
                'implementation': {
                    'value': None,
                    'reason': f"保留旧方案残留代码定位：{', '.join(u_paths) or uid_s}",
                    'sourceRefs': [],
                    'scope': el['name'],
                    'date': stamp,
                },
                'usage': {'value': '已判定为旧方案遗留，待清理', 'reason': '', 'sourceRefs': [src_id], 'scope': el['name'], 'date': stamp},
                'planning': {'value': '计划下线清理旧方案残留实现', 'reason': '', 'sourceRefs': [src_id], 'scope': el['name'], 'date': stamp},
                'review': {'status': 'confirmed', 'sourceRefs': [src_id]},
                'validity': {'status': 'current', 'reason': ''},
                'freezeRefs': [],
                'relatedEntryRefs': [],
                'relatedModuleIds': [],
            })
            cleanup_entries.append((uid_s, u_mid, f'{ce_id}@1', u_paths))

        for q in work['questions']:
            if q['status'] != 'resolved' and ({r.split('@', 1)[0] for r in q.get('entryRefs', ())} & el_entry_ids):
                q['status'] = 'resolved'
                q['statusReason'] = f'负责人已完成设计脉络对齐判定（{dec}）'
                q['resolutionSourceRefs'] = list(dict.fromkeys([*q.get('resolutionSourceRefs', ()), src_id]))
                q['answer'] = {
                    'value': owner_reply or summary_txt,
                    'reason': '',
                    'sourceRefs': [src_id],
                    'scope': q['scope'],
                    'date': stamp,
                }
                work['decisions'].append({
                    'id': f"dec-rationale-r{model_rev}-{idx_r}-{q['id']}",
                    'statement': f"设计脉络「{el['name']}」判定：{dec}",
                    'reason': owner_reply or '负责人在蓝图确认',
                    'scope': q['scope'],
                    'date': stamp,
                    'questionIds': [q['id']],
                    'entryRefs': list(q.get('entryRefs', ())),
                    'sourceRefs': [src_id],
                })

        ops.append({
            'decision': dec,
            'targetId': tid,
            'confirmedPlan': confirmed_plan,
            'staleClaimIds': stale_claim_ids,
            'staleReason': stale_reason,
            'extraStaleEntries': extra_stale_entries,
            'cleanupEntries': cleanup_entries,
        })
    return ops


def _apply_rationale_model_updates(
    updated_model: dict,
    work: dict,
    new_iid: str,
    ops: list[dict],
) -> None:
    """在 `receive_work` 之后将设计脉络确认、过期文档隔离与计划清理断言回写至模型。"""
    from understanding_model_api import claim_from_entry, current, element, ref

    if not ops:
        return
    work_sources = {s['id']: s for s in work['sources']}
    work_entries = {ref(e): e for e in work['entries']}
    own_units = _ownership_unit_map(updated_model)

    for idx_op, op in enumerate(ops, start=1):
        if op['decision'] == 'defer':
            continue
        tid = op['targetId']
        dec = op['decision']
        cur_claims = {c['id']: c for c in current(updated_model['claims'])}
        cur_elements = {e['id']: e for e in current(updated_model['elements'])}
        el = cur_elements[tid]
        det = el.get('details') or {}

        new_adopted_refs: list[str] = []
        for cl_id, eref, new_stmt in op['confirmedPlan']:
            prev_cl = cur_claims[cl_id]
            entry_obj = work_entries[eref]
            has_inv = any(work_sources.get(s, {}).get('kind') == 'investigation' for s in entry_obj['sourceRefs'])
            if new_stmt is not None:
                ckind = 'observed' if has_inv else 'reported'
            elif prev_cl['kind'] == 'inferred':
                ckind = 'inferred'
            elif prev_cl['kind'] == 'observed' and has_inv:
                ckind = 'observed'
            else:
                ckind = 'reported'
            next_cl = claim_from_entry(updated_model, new_iid, eref, cl_id, kind=ckind)
            next_cl['version'] = prev_cl['version'] + 1
            if ckind == 'inferred':
                next_cl['reason'] = prev_cl.get('reason') or 'AI 推演初稿已经负责人确认'
            updated_model['claims'].append(next_cl)
            updated_model['revisions'].append({
                'id': f"rev-{cl_id}-v{next_cl['version']}-op{idx_op}",
                'beforeRef': ref(prev_cl),
                'afterRef': ref(next_cl),
                'reason': f'设计脉络确认回写（{dec}）',
            })
            new_adopted_refs.append(ref(next_cl))

        new_stale_refs: list[str] = list(det.get('staleClaimRefs') or ())
        for doc_id in op['staleClaimIds']:
            prev_doc = cur_claims[doc_id]
            next_doc = copy.deepcopy(prev_doc)
            next_doc['version'] = prev_doc['version'] + 1
            next_doc['validity'] = {'status': 'stale', 'reason': op['staleReason']}
            updated_model['claims'].append(next_doc)
            updated_model['revisions'].append({
                'id': f"rev-{doc_id}-v{next_doc['version']}-op{idx_op}",
                'beforeRef': ref(prev_doc),
                'afterRef': ref(next_doc),
                'reason': '负责人判定文档过期并从有效脉络中隔离',
            })
            new_stale_refs.append(ref(next_doc))

        for new_cid, eref in op['extraStaleEntries']:
            stale_cl = claim_from_entry(updated_model, new_iid, eref, new_cid, kind='reported')
            updated_model['claims'].append(stale_cl)
            new_stale_refs.append(ref(stale_cl))

        cur_elements = {e['id']: e for e in current(updated_model['elements'])}
        for uid_s, u_mid, eref, _u_paths in op['cleanupEntries']:
            clean_cid = f"c-{eref.split('@', 1)[0]}"
            clean_cl = claim_from_entry(updated_model, new_iid, eref, clean_cid, kind='design-intent')
            updated_model['claims'].append(clean_cl)
            clean_ref = ref(clean_cl)
            if uid_s in cur_elements and cur_elements[uid_s]['kind'] == 'code-unit':
                prev_cu = cur_elements[uid_s]
                next_cu = copy.deepcopy(prev_cu)
                next_cu['version'] = prev_cu['version'] + 1
                next_cu['claimRefs'] = list(dict.fromkeys([*prev_cu['claimRefs'], clean_ref]))
                next_cu['definitionRefs'] = list(dict.fromkeys([*prev_cu['definitionRefs'], clean_ref]))
                updated_model['elements'].append(next_cu)
                updated_model['revisions'].append({
                    'id': f"rev-{uid_s}-v{next_cu['version']}-op{idx_op}",
                    'beforeRef': ref(prev_cu),
                    'afterRef': ref(next_cu),
                    'reason': '设计脉络对齐判定为旧方案残留待清理',
                })
            else:
                _, unit_raw = own_units[uid_s]
                updated_model['elements'].append(
                    element(
                        uid_s,
                        'code-unit',
                        unit_raw.get('name') or uid_s,
                        [u_mid],
                        [clean_ref],
                        definition_refs=[clean_ref],
                    )
                )

        next_el = copy.deepcopy(el)
        next_el['version'] = el['version'] + 1
        next_el['claimRefs'] = new_adopted_refs
        next_el['definitionRefs'] = new_adopted_refs
        next_el['details'] = {
            'scope': det['scope'],
            'layer': det['layer'],
            'conflictClaimRefs': [],
            'staleClaimRefs': list(dict.fromkeys(new_stale_refs)),
        }
        updated_model['elements'].append(next_el)
        updated_model['revisions'].append({
            'id': f"rev-{el['id']}-v{next_el['version']}-op{idx_op}",
            'beforeRef': ref(el),
            'afterRef': ref(next_el),
            'reason': f'设计脉络对齐更新（{dec}）',
        })


def _apply_clarify_understanding(ws: Path, intent: dict) -> dict:
    """将无主实现澄清与设计脉络对齐意图单确定性回写至模块 2 工作记录、模块 3 标准模型与模块 4 蓝图快照。"""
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
        save_blueprint,
    )

    clarifications, rationale_decisions = _validate_clarify_payload(intent.get('payload') or {})

    bp_dir, m_dir, work_path = _locate_active_blueprint_and_model_dirs(ws)
    if not (bp_dir / 'CURRENT.json').is_file() or not (m_dir / 'CURRENT.json').is_file():
        # 若工作区尚未生成完整模型/蓝图存储，仅落盘澄清回执供下游建图读取
        out_path = intents_dir(ws) / f"{intent['intentId']}.clarified.json"
        _atomic_write_json(
            out_path,
            {
                'intentId': intent['intentId'],
                'clarifications': clarifications,
                'rationaleDecisions': rationale_decisions,
            },
        )
        return {
            'mode': 'recorded-only',
            'clarifiedPath': str(out_path),
            'appliedCount': len(clarifications) + len(rationale_decisions),
        }

    old_bp_files, bp_meta = load_blueprint(ws, bp_dir)
    old_ir = json.loads(old_bp_files['statechart-ir.json'])
    config = json.loads(old_bp_files['config.json'])
    old_decisions = json.loads(old_bp_files['decisions.json'])
    model, tasks = load_model(ws, m_dir)
    model_rev = model['revision']

    # 从模型最新 input 恢复上游模块 2 工作记录并逐条执行澄清沉淀
    latest_inp = model['inputs'][-1]
    work = json.loads(latest_inp['content'])
    rationale_ops = _prepare_rationale_work_updates(
        model,
        work,
        rationale_decisions,
        model_rev=model_rev,
    )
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
    _apply_rationale_model_updates(updated_model, work, new_iid, rationale_ops)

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
    rat_summary = ((new_ir.get('understanding') or {}).get('rationale') or {}).get('summary') or {}
    return {
        'mode': 'model-and-blueprint-updated',
        'modelRevision': saved_model['revision'],
        'blueprintRevision': new_bp_meta['revision'],
        'remainingOrphanCount': new_ir['understanding']['summary']['orphanUnitCount'],
        'remainingPendingRationaleCount': rat_summary.get('pendingCount', 0),
        'staleDocCount': rat_summary.get('staleDocCount', 0),
        'residueCount': rat_summary.get('residueCount', 0),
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


def _mark_intent_failed(ws: Path, intent_path: Path, intent: dict, exc: Exception) -> None:
    intent['status'] = 'failed'
    intent['error'] = str(exc)
    intent['updatedAt'] = _utc_now()
    _atomic_write_json(intent_path, intent)
    append_live_event(
        ws,
        'intent.failed',
        intent_id=intent.get('intentId'),
        module_ids=intent.get('targetModules'),
        paths=intent.get('allowedPaths'),
        step='failed',
        status='failed',
        summary=str(exc),
    )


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
            from understanding_model_api import ModelError
            from document_expression_api import blueprint_diff
            try:
                old_ir = json.loads(Path(intent['startingIrPath']).read_text(encoding='utf-8'))
                new_ir = json.loads(Path(bp_info['statechartIr']).read_text(encoding='utf-8'))
                diff = blueprint_diff(old_ir, new_ir)
            except (OSError, ValueError, ModelError) as exc:
                raise IntentError(str(exc)) from exc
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
    intent.pop('error', None)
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
        group_repos = payload.get('groupRepos')
        if isinstance(group_repos, list) and group_repos:
            clean_repos = [
                str(r).strip() for r in group_repos if isinstance(r, str) and str(r).strip()
            ]
            if not clean_repos:
                err = IntentError('scope-quickstart 仓库组批量建图缺少有效的子仓列表')
                _mark_intent_failed(ws, intent_path, intent, err)
                raise err
            qs_res = {
                'status': 'group-batch-planned',
                'workspace': str(ws),
                'groupRepos': clean_repos,
                'nextStep': {
                    'agentPrompt': f'对仓库组 {ws.name} 中待建图的子仓批量生成蓝图：{"、".join(clean_repos)}（逐个子仓执行 /bw 建图）',
                    'statusCommand': 'bw status --workspace .',
                },
            }
            intent['status'] = 'completed'
            intent['updatedAt'] = _utc_now()
            intent['executionSummary'] = qs_res
            _atomic_write_json(intent_path, intent)
            append_live_event(
                ws,
                'intent.completed',
                intent_id=intent_id,
                step='group-batch-planned',
                status='completed',
                summary=f'已锁定仓库组批量建图范围：{", ".join(clean_repos)}',
            )
            return {'status': 'completed', 'intent': intent, 'result': qs_res}

        raw_focus_list = payload.get('focusModules')
        focus_modules = (
            [str(x).strip() for x in raw_focus_list if isinstance(x, str) and str(x).strip()]
            if isinstance(raw_focus_list, list)
            else []
        )
        focus = payload.get('focus')
        if not focus and not focus_modules:
            err = IntentError('scope-quickstart 意图单缺少 payload.focus 聚焦目录')
            _mark_intent_failed(ws, intent_path, intent, err)
            raise err
        try:
            qs_res = initialize_quickstart(
                ws,
                focus=focus if isinstance(focus, str) else None,
                focus_modules=focus_modules or None,
                request_id=f'req-{intent_id.lower()}',
            )
        except QuickstartError as exc:
            _mark_intent_failed(ws, intent_path, intent, exc)
            raise IntentError(str(exc)) from exc
        intent['status'] = 'completed'
        intent['updatedAt'] = _utc_now()
        intent['executionSummary'] = qs_res
        _atomic_write_json(intent_path, intent)
        focus_desc = '、'.join(qs_res.get('focusPaths') or [qs_res['focusPath']])
        append_live_event(
            ws,
            'intent.completed',
            intent_id=intent_id,
            step='quickstart-initialized',
            status='completed',
            summary=f'已锁定聚焦范围 {focus_desc} 并隔离外围 L0 目录',
        )
        return {'status': 'completed', 'intent': intent, 'result': qs_res}

    if kind == 'clarify-understanding':
        ensure_module_scripts_on_path('understanding-model')
        from understanding_model_api import ModelError
        try:
            clar_res = _apply_clarify_understanding(ws, intent)
        except (IntentError, ModelError) as exc:
            _mark_intent_failed(ws, intent_path, intent, exc)
            if isinstance(exc, IntentError):
                raise
            raise IntentError(str(exc)) from exc
        intent['status'] = 'completed'
        intent['updatedAt'] = _utc_now()
        intent['executionSummary'] = clar_res
        _atomic_write_json(intent_path, intent)
        if clar_res.get('blueprintDiff') is not None:
            append_live_event(
                ws,
                'snapshot.updated',
                intent_id=intent_id,
                module_ids=intent['targetModules'],
                step='clarification-projected',
                status='completed',
                summary=f'理解与设计脉络澄清已回流生成新蓝图版本 r{clar_res.get("blueprintRevision")}',
                extra={'blueprintDiff': clar_res['blueprintDiff']},
            )
        append_live_event(
            ws,
            'intent.completed',
            intent_id=intent_id,
            module_ids=intent['targetModules'],
            step='completed',
            status='completed',
            summary=(
                f"已完成理解与脉络澄清（剩余 ORPHAN_IMPL={clar_res.get('remainingOrphanCount', 0)}，"
                f"待确认脉络={clar_res.get('remainingPendingRationaleCount', 0)}）"
            ),
        )
        return {'status': 'completed', 'intent': intent, 'result': clar_res}

    # approve-and-harden 或 implement-solutions
    ensure_module_scripts_on_path('understanding-model')
    from understanding_model_api import ModelError
    try:
        decisions_res = _apply_decisions_to_blueprint(ws, payload.get('decisions') or [])
    except (IntentError, ModelError) as exc:
        _mark_intent_failed(ws, intent_path, intent, exc)
        if isinstance(exc, IntentError):
            raise
        raise IntentError(str(exc)) from exc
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

    # 工作包施工边界（payload.workpack）即使没有勾选方案也保持 running，使写前门禁按允许路径拦截
    if kind == 'approve-and-harden' and not (
        payload.get('selectedActionIds') or payload.get('selectedPrescriptionIds') or payload.get('workpack')
    ):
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


def _format_rationale_evidence(layer: dict) -> str:
    status = layer.get('status')
    if status == 'missing':
        return str(layer.get('missingReason') or '尚未记录')
    parts: list[str] = []
    if layer.get('basis'):
        parts.append(str(layer['basis']))
    conflict = layer.get('conflict')
    if isinstance(conflict, dict):
        doc_paths = '、'.join(conflict.get('docPaths') or ())
        code_paths = '、'.join(conflict.get('codePaths') or ())
        parts.append(
            f"文档声称：{conflict.get('doc', '')}" + (f'（{doc_paths}）' if doc_paths else '')
            + f"；代码观察：{conflict.get('code', '')}" + (f'（{code_paths}）' if code_paths else '')
        )
    elif layer.get('paths'):
        parts.append('证据路径：' + '、'.join(layer['paths']))
    return '｜'.join(parts) or str(layer.get('statement') or '')


def list_rationale_items(
    workspace_root: Path | str,
    *,
    module_ids: list[str] | None = None,
    pending_only: bool = False,
) -> dict:
    """读取当前工作区最新蓝图中的设计脉络投影及证据摘要（供 `bw rationale list` 与 `/bw clarify` 消费）。"""
    ws = Path(workspace_root).resolve()
    bp_info = locate_latest_blueprint(ws)
    if not bp_info or not bp_info.get('statechartIr'):
        return {
            'status': 'ok',
            'workspace': str(ws),
            'hasRationale': False,
            'project': None,
            'modules': [],
            'items': [],
            'summary': {'pendingCount': 0, 'inferredCount': 0, 'conflictCount': 0, 'staleDocCount': 0, 'residueCount': 0},
        }
    ir = _read_json(Path(bp_info['statechartIr']))
    rationale = ((ir.get('understanding') or {}).get('rationale')) if isinstance(ir, dict) else None
    if not isinstance(rationale, dict):
        return {
            'status': 'ok',
            'workspace': str(ws),
            'hasRationale': False,
            'project': None,
            'modules': [],
            'items': [],
            'summary': {'pendingCount': 0, 'inferredCount': 0, 'conflictCount': 0, 'staleDocCount': 0, 'residueCount': 0},
        }

    filter_mods = {str(m).strip() for m in (module_ids or ()) if str(m).strip()}
    pending_statuses = {'inferred', 'conflict', 'pending'}
    items: list[dict] = []

    proj = rationale.get('project') or {}
    if not filter_mods:
        for l_name, p_key in (('requirement', 'problem'), ('solution', 'approach'), ('design', 'design')):
            layer = proj.get(p_key)
            if not isinstance(layer, dict):
                continue
            if pending_only and layer.get('status') not in pending_statuses:
                continue
            items.append({
                'scope': 'project',
                'moduleId': None,
                'moduleName': '项目整体',
                'layer': l_name,
                'targetId': layer.get('targetId'),
                'status': layer.get('status'),
                'statement': layer.get('statement', ''),
                'sourceKinds': list(layer.get('sourceKinds') or ()),
                'basis': layer.get('basis', ''),
                'paths': list(layer.get('paths') or ()),
                'conflict': copy.deepcopy(layer.get('conflict')),
                'missingReason': layer.get('missingReason'),
                'evidenceSummary': _format_rationale_evidence(layer),
            })

    filtered_modules: list[dict] = []
    for mod in rationale.get('modules') or ():
        if not isinstance(mod, dict):
            continue
        mid = str(mod.get('moduleId') or '')
        if filter_mods and mid not in filter_mods:
            continue
        filtered_modules.append(mod)
        for l_name in ('requirement', 'solution', 'design'):
            layer = mod.get(l_name)
            if not isinstance(layer, dict):
                continue
            if pending_only and layer.get('status') not in pending_statuses:
                continue
            items.append({
                'scope': 'module',
                'moduleId': mid,
                'moduleName': mod.get('moduleName') or mid,
                'layer': l_name,
                'targetId': layer.get('targetId'),
                'status': layer.get('status'),
                'statement': layer.get('statement', ''),
                'sourceKinds': list(layer.get('sourceKinds') or ()),
                'basis': layer.get('basis', ''),
                'paths': list(layer.get('paths') or ()),
                'conflict': copy.deepcopy(layer.get('conflict')),
                'missingReason': layer.get('missingReason'),
                'evidenceSummary': _format_rationale_evidence(layer),
            })

    return {
        'status': 'ok',
        'workspace': str(ws),
        'hasRationale': True,
        'project': proj if not filter_mods else None,
        'modules': filtered_modules,
        'items': items,
        'summary': rationale.get('summary') or {},
    }


def resolve_rationale_decisions_file(
    workspace_root: Path | str,
    decisions_file: Path | str,
) -> dict:
    """从 JSON 文件读取脉络对齐决策，按对话通道创建并立即执行 `clarify-understanding` 意图单。"""
    ws = Path(workspace_root).resolve()
    fpath = Path(decisions_file).expanduser().resolve()
    if not fpath.is_file():
        raise IntentError(f'找不到脉络决策文件: {fpath}')
    try:
        raw = json.loads(fpath.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise IntentError(f'无法解析脉络决策 JSON: {exc}') from exc

    title = ''
    channel = 'conversation'
    if isinstance(raw, list):
        decisions = raw
    elif isinstance(raw, dict):
        decisions = raw.get('rationaleDecisions') if raw.get('rationaleDecisions') is not None else raw.get('decisions')
        title = str(raw.get('title') or '')
        if raw.get('channel'):
            channel = str(raw['channel'])
    else:
        raise IntentError('脉络决策文件必须为决策数组或包含 rationaleDecisions 的对象')

    if not isinstance(decisions, list) or not decisions:
        raise IntentError('脉络决策文件中缺少非空的 rationaleDecisions 数组')

    intent = create_intent(
        ws,
        kind='clarify-understanding',
        title=title or '设计脉络对话对齐回写',
        payload={'channel': channel, 'rationaleDecisions': decisions},
    )
    applied = apply_intent(ws, intent['intentId'])
    return applied
