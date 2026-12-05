---
name: repo-hardening
description: 结合第一模块技术画像与第四模块获批 Statechart 蓝图，指挥并机械核验编码代理围绕目标仓库原生技术栈建立模块边界门禁、分层最小回归测试网、双粒度存量豁免棘轮与最小回归命令路由。Use when hardening a target repository around its native tech stack: module boundary gates, layered minimal regression test nets, dual-granularity ratchet baselines, and minimal regression command routing.
---

> 中文 | [English](SKILL.en.md)
>
> **语言 / Language**：显式语言要求优先；否则跟随用户当前消息语言。For English, read and follow [SKILL.en.md](SKILL.en.md) instead of the Chinese body below. Load only one language version; if an English version is unavailable, fall back to this Chinese file.

# 第五模块：仓库硬化总控、覆盖对账与最小回归路由（`repo-hardening`）

本模块不是替代用户项目测试框架的外挂运行时，而是**「硬化总控规程 + 契约覆盖对账账本 + 最小回归路由器 + 零依赖监理检查器」**。所有落入目标仓库的纯逻辑接缝、单测、契约测试、定向 E2E 与静态边界配置 **100% 采用目标项目自身的语言与测试技术栈**；本模块 Python 3 标准库脚本负责对齐技术栈、拦截越界修改、对账覆盖完整性并核验宿主运行器的真实绿灯回执。

契约定义见 [hardening.md](contracts/hardening.md)，最小清单示例见 [minimal-manifest.json](contracts/examples/minimal-manifest.json)，架构设计见 [repo-hardening.md](../../docs/design/repo-hardening.md)。

## 前置准入纪律（严禁跳过）

1. **双源齐备**：必须同时获取模块 1 调查包中的 `technicalProfile`（语言、包管理器、原生测试框架、Linter）与模块 4 经负责人拍板的单轨 `statechart-ir.json`。
2. **审批与源码哈希核验**：
   - 处于 `draft`（未拍板）或 `needs-review`（模型改动导致 `approvedDigest` 失配）的模块严禁下发强制硬化改造，必须先退回模块 4 由负责人复核；
   - 处于 `L0`（`deferred`）的模块仅登记为外围黑盒保护禁区（`black-box-protected-zone`），严禁触碰其目录；
   - 写码前通过 `hardening_cli.py plan` 核验受控业务源码 SHA-256 与模块 1 调查回执一致；若源码已漂移，先补查或执行模块 3 `reanchor_evidence`。
3. **保护用户手写资产**：已存在的原生单测或 E2E 文件一律通过非侵入纳管（`adopted-existing`）登记入账本，严禁静默覆盖。

## 标准施工与验真六步工作流

### 1. 生成初始硬化计划与状态矩阵向量（`plan`）

```sh
python3 assets/repo-hardening/scripts/hardening_cli.py plan \
  --ir <path/to/statechart-ir.json> \
  --investigation <path/to/bundle.json> \
  --workspace <target-repo-root>
```

生成的 `.boundwright/hardening/` 原子快照包含：绑定宿主测试运行器模板的 `hardening-manifest.json`、双粒度棘轮基线 `ratchet-baseline.json` 以及各状态机的 `matrix-vectors/<machine-id>.json`。

### 2. 配置目标仓原生模块边界 + 抽离零依赖纯核/Sprout

- **原生规则优先**：在目标仓优先落地生态原生边界约束（例如 TS/JS 配置 ESLint `no-restricted-imports` 与 `tsconfig.json` `paths`、Go 使用 `internal/`、Java 配置 ArchUnit、Python 收敛显式公开导出模块），并将原生检查命令写入模块 `staticCheckCommands`。
- **按治理挡位受控下刀**：
  - `L1`（零存量重构）：冻结存量棘轮，严禁向 `entangledPaths` 纠缠文件内联新增控制流分支；增量逻辑写入匹配 `allowedNewFileGlobs` 的零依赖 `Sprout` 纯单元，原调用点仅单行接入；
  - `L2`（微创抽核）：保留外层框架/事务外壳不动，按 `seamExtraction` 模式抽出零 IO 状态转换或规则决策纯函数；
  - `L3`（完全体）：状态核与外壳分包隔离，所有入口（含历史兼容入口）统一调用纯核。
- **纯核铁律**：纯状态核与 `Sprout` 单元严禁引入 `forbiddenImports` 中列出的数据库、网络、重框架及动态导入原语（`__import__`、`importlib`、`eval`、动态 `require`）。

### 3. 围绕宿主原生框架落地三层最小有效测试网并登记账本

严格依据 `matrix-vectors/<machine-id>.json` 与 `coverageLedger` 使用目标仓自己的测试运行器（如 `jest` / `vitest` / `pytest` / `unittest` / `go test` / `playwright`）建立三层测试：

1. **Tier 1 — 模块内状态与守卫单测**：
   - `VERIFIED` → 真实正例状态迁移断言；
   - `FORBIDDEN` → 真实拒绝/异常负例断言；
   - `DRIFT` → 显式偏差回归锚点断言（修复历史漂移后升级为正例断言并收紧棘轮）；
   - `PLAN` / `GAP` → **必须使用宿主测试框架原生的 `todo` / `skip` 标记**（如 `it.todo`、`test.skip`、`@unittest.skip`），严禁写成空 `pass`、`assert True` 或仅非空弱断言桩（如 `assert x is not None`、`toBeDefined()`）假通过；
   - 多个必测状态迁移若共用同一参数化或复合测试函数，必须为每个靶点显式声明互不相同且真实存在于函数体内的 `subcaseToken`。
2. **代码级回归防线（`regressionGuards`）**：针对不改变宏观状态流转的局部数据边界或 I/O 壳层真实漏测，使用 `bw guard add`（或热修后 `bw guard add --post-hoc`）绑定受保护源文件路径 `watchedPaths`、触发场景、防护原因与原生测试，支持后续 `bw guard merge` 合并提炼、`bw guard reanchor` 路径重锚与 `bw guard retire` 退役，绝不向全景状态图塞入微观实现节点。
3. **Tier 2 — 跨模块边界契约测试**：针对 `contractTargets` 中 `required=true` 的交接边界（尤其是邻接方为 `L0` 暂缓黑盒老模块时），锁死公开入口的输入输出 DTO/事件/只读契约。
4. **Tier 3 — 高风险协调链路定向集成 / E2E 冒烟测试**：仅针对跨模块 `coordination-protocol` 状态机补充 1–2 条核心流转定向冒烟测试，严禁盲目堆砌全量慢速 UI E2E。

### 4. 计算最小回归命令并采集宿主实跑回执（`route` & `record-run`）

每次硬化施工或后续增量需求修改后，先计算与变更半径精确匹配的最小回归集，再实跑采集回执：

```sh
# 预览当前变更集对应的最小回归命令（Radius 0 越界拦截 / Radius 1 模块内仅跑 Tier 1 与命中 watchedPaths 的防线 / Radius 2 跨界自动升级）
python3 assets/repo-hardening/scripts/hardening_cli.py route --workspace <target-repo-root>

# 实跑路由出的宿主原生命令并将退出码与源码树摘要封存入 run-receipts.json（首次全量对账可加 --all-tiers；性能调优工作包可附加 --workpack <name> --metric <指标>=<值>）
python3 assets/repo-hardening/scripts/hardening_cli.py record-run --workspace <target-repo-root>
```

当某条防线测试实跑失败时，回执自动附带 `triggeredGuards` 唤醒当年记录的触发场景与防护原因。验真报告显式拆分模块级 `coreVerified`（纯核与防线单测）与 `shellStatus`（跨模块契约/冒烟实跑状态：`verified / not-required / unverified / blocked-by-env / stale`）；若目标环境缺少外部中间件导致 Tier 2/Tier 3 暂时无法实跑，必须如实保留 `partial-blocked-by-env` / `static-verified` 与 `shellStatus != "verified"` 状态并向用户报告阻塞原因，**绝不将仅纯核通过伪造为完整测试固化**。

### 5. 静态对账核验与单向收紧棘轮（`verify` & `tighten`）

```sh
python3 assets/repo-hardening/scripts/hardening_cli.py verify --workspace <target-repo-root> --require-runtime
python3 assets/repo-hardening/scripts/hardening_cli.py tighten --workspace <target-repo-root>
```

当修复历史 `DRIFT` 或消除存量违规特征使计数低于基线时，运行 `tighten` 将基线单向收紧，防止债务回潮。同时在工作包收尾阶段通过纯标准库代码净度体检（`inspect_code_hygiene`）核查本次变更的净增删行数比、裸吞异常分支（`bareExceptCount == 0`）、单次原样透传冗余包装函数与控制流嵌套激增，执行减法去噪（Unslop）。

### 6. 导出验真证据包并移交无上下文独立 AI 盲审（`audit-packet` 与 `bw workpack audit`）

```sh
python3 assets/repo-hardening/scripts/hardening_cli.py audit-packet \
  --workspace <target-repo-root> \
  --old-ir <baseline-ir.json> \
  --new-ir <updated-ir.json> \
  --output <audit-packet-dir>
```

仅当全仓硬化 `audit-packet` 返回 `status="ready-for-blind-audit"`（或日常跨模块/`L3` 高危工作包通过 `bw workpack audit <name> --export --workspace .` 导出增量盲审包）后，启动**无主会话聊天历史的独立只读审阅子代理（`research`）**直接审阅盲审证据包及新增原生测试与纯核源码，挑刺空输入、并发重入、永真空断言或契约退步，并通过 `bw workpack audit <name> --verdict passed|blocked --scenario "..."` 登记回执后方可结项。
