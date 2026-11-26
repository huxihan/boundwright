"""模块 5 静态门禁：默认拒绝改动范围守卫、跨语言导入边界/纯核复核、派生资产新鲜度校验与双粒度存量豁免棘轮。

100% Python 3 标准库实现；兼容 GIT_CONFIG_GLOBAL=/dev/null 沙箱 git diff。
"""
import ast
import copy
import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

SCRIPTS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SCRIPTS_ROOT / 'understanding-model/scripts'))
from understanding_model_api import digest, now, relative_path  # noqa: E402
from hardening_store import HardeningError, aggregate_tree_digest, sha256_path  # noqa: E402

JS_TS_EXTS = ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs')
COMPILED_EXTS = ('.go', '.java', '.kt', '.rs', '.cs')
TS_RESOLVE_SUFFIXES = ('', '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '/index.ts', '/index.tsx', '/index.js')


def _glob_to_regex(pattern: str) -> re.Pattern:
    """将含 * / ? / ** 的 POSIX 路径模式编译为精确锚定正则。"""
    i = 0
    n = len(pattern)
    out = ['^']
    while i < n:
        if pattern.startswith('**/', i):
            out.append('(?:.+/)?')
            i += 3
        elif pattern.startswith('/**', i) and i + 3 == n:
            out.append('(?:/.*)?')
            i += 3
        elif pattern.startswith('**', i):
            out.append('.*')
            i += 2
        elif pattern[i] == '*':
            out.append('[^/]*')
            i += 1
        elif pattern[i] == '?':
            out.append('[^/]')
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    out.append('$')
    return re.compile(''.join(out))


def match_glob(path: str, pattern: str) -> bool:
    return bool(_glob_to_regex(pattern).match(path))


def matches_any_glob(path: str, patterns) -> bool:
    return any(match_glob(path, p) for p in patterns)


def sandbox_git_env():
    return dict(
        os.environ,
        GIT_CONFIG_NOSYSTEM='1',
        GIT_CONFIG_GLOBAL='/dev/null',
        GIT_OPTIONAL_LOCKS='0',
    )


def collect_git_changes(workspace_root: Path, *, base_ref: str | None = None):
    """在标准 Agent 沙箱内通过 git diff + ls-files 采集工作区修改文件集与新建文件集。"""
    root = Path(workspace_root).resolve()
    if not (root / '.git').exists():
        raise HardeningError(f'工作区不含 .git 目录，无法通过 git diff 采集变更: {root}')
    env = sandbox_git_env()
    diff_cmd = ['git', 'diff', '--name-status', '--no-renames']
    if base_ref:
        diff_cmd.append(base_ref)
    else:
        head_probe = subprocess.run(['git', 'rev-parse', '--verify', 'HEAD'], cwd=root, env=env, capture_output=True, text=True)
        if head_probe.returncode == 0:
            diff_cmd.append('HEAD')

    proc = subprocess.run(diff_cmd, cwd=root, env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise HardeningError('git diff 执行失败: ' + (proc.stderr or proc.stdout).strip())

    changed = set()
    added = set()
    for raw_line in proc.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split('\t', 1)
        if len(parts) != 2:
            continue
        status_code, rel = parts[0].strip(), parts[1].strip()
        changed.add(rel)
        if status_code.startswith('A'):
            added.add(rel)

    untracked = subprocess.run(
        ['git', 'ls-files', '--others', '--exclude-standard'],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    if untracked.returncode == 0:
        for rel in untracked.stdout.splitlines():
            clean = rel.strip()
            if clean:
                changed.add(clean)
                added.add(clean)
    return sorted(changed), sorted(added)


def _extract_scope_whitelist(scope_spec, module_ids=None, allow_hardening_dir=True):
    """从 change-control-packet 或 hardening-manifest 提取默认拒绝白名单。"""
    owned = set()
    new_globs = set()
    black_box_modules = []
    if scope_spec.get('kind') == 'change-control-packet':
        for unit in scope_spec.get('allowedOwned', ()):
            owned.update(unit.get('paths', ()))
        new_globs.update(scope_spec.get('allowedNewFileGlobs', ()))
        for z in scope_spec.get('protectedZones', ()):
            if z.get('mode') == 'black-box':
                black_box_modules.append(z.get('moduleId'))
    elif 'modules' in scope_spec:
        requested = set(module_ids) if module_ids else {
            m['moduleId'] for m in scope_spec['modules'] if m.get('mode') == 'active-hardening'
        }
        for mod in scope_spec['modules']:
            mid = mod['moduleId']
            if mod.get('mode') == 'black-box-protected-zone' or mod.get('governanceLevel') == 'L0':
                black_box_modules.append(mid)
                continue
            if mid in requested:
                owned.update(mod.get('ownedPaths', ()))
                owned.update(mod.get('pureKernelPaths', ()))
                new_globs.update(mod.get('allowedNewFileGlobs', ()))
                for cmd in mod.get('testSuites', {}).get('tier1Unit', ()):
                    for tok in cmd.split():
                        if ('/' in tok or tok.endswith('.py') or tok.endswith('.ts')) and not tok.startswith('-'):
                            owned.add(tok)
        ledger = scope_spec.get('coverageLedger', {})
        for group in ('tier1UnitMatrix', 'tier2BoundaryContracts', 'tier3TargetedSmoke'):
            for entry in ledger.get(group, ()):
                if entry.get('moduleId') in requested and entry.get('boundTestFile'):
                    owned.add(entry['boundTestFile'])
        for gate in scope_spec.get('freshnessGates', ()):
            if set(gate.get('moduleIds', ())) & requested:
                if gate.get('targetPath'):
                    owned.add(gate['targetPath'])
                for sp in gate.get('sourcePaths', ()):
                    owned.add(sp)
                    new_globs.add(f"{sp.rstrip('/')}/**")
    else:
        raise HardeningError('无法识别的范围契约对象（需为 change-control-packet 或 hardening-manifest）')

    if allow_hardening_dir:
        new_globs.add('.boundwright/hardening/**')
        new_globs.add('.aek/hardening/**')
    return sorted(owned), sorted(new_globs), sorted(filter(None, set(black_box_modules)))


def check_diff_scope(scope_spec, *, changed_files=None, added_files=None,
                     workspace_root: Path | None = None, module_ids=None,
                     base_ref: str | None = None, allow_hardening_dir=True):
    """默认拒绝（Default-Deny）改动范围守卫：不在 allowedOwned 且不匹配 allowedNewFileGlobs 一律拦截。"""
    if changed_files is None:
        if workspace_root is None:
            raise HardeningError('check_diff_scope 需要提供 changed_files 或 workspace_root')
        changed_files, git_added = collect_git_changes(workspace_root, base_ref=base_ref)
        if added_files is None:
            added_files = git_added
    added_set = set(added_files or ())
    owned_list, new_globs, black_box_mods = _extract_scope_whitelist(
        scope_spec, module_ids=module_ids, allow_hardening_dir=allow_hardening_dir
    )
    owned_set = set(owned_list)

    allowed = []
    violations = []
    for raw_path in sorted(set(changed_files)):
        try:
            relative_path(raw_path)
        except Exception as exc:
            violations.append(dict(kind='unsafe-path', path=raw_path, reason=str(exc)))
            continue
        is_added = raw_path in added_set
        if is_added:
            if raw_path in owned_set or matches_any_glob(raw_path, new_globs):
                allowed.append(raw_path)
            else:
                violations.append(dict(
                    kind='unauthorized-new-file',
                    path=raw_path,
                    reason=f'默认拒绝门禁拦截：新建文件 {raw_path} 不匹配任何 allowedNewFileGlobs 白名单模式',
                ))
        else:
            if raw_path in owned_set or matches_any_glob(raw_path, new_globs):
                allowed.append(raw_path)
            else:
                bb_note = f'（含 L0 黑盒邻接模块 {", ".join(black_box_mods)} 在内的非受控区一律禁碰）' if black_box_mods else ''
                violations.append(dict(
                    kind='out-of-scope-modification',
                    path=raw_path,
                    reason=f'默认拒绝门禁拦截：{raw_path} 不在当前任务模块 allowedOwned 白名单内{bb_note}',
                ))
    return dict(
        passed=not violations,
        checkedFiles=sorted(set(changed_files)),
        allowedFiles=allowed,
        allowedOwned=owned_list,
        allowedNewFileGlobs=new_globs,
        violations=violations,
    )


def strip_comments_and_strings(source: str, *, keep_strings=False) -> str:
    """轻量状态机剥离 C/JS/TS/Go/Java/Rust 行注释、块注释与字符串字面量，防止注释内伪 import 误报。"""
    out = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ''
        if ch == '/' and nxt == '/':
            i += 2
            while i < n and source[i] != '\n':
                i += 1
            continue
        if ch == '/' and nxt == '*':
            i += 2
            while i + 1 < n and not (source[i] == '*' and source[i + 1] == '/'):
                if source[i] == '\n':
                    out.append('\n')
                i += 1
            i += 2
            continue
        if ch in ('"', "'", '`'):
            quote = ch
            start = i
            i += 1
            while i < n:
                if source[i] == '\\':
                    i += 2
                    continue
                if source[i] == quote:
                    i += 1
                    break
                if source[i] == '\n':
                    out.append('\n')
                i += 1
            if keep_strings:
                out.append(source[start:i])
            else:
                out.append('""')
            continue
        out.append(ch)
        i += 1
    return ''.join(out)


def _strip_jsonc(raw: str) -> str:
    no_comments = strip_comments_and_strings(raw, keep_strings=True)
    return re.sub(r',\s*([}\]])', r'\1', no_comments)


def load_tsconfig_aliases(workspace_root: Path, tsconfig_paths=()):
    """解析目标仓 tsconfig.json 的 baseUrl 与 paths 别名映射（支持注释、尾逗号与单层 extends）。"""
    candidates = list(tsconfig_paths) or ['tsconfig.json', 'apps/api/tsconfig.json', 'ui/inspector/tsconfig.json']
    aliases = []

    def _load_one(cfg_path: Path, depth=0):
        if not cfg_path.is_file() or depth > 3:
            return None, {}
        try:
            data = json.loads(_strip_jsonc(cfg_path.read_text(encoding='utf-8')))
        except (OSError, ValueError):
            return None, {}
        parent_base, parent_paths = None, {}
        ext = data.get('extends')
        if isinstance(ext, str) and ext.startswith('.'):
            ext_path = (cfg_path.parent / (ext if ext.endswith('.json') else ext + '.json')).resolve()
            parent_base, parent_paths = _load_one(ext_path, depth + 1)
        co = data.get('compilerOptions') or {}
        base_url = co.get('baseUrl')
        resolved_base = (cfg_path.parent / base_url).resolve() if isinstance(base_url, str) else (parent_base or cfg_path.parent.resolve())
        merged_paths = dict(parent_paths)
        for k, v in (co.get('paths') or {}).items():
            if isinstance(v, list):
                merged_paths[k] = v
        return resolved_base, merged_paths

    root_resolved = workspace_root.resolve()
    for rel in candidates:
        cfg_file = (workspace_root / rel).resolve()
        if not cfg_file.is_file():
            continue
        base_dir, paths_map = _load_one(cfg_file)
        if base_dir is None:
            continue
        for alias_pat, targets in paths_map.items():
            for tgt in targets:
                if not isinstance(tgt, str):
                    continue
                aliases.append((alias_pat, base_dir, tgt, root_resolved))
    return aliases


def analyze_python_file(source: str, rel_path: str):
    """使用标准库 ast 解析 Python 导入、动态导入原语、sys.path 目录提示及控制流分支数。"""
    tree = ast.parse(source, filename=rel_path)
    imports = []
    dynamic_primitives = []
    sys_path_dirs = []
    branch_points = 0

    file_dir = posixpath.dirname(rel_path) or '.'
    for match in re.finditer(r"parents\[(\d+)\]\s*/\s*['\"]([^'\"]+)['\"]", source):
        up = int(match.group(1))
        suffix = match.group(2)
        parts = PurePosixPath(rel_path).parts
        if up + 1 <= len(parts):
            base_parts = parts[:len(parts) - 1 - up]
            candidate_dir = posixpath.normpath(posixpath.join('/'.join(base_parts) or '.', suffix))
            if not candidate_dir.startswith('..'):
                sys_path_dirs.append(candidate_dir)
    if rel_path.startswith('assets/'):
        for match in re.finditer(r"['\"]([A-Za-z0-9_-]+/scripts)['\"]", source):
            sys_path_dirs.append(posixpath.normpath(posixpath.join('assets', match.group(1))))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(dict(specifier=alias.name, level=0, symbols=[]))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ''
            syms = [a.name for a in node.names]
            imports.append(dict(specifier=mod, level=node.level or 0, symbols=syms))
            if mod == '' and node.level:
                for sym in syms:
                    imports.append(dict(specifier=sym, level=node.level, symbols=[]))
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ('__import__', 'eval', 'exec'):
                dynamic_primitives.append(node.func.id)
            elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == 'importlib':
                dynamic_primitives.append(f'importlib.{node.func.attr}')
        elif isinstance(node, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler)):
            branch_points += 1
        elif hasattr(ast, 'Match') and isinstance(node, ast.Match):
            branch_points += max(1, len(getattr(node, 'cases', ())))

    return dict(
        imports=imports,
        dynamicPrimitives=sorted(set(dynamic_primitives)),
        sysPathDirs=sorted(set(sys_path_dirs)),
        branchPoints=branch_points,
        fileDir=file_dir,
    )


def analyze_js_ts_file(source: str):
    """剥离注释后提取 TS/JS 静态与动态导入、动态求值原语及分支点数。"""
    cleaned_with_strings = strip_comments_and_strings(source, keep_strings=True)
    cleaned_no_strings = strip_comments_and_strings(source, keep_strings=False)

    imports = []
    for pat in (
        r'\b(?:import|export)\s+(?:type\s+)?(?:[^"\'`]*?\s+from\s+)?["\']([^"\']+)["\']',
        r'\bimport\s*\(\s*["\']([^"\']+)["\']\s*\)',
        r'\brequire\s*\(\s*["\']([^"\']+)["\']\s*\)',
    ):
        for m in re.finditer(pat, cleaned_with_strings):
            imports.append(dict(specifier=m.group(1), level=0, symbols=[]))

    dynamic_primitives = []
    if re.search(r'\beval\s*\(|\bnew\s+Function\s*\(', cleaned_no_strings):
        dynamic_primitives.append('eval/Function')
    for m in re.finditer(r'\brequire\s*\(\s*([^)]+?)\s*\)', cleaned_with_strings):
        arg = m.group(1).strip()
        if not (len(arg) >= 2 and arg[0] in ('"', "'") and arg[-1] == arg[0]):
            dynamic_primitives.append('dynamic-require')
    for m in re.finditer(r'\bimport\s*\(\s*([^)]+?)\s*\)', cleaned_with_strings):
        arg = m.group(1).strip()
        if not (len(arg) >= 2 and arg[0] in ('"', "'") and arg[-1] == arg[0]):
            dynamic_primitives.append('dynamic-import')

    branch_points = len(re.findall(r'\b(?:if|switch|case|for|while|catch)\b|\?', cleaned_no_strings))
    return dict(
        imports=imports,
        dynamicPrimitives=sorted(set(dynamic_primitives)),
        sysPathDirs=[],
        branchPoints=branch_points,
    )


def analyze_compiled_file(source: str, suffix: str):
    """剥离注释与字符串后提取 Go / Java / Kotlin / Rust / C# 声明式 import / use / using。"""
    cleaned_with_strings = strip_comments_and_strings(source, keep_strings=True)
    cleaned_no_strings = strip_comments_and_strings(source, keep_strings=False)
    imports = []
    if suffix == '.go':
        for block in re.finditer(r'\bimport\s*\((.*?)\)', cleaned_with_strings, flags=re.S):
            for lit in re.finditer(r'"([^"]+)"', block.group(1)):
                imports.append(dict(specifier=lit.group(1), level=0, symbols=[]))
        for single in re.finditer(r'\bimport\s+(?:[A-Za-z0-9_.]+\s+)?"([^"]+)"', cleaned_with_strings):
            imports.append(dict(specifier=single.group(1), level=0, symbols=[]))
    elif suffix in ('.java', '.kt'):
        for m in re.finditer(r'^\s*import\s+(?:static\s+)?([A-Za-z0-9_.*]+)', cleaned_no_strings, flags=re.M):
            imports.append(dict(specifier=m.group(1), level=0, symbols=[]))
    elif suffix == '.rs':
        for m in re.finditer(r'\buse\s+([A-Za-z0-9_:*{} ,]+);', cleaned_no_strings):
            imports.append(dict(specifier=m.group(1).strip(), level=0, symbols=[]))
    elif suffix == '.cs':
        for m in re.finditer(r'^\s*using\s+([A-Za-z0-9_.]+)\s*;', cleaned_no_strings, flags=re.M):
            imports.append(dict(specifier=m.group(1), level=0, symbols=[]))
    branch_points = len(re.findall(r'\b(?:if|switch|case|for|while|catch|match)\b', cleaned_no_strings))
    return dict(imports=imports, dynamicPrimitives=[], sysPathDirs=[], branchPoints=branch_points)


def analyze_source_file(rel_path: str, source: str):
    suffix = PurePosixPath(rel_path).suffix.lower()
    if suffix == '.py':
        return analyze_python_file(source, rel_path)
    if suffix in JS_TS_EXTS:
        return analyze_js_ts_file(source)
    if suffix in COMPILED_EXTS:
        return analyze_compiled_file(source, suffix)
    return dict(imports=[], dynamicPrimitives=[], sysPathDirs=[], branchPoints=0)


def _matches_forbidden_specifier(specifier: str, forbidden_patterns) -> str | None:
    if not specifier:
        return None
    for pat in forbidden_patterns:
        if '*' in pat:
            if match_glob(specifier, pat):
                return pat
        else:
            if specifier == pat or specifier.startswith(pat + '.') or specifier.startswith(pat + '/'):
                return pat
    return None


def _resolve_workspace_target(rel_path: str, imp: dict, workspace_root: Path, aliases, known_files: set) -> str | None:
    """将源码中的相对/包名/tsconfig 别名导入解析为工作区内真实相对路径（外部第三方包返回 None）。"""
    spec = imp['specifier']
    suffix = PurePosixPath(rel_path).suffix.lower()
    cur_dir = posixpath.dirname(rel_path) or '.'

    if suffix == '.py':
        candidates = []
        if imp.get('level', 0) > 0:
            base = cur_dir
            for _ in range(imp['level'] - 1):
                base = posixpath.dirname(base) or '.'
            rel_mod = spec.replace('.', '/') if spec else ''
            prefix = posixpath.normpath(posixpath.join(base, rel_mod)) if rel_mod else base
            candidates.extend([f'{prefix}.py', f'{prefix}/__init__.py'])
        elif spec:
            mod_rel = spec.replace('.', '/')
            candidates.extend([
                f'{mod_rel}.py',
                f'{mod_rel}/__init__.py',
                posixpath.normpath(posixpath.join(cur_dir, f'{mod_rel}.py')),
                posixpath.normpath(posixpath.join(cur_dir, f'{mod_rel}/__init__.py')),
            ])
            for sym in imp.get('symbols', ()):
                candidates.append(f'{mod_rel}/{sym}.py')
        for cand in candidates:
            if not cand.startswith('..') and (cand in known_files or (workspace_root / cand).is_file()):
                return cand
        return None

    if suffix in JS_TS_EXTS:
        raw_bases = []
        if spec.startswith('.'):
            raw_bases.append(posixpath.normpath(posixpath.join(cur_dir, spec)))
        else:
            for alias_pat, base_dir, tgt_pat, root_res in aliases:
                if '*' in alias_pat:
                    prefix, tail = alias_pat.split('*', 1)
                    if spec.startswith(prefix) and spec.endswith(tail):
                        mid_str = spec[len(prefix):len(spec) - len(tail) if tail else len(spec)]
                        mapped_abs = (base_dir / tgt_pat.replace('*', mid_str)).resolve()
                        try:
                            raw_bases.append(mapped_abs.relative_to(root_res).as_posix())
                        except ValueError:
                            pass
                elif spec == alias_pat:
                    mapped_abs = (base_dir / tgt_pat).resolve()
                    try:
                        raw_bases.append(mapped_abs.relative_to(root_res).as_posix())
                    except ValueError:
                        pass
        for base in raw_bases:
            if base.startswith('..'):
                continue
            for ext_suf in TS_RESOLVE_SUFFIXES:
                cand = base + ext_suf
                if cand in known_files or (workspace_root / cand).is_file():
                    return cand
        return None

    if suffix == '.go' and spec:
        for known in sorted(known_files):
            if known.endswith('.go') and (posixpath.dirname(known) == spec or posixpath.dirname(known).endswith('/' + spec)):
                return known
    elif suffix in ('.java', '.kt', '.cs', '.rs') and spec:
        norm = spec.replace('::', '/').replace('.', '/').rstrip('/*')
        for known in sorted(known_files):
            no_ext = posixpath.splitext(known)[0]
            if no_ext == norm or no_ext.endswith('/' + norm):
                return known
    return None


def _resolve_python_syspath_import(imp: dict, sys_path_dirs, workspace_root: Path, known_files: set) -> str | None:
    spec = imp.get('specifier') or ''
    if not spec or imp.get('level', 0) > 0:
        return None
    mod_rel = spec.replace('.', '/')
    for sdir in sys_path_dirs:
        for cand in (f'{sdir}/{mod_rel}.py', f'{sdir}/{mod_rel}/__init__.py'):
            norm = posixpath.normpath(cand)
            if not norm.startswith('..') and (norm in known_files or (workspace_root / norm).is_file()):
                return norm
    return None


def _build_ownership_lookup(manifest, workspace_root: Path):
    file_to_module = {}
    public_entries = {}
    module_map = {}
    infra_files = set()
    known_files = set()

    for mod in manifest.get('modules', ()):
        mid = mod['moduleId']
        module_map[mid] = mod
        public_entries[mid] = set(mod.get('publicEntryPaths', ()))
        for p in mod.get('ownedPaths', ()):
            file_to_module[p] = mid
            known_files.add(p)
        for p in mod.get('pureKernelPaths', ()):
            file_to_module[p] = mid
            known_files.add(p)
        for p in mod.get('entangledPaths', ()):
            known_files.add(p)

    for z in manifest.get('protectedZones', ()):
        if z.get('kind') == 'shared-infra':
            for p in z.get('paths', ()):
                infra_files.add(p)
                known_files.add(p)
        elif z.get('kind') == 'module':
            zmid = z.get('moduleId')
            for p in z.get('paths', ()):
                file_to_module.setdefault(p, zmid)
                known_files.add(p)

    # 扫描工作区匹配 allowedNewFileGlobs 的新增模块内源码（如新建 kernel / sprout）
    if workspace_root.exists():
        all_disk_files = [
            p.relative_to(workspace_root).as_posix()
            for p in workspace_root.rglob('*')
            if p.is_file() and '.git' not in p.parts and 'node_modules' not in p.parts
            and '__pycache__' not in p.parts and '.boundwright' not in p.parts and '.aek' not in p.parts and 'dist' not in p.parts
        ]
        for rel in all_disk_files:
            known_files.add(rel)
            if rel in file_to_module or rel in infra_files:
                continue
            for mod in manifest.get('modules', ()):
                if mod.get('mode') != 'active-hardening':
                    continue
                if matches_any_glob(rel, mod.get('pureKernelGlobs', ())):
                    file_to_module[rel] = mod['moduleId']
                    break
    return module_map, file_to_module, public_entries, infra_files, known_files


def _is_pure_kernel_file(rel_path: str, mod: dict) -> bool:
    if rel_path in set(mod.get('pureKernelPaths', ())):
        return True
    if re.search(r'(?:^|/)(?:tests?|__tests__|e2e)/|\.(?:spec|test)\.[A-Za-z0-9]+$|(?:^|/)test_[^/]+$', rel_path):
        return False
    return matches_any_glob(rel_path, mod.get('pureKernelGlobs', ()))


def measure_file_metrics_for_manifest(manifest, workspace_root: Path):
    """测量各受控源码文件的四项静态棘轮特征计数（heavyImports, privateCrossImports, reverseInfraImports, branchPoints）。"""
    root = Path(workspace_root).resolve()
    tsconfig_paths = manifest.get('hostStack', {}).get('tsconfigPaths', ())
    aliases = load_tsconfig_aliases(root, tsconfig_paths)
    module_map, file_to_module, public_entries, infra_files, known_files = _build_ownership_lookup(manifest, root)

    infra_reverse_by_mod = {mid: 0 for mid in module_map}
    for inf_path in sorted(infra_files):
        disk = root / inf_path
        if not disk.is_file():
            continue
        parsed = analyze_source_file(inf_path, disk.read_text(encoding='utf-8', errors='replace'))
        for imp in parsed['imports']:
            resolved = (
                _resolve_workspace_target(inf_path, imp, root, aliases, known_files)
                or _resolve_python_syspath_import(imp, parsed['sysPathDirs'], root, known_files)
            )
            if resolved and resolved in file_to_module:
                target_mid = file_to_module[resolved]
                if target_mid in infra_reverse_by_mod:
                    infra_reverse_by_mod[target_mid] += 1

    measured = {}
    for mid, mod in module_map.items():
        if mod.get('mode') != 'active-hardening':
            continue
        fmap = {}
        banned = mod.get('forbiddenImports', ())
        candidates = sorted(set(mod.get('ownedPaths', ())) | set(mod.get('entangledPaths', ())) | set(mod.get('pureKernelPaths', ())))
        for rel in candidates:
            disk = root / rel
            if not disk.is_file():
                continue
            parsed = analyze_source_file(rel, disk.read_text(encoding='utf-8', errors='replace'))
            heavy_cnt = 0
            priv_cross_cnt = 0
            for imp in parsed['imports']:
                if _matches_forbidden_specifier(imp['specifier'], banned):
                    heavy_cnt += 1
                resolved = (
                    _resolve_workspace_target(rel, imp, root, aliases, known_files)
                    or _resolve_python_syspath_import(imp, parsed['sysPathDirs'], root, known_files)
                )
                if resolved and resolved in file_to_module:
                    t_mid = file_to_module[resolved]
                    if t_mid != mid and resolved not in public_entries.get(t_mid, set()):
                        priv_cross_cnt += 1
            fmap[rel] = dict(
                heavyImports=heavy_cnt,
                privateCrossImports=priv_cross_cnt,
                reverseInfraImports=infra_reverse_by_mod.get(mid, 0),
                branchPoints=parsed['branchPoints'],
            )
        measured[mid] = fmap
    return measured


def check_static_boundaries(manifest, workspace_root: Path, *, baseline_branch_counts=None):
    """执行四项跨语言静态边界与纯核禁令复核：
    1) sharedInfra 零反向引用业务模块；
    2) 跨模块严禁绕过 publicEntryPaths 直引私有实现（含 L0 模块私有实现）；
    3) 纯核 / Sprout 单元零重依赖与零动态导入/eval；
    4) L1 纠缠文件禁止内联扩写新控制流分支。
    """
    root = Path(workspace_root).resolve()
    tsconfig_paths = manifest.get('hostStack', {}).get('tsconfigPaths', ())
    aliases = load_tsconfig_aliases(root, tsconfig_paths)
    module_map, file_to_module, public_entries, infra_files, known_files = _build_ownership_lookup(manifest, root)
    baseline_branches = baseline_branch_counts or {}
    violations = []

    # 1) 检查 sharedInfra 零反向引用业务模块
    for inf_path in sorted(infra_files):
        disk = root / inf_path
        if not disk.is_file():
            continue
        parsed = analyze_source_file(inf_path, disk.read_text(encoding='utf-8', errors='replace'))
        for imp in parsed['imports']:
            resolved = (
                _resolve_workspace_target(inf_path, imp, root, aliases, known_files)
                or _resolve_python_syspath_import(imp, parsed['sysPathDirs'], root, known_files)
            )
            if resolved and resolved in file_to_module:
                violations.append(dict(
                    kind='shared-infra-reverse-import',
                    path=inf_path,
                    specifier=imp['specifier'],
                    targetPath=resolved,
                    targetModuleId=file_to_module[resolved],
                    reason=f'共享底座 {inf_path} 反向引用业务模块 {file_to_module[resolved]} 的 {resolved}',
                ))

    # 2) 检查各激活模块的跨模块私有导入、纯核零重依赖与 L1 纠缠内联扩写禁令
    for mid, mod in sorted(module_map.items()):
        if mod.get('mode') != 'active-hardening':
            continue
        banned = mod.get('forbiddenImports', ())
        mod_files = sorted({p for p, owner in file_to_module.items() if owner == mid})

        for rel in mod_files:
            disk = root / rel
            if not disk.is_file():
                continue
            parsed = analyze_source_file(rel, disk.read_text(encoding='utf-8', errors='replace'))
            is_kernel = _is_pure_kernel_file(rel, mod)

            if is_kernel and parsed['dynamicPrimitives']:
                for prim in parsed['dynamicPrimitives']:
                    violations.append(dict(
                        kind='pure-kernel-dynamic-import',
                        moduleId=mid,
                        path=rel,
                        primitive=prim,
                        reason=f'纯状态核/Sprout 单元 {rel} 禁止使用动态导入或动态求值原语 {prim}',
                    ))

            for imp in parsed['imports']:
                if is_kernel:
                    hit_ban = _matches_forbidden_specifier(imp['specifier'], banned)
                    if hit_ban:
                        violations.append(dict(
                            kind='pure-kernel-forbidden-import',
                            moduleId=mid,
                            path=rel,
                            specifier=imp['specifier'],
                            matchedRule=hit_ban,
                            reason=f'纯状态核/Sprout 单元 {rel} 违规引入受禁重型/副作用依赖 {imp["specifier"]!r}（命中禁令 {hit_ban!r}）',
                        ))

                resolved = (
                    _resolve_workspace_target(rel, imp, root, aliases, known_files)
                    or _resolve_python_syspath_import(imp, parsed['sysPathDirs'], root, known_files)
                )
                if resolved and resolved in file_to_module:
                    target_mid = file_to_module[resolved]
                    if target_mid != mid and resolved not in public_entries.get(target_mid, set()):
                        violations.append(dict(
                            kind='cross-module-private-import',
                            moduleId=mid,
                            path=rel,
                            specifier=imp['specifier'],
                            targetPath=resolved,
                            targetModuleId=target_mid,
                            reason=f'模块 {mid} 的 {rel} 绕过公开入口直引邻接模块 {target_mid} 的私有文件 {resolved}',
                        ))

        if mod.get('governanceLevel') == 'L1':
            for ent_path in mod.get('entangledPaths', ()):
                disk = root / ent_path
                if not disk.is_file() or ent_path not in baseline_branches:
                    continue
                parsed = analyze_source_file(ent_path, disk.read_text(encoding='utf-8', errors='replace'))
                base_cnt = baseline_branches[ent_path]
                if parsed['branchPoints'] > base_cnt:
                    violations.append(dict(
                        kind='l1-entangled-inline-branch',
                        moduleId=mid,
                        path=ent_path,
                        baselineBranches=base_cnt,
                        actualBranches=parsed['branchPoints'],
                        reason=(
                            f'L1 挡位禁止向纠缠单元 {ent_path} 内联堆叠新控制流分支'
                            f'（基线分支数={base_cnt}，当前分支数={parsed["branchPoints"]}；请改为单行委托至零依赖 Sprout 纯单元）'
                        ),
                    ))

    return dict(passed=not violations, violations=violations)


def check_freshness_gates(manifest, workspace_root: Path):
    """核验派生资产/模板同步新鲜度门禁（如 ui/inspector/src 与预编译 inspector-template.html 摘要一致性）。"""
    root = Path(workspace_root).resolve()
    violations = []
    for gate in manifest.get('freshnessGates', ()):
        gid = gate['id']
        actual_src = aggregate_tree_digest(root, gate['sourcePaths'])
        target_file = root / gate['targetPath']
        actual_tgt = sha256_path(target_file) if target_file.is_file() else None
        if actual_src != gate['sourceAggregateDigest'] or actual_tgt != gate['targetDigest']:
            reasons = []
            if actual_src != gate['sourceAggregateDigest']:
                reasons.append(f"上游源码树聚合摘要已变化（expected={gate['sourceAggregateDigest'][:12]}..., actual={actual_src[:12]}...）")
            if actual_tgt != gate['targetDigest']:
                reasons.append(f"派生产物 {gate['targetPath']} 摘要不匹配或缺失")
            rebuild_hint = f"；请执行 `{gate['rebuildCommand']}` 并刷新门禁摘要" if gate.get('rebuildCommand') else ''
            violations.append(dict(
                kind='freshness-digest-mismatch',
                gateId=gid,
                targetPath=gate['targetPath'],
                expectedSourceDigest=gate['sourceAggregateDigest'],
                actualSourceDigest=actual_src,
                expectedTargetDigest=gate['targetDigest'],
                actualTargetDigest=actual_tgt,
                reason=f"新鲜度门禁 {gid} 失败：" + '；'.join(reasons) + rebuild_hint,
            ))
    return dict(passed=not violations, violations=violations)


def _live_model_metrics(current_ir, module_id: str):
    mod = next((m for m in current_ir['modules'] if m['id'] == module_id), None)
    if mod is None:
        return None
    machines = [sm for sm in current_ir['stateMachines'] if module_id in sm['moduleIds']]
    edges = [b for b in current_ir['boundaries'] if module_id in b['moduleIds']]
    drift_tr = sorted(
        f"{sm['id']}#{t['id']}"
        for sm in machines
        for t in sm['transitions']
        if not t.get('entry') and t['diagnosticStatus'] == 'DRIFT'
    )
    drift_bd = sorted(b['id'] for b in edges if b['diagnosticStatus'] == 'DRIFT')
    smells = sorted(s['id'] for s in mod['smells'])
    return dict(
        driftTransitions=dict(count=len(drift_tr), refs=drift_tr),
        driftBoundaries=dict(count=len(drift_bd), refs=drift_bd),
        architectureSmells=dict(count=len(smells), refs=smells),
    )


def check_ratchet(manifest, ratchet_baseline, workspace_root: Path, *, current_ir=None):
    """核验模型级与文件级双粒度存量豁免棘轮（严格 no-increase：上升即阻断，下降记录可收紧空间）。"""
    root = Path(workspace_root).resolve()
    measured_files = measure_file_metrics_for_manifest(manifest, root)
    regressions = []
    tightenable = []

    for mid, mod_entry in sorted(ratchet_baseline.get('modules', {}).items()):
        # 1) 模型级计数棘轮
        mm_base = mod_entry.get('modelMetrics', {})
        if current_ir is not None:
            live_mm = _live_model_metrics(current_ir, mid) or {}
            for metric_name, base_cfg in sorted(mm_base.items()):
                base_val = base_cfg['baseline']
                actual_info = live_mm.get(metric_name, dict(count=0, refs=[]))
                actual_val = actual_info['count']
                if actual_val > base_val:
                    regressions.append(dict(
                        granularity='model',
                        moduleId=mid,
                        metric=metric_name,
                        baseline=base_val,
                        actual=actual_val,
                        refs=actual_info['refs'],
                        reason=f'模块 {mid} 模型级 {metric_name} 从基线 {base_val} 上升至 {actual_val}，违反只降不升棘轮',
                    ))
                elif actual_val < base_val:
                    tightenable.append(dict(
                        granularity='model',
                        moduleId=mid,
                        metric=metric_name,
                        before=base_val,
                        after=actual_val,
                        refs=actual_info['refs'],
                    ))

        # 2) 文件级特征计数棘轮
        fm_base = mod_entry.get('fileMetrics', {})
        live_fmap = measured_files.get(mid, {})
        for rel_path, f_cfg in sorted(fm_base.items()):
            base_counts = f_cfg.get('baseline', {})
            if rel_path not in live_fmap:
                disk = root / rel_path
                if not disk.is_file():
                    actual_counts = {k: 0 for k in base_counts}
                else:
                    parsed = analyze_source_file(rel_path, disk.read_text(encoding='utf-8', errors='replace'))
                    actual_counts = dict(
                        heavyImports=0,
                        privateCrossImports=0,
                        reverseInfraImports=0,
                        branchPoints=parsed['branchPoints'],
                    )
            else:
                actual_counts = live_fmap[rel_path]

            for sub_key, b_val in sorted(base_counts.items()):
                a_val = actual_counts.get(sub_key, 0)
                if a_val > b_val:
                    regressions.append(dict(
                        granularity='file',
                        moduleId=mid,
                        path=rel_path,
                        metric=sub_key,
                        baseline=b_val,
                        actual=a_val,
                        reason=f'文件 {rel_path} 的 {sub_key} 从基线 {b_val} 上升至 {a_val}，违反文件级棘轮',
                    ))
                elif a_val < b_val:
                    tightenable.append(dict(
                        granularity='file',
                        moduleId=mid,
                        path=rel_path,
                        metric=sub_key,
                        before=b_val,
                        after=a_val,
                    ))

    return dict(
        passed=not regressions,
        regressions=regressions,
        tightenable=tightenable,
    )


def tighten_ratchet(manifest, ratchet_baseline, workspace_root: Path, *, current_ir=None):
    """单向收紧双粒度棘轮基线：存在任何上升回归时立即抛错拒绝放宽；下降项永久收紧至最新实测低值。"""
    report = check_ratchet(manifest, ratchet_baseline, workspace_root, current_ir=current_ir)
    if not report['passed']:
        reasons = '; '.join(r['reason'] for r in report['regressions'])
        raise HardeningError('存在棘轮回归违规，严禁放宽基线: ' + reasons)

    updated = copy.deepcopy(ratchet_baseline)
    for item in report['tightenable']:
        mid = item['moduleId']
        if item['granularity'] == 'model':
            target = updated['modules'][mid]['modelMetrics'][item['metric']]
            target['baseline'] = item['after']
            target['refs'] = list(item.get('refs', ()))
        else:
            target = updated['modules'][mid]['fileMetrics'][item['path']]['baseline']
            target[item['metric']] = item['after']

    if current_ir is not None:
        updated['irDigest'] = digest(current_ir)
    updated['updatedAt'] = now()
    return updated, report['tightenable']
