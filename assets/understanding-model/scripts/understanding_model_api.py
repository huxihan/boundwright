"""模块 3（understanding-model）对外显式公开导出入口。

下游模块（模块 4 document-expression、模块 5 repo-hardening）跨模块复用模型原语、
不可变快照存储、单轨语义投影与校验接口时，必须统一经本模块导入，禁止直引模块 3 内部私有实现脚本。
"""
from knowledge_refs import question_refs, related_questions, required_refs
from knowledge_views import projection, require_projection
from model_authoring import (
    conformance,
    element,
    gap,
    rationale,
    relation,
    smell,
    smell_review,
    state,
    state_machine,
    transition,
)
from model_common import (
    CONTRACT_VERSION,
    ModelError,
    affected,
    array,
    check_stamp,
    closure,
    current,
    current_refs,
    digest,
    encode,
    enum,
    filename,
    index,
    now,
    nullable,
    reanchor_successors,
    ref,
    require_contract,
    shape,
    work_validator,
)
from model_files import commit, load_files, relative_path
from model_store import load as load_model, save as save_model
from model_work import claim_from_entry, handoff_draft, receive as receive_model_from_work, start as start_model_from_work
from semantic_review import covered, record as record_semantic_review
from validate_model import CORE_DIMENSIONS, REVIEW_CHECKS, checked

__all__ = [
    'CONTRACT_VERSION',
    'CORE_DIMENSIONS',
    'ModelError',
    'REVIEW_CHECKS',
    'affected',
    'array',
    'check_stamp',
    'checked',
    'claim_from_entry',
    'closure',
    'commit',
    'conformance',
    'covered',
    'current',
    'current_refs',
    'digest',
    'element',
    'encode',
    'enum',
    'filename',
    'gap',
    'handoff_draft',
    'index',
    'load_files',
    'load_model',
    'now',
    'nullable',
    'projection',
    'question_refs',
    'rationale',
    'reanchor_successors',
    'receive_model_from_work',
    'record_semantic_review',
    'ref',
    'related_questions',
    'relation',
    'relative_path',
    'require_contract',
    'require_projection',
    'required_refs',
    'save_model',
    'shape',
    'smell',
    'smell_review',
    'start_model_from_work',
    'state',
    'state_machine',
    'transition',
    'work_validator',
]
