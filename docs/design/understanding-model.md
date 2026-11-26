# 第三模块：标准化系统理解模型（单轨 3.0）

模块 2 确定业务划分后，每个已定模块对应一个理解子任务。第三模块把已有理解深化为统一知识结构：用途、参与者、对象、规则、场景与结果、**一等公民分层状态机**、跨模块交接、技术约束、现状与规划；同时记录**代码归属三桶**与**四类业务架构与可验证性病灶**。共享对象和关系统一引用，分类、状态机和页面数不改变业务模块数量。

- [工作入口](../../assets/understanding-model/SKILL.md)
- [3.0 模型契约](../../assets/understanding-model/contracts/understanding-model-v3.md)与[任务契约](../../assets/understanding-model/contracts/module-tasks-v1.md)
- [接入、保存、修订与恢复](../../assets/understanding-model/references/storage.md)
- 示例：[快照提交协议](../../assets/understanding-model/contracts/examples/snapshot-protocol.json)、[多模块社区业务](../../assets/understanding-model/contracts/examples/community.json)

## 单轨收敛

项目采用单轨契约演进。3.0 删除了 `1.0` 模型契约与校验分支、`1.0 → 2.0` 迁移器（`model_migrate.py`）、伪 Markdown 双向编解码（`knowledge_render.py` 与 `reader-v1` 的 Markdown 包装）以及散落在 `state` 元素、`transitions` 关系、`scenario.details` 三处的状态迁移表达。校验器、存储加载器与知识导出严格只接受 `contractVersion="3.0"`。

## 状态机、代码三桶与病灶

- 状态机严格限定于持久生命周期实体（`entity-lifecycle`）与高风险协调协议（`coordination-protocol`）；纯计算记为规则供守卫引用。状态机显式表达起止与复合嵌套、正交分区、事件集合、带守卫的合法迁移、显式 `forbidden` 禁止跃迁和不变量；未知结果或汇合点是显式缺口。
- 代码归属分 `owned`（单模块专属）、`sharedInfra`（共享底座，禁止反向依赖业务）、`entangledDrift`（跨模块纠缠，必须如实关联全部模块）。
- 四类病灶 `implicit-state-flags`、`cross-aggregate-mutation`、`io-entangled-decision`、`variation-branch-sprawl` 逐类排查；未排查保持 `not-analyzed`，不推定整洁或可秒级验证。
- 违背已确认意图的实现路径在迁移/关系上标 `conformance`，与正常路径并存，供模块 4 派生 `DRIFT`。

## 修订、重锚定与接续

模块 2 输入只读保存并绑定摘要；新的业务解释需要经原校对循环确认。普通确认、冻结、实现证据和来源适用性分别表达。语义修订追加版本并重置待核对、沿显式依赖登记复核；纯实现重构使用证据重锚定，只刷新实现证据与代码归属路径并保留负责人确认，语义任何变化都会被机械拒绝。模型与任务同版提交，输出中断保留上一有效版本。

## 纯 JSON 派生视图与语义投影

分层索引、模块/场景/状态机视图、上下文包、`reader-v1` 消费分组和第四模块语义投影均以纯净 JSON 派生自同一精确模型快照，绑定模型身份、契约版本、修订序号与内容摘要；不生成逐叶路径属性表或代码块包裹的伪 Markdown 副本。面向人类的 Markdown 与状态图统一由第四模块生成。手改派生文件被保留并报告冲突，不回灌为已确认知识。依据正文按摘要去重、按精确引用延迟读取，不同来源身份、有效性与校对状态不合并；必要条件丢失、外置依据摘要变化或收到旧版包格式直接失败。

第四模块消费单轨语义投影构建 `statechart-ir`：投影无损包含复合嵌套、禁止跃迁、不变量、代码三桶与四类病灶，不含布局坐标；已就绪范围可独立投影，不要求全系统完成。

## 验证范围

当前提供 Python 标准库辅助工具与 Agent 规程，模型可以包含未知并被持续接续。格式合法不证明理解正确；合成案例不等于真实负责人认可。第四模块按拟表达范围另行判断就绪，不等待无关规划完成，也不沿用失效的跨模块关系。
