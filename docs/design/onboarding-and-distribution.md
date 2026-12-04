# 零门槛 CLI 分发、阶段感知总控技能与极速破冰设计（`onboarding-and-distribution`）

状态：2026-11-26。本模块在不改变模块 1–5 与 `issue-feedback` 核心数据契约及零第三方依赖铁律的前提下，为外部业务仓库提供标准 Python 包分发、全局统一 `bw`（及 `boundwright`）CLI、非破坏性 `.agents/skills/` 与原生插件挂载、阶段感知顶层入口 `/bw`、10 分钟单模块极速破冰以及内置迷你存量靶场。

## 1. 解决的核心摩擦

模块 1–5 定标硬化链路打通后，外部开发者首次接入仍面临三道现实门槛：

1. **命令与资源路径耦合**：跨仓库使用时需要手工拼接 `python3 <checkout>/assets/<module>/scripts/*.py` 深层路径，难以通过 `uvx` 或 `pipx` 免配置调用；
2. **技能上下文过载与斜杠菜单噪音**：若直接将 6 份底层模块 `SKILL.md` 裸装入业务仓库，用户难以判断当前该调哪个模块，而 Agent 一次性全量读取全部规程又会无谓消耗上下文窗口；
3. **存量冷启动首轮投入偏重**：首次试用者往往只想先改造手头 1 个业务目录（如 `orders/`），希望 3 分钟先在零风险靶场看懂效果、10 分钟在自己仓库跑出首张离线 `inspector.html` 与最小回归护栏，而非第一天就全仓盘点。

## 2. 架构组成与关键决策

### 2.1 树内零依赖 PEP 517 后端与双模资源寻址

- **标准打包底座**：根目录 [pyproject.toml](../../pyproject.toml) 声明 `dependencies = []` 与全局控制台入口 `bw = "boundwright.cli:main"` / `boundwright = "boundwright.cli:main"`，并指向树内纯标准库构建后端 [_bw_build_backend.py](../../_bw_build_backend.py)（`requires = []`，仅使用 `zipfile`、`tarfile`、`hashlib`、`base64`、`csv` 实现 PEP 517 `build_wheel` / `build_sdist` 与 PEP 660 `build_editable`）。
- **工作树零搬迁内嵌**：构建 `.whl` 时，后端自动将 `assets/`（剔除 `__pycache__` 与 `.writer.lock`）映射打包至 `boundwright/_bundled_assets/`，同时保持 Git 源码树中 `assets/<module>/` 原位不动，100% 兼容全仓既有测试、相对链接与历史评测。
- **双模确定性寻址**：[boundwright/paths.py](../../boundwright/paths.py) 优先识别开发态源码根 `<repo-root>/assets/`；当在隔离虚拟环境、`pipx` 或 `uvx` 中以 wheel 安装运行时，自动回退至 `boundwright/_bundled_assets/`。

### 2.2 统一 `bw` CLI 与工作区生命周期状态探针

[boundwright/cli.py](../../boundwright/cli.py) 与 [boundwright/workspace_status.py](../../boundwright/workspace_status.py) 以目标工作区（默认 `--workspace .`）为中心收敛全部高频子命令：

| 分组 | 子命令 | 职责与底层编排接口 |
| --- | --- | --- |
| 诊断与上手 | `bw doctor` | 核验 Python 版本、内置规程与单文件 `inspector-template.html` 可读性、沙箱兼容 Git（`GIT_CONFIG_GLOBAL=/dev/null`）、`.agents/skills/` 挂载完整性、当前工作包适配器及可选 `openspec`/`gh`/`node` 状态（未安装 OpenSpec 不判为错误） |
| 诊断与上手 | `bw status` | 扫描 `.boundwright/` 下极速破冰请求、调查包、理解记录、标准理解模型、蓝图与硬化清单，输出生命周期阶段、激活模块与 `L0` 黑盒计数、受控源码漂移列表及**唯一推荐下一步** |
| 诊断与上手 | `bw playground` | 在新建临时目录或指定空目录释放内置纯标准库迷你存量靶场并完成沙箱本地 Git 初始提交 |
| 诊断与上手 | `bw quickstart` | 校验 `--focus <subpath>` 聚焦子目录，自动将其余兄弟业务目录切入 `scope.peripheral`，落盘紧凑预算调查配置 `.boundwright/quickstart/request.json` |
| 诊断与上手 | `bw open` | 定位（或加 `--browser` 打开）最新快照的离线把关台 `inspector.html` 与 `index.md` |
| 诊断与上手 | `bw bootstrap` | 一键执行环境健康自检、幂等登记 `~/.boundwright/workspaces.json`、自动探测宿主非破坏性安装原生插件/技能、通过 `--workpack-adapter auto\|openspec\|builtin` 选定并持久化工作包适配器，并可附带 `--serve` 启动或复用动态蓝图守护服务 |
| 协同与守护 | `bw serve` / `bw workpack` / `bw apply` / `bw export-html` | 启动本机 `127.0.0.1` 零依赖 HTTP+SSE 筑界操作台服务（`.boundwright/runtime/server.json` 存活幂等复用 + CSRF/Origin 防护）、全生命周期管理工作包（`list\|show\|new\|confirm\|complete`）、校验分支基准受控执行 `ACT-xxxx` 意图单、导出内嵌固化度与工作包快照的零外部请求单文件离线 HTML |
| 原生宿主集成 | `bw mcp-serve` / `bw hook` | 提供纯标准库 stdio JSON-RPC MCP 工具集（含 `bw_create_workpack` / `bw_confirm_workpack`）与 `ui://boundwright/blueprint.html` Antigravity `aux_pane` 侧栏应用，以及 `PreToolUse`（`L0` 黑盒禁区 + 工作包门禁/激活意图单范围 + `hardening-manifest` Default-Deny 事前门禁）/`PostToolUse`/`Stop` 实时进度钩子 |
| 安装与卸载 | `bw install` / `uninstall` | 面向工作区 `.agents/skills/`、全局 `~/.agents/skills/` 与原生插件目录执行带 `.bw-skill-manifest.json` 签名校验的非破坏性挂载与清理；工作区安装支持 `--workpack-adapter auto\|openspec\|builtin` |
| 硬化与演进 | `plan` / `route` / `record-run` / `verify` / `tighten` / `audit-packet` / `diff` | 直接委托调用模块 5 公开入口 [hardening_cli.py](../../assets/repo-hardening/scripts/hardening_cli.py)（支持 `record-run --workpack <name>` 记录红绿证据）与模块 4 公开入口 [document_expression_api.py](../../assets/document-expression/scripts/document_expression_api.py) |
| 脱敏反馈 | `bw feedback` | 委托调用 [consent_store.py](../../assets/issue-feedback/scripts/consent_store.py) 与 [issue_reporter.py](../../assets/issue-feedback/scripts/issue_reporter.py)（`status` / `terms` / `grant` / `revoke` / `report`） |

`bw status` 确定性判定九个工作区阶段：`uninitialized` → `quickstart-ready` → `investigated` → `understanding-draft` → `modeled` → `blueprint-pending-approval` → `approved-pending-hardening` → `hardened-clean` / `hardened-needs-route` / `stale-needs-review`。

### 2.3 非破坏性 `.agents/skills` 挂载与原生插件包

- **可移植单入口默认策略**：`bw install --workspace <repo>` 默认仅在 `.agents/skills/bw/` 安装单一顶层入口（底层 6 模块规程自动转换为内嵌 `modules/<mod>/playbook.md` 且不含机器绝对路径，安全支持提交进团队 Git 仓库共享）；加 `--all-skills` 可展开全部独立模块技能目录，加 `--bind-local-checkout` 或 `--global` 则额外写入本机 Python 解释器回退命令。
- **原生插件全家桶（Skill + MCP App + Hooks）**：仓库根与 `bw install --plugin-dir <dir>` 产物同步提供符合宿主严格 Schema 的 [plugin.json](../../plugin.json)、[mcp_config.json](../../mcp_config.json)、[hooks.json](../../hooks.json)、[skills/bw/SKILL.md](../../skills/bw/SKILL.md)、[scripts/plugin_runner.py](../../scripts/plugin_runner.py) 与方形图标 [assets/logo.svg](../../assets/logo.svg)。其中 [boundwright/hook_runner.py](../../boundwright/hook_runner.py) 的 `PreToolUse` 钩子对未纳管普通仓库保持 100% 零干扰放行，对已纳管工作区则执行双层事前写前门禁：（1）无条件阻断针对 `L0` 黑盒保护禁区（`protectedZones`）的越界写入；（2）当当前分支存在 `running` 态施工类 `ActionIntent` 或生效的 `hardening-manifest.json`（含零 `L0` 黑盒模块的全激活硬化仓）时，按 Default-Deny 校验授权模块 `ownedPaths` 与 `allowedNewFileGlobs` 白名单（放行 `.boundwright/` 运行态目录与标准工程文档配置），越界企图在落盘前即返回 `deny` 并追加 `hook.blocked` 实时事件。同时，本地 `.boundwright/branches/<slot>/` 按当前 Git 分支隔离模型、蓝图与硬化指针（[boundwright/git_watcher.py](../../boundwright/git_watcher.py)），配合结构化意图单存储（[boundwright/intent_store.py](../../boundwright/intent_store.py)）与守护服务（[boundwright/server.py](../../boundwright/server.py)），在切换分支时自动热切快照或触发分叉保护冻结，防止跨分支串线污染。
- **托管签名防覆盖锁**：[boundwright/installer.py](../../boundwright/installer.py) 为每个托管目录写入 `.bw-skill-manifest.json`（记录 `managedBy: "boundwright"`、版本号与文件 SHA-256 映射）。若目标已存在无托管签名的同名自定义目录或用户已手改托管文件，安装器立即报错阻断；`bw uninstall` 仅移除验签通过的托管目录，完整保留第三方技能且在清空后自动回收空父目录。

### 2.4 顶层阶段感知总控技能与单模块极速破冰

- **渐进披露路由**：顶层技能 [assets/bw/SKILL.md](../../assets/bw/SKILL.md) 保持精悍（< 120 行），强制要求 Agent 第一步调用 `bw status --workspace . --json`，再按“阶段 × 用户意图”路由表每次只读取当前步骤所需的 **1 份**子模块规程。
- **外围自动 `L0` 隔离**：[boundwright/quickstart.py](../../boundwright/quickstart.py) 沿根目录至 `--focus` 目标目录的路径链逐层切分未展开的兄弟业务目录，填入模块 1 请求的 `scope.peripheral`（紧凑预算 `candidates=300, totalBytes=524288`），经单模块定标硬化后自动映射为模块 5 的 `black-box-protected-zone`（`L0`），使编码 Agent 若越界触碰未展开的外围模块即被 `bw route` / `bw verify` 机械拦截。

### 2.5 内置零依赖迷你存量靶场

[assets/bw/playground/](../../assets/bw/playground/PLAYGROUND.md) 提供纯标准库迷你电商订单与优惠券仓库模板（[orders/service.py](../../assets/bw/playground/orders/service.py)、[coupons/wallet.py](../../assets/bw/playground/coupons/wallet.py)、[shared/db.py](../../assets/bw/playground/shared/db.py)、[demo_cli.py](../../assets/bw/playground/demo_cli.py)），浓缩散装布尔状态、跨模块私有账本直写、已发货误取消 `DRIFT` 与网关超时悬空 `GAP`。`bw playground` 严格拒绝非空目标目录，确保绝不污染用户既有工程文件。

### 2.6 可插拔工作包适配器、SDD 配置器与 OpenSpec 防绕过双向桥接

[boundwright/workpacks.py](../../boundwright/workpacks.py) 为新功能（`feature`）、偏差修复（`fix`）、模块硬化（`harden`）以及契约不变的性能调优（`tune`）/内聚重构（`refactor`）提供统一的 SDD + TDD 工作包契约与按复杂度自适应的四轨道演进机制：

- **双适配器解耦承载目录与可视化 SDD 配置器**：注册表固定在 `.boundwright/workpacks/registry.json` 原子维护门禁确认与内部执行边界引用（`executionRef`），工作区 SDD 配置集中维护于 `.boundwright/config.json` 的 `workpack` 段（含 `adapter`、`root`、`autoSyncOpenspec`、`openspecGuidanceSynced` 与 `roleModels`），并通过 `bw workpack config`、`GET/POST /api/workpacks/config`、MCP `bw_configure_workpack` 及演进看板顶栏配置器统一读写：
  - **OpenSpec 适配器（`openspec`）**：承载于 `openspec/changes/<name>/`，立项时调用 `openspec new change <name>`（归档后自动兼容 `openspec/changes/archive/*-<name>/`），将 `proposal.md`、`specs/**/spec.md` + `design.md`、`tasks.md` 映射为评估、规格与任务清单；当 `autoSyncOpenspec` 开启（默认开启）时，`list_workpacks`、`bw status` 与 `bw serve` 自动幂等扫描 `openspec/changes/*`（含 `archive/`）将直接由 `/openspec-propose` 创建的变更纳管入看板，不覆盖已登记条目的门禁与实跑证据；同时支持通过 `bw workpack config --sync-guidance` 以 `# >>> boundwright-sdd-guidance >>>` 注释锚点向 `openspec/config.yaml` 非破坏性注入筑界托管协作规则；
  - **内置自由模式适配器（`builtin`）**：100% 零外部依赖，默认承载于 `.boundwright/workpacks/items/<name>/{brief.md, spec.md, tasks.md}`（不侵入业务源码树），支持通过 `bw workpack config --root <dir>` 改为仓库可见相对目录以便随 PR 审阅。
- **确定性门禁、防绕过守卫与红绿实跑闭环**：对规格文档执行行尾空白与换行规范化后的 SHA-256 摘要比对，规格确认后自动生成绑定影响模块 `owned` 允许路径的 `ActionIntent` 作为写前钩子边界；当工作区存在未确认门禁的活跃工作包或未确认的 OpenSpec 变更时，[boundwright/hook_runner.py](../../boundwright/hook_runner.py) 的 `PreToolUse` 钩子自动阻断绕过门禁直接写入业务源码的行为并附带可执行微处方。红绿证据由 `bw record-run --workpack <name>` 追加至 `.boundwright/workpacks/runs.jsonl`，仅在最小回归通过、生成新蓝图快照且 `blueprint_diff` 零回退时归档进入 `done`。
- **推荐但不强制依赖**：`bw install` 与 `bw bootstrap` 通过 `--workpack-adapter auto|openspec|builtin` 选择并持久化工作区配置——交互终端提示推荐 OpenSpec 及安装指引供用户选择，非交互环境按 `openspec/` 根目录与 CLI 可用性自动选定并在结构化输出中附带推荐说明，绝不自动联网安装任何第三方规格框架，也绝不因未安装 OpenSpec 阻断任何命令。

## 3. 本仓自举与验证覆盖

本模块作为 `onboarding-and-distribution` 纳入 [build_self_bootstrap.py](../../assets/repo-hardening/scripts/build_self_bootstrap.py) 自举蓝图与 `.boundwright/hardening/` 门禁，仅通过模块 1/4/5 显式公开入口交互，配套单测位于 `tests/onboarding-and-distribution/` 并在 CI 中执行离线 wheel 构建安装冒烟核验。
