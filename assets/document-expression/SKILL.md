---
name: document-expression
description: 将单轨标准理解模型表达为 L0 Feature & Boundary Map + L1/L2 Statechart 双轨蓝图（Markdown/Mermaid/静态 SVG 文本轨 + 单文件离线 inspector.html），附 Mini-TLC 模型检验、四态诊断、设计模式治理处方与受控变更施工包；不补造业务事实。Express the single-track understanding model as L0/L1/L2 Statechart blueprints with Mini-TLC checking, four-state diagnostics, governance prescriptions and change packets; use when generating or validating blueprints — never invent business facts.
---

中文 | [English](SKILL.en.md)

> **语言 / Language**：显式语言要求优先；否则跟随用户当前消息语言。For English, read and follow [SKILL.en.md](SKILL.en.md) instead of the Chinese body below. Load only one language version; if an English version is unavailable, fall back to this Chinese file.

先恢复模块 3 模型（只接受 `contractVersion="1.0"`），读取蓝图配置与负责人已有治理决策。按 [文档表达契约](contracts/document-expression.md) 用 `expression_readiness.evaluate` 检查显式模块范围就绪；已有同范围确认直接复用。任务完成或冻结不自动批准全部内容。

- 组织蓝图层次、图与矩阵：读 [阅读结构与选图](references/expression.md)。
- 输出、检验与版本追溯：按表达契约生成 `statechart-ir.json` 与交付包；模型变化须重判有关范围，用 `blueprint_diff` 输出进退账单，不覆盖用户手改文件。

## 工作顺序

1. **L0 全景**：模块职责地盘、跨模块调用/数据读写禁令与交接契约、就绪与风险计数。业务划分沿用模块 2；阅读分组只属于视图。
2. **L1 模块骨架**：置顶 Mini-TLC 风险切片（最短反例、死锁、不可达、UNHANDLED_GAP、DRIFT），再看复合状态图主干；无状态机模块只展示边界与规则摘要。
3. **L2 契约明细**：State x Event 完备性矩阵、迁移契约卡、治理建议卡与来源回查。

## 纪律

- 表达不能新增事实。四态诊断只来自模型显式断言、确认、缺口与 `conformance`。缺少触发条件、异常去向或跨模块约束依据时，如实画成 `GAP` 或退回模块 3 补充、经模块 2 校对；不把“回到初始态”“自动重试成功”画入正式路径。
- Mini-TLC 只是有界检验：存在 GAP 或正交分区时如实报告受限范围，不把局部无反例说成全状态空间完备证明。
- 治理建议必须绑定本仓证据、精确作用域、模式级铺装路与存量豁免棘轮；没有证据的通用教条不出现。挡位（L0–L3）由负责人按模块拍板，用 `governance_planner.decision_for` 绑定当前模块治理摘要；摘要过期自动转为 `needs-review`。
- 需求变更先用 `change_scope.export` 导出施工契约包：只允许改 `owned` 白名单，纠缠单元只能旁路 `Sprout`，邻接模块为保护区（L0 暂缓的为黑盒且不阻塞），未对齐交接或阻断 GAP 前置阻塞。
- 文本轨（`.md` + `.mmd` + `.svg` + 矩阵表）必须在不执行脚本时完整保留全部迁移、四态标签与约束；`inspector.html` 是增强把关台，零外部网络请求。实际渲染、语义忠实和真实读者反馈分别记录；没有执行的检查保持 not-run。
