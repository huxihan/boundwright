"""模块 5 三层原生测试覆盖双向对账器（coverage_ledger）。

导出平台无关的 matrix-vectors/<machine-id>.json 与跨模块契约靶点清单，
并对目标仓真实原生测试文件执行双向绑定与四态断言语义核验：
- Tier 1 模块内状态与守卫单测：VERIFIED/FORBIDDEN 强断言、DRIFT 偏差回归锚点、PLAN/GAP 强制原生 todo/skip（拦截空 pass 与假通过）；
- Tier 2 跨模块边界契约测试：核验与邻接模块（尤其 L0 暂缓模块）交接契约测试绑定；
- Tier 3 高风险协调协议定向集成/E2E 冒烟测试：核验最小关键路径冒烟绑定。
"""
import ast
import copy
import re
import sys
from pathlib import Path, PurePosixPath

SCRIPTS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SCRIPTS_ROOT / 'understanding-model/scripts'))
from understanding_model_api import encode, relative_path  # noqa: E402
from hardening_store import HardeningError, build_matrix_vectors  # noqa: E402
from hardening_gates import JS_TS_EXTS, strip_comments_and_strings  # noqa: E402


def export_targets_and_vectors(ir, host_stack):
    """从获批 statechart-ir 与宿主技术栈导出状态矩阵向量映射与契约测试靶点清单。"""
    vectors = {}
    contract_summary = []
    gov_by_mod = {g['moduleId']: g for g in ir['governance']['modules']}
    for sm in ir['stateMachines']:
        if any(gov_by_mod.get(mid, {}).get('decision', {}).get('status') == 'approved' for mid in sm['moduleIds']):
            vectors[f"matrix-vectors/{sm['id']}.json"] = encode(build_matrix_vectors(sm, host_stack))
    for g in ir['governance']['modules']:
        if g['decision']['status'] != 'approved':
            continue
        handoff = g.get('handoff') or {}
        for ct in handoff.get('contractTargets', ()):
            contract_summary.append(dict(moduleId=g['moduleId'], **copy.deepcopy(ct)))
    return dict(matrixVectorFiles=vectors, contractTargets=contract_summary)


def bind_test_case(manifest, *, target_id: str, test_file: str, case_name: str,
                   adoption_mode: str = 'native-new', command: str | None = None):
    """将原生测试文件与用例名绑定至三层覆盖账本靶点，并同步注册模块对应的最小回归命令。"""
    relative_path(test_file)
    if not isinstance(case_name, str) or not case_name.strip():
        raise HardeningError('boundCaseName 必须为非空测试用例标识')

    matched_entry = None
    matched_group = None
    for group in ('tier1UnitMatrix', 'tier2BoundaryContracts', 'tier3TargetedSmoke'):
        for entry in manifest['coverageLedger'][group]:
            if entry['targetId'] == target_id:
                entry['boundTestFile'] = test_file
                entry['boundCaseName'] = case_name.strip()
                entry['adoptionMode'] = adoption_mode
                entry['status'] = 'bound'
                matched_entry = entry
                matched_group = group
                break
        if matched_entry is not None:
            break
    if matched_entry is None:
        raise HardeningError(f'覆盖账本中未找到靶点: {target_id}')

    mod = next((m for m in manifest['modules'] if m['moduleId'] == matched_entry['moduleId']), None)
    if mod is not None and mod.get('mode') == 'active-hardening':
        hs = manifest['hostStack']
        if matched_group == 'tier1UnitMatrix':
            tpl = hs['unitRunner'].get('commandTemplate')
            cmd = command or (tpl.replace('{files}', test_file).replace('{pkgs}', test_file) if tpl else None)
            if cmd and cmd not in mod['testSuites']['tier1Unit']:
                mod['testSuites']['tier1Unit'].append(cmd)
        elif matched_group == 'tier2BoundaryContracts':
            tpl = hs['contractRunner'].get('commandTemplate')
            cmd = command or (tpl.replace('{files}', test_file).replace('{pkgs}', test_file) if tpl else None)
            bid = matched_entry['boundaryId']
            if cmd and not any(c['boundaryId'] == bid and c['command'] == cmd for c in mod['testSuites']['tier2Contracts']):
                mod['testSuites']['tier2Contracts'].append(dict(
                    boundaryId=bid,
                    peerModuleIds=list(matched_entry['peerModuleIds']),
                    command=cmd,
                ))
        elif matched_group == 'tier3TargetedSmoke':
            tpl = hs['smokeRunner'].get('commandTemplate')
            cmd = command or (tpl.replace('{files}', test_file).replace('{pkgs}', test_file) if tpl else None)
            sm_id = matched_entry['stateMachineId']
            if cmd and not any(s.get('stateMachineId') == sm_id and s['command'] == cmd for s in mod['testSuites']['tier3Smoke']):
                mod['testSuites']['tier3Smoke'].append(dict(stateMachineId=sm_id, command=cmd))
    return manifest


def _is_python_skip_decorator(dec: ast.AST) -> bool:
    raw = ast.unparse(dec) if hasattr(ast, 'unparse') else ''
    return any(tok in raw for tok in ('unittest.skip', 'skip(', 'skipIf(', 'skipUnless(', 'mark.skip', 'mark.xfail'))


def _inspect_python_case(source: str, case_name: str, rel_path: str):
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError as exc:
        return dict(found=False, error=f'Python 测试文件语法错误: {exc}')

    cls_target, fn_target = (case_name.split('.', 1) if '.' in case_name else (None, case_name))
    target_node = None
    class_skipped = False

    if cls_target:
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == cls_target:
                class_skipped = any(_is_python_skip_decorator(d) for d in node.decorator_list)
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == fn_target:
                        target_node = item
                        break
    else:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == fn_target:
                target_node = node
                break

    if target_node is None:
        return dict(found=False)

    fn_skipped = class_skipped or any(_is_python_skip_decorator(d) for d in target_node.decorator_list)
    body_stmts = [
        stmt for stmt in target_node.body
        if not (isinstance(stmt, ast.Expr) and isinstance(getattr(stmt, 'value', None), ast.Constant) and isinstance(stmt.value.value, str))
    ]
    calls_skip = False
    real_assertions = 0
    vacuous_assertions = 0

    for sub in ast.walk(target_node):
        if isinstance(sub, ast.Call):
            fn_txt = ast.unparse(sub.func) if hasattr(ast, 'unparse') else ''
            if fn_txt.endswith(('skipTest', 'pytest.skip', 'unittest.skip')):
                calls_skip = True
            elif 'assert' in fn_txt or fn_txt.endswith(('fail', 'assertRaises', 'assertRaisesRegex')):
                if fn_txt.endswith('assertTrue') and len(sub.args) == 1 and isinstance(sub.args[0], ast.Constant) and sub.args[0].value is True:
                    vacuous_assertions += 1
                elif fn_txt.endswith('assertFalse') and len(sub.args) == 1 and isinstance(sub.args[0], ast.Constant) and sub.args[0].value is False:
                    vacuous_assertions += 1
                else:
                    real_assertions += 1
        elif isinstance(sub, ast.Assert):
            if isinstance(sub.test, ast.Constant) and bool(sub.test.value) is True:
                vacuous_assertions += 1
            else:
                real_assertions += 1

    is_skipped = fn_skipped or calls_skip
    is_empty = not body_stmts or all(isinstance(s, ast.Pass) for s in body_stmts)
    is_vacuous = (not is_skipped) and (is_empty or (real_assertions == 0 and vacuous_assertions > 0) or real_assertions == 0)
    return dict(found=True, isSkippedOrTodo=is_skipped, hasRealAssertion=real_assertions > 0, isVacuous=is_vacuous)


def _extract_balanced_brace_body(text: str, start_idx: int) -> str:
    brace_pos = text.find('{', start_idx)
    if brace_pos == -1:
        return text[start_idx:start_idx + 300]
    depth = 0
    for idx in range(brace_pos, len(text)):
        if text[idx] == '{':
            depth += 1
        elif text[idx] == '}':
            depth -= 1
            if depth == 0:
                return text[brace_pos:idx + 1]
    return text[brace_pos:]


def _inspect_js_ts_case(source: str, case_name: str):
    cleaned = strip_comments_and_strings(source, keep_strings=True)
    esc_name = re.escape(case_name)

    todo_pat = re.compile(rf'\b(?:it|test)\.(?:todo|skip)\s*\(\s*["\'`]{esc_name}["\'`]')
    x_pat = re.compile(rf'\b(?:xit|xtest)\s*\(\s*["\'`]{esc_name}["\'`]')
    if todo_pat.search(cleaned) or x_pat.search(cleaned):
        return dict(found=True, isSkippedOrTodo=True, hasRealAssertion=False, isVacuous=False)

    active_pat = re.compile(rf'\b(?:it|test)\s*\(\s*["\'`]{esc_name}["\'`]')
    m = active_pat.search(cleaned)
    if m:
        body = _extract_balanced_brace_body(cleaned, m.end())
        vacuous_only = bool(re.search(r'expect\s*\(\s*true\s*\)\.toBe\s*\(\s*true\s*\)', body))
        real_asserts = len(re.findall(r'\b(?:expect|assert)\b|\.rejects\.|\.toThrow', body))
        if vacuous_only and real_asserts <= 1:
            return dict(found=True, isSkippedOrTodo=False, hasRealAssertion=False, isVacuous=True)
        return dict(
            found=True,
            isSkippedOrTodo=False,
            hasRealAssertion=real_asserts > 0,
            isVacuous=real_asserts == 0,
        )

    # 支持独立 Node/Playwright 脚本函数（如 checkPage / main 等显式断言函数）
    fn_pat = re.compile(rf'\b(?:async\s+)?function\s+{esc_name}\b|\bconst\s+{esc_name}\s*=')
    fm = fn_pat.search(cleaned)
    if fm:
        body = _extract_balanced_brace_body(cleaned, fm.end())
        has_check = bool(re.search(r'\b(?:expect|assert|throw\s+new\s+Error|process\.exit\s*\(\s*1)\b', body))
        return dict(found=True, isSkippedOrTodo=False, hasRealAssertion=has_check, isVacuous=not has_check)

    return dict(found=False)


def inspect_test_case(workspace_root: Path, rel_path: str, case_name: str):
    disk = workspace_root / rel_path
    if not disk.is_file():
        return dict(exists=False, found=False)
    source = disk.read_text(encoding='utf-8', errors='replace')
    suffix = PurePosixPath(rel_path).suffix.lower()
    if suffix == '.py':
        res = _inspect_python_case(source, case_name, rel_path)
        return dict(exists=True, **res)
    if suffix in JS_TS_EXTS:
        res = _inspect_js_ts_case(source, case_name)
        return dict(exists=True, **res)

    cleaned = strip_comments_and_strings(source, keep_strings=True)
    found = case_name in cleaned
    is_skip = bool(re.search(r'\bt\.Skip\b|@Disabled\b|@Ignore\b|#\[ignore\]', cleaned))
    has_assert = bool(re.search(r'\b(?:assert|Assert|require\.|t\.Fatal|t\.Error)\b', cleaned))
    return dict(exists=True, found=found, isSkippedOrTodo=is_skip, hasRealAssertion=has_assert, isVacuous=not has_assert and not is_skip)


def reconcile_coverage(manifest, workspace_root: Path):
    """对账核验三层原生测试账本：拦截漏绑靶点、缺失文件/用例、空断言桩，以及将 PLAN/GAP 伪造为绿灯通过的行为。"""
    root = Path(workspace_root).resolve()
    ledger = manifest['coverageLedger']
    issues = []

    def _check_entry(entry, tier_label, *, check_four_state=False):
        if not entry.get('required'):
            return False
        tid = entry['targetId']
        tfile = entry.get('boundTestFile')
        cname = entry.get('boundCaseName')
        if not tfile or not cname:
            issues.append(dict(
                tier=tier_label,
                kind='missing-test-binding',
                targetId=tid,
                moduleId=entry['moduleId'],
                reason=f'{tier_label} 必测靶点 {tid} 尚未在账本中绑定宿主原生测试文件与用例名',
            ))
            return True

        inspected = inspect_test_case(root, tfile, cname)
        if not inspected.get('exists'):
            issues.append(dict(
                tier=tier_label,
                kind='missing-test-file',
                targetId=tid,
                moduleId=entry['moduleId'],
                testFile=tfile,
                reason=f'{tid} 绑定的测试文件不存在: {tfile}',
            ))
            return True
        if inspected.get('error'):
            issues.append(dict(
                tier=tier_label,
                kind='invalid-test-file',
                targetId=tid,
                moduleId=entry['moduleId'],
                testFile=tfile,
                reason=inspected['error'],
            ))
            return True
        if not inspected.get('found'):
            issues.append(dict(
                tier=tier_label,
                kind='missing-test-case',
                targetId=tid,
                moduleId=entry['moduleId'],
                testFile=tfile,
                caseName=cname,
                reason=f'测试文件 {tfile} 中未找到已登记用例 {cname!r}',
            ))
            return True

        if check_four_state:
            req_kind = entry['requiredAssertionKind']
            diag = entry['diagnosticStatus']
            if req_kind == 'native-todo-or-skip':
                if not inspected.get('isSkippedOrTodo'):
                    issues.append(dict(
                        tier=tier_label,
                        kind='fake-pass-for-plan-or-gap',
                        targetId=tid,
                        moduleId=entry['moduleId'],
                        diagnosticStatus=diag,
                        testFile=tfile,
                        caseName=cname,
                        reason=(
                            f'{tid} 状态为 {diag}（未实现或未知分支），必须使用宿主原生 todo/skip 标记，'
                            f'严禁在 {tfile}::{cname} 中伪造普通通过用例'
                        ),
                    ))
                    return True
                return False

        # 对 VERIFIED / FORBIDDEN / DRIFT 以及 Tier 2 / Tier 3 必测项：禁止 skip 且必须含真实断言
        if inspected.get('isSkippedOrTodo'):
            issues.append(dict(
                tier=tier_label,
                kind='unexpected-skip-on-active-contract',
                targetId=tid,
                moduleId=entry['moduleId'],
                testFile=tfile,
                caseName=cname,
                reason=f'必测契约靶点 {tid} 在 {tfile}::{cname} 中被标为 skip/todo，未形成有效回归保护',
            ))
            return True
        if inspected.get('isVacuous') or not inspected.get('hasRealAssertion'):
            issues.append(dict(
                tier=tier_label,
                kind='vacuous-assertion-stub',
                targetId=tid,
                moduleId=entry['moduleId'],
                testFile=tfile,
                caseName=cname,
                reason=f'{tid} 绑定的用例 {tfile}::{cname} 为空函数体或永真空断言（如 pass / assert True）',
            ))
            return True
        return False

    t1_req = [e for e in ledger['tier1UnitMatrix'] if e.get('required')]
    t2_req = [e for e in ledger['tier2BoundaryContracts'] if e.get('required')]
    t3_req = [e for e in ledger['tier3TargetedSmoke'] if e.get('required')]

    t1_bad = sum(1 for e in t1_req if _check_entry(e, 'tier1', check_four_state=True))
    t2_bad = sum(1 for e in t2_req if _check_entry(e, 'tier2', check_four_state=False))
    t3_bad = sum(1 for e in t3_req if _check_entry(e, 'tier3', check_four_state=False))

    return dict(
        passed=not issues,
        summary=dict(
            tier1Required=len(t1_req),
            tier1VerifiedBindings=len(t1_req) - t1_bad,
            tier2Required=len(t2_req),
            tier2VerifiedBindings=len(t2_req) - t2_bad,
            tier3Required=len(t3_req),
            tier3VerifiedBindings=len(t3_req) - t3_bad,
        ),
        issues=issues,
    )
