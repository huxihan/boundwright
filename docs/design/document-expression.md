# 第四模块：Statechart 蓝图与人类最小把关台（单轨契约）

第四模块基于模块 3 的单轨标准模型，确定性生成 `statechart-ir.json`，并以“默认首屏全景蓝图 + 按需切换演进看板 + 三层渐进缩放状态契约蓝图”承载人类审阅与把关：操作台顶层由全景蓝图与演进看板双视图组成，默认进入全景蓝图；全景蓝图保留项目理解（先业务需求、后代码实现、双向锚定），包括目标、角色、场景/规则卡片 ↔ 代码入口、领域核、持久层与共享底座调用归属图，机械检出未挂靠需求的 `ORPHAN_IMPL` 并附基础推断转化为用户澄清待办；同时提供 `L0 Feature & Boundary Map`（模块职责与跨模块禁写边界）、`L1` 置顶风险切片与复合 Statechart、`L2` State x Event 完备性矩阵、迁移契约卡与治理建议。Git 文本轨（`.md` + Mermaid `.mmd` + 静态 `.svg`）与同源渲染的交互蓝图（单文件离线 `inspector.html` / 本地 `bw serve` 动态服务 / MCP App 面板）共同覆盖本地审阅、实时协同与 PR 协作。

- [工作入口](../../assets/document-expression/SKILL.md)与[表达契约](../../assets/document-expression/contracts/document-expression.md)
- [单轨蓝图配置示例](../../assets/document-expression/contracts/examples/blueprint-config.json)
- [阅读结构与选图](../../assets/document-expression/references/expression.md)

## 能力

| 能力 | 脚本 | 说明 |
| --- | --- | --- |
| 范围就绪 | `expression_readiness.py` | 按显式模块范围核对核心维度、确认、来源、交接与语义核对；状态机缺口不阻塞而是画成 GAP |
| Mini-TLC 与项目理解投影 | `statechart_checker.py` | 四态诊断、复合状态逃生迁移继承、State x Event 矩阵、有界 BFS（不可达、死锁、最短不变量反例），并在保持单轨契约兼容下组装 `ir["understanding"]`（需求侧 `goal/scenario/rule` ↔ 实现侧 `entrypoint/domain-core/persistence-io/shared-infra` 双向映射、`AlignmentStatus` 及 `ORPHAN_IMPL` 澄清待办） |
| 治理处方 | `governance_planner.py` | 四类病灶与 DRIFT/纠缠/反向依赖 → 设计模式铺装路、存量豁免棘轮、L0–L3 梯度、负责人决策绑定与模块 5 交接 |
| 受控施工 | `change_scope.py` | 需求变更波及闭包与 `change-control-packet`（owned 白名单、Sprout 入口、保护禁区、前后验证准星、前置阻塞） |
| 双轨渲染 | `expression_visuals.py`、`expression_package.py` | Mermaid stateDiagram-v2 / flowchart、便携 SVG、单文件离线 `inspector.html`、三层 Markdown |
| 检验与演进 | `expression_check.py`、`expression_store.py` | 逐字节重生成核对、链接与资源检查、离线约束；`blueprint_diff` 进退账单与退步红灯；原子保存 |

## 使用

Python 3 标准库，从仓库根运行；输出目录必须为新目录：

```sh
python3 tests/document-expression/build_demo.py --output /private/tmp/bw-blueprint-demo
python3 -m unittest discover -s tests/document-expression
```

演示输出包含快照提交协议与多模块社区业务两份蓝图包（各自 `CURRENT.json` 指向当前快照）、负责人治理决策、受控变更施工包与进退账单。打开快照中的 `index.md` 从 L0 开始阅读，或直接双击 `inspector.html` 离线把关。

正式输出：先 `expression_readiness.evaluate` 得到就绪数组，再调用 `expression_package.py --model <model.json> --config <config.json> --readiness <readiness.json> [--decisions <decisions.json>] --root <授权根> --directory <输出目录> --expected-revision 0`。已有目录先 `expression_store.load` 获取版本，再传正确的 expected_revision 保存新包。完整包通过检查后才更新 CURRENT；旧文件被手改时返回冲突，保留原内容，不自动覆盖。

## 边界

表达不新增事实；缺失条件或异常去向如实画成 GAP 或退回模块 2/3。Mini-TLC 的“未发现反例”在存在 GAP 或正交分区时只是受限结论。治理挡位由负责人拍板，摘要过期即需复核；未获批模块不向模块 5 交接。模块 5（`repo-hardening`）在目标仓库内的落盘执行器不在本模块实现。实际渲染、来源忠实度和真实读者验收分别记录；合成作者检查不等于真实负责人认可。
