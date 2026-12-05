<div align="center">
  <img src="assets/logo.svg" alt="boundwright logo" width="88" height="88" />
  <h1>boundwright</h1>
  <p><strong>Bound right before AI writes.</strong></p>
  <p>
    让 Vibe Coding 快而不乱 —— 防止项目随 AI 快速扩展而失控的零依赖工程治理底座<br/>
    <sub>诚实状态蓝图 · Mini-TLC 有界模型秒验 · 四环设计脉络对账 · 自适应 SDD/TDD 工作包 · 宿主原生最小回归护栏</sub>
  </p>
  <p>
    <a href="https://github.com/huxihan/boundwright/actions/workflows/ci.yml"><img src="https://github.com/huxihan/boundwright/actions/workflows/ci.yml/badge.svg" alt="CI Status" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
    <img src="https://img.shields.io/badge/Python-%3E%3D3.10-3776AB?logo=python&logoColor=white" alt="Python >= 3.10" />
    <img src="https://img.shields.io/badge/Dependencies-0%20(100%25%20Stdlib)-10B981" alt="Zero Dependencies" />
    <img src="https://img.shields.io/badge/Agent_Native-Skills_%C2%B7_MCP_%C2%B7_Hooks_%C2%B7_OpenSpec-0EA5E9" alt="Agent Native" />
  </p>
  <p>
    <a href="#5-分钟极速上手">快速开始</a> ·
    <a href="#为什么需要-boundwright">直击核心痛点</a> ·
    <a href="#四大核心机制与工程哲学">核心机制</a> ·
    <a href="#典型工程场景全覆盖">应用场景</a> ·
    <a href="#宿主集成与-cli-速查">CLI 与生态</a> ·
    <a href="#系统架构与设计文档索引">架构文档</a>
  </p>
</div>

<details>
<summary>🌐 <strong>English Overview — Scale Fast with Vibe Coding, Without Losing Control</strong></summary>

<br/>

AI coding agents accelerate code generation by 10x, but without structural boundaries, **projects rapidly spiral out of human control as they scale**. Modules entangle across directories, documentation drifts from reality, unhandled edge cases silently slip into main, and weak-assertion tests create false confidence—trapping both fast-growing Vibe Coding projects and mature brownfield repositories in the **Cold-Start Paradox** (unsafe to let AI edit freely, yet too costly to pause for weeks of repo-wide refactoring).

**boundwright** (*"Bound right before AI writes"*) is a **100% Python standard-library (`dependencies = []`) engineering governance toolkit** that keeps fast-moving AI development deterministic, auditable, and bounded across Claude Code, Cursor, Codex, Antigravity, Windsurf, and Cline:

- **10-Minute Surgical Cold-Start (`bw quickstart --focus <dir>`)**: No repo-wide freeze. Scope into the single directory you need to evolve today; sibling modules are automatically sealed into **`L0` Default-Deny Black-Box Protected Zones** enforced by `PreToolUse` hooks and `git diff` gates.
- **Honest Statecharts & Bounded Model Checking (`Mini-TLC`)**: Compiles code facts and business intent into hierarchical Statecharts, checking `State × Event` completeness, deadlocks, and shortest invariant counterexamples in milliseconds. Mismatches are flagged as `DRIFT`; unknown outcomes are explicitly drawn as `GAP`—never hallucinated into happy paths.
- **4-Link Design Rationale Reconciliation (`/bw clarify`)**: Reconciles documentation claims (README/ADRs), source code, and structural inference across `Requirement → Approach → Design → Implementation` to surface stale docs, abandoned legacy remnants, and unanchored `ORPHAN_IMPL` code without mutating repo files during alignment.
- **Dual-View Workbench & 4-Track Adaptive Workpacks (`SDD + TDD` & OpenSpec Bridge)**: Single-file offline `inspector.html` + local HTTP/SSE daemon (`bw serve`) + IDE MCP App side-pane (**System Blueprint** & **Evolution Workboard**). Routes changes by complexity across 4 deterministic tracks—*Standard Dual-Gate (`feature`/`fix`)*, *Single-Gate Escaped Defect Fast-Lane (`fix --escaped`)*, *Zero-Approval Cohesive Fast-Lane (`tune`/`refactor`, auto-escalating if public entrypoints are touched)*, and *Post-Hoc Hotfix / Hardening (`harden`/`fix --post-hoc`)*—with native non-bypassable **OpenSpec** integration.
- **Anti-Slop, Anti-Fake-Green & `O(1)` Minimal Regression Routing (`bw route`)**: Polyglot AST/scope checks (Python, TS/JS, Go, Rust, Java/Kotlin, C#) block weak-assertion stubs (`assert True`, `is not None`), enforce Red-then-Green TDD receipts, run **Unslop** code hygiene checks, maintain dormant-until-triggered `regressionGuards`, and isolate **Adversarial Blind Audits** for high-risk cross-module changes.

```sh
pipx install git+https://github.com/huxihan/boundwright
bw bootstrap --workspace /path/to/your-repo --auto-host --serve
```

</details>

---

## 为什么需要 `boundwright`？

### 核心痛点：防止项目随着 AI 的快速扩展而失控

AI 编程让功能交付速度成倍提升，但**生成代码的速度越快，缺乏护栏的系统走向失控的速度也越快**。在持续高频的 Vibe Coding 迭代与多人协作中，许多项目很快就从“极速推进”滑向“不敢再改”：

- **模块边界坍塌，改一处崩一片**：Agent 每次只围绕单次对话目标找最短路径，极易穿透模块私有实现、跨目录顺手牵连修改；几轮功能堆叠后新旧逻辑高度纠缠，改动波及半径彻底失控。
- **认知迅速脱钩，真相无处核对**：代码规模膨胀远超团队阅读消化极限，仓库里的文档说明、历史残留代码与现行实现相互打架；未覆盖的异常分支（`GAP`）与违背原意的实现偏差（`DRIFT`）被静默掩盖，负责人难以看清全局。
- **验证流于表面，技术债滚雪球**：为让任务快速交差，测试往往沦为空壳或弱断言假绿灯，业务代码中不断堆积裸吞异常与冗余透传包装（AI Slop）；回归越来越慢，核心链路最终变成无人敢动的黑盒。

### 直击“存量冷启动悖论”

无论是**演进多年的成熟存量仓库**，还是**在 Vibe Coding 快速扩张中已经开始失控的项目**，引入工程治理时都会撞上同一个两难悖论：

- **若继续放任 AI 无边界裸改**：隐性耦合与线上回归事故随代码规模急剧放大，返工成本最终吞噬全部提效红利；
- **若先停下来补齐全仓文档、单测或强推重型规范**：动辄数周停工盘点与休克式重构，业务节奏根本等不起；而纯自然语言规范写完第二天就会与高频演进的代码脱节失效，一刀切的重审批更会让开发者因摩擦过高而直接绕开工具。

**`boundwright` 以渐进式确定性机制解开这一死结 —— 先筑诚实边界，再放手 AI 高速施工：**

> **`boundwright` 源自 *"bound right"*（把边界定准、把契约绑牢），浓缩三重核心思想：**
> - **Boundary（物理边界与黑盒封舱）**：外科式锁定当前拟演进目录，暂不触碰的外围模块自动封入 `L0` 默认拒绝（Default-Deny）黑盒禁区，`PreToolUse` 写前钩子物理阻断越界修改；
> - **Bounded Check（有界秒验与未知诚实）**：内置零依赖 Mini-TLC 有界模型检验器，毫秒级穷举 `State × Event` 完备性矩阵与最短不变量反例；偏差标 `DRIFT`、未知去向显式标 `GAP`，绝不脑补默认成功路径；
> - **Bound Contract（自适应契约与防退化棘轮）**：以极简双视图操作台承载人类把关，按改动复杂度分流四条 SDD + TDD 工作包轨道（原生防绕过桥接 OpenSpec），驱动宿主原生测试栈落地 `O(1)` 最小回归与单向棘轮（Ratchet）防退化。

| 维度 | 无护栏 Vibe Coding（裸改） | 传统全仓盘点 / 重型静态规范 | **`boundwright` 渐进式边界治理** |
| --- | --- | --- | --- |
| **首轮接入成本** | 0 分钟（随规模扩张迅速失控返工） | 数周停航盘点或休克式重构 | **10 分钟单模块破冰**（`--focus` 仅锁定 1 个目录） |
| **外围模块安全** | 极易跨目录牵连修改、引爆未知副作用 | 依赖人工逐行硬啃数千行 Diff | **自动封入 `L0` 黑盒禁区**，写前钩子当场拦截越界 |
| **全局认知与旧文档** | 易被过期文档误导，未知分支静默漏掉 | 静态长文写完即与真实代码脱节 | **文档/代码/推演三方对账** + Mini-TLC 显式标 `GAP`/`DRIFT` |
| **测试与代码质量** | 易混入弱断言假绿灯与冗余废话代码 | 缺乏机械校验手段，全凭自觉 | **AST 拦截弱断言桩 + 先红后绿回执 + Unslop 去噪体检** |
| **日常研发摩擦** | 无门禁裸奔 | 一刀切重流程，内部小优化也要层层填表 | **四轨道自适应定挡**（内聚调优免前置审批，越界自动升挡） |
| **回归验证耗时** | 不跑测试，或每次改动全量慢跑 | 手工挑选测试，易漏跨模块契约 | **按源文件与波及半径精确路由最小原生测试集**（`bw route`） |

---

## 5 分钟极速上手

底层引擎、实时操作台守护服务、stdio MCP Server、生命周期 Hooks 与 PEP 517 打包器 **100% 基于 Python >= 3.10 标准库（`dependencies = []`）**，无需 Node.js 运行时、无需外部数据库或云端账号。

### 方式一：AI 一句话零门槛自举（推荐）

在你的编码助手（**Claude Code / Cursor / Codex / Antigravity / Windsurf** 等）中打开任意存量或新建仓库，直接发送：

> 请在当前仓库安装并自举 boundwright（若未安装先执行 `pipx install git+https://github.com/huxihan/boundwright` 或使用 `uvx --from git+https://github.com/huxihan/boundwright`），运行 `bw bootstrap --workspace . --auto-host --serve`，对当前核心业务目录完成单模块极速破冰并拉起交互式操作台。

### 方式二：命令行三步实操

#### 1. 安装并一键自举宿主环境

```sh
# 全局安装（同时提供短命令 bw 与全称命令 boundwright；亦可用 uvx 免安装即跑）
pipx install git+https://github.com/huxihan/boundwright

# 一键环境体检、自动向宿主挂载原生 Skill / MCP / Hooks 并启动本机实时操作台
bw bootstrap --workspace /path/to/your-repo --auto-host --serve
```

#### 2. 零风险体验：3 分钟迷你存量靶场（`bw playground`）

不想先动真实业务代码？一键在空目录释放浓缩了“跨模块私有账本直写、状态守卫偏差（`DRIFT`）与外部网关超时盲区（`GAP`）”的迷你电商存量 Git 仓库（导览见 [PLAYGROUND.md](assets/bw/playground/PLAYGROUND.md)）：

```sh
bw playground --output /tmp/boundwright-playground
cd /tmp/boundwright-playground
python3 demo_cli.py   # 30 秒直观复现存量 DRIFT 与 GAP 架构病灶
bw status             # 诊断工作区生命周期阶段与唯一推荐下一步
```

#### 3. 真实仓库破冰：10 分钟锁定单模块（`bw quickstart`）

首次接入大型项目**无需全仓盘点**——只指定你今天准备修改的 **1 个业务子目录**，其余未展开兄弟目录自动归入外围保护范围并映射为 `L0` 黑盒禁区：

```sh
cd /path/to/your-repo
bw quickstart --focus src/orders
```

随后向 AI 助手发送 `/bw` 按紧凑预算完成取证并生成操作台（可随时通过 `bw serve` 在线协同，或通过 `bw open --browser` / `bw export-html` 打开**单文件零外部网络请求**的离线 `inspector.html`）。模块定标硬化后，日常每次迭代均按波及半径秒级回归：

```sh
bw route                                       # 按 git diff 波及半径计算最小必跑原生测试命令并拦截 L0 越界
bw record-run && bw verify --require-runtime   # 封存匹配当前源码摘要的实跑绿灯回执并完成范围/边界/棘轮验真
```

---

## 四大核心机制与工程哲学

```mermaid
flowchart LR
    A["1. 局部受控取证<br/>bw quickstart · SHA-256 回执"] --> B["2. 四环设计脉络与状态建模<br/>文档/代码/推演对账 · 代码三桶"]
    B --> C["3. Mini-TLC 有界模型秒验<br/>VERIFIED · PLAN · DRIFT · GAP"]
    C --> D["4. 双视图零自证操作台<br/>全景蓝图 · 演进看板"]
    D --> E["5. 四轨道 SDD/TDD 与原生硬化<br/>PreToolUse 门禁 · O(1) 最小回归"]
    E -. "漏测分流回写 / 纯重构证据重锚定" .-> C
```

### 1. 四环设计脉络闭环与三方对账（防止代码越堆越糊涂）

项目快速扩张后，最怕“没人记得当初为什么这么拆、文档和代码到底谁是真的”。`boundwright` 为项目与每个模块建立 **「需求 → 方案 → 设计 → 实现」** 四环设计脉络，并对**文档声称、代码事实、结构推演**执行三方对账：

- **诚实呈现推测与冲突**：缺失文档线索时基于代码结构生成 `推测脉络 · 待确认`；文档声明与现行实现相悖时强制标为 `文档与代码冲突 · 待确认`（不盲信任何一方），同时机械揪出未挂靠业务需求的**无主实现（`ORPHAN_IMPL`）**；
- **AI 主导极简对齐（`/bw clarify`）**：AI 按「证据 → 判断 → 选项」逐项摆出依据，负责人只需点选或一句话修正（强制记录 `ownerReply` 原话，未答项绝不擅自标为已确认）；
- **定性与动刀严格分离**：对齐会话只更新 `.boundwright/` 模型与蓝图（隔离过期文档、标记待清理残留代码），**全程不触碰任何业务源文件**；实际清理统一交由受控工作包执行。

### 2. 四态诚实状态机与 Mini-TLC 毫秒级有界检验（拒绝脑补隐性风险）

状态机中的每条迁移严格区分“客观代码事实”与“主观业务意图”，由内置零依赖 **Mini-TLC** 执行有界 BFS 搜索不可达态、非终态死锁与最短不变量反例，并强制绑定宿主原生测试语义：

| 诊断态 | 工程含义 | 宿主原生测试网强制映射语义 |
| --- | --- | --- |
| **`VERIFIED`** | 代码实现与已确认业务意图、守卫条件完全一致 | 绑定强正负断言原生单测（连同 `FORBIDDEN` 显式禁止跃迁一并锁死） |
| **`PLAN`** | 新项目蓝图或迭代规划中尚未落地的目标迁移 | 强制映射宿主原生 `todo` / `skip`，机械拦截空 `pass`、`assert True` 或 `is not None` 弱断言桩 |
| **`DRIFT`** | 存量实现违背已确认设计或缺失关键守卫 | 显式暴露偏差锚点，自动生成标准设计模式铺装路（Paved Road）改造处方 |
| **`GAP`** | 外部异常或分支去向未探明（如回调超时悬空） | 在蓝图中直指显式 `GAP` 缺口并标记 `todo` / `skip`，**绝不在图上脑补默认成功路径** |

### 3. 双视图零自证操作台与 `L0–L3` 渐进硬化手术刀

遵循**零自证原则**（界面只展示面向决策的人话，隐藏机器主键与工具自证过程），`boundwright` 操作台（同源支持 `bw serve` 本地实时服务、IDE 侧栏 MCP App 与零外链离线 `inspector.html`）收敛为两个核心视图：

- **全景蓝图（System Blueprint）**：默认首屏，「系统全景图 → 模块流转子图」逐层下钻，直观呈现模块**健康度**（正常 / 有偏差 / 待确认）与**固化度**（诚实区分**纯核单测已锁定** vs **跨模块契约或 I/O 壳层待实跑**），配合图文导读、四层简报与影响波及高亮，一键将架构风险或新需求转化为工作包。
- **演进看板（Evolution Workboard）**：按轨道动态呈现工作包进度、可视化配置 **OpenSpec / 内置自由模式** 适配器，并同屏汇总红绿测试回执、性能指标趋势、代码净度与高危盲审结论。

底层通过 **`L0–L3` 渐进硬化挡位**让治理投入与业务优先级精确匹配：
- **`L0` 外围黑盒封禁（Black-Box Zone）**：暂不触碰的邻接模块，**零重构成本**直接封入 Default-Deny 禁写保护区；
- **`L1` 零重构旁路生芽（Sprout）**：高耦合历史大文件禁止继续内联堆分支，新增逻辑抽入纯函数旁路单元独立单测，并开启双粒度单向棘轮防恶化；
- **`L2` 微创纯核抽离（Pure Core）**：主力迭代模块剥离核心状态决策与外部 I/O，锁死专属写白名单、跨语言静态导入边界与状态矩阵单测；
- **`L3` 跨模块契约锁死（Full Lockdown）**：核心链路配齐模块单测（Tier 1）、跨模块公开边界契约测试（Tier 2）与关键协调协议冒烟（Tier 3）。

### 4. 自适应四轨道工作包、OpenSpec 防绕过桥接与施工防劣化闭环

为避免“不管改大改小都走繁琐审批”，`boundwright` 采用 **「模型提名 + 脚本确定性定挡 + `PreToolUse` 钩子事中动态升挡」** 四轨道机制，并原生双向桥接 **OpenSpec**（自动扫描纳管 `openspec/changes/*`、非破坏性同步 `openspec/config.yaml` 协作规则、物理阻断未确认规格门禁直接改源码的行为）：

| 演进轨道 | 适用变更类型 | 门禁与验证策略 |
| --- | --- | --- |
| **A. 标准契约双门禁轨** | 新功能 `feature` · 常规修复 `fix` | `影响评估 → 规格设计 → 先红后绿施工 → 固化验收`，强制真实业务入口前置红灯复现（拦截裸 `assert False` 伪红灯） |
| **B. 漏测止血单门禁轨** | 联调/线上真实漏测 `fix --escaped` | 评估与规格合并为一页「漏测复盘卡」，**人工确认 1 次即直达施工**；结项时宏观遗漏回写蓝图、微观踩坑入账 `regressionGuards` |
| **C. 内聚演进零审批轨** | 性能调优 `tune` · 内聚重构 `refactor` | 单模块私有实现（Radius 1）**免前置审批直达施工**（`tune` 记录 `--metric` 基线对比）；一旦触碰 `publicEntryPaths` 公开入口，**`PreToolUse` 当场拦截并自动升挡至 `spec` 补签规格** |
| **D. 防线固化与追认轨** | 模块硬化 `harden` · 紧急热修 `fix --post-hoc` | 存量补测或**线上紧急救火先行提交后的事后补录**（`bw guard add --post-hoc`），免除凑假红灯，凭强断言与实跑绿灯入账 |

同时内置四道防线抑制 AI 持续迭代带来的代码腐化：
- **事前零打扰、踩线才唤醒的 `regressionGuards`**：局部边界踩坑绑定 `watchedPaths` 入账，新需求评估不预加载历史防线列表（保持 `O(1)` 认知与上下文开销），仅在改坏受保护源文件触发红灯时自动带出当年踩坑原因，支持合并（`merge`）、重锚（`reanchor`）与退役（`retire`）；
- **施工收尾 Unslop 代码净度体检**：自动检测新增裸吞异常、单次透传冗余包装函数、深层嵌套激增与代码膨胀比，拒绝 AI 防御性废话代码；
- **钩子撞墙自愈微处方**：门禁拦截时随拒绝回执附带 5–8 行精准可执行微处方，平时零 Token 占用、越界即刻纠偏；
- **高危变更独立对抗盲审（Adversarial Blind Audit）**：跨模块（Radius 2）或 `L3` 高危工作包导出无主会话上下文污染的增量盲审包（`bw workpack audit --export`），交由独立只读子代理挑刺边界场景。

---

## 典型工程场景全覆盖

| 工程痛点与场景 | `boundwright` 解决路径 | 推荐入口命令 / 提示词 |
| --- | --- | --- |
| **Vibe Coding 快速扩张后开始失控**<br/>功能越堆越快，但架构粘连、频繁改坏旧逻辑、测试流于形式 | 建立模块写白名单、状态完备性矩阵、先红后绿 TDD 回执与 Unslop 去噪门禁（亦适用于治理“许愿式编程”后期失控） | `bw bootstrap --workspace . --auto-host --serve` |
| **大型存量 / 遗留仓库局部破冰**<br/>历史代码庞杂缺少单测，不敢放手让 AI 动，又无法停工重构 | 10 分钟只锁定 1 个目标目录破冰，兄弟目录自动封入 `L0` 黑盒保护区，复杂老文件以 `L1` Sprout 旁路演进 | `bw quickstart --focus <目标子目录>` |
| **接手文档过期、新旧代码混杂的项目**<br/>README 与代码现状冲突，分不清哪些逻辑在用、哪些是废弃残留 | 四环设计脉络三方对账 + `ORPHAN_IMPL` 无主实现聚类推断，定性与动刀严格分离 | 在 AI 助手中发送 `/bw clarify` |
| **新项目（Greenfield）从 0 到 1 稳健起步**<br/>希望从首版起就锁住架构边界，避免随迭代滑向泥球架构 | 全量状态迁移以 `PLAN` 起草，经 Mini-TLC 秒验无死锁与不变量冲突后直接生成原生测试骨架与边界门禁 | `bw bootstrap --workspace . --auto-host` 后发送 `/bw` |
| **OpenSpec / SDD 团队落地防绕过门禁**<br/>写了规格提案但 Agent 仍跳过确认直接改代码，或跨模块越界写入 | 自动发现纳管 `openspec/changes/*`，未确认门禁或越界写源码被 `PreToolUse` 钩子当场拦截 | `bw workpack config --adapter openspec --sync-openspec --sync-guidance` |
| **线上漏测止血与紧急热修防复发**<br/>线上缺陷刚修完，不想重走繁琐前置流程，但需要沉淀持久防线 | 联调漏测走单次确认快车道；已提交紧急热修直接 `--post-hoc` 补录源文件级回归防线 | `bw workpack new --kind fix --escaped ...` 或 `bw guard add --post-hoc ...` |
| **跨语言多包仓库边界防腐**<br/>防止共享基础设施层反向引用业务层，或绕过公开入口直连私有实现 | 100% 标准库跨语言依赖边界与单函数测试体解析（Python / TS / JS / Go / Rust / Java / Kotlin / C#） | `bw verify --workspace . --require-runtime` |
| **企业内网、离线沙箱与高隐私合规环境**<br/>断网隔离、禁装未经审计的第三方包、严禁业务源码外发 | `dependencies = []` 纯 Python 标准库离线 `.whl` 部署 + 零外链离线 `inspector.html` + 零静默遥测 | `bw export-html --workspace .` |

---

## 宿主集成与 CLI 速查

### 原生编码 Agent 生态集成

仓库根目录内置完整宿主插件与技能清单（[plugin.json](plugin.json) · [mcp_config.json](mcp_config.json) · [hooks.json](hooks.json) · [skills/bw/SKILL.md](skills/bw/SKILL.md)）：

- **阶段感知渐进披露总控（`/bw`）**：顶层技能 [SKILL.md](assets/bw/SKILL.md) 强制先执行 `bw status --json` 判定工作区阶段，再按需单步加载 **1 份**底层子模块规程，避免一次性挤占上下文窗口；
- **纯标准库 MCP Server 与侧栏面板（`bw mcp-serve`）**：提供 stdio JSON-RPC MCP 工具集与 `aux_pane` 侧边栏蓝图应用，支持在 IDE 内审阅蓝图、配置 SDD、立项与确认工作包；
- **双层 Default-Deny 生命周期钩子（`bw hook`）**：对未纳管普通仓库 100% 零干扰放行；对已纳管工作区无条件阻断 `L0` 黑盒禁区写入、拦截绕过工作包/OpenSpec 门禁的源码改动，并强制校验激活模块写白名单；
- **Git 分支槽自动隔离**：`.boundwright/branches/<slot>/` 按分支隔离理解模型、蓝图与硬化指针，切换分支自动热切快照或触发分叉保护冻结，防止跨分支状态串线。

### 统一 `bw`（`boundwright`）CLI 命令速查

| 类别 | 命令 | 核心作用 |
| --- | --- | --- |
| **自举与体检** | `bw bootstrap [--workspace .] [--auto-host] [--serve]` | 一键环境体检、登记工作区、选定工作包适配器、向宿主非破坏性签名挂载插件/技能并可选拉起服务 |
| **自举与体检** | `bw doctor` / `bw status [--json]` | 检查 Python、沙箱 Git、模板与适配器健康度；精确判定工作区阶段、源码漂移与唯一推荐下一步 |
| **破冰与靶场** | `bw playground --output <dir>` / `bw quickstart --focus <dir>` | 在空目录初始化迷你存量靶场（严格拒绝非空目录）；锁定单业务目录破冰并隔离外围为 `L0` 黑盒 |
| **操作台与导出** | `bw serve [--daemon\|--stop\|--sync-branch]` | 启动或幂等复用本机 `127.0.0.1` 零依赖 HTTP+SSE 实时操作台服务，支持多工作区切换与分支同步 |
| **操作台与导出** | `bw open [--browser]` / `bw export-html` / `bw diff` | 打开离线 `inspector.html`；导出内嵌工作包与固化度摘要的单文件离线 HTML；生成跨快照 `blueprint_diff` |
| **设计脉络对齐** | `bw rationale list [--pending]` / `bw rationale resolve --file <json>` | 查询项目与模块四环设计脉络待确认项，回写带负责人原话的对齐决策并重算蓝图 |
| **工作包演进** | `bw workpack new\|list\|show\|config\|context\|confirm\|audit\|complete\|archive` | 全生命周期管理四轨道 SDD+TDD 工作包、切换 `openspec`/`builtin` 适配器与登记高危变更独立盲审 |
| **防线与意图** | `bw guard add\|list\|merge\|reanchor\|retire` / `bw apply <ACT-id>` | 管理源文件级 `regressionGuards`（含 `--post-hoc` 热修补录）；校验分支基准受控执行结构化意图单 |
| **硬化与门禁** | `bw plan` / `bw route` / `bw record-run` / `bw verify` | 生成宿主原生硬化清单、计算波及半径最小回归命令、封存红绿测试与指标回执、执行全维度门禁验真 |
| **棘轮与盲审** | `bw tighten` / `bw audit-packet` | 修复历史技术债后单向收紧双粒度存量棘轮基线；导出脱敏独立盲审证据包 |
| **挂载与隐私** | `bw install` / `bw uninstall` / `bw feedback status\|terms\|grant\|revoke\|report` | 签名安全挂载或零残留卸载技能/插件包；管理默认关闭的本地匿名拓扑诊断反馈 |

---

## 系统架构与设计文档索引

全链路采用**原子快照提交协议**（`CURRENT.json` + SHA-256 摘要校验），前后端语义契约统一收敛于单轨 `1.0` 标准。**本仓库自身已围绕全部 8 个受控模块与 7 台核心状态机完成端到端自举硬化（Self-Bootstrap）、源码树无预设防漏管盲扫对账与 100% Python 标准库 CI 门禁核验**：

- **总体架构设计**：[系统总体架构、北极星定位与单轨交接协议](docs/design/architecture.md) · [可复用工程模式与技术选型备忘](docs/design/reuse-notes.md)

| 层级与模块 | 核心职责 | 设计与契约文档入口 |
| --- | --- | --- |
| **0. 分发、操作台协同与工作包编排**<br/>`onboarding-and-distribution` | 树内零依赖 PEP 517 构建、统一 `bw` CLI、HTTP+SSE 操作台服务、四轨道工作包与 OpenSpec 桥接、MCP App + 双层 Default-Deny Hooks、`quickstart` 与 `playground` | [设计文档](docs/design/onboarding-and-distribution.md) · [顶层规程](assets/bw/SKILL.md) · [pyproject.toml](pyproject.toml) · [构建后端](_bw_build_backend.py) |
| **1. 受控仓库调查**<br/>`repository-investigation` | 受控路径与跨进程预算累计只读取证、SHA-256 读取回执、设计意图与文档时效线索采集、四维宿主技术画像提取 | [设计文档](docs/design/repository-investigation.md) · [调查规程](assets/repository-investigation/SKILL.md) · [调查契约](assets/repository-investigation/contracts/investigation.md) · [最小示例](assets/repository-investigation/contracts/examples/minimal.json) |
| **2. 系统理解与脉络校对**<br/>`system-understanding` | 构造「需求—方案—设计—实现」闭环、甄别过期文档与旧方案残留、聚类无主实现并沉淀支持无聊天接续的版本化工作记录 | [设计文档](docs/design/system-understanding.md) · [校对规程](assets/system-understanding/SKILL.md) · [工作记录契约](assets/system-understanding/contracts/understanding-work.md) · [局部冻结示例](assets/system-understanding/contracts/examples/partial-freeze.json) |
| **3. 标准化理解模型**<br/>`understanding-model` | 维护一等公民分层状态机（复合嵌套、正交分区、`forbidden` 跃迁与不变量）、代码归属三桶、四类病灶及纯重构免打扰证据重锚定（`reanchor_evidence`） | [设计文档](docs/design/understanding-model.md) · [建模规程](assets/understanding-model/SKILL.md) · [模型契约](assets/understanding-model/contracts/understanding-model.md) · [任务契约](assets/understanding-model/contracts/module-tasks.md) · [快照示例](assets/understanding-model/contracts/examples/snapshot-protocol.json) · [社区示例](assets/understanding-model/contracts/examples/community.json) |
| **4. Statechart 蓝图与双视图操作台**<br/>`document-expression` · `ui-inspector` | 生成 `statechart-ir.json`、执行 Mini-TLC 有界检验、投影四环设计脉络与无主实现，渲染 Git 文本轨（`.md/.mmd/.svg`）与离线/在线/MCP 同源操作台 `inspector.html` | [设计文档](docs/design/document-expression.md) · [表达规程](assets/document-expression/SKILL.md) · [蓝图契约](assets/document-expression/contracts/document-expression.md) · [配置示例](assets/document-expression/contracts/examples/blueprint-config.json) · [前端构建配置](ui/inspector/vite.config.ts) |
| **5. 仓库硬化、防伪对账与最小回归**<br/>`repo-hardening` | 对齐宿主原生测试栈，执行 Default-Deny 范围守卫、跨语言静态边界复核、弱断言桩拦截、`regressionGuards`、Unslop 净度体检、双粒度棘轮与 `O(1)` 最小回归路由 | [设计文档](docs/design/repo-hardening.md) · [硬化规程](assets/repo-hardening/SKILL.md) · [硬化契约](assets/repo-hardening/contracts/hardening.md) · [清单示例](assets/repo-hardening/contracts/examples/minimal-manifest.json) · [自举脚本](assets/repo-hardening/scripts/build_self_bootstrap.py) |
| **6. 开源脱敏诊断反馈**<br/>`issue-feedback` | 默认关闭条款授权、工具内部异常分流、本地白名单重映射 + 二次反向词元硬熔断、`gh` 指纹查重提单/离线 `outbox` 与众包回归入库 | [设计文档](docs/design/issue-feedback.md) · [反馈规程](assets/issue-feedback/SKILL.md) · [反馈契约](assets/issue-feedback/contracts/feedback.md) · [同意条款](assets/issue-feedback/contracts/terms.md) · [匿名拓扑示例](assets/issue-feedback/contracts/examples/minimal-repro.json) |

---

## 隐私与安全承诺（零静默遥测）

`boundwright` **不包含任何中心化遥测后端、统计像素或后台埋点**。可选的工具诊断反馈组件严守三重确定性防线：

1. **默认严格关闭（Opt-in）**：初始状态恒为 `off`（企业 CI 可设环境变量 `BW_FEEDBACK_FORCE_OFF=1` 全局硬锁关闭）；仅在显式审阅条款授权后才可启用，随时可通过 `bw feedback revoke` 一键撤回。
2. **纯本地白名单匿名化 + 二次反向硬熔断**：仅针对 `boundwright` 自身内部故障触发（业务仓 `GAP`、`DRIFT` 或门禁拦截一律不触发）；物理丢弃原始异常文本与文件路径，将状态机单向重映射为 `M1/S1/E1/G1/I1` 匿名拓扑，并执行二次反向词元扫描——残留 **1 处**业务私有词元立即熔断阻断外发。
3. **公开可审计通道**：仅复用本机公开可审计的 `gh` CLI 提单（离线环境自动落盘至本地 `.boundwright/feedback/outbox/` 供人工审阅）。

---

## 贡献者验证与本地自检

克隆本仓库后，无需安装任何第三方 Python 依赖即可一键运行全量确定性回归（涵盖全部 9 组测试套件、离线 `.whl` 打包安装冒烟、示例契约构建、本仓自举门禁核验及全仓 Markdown 链接检查）：

```sh
python3 tests/run_all.py --contracts --links
```

<details>
<summary><strong>展开查看各子模块独立契约校验与本仓自举调试命令</strong></summary>

```sh
# 模块 1：受控仓库调查契约与单测
python3 assets/repository-investigation/scripts/validate_investigation.py assets/repository-investigation/contracts/examples/minimal.json
python3 -m unittest discover -s tests/repository-investigation

# 模块 2：系统理解工作记录契约与单测
python3 assets/system-understanding/scripts/validate_understanding.py assets/system-understanding/contracts/examples/partial-freeze.json
python3 -m unittest discover -s tests/system-understanding

# 模块 3 & 4：标准状态机模型校验、双轨蓝图构建与离线操作台核验
python3 assets/understanding-model/scripts/validate_model.py assets/understanding-model/contracts/examples/community.json --tasks assets/understanding-model/contracts/examples/community-tasks.json
python3 tests/understanding-model/build_examples.py
python3 tests/document-expression/build_demo.py --output /tmp/boundwright-blueprint-demo
python3 assets/document-expression/scripts/expression_check.py validate /tmp/boundwright-blueprint-demo/community/blueprint/snapshots/snapshot-00000001

# 模块 5：重建本仓库自身 .boundwright/ 自举蓝图与硬化快照并验证最小回归路由
python3 assets/repo-hardening/scripts/build_self_bootstrap.py
python3 -m boundwright verify --workspace . --require-runtime
python3 -m boundwright route --workspace . --changed assets/repo-hardening/scripts/coverage_ledger.py
python3 -m boundwright route --workspace . --changed boundwright/workpacks.py
```

</details>

---

## License

Released under the [MIT License](LICENSE).
