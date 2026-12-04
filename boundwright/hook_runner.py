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

from .git_watcher import (
    _extract_scope_from_artifacts,
    _matches_path_or_prefix,
    probe_git_state,
    resolve_workspace_paths,
)
from .intent_store import append_live_event, intents_dir
from .paths import ensure_module_scripts_on_path
from .workpacks import WorkpackError, builtin_root, get_workpack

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


def _extract_candidate_rel_paths(ws: Path, tool_args: dict) -> list[str]:
    rels: list[str] = []
    raw_candidates: list[str] = []
    for key in PATH_ARG_KEYS:
        val = tool_args.get(key)
        if isinstance(val, str) and val.strip():
            raw_candidates.append(val.strip())
    edits = tool_args.get('edits') or tool_args.get('files')
    if isinstance(edits, list):
        for item in edits:
            if isinstance(item, dict):
                for key in PATH_ARG_KEYS:
                    v = item.get(key)
                    if isinstance(v, str) and v.strip():
                        raw_candidates.append(v.strip())

    for raw in raw_candidates:
        p = Path(raw)
        resolved = p.resolve() if p.is_absolute() else (ws / p).resolve()
        try:
            rel = resolved.relative_to(ws).as_posix()
        except ValueError:
            continue
        if rel and not rel.startswith('.boundwright/'):
            rels.append(rel)
    return sorted(set(rels))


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
    if norm == 'assets/bw/playground/PLAYGROUND.md':
        return True
    if re.fullmatch(r'assets/[^/]+\.svg', norm):
        return True
    if re.fullmatch(r'assets/[^/]+/(?:SKILL\.md|contracts/.+|references/.+)', norm):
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
        if not rel_paths or tool_name in READ_ONLY_TOOL_NAMES:
            return {'decision': 'allow'}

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
            wp_name = (running_intent.get('payload') or {}).get('workpack')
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
