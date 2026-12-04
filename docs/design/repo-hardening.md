# 第五模块：仓库硬化总控、覆盖对账与最小回归路由（`repo-hardening`）

状态：已完成实现并接入本仓库自举闭环。规程入口见 [SKILL.md](../../assets/repo-hardening/SKILL.md)，数据契约见 [hardening.md](../../assets/repo-hardening/contracts/hardening.md)，最小示例见 [minimal-manifest.json](../../assets/repo-hardening/contracts/examples/minimal-manifest.json)。

## 定位与核心分工

在模块 1–4 完成技术画像取证、负责人业务校对、单轨状态机建模、Mini-TLC 秒验与 `L0–L3` 治理定挡之后，模块 5 解决最后一步工程闭环：**如何指挥并机械核验编码 Agent 围绕用户项目真实技术栈落地物理边界与分层最小回归测试网，使后续每次需求改动只需运行最小必要回归测试集即可控风险交付**。

三方职责严格解耦：

1. **目标仓库自身的原生测试与边界工具**（如 Jest/Vitest/Playwright、`unittest`/`pytest`、`go test`、ESLint、`tsconfig` 等）：长在用户仓库里的真正硬化资产，直接融入用户日常 IDE 与 CI。
2. **编码 Agent（施工者）**：遵循 [SKILL.md](../../assets/repo-hardening/SKILL.md)，按模块治理挡位在受控白名单内抽离零依赖纯核/Sprout、配置原生边界约束并编写三层原生测试。
3. **模块 5 确定性脚本（总控、对账与监理）**：100% Python 3 标准库实现，消费模块 1 `technicalProfile` 与模块 4 `statechart-ir.json`，提供写前源码哈希锚定、Default-Deny 范围守卫、跨语言静态边界复核、三层测试双向对账、双粒度存量棘轮、最小回归命令路由与实跑回执封存。

## 核心架构机制

### 1. 双源输入对齐宿主技术栈与写前安全保护（`hardening_store.py`）

- **技术画像驱动 `hostStack`**：从模块 1 `technicalProfile` 与受控材料提取目标仓语言、包管理器、单测运行器、契约/集成测试工具、E2E 框架与静态检查器命令模板，拒绝引入异构外挂测试运行时。
- **治理审批强校验**：重算模块 `module_binding` 并核对 `approvedDigest`；拒绝 `draft` 未拍板模块与 `needs-review` 摘要过期模块；`L0`（`deferred`）模块仅登记为外围黑盒保护区。
- **写前源码 SHA-256 锚定与手写资产保护**：核验受控业务源码未偏离上游调查回执摘要；自动识别既有手写测试文件并支持 `adopted-existing` 非侵入纳管，严禁静默覆盖用户既有文件。
- **原子快照存储**：在 `.boundwright/hardening/` 下沿用 `CURRENT.json + snapshots/snapshot-NNNNNNNN/commit.json` 原子提交协议。

### 2. 默认拒绝范围守卫、跨语言边界复核与双粒度棘轮（`hardening_gates.py`）

- **Default-Deny 改动范围守卫（`check_diff_scope`）**：以激活模块的 `ownedPaths` 与 `allowedNewFileGlobs` 为唯一合法白名单（兼容 `GIT_CONFIG_GLOBAL=/dev/null` 沙箱 `git diff`）。即使 `L0` 黑盒邻接模块尚未展开源码调查（路径列表为空），任何越界触碰邻接目录的行为也会被立即拦截。
- **跨语言工程配置感知边界与纯核禁令复核（`check_static_boundaries` & `build_polyglot_workspace_index`）**：100% Python 标准库结合 Python `ast`、支持 `tsconfig.json` 路径别名与剥离注释的 TS/JS 扫描器、`go.mod` / `go.work` 模块前缀映射、`Cargo.toml`（含 Workspace `members` 与 `use a::{b, c}` 分组树展开）及 Java/Kotlin `package` 与 C# `namespace` 声明索引，机械拦截：
  1. `sharedInfra` 共享底座反向引用业务模块；
  2. 跨模块绕过 `publicEntryPaths` 直引邻接模块私有实现；
  3. 纯状态核与 `Sprout` 旁路单元引入数据库、网络、重框架或动态导入原语；
  4. `L1` 挡位向 `entangledPaths` 纠缠文件内联新增控制流分支。
- **派生资产新鲜度门禁（`check_freshness_gates`）**：校验上游源码树聚合 SHA-256 与预编译产物摘要同步（如本仓 `ui/inspector/src/` 与离线模板 `inspector-template.html`）。
- **双粒度存量豁免棘轮（`check_ratchet` / `tighten_ratchet`）**：分离“模型级漂移/病灶条目计数（`modelMetrics`，避免被多文件粗粒度 `codeUnit` 放大）”与“文件级静态特征计数（`fileMetrics`）”，执行严格 `no-increase` 并支持修复后单向收紧防回潮。

### 3. 三层原生测试网、代码级回归防线与双向覆盖对账（`coverage_ledger.py`）

1. **Tier 1（模块内状态与守卫单测）**：按单函数花括号体/AST 作用域解析 Python、JS/TS、Go、Java/Kotlin 与 Rust 测试体，核对状态机每条迁移是否绑定真实原生单测且符合四态语义——`VERIFIED`/`FORBIDDEN` 对应强正负断言、`DRIFT` 对应显式偏差锚点、`PLAN`/`GAP` 强制使用宿主原生 `todo`/`skip`（机械拦截空 `pass`、`assert True`、仅判非空/已定义的弱断言桩 `weak-assertion-stub` 以及未声明差异化 `subcaseToken` 的多靶点静默混绑 `undeclared-shared-test-case`）。
2. **代码级回归防线（`regressionGuards`）**：沉淀局部数据边界与 I/O 壳层真实漏测，绑定受保护源文件路径 `watchedPaths`、触发场景与防护原因；支持未硬化仓库 `.boundwright/workpacks/guards.json` 暂存与 `plan` 自动吸收，以及 `guard list|add|merge|reanchor|retire` 新陈代谢闭环。
3. **Tier 2（跨模块边界契约测试）**：核对跨模块公开交接（尤其邻接对端为 `L0` 暂缓老模块时）是否建立契约测试锁死输入输出语义。
4. **Tier 3（高风险协调链路定向冒烟测试）**：仅针对跨模块 `coordination-protocol` 状态机且宿主具备集成/E2E 运行器时核对最小关键链路冒烟绑定。

### 4. 最小回归命令路由器、防线红灯唤醒与纯核/壳层分层验真（`regression_router.py` & `hardening_cli.py`）

`hardening_cli.py` 提供完整生命周期子命令（可通过 `python3 assets/repo-hardening/scripts/hardening_cli.py --help` 查看）：

```sh
python3 assets/repo-hardening/scripts/hardening_cli.py plan --ir <ir.json> --investigation <bundle.json> --workspace .
python3 assets/repo-hardening/scripts/hardening_cli.py route --workspace .
python3 assets/repo-hardening/scripts/hardening_cli.py record-run --workspace .
python3 assets/repo-hardening/scripts/hardening_cli.py guard list --workspace .
python3 assets/repo-hardening/scripts/hardening_cli.py verify --workspace . --require-runtime
python3 assets/repo-hardening/scripts/hardening_cli.py tighten --workspace .
python3 assets/repo-hardening/scripts/hardening_cli.py audit-packet --workspace . --output <audit-dir>
```

路由器按变更波及半径实现分级提速：模块内部纯实现修改（Radius 1）只跑本模块毫秒/秒级基线单测、静态检查与 `watchedPaths` 精确命中的代码级回归防线，跳过无关源文件的防线；触及 `publicEntryPaths`、跨模块交接、共享对象或跨模块派生模板时（Radius 2），自动升级加跑关联 Tier 2 契约测试与 Tier 3 定向冒烟测试。防线实跑失败时，回执自动附带 `triggeredGuards` 唤醒当年踩坑场景与原因；`verify_runtime_receipts` 显式拆分模块级 `coreVerified` 与 `shellStatus`（区分纯核通过与跨模块契约/壳层冒烟未实跑、过期或受环境阻塞），防止将仅纯核单测通过误判为完整固化。

### 5. 本仓八模块七状态机自举硬化与源码树无预设盲扫对账（`build_self_bootstrap.py`）

- **全仓受控模块与靶场模板闭合**：[build_self_bootstrap.py](../../assets/repo-hardening/scripts/build_self_bootstrap.py) 覆盖本仓库全部 8 个受控模块（`onboarding-and-distribution`、模块 1–5、`ui-inspector` 与 `issue-feedback`，并显式纳管内置 `assets/bw/playground/` 靶场模板源码），建模并秒验 **7 台核心状态机**（`atomic-snapshot-commit`、`evidence-reanchor-lifecycle`、`governance-approval-sync`、`skill-mount-and-onboarding`、`action-intent-lifecycle`、`git-branch-slot-sync`、`sanitized-feedback-pipeline`），完整绑定 Tier 1–3 原生测试账本与实跑回执。
- **确定性源码树双向盲扫与静态净室门禁（`verify_repo_blind_scan_coverage` & `verify_clean_naming_and_versions`）**：自举构建期自动遍历仓库生产代码根（根级构建后端、`boundwright/`、`scripts/`、`assets/`、`ui/inspector/src/` 及配置文件）与 `tests/*` 一级子目录，分别与 `MODULE_OWNERSHIP` 声明集合及 [run_all.py](../../tests/run_all.py) `SUITES` 做精确差集对账，同时扫描活跃源码、契约文档与主规格阻断任何历史旧缩写命名、废弃参数别名或内部多代版本后缀回潮，持续集成链路保持 100% Python 标准库零外部依赖。
