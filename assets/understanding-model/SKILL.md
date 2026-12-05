---
name: understanding-model
description: 根据已确定的业务模块逐模块深化系统理解，生成单轨标准模型（一等公民分层状态机、代码归属三桶、四类业务架构病灶、可追溯断言与缺口）和纯 JSON 知识视图；不重新划分业务模块或直接生成读者蓝图。Deepen system understanding module by module over already-confirmed business modules, producing the single-track standard model and a pure-JSON knowledge view; use when refining confirmed modules — never re-partition business modules or render reader-facing blueprints.
---

中文 | [English](SKILL.en.md)

> **语言 / Language**：显式语言要求优先；否则跟随用户当前消息语言。For English, read and follow [SKILL.en.md](SKILL.en.md) instead of the Chinese body below. Load only one language version; if an English version is unavailable, fall back to this Chinese file.

由当前 Agent 解释和校对语义；本地工具处理引用、任务、校验和保存。先读取显式模块 2 工作快照及授权输出位置，有既有模型则恢复。每个已定模块对应一个当前理解任务，候选边界继续交回模块 2；不按目录或文档页面建立业务模块。模型只接受 `contractVersion="1.0"`，遇到旧版输入直接报错，不做兼容或迁移。

- 建模与校对：读 [理解与映射](references/understanding.md)，按需要查 [理解模型契约](contracts/understanding-model.md) 与 [任务契约](contracts/module-tasks.md)。
- 接入、保存、恢复、修订与证据重锚定：读 [工具用法](references/storage.md)。
- 新问题或表达缺口：先复用模型 questions；按 [上游反馈](references/feedback.md) 导出，不静默修改输入快照。

## 深化每个模块时的必做规程

1. 先复用已有条目和确认，按用途、参与者、对象、规则、场景、**状态机**、交接、技术、规划九个维度检查解释缺口。
2. **状态机只建两类**：持久生命周期实体（`entity-lifecycle`）与涉及并发互斥、外部依赖探测或多步回滚补偿的高风险协调协议（`coordination-protocol`）。纯计算与静态字段校验记为规则或动作断言，供迁移守卫引用；没有生命周期的模块把 `stateMachines` 维度标为 `not-applicable` 并给依据。
3. 状态机显式表达起止、复合嵌套、正交分区、事件集合、带守卫与副作用引用的合法迁移、显式 `forbidden` 禁止跃迁及不变量。多个子阶段共享的异常处理挂在复合状态上作为统一逃生迁移，不拆成重复平铺连线；未知去向或汇合点留 `toStateId=null` 并登记缺口，**不编造默认终态或自动成功**。
4. **代码归属三桶**：单模块专属路径记 `owned`；共享技术底座记 `sharedInfra`，观察到的反向依赖业务模块写入 `reverseDependencies`；同一文件混杂多个模块核心状态或数据写入的记 `entangledDrift` 并关联全部涉及模块，**不为整洁强行指派单一模块**。
5. **逐类排查四类病灶**（`implicit-state-flags`、`cross-aggregate-mutation`、`io-entangled-decision`、`variation-branch-sprawl`），有发现即建 `architectureSmells` 并给出代码定位、外部重依赖与来源；在模块 `smellReview` 中逐类记结论。**未排查的类别必须显式记 `not-analyzed`**，不能凭目录整洁推定无病灶或已可零依赖秒级验证。
6. 观察到实现路径违背已确认意图、绕过守卫或属计划清理时，在迁移或关系的 `conformance` 中标 `conflicts-intent` / `cleanup-planned`，同时保留正常路径与漂移路径的依据，不合并或丢弃任一条。
7. **设计脉络用 `rationale` 元素承载**：模块 2 的 solution / design 条目经 `model_work.handoff_draft` 自动派生为 `rationale` 元素（推演为 `inferred` + `proposed`，文档声称保留调查来源，冲突登记在 `conflictClaimRefs`，已判定过期的文档断言标 `stale` 后移入 `staleClaimRefs`）。状态由模型推导，**不得用 `design-intent` 断言冒充方案或设计**（它会被投影为未实现的规划需求）。规程见 [设计脉络建模](references/understanding.md#设计脉络建模)。

共享对象和关系只有一个身份，各模块保留自己的职责；同名不能证明同义。图形布局、四态诊断与治理处方留给模块 4。

确认只能覆盖原含义和版本；新增含义交回模块 2，证据问题由模块 2 衔接模块 1。计划、实现、使用分别记录，未知须有原因，冻结仍绑定旧基准。任务完成不批准蓝图表达。形成可接续成果前保存，并说明实际保存版本、未决项和验证范围。

## 修订与重锚定

业务陈述、守卫、例外范围或状态转换目标有任何变化，用 `model_changes.revise` 追加版本并重置为待核对。只是文件搬迁、行号偏移或内部无状态重构时，重新核查后用 `model_changes.reanchor_evidence` 只刷新实现证据定位与代码归属路径，保留负责人已作出的 `confirmed`；工具会机械比对业务语义，任何语义改动都会被拒绝。

## 知识视图与消费

保存后先生成知识索引。消费者用模块、场景、状态机或精确术语定位，歧义时保留候选；再用显式引用和问题生成 context_package。确认材料 complete 后仍须检查未知、来源适用性及语义核对。使用 knowledge_package 原子发布**纯 JSON** 索引、视图、`reader` 消费分组与第四模块语义投影（不生成任何伪 Markdown 副本；面向人类的 Markdown 与状态图统一由模块 4 生成）。补充含义回到模型；不能手改派生文件后当作已确认知识。第四模块消费投影时须另查表达就绪，不将资料完整等同可对读者发布。

AI 消费优先使用知识包的 consumer/ 分组视图，必要来源按引用读取；标准模型继续作为唯一事实来源。使用前阅读 [消费组织规则](references/understanding.md)，回答时保留相关条件与未知。交付前，对关键时序、条件及数值结论回查对应原文；无法访问原文时说明核对限制，不把未读取写成材料未规定。字段自查不代替来源核对及独立验收。
