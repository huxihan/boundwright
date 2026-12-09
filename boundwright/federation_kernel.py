"""多仓库项目组编组、跨机器逻辑别名寻址与跨仓契约联邦纯核（boundwright/federation_kernel.py）。

100% Python 3 标准库零外部依赖实现：
- 双模项目组管理：父目录 `.boundwright-group.json` 共享清单 + `~/.boundwright/workspaces.json` 离散仓库 `groupId`/`alias` 编组；
- 非 Git 多子仓父目录智能探测（`is_multi_repo_parent`），防止将多子仓父目录误注册为退化的非 Git 单工作区；
- 仓内独立 `.boundwright/peers.json` 维护公开契约面（`publishedContracts`）与跨仓消费链接（`peerLinks`），零侵入单仓 `model.json`；
- 三级确定性跨机器离线寻址（项目组清单 → 本仓 `repoMap` 相对路径 → 本机注册表别名/远端归一化标识/唯一目录名）；
- 单向声明、双向自动聚合（`consumedByPeers`）与缺仓只读优雅降级（`UNRESOLVED_PEER`）。
"""
from __future__ import annotations

import configparser
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import re
import uuid

from .git_watcher import probe_git_state
from .workspace_status import locate_latest_blueprint

CONTRACT_VERSION = '1.0'
GROUP_MANIFEST_FILENAME = '.boundwright-group.json'
PEERS_REL_PATH = '.boundwright/peers.json'
ALIAS_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$')
CONTRACT_KINDS = (
    'http-api',
    'rpc-mcp',
    'event-stream',
    'shared-schema',
    'auth-assertion',
    'other',
)
IGNORED_SCAN_DIRS = frozenset({
    '.git',
    '.boundwright',
    '.agents',
    '.github',
    '.venv',
    'venv',
    'env',
    'node_modules',
    '__pycache__',
    'dist',
    'build',
    'target',
    'vendor',
    'openspec',
})


class FederationError(ValueError):
    """项目组清单、逻辑别名或跨仓契约配置校验异常。"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_bw_home(explicit_home: Path | str | None = None) -> Path:
    if explicit_home is not None:
        return Path(explicit_home).expanduser().resolve()
    env_home = os.environ.get('BOUNDWRIGHT_HOME') or os.environ.get('BW_HOME')
    if env_home:
        return Path(env_home).expanduser().resolve()
    return (Path.home() / '.boundwright').resolve()


def _registry_file(explicit_home: Path | str | None = None) -> Path:
    return _resolve_bw_home(explicit_home) / 'workspaces.json'


def _load_registry_entries(explicit_home: Path | str | None = None) -> list[dict]:
    reg_path = _registry_file(explicit_home)
    try:
        if not reg_path.is_file() or reg_path.is_symlink():
            return []
        data = json.loads(reg_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    items = data.get('workspaces') if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    return [x for x in items if isinstance(x, dict) and isinstance(x.get('path'), str)]


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    tmp = path.parent / f'.tmp-{path.name}-{uuid.uuid4().hex[:8]}'
    try:
        with open(tmp, 'wb') as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def validate_alias(value: str, label: str = '逻辑别名') -> str:
    clean = str(value or '').strip()
    if not ALIAS_PATTERN.fullmatch(clean):
        raise FederationError(
            f'{label}格式非法：{value!r}（仅允许字母、数字、点、下划线与连字符，字母或数字开头，最长 63 位，严禁使用路径分隔符）'
        )
    return clean


def _validate_relative_repo_path(raw_path: str, *, allow_parent_traversal: bool, label: str = 'path') -> str:
    clean = str(raw_path or '').strip()
    if not clean:
        raise FederationError(f'{label} 不能为空')
    if (
        clean.startswith('~')
        or os.path.isabs(clean)
        or re.match(r'^[A-Za-z]:', clean)
        or clean.startswith('\\\\')
    ):
        raise FederationError(f'{label} 必须使用相对路径，禁止写入本机绝对路径或盘符路径：{raw_path!r}')
    posix_str = clean.replace('\\', '/')
    if posix_str.startswith('/'):
        raise FederationError(f'{label} 必须使用相对路径：{raw_path!r}')
    parts = [p for p in PurePosixPath(posix_str).parts if p not in ('', '.')]
    if not parts:
        raise FederationError(f'{label} 不能指向当前目录自身：{raw_path!r}')
    if not allow_parent_traversal and '..' in parts:
        raise FederationError(f'共享配置中的 {label} 禁止越出根目录（..）：{raw_path!r}')
    norm = '/'.join(parts)
    if norm.startswith('../') or norm == '..':
        return norm
    return f'./{norm}'


def _resolve_confined_member_path(base_dir: Path, norm_rel: str, label: str) -> Path:
    resolved_base = base_dir.resolve()
    parts = [p for p in PurePosixPath(norm_rel).parts if p not in ('', '.')]
    cur = resolved_base
    for part in parts:
        cur = cur / part
        if cur.is_symlink():
            raise FederationError(f'{label} 禁止通过符号链接指向项目组外部目录: {norm_rel}')
    abs_path = cur.resolve()
    if abs_path == resolved_base or not abs_path.is_relative_to(resolved_base):
        raise FederationError(f'{label} 解析结果越出了项目组父目录边界: {norm_rel}')
    return abs_path


def _sanitize_slug(raw: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '-', raw.strip()).strip('-._')
    return (cleaned or 'repo')[:63]


def discover_child_git_repos(parent_dir: Path | str, *, max_depth: int = 2) -> list[dict]:
    """扫描两层以内的非隐藏子目录，发现所有独立 Git 子仓库（命中 .git 后不再向内递归）。"""
    root = Path(parent_dir).expanduser().resolve()
    if not root.is_dir():
        return []

    found_paths: list[Path] = []

    def _walk(cur: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            entries = sorted(cur.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return
        for child in entries:
            name = child.name
            if name.startswith('.') or name in IGNORED_SCAN_DIRS:
                continue
            try:
                if child.is_symlink() or not child.is_dir():
                    continue
            except OSError:
                continue
            if (child / '.git').exists():
                found_paths.append(child.resolve())
            elif depth < max_depth:
                _walk(child, depth + 1)

    _walk(root, 1)

    name_counts: dict[str, int] = {}
    for p in found_paths:
        base = _sanitize_slug(p.name)
        name_counts[base] = name_counts.get(base, 0) + 1

    used_aliases: set[str] = set()
    results: list[dict] = []
    for p in found_paths:
        rel_posix = p.relative_to(root).as_posix()
        base = _sanitize_slug(p.name)
        if name_counts.get(base, 0) > 1:
            candidate = _sanitize_slug(rel_posix.replace('/', '-'))
        else:
            candidate = base
        alias = candidate
        idx = 2
        while alias in used_aliases:
            alias = f'{candidate[:58]}-{idx}'
            idx += 1
        used_aliases.add(alias)
        git_state = probe_git_state(p)
        results.append({
            'repo': alias,
            'relPath': f'./{rel_posix}',
            'path': str(p),
            'branch': git_state.get('branch'),
            'headCommit': git_state.get('headCommit'),
            'boundwrightInitialized': (p / '.boundwright').is_dir(),
        })
    results.sort(key=lambda item: (item['repo'], item['relPath']))
    return results


def is_multi_repo_parent(target_dir: Path | str) -> tuple[bool, list[dict]]:
    """判断目标目录是否为非 Git 多子仓父目录（自身无 .git 且无正式单仓蓝图快照，含显式项目组清单或 >=2 个子 Git 仓）。"""
    root = Path(target_dir).expanduser().resolve()
    if not root.is_dir():
        return False, []
    if (root / '.git').exists():
        return False, []
    manifest_file = root / GROUP_MANIFEST_FILENAME
    if manifest_file.is_symlink():
        raise FederationError(f'拒绝加载符号链接项目组清单: {manifest_file}')
    if manifest_file.is_file():
        grp = load_group_manifest(manifest_file)
        children = [
            {
                'repo': m['repo'],
                'relPath': m['relPath'],
                'path': m['path'],
                'branch': m.get('branch'),
                'boundwrightInitialized': (Path(m['path']) / '.boundwright').is_dir() if m['exists'] else False,
            }
            for m in grp['members']
        ]
        return True, children
    if locate_latest_blueprint(root) is not None:
        return False, []
    children = discover_child_git_repos(root, max_depth=2)
    return len(children) >= 2, children


def group_manifest_path(parent_dir: Path | str) -> Path:
    return Path(parent_dir).expanduser().resolve() / GROUP_MANIFEST_FILENAME


def write_group_manifest(
    parent_dir: Path | str,
    *,
    group_id: str,
    members: list[dict],
    name: str | None = None,
) -> dict:
    """校验并原子写入 `<parent_dir>/.boundwright-group.json`（强制相对路径与唯一逻辑别名）。"""
    root = Path(parent_dir).expanduser().resolve()
    if not root.is_dir():
        raise FederationError(f'项目组父目录不存在: {root}')
    clean_gid = validate_alias(group_id, '项目组标识 groupId')
    if not isinstance(members, list) or not members:
        raise FederationError('项目组成员列表 members 不能为空')

    seen_aliases: set[str] = set()
    seen_paths: set[str] = set()
    normalized_members: list[dict] = []
    for item in members:
        if not isinstance(item, dict):
            raise FederationError('项目组成员条目必须为对象')
        alias = validate_alias(str(item.get('repo') or ''), '成员逻辑别名 repo')
        if alias in seen_aliases:
            raise FederationError(f'项目组 {clean_gid} 内存在重复的成员逻辑别名: {alias}')
        raw_rel = str(item.get('path') or item.get('relPath') or '')
        norm_rel = _validate_relative_repo_path(raw_rel, allow_parent_traversal=False, label=f'成员 {alias} 的 path')
        if norm_rel in seen_paths:
            raise FederationError(f'项目组 {clean_gid} 内存在重复的成员相对路径: {norm_rel}')
        seen_aliases.add(alias)
        seen_paths.add(norm_rel)
        entry: dict = {'repo': alias, 'path': norm_rel}
        role = str(item.get('role') or '').strip()
        if role:
            entry['role'] = role
        normalized_members.append(entry)

    payload = {
        'contractVersion': CONTRACT_VERSION,
        'groupId': clean_gid,
        'name': (str(name).strip() if name else '') or clean_gid,
        'updatedAt': _utc_now(),
        'members': normalized_members,
    }
    _atomic_write_json(group_manifest_path(root), payload)
    return load_group_manifest(group_manifest_path(root))


def load_group_manifest(manifest_file: Path | str) -> dict:
    """加载并严格校验 `.boundwright-group.json`，解析各成员本地目录状态。"""
    raw_mpath = Path(manifest_file).expanduser()
    if raw_mpath.is_symlink():
        raise FederationError(f'拒绝加载符号链接项目组清单: {raw_mpath}')
    mpath = raw_mpath.resolve()
    try:
        data = json.loads(mpath.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise FederationError(f'读取项目组清单失败 ({mpath}): {exc}') from exc
    if not isinstance(data, dict) or data.get('contractVersion') != CONTRACT_VERSION:
        raise FederationError(f'项目组清单契约版本不受支持（需 contractVersion="1.0"）: {mpath}')

    clean_gid = validate_alias(str(data.get('groupId') or ''), '项目组标识 groupId')
    raw_members = data.get('members')
    if not isinstance(raw_members, list) or not raw_members:
        raise FederationError(f'项目组清单 members 必须为非空数组: {mpath}')

    base_dir = mpath.parent
    seen_aliases: set[str] = set()
    members_out: list[dict] = []
    for item in raw_members:
        if not isinstance(item, dict):
            raise FederationError(f'项目组清单成员格式非法: {mpath}')
        alias = validate_alias(str(item.get('repo') or ''), '成员逻辑别名 repo')
        if alias in seen_aliases:
            raise FederationError(f'项目组清单存在重复成员逻辑别名 {alias}: {mpath}')
        seen_aliases.add(alias)
        norm_rel = _validate_relative_repo_path(
            str(item.get('path') or ''),
            allow_parent_traversal=False,
            label=f'成员 {alias} 的 path',
        )
        abs_path = _resolve_confined_member_path(base_dir, norm_rel, f'成员 {alias} 的 path')
        exists = abs_path.is_dir()
        git_state = probe_git_state(abs_path) if exists else {'branch': None, 'isGitRepo': False}
        members_out.append({
            'repo': alias,
            'relPath': norm_rel,
            'path': str(abs_path),
            'role': str(item.get('role') or '').strip() or None,
            'exists': exists,
            'branch': git_state.get('branch'),
            'isGitRepo': git_state.get('isGitRepo', False),
        })

    return {
        'contractVersion': CONTRACT_VERSION,
        'groupId': clean_gid,
        'name': str(data.get('name') or clean_gid).strip() or clean_gid,
        'manifestPath': str(mpath),
        'rootDir': str(base_dir),
        'members': members_out,
    }


def find_enclosing_group_manifest(workspace_root: Path | str) -> Path | None:
    """在当前目录、父目录或上两层目录查找归属当前工作区的 `.boundwright-group.json`。"""
    ws = Path(workspace_root).expanduser().resolve()
    direct = ws / GROUP_MANIFEST_FILENAME
    if direct.is_file() and not direct.is_symlink():
        return direct
    cur = ws.parent
    for _ in range(2):
        cand = cur / GROUP_MANIFEST_FILENAME
        if cand.is_file() and not cand.is_symlink():
            try:
                grp = load_group_manifest(cand)
            except FederationError:
                return cand
            if any(Path(m['path']).resolve() == ws for m in grp['members']):
                return cand
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def join_registry_group(
    workspace_root: Path | str,
    *,
    group_id: str,
    alias: str | None = None,
    group_name: str | None = None,
    role: str | None = None,
    explicit_home: Path | str | None = None,
) -> dict:
    """将离散工作区登记入 `~/.boundwright/workspaces.json` 并绑定 `groupId` 与组内唯一 `alias`。"""
    ws = Path(workspace_root).expanduser().resolve()
    if not ws.is_dir():
        raise FederationError(f'目标工作区目录不存在: {ws}')
    clean_gid = validate_alias(group_id, '项目组标识 groupId')
    clean_alias = validate_alias(alias or _sanitize_slug(ws.name), '成员逻辑别名 alias')

    existing = _load_registry_entries(explicit_home)
    for item in existing:
        try:
            other_p = Path(item['path']).expanduser().resolve()
        except OSError:
            continue
        if other_p == ws:
            continue
        if item.get('groupId') == clean_gid and item.get('alias') == clean_alias:
            raise FederationError(
                f'项目组 {clean_gid} 中已存在使用别名 {clean_alias} 的其他仓库: {other_p}'
            )

    git_state = probe_git_state(ws)
    now = _utc_now()
    prev_entry = next(
        (x for x in existing if Path(x['path']).expanduser().resolve() == ws),
        {},
    )
    entry: dict = {
        **prev_entry,
        'path': str(ws),
        'name': str(prev_entry.get('name') or ws.name),
        'alias': clean_alias,
        'groupId': clean_gid,
        'groupName': (str(group_name).strip() if group_name else '') or str(prev_entry.get('groupName') or clean_gid),
        'branch': git_state['branch'],
        'isGitRepo': git_state['isGitRepo'],
        'lastActiveAt': now,
    }
    if role is not None:
        clean_role = str(role).strip()
        if clean_role:
            entry['role'] = clean_role
        else:
            entry.pop('role', None)

    filtered = [x for x in existing if Path(x['path']).expanduser().resolve() != ws]
    reg_path = _registry_file(explicit_home)
    _atomic_write_json(
        reg_path,
        {'version': '1.0', 'updatedAt': now, 'workspaces': [entry, *filtered]},
    )
    return entry


def resolve_workspace_group(
    workspace_root: Path | str,
    *,
    explicit_home: Path | str | None = None,
) -> dict | None:
    """合并 `.boundwright-group.json` 与 `workspaces.json` 解析当前工作区所属项目组完整视图。"""
    ws = Path(workspace_root).expanduser().resolve()
    reg_entries = _load_registry_entries(explicit_home)
    manifest_file = find_enclosing_group_manifest(ws)

    if manifest_file is not None:
        grp = load_group_manifest(manifest_file)
        gid = grp['groupId']
        members = list(grp['members'])
        seen_paths = {Path(m['path']).resolve() for m in members}
        seen_aliases = {m['repo'] for m in members}
        merged_registry = False
        for item in reg_entries:
            if item.get('groupId') != gid:
                continue
            try:
                p = Path(item['path']).expanduser().resolve()
            except OSError:
                continue
            if not p.is_dir() or p in seen_paths:
                continue
            alias = str(item.get('alias') or _sanitize_slug(p.name))
            if alias in seen_aliases:
                continue
            git_state = probe_git_state(p)
            members.append({
                'repo': alias,
                'relPath': None,
                'path': str(p),
                'role': item.get('role'),
                'exists': True,
                'branch': git_state.get('branch'),
                'isGitRepo': git_state.get('isGitRepo', False),
            })
            seen_paths.add(p)
            seen_aliases.add(alias)
            merged_registry = True
        return {
            'groupId': gid,
            'name': grp['name'],
            'source': 'hybrid' if merged_registry else 'manifest',
            'manifestPath': grp['manifestPath'],
            'rootDir': grp['rootDir'],
            'members': members,
        }

    matched_reg = next(
        (x for x in reg_entries if Path(x['path']).expanduser().resolve() == ws and x.get('groupId')),
        None,
    )
    if matched_reg is not None:
        gid = str(matched_reg['groupId'])
        gname = str(matched_reg.get('groupName') or gid)
        members = []
        seen_paths: set[Path] = set()
        for item in reg_entries:
            if item.get('groupId') != gid:
                continue
            try:
                p = Path(item['path']).expanduser().resolve()
            except OSError:
                continue
            if not p.is_dir() or p in seen_paths:
                continue
            seen_paths.add(p)
            git_state = probe_git_state(p)
            members.append({
                'repo': str(item.get('alias') or _sanitize_slug(p.name)),
                'relPath': None,
                'path': str(p),
                'role': item.get('role'),
                'exists': True,
                'branch': git_state.get('branch'),
                'isGitRepo': git_state.get('isGitRepo', False),
            })
        return {
            'groupId': gid,
            'name': gname,
            'source': 'registry',
            'manifestPath': None,
            'rootDir': None,
            'members': members,
        }

    def _build_parent_dir_group(parent_root: Path, children: list[dict]) -> dict:
        gid = _sanitize_slug(parent_root.name)
        gname = parent_root.name or gid
        members_list = []
        for c in children:
            cp = Path(c['path']).resolve()
            members_list.append({
                'repo': c['repo'],
                'relPath': c.get('relPath'),
                'path': str(cp),
                'role': None,
                'exists': cp.is_dir(),
                'branch': c.get('branch'),
                'isGitRepo': True,
            })
        return {
            'groupId': gid,
            'name': gname,
            'source': 'parent-dir',
            'manifestPath': None,
            'rootDir': str(parent_root),
            'members': members_list,
        }

    try:
        ws_is_parent, ws_children = is_multi_repo_parent(ws)
    except FederationError:
        ws_is_parent, ws_children = False, []
    if ws_is_parent and ws_children:
        return _build_parent_dir_group(ws, ws_children)

    registered_paths: set[Path] = set()
    for item in reg_entries:
        raw_p = item.get('path')
        if isinstance(raw_p, str) and raw_p.strip():
            try:
                registered_paths.add(Path(raw_p).expanduser().resolve())
            except OSError:
                continue

    cur_anc = ws.parent
    for _ in range(2):
        if cur_anc in registered_paths:
            try:
                anc_is_parent, anc_children = is_multi_repo_parent(cur_anc)
            except FederationError:
                anc_is_parent, anc_children = False, []
            if anc_is_parent and any(Path(c['path']).resolve() == ws for c in anc_children):
                return _build_parent_dir_group(cur_anc, anc_children)
        if cur_anc.parent == cur_anc:
            break
        cur_anc = cur_anc.parent

    return None


def list_grouped_workspaces(
    current_ws: Path | str | None = None,
    *,
    explicit_home: Path | str | None = None,
) -> list[dict]:
    """返回按「当前项目组置顶（含已注册多子仓父目录）→ 其他已注册项目」排序的工作区列表，兼容现有 WorkspaceSummary 契约。"""
    cur_path: Path | None = None
    if current_ws is not None and str(current_ws).strip():
        try:
            cand = Path(str(current_ws).strip()).expanduser().resolve()
            if cand.is_dir():
                cur_path = cand
        except OSError:
            cur_path = None

    reg_entries = _load_registry_entries(explicit_home)
    registered_paths: set[Path] = set()
    for item in reg_entries:
        raw_p = item.get('path')
        if isinstance(raw_p, str) and raw_p.strip():
            try:
                p = Path(raw_p).expanduser().resolve()
                if p.is_dir():
                    registered_paths.add(p)
            except OSError:
                continue

    # 预先识别注册表中已登记的多子仓父目录，确保未激活该目录时子仓也归入对应仓库组
    registered_parents: dict[Path, tuple[str, str, list[dict]]] = {}
    child_to_parent: dict[Path, tuple[Path, str, str]] = {}
    for rp in sorted(registered_paths):
        try:
            is_mp, mp_children = is_multi_repo_parent(rp)
        except FederationError:
            is_mp, mp_children = False, []
        if is_mp and mp_children:
            mf = rp / GROUP_MANIFEST_FILENAME
            if mf.is_file():
                try:
                    loaded_mf = load_group_manifest(mf)
                    pgid = loaded_mf['groupId']
                    pgname = loaded_mf['name']
                except FederationError:
                    pgid = _sanitize_slug(rp.name)
                    pgname = rp.name or pgid
            else:
                pgid = _sanitize_slug(rp.name)
                pgname = rp.name or pgid
            registered_parents[rp] = (pgid, pgname, mp_children)
            for c in mp_children:
                cp = Path(c['path']).resolve()
                if cp not in child_to_parent:
                    child_to_parent[cp] = (rp, pgid, pgname)

    try:
        active_group = resolve_workspace_group(cur_path, explicit_home=explicit_home) if cur_path else None
    except FederationError:
        active_group = None
    seen: set[Path] = set()
    out: list[dict] = []

    if active_group is not None:
        gid = active_group['groupId']
        gname = active_group['name']
        existing_members = [m for m in active_group['members'] if m.get('exists')]
        active_root_str = active_group.get('rootDir')
        active_root: Path | None = Path(active_root_str).resolve() if isinstance(active_root_str, str) and active_root_str else None
        include_root = bool(
            active_root is not None
            and active_root.is_dir()
            and (
                active_root == cur_path
                or active_root in registered_paths
                or bool(active_group.get('manifestPath'))
            )
        )
        if include_root and active_root is not None:
            seen.add(active_root)
            out.append({
                'path': str(active_root),
                'name': gname,
                'alias': gid,
                'branch': None,
                'groupId': gid,
                'groupName': gname,
                'inCurrentGroup': True,
                'role': 'group-root',
                'workspaceKind': 'group',
                'isGroupRoot': True,
                'memberCount': len(existing_members),
            })

        for m in existing_members:
            p = Path(m['path']).resolve()
            if p in seen:
                continue
            seen.add(p)
            out.append({
                'path': str(p),
                'name': m['repo'],
                'alias': m['repo'],
                'branch': m.get('branch'),
                'groupId': gid,
                'groupName': gname,
                'inCurrentGroup': True,
                'role': m.get('role'),
                'workspaceKind': 'group',
                'isGroupRoot': False,
                'parentGroupPath': str(active_root) if include_root and active_root is not None else None,
            })

    if cur_path is not None and cur_path not in seen and not (cur_path / GROUP_MANIFEST_FILENAME).is_file():
        git_state = probe_git_state(cur_path)
        seen.add(cur_path)
        out.insert(0, {
            'path': str(cur_path),
            'name': cur_path.name,
            'alias': None,
            'branch': git_state.get('branch'),
            'groupId': None,
            'groupName': None,
            'inCurrentGroup': False,
            'role': None,
            'workspaceKind': 'single',
            'isGroupRoot': False,
        })

    for item in reg_entries:
        raw = item.get('path')
        if not isinstance(raw, str) or not raw.strip():
            continue
        try:
            p = Path(raw).expanduser().resolve()
        except OSError:
            continue
        if not p.is_dir() or p in seen:
            continue

        if p in registered_parents:
            pgid, pgname, mp_children = registered_parents[p]
            seen.add(p)
            existing_children = [c for c in mp_children if Path(c['path']).is_dir()]
            out.append({
                'path': str(p),
                'name': pgname,
                'alias': pgid,
                'branch': None,
                'groupId': pgid,
                'groupName': pgname,
                'inCurrentGroup': False,
                'role': 'group-root',
                'workspaceKind': 'group',
                'isGroupRoot': True,
                'memberCount': len(existing_children),
            })
            for c in existing_children:
                cp = Path(c['path']).resolve()
                if cp in seen:
                    continue
                seen.add(cp)
                out.append({
                    'path': str(cp),
                    'name': c['repo'],
                    'alias': c['repo'],
                    'branch': c.get('branch'),
                    'groupId': pgid,
                    'groupName': pgname,
                    'inCurrentGroup': False,
                    'role': None,
                    'workspaceKind': 'group',
                    'isGroupRoot': False,
                    'parentGroupPath': str(p),
                })
            continue

        seen.add(p)
        git_state = probe_git_state(p)
        item_gid = item.get('groupId') if isinstance(item.get('groupId'), str) else None
        item_gname = item.get('groupName') if isinstance(item.get('groupName'), str) else item_gid
        parent_group_path: str | None = None
        if not item_gid and p in child_to_parent:
            parent_p, pgid, pgname = child_to_parent[p]
            item_gid = pgid
            item_gname = pgname
            parent_group_path = str(parent_p)
        item_alias = item.get('alias') if isinstance(item.get('alias'), str) else None
        out.append({
            'path': str(p),
            'name': str(item_alias or item.get('name') or p.name),
            'alias': item_alias,
            'branch': git_state.get('branch') or (item.get('branch') if isinstance(item.get('branch'), str) else None),
            'groupId': item_gid,
            'groupName': item_gname,
            'inCurrentGroup': False,
            'role': item.get('role') if isinstance(item.get('role'), str) else None,
            'workspaceKind': 'group' if item_gid else 'single',
            'isGroupRoot': False,
            'parentGroupPath': parent_group_path,
        })

    return out


def allowed_federated_workspaces(
    seed_workspace: Path | str,
    *,
    explicit_home: Path | str | None = None,
) -> dict[str, Path]:
    """构造守护服务允许访问的白名单映射（支持规范化路径字符串或逻辑别名寻址）。"""
    seed = Path(seed_workspace).expanduser().resolve()
    allowed: dict[str, Path] = {}
    try:
        is_parent, _ = is_multi_repo_parent(seed)
    except FederationError:
        is_parent = False
    if seed.is_dir():
        allowed[str(seed)] = seed

    try:
        grp = resolve_workspace_group(seed, explicit_home=explicit_home)
    except FederationError:
        grp = None
    if grp is not None:
        root_dir_str = grp.get('rootDir')
        if isinstance(root_dir_str, str) and root_dir_str:
            root_p = Path(root_dir_str).resolve()
            if root_p.is_dir():
                allowed[str(root_p)] = root_p
        for m in grp['members']:
            if not m.get('exists'):
                continue
            mp = Path(m['path']).resolve()
            allowed[str(mp)] = mp
            allowed[m['repo']] = mp

    for item in _load_registry_entries(explicit_home):
        try:
            rp = Path(item['path']).expanduser().resolve()
        except OSError:
            continue
        if not rp.is_dir():
            continue
        allowed[str(rp)] = rp
        alias = item.get('alias')
        if isinstance(alias, str) and alias and alias not in allowed:
            allowed[alias] = rp
    return allowed


# ---------------------------------------------------------------------------
# 仓内 `.boundwright/peers.json` 与三级跨机器确定性寻址
# ---------------------------------------------------------------------------


def peers_config_path(workspace_root: Path | str) -> Path:
    return Path(workspace_root).expanduser().resolve() / PEERS_REL_PATH


def _empty_peers_config() -> dict:
    return {
        'contractVersion': CONTRACT_VERSION,
        'repoMap': {},
        'publishedContracts': [],
        'peerLinks': [],
    }


def _validate_published_contract_entry(item: object, seen_cids: set[str]) -> dict:
    if not isinstance(item, dict):
        raise FederationError('peers.json publishedContracts 条目必须为对象')
    cid = str(item.get('contractId') or '').strip()
    mid = str(item.get('moduleId') or '').strip()
    if not cid or not mid:
        raise FederationError('peers.json publishedContracts 条目缺少 contractId 或 moduleId')
    if cid in seen_cids:
        raise FederationError(f'peers.json publishedContracts 存在重复 contractId: {cid}')
    seen_cids.add(cid)
    kind = str(item.get('kind') or 'http-api').strip()
    if kind not in CONTRACT_KINDS:
        raise FederationError(f'peers.json 契约 {cid} 的 kind 不受支持: {kind}')
    raw_paths = item.get('paths')
    if raw_paths is not None and not isinstance(raw_paths, list):
        raise FederationError(f'peers.json 契约 {cid} 的 paths 必须为字符串数组')
    clean_paths: list[str] = []
    for p in raw_paths or ():
        if not isinstance(p, str):
            raise FederationError(f'peers.json 契约 {cid} 的 path 条目必须为字符串')
        norm_p = _validate_relative_repo_path(p, allow_parent_traversal=False, label=f'契约 {cid} 的 path')
        clean_paths.append(norm_p[2:] if norm_p.startswith('./') else norm_p)
    out = dict(item)
    out['contractId'] = cid
    out['moduleId'] = mid
    out['kind'] = kind
    out['paths'] = clean_paths
    return out


def _validate_peer_link_entry(item: object, seen_lids: set[str]) -> dict:
    if not isinstance(item, dict):
        raise FederationError('peers.json peerLinks 条目必须为对象')
    lid = str(item.get('linkId') or '').strip()
    lmod = str(item.get('localModuleId') or '').strip()
    pref = item.get('peerRef')
    if not lid or not lmod or not isinstance(pref, dict):
        raise FederationError('peers.json peerLinks 条目缺少 linkId、localModuleId 或 peerRef')
    if lid in seen_lids:
        raise FederationError(f'peers.json peerLinks 存在重复 linkId: {lid}')
    seen_lids.add(lid)
    clean_repo = validate_alias(str(pref.get('repo') or ''), f'peerLinks[{lid}].peerRef.repo')
    pmod = str(pref.get('moduleId') or '').strip()
    if not pmod:
        raise FederationError(f'peerLinks[{lid}].peerRef.moduleId 不能为空')
    clean_pref: dict = {'repo': clean_repo, 'moduleId': pmod}
    if pref.get('contractId') is not None and str(pref.get('contractId')).strip():
        clean_pref['contractId'] = str(pref['contractId']).strip()
    out = dict(item)
    out['linkId'] = lid
    out['localModuleId'] = lmod
    out['peerRef'] = clean_pref
    return out


def load_peers_config(workspace_root: Path | str) -> dict:
    pfile = peers_config_path(workspace_root)
    if pfile.is_symlink():
        raise FederationError(f'拒绝加载符号链接 peers.json: {pfile}')
    if not pfile.is_file():
        return _empty_peers_config()
    try:
        raw = json.loads(pfile.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise FederationError(f'解析 {pfile} 失败: {exc}') from exc
    if not isinstance(raw, dict) or raw.get('contractVersion') != CONTRACT_VERSION:
        raise FederationError(f'跨仓对端配置版本不受支持（需 contractVersion="1.0"）: {pfile}')

    raw_repo_map = raw.get('repoMap')
    if raw_repo_map is not None and not isinstance(raw_repo_map, dict):
        raise FederationError(f'peers.json repoMap 必须为对象: {pfile}')
    clean_map: dict[str, str] = {}
    for k, v in (raw_repo_map or {}).items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise FederationError(f'peers.json repoMap 键值必须为字符串: {pfile}')
        alias = validate_alias(k, 'repoMap 别名')
        if alias in clean_map:
            raise FederationError(f'peers.json repoMap 存在重复逻辑别名 {alias}: {pfile}')
        clean_map[alias] = _validate_relative_repo_path(v, allow_parent_traversal=True, label=f'repoMap[{alias}]')

    raw_pubs = raw.get('publishedContracts')
    if raw_pubs is not None and not isinstance(raw_pubs, list):
        raise FederationError(f'peers.json publishedContracts 必须为数组: {pfile}')
    seen_cids: set[str] = set()
    clean_pubs = [_validate_published_contract_entry(x, seen_cids) for x in (raw_pubs or ())]

    raw_links = raw.get('peerLinks')
    if raw_links is not None and not isinstance(raw_links, list):
        raise FederationError(f'peers.json peerLinks 必须为数组: {pfile}')
    seen_lids: set[str] = set()
    clean_links = [_validate_peer_link_entry(x, seen_lids) for x in (raw_links or ())]

    return {
        'contractVersion': CONTRACT_VERSION,
        'repoMap': clean_map,
        'publishedContracts': clean_pubs,
        'peerLinks': clean_links,
    }


def _save_peers_config(workspace_root: Path | str, cfg: dict) -> dict:
    payload = {
        'contractVersion': CONTRACT_VERSION,
        'updatedAt': _utc_now(),
        'repoMap': dict(sorted((cfg.get('repoMap') or {}).items())),
        'publishedContracts': list(cfg.get('publishedContracts') or ()),
        'peerLinks': list(cfg.get('peerLinks') or ()),
    }
    _atomic_write_json(peers_config_path(workspace_root), payload)
    return payload


def parse_peer_target_spec(spec: str) -> tuple[str, str, str | None]:
    """解析 `<repo>:<moduleId>[#<contractId>]` 跨仓目标表达式。"""
    raw = str(spec or '').strip()
    if ':' not in raw:
        raise FederationError(f'跨仓目标格式应为 <repo>:<moduleId>[#<contractId>]，收到: {spec!r}')
    repo_part, rest = raw.split(':', 1)
    repo_alias = validate_alias(repo_part, '对端仓库逻辑别名 repo')
    if '#' in rest:
        mod_part, cid_part = rest.split('#', 1)
        mod_id = validate_alias(mod_part, '对端模块标识 moduleId')
        contract_id = validate_alias(cid_part, '对端契约标识 contractId')
    else:
        mod_id = validate_alias(rest, '对端模块标识 moduleId')
        contract_id = None
    return repo_alias, mod_id, contract_id


def publish_peer_contract(
    workspace_root: Path | str,
    *,
    contract_id: str,
    module_id: str,
    kind: str = 'http-api',
    title: str = '',
    paths: list[str] | None = None,
    summary: str = '',
) -> dict:
    ws = Path(workspace_root).expanduser().resolve()
    clean_cid = validate_alias(contract_id, '公开契约标识 contractId')
    clean_mid = validate_alias(module_id, '所属模块标识 moduleId')
    clean_kind = str(kind or 'http-api').strip()
    if clean_kind not in CONTRACT_KINDS:
        raise FederationError(f'不支持的契约类型: {clean_kind}（可选 {", ".join(CONTRACT_KINDS)}）')

    clean_paths: list[str] = []
    for p in paths or ():
        norm_p = _validate_relative_repo_path(str(p), allow_parent_traversal=False, label='公开契约文件 path')
        clean_paths.append(norm_p[2:])

    cfg = load_peers_config(ws)
    entry = {
        'contractId': clean_cid,
        'moduleId': clean_mid,
        'kind': clean_kind,
        'title': str(title or clean_cid).strip() or clean_cid,
        'paths': sorted(set(clean_paths)),
        'summary': str(summary or '').strip(),
    }
    others = [c for c in cfg['publishedContracts'] if c.get('contractId') != clean_cid]
    cfg['publishedContracts'] = [*others, entry]
    _save_peers_config(ws, cfg)
    return entry


def add_peer_link(
    workspace_root: Path | str,
    *,
    local_module_id: str,
    target_spec_or_repo: str,
    target_module_id: str | None = None,
    contract_id: str | None = None,
    title: str = '',
    link_id: str | None = None,
    repo_rel_path: str | None = None,
    explicit_home: Path | str | None = None,
) -> dict:
    """在单仓 `.boundwright/peers.json` 中登记或更新一条跨仓消费链接（绝不修改 model.json）。"""
    ws = Path(workspace_root).expanduser().resolve()
    clean_local_mid = validate_alias(local_module_id, '本仓模块标识 localModuleId')
    if target_module_id is None:
        peer_repo, peer_mod, peer_cid = parse_peer_target_spec(target_spec_or_repo)
        if contract_id is not None:
            peer_cid = validate_alias(contract_id, '对端契约标识 contractId')
    else:
        peer_repo = validate_alias(target_spec_or_repo, '对端仓库逻辑别名 repo')
        peer_mod = validate_alias(target_module_id, '对端模块标识 moduleId')
        peer_cid = validate_alias(contract_id, '对端契约标识 contractId') if contract_id else None

    default_lid = _sanitize_slug(
        f'peer-{clean_local_mid}-{peer_repo}-{peer_mod}' + (f'-{peer_cid}' if peer_cid else '')
    )
    clean_lid = validate_alias(link_id or default_lid, '跨仓链接标识 linkId')

    cfg = load_peers_config(ws)
    if repo_rel_path is not None and str(repo_rel_path).strip():
        cfg['repoMap'][peer_repo] = _validate_relative_repo_path(
            repo_rel_path,
            allow_parent_traversal=True,
            label=f'repoMap[{peer_repo}]',
        )

    peer_ref: dict = {'repo': peer_repo, 'moduleId': peer_mod}
    if peer_cid:
        peer_ref['contractId'] = peer_cid

    entry = {
        'linkId': clean_lid,
        'localModuleId': clean_local_mid,
        'direction': 'consumes',
        'title': str(title or '').strip() or (peer_cid or f'{peer_repo}:{peer_mod}'),
        'peerRef': peer_ref,
    }
    others = [lk for lk in cfg['peerLinks'] if lk.get('linkId') != clean_lid]
    cfg['peerLinks'] = [*others, entry]
    _save_peers_config(ws, cfg)
    res = resolve_peer_repo(ws, peer_repo, peers_cfg=cfg, explicit_home=explicit_home)
    return {**entry, 'resolution': res}


def remove_peer_item(
    workspace_root: Path | str,
    *,
    link_id: str | None = None,
    contract_id: str | None = None,
) -> dict:
    ws = Path(workspace_root).expanduser().resolve()
    if not link_id and not contract_id:
        raise FederationError('请指定要移除的 --link-id 或 --contract-id')
    cfg = load_peers_config(ws)
    before_links = len(cfg['peerLinks'])
    before_contracts = len(cfg['publishedContracts'])
    if link_id:
        cfg['peerLinks'] = [lk for lk in cfg['peerLinks'] if lk.get('linkId') != link_id]
    if contract_id:
        cfg['publishedContracts'] = [c for c in cfg['publishedContracts'] if c.get('contractId') != contract_id]
    removed = (before_links - len(cfg['peerLinks'])) + (before_contracts - len(cfg['publishedContracts']))
    _save_peers_config(ws, cfg)
    return {'removedCount': removed, 'config': cfg}


def extract_git_remote_slugs(workspace_root: Path) -> set[str]:
    """纯本地文件读取 `.git/config` 提取归一化远端标识（如 `acme-corp/acme-auth` 与 `acme-auth`），零子进程与零网络。"""
    dot_git = workspace_root / '.git'
    git_dir = dot_git
    if dot_git.is_file():
        try:
            first = dot_git.read_text(encoding='utf-8').strip()
            if first.startswith('gitdir:'):
                raw_gd = first.split(':', 1)[1].strip()
                git_dir = (workspace_root / raw_gd).resolve()
        except OSError:
            return set()
    cfg_file = git_dir / 'config'
    if not cfg_file.is_file():
        return set()

    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(cfg_file, encoding='utf-8')
    except (OSError, configparser.Error):
        return set()

    slugs: set[str] = set()
    for sec in parser.sections():
        if not sec.startswith('remote '):
            continue
        url = (parser.get(sec, 'url', fallback='') or '').strip()
        if not url:
            continue
        trimmed = url.rstrip('/')
        if trimmed.endswith('.git'):
            trimmed = trimmed[:-4]
        tail_part = trimmed.split(':', 1)[-1] if ('@' in trimmed and '://' not in trimmed) else trimmed.split('://', 1)[-1]
        segs = [s for s in tail_part.replace('\\', '/').split('/') if s]
        if segs:
            slugs.add(segs[-1])
        if len(segs) >= 2:
            slugs.add(f'{segs[-2]}/{segs[-1]}')
    return slugs


def resolve_peer_repo(
    workspace_root: Path | str,
    repo_alias: str,
    *,
    peers_cfg: dict | None = None,
    group_info: dict | None = None,
    explicit_home: Path | str | None = None,
) -> dict:
    """按「项目组清单 → 本仓 repoMap 相对路径 → 本机注册表别名/远端归一化标识/唯一目录名」三级确定性解析对端目录。"""
    ws = Path(workspace_root).expanduser().resolve()
    clean_alias = validate_alias(repo_alias, '对端仓库逻辑别名 repo')

    grp = group_info if group_info is not None else resolve_workspace_group(ws, explicit_home=explicit_home)
    if grp is not None:
        for m in grp['members']:
            if m['repo'] == clean_alias and m.get('exists'):
                return {
                    'resolved': True,
                    'repo': clean_alias,
                    'path': str(Path(m['path']).resolve()),
                    'via': 'group',
                }

    cfg = peers_cfg if peers_cfg is not None else load_peers_config(ws)
    rel_override = (cfg.get('repoMap') or {}).get(clean_alias)
    if isinstance(rel_override, str) and rel_override:
        cand = (ws / rel_override).resolve()
        if cand.is_dir():
            return {
                'resolved': True,
                'repo': clean_alias,
                'path': str(cand),
                'via': 'repo-map',
            }

    reg_entries = _load_registry_entries(explicit_home)
    alias_hits: list[Path] = []
    remote_hits: list[Path] = []
    name_hits: list[Path] = []
    seen_dirs: set[Path] = set()
    for item in reg_entries:
        try:
            p = Path(item['path']).expanduser().resolve()
        except OSError:
            continue
        if not p.is_dir() or p in seen_dirs:
            continue
        seen_dirs.add(p)
        if item.get('alias') == clean_alias:
            alias_hits.append(p)
        if clean_alias in extract_git_remote_slugs(p):
            remote_hits.append(p)
        if p.name == clean_alias or item.get('name') == clean_alias:
            name_hits.append(p)

    for bucket in (alias_hits, remote_hits, name_hits):
        if len(bucket) == 1:
            return {
                'resolved': True,
                'repo': clean_alias,
                'path': str(bucket[0]),
                'via': 'registry',
            }

    return {
        'resolved': False,
        'repo': clean_alias,
        'path': None,
        'via': None,
    }


def _read_target_ir_module_ids(target_ws: Path) -> set[str]:
    bp_info = locate_latest_blueprint(target_ws)
    if not bp_info or not bp_info.get('statechartIr'):
        return set()
    ir_file = Path(bp_info['statechartIr'])
    if not ir_file.is_file():
        return set()
    try:
        ir = json.loads(ir_file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return set()
    return {
        m['id']
        for m in (ir.get('modules') or ())
        if isinstance(m, dict) and isinstance(m.get('id'), str)
    }


def _read_target_published_contracts(target_ws: Path) -> dict[str, dict]:
    try:
        pcfg = load_peers_config(target_ws)
    except FederationError:
        return {}
    return {
        c['contractId']: c
        for c in (pcfg.get('publishedContracts') or ())
        if isinstance(c, dict) and isinstance(c.get('contractId'), str) and isinstance(c.get('moduleId'), str)
    }


def _inspect_target_surface(target_ws: Path) -> tuple[set[str], dict[str, dict]]:
    module_ids = _read_target_ir_module_ids(target_ws)
    contracts = _read_target_published_contracts(target_ws)
    for c in contracts.values():
        module_ids.add(c['moduleId'])
    return module_ids, contracts


def _resolve_workspace_logical_name(
    ws: Path,
    group_info: dict | None,
    reg_entries: list[dict],
) -> str:
    if group_info is not None:
        for m in group_info['members']:
            if Path(m['path']).resolve() == ws:
                return m['repo']
    for item in reg_entries:
        try:
            if Path(item['path']).expanduser().resolve() == ws and item.get('alias'):
                return str(item['alias'])
        except OSError:
            continue
    return ws.name


def build_federation_view(
    workspace_root: Path | str,
    *,
    explicit_home: Path | str | None = None,
) -> dict:
    """构建当前仓库的完整跨仓联邦投影（正向消费解析 + 同组/注册表反向消费自动聚合）。"""
    ws = Path(workspace_root).expanduser().resolve()
    grp = resolve_workspace_group(ws, explicit_home=explicit_home)
    reg_entries = _load_registry_entries(explicit_home)
    self_repo = _resolve_workspace_logical_name(ws, grp, reg_entries)
    cfg = load_peers_config(ws)

    resolved_links: list[dict] = []
    for lk in cfg['peerLinks']:
        pref = lk['peerRef']
        peer_repo = str(pref.get('repo') or '')
        peer_mod = str(pref.get('moduleId') or '')
        peer_cid = pref.get('contractId')
        res = resolve_peer_repo(ws, peer_repo, peers_cfg=cfg, group_info=grp, explicit_home=explicit_home)
        if not res['resolved'] or not res['path']:
            resolved_links.append({
                **lk,
                'status': 'UNRESOLVED_PEER',
                'targetWorkspacePath': None,
                'targetBranch': None,
                'targetContract': None,
                'via': None,
            })
            continue

        target_ws = Path(res['path']).resolve()
        t_git = probe_git_state(target_ws)
        t_mods, t_contracts = _inspect_target_surface(target_ws)
        matched_contract = t_contracts.get(peer_cid) if isinstance(peer_cid, str) and peer_cid else None
        if peer_cid:
            ok = matched_contract is not None and matched_contract.get('moduleId') == peer_mod
        else:
            ok = peer_mod in t_mods
        resolved_links.append({
            **lk,
            'status': 'RESOLVED' if ok else 'RESOLVED_MISSING_TARGET',
            'targetWorkspacePath': str(target_ws),
            'targetBranch': t_git.get('branch'),
            'targetContract': matched_contract,
            'via': res['via'],
        })

    # 扫描候选关联仓库，自动反向聚合谁消费了当前仓库
    candidate_peers: list[tuple[Path, str]] = []
    seen_peers: set[Path] = {ws}
    if grp is not None:
        for m in grp['members']:
            if not m.get('exists'):
                continue
            mp = Path(m['path']).resolve()
            if mp not in seen_peers:
                seen_peers.add(mp)
                candidate_peers.append((mp, m['repo']))
    for item in reg_entries:
        try:
            rp = Path(item['path']).expanduser().resolve()
        except OSError:
            continue
        if rp.is_dir() and rp not in seen_peers:
            seen_peers.add(rp)
            candidate_peers.append((rp, str(item.get('alias') or rp.name)))

    consumed_by: list[dict] = []
    for other_ws, other_alias in candidate_peers:
        if not peers_config_path(other_ws).is_file():
            continue
        try:
            other_cfg = load_peers_config(other_ws)
        except FederationError:
            continue
        other_grp = resolve_workspace_group(other_ws, explicit_home=explicit_home)
        for olk in other_cfg['peerLinks']:
            opref = olk.get('peerRef') or {}
            orepo = opref.get('repo')
            if not isinstance(orepo, str) or not orepo:
                continue
            try:
                ores = resolve_peer_repo(
                    other_ws,
                    orepo,
                    peers_cfg=other_cfg,
                    group_info=other_grp,
                    explicit_home=explicit_home,
                )
            except FederationError:
                continue
            if ores['resolved'] and ores['path'] and Path(ores['path']).resolve() == ws:
                consumed_by.append({
                    'linkId': olk['linkId'],
                    'repo': other_alias,
                    'workspacePath': str(other_ws),
                    'callerModuleId': olk['localModuleId'],
                    'targetModuleId': opref.get('moduleId'),
                    'contractId': opref.get('contractId'),
                    'title': olk.get('title') or '',
                })

    consumed_by.sort(key=lambda x: (x['repo'], x['callerModuleId'], x['linkId']))
    return {
        'contractVersion': CONTRACT_VERSION,
        'repo': self_repo,
        'group': {
            'groupId': grp['groupId'],
            'name': grp['name'],
            'source': grp['source'],
            'memberCount': len(grp['members']),
        } if grp else None,
        'publishedContracts': cfg['publishedContracts'],
        'peerLinks': resolved_links,
        'consumedByPeers': consumed_by,
    }


def project_external_boundaries(peers_or_view: dict | None) -> list[dict]:
    """将跨仓对端配置或联邦视图确定性投影为 `statechart-ir.json` / `index.md` 的 `externalBoundaries` 列表。"""
    if not isinstance(peers_or_view, dict):
        return []
    out: list[dict] = []
    for c in peers_or_view.get('publishedContracts') or ():
        if not isinstance(c, dict) or not c.get('contractId') or not c.get('moduleId'):
            continue
        out.append({
            'id': f"pub:{c['contractId']}",
            'direction': 'publishes',
            'localModuleId': str(c['moduleId']),
            'contractId': str(c['contractId']),
            'kind': str(c.get('kind') or 'http-api'),
            'title': str(c.get('title') or c['contractId']),
            'peerRef': None,
            'status': 'PUBLISHED',
            'paths': list(c.get('paths') or ()),
        })
    for lk in peers_or_view.get('peerLinks') or ():
        if not isinstance(lk, dict) or not isinstance(lk.get('peerRef'), dict):
            continue
        pref = lk['peerRef']
        out.append({
            'id': str(lk.get('linkId') or f"peer:{lk.get('localModuleId')}:{pref.get('repo')}:{pref.get('moduleId')}"),
            'direction': 'consumes',
            'localModuleId': str(lk.get('localModuleId') or ''),
            'contractId': pref.get('contractId'),
            'kind': str(((lk.get('targetContract') or {}).get('kind')) or 'external-contract'),
            'title': str(lk.get('title') or pref.get('contractId') or f"{pref.get('repo')}:{pref.get('moduleId')}"),
            'peerRef': {
                'repo': str(pref.get('repo') or ''),
                'moduleId': str(pref.get('moduleId') or ''),
                **({'contractId': str(pref['contractId'])} if pref.get('contractId') else {}),
            },
            'status': str(lk.get('status') or 'DECLARED'),
            'targetWorkspacePath': lk.get('targetWorkspacePath'),
        })
    return out
