"""模块 5 三层原生测试覆盖与代码级回归防线双向对账器（coverage_ledger）。

导出平台无关的 matrix-vectors/<machine-id>.json 与跨模块契约靶点清单，
并对目标仓真实原生测试文件执行双向绑定与四态断言语义核验：
- Tier 1 模块内状态与守卫单测：VERIFIED/FORBIDDEN 强断言、DRIFT 偏差回归锚点、PLAN/GAP 强制原生 todo/skip（拦截空 pass、字面量假通过与仅非空弱断言桩）；
- 代码级回归防线（regressionGuards）：核验受保护源文件路径（watchedPaths）真实存在且受模块管控，绑定有效强断言单测；
- 多靶点共绑核验：拦截未声明差异化 subcaseToken 而将多个必测靶点静默混绑至同一宽泛测试函数的行为；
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
from hardening_store import HardeningError, build_matrix_vectors, is_module_controlled_path  # noqa: E402
from hardening_gates import JS_TS_EXTS, strip_comments_and_strings  # noqa: E402

COMPILED_TEST_EXTS = ('.go', '.java', '.kt', '.rs')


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
                   adoption_mode: str = 'native-new', command: str | None = None,
                   subcase_token: str | None = None):
    """将原生测试文件与用例名绑定至三层覆盖账本靶点，并同步注册模块对应的最小回归命令。"""
    relative_path(test_file)
    if not isinstance(case_name, str) or not case_name.strip():
        raise HardeningError('boundCaseName 必须为非空测试用例标识')
    if subcase_token is not None and (not isinstance(subcase_token, str) or not subcase_token.strip()):
        raise HardeningError('subcaseToken 提供时必须为非空字符串')

    matched_entry = None
    matched_group = None
    for group in ('tier1UnitMatrix', 'tier2BoundaryContracts', 'tier3TargetedSmoke'):
        for entry in manifest['coverageLedger'][group]:
            if entry['targetId'] == target_id:
                entry['boundTestFile'] = test_file
                entry['boundCaseName'] = case_name.strip()
                if subcase_token is not None:
                    entry['subcaseToken'] = subcase_token.strip()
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


def _is_none_constant(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value is None


def _is_python_weak_expr(expr: ast.AST) -> bool:
    """判定 Python 表达式是否仅为存在性/非空或裸变量真值判断（不含具体业务值、键、谓词调用或关系比较）。"""
    if isinstance(expr, (ast.Name, ast.Attribute)):
        return True
    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == 'bool' and len(expr.args) == 1:
        return _is_python_weak_expr(expr.args[0])
    if isinstance(expr, ast.Compare) and len(expr.ops) == 1 and len(expr.comparators) == 1:
        op = expr.ops[0]
        rhs = expr.comparators[0]
        if isinstance(op, (ast.IsNot, ast.NotEq)) and (_is_none_constant(expr.left) or _is_none_constant(rhs)):
            return True
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
        inner = expr.operand
        if isinstance(inner, ast.Compare) and len(inner.ops) == 1 and len(inner.comparators) == 1:
            if isinstance(inner.ops[0], (ast.Is, ast.Eq)) and (
                _is_none_constant(inner.left) or _is_none_constant(inner.comparators[0])
            ):
                return True
    return False


def _strip_python_line_comments(text: str) -> str:
    out_lines = []
    for line in text.splitlines():
        in_quote = ''
        escaped = False
        cut = len(line)
        i = 0
        while i < len(line):
            ch = line[i]
            if escaped:
                escaped = False
                i += 1
                continue
            if ch == '\\' and in_quote:
                escaped = True
                i += 1
                continue
            if not in_quote and line[i:i + 3] in ('"""', "'''"):
                in_quote = line[i:i + 3]
                i += 3
                continue
            if in_quote in ('"""', "'''") and line[i:i + 3] == in_quote:
                in_quote = ''
                i += 3
                continue
            if ch in ('"', "'"):
                if not in_quote:
                    in_quote = ch
                elif in_quote == ch:
                    in_quote = ''
                i += 1
                continue
            if ch == '#' and not in_quote:
                cut = i
                break
            i += 1
        out_lines.append(line[:cut])
    return '\n'.join(out_lines)


def _inspect_python_case(source: str, case_name: str, rel_path: str, subcase_token: str | None = None):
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
    strong_assertions = 0
    weak_assertions = 0
    vacuous_assertions = 0

    for sub in ast.walk(target_node):
        if isinstance(sub, ast.Call):
            fn_txt = ast.unparse(sub.func) if hasattr(ast, 'unparse') else ''
            if fn_txt.endswith(('skipTest', 'pytest.skip', 'unittest.skip')):
                calls_skip = True
            elif fn_txt.endswith('pytest.raises') or fn_txt == 'raises':
                strong_assertions += 1
            elif 'assert' in fn_txt or fn_txt.endswith(('fail', 'assertRaises', 'assertRaisesRegex')):
                if fn_txt.endswith('assertTrue') and len(sub.args) >= 1 and isinstance(sub.args[0], ast.Constant) and sub.args[0].value is True:
                    vacuous_assertions += 1
                elif fn_txt.endswith('assertFalse') and len(sub.args) >= 1 and isinstance(sub.args[0], ast.Constant) and sub.args[0].value is False:
                    vacuous_assertions += 1
                elif fn_txt.endswith('assertIsNotNone'):
                    weak_assertions += 1
                elif fn_txt.endswith('assertNotEqual') and len(sub.args) >= 2 and (_is_none_constant(sub.args[0]) or _is_none_constant(sub.args[1])):
                    weak_assertions += 1
                elif fn_txt.endswith('assertTrue') and len(sub.args) >= 1 and _is_python_weak_expr(sub.args[0]):
                    weak_assertions += 1
                elif fn_txt.endswith('assertFalse') and len(sub.args) >= 1 and isinstance(sub.args[0], ast.Compare) and len(sub.args[0].ops) == 1 and isinstance(sub.args[0].ops[0], (ast.Is, ast.Eq)) and (_is_none_constant(sub.args[0].left) or _is_none_constant(sub.args[0].comparators[0])):
                    weak_assertions += 1
                else:
                    strong_assertions += 1
        elif isinstance(sub, ast.Assert):
            if isinstance(sub.test, ast.Constant) and bool(sub.test.value) is True:
                vacuous_assertions += 1
            elif _is_python_weak_expr(sub.test):
                weak_assertions += 1
            else:
                strong_assertions += 1

    has_token = True
    if subcase_token:
        lines = source.splitlines()
        start_ln = body_stmts[0].lineno if body_stmts else target_node.lineno
        end_ln = getattr(target_node, 'end_lineno', len(lines)) or len(lines)
        raw_body = '\n'.join(lines[max(0, start_ln - 1):end_ln])
        cleaned_body = _strip_python_line_comments(raw_body)
        has_token = subcase_token in cleaned_body

    is_skipped = fn_skipped or calls_skip
    is_empty = not body_stmts or all(isinstance(s, ast.Pass) for s in body_stmts)
    is_weak_only = (not is_skipped) and (not is_empty) and strong_assertions == 0 and weak_assertions > 0
    is_vacuous = (not is_skipped) and (not is_weak_only) and (
        is_empty or (strong_assertions == 0 and vacuous_assertions > 0) or strong_assertions == 0
    )
    return dict(
        found=True,
        isSkippedOrTodo=is_skipped,
        hasRealAssertion=strong_assertions > 0,
        isVacuous=is_vacuous,
        isWeakOnly=is_weak_only,
        hasSubcaseToken=has_token,
    )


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


def _classify_js_ts_body(body: str, subcase_token: str | None = None, *, allow_script_guards: bool = False):
    vacuous_count = len(re.findall(
        r'expect\s*\(\s*(?:true|false)\s*\)\.toBe\s*\(\s*(?:true|false)\s*\)|\bassert(?:\.ok)?\s*\(\s*true\s*\)',
        body,
    ))
    weak_pat = (
        r'\.toBeDefined\s*\(|\.not\.toBeUndefined\s*\(|\.not\.toBeNull\s*\(|\.toBeTruthy\s*\('
        r'|\.not\.toBe\s*\(\s*(?:null|undefined)\s*\)|\bassert\.(?:isNotNull|exists)\s*\('
    )
    weak_count = len(re.findall(weak_pat, body))
    body_without_vacuous_and_weak = re.sub(
        r'expect\s*\(\s*(?:true|false)\s*\)\.toBe\s*\(\s*(?:true|false)\s*\)'
        r'|\bassert(?:\.ok)?\s*\(\s*true\s*\)|' + weak_pat,
        '',
        body,
    )
    strong_pat = (
        r'\.(?:toBe|toEqual|toStrictEqual|toMatchObject|toMatch|toContain|toContainEqual'
        r'|toHaveLength|toHaveProperty|toHaveBeenCalled\w*|toBeGreaterThan\w*|toBeLessThan\w*'
        r'|toBeCloseTo|toBeInstanceOf|toBeNull|toBeUndefined|toBeFalsy|toThrow\w*)\s*\('
        r'|\.(?:rejects|resolves)\.'
        r'|\bassert\.(?:equal|strictEqual|deepEqual|deepStrictEqual|notEqual|notStrictEqual|throws|rejects|match)\s*\('
    )
    strong_count = len(re.findall(strong_pat, body_without_vacuous_and_weak))
    if allow_script_guards and strong_count == 0:
        if re.search(r'\b(?:throw\s+new\s+Error|process\.exit\s*\(\s*1)\b', body):
            strong_count += 1
        elif re.search(r'\bassert(?:\.ok)?\s*\([^)]*(?:===|!==|==|!=|>=|<=|>|<|\.includes\s*\()', body):
            strong_count += 1
        elif re.search(r'\bassert(?:\.ok)?\s*\(\s*[A-Za-z_$][A-Za-z0-9_$.]*\s*\)', body):
            weak_count += 1

    has_token = (subcase_token in body) if subcase_token else True
    is_weak_only = strong_count == 0 and weak_count > 0
    is_vacuous = (not is_weak_only) and strong_count == 0
    return dict(
        found=True,
        isSkippedOrTodo=False,
        hasRealAssertion=strong_count > 0,
        isVacuous=is_vacuous,
        isWeakOnly=is_weak_only,
        hasSubcaseToken=has_token,
        _vacuousCount=vacuous_count,
    )


def _inspect_js_ts_case(source: str, case_name: str, subcase_token: str | None = None):
    cleaned = strip_comments_and_strings(source, keep_strings=True)
    esc_name = re.escape(case_name)

    todo_pat = re.compile(rf'\b(?:it|test)\.(?:todo|skip)\s*\(\s*["\'`]{esc_name}["\'`]')
    x_pat = re.compile(rf'\b(?:xit|xtest)\s*\(\s*["\'`]{esc_name}["\'`]')
    if todo_pat.search(cleaned) or x_pat.search(cleaned):
        return dict(
            found=True,
            isSkippedOrTodo=True,
            hasRealAssertion=False,
            isVacuous=False,
            isWeakOnly=False,
            hasSubcaseToken=True,
        )

    active_pat = re.compile(rf'\b(?:it|test)\s*\(\s*["\'`]{esc_name}["\'`]')
    m = active_pat.search(cleaned)
    if m:
        body = _extract_balanced_brace_body(cleaned, m.end())
        res = _classify_js_ts_body(body, subcase_token, allow_script_guards=False)
        res.pop('_vacuousCount', None)
        return res

    # 支持独立 Node/Playwright 脚本函数（如 checkPage / main 等显式断言函数）
    fn_pat = re.compile(rf'\b(?:async\s+)?function\s+{esc_name}\b|\bconst\s+{esc_name}\s*=')
    fm = fn_pat.search(cleaned)
    if fm:
        body = _extract_balanced_brace_body(cleaned, fm.end())
        res = _classify_js_ts_body(body, subcase_token, allow_script_guards=True)
        res.pop('_vacuousCount', None)
        return res

    return dict(found=False)


def _header_prefix_before_fn(cleaned: str, match_start: int) -> str:
    floor = max(0, match_start - 240)
    prev_brace = cleaned.rfind('}', floor, match_start)
    prev_semi = cleaned.rfind(';', floor, match_start)
    cut = max(floor, prev_brace + 1, prev_semi + 1)
    return cleaned[cut:match_start]


def _inspect_compiled_case(source: str, case_name: str, suffix: str, subcase_token: str | None = None):
    cleaned = strip_comments_and_strings(source, keep_strings=True)
    fn_only = case_name.split('::')[-1].split('.')[-1].strip()
    esc_fn = re.escape(fn_only)

    if suffix == '.go':
        sig_pat = re.compile(rf'\bfunc\s+(?:\([^)]*\)\s*)?{esc_fn}\s*\(')
        m = sig_pat.search(cleaned)
        if not m:
            return dict(found=False)
        body = _extract_balanced_brace_body(cleaned, m.end())
        is_skip = bool(re.search(r'\b\w+\.(?:Skip|SkipNow|Skipf)\s*\(', body))
        if is_skip:
            return dict(found=True, isSkippedOrTodo=True, hasRealAssertion=False, isVacuous=False, isWeakOnly=False, hasSubcaseToken=True)
        vacuous = len(re.findall(r'\b(?:assert|require)\.True\s*\([^,]+,\s*true\s*\)', body))
        weak_assertify = len(re.findall(r'\b(?:assert|require)\.(?:NotNil|NotNilf)\s*\(', body))
        weak_if_nil = len(re.findall(
            r'\bif\s+(?!err\b|error\b)[A-Za-z_][A-Za-z0-9_.]*\s*==\s*nil\s*\{\s*\w+\.(?:Fatal|Fatalf|Error|Errorf|Fail|FailNow)\b',
            body,
        ))
        weak_count = weak_assertify + weak_if_nil

        stripped_for_strong = re.sub(
            r'\b(?:assert|require)\.True\s*\([^,]+,\s*true\s*\)'
            r'|\b(?:assert|require)\.(?:NotNil|NotNilf)\s*\('
            r'|\bif\s+(?!err\b|error\b)[A-Za-z_][A-Za-z0-9_.]*\s*==\s*nil\s*\{\s*\w+\.(?:Fatal|Fatalf|Error|Errorf|Fail|FailNow)[^}]*\}',
            '',
            body,
        )
        strong_count = len(re.findall(
            r'\b(?:assert|require)\.[A-Z][A-Za-z0-9_]*\s*\(|\b\w+\.(?:Fatal|Fatalf|Error|Errorf|Fail|FailNow)\s*\(',
            stripped_for_strong,
        ))
        is_weak_only = strong_count == 0 and weak_count > 0
        is_vacuous = (not is_weak_only) and (strong_count == 0 or (strong_count == 0 and vacuous > 0))
        return dict(
            found=True,
            isSkippedOrTodo=False,
            hasRealAssertion=strong_count > 0,
            isVacuous=is_vacuous,
            isWeakOnly=is_weak_only,
            hasSubcaseToken=(subcase_token in body) if subcase_token else True,
        )

    if suffix in ('.java', '.kt'):
        if suffix == '.java':
            sig_pat = re.compile(rf'\b(?:void|[A-Za-z0-9_<>]+)\s+{esc_fn}\s*\(')
        else:
            sig_pat = re.compile(rf'\bfun\s+(?:`{esc_fn}`|{esc_fn})\s*\(')
        m = sig_pat.search(cleaned)
        if not m:
            return dict(found=False)
        header = _header_prefix_before_fn(cleaned, m.start())
        class_skipped = bool(re.search(r'@(?:Disabled|Ignore)\b[\s\S]{0,160}\bclass\b', cleaned[:m.start()]))
        body = _extract_balanced_brace_body(cleaned, m.end())
        is_skip = class_skipped or bool(re.search(r'@(?:Disabled|Ignore)\b', header)) or bool(
            re.search(r'\bAssumptions\.assume\w*\s*\(', body)
        )
        if is_skip:
            return dict(found=True, isSkippedOrTodo=True, hasRealAssertion=False, isVacuous=False, isWeakOnly=False, hasSubcaseToken=True)
        weak_count = len(re.findall(
            r'\b(?:Assertions\.|Assert\.)?assertNotNull\s*\(|\bassertThat\s*\([^)]+\)\.isNotNull\s*\(\s*\)|\bcheckNotNull\s*\(',
            body,
        ))
        stripped = re.sub(
            r'\b(?:Assertions\.|Assert\.)?(?:assertTrue\s*\(\s*true\s*\)|assertFalse\s*\(\s*false\s*\)|assertNotNull\s*\()'
            r'|\bassertThat\s*\([^)]+\)\.isNotNull\s*\(\s*\)',
            '',
            body,
        )
        strong_count = len(re.findall(
            r'\b(?:Assertions\.|Assert\.)?(?:assertEquals|assertNotEquals|assertThrows|assertSame|assertNotSame'
            r'|assertArrayEquals|assertIterableEquals|assertLinesMatch|assertTrue|assertFalse|assertFailsWith|fail)\s*\('
            r'|\.(?:isEqualTo|isNotEqualTo|contains\w*|isInstanceOf|hasSize|isTrue|isFalse)\s*\('
            r'|\bassertThatThrownBy\s*\(|\bshouldBe\b',
            stripped,
        ))
        is_weak_only = strong_count == 0 and weak_count > 0
        is_vacuous = (not is_weak_only) and strong_count == 0
        return dict(
            found=True,
            isSkippedOrTodo=False,
            hasRealAssertion=strong_count > 0,
            isVacuous=is_vacuous,
            isWeakOnly=is_weak_only,
            hasSubcaseToken=(subcase_token in body) if subcase_token else True,
        )

    if suffix == '.rs':
        sig_pat = re.compile(rf'\b(?:async\s+)?fn\s+{esc_fn}\s*\(')
        m = sig_pat.search(cleaned)
        if not m:
            return dict(found=False)
        header = _header_prefix_before_fn(cleaned, m.start())
        if re.search(r'#\s*\[\s*ignore\b', header):
            return dict(found=True, isSkippedOrTodo=True, hasRealAssertion=False, isVacuous=False, isWeakOnly=False, hasSubcaseToken=True)
        has_should_panic = bool(re.search(r'#\s*\[\s*should_panic\b', header))
        body = _extract_balanced_brace_body(cleaned, m.end())
        weak_count = len(re.findall(
            r'\bassert!\s*\(\s*[A-Za-z0-9_.()]+\.is_some\s*\(\s*\)\s*\)'
            r'|\bassert_ne!\s*\(\s*[A-Za-z0-9_.]+\s*,\s*None\s*\)'
            r'|\bassert_ne!\s*\(\s*None\s*,\s*[A-Za-z0-9_.]+\s*\)',
            body,
        ))
        stripped = re.sub(
            r'\bassert!\s*\(\s*true\s*\)'
            r'|\bassert!\s*\(\s*[A-Za-z0-9_.()]+\.is_some\s*\(\s*\)\s*\)'
            r'|\bassert_ne!\s*\(\s*[A-Za-z0-9_.]+\s*,\s*None\s*\)'
            r'|\bassert_ne!\s*\(\s*None\s*,\s*[A-Za-z0-9_.]+\s*\)',
            '',
            body,
        )
        strong_count = (1 if has_should_panic else 0) + len(re.findall(
            r'\b(?:assert_eq!|assert_ne!|assert!|matches!)\s*\(',
            stripped,
        ))
        is_weak_only = strong_count == 0 and weak_count > 0
        is_vacuous = (not is_weak_only) and strong_count == 0
        return dict(
            found=True,
            isSkippedOrTodo=False,
            hasRealAssertion=strong_count > 0,
            isVacuous=is_vacuous,
            isWeakOnly=is_weak_only,
            hasSubcaseToken=(subcase_token in body) if subcase_token else True,
        )

    found = case_name in cleaned
    is_skip = bool(re.search(r'\bt\.Skip\b|@Disabled\b|@Ignore\b|#\[ignore\]', cleaned))
    has_assert = bool(re.search(r'\b(?:assert|Assert|require\.|t\.Fatal|t\.Error)\b', cleaned))
    return dict(
        found=found,
        isSkippedOrTodo=is_skip,
        hasRealAssertion=has_assert,
        isVacuous=not has_assert and not is_skip,
        isWeakOnly=False,
        hasSubcaseToken=(subcase_token in cleaned) if subcase_token else True,
    )


def inspect_test_case(workspace_root: Path, rel_path: str, case_name: str, subcase_token: str | None = None):
    disk = workspace_root / rel_path
    if not disk.is_file():
        return dict(exists=False, found=False)
    source = disk.read_text(encoding='utf-8', errors='replace')
    suffix = PurePosixPath(rel_path).suffix.lower()
    if suffix == '.py':
        res = _inspect_python_case(source, case_name, rel_path, subcase_token=subcase_token)
        return dict(exists=True, **res)
    if suffix in JS_TS_EXTS:
        res = _inspect_js_ts_case(source, case_name, subcase_token=subcase_token)
        return dict(exists=True, **res)
    if suffix in COMPILED_TEST_EXTS:
        res = _inspect_compiled_case(source, case_name, suffix, subcase_token=subcase_token)
        return dict(exists=True, **res)

    cleaned = strip_comments_and_strings(source, keep_strings=True)
    found = case_name in cleaned
    is_skip = bool(re.search(r'\bt\.Skip\b|@Disabled\b|@Ignore\b|#\[ignore\]', cleaned))
    has_assert = bool(re.search(r'\b(?:assert|Assert|require\.|t\.Fatal|t\.Error)\b', cleaned))
    return dict(
        exists=True,
        found=found,
        isSkippedOrTodo=is_skip,
        hasRealAssertion=has_assert,
        isVacuous=not has_assert and not is_skip,
        isWeakOnly=False,
        hasSubcaseToken=(subcase_token in cleaned) if subcase_token else True,
    )


def reconcile_coverage(manifest, workspace_root: Path):
    """对账核验三层原生测试账本与代码级回归防线：拦截漏绑靶点、缺失文件/用例、空断言桩、仅非空弱断言桩、静默混绑与失效防线路径。"""
    root = Path(workspace_root).resolve()
    ledger = manifest['coverageLedger']
    mod_by_id = {m['moduleId']: m for m in manifest.get('modules', ())}
    issues = []

    def _check_entry(entry, tier_label, *, id_key='targetId', check_four_state=False):
        tid = entry[id_key]
        tfile = entry.get('boundTestFile')
        cname = entry.get('boundCaseName')
        sub_tok = entry.get('subcaseToken')
        if not tfile or not cname:
            issues.append(dict(
                tier=tier_label,
                kind='missing-test-binding',
                targetId=tid,
                moduleId=entry['moduleId'],
                reason=f'{tier_label} 必测项 {tid} 尚未在账本中绑定宿主原生测试文件与用例名',
            ))
            return True

        inspected = inspect_test_case(root, tfile, cname, subcase_token=sub_tok)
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

        # 对 VERIFIED / FORBIDDEN / DRIFT、生效回归防线及 Tier 2 / Tier 3 必测项：禁止 skip 且必须含强断言
        if inspected.get('isSkippedOrTodo'):
            issues.append(dict(
                tier=tier_label,
                kind='unexpected-skip-on-active-contract',
                targetId=tid,
                moduleId=entry['moduleId'],
                testFile=tfile,
                caseName=cname,
                reason=f'必测契约项 {tid} 在 {tfile}::{cname} 中被标为 skip/todo，未形成有效回归保护',
            ))
            return True
        if inspected.get('isWeakOnly'):
            issues.append(dict(
                tier=tier_label,
                kind='weak-assertion-stub',
                targetId=tid,
                moduleId=entry['moduleId'],
                testFile=tfile,
                caseName=cname,
                reason=f'{tid} 绑定的用例 {tfile}::{cname} 仅包含判非空或已定义的弱断言桩，缺少业务状态/字段值或异常断言',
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
        if sub_tok and not inspected.get('hasSubcaseToken', True):
            issues.append(dict(
                tier=tier_label,
                kind='undeclared-shared-test-case',
                targetId=tid,
                moduleId=entry['moduleId'],
                testFile=tfile,
                caseName=cname,
                subcaseToken=sub_tok,
                reason=f'{tid} 声明的差异化子例标识 {sub_tok!r} 未出现在测试函数 {tfile}::{cname} 体内',
            ))
            return True
        return False

    t1_req = [e for e in ledger['tier1UnitMatrix'] if e.get('required')]
    t2_req = [e for e in ledger['tier2BoundaryContracts'] if e.get('required')]
    t3_req = [e for e in ledger['tier3TargetedSmoke'] if e.get('required')]
    active_guards = [g for g in ledger.get('regressionGuards', ()) if g.get('status') == 'active']

    bad_ids = set()
    for e in t1_req:
        if _check_entry(e, 'tier1', id_key='targetId', check_four_state=True):
            bad_ids.add(e['targetId'])
    t2_bad = sum(1 for e in t2_req if _check_entry(e, 'tier2', id_key='targetId', check_four_state=False))
    t3_bad = sum(1 for e in t3_req if _check_entry(e, 'tier3', id_key='targetId', check_four_state=False))

    # 核验生效回归防线的监控路径存在性、模块归属与原生单测绑定
    for g in active_guards:
        gid = g['guardId']
        mid = g['moduleId']
        mod = mod_by_id.get(mid)
        path_failed = False
        watched_paths = g.get('watchedPaths') or []
        if not watched_paths:
            issues.append(dict(
                tier='guard',
                kind='stale-guard-watched-path',
                targetId=gid,
                guardId=gid,
                moduleId=mid,
                reason=f'回归防线 {gid} 未声明任何受保护源文件路径（watchedPaths）',
            ))
            path_failed = True
        for wp in watched_paths:
            if not (root / wp).exists():
                issues.append(dict(
                    tier='guard',
                    kind='stale-guard-watched-path',
                    targetId=gid,
                    guardId=gid,
                    moduleId=mid,
                    watchedPath=wp,
                    reason=f'回归防线 {gid} 监控的受保护源文件不存在或已迁移: {wp}（请执行 bw guard reanchor 平移路径或 bw guard retire 退役）',
                ))
                path_failed = True
            elif mod is not None and mod.get('mode') == 'active-hardening' and not is_module_controlled_path(wp, mod):
                issues.append(dict(
                    tier='guard',
                    kind='stale-guard-watched-path',
                    targetId=gid,
                    guardId=gid,
                    moduleId=mid,
                    watchedPath=wp,
                    reason=f'回归防线 {gid} 监控路径 {wp} 不在模块 {mid} 受控范围内',
                ))
                path_failed = True
        entry_failed = _check_entry(g, 'guard', id_key='guardId', check_four_state=False)
        if path_failed or entry_failed:
            bad_ids.add(gid)

    # 多靶点静默共绑核验：扫描 required tier1UnitMatrix 与 active regressionGuards
    shared_groups: dict[tuple[str, str], list[tuple[str, str, dict]]] = {}
    for e in t1_req:
        if e.get('requiredAssertionKind') == 'native-todo-or-skip':
            continue
        if e.get('boundTestFile') and e.get('boundCaseName'):
            key = (e['boundTestFile'], e['boundCaseName'])
            shared_groups.setdefault(key, []).append(('tier1', e['targetId'], e))
    for g in active_guards:
        if g.get('boundTestFile') and g.get('boundCaseName'):
            key = (g['boundTestFile'], g['boundCaseName'])
            shared_groups.setdefault(key, []).append(('guard', g['guardId'], g))

    for (tfile, cname), members in sorted(shared_groups.items()):
        if len(members) <= 1:
            continue
        tokens = [m[2].get('subcaseToken') for m in members]
        clean_tokens = [t.strip() for t in tokens if isinstance(t, str) and t.strip()]
        has_missing_or_dup = len(clean_tokens) != len(members) or len(set(clean_tokens)) != len(members)
        if not has_missing_or_dup:
            continue
        member_ids = [m[1] for m in members]
        for tier_lbl, item_id, item in members:
            tok = item.get('subcaseToken')
            if item_id in bad_ids:
                continue
            if not isinstance(tok, str) or not tok.strip() or clean_tokens.count(tok.strip()) > 1:
                issues.append(dict(
                    tier=tier_lbl,
                    kind='undeclared-shared-test-case',
                    targetId=item_id,
                    moduleId=item['moduleId'],
                    testFile=tfile,
                    caseName=cname,
                    sharedWith=member_ids,
                    reason=(
                        f"多个靶点 {member_ids} 共绑至同一测试函数 {tfile}::{cname}，"
                        f"必须拆分为独立用例或为每个靶点声明互不相同且真实存在于函数体内的 subcaseToken"
                    ),
                ))
                bad_ids.add(item_id)

    t1_bad = sum(1 for e in t1_req if e['targetId'] in bad_ids)
    guard_bad = sum(1 for g in active_guards if g['guardId'] in bad_ids)

    return dict(
        passed=not issues,
        summary=dict(
            tier1Required=len(t1_req),
            tier1VerifiedBindings=len(t1_req) - t1_bad,
            tier2Required=len(t2_req),
            tier2VerifiedBindings=len(t2_req) - t2_bad,
            tier3Required=len(t3_req),
            tier3VerifiedBindings=len(t3_req) - t3_bad,
            activeGuards=len(active_guards),
            verifiedGuards=len(active_guards) - guard_bad,
        ),
        issues=issues,
    )
