"""模块 5 仓库硬化清单规划、技术栈画像对齐、写前源码锚定、手写资产保护与原子快照存储。

100% Python 3 标准库实现；消费模块 1 technicalProfile 与模块 4 单轨 statechart-ir，
采用与模块 3/4 同源的 CURRENT.json + snapshots/snapshot-NNNNNNNN/ 原子指针存储。
"""
import argparse
import copy
import hashlib
import json
import os
import posixpath
import re
import sys
from pathlib import Path, PurePosixPath

SCRIPTS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SCRIPTS_ROOT / 'understanding-model/scripts'))
sys.path.insert(0, str(SCRIPTS_ROOT / 'document-expression/scripts'))
from understanding_model_api import (ModelError, check_stamp, commit, digest, encode, load_files,  # noqa: E402
                                     now, relative_path)
from document_expression_api import (allowed_new_file_globs, build_test_targets, contract_targets,  # noqa: E402
                                     forbidden_imports, module_binding, ratchet_metadata)

CONTRACT_VERSION = '1.0'
STORE_KIND = 'repo-hardening'
STAGED_GUARDS_REL = '.boundwright/workpacks/guards.json'
VERIFICATION_STATUSES = ('plan-only', 'static-verified', 'runtime-verified', 'partial-blocked-by-env')
GUARD_STATUSES = ('active', 'superseded', 'retired')
REQUIRED_LEDGER_KEYS = {'tier1UnitMatrix', 'tier2BoundaryContracts', 'tier3TargetedSmoke'}
OPTIONAL_LEDGER_KEYS = {'regressionGuards'}
ALLOWED_GUARD_KEYS = {
    'guardId', 'moduleId', 'status', 'watchedPaths', 'scenario', 'reason',
    'boundTestFile', 'boundCaseName', 'subcaseToken', 'command',
    'originWorkpack', 'supersededBy', 'retiredReason', 'createdAt', 'updatedAt',
}
REQUIRED_MANIFEST_KEYS = {
    'contractVersion', 'manifestId', 'generatedAt', 'project', 'upstream', 'hostStack',
    'sourceAnchors', 'existingHandwrittenTests', 'protectedZones', 'modules',
    'coverageLedger', 'routingIndex', 'freshnessGates', 'verificationStatus',
}
ASSERTION_KIND_BY_DIAG = {
    'VERIFIED': 'positive-assertion',
    'DRIFT': 'drift-regression-anchor',
    'PLAN': 'native-todo-or-skip',
    'GAP': 'native-todo-or-skip',
}


class HardeningError(ModelError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_path(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def aggregate_tree_digest(root: Path, rel_paths) -> str:
    """计算一组文件或目录的确定性聚合 SHA-256 摘要（用于派生模板新鲜度校验与回执源码树锚定）。"""
    records = []
    for raw in sorted(set(rel_paths)):
        relative_path(raw)
        target = root / raw
        if not target.exists():
            records.append(f'MISSING:{raw}')
            continue
        if target.is_file():
            records.append(f'FILE:{raw}:{sha256_path(target)}')
        elif target.is_dir():
            for child in sorted(p for p in target.rglob('*') if p.is_file() and '__pycache__' not in p.parts and 'node_modules' not in p.parts and 'dist' not in p.parts):
                rel = child.relative_to(root).as_posix()
                records.append(f'FILE:{rel}:{sha256_path(child)}')
    return sha256_bytes('\n'.join(records).encode('utf-8'))


def _is_hex64(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def _compile_simple_glob(pattern: str) -> re.Pattern:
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


def is_module_controlled_path(rel_path: str, mod: dict) -> bool:
    """判定路径是否位于模块受控路径（ownedPaths / pureKernelPaths / entangledPaths 或核白名单模式）内。"""
    relative_path(rel_path)
    exact = (
        set(mod.get('ownedPaths', ()))
        | set(mod.get('pureKernelPaths', ()))
        | set(mod.get('entangledPaths', ()))
    )
    if rel_path in exact:
        return True
    rel_prefix = rel_path.rstrip('/') + '/'
    for p in exact:
        if not p:
            continue
        p_prefix = p.rstrip('/') + '/'
        if rel_path.startswith(p_prefix) or p.startswith(rel_prefix):
            return True
    globs = list(mod.get('pureKernelGlobs', ())) + list(mod.get('allowedNewFileGlobs', ()))
    return any(_compile_simple_glob(pat).match(rel_path) for pat in globs if isinstance(pat, str) and pat)


def validate_regression_guard(guard, *, label: str = 'regressionGuards', mod_by_id: dict | None = None) -> list[str]:
    """校验单条代码级回归防线结构与模块路径归属。"""
    errors = []
    if not isinstance(guard, dict):
        return [f'{label}: 必须为 JSON 对象']
    extra = set(guard) - ALLOWED_GUARD_KEYS
    if extra:
        errors.append(f"{label}: 含未定义字段 {', '.join(sorted(extra))}")
    for req_str in ('guardId', 'moduleId', 'scenario', 'reason', 'boundTestFile', 'boundCaseName', 'command'):
        val = guard.get(req_str)
        if not isinstance(val, str) or not val.strip():
            errors.append(f'{label}.{req_str}: 必须为非空字符串')
    tfile = guard.get('boundTestFile')
    if isinstance(tfile, str) and tfile.strip():
        try:
            relative_path(tfile)
        except ModelError as exc:
            errors.append(f'{label}.boundTestFile: {exc}')

    status = guard.get('status')
    if status not in GUARD_STATUSES:
        errors.append(f'{label}.status: 非法状态 {status!r}')
    elif status == 'superseded':
        sup = guard.get('supersededBy')
        if not isinstance(sup, str) or not sup.strip() or sup.strip() == guard.get('guardId'):
            errors.append(f'{label}.supersededBy: 已取代防线必须指向不同的有效新防线标识')
    elif status == 'retired':
        ret = guard.get('retiredReason')
        if not isinstance(ret, str) or not ret.strip():
            errors.append(f'{label}.retiredReason: 已退役防线必须填写非空退役原因')

    watched = guard.get('watchedPaths')
    if not isinstance(watched, list) or not watched:
        errors.append(f'{label}.watchedPaths: 必须为非空受保护源文件路径数组')
        valid_watched = []
    else:
        valid_watched = []
        for wp in watched:
            if not isinstance(wp, str) or not wp.strip():
                errors.append(f'{label}.watchedPaths: 包含空路径')
                continue
            try:
                relative_path(wp)
                valid_watched.append(wp)
            except ModelError as exc:
                errors.append(f'{label}.watchedPaths: {exc}')

    for opt_str in ('subcaseToken', 'originWorkpack', 'supersededBy', 'retiredReason'):
        if opt_str in guard and guard[opt_str] is not None:
            if not isinstance(guard[opt_str], str) or not guard[opt_str].strip():
                errors.append(f'{label}.{opt_str}: 提供时必须为非空字符串')

    for ts_key in ('createdAt', 'updatedAt'):
        if not check_stamp(guard.get(ts_key)):
            errors.append(f'{label}.{ts_key}: 必须为带时区 ISO 8601 时间戳')

    if mod_by_id is not None and isinstance(guard.get('moduleId'), str) and guard['moduleId'].strip():
        mid = guard['moduleId']
        mod = mod_by_id.get(mid)
        if mod is None:
            errors.append(f'{label}.moduleId: 模块不存在 {mid!r}')
        elif status == 'active':
            if mod.get('mode') != 'active-hardening':
                errors.append(f'{label}.moduleId: 生效防线所属模块 {mid!r} 必须处于 active-hardening 状态')
            else:
                for wp in valid_watched:
                    if not is_module_controlled_path(wp, mod):
                        errors.append(f'{label}.watchedPaths: 路径 {wp!r} 不在模块 {mid} 受控路径范围内')
    return errors


def load_staged_guards(workspace_root: Path) -> list[dict]:
    """读取未硬化工作区暂存防线清单（.boundwright/workpacks/guards.json）。"""
    path = Path(workspace_root).resolve() / STAGED_GUARDS_REL
    if not path.is_file():
        return []
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise HardeningError(f'暂存防线清单解析失败 ({STAGED_GUARDS_REL}): {exc}') from exc
    if not isinstance(doc, dict) or doc.get('contractVersion') != CONTRACT_VERSION or not isinstance(doc.get('guards'), list):
        raise HardeningError(f'暂存防线清单结构无效 ({STAGED_GUARDS_REL})')
    seen = set()
    errs = []
    for idx, g in enumerate(doc['guards']):
        errs.extend(validate_regression_guard(g, label=f'guards[{idx}]'))
        gid = g.get('guardId') if isinstance(g, dict) else None
        if gid:
            if gid in seen:
                errs.append(f'guards[{idx}]: 重复的防线标识 {gid!r}')
            seen.add(gid)
    if errs:
        raise HardeningError('\n'.join(errs))
    return copy.deepcopy(doc['guards'])


def save_staged_guards(workspace_root: Path, guards: list[dict]) -> Path:
    """原子校验并写入未硬化工作区暂存防线清单（.boundwright/workpacks/guards.json）。"""
    if not isinstance(guards, list):
        raise HardeningError('guards 必须为数组')
    seen = set()
    errs = []
    for idx, g in enumerate(guards):
        errs.extend(validate_regression_guard(g, label=f'guards[{idx}]'))
        gid = g.get('guardId') if isinstance(g, dict) else None
        if gid:
            if gid in seen:
                errs.append(f'guards[{idx}]: 重复的防线标识 {gid!r}')
            seen.add(gid)
    if errs:
        raise HardeningError('\n'.join(errs))

    root = Path(workspace_root).resolve()
    target = root / STAGED_GUARDS_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = encode(dict(contractVersion=CONTRACT_VERSION, guards=guards))
    tmp = target.with_name(f'.{target.name}.{os.getpid()}.tmp')
    tmp.write_bytes(payload)
    os.replace(tmp, target)
    return target


def _normalize_investigations(investigations):
    if isinstance(investigations, dict):
        investigations = [investigations]
    if not isinstance(investigations, (list, tuple)) or not investigations:
        raise HardeningError('必须提供至少一份模块 1 调查包或 technicalProfile 输入')
    normalized = []
    for idx, item in enumerate(investigations):
        if not isinstance(item, dict):
            raise HardeningError(f'调查输入[{idx}] 必须为 JSON 对象')
        if 'technicalProfile' in item:
            tp = item['technicalProfile']
            inv_meta = item.get('investigation') or {}
            bundle_id = inv_meta.get('id') or f'investigation-{idx + 1}'
            series_id = inv_meta.get('seriesId') or bundle_id
            round_no = inv_meta.get('round') if isinstance(inv_meta.get('round'), int) else 1
            roots = item.get('roots') or []
            materials = item.get('materials') or []
            raw_digest = digest(item)
        elif 'facets' in item and 'entries' in item:
            tp = item
            bundle_id = f'profile-{idx + 1}'
            series_id = bundle_id
            round_no = 1
            roots = []
            materials = []
            raw_digest = digest(item)
        else:
            raise HardeningError(f'调查输入[{idx}] 缺少 technicalProfile（facets/entries）')
        if not isinstance(tp, dict) or not isinstance(tp.get('facets'), list) or not isinstance(tp.get('entries'), list):
            raise HardeningError(f'调查输入[{idx}] 的 technicalProfile 结构无效')
        normalized.append(dict(
            id=bundle_id,
            seriesId=series_id,
            round=round_no,
            digest=raw_digest,
            technicalProfile=tp,
            roots=roots,
            materials=materials,
        ))
    return normalized


def infer_host_stack(investigations, ir, workspace_root: Path | None = None):
    """结合模块 1 technicalProfile、模块 4 受控源码后缀与工作区只读声明推导宿主原生测试与检查技术栈。"""
    bundles = _normalize_investigations(investigations)
    entries = [e for b in bundles for e in b['technicalProfile']['entries']]
    materials = [m for b in bundles for m in b['materials']]
    monorepo_projects = sorted({
        proj
        for b in bundles
        for r in b['roots']
        for proj in r.get('projects', ())
        if isinstance(proj, str) and proj
    }) or ['.']

    entry_text = ' '.join(
        f"{e.get('name', '')} {json.dumps(e.get('versions', {}), ensure_ascii=False)}"
        for e in entries
    ).lower()
    material_paths = [m.get('path', '') for m in materials if isinstance(m.get('path'), str)]
    owned_paths = [
        p
        for m in ir.get('modules', ())
        for u in m.get('ownership', {}).get('owned', ())
        for p in u.get('paths', ())
    ]
    all_paths = sorted(set(material_paths + owned_paths))

    languages = []
    if any(p.endswith('.py') for p in all_paths) or 'python' in entry_text:
        languages.append('python')
    if any(p.endswith(('.ts', '.tsx')) for p in all_paths) or 'typescript' in entry_text or 'nestjs' in entry_text:
        languages.append('typescript')
    elif any(p.endswith(('.js', '.jsx', '.mjs', '.cjs')) for p in all_paths) or 'node.js' in entry_text:
        languages.append('javascript')
    if any(p.endswith('.go') for p in all_paths) or 'golang' in entry_text or 'go ' in entry_text:
        languages.append('go')
    if any(p.endswith('.java') for p in all_paths) or 'spring' in entry_text or 'junit' in entry_text:
        languages.append('java')

    pkg_mgr = None
    if 'pnpm' in entry_text or any(posixpath.basename(p) in ('pnpm-workspace.yaml', 'pnpm-lock.yaml') for p in all_paths):
        pkg_mgr = 'pnpm'
    elif 'yarn' in entry_text or any(posixpath.basename(p) == 'yarn.lock' for p in all_paths):
        pkg_mgr = 'yarn'
    elif 'npm' in entry_text or any(posixpath.basename(p) in ('package-lock.json', 'package.json') for p in all_paths):
        pkg_mgr = 'npm'
    elif 'uv' in entry_text:
        pkg_mgr = 'uv'
    elif 'poetry' in entry_text:
        pkg_mgr = 'poetry'

    tsconfig_paths = sorted({p for p in all_paths if posixpath.basename(p).startswith('tsconfig') and p.endswith('.json')})
    pkg_json_scripts = {}
    pkg_json_deps = set()
    if workspace_root is not None and workspace_root.exists():
        for candidate in ('tsconfig.json', 'apps/api/tsconfig.json', 'ui/inspector/tsconfig.json'):
            if (workspace_root / candidate).is_file() and candidate not in tsconfig_paths:
                tsconfig_paths.append(candidate)
        tsconfig_paths.sort()
        for pkg_rel in ('package.json', 'apps/api/package.json', 'ui/inspector/package.json'):
            pkg_file = workspace_root / pkg_rel
            if pkg_file.is_file():
                try:
                    pkg_data = json.loads(pkg_file.read_text(encoding='utf-8'))
                    pkg_json_scripts[pkg_rel] = pkg_data.get('scripts') or {}
                    for sec in ('dependencies', 'devDependencies'):
                        pkg_json_deps.update((pkg_data.get(sec) or {}).keys())
                except (OSError, ValueError):
                    pass
        if pkg_mgr is None and (workspace_root / 'ui/inspector/pnpm-lock.yaml').is_file():
            pkg_mgr = 'pnpm'

    has_vitest = 'vitest' in entry_text or 'vitest' in pkg_json_deps
    has_playwright = 'playwright' in entry_text or 'playwright' in pkg_json_deps or '@playwright/test' in pkg_json_deps
    has_pytest = 'pytest' in entry_text
    has_nestjs = 'nestjs' in entry_text or '@nestjs/core' in pkg_json_deps
    has_jest = 'jest' in entry_text or 'jest' in pkg_json_deps or has_nestjs or any(p.endswith('.spec.ts') for p in all_paths)

    js_exec_prefix = 'pnpm exec' if pkg_mgr == 'pnpm' else ('yarn' if pkg_mgr == 'yarn' else 'npx')
    api_subproject = 'apps/api' if 'apps/api' in monorepo_projects else None
    if api_subproject and pkg_mgr == 'pnpm':
        ts_runner_prefix = f'pnpm --dir {api_subproject} exec'
    else:
        ts_runner_prefix = js_exec_prefix

    if 'python' in languages and (not ('typescript' in languages and has_nestjs)):
        if has_pytest:
            unit_runner = dict(name='pytest', commandTemplate='pytest {files}',
                               todoSyntax="@pytest.mark.skip(reason='PLAN')", skipSyntax="@pytest.mark.skip(reason='GAP')")
            contract_runner = dict(name='pytest', commandTemplate='pytest {files}')
        else:
            unit_runner = dict(name='unittest', commandTemplate='python3 -m unittest {files}',
                               todoSyntax="@unittest.skip('PLAN')", skipSyntax="@unittest.skip('GAP')")
            contract_runner = dict(name='unittest', commandTemplate='python3 -m unittest {files}')
        if has_playwright:
            smoke_runner = dict(name='playwright', commandTemplate='node {files}')
        else:
            smoke_runner = dict(name=None, commandTemplate=None)
        if 'typescript' in languages:
            linter = dict(
                name='python-ast+tsc',
                commandTemplate='pnpm --dir ui/inspector run build' if (workspace_root and (workspace_root / 'ui/inspector/package.json').is_file()) else f'{ts_runner_prefix} tsc --noEmit',
                boundaryMechanism='python-public-exports + tsconfig-strict',
            )
        else:
            linter = dict(name='python-ast', commandTemplate=None, boundaryMechanism='python-ast-boundary-gate')
    elif 'typescript' in languages or 'javascript' in languages:
        if has_vitest and not has_nestjs:
            unit_runner = dict(name='vitest', commandTemplate=f'{ts_runner_prefix} vitest run {{files}}',
                               todoSyntax='test.todo', skipSyntax='test.skip')
            contract_runner = dict(name='vitest', commandTemplate=f'{ts_runner_prefix} vitest run {{files}}')
        else:
            runner_name = 'jest' if has_jest else 'vitest'
            cmd_tpl = f'{ts_runner_prefix} jest {{files}}' if runner_name == 'jest' else f'{ts_runner_prefix} vitest run {{files}}'
            unit_runner = dict(name=runner_name, commandTemplate=cmd_tpl, todoSyntax='it.todo', skipSyntax='it.skip')
            contract_runner = dict(name=runner_name, commandTemplate=cmd_tpl)
        if has_playwright:
            smoke_runner = dict(name='playwright', commandTemplate=f'{js_exec_prefix} playwright test {{files}}')
        elif has_nestjs:
            smoke_runner = dict(name='jest-e2e', commandTemplate=f'{ts_runner_prefix} jest {{files}}')
        else:
            smoke_runner = dict(name=None, commandTemplate=None)
        linter = dict(
            name='eslint+tsc',
            commandTemplate=f'{ts_runner_prefix} tsc --noEmit',
            boundaryMechanism='eslint-no-restricted-imports + tsconfig-paths',
        )
    elif 'go' in languages:
        unit_runner = dict(name='go-test', commandTemplate='go test {files}', todoSyntax='t.Skip', skipSyntax='t.Skip')
        contract_runner = dict(name='go-test', commandTemplate='go test {files}')
        smoke_runner = dict(name='go-test', commandTemplate='go test -tags=integration {files}')
        linter = dict(name='go-vet', commandTemplate='go vet ./...', boundaryMechanism='go-internal-packages')
    else:
        unit_runner = dict(name='unknown', commandTemplate=None, todoSyntax='TODO', skipSyntax='SKIP')
        contract_runner = dict(name='unknown', commandTemplate=None)
        smoke_runner = dict(name=None, commandTemplate=None)
        linter = dict(name=None, commandTemplate=None, boundaryMechanism='default-deny-static-gate')

    return dict(
        languages=languages,
        packageManager=pkg_mgr,
        monorepoProjects=monorepo_projects,
        unitRunner=unit_runner,
        contractRunner=contract_runner,
        smokeRunner=smoke_runner,
        linter=linter,
        tsconfigPaths=tsconfig_paths,
        profileRefs=sorted({e['id'] for e in entries if 'id' in e}),
    )


def verify_governance_approvals(ir, target_modules=None):
    """校验 statechart-ir 版本及各模块治理拍板状态，阻断 draft 或摘要失配（needs-review）模块。"""
    if not isinstance(ir, dict) or ir.get('contractVersion') != '1.0' or 'governance' not in ir or 'modules' not in ir:
        raise HardeningError('statechart-ir 必须为模块 4 导出的单轨 1.0 格式')
    ir_modules = {m['id']: m for m in ir['modules']}
    gov_modules = {g['moduleId']: g for g in ir['governance']['modules']}
    items_by_id = {i['id']: i for i in ir['governance']['items']}
    requested = set(target_modules) if target_modules else set(ir_modules)
    unknown = requested - set(ir_modules)
    if unknown:
        raise HardeningError('请求硬化的模块不存在: ' + ', '.join(sorted(unknown)))

    verified = {}
    for mid, mod in ir_modules.items():
        mg = gov_modules.get(mid)
        if mg is None:
            raise HardeningError(f'模块 {mid} 缺少 governance 记录')
        mine = [items_by_id[iid] for iid in mg['itemIds'] if iid in items_by_id]
        machines = [sm for sm in ir['stateMachines'] if mid in sm['moduleIds']]
        edges = [b for b in ir['boundaries'] if mid in b['moduleIds']]
        recomputed_digest = module_binding(mod, mine, machines, edges)
        dec = mg['decision']
        status = dec.get('status')
        if status == 'needs-review' or mg.get('bindingDigest') != recomputed_digest:
            raise HardeningError(
                f'模块 {mid} 治理摘要已过期（needs-review），拒绝下发硬化任务；须先由负责人复核拍板'
            )
        if mid in requested:
            if status == 'draft' or dec.get('level') is None:
                raise HardeningError(
                    f'模块 {mid} 尚处于 draft 未拍板状态，拒绝下发强制改造任务；须先由负责人确认 L0–L3 挡位'
                )
            if status in ('approved', 'deferred') and dec.get('approvedDigest') != recomputed_digest:
                raise HardeningError(
                    f'模块 {mid} 的 approvedDigest 与重算模块治理摘要不匹配，拒绝下发硬化任务'
                )
        verified[mid] = dict(module=mod, governance=mg, computedDigest=recomputed_digest)
    return verified


def _match_fragment_digest(file_bytes: bytes, visible_range, expected_digest: str) -> bool:
    if not isinstance(visible_range, list) or len(visible_range) != 2:
        return False
    start, end = visible_range
    if not isinstance(start, int) or not isinstance(end, int) or start < 1 or end < start:
        return False
    lines = file_bytes.splitlines(keepends=True)
    if end > len(lines):
        return False
    raw_slice = b''.join(lines[start - 1:end])
    if sha256_bytes(raw_slice) == expected_digest:
        return True
    stripped_slice = '\n'.join(line.decode('utf-8', errors='replace').rstrip('\r\n') for line in lines[start - 1:end]).encode('utf-8')
    return sha256_bytes(stripped_slice) == expected_digest or sha256_bytes(stripped_slice + b'\n') == expected_digest


def anchor_controlled_sources(ir, investigations, workspace_root: Path | None, *,
                              target_modules=None, allow_missing_sources=False):
    """核验受控业务源码当前 SHA-256 与模块 1 调查回执摘要一致性；发现漂移立即阻断破坏性写入。"""
    bundles = _normalize_investigations(investigations)
    material_index = {}
    for b in bundles:
        for mat in b['materials']:
            path = mat.get('path')
            reads = mat.get('reads') or []
            if isinstance(path, str) and reads:
                latest_read = reads[-1]
                material_index[path] = dict(
                    materialRef=f"{mat['id']}#{latest_read['readId']}",
                    digest=latest_read.get('digest'),
                    digestScope=latest_read.get('digestScope', 'full'),
                    visibleRange=latest_read.get('visibleRange', []),
                    validity=latest_read.get('validity', 'current'),
                )

    requested = set(target_modules) if target_modules else {m['id'] for m in ir['modules']}
    controlled = set()
    for g in ir['governance']['modules']:
        mid = g['moduleId']
        if mid not in requested or g['decision']['status'] != 'approved':
            continue
        mod = next(m for m in ir['modules'] if m['id'] == mid)
        for u in mod['ownership']['owned']:
            controlled.update(u['paths'])
        for u in mod['ownership']['entangledDrift']:
            controlled.update(u['paths'])
    for infra in ir.get('ownership', {}).get('sharedInfra', ()):
        controlled.update(infra.get('paths', ()))

    records = []
    drifted = []
    missing = []
    for rel_path in sorted(controlled):
        relative_path(rel_path)
        mat_info = material_index.get(rel_path)
        disk_file = (workspace_root / rel_path) if workspace_root is not None else None
        exists = bool(disk_file is not None and disk_file.is_file())
        if exists:
            raw_bytes = disk_file.read_bytes()
            actual_sha = sha256_bytes(raw_bytes)
            if mat_info and mat_info['digest']:
                if mat_info['digestScope'] == 'full':
                    matched = actual_sha == mat_info['digest']
                else:
                    matched = (
                        actual_sha == mat_info['digest']
                        or _match_fragment_digest(raw_bytes, mat_info['visibleRange'], mat_info['digest'])
                    )
                if not matched:
                    drifted.append(rel_path)
                    records.append(dict(
                        path=rel_path,
                        expectedDigest=mat_info['digest'],
                        actualDigest=actual_sha,
                        digestScope=mat_info['digestScope'],
                        materialRef=mat_info['materialRef'],
                        status='drifted',
                    ))
                    continue
                records.append(dict(
                    path=rel_path,
                    expectedDigest=mat_info['digest'],
                    actualDigest=actual_sha,
                    digestScope=mat_info['digestScope'],
                    materialRef=mat_info['materialRef'],
                    status='verified',
                ))
            else:
                records.append(dict(
                    path=rel_path,
                    expectedDigest=actual_sha,
                    actualDigest=actual_sha,
                    digestScope='workspace',
                    materialRef=None,
                    status='verified',
                ))
        else:
            if not allow_missing_sources:
                missing.append(rel_path)
            records.append(dict(
                path=rel_path,
                expectedDigest=mat_info['digest'] if mat_info else None,
                actualDigest=None,
                digestScope=mat_info['digestScope'] if mat_info else 'full',
                materialRef=mat_info['materialRef'] if mat_info else None,
                status='historical-unverified' if allow_missing_sources else 'missing',
            ))

    if drifted:
        raise HardeningError(
            '受控源码自上游定标后发生未登记修改（源码摘要漂移），请先执行补查或 reanchor_evidence: '
            + ', '.join(drifted)
        )
    if missing:
        raise HardeningError(
            '受控业务源码在当前工作区缺失（若基于历史只读调查包演练请显式启用 --historical）: '
            + ', '.join(missing)
        )

    all_verified = bool(records) and all(r['status'] == 'verified' for r in records)
    return dict(
        mode='historical' if allow_missing_sources and any(r['status'] == 'historical-unverified' for r in records) else 'workspace',
        allVerified=all_verified or not records,
        files=records,
    )


def verify_source_anchors_current(manifest, workspace_root: Path):
    """在写入快照或验收前再次核对工作区源码未偏离硬化清单已锚定摘要。"""
    anchors = manifest.get('sourceAnchors', {})
    if anchors.get('mode') == 'historical':
        return
    drifted = []
    for entry in anchors.get('files', ()):
        rel = entry['path']
        target = workspace_root / rel
        if not target.is_file():
            drifted.append(f'{rel} (missing)')
            continue
        raw = target.read_bytes()
        actual = sha256_bytes(raw)
        expected = entry.get('expectedDigest')
        if entry.get('digestScope') == 'fragment' and entry.get('actualDigest'):
            if actual != entry['actualDigest']:
                drifted.append(rel)
        elif expected and actual != expected:
            drifted.append(rel)
    missing_guards = []
    for guard in manifest.get('coverageLedger', {}).get('regressionGuards', ()):
        if guard.get('status') != 'active':
            continue
        for wp in guard.get('watchedPaths', ()):
            if not (workspace_root / wp).exists():
                missing_guards.append(f"{guard.get('guardId')}:{wp}")
    if drifted:
        raise HardeningError('受控源码与硬化清单锚定摘要不一致，拒绝破坏性写入或验收通过: ' + ', '.join(drifted))
    if missing_guards:
        raise HardeningError(
            '生效回归防线监控的受保护源文件已迁移或删除，请执行 bw guard reanchor 平移路径或 bw guard retire 退役: '
            + ', '.join(missing_guards)
        )


def discover_existing_tests(investigations, workspace_root: Path | None = None):
    """发现目标仓既有的原生测试文件（调查材料中的 test-definition 及工作区常见测试目录），标记为禁止覆盖保护资产。"""
    bundles = _normalize_investigations(investigations)
    found = {}
    for b in bundles:
        for mat in b['materials']:
            path = mat.get('path')
            if not isinstance(path, str):
                continue
            is_test = mat.get('type') == 'test-definition' or bool(
                re.search(r'(?:^|/)(?:tests?|__tests__|e2e)/|\.(?:spec|test)\.[A-Za-z0-9]+$|(?:^|/)test_[^/]+\.py$', path)
            )
            if is_test:
                reads = mat.get('reads') or []
                sha = reads[-1].get('digest') if reads and _is_hex64(reads[-1].get('digest')) else ('0' * 64)
                found[path] = dict(path=path, sha256=sha, discoveredFrom='investigation', protection='preserve-never-overwrite')

    if workspace_root is not None and workspace_root.exists():
        for test_dir_name in ('tests', 'test', 'e2e'):
            tdir = workspace_root / test_dir_name
            if not tdir.is_dir():
                continue
            for p in sorted(tdir.rglob('*')):
                if not p.is_file() or '__pycache__' in p.parts or 'node_modules' in p.parts:
                    continue
                if p.suffix in ('.py', '.ts', '.tsx', '.js', '.cjs', '.mjs', '.go', '.java'):
                    rel = p.relative_to(workspace_root).as_posix()
                    found[rel] = dict(
                        path=rel,
                        sha256=sha256_path(p),
                        discoveredFrom='workspace',
                        protection='preserve-never-overwrite',
                    )
    return [found[k] for k in sorted(found)]


def check_non_destructive_writes(workspace_root: Path, proposed_writes, *, managed_paths=()):
    """写前保护门禁：拒绝覆盖任何未纳入托管白名单的既有手写测试或配置文件。"""
    managed = set(managed_paths)
    conflicts = []
    for rel in sorted(set(proposed_writes)):
        relative_path(rel)
        if rel.startswith('.boundwright/hardening/'):
            continue
        target = workspace_root / rel
        if target.exists() and rel not in managed:
            conflicts.append(rel)
    if conflicts:
        raise HardeningError(
            '检测到目标路径已存在非托管手写文件，禁止静默覆盖（请改用 adopt_existing_test 纳管或写入独立新测试文件）: '
            + ', '.join(conflicts)
        )


def adopt_existing_test(manifest, *, target_id: str, test_file: str, case_name: str,
                        workspace_root: Path | None = None, subcase_token: str | None = None):
    """非破坏性纳管：将目标仓库既有手写测试文件中的用例绑定到覆盖账本靶点，绝不改写原测试文件。"""
    relative_path(test_file)
    if subcase_token is not None and (not isinstance(subcase_token, str) or not subcase_token.strip()):
        raise HardeningError('subcaseToken 提供时必须为非空字符串')
    if workspace_root is not None:
        disk_path = workspace_root / test_file
        if not disk_path.is_file():
            raise HardeningError(f'拟纳管的既有测试文件不存在: {test_file}')
        sha = sha256_path(disk_path)
        existing_map = {item['path']: item for item in manifest['existingHandwrittenTests']}
        if test_file not in existing_map:
            manifest['existingHandwrittenTests'].append(dict(
                path=test_file,
                sha256=sha,
                discoveredFrom='adopted',
                protection='preserve-never-overwrite',
            ))
            manifest['existingHandwrittenTests'].sort(key=lambda x: x['path'])

    updated = False
    for group in ('tier1UnitMatrix', 'tier2BoundaryContracts', 'tier3TargetedSmoke'):
        for entry in manifest['coverageLedger'][group]:
            if entry['targetId'] == target_id:
                entry['boundTestFile'] = test_file
                entry['boundCaseName'] = case_name
                if subcase_token is not None:
                    entry['subcaseToken'] = subcase_token.strip()
                entry['adoptionMode'] = 'adopted-existing'
                entry['status'] = 'bound'
                updated = True
                break
    if not updated:
        raise HardeningError(f'覆盖账本中不存在靶点标识: {target_id}')
    return manifest


def build_matrix_vectors(sm, host_stack):
    """从 statechart-ir 状态机导出平台无关的四态矩阵测试向量表。"""
    unit = host_stack['unitRunner']
    transitions = []
    for tr in sm['transitions']:
        if tr.get('entry'):
            continue
        if tr['kind'] == 'forbidden':
            req_kind = 'negative-assertion'
            diag = 'FORBIDDEN'
        else:
            diag = tr['diagnosticStatus']
            req_kind = ASSERTION_KIND_BY_DIAG[diag]
        transitions.append(dict(
            transitionId=tr['id'],
            fromStateId=tr['fromStateId'],
            toStateId=tr['toStateId'],
            target=tr['target'],
            eventId=tr['eventId'],
            kind=tr['kind'],
            diagnosticStatus=diag,
            guardRefs=list(tr.get('guardRefs', ())),
            requiredAssertionKind=req_kind,
            hostHint=unit['todoSyntax'] if req_kind == 'native-todo-or-skip' and diag == 'PLAN' else (
                unit['skipSyntax'] if req_kind == 'native-todo-or-skip' else None
            ),
        ))
    cells = [
        dict(
            stateId=row['stateId'],
            eventId=cell['eventId'],
            result=cell['result'],
            transitionIds=list(cell['transitionIds']),
            targets=list(cell['targets']),
            diagnostics=list(cell['diagnostics']),
            inheritedFrom=cell.get('inheritedFrom'),
        )
        for row in sm['matrix']
        for cell in row['cells']
    ]
    return dict(
        contractVersion=CONTRACT_VERSION,
        stateMachineId=sm['id'],
        name=sm['name'],
        kind=sm['kind'],
        moduleIds=list(sm['moduleIds']),
        invariants=copy.deepcopy(sm['invariants']),
        counterexamples=[
            dict(invariantId=v['invariantId'], transitionIds=list(v['transitionIds']), events=list(v['events']))
            for v in sm['verification']['violations']
        ],
        transitions=transitions,
        matrixCells=cells,
    )


def _infer_public_entries(owned_paths):
    if not owned_paths:
        return []
    preferred = [
        p for p in owned_paths
        if any(tok in posixpath.basename(p).lower() for tok in (
            'index.', '__init__.', 'public', 'api', 'controller', 'gateway', 'facade', 'interface', 'contract', 'service', 'store', 'package', 'check'
        ))
    ]
    return sorted(preferred or owned_paths[:1])


def _format_runner_cmd(template: str | None, files):
    if not template or not files:
        return None
    joined = ' '.join(files)
    return template.replace('{files}', joined).replace('{pkgs}', joined)


def build_plan(ir, investigations, workspace_root: Path | None = None, *,
               target_modules=None, allow_missing_sources=False, freshness_gates=()):
    """消费模块 1 technicalProfile 与模块 4 statechart-ir 生成初始硬化快照文件集。"""
    bundles = _normalize_investigations(investigations)
    verified = verify_governance_approvals(ir, target_modules=target_modules)
    host_stack = infer_host_stack(bundles, ir, workspace_root=workspace_root)
    anchors = anchor_controlled_sources(
        ir, bundles, workspace_root,
        target_modules=target_modules,
        allow_missing_sources=allow_missing_sources,
    )
    existing_tests = discover_existing_tests(bundles, workspace_root=workspace_root)

    peer_levels = {
        g['moduleId']: g['decision'].get('level')
        for g in ir['governance']['modules']
    }
    protected_zones = []
    for g in ir['governance']['modules']:
        mid = g['moduleId']
        mod = verified[mid]['module']
        dec = g['decision']
        if dec['status'] == 'deferred' or dec.get('level') == 'L0':
            protected_zones.append(dict(
                kind='module',
                moduleId=mid,
                mode='black-box',
                governanceLevel='L0',
                blocking=False,
                paths=sorted({p for u in mod['ownership']['owned'] for p in u['paths']}),
                reason=dec.get('reason') or 'L0 暂缓模块黑盒保护禁区',
            ))
    for infra in ir.get('ownership', {}).get('sharedInfra', ()):
        protected_zones.append(dict(
            kind='shared-infra',
            moduleId=infra['id'],
            mode='call-only',
            governanceLevel=None,
            blocking=False,
            paths=sorted(infra.get('paths', ())),
            reason='共享技术底座：仅允许业务单向调用，严禁反向引用业务模块',
        ))

    modules_out = []
    tier1_by_target = {}
    tier2_ledger = []
    tier3_ledger = []
    ratchet_modules = {}
    module_owned_map = {}
    public_entry_map = {}
    matrix_files = {}

    requested = set(target_modules) if target_modules else {m['id'] for m in ir['modules']}
    ir_machines = {sm['id']: sm for sm in ir['stateMachines']}
    unit_to_module = {u['id']: u['moduleId'] for u in ir.get('ownership', {}).get('owned', ())}

    for m in ir['modules']:
        mid = m['id']
        mg = verified[mid]['governance']
        dec = mg['decision']
        level = dec.get('level')
        status = dec['status']
        owned_paths = sorted({p for u in m['ownership']['owned'] for p in u['paths']})
        entangled_paths = sorted({p for u in m['ownership']['entangledDrift'] for p in u['paths']})

        if status == 'deferred' or level == 'L0' or mid not in requested:
            modules_out.append(dict(
                moduleId=mid,
                name=m['name'],
                governanceLevel=level or 'L0',
                governanceStatus=status,
                approvedDigest=dec.get('approvedDigest') or mg['bindingDigest'],
                mode='black-box-protected-zone',
                ownedPaths=owned_paths,
                publicEntryPaths=[],
                pureKernelPaths=[],
                pureKernelGlobs=[],
                entangledPaths=entangled_paths,
                allowedNewFileGlobs=[],
                forbiddenImports=[],
                gates=[],
                staticCheckCommands=[],
                testSuites=dict(tier1Unit=[], tier2Contracts=[], tier3Smoke=[]),
            ))
            continue

        h = mg.get('handoff') or {}
        new_globs = list(h.get('allowedNewFileGlobs') or allowed_new_file_globs(m))
        banned = list(h.get('forbiddenImports') or forbidden_imports(m))
        edges = [b for b in ir['boundaries'] if mid in b['moduleIds']]
        c_targets = list(
            h.get('contractTargets')
            or contract_targets(m, edges, ir.get('sharedObjects', ()), level=level, peer_levels=peer_levels)
        )
        mod_machines = [ir_machines[sid] for sid in m['stateMachineIds'] if sid in ir_machines]
        t_targets = h.get('testTargets') or build_test_targets(mod_machines, c_targets, level)
        items = [it for it in ir['governance']['items'] if mid in it['targetScope']['moduleIds']]
        if 'modelMetrics' in h and 'fileMetrics' in h:
            m_metrics, f_metrics_list = copy.deepcopy(h['modelMetrics']), copy.deepcopy(h['fileMetrics'])
        else:
            m_metrics, f_metrics_list = ratchet_metadata(m, items, mod_machines, edges)

        kernel_globs = [g_pat for g_pat in new_globs if any(k in g_pat for k in ('kernel', 'sprout', 'seam', 'policy'))]
        public_entries = _infer_public_entries(owned_paths)
        module_owned_map[mid] = owned_paths
        public_entry_map[mid] = public_entries

        # 匹配模块已有的原生测试文件作为默认测试套件建议（不覆盖原文件）
        slug_variants = {mid, mid.replace('-', '_'), mid.split('-')[-1]}
        matched_unit_tests = [
            t['path'] for t in existing_tests
            if any(
                f'/{sv}/' in f"/{t['path']}/" or sv in posixpath.basename(t['path'])
                for sv in slug_variants if len(sv) >= 2
            )
            or any(
                posixpath.dirname(op) and t['path'].startswith(posixpath.dirname(op) + '/')
                for op in owned_paths
            )
        ]
        default_ext = '.py' if 'python' in host_stack['languages'] and not ('typescript' in host_stack['languages'] and host_stack['unitRunner']['name'] in ('jest', 'vitest')) else '.spec.ts'
        suggested_unit_file = matched_unit_tests[0] if matched_unit_tests else (
            f"tests/{mid}/test_{mid.replace('-', '_')}_matrix{default_ext}" if default_ext == '.py'
            else f"apps/api/src/modules/{mid}/{mid}.matrix{default_ext}" if 'apps/api' in host_stack['monorepoProjects']
            else f"tests/{mid}/{mid}.matrix{default_ext}"
        )
        unit_cmd = _format_runner_cmd(host_stack['unitRunner']['commandTemplate'], matched_unit_tests or [suggested_unit_file])
        tier1_cmds = [unit_cmd] if unit_cmd else []

        tier2_cmds = []
        for ct in c_targets:
            if not ct.get('required'):
                continue
            bid = ct['boundaryId']
            c_file = (
                f"tests/contracts/test_{mid.replace('-', '_')}_{bid.replace('-', '_')}.py"
                if default_ext == '.py'
                else (
                    f"apps/api/test/contracts/{mid}.{bid}.contract.spec.ts"
                    if 'apps/api' in host_stack['monorepoProjects']
                    else f"tests/contracts/{mid}.{bid}.contract.spec.ts"
                )
            )
            c_cmd = _format_runner_cmd(host_stack['contractRunner']['commandTemplate'], [c_file])
            if c_cmd:
                tier2_cmds.append(dict(boundaryId=bid, peerModuleIds=list(ct['peerModuleIds']), command=c_cmd))

        tier3_cmds = []
        for st in t_targets.get('tier3TargetedSmoke', ()):
            if not st.get('required') or not host_stack['smokeRunner']['commandTemplate']:
                continue
            sm_id = st['stateMachineId']
            s_file = (
                f"tests/e2e/test_{sm_id.replace('-', '_')}_smoke.py"
                if default_ext == '.py'
                else (
                    f"apps/api/test/e2e/{sm_id}.e2e-spec.ts"
                    if 'apps/api' in host_stack['monorepoProjects']
                    else f"tests/e2e/{sm_id}.smoke.spec.ts"
                )
            )
            s_cmd = _format_runner_cmd(host_stack['smokeRunner']['commandTemplate'], [s_file])
            if s_cmd:
                tier3_cmds.append(dict(stateMachineId=sm_id, command=s_cmd))

        static_cmds = [host_stack['linter']['commandTemplate']] if host_stack['linter']['commandTemplate'] else []

        modules_out.append(dict(
            moduleId=mid,
            name=m['name'],
            governanceLevel=level,
            governanceStatus=status,
            approvedDigest=dec.get('approvedDigest') or mg['bindingDigest'],
            mode='active-hardening',
            ownedPaths=owned_paths,
            publicEntryPaths=public_entries,
            pureKernelPaths=[],
            pureKernelGlobs=kernel_globs,
            entangledPaths=entangled_paths,
            allowedNewFileGlobs=new_globs,
            forbiddenImports=banned,
            gates=list(h.get('gates', ())),
            staticCheckCommands=static_cmds,
            testSuites=dict(tier1Unit=tier1_cmds, tier2Contracts=tier2_cmds, tier3Smoke=tier3_cmds),
        ))

        # 填充三层覆盖对账账本初始未绑定靶点 + 导出状态矩阵向量文件
        for sm in mod_machines:
            if sm['id'] not in matrix_files:
                matrix_files[f"matrix-vectors/{sm['id']}.json"] = encode(build_matrix_vectors(sm, host_stack))
            for tr in sm['transitions']:
                if tr.get('entry'):
                    continue
                tid_key = f"tier1:{sm['id']}#{tr['id']}"
                if tid_key in tier1_by_target:
                    if level in ('L2', 'L3'):
                        tier1_by_target[tid_key]['required'] = True
                    continue
                owner_mid = next(
                    (unit_to_module[u['id']] for u in tr.get('codeUnits', ()) if u['id'] in unit_to_module and unit_to_module[u['id']] in requested),
                    mid,
                )
                diag = 'FORBIDDEN' if tr['kind'] == 'forbidden' else tr['diagnosticStatus']
                req_kind = 'negative-assertion' if tr['kind'] == 'forbidden' else ASSERTION_KIND_BY_DIAG[diag]
                tier1_by_target[tid_key] = dict(
                    targetId=tid_key,
                    moduleId=owner_mid,
                    stateMachineId=sm['id'],
                    transitionId=tr['id'],
                    kind=tr['kind'],
                    diagnosticStatus=diag,
                    requiredAssertionKind=req_kind,
                    required=level in ('L2', 'L3'),
                    boundTestFile=None,
                    boundCaseName=None,
                    adoptionMode=None,
                    status='unbound',
                )
        for ct in c_targets:
            tier2_ledger.append(dict(
                targetId=f"tier2:{mid}:{ct['boundaryId']}",
                moduleId=mid,
                boundaryId=ct['boundaryId'],
                peerModuleIds=list(ct['peerModuleIds']),
                diagnosticStatus=ct['diagnosticStatus'],
                aligned=ct['aligned'],
                required=bool(ct['required']),
                boundTestFile=None,
                boundCaseName=None,
                adoptionMode=None,
                status='unbound',
            ))
        for st in t_targets.get('tier3TargetedSmoke', ()):
            has_smoke = bool(host_stack['smokeRunner']['commandTemplate'])
            tier3_ledger.append(dict(
                targetId=f"tier3:{mid}:{st['stateMachineId']}",
                moduleId=mid,
                stateMachineId=st['stateMachineId'],
                required=bool(st['required'] and has_smoke),
                boundTestFile=None,
                boundCaseName=None,
                adoptionMode=None,
                status='unbound' if has_smoke else 'not-applicable-no-runner',
            ))

        # 初始化文件级棘轮计数（若工作区存在源码，後續可由 hardening_gates 精确补全）
        file_metric_map = {}
        for fm in f_metrics_list:
            file_metric_map[fm['path']] = dict(
                baseline=dict(
                    heavyImports=0,
                    privateCrossImports=0,
                    reverseInfraImports=0,
                    branchPoints=0,
                ),
                metrics=list(fm['metrics']),
                rule='no-increase',
            )
        ratchet_modules[mid] = dict(modelMetrics=m_metrics, fileMetrics=file_metric_map)

    # 若工作区存在源码，使用静态扫描实测当前存量特征冻结为初始文件级棘轮基线
    if workspace_root is not None and workspace_root.exists() and anchors['mode'] == 'workspace':
        try:
            from hardening_gates import measure_file_metrics_for_manifest
            temp_manifest = dict(modules=modules_out, protectedZones=protected_zones, hostStack=host_stack)
            measured = measure_file_metrics_for_manifest(temp_manifest, workspace_root)
            for mid, fmap in measured.items():
                if mid in ratchet_modules:
                    for path, counts in fmap.items():
                        if path in ratchet_modules[mid]['fileMetrics']:
                            ratchet_modules[mid]['fileMetrics'][path]['baseline'] = counts
                        else:
                            ratchet_modules[mid]['fileMetrics'][path] = dict(
                                baseline=counts,
                                metrics=['static-baseline'],
                                rule='no-increase',
                            )
        except ImportError:
            pass

    freshness_list = []
    freshness_watch = {}
    for gate in freshness_gates:
        g_copy = copy.deepcopy(gate)
        if workspace_root is not None and workspace_root.exists():
            if not g_copy.get('sourceAggregateDigest'):
                g_copy['sourceAggregateDigest'] = aggregate_tree_digest(workspace_root, g_copy['sourcePaths'])
            target_file = workspace_root / g_copy['targetPath']
            if not g_copy.get('targetDigest') and target_file.is_file():
                g_copy['targetDigest'] = sha256_path(target_file)
        freshness_list.append(g_copy)
        freshness_watch[g_copy['id']] = list(g_copy['sourcePaths']) + [g_copy['targetPath']]

    # 自动吸收旧硬化快照与未硬化暂存（.boundwright/workpacks/guards.json）中归属 active-hardening 模块的防线
    active_mods_map = {m['moduleId']: m for m in modules_out if m.get('mode') == 'active-hardening'}
    absorbed_by_id: dict[str, dict] = {}
    staged_guards = []
    absorbed_staged_ids = set()
    if workspace_root is not None and workspace_root.exists():
        prev_hdir = workspace_root.resolve() / '.boundwright/hardening'
        if (prev_hdir / 'CURRENT.json').is_file():
            try:
                prev_files, _ = load_files(workspace_root.resolve(), prev_hdir, STORE_KIND)
                prev_manifest = json.loads(prev_files['hardening-manifest.json'])
                for pg in prev_manifest.get('coverageLedger', {}).get('regressionGuards', ()):
                    if not isinstance(pg, dict):
                        continue
                    pmid = pg.get('moduleId')
                    pstatus = pg.get('status')
                    if pmid in active_mods_map and pstatus in ('active', 'superseded'):
                        if not validate_regression_guard(pg, mod_by_id=active_mods_map):
                            absorbed_by_id[pg['guardId']] = copy.deepcopy(pg)
            except Exception:
                pass
        staged_guards = load_staged_guards(workspace_root)
        for sg in staged_guards:
            smid = sg.get('moduleId')
            sstatus = sg.get('status')
            if smid in active_mods_map and sstatus in ('active', 'superseded'):
                absorbed_by_id[sg['guardId']] = copy.deepcopy(sg)
                absorbed_staged_ids.add(sg['guardId'])

        existing_test_map = {item['path']: item for item in existing_tests}
        for g_item in absorbed_by_id.values():
            btf = g_item.get('boundTestFile')
            if btf and btf not in existing_test_map:
                disk_btf = workspace_root / btf
                if disk_btf.is_file():
                    existing_test_map[btf] = dict(
                        path=btf,
                        sha256=sha256_path(disk_btf),
                        discoveredFrom='regression-guard',
                        protection='preserve-never-overwrite',
                    )
        existing_tests = [existing_test_map[k] for k in sorted(existing_test_map)]

    absorbed_guards = [absorbed_by_id[k] for k in sorted(absorbed_by_id)]
    guard_watch_map = {
        g['guardId']: sorted(set(g['watchedPaths']))
        for g in absorbed_guards
        if g.get('status') == 'active'
    }

    ir_sha = digest(ir)
    manifest = dict(
        contractVersion=CONTRACT_VERSION,
        manifestId='hardening-' + re.sub(r'[^A-Za-z0-9_-]+', '-', ir['project']['id']),
        generatedAt=now(),
        project=dict(id=ir['project']['id'], name=ir['project']['name']),
        upstream=dict(
            statechartIr=dict(
                irVersion=ir['irVersion'],
                contractVersion=ir['contractVersion'],
                digest=ir_sha,
                model=copy.deepcopy(ir['model']),
            ),
            investigations=[
                dict(id=b['id'], seriesId=b['seriesId'], round=b['round'], digest=b['digest'])
                for b in bundles
            ],
        ),
        hostStack=host_stack,
        sourceAnchors=anchors,
        existingHandwrittenTests=existing_tests,
        protectedZones=protected_zones,
        modules=modules_out,
        coverageLedger=dict(
            tier1UnitMatrix=sorted(tier1_by_target.values(), key=lambda x: x['targetId']),
            tier2BoundaryContracts=sorted(tier2_ledger, key=lambda x: x['targetId']),
            tier3TargetedSmoke=sorted(tier3_ledger, key=lambda x: x['targetId']),
            regressionGuards=absorbed_guards,
        ),
        routingIndex=dict(
            moduleOwnedMap=module_owned_map,
            publicEntryPaths=public_entry_map,
            sharedObjectPaths={},
            freshnessWatchPaths=freshness_watch,
            guardWatchPaths=guard_watch_map,
        ),
        freshnessGates=freshness_list,
        verificationStatus='plan-only',
    )
    ratchet_doc = dict(
        contractVersion=CONTRACT_VERSION,
        irDigest=ir_sha,
        updatedAt=manifest['generatedAt'],
        modules=ratchet_modules,
    )
    receipts_doc = dict(
        contractVersion=CONTRACT_VERSION,
        manifestId=manifest['manifestId'],
        receipts=[],
    )
    files = {
        'hardening-manifest.json': encode(manifest),
        'ratchet-baseline.json': encode(ratchet_doc),
        'run-receipts.json': encode(receipts_doc),
    }
    files.update(matrix_files)
    verify_package_files(files)
    if workspace_root is not None and not allow_missing_sources and absorbed_staged_ids:
        remaining_staged = [g for g in staged_guards if g.get('guardId') not in absorbed_staged_ids]
        save_staged_guards(workspace_root, remaining_staged)
    return files


def validate_manifest(manifest):
    """严格机械校验 hardening-manifest.json（不触发任何宿主子进程执行）。"""
    errors = []
    if not isinstance(manifest, dict):
        return ['manifest: 必须为 JSON 对象']
    missing = REQUIRED_MANIFEST_KEYS - set(manifest)
    extra = set(manifest) - REQUIRED_MANIFEST_KEYS
    if missing:
        errors.append('manifest: 缺少必填字段 ' + ', '.join(sorted(missing)))
    if extra:
        errors.append('manifest: 含未定义字段 ' + ', '.join(sorted(extra)))
    if errors:
        return errors

    if manifest['contractVersion'] != CONTRACT_VERSION:
        errors.append(f"contractVersion: 仅支持 {CONTRACT_VERSION!r}")
    if not isinstance(manifest['manifestId'], str) or not manifest['manifestId'].strip():
        errors.append('manifestId: 必须为非空字符串')
    if not check_stamp(manifest['generatedAt']):
        errors.append('generatedAt: 必须为带时区 ISO 8601 时间戳')
    if manifest['verificationStatus'] not in VERIFICATION_STATUSES:
        errors.append('verificationStatus: 非法状态值')

    up = manifest['upstream']
    ir_meta = up.get('statechartIr', {}) if isinstance(up, dict) else {}
    if ir_meta.get('contractVersion') != '1.0' or not _is_hex64(ir_meta.get('digest')):
        errors.append('upstream.statechartIr: 必须绑定单轨 1.0 statechart-ir 的 64 位 SHA-256 摘要')
    invs = up.get('investigations') if isinstance(up, dict) else None
    if not isinstance(invs, list) or not invs:
        errors.append('upstream.investigations: 必须绑定至少一份模块 1 调查摘要记录')
    else:
        for idx, inv in enumerate(invs):
            if not isinstance(inv, dict) or not _is_hex64(inv.get('digest')) or not inv.get('id'):
                errors.append(f'upstream.investigations[{idx}]: 缺少 id 或有效 64 位摘要')

    hs = manifest['hostStack']
    if not isinstance(hs, dict) or not isinstance(hs.get('languages'), list) or 'unitRunner' not in hs:
        errors.append('hostStack: 缺少宿主语言或 unitRunner 配置')

    sa = manifest['sourceAnchors']
    if not isinstance(sa, dict) or sa.get('mode') not in ('workspace', 'historical') or not isinstance(sa.get('files'), list):
        errors.append('sourceAnchors: 结构无效')
    else:
        for f_entry in sa['files']:
            try:
                relative_path(f_entry.get('path', ''))
            except ModelError as exc:
                errors.append(str(exc))
            if f_entry.get('status') == 'drifted':
                errors.append(f"sourceAnchors: 包含未解决的漂移源码 {f_entry.get('path')}")

    mod_by_id = {}
    if not isinstance(manifest['modules'], list) or not manifest['modules']:
        errors.append('modules: 必须为非空模块数组')
    else:
        seen_mods = set()
        for mod in manifest['modules']:
            mid = mod.get('moduleId')
            if not mid or mid in seen_mods:
                errors.append(f'modules: 模块标识缺失或重复 {mid!r}')
            seen_mods.add(mid)
            if isinstance(mid, str) and mid:
                mod_by_id[mid] = mod
            if mod.get('governanceStatus') not in ('approved', 'deferred'):
                errors.append(f'modules[{mid}]: 禁止包含未获批或摘要失配状态 {mod.get("governanceStatus")!r}')
            if mod.get('governanceLevel') not in ('L0', 'L1', 'L2', 'L3'):
                errors.append(f'modules[{mid}]: 非法治理挡位 {mod.get("governanceLevel")!r}')
            if not _is_hex64(mod.get('approvedDigest')):
                errors.append(f'modules[{mid}]: 缺少 64 位 approvedDigest')
            if mod.get('governanceLevel') == 'L0' and (mod.get('gates') or mod.get('allowedNewFileGlobs')):
                errors.append(f'modules[{mid}]: L0 暂缓模块不得附带强制门禁或新建文件白名单')

    ledger = manifest['coverageLedger']
    if not isinstance(ledger, dict):
        errors.append('coverageLedger: 必须为 JSON 对象')
    else:
        ledger_keys = set(ledger)
        if not REQUIRED_LEDGER_KEYS.issubset(ledger_keys):
            errors.append('coverageLedger: 必须包含完整三层覆盖账本键')
        extra_ledger = ledger_keys - (REQUIRED_LEDGER_KEYS | OPTIONAL_LEDGER_KEYS)
        if extra_ledger:
            errors.append('coverageLedger: 含未定义账本键 ' + ', '.join(sorted(extra_ledger)))
        for grp in sorted(REQUIRED_LEDGER_KEYS):
            items = ledger.get(grp)
            if grp not in ledger:
                continue
            if not isinstance(items, list):
                errors.append(f'coverageLedger.{grp}: 必须为数组')
                continue
            for idx, entry in enumerate(items):
                if not isinstance(entry, dict):
                    errors.append(f'coverageLedger.{grp}[{idx}]: 必须为 JSON 对象')
                    continue
                if 'subcaseToken' in entry and entry['subcaseToken'] is not None:
                    tok = entry['subcaseToken']
                    if not isinstance(tok, str) or not tok.strip():
                        errors.append(f'coverageLedger.{grp}[{idx}].subcaseToken: 提供时必须为非空字符串')
        if 'regressionGuards' in ledger:
            rguards = ledger['regressionGuards']
            if not isinstance(rguards, list):
                errors.append('coverageLedger.regressionGuards: 必须为数组')
            else:
                seen_guards = set()
                for idx, g in enumerate(rguards):
                    errors.extend(validate_regression_guard(
                        g,
                        label=f'coverageLedger.regressionGuards[{idx}]',
                        mod_by_id=mod_by_id if mod_by_id else None,
                    ))
                    gid = g.get('guardId') if isinstance(g, dict) else None
                    if gid:
                        if gid in seen_guards:
                            errors.append(f'coverageLedger.regressionGuards[{idx}]: 重复的防线标识 {gid!r}')
                        seen_guards.add(gid)

    for fg in manifest['freshnessGates']:
        if not isinstance(fg, dict) or not fg.get('id') or not fg.get('sourcePaths') or not fg.get('targetPath'):
            errors.append('freshnessGates: 门禁项缺少 id / sourcePaths / targetPath')
        elif not _is_hex64(fg.get('sourceAggregateDigest')) or not _is_hex64(fg.get('targetDigest')):
            errors.append(f"freshnessGates[{fg.get('id')}]: 缺少 64 位源码聚合摘要或目标产物摘要")
    return errors


def validate_ratchet_baseline(doc):
    errors = []
    if not isinstance(doc, dict) or doc.get('contractVersion') != CONTRACT_VERSION:
        return ['ratchet-baseline: 契约版本无效']
    if not _is_hex64(doc.get('irDigest')) or not isinstance(doc.get('modules'), dict):
        errors.append('ratchet-baseline: 缺少 irDigest 或 modules 映射')
        return errors
    for mid, entry in doc['modules'].items():
        mm = entry.get('modelMetrics') if isinstance(entry, dict) else None
        fm = entry.get('fileMetrics') if isinstance(entry, dict) else None
        if not isinstance(mm, dict) or not isinstance(fm, dict):
            errors.append(f'ratchet-baseline[{mid}]: 必须同时包含 modelMetrics 与 fileMetrics')
            continue
        for key, item in mm.items():
            if not isinstance(item, dict) or item.get('rule') != 'no-increase' or type(item.get('baseline')) is not int or item['baseline'] < 0:
                errors.append(f'ratchet-baseline[{mid}].modelMetrics.{key}: 基线结构无效')
        for path, fitem in fm.items():
            try:
                relative_path(path)
            except ModelError as exc:
                errors.append(str(exc))
            if not isinstance(fitem, dict) or fitem.get('rule') != 'no-increase' or not isinstance(fitem.get('baseline'), dict):
                errors.append(f'ratchet-baseline[{mid}].fileMetrics[{path}]: 基线结构无效')
    return errors


def validate_run_receipts(doc):
    errors = []
    if not isinstance(doc, dict) or doc.get('contractVersion') != CONTRACT_VERSION or not isinstance(doc.get('receipts'), list):
        return ['run-receipts: 结构无效']
    for idx, rec in enumerate(doc['receipts']):
        if not isinstance(rec, dict):
            errors.append(f'run-receipts[{idx}]: 应为对象')
            continue
        for k in ('receiptId', 'command', 'tier', 'exitCode', 'workspaceDigest', 'executedAt'):
            if k not in rec:
                errors.append(f'run-receipts[{idx}]: 缺少字段 {k}')
        if 'workspaceDigest' in rec and not _is_hex64(rec['workspaceDigest']):
            errors.append(f'run-receipts[{idx}]: workspaceDigest 必须为 64 位十六进制摘要')
    return errors


def validate_package_files(files):
    errors = []
    try:
        for name in files:
            relative_path(name)
        for req in ('hardening-manifest.json', 'ratchet-baseline.json', 'run-receipts.json'):
            if req not in files:
                errors.append(f'缺少核心硬化快照文件: {req}')
        if errors:
            return errors
        manifest = json.loads(files['hardening-manifest.json'])
        ratchet = json.loads(files['ratchet-baseline.json'])
        receipts = json.loads(files['run-receipts.json'])
        errors += validate_manifest(manifest)
        errors += validate_ratchet_baseline(ratchet)
        errors += validate_run_receipts(receipts)
        for name, raw in files.items():
            if name.startswith('matrix-vectors/'):
                vec = json.loads(raw)
                if vec.get('contractVersion') != CONTRACT_VERSION or 'stateMachineId' not in vec or 'transitions' not in vec:
                    errors.append(f'{name}: 矩阵向量文件结构无效')
            elif name not in ('hardening-manifest.json', 'ratchet-baseline.json', 'run-receipts.json'):
                errors.append(f'{name}: 未声明的快照内附加文件')
    except (ModelError, ValueError, KeyError, TypeError, UnicodeError) as exc:
        errors.append('硬化快照校验错误: ' + str(exc))
    return errors


def verify_package_files(files):
    errors = validate_package_files(files)
    if errors:
        raise HardeningError('\n'.join(errors))


def save_hardening(root, directory, files, expected_revision=0, *, check_workspace=True, before_publish=None):
    """在核验源码未漂移后，将硬化文件集原子提交至 .boundwright/hardening/。"""
    verify_package_files(files)
    root_path = Path(root).resolve()
    manifest = json.loads(files['hardening-manifest.json'])
    if check_workspace:
        verify_source_anchors_current(manifest, root_path)
    identity = manifest['manifestId']
    return commit(
        root_path,
        directory,
        STORE_KIND,
        identity,
        expected_revision,
        lambda version, previous: files,
        verify_package_files,
        before_publish,
    )


def load_hardening(root, directory):
    """从 .boundwright/hardening/ 原子指针加载当前快照并核验全部文件 SHA-256 摘要。"""
    files, commit_manifest = load_files(Path(root).resolve(), directory, STORE_KIND)
    verify_package_files(files)
    return files, commit_manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p_val = sub.add_parser('validate', help='校验单个 hardening-manifest.json 或硬化快照目录')
    p_val.add_argument('target')
    args = parser.parse_args()

    target = Path(args.target)
    if target.is_file():
        errs = validate_manifest(json.loads(target.read_text(encoding='utf-8')))
    elif target.is_dir():
        if (target / 'CURRENT.json').is_file():
            try:
                files, _ = load_hardening(target.parent, target)
                errs = validate_package_files(files)
            except ModelError as exc:
                errs = [str(exc)]
        else:
            files = {
                p.relative_to(target).as_posix(): p.read_bytes()
                for p in target.rglob('*')
                if p.is_file() and p.name != 'commit.json'
            }
            errs = validate_package_files(files)
    else:
        errs = [f'路径不存在: {target}']
    print(json.dumps(dict(valid=not errs, errors=errs), ensure_ascii=False, indent=2))
    raise SystemExit(bool(errs))


if __name__ == '__main__':
    main()
