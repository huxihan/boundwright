中文 | [English](understanding-work.en.md)

# 系统理解工作记录契约 1.0

UTF-8 JSON，顶层 `contractVersion="1.0"`。这是模块 2 的过程记录，不是模块 3 的标准系统模型；不包含正式文档发布许可。集合即使为空也保留。未列为可选的字段均必填，标识非空且不可复用。时间为带时区 ISO 8601。工具仅检查结构、显式引用和历史，不证明解释正确、身份真实或授权来源真实。

## 字段

`U` 是 `{value, reason, sourceRefs, scope, date}`：value 为字符串或 null；未知必须说明 reason；已知必须有来源。`V` 是 `{status, reason}`，status 为 current/not-revalidated/stale/unknown，非 current 必须说明原因。current 仅表示在所写范围核对了适用性。所有 `sourceRefs` 引用本包 sources。

| 对象 | 必填字段及含义 |
| --- | --- |
| 顶层 | contractVersion；recordId（工作系列身份）；snapshotVersion（正整数）；previousVersion（初版 null，否则前版整数）；savedAt；synthetic（是否含合成角色）；project；session；inputs、sources、modules、entries、questions、decisions、freezes、revisions、impacts、moduleMappings、followups 数组；handoff；checks |
| project | id、name；goal: U（目标、服务对象和所据来源） |
| session | goal（本轮目标）、scope、activeModuleIds、round（正整数） |
| input | id（本地稳定 id）；identity: {contractVersion, seriesId, round, bundleId, digest}（原文件 SHA-256）；locator（显式文件定位，仅定位不授权）；access（accessible/inaccessible）；validity: V；goal；scope（原 scope 对象）；result、seriesResult（原结果，1.0 的系列结果为 null）；limitations；objects 数组（每项 {id, kind, validity: V}）；reason。不可访问包仅保留以前已知的元数据，不生成新观察；不兼容版本拒收 |
| source | id；kind（investigation/owner/interpretation）；actor、date、scope、statement；representation（original/summary）；synthetic；intent（report/confirm/freeze）；validity: V；inputRef（调查来源为 {inputId, objectId}，其他为 null）；sourceRefs（解释所据来源） |
| module | id、name、purpose、boundary、basis（字符串）；status（candidate/agreed/retired）；sourceRefs；codeMapping（代码单元字符串数组，只是映射）；relatedModuleIds。agreed 必须有 owner confirm/freeze 来源；retired 模块仍保留 |
| entry | id、version（正整数）；moduleId（模块 id；仅 solution/design 可为 null 表示项目级脉络，此时 relatedModuleIds 必须非空）；kind（purpose/capability/object/rule/scenario/connection/technology/plan/solution/design）；statement、scope；sourceRefs；implementation、usage、planning: U（三个独立维度）；review: {status: proposed/confirmed/disputed, sourceRefs}；validity: V；freezeRefs；relatedEntryRefs；relatedModuleIds。confirmed 必须有 owner confirm/freeze 来源 |
| question | id、question、reason、impact、neededFrom、scope、next；route（evidence/owner/both）；moduleIds、entryRefs、sourceRefs、relatedQuestionIds；answer: U；status（open/resolved/deferred）；statusReason；resolutionSourceRefs。resolved 须有已知答案和解决来源；deferred 必须有来源与暂缓理由，仍是未决 |
| decision | id、statement、reason、scope、date；questionIds、entryRefs、sourceRefs（非空） |
| freeze | id、entryRefs（非空，精确版本）、confirmationRef（owner、intent=freeze）、date、scope、limitations、sourceRefs（依据）。条目 freezeRefs 与本表双向一致；确认仅针对明确展示的 entryRefs，不从普通认可推断 |
| revision | id、beforeRefs、afterRefs、sourceRefs（均非空）；reason；impactRefs（impacts id）。旧条目保留，新版必须同 id 且版本递增；不继承冻结 |
| impact | id、entryRefs（包括受影响依赖）、sourceRefs、reason；status（review/resolved）；resolutionSourceRefs。review 即需复核，冻结基准不被删除；resolved 须有解决依据 |
| moduleMapping | id；kind（rename/split/merge）；fromIds、toIds、entryRefs、questionIds、sourceRefs；reason、date；previousNames（改名前的名字数组）。拆合创建新模块 id，旧模块 retired；归属改变通过条目修订表达，冻结仍指旧版本 |
| followup | id、questionId、inputId、request（模块 1 QUESTION 原结构）、responseInputId（未返回 null）、response（未返回 null，否则模块 1 response 原结构）。questionId 是本地关联，不混入 request.itemRefs/gapRefs；响应关联核对包摘要及完整原请求正文，历史重放不改正文或冒称新调查 |
| handoff | scope、next、limitations（字符串数组）。摘要从本包生成，不增加事实 |
| checks | mechanical、host、independent 各 {status: passed/failed/not-run, source, date, reason}。产品三层状态独立，不由输入包结果继承 |

条目引用统一为 `id@version`，id 只允许字母、数字、`_`、`-`，版本从 1 递增。历史条目全部保留；当前条目为同 id 的最高版本。source、freeze、revision、impact 等事件 id 在整个系列唯一。不能仅以观察 id 或绝对路径识别外部来源：必须同时绑定 input.identity 和 objectId。导入器保留整个对象索引和对象有效性；读取引用包并不重验原仓库。

业务模块的说明由 `modules` 及其理解条目组成。可单独阅读的跨模块关联使用 `kind=connection`，在 `statement` 和 `scope` 中说明触发条件、参与方责任与结果。`relatedModuleIds` 和 `relatedEntryRefs` 用于定位有关模块、规则及来源。

### 设计脉络条目

「需求 → 方案 → 设计」脉络中，需求沿用模块 `purpose` 与 `kind=purpose` 条目；`kind=solution` 记录选用的解决思路与核心取舍，`kind=design` 记录边界、关键状态或守卫为何如此设置。两类条目可为项目级（`moduleId=null`，以 `relatedModuleIds` 列出涉及模块）或模块级。

- 仓库文档、架构决策记录与源码意图标注只作为文档声称：以 `investigation` 来源记入，`review.status=proposed`。
- 无线索时由 AI 依据已调查实现推演：以 `interpretation` 来源（`sourceRefs` 指向所据调查来源）记入，`review.status=proposed`，与无主实现推断一致。
- 文档与实现冲突：两条同 kind 条目（一条文档声称、一条实现观察）以 `relatedEntryRefs` 互指，并由一个 `route=both` 的 `question` 关联；负责人判定后写入 `decision`，过期一方的来源 `validity.status=stale` 并说明原因，原来源与条目保留不删除。
- 未答复的项保持 `proposed` 与 `open` 问题，交接时不得记为已确认。

## 保存与变化

授权输出根和工作目录由调用者显式提供，不从 input.locator 或原调查根推断。输出拒绝链接和路径越界；单写入锁、expected-version 与输入快照基准检查、完整快照校验、SHA-256 绑定指针。先持久新快照，再原子更新 CURRENT.json；旧版和孤立快照保留，不自动采用临时文件。版本号允许中断留下空洞。加载报告最后已提交版本，写失败不能声称回答已保存。macOS/POSIX 是当前验证范围。

历史来源与条目不能覆盖；历史条目的冻结引用和校对元数据可更新，但原校对来源不能删除；内容、适用范围和实现/使用/规划值改变必须修订版本。修订必须记录前后关系。影响只沿显式 relatedEntryRefs 传播，无法穷尽的关系写入 handoff.limitations。模块改名保留 id，拆合保存 mapping、问题原关联与新关联、冻结旧基准。摘要含版本及快照摘要，过期可重建。

## 规格字段对照

| 规格要求 | 字段/规程 |
| --- | --- |
| system-understanding 接收范围、粗略理解、共同拟定模块 | inputs；project.goal；modules.status/basis/codeMapping；理解规程 |
| 现状与规划、业务与技术关系、跨模块场景 | entries 三维 U、kind、relatedModuleIds/relatedEntryRefs；来源独立，不把配置当生产事实 |
| 定向补查 | questions.route、followups；模块 1 原 QUESTION/response，宿主另行授权调用 |
| owner-review 解释后提问、渐进深化、分流和复用 | questions 原因/影响/route/answer/关联；校对规程 |
| 未知、暂缓、本轮不等于结束 | U.reason、question.status/next、handoff.scope/limitations、checks |
| 局部冻结、普通认可、纠正及变化 | review、freezes 精确版本及 owner 来源、revisions、impacts |
| understanding-records 独立接续、状态和来源 | project/session/modules/entries/sources；版本绑定 overview/handoff |
| 问题决策轨迹、拆合历史 | questions/decisions/revisions/moduleMappings，不删除历史对象 |
| 恢复边界、摘要限制、分层验收 | snapshotVersion/previousVersion、CURRENT.json、handoff/checks |

`contracts/examples/` 全部是合成示例，不能作为真实负责人回答或真实系统实现证据。具体保存、恢复和补查操作见 [storage.md](../references/storage.md) 与 [investigation.md](../references/investigation.md)。
