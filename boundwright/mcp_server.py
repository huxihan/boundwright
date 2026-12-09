"""纯 Python 3 标准库 MCP Server（stdio JSON-RPC 2.0）与 Antigravity `aux_pane` MCP App 资源服务。

零第三方依赖实现：
- 提供 `ui://boundwright/blueprint.html`（MIME: `text/html;profile=mcp-app`）交互式蓝图面板资源；
- 暴露 `open_blueprint` 入口工具（声明 `com.google.antigravity/ui` `aux_pane` 与 `global` 入口，全部参数可选以兼容 `{}` 启动）；
- 暴露模型与面板协同工具：`bw_get_state`、`bw_save_decisions`、`bw_create_intent`、`bw_apply_intent`、`bw_sync_branch`、`bw_export_html`。
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sys
from typing import BinaryIO

from . import __version__
from .bootstrap import (
    BootstrapError,
    list_available_workspaces,
    load_registered_workspaces,
    register_workspace,
    resolve_default_workspace,
)
from .federation_kernel import FederationError, is_multi_repo_parent
from .git_watcher import evaluate_git_and_workspace_sync
from .intent_store import (
    BaselineMismatchError,
    IntentError,
    _apply_decisions_to_blueprint,
    apply_intent,
    create_intent,
    list_intents,
    read_live_events,
)
from .server import (
    export_offline_html,
    load_current_blueprint_payload,
    render_clean_inspector_bytes,
    sync_current_branch_slot,
)
from .workpacks import (
    WorkpackError,
    adapter_status,
    archive_workpack,
    confirm_gate,
    create_workpack,
    get_workpack,
    list_workpacks,
    sdd_config,
    update_sdd_config,
    update_workpack_context,
)
from .workspace_status import locate_latest_blueprint

BLUEPRINT_RESOURCE_URI = 'ui://boundwright/blueprint.html'
MCP_APP_MIME_TYPE = 'text/html;profile=mcp-app'
DEFAULT_PROTOCOL_VERSION = '2025-03-26'


def _resolve_ws(explicit: str | None, default_ws: Path) -> Path:
    if explicit and str(explicit).strip():
        cand = Path(str(explicit).strip()).expanduser().resolve()
        if cand.is_dir():
            return cand
    return default_ws


def build_mcp_state_bundle(
    workspace_root: Path,
    *,
    explicit_home: Path | str | None = None,
) -> dict:
    ws = workspace_root.resolve()
    payload, bp_info = load_current_blueprint_payload(ws, explicit_home=explicit_home)
    git_sync = evaluate_git_and_workspace_sync(ws)
    return {
        'workspace': str(ws),
        'workspaces': list_available_workspaces(ws, explicit_home=explicit_home),
        'payload': payload,
        'blueprint': bp_info,
        'gitSync': git_sync,
        'intents': list_intents(ws),
        'workpacks': list_workpacks(ws, include_attachment_data=True),
        'workpackAdapter': adapter_status(ws),
        'sddConfig': sdd_config(ws),
        'recentEvents': read_live_events(ws, limit=50),
        'blueprintDiff': None,
        'capabilities': {
            'mode': 'mcp-app',
            'canLaunchConversation': True,
            'canOpenWorkspaceFile': True,
            'hostKind': 'antigravity-mcp-app',
        },
    }


def render_mcp_app_html(workspace_root: Path) -> str:
    payload, _ = load_current_blueprint_payload(workspace_root.resolve())
    html_str = render_clean_inspector_bytes(payload).decode('utf-8')
    return html_str.replace('<html lang="zh-CN">', '<html lang="zh-CN" data-bw-runtime="mcp-app">', 1)


def get_mcp_tools_manifest() -> list[dict]:
    return [
        {
            'name': 'open_blueprint',
            'title': 'Boundwright Blueprint',
            'description': '打开 Boundwright 交互式蓝图面板（先看业务需求与职责角色，再联动审阅代码实现调用链、Statechart 检验与改造意图单）。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {
                        'type': 'string',
                        'description': '可选目标工作区根目录路径，省略时自动绑定当前激活工作区。',
                    },
                },
            },
            '_meta': {
                'ui': {
                    'resourceUri': BLUEPRINT_RESOURCE_URI,
                    'visibility': ['model', 'app'],
                },
                'ui/resourceUri': BLUEPRINT_RESOURCE_URI,
                'com.google.antigravity/ui': {
                    'entrypoints': [
                        {'type': 'aux_pane', 'title': 'Boundwright Blueprint'},
                        {'type': 'global', 'title': 'Boundwright Blueprint'},
                    ],
                },
            },
        },
        {
            'name': 'bw_get_state',
            'title': '读取当前工作区蓝图与分支同步状态',
            'description': '返回目标工作区最新 Statechart IR（含需求↔实现理解投影）、Git 分支分槽状态、意图单列表与实时施工事件。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                },
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
        {
            'name': 'bw_save_decisions',
            'title': '保存模块 L0–L3 治理挡位决策',
            'description': '持久化负责人在蓝图面板中拍板的模块治理力度挡位并立即重算蓝图快照。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                    'decisions': {
                        'type': 'array',
                        'items': {
                            'type': 'object',
                            'properties': {
                                'moduleId': {'type': 'string'},
                                'level': {'type': 'string', 'enum': ['L0', 'L1', 'L2', 'L3']},
                                'owner': {'type': 'string'},
                                'reason': {'type': 'string'},
                            },
                            'required': ['moduleId', 'level'],
                        },
                    },
                },
                'required': ['decisions'],
            },
            '_meta': {
                'ui': {'visibility': ['app']},
            },
        },
        {
            'name': 'bw_create_intent',
            'title': '创建绑定 Git 基准的结构化操作意图单',
            'description': '创建 scope-quickstart / clarify-understanding（支持无主实现 clarifications 与设计脉络 rationaleDecisions）/ approve-and-harden / implement-solutions 意图单（ACT-xxxx）。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                    'kind': {
                        'type': 'string',
                        'enum': [
                            'scope-quickstart',
                            'clarify-understanding',
                            'approve-and-harden',
                            'implement-solutions',
                        ],
                    },
                    'title': {'type': 'string'},
                    'targetModules': {'type': 'array', 'items': {'type': 'string'}},
                    'allowedPaths': {'type': 'array', 'items': {'type': 'string'}},
                    'protectedPaths': {'type': 'array', 'items': {'type': 'string'}},
                    'payload': {
                        'type': 'object',
                        'properties': {
                            'channel': {'type': 'string', 'enum': ['ui', 'conversation']},
                            'clarifications': {'type': 'array', 'items': {'type': 'object'}},
                            'rationaleDecisions': {
                                'type': 'array',
                                'items': {
                                    'type': 'object',
                                    'properties': {
                                        'targetId': {'type': 'string'},
                                        'decision': {
                                            'type': 'string',
                                            'enum': ['confirm', 'refine', 'adopt-doc', 'adopt-code', 'defer'],
                                        },
                                        'statement': {'type': 'string'},
                                        'ownerReply': {'type': 'string'},
                                        'staleDocPaths': {'type': 'array', 'items': {'type': 'string'}},
                                        'cleanupUnitIds': {'type': 'array', 'items': {'type': 'string'}},
                                        'channel': {'type': 'string', 'enum': ['ui', 'conversation']},
                                    },
                                    'required': ['targetId', 'decision'],
                                },
                            },
                        },
                        'additionalProperties': True,
                    },
                    'autoApply': {'type': 'boolean'},
                },
                'required': ['kind'],
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
        {
            'name': 'bw_apply_intent',
            'title': '校验分支基准并执行结构化意图单',
            'description': '校验当前工作区 Git 分支与提交基准后执行指定 ACT-xxxx 意图单。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                    'intentId': {'type': 'string'},
                    'rebindBaseline': {'type': 'boolean'},
                    'complete': {'type': 'boolean'},
                },
                'required': ['intentId'],
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
        {
            'name': 'bw_sync_branch',
            'title': '同步当前 Git 分支蓝图槽位',
            'description': '将参考蓝图与模型快照同步绑定至当前 Git 分支槽位并解除分叉保护锁定。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                },
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
        {
            'name': 'bw_export_html',
            'title': '导出零外部请求单文件离线蓝图 HTML',
            'description': '将最新蓝图导出为通过静态零网络请求审计的单文件离线 HTML。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                    'outputPath': {'type': 'string'},
                },
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
        {
            'name': 'bw_create_workpack',
            'title': '立项新功能、偏差修复或模块硬化工作包',
            'description': '在当前工作区登记新的 SDD + TDD 工作包并由活跃适配器初始化文档目录。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                    'title': {'type': 'string'},
                    'kind': {'type': 'string', 'enum': ['feature', 'fix', 'harden', 'tune', 'refactor']},
                    'fixMode': {'type': 'string', 'enum': ['standard', 'escaped', 'post-hoc']},
                    'name': {'type': 'string'},
                    'origin': {
                        'type': 'object',
                        'properties': {
                            'moduleIds': {'type': 'array', 'items': {'type': 'string'}},
                            'refs': {'type': 'array', 'items': {'type': 'string'}},
                            'summary': {'type': 'string'},
                        },
                    },
                    'impactModuleIds': {'type': 'array', 'items': {'type': 'string'}},
                    'painPoint': {'type': 'string'},
                    'attachments': {
                        'type': 'array',
                        'items': {
                            'type': 'object',
                            'properties': {
                                'name': {'type': 'string'},
                                'mimeType': {'type': 'string'},
                                'dataBase64': {'type': 'string'},
                                'dataUrl': {'type': 'string'},
                                'sourcePath': {'type': 'string'},
                            },
                        },
                    },
                    'blockedBy': {'type': 'array', 'items': {'type': 'string'}},
                    'supersedes': {'type': 'array', 'items': {'type': 'string'}},
                    'archiveSuperseded': {'type': 'boolean'},
                    'adapter': {'type': 'string', 'enum': ['openspec', 'builtin']},
                },
                'required': ['title', 'kind'],
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
        {
            'name': 'bw_confirm_workpack',
            'title': '确认工作包影响范围或规格门禁',
            'description': '人工确认 scope（影响范围）或 spec（规格设计）门禁，确认规格时自动绑定施工执行边界。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                    'name': {'type': 'string'},
                    'gate': {'type': 'string', 'enum': ['scope', 'spec']},
                    'by': {'type': 'string'},
                },
                'required': ['name', 'gate'],
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
        {
            'name': 'bw_update_workpack',
            'title': '补充工作包痛点背景、现场截图或前置依赖关系',
            'description': '为活跃工作包写入痛点原声、粘贴/上传本地截图附件或更新 blockedBy 前置依赖。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                    'name': {'type': 'string'},
                    'painPoint': {'type': 'string'},
                    'attachments': {
                        'type': 'array',
                        'items': {
                            'type': 'object',
                            'properties': {
                                'name': {'type': 'string'},
                                'mimeType': {'type': 'string'},
                                'dataBase64': {'type': 'string'},
                                'dataUrl': {'type': 'string'},
                                'sourcePath': {'type': 'string'},
                            },
                        },
                    },
                    'blockedBy': {'type': 'array', 'items': {'type': 'string'}},
                },
                'required': ['name'],
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
        {
            'name': 'bw_archive_workpack',
            'title': '合并并入或直接关闭归档工作包',
            'description': '将未走完正式验收的工作包按 superseded（并入其他工作包）或 cancelled（直接关闭）归档，并自动终止悬挂施工意图单。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                    'name': {'type': 'string'},
                    'resolution': {'type': 'string', 'enum': ['superseded', 'cancelled']},
                    'supersededBy': {'type': 'string'},
                    'reason': {'type': 'string'},
                    'by': {'type': 'string'},
                },
                'required': ['name', 'resolution'],
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
        {
            'name': 'bw_configure_workpack',
            'title': '查看或更新工作区 SDD 配置与 OpenSpec 双向同步',
            'description': '切换工作区 SDD 适配器（openspec / builtin）、配置内置承载目录、触发存量 openspec/changes/* 自动纳管或同步 openspec/config.yaml Boundwright协作指引。',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'workspace': {'type': 'string'},
                    'adapter': {'type': 'string', 'enum': ['openspec', 'builtin']},
                    'root': {'type': 'string'},
                    'autoSyncOpenspec': {'type': 'boolean'},
                    'syncOpenspec': {'type': 'boolean'},
                    'syncGuidance': {'type': 'boolean'},
                    'roleModels': {
                        'type': 'object',
                        'properties': {
                            'architect': {'type': 'string'},
                            'executor': {'type': 'string'},
                            'auditor': {'type': 'string'},
                        },
                    },
                },
            },
            '_meta': {
                'ui': {'visibility': ['model', 'app']},
            },
        },
    ]


def _tool_ok(data: dict, summary_text: str | None = None) -> dict:
    txt = summary_text or json.dumps(data, ensure_ascii=False)
    return {
        'content': [{'type': 'text', 'text': txt}],
        'structuredContent': data,
        'isError': False,
    }


def _tool_err(message: str, details: dict | None = None) -> dict:
    payload = {'error': message, **(details or {})}
    return {
        'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False)}],
        'structuredContent': payload,
        'isError': True,
    }


class BoundwrightMcpDispatcher:
    """无 IO 耦合的确定性 JSON-RPC 请求分发器，便于单测直接注入与 stdio 循环共用。"""

    def __init__(
        self,
        workspace_root: Path | str | None = None,
        *,
        explicit_home: Path | str | None = None,
    ) -> None:
        self._explicit_home = explicit_home
        self._explicit_workspace: Path | None = None
        if workspace_root is not None and str(workspace_root).strip():
            cand = Path(str(workspace_root).strip()).expanduser().resolve()
            if cand.is_dir():
                self._explicit_workspace = cand
        self._last_active_workspace: Path | None = None

    @property
    def default_workspace(self) -> Path:
        if self._last_active_workspace is not None and self._last_active_workspace.is_dir():
            return self._last_active_workspace
        if self._explicit_workspace is not None and self._explicit_workspace.is_dir():
            return self._explicit_workspace
        for item in load_registered_workspaces(self._explicit_home):
            try:
                p = Path(item['path']).expanduser().resolve()
                if p.is_dir():
                    return p
            except OSError:
                continue
        return resolve_default_workspace(None)

    def handle_request(self, msg: dict) -> dict | None:
        method = msg.get('method')
        req_id = msg.get('id')
        params = msg.get('params') or {}

        # JSON-RPC Notification（无 id）无需响应
        if req_id is None:
            return None

        try:
            if method == 'initialize':
                client_proto = str(params.get('protocolVersion') or DEFAULT_PROTOCOL_VERSION)
                result = {
                    'protocolVersion': client_proto,
                    'capabilities': {
                        'tools': {'listChanged': False},
                        'resources': {'subscribe': False, 'listChanged': False},
                    },
                    'serverInfo': {
                        'name': 'boundwright',
                        'version': __version__,
                    },
                }
                return {'jsonrpc': '2.0', 'id': req_id, 'result': result}

            if method == 'ping':
                return {'jsonrpc': '2.0', 'id': req_id, 'result': {}}

            if method == 'resources/list':
                return {
                    'jsonrpc': '2.0',
                    'id': req_id,
                    'result': {
                        'resources': [
                            {
                                'uri': BLUEPRINT_RESOURCE_URI,
                                'name': 'Boundwright Interactive Blueprint',
                                'description': 'Boundwright需求↔实现双向投影、Statechart 检验与协同执行面板',
                                'mimeType': MCP_APP_MIME_TYPE,
                            }
                        ]
                    },
                }

            if method == 'resources/read':
                uri = str(params.get('uri') or '')
                if uri != BLUEPRINT_RESOURCE_URI:
                    return {
                        'jsonrpc': '2.0',
                        'id': req_id,
                        'error': {'code': -32602, 'message': f'未知 MCP 资源 URI: {uri}'},
                    }
                html_text = render_mcp_app_html(self.default_workspace)
                return {
                    'jsonrpc': '2.0',
                    'id': req_id,
                    'result': {
                        'contents': [
                            {
                                'uri': BLUEPRINT_RESOURCE_URI,
                                'mimeType': MCP_APP_MIME_TYPE,
                                'text': html_text,
                            }
                        ]
                    },
                }

            if method == 'tools/list':
                return {
                    'jsonrpc': '2.0',
                    'id': req_id,
                    'result': {'tools': get_mcp_tools_manifest()},
                }

            if method == 'tools/call':
                tool_name = str(params.get('name') or '')
                tool_args = params.get('arguments') or {}
                if not isinstance(tool_args, dict):
                    tool_args = {}
                call_res = self._dispatch_tool(tool_name, tool_args)
                return {'jsonrpc': '2.0', 'id': req_id, 'result': call_res}

            return {
                'jsonrpc': '2.0',
                'id': req_id,
                'error': {'code': -32601, 'message': f'不支持的 JSON-RPC 方法: {method}'},
            }
        except Exception as exc:  # pragma: no cover - 兜底防崩溃
            return {
                'jsonrpc': '2.0',
                'id': req_id,
                'error': {'code': -32603, 'message': str(exc)},
            }

    def _dispatch_tool(self, name: str, args: dict) -> dict:
        explicit_arg = args.get('workspace')
        ws = _resolve_ws(explicit_arg, self.default_workspace)
        if explicit_arg and str(explicit_arg).strip() and ws.is_dir():
            self._last_active_workspace = ws

        if name in ('open_blueprint', 'bw_get_state'):
            # 当用户打开一个新的多子仓父目录时，自动将其登记到本机 workspaces.json（不向父目录写入 .boundwright/），
            # 确保随后切入任意子仓时仍保留仓库组归属与仓库组全景入口。
            try:
                is_mp, _ = is_multi_repo_parent(ws)
            except FederationError:
                is_mp = False
            if is_mp:
                try:
                    existing_paths = {
                        Path(item['path']).expanduser().resolve()
                        for item in load_registered_workspaces(self._explicit_home)
                        if isinstance(item.get('path'), str)
                    }
                    if ws not in existing_paths:
                        register_workspace(ws, explicit_home=self._explicit_home)
                except (BootstrapError, OSError):
                    pass
            bundle = build_mcp_state_bundle(ws, explicit_home=self._explicit_home)
            bp = locate_latest_blueprint(ws)
            summary = (
                f"已加载工作区 {ws.name} 交互式蓝图（分支 {bundle['gitSync']['branch']}，"
                f"快照版本 {bp['revision'] if bp else '未初始化引导态'}）。"
            )
            return _tool_ok(bundle, summary_text=summary if name == 'open_blueprint' else None)

        if name == 'bw_save_decisions':
            decisions = args.get('decisions')
            if not isinstance(decisions, list) or not decisions:
                return _tool_err('decisions 必须为非空数组')
            applied = _apply_decisions_to_blueprint(ws, decisions)
            return _tool_ok(
                {
                    'status': 'ok',
                    'result': applied,
                    'state': build_mcp_state_bundle(ws, explicit_home=self._explicit_home),
                }
            )

        if name == 'bw_create_intent':
            kind = str(args.get('kind') or '')
            git_sync = evaluate_git_and_workspace_sync(ws)
            if git_sync['freezeActions'] and kind in ('approve-and-harden', 'implement-solutions'):
                return _tool_err(
                    f"当前分支处于异动保护冻结状态（{git_sync['mode']}）：{git_sync['message']}",
                    {'gitSync': git_sync},
                )
            try:
                intent = create_intent(
                    ws,
                    kind=kind,
                    title=str(args.get('title') or ''),
                    target_modules=args.get('targetModules'),
                    payload=args.get('payload'),
                    allowed_paths=args.get('allowedPaths'),
                    protected_paths=args.get('protectedPaths'),
                )
                applied = None
                if args.get('autoApply'):
                    applied = apply_intent(ws, intent['intentId'])
                    intent = applied['intent']
                return _tool_ok({'status': 'created', 'intent': intent, 'applied': applied})
            except IntentError as exc:
                return _tool_err(str(exc))

        if name == 'bw_apply_intent':
            intent_id = str(args.get('intentId') or '')
            try:
                res = apply_intent(
                    ws,
                    intent_id,
                    rebind_baseline=bool(args.get('rebindBaseline')),
                    complete=bool(args.get('complete')),
                )
                return _tool_ok(res)
            except BaselineMismatchError as exc:
                return _tool_err(str(exc), {'baselineCheck': exc.details})
            except IntentError as exc:
                return _tool_err(str(exc))

        if name == 'bw_sync_branch':
            synced = sync_current_branch_slot(ws)
            return _tool_ok({**synced, 'state': build_mcp_state_bundle(ws, explicit_home=self._explicit_home)})

        if name == 'bw_export_html':
            exported = export_offline_html(ws, output_path=args.get('outputPath'))
            return _tool_ok(exported)

        if name == 'bw_create_workpack':
            try:
                wp = create_workpack(
                    ws,
                    title=str(args.get('title') or ''),
                    kind=str(args.get('kind') or ''),
                    name=args.get('name'),
                    origin=args.get('origin') if isinstance(args.get('origin'), dict) else None,
                    impact_module_ids=args.get('impactModuleIds') if isinstance(args.get('impactModuleIds'), list) else None,
                    adapter=args.get('adapter'),
                    fix_mode=args.get('fixMode'),
                    pain_point=args.get('painPoint'),
                    attachments=args.get('attachments') if isinstance(args.get('attachments'), list) else None,
                    blocked_by=args.get('blockedBy') if isinstance(args.get('blockedBy'), list) else None,
                    supersedes=args.get('supersedes') if isinstance(args.get('supersedes'), list) else None,
                    archive_superseded=bool(args.get('archiveSuperseded')),
                )
                rich_wp = get_workpack(ws, wp['name'], include_attachment_data=True)
                return _tool_ok({
                    'status': 'created',
                    'workpack': rich_wp,
                    'workpacks': list_workpacks(ws, include_attachment_data=True),
                })
            except WorkpackError as exc:
                return _tool_err(str(exc), exc.details)

        if name == 'bw_confirm_workpack':
            try:
                wp = confirm_gate(
                    ws,
                    str(args.get('name') or ''),
                    str(args.get('gate') or ''),
                    by=args.get('by'),
                )
                rich_wp = get_workpack(ws, wp['name'], include_attachment_data=True)
                return _tool_ok({'status': 'ok', 'workpack': rich_wp})
            except WorkpackError as exc:
                return _tool_err(str(exc), exc.details)

        if name == 'bw_update_workpack':
            try:
                wp = update_workpack_context(
                    ws,
                    str(args.get('name') or ''),
                    pain_point=args.get('painPoint') if 'painPoint' in args else None,
                    attachments=args.get('attachments') if isinstance(args.get('attachments'), list) else None,
                    blocked_by=args.get('blockedBy') if isinstance(args.get('blockedBy'), list) else None,
                )
                rich_wp = get_workpack(ws, wp['name'], include_attachment_data=True)
                return _tool_ok({
                    'status': 'ok',
                    'workpack': rich_wp,
                    'workpacks': list_workpacks(ws, include_attachment_data=True),
                })
            except WorkpackError as exc:
                return _tool_err(str(exc), exc.details)

        if name == 'bw_archive_workpack':
            try:
                archived = archive_workpack(
                    ws,
                    str(args.get('name') or ''),
                    resolution=str(args.get('resolution') or ''),
                    superseded_by=args.get('supersededBy'),
                    reason=args.get('reason'),
                    by=args.get('by'),
                )
                rich_wp = get_workpack(ws, archived['name'], include_attachment_data=True)
                return _tool_ok({
                    'status': 'archived',
                    'workpack': rich_wp,
                    'workpacks': list_workpacks(ws, include_attachment_data=True),
                    'terminatedIntent': bool(archived.get('terminatedIntent')),
                    'hasDirtyWorkspace': bool(archived.get('hasDirtyWorkspace')),
                })
            except WorkpackError as exc:
                return _tool_err(str(exc), exc.details)

        if name in ('bw_configure_workpack', 'bw_workpack_config'):
            try:
                has_mut = any(
                    k in args
                    for k in ('adapter', 'root', 'autoSyncOpenspec', 'syncOpenspec', 'syncGuidance', 'roleModels')
                )
                if has_mut:
                    res = update_sdd_config(
                        ws,
                        adapter=args.get('adapter') if isinstance(args.get('adapter'), str) else None,
                        root=args.get('root') if isinstance(args.get('root'), str) else None,
                        auto_sync_openspec=args.get('autoSyncOpenspec') if isinstance(args.get('autoSyncOpenspec'), bool) else None,
                        sync_openspec=bool(args.get('syncOpenspec')),
                        sync_guidance=bool(args.get('syncGuidance')),
                        role_models=args.get('roleModels') if isinstance(args.get('roleModels'), dict) else None,
                        source='mcp',
                    )
                else:
                    res = {
                        'status': 'ok',
                        'workspace': str(ws),
                        'sddConfig': sdd_config(ws),
                        'workpackAdapter': adapter_status(ws),
                        'syncedChanges': [],
                        'syncedWorkpacks': [],
                        'guidance': None,
                    }
                return _tool_ok({**res, 'workpacks': list_workpacks(ws, include_attachment_data=True)})
            except WorkpackError as exc:
                return _tool_err(str(exc), exc.details)

        return _tool_err(f'未知工具名称: {name}')


def _read_next_rpc(stream: BinaryIO) -> tuple[dict | None, str]:
    """同时兼容标准 MCP 行分隔 JSON 与 Content-Length 帧格式。"""
    while True:
        line = stream.readline()
        if not line:
            return None, 'ndjson'
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b'content-length:'):
            length = int(stripped.split(b':', 1)[1].strip())
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b'\r\n', b'\n'):
                    break
            body = stream.read(length)
            if not body:
                return None, 'lsp'
            return json.loads(body.decode('utf-8')), 'lsp'
        return json.loads(stripped.decode('utf-8')), 'ndjson'


def _write_rpc(stream: BinaryIO, payload: dict, framing: str) -> None:
    raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    if framing == 'lsp':
        header = f'Content-Length: {len(raw)}\r\n\r\n'.encode('ascii')
        stream.write(header + raw)
    else:
        stream.write(raw + b'\n')
    stream.flush()


def serve_mcp_stdio(
    workspace_root: Path | str | None = None,
    *,
    stdin: BinaryIO | None = None,
    stdout: BinaryIO | None = None,
) -> int:
    in_stream = stdin if stdin is not None else sys.stdin.buffer
    out_stream = stdout if stdout is not None else sys.stdout.buffer
    dispatcher = BoundwrightMcpDispatcher(workspace_root)

    while True:
        try:
            msg, framing = _read_next_rpc(in_stream)
        except (ValueError, OSError):
            continue
        if msg is None:
            break
        if isinstance(msg, list):
            responses = [r for item in msg if isinstance(item, dict) for r in [dispatcher.handle_request(item)] if r is not None]
            if responses:
                _write_rpc(out_stream, responses, framing)  # type: ignore[arg-type]
            continue
        if isinstance(msg, dict):
            resp = dispatcher.handle_request(msg)
            if resp is not None:
                _write_rpc(out_stream, resp, framing)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    ws = os.environ.get('BW_WORKSPACE')
    idx = 0
    while idx < len(args):
        if args[idx] == '--workspace' and idx + 1 < len(args):
            ws = args[idx + 1]
            idx += 2
        else:
            idx += 1
    return serve_mcp_stdio(ws)


if __name__ == '__main__':
    raise SystemExit(main())
