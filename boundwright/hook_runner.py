"""原生 Agent 生命周期钩子执行器（boundwright/hook_runner.py）。

100% Python 3 标准库实现，兼容 Antigravity / Claude Code / Codex 标准 stdin JSON 钩子协议：
- `PreToolUse`：在写文件工具落盘前执行三层事前边界门禁：
  1) 无条件拦截当前分支槽位的 `L0` 黑盒保护禁区（`protectedZones`）；
  2) 当当前分支存在处于 `running` 态的施工类 `ActionIntent` 时，按授权模块范围白名单拦截跨模块顺手改码；
  3) 当工作区存在生效的 `hardening-manifest.json`（含无 `L0` 黑盒模块的全激活工作区）时，按默认拒绝（Default-Deny）
     原则校验受控源码白名单与允许新建模式（放行未纳管普通仓库、`.boundwright/` 运行态目录与标准工程文档配置）；
  越界企图立即返回 `{"decision": "deny", "reason": "..."}` 并记录 `hook.blocked` 事件；
- `PostToolUse`：在已纳管工作区中将工具修改的模块与文件追加写入 `.boundwright/runs/live-events.jsonl`，
  驱动交互式蓝图实时点亮施工进度；
- `Stop`：在代理回合收尾时记录 `agent.idle` 事件，触发守护服务即时刷新快照与差异战报。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import posixpath
import re
import sys

from .bootstrap import load_registered_workspaces, resolve_boundwright_home
from .federation_kernel import FederationError, load_peers_config, resolve_workspace_group
from .git_watcher import (
    _extract_scope_from_artifacts,
    _matches_path_or_prefix,
    probe_git_state,
    resolve_workspace_paths,
)
from .intent_store import append_live_event, intents_dir
from .paths import ensure_module_scripts_on_path
from .workpacks import (
    WorkpackError,
    builtin_root,
    escalate_workpack_to_spec,
    get_workpack,
    list_workpacks,
    sync_openspec_changes,
)

PATH_ARG_KEYS = (
    'Path',
    'path',
    'file_path',
    'filePath',
    'TargetFile',
    'target_file',
    'FilePath',
)
READ_ONLY_TOOL_NAMES = frozenset({
    'read_file',
    'view_file',
    'view_file_outline',
    'view_code_item',
    'list_dir',
    'find_by_name',
    'grep_search',
    'Read',
    'Glob',
    'Grep',
    'LS',
})
ALLOWED_ROOT_DOC_CONFIG_FILES = frozenset({
    'README.md',
    'README.en.md',
    'LICENSE',
    'CHANGELOG.md',
    'CONTRIBUTING.md',
    'AGENTS.md',
    'CLAUDE.md',
    'pyproject.toml',
    'package.json',
    'pnpm-lock.yaml',
    'tsconfig.json',
    'plugin.json',
    'mcp_config.json',
    'hooks.json',
    '.gitignore',
    '.gitattributes',
    '.editorconfig',
})
ALLOWED_NON_CODE_PREFIXES = (
    'docs/',
    'openspec/',
    '.agents/',
    '.github/',
    'skills/',
)
MUTATION_INTENT_KINDS = frozenset({'implement-solutions', 'approve-and-harden'})

HOOK_MICRO_PRESCRIPTIONS: dict[str, str] = {
    'l0-protected-zone': (
        '【纠偏处方】\n'
        '1. 保持 L0 黑盒保护区文件零改动，仅在授权模块内通过防腐层/适配器交互；\n'
        '2. 若确需解封该模块，请先由负责人在蓝图把关台将其治理挡位从 L0 调整为 L1–L3；\n'
        '3. 严禁擅自调用 `bw workpack new` 裂变新工作包，请在当前工作包原地补充范围并重确认门禁：{confirm_cmd}'
    ),
    'unconfirmed-workpack-gate': (
        '【纠偏处方】\n'
        '1. 禁止绕过未确认门禁的工作包 / OpenSpec 变更直接修改业务源码（允许先编辑提案与规格文档）；\n'
        '2. 请补全评估与规格文档后，引导负责人在演进看板点击确认，或依次执行：\n'
        '   `bw workpack confirm {workpack} --gate scope --workspace .`\n'
        '   `bw workpack confirm {workpack} --gate spec --workspace .`（漏测快修仅需 `--gate scope`）；\n'
        '3. 门禁确认激活施工白名单后再修改源码并运行 `bw record-run --workspace . --workpack {workpack}`。'
    ),
    'cohesive-public-entry-escalation': (
        '【纠偏处方】\n'
        '1. 内聚演进轨（tune / refactor）仅允许修改单模块私有实现，严禁直改公开交接入口（publicEntryPaths）或跨模块路径；\n'
        '2. 系统已将工作包 `{workpack}` 自动升挡挂起至 `spec` 待确认阶段；\n'
        '3. 若无需改公开签名，请将逻辑收敛于模块私有实现文件；若确需变更公开契约，请补全规格文档并确认升挡：\n'
        '   `bw workpack confirm {workpack} --gate spec --workspace .`'
    ),
    'active-intent-whitelist': (
        '【纠偏处方】\n'
        '1. 严禁跨范围顺手修改其他模块源码，也严禁调用 `bw workpack new` 裂变新工作包；\n'
        '2. 若属授权模块内新增纯逻辑，可在同目录新建 `*_kernel.*` / `*_sprout.*` / `*_policy.*` 纯核文件；\n'
        '3. 若确需修改关联模块，请在当前工作包评估与规格中原地增补模块 ID 并重新确认门禁：{confirm_cmd}'
    ),
    'manifest-default-deny': (
        '【纠偏处方】\n'
        '1. 当前工作区已启用默认拒绝（Default-Deny）硬化白名单，禁止写入未纳管路径；\n'
        '2. 请仅在受控模块 `ownedPaths` 内编辑，或按允许新建模式（如 `*_kernel.*` / `*_sprout.*`）新增纯核文件；\n'
        '3. 若需引入全新业务模块，请先通过 `/bw` 将其纳入理解模型、蓝图与硬化清单。'
    ),
    'cross-workspace-boundary': (
        '【纠偏处方】\n'
        '1. 单次编码会话的写权限严格限制在当前绑定工作区仓库内，严禁跨目录直接修改关联仓库（{peer_repo}）的文件；\n'
        '2. 允许只读查阅对端仓库契约与源码，本仓侧请通过 `.boundwright/peers.json` 契约边界与防腐适配器解耦对接；\n'
        '3. 若确需修改对端仓库实现，请切换到目标仓库工作区并在对端工作包门禁下独立施工。'
    ),
}


def format_hook_prescription(
    layer: str,
    *,
    workpack: str | None = None,
    intent_id: str | None = None,
    peer_repo: str | None = None,
) -> str:
    tpl = HOOK_MICRO_PRESCRIPTIONS.get(layer)
    if not tpl:
        return ''
    wp = workpack or '<workpack-name>'
    peer = peer_repo or '<peer-repo>'
    confirm_cmd = (
        f'`bw workpack confirm {workpack} --gate spec --workspace .`'
        if workpack
        else (f'`bw apply {intent_id} --complete --workspace .`' if intent_id else '`bw workpack list --workspace .`')
    )
    return '\n' + tpl.format(workpack=wp, confirm_cmd=confirm_cmd, peer_repo=peer)


def _extract_workspace(hook_input: dict, explicit_ws: str | None = None) -> Path:
    if explicit_ws:
        return Path(explicit_ws).expanduser().resolve()
    ws_paths = hook_input.get('workspacePaths') or hook_input.get('workspace_paths')
    if isinstance(ws_paths, list) and ws_paths:
        first = str(ws_paths[0]).strip()
        if first:
            return Path(first).expanduser().resolve()
    cwd = hook_input.get('cwd')
    if isinstance(cwd, str) and cwd.strip():
        return Path(cwd.strip()).expanduser().resolve()
    return Path.cwd().resolve()


def _extract_tool_info(hook_input: dict) -> tuple[str, dict]:
    tool_call = hook_input.get('toolCall')
    if isinstance(tool_call, dict):
        name = str(tool_call.get('name') or '')
        args = tool_call.get('args') if isinstance(tool_call.get('args'), dict) else {}
        return name, args
    name = str(hook_input.get('tool_name') or hook_input.get('toolName') or '')
    args = hook_input.get('tool_input') if isinstance(hook_input.get('tool_input'), dict) else {}
    return name, args


def _extract_raw_candidate_paths(tool_args: dict) -> list[str]:
    raw_candidates: list[str] = []
    for key in PATH_ARG_KEYS:
        val = tool_args.get(key)
        if isinstance(val, str) and val.strip():
            raw_candidates.append(val.strip())
    edits = tool_args.get('edits') or tool_args.get('files')
    if not isinstance(edits, list):
        return raw_candidates
    for item in edits:
        if not isinstance(item, dict):
            continue
        for key in PATH_ARG_KEYS:
            v = item.get(key)
            if isinstance(v, str) and v.strip():
                raw_candidates.append(v.strip())
    return raw_candidates


def _extract_candidate_rel_paths(ws: Path, tool_args: dict) -> list[str]:
    rels: list[str] = []
    for raw in _extract_raw_candidate_paths(tool_args):
        p = Path(raw).expanduser()
        resolved = p.resolve() if p.is_absolute() else (ws / p).resolve()
        try:
            rel = resolved.relative_to(ws).as_posix()
        except ValueError:
            continue
        if rel and not rel.startswith('.boundwright/'):
            rels.append(rel)
    return sorted(set(rels))


def _is_distinct_project_workspace_root(cand: Path, current_ws: Path, bw_home: Path) -> bool:
    if cand == current_ws or current_ws.is_relative_to(cand) or cand.is_relative_to(current_ws):
        return False
    bw_dir = cand / '.boundwright'
    if not bw_dir.is_dir():
        return False
    try:
        resolved_bw = bw_dir.resolve()
        if resolved_bw == bw_home or resolved_bw == (Path.home().resolve() / '.boundwright'):
            return False
    except OSError:
        return False
    return any(
        (cand / marker).exists()
        for marker in ('.git', '.boundwright/branches', '.boundwright/intents', '.boundwright/workpacks', '.boundwright/hardening')
    )


def _detect_cross_workspace_write_targets(ws: Path, tool_args: dict) -> list[dict]:
    raw_candidates = _extract_raw_candidate_paths(tool_args)
    if not raw_candidates:
        return []
    bw_home = resolve_boundwright_home().resolve()
    peer_roots: list[tuple[Path, str]] = []
    seen_roots: set[Path] = {ws}

    try:
        grp = resolve_workspace_group(ws)
    except FederationError:
        grp = None
    if grp is not None:
        for m in grp.get('members') or ():
            m_raw = m.get('path')
            if not isinstance(m_raw, str) or not m_raw.strip():
                continue
            try:
                m_ws = Path(m_raw).resolve()
            except OSError:
                continue
            if m_ws in seen_roots or ws.is_relative_to(m_ws) or m_ws.is_relative_to(ws):
                continue
            seen_roots.add(m_ws)
            peer_roots.append((m_ws, str(m.get('repo') or m_ws.name)))

    for item in load_registered_workspaces():
        r_raw = item.get('path')
        if not isinstance(r_raw, str) or not r_raw.strip():
            continue
        try:
            r_ws = Path(r_raw).expanduser().resolve()
        except OSError:
            continue
        if r_ws in seen_roots or ws.is_relative_to(r_ws) or r_ws.is_relative_to(ws):
            continue
        seen_roots.add(r_ws)
        peer_roots.append((r_ws, str(item.get('alias') or item.get('name') or r_ws.name)))

    try:
        peers_cfg = load_peers_config(ws)
    except FederationError:
        peers_cfg = {'repoMap': {}}
    for map_alias, map_rel in (peers_cfg.get('repoMap') or {}).items():
        try:
            mapped_ws = (ws / map_rel).resolve()
        except OSError:
            continue
        if mapped_ws in seen_roots or ws.is_relative_to(mapped_ws) or mapped_ws.is_relative_to(ws):
            continue
        seen_roots.add(mapped_ws)
        peer_roots.append((mapped_ws, str(map_alias)))

    violations: list[dict] = []
    seen_targets: set[str] = set()
    for raw in raw_candidates:
        try:
            p = Path(raw).expanduser()
            resolved_target = p.resolve() if p.is_absolute() else (ws / p).resolve()
        except OSError:
            continue
        if resolved_target == ws or resolved_target.is_relative_to(ws):
            continue

        matched_root: Path | None = None
        matched_label: str | None = None
        for p_root, p_label in peer_roots:
            if resolved_target == p_root or resolved_target.is_relative_to(p_root):
                matched_root = p_root
                matched_label = p_label
                break

        if matched_root is None:
            for anc in (resolved_target, *resolved_target.parents):
                if _is_distinct_project_workspace_root(anc, ws, bw_home):
                    matched_root = anc
                    matched_label = anc.name
                    break

        if matched_root is not None and matched_label is not None:
            rel_in_peer = (
                resolved_target.relative_to(matched_root).as_posix()
                if resolved_target != matched_root
                else '.'
            )
            display_target = f'{matched_label}/{rel_in_peer}' if rel_in_peer != '.' else matched_label
            if display_target not in seen_targets:
                seen_targets.add(display_target)
                violations.append({
                    'peerRepo': matched_label,
                    'peerWorkspace': str(matched_root),
                    'targetPath': str(resolved_target),
                    'displayTarget': display_target,
                })
    return violations


def _is_boundwright_managed_workspace(ws: Path) -> bool:
    return (ws / '.boundwright').is_dir()


def _read_json_safe(path: Path) -> dict | None:
    try:
        if not path.is_file() or path.is_symlink():
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _load_active_hardening_manifest(ws: Path, resolved: dict) -> dict | None:
    candidates = [resolved['hardeningDir'], ws / '.boundwright/hardening']
    seen: set[Path] = set()
    for hdir in candidates:
        if hdir in seen:
            continue
        seen.add(hdir)
        ptr = _read_json_safe(hdir / 'CURRENT.json')
        if ptr and isinstance(ptr.get('directory'), str) and '..' not in Path(ptr['directory']).parts:
            manifest = _read_json_safe(hdir / ptr['directory'] / 'hardening-manifest.json')
            if manifest is not None:
                return manifest
    return None


def _find_running_mutation_intent(ws: Path, cur_branch: str) -> dict | None:
    idir = intents_dir(ws)
    if not idir.is_dir():
        return None
    matched: list[dict] = []
    for p in idir.glob('ACT-*.json'):
        if p.name.endswith('.execution.json') or p.is_symlink():
            continue
        if not re.fullmatch(r'ACT-\d+\.json', p.name):
            continue
        doc = _read_json_safe(p)
        if not doc:
            continue
        if doc.get('status') != 'running' or doc.get('kind') not in MUTATION_INTENT_KINDS:
            continue
        base_branch = (doc.get('gitBaseline') or {}).get('branch')
        if base_branch and base_branch != cur_branch:
            continue
        if doc.get('allowedPaths') or doc.get('targetModules'):
            matched.append(doc)
    if not matched:
        return None
    matched.sort(key=lambda d: (str(d.get('updatedAt') or ''), str(d.get('intentId') or '')))
    return matched[-1]


def _is_engineering_doc_or_config_path(rel_path: str, ws: Path | None = None) -> bool:
    norm = rel_path.strip('/')
    if not norm:
        return True
    if norm in ALLOWED_ROOT_DOC_CONFIG_FILES:
        return True
    if any(norm == p.rstrip('/') or norm.startswith(p) for p in ALLOWED_NON_CODE_PREFIXES):
        return True
    if norm in ('assets/bw/playground/PLAYGROUND.md', 'assets/bw/playground/PLAYGROUND.en.md'):
        return True
    if re.fullmatch(r'assets/[^/]+\.svg', norm):
        return True
    if re.fullmatch(r'assets/[^/]+/(?:SKILL(?:\.en)?\.md|contracts/.+|references/.+)', norm):
        return True
    if ws is not None and norm.endswith('.md'):
        try:
            wp_root_rel = builtin_root(ws).relative_to(ws).as_posix().strip('/')
            if wp_root_rel and (norm == wp_root_rel or norm.startswith(wp_root_rel + '/')):
                return True
        except ValueError:
            pass
    return False


def _is_test_tree_path(rel_path: str) -> bool:
    norm = rel_path.strip('/')
    return norm == 'tests' or norm.startswith('tests/') or norm == 'test' or norm.startswith('test/')


def _extract_hardening_whitelist(manifest: dict, module_ids: list[str] | None = None) -> tuple[set[str], list[str], callable]:
    ensure_module_scripts_on_path('understanding-model', 'repo-hardening')
    from hardening_gates import _extract_scope_whitelist, matches_any_glob  # noqa: WPS433

    owned_list, new_globs, _ = _extract_scope_whitelist(manifest, module_ids=module_ids, allow_hardening_dir=True)
    owned_set = set(owned_list)
    req_set = set(module_ids) if module_ids else {
        m['moduleId'] for m in manifest.get('modules', ()) if m.get('mode') == 'active-hardening'
    }
    for mod in manifest.get('modules', ()):
        if mod['moduleId'] in req_set and mod.get('mode') == 'active-hardening':
            owned_set.update(mod.get('entangledPaths', ()))
    return owned_set, new_globs, matches_any_glob


def _matches_sprout_or_test_for_dirs(rel_path: str, base_paths: list[str]) -> bool:
    fname = posixpath.basename(rel_path).lower()
    is_sprout_or_test = any(
        tok in fname for tok in ('kernel', 'sprout', 'seam', 'policy', '.spec.', '.test.')
    ) or fname.startswith('test_')
    if not is_sprout_or_test:
        return False
    dirs = {posixpath.dirname(p.strip('/')) or '.' for p in base_paths if p.strip('/')}
    cand_dir = posixpath.dirname(rel_path.strip('/')) or '.'
    return any(cand_dir == d or (d != '.' and cand_dir.startswith(d + '/')) for d in dirs)


def evaluate_hook_event(
    hook_input: dict,
    *,
    event_override: str | None = None,
    explicit_workspace: str | None = None,
) -> dict:
    """评估单次生命周期钩子输入并返回符合宿主协议的 JSON 响应字典。"""
    event_name = (
        event_override
        or str(hook_input.get('hookEventName') or hook_input.get('hook_event_name') or '').strip()
    )
    ws = _extract_workspace(hook_input, explicit_workspace)
    if not ws.is_dir() or not _is_boundwright_managed_workspace(ws):
        if event_name in ('PreToolUse', 'Stop'):
            return {'decision': 'allow'}
        return {}

    resolved = resolve_workspace_paths(ws)
    path_to_mods, protected_paths, _ = _extract_scope_from_artifacts(ws, resolved)
    tool_name, tool_args = _extract_tool_info(hook_input)
    rel_paths = _extract_candidate_rel_paths(ws, tool_args)

    if event_name == 'PreToolUse':
        if tool_name in READ_ONLY_TOOL_NAMES:
            return {'decision': 'allow'}

        cross_ws_targets = _detect_cross_workspace_write_targets(ws, tool_args)
        if cross_ws_targets:
            peer_repos = sorted({v['peerRepo'] for v in cross_ws_targets})
            display_targets = [v['displayTarget'] for v in cross_ws_targets]
            peer_desc = ', '.join(peer_repos)
            reason = (
                f"Boundwright 跨仓写边界隔离门禁拦截：当前会话绑定于工作区 `{ws.name}`，"
                f"禁止越界写入关联仓库 `{peer_desc}` 的文件 {', '.join(display_targets)}。"
                + format_hook_prescription('cross-workspace-boundary', peer_repo=peer_desc)
            )
            append_live_event(
                ws,
                'hook.blocked',
                paths=display_targets,
                step='pre-tool-cross-workspace-blocked',
                status='blocked',
                summary=f'拦截跨仓写入关联仓库 {peer_desc}：{", ".join(display_targets)}',
                extra={
                    'toolName': tool_name,
                    'layer': 'cross-workspace-boundary',
                    'peerRepos': peer_repos,
                },
            )
            return {'decision': 'deny', 'reason': reason}

        if not rel_paths:
            return {'decision': 'allow'}

        try:
            sync_openspec_changes(ws)
        except (WorkpackError, OSError) as sync_exc:
            append_live_event(
                ws,
                'hook.warn',
                step='pre-tool-openspec-sync-warning',
                status='warning',
                summary=f'OpenSpec 写前自动扫描跳过：{sync_exc}',
            )

        git_state = probe_git_state(ws)
        running_intent = _find_running_mutation_intent(ws, git_state['branch'])
        running_intent_id = str(running_intent.get('intentId') or '') or None if running_intent else None
        running_wp_name = (running_intent.get('payload') or {}).get('workpack') if running_intent else None

        # 第一层：显式 L0 黑盒保护禁区无条件事前拦截
        violated: list[str] = []
        violated_mods: set[str] = set()
        for rel in rel_paths:
            for prot in protected_paths:
                if _matches_path_or_prefix(rel, prot):
                    violated.append(rel)
                    violated_mods.update(path_to_mods.get(prot, ()))
        if violated:
            v_list = sorted(set(violated))
            mod_desc = f"（所属模块：{', '.join(sorted(violated_mods))}）" if violated_mods else ''
            wp_note = (
                f'（当前工作包：{running_wp_name}，严禁擅自调用 `bw workpack new` 裂变新包）'
                if isinstance(running_wp_name, str) and running_wp_name
                else ''
            )
            reason = (
                f"Boundwright L0 黑盒保护禁区拦截：禁止写入受保护路径 {', '.join(v_list)}{mod_desc}{wp_note}。"
                '该范围当前处于 L0 暂缓改造封禁状态，请仅在授权模块白名单内施工，或先由负责人在蓝图中调整治理挡位并在当前工作包增补影响范围。'
                + format_hook_prescription(
                    'l0-protected-zone',
                    workpack=running_wp_name if isinstance(running_wp_name, str) else None,
                    intent_id=running_intent_id,
                )
            )
            append_live_event(
                ws,
                'hook.blocked',
                intent_id=running_intent_id,
                module_ids=sorted(violated_mods),
                paths=v_list,
                step='pre-tool-blocked',
                status='blocked',
                summary=f'拦截越界写入 L0 黑盒路径：{", ".join(v_list)}',
                extra={
                    'toolName': tool_name,
                    'layer': 'l0-protected-zone',
                    **({'workpack': running_wp_name} if isinstance(running_wp_name, str) and running_wp_name else {}),
                },
            )
            return {'decision': 'deny', 'reason': reason}

        h_manifest = _load_active_hardening_manifest(ws, resolved)

        # 第二层：当前分支存在 running 态施工类 ActionIntent 时，严格限制在本次意图单授权模块路径内
        if running_intent is not None:
            intent_id = str(running_intent.get('intentId') or 'ACT-????')
            target_mods = [str(m) for m in (running_intent.get('targetModules') or ()) if m]
            intent_allowed = [str(p) for p in (running_intent.get('allowedPaths') or ()) if p]
            intent_payload = running_intent.get('payload') if isinstance(running_intent.get('payload'), dict) else {}
            wp_name = intent_payload.get('workpack')
            if isinstance(wp_name, str) and wp_name:
                try:
                    wp_view = get_workpack(ws, wp_name)
                except WorkpackError:
                    wp_view = None
                if wp_view is not None and wp_view.get('stage') in ('assess', 'spec'):
                    non_doc_paths = [rel for rel in rel_paths if not _is_engineering_doc_or_config_path(rel, ws)]
                    if non_doc_paths:
                        nd_list = sorted(set(non_doc_paths))
                        reason = (
                            f"Boundwright 工作包门禁暂停施工：工作包 {wp_name} 当前处于「{wp_view.get('stage')}」阶段"
                            f"（{'；'.join(wp_view.get('blockers') or ())}），请先确认规格后再修改代码路径 {', '.join(nd_list)}。"
                            + format_hook_prescription('unconfirmed-workpack-gate', workpack=wp_name)
                        )
                        append_live_event(
                            ws,
                            'hook.blocked',
                            intent_id=intent_id,
                            module_ids=sorted(set(target_mods)),
                            paths=nd_list,
                            step='pre-tool-workpack-gate-blocked',
                            status='blocked',
                            summary=f'工作包 {wp_name} 规格待确认，暂停写入：{", ".join(nd_list)}',
                            extra={'toolName': tool_name, 'layer': 'workpack-gate', 'workpack': wp_name},
                        )
                        return {'decision': 'deny', 'reason': reason}

            mod_owned: set[str] = set()
            mod_new_globs: list[str] = []
            glob_matcher = None
            if h_manifest is not None and target_mods:
                mod_owned, mod_new_globs, glob_matcher = _extract_hardening_whitelist(h_manifest, module_ids=target_mods)

            # 内聚演进轨（cohesive）：严锁单模块私有实现，一旦触碰 publicEntryPaths 或跨模块路径立即拦截并自动升挡至 spec
            if intent_payload.get('track') == 'cohesive':
                forbid_pub = {str(p) for p in (intent_payload.get('forbidPublicEntries') or ()) if p}
                if h_manifest is not None and target_mods:
                    tmod_set = set(target_mods)
                    for m_entry in h_manifest.get('modules', ()):
                        if isinstance(m_entry, dict) and m_entry.get('moduleId') in tmod_set:
                            forbid_pub.update(str(p) for p in (m_entry.get('publicEntryPaths') or ()) if p)
                private_owned = mod_owned - forbid_pub
                cohesive_escalated_paths: list[str] = []
                for rel in rel_paths:
                    if _is_engineering_doc_or_config_path(rel, ws) or _is_test_tree_path(rel):
                        continue
                    if any(_matches_path_or_prefix(rel, fp) for fp in forbid_pub):
                        cohesive_escalated_paths.append(rel)
                        continue
                    if any(_matches_path_or_prefix(rel, ap) for ap in intent_allowed):
                        continue
                    if rel in private_owned or (glob_matcher is not None and glob_matcher(rel, mod_new_globs)):
                        continue
                    if _matches_sprout_or_test_for_dirs(rel, intent_allowed or sorted(private_owned)):
                        continue
                    cohesive_escalated_paths.append(rel)

                if cohesive_escalated_paths:
                    esc_list = sorted(set(cohesive_escalated_paths))
                    esc_err_note = ''
                    if isinstance(wp_name, str) and wp_name:
                        try:
                            escalate_workpack_to_spec(
                                ws,
                                wp_name,
                                triggered_paths=esc_list,
                                reason=f"施工触碰公开交接入口或跨模块路径：{', '.join(esc_list)}",
                            )
                        except WorkpackError as esc_exc:
                            esc_err_note = f'（升挡写盘提示：{esc_exc}）'
                    reason = (
                        f"Boundwright 内聚演进轨越界自动升挡拦截：工作包 {wp_name or intent_id} 尝试修改公开交接入口或跨模块路径 "
                        f"{', '.join(esc_list)}，已自动暂停并升挡回「规格待确认（spec）」阶段。{esc_err_note}"
                        + format_hook_prescription(
                            'cohesive-public-entry-escalation',
                            workpack=wp_name if isinstance(wp_name, str) else None,
                            intent_id=intent_id,
                        )
                    )
                    append_live_event(
                        ws,
                        'hook.blocked',
                        intent_id=intent_id,
                        module_ids=sorted(set(target_mods)),
                        paths=esc_list,
                        step='pre-tool-cohesive-escalated',
                        status='blocked',
                        summary=f'内聚演进轨触碰公开入口自动升挡：{", ".join(esc_list)}',
                        extra={
                            'toolName': tool_name,
                            'layer': 'cohesive-public-entry-escalation',
                            **({'workpack': wp_name} if isinstance(wp_name, str) and wp_name else {}),
                        },
                    )
                    return {'decision': 'deny', 'reason': reason}

            intent_oot: list[str] = []
            intent_oot_mods: set[str] = set()
            for rel in rel_paths:
                if _is_engineering_doc_or_config_path(rel, ws) or _is_test_tree_path(rel):
                    continue
                if any(_matches_path_or_prefix(rel, ap) for ap in intent_allowed):
                    continue
                if rel in mod_owned or (glob_matcher is not None and glob_matcher(rel, mod_new_globs)):
                    continue
                if _matches_sprout_or_test_for_dirs(rel, intent_allowed):
                    continue
                intent_oot.append(rel)
                for ctrl_path, mods in path_to_mods.items():
                    if _matches_path_or_prefix(rel, ctrl_path):
                        intent_oot_mods.update(mods)

            if intent_oot:
                oot_list = sorted(set(intent_oot))
                scope_label = ', '.join(target_mods) if target_mods else ', '.join(intent_allowed[:5])
                oot_mod_hint = f"（涉及模块：{', '.join(sorted(intent_oot_mods))}）" if intent_oot_mods else ''
                if isinstance(wp_name, str) and wp_name:
                    tail_guidance = (
                        f"当前施工绑定于工作包 {wp_name}，严禁擅自调用 `bw workpack new` 裂变创建新工作包！"
                        f"若本次任务确需一并修改上述范围{oot_mod_hint}，请立即停下向负责人说明，"
                        f"在当前工作包 {wp_name} 的评估与规格文档中原地增补影响范围并重确认门禁后再继续施工。"
                    )
                else:
                    tail_guidance = (
                        f"请仅在本次意图单白名单内施工，或先执行 `bw apply {intent_id} --complete` 收尾当前意图单。"
                    )
                reason = (
                    f"Boundwright 激活意图单范围门禁拦截：当前分支正在执行意图单 {intent_id}（授权范围：{scope_label}），"
                    f"禁止跨范围顺手写入 {', '.join(oot_list)}。{tail_guidance}"
                    + format_hook_prescription(
                        'active-intent-whitelist',
                        workpack=wp_name if isinstance(wp_name, str) else None,
                        intent_id=intent_id,
                    )
                )
                append_live_event(
                    ws,
                    'hook.blocked',
                    intent_id=intent_id,
                    module_ids=sorted(intent_oot_mods or set(target_mods)),
                    paths=oot_list,
                    step='pre-tool-intent-scope-blocked',
                    status='blocked',
                    summary=f'意图单 {intent_id} 拦截跨模块越界写入：{", ".join(oot_list)}',
                    extra={
                        'toolName': tool_name,
                        'layer': 'active-intent-whitelist',
                        **({'workpack': wp_name, 'outOfScopeModules': sorted(intent_oot_mods)} if isinstance(wp_name, str) and wp_name else {}),
                    },
                )
                return {'decision': 'deny', 'reason': reason}

        # 第 2.5 层：无激活施工意图单时，拦截绕过未确认门禁的活跃工作包（含直接通过 OpenSpec 创建的变更）写入源码
        if running_intent is None:
            non_doc_targets = [rel for rel in rel_paths if not _is_engineering_doc_or_config_path(rel, ws)]
            if non_doc_targets:
                target_file_mods: set[str] = set()
                for rel in non_doc_targets:
                    for ctrl_path, mods in path_to_mods.items():
                        if _matches_path_or_prefix(rel, ctrl_path):
                            target_file_mods.update(mods)
                    if h_manifest is not None:
                        for m_entry in h_manifest.get('modules', ()):
                            if not isinstance(m_entry, dict) or not m_entry.get('moduleId'):
                                continue
                            m_paths = (
                                *(m_entry.get('ownedPaths') or ()),
                                *(m_entry.get('pureKernelPaths') or ()),
                                *(m_entry.get('entangledPaths') or ()),
                            )
                            if any(_matches_path_or_prefix(rel, mp) for mp in m_paths if mp):
                                target_file_mods.add(str(m_entry['moduleId']))

                unconfirmed_wps = [
                    w
                    for w in list_workpacks(ws)
                    if not w.get('archived') and w.get('stage') in ('assess', 'spec')
                ]
                blocking_wp = None
                for cand_wp in unconfirmed_wps:
                    wp_mods = set(cand_wp.get('impactModuleIds') or ())
                    if target_file_mods and (wp_mods & target_file_mods):
                        blocking_wp = cand_wp
                        break
                if blocking_wp is None and unconfirmed_wps:
                    blocking_wp = max(unconfirmed_wps, key=lambda w: str(w.get('updatedAt') or ''))
                if blocking_wp is not None:
                    b_name = str(blocking_wp['name'])
                    b_stage = str(blocking_wp.get('stage') or 'assess')
                    nd_sorted = sorted(set(non_doc_targets))
                    reason = (
                        f"Boundwright 未确认工作包防绕过门禁拦截：检测到活跃工作包 `{b_name}` 当前处于「{b_stage}」待确认阶段"
                        f"（{'；'.join(blocking_wp.get('blockers') or ())}），禁止跳过门禁直接修改业务代码 {', '.join(nd_sorted)}。"
                        + format_hook_prescription('unconfirmed-workpack-gate', workpack=b_name)
                    )
                    append_live_event(
                        ws,
                        'hook.blocked',
                        module_ids=sorted(target_file_mods or set(blocking_wp.get('impactModuleIds') or ())),
                        paths=nd_sorted,
                        step='pre-tool-unconfirmed-workpack-blocked',
                        status='blocked',
                        summary=f'拦截绕过未确认工作包 {b_name} 直接写入源码：{", ".join(nd_sorted)}',
                        extra={'toolName': tool_name, 'layer': 'unconfirmed-workpack-gate', 'workpack': b_name},
                    )
                    return {'decision': 'deny', 'reason': reason}

        # 第三层：工作区存在已生效 hardening-manifest.json 时（含无 L0 黑盒模块工作区），执行全局 Default-Deny 白名单守卫
        if h_manifest is not None:
            owned_set, new_globs, glob_matcher = _extract_hardening_whitelist(h_manifest, module_ids=None)
            unmanaged_targets: list[str] = []
            for rel in rel_paths:
                if _is_engineering_doc_or_config_path(rel, ws) or _is_test_tree_path(rel):
                    continue
                if rel in owned_set or any(_matches_path_or_prefix(rel, op) for op in owned_set if not posixpath.splitext(op)[1]):
                    continue
                if glob_matcher(rel, new_globs):
                    continue
                unmanaged_targets.append(rel)

            if unmanaged_targets:
                u_list = sorted(set(unmanaged_targets))
                reason = (
                    f"Boundwright 默认拒绝（Default-Deny）白名单门禁拦截：路径 {', '.join(u_list)} "
                    '不在已硬化受控模块归属白名单（ownedPaths）内，亦不匹配允许新建模式（allowedNewFileGlobs）。'
                    '请仅在已纳管模块内编辑或按治理处方新建 Sprout/纯核文件，若新增正式模块请先纳入理解模型与硬化清单。'
                    + format_hook_prescription('manifest-default-deny')
                )
                append_live_event(
                    ws,
                    'hook.blocked',
                    paths=u_list,
                    step='pre-tool-default-deny-blocked',
                    status='blocked',
                    summary=f'Default-Deny 白名单拦截未纳管代码写入：{", ".join(u_list)}',
                    extra={'toolName': tool_name, 'layer': 'manifest-default-deny'},
                )
                return {'decision': 'deny', 'reason': reason}

        return {'decision': 'allow'}

    if event_name == 'PostToolUse':
        touched_mods: set[str] = set()
        for rel in rel_paths:
            for ctrl_path, mods in path_to_mods.items():
                if _matches_path_or_prefix(rel, ctrl_path):
                    touched_mods.update(mods)
        if rel_paths or tool_name in ('run_command', 'Bash'):
            summary = (
                f"工具 {tool_name} 更新 {', '.join(rel_paths[:3])}"
                if rel_paths
                else f'执行验证命令工具 {tool_name}'
            )
            append_live_event(
                ws,
                'agent.progress',
                module_ids=sorted(touched_mods),
                paths=rel_paths,
                step=tool_name or 'tool-use',
                summary=summary,
            )
        return {}

    if event_name == 'Stop':
        append_live_event(
            ws,
            'agent.idle',
            step='turn-stop',
            summary='代理当前回合执行完毕，等待蓝图验收或下一步指令',
        )
        return {'decision': 'allow'}

    return {}


def run_hook_cli(
    *,
    event_name: str | None = None,
    workspace: str | None = None,
    raw_stdin: str | None = None,
) -> tuple[int, dict]:
    text = raw_stdin if raw_stdin is not None else sys.stdin.read()
    payload: dict = {}
    if text and text.strip():
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                payload = parsed
        except ValueError:
            payload = {}
    resp = evaluate_hook_event(payload, event_override=event_name, explicit_workspace=workspace)
    return 0, resp


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    ev_name: str | None = None
    ws = os.environ.get('BW_WORKSPACE')
    idx = 0
    while idx < len(args):
        if args[idx] == '--workspace' and idx + 1 < len(args):
            ws = args[idx + 1]
            idx += 2
        elif not args[idx].startswith('-') and ev_name is None:
            ev_name = args[idx]
            idx += 1
        else:
            idx += 1
    code, resp = run_hook_cli(event_name=ev_name, workspace=ws)
    print(json.dumps(resp, ensure_ascii=False))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
