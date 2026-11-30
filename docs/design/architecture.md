# 存量冷启动与新项目高可靠 AI 开发环境脚手架架构

状态：2026-11-26。模块 1–5 确定性核心链路与顶层零门槛 CLI 分发层（`onboarding-and-distribution`）均已基于 **100% Python 3 标准库**落地，支持标准 Agent 沙箱与离线安装；模块 3 与模块 4 收敛为单轨 `3.0` 契约并建立显式公开导出入口；模块 5 `repo-hardening` 提供硬化总控、三层原生测试覆盖对账与最小回归路由；顶层全局命令 `bw`（及 `boundwright`）与阶段感知入口 `/bw` 打通了从首次试用到日常研发的渐进漏斗，且本仓库自身已围绕全部核心模块完成端到端自举硬化与 CI 门禁接入。

## 四步渐进上手路径与顶层入口层

为消除跨仓库接入的心智门槛，系统在五模块底层能力之上提供统一的 `bw` 命令行与阶段感知总控技能（详见 [onboarding-and-distribution.md](onboarding-and-distribution.md)）：

1. **一行安装与非破坏性挂载**：通过零依赖 PEP 517 标准包提供 `bw` / `boundwright` 全局入口（兼容 `pipx`、`uvx` 与 `python3 -m boundwright`），由 `bw install` 向目标仓 `.agents/skills/` 或原生插件目录挂载精简 `/bw` 入口（带 `.bw-skill-manifest.json` 签名防覆盖保护）。
2. **3 分钟 `bw playground` 零风险体验**：在空目录一键初始化内置纯标准库迷你存量 Git 仓库，直观复现隐式布尔标志、跨模块直写、`DRIFT` 与 `GAP`。
3. **10 分钟 `bw quickstart --focus <dir>` 单模块破冰**：仅锁定单个拟修改业务目录展开紧凑取证与单轮合并把关，自动将其余未展开兄弟目录归入 `scope.peripheral` 并封为 `L0` 黑盒保护禁区，快速产出首张离线 `inspector.html` 与原生最小回归护栏。
4. **日常 `bw route` 受控演进**：`bw status` 自动诊断工作区阶段与受控源码漂移，`/bw` 按渐进披露每次仅加载单一子模块规程，驱动 `bw route` / `bw record-run` / `bw verify` 执行秒级最小回归。

## 北极星：解决“存量冷启动悖论”

成熟存量仓库想引入 AI 高可靠开发，需要先有可信的业务边界、状态契约与轻量验证底座；而这些底座恰恰又依赖对存量代码的完整理解与改造。本项目把这一悖论拆成可增量推进的五个底层模块：

1. **逆向建图（模块 1–3）**：从存量工程材料受控取证，与负责人对齐业务边界、现状与规划，沉淀为结构化标准理解模型——包括持久生命周期实体与高风险协调协议的分层状态机、代码归属三桶（`owned` / `shared-infra` / `entangled-drift`）以及四类业务架构与可验证性病灶。
2. **模型秒验与人类最小把关（模块 4）**：从同一份模型确定性生成 `statechart-ir.json`，以零依赖有界状态检验（Mini-TLC）发现未定义事件盲区、不可达状态、非终态死锁与最短不变量反例；以 `L0 Feature & Boundary Map + L1/L2 Statechart` 双轨蓝图（Git 文本轨 + 单文件离线 `inspector.html`）承载人类审阅；对病灶与 `DRIFT` 路径确定性开出设计模式处方、双粒度存量豁免棘轮与 `L0–L3` 改造梯度，并为需求变更导出受控施工契约包。
3. **原生技术栈硬化与最小回归路由（模块 5）**：同时消费模块 1 `technicalProfile` 与模块 4 获批的 `statechart-ir`，指挥并机械核验编码 Agent 围绕目标仓自身原生技术栈落地三层最小有效测试网（模块单测、跨模块边界契约测试、高风险协调链路定向冒烟测试）、Default-Deny 范围与导入边界门禁及双粒度存量棘轮，并在后续每次需求改动时精确路由最小必要回归测试集。

新项目沿用同一链路：没有实现观察时所有迁移均为 `PLAN`，蓝图即设计契约，模块 5 按挡位生成验证底座。

## 设计哲学

1. **局部完备、未知显式的理解地图**：严格区分客观事实（代码观察、已验证实现、历史运行记录）与主观目标（产品意图、未来规划、计划清理），未分析或无依据之处必须显式记录缺口（`gaps`）。状态机未知去向画成指向 `GAP` 的显式缺口，不补造默认路径。
2. **两级推理解耦与人机长板互补**：AI 与确定性脚本承担跨文件取证、分支穷举、依赖闭包、完备性矩阵与有界状态检验；人类（项目负责人）承担目标定义、隐性业务上下文补充、职责合理性审视以及治理挡位拍板。领域/契约级推理（模型层）与工程实现级推理（代码层）解耦但互锁。
3. **先理解校对，后表达呈现**：表达层（模块 4）不猜测或重解释业务语义；遇到缺失条件、异常结果或关系必须退回模块 2/3 校对或补查。
4. **不可变制品交接与确定性底座**：所有持久化快照与交付包通过 `CURRENT.json` + SHA-256 摘要原子提交；后端检验、构建与 CLI 分发保持 100% Python 3 标准库、零第三方依赖；`inspector.html` 为单文件零外部网络请求的离线页面。
5. **分层验收自律**：机械结构校验、Mini-TLC 模型检验、作者来源核对、独立 AI 接续、真实负责人/读者验收严格分层报告；不以构建成功或局部无反例冒充整体正确。
6. **渐进治理而非休克重构**：治理建议必须绑定本仓证据、精确作用域、模式级铺装路与存量豁免棘轮；`L1` 允许存量零重构 + 增量旁路 `Sprout` 隔离，`L0` 暂缓的邻接模块只作为黑盒禁区，不阻塞当前模块单点增量施工。

## 模块与交接

| 模块 | 输入 | 职责与输出 | 边界 |
| --- | --- | --- | --- |
| 0 统一 CLI 分发与极速破冰 `onboarding-and-distribution` | 目标业务工作区、用户自然语言意图或聚焦子目录 | 零依赖包构建、`bw` 统一命令、`status`/`doctor` 探针、非破坏性技能/插件挂载、`quickstart` 外围黑盒切分与 `playground` 迷你靶场 | 仅经底层模块显式公开入口编排转发，不改写模块 1–5 核心校验语义 |
| 1 仓库调查 | 用户目标、仓库、已有资料、允许范围 | 调查材料、技术画像、来源定位、线索、冲突与调查限制（`investigation-v1`） | 不决定最终功能模块，不撰写正式文档 |
| 2 系统理解与用户校对 | 调查材料、用户背景、模型核查反馈 | 系统用途、候选/已确定模块边界、跨模块关联与项目阶段的版本化工作记录（`understanding-work-v1`） | 目录不自动等于模块；意图不等于实现；输出是过程记录 |
| 3 标准化系统理解模型 | 模块 2 工作记录（只读承接）、补充依据 | 单轨 `contractVersion="3.0"` 标准模型：模块/概念/代码三桶归属、一等公民分层状态机、场景、规则与不变量、关系、四类架构病灶、依据与缺口；纯 JSON 知识视图与语义投影 | 按已确定的 N 个模块维护 N 个任务；拒绝旧版契约；不生成伪 Markdown 副本 |
| 4 Statechart 蓝图与人类最小把关台 | 单轨语义投影、就绪判断、负责人治理决策 | `statechart-ir.json`（四态诊断、完备性矩阵、Mini-TLC 反例、治理处方与挡位）；`index.md` / `blueprint.md` / `.mmd` / `.svg` 文本轨；单文件离线 `inspector.html`；`change-control-packet`；跨快照 `blueprint_diff` | 缺事实返回 2/3，不自行补造；不实现目标仓落盘 |
| 5 仓库硬化总控与最小回归路由 `repo-hardening` | 模块 1 `technicalProfile` + 模块 4 获批 `statechart-ir` / `change-control-packet` | 绑定宿主技术栈的 `hardening-manifest`、三层原生测试双向覆盖账本、Default-Deny 范围与跨语言边界门禁、双粒度存量棘轮、最小回归命令路由与实跑盲审证据包（`hardening-v1`） | 不捆绑异构测试运行时；拒绝 `draft`/`needs-review` 模块；无实跑绿灯回执不放行验收 |
| 6 开源脱敏诊断反馈 `issue-feedback` | 工具内部异常事件、用户显式同意条款授权或匿名复现 Issue | 默认关闭条款存储、内部故障分流、阶段 A 白名单重映射 + 阶段 B 二次反向词元硬熔断、`gh` 指纹查重提单/离线 `outbox` 与众包回归入库（`feedback-v1`） | 业务仓 `GAP`/`DRIFT` 绝不外发；残留 1 处私有词元立即硬熔断；仅经公开入口接受 `bw feedback` 调用 |

主路径：0（状态探针与按需路由）→ 1 → 2 ↔ 3 → 4 → 5。2/3 与用户校对构成循环，新的调查缺口可以回到 1 补查。模块 4 只消费模块 3 当前单轨投影；模块 5 只消费模块 4 已绑定模型摘要且获批的硬化中间表示。单文件离线 `inspector.html` 与 Git 原生 `.mmd/.md` 覆盖本地审阅与 PR 协作场景，运行期不依赖 Node 构建链。

## 单轨交接说明

- **模块 0 → 1/4/5**：`bw quickstart` 生成符合模块 1 `REQUEST` 契约的局部聚焦请求（兄弟业务目录归入 `scope.peripheral`）；`bw status` 与 `bw` 子命令仅经模块 4 `document_expression_api` 与模块 5 `hardening_cli` 公开接口读取与转发。
- **模块 2 → 3**：模块 3 直接从模块 2 的 `understanding-work-v1` 工作记录只读承接，生成单轨 `3.0` 标准模型。候选划分下可无损承接模块草案、跨模块交接与项目阶段，但不为候选模块创建理解子任务，也不满足正式蓝图就绪条件。
- **模块 3 → 4**：模块 4 只接收 `contractVersion="3.0"` 的语义投影，对其它版本立即拒绝。投影无损包含复合状态嵌套、正交分区、显式 `forbidden` 跃迁、不变量、代码三桶归属与四类病灶，不含任何布局坐标。
- **模块 1 + 4 → 5**：`statechart-ir.json` 精确绑定模型摘要与各模块获批挡位（含 `allowedNewFileGlobs`、`forbiddenImports`、`contractTargets` 及 `modelMetrics`/`fileMetrics` 双粒度棘轮基线），结合模块 1 的 `technicalProfile` 与读取回执 SHA-256 共同驱动模块 5 对齐宿主技术栈；决策绑定的模块摘要过期（`needs-review`）或受控源码未登记漂移时，模块 5 立即阻断下发改造。
- **单轨契约边界**：模块 3 与模块 4 严格只接受 `contractVersion="3.0"` 输入，不保留 `1.0/2.0` 旧版兼容或自动迁移分支。

## 当前进展与本仓自举入口

1. **已完成五模块闭环基线与零门槛 CLI 分发**：模块 1 持久调查与跨进程补查；模块 2 三项业务交付保存与无聊天接续；模块 3/4 单轨 `3.0` 状态机模型、Mini-TLC、治理处方、受控施工包与双轨蓝图（见[模块 3](understanding-model.md)、[模块 4](document-expression.md)）；模块 5 硬化总控、覆盖对账与最小回归路由（见[模块 5](repo-hardening.md)）；以及统一 `bw` CLI、插件/技能安装器与极速破冰靶场（见[分发与上手设计](onboarding-and-distribution.md)）。
2. **已完成跨语言多栈硬化规划与路由验证**：覆盖 Python 标准库单仓与 TypeScript/NestJS/pnpm/Jest 多包仓库的宿主测试栈自动对齐、`L2` 微创纯核硬化与 `L0` 外围黑盒保护区并存、模型级棘轮基线及分级最小回归路由（见[多栈演练单测](../../tests/repo-hardening/test_ts_nestjs_drill.py)）。
3. **已完成本仓库自身全量按需自举硬化（Self-Bootstrap）**：通过 [build_self_bootstrap.py](../../assets/repo-hardening/scripts/build_self_bootstrap.py) 按需确定性生成本仓八大受控模块（模块 1–5 + `ui-inspector` + `onboarding-and-distribution` + `issue-feedback` 及内置 `playground` 模板）与七台核心状态协议（`atomic-snapshot-commit`、`evidence-reanchor-lifecycle`、`governance-approval-sync`、`skill-mount-and-onboarding`、`action-intent-lifecycle`、`git-branch-slot-sync`、`sanitized-feedback-pipeline`）的单轨 `3.0` 双轨蓝图、无预设源码树防漏管盲扫对账及 `.boundwright/hardening/` 门禁（运行期产物默认列入 `.gitignore`，不污染源码树），全面接入 [run_all.py](../../tests/run_all.py) 与纯 Python 标准库零外部依赖 CI。
