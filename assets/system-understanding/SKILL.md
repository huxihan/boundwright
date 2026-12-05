---
name: system-understanding
description: 结合仓库调查、已有文档和负责人补充，提出并校对模块划分、跨模块关联映射和项目阶段划分，保存可接续的结果与未决项。Use when turning repository investigations, existing documents and owner input into proposed and reviewed module boundaries, cross-module mappings and project phase divisions, with resumable results and open items.
---

中文 | [English](SKILL.en.md)

> **语言 / Language**：显式语言要求优先；否则跟随用户当前消息语言。For English, read and follow [SKILL.en.md](SKILL.en.md) instead of the Chinese body below. Load only one language version; if an English version is unavailable, fall back to this Chinese file.

由当前 Agent 解释与核对，Python 工具处理格式、引用和版本；不调用外部模型服务。先确认显式材料与输出位置，已有记录先恢复，不能从路径或业务回答推断新授权。

- 首次理解、模块划分、无主实现聚类推断或解释技术用途：读 [understanding.md](references/understanding.md)。
- 提问、复用答案、无主实现三选一敲定、未知、确认、冻结或纠正：读 [review.md](references/review.md)。
- 接收调查包或缺实现证据：读 [investigation.md](references/investigation.md)，复用模块 1 补查契约；无主代码聚类辅助见 `scripts/orphan_clustering.py`。
- 保存和接续：读 [storage.md](references/storage.md)；改 JSON 时查 [工作记录契约](contracts/understanding-work.md)。

先复用调查包、仓库内文档、用户提供的文档和已答内容。缺少相关资料入口时，可以先简短问一句是否有可参考的文档。收到路径或简单说明后，由 AI 综合材料，给出简短的产品理解与候选模块，附划分依据及关键未知。资料不全时先提供有依据的部分。

先明确本轮业务范围和材料覆盖范围。用主要用户场景识别各自负责业务结果的能力，按完整职责提出模块，再从整体场景回看边界、交接和遗漏。回到材料核对每个候选的现状、已有规划和待证实的判断。发现未关联任何已知需求的存量实现单元（`ORPHAN_IMPL`）时，绝不顺着代码编造既定需求，也禁止按单个底层函数逐条追问：先沿调用链与目录词干归并为每模块不超过 3 条的候选业务意图基础推断，在问答环节以“采纳为正式需求 / 一句话微调后采纳 / 标为历史废弃待清理”引导负责人轻量敲定；暂未敲定的条目保留候选推断与 `proposed` 状态向下游交接。

首轮把候选模块、主要关联、阶段范围与拟冻结项放在一起校对。先给出可批量纠正的建议，只问会改变这些决定的关键问题。能查资料解决的先查，细节按当前目标逐步展开。记录文档是否源于代码分析及其适用版本，避免把同源文档和代码重复算作独立证据。

按业务理解组织模块。每个模块说明应独立讲清其用途、核心对象、主要规则和典型结果。跨模块关联单独说明，补齐读懂该关联需要的条件、双方职责与结果。代码定位用于支撑这些说明和回查实现。

为项目与每个模块整理「需求 → 方案 → 设计」初稿：有设计文档、ADR 或源码意图标注时据线索整理（只作为文档声称），无线索时由 AI 依据已调查实现推演并明确标为推演；文档与实现冲突时并列双方证据请负责人判定现行方案，判定后把过期文档标为 stale、把旧方案残留记为待清理，只改工作记录不改业务文件；未答复的项保持待确认向下游交接。规程见 [understanding.md](references/understanding.md#需求--方案--设计初稿) 与 [review.md](references/review.md#设计脉络问答先摆初稿与依据再请负责人选择)。

业务交接稿明确列出模块划分、关联映射、项目阶段划分。阶段用模块标识关联本阶段涉及的职责和范围，写清阶段目标、已知的先后或进入条件与待决项。

对外给出可接续成果前保存新增理解、回答、确认、冻结与未决项，随后生成版本绑定摘要。保存失败报告最后持久版本及未保存内容，不声称已落盘。局部冻结只绑定已展示的精确条目版本；变化建立修订和需复核记录，保留旧基准。

工作记录是模块 2 过程资料；模块 3 标准模型及模块 4 文档进入条件仍待设计。机械、真实宿主交互、独立接续分层报告，合成角色明确标注，真实负责人反馈缺失记为 not-run。调查 completed 或本轮结束不批准正式文档表达。
