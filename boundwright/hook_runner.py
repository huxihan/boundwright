"""原生 Agent 生命周期钩子执行器（boundwright/hook_runner.py）。

100% Python 3 标准库实现，兼容 Antigravity / Claude Code / Codex 标准 stdin JSON 钩子协议：
- `PreToolUse`：在写文件工具落盘前检查当前激活分支槽位的 `L0` 黑盒保护禁区（`protectedZones`），
  发现越界写入企图立即返回 `{"decision": "deny", "reason": "..."}` 事前阻断；
- `PostToolUse`：在已纳管工作区中将工具修改的模块与文件追加写入 `.boundwright/runs/live-events.jsonl`，
  驱动交互式蓝图实时点亮施工进度；
- `Stop`：在代理回合收尾时记录 `agent.idle` 事件，触发守护服务即时刷新快照与差异战报。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

from .git_watcher import (
    _extract_scope_from_artifacts,
    _matches_path_or_prefix,
    resolve_workspace_paths,
)
from .intent_store import append_live_event

PATH_ARG_KEYS = (
    'Path',
    'path',
    'file_path',
    'filePath',
    'TargetFile',
    'target_file',
    'FilePath',
)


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
            reason = (
                f"Boundwright L0 黑盒保护禁区拦截：禁止写入受保护路径 {', '.join(v_list)}{mod_desc}。"
                '该范围当前处于 L0 暂缓改造封禁状态，请仅在授权模块白名单内施工，或先由负责人在蓝图中调整治理挡位。'
            )
            append_live_event(
                ws,
                'hook.blocked',
                module_ids=sorted(violated_mods),
                paths=v_list,
                step='pre-tool-blocked',
                status='blocked',
                summary=f'拦截越界写入 L0 黑盒路径：{", ".join(v_list)}',
                extra={'toolName': tool_name},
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
