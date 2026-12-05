# 仓库硬化契约（单轨 1.0）

> **English**: For the English version, see [hardening.en.md](hardening.en.md).

第五模块 `repo-hardening` 同时消费模块 1 的调查技术画像（`technicalProfile`）与模块 4 绑定模型摘要且经负责人拍板的 `statechart-ir.json`（`contractVersion="1.0"`），将业务模型契约与治理挡位转化为**顺应目标仓库原生技术栈的分层最小回归测试账本、默认拒绝（Default-Deny）范围与边界门禁、双粒度存量豁免棘轮及最小回归命令路由**。

模块 5 自身的规划、对账、门禁与路由脚本保持 **100% Python 3 标准库（零第三方 `pip` 依赖）**；落入目标仓库的单测、契约测试、定向 E2E 测试与边界配置 **100% 使用目标仓自身原生语言与测试框架**。

## 托管快照目录布局（`.boundwright/hardening/`）

采用与模块 3/4 一致的 `CURRENT.json + snapshots/snapshot-NNNNNNNN/` 原子指针与 `commit.json` SHA-256 摘要链存储，兼容 macOS/POSIX `dir_fd` 与标准 AI Agent 沙箱：

```text
.boundwright/hardening/
  CURRENT.json                              原子版本指针（kind="repo-hardening", revision, digest）
  snapshots/snapshot-00000001/
    commit.json                             受控文件集合与逐文件 SHA-256 摘要
    hardening-manifest.json                 硬化总控清单（宿主技术栈、源码锚定、模块策略、覆盖账本、路由索引、新鲜度门禁）
    ratchet-baseline.json                   模型级 + 文件级双粒度存量豁免棘轮基线（no-increase）
    run-receipts.json                       宿主原生测试与静态检查命令的真实执行回执账本
    matrix-vectors/<state-machine-id>.json  平台无关的 State x Event 四态验证靶点向量表
```

## 上游准入与写前安全约束

1. **双源对齐**：必须同时提供至少一份含 `technicalProfile` 的模块 1 调查记录（或画像对象）与一份 `contractVersion="1.0"` 的 `statechart-ir.json`。
2. **治理状态强制门禁**：
   - 任何模块处于 `needs-review`（或重算 `module_binding` 与 `decision.approvedDigest` 失配）时，立即阻断下发硬化任务；
   - 目标模块处于 `draft` 未拍板状态时，立即阻断下发强制改造任务；
   - 处于 `L0`（`deferred`）的模块仅登记为 `black-box-protected-zone`，`tasks=[]`，不生成强制改造项，其目录在默认拒绝范围守卫中严禁触碰。
3. **写前源码哈希锚定（`sourceAnchors`）**：核验受控源码文件当前 SHA-256 是否与模块 1 `materials[].reads` 回执摘要（或规划基线摘要）一致；若发现未登记源码漂移（`drifted`），立即阻断破坏性写入并列出漂移文件清单。历史离线演练（无工作区检出源码）显式标记 `historical-unverified`，最高验证等级不超过 `plan-only`。
4. **手写资产非破坏性保护（`existingHandwrittenTests`）**：自动识别并登记既有手写测试文件；严禁静默覆盖未受托管的用户手写文件，支持通过 `adopted-existing` 模式将既有原生测试用例非侵入绑定至覆盖账本。

## `hardening-manifest.json` 核心结构

| 顶层字段 | 类型与契约约束 |
| --- | --- |
| `contractVersion` | 固定为 `"1.0"` |
| `manifestId` | 非空字符串，系列内稳定身份 |
| `generatedAt` | 带时区 ISO 8601 时间戳 |
| `project` | `{id, name}`，与 `statechart-ir.project` 一致 |
| `upstream` | `{statechartIr: {irVersion, contractVersion: "1.0", digest, model}, investigations: [{id, seriesId, round, digest}]}` |
| `hostStack` | `{languages[], packageManager, monorepoProjects[], unitRunner, contractRunner, smokeRunner, linter, tsconfigPaths[], profileRefs[]}` |
| `sourceAnchors` | `{mode: "workspace"\|"historical", allVerified: bool, files: [{path, expectedDigest, actualDigest, digestScope, status, materialRef}]}` |
| `existingHandwrittenTests` | `[{path, sha256, discoveredFrom, protection: "preserve-never-overwrite"}]` |
| `protectedZones` | 外围保护禁区数组（含 `L0` 黑盒邻接模块、`sharedObjects`、`sharedInfra`） |
| `modules` | 各模块硬化配置数组（`moduleId`, `governanceLevel`, `governanceStatus`, `approvedDigest`, `mode`, `ownedPaths`, `publicEntryPaths`, `pureKernelPaths`, `pureKernelGlobs`, `entangledPaths`, `allowedNewFileGlobs`, `forbiddenImports`, `gates`, `staticCheckCommands`, `testSuites`） |
| `coverageLedger` | 三层原生测试与回归防线双向对账账本：`{tier1UnitMatrix[], tier2BoundaryContracts[], tier3TargetedSmoke[], regressionGuards?[]}` |
| `routingIndex` | 最小回归路由索引：`{moduleOwnedMap, publicEntryPaths, sharedObjectPaths, freshnessWatchPaths, guardWatchPaths?}` |
| `freshnessGates` | 派生资产同步门禁数组：`[{id, moduleIds[], sourcePaths[], sourceAggregateDigest, targetPath, targetDigest, rebuildCommand}]` |
| `verificationStatus` | `"plan-only" \| "static-verified" \| "runtime-verified" \| "partial-blocked-by-env"` |

### 三层原生测试覆盖账本与代码级回归防线（`coverageLedger`）

1. **`tier1UnitMatrix[]`（模块内状态与守卫单测）**：按状态机每条非入口迁移建立靶点记录 `{targetId, moduleId, stateMachineId, transitionId, kind, diagnosticStatus, requiredAssertionKind, boundTestFile, boundCaseName, subcaseToken?, adoptionMode, status}`：
   - `VERIFIED`（`allowed`）→ `positive-assertion`（必须绑定真实正例断言）；
   - `FORBIDDEN` → `negative-assertion`（必须绑定真实拒绝/抛错负例断言）；
   - `DRIFT` → `drift-regression-anchor`（必须绑定显式偏差锚点断言，修复后升级为正例断言）；
   - `PLAN` / `GAP` → `native-todo-or-skip`（必须标记为宿主测试运行器原生 `todo`/`skip`，严禁空函数体、`pass`、`assert True` 或仅非空/已定义弱断言桩伪造绿灯）；
   - 多个靶点共用同一参数化/复合测试函数 `(boundTestFile, boundCaseName)` 时，必须显式声明互不相同的非空 `subcaseToken` 且真实出现在测试函数体内。
2. **`tier2BoundaryContracts[]`（跨模块边界契约测试）**：对应 `contractTargets` 中关联边界 `{targetId, moduleId, boundaryId, peerModuleIds[], diagnosticStatus, aligned, required, boundTestFile, boundCaseName, subcaseToken?, status}`。当模块为 `L2/L3` 或邻接对端为 `L0` 暂缓模块且边界已对齐时，`required=true`。
3. **`tier3TargetedSmoke[]`（高风险协调链路定向集成/E2E 冒烟）**：仅针对 `coordination-protocol` 或跨多模块协调状态机且宿主具备 `smokeRunner` 时生成最小冒烟靶点 `{targetId, moduleId, stateMachineId, required, boundTestFile, boundCaseName, subcaseToken?, status}`。
4. **`regressionGuards?[]`（可选代码级回归防线）**：沉淀不改变宏观状态流转的局部数据边界或 I/O 壳层真实踩坑 `{guardId, moduleId, status: "active"|"superseded"|"retired", watchedPaths[], scenario, reason, boundTestFile, boundCaseName, subcaseToken?, command, originWorkpack?, supersededBy?, retiredReason?, createdAt, updatedAt}`。尚未执行 `bw plan` 的仓库先暂存于 `.boundwright/workpacks/guards.json`，执行 `build_plan` 时自动校验并吸收归属 `active-hardening` 模块的生效防线。

## `ratchet-baseline.json` 双粒度棘轮结构

```json
{
  "contractVersion": "1.0",
  "irDigest": "<64-hex>",
  "updatedAt": "2026-11-25T00:00:00+00:00",
  "modules": {
    "<moduleId>": {
      "modelMetrics": {
        "driftTransitions": {"baseline": 1, "rule": "no-increase", "refs": ["..."]},
        "driftBoundaries": {"baseline": 0, "rule": "no-increase", "refs": []},
        "architectureSmells": {"baseline": 1, "rule": "no-increase", "refs": ["..."]}
      },
      "fileMetrics": {
        "server/posts/service.py": {
          "baseline": {"heavyImports": 0, "privateCrossImports": 0, "reverseInfraImports": 0, "branchPoints": 2},
          "metrics": ["drift-transition"],
          "rule": "no-increase"
        }
      }
    }
  }
}
```

## 最小回归路由与实跑回执（`run-receipts.json`）

- **三级变更路由半径**：
  - `radius=0 (out-of-scope-blocked)`：变更集含 `allowedOwned` 与 `allowedNewFileGlobs` 之外路径（含 `L0` 黑盒邻接模块）→ 立即阻断；
  - `radius=1 (module-internal)`：变更仅限模块私有实现与本模块单测，未触及 `publicEntryPaths`、`boundaries`、`sharedObjects` 或跨模块新鲜度源 → 仅路由本模块静态边界门禁 + Tier 1 原生单测 + `watchedPaths`（或防线测试文件）命中的 `active` 回归防线命令，跳过无关源文件的防线；
  - `radius=2 (cross-boundary-escalated)`：变更触及公开交接入口、共享契约定义或跨模块派生模板源 → 自动升级路由 Tier 1 单测 + 命中的回归防线 + 关联边界 Tier 2 契约测试 + 绑定的 Tier 3 定向 E2E 冒烟测试 + 派生资产新鲜度门禁。
- **实跑回执（`run-receipts.json`）**：每条回执记录 `{receiptId, command, tier, moduleIds[], exitCode, workspaceDigest, executedAt, durationMs, stdoutTail, stderrTail, triggeredGuards?}`；防线命令失败（`exitCode != 0`）时按需附带 `triggeredGuards: [{guardId, scenario, reason}]`。缺少匹配当前 `workspaceDigest` 且 `exitCode == 0` 的实跑回执时，禁止将状态提升为 `runtime-verified`，也禁止出具 `passed` 盲审验收包。

## 示例与自检命令

合成最小清单见 [minimal-manifest.json](examples/minimal-manifest.json)。校验命令：

```sh
python3 assets/repo-hardening/scripts/hardening_store.py validate assets/repo-hardening/contracts/examples/minimal-manifest.json
python3 -m unittest discover -s tests/repo-hardening
```
