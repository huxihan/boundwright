---
name: issue-feedback
description: 在严格遵守默认关闭（Opt-in）、显式勾选同意条款与零私有信息外泄的前提下，对本工具自身内部边界故障执行确定性白名单物理脱敏、反向词元熔断、故障指纹查重上报与众包回归测试固化。Use when handling diagnostic feedback for this tool's own internal faults: opt-in consent, deterministic whitelist scrubbing, reverse-token circuit breaking, fingerprint-deduplicated reporting, and crowdsourced regression hardening.
---

> 中文 | [English](SKILL.en.md)
>
> **语言 / Language**：显式语言要求优先；否则跟随用户当前消息语言。For English, read and follow [SKILL.en.md](SKILL.en.md) instead of the Chinese body below. Load only one language version; if an English version is unavailable, fall back to this Chinese file.

# 开源脱敏诊断反馈与众包回归硬化（`issue-feedback`）

本模块是横切五模块脚手架的可选诊断反馈与社区众包硬化组件。由于 `boundwright` 直接分析用户私有业务源码与架构规则，Agent 在调用本模块任何能力时必须无条件遵守**默认静默关闭、显式展示同意条款、零大模型本地物理脱敏、二次反向词元硬熔断与指纹查重防刷屏**五条铁律。

契约定义见 [feedback.md](contracts/feedback.md)，同意条款全文见 [terms.md](contracts/terms.md)，匿名复现包示例见 [minimal-repro.json](contracts/examples/minimal-repro.json)，架构设计见 [issue-feedback.md](../../docs/design/issue-feedback.md)。

## Agent 交互与隐私铁律（严禁违反）

1. **默认静默关闭（Zero-Nag Default `off`）**：
   - 未配置或撤回后状态恒为 `off`（环境变量 `BW_FEEDBACK_FORCE_OFF=1` 可在企业 CI 中全局硬锁关闭）；
   - 在 `off` 状态下遭遇工具内部异常时，Agent 只在本地终端如实诊断报错，**严禁私自调用 `gh` 查询/提单，也严禁在未获询问时反复弹窗催促用户开启遥测**。
2. **严禁将业务治理结论误报为工具 Bug**：
   - 目标业务仓库检出的 `GAP`、`DRIFT`、Mini-TLC 反例、双粒度棘轮超标、Default-Deny 改动越界以及用户输入参数错误（`ModelError` / `HardeningError`）属于正常治理输出，`fault_classifier.py` 会机械判定为 `USER_OR_DOMAIN_OUTCOME`，**严禁进入反馈流程**。
3. **启用前必须完整展示《开源脱敏诊断反馈同意条款》**：
   - 当用户主动要求开启诊断反馈时，先运行 `consent_store.py terms` 向用户逐字展示 [terms.md](contracts/terms.md) 当前版本条款及双挡差异（推荐默认选择 `preview-confirm`）；
   - 唯有收到用户当轮明确同意与模式选择后，才允许携带 `--agree-terms` 写入 `.boundwright/feedback/consent.json`。
4. **严禁使用大模型改写报错做软脱敏**：
   - 所有待发标题、正文与 `bw-repro` 载荷 **100% 由 `feedback_scrubber.py` 本地确定性生成**，物理丢弃 `str(exc)` 原始消息并将状态机单向重映射为 `M1/S1/E1/G1/I1`；Agent 严禁在生成的脱敏草稿上手工补充任何业务背景、仓库名或代码片段。
5. **双挡确认与零打扰离线降级**：
   - **`preview-confirm` 模式**：先运行不带 `--confirm` 的 `issue_reporter.py` 获取脱敏预览，将完整标题与正文原样展示给用户审阅；收到用户当次明确同意后再传 `--confirm yes` 提交，用户拒绝或未表态则传 `--confirm no` 立即终止外发；
   - **`auto-submit` 模式**：通过阶段 A 白名单构造与阶段 B 二次反向熔断门禁后自动执行本地冷却检查与 `gh issue list` 查重提单；
   - **硬熔断与断网降级**：若阶段 B 检出任何敏感词元触发 `aborted-scrubbing-breach`，立即终止一切外联并向用户说明熔断原因；若宿主机未安装/未登录 `gh` 或处于无网沙箱，工具自动将已脱敏报告落盘至 `.boundwright/feedback/outbox/fault-<12hex>.md` 并返回 0 退出码，绝不阻塞用户当前主任务。

## 标准操作命令参考

### 1. 查看条款、管理双挡授权与一键撤回

```sh
# 输出同意条款全文与当前有效授权状态
python3 assets/issue-feedback/scripts/consent_store.py terms
python3 assets/issue-feedback/scripts/consent_store.py status --workspace .

# 经用户显式确认后启用预览确认挡位（推荐）或自动共建挡位
python3 assets/issue-feedback/scripts/consent_store.py grant --workspace . --mode preview-confirm --agree-terms

# 随时一键撤回恢复为 off
python3 assets/issue-feedback/scripts/consent_store.py revoke --workspace .
```

### 2. 校验契约、分流故障与执行脱敏上报

```sh
# 校验匿名最小拓扑复现包示例
python3 assets/issue-feedback/scripts/validate_feedback.py assets/issue-feedback/contracts/examples/minimal-repro.json

# 对捕获的结构化故障执行脱敏预览与指纹查重上报
python3 assets/issue-feedback/scripts/issue_reporter.py --workspace . --fault <fault.json>
python3 assets/issue-feedback/scripts/issue_reporter.py --workspace . --fault <fault.json> --confirm yes
```

### 3. 维护者导入社区匿名复现包固化为永久回归单测

```sh
# 从社区 Issue Markdown 提取 bw-repro 代码块，防投毒校验通过后写入 tests/crowdsourced-regressions/cases/
python3 assets/issue-feedback/scripts/ingest_regression.py --from-file <issue.md> --id <issue-number>

# 运行众包回归测试集与模块单测
python3 -m unittest discover -s tests/crowdsourced-regressions
python3 -m unittest discover -s tests/issue-feedback
```
