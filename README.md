<div align="center">
  <img src="assets/logo.svg" alt="Boundwright Logo" width="84" height="84" />
  <h1>Boundwright（筑界）</h1>
  <p><strong>Bound right before AI writes.</strong></p>
  <p>面向存量破冰与新项目的高可靠 AI 工程治理工具链 —— 以诚实状态图、有界模型秒验与渐进式边界护栏驯服复杂代码库</p>
  <p>
    <code>Python &gt;= 3.10</code> · <code>100% 标准库零第三方依赖</code> · <code>内置 Mini-TLC 有界检验</code> · <code>单文件离线把关台</code> · <code>MIT License</code>
  </p>
</div>

---

**先筑诚实边界，再放手 AI 施工。**

**Boundwright（筑界）** 将代码库中的源码实现、工程配置、业务背景与架构约束，确定性地转化为**人机共读的分层 Statechart 蓝图、毫秒级有界状态检验（Mini-TLC）与宿主原生最小回归护栏**。它无需全仓休克重构，让你在 **10 分钟内切出单模块安全施工区**，彻底终结编码 Agent 在真实业务仓库中“盲猜隐性状态、脑补异常分支、顺手改坏邻接模块”的失控风险。

> **为什么叫 Boundwright（筑界）？** 谐音 *"bound right"*（把边界定准、把契约绑牢），浓缩项目的三重核心思想：
> - **Boundary（物理边界与黑盒封舱）**：外科式锁定当前拟修改模块，未展开的兄弟目录自动封入 `L0` 默认拒绝（Default-Deny）黑盒禁区，机械阻断 AI 越界误伤；
> - **Bounded Check（有界检验与未知诚实）**：内置零依赖 Mini-TLC 状态检验器，穷举 `State × Event` 矩阵与最短不变量反例；实现偏差标为 `DRIFT`，未探明去向强制标为 `GAP`，**绝不在图上脑补默认成功路径**；
> - **Bound Contract（人机绑定契约与棘轮硬化）**：人类负责人只需在单文件零网络请求的 `inspector.html` 上拍板 `L0–L3` 治理挡位，即可驱动宿主原生测试栈落地回归护栏与单向防回潮棘轮（Ratchet）。

---

## 为什么需要 Boundwright？（直击“存量冷启动悖论”）

在从零起步的玩具项目里，编码 Agent 往往无往不利；但在散落着隐式布尔标志（`is_paid && !is_cancelled`）、跨模块私有直写、缺少快速单测的**成熟存量仓库**中，团队常常困于两难悖论：

- **若直接放任 AI 裸改代码**：AI 看不见跨文件隐性不变量，极易写出矛盾状态（`DRIFT`）、漏掉超时回调盲区（`GAP`），甚至跨目录顺手改坏外围老业务；
- **若先全仓补齐文档与测试再引入 AI**：动辄数周停航盘点与休克重构，业务排期根本等不起；而纯自然语言 Prompt 或静态长文规范，写完第二天就会与真实代码脱节腐化。

| 维度 | 直接让 AI 裸改存量代码 | 传统全仓盘点 / 纯文字规范 | **Boundwright（筑界）渐进治理** |
| --- | --- | --- | --- |
| **首轮接入成本** | 0 分钟（但隐性状态事故与返工极高） | 数周全仓梳理或休克式重写 | **10 分钟单模块破冰**（`--focus` 仅锁定 1 个目录） |
| **外围老模块安全** | 极易跨目录牵连修改、引爆未知副作用 | 依赖人工 Code Review 肉眼盯防 | **自动封入 `L0` 黑盒禁区**，越界改动直接门禁拦截 |
| **未知与异常分支** | 大模型倾向静默跳过或脑补默认成功 | 文字描述模糊，无法机械核验 | **未知显式标 `GAP`、偏差标 `DRIFT`**，Mini-TLC 秒级搜反例 |
| **负责人审阅负担** | 逐行硬啃数千行 AI 生成代码 Diff | 阅读冗长且真假难辨的 Markdown | **单文件离线 `inspector.html` 最小把关台**，三层缩放拍板 |
| **日常回归效率** | 无测试裸奔，或每次改动全量慢跑 | 手工挑选测试命令，易漏掉跨模块契约 | **按变更波及半径精确路由最小原生测试集** + 单向棘轮防退化 |

> **新项目（Greenfield）同样开箱即用**：尚无存量代码时，所有状态迁移以 `PLAN`（设计意图）起草，经 Mini-TLC 秒验无死锁、无孤立态与不变量冲突后，直接按挡位生成宿主原生测试骨架与模块边界门禁。

---

## 核心工作流与核心概念

```mermaid
flowchart LR
    A["1. 局部破冰与受控取证<br/>bw quickstart + SHA-256 回执"] --> B["2. 诚实状态机建模<br/>代码三桶归属 + 四类病灶排查"]
    B --> C["3. Mini-TLC 有界模型秒验<br/>VERIFIED · PLAN · DRIFT · GAP"]
    C --> D["4. 人类最小把关台<br/>离线 inspector.html 拍板 L0–L3"]
    D --> E["5. 原生测试硬化与最小回归<br/>三层测试网 · 单向棘轮 · bw route"]
    E -. "增量需求波及评估 / 纯重构重锚定" .-> C
```

### 1. 两级推理解耦：AI 苦力穷举，人类极简拍板

- **AI 与确定性标准库脚本负责“做厚取证与穷举”**：跨文件只读取证、代码归属三桶切分（专属 `owned` / 共享底座 `sharedInfra` / 跨模块纠缠 `entangledDrift`）、四类架构病灶排查、`State × Event` 完备性扫描与有界 BFS 最短反例搜索；
- **人类负责人只负责“做薄高价值决断”**：无需通读长篇中间过程，仅在双轨同源产物（Git 原生 `.md/.mmd/.svg` 文本轨 + 单文件离线 `inspector.html` 画布）上按 **`L0` 模块禁写边界 → `L1` 复合状态图与置顶风险切片 → `L2` 完备性矩阵与重构处方** 三层缩放审阅，拍板各模块治理挡位。

### 2. 四态诚实诊断（拒绝幻觉补全）

状态机中的每一条迁移与事件响应严格区分“客观代码事实”与“主观设计意图”，绑定精确证据与测试语义：

| 诊断态 | 含义 | 原生测试网强制映射语义 |
| --- | --- | --- |
| `VERIFIED` | 存量代码实现与已确认业务意图、守卫条件完全一致 | 绑定强正负断言原生单测（连同 `FORBIDDEN` 显式禁止跃迁一并锁死） |
| `PLAN` | 新项目蓝图或规划中尚未落地的目标迁移 | 强制映射宿主原生 `todo` / `skip`，机械拦截空 `pass` 或 `assert True` 伪造绿灯 |
| `DRIFT` | 存量代码违背已确认意图或缺失关键守卫（如“已发货仍可取消”） | 显式暴露偏差锚点，自动生成标准设计模式铺装路（Paved Road）处方 |
| `GAP` | 代码去向未探明或外部异常未处理（如退款网关超时悬空） | 在蓝图中直指显式 `GAP` 缺口并标记 `todo` / `skip`，绝不静默掩盖 |

### 3. `L0–L3` 渐进硬化挡位（不休克重构的手术刀）

| 挡位 | 策略定位 | 适用场景与工程门禁效果 |
| --- | --- | --- |
| **`L0`** | **外围黑盒封禁（Black-Box Zone）** | 暂不改造的邻接老模块。**零重构投入**，直接封入 Default-Deny 禁写保护区，任何越界改动立即拦截 |
| **`L1`** | **零重构旁路生芽（Sprout）** | 高度纠缠的遗留大文件。禁止继续向老控制流内联塞分支，新增逻辑抽入纯函数旁路单元（Sprout）单测验证，并开启存量棘轮防恶化 |
| **`L2`** | **微创纯核抽离（Pure Core）** | 当前主力迭代模块。剥离核心状态决策与外部 I/O，锁死模块专属写白名单、跨语言静态导入边界与 Tier 1 状态矩阵单测 |
| **`L3`** | **跨模块契约锁死（Full Lockdown）** | 核心交易或高风险协调链路。配齐模块单测（Tier 1）、跨模块公开边界契约测试（Tier 2）与关键协调协议定向冒烟（Tier 3） |

---

## 一句提示词零门槛安装并拉起交互式蓝图（AI One-Prompt Bootstrap）

无需记忆繁琐命令行，直接在你的编码助手（Antigravity / Claude Code / Codex / Cursor 等）中向任意存量或新建仓库发送以下一句话提示词，即可完成零依赖自举挂载并打开实时交互式蓝图：

> 请在当前仓库安装并自举 Boundwright（若尚未安装先运行 `pipx install git+https://github.com/huxihan/boundwright` 或使用 `uvx --from git+https://github.com/huxihan/boundwright`），执行 `bw bootstrap --workspace . --auto-host --serve`，对当前核心业务目录完成极速破冰并打开交互式蓝图面板。

也可以通过命令行四步极速上手（底层引擎、守护服务、MCP Server 与生命周期 Hooks **100% 基于 Python 3 标准库，`dependencies = []`**）：

### 第 1 步：一键自举挂载原生插件全家桶与实时蓝图服务

```sh
# 方式 A：通过 pipx 全局安装（同时提供短命令 bw 与全称命令 boundwright；亦可使用 uvx 免安装即跑）
pipx install git+https://github.com/huxihan/boundwright

# 方式 B：一键自检、自动向宿主（如 Antigravity 插件目录与 .agents/skills/）非破坏性挂载插件并启动实时蓝图守护服务
bw bootstrap --workspace /path/to/your-repo --auto-host --serve
```

> 原生 Agent 插件全家桶已内置于仓库根目录（[plugin.json](plugin.json)、[mcp_config.json](mcp_config.json)、[hooks.json](hooks.json)、[skills/bw/SKILL.md](skills/bw/SKILL.md)、图标 [assets/logo.svg](assets/logo.svg)），支持 Antigravity `aux_pane` 右侧常驻蓝图面板、一键拉起新代理会话（执行 `/bw apply ACT-xxxx`）以及 `PreToolUse` 双层事前门禁（无条件拦截 `L0` 黑盒禁区 + 激活施工意图单范围与 `hardening-manifest` Default-Deny 白名单写保护）；亦可运行 `bw install --plugin-dir <dir>` 导出独立插件包，或运行 `bw export-html` 随时导出单文件零外部请求的离线 `inspector.html` 快照。

### 第 2 步：3 分钟迷你存量靶场实操（`bw playground`）

在不触碰任何真实业务代码的前提下，一键在空目录生成浓缩了“散装布尔状态、跨模块私有账本直写、`DRIFT` 越权取消与 `GAP` 退款超时盲区”的迷你电商存量 Git 仓库（完整导览见 [PLAYGROUND.md](assets/bw/playground/PLAYGROUND.md)）：

```sh
bw playground --output /tmp/boundwright-playground
cd /tmp/boundwright-playground
python3 demo_cli.py   # 30 秒直观复现存量 DRIFT 与 GAP 病灶
bw status             # 查看工作区生命周期阶段与唯一推荐下一步
```

### 第 3 步：10 分钟真实仓库单模块极速破冰（`bw quickstart`）

首次接入大型存量项目**无需全仓盘点**——只锁定你今天即将修改的 **1 个业务子目录**，其余兄弟业务目录自动归入外围保护范围并映射为 `L0` 黑盒禁区：

```sh
cd /path/to/your-repo
bw quickstart --focus src/orders
```

随后在你的 AI 编程助手（Antigravity / Claude Code / Codex 等）中发送：

> 使用 `/bw` 按 `.boundwright/quickstart/request.json` 对 `src/orders` 执行单模块极速破冰：检出状态机中的 `DRIFT` 与 `GAP`，将外围模块封为 `L0` 黑盒保护区，生成离线把关台 `inspector.html` 并建立最小原生回归护栏。

生成后随时执行 `bw open`（或 `bw open --browser`）打开**单文件零外部网络请求**的离线把关台 `inspector.html` 与 `index.md`。

### 第 4 步：日常受控开发与波及半径最小回归（`bw route`）

模块完成定标硬化后，日常每次需求演进均按改动波及半径自动提速（内部实现改动仅跑本模块秒级单测；触及公开入口才自动升级跨模块契约与协调冒烟测试），并凭实跑绿灯回执门禁放行：

```sh
bw status                                      # 诊断工作区阶段、受控源码漂移或治理摘要过期状态
bw route                                       # 按 git diff 波及半径计算最小必跑原生测试命令并拦截 L0 越界
bw record-run && bw verify --require-runtime   # 采集匹配当前工作区摘要的实跑绿灯回执并执行范围/边界/棘轮验真
```

---

## 统一 CLI 与 `/bw` 渐进披露总控速查

顶层技能 [SKILL.md](assets/bw/SKILL.md) 遵循**先探针定阶段、再单步渐进披露**纪律：每次会话先调用 `bw status --json` 识别工作区所处生命周期阶段，随后仅按需加载当前步骤对应的 **1 份**子模块规程，避免一次性塞满上下文窗口。

| 场景分类 | 命令 | 核心作用 |
| --- | --- | --- |
| **一键自举** | `bw bootstrap [--workspace .] [--serve]` | 一键环境健康自检、幂等登记工作区并向宿主插件目录与 `.agents/skills/bw` 非破坏性签名挂载 |
| **诊断与破冰** | `bw doctor [--workspace .]` | 检查 Python 环境、内置规程、离线把关台模板、沙箱兼容 Git 与技能挂载状态 |
| **诊断与破冰** | `bw status [--workspace .] [--json]` | 精确判定 9 个工作区生命周期阶段、受控源码漂移、`L0` 黑盒计数与唯一推荐下一步 |
| **诊断与破冰** | `bw playground --output <dir>` | 在新建空目录初始化零依赖迷你存量靶场（严格拒绝非空目录，零污染风险） |
| **诊断与破冰** | `bw quickstart --focus <subpath>` | 生成紧凑预算聚焦调查请求，自动切分未展开兄弟目录为 `peripheral` 外围保护区 |
| **协同与守护** | `bw serve [--daemon\|--stop\|--sync-branch]` | 启动或幂等复用本机 `127.0.0.1` 零依赖 HTTP+SSE 动态交互式蓝图服务，支持分支槽热切与基准同步 |
| **意图与导出** | `bw apply <ACT-id>` / `bw export-html` | 校验分支与源码摘要基准受控执行操作意图单（`--rebind-baseline` / `--complete`）；导出零外链单文件离线 HTML |
| **宿主集成** | `bw mcp-serve` / `bw hook PreToolUse\|PostToolUse\|Stop` | 启动纯标准库 stdio JSON-RPC MCP Server（含 `aux_pane` 面板）；执行双层 Default-Deny 事前门禁与实时进度钩子 |
| **审阅与对比** | `bw open [--browser]` / `bw diff` | 定位或打开最新快照离线 `inspector.html`，或生成跨快照蓝图进退账单（`blueprint_diff`） |
| **挂载与卸载** | `bw install` / `bw uninstall` | 支持工作区 `.agents/skills/`、`--global` 与 `--plugin-dir` 签名托管安装及零残留干净卸载 |
| **硬化与门禁** | `bw plan` / `route` / `record-run` / `verify` | 生成宿主原生硬化清单、计算最小回归路由、封存实跑回执、执行范围/静态边界/覆盖账本验真 |
| **棘轮与盲审** | `bw tighten` / `bw audit-packet` | 修复历史技术债后单向收紧存量棘轮基线；导出脱敏可复核的独立盲审证据包 |
| **隐私与反馈** | `bw feedback status\|terms\|grant\|revoke\|report` | 管理默认关闭的纯本地白名单匿名拓扑诊断反馈 |

---

## 系统架构与设计文档全景

全链路采用**原子快照提交协议**（`CURRENT.json` + SHA-256 摘要校验），前后端模型契约统一收敛于单轨 `3.0` 标准（拒绝隐式降级或伪 Markdown 双向拼装）。**本仓库自身已围绕全部 8 个受控模块（含 `ui-inspector`、`issue-feedback` 及内置 `playground` 靶场模板）与 7 台核心状态机完成端到端自举硬化（Self-Bootstrap）、源码树无预设防漏管盲扫对账与纯 Python 标准库零外部依赖 CI 验真**：

- **7 台自举核心状态机**：`atomic-snapshot-commit`（原子快照提交）、`evidence-reanchor-lifecycle`（证据重锚定与修订）、`governance-approval-sync`（治理拍板与实跑封存）、`skill-mount-and-onboarding`（非破坏性技能签名挂载）、`action-intent-lifecycle`（操作意图单基准校验与转绿封存）、`git-branch-slot-sync`（Git 分支分槽热切与分叉冻结同步）、`sanitized-feedback-pipeline`（脱敏诊断反馈条款授权与二次反向熔断）。
- **总体设计**：[总体架构、北极星定位与模块单轨交接](docs/design/architecture.md) · [可复用模式与技术选型备忘](docs/design/reuse-notes.md)

| 层级与模块 | 核心职责 | 入口与契约索引 |
| --- | --- | --- |
| **0. 分发、协同与极速破冰**<br/>`onboarding-and-distribution` | 树内零依赖 PEP 517 打包、统一 `bw` CLI、HTTP+SSE 动态蓝图守护服务、按分支分槽、操作意图单、MCP App + 双层 Default-Deny Hooks、`quickstart` 与 `playground` 靶场 | [设计文档](docs/design/onboarding-and-distribution.md) · [顶层规程](assets/bw/SKILL.md) · [pyproject.toml](pyproject.toml) · [构建后端](_bw_build_backend.py) |
| **1. 受控仓库调查**<br/>`repository-investigation` | 受控路径与跨进程预算累计只读取证、SHA-256 读取回执、四维宿主技术画像提取与定向补查 | [设计文档](docs/design/repository-investigation.md) · [调查规程](assets/repository-investigation/SKILL.md) · [契约 v1](assets/repository-investigation/contracts/investigation-v1.md) · [最小示例](assets/repository-investigation/contracts/examples/minimal.json) |
| **2. 系统理解与校对**<br/>`system-understanding` | 承接调查证据，与负责人迭代校对系统用途、业务模块边界、无主实现聚类推断、跨模块交接与项目阶段，支持无聊天记录独立接续 | [设计文档](docs/design/system-understanding.md) · [校对规程](assets/system-understanding/SKILL.md) · [工作记录契约](assets/system-understanding/contracts/understanding-work-v1.md) · [局部冻结示例](assets/system-understanding/contracts/examples/partial-freeze.json) |
| **3. 标准化理解模型**<br/>`understanding-model` | 维护一等公民分层状态机（复合嵌套、正交分区、`forbidden` 跃迁与不变量）、代码归属三桶、四类架构病灶及纯重构免打扰证据重锚定（`reanchor_evidence`） | [设计文档](docs/design/understanding-model.md) · [建模规程](assets/understanding-model/SKILL.md) · [模型契约 3.0](assets/understanding-model/contracts/understanding-model-v3.md) · [任务契约](assets/understanding-model/contracts/module-tasks-v1.md) · [快照示例](assets/understanding-model/contracts/examples/snapshot-protocol.json) · [社区示例](assets/understanding-model/contracts/examples/community.json) |
| **4. Statechart 蓝图与前端把关台**<br/>`document-expression` · `ui-inspector` | 生成 `statechart-ir.json`、执行 Mini-TLC 有界检验、开具设计模式处方、导出受控施工包，并结合预编译单文件模板渲染离线/在线/MCP 三态把关台 `inspector.html` | [设计文档](docs/design/document-expression.md) · [表达规程](assets/document-expression/SKILL.md) · [蓝图契约 3.0](assets/document-expression/contracts/document-expression-v3.md) · [配置示例](assets/document-expression/contracts/examples/blueprint-config.json) · [前端配置](ui/inspector/vite.config.ts) |
| **5. 仓库硬化与最小回归**<br/>`repo-hardening` | 对齐宿主原生测试栈，执行 Default-Deny 改动范围守卫、跨语言静态导入禁令、三层测试双向对账、源码树无预设盲扫对账、双粒度棘轮与变更波及最小回归路由 | [设计文档](docs/design/repo-hardening.md) · [硬化规程](assets/repo-hardening/SKILL.md) · [硬化契约 v1](assets/repo-hardening/contracts/hardening-v1.md) · [清单示例](assets/repo-hardening/contracts/examples/minimal-manifest.json) · [自举脚本](assets/repo-hardening/scripts/build_self_bootstrap.py) |
| **6. 开源脱敏诊断反馈**<br/>`issue-feedback` | 默认关闭条款授权、工具内部故障分流、阶段 A 白名单重映射 + 阶段 B 二次反向词元硬熔断、`gh` 指纹查重提单/离线 `outbox` 与众包回归入库 | [设计文档](docs/design/issue-feedback.md) · [反馈规程](assets/issue-feedback/SKILL.md) · [反馈契约 v1](assets/issue-feedback/contracts/feedback-v1.md) · [同意条款](assets/issue-feedback/contracts/terms-v1.md) · [匿名拓扑示例](assets/issue-feedback/contracts/examples/minimal-repro.json) |

---

## 隐私安全承诺（零静默遥测与确定性脱敏反馈）

Boundwright **不包含任何中心化遥测后端或后台埋点**。可选的诊断反馈组件（[设计文档](docs/design/issue-feedback.md) · [反馈规程](assets/issue-feedback/SKILL.md) · [反馈契约](assets/issue-feedback/contracts/feedback-v1.md) · [同意条款](assets/issue-feedback/contracts/terms-v1.md) · [匿名拓扑示例](assets/issue-feedback/contracts/examples/minimal-repro.json)）严守三重确定性防线：

1. **默认严格关闭（Opt-in）**：初始状态恒为 `off`（企业 CI 可设 `BW_FEEDBACK_FORCE_OFF=1` 全局硬锁关闭）；仅在显式审阅条款授权后才可启用 `preview-confirm` 或 `auto-submit`，随时可通过 `bw feedback revoke` 一键撤回。
2. **零大模型纯本地白名单脱敏 + 二次反向熔断**：仅针对本工具自身内部异常触发（业务仓 `GAP`、`DRIFT` 或门禁拦截一律阻断误报）；物理丢弃原始异常消息与文件路径，将状态机单向重映射为 `M1/S1/E1/G1/I1` 匿名拓扑，并执行二次反向扫描——残留 **1 处**私有词元立即硬熔断阻断外发。
3. **公开可审计通道与众包回归棘轮**：外发仅复用本机公开可审计的 `gh` CLI 按故障指纹查重提单（离线环境自动落盘至 `.boundwright/feedback/outbox/`），社区匿名拓扑复现包校验后固化入 `tests/crowdsourced-regressions/`。

---

## 贡献者验证与底层模块自检

在本仓库根目录可一键运行全量回归（涵盖全部单元测试套件、离线 `.whl` 打包安装冒烟、示例契约构建、本仓自举门禁核验及全仓 Markdown 相对链接检查）：

```sh
python3 tests/run_all.py --contracts --links
```

<details>
<summary><strong>展开查看各子模块独立契约校验与本仓自举调试命令</strong></summary>

```sh
# 模块 1：仓库调查契约与单测
python3 assets/repository-investigation/scripts/validate_investigation.py assets/repository-investigation/contracts/examples/minimal.json
python3 -m unittest discover -s tests/repository-investigation

# 模块 2：系统理解工作记录契约与单测
python3 assets/system-understanding/scripts/validate_understanding.py assets/system-understanding/contracts/examples/partial-freeze.json
python3 -m unittest discover -s tests/system-understanding

# 模块 3 & 4：3.0 状态机模型校验、双轨蓝图构建与离线把关台核验
python3 assets/understanding-model/scripts/validate_model.py assets/understanding-model/contracts/examples/community.json --tasks assets/understanding-model/contracts/examples/community-tasks.json
python3 tests/understanding-model/build_examples.py
python3 tests/document-expression/build_demo.py --output /private/tmp/boundwright-blueprint-demo
python3 assets/document-expression/scripts/expression_check.py validate /private/tmp/boundwright-blueprint-demo/community/blueprint/snapshots/snapshot-00000001

# 模块 5：按需重新构建本仓库自身 .boundwright/ 自举蓝图与硬化快照并执行最小回归路由验证
python3 assets/repo-hardening/scripts/build_self_bootstrap.py
python3 -m boundwright verify --workspace . --require-runtime
python3 -m boundwright route --workspace . --changed assets/repo-hardening/scripts/coverage_ledger.py
python3 -m boundwright route --workspace . --changed assets/issue-feedback/scripts/feedback_scrubber.py
python3 -m boundwright route --workspace . --changed assets/bw/playground/orders/service.py
python3 -m boundwright route --workspace . --changed assets/understanding-model/scripts/understanding_model_api.py
```

</details>

---

## 开源许可

本项目基于 [MIT License](LICENSE) 开源发布。
