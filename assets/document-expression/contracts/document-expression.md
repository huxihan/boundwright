中文 | [English](document-expression.en.md)

# 文档表达契约：Statechart 蓝图与人类最小把关台（单轨 1.0）

第四模块只消费模块 3 的单轨 `contractVersion="1.0"` 语义投影，对其它版本立即拒绝；采用统一单轨结构，不再维护多套受众散文配置。所有生成、检验与打包脚本为 100% Python 3 标准库；交互检查器为单文件、零外部网络请求的离线 HTML。

## 输入

| 文件 | 说明 |
| --- | --- |
| `model.json` | 模块 3 单轨标准模型（唯一事实来源） |
| `config.json` | 单轨蓝图配置（见下） |
| `readiness.json` | `expression_readiness.evaluate` 的就绪结果数组；只有 `eligible` 范围的模块展开 L1/L2 |
| `decisions.json` | 负责人治理决策数组 `[{moduleId, level: L0–L3, owner, reason, bindingDigest}]`，可为空 |

单轨配置 `config.json`：

```json
{"contractVersion": "1.0", "id": "blueprint-default", "title": "系统 Statechart 蓝图", "audience": "接手维护者与项目负责人",
 "readerGoals": ["…"], "defaultFilter": "all | risk | compare", "groups": [{"label": "阅读分组", "moduleIds": ["…"]}]}
```

配置只能切换展示焦点：`defaultFilter` 决定 `inspector.html` 的初始过滤；`groups` 仅为阅读分组（必须引用已有模块），不得写回为新业务模块边界，在模型缺少 `stage` 元素时可作为主干阶段的展示回退顺序。配置不能新增或覆盖模型事实、设计脉络陈述、四态诊断、来源有效性或关键限制。

## 就绪

`expression_readiness.evaluate(model, request)` 按显式模块范围检查：划分已确定、模块已确定且核心九维中前六维（用途、参与者、对象、规则、场景、状态机）已描述或有依据不适用、所选必要语义已确认且来源适用、跨模块交接参与方均已确定、绑定当前模型摘要的语义核对适用、未决问题与复核不影响所选内容。所选模块的状态机与病灶自动纳入范围。

- 状态机内的显式缺口（未知去向、未定汇合）与仅由状态机缺口关联的未决问题**不阻塞**蓝图，作为限制记录并在蓝图中画成 `GAP`；
- 病灶排查 `not-analyzed` 作为限制记录（不宣称整洁）；
- 涉及候选模块的交接与阶段阻塞；
- 设计脉络元素（`rationale`）及仅被脉络引用的断言独立投影理解完整度，待确认或冲突项在导读中呈现但不阻塞蓝图就绪；
- 沿证据重锚定链的旧引用视为当前等价版本。

## 交付包结构（三层渐进缩放）

```text
index.md                         L0 Feature & Boundary Map + 设计脉络导读：模块职责、跨模块禁令、四环脉络与风险计数
assets/boundary-map.mmd|.svg     L0 边界契约图（Mermaid flowchart 图源 + 便携静态 SVG）
modules/<id>/blueprint.md        L1 置顶风险切片 + 复合状态图主干；L2 State x Event 矩阵、迁移契约卡、治理建议卡
modules/<id>/<状态机>.mmd|.svg    标准 Mermaid stateDiagram-v2 图源（带四态文字前缀）+ 便携静态 SVG
relations/<id>.md                跨模块交接/边界契约独立页（触发条件、各方职责、允许/禁止写入、可见结果）
sources.md                       断言、来源与限制回查入口
inspector.html                   单文件离线交互检查器（内嵌 IR 与纯 JS 层次复合图布局）
statechart-ir.json               检验与治理中间表示（模块 5 的确定性上游输入）
model.json  config.json  readiness.json  decisions.json  manifest.json
```

`<id>` 为符合 `[A-Za-z0-9_-]+` 的模块/状态机标识，否则使用标识摘要。未就绪模块的 `blueprint.md` 只展示 L0 边界与“理解完善中”，不展示未对齐的状态与规则。无状态机模块展示边界与规则摘要，不制造伪状态机。

## `statechart-ir.json`

由 `statechart_checker.build_ir(model, module_ids, decisions)` 确定性生成：

- `model`：`{modelId, contractVersion, revision, digest}`；`readyModuleIds`；
- `modules[]`：职责、边界、覆盖、病灶排查、代码归属（owned / entangledDrift / sharedInfra 反向依赖）、病灶清单与风险计数（DRIFT、GAP、UNHANDLED_GAP、反例、死锁、不可达、病灶）；
- `boundaries[]`：跨模块关系、共享底座反向依赖、纠缠单元的四态诊断与 `aligned` 标记；
- `sharedObjects[]`、`ownership`；
- `stateMachines[]`：状态/分区/事件/不变量、带 `diagnosticStatus` 与理由、守卫、断言、证据、代码单元、缺口与问题的迁移；`matrix`（每个原子状态 × 事件：`TRANSITION` / `FORBIDDEN` / `NOT_APPLICABLE` / `UNHANDLED_GAP`，继承单元格标 `inheritedFrom`）；`nondeterminism`；`verification`（有界 BFS：可达、不可达、死锁、`violations[].shortestCounterexample`、`complete`、`limits`、`statement`）；`summary`；`structurallyClean`；
- `understanding`：双向理解投影（`projectGoal`、`actors[]`、`modules[]`、`orphanTodos[]`、`summary`）及确定性设计脉络投影 `understanding.rationale`：
  - `project`：`{problem, approach, design, stages[{name, summary, moduleIds}], stageSource: stages|groups|handoff|none, staleDocs[]}`；主干阶段按「模型 `stage` 元素（依 `precedes` 排序）→ `config.groups` 阅读分组 → `handoff` 拓扑分层」三级回退，后两级不编造阶段说明文字；
  - `modules[]`：`{moduleId, moduleName, requirement, solution, design, implementation{unitCount, alignedCount, residues[], staleDocs[], designDrift[]}}`；每环结构为 `{targetId, statement, status: confirmed|inferred|conflict|pending|missing, sourceKinds, basis, paths, confirmation, conflict, missingReason}`，状态完全由模型推导而不另存；被 `rationale` 引用的断言排除在规划需求与未实现需求统计之外；
  - `summary`：`{pendingCount, inferredCount, conflictCount, confirmedCount, missingCount, staleDocCount, residueCount, driftCount}`；
- `governance`：`items[]`（病灶/漂移 → 设计模式处方、证据、作用域、棘轮、L0–L3 梯度）、`rejected[]`、`modules[]`（`bindingDigest`、`recommendedLevel`、`decision{status: draft|approved|deferred|needs-review}`、获批挡位的 `handoff`）。其中非暂缓（`L1–L3`）模块的 `handoff` 在既有 `ratchetBaselines`、`sprout`、`seamExtraction`、`matrixTests` 与 `gates` 之外，确定性输出：
  - `allowedNewFileGlobs[]`：默认拒绝（Default-Deny）范围守卫下允许新建的纯逻辑单元（`kernel` / `sprout` / `seam`）与三层原生测试路径模式；
  - `forbiddenImports[]`：纯状态核与 `Sprout` 旁路单元严禁引入的数据库、网络、重型运行时框架及动态导入原语列表；
  - `contractTargets[]` 与 `testTargets`：关联跨模块交接边界契约测试靶点（含对端挡位、`L0` 邻接隔离必测标记 `required` 与共享对象引用）及 Tier 1 状态矩阵单测 / Tier 2 跨模块契约 / Tier 3 高风险协调协议冒烟靶点；
  - `modelMetrics` 与 `fileMetrics[]`：区分“模型级漂移/病灶条目计数基线（不随粗粒度多文件 `codeUnit` 放大）”与“受控文件级历史违规特征基线”的双粒度存量豁免棘轮元数据。

四态派生规则（确定性，优先级 GAP > DRIFT > VERIFIED > PLAN）：

| 状态 | 条件 |
| --- | --- |
| `GAP` | 未知目标、未决缺口、关联未决问题，或实现观察尚未经负责人确认 |
| `DRIFT` | `conformance` 为 `conflicts-intent` / `cleanup-planned`，或实现位于 `entangledDrift`；共享底座反向依赖与纠缠单元边界恒为 `DRIFT` |
| `VERIFIED` | 支持断言全部 `confirmed` 且具当前实现依据 |
| `PLAN` | 设计意图或规划，尚无当前实现依据 |

## 文本轨（Git / PR）

- Mermaid `stateDiagram-v2`：复合状态 `state X { … }`，正交分区 `--`，初始 `[*] -->`，终态 `--> [*]`；每条迁移标签以 `[VERIFIED]` / `[PLAN]` / `[DRIFT]` / `[GAP]` 文字前缀开头，只保留短事件名；GAP 去向画到 `GAP:` 伪状态；禁止跃迁以 `note` 标 `[FORBIDDEN]`。
- 静态 SVG：本仓纯 Python 层次嵌套布局；四态同时用文字徽标与线型区分（实线 / 虚线 / 双线告警 / 点线指向 GAP 伪节点），不只依赖颜色。
- `index.md`：在 L0 模块表之后输出「设计脉络导读（需求 → 方案 → 设计 → 实现）」章节，含待确认汇总、项目总括（核心问题、整体方案、关键设计）、主干阶段、模块脉络表（带 `〔已确认〕` / `〔推测脉络 · 待确认〕` / `〔文档与代码冲突 · 待确认〕` / `〔待确认〕` / `〔缺失〕` 文字状态标签）以及过期文档与旧方案残留清单，禁用脚本时完整保留同源语义。
- `blueprint.md`：置顶风险切片（最短反例、死锁、不可达、UNHANDLED_GAP、DRIFT）、状态图与图源链接、带锚点的 `State x Event` Markdown 矩阵、每条迁移的 L2 契约卡（守卫、断言、证据、代码单元、缺口、问题）与治理建议卡。禁用脚本时这些表格与契约卡完整保留全部迁移、四态标签与约束语义。

## 离线把关台 `inspector.html`

单个自包含文件，兼容 `file://`，无任何外部 `src`/`href`/`url()`/`fetch`；基于预编译的 `React + @xyflow/react + elkjs` 单文件离线模板（`templates/inspector-template.html`）注入 `statechart-ir.json` 生成：

- 默认采用面向首次阅读者的人话渐进披露界面（隐藏 `L0–L3`、`[VERIFIED]`、内部断言标识等机器代号，提供可选「工程师明细」开关）；
- 系统模块全景与各模块复合状态图（`elkjs` 正交圆角避障布局，支持同一模块多流程图切换、滚轮缩放拖拽及点击问题卡片联动聚光灯单路径高亮）；
- 顶部筛选：全部流转 / 只看问题与待查 / 现状对比规划；过滤只隐藏显示，统计计数保持不变；
- 点击模块、状态或连线，右侧面板展示人话流转说明、核对结论与改造建议；状态 × 动作完整核对表默认收起于底部折叠面板；
- 不执行脚本时显示内置静态兜底（静态 SVG 与核对表）。

## 检验与演进

- `expression_check.validate(files)`：拒绝非 1.0 输入；核对配置、就绪记录、manifest 绑定、资源摘要、Markdown 链接与锚点、离线页无外部请求；以同一输入重新生成并逐字节比较，手改或缺失资源逐项报告。
- `expression_check.blueprint_diff(old_ir, new_ir)`：按稳定标识（状态机 id、迁移 id、边界 id、模块 id、脉络环标识）输出 `progress`（`PLAN→VERIFIED`、`DRIFT` 清除、`GAP`/`UNHANDLED_GAP` 闭合、反例/死锁消除、治理升挡，以及 `understanding` 作用域的 `orphan-clarified`、`rationale-confirmed`、`rationale-conflict-resolved`、`doc-stale-isolated`）与 `regressions`（`VERIFIED→DRIFT|GAP`、新增 DRIFT 迁移或越界、新增 UNHANDLED_GAP、死锁、不可达或反例，以及 `understanding` 作用域的 `rationale-conflict-added`、`rationale-design-drift`），`hasRegression` 为布尔门禁。
- `expression_store.save/load`：`CURRENT.json` + SHA-256 原子提交；旧包始终绑定原模型，手改文件保留并报告冲突。
- `change_scope.export(ir, request)`：导出 `change-control-packet.json/.md`（含 `allowedOwned`、受限纠缠单元、保护禁区，并同步透传 `allowedNewFileGlobs`、`forbiddenImports`、`contractTargets`、`testTargets` 及 `modelMetrics` / `fileMetrics` 双粒度棘轮基线供模块 5 执行范围守卫与最小回归路由）。

## 不做

不实现模块 5 在目标仓库内落盘 Linter、剥离接缝或执行测试桩；不引入 Java/TLA+、Node 构建链或 CDN；不对旧版表达包保留兼容读取、降级或迁移。
