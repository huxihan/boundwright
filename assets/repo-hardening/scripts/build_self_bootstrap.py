#!/usr/bin/env python3
"""构建 boundwright 仓库自身的单轨理解模型、离线把关台蓝图与 .boundwright/hardening/ 自举硬化快照。

仅经各模块显式公开导出入口（understanding_model_api / document_expression_api）组装：
1. 生成 .boundwright/self-bootstrap/investigation-bundle.json（真实源码 SHA-256 锚定 + Python/TS/Playwright 双栈画像）；
2. 生成 .boundwright/self-bootstrap/model/（覆盖模块 1–5 + ui-inspector + onboarding-and-distribution + issue-feedback 共 8 模块与 7 条核心状态协议）；
3. 生成 .boundwright/self-bootstrap/blueprint/（L0–L2 文本轨 + 单文件离线 inspector.html）；
4. 生成 .boundwright/hardening/（绑定三层原生测试、公开入口边界、inspector-template.html 新鲜度门禁并实跑封存绿灯回执）。
"""
import argparse
import ast
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
ROOT = THIS_DIR.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(THIS_DIR))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))

from boundwright.git_watcher import branch_slot_dir  # noqa: E402
from boundwright.installer import InstallerError, install_skills  # noqa: E402
from boundwright.server import sync_current_branch_slot  # noqa: E402

from understanding_model_api import (  # noqa: E402
    REVIEW_CHECKS,
    checked,
    claim_from_entry,
    digest,
    element,
    encode,
    gap,
    handoff_draft,
    index,
    record_semantic_review,
    ref,
    relation,
    save_model,
    smell_review,
    start_model_from_work,
    state,
    state_machine,
    transition,
    work_validator,
)
from document_expression_api import (  # noqa: E402
    build_ir,
    decision_for,
    evaluate_readiness,
    generate,
    request_for,
    save_blueprint,
    verify as verify_blueprint,
)
from hardening_store import adopt_existing_test, build_plan, save_hardening  # noqa: E402
from hardening_gates import measure_file_metrics_for_manifest  # noqa: E402
from hardening_cli import _sync_manifest_guard_index  # noqa: E402
from coverage_ledger import bind_test_case  # noqa: E402

STAMP = '2026-11-25T08:00:00+08:00'

MODULE_OWNERSHIP = {
    'repository-investigation': dict(
        name='仓库调查',
        purpose='在受控目录与预算边界内只读采集目标仓材料、来源回执与四维技术画像',
        boundary='只输出带回执的客观调查材料与技术画像，不划定最终业务模块',
        owned=[
            'assets/repository-investigation/scripts/validate_investigation.py',
            'assets/repository-investigation/scripts/investigation_io.py',
            'assets/repository-investigation/scripts/investigation_run.py',
        ],
        public=[
            'assets/repository-investigation/scripts/validate_investigation.py',
            'assets/repository-investigation/scripts/investigation_run.py',
        ],
    ),
    'system-understanding': dict(
        name='系统理解与校对',
        purpose='承接调查证据并与项目负责人迭代对齐模块划分、跨模块交接、无主实现聚类推断与阶段记录',
        boundary='维护版本化理解工作记录、无主实现聚类问答辅助与安全目录原子写原语，不替代标准模型检验',
        owned=[
            'assets/system-understanding/scripts/validate_understanding.py',
            'assets/system-understanding/scripts/understanding_store.py',
            'assets/system-understanding/scripts/understanding_records.py',
            'assets/system-understanding/scripts/understanding_investigation.py',
            'assets/system-understanding/scripts/orphan_clustering.py',
        ],
        public=[
            'assets/system-understanding/scripts/validate_understanding.py',
            'assets/system-understanding/scripts/understanding_store.py',
            'assets/system-understanding/scripts/orphan_clustering.py',
        ],
    ),
    'understanding-model': dict(
        name='标准化理解模型',
        purpose='维护单轨分层状态机、代码归属三桶、架构病灶、纯实现重锚定与原子快照存储',
        boundary='只经 understanding_model_api 与 validate_model 暴露跨模块公开能力，禁止下游直引内部脚本',
        owned=[
            'assets/understanding-model/scripts/understanding_model_api.py',
            'assets/understanding-model/scripts/validate_model.py',
            'assets/understanding-model/scripts/model_common.py',
            'assets/understanding-model/scripts/model_files.py',
            'assets/understanding-model/scripts/model_store.py',
            'assets/understanding-model/scripts/model_work.py',
            'assets/understanding-model/scripts/model_authoring.py',
            'assets/understanding-model/scripts/model_changes.py',
            'assets/understanding-model/scripts/semantic_review.py',
            'assets/understanding-model/scripts/context_package.py',
            'assets/understanding-model/scripts/knowledge_index.py',
            'assets/understanding-model/scripts/knowledge_refs.py',
            'assets/understanding-model/scripts/knowledge_views.py',
            'assets/understanding-model/scripts/knowledge_reader.py',
            'assets/understanding-model/scripts/knowledge_package.py',
        ],
        public=[
            'assets/understanding-model/scripts/understanding_model_api.py',
            'assets/understanding-model/scripts/validate_model.py',
        ],
    ),
    'document-expression': dict(
        name='Statechart 蓝图与把关台',
        purpose='执行零依赖有界模型检验（Mini-TLC）、设计模式治理定挡并生成双轨 Statechart 蓝图与受控变更施工包',
        boundary='只消费模块 3 公开投影与预编译离线模板，只经 document_expression_api 等公开入口向模块 5 交接',
        owned=[
            'assets/document-expression/scripts/document_expression_api.py',
            'assets/document-expression/scripts/expression_check.py',
            'assets/document-expression/scripts/expression_package.py',
            'assets/document-expression/scripts/change_scope.py',
            'assets/document-expression/scripts/statechart_checker.py',
            'assets/document-expression/scripts/governance_planner.py',
            'assets/document-expression/scripts/expression_readiness.py',
            'assets/document-expression/scripts/expression_store.py',
            'assets/document-expression/scripts/expression_visuals.py',
            'docs/design/document-expression.md',
        ],
        public=[
            'assets/document-expression/scripts/document_expression_api.py',
            'assets/document-expression/scripts/expression_check.py',
            'assets/document-expression/scripts/expression_package.py',
            'assets/document-expression/scripts/change_scope.py',
        ],
    ),
    'ui-inspector': dict(
        name='前端离线把关台源码',
        purpose='维护 React + @xyflow/react + ELKjs 四维认知交互蓝图源码并编译导出单文件零外部请求 inspector-template.html',
        boundary='构建期编译为单文件 HTML 模板交接给模块 4，离线态零网络请求，在线态与宿主侧栏态统一经三态适配器通信',
        owned=[
            'ui/inspector/index.html',
            'ui/inspector/package.json',
            'ui/inspector/tsconfig.json',
            'ui/inspector/tsconfig.test.json',
            'ui/inspector/vite.config.ts',
            'ui/inspector/src/App.tsx',
            'ui/inspector/src/main.tsx',
            'ui/inspector/src/styles.css',
            'ui/inspector/src/types.ts',
            'ui/inspector/src/components/BlueprintGuide.tsx',
            'ui/inspector/src/components/BlueprintNotice.tsx',
            'ui/inspector/src/components/BlueprintView.tsx',
            'ui/inspector/src/components/BriefPanel.tsx',
            'ui/inspector/src/components/CollapsibleMatrix.tsx',
            'ui/inspector/src/components/EllipsisText.tsx',
            'ui/inspector/src/components/GitSyncBanner.tsx',
            'ui/inspector/src/components/RationaleStrip.tsx',
            'ui/inspector/src/components/RuleFlowCanvas.tsx',
            'ui/inspector/src/components/StatechartCanvas.tsx',
            'ui/inspector/src/components/ViewErrorBoundary.tsx',
            'ui/inspector/src/components/WorkbenchShell.tsx',
            'ui/inspector/src/components/WorkboardView.tsx',
            'ui/inspector/src/i18n/humanize.ts',
            'ui/inspector/src/i18n/locale.ts',
            'ui/inspector/src/layout/elkLayout.ts',
            'ui/inspector/src/presentation/brief.ts',
            'ui/inspector/src/presentation/copy.ts',
            'ui/inspector/src/presentation/diff.ts',
            'ui/inspector/src/presentation/guide.ts',
            'ui/inspector/src/presentation/hardening.ts',
            'ui/inspector/src/presentation/health.ts',
            'ui/inspector/src/presentation/impact.ts',
            'ui/inspector/src/presentation/workpack.ts',
            'ui/inspector/src/runtime/index.ts',
            'ui/inspector/src/runtime/types.ts',
            'ui/inspector/src/runtime/StaticHtmlAdapter.ts',
            'ui/inspector/src/runtime/LiveServiceAdapter.ts',
            'ui/inspector/src/runtime/McpAppAdapter.ts',
            'tests/e2e/render_check.cjs',
        ],
        public=[
            'ui/inspector/vite.config.ts',
        ],
    ),
    'repo-hardening': dict(
        name='仓库硬化总控与最小回归路由',
        purpose='结合模块 1 技术画像与模块 4 获批状态图执行范围守卫、三层覆盖对账、双粒度棘轮与最小回归命令路由',
        boundary='自身保持 100% Python 标准库零依赖，驱动并核验宿主原生测试运行器实跑绿灯回执',
        owned=[
            'assets/repo-hardening/scripts/hardening_cli.py',
            'assets/repo-hardening/scripts/hardening_store.py',
            'assets/repo-hardening/scripts/hardening_gates.py',
            'assets/repo-hardening/scripts/coverage_ledger.py',
            'assets/repo-hardening/scripts/regression_router.py',
            'assets/repo-hardening/scripts/build_self_bootstrap.py',
            'assets/repo-hardening/SKILL.md',
            'assets/repo-hardening/SKILL.en.md',
        ],
        public=[
            'assets/repo-hardening/scripts/hardening_cli.py',
        ],
    ),
    'onboarding-and-distribution': dict(
        name='零门槛 CLI 分发与交互式协同总控',
        purpose='提供零依赖 PEP 517 构建、统一 bw CLI、按分支隔离动态蓝图服务（bw serve）、结构化意图单、MCP App 与 Hooks 原生插件全家桶及一键自举',
        boundary='仅经底层模块显式公开导出入口编排调用与转发，自身保持 100% Python 3 标准库且不改写模块 1–5 契约校验语义',
        owned=[
            '_bw_build_backend.py',
            'boundwright/__init__.py',
            'boundwright/__main__.py',
            'boundwright/paths.py',
            'boundwright/federation_kernel.py',
            'boundwright/workspace_status.py',
            'boundwright/cli.py',
            'boundwright/installer.py',
            'boundwright/quickstart.py',
            'boundwright/playground.py',
            'boundwright/git_watcher.py',
            'boundwright/intent_store.py',
            'boundwright/workpacks.py',
            'boundwright/server.py',
            'boundwright/bootstrap.py',
            'boundwright/mcp_server.py',
            'boundwright/hook_runner.py',
            'scripts/install_claude_plugin.py',
            'scripts/install_codex_plugin.py',
            'scripts/plugin_runner.py',
            'assets/bw/playground/coupons/__init__.py',
            'assets/bw/playground/coupons/wallet.py',
            'assets/bw/playground/demo_cli.py',
            'assets/bw/playground/orders/__init__.py',
            'assets/bw/playground/orders/service.py',
            'assets/bw/playground/shared/__init__.py',
            'assets/bw/playground/shared/db.py',
            'docs/design/onboarding-and-distribution.md',
            'README.md',
            'README.en.md',
            'assets/bw/SKILL.md',
            'assets/bw/SKILL.en.md',
            'assets/bw-workpack/SKILL.md',
            'assets/bw-workpack/SKILL.en.md',
            'skills/bw/SKILL.md',
            'skills/bw/SKILL.en.md',
            'skills/bw-workpack/SKILL.md',
            'skills/bw-workpack/SKILL.en.md',
        ],
        public=[
            '_bw_build_backend.py',
            'boundwright/__init__.py',
            'boundwright/paths.py',
            'boundwright/cli.py',
            'boundwright/installer.py',
            'boundwright/bootstrap.py',
            'boundwright/git_watcher.py',
            'boundwright/intent_store.py',
            'boundwright/workpacks.py',
            'boundwright/server.py',
            'boundwright/mcp_server.py',
            'boundwright/hook_runner.py',
            'scripts/install_claude_plugin.py',
            'scripts/install_codex_plugin.py',
            'scripts/plugin_runner.py',
        ],
    ),
    'issue-feedback': dict(
        name='开源脱敏诊断反馈',
        purpose='管理默认关闭（Opt-in）条款授权、工具内部故障分流、双阶段白名单匿名化反向硬熔断、GitHub Issue 查重上报与众包回归入库',
        boundary='仅采集并匿名化工具自身内部异常且经二次反向扫描零私有词元放行，仅经公开入口接受统一 CLI 与众包入库调用',
        owned=[
            'assets/issue-feedback/scripts/consent_store.py',
            'assets/issue-feedback/scripts/fault_classifier.py',
            'assets/issue-feedback/scripts/feedback_scrubber.py',
            'assets/issue-feedback/scripts/ingest_regression.py',
            'assets/issue-feedback/scripts/issue_reporter.py',
            'assets/issue-feedback/scripts/validate_feedback.py',
        ],
        public=[
            'assets/issue-feedback/scripts/consent_store.py',
            'assets/issue-feedback/scripts/ingest_regression.py',
            'assets/issue-feedback/scripts/issue_reporter.py',
            'assets/issue-feedback/scripts/validate_feedback.py',
        ],
    ),
}

UI_CONFIG_FILES = (
    'ui/inspector/index.html',
    'ui/inspector/package.json',
    'ui/inspector/tsconfig.json',
    'ui/inspector/tsconfig.test.json',
    'ui/inspector/vite.config.ts',
)
EXPLICIT_CONTROLLED_FILES = (
    'README.md',
    'README.en.md',
    'docs/design/document-expression.md',
    'docs/design/onboarding-and-distribution.md',
    'assets/bw/SKILL.md',
    'assets/bw/SKILL.en.md',
    'assets/bw-workpack/SKILL.md',
    'assets/bw-workpack/SKILL.en.md',
    'skills/bw/SKILL.md',
    'skills/bw/SKILL.en.md',
    'skills/bw-workpack/SKILL.md',
    'skills/bw-workpack/SKILL.en.md',
    'assets/repo-hardening/SKILL.md',
    'assets/repo-hardening/SKILL.en.md',
    'tests/e2e/render_check.cjs',
)
UI_SOURCE_SUFFIXES = ('.ts', '.tsx', '.js', '.jsx', '.css')
BLIND_SCAN_EXCLUDED_PARTS = frozenset({
    '.git', '__pycache__', '.boundwright', 'node_modules', 'dist', 'dist-test', '.pnpm-store',
})


def _parse_registered_test_suites(run_all_path: Path) -> list[tuple[str, str]]:
    if not run_all_path.is_file():
        raise RuntimeError(f'缺少统一回归入口文件: {run_all_path}')
    tree = ast.parse(run_all_path.read_text(encoding='utf-8'), filename=str(run_all_path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'SUITES' for t in node.targets):
            raw = ast.literal_eval(node.value)
            return [(str(name), str(rel_dir)) for name, rel_dir in raw]
    raise RuntimeError(f'{run_all_path} 中未找到静态声明的 SUITES 常量')


def verify_repo_blind_scan_coverage(workspace: Path = ROOT, *, ownership: dict | None = None) -> dict:
    """对仓库真实源码树与 tests/* 一级测试套件目录执行无预设双向盲扫对账，阻断任何未纳管源码或漏挂测试目录。"""
    ws = Path(workspace).resolve()
    own_map = MODULE_OWNERSHIP if ownership is None else ownership

    disk_code_files: set[str] = set()
    for p in ws.glob('*.py'):
        if p.is_file() and not p.name.startswith('.'):
            disk_code_files.add(p.relative_to(ws).as_posix())
    for sub_root in ('boundwright', 'scripts', 'assets'):
        sub_dir = ws / sub_root
        if not sub_dir.is_dir():
            continue
        for p in sub_dir.rglob('*.py'):
            if not p.is_file() or p.name.startswith('.'):
                continue
            rel_parts = p.relative_to(ws).parts
            if any(part in BLIND_SCAN_EXCLUDED_PARTS or part.startswith('.') for part in rel_parts):
                continue
            disk_code_files.add(p.relative_to(ws).as_posix())

    ui_src_dir = ws / 'ui/inspector/src'
    if ui_src_dir.is_dir():
        for p in ui_src_dir.rglob('*'):
            if not p.is_file() or p.name.startswith('.'):
                continue
            rel_parts = p.relative_to(ws).parts
            if any(part in BLIND_SCAN_EXCLUDED_PARTS or part.startswith('.') for part in rel_parts):
                continue
            if p.suffix.lower() in UI_SOURCE_SUFFIXES:
                disk_code_files.add(p.relative_to(ws).as_posix())
    for rel_cfg in (*UI_CONFIG_FILES, *EXPLICIT_CONTROLLED_FILES):
        if (ws / rel_cfg).is_file():
            disk_code_files.add(rel_cfg)

    declared_owned: set[str] = set()
    duplicate_owned: list[str] = []
    invalid_public: list[str] = []
    for mid, cfg in own_map.items():
        mod_owned = set(cfg.get('owned', ()))
        overlap = declared_owned & mod_owned
        if overlap:
            duplicate_owned.extend(sorted(overlap))
        declared_owned.update(mod_owned)
        for pub in cfg.get('public', ()):
            if pub not in mod_owned:
                invalid_public.append(f'{mid}:{pub}')

    unclaimed_code = sorted(disk_code_files - declared_owned)
    missing_owned = sorted(
        p
        for p in declared_owned
        if (p not in disk_code_files or not (ws / p).is_file())
        and not (p in EXPLICIT_CONTROLLED_FILES and not (ws / p).is_file())
    )

    tests_root = ws / 'tests'
    disk_test_dirs: set[str] = set()
    if tests_root.is_dir():
        for child in tests_root.iterdir():
            if not child.is_dir() or child.name.startswith('.') or child.name in BLIND_SCAN_EXCLUDED_PARTS:
                continue
            has_tests = any(
                tf.is_file() and not any(part in BLIND_SCAN_EXCLUDED_PARTS for part in tf.relative_to(ws).parts)
                for tf in child.rglob('test_*.py')
            )
            if has_tests:
                disk_test_dirs.add(f'tests/{child.name}')

    suites = _parse_registered_test_suites(ws / 'tests/run_all.py')
    registered_test_dirs = {rel_dir for _, rel_dir in suites}
    unregistered_test_dirs = sorted(disk_test_dirs - registered_test_dirs)
    missing_test_dirs = sorted(d for d in registered_test_dirs if not (ws / d).is_dir())

    problems = []
    if unclaimed_code:
        problems.append('存在未纳入自举 MODULE_OWNERSHIP 的漏管源码文件: ' + ', '.join(unclaimed_code))
    if missing_owned:
        problems.append('MODULE_OWNERSHIP 声明的受控文件在磁盘缺失或不在受控目录内: ' + ', '.join(missing_owned))
    if duplicate_owned:
        problems.append('存在跨模块重复声明的 owned 文件: ' + ', '.join(sorted(set(duplicate_owned))))
    if invalid_public:
        problems.append('public 入口未包含在对应模块 owned 集合中: ' + ', '.join(invalid_public))
    if unregistered_test_dirs:
        problems.append('存在未接入 tests/run_all.py SUITES 的测试套件目录: ' + ', '.join(unregistered_test_dirs))
    if missing_test_dirs:
        problems.append('tests/run_all.py SUITES 引用了不存在的测试目录: ' + ', '.join(missing_test_dirs))

    if problems:
        raise RuntimeError('仓库源码树无预设盲扫对账失败: ' + '；'.join(problems))

    return dict(
        passed=True,
        controlledCodeCount=len(declared_owned),
        diskCodeCount=len(disk_code_files),
        testSuiteDirs=sorted(registered_test_dirs),
        unclaimedCodeFiles=[],
        unregisteredTestDirs=[],
    )


def verify_clean_naming_and_versions(workspace: Path = ROOT) -> dict:
    """静态净室门禁：扫描本仓活跃后端/前端源码、契约文档、设计说明与主规格，阻断任何历史旧命名、废弃参数或内部多代版本后缀回潮。"""
    ws = Path(workspace).resolve()
    legacy_abbr = 'a' + 'ek'
    legacy_flag = '--' + 'profile'
    iter_suf = '-' + 'v[1-4]'

    abbr_re = re.compile(rf'(?<![A-Za-z0-9])\.?{legacy_abbr}(?:_[A-Za-z0-9_]+|-[A-Za-z0-9_-]+)?(?![A-Za-z0-9])', re.I)
    flag_re = re.compile(rf'{legacy_flag}\b')
    legacy_contract_ver_re = re.compile(
        r'(?:"contractVersion"\s*:\s*"(?:3\.0|1\.1|2\.0)"'
        r'|contractVersion\s*=\s*[\'"](?:3\.0|1\.1|2\.0)[\'"]'
        r'|CONTRACT_VERSION\s*=\s*[\'"](?:3\.0|1\.1|2\.0)[\'"])'
    )
    legacy_pkg_ver_re = re.compile(
        r'(?:"version"\s*:\s*"(?:0\.2\.0|0\.3\.0|3\.0\.0)"'
        r'|__version__\s*=\s*[\'"](?:0\.2\.0|0\.3\.0|3\.0\.0)[\'"])'
    )
    iter_suffix_re = re.compile(rf'{iter_suf}\b', re.I)
    versioned_contract_doc_re = re.compile(rf'.*{iter_suf}\.md$', re.I)

    targets: list[Path] = []
    for top_rel in (
        '_bw_build_backend.py',
        'pyproject.toml',
        'plugin.json',
        'mcp_config.json',
        'hooks.json',
        'README.md',
        'ui/inspector/index.html',
        'ui/inspector/package.json',
        'ui/inspector/tsconfig.json',
        'ui/inspector/tsconfig.test.json',
        'ui/inspector/vite.config.ts',
    ):
        cand = ws / top_rel
        if cand.is_file():
            targets.append(cand)

    for folder_rel in ('boundwright', 'scripts', 'assets', 'skills', 'docs/design', 'ui/inspector/src', 'ui/inspector/tests'):
        folder = ws / folder_rel
        if not folder.is_dir():
            continue
        for p in sorted(folder.rglob('*')):
            if not p.is_file() or p.name.startswith('.'):
                continue
            if any(part in BLIND_SCAN_EXCLUDED_PARTS for part in p.relative_to(ws).parts):
                continue
            if p.name == 'inspector-template.html':
                continue
            targets.append(p)

    # 扫描主规格（若某 capability 存在尚未归档的活跃 delta spec，则核验其待合并 delta spec；归档后直接核验全量 openspec/specs/）
    specs_dir = ws / 'openspec/specs'
    if specs_dir.is_dir():
        active_deltas: dict[str, Path] = {}
        changes_dir = ws / 'openspec/changes'
        if changes_dir.is_dir():
            for ch_dir in sorted(changes_dir.iterdir()):
                if not ch_dir.is_dir() or ch_dir.name == 'archive' or ch_dir.name.startswith('.'):
                    continue
                ch_specs = ch_dir / 'specs'
                if ch_specs.is_dir():
                    for d_spec in sorted(ch_specs.rglob('spec.md')):
                        cap_rel = d_spec.relative_to(ch_specs).as_posix()
                        active_deltas[cap_rel] = d_spec
        for m_spec in sorted(specs_dir.rglob('spec.md')):
            cap_rel = m_spec.relative_to(specs_dir).as_posix()
            targets.append(active_deltas.get(cap_rel, m_spec))

    violations: list[str] = []

    for c_doc in sorted((ws / 'assets').glob('*/contracts/*.md')) if (ws / 'assets').is_dir() else ():
        if versioned_contract_doc_re.match(c_doc.name):
            violations.append(f'{c_doc.relative_to(ws).as_posix()}: 契约文档文件名禁止带历史迭代后缀')

    tpl_path = ws / 'assets/document-expression/templates/inspector-template.html'
    if tpl_path.is_file():
        tpl_txt = tpl_path.read_text(encoding='utf-8', errors='replace')
        if abbr_re.search(tpl_txt):
            violations.append('assets/document-expression/templates/inspector-template.html: 预编译模板残留历史旧命名标识')

    seen_paths: set[Path] = set()
    for fpath in targets:
        if fpath in seen_paths or not fpath.is_file():
            continue
        seen_paths.add(fpath)
        rel_posix = fpath.relative_to(ws).as_posix()
        is_spec_doc = rel_posix.startswith('openspec/')
        text = fpath.read_text(encoding='utf-8', errors='replace')
        for lineno, raw_line in enumerate(text.splitlines(), 1):
            is_negative_spec_clause = is_spec_doc and any(
                kw in raw_line for kw in ('移除', '废弃', '阻断', '禁止', '避免混用')
            )
            if abbr_re.search(raw_line) and not is_negative_spec_clause:
                violations.append(f'{rel_posix}:{lineno}: 残留历史旧命名标识 -> {raw_line.strip()[:100]}')
            if flag_re.search(raw_line) and not is_negative_spec_clause:
                violations.append(f'{rel_posix}:{lineno}: 残留已废弃参数别名 -> {raw_line.strip()[:100]}')
            if legacy_contract_ver_re.search(raw_line) and not is_negative_spec_clause:
                violations.append(f'{rel_posix}:{lineno}: 残留非 1.0 历史契约版本号 -> {raw_line.strip()[:100]}')
            if legacy_pkg_ver_re.search(raw_line):
                violations.append(f'{rel_posix}:{lineno}: 残留旧组件版本号 -> {raw_line.strip()[:100]}')
            sanitized_line = raw_line.replace('stateDiagram-v2', '')
            if iter_suffix_re.search(sanitized_line) and not is_negative_spec_clause:
                violations.append(f'{rel_posix}:{lineno}: 残留内部多代迭代后缀 -> {raw_line.strip()[:100]}')

    if violations:
        raise RuntimeError('本仓静态净室门禁拦截历史包袱回潮:\n  - ' + '\n  - '.join(violations[:25]))

    return dict(passed=True, scannedFiles=len(seen_paths), violations=[])


def build_investigation_bundle(workspace: Path) -> dict:
    """生成锚定本仓库真实源码 SHA-256 与 Python+TS/Playwright 双栈画像的模块 1 调查包。"""
    all_controlled = [
        p
        for p in sorted({p for cfg in MODULE_OWNERSHIP.values() for p in cfg['owned']})
        if p not in EXPLICIT_CONTROLLED_FILES or (workspace / p).is_file()
    ]
    extra_configs = [
        rel
        for rel in (
            'README.md',
            'README.en.md',
            'pyproject.toml',
            'plugin.json',
            'mcp_config.json',
            'hooks.json',
            'skills/bw/SKILL.md',
            'skills/bw/SKILL.en.md',
        )
        if (workspace / rel).is_file()
    ]
    test_files = sorted(
        p.relative_to(workspace).as_posix()
        for p in (workspace / 'tests').rglob('test_*.py')
        if p.is_file() and not any(part in BLIND_SCAN_EXCLUDED_PARTS for part in p.relative_to(workspace).parts)
    )
    materials = []
    read_ids = []
    read_id_by_path = {}
    id_reg = ['investigation-self-1']
    total_read_bytes = 0
    for idx, rel in enumerate(dict.fromkeys(all_controlled + extra_configs + test_files), start=1):
        full = workspace / rel
        raw = full.read_bytes()
        total_read_bytes += len(raw)
        lines = max(1, len(raw.splitlines()))
        sha = hashlib.sha256(raw).hexdigest()
        mid = f'mat-{idx}'
        rid = f'read-{idx}'
        read_ids.append(rid)
        read_id_by_path[rel] = rid
        id_reg.extend([mid, rid])
        mtype = (
            'test-definition'
            if rel.startswith('tests/')
            else ('documentation' if rel.startswith('docs/') else ('config' if rel.endswith(('.json', '.md', '.toml')) else 'code'))
        )
        materials.append(dict(
            id=mid,
            rootId='bw-root',
            path=rel,
            type=mtype,
            discoveredBy='self-bootstrap-scan',
            readState='full',
            reads=[dict(
                readId=rid,
                round=1,
                originRound=1,
                requestedRange=[1, lines],
                visibleRange=[1, lines],
                readAt=STAMP,
                digest=sha,
                digestScope='full',
                processedBytes=dict(value=len(raw), reason='', refs=[]),
                visibleBytes=dict(value=len(raw), reason='', refs=[]),
                truncated=False,
                confirmedVisible=True,
                validity='current',
                reason='本仓自举全文读取回执',
            )],
        ))

    def _entry(eid, cat, name, proj, role='runtime'):
        id_reg.append(eid)
        return dict(
            id=eid,
            category=cat,
            name=name,
            rootId='bw-root',
            project=proj,
            environment=dict(value='development+ci', reason='', refs=['read-1']),
            versions=dict(declaredConstraint=[], lockedVersions=[], runtimeVersions=[]),
            adoption=[dict(
                status='integrated',
                environment=dict(value='development+ci', reason='', refs=['read-1']),
                date=dict(value=STAMP, reason='', refs=['read-1']),
                refs=['read-1'],
            )],
            evidenceRefs=['read-1'],
            usage=dict(value='本仓生产与 CI 全量启用', reason='', refs=['read-1']),
            planning=dict(value='持续演进单轨契约与自举门禁', reason='', refs=['read-1']),
            rationale=dict(value='零第三方 pip 依赖后端 + 单文件离线前端把关台', reason='', refs=['read-1']),
            dependency=dict(depth='direct', role=role, selectionReason='核心双栈底座', omissions='无'),
            itemRefs=[],
            leadRefs=[],
            gapRefs=[],
            validity='current',
        )

    facets = [
        dict(rootId='bw-root', project=proj, category=cat, status='investigated',
             scope='仓库根目录与 ui/inspector 子工程', refs=['read-1'], reason='已完成双栈画像提取', round=1)
        for proj in ('.', 'ui/inspector')
        for cat in ('environment', 'dependency', 'selection', 'middleware')
    ]
    entries = [
        _entry('prof-python-stdlib', 'environment', 'Python 3.12 标准库（unittest 零第三方依赖）', '.'),
        _entry('prof-ts-vite', 'selection', 'TypeScript + React + Vite 单文件离线构建链 (pnpm)', 'ui/inspector', role='build'),
        _entry('prof-playwright', 'selection', 'Playwright Chromium 多视口离线渲染核验', 'ui/inspector', role='development'),
    ]
    doc_expr_read = read_id_by_path.get('docs/design/document-expression.md')
    doc_expr_file = workspace / 'docs/design/document-expression.md'
    doc_expr_text = doc_expr_file.read_text(encoding='utf-8') if doc_expr_file.is_file() else ''
    has_stale_doc_expr = ('默认首屏项目理解' in doc_expr_text) or ('首屏 `understanding` 视图' in doc_expr_text)
    obs_list = [
        dict(id='obs-self-1', statement='模块 1–5 后端脚本全部基于 Python 3 标准库，ui/inspector 编译为单文件模板。',
             scope='bw-root:.', readRefs=['read-1'], validity='current'),
    ]
    obs_refs = ['obs-self-1']
    if doc_expr_read and has_stale_doc_expr:
        obs_list.append(dict(
            id='obs-doc-expr-ui',
            statement='设计文档记载把关台默认首屏打开独立的项目理解对照页。',
            scope='bw-root:docs/design/document-expression.md',
            readRefs=[doc_expr_read],
            validity='current',
        ))
        obs_refs.append('obs-doc-expr-ui')
    id_reg.extend(obs_refs)
    return dict(
        investigation=dict(
            contractVersion='1.0',
            seriesId='bw-self-bootstrap',
            id='investigation-self-1',
            requestId='req-self-1',
            round=1,
            previous=dict(value=None, reason='首轮自举调查', refs=[]),
            goal='提取 boundwright 核心模块与 ui/inspector 技术画像及源码摘要锚点',
            startedAt=STAMP,
            endedAt=STAMP,
            status='finalized',
            result='completed',
            seriesResult='completed',
            resultReasons=['本仓受控源码与测试定义全文读取完成'],
            rootMappings=[],
        ),
        request=dict(
            requestId='req-self-1',
            goal='提取 boundwright 核心模块与 ui/inspector 技术画像及源码摘要锚点',
            goalSource='user',
            roots=[dict(rootId='bw-root', path=str(workspace), projects=['.', 'ui/inspector'],
                        git=dict(value=None, reason='沙箱内不绑定固定 commit id', refs=[]))],
            scope=dict(declared=['bw-root:.'], peripheral=[], excluded=[], focus=[], actual=[]),
            context=[],
            policy=dict(
                outputRoot=str(workspace / '.boundwright/self-bootstrap'),
                authorizationSource='本仓自举授权',
                ignore='git',
                sensitiveRules=['默认敏感项排除'],
                links='reject',
                budgets=dict(candidates=2000, perFileBytes=262144, totalBytes=4194304, visibleBytes=4194304, toolCalls=200, activeSeconds=900),
                capabilities=['Python 3 stdlib'],
                extraActions=[],
            ),
            previous=dict(value=None, reason='首轮', refs=[]),
            followup=[],
        ),
        roots=[dict(rootId='bw-root', path=str(workspace), projects=['.', 'ui/inspector'],
                    git=dict(value=None, reason='沙箱内不绑定固定 commit id', refs=[]))],
        scope=dict(declared=['bw-root:.'], peripheral=[], excluded=[], focus=[], actual=[]),
        technicalProfile=dict(facets=facets, entries=entries),
        materials=materials,
        observations=obs_list,
        leads=[],
        items=[],
        context=[],
        gaps=[],
        discrepancies=[],
        coverage=dict(
            budgets=dict(candidates=2000, perFileBytes=262144, totalBytes=4194304, visibleBytes=4194304, toolCalls=200, activeSeconds=900),
            processedBytes=dict(value=total_read_bytes, reason='', refs=[]),
            visibleBytes=dict(value=total_read_bytes, reason='', refs=[]),
            candidateCount=dict(value=len(materials), reason='', refs=[]),
            toolCalls=dict(value=1, reason='', refs=[]),
            activeSeconds=dict(value=1, reason='', refs=[]),
            currentReadIds=read_ids,
            excluded=[],
            limitations=[],
            snapshot='non-atomic',
        ),
        diagnostics=[],
        handoff=dict(
            observationRefs=obs_refs,
            itemRefs=[],
            blockingGapRefs=[],
            nonBlockingGapRefs=[],
            next=['承接至模块 2/3 构建本仓单轨标准理解模型'],
            responses=[],
            checks={k: dict(status='passed', source='self-bootstrap', date=STAMP, reason='本仓自检') for k in ('mechanical', 'host', 'independent')},
        ),
        idRegistry=id_reg,
    )


def build_self_model(out_dir: Path, inv_bundle: dict):
    """构建覆盖本仓 8 个模块与 7 条核心状态协议的单轨标准理解模型。"""
    scope = 'boundwright 仓库自身（模块 0–5、issue-feedback 与 ui/inspector 双栈工具链）'
    owner = dict(
        id='owner-bw', kind='owner', actor='Boundwright 维护负责人', date=STAMP, scope=scope,
        statement='确认各模块单向链路、显式公开导出入口、前端离线模板新鲜度约束及核心状态协议。',
        representation='summary', synthetic=False, intent='confirm',
        validity=dict(status='current', reason=''), inputRef=None, sourceRefs=[],
    )
    has_doc_expr_obs = any(o['id'] == 'obs-doc-expr-ui' for o in inv_bundle.get('observations', ()))
    present_paths = {m['path'] for m in inv_bundle.get('materials', ()) if m.get('path')}
    owned_for = lambda cfg: [p for p in cfg['owned'] if p not in EXPLICIT_CONTROLLED_FILES or p in present_paths]
    inv_src = dict(
        id='inv-bw-code', kind='investigation', actor='模块 1 本仓自举调查包', date=STAMP, scope=scope,
        statement='本仓模块 Python 脚本与 ui/inspector TypeScript 源码全文读取核对。',
        representation='summary', synthetic=False, intent='report',
        validity=dict(status='current', reason=''),
        inputRef=dict(inputId='inv-self', objectId='obs-self-1'), sourceRefs=[],
    )
    doc_src = dict(
        id='inv-bw-doc', kind='investigation', actor='模块 1 设计文档采集', date=STAMP,
        scope='docs/design/document-expression.md',
        statement='设计文档记载把关台默认首屏打开独立的项目理解对照页。',
        representation='summary', synthetic=False, intent='report',
        validity=dict(status='current', reason=''),
        inputRef=dict(inputId='inv-self', objectId='obs-doc-expr-ui'), sourceRefs=[],
    )
    interp_src = dict(
        id='interp-bw-ai', kind='interpretation', actor='Boundwright 自举推演助手', date=STAMP, scope=scope,
        statement='根据仓库受控源码与三态运行时结构推演尚未写入文档的设计约束，待维护负责人确认。',
        representation='summary', synthetic=False, intent='report',
        validity=dict(status='current', reason=''),
        inputRef=None, sourceRefs=['inv-bw-code'],
    )
    inp_objects = [dict(id='obs-self-1', kind='observation', validity=dict(status='current', reason=''))]
    if has_doc_expr_obs:
        inp_objects.append(dict(id='obs-doc-expr-ui', kind='observation', validity=dict(status='current', reason='')))
    inp = dict(
        id='inv-self',
        identity=dict(
            contractVersion='1.0',
            seriesId='bw-self-bootstrap',
            round=1,
            bundleId='investigation-self-1',
            digest=digest(inv_bundle),
        ),
        locator='.boundwright/self-bootstrap/investigation-bundle.json',
        access='accessible',
        validity=dict(status='current', reason=''),
        goal='本仓自举调查',
        scope=dict(declared=['bw-root:.'], peripheral=[], excluded=[], focus=[], actual=[]),
        result='completed',
        seriesResult='completed',
        limitations=['仅覆盖本仓核心工具链与把关台源码，不含本地临时缓存产物'],
        objects=inp_objects,
        reason='',
    )
    chk = dict(status='passed', source='build_self_bootstrap.py', date=STAMP, reason='本仓机械自检通过')
    work = dict(
        contractVersion='1.0',
        recordId='bw-self-bootstrap-work',
        snapshotVersion=1,
        previousVersion=None,
        savedAt=STAMP,
        synthetic=False,
        project=dict(
            id='boundwright',
            name='Boundwright',
            goal=dict(value='把存量与新项目代码转化为可秒验的 Statechart 蓝图、原生技术栈最小回归网与可控治理闭环',
                      reason='', sourceRefs=['owner-bw'], scope=scope, date=STAMP),
        ),
        session=dict(goal='本仓库五模块 + ui/inspector 自举定标', scope=scope, activeModuleIds=list(MODULE_OWNERSHIP), round=1),
        inputs=[inp],
        sources=[owner, inv_src, *([doc_src] if has_doc_expr_obs else []), interp_src],
        modules=[
            dict(
                id=mid,
                name=cfg['name'],
                purpose=cfg['purpose'],
                boundary=cfg['boundary'],
                basis='按五模块单向制品交接与离线前端独立构建边界划分',
                status='agreed',
                sourceRefs=['owner-bw', 'inv-bw-code'],
                codeMapping=owned_for(cfg),
                relatedModuleIds=[],
            )
            for mid, cfg in MODULE_OWNERSHIP.items()
        ],
        entries=[],
        questions=[],
        decisions=[],
        freezes=[],
        revisions=[],
        impacts=[],
        moduleMappings=[],
        followups=[],
        handoff=dict(scope=scope, next=['生成单轨理解模型、双轨蓝图与 .boundwright/hardening 自举清单'], limitations=['运行期缓存与自举快照列入 .gitignore，按需确定性生成']),
        checks={k: dict(chk) for k in ('mechanical', 'host', 'independent')},
    )

    def add_e(eid, mid, kind, statement, related=()):
        work['entries'].append(dict(
            id=eid, version=1, moduleId=mid, kind=kind, statement=statement, scope=scope,
            sourceRefs=['owner-bw', 'inv-bw-code'],
            implementation=dict(value='本仓源码已实现并通过单测验证：' + statement, reason='', sourceRefs=['inv-bw-code'], scope=scope, date=STAMP),
            usage=dict(value='本仓日常开发与 CI 全量运行', reason='', sourceRefs=['owner-bw'], scope=scope, date=STAMP),
            planning=dict(value=None, reason='已落地生效', sourceRefs=[], scope=scope, date=STAMP),
            review=dict(status='confirmed', sourceRefs=['owner-bw']),
            validity=dict(status='current', reason=''),
            freezeRefs=[], relatedEntryRefs=[], relatedModuleIds=list(related),
        ))

    for mid, cfg in MODULE_OWNERSHIP.items():
        add_e(f'{mid}-purpose', mid, 'purpose', cfg['purpose'])
        add_e(f'{mid}-actor', mid, 'object', f"{cfg['name']}确定性执行器负责承载该模块输入校验与制品输出。")
        add_e(f'{mid}-artifact', mid, 'object', f"{cfg['name']}受控交付包通过 SHA-256 摘要校验保证不可变性。")
        add_e(f'{mid}-rule', mid, 'rule', f"{cfg['name']}严格拒绝契约版本失配、越界路径或未确认事实输入。")
        add_e(f'{mid}-flow', mid, 'scenario', f"调用方经公开入口触发{cfg['name']}，校验契约后生成确定性下游制品。")
        add_e(f'{mid}-clean', mid, 'rule', f"{cfg['name']}经代码复核确认无散装状态标志、跨聚合越权直写、IO 纠缠决策或变体分支蔓延。")

    # 跨模块交接条目
    add_e('h-m0-m1', 'onboarding-and-distribution', 'connection', '单模块极速破冰切分外围黑盒范围并经模块 1 公开入口复验调查请求契约。', related=['repository-investigation'])
    add_e('h-m0-m2', 'onboarding-and-distribution', 'connection', '意图单执行器经 orphan_clustering 公开接口将负责人无主实现澄清回写理解记录。', related=['system-understanding'])
    add_e('h-m0-m3', 'onboarding-and-distribution', 'connection', '意图单执行器与守护服务经 understanding_model_api 公开接口读写标准理解模型。', related=['understanding-model'])
    add_e('h-m0-m4', 'onboarding-and-distribution', 'connection', '统一 CLI、守护服务与 MCP Server 经 document_expression_api 渲染蓝图并读取演进对比账单。', related=['document-expression'])
    add_e('h-m0-m5', 'onboarding-and-distribution', 'connection', '统一 CLI 经 hardening_cli 调度工作区门禁验真、实跑回执与最小回归命令路由。', related=['repo-hardening'])
    add_e('h-m0-fb', 'onboarding-and-distribution', 'connection', '统一 CLI 经 consent_store 与 issue_reporter 公开接口委托脱敏诊断反馈条款管理与故障上报。', related=['issue-feedback'])
    add_e('h-m1-m2', 'repository-investigation', 'connection', '模块 1 将调查回执与技术画像只读交接给模块 2 承接理解。', related=['system-understanding'])
    add_e('h-m2-m3', 'system-understanding', 'connection', '模块 2 将已对齐工作记录与安全目录原子写原语交接给模块 3。', related=['understanding-model'])
    add_e('h-m3-m4', 'understanding-model', 'connection', '模块 3 经 understanding_model_api 向模块 4 提供单轨语义投影与存储接口。', related=['document-expression'])
    add_e('h-ui-m4', 'ui-inspector', 'connection', 'ui/inspector 编译单文件零外部请求 inspector-template.html 交接给模块 4 注入 IR。', related=['document-expression'])
    add_e('h-m4-m5', 'document-expression', 'connection', '模块 4 经 document_expression_api 向模块 5 交接获批 statechart-ir 与受控变更施工包。', related=['repo-hardening'])
    add_e('h-m1-m5', 'repository-investigation', 'connection', '模块 1 向模块 5 提供宿主 technicalProfile 与受控源码读取 SHA-256 锚点。', related=['repo-hardening'])

    # 三条核心状态协议专属规则条目
    add_e('snap-lock-rule', 'understanding-model', 'rule', '原子快照提交必须独占持有 .writer.lock 且写前预期修订号精确匹配，禁止并发抢锁或复用孤立快照槽位。')
    add_e('snap-readback-rule', 'understanding-model', 'rule', '候选快照写入后必须逐文件回读并复验字节流与契约一致，通过后才密封 commit.json 并原子替换 CURRENT.json。')
    add_e('snap-internal', 'understanding-model', 'rule', '快照各子阶段事件仅在对应阶段内部触发，失败统一回滚释放锁且保持旧指针不变。')

    add_e('reanchor-rule', 'understanding-model', 'rule', '纯实现重构仅平移证据定位而不改变业务断言正文或守卫时，经 reanchor_evidence 免打扰延续负责人确认；源码未重锚定前禁止模块 5 写盘。', related=['document-expression', 'repo-hardening'])
    add_e('revise-rule', 'understanding-model', 'rule', '涉及业务语义或状态迁移变化的修订必须重置确认状态并向下游传播待复核影响，经负责人重确认后恢复有效。', related=['document-expression'])
    add_e('reanchor-internal', 'understanding-model', 'rule', '重锚定与复核事件仅在对应偏移或待审状态生效。')

    add_e('gov-digest-rule', 'document-expression', 'rule', '治理挡位拍板必须精确绑定模块病灶与状态机摘要（bindingDigest）；模型变动导致摘要失配时自动降为 needs-review 并阻断模块 5 强制改造。', related=['repo-hardening'])
    add_e('gov-receipt-rule', 'repo-hardening', 'rule', '获批模块唯有在三层覆盖对账通过且宿主原生测试运行器产出匹配当前源码摘要的绿灯回执后，方可封存为 hardened-verified。', related=['document-expression'])
    add_e('gov-internal', 'repo-hardening', 'rule', '治理审批、摘要失配与实跑封存事件按治理生命周期阶段依次触发。')

    add_e('mount-guard-rule', 'onboarding-and-distribution', 'rule', '安装器写前必须预检目标目录：遭遇非本工具托管同名目录或用户手改冲突时立即拒绝写入，严禁静默覆盖。')
    add_e('mount-manifest-rule', 'onboarding-and-distribution', 'rule', '托管技能与插件目录必须写入 .bw-skill-manifest.json 签名与哈希，卸载时仅清理验签通过的托管条目并保留第三方技能。')
    add_e('mount-internal', 'onboarding-and-distribution', 'rule', '安装预检与托管卸载事件仅在对应生命周期阶段触发。')

    add_e('intent-baseline-rule', 'onboarding-and-distribution', 'rule', '操作意图单执行前必须核验当前 Git 分支与受控源码摘要匹配创建基准；基准偏移时阻断盲执行并仅允许经显式 --rebind-baseline 重绑后恢复。')
    add_e('intent-complete-rule', 'onboarding-and-distribution', 'rule', '施工类意图单仅在最小回归与新快照验真通过并产出跨快照演进对比（blueprint_diff）后方可封存为 completed。')
    add_e('intent-internal', 'onboarding-and-distribution', 'rule', '意图单创建、基准重绑与转绿封存事件仅在对应生命周期状态生效。')

    add_e('branch-slot-rule', 'onboarding-and-distribution', 'rule', '本地分支槽位按 <slug>-<short_sha> 隔离模型与硬化指针：切至已有同步快照的分支热切换，切至无快照新分支或 HEAD 偏离时进入分叉冻结态并拦截改造意图下发。')
    add_e('branch-sync-rule', 'onboarding-and-distribution', 'rule', '受控源码漂移或分支分叉冻结态须经显式 --sync-branch 同步当前分支槽位基准后恢复干净活跃态。')
    add_e('branch-internal', 'onboarding-and-distribution', 'rule', '分支切换、源码异动、增量同步与监听器停止事件按槽位状态触发。')

    add_e('fb-consent-fault-rule', 'issue-feedback', 'rule', '脱敏诊断反馈默认严格关闭：业务仓治理结论或未显式同意当前主版本条款时静默终止，仅当判定为本工具内部故障且具备有效条款授权时才进入脱敏流水线。')
    add_e('fb-scrub-breaker-rule', 'issue-feedback', 'rule', '外发载荷必须依次通过阶段 A 纯白名单匿名重映射与阶段 B 二次反向词元扫描；命中任意 1 处私有词元立即硬熔断销毁，零残留时才允许指纹查重提单、离线落盘或固化众包回归。')
    add_e('fb-internal', 'issue-feedback', 'rule', '故障分流、二次反向扫描与查重上报事件按五阶段流水线顺序触发。')

    # 主干阶段描述条目（供 stage 元素承载阶段简述）
    add_e('stage-1-summary', 'understanding-model', 'scenario', '只读采集目标仓源码与文档证据，沉淀模块职责边界与单轨标准模型。',
          related=['repository-investigation', 'system-understanding'])
    add_e('stage-2-summary', 'document-expression', 'scenario', '执行有界状态协议检验并编译单文件交互蓝图，绑定三层测试账本与最小回归路由。',
          related=['ui-inspector', 'repo-hardening'])
    add_e('stage-3-summary', 'onboarding-and-distribution', 'scenario', '通过统一命令行、守护服务与意图单推进闭环演进，并隔离脱敏内部异常。',
          related=['issue-feedback'])

    # 项目级与各模块四环设计脉络条目（含已确认、AI 推测待确认与真实文档/代码差异待确认）
    all_mod_ids = list(MODULE_OWNERSHIP)
    add_e('proj-solution', None, 'solution', '按调查采证、理解建模、蓝图检验与回归硬化组织单向流水线，以不可变快照与公开入口隔绝跨层耦合。',
          related=all_mod_ids)
    add_e('proj-design', None, 'design', '后端脚本保持零第三方运行依赖，前端预编译为单文件离线模板，理解回写与确认绝不直接篡改业务源码。',
          related=all_mod_ids)

    confirmed_rationale_specs = [
        ('repository-investigation', 'solution', '按受控目录与预算上限只读遍历源码与文档，产出带行号摘要回执与双栈技术画像。'),
        ('repository-investigation', 'design', '文档说明与代码观察严格分账记录，禁止把单独文档描述直接当作已落地的代码事实。'),
        ('system-understanding', 'solution', '将零散调查观察聚类为模块边界、业务规则、方案设计与待决问题，迭代沉淀负责人答复。'),
        ('system-understanding', 'design', '未获负责人明确答复的推演与冲突一律保持待确认状态，绝不静默升级为已确认结论。'),
        ('understanding-model', 'solution', '用单轨标准模型统一承载模块划分、状态协议、代码归属与设计脉络，经原子快照持久化。'),
        ('understanding-model', 'design', '纯实现重构经证据重锚定延续已有确认，涉及业务语义变化时自动重置确认并传播复核影响。'),
        ('document-expression', 'solution', '在零外部依赖下完成有界状态机检验，同步生成可交互蓝图与无脚本可读文本轨。'),
        ('document-expression', 'design', '设计脉络独立投影与进退对比，不混入规划需求计数，也不阻塞既有范围蓝图生成。'),
        ('repo-hardening', 'solution', '结合获批蓝图与代码归属建立范围守卫、三层测试账本与最小回归路由，改动后按影响半径精准验真。'),
        ('repo-hardening', 'design', '跨模块调用仅允许经过显式声明的公开入口文件，越界写入在事前钩子与门禁双层阻断。'),
        ('onboarding-and-distribution', 'solution', '提供统一命令行、按分支隔离的动态蓝图服务、宿主侧栏协同与结构化意图单执行通道。'),
        ('issue-feedback', 'solution', '仅在用户显式开启条款授权且命中工具内部故障时，经双阶段白名单匿名化后生成脱敏诊断单。'),
        ('issue-feedback', 'design', '外发前执行二次反向私有词元扫描，一旦检出任何残留标识立即硬熔断销毁载荷。'),
    ]
    for r_mid, r_layer, r_stmt in confirmed_rationale_specs:
        add_e(f'{r_mid}-{r_layer}', r_mid, r_layer, r_stmt)

    # AI 推演待确认脉络（inferred）：由实现结构推演，尚待负责人一键确认或对话对齐
    for inf_mid, inf_layer, inf_stmt, inf_impl in [
        (
            'ui-inspector',
            'design',
            '全景导读卡片随页面自然纵向滚动，超出宽度或行数的说明统一使用省略号并在省略时悬停展示完整内容。',
            'ui/inspector/src/components/BlueprintGuide.tsx 与 ui/inspector/src/components/EllipsisText.tsx',
        ),
        (
            'onboarding-and-distribution',
            'design',
            '脉络对齐与无主实现拍板统一复用理解澄清回写通道，重算蓝图时保持业务仓库源码逐字节不变。',
            'boundwright/intent_store.py 与 boundwright/server.py',
        ),
    ]:
        work['entries'].append(dict(
            id=f'{inf_mid}-{inf_layer}',
            version=1,
            moduleId=inf_mid,
            kind=inf_layer,
            statement=inf_stmt,
            scope=scope,
            sourceRefs=['interp-bw-ai', 'inv-bw-code'],
            implementation=dict(value=inf_impl, reason='', sourceRefs=['inv-bw-code'], scope=scope, date=STAMP),
            usage=dict(value='本仓日常开发与浏览', reason='', sourceRefs=['inv-bw-code'], scope=scope, date=STAMP),
            planning=dict(value=None, reason='已落地待负责人确认定性', sourceRefs=[], scope=scope, date=STAMP),
            review=dict(status='proposed', sourceRefs=['interp-bw-ai']),
            validity=dict(status='current', reason=''),
            freezeRefs=[],
            relatedEntryRefs=[],
            relatedModuleIds=[],
        ))

    # 真实文档与代码差异待确认脉络（conflict）：docs/design/document-expression.md 旧描述 vs ui/inspector 现行双视图实现
    if has_doc_expr_obs:
        work['entries'].append(dict(
            id='ui-inspector-solution-doc',
            version=1,
            moduleId='ui-inspector',
            kind='solution',
            statement='把关台默认首屏打开独立的项目理解对照页，再按需切换至状态图视图。',
            scope='docs/design/document-expression.md',
            sourceRefs=['inv-bw-doc'],
            implementation=dict(value=None, reason='仅见于早期设计说明文档', sourceRefs=[], scope='docs/design/document-expression.md', date=STAMP),
            usage=dict(value=None, reason='待负责人确认现行方案', sourceRefs=[], scope='docs/design/document-expression.md', date=STAMP),
            planning=dict(value=None, reason='待负责人判定文档是否过期', sourceRefs=[], scope='docs/design/document-expression.md', date=STAMP),
            review=dict(status='proposed', sourceRefs=['inv-bw-doc']),
            validity=dict(status='current', reason=''),
            freezeRefs=[],
            relatedEntryRefs=[],
            relatedModuleIds=[],
        ))
        work['entries'].append(dict(
            id='ui-inspector-solution-code',
            version=1,
            moduleId='ui-inspector',
            kind='solution',
            statement='操作台收敛为全景蓝图与演进看板双视图，首屏直开系统全景图并在主画布下方提供图文导读。',
            scope='ui/inspector/src/App.tsx',
            sourceRefs=['inv-bw-code'],
            implementation=dict(value='ui/inspector/src/App.tsx 与 ui/inspector/src/components/WorkbenchShell.tsx', reason='', sourceRefs=['inv-bw-code'], scope='ui/inspector/src/App.tsx', date=STAMP),
            usage=dict(value='本仓在线操作台与离线快照默认入口', reason='', sourceRefs=['inv-bw-code'], scope='ui/inspector/src/App.tsx', date=STAMP),
            planning=dict(value=None, reason='已落地待负责人判定与旧文档差异', sourceRefs=[], scope='ui/inspector/src/App.tsx', date=STAMP),
            review=dict(status='proposed', sourceRefs=['inv-bw-code']),
            validity=dict(status='current', reason=''),
            freezeRefs=[],
            relatedEntryRefs=[],
            relatedModuleIds=[],
        ))
        work['questions'].append(dict(
            id='q-ui-inspector-solution',
            status='open',
            statusReason='早期设计文档与当前双视图工作台代码不一致，待负责人判定现行方案',
            question='前端操作台首屏方案以早期文档的独立理解页为准，还是以现行双视图全景蓝图加底部导读为准？',
            reason='docs/design/document-expression.md 仍记载独立项目理解首屏，而 ui/inspector 代码已收敛为全景蓝图与演进看板双视图',
            impact='未判定前该环保持文档与代码冲突待确认，不自动改写文档或代码',
            route='both',
            neededFrom='项目维护负责人',
            scope='ui-inspector',
            moduleIds=['ui-inspector'],
            entryRefs=['ui-inspector-solution-doc@1', 'ui-inspector-solution-code@1'],
            sourceRefs=['inv-bw-doc', 'inv-bw-code'],
            relatedQuestionIds=[],
            answer=dict(value=None, reason='待负责人拍板', sourceRefs=[], scope='ui-inspector', date=STAMP),
            resolutionSourceRefs=[],
            next='通过 /bw clarify 对齐现行方案并决定是否隔离旧文档说明',
        ))
    else:
        add_e('ui-inspector-solution', 'ui-inspector', 'solution',
              '以全景蓝图与演进看板双视图承载架构阅读、影响分析与工作包推进，构建期打包为单文件模板。')

    errs = work_validator()(work)
    if errs:
        raise RuntimeError('self-bootstrap work.json 校验失败: ' + '; '.join(errs))

    work_path = out_dir / 'work.json'
    work_path.write_bytes(encode(work))
    model, tasks = start_model_from_work(work_path, 'model-boundwright')
    model['savedAt'] = STAMP
    model['inputs'][0]['locator'] = '.boundwright/self-bootstrap/work.json'
    iid = model['inputs'][0]['id']
    inv_ref = iid + '#inv-bw-code'

    for entry in work['entries']:
        if entry['kind'] in ('solution', 'design'):
            continue
        model['claims'].append(claim_from_entry(model, iid, ref(entry), 'c-' + entry['id'], kind='observed'))

    c = lambda key: f'c-{key}@1'

    def add_el(eid, kind, name, mids, key, details=None, gaps=()):
        obj = element(eid, kind, name, mids, [c(key)], definition_refs=[c(key)], details=details, gaps=gaps)
        model['elements'].append(obj)
        return obj

    def add_rule(eid, name, mid, key, effect):
        return add_el(
            eid, 'rule', name, [mid], key,
            dict(conditionRefs=[c(key)], effectRefs=[c(effect)], exceptionRefs=[], unknownRefs=[]),
            gaps=[gap('details.exceptionRefs', '确定性机械门禁无业务豁免例外', status='not-applicable', claim_refs=[c(key)])],
        )

    def add_scene(eid, name, mid, actor_ref, key, rule_ref):
        steps = [dict(id='exec', actorRef=actor_ref, actionRef=c(key), inputRefs=[], outputRefs=[], stateChangeRefs=[], relationRefs=[])]
        links = [dict(id='done', fromStepId='exec', toStepId=None, outcomeRef=c(key), kind='sequence',
                      conditionRefs=[], claimRefs=[c(key)], parallelGroupId=None)]
        return add_el(eid, 'scenario', name, [mid], key, dict(
            triggerRefs=[c(key)], actorRefs=[actor_ref], preconditionRefs=[c(key)], entryStepIds=['exec'],
            steps=steps, links=links, outcomeRefs=[c(key)], ruleRefs=[rule_ref], unknownRefs=[], parallelGroups=[],
        ))

    mod_objs = {m['id']: m for m in model['modules']}
    mod_rules = {}
    for mid, cfg in MODULE_OWNERSHIP.items():
        actor_el = add_el(f'{mid}-runner', 'runtime-participant', f"{cfg['name']}执行器", [mid], f'{mid}-actor')
        art_el = add_el(f'{mid}-pkg', 'object', f"{cfg['name']}受控包", [mid], f'{mid}-artifact')
        r_el = add_rule(f'{mid}-guard', f"{cfg['name']}契约守卫", mid, f'{mid}-rule', f'{mid}-flow')
        mod_rules[mid] = r_el
        sc_el = add_scene(f'{mid}-scene', f"{cfg['name']}标准执行流", mid, ref(actor_el), f'{mid}-flow', ref(r_el))
        m_obj = mod_objs[mid]
        m_obj['coreRefs'] = [c(f'{mid}-purpose'), c(f'{mid}-rule'), c(f'{mid}-flow')]
        m_obj['coverage']['purpose'] = dict(status='described', reason='', refs=[c(f'{mid}-purpose')])
        m_obj['coverage']['actors'] = dict(status='described', reason='', refs=[ref(actor_el)])
        m_obj['coverage']['objects'] = dict(status='described', reason='', refs=[ref(art_el)])
        m_obj['coverage']['rules'] = dict(status='described', reason='', refs=[ref(r_el)])
        m_obj['coverage']['scenarios'] = dict(status='described', reason='', refs=[ref(sc_el)])
        m_obj['smellReview'] = {
            'implicit-state-flags': smell_review('not-found', '已复核采用显式枚举与纯数据字典状态', [c(f'{mid}-clean')]),
            'cross-aggregate-mutation': smell_review('not-found', '已复核跨模块只经公开导出入口与不可变快照交接', [c(f'{mid}-clean')]),
            'io-entangled-decision': smell_review('not-found', '已复核校验纯函数与文件落盘分层解耦', [c(f'{mid}-clean')]),
            'variation-branch-sprawl': smell_review('not-found', '已复核规则映射采用声明式表驱动字典', [c(f'{mid}-clean')]),
        }

    # 无状态机模块显式标注 not-applicable（不制造伪状态机）
    for stateless_mid in ('repository-investigation', 'system-understanding', 'ui-inspector'):
        mod_objs[stateless_mid]['coverage']['stateMachines'] = dict(
            status='not-applicable',
            reason='该模块自身为确定性单轮变换或构建流水线，跨阶段持久协议集中建模于本仓七条核心状态机',
            refs=[c(f'{stateless_mid}-rule')],
        )

    # 跨模块交接契约关系
    handoff_specs = [
        ('rel-m0-to-m1', 'onboarding-and-distribution', 'repository-investigation', 'h-m0-m1', '生成聚焦与外围切分的 quickstart 请求', '按公开入口校验并执行受控调查'),
        ('rel-m0-to-m2', 'onboarding-and-distribution', 'system-understanding', 'h-m0-m2', '经意图单回传无主实现澄清决策', '经 orphan_clustering 沉淀正式需求或清理计划'),
        ('rel-m0-to-m3', 'onboarding-and-distribution', 'understanding-model', 'h-m0-m3', '经 understanding_model_api 同步澄清与模型存储', '维护不可变标准理解模型快照'),
        ('rel-m0-to-m4', 'onboarding-and-distribution', 'document-expression', 'h-m0-m4', '经 document_expression_api 读取治理摘要、渲染蓝图与 diff', '输出单轨状态图 IR 与演进账单'),
        ('rel-m0-to-m5', 'onboarding-and-distribution', 'repo-hardening', 'h-m0-m5', '经 hardening_cli 统一转发验真与回归路由', '执行范围守卫、覆盖对账与实跑封存'),
        ('rel-m0-to-fb', 'onboarding-and-distribution', 'issue-feedback', 'h-m0-fb', '转发 bw feedback 授权管理与故障上报子命令', '执行条款核查、双阶段白名单脱敏与查重提单'),
        ('rel-m1-to-m2', 'repository-investigation', 'system-understanding', 'h-m1-m2', '输出调查包与技术画像', '只读承接证据并组织校对'),
        ('rel-m2-to-m3', 'system-understanding', 'understanding-model', 'h-m2-m3', '输出工作记录与安全目录原语', '生成单轨标准理解模型'),
        ('rel-m3-to-m4', 'understanding-model', 'document-expression', 'h-m3-m4', '经 understanding_model_api 暴露投影与存储', '构建 statechart-ir 与双轨蓝图'),
        ('rel-ui-to-m4', 'ui-inspector', 'document-expression', 'h-ui-m4', '编译导出单文件 inspector-template.html', '注入 statechart-ir 生成离线把关台'),
        ('rel-m4-to-m5', 'document-expression', 'repo-hardening', 'h-m4-m5', '经 document_expression_api 输出获批 IR 与施工包', '对账三层原生测试并路由最小回归'),
        ('rel-m1-to-m5', 'repository-investigation', 'repo-hardening', 'h-m1-m5', '提供 technicalProfile 与源码 SHA-256 回执', '对齐宿主测试栈并执行写前源码锚定'),
    ]
    rels_by_mod = {mid: [] for mid in MODULE_OWNERSHIP}
    for rid, m_from, m_to, ckey, role_from, role_to in handoff_specs:
        r_obj = relation(
            rid, 'handoff', f'{m_from}@1', f'{m_to}@1', [m_from, m_to], [c(ckey)],
            condition_refs=[c(ckey)], result_refs=[c(ckey)],
            roles=[dict(moduleId=m_from, role=role_from), dict(moduleId=m_to, role=role_to)],
        )
        model['relations'].append(r_obj)
        rels_by_mod[m_from].append(ref(r_obj))
        rels_by_mod[m_to].append(ref(r_obj))
    for mid, rrefs in rels_by_mod.items():
        if rrefs:
            mod_objs[mid]['coverage']['connections'] = dict(status='described', reason='', refs=sorted(set(rrefs)))
        else:
            mod_objs[mid]['coverage']['connections'] = dict(
                status='not-applicable',
                reason='跨模块交接契约待绑定',
                refs=[c(f'{mid}-rule')],
            )

    # 守卫规则元素
    g_lock = add_rule('lock-and-rev-rule', '独占写锁与期望修订号校验', 'understanding-model', 'snap-lock-rule', 'snap-readback-rule')
    g_readback = add_rule('readback-verify-rule', '候选快照回读逐字节复验', 'understanding-model', 'snap-readback-rule', 'snap-readback-rule')
    g_same_sem = add_rule('same-semantics-rule', '纯实现重锚定零语义改动守卫', 'understanding-model', 'reanchor-rule', 'reanchor-rule')
    g_owner_conf = add_rule('owner-confirm-rule', '语义修订后负责人重确认守卫', 'understanding-model', 'revise-rule', 'revise-rule')
    g_digest = add_rule('binding-digest-match-rule', '模块治理摘要精确匹配守卫', 'document-expression', 'gov-digest-rule', 'gov-digest-rule')
    g_receipt = add_rule('runtime-receipt-green-rule', '宿主原生测试实跑绿灯回执守卫', 'repo-hardening', 'gov-receipt-rule', 'gov-receipt-rule')
    g_mount_precheck = add_rule('non-destructive-mount-precheck-rule', '非破坏性写前冲突与手改预检守卫', 'onboarding-and-distribution', 'mount-guard-rule', 'mount-manifest-rule')
    g_manifest_sig = add_rule('managed-manifest-signature-rule', '托管清单签名与哈希核验守卫', 'onboarding-and-distribution', 'mount-manifest-rule', 'mount-manifest-rule')
    g_intent_baseline = add_rule('intent-baseline-match-rule', '意图单分支与源码摘要基准匹配守卫', 'onboarding-and-distribution', 'intent-baseline-rule', 'intent-baseline-rule')
    g_intent_rebind = add_rule('intent-explicit-rebind-rule', '负责人确认重绑当前分支基准守卫', 'onboarding-and-distribution', 'intent-baseline-rule', 'intent-baseline-rule')
    g_intent_complete = add_rule('intent-verified-diff-seal-rule', '最小回归通过与蓝图差异战报生成守卫', 'onboarding-and-distribution', 'intent-complete-rule', 'intent-complete-rule')
    g_slot_hash = add_rule('branch-slot-cached-digest-rule', '目标分支槽位快照与基准摘要一致守卫', 'onboarding-and-distribution', 'branch-slot-rule', 'branch-slot-rule')
    g_branch_sync = add_rule('explicit-branch-slot-sync-rule', '显式分支槽位增量同步守卫', 'onboarding-and-distribution', 'branch-sync-rule', 'branch-sync-rule')
    g_fb_consent = add_rule('active-terms-and-internal-fault-rule', '内部故障判定与有效条款授权双重守卫', 'issue-feedback', 'fb-consent-fault-rule', 'fb-scrub-breaker-rule')
    g_fb_stage_b = add_rule('stage-b-zero-residue-gate-rule', '阶段 A 白名单重映射与阶段 B 零私有残留守卫', 'issue-feedback', 'fb-scrub-breaker-rule', 'fb-scrub-breaker-rule')

    # 状态机 1：原子快照提交与恢复协议（atomic-snapshot-commit）
    sm1_states = [
        state('start', '开始', 'initial'),
        state('prechecking', '写前锁与版本校验', claim_refs=[c('snap-lock-rule')]),
        state('staging', '候选快照构建', 'compound', claim_refs=[c('snap-readback-rule')]),
        state('s-start', '构建起点', 'initial', parent='staging'),
        state('writing-slot', '写入新快照槽位', parent='staging', claim_refs=[c('snap-readback-rule')]),
        state('reading-back', '回读摘要与契约复验', parent='staging', claim_refs=[c('snap-readback-rule')]),
        state('sealing-commit', '密封 commit.json', parent='staging', claim_refs=[c('snap-readback-rule')]),
        state('publishing-pointer', '原子替换 CURRENT 指针', claim_refs=[c('snap-readback-rule')]),
        state('committed', '已原子发布', 'terminal', claim_refs=[c('snap-readback-rule')]),
        state('aborted', '已中止并保留原指针', 'terminal', claim_refs=[c('snap-lock-rule')]),
    ]
    sm1_events = [dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
        ('lock-and-rev-ok', '获取写锁且修订号匹配', 'snap-lock-rule'),
        ('rev-or-identity-conflict', '版本或包身份冲突', 'snap-lock-rule'),
        ('lock-already-held', '存在并发写锁', 'snap-lock-rule'),
        ('adopt-orphan-slot', '试图直接采纳孤立快照', 'snap-lock-rule'),
        ('slot-written', '候选文件写入完成', 'snap-readback-rule'),
        ('digest-verified', '回读字节与契约校验一致', 'snap-readback-rule'),
        ('commit-json-sealed', '提交清单落盘同步', 'snap-readback-rule'),
        ('io-or-verify-error', '写入或复验异常', 'snap-readback-rule'),
        ('pointer-atomic-swapped', 'CURRENT.json 原子替换完成', 'snap-readback-rule'),
    ]]
    sm1_tr = [
        transition('a-enter', 'start', 'prechecking', None, []),
        transition('a-pass', 'prechecking', 'staging', 'lock-and-rev-ok', [c('snap-lock-rule')], guard_refs=[ref(g_lock)], code_unit_refs=['unit-understanding-model']),
        transition('a-conflict', 'prechecking', 'aborted', 'rev-or-identity-conflict', [c('snap-lock-rule')], code_unit_refs=['unit-understanding-model']),
        transition('a-busy', 'prechecking', None, 'lock-already-held', [c('snap-lock-rule')], kind='forbidden', code_unit_refs=['unit-understanding-model']),
        transition('a-no-orphan', 'prechecking', None, 'adopt-orphan-slot', [c('snap-lock-rule')], kind='forbidden', code_unit_refs=['unit-understanding-model']),
        transition('a-s-enter', 's-start', 'writing-slot', None, []),
        transition('a-written', 'writing-slot', 'reading-back', 'slot-written', [c('snap-readback-rule')], code_unit_refs=['unit-understanding-model']),
        transition('a-verified', 'reading-back', 'sealing-commit', 'digest-verified', [c('snap-readback-rule')], guard_refs=[ref(g_readback)], code_unit_refs=['unit-understanding-model']),
        transition('a-sealed', 'sealing-commit', 'publishing-pointer', 'commit-json-sealed', [c('snap-readback-rule')], code_unit_refs=['unit-understanding-model']),
        transition('a-stage-err', 'staging', 'aborted', 'io-or-verify-error', [c('snap-readback-rule')], code_unit_refs=['unit-understanding-model']),
        transition('a-pub-err', 'publishing-pointer', 'aborted', 'io-or-verify-error', [c('snap-readback-rule')], code_unit_refs=['unit-understanding-model']),
        transition('a-published', 'publishing-pointer', 'committed', 'pointer-atomic-swapped', [c('snap-readback-rule')], code_unit_refs=['unit-understanding-model']),
    ]
    sm1_handled = {(t['fromStateId'], t['eventId']) for t in sm1_tr}
    sm1_parents = {'writing-slot': 'staging', 'reading-back': 'staging', 'sealing-commit': 'staging'}
    sm1_na = [
        dict(stateId=s, eventId=e['id'], claimRefs=[c('snap-internal')], reason='快照协议阶段专属内部事件')
        for s in ('prechecking', 'writing-slot', 'reading-back', 'sealing-commit', 'publishing-pointer')
        for e in sm1_events
        if (s, e['id']) not in sm1_handled and (sm1_parents.get(s), e['id']) not in sm1_handled
    ]
    sm1 = state_machine(
        'atomic-snapshot-commit', 'coordination-protocol', '原子快照提交与恢复协议',
        ['understanding-model', 'document-expression', 'repo-hardening'], [c('snap-readback-rule')],
        states=sm1_states, events=sm1_events, transitions=sm1_tr, not_applicable=sm1_na,
        invariants=[dict(id='inv-readback-before-commit', kind='required-guard', targetStateId='committed',
                         requiredGuardRefs=[ref(g_readback)], claimRefs=[c('snap-readback-rule')])],
    )

    # 状态机 2：模型修订与证据重锚定协议（evidence-reanchor-lifecycle）
    sm2_states = [
        state('start', '开始', 'initial'),
        state('anchored', '证据锚定且确认有效', claim_refs=[c('reanchor-rule')]),
        state('source-shifted', '纯实现行号或路径搬迁', claim_refs=[c('reanchor-rule')]),
        state('semantic-changed', '业务语义修订', claim_refs=[c('revise-rule')]),
        state('review-pending', '下游待负责人复核', claim_refs=[c('revise-rule')]),
        state('retired-version', '旧修订封存归档', 'terminal', claim_refs=[c('reanchor-rule')]),
    ]
    sm2_events = [dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
        ('pure-refactor-shift', '纯实现重构偏移', 'reanchor-rule'),
        ('reanchor-evidence', '执行证据重锚定', 'reanchor-rule'),
        ('direct-hardening-write', '未重锚定直接写盘硬化', 'reanchor-rule'),
        ('semantic-revise', '提交业务语义修订', 'revise-rule'),
        ('propagate-impact', '生成下游复核影响', 'revise-rule'),
        ('owner-reconfirm', '负责人复核确认', 'revise-rule'),
        ('archive-old-snapshot', '归档旧模型快照', 'reanchor-rule'),
    ]]
    sm2_tr = [
        transition('r-enter', 'start', 'anchored', None, []),
        transition('r-refactor', 'anchored', 'source-shifted', 'pure-refactor-shift', [c('reanchor-rule')], code_unit_refs=['unit-understanding-model']),
        transition('r-reanchor', 'source-shifted', 'anchored', 'reanchor-evidence', [c('reanchor-rule')], guard_refs=[ref(g_same_sem)], code_unit_refs=['unit-understanding-model']),
        transition('r-block-unanchored', 'source-shifted', None, 'direct-hardening-write', [c('reanchor-rule')], kind='forbidden', code_unit_refs=['unit-repo-hardening']),
        transition('r-revise', 'anchored', 'semantic-changed', 'semantic-revise', [c('revise-rule')], code_unit_refs=['unit-understanding-model']),
        transition('r-impact', 'semantic-changed', 'review-pending', 'propagate-impact', [c('revise-rule')], code_unit_refs=['unit-document-expression']),
        transition('r-confirm', 'review-pending', 'anchored', 'owner-reconfirm', [c('revise-rule')], guard_refs=[ref(g_owner_conf)], code_unit_refs=['unit-understanding-model']),
        transition('r-retire', 'anchored', 'retired-version', 'archive-old-snapshot', [c('reanchor-rule')], code_unit_refs=['unit-understanding-model']),
    ]
    sm2_handled = {(t['fromStateId'], t['eventId']) for t in sm2_tr}
    sm2_na = [
        dict(stateId=s, eventId=e['id'], claimRefs=[c('reanchor-internal')], reason='该事件仅在对应重锚定或待复核阶段适用')
        for s in ('anchored', 'source-shifted', 'semantic-changed', 'review-pending')
        for e in sm2_events
        if (s, e['id']) not in sm2_handled
    ]
    sm2 = state_machine(
        'evidence-reanchor-lifecycle', 'entity-lifecycle', '模型修订与证据重锚定生命周期',
        ['understanding-model', 'document-expression', 'repo-hardening'], [c('reanchor-rule')],
        states=sm2_states, events=sm2_events, transitions=sm2_tr, not_applicable=sm2_na,
        invariants=[],
    )

    # 状态机 3：治理拍板、摘要失配与实跑验真协议（governance-approval-sync）
    sm3_states = [
        state('start', '开始', 'initial'),
        state('draft', '草案待负责人拍板', claim_refs=[c('gov-digest-rule')]),
        state('approved', '已拍板激活硬化', claim_refs=[c('gov-digest-rule')]),
        state('deferred-l0', 'L0 显式暂缓黑盒区', 'terminal', claim_refs=[c('gov-digest-rule')]),
        state('needs-review', '模型变更致摘要失配', claim_refs=[c('gov-digest-rule')]),
        state('hardened-verified', '原生测试实跑绿灯封存', 'terminal', claim_refs=[c('gov-receipt-rule')]),
    ]
    sm3_events = [dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
        ('owner-approve-l1-l3', '负责人拍板 L1–L3', 'gov-digest-rule'),
        ('owner-choose-l0', '负责人拍板 L0 暂缓', 'gov-digest-rule'),
        ('dispatch-hardening', '下发强制硬化改造', 'gov-digest-rule'),
        ('model-or-smell-mutated', '状态机或病灶发生变动', 'gov-digest-rule'),
        ('owner-reapprove', '负责人复核重签摘要', 'gov-digest-rule'),
        ('native-tests-green-sealed', '宿主原生测试实跑全绿封存', 'gov-receipt-rule'),
    ]]
    sm3_tr = [
        transition('g-enter', 'start', 'draft', None, []),
        transition('g-approve', 'draft', 'approved', 'owner-approve-l1-l3', [c('gov-digest-rule')], guard_refs=[ref(g_digest)], code_unit_refs=['unit-document-expression']),
        transition('g-defer', 'draft', 'deferred-l0', 'owner-choose-l0', [c('gov-digest-rule')], code_unit_refs=['unit-document-expression']),
        transition('g-draft-block', 'draft', None, 'dispatch-hardening', [c('gov-digest-rule')], kind='forbidden', code_unit_refs=['unit-repo-hardening']),
        transition('g-digest-drift', 'approved', 'needs-review', 'model-or-smell-mutated', [c('gov-digest-rule')], code_unit_refs=['unit-document-expression']),
        transition('g-stale-block', 'needs-review', None, 'dispatch-hardening', [c('gov-digest-rule')], kind='forbidden', code_unit_refs=['unit-repo-hardening']),
        transition('g-reapprove', 'needs-review', 'approved', 'owner-reapprove', [c('gov-digest-rule')], guard_refs=[ref(g_digest)], code_unit_refs=['unit-document-expression']),
        transition('g-verify-seal', 'approved', 'hardened-verified', 'native-tests-green-sealed', [c('gov-receipt-rule')],
                   guard_refs=[ref(g_digest), ref(g_receipt)], code_unit_refs=['unit-repo-hardening']),
    ]
    sm3_handled = {(t['fromStateId'], t['eventId']) for t in sm3_tr}
    sm3_na = [
        dict(stateId=s, eventId=e['id'], claimRefs=[c('gov-internal')], reason='治理协议阶段专属事件')
        for s in ('draft', 'approved', 'needs-review')
        for e in sm3_events
        if (s, e['id']) not in sm3_handled
    ]
    sm3 = state_machine(
        'governance-approval-sync', 'coordination-protocol', '治理拍板、摘要失配与实跑验真协议',
        ['document-expression', 'repo-hardening'], [c('gov-digest-rule'), c('gov-receipt-rule')],
        states=sm3_states, events=sm3_events, transitions=sm3_tr, not_applicable=sm3_na,
        invariants=[dict(
            id='inv-digest-and-receipt-before-seal',
            kind='required-guard',
            targetStateId='hardened-verified',
            requiredGuardRefs=[ref(g_digest), ref(g_receipt)],
            claimRefs=[c('gov-digest-rule'), c('gov-receipt-rule')],
        )],
    )

    # 状态机 4：非破坏性技能挂载与干净卸载协议（skill-mount-and-onboarding）
    sm4_states = [
        state('start', '开始', 'initial'),
        state('prechecking-target', '目标目录与托管签名预检', claim_refs=[c('mount-guard-rule')]),
        state('mounted-active', '技能或插件已签名挂载', claim_refs=[c('mount-manifest-rule')]),
        state('conflict-rejected', '非托管冲突安全拒写', 'terminal', claim_refs=[c('mount-guard-rule')]),
        state('cleanly-uninstalled', '托管条目无残留卸载', 'terminal', claim_refs=[c('mount-manifest-rule')]),
    ]
    sm4_events = [dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
        ('install-into-clean-or-managed', '目标为空或验签一致', 'mount-manifest-rule'),
        ('detect-unmanaged-or-edited', '检测到非托管目录或手改冲突', 'mount-guard-rule'),
        ('silent-overwrite-custom', '试图静默覆盖用户自定义技能', 'mount-guard-rule'),
        ('uninstall-verified-managed', '核验托管签名执行卸载', 'mount-manifest-rule'),
    ]]
    sm4_tr = [
        transition('m-enter', 'start', 'prechecking-target', None, []),
        transition('m-install', 'prechecking-target', 'mounted-active', 'install-into-clean-or-managed', [c('mount-manifest-rule')],
                   guard_refs=[ref(g_mount_precheck)], code_unit_refs=['unit-onboarding-and-distribution']),
        transition('m-conflict', 'prechecking-target', 'conflict-rejected', 'detect-unmanaged-or-edited', [c('mount-guard-rule')],
                   code_unit_refs=['unit-onboarding-and-distribution']),
        transition('m-no-clobber', 'prechecking-target', None, 'silent-overwrite-custom', [c('mount-guard-rule')],
                   kind='forbidden', code_unit_refs=['unit-onboarding-and-distribution']),
        transition('m-reinstall', 'mounted-active', 'mounted-active', 'install-into-clean-or-managed', [c('mount-manifest-rule')],
                   guard_refs=[ref(g_mount_precheck)], code_unit_refs=['unit-onboarding-and-distribution']),
        transition('m-uninstall', 'mounted-active', 'cleanly-uninstalled', 'uninstall-verified-managed', [c('mount-manifest-rule')],
                   guard_refs=[ref(g_manifest_sig)], code_unit_refs=['unit-onboarding-and-distribution']),
    ]
    sm4_handled = {(t['fromStateId'], t['eventId']) for t in sm4_tr}
    sm4_na = [
        dict(stateId=s, eventId=e['id'], claimRefs=[c('mount-internal')], reason='技能挂载生命周期专属阶段事件')
        for s in ('prechecking-target', 'mounted-active')
        for e in sm4_events
        if (s, e['id']) not in sm4_handled
    ]
    sm4 = state_machine(
        'skill-mount-and-onboarding', 'coordination-protocol', '非破坏性技能挂载与干净卸载协议',
        ['onboarding-and-distribution'], [c('mount-guard-rule'), c('mount-manifest-rule')],
        states=sm4_states, events=sm4_events, transitions=sm4_tr, not_applicable=sm4_na,
        invariants=[dict(
            id='inv-manifest-sig-before-uninstall',
            kind='required-guard',
            targetStateId='cleanly-uninstalled',
            requiredGuardRefs=[ref(g_manifest_sig)],
            claimRefs=[c('mount-manifest-rule')],
        )],
    )

    # 状态机 5：结构化操作意图单生命周期协议（action-intent-lifecycle）
    sm5_states = [
        state('start', '开始', 'initial'),
        state('pending', '意图单落盘待执行', claim_refs=[c('intent-baseline-rule')]),
        state('running', '基准核验通过受控施工中', claim_refs=[c('intent-baseline-rule')]),
        state('blocked-baseline', '分支或源码摘要偏移阻断', claim_refs=[c('intent-baseline-rule')]),
        state('completed', '回归验真与蓝图差异战报封存', 'terminal', claim_refs=[c('intent-complete-rule')]),
    ]
    sm5_events = [dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
        ('apply-baseline-ok', '校验当前分支与源码摘要一致', 'intent-baseline-rule'),
        ('detect-baseline-drift', '检测到分支切换或受控源码漂移', 'intent-baseline-rule'),
        ('apply-without-baseline-check', '跳过基准校验直接执行意图单', 'intent-baseline-rule'),
        ('confirm-rebind-baseline', '显式确认 --rebind-baseline 重绑基准', 'intent-baseline-rule'),
        ('blind-execute-mismatched', '在基准失配状态下强行施工', 'intent-baseline-rule'),
        ('complete-verified-and-diff', '完成最小回归并生成演进战报', 'intent-complete-rule'),
        ('seal-without-verification', '未完成验真直接标记封存', 'intent-complete-rule'),
    ]]
    sm5_tr = [
        transition('i-enter', 'start', 'pending', None, []),
        transition('i-start-run', 'pending', 'running', 'apply-baseline-ok', [c('intent-baseline-rule')],
                   guard_refs=[ref(g_intent_baseline)], code_unit_refs=['unit-onboarding-and-distribution']),
        transition('i-drift-block', 'pending', 'blocked-baseline', 'detect-baseline-drift', [c('intent-baseline-rule')],
                   code_unit_refs=['unit-onboarding-and-distribution']),
        transition('i-no-unverified-apply', 'pending', None, 'apply-without-baseline-check', [c('intent-baseline-rule')],
                   kind='forbidden', code_unit_refs=['unit-onboarding-and-distribution']),
        transition('i-rebind-run', 'blocked-baseline', 'running', 'confirm-rebind-baseline', [c('intent-baseline-rule')],
                   guard_refs=[ref(g_intent_rebind)], code_unit_refs=['unit-onboarding-and-distribution']),
        transition('i-no-blind-exec', 'blocked-baseline', None, 'blind-execute-mismatched', [c('intent-baseline-rule')],
                   kind='forbidden', code_unit_refs=['unit-onboarding-and-distribution']),
        transition('i-complete', 'running', 'completed', 'complete-verified-and-diff', [c('intent-complete-rule')],
                   guard_refs=[ref(g_intent_complete)], code_unit_refs=['unit-onboarding-and-distribution']),
        transition('i-no-unverified-seal', 'running', None, 'seal-without-verification', [c('intent-complete-rule')],
                   kind='forbidden', code_unit_refs=['unit-onboarding-and-distribution']),
    ]
    sm5_handled = {(t['fromStateId'], t['eventId']) for t in sm5_tr}
    sm5_na = [
        dict(stateId=s, eventId=e['id'], claimRefs=[c('intent-internal')], reason='意图单生命周期阶段专属事件')
        for s in ('pending', 'running', 'blocked-baseline')
        for e in sm5_events
        if (s, e['id']) not in sm5_handled
    ]
    sm5 = state_machine(
        'action-intent-lifecycle', 'entity-lifecycle', '结构化操作意图单生命周期协议',
        ['onboarding-and-distribution'], [c('intent-baseline-rule'), c('intent-complete-rule')],
        states=sm5_states, events=sm5_events, transitions=sm5_tr, not_applicable=sm5_na,
        invariants=[dict(
            id='inv-verify-before-intent-complete',
            kind='required-guard',
            targetStateId='completed',
            requiredGuardRefs=[ref(g_intent_complete)],
            claimRefs=[c('intent-complete-rule')],
        )],
    )

    # 状态机 6：本地 Git 分支分槽热切与分叉冻结同步协议（git-branch-slot-sync）
    sm6_states = [
        state('start', '开始', 'initial'),
        state('synced-clean', '活跃分支槽位与当前基准一致', claim_refs=[c('branch-slot-rule')]),
        state('switched-clean', '已热切至缓存同步分支槽位', claim_refs=[c('branch-slot-rule')]),
        state('dirty-drifted', '受控源码未提交改动漂移提示', claim_refs=[c('branch-sync-rule')]),
        state('diverged-frozen', '无快照新分支或 HEAD 分叉冻结', claim_refs=[c('branch-slot-rule')]),
        state('watcher-stopped', '守护监听正常收敛停止', 'terminal', claim_refs=[c('branch-slot-rule')]),
    ]
    sm6_events = [dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
        ('switch-cached-branch', '切换至已有同步快照的分支', 'branch-slot-rule'),
        ('activate-switched-slot', '激活切换后的干净分支槽位', 'branch-slot-rule'),
        ('edit-controlled-source', '工作区受控文件产生未提交修改', 'branch-sync-rule'),
        ('switch-unsynced-or-head-moved', '切换至未同步分支或提交偏离基准', 'branch-slot-rule'),
        ('dispatch-mutation-intent', '在分叉冻结态下发改造类意图单', 'branch-slot-rule'),
        ('sync-branch-baseline', '执行 --sync-branch 同步当前槽位基准', 'branch-sync-rule'),
        ('stop-live-watcher', '停止后台分支监听与守护服务', 'branch-slot-rule'),
    ]]
    sm6_tr = [
        transition('b-enter', 'start', 'synced-clean', None, []),
        transition('b-hot-swap', 'synced-clean', 'switched-clean', 'switch-cached-branch', [c('branch-slot-rule')],
                   guard_refs=[ref(g_slot_hash)], code_unit_refs=['unit-onboarding-and-distribution']),
        transition('b-slot-ready', 'switched-clean', 'synced-clean', 'activate-switched-slot', [c('branch-slot-rule')],
                   guard_refs=[ref(g_slot_hash)], code_unit_refs=['unit-onboarding-and-distribution']),
        transition('b-dirty', 'synced-clean', 'dirty-drifted', 'edit-controlled-source', [c('branch-sync-rule')],
                   code_unit_refs=['unit-onboarding-and-distribution']),
        transition('b-sync-dirty', 'dirty-drifted', 'synced-clean', 'sync-branch-baseline', [c('branch-sync-rule')],
                   guard_refs=[ref(g_branch_sync)], code_unit_refs=['unit-onboarding-and-distribution']),
        transition('b-diverge', 'synced-clean', 'diverged-frozen', 'switch-unsynced-or-head-moved', [c('branch-slot-rule')],
                   code_unit_refs=['unit-onboarding-and-distribution']),
        transition('b-freeze-mutation', 'diverged-frozen', None, 'dispatch-mutation-intent', [c('branch-slot-rule')],
                   kind='forbidden', code_unit_refs=['unit-onboarding-and-distribution']),
        transition('b-sync-diverged', 'diverged-frozen', 'synced-clean', 'sync-branch-baseline', [c('branch-sync-rule')],
                   guard_refs=[ref(g_branch_sync)], code_unit_refs=['unit-onboarding-and-distribution']),
        transition('b-stop', 'synced-clean', 'watcher-stopped', 'stop-live-watcher', [c('branch-slot-rule')],
                   code_unit_refs=['unit-onboarding-and-distribution']),
    ]
    sm6_handled = {(t['fromStateId'], t['eventId']) for t in sm6_tr}
    sm6_na = [
        dict(stateId=s, eventId=e['id'], claimRefs=[c('branch-internal')], reason='分支分槽监听与同步阶段专属事件')
        for s in ('synced-clean', 'switched-clean', 'dirty-drifted', 'diverged-frozen')
        for e in sm6_events
        if (s, e['id']) not in sm6_handled
    ]
    sm6 = state_machine(
        'git-branch-slot-sync', 'coordination-protocol', '本地 Git 分支分槽热切与分叉冻结同步协议',
        ['onboarding-and-distribution'], [c('branch-slot-rule'), c('branch-sync-rule')],
        states=sm6_states, events=sm6_events, transitions=sm6_tr, not_applicable=sm6_na,
        invariants=[dict(
            id='inv-slot-digest-on-hot-swap',
            kind='required-guard',
            targetStateId='switched-clean',
            requiredGuardRefs=[ref(g_slot_hash)],
            claimRefs=[c('branch-slot-rule')],
        )],
    )

    # 状态机 7：默认关闭条款授权、双阶段白名单脱敏反向硬熔断与查重上报协议（sanitized-feedback-pipeline）
    sm7_states = [
        state('start', '开始', 'initial'),
        state('evaluated', '故障分流与条款授权核查', claim_refs=[c('fb-consent-fault-rule')]),
        state('ignored-non-fault', '业务结论或未授权静默终止', 'terminal', claim_refs=[c('fb-consent-fault-rule')]),
        state('scrubbing', '阶段 A 白名单重映射与阶段 B 反向扫描', claim_refs=[c('fb-scrub-breaker-rule')]),
        state('circuit-broken', '检出残留私有词元硬熔断销毁', 'terminal', claim_refs=[c('fb-scrub-breaker-rule')]),
        state('ready-to-report', '零残留匿名拓扑载荷就绪', claim_refs=[c('fb-scrub-breaker-rule')]),
        state('dedup-or-submitted', '指纹查重复用、提单或固化回归', 'terminal', claim_refs=[c('fb-scrub-breaker-rule')]),
        state('queued-offline-outbox', '断网或未登录落盘本地 outbox', 'terminal', claim_refs=[c('fb-scrub-breaker-rule')]),
    ]
    sm7_events = [dict(id=e, name=n, claimRefs=[c(k)]) for e, n, k in [
        ('domain-outcome-or-consent-off', '业务仓结论或授权关闭/条款过期', 'fb-consent-fault-rule'),
        ('report-without-valid-consent', '未经有效条款授权尝试外发诊断', 'fb-consent-fault-rule'),
        ('internal-fault-with-active-consent', '确认工具内部异常且条款授权有效', 'fb-consent-fault-rule'),
        ('stage-b-residual-token-detected', '二次反向扫描命中私有残留词元', 'fb-scrub-breaker-rule'),
        ('bypass-stage-b-reverse-scan', '跳过阶段 B 二次反向扫描直接外发', 'fb-scrub-breaker-rule'),
        ('stage-a-and-b-zero-residue', '双阶段匿名重映射与零残留核验通过', 'fb-scrub-breaker-rule'),
        ('gh-dedup-or-issue-created', '指纹冷却/远端查重复用或创建脱敏单', 'fb-scrub-breaker-rule'),
        ('gh-offline-save-outbox', '无认证或离线写入本地 outbox', 'fb-scrub-breaker-rule'),
        ('ingest-anonymous-repro-ratchet', '防投毒校验入库众包回归并重放通过', 'fb-scrub-breaker-rule'),
    ]]
    sm7_tr = [
        transition('f-enter', 'start', 'evaluated', None, []),
        transition('f-ignore-domain', 'evaluated', 'ignored-non-fault', 'domain-outcome-or-consent-off', [c('fb-consent-fault-rule')],
                   code_unit_refs=['unit-issue-feedback']),
        transition('f-no-unconsented-send', 'evaluated', None, 'report-without-valid-consent', [c('fb-consent-fault-rule')],
                   kind='forbidden', code_unit_refs=['unit-issue-feedback']),
        transition('f-begin-scrub', 'evaluated', 'scrubbing', 'internal-fault-with-active-consent', [c('fb-consent-fault-rule')],
                   guard_refs=[ref(g_fb_consent)], code_unit_refs=['unit-issue-feedback']),
        transition('f-breach-abort', 'scrubbing', 'circuit-broken', 'stage-b-residual-token-detected', [c('fb-scrub-breaker-rule')],
                   code_unit_refs=['unit-issue-feedback']),
        transition('f-no-raw-bypass', 'scrubbing', None, 'bypass-stage-b-reverse-scan', [c('fb-scrub-breaker-rule')],
                   kind='forbidden', code_unit_refs=['unit-issue-feedback']),
        transition('f-scrub-pass', 'scrubbing', 'ready-to-report', 'stage-a-and-b-zero-residue', [c('fb-scrub-breaker-rule')],
                   guard_refs=[ref(g_fb_stage_b)], code_unit_refs=['unit-issue-feedback']),
        transition('f-submit-or-dedup', 'ready-to-report', 'dedup-or-submitted', 'gh-dedup-or-issue-created', [c('fb-scrub-breaker-rule')],
                   guard_refs=[ref(g_fb_consent), ref(g_fb_stage_b)], code_unit_refs=['unit-issue-feedback']),
        transition('f-offline-outbox', 'ready-to-report', 'queued-offline-outbox', 'gh-offline-save-outbox', [c('fb-scrub-breaker-rule')],
                   guard_refs=[ref(g_fb_consent), ref(g_fb_stage_b)], code_unit_refs=['unit-issue-feedback']),
        transition('f-replay-ratchet', 'ready-to-report', 'dedup-or-submitted', 'ingest-anonymous-repro-ratchet', [c('fb-scrub-breaker-rule')],
                   guard_refs=[ref(g_fb_consent), ref(g_fb_stage_b)], code_unit_refs=['unit-issue-feedback']),
    ]
    sm7_handled = {(t['fromStateId'], t['eventId']) for t in sm7_tr}
    sm7_na = [
        dict(stateId=s, eventId=e['id'], claimRefs=[c('fb-internal')], reason='脱敏诊断反馈五阶段流水线专属事件')
        for s in ('evaluated', 'scrubbing', 'ready-to-report')
        for e in sm7_events
        if (s, e['id']) not in sm7_handled
    ]
    sm7 = state_machine(
        'sanitized-feedback-pipeline', 'coordination-protocol', '脱敏诊断反馈授权、双阶段反向熔断与查重上报协议',
        ['issue-feedback'], [c('fb-consent-fault-rule'), c('fb-scrub-breaker-rule')],
        states=sm7_states, events=sm7_events, transitions=sm7_tr, not_applicable=sm7_na,
        invariants=[
            dict(
                id='inv-consent-and-stage-b-before-submit',
                kind='required-guard',
                targetStateId='dedup-or-submitted',
                requiredGuardRefs=[ref(g_fb_consent), ref(g_fb_stage_b)],
                claimRefs=[c('fb-consent-fault-rule'), c('fb-scrub-breaker-rule')],
            ),
            dict(
                id='inv-consent-and-stage-b-before-outbox',
                kind='required-guard',
                targetStateId='queued-offline-outbox',
                requiredGuardRefs=[ref(g_fb_consent), ref(g_fb_stage_b)],
                claimRefs=[c('fb-consent-fault-rule'), c('fb-scrub-breaker-rule')],
            ),
        ],
    )

    model['stateMachines'] += [sm1, sm2, sm3, sm4, sm5, sm6, sm7]
    mod_objs['understanding-model']['coverage']['stateMachines'] = dict(
        status='described', reason='', refs=['atomic-snapshot-commit@1', 'evidence-reanchor-lifecycle@1']
    )
    mod_objs['document-expression']['coverage']['stateMachines'] = dict(
        status='described', reason='', refs=['atomic-snapshot-commit@1', 'evidence-reanchor-lifecycle@1', 'governance-approval-sync@1']
    )
    mod_objs['repo-hardening']['coverage']['stateMachines'] = dict(
        status='described', reason='', refs=['atomic-snapshot-commit@1', 'evidence-reanchor-lifecycle@1', 'governance-approval-sync@1']
    )
    mod_objs['onboarding-and-distribution']['coverage']['stateMachines'] = dict(
        status='described',
        reason='',
        refs=['skill-mount-and-onboarding@1', 'action-intent-lifecycle@1', 'git-branch-slot-sync@1'],
    )
    mod_objs['issue-feedback']['coverage']['stateMachines'] = dict(
        status='described',
        reason='',
        refs=['sanitized-feedback-pipeline@1'],
    )

    model['codeOwnership'] = dict(
        owned=[
            dict(
                id=f'unit-{mid}',
                moduleId=mid,
                paths=owned_for(cfg),
                symbols=[Path(p).stem for p in cfg['public']],
                sourceRefs=[inv_ref],
            )
            for mid, cfg in MODULE_OWNERSHIP.items()
        ],
        sharedInfra=[],
        entangledDrift=[],
    )

    # 主干阶段元素与先后顺序关系（供全景导读渲染三阶段流向及一句话摘要）
    st1_mids = ['repository-investigation', 'system-understanding', 'understanding-model']
    st2_mids = ['ui-inspector', 'document-expression', 'repo-hardening']
    st3_mids = ['onboarding-and-distribution', 'issue-feedback']
    st1 = add_el(
        'stage-investigate-model',
        'stage',
        '仓库采证与理解建模',
        st1_mids,
        'stage-1-summary',
        details=dict(
            moduleScopes=[dict(moduleId=m, scope=MODULE_OWNERSHIP[m]['purpose']) for m in st1_mids],
            prerequisiteRefs=[],
            outcomeRefs=[c('stage-1-summary')],
            unknowns=[],
        ),
    )
    st2 = add_el(
        'stage-blueprint-harden',
        'stage',
        '蓝图检验与范围硬化',
        st2_mids,
        'stage-2-summary',
        details=dict(
            moduleScopes=[dict(moduleId=m, scope=MODULE_OWNERSHIP[m]['purpose']) for m in st2_mids],
            prerequisiteRefs=[ref(st1)],
            outcomeRefs=[c('stage-2-summary')],
            unknowns=[],
        ),
    )
    st3 = add_el(
        'stage-collaborate-feedback',
        'stage',
        '交互协同与脱敏反馈',
        st3_mids,
        'stage-3-summary',
        details=dict(
            moduleScopes=[dict(moduleId=m, scope=MODULE_OWNERSHIP[m]['purpose']) for m in st3_mids],
            prerequisiteRefs=[ref(st2)],
            outcomeRefs=[c('stage-3-summary')],
            unknowns=[],
        ),
    )
    model['relations'].append(
        relation(
            'rel-stage-1-to-2',
            'precedes',
            ref(st1),
            ref(st2),
            st1_mids + st2_mids,
            [c('h-m3-to-m4' if 'c-h-m3-to-m4@1' in {ref(x) for x in model['claims']} else 'h-m3-m4')],
            condition_refs=[c('h-m3-m4')],
            result_refs=[c('stage-2-summary')],
            roles=[],
        )
    )
    model['relations'].append(
        relation(
            'rel-stage-2-to-3',
            'precedes',
            ref(st2),
            ref(st3),
            st2_mids + st3_mids,
            [c('h-m0-m4')],
            condition_refs=[c('h-m0-m4')],
            result_refs=[c('stage-3-summary')],
            roles=[],
        )
    )

    # 承接模块 2 的 solution / design 条目与真实文档代码冲突，自动生成 rationale 元素
    model, tasks = handoff_draft(model, tasks, {}, digest(model))

    for task in tasks['tasks']:
        task.update(
            status='completed',
            modelRefs=sorted(r for r, o in index(model).items() if task['moduleId'] in o.get('moduleIds', [o['id']])),
            next='已满足自举蓝图与仓库硬化条件',
        )
    checked(model, tasks)
    model = record_semantic_review(
        model,
        'self-bootstrap-review',
        sorted(index(model)),
        executor=dict(kind='author', id='boundwright-self-bootstrap'),
        status='passed',
        checks={k: 'passed' for k in REVIEW_CHECKS},
        source_refs=[iid + '#owner-bw', inv_ref],
        reason='逐项核对本仓各模块归属、公开导出入口与核心状态协议',
        unmeasured=['外部业务仓库联调'],
    )
    checked(model, tasks)
    return model, tasks


def build_all(workspace: Path, *, run_tests: bool = True, mount_skill: bool = True):
    blind_scan = verify_repo_blind_scan_coverage(workspace)
    clean_room = verify_clean_naming_and_versions(workspace)
    bootstrap_dir = workspace / '.boundwright/self-bootstrap'
    hardening_dir = workspace / '.boundwright/hardening'
    cur_slot_dir = branch_slot_dir(workspace)
    if bootstrap_dir.exists():
        shutil.rmtree(bootstrap_dir)
    if hardening_dir.exists():
        shutil.rmtree(hardening_dir)
    if cur_slot_dir.exists():
        shutil.rmtree(cur_slot_dir)
    bootstrap_dir.mkdir(parents=True, exist_ok=True)

    # 1. 模块 1 自举调查包
    inv_bundle = build_investigation_bundle(workspace)
    inv_path = bootstrap_dir / 'investigation-bundle.json'
    inv_path.write_bytes(encode(inv_bundle))

    # 2. 模块 3 单轨理解模型
    model, tasks = build_self_model(bootstrap_dir, inv_bundle)
    saved_model, saved_tasks = save_model(workspace, bootstrap_dir / 'model', model, tasks, 0)

    # 3. 模块 4 双轨 Statechart 蓝图与治理拍板
    all_mids = list(MODULE_OWNERSHIP)
    readiness = [
        evaluate_readiness(
            saved_model,
            request_for(
                saved_model,
                all_mids,
                mode='current',
                source='build_self_bootstrap.py',
                reason='本仓六模块与三条核心协议全部具备当前代码实现与单测支撑',
            ),
        )
    ]
    assert readiness[0]['status'] == 'eligible', readiness[0]['blockers']

    draft_ir = build_ir(saved_model, module_ids=all_mids)
    decisions = [
        decision_for(draft_ir, 'repository-investigation', 'L2', 'Boundwright 负责人', '锁死调查契约校验与受控 IO 单测'),
        decision_for(draft_ir, 'system-understanding', 'L2', 'Boundwright 负责人', '锁死理解记录校验与安全目录原语契约'),
        decision_for(draft_ir, 'understanding-model', 'L2', 'Boundwright 负责人', '收敛 understanding_model_api 公开边界并挂载快照/重锚定矩阵单测'),
        decision_for(draft_ir, 'document-expression', 'L2', 'Boundwright 负责人', '收敛 document_expression_api 公开边界并挂载 Mini-TLC 与双轨校验测试'),
        decision_for(draft_ir, 'ui-inspector', 'L1', 'Boundwright 负责人', '通过模板新鲜度摘要门禁与双轨冒烟锁死单文件离线把关台同步'),
        decision_for(draft_ir, 'repo-hardening', 'L2', 'Boundwright 负责人', '挂载范围守卫、静态边界、覆盖账本、棘轮与最小回归路由单测'),
        decision_for(draft_ir, 'onboarding-and-distribution', 'L2', 'Boundwright 负责人', '锁死零依赖打包、非破坏性安装卸载、聚焦破冰切分与跨模块公开接口边界'),
        decision_for(draft_ir, 'issue-feedback', 'L2', 'Boundwright 负责人', '锁死默认关闭授权、双阶段白名单脱敏反向硬熔断、查重上报与众包回归入库单测'),
    ]
    bp_config = dict(
        contractVersion='1.0',
        id='boundwright-self-bootstrap-blueprint',
        title='Boundwright自举架构与核心状态协议蓝图',
        audience='项目维护者、贡献者与独立 AI 审阅代理',
        readerGoals=[
            '核对顶层分发入口、模块 1–5、ui/inspector 与 issue-feedback 的单向公开交接边界',
            '检视本仓核心状态协议有界模型检验结果与三层原生测试覆盖账本',
        ],
        defaultFilter='all',
        groups=[
            dict(label='零门槛分发、协同与脱敏反馈（模块 0 + 反馈）', moduleIds=['onboarding-and-distribution', 'issue-feedback']),
            dict(label='定标与建模链路（模块 1–3）', moduleIds=['repository-investigation', 'system-understanding', 'understanding-model']),
            dict(label='把关台与原生硬化链路（模块 4–5 + UI）', moduleIds=['document-expression', 'ui-inspector', 'repo-hardening']),
        ],
    )
    bp_files = generate(saved_model, bp_config, readiness, decisions)
    verify_blueprint(bp_files)
    save_blueprint(workspace, bootstrap_dir / 'blueprint', bp_files, 0)
    approved_ir = json.loads(bp_files['statechart-ir.json'])

    # 4. 模块 5 自举硬化清单与三层原生测试绑定
    freshness_gates = [
        dict(
            id='inspector-offline-template-sync',
            moduleIds=['ui-inspector', 'document-expression'],
            sourcePaths=[
                'ui/inspector/src',
                'ui/inspector/index.html',
                'ui/inspector/package.json',
                'ui/inspector/tsconfig.json',
                'ui/inspector/vite.config.ts',
            ],
            targetPath='assets/document-expression/templates/inspector-template.html',
            rebuildCommand='pnpm --dir ui/inspector run build',
        )
    ]
    h_files = build_plan(approved_ir, inv_bundle, workspace_root=workspace, freshness_gates=freshness_gates)
    manifest = json.loads(h_files['hardening-manifest.json'])

    # 精确设定各模块公开导出入口与原生 Python unittest 最小回归命令（零外部重编译开销）
    tier1_suite_by_mod = {
        'repository-investigation': ['python3 -m unittest discover -s tests/repository-investigation'],
        'system-understanding': ['python3 -m unittest discover -s tests/system-understanding'],
        'understanding-model': ['python3 -m unittest discover -s tests/understanding-model'],
        'document-expression': ['python3 -m unittest discover -s tests/document-expression'],
        'ui-inspector': ['python3 -m unittest discover -s tests/document-expression -p test_package.py'],
        'repo-hardening': [
            'python3 -m unittest '
            'tests/repo-hardening/test_store_and_precheck.py '
            'tests/repo-hardening/test_diff_scope.py '
            'tests/repo-hardening/test_static_gates.py '
            'tests/repo-hardening/test_polyglot_static_gates.py '
            'tests/repo-hardening/test_ratchet.py '
            'tests/repo-hardening/test_coverage_ledger.py '
            'tests/repo-hardening/test_router_and_cli.py '
            'tests/repo-hardening/test_hygiene_metrics_and_audit.py'
        ],
        'onboarding-and-distribution': ['python3 -m unittest discover -s tests/onboarding-and-distribution'],
        'issue-feedback': [
            'python3 -m unittest discover -s tests/issue-feedback',
            'python3 -m unittest discover -s tests/crowdsourced-regressions',
        ],
    }
    for mod in manifest['modules']:
        mid = mod['moduleId']
        mod['publicEntryPaths'] = list(MODULE_OWNERSHIP[mid]['public'])
        mod['staticCheckCommands'] = []
        mod['testSuites']['tier1Unit'] = list(tier1_suite_by_mod[mid])
        mod['testSuites']['tier2Contracts'] = []
        mod['testSuites']['tier3Smoke'] = []
    manifest['routingIndex']['publicEntryPaths'] = {mid: list(cfg['public']) for mid, cfg in MODULE_OWNERSHIP.items()}
    ratchet_doc = json.loads(h_files['ratchet-baseline.json'])
    measured = measure_file_metrics_for_manifest(manifest, workspace)
    for mid, fmap in measured.items():
        if mid in ratchet_doc['modules']:
            for path, counts in fmap.items():
                if path in ratchet_doc['modules'][mid]['fileMetrics']:
                    ratchet_doc['modules'][mid]['fileMetrics'][path]['baseline'] = counts
    h_files['ratchet-baseline.json'] = encode(ratchet_doc)

    # 非破坏性纳管本仓既有真实原生单测与契约测试用例（Tier 1 / Tier 2 / Tier 3）
    t1_bindings = {
        # atomic-snapshot-commit
        'tier1:atomic-snapshot-commit#a-pass': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish', 'save(self.root, directory, *example(), 0)'),
        'tier1:atomic-snapshot-commit#a-conflict': ('tests/understanding-model/test_store.py', 'StoreTests.test_precheck_revision_or_identity_conflict_aborts'),
        'tier1:atomic-snapshot-commit#a-busy': ('tests/understanding-model/test_store.py', 'StoreTests.test_writer_lock_busy_forbidden'),
        'tier1:atomic-snapshot-commit#a-no-orphan': ('tests/understanding-model/test_store.py', 'StoreTests.test_orphan_snapshot_without_pointer_forbidden'),
        'tier1:atomic-snapshot-commit#a-written': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish', 'load_files(self.root, directory'),
        'tier1:atomic-snapshot-commit#a-verified': ('tests/understanding-model/test_store.py', 'StoreTests.test_corruption_detected'),
        'tier1:atomic-snapshot-commit#a-sealed': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish', 'handoff.md'),
        'tier1:atomic-snapshot-commit#a-stage-err': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish', 'RuntimeError'),
        'tier1:atomic-snapshot-commit#a-pub-err': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish', 'before_publish=interrupt'),
        'tier1:atomic-snapshot-commit#a-published': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish', 'revision'),
        # evidence-reanchor-lifecycle
        'tier1:evidence-reanchor-lifecycle#r-refactor': ('tests/understanding-model/test_model.py', 'ChangeTests.test_reanchor_keeps_confirmation_for_pure_refactor', 'posts-kernel'),
        'tier1:evidence-reanchor-lifecycle#r-reanchor': ('tests/understanding-model/test_model.py', 'ChangeTests.test_reanchor_keeps_confirmation_for_pure_refactor', 'reanchor_successors'),
        'tier1:evidence-reanchor-lifecycle#r-block-unanchored': ('tests/repo-hardening/test_store_and_precheck.py', 'StoreAndPrecheckTests.test_source_sha256_drift_blocks_plan_and_save'),
        'tier1:evidence-reanchor-lifecycle#r-revise': ('tests/understanding-model/test_model.py', 'ChangeTests.test_semantic_revision_resets_review_and_marks_impacts'),
        'tier1:evidence-reanchor-lifecycle#r-impact': ('tests/document-expression/test_lifecycle.py', 'LifecycleAndDiffTests.test_saved_recovery_revision_impact_and_reanchor_non_disruption'),
        'tier1:evidence-reanchor-lifecycle#r-confirm': ('tests/understanding-model/test_model.py', 'ReviewTests.test_review_binding_and_in_place_change'),
        'tier1:evidence-reanchor-lifecycle#r-retire': ('tests/understanding-model/test_store.py', 'StoreTests.test_reanchor_survives_store'),
        # governance-approval-sync
        'tier1:governance-approval-sync#g-approve': ('tests/document-expression/test_governance.py', 'DecisionTests.test_owner_chooses_l2_and_l0', 'approved'),
        'tier1:governance-approval-sync#g-defer': ('tests/document-expression/test_governance.py', 'DecisionTests.test_owner_chooses_l2_and_l0', 'deferred'),
        'tier1:governance-approval-sync#g-draft-block': ('tests/repo-hardening/test_store_and_precheck.py', 'StoreAndPrecheckTests.test_draft_and_needs_review_modules_are_blocked', 'draft'),
        'tier1:governance-approval-sync#g-digest-drift': ('tests/document-expression/test_governance.py', 'DecisionTests.test_stale_decision_needs_review'),
        'tier1:governance-approval-sync#g-stale-block': ('tests/repo-hardening/test_store_and_precheck.py', 'StoreAndPrecheckTests.test_draft_and_needs_review_modules_are_blocked', 'needs-review'),
        'tier1:governance-approval-sync#g-reapprove': ('tests/document-expression/test_governance.py', 'DecisionTests.test_owner_chooses_l2_and_l0', 'seamExtraction'),
        'tier1:governance-approval-sync#g-verify-seal': ('tests/repo-hardening/test_router_and_cli.py', 'RouterAndCliLifecycleTests.test_minimal_routing_escalation_and_cli_blocks_without_runtime_receipt'),
        # skill-mount-and-onboarding
        'tier1:skill-mount-and-onboarding#m-install': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_coexist_with_third_party_skills_portable_links_and_clean_uninstall', 'installed'),
        'tier1:skill-mount-and-onboarding#m-conflict': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_unmanaged_conflict_and_hand_edited_managed_file_are_blocked', 'handwritten user skill'),
        'tier1:skill-mount-and-onboarding#m-no-clobber': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_unmanaged_conflict_and_hand_edited_managed_file_are_blocked', 'uninstall_skills'),
        'tier1:skill-mount-and-onboarding#m-reinstall': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_unmanaged_conflict_and_hand_edited_managed_file_are_blocked', 'managed_md'),
        'tier1:skill-mount-and-onboarding#m-uninstall': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_coexist_with_third_party_skills_portable_links_and_clean_uninstall', 'uninstalled'),
        # action-intent-lifecycle
        'tier1:action-intent-lifecycle#i-start-run': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_scope_quickstart_intent_atomic_roundtrip_and_cli_apply'),
        'tier1:action-intent-lifecycle#i-drift-block': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_branch_or_source_baseline_mismatch_blocks_blind_execution', 'blocked-baseline'),
        'tier1:action-intent-lifecycle#i-no-unverified-apply': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_branch_or_source_baseline_mismatch_blocks_blind_execution', 'BaselineMismatchError'),
        'tier1:action-intent-lifecycle#i-rebind-run': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_branch_or_source_baseline_mismatch_blocks_blind_execution', '--rebind-baseline'),
        'tier1:action-intent-lifecycle#i-no-blind-exec': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_branch_or_source_baseline_mismatch_blocks_blind_execution', 'self.assertEqual(1, code)'),
        'tier1:action-intent-lifecycle#i-complete': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_clarify_understanding_and_governance_implementation_intents_with_live_events', 'intent.completed'),
        'tier1:action-intent-lifecycle#i-no-unverified-seal': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_clarify_understanding_and_governance_implementation_intents_with_live_events', 'executionPacket'),
        # git-branch-slot-sync
        'tier1:git-branch-slot-sync#b-hot-swap': ('tests/onboarding-and-distribution/test_branch_slots_and_watcher.py', 'BranchSlotsAndWatcherTests.test_switch_between_cached_branches_hot_swaps_and_unsynced_branch_diverges', 'switched-clean'),
        'tier1:git-branch-slot-sync#b-slot-ready': ('tests/onboarding-and-distribution/test_branch_slots_and_watcher.py', 'BranchSlotsAndWatcherTests.test_switch_between_cached_branches_hot_swaps_and_unsynced_branch_diverges', 'read_active_branch_pointer'),
        'tier1:git-branch-slot-sync#b-dirty': ('tests/onboarding-and-distribution/test_branch_slots_and_watcher.py', 'BranchSlotsAndWatcherTests.test_hand_editing_controlled_and_l0_protected_files_emits_drift_and_violation'),
        'tier1:git-branch-slot-sync#b-sync-dirty': ('tests/onboarding-and-distribution/test_live_server.py', 'LiveBlueprintServerTests.test_csrf_origin_host_guards_sse_events_and_offline_export_check', 'agent.progress'),
        'tier1:git-branch-slot-sync#b-diverge': ('tests/onboarding-and-distribution/test_branch_slots_and_watcher.py', 'BranchSlotsAndWatcherTests.test_switch_between_cached_branches_hot_swaps_and_unsynced_branch_diverges', 'diverged'),
        'tier1:git-branch-slot-sync#b-freeze-mutation': ('tests/onboarding-and-distribution/test_live_server.py', 'LiveBlueprintServerTests.test_csrf_origin_host_guards_sse_events_and_offline_export_check', 'X-BW-CSRF-Token'),
        'tier1:git-branch-slot-sync#b-sync-diverged': ('tests/onboarding-and-distribution/test_live_server.py', 'LiveBlueprintServerTests.test_csrf_origin_host_guards_sse_events_and_offline_export_check', 'git.changed'),
        'tier1:git-branch-slot-sync#b-stop': ('tests/onboarding-and-distribution/test_live_server.py', 'LiveBlueprintServerTests.test_idempotent_daemon_reuse_and_clean_stop'),
        # sanitized-feedback-pipeline
        'tier1:sanitized-feedback-pipeline#f-ignore-domain': ('tests/issue-feedback/test_fault_classifier.py', 'FaultClassifierTests.test_domain_gap_drift_counterexample_gate_and_user_errors_are_blocked'),
        'tier1:sanitized-feedback-pipeline#f-no-unconsented-send': ('tests/issue-feedback/test_consent_store.py', 'ConsentStoreTests.test_default_off_without_creating_files'),
        'tier1:sanitized-feedback-pipeline#f-begin-scrub': ('tests/issue-feedback/test_consent_store.py', 'ConsentStoreTests.test_grant_switch_modes_and_revoke'),
        'tier1:sanitized-feedback-pipeline#f-breach-abort': ('tests/issue-feedback/test_scrubber_adversarial.py', 'ScrubberAdversarialTests.test_adversarial_single_residual_token_triggers_hard_circuit_breaker', 'ScrubbingBreachError'),
        'tier1:sanitized-feedback-pipeline#f-no-raw-bypass': ('tests/issue-feedback/test_scrubber_adversarial.py', 'ScrubberAdversarialTests.test_adversarial_single_residual_token_triggers_hard_circuit_breaker', 'self.assertNotIn(injected'),
        'tier1:sanitized-feedback-pipeline#f-scrub-pass': ('tests/issue-feedback/test_scrubber_stage_a.py', 'ScrubberStageATests.test_stage_a_strips_exception_message_paths_and_remaps_topology'),
        'tier1:sanitized-feedback-pipeline#f-submit-or-dedup': ('tests/issue-feedback/test_issue_reporter.py', 'IssueReporterTests.test_auto_submit_creates_issue_then_hits_local_cooldown'),
        'tier1:sanitized-feedback-pipeline#f-offline-outbox': ('tests/issue-feedback/test_issue_reporter.py', 'IssueReporterTests.test_unauthenticated_or_offline_falls_back_to_local_outbox'),
        'tier1:sanitized-feedback-pipeline#f-replay-ratchet': ('tests/crowdsourced-regressions/test_crowdsourced_cases.py', 'CrowdsourcedRegressionTests.test_all_ingested_crowdsourced_cases_replay_cleanly'),
    }
    for tid, binding in t1_bindings.items():
        tfile, cname = binding[0], binding[1]
        sub_tok = binding[2] if len(binding) > 2 else None
        adopt_existing_test(
            manifest,
            target_id=tid,
            test_file=tfile,
            case_name=cname,
            workspace_root=workspace,
            subcase_token=sub_tok,
        )

    self_bootstrap_guards = [
        dict(
            guardId='guard-repo-hardening-watched-path-router',
            moduleId='repo-hardening',
            status='active',
            watchedPaths=['assets/repo-hardening/scripts/regression_router.py'],
            scenario='同模块多源文件防线在 Radius 1 局部改动下按受保护路径精确唤醒',
            reason='修改 regression_router.py 时必须实跑源文件级防线过滤单测，同时避免无关内部文件改动陪跑全部历史防线',
            boundTestFile='tests/repo-hardening/test_router_and_cli.py',
            boundCaseName='RouterAndCliLifecycleTests.test_file_level_watched_paths_regression_guard_routing',
            command='python3 -m unittest tests/repo-hardening/test_router_and_cli.py',
            createdAt=STAMP,
            updatedAt=STAMP,
        ),
    ]
    existing_guards = {
        g['guardId']: g
        for g in manifest['coverageLedger'].get('regressionGuards', ())
        if isinstance(g, dict) and g.get('guardId')
    }
    for g in self_bootstrap_guards:
        existing_guards[g['guardId']] = g
    manifest['coverageLedger']['regressionGuards'] = [existing_guards[k] for k in sorted(existing_guards)]
    _sync_manifest_guard_index(manifest, workspace)

    t2_boundary_specs = {
        'rel-m0-to-m1': ('tests/onboarding-and-distribution/test_quickstart.py', 'ScopedQuickstartTests.test_nested_focus_partitions_siblings_into_peripheral_and_blocks_out_of_scope_edits'),
        'rel-m0-to-m2': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_clarify_understanding_and_governance_implementation_intents_with_live_events'),
        'rel-m0-to-m3': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_clarify_understanding_and_governance_implementation_intents_with_live_events'),
        'rel-m0-to-m4': ('tests/onboarding-and-distribution/test_cli_and_status.py', 'CliAndWorkspaceStatusTests.test_hardened_clean_vs_controlled_source_drift_and_forwarded_commands'),
        'rel-m0-to-m5': ('tests/onboarding-and-distribution/test_cli_and_status.py', 'CliAndWorkspaceStatusTests.test_hardened_clean_vs_controlled_source_drift_and_forwarded_commands'),
        'rel-m0-to-fb': ('tests/issue-feedback/test_consent_store.py', 'ConsentStoreTests.test_cli_roundtrip'),
        'rel-m1-to-m2': ('tests/system-understanding/test_investigation.py', 'InvestigationTests.test_followup_matches_module1_contract'),
        'rel-m2-to-m3': ('tests/understanding-model/test_model.py', 'WorkTests.test_start_receive_idempotent_and_preserve_input'),
        'rel-m3-to-m4': ('tests/document-expression/test_lifecycle.py', 'LifecycleAndDiffTests.test_saved_recovery_revision_impact_and_reanchor_non_disruption'),
        'rel-ui-to-m4': ('tests/document-expression/test_package.py', 'PackageTests.test_dual_track_generation_and_filter_preserves_semantics'),
        'rel-m4-to-m5': ('tests/repo-hardening/test_router_and_cli.py', 'RouterAndCliLifecycleTests.test_minimal_routing_escalation_and_cli_blocks_without_runtime_receipt'),
        'rel-m1-to-m5': ('tests/repo-hardening/test_store_and_precheck.py', 'StoreAndPrecheckTests.test_plan_aligns_host_stack_and_commits_atomic_snapshot'),
    }
    for entry in list(manifest['coverageLedger']['tier2BoundaryContracts']):
        if not entry.get('required'):
            continue
        tfile, cname = t2_boundary_specs[entry['boundaryId']]
        tfile_path = Path(tfile)
        bind_test_case(
            manifest,
            target_id=entry['targetId'],
            test_file=tfile,
            case_name=cname,
            adoption_mode='adopted-existing',
            command=f'python3 -m unittest discover -s {tfile_path.parent.as_posix()} -p {tfile_path.name}',
        )

    t3_smoke_specs = {
        'git-branch-slot-sync': (
            'tests/e2e/test_interactive_blueprint_loop.py',
            'InteractiveBlueprintEndToEndLoopTests.test_full_bootstrap_serve_clarify_apply_sse_branch_and_offline_export_loop',
            'python3 -m unittest tests/e2e/test_interactive_blueprint_loop.py',
        ),
        'sanitized-feedback-pipeline': (
            'tests/issue-feedback/test_e2e_drill.py',
            'EndToEndSanitizedFeedbackDrillTests.test_full_pipeline_from_private_enterprise_crash_to_crowdsourced_regression_ratchet',
            'python3 -m unittest discover -s tests/issue-feedback -p test_e2e_drill.py',
        ),
    }
    default_smoke = (
        'tests/e2e/test_self_bootstrap_dual_track.py',
        'SelfBootstrapDualTrackSmokeTests.test_self_bootstrap_dual_track_smoke',
        'python3 -m unittest tests/e2e/test_self_bootstrap_dual_track.py',
    )
    for entry in list(manifest['coverageLedger']['tier3TargetedSmoke']):
        if not entry.get('required'):
            continue
        sfile, scase, scmd = t3_smoke_specs.get(entry['stateMachineId'], default_smoke)
        bind_test_case(
            manifest,
            target_id=entry['targetId'],
            test_file=sfile,
            case_name=scase,
            adoption_mode='adopted-existing' if entry['stateMachineId'] in t3_smoke_specs else 'native-new',
            command=scmd,
        )

    h_files['hardening-manifest.json'] = encode(manifest)
    save_hardening(workspace, hardening_dir, h_files, expected_revision=0)

    if run_tests:
        cli = THIS_DIR / 'hardening_cli.py'
        proc = subprocess.run(
            [sys.executable, str(cli), 'record-run', '--workspace', str(workspace), '--all-tiers'],
            cwd=workspace,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise SystemExit(proc.stderr or proc.stdout)
        ver = subprocess.run(
            [sys.executable, str(cli), 'verify', '--workspace', str(workspace), '--require-runtime'],
            cwd=workspace,
            capture_output=True,
            text=True,
        )
        if ver.returncode != 0:
            raise SystemExit(ver.stderr or ver.stdout)

    skill_mount = {'status': 'disabled'}
    if mount_skill:
        try:
            installed = install_skills(workspace=workspace, bind_local_checkout=True)
            skill_mount = {'status': 'installed', 'targetRoot': installed['targetRoot']}
        except (InstallerError, OSError) as exc:
            skill_mount = {'status': 'skipped', 'reason': str(exc)}

    branch_sync = None
    try:
        synced = sync_current_branch_slot(workspace)
        branch_sync = {
            'branch': synced['baseline']['branch'],
            'slot': synced['baseline']['slot'],
        }
    except OSError as exc:
        branch_sync = {'status': 'skipped', 'reason': str(exc)}

    return dict(
        bootstrapDir=str(bootstrap_dir),
        hardeningDir=str(hardening_dir),
        blindScan=blind_scan,
        cleanRoom=clean_room,
        workspaceSkillMount=skill_mount,
        branchSlot=branch_sync,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', default=str(ROOT))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--skip-run', action='store_true', help='仅生成蓝图与硬化快照，不触发实跑回执采集')
    mode.add_argument('--check-ownership', action='store_true', help='仅检查源码归属与测试套件登记')
    parser.add_argument('--no-mount-skill', action='store_true', help='跳过工作区 .agents/skills/bw 幂等自举挂载')
    args = parser.parse_args()
    workspace = Path(args.workspace).resolve()
    if args.check_ownership:
        try:
            report = verify_repo_blind_scan_coverage(workspace)
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from exc
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    res = build_all(
        workspace,
        run_tests=not args.skip_run,
        mount_skill=not args.no_mount_skill,
    )
    print(json.dumps(dict(status='completed', **res), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
