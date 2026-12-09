---
name: bw-workpack
description: 根据验收目标在当前项目创建 Boundwright工作包，并为工作包生成有含义的英文标识。用户说「帮我创建一个工作包」「建个工作包」或直接调用 $bw-workpack／/bw-workpack 时使用。Use when the user asks to create a Boundwright workpack ("create a workpack for me", "start a workpack") or invokes $bw-workpack / /bw-workpack directly; determines the kind from the acceptance goal and assigns a meaningful English kebab-case identifier.
---

> 中文 | [English](SKILL.en.md)
>
> **语言 / Language**：显式语言要求优先；否则跟随用户当前消息语言。For English, read and follow [SKILL.en.md](SKILL.en.md) instead of the Chinese body below. Load only one language version; if an English version is unavailable, fall back to this Chinese file.

# 创建Boundwright工作包

自然语言请求「帮我创建一个工作包，修复订单重复提交」和直接调用 `/bw-workpack 修复订单重复提交` 进入同一流程。只收到调用或创建请求、还没有目标时，问「你想改什么？」。

## 确定类型和标识

在目标项目中运行 `bw workpack list --workspace . --json`。按需查看相关规格、测试和设计记录，判断用户主要想验收什么。只有缺少会改变类型或关键范围的事实时才追问。例如规格和测试都没有说明重复提交是否本来就应被拒绝时，问「系统原本就应该拒绝重复提交吗？」。

| 验收目标 | 参数 |
| --- | --- |
| 新增能力或改变已确认的业务规则、交互或接口 | `--kind feature` |
| 恢复已有需求、契约或已确认设计规定的行为 | `--kind fix` |
| 为既有行为补测试、契约验证或回归防线 | `--kind harden` |
| 保持行为和契约，按延迟、吞吐或内存等指标验收 | `--kind tune` |
| 保持行为和契约，按拆分职责、去重或降低耦合等结构目标验收 | `--kind refactor` |

随修复补测试仍为 `fix`，随新功能整理实现仍为 `feature`。修复默认用普通 `fix`。有联调或线上真实漏测证据时附加 `--escaped`。紧急热修已提交且本次只补验证与回归防线时附加 `--post-hoc`。按已知范围传入模块。内聚轨准入由 CLI 核验，遇到拒绝时报告具体原因并等用户决定后续范围或流程。

用动作和业务对象拟定有含义的英文 `kebab-case` 标识，最长 63 字符。中文需求用英文语义表达，例如 `fix-duplicate-order-submission`，显示标题保留用户用语。同名时用 `bw workpack show <标识> --workspace . --json` 核对目标。同一事项直接指出已有工作包，不重复创建。不同事项增加模块、场景或约束词，例如 `fix-mobile-order-duplicate-submission`。CLI 返回重名冲突时重新核对候选标识，避免用日期或随机编号消解冲突。

## 立项并回报

显式传入 `--name`、`--kind` 和 `--title`。有查实的关联模块时传 `--module <id>`，可重复传入。按用户提供的场景附上 `--pain-point` 和可访问的截图路径 `--attachment <path>`。使用项目已配置的适配器。

```sh
bw workpack new --workspace . --json --name fix-duplicate-order-submission \
  --kind fix --title '修复订单重复提交'
```

读取创建结果中的 `workpack`，返回标识、标题、类型和判定理由、当前阶段及下一步。用户只要求创建工作包时，到立项完成为止。用户还要求推进时，按 `bw` 工作包规程及现有阶段门禁接续。
