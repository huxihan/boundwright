"""模块 4（document-expression）对外显式公开导出入口。

供下游模块（模块 5 repo-hardening）及外部编排统一消费 statechart-ir 构建、治理交接元数据、
受控变更施工契约包与跨快照 blueprint_diff 演进对比，禁止下游模块跨目录直引内部实现脚本。
"""
from change_scope import compute as compute_change_packet, export as export_change_packet
from expression_check import blueprint_diff, validate, verify
from expression_package import generate
from expression_readiness import evaluate as evaluate_readiness, rationale_scope, request_for, verify_readiness
from expression_store import load as load_blueprint, save as save_blueprint
from expression_visuals import inspector_html as _inspector_html, svg_boundary, svg_statechart


def inspector_html(ir, config, static_svgs, workbench=None):
    return _inspector_html(ir, config, static_svgs, workbench=workbench)
from governance_planner import (
    allowed_new_file_globs,
    build_test_targets,
    contract_targets,
    decision_for,
    forbidden_imports,
    module_binding,
    ratchet_metadata,
)
from statechart_checker import (
    ALIGNMENT_STATUSES,
    IMPL_ROLES,
    build_external_boundaries,
    build_ir,
    build_rationale,
    build_understanding,
    rationale_claim_refs,
    rationale_only_claim_refs,
)

__all__ = [
    'ALIGNMENT_STATUSES',
    'IMPL_ROLES',
    'allowed_new_file_globs',
    'blueprint_diff',
    'build_external_boundaries',
    'build_ir',
    'build_rationale',
    'build_test_targets',
    'build_understanding',
    'compute_change_packet',
    'contract_targets',
    'decision_for',
    'evaluate_readiness',
    'export_change_packet',
    'forbidden_imports',
    'generate',
    'inspector_html',
    'load_blueprint',
    'module_binding',
    'ratchet_metadata',
    'rationale_claim_refs',
    'rationale_only_claim_refs',
    'rationale_scope',
    'request_for',
    'save_blueprint',
    'svg_boundary',
    'svg_statechart',
    'validate',
    'verify',
    'verify_readiness',
]
