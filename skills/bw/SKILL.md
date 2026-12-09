---
name: bw
description: Boundwright阶段感知顶层总控入口。当用户调用 /bw、发送 /bw clarify [模块…]、/bw workpack <name> 或 /bw apply <intent-id>，或希望理解存量代码、对齐设计脉络、开展单模块极速破冰、打开Boundwright操作台（bw serve / MCP App）、推进工作包与最小回归路由（bw route）时激活。Activate for /bw, /bw clarify [modules], /bw workpack <name>, or /bw apply <intent-id>, or when the user wants to understand a legacy codebase, align design rationale, run a single-module quickstart, open the Boundwright workbench (bw serve / MCP App), or advance workpacks with minimal regression routing (bw route).
---

> 中文 | [English](SKILL.en.md)
>
> **语言 / Language**：显式语言要求优先；否则跟随用户当前消息语言。For English, read and follow [SKILL.en.md](SKILL.en.md) instead of the Chinese body below. Load only one language version; if an English version is unavailable, fall back to this Chinese file.

# Boundwright顶层阶段感知总控规程（`bw`）

本技能是模块 1–5、Boundwright操作台（全景蓝图 + 演进看板）与脱敏诊断反馈的唯一顶层导航入口。**核心纪律：先探针定阶段，再按需单步渐进披露，严禁在会话初始一次性全量读取全部 6 份底层模块 `SKILL.md`。**

## 第一步（强制）：识别工作包 / 意图单或运行确定性工作区状态探针

用户明确要求创建工作包时，先读取[工作包创建规程](../bw-workpack/SKILL.md)。

1. **若用户输入包含 `/bw clarify [模块…]`**：立即在目标仓库根目录运行：
   ```sh
   bw rationale list --pending --workspace . --json
   ```
   （若用户指定了模块 ID，附加 `--module <id>`），直接进入下方「设计脉络 AI 主导对齐规程」，**全程严禁修改任何业务仓库文件**！
2. **若用户输入包含 `/bw workpack <name>`**：立即先在目标仓库根目录运行：
   ```sh
   bw workpack show <name> --workspace . --json
   ```
   读取返回的 `stage`（`assess` / `spec` / `build` / `verify` / `done`）、`track`（`standard` / `escaped` / `cohesive` / `solidify`）、`kind`、`fixMode`（`standard` / `escaped` / `post-hoc`）、`adapter`（`openspec` / `builtin`）、`location`、`gateStatus`、`blockers`、`impactModuleIds`、`confirmedRationale`、`hygiene`、`benchmark`、`requiresBlindAudit`、`painPoint`、`attachments` 与 `relations`，严格进入下方「工作包四轨道 SDD + TDD 执行规程」，**绝不跨阶段抢跑，严禁遇门禁或白名单阻断时擅自调用 `bw workpack new` 裂变创建新工作包，也严禁在评估与规格阶段主动预加载或逐条核对模块历史 `regressionGuards` 回归防线清单（保持事前零打扰）**！
3. **若用户输入包含 `/bw apply <intent-id>`（如 `ACT-0001`）**：立即先在目标仓库根目录运行：
   ```sh
   bw apply <intent-id> --workspace . --json
   ```
   若返回 `blocked-baseline`（当前 Git 分支或源码提交与意图单基准不一致），**立即停手**向用户报告差异，询问切换回原分支或经确认附加 `--rebind-baseline`；严禁跨分支盲改！
4. **其余常规调用**：第一时间执行确定性状态探针：
   ```sh
   bw status --workspace . --json
   ```
   > 若宿主 `PATH` 尚未安装全局 `bw`，依次回退尝试 `uvx --from boundwright bw status --workspace . --json`（或源码环境 `python3 -m boundwright status --workspace . --json`），也可执行 `bw bootstrap --workspace . --auto-host` 完成非破坏性自举挂载。

读取返回的 `stage`、`activeModules`、`blackBoxModules`、`hasSourceDrift`、`hasStaleGovernance` 与 `recommendedNext`，进入下方**唯一对应分支**。

## 第二步：阶段 × 意图渐进披露路由表

**每次仅允许 `read_file` 当前步骤所需的 1 份底层子模块规程**，完成该阶段交付后再进入下一阶段：

**分析交付**：本次分析成功保存蓝图快照后，在目标仓库运行 `bw serve --workspace . --json`，用编码助手的内置浏览器工具打开返回的 `url`，使页面对用户可见，并附上该地址。内置浏览器不可用或打不开该地址时，执行 `bw serve --workspace . --browser --json`，复用服务并调用系统默认浏览器。实时服务启动失败时，改用 `bw open --workspace . --browser --json` 打开离线蓝图。若返回 `openedInBrowser: false`，提供可手动打开的地址或文件。安装、自举和仅生成调查记录的阶段无需打开页面。

0. **设计脉络 AI 主导对齐规程（`/bw clarify [模块…]`）**
   - **逐项「证据 → 判断 → 选项」提问**：基于 `bw rationale list --pending --json` 返回的待确认项，每次呈现该项的证据摘要与路径、AI 的初步判断，并给出简短选项（推测项：`确认无误 / 一句话修正 / 暂不确定`；文档与代码冲突项：并列文档声称与代码观察，给出 `以代码为准（文档过期）/ 以文档为准（代码为旧方案残留待清理）/ 一句话修正 / 暂不确定`，**冲突项禁止提供直接确认**）。
   - **仅回写明确答复**：只有在负责人在本轮对话中作出明确答复后才构造决策（`confirm / refine / adopt-doc / adopt-code / defer`），且每条决策**必须附带负责人原话 `ownerReply`**；沉默、跳过未答的项严禁擅自回写为已确认，暂缓项记 `defer`。将已答决策写入临时 JSON 后运行 `bw rationale resolve --file <decisions.json> --workspace . --json` 一次性回写理解模型并重算蓝图。
   - **定性与动刀分离（全程不改业务文件）**：对齐会话只回写 `.boundwright/` 下的工作记录、理解模型与蓝图快照，**严禁新增、修改或删除业务仓库中的任何文档或源码文件**。若本轮判定产生了过期文档或旧方案残留代码，收尾时主动询问负责人是否创建对应的清理工作包（`bw workpack new --kind fix --title "..." --module <id> --workspace .`），交由受控工作包门禁执行实际删改。

0b. **工作包四轨道 SDD + TDD 执行规程（`/bw workpack <name>`）**
   - **`assess`（影响评估 / 漏测单门禁复盘）**：结合 `painPoint` 痛点原声并按需查看 `attachments` 中的现场截图，仅编写或修订评估文档（`adapter == "builtin"` 写 `<location>/brief.md`；`adapter == "openspec"` 写 `openspec/changes/<name>/proposal.md`），明确改动目标、波及模块（用反引号标注模块 ID）、涉及状态流转与主要风险，并对照 `bw workpack show --json` 返回的 `confirmedRationale` **明确写出本次改动与所涉模块已确认方案 / 设计的符合性**（**严禁预加载历史 `regressionGuards` 列表**）。若改动意图与已确认设计相悖，**必须立即停下提示先走 `/bw clarify <模块>` 更新设计脉络并经负责人确认**；当 `fixMode == "escaped"`（真实场景漏测快车道）时，将评估与规格合并为一页精简「漏测复盘说明」（复现现象、宏观流转/契约回写 vs 代码级防线分流归类、修复与防线要点），写完后**立即停下**请用户点击「确认复盘并开工」（或运行 `bw workpack confirm <name> --gate scope --workspace .`），**仅需人工确认 1 次即直达 `build`**；常规工作包写完评估后停下等待「确认范围」。
   - **内聚演进零前置审批快车道（`track == "cohesive"`：`tune` / `refactor`）**：针对已硬化且无脉络冲突的**单个受控模块私有实现**（不涉及 `L0` 黑盒或 `publicEntryPaths`），通过 `bw workpack new --kind tune|refactor --module <id> --title "..." --workspace .` 确定性核验准入后免前置人工点击直达 `build`；若施工中触碰公开入口被 `PreToolUse` 自动升挡挂起至 `spec`，立即停下补写接口规格并请负责人确认（`bw workpack confirm <name> --gate spec --workspace .`）。
   - **`spec`（规格设计，单门禁与内聚轨自动跳过）**：对 `standard` 轨（含已升挡的原内聚轨）或需补规格的 `harden` 工作包，编写目标业务规则、流转变化、验收标准与测试先行任务清单（内置模式维护 `<location>/spec.md` 与 `<location>/tasks.md`；`adapter == "openspec"` 时可配合 `/openspec-propose` 或 `/openspec-update-change` 维护 `specs/**/spec.md`、`design.md` 与 `tasks.md`）。写完后**立即停下**等待用户点击「确认规格」（或 `bw workpack confirm <name> --gate spec --workspace .`）；若确认后再次修改规格或复盘文档，门禁会自动回退为待确认。
   - **`build`（测试与施工、快慢分工与收尾 Unslop 自检）**：若 `blockers` 含 `基准已变化` 或 `等待前置工作包`，先停手请用户同步分支或待前置工作包完成。仅在工作包允许路径内修改（`adapter == "openspec"` 时可配合 `/openspec-apply-change` 按序推进；多任务施工可按 `sddConfig.roleModels` 由主代理把关架构并在允许白名单内委派轻量执行子代理完成单测与实现）；**若遇到写前门禁拦截或需修改其他关联模块，严禁擅自调用 `bw workpack new` 裂变新工作包**，必须停下引导负责人在**当前工作包**原地增补影响范围并重确认门禁。对 `feature`、常规 `fix` 与真实漏测 `fix --escaped`，**必须先调用真实待测业务入口编写复现/失败单测并运行 `bw record-run --workspace . --workpack <name>`（或附加 `--command "<测试命令>"`）记录前置红灯回执（严禁写裸 `assert False` 伪造红灯），再修改业务代码跑通绿灯回执**；`tune` 工作包同步通过 `--metric <指标>=<数值>[单位]` 记录基线与优化实测；`harden`、`fix --post-hoc`、`tune`、`refactor` 免除前置红灯要求，以强断言单测与绿灯回执把关。若回执附带 `triggeredGuards`，按唤醒的历史原因修复并勾选 `tasks.md` `- [x]`。**收尾进入 `verify` 前必须执行减法去噪（Unslop）自检**：消除新增裸吞异常、内联无意义单次透传包装函数并拍平深层嵌套。
   - **`verify`（固化验收、对抗盲审与漏测资产入账）**：按需读 [仓库硬化规程](../../assets/repo-hardening/SKILL.md) 与 [蓝图表达规程](../../assets/document-expression/SKILL.md)，执行最小回归路由并实跑封存（`bw route --workspace . && bw record-run --workspace . --workpack <name>`）。若 `requiresBlindAudit == true`（跨模块或 `L3` 高危变更），必须先运行 `bw workpack audit <name> --export --workspace .` 导出无主会话历史污染的增量盲审包，启动**独立只读 `research` 子代理**挑刺边界场景并登记回执（`bw workpack audit <name> --verdict passed|blocked --scenario "..." --workspace .`）。若为 `fix --escaped`：宏观状态/契约遗漏回写理解模型并刷新蓝图快照；局部踩坑通过 `bw guard add --workpack <name> --module <id> --watch <path>...` 登记代码级回归防线。随后运行 `bw workpack complete <name> --workspace . --json`（`adapter == "openspec"` 归档后可衔接 `/openspec-archive-change`）。
   - **线上紧急热修事后补录路由**：若开发者已完成线上紧急热修提交，无需回退代码重走前置审批，直接运行 `bw guard add --post-hoc --module <id> --watch <path>... --test-file <file> --case <case> --scenario "..." --reason "..." --workspace .`（或立项 `bw workpack new --kind fix --post-hoc`），核验强断言并实跑通过后直接记入回归防线账本。
   - **受控执行独立意图单（`/bw apply <intent-id>`）**：`scope-quickstart` 衔接第 1 条极速破冰；`clarify-understanding` 自动回写无主实现澄清或设计脉络决策并重算蓝图；`approve-and-harden` / `implement-solutions` 限定在 `allowedPaths` 内施工，完成后执行 `bw apply <intent-id> --complete --workspace .`。

1. **单模块极速破冰（首次接入存量仓库默认推荐，`stage == "uninitialized"` 或 `"quickstart-ready"`）**
   - 若尚未生成 `.boundwright/quickstart/request.json`：先确认用户拟聚焦的 **1 个业务子目录**，执行 `bw quickstart --focus <subpath> --workspace .`（其余兄弟业务目录自动归入 `scope.peripheral` 并在后续封为 `L0` 外围黑盒保护区）。
   - 随后按单模块紧凑范围依次渐进加载：
     1. 读 [仓库调查规程](../../assets/repository-investigation/SKILL.md)：按聚焦范围与紧凑预算完成只读取证；
     2. 读 [系统理解与校对规程](../../assets/system-understanding/SKILL.md) 与 [标准化理解模型规程](../../assets/understanding-model/SKILL.md)：建立单轨标准理解模型，对缺少需求锚点的存量函数聚类生成候选业务意图推断供负责人三选一拍板；
     3. 读 [蓝图表达规程](../../assets/document-expression/SKILL.md)：生成双轨全景蓝图，按「分析交付」打开页面供用户审阅与发起工作包；
     4. 读 [仓库硬化规程](../../assets/repo-hardening/SKILL.md)：运行 `bw plan`、`bw record-run` 与 `bw verify --workspace . --require-runtime`，锁死最小回归与 `L0` 越界拦截。

2. **全仓冷启动建图或中断点接续**
   - `uninitialized`（明确要求全仓盘点）：仅读 [仓库调查规程](../../assets/repository-investigation/SKILL.md)；
   - `investigated`：仅读 [系统理解与校对规程](../../assets/system-understanding/SKILL.md)；
   - `understanding-draft`：仅读 [标准化理解模型规程](../../assets/understanding-model/SKILL.md)；
   - `modeled` / `blueprint-pending-approval` / `stale-needs-review`：仅读 [蓝图表达规程](../../assets/document-expression/SKILL.md)，按「分析交付」打开已生成的蓝图供用户审阅；
   - `approved-pending-hardening`：仅读 [仓库硬化规程](../../assets/repo-hardening/SKILL.md)，完成 `bw plan` 与 `bw record-run`。

3. **已硬化仓库增量需求评估与工作包推进（`stage == "hardened-clean"` 或 `"hardened-needs-route"`）**
   - **禁止重复启动全仓冷启动调查提问**；涉及新功能、偏差修复、模块硬化或单模块内部调优/重构（`--kind tune|refactor`）时，优先通过 `bw workpack new` 立项并按上方第 0b 条四轨道规程推进。
   - 若仅核验受控模块最小回归：直接读 [仓库硬化规程](../../assets/repo-hardening/SKILL.md)，通过 `bw route --workspace .` 跑通最小回归并刷新回执。

4. **纯实现重构证据重锚定（`hasSourceDrift == true` 且业务断言/守卫零变化）**
   - 仅读 [标准化理解模型规程](../../assets/understanding-model/SKILL.md) 调用 `reanchor_evidence` 平移代码行号或路径并保留负责人原确认，随后刷新蓝图并执行 `bw record-run --workspace .`。

5. **脱敏诊断反馈授权管理或工具内部异常上报**
   - 仅读 [脱敏诊断反馈规程](../../assets/issue-feedback/SKILL.md)，使用 `bw feedback terms/status/grant/revoke/report`。

## 常用确定性 CLI 速查

| 目标 | 命令 |
| --- | --- |
| 一键自举挂载并注册当前仓库 | `bw bootstrap --workspace . --auto-host` |
| 启动/复用本机实时Boundwright操作台服务 | `bw serve --workspace .` |
| 立项 / 查看 / 配置 / 盲审 / 验收工作包 | `bw workpack new\|list\|show\|config\|context\|confirm\|audit\|complete\|archive --workspace .`（漏测加 `--escaped`，内聚调优/重构用 `--kind tune\|refactor`） |
| 切换 SDD 适配器与同步 OpenSpec 指引 | `bw workpack config --adapter openspec --sync-openspec --sync-guidance --workspace .` |
| 登记 / 查询 / 合并 / 重锚回归防线 | `bw guard add\|list\|merge\|reanchor\|retire --workspace .`（热修补录加 `--post-hoc`） |
| 查看待确认设计脉络 / 提交对齐决策 | `bw rationale list --pending --json` / `bw rationale resolve --file <json>` |
| 记录工作包红绿测试、基准指标与回归回执 | `bw record-run --workspace . --workpack <name> [--metric <指标>=<值>]` |
| 受控执行蓝图结构化意图单 | `bw apply <intent-id> --workspace .` |
| 导出零外部请求单文件离线 HTML | `bw export-html --workspace .` |
| 10 分钟单模块破冰初始化 | `bw quickstart --focus <dir> --workspace .` |
