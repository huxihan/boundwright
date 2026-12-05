中文 | [English](understanding-model.en.md)

# 标准理解模型契约（单轨 1.0）

`contractVersion` 必须为 `"1.0"`。校验器、存储加载器、知识导出与第四模块投影遇到任何其它版本（非 `1.0` 版本）或包含已移除字段（如 `originModel`、`state` 元素、`transitions` 关系）的输入，立即拒绝并报告不支持旧契约版本；不提供迁移器、降级分支或静默丢弃字段。

任务文件仍使用 [任务契约](module-tasks.md)：已确定的 N 个模块严格对应 N 个当前任务；候选模块不创建任务。

## 顶层结构

| 字段 | 说明 |
| --- | --- |
| `contractVersion` | 固定 `"1.0"` |
| `modelId` / `revision` / `previousRevision` / `savedAt` | 系列身份与提交版本；`savedAt` 带时区 |
| `synthetic` / `project` / `scope` | 合成标记、项目身份与范围（承接模块 2） |
| `inputs` | 模块 2 `understanding-work` 快照原文 + SHA-256；`locator` 不被自动打开 |
| `partition` | 承接模块 2 的完整划分：`moduleIds`（已确定）/`candidateIds`/`retiredIds`；有候选即 `pending` |
| `modules` / `claims` / `elements` / `relations` | 版本化、只追加的核心语义对象 |
| `stateMachines` | **一等公民分层状态机**（版本化、只追加） |
| `architectureSmells` | **四类业务架构与可验证性病灶**（版本化、只追加） |
| `codeOwnership` | **代码归属三桶**索引：`owned` / `sharedInfra` / `entangledDrift` |
| `questions` / `impacts` | 未决问题与复核事件（不可删除） |
| `revisions` | 语义修订轨迹（断言修订重置为 `proposed`） |
| `reanchors` | 证据重锚定轨迹（保留业务确认） |
| `comparisons` / `semanticReviews` / `limitations` / `checks` | 输入比较、范围绑定的语义核对、限制与分层检查状态 |

版本化对象以 `id@version` 引用；同一 `id` 只能属于一个分组；`version>1` 必须恰有一条 `revisions` 或 `reanchors` 记录承接上一版本。

## 模块

`id/name/status/purpose/boundary` 必须与显式上游模块版本完全一致；`coreRefs` 指向本模块断言。

- `coverage`：九个维度 `purpose / actors / objects / rules / scenarios / stateMachines / connections / technology / planning`，状态为 `described | unknown | not-analyzed | not-applicable`。`described` 与 `not-applicable` 必须有引用；非 `described` 必须写原因。`stateMachines` 维度 `described` 时只能引用状态机，`not-applicable` 时引用支持断言（例如“纯换算与规则判断，无跨步状态保持”）。前六个维度属于正式蓝图的核心维度。
- `smellReview`：对四类病灶逐类记录排查结论 `found | not-found | not-analyzed | not-applicable`。`found` 必须精确列出本模块当前同类 `architectureSmells`；存在同类病灶时只能是 `found`；`not-found` 与 `not-applicable` 需要支持断言；`not-analyzed` 需要原因——**未排查不能推定存量代码无病灶或已具备纯内存秒级可测性**。
- `aliases` / `gaps`：别名作用域不超出模块；缺口只能解释空字段。

## 断言

`kind` ∈ `observed | reported | design-intent | inferred | unknown`。`observed` 必须有 `investigation` 来源；`inferred` 需要依据。`implementation / usage / planning` 三维分别记录值或未知原因。`review.status=confirmed` 必须与上游已确认条目在正文、范围与三维状态上精确一致（重锚定版本仅允许 `implementation.sourceRefs/date` 不同）。`freezeRefs` 必须指向冻结基准中的原条目版本。`context` 记录主体、场景、条件、例外与适用范围。

## 元素与关系

元素 `kind` ∈ `actor | capability | object | rule | scenario | technology | stage | code-unit | runtime-participant | concept | event | rationale`。**元素集合不包含 `state` 元素**；状态只存在于状态机内。`rule.details` 含 `conditionRefs/effectRefs/exceptionRefs/unknownRefs`（`exceptionRefs` 是规则适用例外，不是程序异常）；`scenario.details` 以 `steps/links/parallelGroups` 显式表达先后、分支、重试与并行，步骤的 `stateChangeRefs` 只能引用状态机迁移 `"<状态机>@<版本>#<迁移 id>"`；`stage.details.moduleScopes` 与归属模块一致。

### 设计脉络元素 `rationale`

`rationale` 是可加性扩展（契约版本仍为 `1.0`，旧模型不含该类型依旧合法），承载项目与模块「需求 → 方案 → 设计」脉络中的一环：

```json
{"kind": "rationale", "moduleIds": ["…"], "claimRefs": ["当前采信的陈述断言"],
 "details": {"scope": "project | module", "layer": "requirement | solution | design",
             "conflictClaimRefs": ["与采信陈述冲突的断言（文档 vs 代码）"],
             "staleClaimRefs": ["已判定过期、隔离保留的文档断言"]}}
```

- `scope=module` 时恰好归属一个模块；`scope=project` 时 `moduleIds` 列出全部涉及模块。
- 采信、冲突与过期三组断言必须可定位且互不重叠；`staleClaimRefs` 中的断言 `validity.status` 必须为 `stale`，已过期断言不能作为采信陈述。
- 状态全部推导、不另存：采信断言 `review=confirmed` → 已确认；`conflictClaimRefs` 非空 → 文档与代码冲突待确认；采信断言为 `inferred` 或其他未确认断言 → 待确认（推演标为推测脉络）；无元素 → 缺失。
- 推演陈述为 `inferred` + `review=proposed`；文档声称保留为带调查来源的断言；判定过期后断言 `validity=stale` 并移入 `staleClaimRefs`，原断言与来源历史保留。
- 被 `rationale` 元素引用的断言不得投影为规划需求或未实现需求（即使其 `kind=design-intent`）；需求环默认取模块 `purpose`，仅在需要更细表述时建立 `layer=requirement` 的元素。

关系 `kind` ∈ `contains | uses | governs | operates-on | precedes | handoff | depends-on | implements | calls | owns-data | reads | writes | produces | consumes`（**不再有 `transitions` 关系**）。`handoff` 需至少两个模块、每方职责、条件与结果。每条关系带 `conformance`：

```json
{"status": "conforms | conflicts-intent | cleanup-planned", "reason": "", "claimRefs": []}
```

非 `conforms` 必须写原因、引用被违背的意图断言，且关系自身断言中必须有实现观察证据（`observed` 或 `implementation.value`），不能凭推测标漂移。

## 一等公民分层状态机（`stateMachines`）

仅允许两类 `kind`：

- `entity-lifecycle`：持久生命周期实体（必须给出 `subjectRef` 指向 `object`/`concept` 元素，未建模时记缺口）；
- `coordination-protocol`：涉及并发互斥、外部依赖探测或多步回滚补偿的高风险协调协议。

纯无状态计算与静态字段校验**不得**虚构状态机，应记为规则或动作断言并被迁移守卫引用（构造器 `model_authoring.state_machine` 对其它 `kind` 直接拒绝）。

```json
{
  "id": "commit-protocol", "version": 1, "kind": "coordination-protocol", "name": "快照提交协议",
  "moduleIds": ["snapshot"], "claimRefs": ["c-flow@1"], "subjectRef": null,
  "states": [{"id": "building", "name": "候选构建", "kind": "compound", "parentStateId": null, "regionId": null, "claimRefs": ["c-flow@1"]}],
  "regions": [{"id": "r1", "parentStateId": "building", "name": "并行分区", "claimRefs": []}],
  "events": [{"id": "stage-error", "name": "阶段异常", "claimRefs": ["c-rollback@1"]}],
  "transitions": [{"id": "t-build-error", "fromStateId": "building", "toStateId": "rollback", "eventId": "stage-error",
                   "kind": "allowed", "guardRefs": [], "effectRefs": [], "claimRefs": ["c-rollback@1"],
                   "codeUnitRefs": ["snapshot-store"], "unknownRefs": [],
                   "conformance": {"status": "conforms", "reason": "", "claimRefs": []}}],
  "notApplicable": [{"stateId": "precheck", "eventId": "stage-error", "claimRefs": ["c-conflict@1"], "reason": "…"}],
  "invariants": [{"id": "inv-verified-before-publish", "kind": "required-guard", "targetStateId": "published",
                  "requiredGuardRefs": ["verify-rule@1"], "claimRefs": ["c-verify@1"]}],
  "gaps": []
}
```

结构约束（机械校验）：

1. 状态 `kind` ∈ `initial | normal | compound | terminal`。`initial` 是伪态：顶层恰一个；每个复合状态（或其每个正交分区）恰一个；只有一条无事件、目标确定的进入迁移；不能被迁入。非初始状态必须有支持断言或缺口。
2. `parentStateId` 只能指向复合状态且不成环；`regionId` 所属分区必须挂在同一父复合状态下。
3. 非初始迁移必须由已声明事件触发并有支持断言；终态不能有离开迁移；`fromStateId` 可以是复合状态，表示对全部后代统一生效的逃生门（例如统一回滚），子状态显式声明优先。
4. `kind="forbidden"` 的显式禁止跃迁 `toStateId` 必须为 `null`，并绑定拒绝规则或错误结果断言；下游生成负向防呆验证。
5. `kind="allowed"` 且 `toStateId=null` 表示**未知触发结果**，必须在 `gaps` 中以 `transitions.<序号>.toStateId` 登记（通常 `status="unknown"` 并关联问题）；不得编造默认终态或“自动成功”。并发汇合点未知同样记缺口。
6. `guardRefs` 指向规则元素或断言；`effectRefs` 指向断言；`codeUnitRefs` 指向 `codeOwnership` 中的代码单元；`unknownRefs` 指向问题。
7. `notApplicable` 声明某状态对某事件有依据的不适用（矩阵中为 `NOT_APPLICABLE`）。
8. `invariants`：`required-guard` 表示到达 `targetStateId` 前必须经过全部 `requiredGuardRefs`；`unreachable-state` 表示目标状态不得可达。
9. 迁移 `conformance` 规则同关系：漂移/计划清理需要实现观察证据与被违背的意图断言。

## 代码归属三桶（`codeOwnership`）

```json
{
  "owned": [{"id": "posts-core", "moduleId": "posts", "paths": ["server/posts/service.py"], "symbols": [], "sourceRefs": ["input-…#inv-code"]}],
  "sharedInfra": [{"id": "db-middleware", "name": "公共数据库中间件", "paths": ["server/db/middleware.py"], "sourceRefs": ["…"],
                   "reverseDependencies": [{"moduleId": "posts", "path": "server/posts/review_rules.py", "sourceRefs": ["…"], "claimRefs": ["…"]}]}],
  "entangledDrift": [{"id": "legacy-service", "paths": ["server/services/legacy_service.py"], "moduleIds": ["posts", "im"],
                      "sourceRefs": ["…"], "claimRefs": ["…"], "reason": "同一文件混杂帖子发布与会话消息直写"}]
}
```

- `owned`：明确归属单一业务模块的路径/符号。
- `sharedInfra`：共享技术底座，默认边界规则为**禁止反向依赖任何业务模块**；已观察到的反向依赖必须写入 `reverseDependencies`（下游诊断为 `DRIFT`）。
- `entangledDrift`：同一代码单元混杂多个模块核心状态或数据写入职责，必须关联至少两个模块并给出证据；**不得为凑整洁边界强行指派给单一模块**。
- 单元身份全局唯一；同一路径不能同时出现在两个单元中；路径为仓库内相对路径；均需可定位来源。

`codeOwnership` 是可更新索引：新增经 `contribute` 按身份追加（同身份不同内容进入冲突问题，不覆盖）；纯搬迁经 `reanchor_evidence` 更新路径。

## 四类业务架构与可验证性病灶（`architectureSmells`）

| `kind` | 含义 | 下游铺装路（模块 4） |
| --- | --- | --- |
| `implicit-state-flags` | 多个布尔或散落字段拼凑业务阶段 | 显式状态模式纯核 |
| `cross-aggregate-mutation` | 跨模块直接修改他方专属核心实体或底层存储 | 限界上下文聚合根写保护 / 事件交接 |
| `io-entangled-decision` | 核心状态或规则判断内嵌于事务、网络调用或界面副作用钩子 | 函数式纯核 + 命令式外壳接缝 |
| `variation-branch-sprawl` | 同一守卫或动作堆叠多业务分支而缺策略扩展接缝 | 策略/规则插件扩展点 |

字段：`moduleIds`、`stateMachineRefs`、`locations[{path, symbol, sourceRefs}]`（至少一处有来源的本仓代码定位）、`heavyDependencies`（外部重依赖说明）、`claimRefs`、`description`、`gaps`。模块的 `smellReview` 必须与之保持一致。

## 修订与证据重锚定

- `model_changes.revise`：语义修订追加新版本；断言修订重置为 `proposed` 并清空冻结；沿显式依赖登记 `impacts(status=review)` 并把相关任务改回进行中。状态机的状态、事件、守卫、目标或不变量变化必须走修订。
- `model_changes.reanchor_evidence`：仅当目标对象的**证据投影**完全不变时生效——去掉 `sourceRefs`、`codeUnitRefs`、`version`（断言另去掉 `implementation.date`，病灶另去掉 `locations`）后的业务语义必须逐字相同；可同时按身份更新既有代码单元的 `paths/symbols/sourceRefs` 或新增 `owned/sharedInfra` 单元，不能改桶、改模块或新增纠缠判定。成功后追加新版本与 `reanchors` 记录，**保留负责人 `confirmed`**，不产生复核影响。业务陈述、守卫、例外范围或转换目标有任何变化即拒绝，要求走标准修订。校验器对每条 `reanchors` 重新比对证据投影，伪造的重锚定会被拒绝。
- 只沿重锚定链的旧引用视为当前等价版本（`model_common.reanchor_successors`）；一旦链上出现语义修订即停止。

## 候选划分下的承接

`model_work.handoff_draft` 在 `partition.status="pending"` 时，按精确条目依据承接模块草案、跨模块交接与项目阶段（以及状态机、病灶草案）；不为候选模块创建任务，涉及候选模块的断言不得为 `confirmed` 或携带冻结。已确定模块与候选模块的共享交接同时关联双方并保留候选限制，不阻塞已确定模块推进；涉及候选模块的交接与阶段不满足正式蓝图就绪。

## 语义核对

`semanticReviews` 记录显式执行者、六项检查（`statement/terminology/qualifiers/flow/relations/boundaries`）结果与来源，并按必要依赖闭包绑定对象、条目、来源、问题与影响的摘要；任何绑定变化后旧核对不再适用。核对不升级断言确认。

## 示例

- [快照提交协议](examples/snapshot-protocol.json)（含复合构建阶段统一回滚、`cleanup-unknown` 缺口、禁止复用孤立目录、`io-entangled-decision` 病灶）
- [多模块社区业务](examples/community.json)（含审核绕行 `DRIFT`、散装标志与副作用钩子、跨聚合直写、变体堆叠、纠缠文件、共享底座反向依赖、未确认交接）

示例由 `python3 tests/understanding-model/build_examples.py` 生成；均为合成材料，不代表实际实现或真实负责人认可。
