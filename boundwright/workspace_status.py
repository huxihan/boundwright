"""工作区生命周期状态探针（bw status）、环境健康自检（bw doctor）与蓝图定位（bw open）。

100% Python 3 标准库实现；仅经模块 4（document_expression_api）与模块 5（hardening_cli）公开入口交互。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from . import __version__
from .git_watcher import evaluate_git_and_workspace_sync, resolve_workspace_paths
from .paths import (
    CORE_MODULES,
    ensure_module_scripts_on_path,
    inspector_template_path,
    is_dev_checkout,
    module_skill_path,
    resolve_assets_root,
)

STAGE_LABELS = {
    'uninitialized': '未初始化（uninitialized）',
    'multi-repo-parent': '多仓协同父目录（multi-repo-parent）',
    'quickstart-ready': '单模块破冰已就绪（quickstart-ready）',
    'investigated': '已完成仓库取证（investigated）',
    'understanding-draft': '系统理解校对中（understanding-draft）',
    'modeled': '已生成标准理解模型（modeled）',
    'blueprint-pending-approval': '蓝图待负责人拍板（blueprint-pending-approval）',
    'approved-pending-hardening': '治理已拍板待硬化落盘（approved-pending-hardening）',
    'hardened-clean': '已硬化且验证通过（hardened-clean）',
    'hardened-needs-route': '已硬化但存在漂移或待回归模块（hardened-needs-route）',
    'stale-needs-review': '治理摘要已过期需复核（stale-needs-review）',
}


def _sandbox_git_env() -> dict[str, str]:
    return dict(
        os.environ,
        GIT_CONFIG_NOSYSTEM='1',
        GIT_CONFIG_GLOBAL='/dev/null',
        GIT_TERMINAL_PROMPT='0',
        GIT_OPTIONAL_LOCKS='0',
    )


def _read_json_if_exists(path: Path) -> dict | list | None:
    try:
        if not path.is_file() or path.is_symlink():
            return None
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _resolve_pointer_snapshot(store_dir: Path) -> tuple[dict | None, Path | None]:
    """读取 CURRENT.json 指针并定位最新快照目录或单文件快照。"""
    ptr = _read_json_if_exists(store_dir / 'CURRENT.json')
    if not isinstance(ptr, dict):
        return None, None
    rel_dir = ptr.get('directory')
    if isinstance(rel_dir, str) and rel_dir and '..' not in Path(rel_dir).parts:
        snap = store_dir / rel_dir
        if snap.is_dir():
            return ptr, snap
    rel_file = ptr.get('file')
    if isinstance(rel_file, str) and rel_file and '..' not in Path(rel_file).parts:
        snap_file = store_dir / 'snapshots' / rel_file
        if snap_file.is_file():
            return ptr, snap_file
    return None, None


def locate_latest_blueprint(workspace_root: Path, explicit_dir: Path | None = None) -> dict | None:
    """按优先级定位目标工作区（优先当前活跃 Git 分支槽位）最新 Statechart 蓝图快照与离线把关台路径。"""
    ws = workspace_root.resolve()
    if explicit_dir is not None:
        candidates = [explicit_dir.resolve()]
        resolved_slot = None
    else:
        resolved_slot = resolve_workspace_paths(ws)
        candidates = [
            resolved_slot['blueprintDir'],
            ws / '.boundwright/blueprint',
            ws / '.boundwright/self-bootstrap/blueprint',
            ws / 'blueprint',
        ]
    seen: set[Path] = set()
    for store_dir in candidates:
        if store_dir in seen:
            continue
        seen.add(store_dir)
        ptr, snap = _resolve_pointer_snapshot(store_dir)
        if ptr is not None and snap is not None and snap.is_dir():
            inspector = snap / 'inspector.html'
            index_md = snap / 'index.md'
            ir_path = snap / 'statechart-ir.json'
            info = {
                'storeDir': str(store_dir),
                'snapshotDir': str(snap),
                'revision': ptr.get('revision'),
                'identity': ptr.get('identity'),
                'inspectorHtml': str(inspector) if inspector.is_file() else None,
                'indexMd': str(index_md) if index_md.is_file() else None,
                'statechartIr': str(ir_path) if ir_path.is_file() else None,
            }
            if resolved_slot is not None:
                info['branch'] = resolved_slot['branch']
                info['branchSlot'] = resolved_slot['slot']
                info['branchSlotSynced'] = resolved_slot['currentSlotSynced']
            return info
    return None


def _discover_model_snapshot(ws: Path) -> Path | None:
    resolved_slot = resolve_workspace_paths(ws)
    for candidate in (resolved_slot['modelDir'], ws / '.boundwright/model', ws / '.boundwright/self-bootstrap/model'):
        _, snap = _resolve_pointer_snapshot(candidate)
        if snap is not None and snap.is_dir() and (snap / 'model.json').is_file():
            return snap
    return None


def _discover_understanding_work(ws: Path) -> Path | None:
    for direct in (ws / '.boundwright/work.json', ws / '.boundwright/self-bootstrap/work.json'):
        if direct.is_file():
            return direct
    und_root = ws / '.boundwright/understanding'
    if und_root.is_dir():
        _, snap = _resolve_pointer_snapshot(und_root)
        if snap is not None:
            return snap
        for sub in sorted(und_root.iterdir()):
            if sub.is_dir():
                _, sub_snap = _resolve_pointer_snapshot(sub)
                if sub_snap is not None:
                    return sub_snap
    return None


def _discover_investigation_bundle(ws: Path) -> Path | None:
    direct_candidates = [
        ws / '.boundwright/investigation/investigation-bundle.json',
        ws / '.boundwright/investigation/bundle.json',
        ws / '.boundwright/quickstart/investigation-bundle.json',
        ws / '.boundwright/self-bootstrap/investigation-bundle.json',
    ]
    for cand in direct_candidates:
        if cand.is_file():
            return cand
    inv_dir = ws / '.boundwright/investigation'
    if inv_dir.is_dir():
        for jfile in sorted(inv_dir.glob('*.json')):
            data = _read_json_if_exists(jfile)
            if isinstance(data, dict) and 'investigation' in data and 'technicalProfile' in data:
                return jfile
    runs_dir = ws / '.boundwright/runs'
    if runs_dir.is_dir():
        for jfile in sorted(runs_dir.rglob('*.json')):
            if '.sessions' in jfile.parts:
                continue
            data = _read_json_if_exists(jfile)
            if isinstance(data, dict) and 'investigation' in data and 'technicalProfile' in data:
                return jfile
    return None


def _check_ir_governance_state(ir: dict) -> dict:
    """检查 statechart-ir 的治理拍板完整性与模块绑定摘要是否过期。"""
    ensure_module_scripts_on_path('understanding-model', 'document-expression')
    from document_expression_api import module_binding  # noqa: WPS433

    ir_modules = {m['id']: m for m in ir.get('modules', ())}
    items_by_id = {i['id']: i for i in ir.get('governance', {}).get('items', ())}
    stale_modules: list[str] = []
    draft_modules: list[str] = []
    approved_modules: list[str] = []
    deferred_modules: list[str] = []

    for mg in ir.get('governance', {}).get('modules', ()):
        mid = mg['moduleId']
        mod = ir_modules.get(mid)
        if mod is None:
            continue
        mine = [items_by_id[iid] for iid in mg.get('itemIds', ()) if iid in items_by_id]
        machines = [sm for sm in ir.get('stateMachines', ()) if mid in sm.get('moduleIds', ())]
        edges = [b for b in ir.get('boundaries', ()) if mid in b.get('moduleIds', ())]
        recomputed = module_binding(mod, mine, machines, edges)
        dec = mg.get('decision') or {}
        status = dec.get('status')
        level = dec.get('level')
        if status == 'needs-review' or mg.get('bindingDigest') != recomputed:
            stale_modules.append(mid)
        elif status == 'draft' or level is None:
            draft_modules.append(mid)
        elif status == 'deferred' or level == 'L0':
            if dec.get('approvedDigest') and dec.get('approvedDigest') != recomputed:
                stale_modules.append(mid)
            else:
                deferred_modules.append(mid)
        elif status == 'approved':
            if dec.get('approvedDigest') != recomputed:
                stale_modules.append(mid)
            else:
                approved_modules.append(mid)

    return {
        'staleModules': sorted(set(stale_modules)),
        'draftModules': sorted(set(draft_modules)),
        'approvedModules': sorted(set(approved_modules)),
        'deferredModules': sorted(set(deferred_modules)),
    }


def _detect_anchor_drift(manifest: dict, ws: Path) -> tuple[list[str], list[str]]:
    """精确定位相对于 hardening-manifest 已漂移或缺失的受控源码路径及归属模块。"""
    import hashlib

    path_to_mods: dict[str, set[str]] = {}
    for mod in manifest.get('modules', ()):
        mid = mod['moduleId']
        for p in mod.get('ownedPaths', ()) + mod.get('pureKernelPaths', ()) + mod.get('entangledPaths', ()):
            path_to_mods.setdefault(p, set()).add(mid)
    for zone in manifest.get('protectedZones', ()):
        zmid = zone.get('moduleId')
        if zmid:
            for p in zone.get('paths', ()):
                path_to_mods.setdefault(p, set()).add(zmid)

    anchors = manifest.get('sourceAnchors') or {}
    if anchors.get('mode') == 'historical':
        return [], []

    drifted_paths: list[str] = []
    drifted_mods: set[str] = set()
    for entry in anchors.get('files', ()):
        rel = entry['path']
        target = ws / rel
        if not target.is_file():
            drifted_paths.append(rel)
            drifted_mods.update(path_to_mods.get(rel, ()))
            continue
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        expected = entry.get('actualDigest') if entry.get('digestScope') == 'fragment' and entry.get('actualDigest') else entry.get('expectedDigest')
        if expected and actual != expected:
            drifted_paths.append(rel)
            drifted_mods.update(path_to_mods.get(rel, ()))

    if (ws / '.git').exists():
        env = _sandbox_git_env()
        proc = subprocess.run(
            ['git', 'status', '--porcelain', '-uall'],
            cwd=ws,
            env=env,
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            git_paths = []
            for raw in proc.stdout.splitlines():
                if len(raw) > 3:
                    git_paths.append(raw[3:].strip().strip('"'))
            for zone in manifest.get('protectedZones', ()):
                zmid = zone.get('moduleId')
                for zp in zone.get('paths', ()):
                    zp_prefix = zp.rstrip('/') + '/'
                    for gp in git_paths:
                        if gp == zp or gp.startswith(zp_prefix):
                            if gp not in drifted_paths:
                                drifted_paths.append(gp)
                            if zmid:
                                drifted_mods.add(zmid)

    return sorted(set(drifted_paths)), sorted(drifted_mods)


def inspect_workspace_status(
    workspace_root: Path | str = '.',
    *,
    hardening_dir: Path | None = None,
    blueprint_dir: Path | None = None,
) -> dict:
    """确定性扫描工作区五模块产物与硬化状态，返回阶段诊断与唯一推荐的下一步指引。"""
    ws = Path(workspace_root).resolve()
    openspec_sync_warning: str | None = None
    if (ws / '.boundwright').is_dir() and (ws / 'openspec/changes').is_dir():
        try:
            from .workpacks import WorkpackError, sync_openspec_changes
            sync_openspec_changes(ws)
        except (WorkpackError, OSError) as exc:
            openspec_sync_warning = str(exc)
    resolved_slot = resolve_workspace_paths(ws)
    default_hdir = (
        resolved_slot['hardeningDir']
        if (resolved_slot['hardeningDir'] / 'CURRENT.json').is_file()
        else (ws / '.boundwright/hardening')
    )
    hdir = hardening_dir.resolve() if hardening_dir is not None else default_hdir
    bp_info = locate_latest_blueprint(ws, explicit_dir=blueprint_dir)
    latest_ir = (
        _read_json_if_exists(Path(bp_info['statechartIr']))
        if bp_info and bp_info.get('statechartIr')
        else None
    )
    ir_gov = _check_ir_governance_state(latest_ir) if isinstance(latest_ir, dict) else None

    h_ptr, h_snap = _resolve_pointer_snapshot(hdir)
    if h_ptr is not None and h_snap is not None and (h_snap / 'hardening-manifest.json').is_file():
        ensure_module_scripts_on_path('understanding-model', 'document-expression', 'repo-hardening')
        from hardening_cli import run_verification  # noqa: WPS433

        manifest = json.loads((h_snap / 'hardening-manifest.json').read_text(encoding='utf-8'))
        active_mods = [m['moduleId'] for m in manifest.get('modules', ()) if m.get('mode') == 'active-hardening']
        black_box_mods = [
            m['moduleId']
            for m in manifest.get('modules', ())
            if m.get('mode') == 'black-box-protected-zone' or m.get('governanceLevel') == 'L0'
        ]

        stale_mods = list(ir_gov['staleModules']) if ir_gov else []
        if isinstance(latest_ir, dict):
            ir_gov_by_mod = {
                g['moduleId']: (g.get('decision') or {}).get('approvedDigest') or g.get('bindingDigest')
                for g in latest_ir.get('governance', {}).get('modules', ())
            }
            for m in manifest.get('modules', ()):
                mid = m['moduleId']
                if mid in ir_gov_by_mod and m.get('approvedDigest') and ir_gov_by_mod[mid] != m.get('approvedDigest'):
                    stale_mods.append(mid)
        stale_mods = sorted(set(stale_mods))

        verification = run_verification(
            ws,
            hdir,
            require_runtime=True,
            current_ir=latest_ir if isinstance(latest_ir, dict) else None,
        )
        drifted_paths, drifted_mods = _detect_anchor_drift(manifest, ws)

        receipt_pending_mods: set[str] = set()
        receipts_doc = _read_json_if_exists(h_snap / 'run-receipts.json') or {}
        cmd_to_mods: dict[str, list[str]] = {}
        for r in receipts_doc.get('receipts', ()):
            cmd_to_mods[r['command']] = list(r.get('moduleIds', ()))
        for mod in manifest.get('modules', ()):
            for cmd in mod.get('testSuites', {}).get('tier1Unit', ()):
                cmd_to_mods.setdefault(cmd, []).append(mod['moduleId'])
        for issue in verification.get('runtimeReceipts', {}).get('issues', ()):
            for mid in cmd_to_mods.get(issue.get('command', ''), ()):
                receipt_pending_mods.add(mid)

        pending_mods = sorted(set(drifted_mods) | receipt_pending_mods)
        has_drift = bool(drifted_paths) or not verification['sourceAnchors']['passed']

        if stale_mods:
            stage = 'stale-needs-review'
            recommended = {
                'action': 'reapprove-governance',
                'summary': f"检测到模块 {', '.join(stale_mods)} 治理绑定摘要已过期，请先打开把关台复核重签挡位后再同步硬化清单。",
                'command': 'bw open --workspace .',
                'agentPrompt': '运行 /bw 复核已变更模块的状态图与治理挡位并重新同步硬化快照',
            }
        elif has_drift or not verification['passed']:
            stage = 'hardened-needs-route'
            focus_hint = ', '.join(pending_mods or drifted_paths or ['受影响模块'])
            cmd_hint = (
                f"bw route --workspace . {' '.join('--changed ' + p for p in drifted_paths[:3])}".strip()
                if drifted_paths
                else 'bw route --workspace .'
            )
            recommended = {
                'action': 'route-or-reanchor',
                'summary': (
                    f'检测到受控源码漂移或待验证模块（{focus_hint}）：请运行最小回归路由（bw route）与 '
                    'bw record-run 刷新实跑回执；若属纯实现重构请同步执行证据重锚定（reanchor_evidence）。'
                ),
                'command': cmd_hint,
                'agentPrompt': '运行 /bw 检查受控源码漂移、执行最小回归路由（bw route）或重锚定证据',
            }
        else:
            stage = 'hardened-clean'
            recommended = {
                'action': 'incremental-route',
                'summary': '当前硬化门禁与原生测试实跑回执全部绿灯；发起新需求改动时请通过 /bw 或 bw route 执行受控变更与最小回归。',
                'command': 'bw route --workspace .',
                'agentPrompt': '使用 /bw 评估新需求波及范围并按最小回归路由实施改动',
            }

        return {
            'workspace': str(ws),
            'stage': stage,
            'stageLabel': STAGE_LABELS[stage],
            'activeModuleCount': len(active_mods),
            'activeModules': active_mods,
            'blackBoxModuleCount': len(black_box_mods),
            'blackBoxModules': black_box_mods,
            'hasSourceDrift': has_drift,
            'driftedPaths': drifted_paths,
            'driftedModules': drifted_mods,
            'pendingModules': pending_mods,
            'hasStaleGovernance': bool(stale_mods),
            'staleModules': stale_mods,
            'verificationPassed': verification['passed'],
            'verificationStatus': verification['verificationStatus'],
            'blueprint': bp_info,
            'hardeningRevision': h_ptr.get('revision'),
            'recommendedNext': recommended,
        }

    if isinstance(latest_ir, dict) and ir_gov is not None:
        active_mods = ir_gov['approvedModules']
        black_box_mods = ir_gov['deferredModules']
        if ir_gov['staleModules']:
            stage = 'stale-needs-review'
            recommended = {
                'action': 'reapprove-governance',
                'summary': f"模块 {', '.join(ir_gov['staleModules'])} 治理摘要已过期，请复核状态图并重签挡位。",
                'command': 'bw open --workspace .',
                'agentPrompt': '使用 /bw 复核过期模块的治理挡位并更新蓝图快照',
            }
        elif ir_gov['draftModules'] or not ir_gov['approvedModules']:
            stage = 'blueprint-pending-approval'
            recommended = {
                'action': 'approve-blueprint',
                'summary': '离线 Statechart 把关台已生成，请审阅 inspector.html 并拍板各模块 L0–L3 治理挡位。',
                'command': 'bw open --workspace .',
                'agentPrompt': '打开离线把关台审阅风险切片，协助我完成 L0–L3 治理挡位拍板',
            }
        else:
            stage = 'approved-pending-hardening'
            recommended = {
                'action': 'plan-hardening',
                'summary': '模块治理挡位已拍板，下一步运行模块 5 生成硬化清单并实跑宿主原生最小回归。',
                'command': 'bw plan --help',
                'agentPrompt': '使用 /bw 将已获批的 Statechart 蓝图推进至模块 5 仓库硬化与实跑封存',
            }
        return {
            'workspace': str(ws),
            'stage': stage,
            'stageLabel': STAGE_LABELS[stage],
            'activeModuleCount': len(active_mods),
            'activeModules': active_mods,
            'blackBoxModuleCount': len(black_box_mods),
            'blackBoxModules': black_box_mods,
            'hasSourceDrift': False,
            'driftedPaths': [],
            'driftedModules': [],
            'pendingModules': ir_gov['draftModules'],
            'hasStaleGovernance': bool(ir_gov['staleModules']),
            'staleModules': ir_gov['staleModules'],
            'blueprint': bp_info,
            'recommendedNext': recommended,
        }

    model_snap = _discover_model_snapshot(ws)
    if model_snap is not None:
        return {
            'workspace': str(ws),
            'stage': 'modeled',
            'stageLabel': STAGE_LABELS['modeled'],
            'activeModuleCount': 0,
            'activeModules': [],
            'blackBoxModuleCount': 0,
            'blackBoxModules': [],
            'hasSourceDrift': False,
            'driftedPaths': [],
            'driftedModules': [],
            'pendingModules': [],
            'hasStaleGovernance': False,
            'staleModules': [],
            'modelSnapshot': str(model_snap),
            'recommendedNext': {
                'action': 'generate-blueprint',
                'summary': '已建立单轨标准理解模型，下一步生成双轨 Statechart 蓝图与单文件离线 inspector.html。',
                'command': '/bw',
                'agentPrompt': '使用 /bw 基于当前标准理解模型生成离线把关台 inspector.html 与治理处方',
            },
        }

    work_path = _discover_understanding_work(ws)
    if work_path is not None:
        return {
            'workspace': str(ws),
            'stage': 'understanding-draft',
            'stageLabel': STAGE_LABELS['understanding-draft'],
            'activeModuleCount': 0,
            'activeModules': [],
            'blackBoxModuleCount': 0,
            'blackBoxModules': [],
            'hasSourceDrift': False,
            'driftedPaths': [],
            'driftedModules': [],
            'pendingModules': [],
            'hasStaleGovernance': False,
            'staleModules': [],
            'understandingRecord': str(work_path),
            'recommendedNext': {
                'action': 'advance-to-model',
                'summary': '已存在模块 2 系统理解记录，下一步完成边界确认并构建单轨分层状态机模型。',
                'command': '/bw',
                'agentPrompt': '使用 /bw 接续当前系统理解记录，深化构建单轨标准理解模型',
            },
        }

    inv_path = _discover_investigation_bundle(ws)
    if inv_path is not None:
        return {
            'workspace': str(ws),
            'stage': 'investigated',
            'stageLabel': STAGE_LABELS['investigated'],
            'activeModuleCount': 0,
            'activeModules': [],
            'blackBoxModuleCount': 0,
            'blackBoxModules': [],
            'hasSourceDrift': False,
            'driftedPaths': [],
            'driftedModules': [],
            'pendingModules': [],
            'hasStaleGovernance': False,
            'staleModules': [],
            'investigationBundle': str(inv_path),
            'recommendedNext': {
                'action': 'align-understanding',
                'summary': '已完成模块 1 只读取证，下一步归纳业务模块边界并排查四类架构病灶。',
                'command': '/bw',
                'agentPrompt': '使用 /bw 承接调查包完成模块边界对齐与状态机建模',
            },
        }

    qs_req = ws / '.boundwright/quickstart/request.json'
    qs_data = _read_json_if_exists(qs_req)
    if isinstance(qs_data, dict):
        focus_items = (qs_data.get('scope') or {}).get('focus') or []
        focus_label = focus_items[0].split(':', 1)[-1] if focus_items else '<聚焦目录>'
        return {
            'workspace': str(ws),
            'stage': 'quickstart-ready',
            'stageLabel': STAGE_LABELS['quickstart-ready'],
            'activeModuleCount': 0,
            'activeModules': [],
            'blackBoxModuleCount': len((qs_data.get('scope') or {}).get('peripheral') or []),
            'blackBoxModules': [],
            'hasSourceDrift': False,
            'driftedPaths': [],
            'driftedModules': [],
            'pendingModules': [],
            'hasStaleGovernance': False,
            'staleModules': [],
            'quickstartRequest': str(qs_req),
            'recommendedNext': {
                'action': 'run-scoped-quickstart',
                'summary': f'已锁定聚焦目录 {focus_label} 并隔离外围黑盒目录，请在 Agent 中调用 /bw 一气呵成生成单模块把关台与最小回归。',
                'command': '/bw',
                'agentPrompt': f'使用 /bw 按 .boundwright/quickstart/request.json 完成 {focus_label} 的单模块极速破冰硬化',
            },
        }

    from .federation_kernel import FederationError, is_multi_repo_parent

    try:
        multi_parent, child_repos = is_multi_repo_parent(ws)
    except FederationError:
        multi_parent, child_repos = False, []
    if multi_parent:
        names = ', '.join(c['repo'] for c in child_repos)
        return {
            'workspace': str(ws),
            'stage': 'multi-repo-parent',
            'stageLabel': STAGE_LABELS['multi-repo-parent'],
            'activeModuleCount': 0,
            'activeModules': [],
            'blackBoxModuleCount': 0,
            'blackBoxModules': [],
            'hasSourceDrift': False,
            'driftedPaths': [],
            'driftedModules': [],
            'pendingModules': [],
            'hasStaleGovernance': False,
            'staleModules': [],
            'childGitRepos': child_repos,
            'recommendedNext': {
                'action': 'bootstrap-group',
                'summary': f'检测到当前非 Git 父目录下包含 {len(child_repos)} 个独立 Git 子仓库（{names}）：推荐以项目组模式批量独立挂载，保留各子仓独立分支槽与最小回归。',
                'command': 'bw bootstrap --group --workspace .',
                'agentPrompt': '运行 bw bootstrap --group --workspace . 初始化多仓项目组并逐子仓独立挂载',
            },
        }

    return {
        'workspace': str(ws),
        'stage': 'uninitialized',
        'stageLabel': STAGE_LABELS['uninitialized'],
        'activeModuleCount': 0,
        'activeModules': [],
        'blackBoxModuleCount': 0,
        'blackBoxModules': [],
        'hasSourceDrift': False,
        'driftedPaths': [],
        'driftedModules': [],
        'pendingModules': [],
        'hasStaleGovernance': False,
        'staleModules': [],
        'recommendedNext': {
            'action': 'scoped-quickstart',
            'summary': '当前仓库尚未接入 Boundwright：推荐首次使用“单模块极速破冰（bw quickstart --focus <目录>）”，或通过 /bw 发起“全仓冷启动调查”。',
            'command': 'bw quickstart --focus <业务子目录>',
            'agentPrompt': '使用 /bw 对当前仓库的某个核心子目录执行单模块极速破冰',
        },
        'startupGuides': [
            {
                'id': 'scoped-quickstart',
                'title': '单模块极速破冰（推荐首次使用）',
                'command': 'bw quickstart --focus <业务子目录>',
                'description': '仅锁定 1 个即将修改的业务子目录，其余顶层目录自动归入外围 L0 黑盒保护区，10 分钟产出离线 inspector.html 与最小回归护栏。',
            },
            {
                'id': 'full-cold-start',
                'title': '全仓冷启动调查',
                'command': 'bw install --workspace .  # 随后在 Agent 中输入 /bw',
                'description': '面向架构全局盘点：按模块 1→5 完整执行全仓取证、负责人边界校对、单轨状态机建模与分层硬化。',
            },
        ],
    }


def format_status_text(report: dict) -> str:
    """渲染高信噪比中文终端状态摘要。"""
    lines = [
        f"工作区: {report['workspace']}",
        f"当前阶段: {report['stageLabel']}",
        f"模块统计: 已激活硬化 {report['activeModuleCount']} 个 | L0 黑盒保护 {report['blackBoxModuleCount']} 个",
    ]
    if report.get('hasSourceDrift') or report.get('driftedModules'):
        mods = ', '.join(report.get('driftedModules') or []) or '未映射模块'
        paths = ', '.join(report.get('driftedPaths') or [])
        lines.append(f'源码漂移告警: 模块 [{mods}] 发生未同步改动 ({paths})')
    elif report.get('pendingModules'):
        lines.append(f"待验证模块: {', '.join(report['pendingModules'])}")
    if report.get('hasStaleGovernance'):
        lines.append(f"治理摘要过期: {', '.join(report.get('staleModules') or [])}")
    if report.get('childGitRepos'):
        repo_desc = ', '.join(f"{c['repo']} ({c['relPath']})" for c in report['childGitRepos'])
        lines.append(f'识别子仓库: {repo_desc}')

    rec = report['recommendedNext']
    lines.append(f"推荐下一步: {rec['summary']}")
    lines.append(f"  命令指引: {rec['command']}")
    lines.append(f"  Agent 提示词: {rec['agentPrompt']}")

    guides = report.get('startupGuides') or []
    if guides:
        lines.append('启动路径选择:')
        for idx, g in enumerate(guides, start=1):
            lines.append(f"  {idx}. {g['title']}: `{g['command']}` — {g['description']}")
    return '\n'.join(lines)


def _probe_skill_dir(skill_dir: Path) -> dict:
    try:
        if not skill_dir.exists():
            return {'status': 'not-installed', 'path': str(skill_dir)}
        skill_md = skill_dir / 'SKILL.md'
        manifest_file = skill_dir / '.bw-skill-manifest.json'
        if not skill_md.is_file():
            return {'status': 'broken', 'path': str(skill_dir), 'reason': '缺少 SKILL.md'}
        if manifest_file.is_file():
            meta = json.loads(manifest_file.read_text(encoding='utf-8'))
            if meta.get('managedBy') != 'boundwright':
                return {'status': 'custom-unmanaged', 'path': str(skill_dir)}
            return {'status': 'installed', 'path': str(skill_dir), 'version': meta.get('version')}
        return {'status': 'present-unmanaged', 'path': str(skill_dir)}
    except PermissionError:
        return {'status': 'sandbox-restricted', 'path': str(skill_dir)}
    except (OSError, ValueError) as exc:
        return {'status': 'broken', 'path': str(skill_dir), 'reason': str(exc)}


def run_doctor(workspace_root: Path | str = '.') -> dict:
    """执行 Python 版本、内置资产与离线模板、沙箱 Git、技能挂载及可选外部工具健康自检。"""
    ws = Path(workspace_root).resolve()
    checks: dict[str, dict] = {}

    py_ok = sys.version_info >= (3, 10)
    checks['python'] = {
        'required': True,
        'status': 'ok' if py_ok else 'error',
        'version': sys.version.split()[0],
        'executable': sys.executable,
    }

    try:
        assets_dir = resolve_assets_root()
        missing_mods = [m for m in CORE_MODULES if not module_skill_path(m).is_file()]
        tpl = inspector_template_path()
        tpl_ok = tpl.is_file() and tpl.stat().st_size > 1024
        assets_ok = not missing_mods and tpl_ok
        checks['bundledAssets'] = {
            'required': True,
            'status': 'ok' if assets_ok else 'error',
            'mode': 'dev-checkout' if is_dev_checkout() else 'installed-wheel',
            'assetsRoot': str(assets_dir),
            'inspectorTemplate': str(tpl),
            'inspectorTemplateReadable': tpl_ok,
            'missingModules': missing_mods,
        }
    except Exception as exc:  # pragma: no cover
        checks['bundledAssets'] = {'required': True, 'status': 'error', 'error': str(exc)}

    git_bin = shutil.which('git')
    if not git_bin:
        checks['sandboxGit'] = {'required': True, 'status': 'error', 'reason': '未找到 git 可执行文件'}
    else:
        env = _sandbox_git_env()
        ver_proc = subprocess.run(['git', '--version'], env=env, capture_output=True, text=True)
        is_git_repo = (ws / '.git').exists()
        repo_probe_ok = True
        if is_git_repo:
            st_proc = subprocess.run(['git', 'status', '--porcelain'], cwd=ws, env=env, capture_output=True, text=True)
            repo_probe_ok = st_proc.returncode == 0
        git_ok = ver_proc.returncode == 0 and repo_probe_ok
        checks['sandboxGit'] = {
            'required': True,
            'status': 'ok' if git_ok else 'error',
            'version': (ver_proc.stdout or '').strip(),
            'workspaceIsGitRepo': is_git_repo,
        }

    ws_skill = _probe_skill_dir(ws / '.agents/skills/bw')
    global_skill = _probe_skill_dir(Path.home() / '.agents/skills/bw')
    skills_broken = ws_skill['status'] == 'broken' or global_skill['status'] == 'broken'
    checks['skillsMount'] = {
        'required': False,
        'status': 'error' if skills_broken else 'ok',
        'workspaceSkill': ws_skill,
        'globalSkill': global_skill,
    }

    from .installer import probe_onboarding
    from .workpacks import adapter_status, openspec_recommendation

    onboarding = probe_onboarding(ws)
    checks['onboarding'] = onboarding
    cli = onboarding['openspecCli']
    optional: dict[str, dict] = {'openspec': {'status': cli['status'], 'version': cli.get('version', '')}}
    for tool_name in ('gh', 'node'):
        tpath = shutil.which(tool_name)
        if not tpath:
            optional[tool_name] = {'status': 'missing'}
        else:
            tproc = subprocess.run([tpath, '--version'], capture_output=True, text=True)
            first_line = (tproc.stdout or tproc.stderr or '').strip().splitlines()
            optional[tool_name] = {
                'status': 'available' if tproc.returncode == 0 else 'unavailable',
                'version': first_line[0] if first_line else '',
            }
    checks['optionalTools'] = optional

    wp_st = adapter_status(ws)
    local_project_ready = onboarding['openspecProject']['status'] == 'ready'
    if not wp_st['configured']:
        wp_st['selected'] = 'openspec' if cli['status'] == 'available' and local_project_ready else 'builtin'
    recommendation = None
    if cli['status'] != 'unavailable' and not onboarding['openspecProject'].get('reason'):
        recommendation = openspec_recommendation(wp_st)
    checks['workpackAdapter'] = {
        'required': False,
        'status': 'ok',
        'selected': wp_st['selected'],
        'configured': wp_st['configured'],
        'source': wp_st['source'],
        'openspecAvailable': wp_st['openspecAvailable'],
        'openspecRoot': wp_st['openspecRoot'],
        'openspecVersion': optional['openspec'].get('version', ''),
        'builtinRoot': wp_st['builtinRoot'],
        'recommendation': recommendation,
    }

    healthy = (
        checks['python']['status'] == 'ok'
        and checks['bundledAssets']['status'] == 'ok'
        and checks['sandboxGit']['status'] == 'ok'
        and checks['skillsMount']['status'] == 'ok'
    )
    return {
        'bwVersion': __version__,
        'workspace': str(ws),
        'healthy': healthy,
        'checks': checks,
    }


def format_doctor_text(report: dict) -> str:
    c = report['checks']
    wp = c.get('workpackAdapter') or {}
    onboarding = c['onboarding']
    cli_status = onboarding['openspecCli']['status']
    os_desc = {
        'available': f"可用 ({wp.get('openspecVersion') or 'CLI'})",
        'missing': '未安装（可选）',
        'unavailable': '命令不可用（可选）',
    }[cli_status]
    project_status = {
        'ready': '已初始化', 'uninitialized': '未初始化',
        'external-store': '使用外部 store', 'unavailable': '无法读取', 'unverified': '配置待验证',
    }[onboarding['openspecProject']['status']]
    plugin_status = {
        'missing': '待安装', 'installed': '已安装', 'conflict': '目标冲突',
        'unsupported': '未检测到受支持宿主', 'busy': '其他进程在安装',
    }[onboarding['plugin']['status']]
    lines = [
        f"Boundwright v{report['bwVersion']} 环境自检 ({'健康 ✓' if report['healthy'] else '存在异常 ✗'})",
        f"- Python 运行时: [{c['python']['status']}] {c['python'].get('version')} ({c['python'].get('executable')})",
        f"- 内置规程与离线模板: [{c['bundledAssets']['status']}] 模式={c['bundledAssets'].get('mode')}",
        f"- 沙箱 Git 链路: [{c['sandboxGit']['status']}] {c['sandboxGit'].get('version', c['sandboxGit'].get('reason', ''))}",
        f"- 工作区技能 (.agents/skills/bw): {c['skillsMount']['workspaceSkill']['status']}",
        f"- 全局技能 (~/.agents/skills/bw): {c['skillsMount']['globalSkill']['status']}",
        f"- 工作包适配器: {wp.get('selected', 'builtin')}（来源={wp.get('source', 'auto')}）| OpenSpec: {os_desc}",
        f'- OpenSpec 工作区: {project_status} | Boundwright原生插件: {plugin_status}',
        f"- 可选工具: gh={c['optionalTools']['gh']['status']}, node={c['optionalTools']['node']['status']}",
    ]
    return '\n'.join(lines)
