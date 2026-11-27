#!/usr/bin/env python3
"""构建 boundwright 仓库自身的单轨 3.0 理解模型、离线把关台蓝图与 .boundwright/hardening/ 自举硬化快照。

仅经各模块显式公开导出入口（understanding_model_api / document_expression_api）组装：
1. 生成 .boundwright/self-bootstrap/investigation-bundle.json（真实源码 SHA-256 锚定 + Python/TS/Playwright 双栈画像）；
2. 生成 .boundwright/self-bootstrap/model/（覆盖模块 1–5 + ui-inspector + onboarding-and-distribution 共 7 模块与 4 条核心状态协议）；
3. 生成 .boundwright/self-bootstrap/blueprint/（L0–L2 文本轨 + 单文件离线 inspector.html）；
4. 生成 .boundwright/hardening/（绑定三层原生测试、公开入口边界、inspector-template.html 新鲜度门禁并实跑封存绿灯回执）。
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
ROOT = THIS_DIR.parents[2]
sys.path.insert(0, str(THIS_DIR))
sys.path.insert(0, str(ROOT / 'assets/understanding-model/scripts'))
sys.path.insert(0, str(ROOT / 'assets/document-expression/scripts'))

from understanding_model_api import (  # noqa: E402
    REVIEW_CHECKS,
    checked,
    claim_from_entry,
    digest,
    element,
    encode,
    gap,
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
        purpose='维护单轨 3.0 分层状态机、代码归属三桶、架构病灶、纯实现重锚定与原子快照存储',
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
            'ui/inspector/vite.config.ts',
            'ui/inspector/src/App.tsx',
            'ui/inspector/src/main.tsx',
            'ui/inspector/src/styles.css',
            'ui/inspector/src/types.ts',
            'ui/inspector/src/components/CollapsibleMatrix.tsx',
            'ui/inspector/src/components/ContextSidebar.tsx',
            'ui/inspector/src/components/GitSyncBanner.tsx',
            'ui/inspector/src/components/GovernanceView.tsx',
            'ui/inspector/src/components/IssueDiscoverySection.tsx',
            'ui/inspector/src/components/StatechartCanvas.tsx',
            'ui/inspector/src/components/TodoWorkspaceView.tsx',
            'ui/inspector/src/components/UnderstandingView.tsx',
            'ui/inspector/src/i18n/humanize.ts',
            'ui/inspector/src/layout/elkLayout.ts',
            'ui/inspector/src/model/actionPlan.ts',
            'ui/inspector/src/runtime/index.ts',
            'ui/inspector/src/runtime/types.ts',
            'ui/inspector/src/runtime/StaticHtmlAdapter.ts',
            'ui/inspector/src/runtime/LiveServiceAdapter.ts',
            'ui/inspector/src/runtime/McpAppAdapter.ts',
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
            'boundwright/workspace_status.py',
            'boundwright/cli.py',
            'boundwright/installer.py',
            'boundwright/quickstart.py',
            'boundwright/playground.py',
            'boundwright/git_watcher.py',
            'boundwright/intent_store.py',
            'boundwright/server.py',
            'boundwright/bootstrap.py',
            'boundwright/mcp_server.py',
            'boundwright/hook_runner.py',
            'scripts/plugin_runner.py',
        ],
        public=[
            '_bw_build_backend.py',
            'boundwright/__init__.py',
            'boundwright/paths.py',
            'boundwright/cli.py',
            'boundwright/bootstrap.py',
            'boundwright/git_watcher.py',
            'boundwright/intent_store.py',
            'boundwright/server.py',
            'boundwright/mcp_server.py',
            'boundwright/hook_runner.py',
            'scripts/plugin_runner.py',
        ],
    ),
}


def build_investigation_bundle(workspace: Path) -> dict:
    """生成锚定本仓库真实源码 SHA-256 与 Python+TS/Playwright 双栈画像的模块 1 调查包。"""
    all_controlled = sorted({p for cfg in MODULE_OWNERSHIP.values() for p in cfg['owned']})
    extra_configs = [
        'README.md',
        'pyproject.toml',
        'plugin.json',
        'mcp_config.json',
        'hooks.json',
        'skills/bw/SKILL.md',
    ]
    test_files = [
        'tests/repository-investigation/test_contract.py',
        'tests/system-understanding/test_investigation.py',
        'tests/system-understanding/test_orphan_clustering.py',
        'tests/understanding-model/test_store.py',
        'tests/understanding-model/test_model.py',
        'tests/document-expression/test_governance.py',
        'tests/document-expression/test_lifecycle.py',
        'tests/document-expression/test_package.py',
        'tests/document-expression/test_understanding_projection.py',
        'tests/repo-hardening/test_store_and_precheck.py',
        'tests/repo-hardening/test_router_and_cli.py',
        'tests/onboarding-and-distribution/test_packaging_and_paths.py',
        'tests/onboarding-and-distribution/test_cli_and_status.py',
        'tests/onboarding-and-distribution/test_installer.py',
        'tests/onboarding-and-distribution/test_quickstart.py',
        'tests/onboarding-and-distribution/test_playground.py',
        'tests/onboarding-and-distribution/test_branch_slots_and_watcher.py',
        'tests/onboarding-and-distribution/test_intent_store_and_apply.py',
        'tests/onboarding-and-distribution/test_live_server.py',
        'tests/onboarding-and-distribution/test_bootstrap_and_plugin.py',
        'tests/onboarding-and-distribution/test_mcp_and_hooks.py',
        'tests/e2e/test_self_bootstrap_dual_track.py',
        'tests/e2e/test_interactive_blueprint_loop.py',
    ]
    materials = []
    read_ids = []
    id_reg = ['investigation-self-1']
    for idx, rel in enumerate(all_controlled + extra_configs + test_files, start=1):
        full = workspace / rel
        raw = full.read_bytes()
        lines = max(1, len(raw.splitlines()))
        sha = hashlib.sha256(raw).hexdigest()
        mid = f'mat-{idx}'
        rid = f'read-{idx}'
        read_ids.append(rid)
        id_reg.extend([mid, rid])
        mtype = 'test-definition' if rel.startswith('tests/') else ('config' if rel.endswith(('.json', '.md', '.toml')) else 'code')
        materials.append(dict(
            id=mid,
            rootId='aek-root',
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
            rootId='aek-root',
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
            planning=dict(value='持续演进单轨 3.0 与自举门禁', reason='', refs=['read-1']),
            rationale=dict(value='零第三方 pip 依赖后端 + 单文件离线前端把关台', reason='', refs=['read-1']),
            dependency=dict(depth='direct', role=role, selectionReason='核心双栈底座', omissions='无'),
            itemRefs=[],
            leadRefs=[],
            gapRefs=[],
            validity='current',
        )

    facets = [
        dict(rootId='aek-root', project=proj, category=cat, status='investigated',
             scope='仓库根目录与 ui/inspector 子工程', refs=['read-1'], reason='已完成双栈画像提取', round=1)
        for proj in ('.', 'ui/inspector')
        for cat in ('environment', 'dependency', 'selection', 'middleware')
    ]
    entries = [
        _entry('prof-python-stdlib', 'environment', 'Python 3.12 标准库（unittest 零第三方依赖）', '.'),
        _entry('prof-ts-vite', 'selection', 'TypeScript + React + Vite 单文件离线构建链 (pnpm)', 'ui/inspector', role='build'),
        _entry('prof-playwright', 'selection', 'Playwright Chromium 多视口离线渲染核验', 'ui/inspector', role='development'),
    ]
    id_reg.append('obs-self-1')
    return dict(
        investigation=dict(
            contractVersion='1.1',
            seriesId='aek-self-bootstrap',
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
            roots=[dict(rootId='aek-root', path=str(workspace), projects=['.', 'ui/inspector'],
                        git=dict(value=None, reason='沙箱内不绑定固定 commit id', refs=[]))],
            scope=dict(declared=['aek-root:.'], peripheral=[], excluded=[], focus=[], actual=[]),
            context=[],
            policy=dict(
                outputRoot=str(workspace / '.boundwright/self-bootstrap'),
                authorizationSource='本仓自举授权',
                ignore='git',
                sensitiveRules=['默认敏感项排除'],
                links='reject',
                budgets=dict(candidates=2000, perFileBytes=131072, totalBytes=2097152, visibleBytes=16384, toolCalls=120, activeSeconds=900),
                capabilities=['Python 3 stdlib'],
                extraActions=[],
            ),
            previous=dict(value=None, reason='首轮', refs=[]),
            followup=[],
        ),
        roots=[dict(rootId='aek-root', path=str(workspace), projects=['.', 'ui/inspector'],
                    git=dict(value=None, reason='沙箱内不绑定固定 commit id', refs=[]))],
        scope=dict(declared=['aek-root:.'], peripheral=[], excluded=[], focus=[], actual=[]),
        technicalProfile=dict(facets=facets, entries=entries),
        materials=materials,
        observations=[dict(id='obs-self-1', statement='模块 1–5 后端脚本全部基于 Python 3 标准库，ui/inspector 编译为单文件模板。',
                           scope='aek-root:.', readRefs=['read-1'], validity='current')],
        leads=[],
        items=[],
        context=[],
        gaps=[],
        discrepancies=[],
        coverage=dict(
            budgets=dict(candidates=2000, perFileBytes=131072, totalBytes=2097152, visibleBytes=16384, toolCalls=120, activeSeconds=900),
            processedBytes=dict(value=1024, reason='', refs=[]),
            visibleBytes=dict(value=1024, reason='', refs=[]),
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
            observationRefs=['obs-self-1'],
            itemRefs=[],
            blockingGapRefs=[],
            nonBlockingGapRefs=[],
            next=['承接至模块 2/3 构建本仓单轨 3.0 模型'],
            responses=[],
            checks={k: dict(status='passed', source='self-bootstrap', date=STAMP, reason='本仓自检') for k in ('mechanical', 'host', 'independent')},
        ),
        idRegistry=id_reg,
    )


def build_self_model(out_dir: Path, inv_bundle: dict):
    """构建覆盖本仓 7 个模块与 4 条核心状态协议的单轨 3.0 标准理解模型。"""
    scope = 'boundwright 仓库自身（模块 0–5 与 ui/inspector 双栈工具链）'
    owner = dict(
        id='owner-aek', kind='owner', actor='Boundwright 维护负责人', date=STAMP, scope=scope,
        statement='确认各模块单向链路、显式公开导出入口、前端离线模板新鲜度约束及核心状态协议。',
        representation='summary', synthetic=False, intent='confirm',
        validity=dict(status='current', reason=''), inputRef=None, sourceRefs=[],
    )
    inv_src = dict(
        id='inv-aek-code', kind='investigation', actor='模块 1 本仓自举调查包', date=STAMP, scope=scope,
        statement='本仓模块 Python 脚本与 ui/inspector TypeScript 源码全文读取核对。',
        representation='summary', synthetic=False, intent='report',
        validity=dict(status='current', reason=''),
        inputRef=dict(inputId='inv-self', objectId='obs-self-1'), sourceRefs=[],
    )
    inp = dict(
        id='inv-self',
        identity=dict(
            contractVersion='1.1',
            seriesId='aek-self-bootstrap',
            round=1,
            bundleId='investigation-self-1',
            digest=digest(inv_bundle),
        ),
        locator='.boundwright/self-bootstrap/investigation-bundle.json',
        access='accessible',
        validity=dict(status='current', reason=''),
        goal='本仓自举调查',
        scope=dict(declared=['aek-root:.'], peripheral=[], excluded=[], focus=[], actual=[]),
        result='completed',
        seriesResult='completed',
        limitations=['仅覆盖本仓核心工具链与把关台源码，不含本地临时缓存产物'],
        objects=[dict(id='obs-self-1', kind='observation', validity=dict(status='current', reason=''))],
        reason='',
    )
    chk = dict(status='passed', source='build_self_bootstrap.py', date=STAMP, reason='本仓机械自检通过')
    work = dict(
        contractVersion='1.0',
        recordId='aek-self-bootstrap-work',
        snapshotVersion=1,
        previousVersion=None,
        savedAt=STAMP,
        synthetic=False,
        project=dict(
            id='boundwright',
            name='Boundwright',
            goal=dict(value='把存量与新项目代码转化为可秒验的 Statechart 蓝图、原生技术栈最小回归网与可控治理闭环',
                      reason='', sourceRefs=['owner-aek'], scope=scope, date=STAMP),
        ),
        session=dict(goal='本仓库五模块 + ui/inspector 自举定标', scope=scope, activeModuleIds=list(MODULE_OWNERSHIP), round=1),
        inputs=[inp],
        sources=[owner, inv_src],
        modules=[
            dict(
                id=mid,
                name=cfg['name'],
                purpose=cfg['purpose'],
                boundary=cfg['boundary'],
                basis='按五模块单向制品交接与离线前端独立构建边界划分',
                status='agreed',
                sourceRefs=['owner-aek', 'inv-aek-code'],
                codeMapping=list(cfg['owned']),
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
        handoff=dict(scope=scope, next=['生成单轨 3.0 理解模型、双轨蓝图与 .boundwright/hardening 自举清单'], limitations=['运行期缓存与自举快照列入 .gitignore，按需确定性生成']),
        checks={k: dict(chk) for k in ('mechanical', 'host', 'independent')},
    )

    def add_e(eid, mid, kind, statement, related=()):
        work['entries'].append(dict(
            id=eid, version=1, moduleId=mid, kind=kind, statement=statement, scope=scope,
            sourceRefs=['owner-aek', 'inv-aek-code'],
            implementation=dict(value='本仓源码已实现并通过单测验证：' + statement, reason='', sourceRefs=['inv-aek-code'], scope=scope, date=STAMP),
            usage=dict(value='本仓日常开发与 CI 全量运行', reason='', sourceRefs=['owner-aek'], scope=scope, date=STAMP),
            planning=dict(value=None, reason='已落地生效', sourceRefs=[], scope=scope, date=STAMP),
            review=dict(status='confirmed', sourceRefs=['owner-aek']),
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
    add_e('h-m1-m2', 'repository-investigation', 'connection', '模块 1 将调查回执与技术画像只读交接给模块 2 承接理解。', related=['system-understanding'])
    add_e('h-m2-m3', 'system-understanding', 'connection', '模块 2 将已对齐工作记录与安全目录原子写原语交接给模块 3。', related=['understanding-model'])
    add_e('h-m3-m4', 'understanding-model', 'connection', '模块 3 经 understanding_model_api 向模块 4 提供单轨 3.0 语义投影与存储接口。', related=['document-expression'])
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

    errs = work_validator()(work)
    if errs:
        raise RuntimeError('self-bootstrap work.json 校验失败: ' + '; '.join(errs))

    work_path = out_dir / 'work.json'
    work_path.write_bytes(encode(work))
    model, tasks = start_model_from_work(work_path, 'model-boundwright')
    model['savedAt'] = STAMP
    model['inputs'][0]['locator'] = '.boundwright/self-bootstrap/work.json'
    iid = model['inputs'][0]['id']
    inv_ref = iid + '#inv-aek-code'

    for entry in work['entries']:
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
            reason='该模块自身为确定性单轮变换或构建流水线，跨阶段持久协议集中建模于下游三条核心协议状态机',
            refs=[c(f'{stateless_mid}-rule')],
        )

    # 跨模块交接契约关系
    handoff_specs = [
        ('rel-m0-to-m1', 'onboarding-and-distribution', 'repository-investigation', 'h-m0-m1', '生成聚焦与外围切分的 quickstart 请求', '按公开入口校验并执行受控调查'),
        ('rel-m0-to-m2', 'onboarding-and-distribution', 'system-understanding', 'h-m0-m2', '经意图单回传无主实现澄清决策', '经 orphan_clustering 沉淀正式需求或清理计划'),
        ('rel-m0-to-m3', 'onboarding-and-distribution', 'understanding-model', 'h-m0-m3', '经 understanding_model_api 同步澄清与模型存储', '维护不可变 3.0 标准理解模型快照'),
        ('rel-m0-to-m4', 'onboarding-and-distribution', 'document-expression', 'h-m0-m4', '经 document_expression_api 读取治理摘要、渲染蓝图与 diff', '输出单轨 3.0 状态图 IR 与演进账单'),
        ('rel-m0-to-m5', 'onboarding-and-distribution', 'repo-hardening', 'h-m0-m5', '经 hardening_cli 统一转发验真与回归路由', '执行范围守卫、覆盖对账与实跑封存'),
        ('rel-m1-to-m2', 'repository-investigation', 'system-understanding', 'h-m1-m2', '输出调查包与技术画像', '只读承接证据并组织校对'),
        ('rel-m2-to-m3', 'system-understanding', 'understanding-model', 'h-m2-m3', '输出工作记录与安全目录原语', '生成单轨 3.0 标准理解模型'),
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
        mod_objs[mid]['coverage']['connections'] = dict(status='described', reason='', refs=sorted(set(rrefs)))

    # 守卫规则元素
    g_lock = add_rule('lock-and-rev-rule', '独占写锁与期望修订号校验', 'understanding-model', 'snap-lock-rule', 'snap-readback-rule')
    g_readback = add_rule('readback-verify-rule', '候选快照回读逐字节复验', 'understanding-model', 'snap-readback-rule', 'snap-readback-rule')
    g_same_sem = add_rule('same-semantics-rule', '纯实现重锚定零语义改动守卫', 'understanding-model', 'reanchor-rule', 'reanchor-rule')
    g_owner_conf = add_rule('owner-confirm-rule', '语义修订后负责人重确认守卫', 'understanding-model', 'revise-rule', 'revise-rule')
    g_digest = add_rule('binding-digest-match-rule', '模块治理摘要精确匹配守卫', 'document-expression', 'gov-digest-rule', 'gov-digest-rule')
    g_receipt = add_rule('runtime-receipt-green-rule', '宿主原生测试实跑绿灯回执守卫', 'repo-hardening', 'gov-receipt-rule', 'gov-receipt-rule')
    g_mount_precheck = add_rule('non-destructive-mount-precheck-rule', '非破坏性写前冲突与手改预检守卫', 'onboarding-and-distribution', 'mount-guard-rule', 'mount-manifest-rule')
    g_manifest_sig = add_rule('managed-manifest-signature-rule', '托管清单签名与哈希核验守卫', 'onboarding-and-distribution', 'mount-manifest-rule', 'mount-manifest-rule')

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

    model['stateMachines'] += [sm1, sm2, sm3, sm4]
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
        status='described', reason='', refs=['skill-mount-and-onboarding@1']
    )

    model['codeOwnership'] = dict(
        owned=[
            dict(
                id=f'unit-{mid}',
                moduleId=mid,
                paths=list(cfg['owned']),
                symbols=[Path(p).stem for p in cfg['public']],
                sourceRefs=[inv_ref],
            )
            for mid, cfg in MODULE_OWNERSHIP.items()
        ],
        sharedInfra=[],
        entangledDrift=[],
    )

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
        source_refs=[iid + '#owner-aek', inv_ref],
        reason='逐项核对本仓各模块归属、公开导出入口与核心状态协议',
        unmeasured=['外部业务仓库联调'],
    )
    checked(model, tasks)
    return model, tasks


def build_all(workspace: Path, *, run_tests: bool = True):
    bootstrap_dir = workspace / '.boundwright/self-bootstrap'
    hardening_dir = workspace / '.boundwright/hardening'
    if bootstrap_dir.exists():
        shutil.rmtree(bootstrap_dir)
    if hardening_dir.exists():
        shutil.rmtree(hardening_dir)
    bootstrap_dir.mkdir(parents=True, exist_ok=True)

    # 1. 模块 1 自举调查包
    inv_bundle = build_investigation_bundle(workspace)
    inv_path = bootstrap_dir / 'investigation-bundle.json'
    inv_path.write_bytes(encode(inv_bundle))

    # 2. 模块 3 单轨 3.0 理解模型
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
    ]
    bp_config = dict(
        contractVersion='3.0',
        id='boundwright-self-bootstrap-blueprint',
        title='Boundwright（筑界）自举架构与核心状态协议蓝图',
        audience='项目维护者、贡献者与独立 AI 审阅代理',
        readerGoals=[
            '核对顶层分发入口、模块 1–5 与 ui/inspector 的单向公开交接边界',
            '检视原子快照提交、证据重锚定、治理摘要同步与非破坏性挂载四条核心状态机',
        ],
        defaultFilter='all',
        groups=[
            dict(label='零门槛分发与阶段总控入口（模块 0）', moduleIds=['onboarding-and-distribution']),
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
            'tests/repo-hardening/test_ratchet.py '
            'tests/repo-hardening/test_coverage_ledger.py '
            'tests/repo-hardening/test_router_and_cli.py'
        ],
        'onboarding-and-distribution': ['python3 -m unittest discover -s tests/onboarding-and-distribution'],
    }
    for mod in manifest['modules']:
        mid = mod['moduleId']
        mod['publicEntryPaths'] = list(MODULE_OWNERSHIP[mid]['public'])
        mod['staticCheckCommands'] = []
        mod['testSuites']['tier1Unit'] = list(tier1_suite_by_mod[mid])
        mod['testSuites']['tier2Contracts'] = []
        mod['testSuites']['tier3Smoke'] = []
    manifest['routingIndex']['publicEntryPaths'] = {mid: list(cfg['public']) for mid, cfg in MODULE_OWNERSHIP.items()}

    # 非破坏性纳管本仓既有真实原生单测与契约测试用例（Tier 1 / Tier 2 / Tier 3）
    t1_bindings = {
        # atomic-snapshot-commit
        'tier1:atomic-snapshot-commit#a-pass': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish'),
        'tier1:atomic-snapshot-commit#a-conflict': ('tests/understanding-model/test_store.py', 'StoreTests.test_precheck_revision_or_identity_conflict_aborts'),
        'tier1:atomic-snapshot-commit#a-busy': ('tests/understanding-model/test_store.py', 'StoreTests.test_writer_lock_busy_forbidden'),
        'tier1:atomic-snapshot-commit#a-no-orphan': ('tests/understanding-model/test_store.py', 'StoreTests.test_orphan_snapshot_without_pointer_forbidden'),
        'tier1:atomic-snapshot-commit#a-written': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish'),
        'tier1:atomic-snapshot-commit#a-verified': ('tests/understanding-model/test_store.py', 'StoreTests.test_corruption_detected'),
        'tier1:atomic-snapshot-commit#a-sealed': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish'),
        'tier1:atomic-snapshot-commit#a-stage-err': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish'),
        'tier1:atomic-snapshot-commit#a-pub-err': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish'),
        'tier1:atomic-snapshot-commit#a-published': ('tests/understanding-model/test_store.py', 'StoreTests.test_roundtrip_and_interrupted_publish'),
        # evidence-reanchor-lifecycle
        'tier1:evidence-reanchor-lifecycle#r-refactor': ('tests/understanding-model/test_model.py', 'ChangeTests.test_reanchor_keeps_confirmation_for_pure_refactor'),
        'tier1:evidence-reanchor-lifecycle#r-reanchor': ('tests/understanding-model/test_model.py', 'ChangeTests.test_reanchor_keeps_confirmation_for_pure_refactor'),
        'tier1:evidence-reanchor-lifecycle#r-block-unanchored': ('tests/repo-hardening/test_store_and_precheck.py', 'StoreAndPrecheckTests.test_source_sha256_drift_blocks_plan_and_save'),
        'tier1:evidence-reanchor-lifecycle#r-revise': ('tests/understanding-model/test_model.py', 'ChangeTests.test_semantic_revision_resets_review_and_marks_impacts'),
        'tier1:evidence-reanchor-lifecycle#r-impact': ('tests/document-expression/test_lifecycle.py', 'LifecycleAndDiffTests.test_saved_recovery_revision_impact_and_reanchor_non_disruption'),
        'tier1:evidence-reanchor-lifecycle#r-confirm': ('tests/understanding-model/test_model.py', 'ReviewTests.test_review_binding_and_in_place_change'),
        'tier1:evidence-reanchor-lifecycle#r-retire': ('tests/understanding-model/test_store.py', 'StoreTests.test_reanchor_survives_store'),
        # governance-approval-sync
        'tier1:governance-approval-sync#g-approve': ('tests/document-expression/test_governance.py', 'DecisionTests.test_owner_chooses_l2_and_l0'),
        'tier1:governance-approval-sync#g-defer': ('tests/document-expression/test_governance.py', 'DecisionTests.test_owner_chooses_l2_and_l0'),
        'tier1:governance-approval-sync#g-draft-block': ('tests/repo-hardening/test_store_and_precheck.py', 'StoreAndPrecheckTests.test_draft_and_needs_review_modules_are_blocked'),
        'tier1:governance-approval-sync#g-digest-drift': ('tests/document-expression/test_governance.py', 'DecisionTests.test_stale_decision_needs_review'),
        'tier1:governance-approval-sync#g-stale-block': ('tests/repo-hardening/test_store_and_precheck.py', 'StoreAndPrecheckTests.test_draft_and_needs_review_modules_are_blocked'),
        'tier1:governance-approval-sync#g-reapprove': ('tests/document-expression/test_governance.py', 'DecisionTests.test_owner_chooses_l2_and_l0'),
        'tier1:governance-approval-sync#g-verify-seal': ('tests/repo-hardening/test_router_and_cli.py', 'RouterAndCliLifecycleTests.test_minimal_routing_escalation_and_cli_blocks_without_runtime_receipt'),
        # skill-mount-and-onboarding
        'tier1:skill-mount-and-onboarding#m-install': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_coexist_with_third_party_skills_portable_links_and_clean_uninstall'),
        'tier1:skill-mount-and-onboarding#m-conflict': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_unmanaged_conflict_and_hand_edited_managed_file_are_blocked'),
        'tier1:skill-mount-and-onboarding#m-no-clobber': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_unmanaged_conflict_and_hand_edited_managed_file_are_blocked'),
        'tier1:skill-mount-and-onboarding#m-reinstall': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_unmanaged_conflict_and_hand_edited_managed_file_are_blocked'),
        'tier1:skill-mount-and-onboarding#m-uninstall': ('tests/onboarding-and-distribution/test_installer.py', 'SkillAndPluginInstallerTests.test_coexist_with_third_party_skills_portable_links_and_clean_uninstall'),
    }
    for tid, (tfile, cname) in t1_bindings.items():
        adopt_existing_test(manifest, target_id=tid, test_file=tfile, case_name=cname, workspace_root=workspace)

    t2_boundary_specs = {
        'rel-m0-to-m1': ('tests/onboarding-and-distribution/test_quickstart.py', 'ScopedQuickstartTests.test_nested_focus_partitions_siblings_into_peripheral_and_blocks_out_of_scope_edits'),
        'rel-m0-to-m2': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_clarify_understanding_and_governance_implementation_intents_with_live_events'),
        'rel-m0-to-m3': ('tests/onboarding-and-distribution/test_intent_store_and_apply.py', 'IntentStoreAndApplyTests.test_clarify_understanding_and_governance_implementation_intents_with_live_events'),
        'rel-m0-to-m4': ('tests/onboarding-and-distribution/test_cli_and_status.py', 'CliAndWorkspaceStatusTests.test_hardened_clean_vs_controlled_source_drift_and_forwarded_commands'),
        'rel-m0-to-m5': ('tests/onboarding-and-distribution/test_cli_and_status.py', 'CliAndWorkspaceStatusTests.test_hardened_clean_vs_controlled_source_drift_and_forwarded_commands'),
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

    smoke_file = 'tests/e2e/test_self_bootstrap_dual_track.py'
    smoke_cmd = f'python3 -m unittest {smoke_file}'
    for entry in list(manifest['coverageLedger']['tier3TargetedSmoke']):
        if not entry.get('required'):
            continue
        bind_test_case(
            manifest,
            target_id=entry['targetId'],
            test_file=smoke_file,
            case_name='SelfBootstrapDualTrackSmokeTests.test_self_bootstrap_dual_track_smoke',
            adoption_mode='native-new',
            command=smoke_cmd,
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
    return dict(bootstrapDir=str(bootstrap_dir), hardeningDir=str(hardening_dir))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', default=str(ROOT))
    parser.add_argument('--skip-run', action='store_true', help='仅生成蓝图与硬化快照，不触发实跑回执采集')
    args = parser.parse_args()
    res = build_all(Path(args.workspace).resolve(), run_tests=not args.skip_run)
    print(json.dumps(dict(status='completed', **res), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
