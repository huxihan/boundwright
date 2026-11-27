# 第二模块：系统理解与负责人校对

已提供 Agent 规程、1.0 工作记录契约和 Python 标准库机械工具，支持模块划分、跨模块关联映射、项目阶段划分三项交付的多轮快照保存与无聊天接续恢复（严格区分理解草案与真实负责人最终确认）。

## 职责与入口

第二模块复用调查结果，协助负责人确定业务模块、校对职责边界并保存交接成果。核心交付是模块划分、跨模块关联映射和项目阶段划分。每个阶段按模块说明业务范围、预期结果和已知的进入条件，待定边界可留待后续校对。产品概览提供划分依据，问题、纠正和冻结记录用于接续。[交付与校对规程](../../assets/system-understanding/references/understanding.md#首轮校对与交接)

AI 先综合调查结果、仓库内文档和用户提供的资料，提交简短的产品理解与候选模块。缺少资料入口时，可以先问一句是否有相关文档。代码生成的文档沿其已知来源、版本和范围解释，同源材料作为一条证据链。资料不足时保留明确的未知，先交付能够支撑的部分。[Skill 入口](../../assets/system-understanding/SKILL.md)

从代表性用户场景识别各自负责的业务结果和规则，以能完整说明的业务职责划分模块。从整体场景复核边界、内部步骤与跨模块交接，回到资料标明已知实现、设计或规划及待核对处。产品目标范围和材料覆盖范围分别说明，一级模块划分和单页业务说明的可读性分别验收。[模块边界检查](../../assets/system-understanding/references/understanding.md#从场景核对模块边界)

首轮请负责人集中校对模块的拆分与职责、可冻结的范围和后续规划。AI 先给出建议，负责人可以直接纠正有差异的部分。少量关键问题用来解决影响划分、冻结或规划的未知，规则和实现细节按相关性逐步核对。[理解规程](../../assets/system-understanding/references/understanding.md) · [校对规程](../../assets/system-understanding/references/review.md)

模块说明以独立读懂该模块的业务为目标，覆盖其用途、核心对象、场景、规则和结果。模块间的关联单独说明触发条件、各方职责与用户可见结果。验收时分别阅读模块说明和关联说明，检查理解所需的上下文是否齐全。代码映射保留为回查依据。[理解规程](../../assets/system-understanding/references/understanding.md)

工具分工：validate_understanding.py 只读给定 JSON；understanding_investigation.py 显式接收调查包、导出补查问题及关联响应；understanding_records.py 操作记录副本；orphan_clustering.py 将未挂靠已知需求的存量实现单元（`ORPHAN_IMPL`）按调用链归并为每模块不超过 3 条的候选业务意图基础推断，并支持将负责人三选一问答结论（采纳需求 / 微调采纳 / 计划清理）或暂缓状态沉淀回工作记录；understanding_store.py 保存、加载及重建摘要。它们不自动扫描原仓库、不执行目标服务、不调用模型服务。

## 工作记录与开放机制

[工作记录契约](../../assets/system-understanding/contracts/understanding-work-v1.md)保存 project/session、调查包身份和对象来源、模块、条目版本、问题与决策、冻结、修订、影响和拆合映射。每个条目的实现、使用、规划各有范围和来源；review 与 validity 独立。confirmed 仅表示负责人认可限定含义，current 仅表示来源适用性，两者不等同实现已实测。

普通认可不冻结。明确冻结只绑定已展示的精确条目版本、负责人来源、时间及限制；同模块现有规则可冻结，新功能仍开放。来源变化或负责人纠正时保留旧基准，建立新版本与显式影响；新草案不自动冻结。问题 open/deferred 均未解决，未知须有原因；沉默、未回答和本轮结束不确认任何内容。技术选型原因缺证据就未知，不补造历史。

同范围已有有效答案则复用；源码问题先查已有调查证据，缺口导出模块 1 原 QUESTION。模块 2 id 不冒充调查 itemRefs；请求可留空原调查引用并单独保留本地关联。业务确认不扩大读取授权；partial/unprocessed 保留未知。

## 保存与接续

授权根内保存版本快照并以摘要绑定 CURRENT.json；校验后原子发布指针，旧版保留。单写入锁、写前版本冲突、路径/链接边界和中断恢复的验证范围为 macOS/POSIX。overview.md 和 handoff.md 是可重建的版本绑定阅读入口；不以它们存在判断保存成功。详见[保存用法](../../assets/system-understanding/references/storage.md)。

```sh
python3 assets/system-understanding/scripts/validate_understanding.py assets/system-understanding/contracts/examples/partial-freeze.json
python3 -m unittest discover -s tests/system-understanding
```

接续者从当前版本定位目标、模块、已答问题、当前范围、冻结基准和下一步，必要时通过显式输入包展开证据，不依赖原始聊天。尚未保存的内容不能承诺恢复；摘要过期可识别并重建。

## 与模块 3–5 的边界

本模块保存“正在如何理解和校对”的过程资料，不是模块 3 最终知识模型。[第三模块](understanding-model.md)只读映射这些语义，保留来源、实现/使用/规划差异、问题和冻结基准；按本模块确定的 N 个业务模块维护 N 个理解任务。模块划分、关联映射和项目阶段均有模型承接位置，见[3.0 模型契约](../../assets/understanding-model/contracts/understanding-model-v3.md)。

划分确定后，理解已对齐的模块可逐个进入[第四模块](document-expression.md)，跨模块关系核对其依赖；未就绪模块仍保留入口并继续完善。可保存不完整理解、局部冻结、调查 completed 或摘要可读均不构成正式文档生成许可。模块 4 提供 Statechart 蓝图与人类最小把关台（Git 文本轨 + 单文件离线 `inspector.html`）；模块 5 提供[仓库硬化与最小回归路由](repo-hardening.md)。

机械检查、当前宿主的合成校对、真实负责人反馈和独立 Agent 接续分别报告；机械成功不证明自然语言正确，独立 Agent 不替代负责人认可，也不冒称真实读者验收。
