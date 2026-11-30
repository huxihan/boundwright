# 开源脱敏诊断反馈与众包回归硬化（`issue-feedback`）

状态：已完成实现并接入全仓回归套件与 CI。规程入口见 [SKILL.md](../../assets/issue-feedback/SKILL.md)，数据契约见 [feedback-v1.md](../../assets/issue-feedback/contracts/feedback-v1.md)，同意条款模板见 [terms-v1.md](../../assets/issue-feedback/contracts/terms-v1.md)，匿名最小拓扑示例见 [minimal-repro.json](../../assets/issue-feedback/contracts/examples/minimal-repro.json)。

## 设计目标与安全红线

`boundwright` 开源后面对外部异构代码库、复杂复合状态图与受限沙箱环境时，需要一条安全透明的渠道把真实工具边界缺陷转化为永久回归测试棘轮。由于工具在运行期直接读取用户私有源码与业务规则，本模块确立三条不可妥协的架构红线：

1. **默认静默关闭且绑定同意条款版本（Strict Opt-in）**：不设任何自建遥测收集后端或静默心跳；未显式勾选条款前恒为 `off`，企业环境可通过 `BW_FEEDBACK_FORCE_OFF=1` 全局硬锁关闭。
2. **零大模型参与的双阶段确定性物理脱敏**：绝不把报错日志交给 LLM 自由改写，也不依赖易漏网的黑名单正则打码，而是采用“阶段 A 纯白名单构造（丢弃 `str(exc)` + 拓扑单向重命名为 `M1/S1/E1/G1/I1`）+ 阶段 B 二次反向词元扫描硬熔断”双保险架构。
3. **确定性指纹查重防刷屏与离线优雅降级**：外发最后一跳仅复用用户本机公开可审计的 GitHub CLI（`gh`），提交前按 `aek-fault:<12hex>` 检查本地冷却窗口与远端开放 Issue；无网络或未认证时自动保存至本地 `.boundwright/feedback/outbox/` 且保持主流程零报错。

## 五阶段确定性流水线架构

```mermaid
flowchart LR
  A["捕获运行事件"] --> B["fault_classifier.py<br/>内部缺陷 vs 业务结论"]
  B -->|"USER_OR_DOMAIN_OUTCOME"| Z["正常本地输出（不触发反馈）"]
  B -->|"TOOL_INTERNAL_FAULT"| C["consent_store.py<br/>核查条款授权与强制锁"]
  C -->|"off / 条款过期"| Z
  C -->|"preview-confirm / auto-submit"| D["feedback_scrubber.py<br/>阶段 A 白名单 + 阶段 B 反向熔断"]
  D -->|"残留 >=1 私有词元"| X["ScrubbingBreachError 硬熔断"]
  D -->|"零残留通过"| E["issue_reporter.py<br/>冷却检查 + gh 开放单查重"]
  E -->|"已登录且未重复"| F["创建脱敏 Issue（含 aek-repro-v1）"]
  E -->|"未登录 / 断网"| G["落盘 .boundwright/feedback/outbox/"]
  F --> H["ingest_regression.py<br/>防投毒校验入库永久回归单测"]
```

### 1. 条款版本绑定的双挡授权存储（`consent_store.py`）

- 采用 `dir_fd + O_NOFOLLOW` 沙箱兼容原子读写在工作区 `.boundwright/feedback/consent.json`（已被 `.gitignore` 忽略）中记录 `mode`（`off` / `preview-confirm` / `auto-submit`）、`termsVersion`、`termsSha256` 与 `consentedAt`。
- 当本地已授权的 `termsVersion` 主版本号低于当前工具 `REQUIRED_TERMS_MAJOR` 时，旧授权自动失效回退至阻断状态，直至用户重新审阅确认新版条款。

### 2. 工具自身故障与业务治理结论分流（`fault_classifier.py`）

- 仅当责任栈帧位于本工具 `assets/` 或 `ui/inspector/` 内部的未捕获标准异常、下游契约自检失败（`AEK_CONTRACT_SELF_CHECK`）、节点包围盒几何碰撞/非有限坐标（`AEK_LAYOUT_COLLISION`）或内部受控目录系统调用兼容性错误（`AEK_SANDBOX_IO`）时，才标记为 `TOOL_INTERNAL_FAULT`。
- 目标业务仓库检出的 `GAP`、`DRIFT`、Mini-TLC 反例、棘轮退步、Default-Deny 范围拦截以及用户输入参数校验错误一律归入 `USER_OR_DOMAIN_OUTCOME`。

### 3. 阶段 A 白名单构造 + 阶段 B 反向词元硬熔断（`feedback_scrubber.py`）

- **阶段 A**：提取本工具相对路径栈帧（仅含 `relPath`、`line`、`func`），彻底丢弃 `str(exc)` 原始异常消息；将关联模型或状态机单向重命名为 `M1..Mn`、`S1..Sn`、`E1..En`、`G1..Gn`、`I1..In`，仅保留嵌套关系、状态类型与四态枚举，剥离全部名称、断言正文与证据路径。
- **阶段 B**：收集目标业务仓文件树词元、`.git/config` 远端特征、机器 `HOME` 用户名、主机名与原始模型标识符（同时保留语言及本工具标准术语白名单以防同名通用目录误伤），结合密钥前缀、绝对路径、中文字符与高熵凭据检测扫描待发标题与正文——但凡命中 **1 处**残留立即抛出 `ScrubbingBreachError` 销毁外发载荷。

### 4. 稳定指纹查重限流与离线优雅降级（`issue_reporter.py`）

- 基于 `(tool_version_major, entry_rel_path, entry_func, exc_type, error_code)` 计算 `aek-fault:<12hex>` 稳定指纹。
- 提交前依次核查本地 7 天冷却缓存（`.aek/feedback/reported-cache.json`）与远端 `gh issue list --state open --search "aek-fault:<12hex> in:title,body"`；若已有开放 Issue 则直接复用单号防刷屏，未认证或断网时安全落盘至 `.aek/feedback/outbox/fault-<12hex>.md`。

### 5. 匿名最小拓扑反哺永久回归测试棘轮（`ingest_regression.py`）

- 维护者通过 `ingest_regression.py --from-file <issue.md> --id <num>` 提取 `aek-repro-v1` 代码块，仅使用严格 `json.loads` 并强制校验 `^(M|S|E|G|I)[1-9]\d*$` 匿名标识符正则与闭合字段白名单（彻底免疫代码注入与路径遍历投毒）。
- 校验通过后生成 `tests/crowdsourced-regressions/cases/issue-<num>-<12hex>.json`，由表驱动运行器 `tests/crowdsourced-regressions/test_crowdsourced_cases.py` 自动构造合成状态机重放 Mini-TLC 状态检验与静态 SVG 布局几何核验，永久纳入 `tests/run_all.py` 与 CI。

## 本仓自举纳管与状态机账本绑定

本模块作为第 8 个正式受控模块（治理挡位 `L2`）纳入 [build_self_bootstrap.py](../../assets/repo-hardening/scripts/build_self_bootstrap.py) 自举闭环：公开导出入口收敛于 `consent_store.py`、`issue_reporter.py`、`validate_feedback.py` 与 `ingest_regression.py`（通过 `rel-m0-to-fb` 与顶层 `bw feedback` 子命令建立跨模块交接契约）；五阶段脱敏与反向熔断流转建模为单轨 `3.0` 状态机 `sanitized-feedback-pipeline`，经 Mini-TLC 零反例核验后将全部受检迁移与 `FORBIDDEN` 禁令双向绑定至 `tests/issue-feedback/` 与 `tests/crowdsourced-regressions/` 实跑回执，修改任意反馈脚本均可由 `bw route` 精确路由最小回归。
