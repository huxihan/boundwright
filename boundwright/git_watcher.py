"""本地按 Git 分支分槽快照隔离、跨分支切换热切/分叉预警与受控文件异动监听器（boundwright/git_watcher.py）。

100% Python 3 标准库实现：
- 将当前 Git 分支映射为防碰撞安全目录名 `.boundwright/branches/<slot>/`，隔离各分支模型、蓝图与硬化快照指针；
- 维护 `.boundwright/ACTIVE_BRANCH.json`，并对尚未启用分支分槽的旧工作区路径（`.boundwright/blueprint` 等）保持平滑向后兼容；
- 提供毫秒级文件指纹探针与后台守护线程 `GitWorkspaceWatcher`，自动感知 `git switch`、`HEAD` 提交移动以及受控/黑盒源码改动。
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import uuid
from typing import Callable


def sandbox_git_env() -> dict[str, str]:
    return dict(
        os.environ,
        GIT_CONFIG_NOSYSTEM='1',
        GIT_CONFIG_GLOBAL='/dev/null',
        GIT_TERMINAL_PROMPT='0',
        GIT_OPTIONAL_LOCKS='0',
    )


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


def branch_slot_name(branch: str | None) -> str:
    """将 Git 分支名规范化为安全目录槽位名（`<slug>-<short_sha>`），防止 `feat/a-b` 与 `feat-a/b` 碰撞。"""
    raw = (branch or 'default').strip() or 'default'
    slug = re.sub(r'[^A-Za-z0-9._-]+', '-', raw).strip('.-_')[:40] or 'branch'
    short_hash = hashlib.sha256(raw.encode('utf-8')).hexdigest()[:8]
    return f'{slug}-{short_hash}'


def _resolve_git_dir(ws: Path) -> Path | None:
    dot_git = ws / '.git'
    if dot_git.is_dir():
        return dot_git
    if dot_git.is_file():
        try:
            content = dot_git.read_text(encoding='utf-8').strip()
        except OSError:
            return None
        if content.startswith('gitdir:'):
            raw_dir = content.split(':', 1)[1].strip()
            resolved = (ws / raw_dir).resolve()
            if resolved.is_dir():
                return resolved
    return None


def _read_packed_ref(git_dir: Path, ref_name: str) -> str | None:
    for candidate_root in (git_dir, git_dir.parent.parent if (git_dir / 'commondir').is_file() else None):
        if candidate_root is None:
            continue
        packed = candidate_root / 'packed-refs'
        if not packed.is_file():
            continue
        try:
            for line in packed.read_text(encoding='utf-8').splitlines():
                if not line or line.startswith(('#', '^')):
                    continue
                parts = line.strip().split(' ', 1)
                if len(parts) == 2 and parts[1].strip() == ref_name:
                    return parts[0].strip()
        except OSError:
            continue
    return None


def probe_git_state(workspace_root: Path | str) -> dict:
    """读取工作区当前 Git 分支、HEAD 提交与对应分支槽标识（优先直接读 `.git/HEAD` 实现亚毫秒探测）。"""
    ws = Path(workspace_root).resolve()
    git_dir = _resolve_git_dir(ws)
    if git_dir is None:
        return {
            'isGitRepo': False,
            'branch': 'default',
            'detached': False,
            'headCommit': None,
            'shortCommit': None,
            'slot': branch_slot_name('default'),
        }

    head_file = git_dir / 'HEAD'
    try:
        head_raw = head_file.read_text(encoding='utf-8').strip()
    except OSError:
        head_raw = ''

    branch = 'HEAD'
    detached = False
    commit: str | None = None

    if head_raw.startswith('ref:'):
        ref_target = head_raw.split(':', 1)[1].strip()
        if ref_target.startswith('refs/heads/'):
            branch = ref_target[len('refs/heads/'):]
        else:
            branch = ref_target
        ref_file = git_dir / ref_target
        if not ref_file.is_file() and (git_dir / 'commondir').is_file():
            try:
                common_rel = (git_dir / 'commondir').read_text(encoding='utf-8').strip()
                ref_file = (git_dir / common_rel / ref_target).resolve()
            except OSError:
                pass
        if ref_file.is_file():
            try:
                commit = ref_file.read_text(encoding='utf-8').strip() or None
            except OSError:
                commit = None
        if commit is None:
            commit = _read_packed_ref(git_dir, ref_target)
    elif re.fullmatch(r'[0-9a-fA-F]{40}', head_raw):
        detached = True
        commit = head_raw.lower()
        branch = f'detached-{commit[:8]}'
    else:
        env = sandbox_git_env()
        br_proc = subprocess.run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=ws, env=env, capture_output=True, text=True)
        rev_proc = subprocess.run(['git', 'rev-parse', '--verify', 'HEAD'], cwd=ws, env=env, capture_output=True, text=True)
        if br_proc.returncode == 0 and br_proc.stdout.strip():
            branch = br_proc.stdout.strip()
        if rev_proc.returncode == 0 and rev_proc.stdout.strip():
            commit = rev_proc.stdout.strip()
        if branch == 'HEAD' and commit:
            detached = True
            branch = f'detached-{commit[:8]}'

    return {
        'isGitRepo': True,
        'branch': branch,
        'detached': detached,
        'headCommit': commit,
        'shortCommit': commit[:8] if commit else None,
        'slot': branch_slot_name(branch),
    }


def branch_slot_dir(workspace_root: Path | str, branch: str | None = None) -> Path:
    ws = Path(workspace_root).resolve()
    slot = branch_slot_name(branch) if branch is not None else probe_git_state(ws)['slot']
    return ws / '.boundwright/branches' / slot


def _slot_has_any_store(slot_dir: Path) -> bool:
    if not slot_dir.is_dir():
        return False
    for sub in ('blueprint', 'model', 'hardening', 'understanding'):
        if (slot_dir / sub / 'CURRENT.json').is_file():
            return True
    if (slot_dir / 'BASELINE.json').is_file() or (slot_dir / 'work.json').is_file():
        return True
    return False


def read_active_branch_pointer(workspace_root: Path | str) -> dict | None:
    ws = Path(workspace_root).resolve()
    data = _read_json(ws / '.boundwright/ACTIVE_BRANCH.json')
    return data if isinstance(data, dict) else None


def write_active_branch_pointer(
    workspace_root: Path | str,
    *,
    branch: str,
    slot: str,
    head_commit: str | None,
    synced: bool,
) -> dict:
    ws = Path(workspace_root).resolve()
    payload = {
        'branch': branch,
        'slot': slot,
        'headCommit': head_commit,
        'synced': synced,
        'updatedAt': _utc_now(),
    }
    _atomic_write_json(ws / '.boundwright/ACTIVE_BRANCH.json', payload)
    return payload


def _hash_files(ws: Path, rel_paths: list[str]) -> dict[str, str]:
    digests: dict[str, str] = {}
    for rel in sorted(set(rel_paths)):
        if not rel or '..' in Path(rel).parts:
            continue
        fpath = ws / rel
        if fpath.is_file() and not fpath.is_symlink():
            digests[rel] = hashlib.sha256(fpath.read_bytes()).hexdigest()
    return digests


def record_branch_slot_baseline(
    workspace_root: Path | str,
    *,
    branch: str | None = None,
    head_commit: str | None = None,
    model_binding: dict | None = None,
    controlled_paths: list[str] | None = None,
    protected_paths: list[str] | None = None,
) -> dict:
    """在当前或指定分支槽位记录 Git 基准提交、模型绑定与受控文件摘要，并激活 ACTIVE_BRANCH.json。"""
    ws = Path(workspace_root).resolve()
    git_state = probe_git_state(ws)
    target_branch = branch if branch is not None else git_state['branch']
    target_commit = head_commit if head_commit is not None else git_state['headCommit']
    slot = branch_slot_name(target_branch)
    sdir = ws / '.boundwright/branches' / slot
    sdir.mkdir(parents=True, exist_ok=True)

    c_paths = sorted(set(controlled_paths or ()))
    p_paths = sorted(set(protected_paths or ()))
    file_digests = _hash_files(ws, c_paths + p_paths)

    baseline = {
        'branch': target_branch,
        'slot': slot,
        'headCommit': target_commit,
        'modelBinding': model_binding,
        'controlledPaths': c_paths,
        'protectedPaths': p_paths,
        'fileDigests': file_digests,
        'updatedAt': _utc_now(),
    }
    _atomic_write_json(sdir / 'BASELINE.json', baseline)
    write_active_branch_pointer(
        ws,
        branch=target_branch,
        slot=slot,
        head_commit=target_commit,
        synced=True,
    )
    return baseline


def resolve_workspace_paths(workspace_root: Path | str, *, branch: str | None = None) -> dict:
    """解析当前分支有效的模型/蓝图/硬化存储目录，平滑兼容未启用多分支槽的旧工作区布局。"""
    ws = Path(workspace_root).resolve()
    git_state = probe_git_state(ws)
    cur_branch = branch if branch is not None else git_state['branch']
    cur_slot = branch_slot_name(cur_branch)
    branches_root = ws / '.boundwright/branches'
    cur_slot_dir = branches_root / cur_slot
    has_multi_branch = branches_root.is_dir() and any(
        child.is_dir() and _slot_has_any_store(child)
        for child in branches_root.iterdir()
    )
    cur_slot_ready = _slot_has_any_store(cur_slot_dir)

    if cur_slot_ready:
        return {
            'mode': 'branch-slot',
            'branch': cur_branch,
            'slot': cur_slot,
            'slotDir': cur_slot_dir,
            'currentSlotSynced': True,
            'blueprintDir': cur_slot_dir / 'blueprint',
            'modelDir': cur_slot_dir / 'model',
            'hardeningDir': cur_slot_dir / 'hardening',
            'understandingDir': cur_slot_dir / 'understanding',
            'investigationDir': cur_slot_dir / 'investigation',
            'baselinePath': cur_slot_dir / 'BASELINE.json',
        }

    if has_multi_branch:
        active_ptr = read_active_branch_pointer(ws)
        fallback_slot_dir = None
        fallback_branch = None
        if active_ptr and isinstance(active_ptr.get('slot'), str):
            cand = branches_root / active_ptr['slot']
            if _slot_has_any_store(cand):
                fallback_slot_dir = cand
                fallback_branch = active_ptr.get('branch')
        if fallback_slot_dir is None:
            for child in sorted(branches_root.iterdir()):
                if child.is_dir() and _slot_has_any_store(child):
                    fallback_slot_dir = child
                    base_doc = _read_json(child / 'BASELINE.json')
                    fallback_branch = base_doc.get('branch') if isinstance(base_doc, dict) else child.name
                    break
        if fallback_slot_dir is not None:
            return {
                'mode': 'branch-diverged-fallback',
                'branch': cur_branch,
                'slot': cur_slot,
                'slotDir': cur_slot_dir,
                'fallbackBranch': fallback_branch,
                'fallbackSlotDir': fallback_slot_dir,
                'currentSlotSynced': False,
                'blueprintDir': fallback_slot_dir / 'blueprint',
                'modelDir': fallback_slot_dir / 'model',
                'hardeningDir': fallback_slot_dir / 'hardening',
                'understandingDir': fallback_slot_dir / 'understanding',
                'investigationDir': fallback_slot_dir / 'investigation',
                'baselinePath': fallback_slot_dir / 'BASELINE.json',
            }

    # 旧工作区 / 本仓自举向后兼容路径
    legacy_bp = ws / '.boundwright/blueprint'
    self_bp = ws / '.boundwright/self-bootstrap/blueprint'
    use_self = not (legacy_bp / 'CURRENT.json').is_file() and (self_bp / 'CURRENT.json').is_file()
    base_root = (ws / '.boundwright/self-bootstrap') if use_self else (ws / '.boundwright')
    return {
        'mode': 'legacy-root',
        'branch': cur_branch,
        'slot': cur_slot,
        'slotDir': cur_slot_dir,
        'currentSlotSynced': True,
        'blueprintDir': base_root / 'blueprint',
        'modelDir': base_root / 'model',
        'hardeningDir': ws / '.boundwright/hardening',
        'understandingDir': base_root / 'understanding',
        'investigationDir': base_root / 'investigation',
        'baselinePath': ws / '.boundwright/BASELINE.json',
    }


def _extract_scope_from_artifacts(ws: Path, resolved: dict) -> tuple[dict[str, set[str]], set[str], dict | None]:
    """从硬化清单、蓝图 statechart-ir 与 quickstart 配置中提取模块受控路径映射、L0 保护禁区与基准元数据。"""
    path_to_mods: dict[str, set[str]] = {}
    protected_paths: set[str] = set()

    baseline_doc = _read_json(resolved['baselinePath'])
    if not isinstance(baseline_doc, dict):
        baseline_doc = None
    else:
        for p in baseline_doc.get('protectedPaths', ()):
            protected_paths.add(p)

    # 1) 尝试读取 hardening-manifest.json
    h_ptr = _read_json(resolved['hardeningDir'] / 'CURRENT.json')
    if isinstance(h_ptr, dict) and isinstance(h_ptr.get('directory'), str):
        h_manifest = _read_json(resolved['hardeningDir'] / h_ptr['directory'] / 'hardening-manifest.json')
        if isinstance(h_manifest, dict):
            for mod in h_manifest.get('modules', ()):
                mid = mod['moduleId']
                paths = list(mod.get('ownedPaths', ())) + list(mod.get('pureKernelPaths', ())) + list(mod.get('entangledPaths', ()))
                for p in paths:
                    path_to_mods.setdefault(p, set()).add(mid)
                if mod.get('mode') == 'black-box-protected-zone' or mod.get('governanceLevel') == 'L0':
                    protected_paths.update(paths)
            for zone in h_manifest.get('protectedZones', ()):
                zmid = zone.get('moduleId')
                for zp in zone.get('paths', ()):
                    protected_paths.add(zp)
                    if zmid:
                        path_to_mods.setdefault(zp, set()).add(zmid)

    # 2) 尝试读取蓝图 statechart-ir.json
    bp_ptr = _read_json(resolved['blueprintDir'] / 'CURRENT.json')
    if isinstance(bp_ptr, dict) and isinstance(bp_ptr.get('directory'), str):
        ir = _read_json(resolved['blueprintDir'] / bp_ptr['directory'] / 'statechart-ir.json')
        if isinstance(ir, dict):
            gov_levels = {
                g['moduleId']: (g.get('decision') or {}).get('level')
                for g in ir.get('governance', {}).get('modules', ())
            }
            for mod in ir.get('modules', ()):
                mid = mod['id']
                own = mod.get('ownership') or {}
                m_paths = [
                    p
                    for bucket in ('owned', 'entangledDrift')
                    for u in own.get(bucket, ())
                    for p in u.get('paths', ())
                ]
                for p in m_paths:
                    path_to_mods.setdefault(p, set()).add(mid)
                if gov_levels.get(mid) == 'L0':
                    protected_paths.update(m_paths)

    # 3) 尝试读取 quickstart request 外围保护目录
    qs = _read_json(ws / '.boundwright/quickstart/request.json')
    if isinstance(qs, dict):
        for item in (qs.get('scope') or {}).get('peripheral', ()):
            rel = str(item).split(':', 1)[-1].strip('/')
            if rel:
                protected_paths.add(rel)

    return path_to_mods, protected_paths, baseline_doc


def _matches_path_or_prefix(candidate: str, target_or_dir: str) -> bool:
    norm_cand = candidate.strip('/')
    norm_target = target_or_dir.strip('/')
    if not norm_cand or not norm_target:
        return False
    return norm_cand == norm_target or norm_cand.startswith(norm_target + '/')


def _git_dirty_and_diff_paths(ws: Path, baseline_commit: str | None, current_commit: str | None) -> tuple[list[str], list[str]]:
    if not (_resolve_git_dir(ws)):
        return [], []
    env = sandbox_git_env()
    dirty: list[str] = []
    st_proc = subprocess.run(['git', 'status', '--porcelain', '-uall'], cwd=ws, env=env, capture_output=True, text=True)
    if st_proc.returncode == 0:
        for line in st_proc.stdout.splitlines():
            if len(line) > 3:
                raw_path = line[3:].strip()
                if ' -> ' in raw_path:
                    raw_path = raw_path.split(' -> ', 1)[1]
                dirty.append(raw_path.strip('"'))

    committed_diff: list[str] = []
    if baseline_commit and current_commit and baseline_commit != current_commit:
        diff_proc = subprocess.run(
            ['git', 'diff', '--name-only', baseline_commit, current_commit],
            cwd=ws,
            env=env,
            capture_output=True,
            text=True,
        )
        if diff_proc.returncode == 0:
            committed_diff = [ln.strip() for ln in diff_proc.stdout.splitlines() if ln.strip()]
        else:
            committed_diff = ['<commit-history-diverged>']
    return sorted(set(dirty)), sorted(set(committed_diff))


def evaluate_git_and_workspace_sync(
    workspace_root: Path | str,
    *,
    previous_branch: str | None = None,
    auto_activate_slot: bool = True,
) -> dict:
    """综合评估当前工作区 Git 分支同步状态、跨分支切换、受控源码漂移与 L0 黑盒越界告警。"""
    ws = Path(workspace_root).resolve()
    git_state = probe_git_state(ws)
    cur_branch = git_state['branch']
    cur_commit = git_state['headCommit']
    cur_slot = git_state['slot']

    active_ptr = read_active_branch_pointer(ws)
    prior_branch = previous_branch or (active_ptr.get('branch') if active_ptr else None)
    branch_switched = bool(prior_branch and prior_branch != cur_branch)

    resolved = resolve_workspace_paths(ws, branch=cur_branch)
    path_to_mods, protected_paths, baseline_doc = _extract_scope_from_artifacts(ws, resolved)

    baseline_branch = baseline_doc.get('branch') if baseline_doc else None
    baseline_commit = baseline_doc.get('headCommit') if baseline_doc else None

    dirty_paths, committed_diff = _git_dirty_and_diff_paths(ws, baseline_commit, cur_commit)

    # 结合文件摘要比对（即使在未纳入 git 追踪或无新提交场景也能精准检出文件手改）
    digest_drifted: list[str] = []
    if baseline_doc and isinstance(baseline_doc.get('fileDigests'), dict):
        for rel, expected_sha in baseline_doc['fileDigests'].items():
            fpath = ws / rel
            if not fpath.is_file():
                digest_drifted.append(rel)
            elif hashlib.sha256(fpath.read_bytes()).hexdigest() != expected_sha:
                digest_drifted.append(rel)

    h_ptr = _read_json(resolved['hardeningDir'] / 'CURRENT.json')
    if isinstance(h_ptr, dict) and isinstance(h_ptr.get('directory'), str):
        h_manifest = _read_json(resolved['hardeningDir'] / h_ptr['directory'] / 'hardening-manifest.json')
        if isinstance(h_manifest, dict):
            anchors = h_manifest.get('sourceAnchors') or {}
            if anchors.get('mode') != 'historical':
                for entry in anchors.get('files', ()):
                    rel = entry['path']
                    fpath = ws / rel
                    expected = (
                        entry.get('actualDigest')
                        if entry.get('digestScope') == 'fragment' and entry.get('actualDigest')
                        else entry.get('expectedDigest')
                    )
                    if not fpath.is_file() or (expected and hashlib.sha256(fpath.read_bytes()).hexdigest() != expected):
                        digest_drifted.append(rel)

    working_changed = sorted(set(dirty_paths) | set(digest_drifted))
    drifted_paths: list[str] = []
    drifted_mods: set[str] = set()
    protected_violations: list[str] = []

    controlled_targets = sorted(path_to_mods.keys()) + (baseline_doc.get('controlledPaths', []) if baseline_doc else [])
    for chg in working_changed:
        matched_controlled = False
        for ctrl in controlled_targets:
            if _matches_path_or_prefix(chg, ctrl):
                matched_controlled = True
                drifted_mods.update(path_to_mods.get(ctrl, ()))
        for prot in protected_paths:
            if _matches_path_or_prefix(chg, prot):
                protected_violations.append(chg)
                drifted_mods.update(path_to_mods.get(prot, ()))
        if matched_controlled or chg in protected_violations:
            drifted_paths.append(chg)

    drifted_paths = sorted(set(drifted_paths))
    protected_violations = sorted(set(protected_violations))
    drifted_modules = sorted(drifted_mods)

    # 判断是否存在分支级分叉（切往尚无对应槽快照的新分支，或当前分支 HEAD 已偏离基准提交）
    commit_diverged = bool(baseline_commit and cur_commit and baseline_commit != cur_commit)
    slot_missing_on_branch = resolved['mode'] == 'branch-diverged-fallback' or (
        baseline_branch is not None and baseline_branch != cur_branch
    )
    is_diverged = slot_missing_on_branch or commit_diverged

    if auto_activate_slot and resolved['mode'] == 'branch-slot' and not is_diverged:
        if active_ptr is None or active_ptr.get('branch') != cur_branch or active_ptr.get('headCommit') != cur_commit:
            write_active_branch_pointer(
                ws,
                branch=cur_branch,
                slot=cur_slot,
                head_commit=cur_commit,
                synced=True,
            )

    if is_diverged:
        mode = 'diverged'
        freeze_actions = True
        if slot_missing_on_branch:
            fb = resolved.get('fallbackBranch') or baseline_branch or '旧基准'
            message = f'已切换至分支 {cur_branch}（尚无独立蓝图快照，当前暂以 {fb} 快照参考展示）；已冻结改造下发，请先执行当前分支增量同步。'
        else:
            message = f'当前分支 {cur_branch} 的 HEAD ({git_state["shortCommit"]}) 已偏离蓝图基准 ({str(baseline_commit)[:8]})；已冻结基于旧基准的改造下发。'
    elif protected_violations:
        mode = 'protected-violation'
        freeze_actions = True
        message = f'告警：检测到外围 L0 黑盒保护区文件发生改动（{", ".join(protected_violations)}），已阻断自动改造下发。'
    elif drifted_paths:
        mode = 'dirty'
        freeze_actions = False
        mod_txt = ', '.join(drifted_modules) if drifted_modules else '已纳管范围'
        message = f'检测到模块 [{mod_txt}] 存在未同步源码改动（{", ".join(drifted_paths)}），建议增量刷新蓝图或运行最小回归。'
    elif branch_switched:
        mode = 'switched-clean'
        freeze_actions = False
        message = f'已跟随工作区热切换至分支 {cur_branch} 对应的蓝图快照。'
    else:
        mode = 'clean'
        freeze_actions = False
        message = f'当前分支 {cur_branch} 蓝图快照与工作区源码同步一致。'

    return {
        'mode': mode,
        'branch': cur_branch,
        'previousBranch': prior_branch,
        'branchSwitched': branch_switched,
        'detached': git_state['detached'],
        'headCommit': cur_commit,
        'shortCommit': git_state['shortCommit'],
        'slot': cur_slot,
        'storageMode': resolved['mode'],
        'currentSlotSynced': not is_diverged,
        'baselineBranch': baseline_branch or resolved.get('fallbackBranch'),
        'baselineCommit': baseline_commit,
        'committedDiffPaths': committed_diff,
        'driftedPaths': drifted_paths,
        'driftedModules': drifted_modules,
        'protectedZoneViolations': protected_violations,
        'freezeActions': freeze_actions,
        'message': message,
        'syncCommand': f'bw serve --workspace "{ws}" --sync-branch',
        'checkedAt': _utc_now(),
    }


class GitWorkspaceWatcher:
    """轻量低开销（单次指纹探测 < 2ms）Git 分支与受控文件异动监听守护器。"""

    def __init__(
        self,
        workspace_root: Path | str,
        *,
        interval_sec: float = 1.5,
        on_event: Callable[[dict], None] | None = None,
    ) -> None:
        self.workspace = Path(workspace_root).resolve()
        self.interval_sec = max(0.05, float(interval_sec))
        self.on_event = on_event
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_fingerprint: tuple | None = None
        self._last_state: dict | None = None
        self._lock = threading.Lock()

    def _fast_fingerprint(self) -> tuple:
        git_dir = _resolve_git_dir(self.workspace)
        head_txt = ''
        ref_mtime = 0
        index_mtime = 0
        if git_dir is not None:
            head_path = git_dir / 'HEAD'
            try:
                head_txt = head_path.read_text(encoding='utf-8').strip()
            except OSError:
                head_txt = ''
            if head_txt.startswith('ref:'):
                ref_rel = head_txt.split(':', 1)[1].strip()
                ref_path = git_dir / ref_rel
                try:
                    ref_mtime = ref_path.stat().st_mtime_ns
                except OSError:
                    ref_mtime = 0
            idx_path = git_dir / 'index'
            try:
                index_mtime = idx_path.stat().st_mtime_ns
            except OSError:
                index_mtime = 0

        resolved = resolve_workspace_paths(self.workspace)
        path_to_mods, protected_paths, baseline_doc = _extract_scope_from_artifacts(self.workspace, resolved)
        watched_rels = set(path_to_mods.keys()) | set(protected_paths)
        if baseline_doc:
            watched_rels.update(baseline_doc.get('controlledPaths', ()))
            watched_rels.update(baseline_doc.get('protectedPaths', ()))

        file_stats: list[tuple[str, int, int]] = []
        for rel in sorted(watched_rels):
            target = self.workspace / rel
            if target.is_file():
                st = target.stat()
                file_stats.append((rel, st.st_mtime_ns, st.st_size))
            elif target.is_dir():
                for child in sorted(target.rglob('*')):
                    if child.is_file() and '__pycache__' not in child.parts:
                        cst = child.stat()
                        file_stats.append((child.relative_to(self.workspace).as_posix(), cst.st_mtime_ns, cst.st_size))

        bp_ptr = resolved['blueprintDir'] / 'CURRENT.json'
        bp_mtime = bp_ptr.stat().st_mtime_ns if bp_ptr.is_file() else 0
        return (head_txt, ref_mtime, index_mtime, bp_mtime, tuple(file_stats))

    def poll_once(self, *, force: bool = False) -> dict | None:
        """执行一次快速探针；若状态相较上次发生变化，返回并广播 `git.changed` 事件字典。"""
        with self._lock:
            fp = self._fast_fingerprint()
            if not force and self._last_fingerprint == fp and self._last_state is not None:
                return None

            prev_branch = self._last_state['branch'] if self._last_state else None
            state = evaluate_git_and_workspace_sync(self.workspace, previous_branch=prev_branch)
            self._last_fingerprint = self._fast_fingerprint()

            prev_comparable = (
                {k: v for k, v in self._last_state.items() if k != 'checkedAt'}
                if self._last_state
                else None
            )
            cur_comparable = {k: v for k, v in state.items() if k != 'checkedAt'}
            is_first = self._last_state is None
            self._last_state = state

            if is_first and not force:
                return None
            if not force and prev_comparable == cur_comparable:
                return None

            event = {'type': 'git.changed', 'payload': state}
            if self.on_event is not None:
                self.on_event(event)
            return event

    def current_state(self) -> dict:
        with self._lock:
            if self._last_state is None:
                self._last_state = evaluate_git_and_workspace_sync(self.workspace)
                self._last_fingerprint = self._fast_fingerprint()
            return dict(self._last_state)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self.current_state()

        def _loop() -> None:
            while not self._stop_event.wait(self.interval_sec):
                try:
                    self.poll_once()
                except Exception:  # pragma: no cover
                    continue

        self._thread = threading.Thread(target=_loop, name='bw-git-watcher', daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None

    def __enter__(self) -> GitWorkspaceWatcher:
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()
