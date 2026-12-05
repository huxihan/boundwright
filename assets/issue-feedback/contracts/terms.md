# 开源脱敏诊断反馈同意条款（版本 `1.0`）

> **语言 / Language**：本文件为中英双语同一授权文本，语义与版本完全一致。[English version below](#open-source-scrubbed-diagnostic-feedback-consent-terms-version-10)（见文末 English 章节）。

在启用 `boundwright` 开源诊断反馈能力前，请逐条审阅以下隐私与安全承诺。**本功能初始默认严格关闭（`off`），未获您的显式勾选同意前绝不发起任何外部查询或提单请求。**

## 1. 触发范围（仅限本工具自身内部故障）

- **允许触发**：仅当 `boundwright` 自身的 `assets/` 或 `ui/inspector/` 代码发生未捕获运行时异常、内部生成产物违反自身契约、宿主沙箱系统调用兼容性故障或状态图节点包围盒几何碰撞时，才进入本地脱敏流程。
- **严禁触发**：在您的业务仓库中检出的理解缺口（`GAP`）、架构漂移（`DRIFT`）、Mini-TLC 不变量反例、硬化门禁红灯拦截以及命令行输入校验错误，均属于正常本地治理结论，**绝不作为问题上报**。

## 2. 零大模型参与的确定性物理脱敏承诺

- **纯白名单重构**：所有报告均由本地 Python 标准库确定性规则按严格白名单组装，绝不使用大语言模型改写报错日志。
- **彻底剥离私有信息**：物理丢弃异常实例原始自由文本消息 `str(exc)`、目标仓库绝对与相对文件路径、机器用户名、主机名、环境变量、Git 远端地址、源代码片段以及全部业务自然语言描述（`name` / `summary` / `statement` / `evidenceRefs`）。
- **单向匿名拓扑重映射**：若故障关联状态机拓扑切片，模块、状态、事件、守卫、不变量标识符一律单向重命名为 `M1..Mn`、`S1..Sn`、`E1..En`、`G1..Gn`、`I1..In`，仅保留嵌套层级与有限状态枚举。
- **发送前二次反向熔断**：外发或落盘前对待发送全文执行二次反向扫描（比对目标仓路径词元表、机器用户名/主机名、原始业务标识符与常见凭据/高熵密钥特征）；但凡检出 **1 处**残留立即触发硬熔断并销毁外发请求。

## 3. 外发渠道透明与双挡控制模式

- **零黑盒遥测后端**：本项目不设任何中心化遥测收集服务器或静默心跳埋点；外发仅复用您本机公开可审计的 GitHub CLI（`gh`）向开源上游仓库提交公开 Issue（提交前自动按 `bw-fault:<12hex>` 指纹查重防刷屏），断网或未登录 `gh` 时自动降级保存至本地 `.boundwright/feedback/outbox/`（默认已被 `.gitignore` 忽略）。
- **可选授权挡位**：
  1. `preview-confirm`（推荐）：每次生成脱敏报告草稿后先向您完整展示标题与正文，**唯有获得您当次明确确认后才提交**；
  2. `auto-submit`（深度共建）：载荷通过本地白名单脱敏、二次反向熔断门禁与指纹冷却/查重检查后自动提交。

## 4. 随时撤回与版本自动失效保护

- 您可随时运行一键撤回命令恢复为 `off`；企业 CI 或受控内网环境可通过环境变量 `BW_FEEDBACK_FORCE_OFF=1` 全局硬锁关闭。
- 当本同意条款主版本号升级（如升至 `2.0`）时，历史旧版本授权将自动失效回退至阻断外发，直至您重新审阅并显式确认新版本条款。

---

[返回中文条款](#开源脱敏诊断反馈同意条款版本-10) | Back to Chinese

# Open-Source Scrubbed Diagnostic Feedback Consent Terms (Version `1.0`)

Before enabling the open-source diagnostic feedback capability of `boundwright`, please review each of the following privacy and security commitments. **This feature is strictly off (`off`) by default, and no external query or issue-submission request will ever be initiated without your explicit opt-in consent.**

## 1. Trigger Scope (Internal Faults of This Tool Only)

- **Permitted triggers**: The local scrubbing flow is entered only when `boundwright`'s own `assets/` or `ui/inspector/` code raises an uncaught runtime exception, an internally generated artifact violates its own contract, a host-sandbox system-call compatibility fault occurs, or a state-diagram node bounding-box geometry collision is detected.
- **Forbidden triggers**: Understanding gaps (`GAP`), architecture drift (`DRIFT`), Mini-TLC invariant counterexamples, hardening-gate red-light interceptions, and command-line input validation errors detected in your business repository are all normal local governance outcomes and **are never reported as issues**.

## 2. Commitment to Deterministic Physical Scrubbing with Zero LLM Involvement

- **Pure whitelist reconstruction**: Every report is assembled deterministically by local Python standard-library rules under a strict whitelist; no large language model is ever used to rewrite error logs.
- **Complete removal of private information**: The exception instance's raw free-text message `str(exc)`, absolute and relative file paths of the target repository, machine user name, host name, environment variables, Git remote URLs, source code fragments, and all business natural-language descriptions (`name` / `summary` / `statement` / `evidenceRefs`) are physically discarded.
- **One-way anonymized topology remapping**: If the fault is associated with a state-machine topology slice, all module, state, event, guard, and invariant identifiers are one-way renamed to `M1..Mn`, `S1..Sn`, `E1..En`, `G1..Gn`, and `I1..In`, retaining only nesting levels and finite state enumerations.
- **Second reverse circuit breaker before sending**: Before any report is sent or written to disk, the full outbound text is scanned a second time in reverse (against the target-repository path token table, machine user name/host name, original business identifiers, and common credential/high-entropy key signatures); if even **1** residual hit is detected, a hard circuit break is triggered immediately and the outbound request is destroyed.

## 3. Transparent Outbound Channel and Dual-Mode Control

- **Zero black-box telemetry backend**: This project operates no centralized telemetry collection server and no silent heartbeat tracking; outbound transmission only reuses the publicly auditable GitHub CLI (`gh`) on your own machine to file public Issues against the open-source upstream repository (automatically deduplicated by the `bw-fault:<12hex>` fingerprint before submission to prevent flooding). When offline or when `gh` is not logged in, the report automatically falls back to the local `.boundwright/feedback/outbox/` directory (already ignored by `.gitignore` by default).
- **Optional authorization modes**:
  1. `preview-confirm` (recommended): after each scrubbed report draft is generated, the full title and body are shown to you first, and **the report is submitted only after your explicit confirmation for that specific instance**;
  2. `auto-submit` (deep co-building): the payload is submitted automatically after passing local whitelist scrubbing, the second reverse circuit-breaker gate, and fingerprint cooldown/deduplication checks.

## 4. Revocation at Any Time and Automatic Version Expiry Protection

- You may run the one-click revocation command at any time to return to `off`; enterprise CI or controlled intranet environments can hard-lock the feature globally via the environment variable `BW_FEEDBACK_FORCE_OFF=1`.
- When the major version number of these consent terms is upgraded (e.g., to `2.0`), all historical authorizations under older versions automatically expire and fall back to blocking outbound transmission, until you re-review and explicitly confirm the new version of the terms.
