---
name: bw
description: Boundwright（筑界）阶段感知顶层总控入口。当用户调用 /bw，或希望理解存量代码、开展单模块极速破冰、生成 Statechart 蓝图与离线 inspector.html、执行受控需求变更与最小回归路由（bw route）时激活。
---

# Boundwright（筑界）顶层阶段感知总控规程（`bw`）

本技能是模块 1–5 与脱敏诊断反馈的唯一顶层导航入口。**核心纪律：先探针定阶段，再按需单步渐进披露，严禁在会话初始一次性全量读取全部 6 份底层模块 `SKILL.md`。**

## 第一步（强制）：运行确定性工作区状态探针

激活后，必须第一时间在目标业务仓库根目录执行确定性状态探针：

```sh
bw status --workspace . --json
```

> 若宿主 `PATH` 尚未安装全局 `bw`，依次回退尝试 `uvx --from boundwright bw status --workspace . --json`（或本机已安装源码环境下的 `python3 -m boundwright status --workspace . --json`），也可提示用户运行 `pipx install git+https://github.com/huxihan/boundwright` 完成零依赖全局安装。

读取返回的 `stage`、`activeModules`、`blackBoxModules`、`hasSourceDrift`、`hasStaleGovernance` 与 `recommendedNext`，结合用户自然语言意图进入下方**唯一对应分支**。

## 第二步：阶段 × 意图渐进披露路由表

**每次仅允许 `read_file` 当前步骤所需的 1 份底层子模块规程**，完成该阶段交付后再进入下一阶段：

1. **单模块极速破冰（首次接入存量仓库默认推荐，`stage == "uninitialized"` 或 `"quickstart-ready"`）**
   - 若尚未生成 `.boundwright/quickstart/request.json`：先询问或确认用户当前拟修改的 **1 个聚焦业务子目录**，执行 `bw quickstart --focus <subpath> --workspace .`（自动将其余兄弟业务目录归入 `scope.peripheral` 并在后续封为 `L0` 外围黑盒保护区）。
   - 随后按单模块紧凑范围依次渐进加载：
     1. 读 [仓库调查规程](../repository-investigation/SKILL.md)：严格按 `.boundwright/quickstart/request.json` 的聚焦范围与紧凑预算完成只读取证；
     2. 读 [标准化理解模型规程](../understanding-model/SKILL.md)：围绕该聚焦模块建立单轨 `3.0` 状态机与代码归属，外围模块仅登记候选边界与 `L0` 暂缓意图，向负责人发起**单轮合并把关**（模块边界 + 核心状态图风险切片 + `L1/L2` 挡位拍板）；
     3. 读 [蓝图表达规程](../document-expression/SKILL.md)：生成双轨蓝图与单文件离线 `inspector.html`，运行 `bw open --workspace .` 供用户审阅；
     4. 读 [仓库硬化规程](../repo-hardening/SKILL.md)：运行 `bw plan`、`bw record-run` 与 `bw verify --workspace . --require-runtime`，锁死本模块最小回归与外围目录越界拦截。

2. **全仓冷启动建图或中断点接续**
   - `uninitialized`（用户明确要求全仓全局盘点）：仅读 [仓库调查规程](../repository-investigation/SKILL.md)；
   - `investigated`：仅读 [系统理解与校对规程](../system-understanding/SKILL.md)；
   - `understanding-draft`：仅读 [标准化理解模型规程](../understanding-model/SKILL.md)；
   - `modeled-v3` / `blueprint-pending-approval` / `stale-needs-review`：仅读 [蓝图表达规程](../document-expression/SKILL.md)，引导用户通过 `bw open --workspace .` 审阅并完成或重签 `L0–L3` 治理挡位；
   - `approved-pending-hardening`：仅读 [仓库硬化规程](../repo-hardening/SKILL.md)，完成 `bw plan`、三层测试对账与 `bw record-run`。

3. **已硬化仓库增量需求评估与最小回归（`stage == "hardened-clean"` 或 `"hardened-needs-route"`）**
   - **禁止重复启动全仓冷启动调查提问**。
   - 若需求涉及状态迁移、守卫条件或跨模块公开契约变化：先读 [蓝图表达规程](../document-expression/SKILL.md) 计算波及闭包并导出 `change-control-packet.json`，再读 [仓库硬化规程](../repo-hardening/SKILL.md) 执行受控编码、`bw route`、`bw record-run` 与 `bw verify --require-runtime`；
   - 若仅修改受控模块内部实现且状态契约不变：直接读 [仓库硬化规程](../repo-hardening/SKILL.md)，通过 `bw route --workspace .` 跑通最小必跑原生回归命令并刷新实跑回执。

4. **纯实现重构证据重锚定（`hasSourceDrift == true` 且业务断言/守卫零变化）**
   - 仅读 [标准化理解模型规程](../understanding-model/SKILL.md) 调用 `reanchor_evidence` 平移代码行号或路径并保留负责人原确认，随后刷新蓝图并执行 `bw record-run --workspace .`。

5. **脱敏诊断反馈授权管理或工具内部异常上报**
   - 仅读 [脱敏诊断反馈规程](../issue-feedback/SKILL.md)，使用 `bw feedback terms/status/grant/revoke/report`（严守默认 `off` 与业务 `GAP`/`DRIFT`/门禁拦截零误报铁律）。

## 常用确定性 CLI 速查

| 目标 | 命令 |
| --- | --- |
| 环境与挂载自检 | `bw doctor --workspace .` |
| 3 分钟零风险靶场演练 | `bw playground --output /tmp/boundwright-playground` |
| 10 分钟单模块破冰初始化 | `bw quickstart --focus <dir> --workspace .` |
| 定位离线把关台 `inspector.html` | `bw open --workspace .` |
| 计算最小必跑回归集 | `bw route --workspace .` |
| 采集实跑回执并门禁验真 | `bw record-run --workspace . && bw verify --workspace . --require-runtime` |
