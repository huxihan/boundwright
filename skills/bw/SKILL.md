---
name: bw
description: Boundwright（筑界）阶段感知顶层总控入口。当用户调用 /bw、发送 /bw apply <intent-id>，或希望理解存量代码、开展单模块极速破冰、打开交互式 Statechart 蓝图（bw serve / MCP App）、执行受控需求变更与最小回归路由（bw route）时激活。
---

# Boundwright（筑界）顶层阶段感知总控规程（`bw`）

本技能是模块 1–5、交互式蓝图协同与脱敏诊断反馈的唯一顶层导航入口。**核心纪律：先探针定阶段，再按需单步渐进披露，严禁在会话初始一次性全量读取全部 6 份底层模块 `SKILL.md`。**

## 第一步（强制）：识别意图单或运行确定性工作区状态探针

1. **若用户输入包含 `/bw apply <intent-id>`（如 `ACT-0001`）**：立即先在目标仓库根目录运行：
   ```sh
   bw apply <intent-id> --workspace . --json
   ```
   若返回 `blocked-baseline`（当前 Git 分支或源码提交与意图单基准不一致），**立即停手**向用户报告差异，询问切换回原分支或经确认附加 `--rebind-baseline`；严禁跨分支盲改！
2. **其余常规调用**：第一时间执行确定性状态探针：
   ```sh
   bw status --workspace . --json
   ```
   > 若宿主 `PATH` 尚未安装全局 `bw`，依次回退尝试 `uvx --from boundwright bw status --workspace . --json`（或源码环境 `python3 -m boundwright status --workspace . --json`），也可执行 `bw bootstrap --workspace . --auto-host` 完成非破坏性自举挂载。

读取返回的 `stage`、`activeModules`、`blackBoxModules`、`hasSourceDrift`、`hasStaleGovernance` 与 `recommendedNext`，进入下方**唯一对应分支**。

## 第二步：阶段 × 意图渐进披露路由表

**每次仅允许 `read_file` 当前步骤所需的 1 份底层子模块规程**，完成该阶段交付后再进入下一阶段：

0. **受控执行蓝图意图单（`bw apply <intent-id>` 校验通过后）**
   - `scope-quickstart`：已自动落盘 `.boundwright/quickstart/request.json`，直接衔接下方第 1 条极速破冰链路；
   - `clarify-understanding`：已自动将负责人对 `ORPHAN_IMPL`（存量无主实现）的采纳/修正/清理拍板回写模型并重算蓝图快照；
   - `approve-and-harden` / `implement-solutions`：严格读取返回的 `executionPacketPath`（限定在 `allowedPaths` 白名单内修改，严禁触碰 `L0` `protectedPaths` 黑盒禁区），按需读取 [仓库硬化规程](../../assets/repo-hardening/SKILL.md) 完成编码、`bw route` 最小回归与 `bw record-run`，刷新蓝图快照后执行 `bw apply <intent-id> --complete --workspace .` 封存转绿战报。

1. **单模块极速破冰（首次接入存量仓库默认推荐，`stage == "uninitialized"` 或 `"quickstart-ready"`）**
   - 若尚未生成 `.boundwright/quickstart/request.json`：先确认用户拟聚焦的 **1 个业务子目录**，执行 `bw quickstart --focus <subpath> --workspace .`（其余兄弟业务目录自动归入 `scope.peripheral` 并在后续封为 `L0` 外围黑盒保护区）。
   - 随后按单模块紧凑范围依次渐进加载：
     1. 读 [仓库调查规程](../../assets/repository-investigation/SKILL.md)：按聚焦范围与紧凑预算完成只读取证；
     2. 读 [系统理解与校对规程](../../assets/system-understanding/SKILL.md) 与 [标准化理解模型规程](../../assets/understanding-model/SKILL.md)：建立单轨 `3.0` 模型，对缺少需求锚点的存量函数聚类生成候选业务意图推断供负责人三选一拍板；
     3. 读 [蓝图表达规程](../../assets/document-expression/SKILL.md)：生成含「项目理解」首屏（先需求后实现）的双轨蓝图，运行 `bw serve --workspace .`（或 `bw open --workspace .`）供用户交互审阅与拍板；
     4. 读 [仓库硬化规程](../../assets/repo-hardening/SKILL.md)：运行 `bw plan`、`bw record-run` 与 `bw verify --workspace . --require-runtime`，锁死最小回归与 `L0` 越界拦截。

2. **全仓冷启动建图或中断点接续**
   - `uninitialized`（明确要求全仓盘点）：仅读 [仓库调查规程](../../assets/repository-investigation/SKILL.md)；
   - `investigated`：仅读 [系统理解与校对规程](../../assets/system-understanding/SKILL.md)；
   - `understanding-draft`：仅读 [标准化理解模型规程](../../assets/understanding-model/SKILL.md)；
   - `modeled-v3` / `blueprint-pending-approval` / `stale-needs-review`：仅读 [蓝图表达规程](../../assets/document-expression/SKILL.md)，启动 `bw serve --workspace .` 引导用户在蓝图台审阅并拍板；
   - `approved-pending-hardening`：仅读 [仓库硬化规程](../../assets/repo-hardening/SKILL.md)，完成 `bw plan` 与 `bw record-run`。

3. **已硬化仓库增量需求评估与最小回归（`stage == "hardened-clean"` 或 `"hardened-needs-route"`）**
   - **禁止重复启动全仓冷启动调查提问**。
   - 若涉及状态迁移、守卫条件或跨模块契约变化：先读 [蓝图表达规程](../../assets/document-expression/SKILL.md) 导出 `change-control-packet.json`，再读 [仓库硬化规程](../../assets/repo-hardening/SKILL.md) 执行受控编码、`bw route`、`bw record-run` 与 `bw verify --require-runtime`；
   - 若仅修改受控模块内部实现且状态契约不变：直接读 [仓库硬化规程](../../assets/repo-hardening/SKILL.md)，通过 `bw route --workspace .` 跑通最小回归并刷新回执。

4. **纯实现重构证据重锚定（`hasSourceDrift == true` 且业务断言/守卫零变化）**
   - 仅读 [标准化理解模型规程](../../assets/understanding-model/SKILL.md) 调用 `reanchor_evidence` 平移代码行号或路径并保留负责人原确认，随后刷新蓝图并执行 `bw record-run --workspace .`。

5. **脱敏诊断反馈授权管理或工具内部异常上报**
   - 仅读 [脱敏诊断反馈规程](../../assets/issue-feedback/SKILL.md)，使用 `bw feedback terms/status/grant/revoke/report`。

## 常用确定性 CLI 速查

| 目标 | 命令 |
| --- | --- |
| 一键自举挂载并注册当前仓库 | `bw bootstrap --workspace . --auto-host` |
| 启动/复用本机实时交互式蓝图守护服务 | `bw serve --workspace .` |
| 受控执行蓝图结构化意图单 | `bw apply <intent-id> --workspace .` |
| 导出零外部请求单文件离线 HTML | `bw export-html --workspace .` |
| 10 分钟单模块破冰初始化 | `bw quickstart --focus <dir> --workspace .` |
| 计算最小必跑回归并采集实跑回执 | `bw route --workspace . && bw record-run --workspace . && bw verify --workspace . --require-runtime` |
