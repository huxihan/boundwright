# 脱敏诊断反馈契约（单轨 1.0）

> **English**: For the English version, see [feedback.en.md](feedback.en.md).

`issue-feedback` 模块作为横切五模块脚手架的可选开源共建支撑组件，保持五模块核心定标与硬化契约零污染，全部本地校验、分流、脱敏与回归导入脚本 **100% 基于 Python 3 标准库且运行于无网络标准沙箱内**。

同意条款原文见 [terms.md](terms.md)，匿名最小拓扑复现包示例见 [minimal-repro.json](examples/minimal-repro.json)。

## 1. 本地受控目录布局（`.boundwright/feedback/`）

工作区运行时状态统一存放于 `<workspace>/.boundwright/feedback/`（默认列入 `.gitignore`，不污染业务仓库 Git 历史），全程采用 `dir_fd + O_NOFOLLOW` 防符号链接原子写：

```text
.boundwright/feedback/
  consent.json                 条款版本绑定的显式授权状态（缺失时默认等效为 off）
  reported-cache.json          同指纹本地冷却窗口记录（默认冷却 7 天）
  outbox/
    fault-<12hex>.md           断网、未登录 gh 或待人工确认时的本地已脱敏报告草稿
```

## 2. 双挡授权记录契约（`consent`）

| 字段 | 类型与契约约束 |
| --- | --- |
| `contractVersion` | 固定为 `"1.0"` |
| `mode` | `"off" \| "preview-confirm" \| "auto-submit"`（初始未配置默认等效 `"off"`） |
| `explicitlyAgreed` | `bool`；当 `mode != "off"` 时 MUST 为 `true` |
| `termsVersion` | 字符串（格式 `<major>.<minor>`，当前为 `"1.0"`）或 `null`（仅限从未授权或撤回态） |
| `termsSha256` | 64 位小写十六进制 SHA-256（绑定所勾选条款模板摘要）或 `null` |
| `consentedAt` | 带时区 ISO 8601 时间戳或 `null` |
| `updatedAt` | 带时区 ISO 8601 时间戳 |
| `targetRepo` | `<owner>/<repo>` 格式字符串（默认 `"huxihan/boundwright"`） |

**强制覆盖与失效判定优先级**：
1. 环境变量 `BW_FEEDBACK_FORCE_OFF=1`激活时，无条件判定有效模式为 `"off"`；
2. `consent.json` 不存在、`mode == "off"` 或 `explicitlyAgreed != true` 时，有效模式为 `"off"`；
3. `termsVersion` 主版本号 `< REQUIRED_TERMS_MAJOR`（当前为 `1`）时，旧授权自动失效，有效模式回退为 `"off"`。

## 3. 故障分流契约（`fault_classifier`）

- **`TOOL_INTERNAL_FAULT`（允许进入本地脱敏流）**：
  - `uncaught-runtime-exception`（`BW_INTERNAL_EXCEPTION`）：本工具 `assets/` 或 `ui/inspector/` 内部代码抛出的未捕获标准运行时异常（`KeyError`、`IndexError`、`TypeError`、`ZeroDivisionError`、`AssertionError` 等）；
  - `contract-self-check-failure`（`BW_CONTRACT_SELF_CHECK`）：工具内部生成产物未能通过自身下游契约校验器自检；
  - `layout-geometry-collision`（`BW_LAYOUT_COLLISION`）：生成的静态 SVG 或离线把关台节点出现 `NaN`/`Infinity` 坐标或同级节点包围盒重叠；
  - `sandbox-io-incompatibility`（`BW_SANDBOX_IO`）：工具内部受控目录同步触发非预期的宿主沙箱系统调用兼容性异常。
- **`USER_OR_DOMAIN_OUTCOME`（机械阻断进入反馈流）**：
  - 目标业务仓库检出的 `GAP`、`DRIFT`、`PLAN`、`UNHANDLED_GAP`、Mini-TLC 不变量反例、双粒度棘轮超标或 Default-Deny 越界红灯；
  - 用户输入格式错误、缺失参数或违反输入契约抛出的 `ModelError` / `HardeningError` / `StoreError`；
  - 责任栈帧完全位于外部业务代码而非本工具目录的异常。

## 4. 稳定故障指纹规范

对五元组 `[tool_version_major, entry_rel_path, entry_func, exception_type, error_code]` 执行紧凑 UTF-8 JSON 编码后计算 SHA-256 前 12 位小写十六进制：

```text
bw-fault:<12hex>
```

该指纹同时写入 Issue 标题前缀 `[bw-fault:<12hex>]`、正文摘要表以及 `bw-repro` 数据块顶层 `fingerprint` 字段。

## 5. 匿名最小拓扑复现包契约（`bw-repro`）

严格采用白名单闭合字典结构，任何未知字段、路径遍历片段、非匿名标识符或非有限枚举值一律拒绝：

| 路径 | 类型与白名单约束 |
| --- | --- |
| `schema` | 固定为 `"bw-repro"` |
| `contractVersion` | 固定为 `"1.0"` |
| `fingerprint` | 匹配 `^bw-fault:[0-9a-f]{12}$`，且与 `fault` 五元组重算指纹一致 |
| `fault.category` | `"uncaught-runtime-exception" \| "contract-self-check-failure" \| "layout-geometry-collision" \| "sandbox-io-incompatibility"` |
| `fault.errorCode` | `"BW_INTERNAL_EXCEPTION" \| "BW_CONTRACT_SELF_CHECK" \| "BW_LAYOUT_COLLISION" \| "BW_SANDBOX_IO"` |
| `fault.entryRelPath` | 匹配 `^(boundwright\|assets\|ui/inspector)/[A-Za-z0-9_./-]+\.(py\|ts\|tsx\|js\|mjs\|cjs\|html)$`，严禁包含 `..` |
| `fault.entryFunc` | 安全函数标识符 `^[A-Za-z_<][A-Za-z0-9_.<>]{0,80}$` |
| `fault.exceptionType` | 标准异常类名 `^[A-Za-z_][A-Za-z0-9_]{0,60}$`（严禁附带 `str(exc)` 消息文本） |
| `fault.operator` | `null` 或预定义算子名 `^[A-Za-z0-9_.-]{1,80}$` |
| `fault.frames[]` | 仅限本工具内部栈帧 `{relPath, line, func}`，不含源码行文本与局部变量 |
| `environment` | `{os, pythonVersion, nodeMajor, toolVersion, toolCommit}` 最小宿主版本摘要 |
| `topology.modules[]` | `[{id}]`，`id` 严格匹配 `^M[1-9]\d*$` |
| `topology.stateMachines[]` | 匿名状态机数组：所有模块/状态/事件/守卫/不变量引用严格匹配 `^(M\|S\|E\|G\|I)[1-9]\d*$`；仅保留 `parentStateId`、状态 `kind`（`initial/normal/compound/final/terminal`）、迁移 `kind`（`allowed/forbidden`）、`diagnosticStatus`（`VERIFIED/PLAN/DRIFT/GAP/null`）与不变量 `kind` |
| `topology.metrics` | 数值型规模指标 `{moduleCount, stateCount, eventCount, transitionCount, guardCount, invariantCount, maxNestingDepth}` |

## 6. 示例校验命令

```sh
python3 assets/issue-feedback/scripts/validate_feedback.py assets/issue-feedback/contracts/examples/minimal-repro.json
```
