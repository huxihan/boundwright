中文 | [English](investigation.en.md)

# 调查包契约 1.0

所有 JSON 为 UTF-8。下表所有字段必填，除非注明可选；集合即使为空也保留。
未知标量统一使用 `{"value": null, "reason": "具体原因", "refs": []}`；已知值同结构，reason 可为空。
时间为带时区 ISO 8601；标识为非空字符串，在系列内分配后不可复用。相对路径使用 `/`，禁止绝对路径、空组件、`.`、`..`、反斜杠。根路径只表示本地绑定，不授予访问权限。

## 请求

| 对象 | 字段与类型 |
| --- | --- |
| request | requestId、goal（字符串）；goalSource（user/default）；roots（根数组）；scope（范围）；context（来源数组）；policy；previous（未知值结构，值为前包定位或 null）；followup（问题数组） |
| root | rootId、path（绝对路径字符串）；projects（组成项目字符串数组，根项目用 `.`）；git（未知值结构，值为提交、分支、工作区状态的对象） |
| scope | declared、peripheral、excluded、focus、actual（字符串数组，路径项含 rootId 前缀；actual 只在包中代表实际范围） |
| policy | outputRoot（绝对路径）；authorizationSource（用户/宿主授权说明）；ignore（git/host/conservative）；sensitiveRules（字符串数组）；links（reject）；budgets（见下）；capabilities（字符串数组）；extraActions（已有授权动作数组） |
| budgets | candidates=2000、perFileBytes=131072、totalBytes=2097152、visibleBytes=16384、toolCalls=120、activeSeconds=900（正数，可显式覆盖） |
| followup | requestId、question、desiredObservation、priority（high/normal/low）；itemRefs、gapRefs（id 数组）；candidates（rootId/path 对象数组） |

## 包

| 对象 | 字段与类型 |
| --- | --- |
| 顶层 | investigation、request、roots、scope、materials、observations、leads、items、technicalProfile、context、gaps、discrepancies、coverage、diagnostics、handoff、idRegistry；tentativeInterpretations 可选 |
| investigation | contractVersion（固定 "1.0"）、seriesId、id、requestId、goal、startedAt、endedAt（字符串）；round（从 1 开始整数）；previous（未知值结构）；status（draft/finalized）；result（draft 时 null，finalized 时 completed/partial/failed）；resultReasons（非空字符串数组）；rootMappings 可选（rootId、previousPath、path 数组，显式搬迁轨迹） |
| material | id、rootId、path、discoveredBy（字符串）；type（code/config/schema/test-definition/runtime-record/documentation）；readState（unread/fragment/full/skipped/unknown）；reads（读取数组） |
| read | readId；round（原读取轮次）；originRound（不可更改，等于 round）；requestedRange、visibleRange（起止行数组，一基闭区间；空文本用 []）；readAt；digest（SHA-256 十六进制，不能含秘密）；digestScope（fragment/full）；processedBytes、visibleBytes（未知值结构）；truncated、confirmedVisible（布尔）；validity（current/not-revalidated/stale/changed-during-read）；reason（字符串） |
| observation | id、statement、scope（非空字符串）；readRefs（非空 readId 数组）；validity（current/not-revalidated/stale） |
| lead | id、reason、target、question（字符串）；refs（来源 id 数组，可空表示发现线索）；status（open/resolved/deferred）；observationRefs（观察 id 数组） |
| item | id、category（entry/condition/state/write/side-effect/failure/config/connection）；statement；observationRefs、leadRefs、relatedItemRefs、untraced（数组）；validity |
| context 条目 | id、kind（user-report/plan/document-claim/external-background）；source、date、statement（字符串）；representation（original/summary）；confirmation（reported/confirmed/unknown）；readRefs（文档声明非空）；url、applicableVersion（未知值结构，仅外部背景必填） |
| gap / discrepancy | id、question、goal、impact、next（非空字符串）；itemRefs、refs、resolutionRefs（id 数组）；status（open/resolved/deferred）；blocking（布尔）。差异 refs 至少两个；resolved 必须有 resolutionRefs |
| tentativeInterpretation | id、statement；refs（非空依据 id 数组）；counterexamples、unknowns（字符串数组，至少一项）；validity。不表示模块 2 认可 |
| coverage | budgets；processedBytes、visibleBytes、candidateCount、toolCalls、activeSeconds（未知值结构）；currentReadIds（本轮 readId 数组）；excluded、limitations（字符串数组）；snapshot（必须为 non-atomic） |
| diagnostic | id、code、reason、affectedGoal（非空字符串）；severity（info/limitation/error）；不得输出秘密或敏感路径 |
| handoff | observationRefs、itemRefs、blockingGapRefs、nonBlockingGapRefs（id 数组）；next（字符串数组）；responses（响应数组）；checks（mechanical/host/independent 三层）；不授权模块 2–5 |
| response | requestId；status（processed/partial/unprocessed）；observationRefs（本轮新增观察 id）；reason（非空字符串）；processed 必须有观察依据 |
| check | status（passed/failed/not-run）；source、date、reason（非空字符串） |
| idRegistry | 所有已分配对象及读取 id 的字符串数组，包括已删除对象。后轮保留全集，分配新 id 不依赖路径/行号/摘要 |

## 基础画像

technicalProfile 包含 facets 和 entries 数组。facets 对每个 rootId 的每个 project 必须各有 environment/dependency/selection/middleware 四类记录：rootId、project、category、status（investigated/not-found/not-investigated/not-applicable）、scope、refs（依据 id 数组）、reason。investigated 必须有依据。not-investigated 是受限结果，不能 completed。

entries 每项必填：id、category（同上）、name、rootId、project、environment（未知值结构）、versions、adoption、evidenceRefs、usage、planning、rationale、dependency、itemRefs、leadRefs、gapRefs、validity。

- versions：declaredConstraint、lockedVersions、runtimeVersions 各为未知值结构数组；每个已知值必须有来源 refs，运行版本值含环境与记录时间。
- adoption：数组，各项 status（candidate/declared/integrated/runtime-recorded/unknown）、environment、date（未知值结构）、refs；外部背景不能作为项目采用依据。
- usage、planning、rationale：各自独立的未知值结构，已知值必须有 refs；无历史来源的理由必须未知。
- dependency：depth（direct/transitive/summary/unknown）、role（runtime/development/build/optional/unknown）、selectionReason、omissions（字符串）。仅锁文件传递依赖可汇总，关键依赖单列。

## 引用与结果

所有 refs 指向本包中的对象或 readId；包不能依赖 previous 隐藏加载来源。观察仅引用 confirmedVisible=true 的读取。历史记录保留 round/originRound；coverage.currentReadIds 必须且仅包含本轮读取。读取 stale/changed-during-read 时，所有传递依赖对象必须 stale；历史未复查依据传播 not-revalidated。失效对象不得列入 handoff 有效集合。复查生成新 readId，不改写历史读取内容。

draft 不具有终结结果。finalized 的 completed 只代表声明目标完成；任何预算/能力限制、读取错误、关键画像未调查或阻断缺口均不能 completed。无可信范围或无足够材料解释既有行为时 failed；安全有效部分可保留为 partial。空目录初查可 completed，但不得编造实现。

纯包校验只读给定 JSON，不扫描目标根，不证明文字语义或授权真实。实际引用复核由有预算的 IO 工具单独完成。宿主输出截断后不得直接确认整条回执可见，需重新建立可核对片段。

## 规格对照与调用

| 规格 | 契约位置 |
| --- | --- |
| repository-investigation 请求/基准/范围 | request、roots、scope、policy |
| 忽略/路径/敏感/只读/预算 | policy、coverage、diagnostics；实际边界由 IO 执行 |
| 目标材料/结果 | materials、items、gaps、investigation |
| investigation-evidence 版本/稳定标识/读取/来源 | investigation、idRegistry、materials.reads、context、observations |
| 差异/过期/补查/分层交接 | discrepancies、validity、followup、responses、checks |
| technical-profile 四面/环境/版本/依赖/规划/外部核查 | technicalProfile、context、gaps |

示例全部是合成材料，不是项目调查结果。调用：

```sh
python3 assets/repository-investigation/scripts/validate_investigation.py assets/repository-investigation/contracts/examples/minimal.json
python3 -m unittest discover -s tests/repository-investigation
```

## 本轮、系列结果与持久会话

持久会话入口统一输出 `contractVersion="1.0"`：investigation 新增必填 seriesResult（draft=null，finalized=completed/partial/failed），result 只判本轮request目标；seriesResult 在本轮结果之外计入系列中所有未解决的阻断缺口。gap 可选 requestIds 字符串数组；当前请求显式引用的 followup.gapRefs、requestIds 包含当前请求或 goal 等于当前目标的阻断缺口，均影响当前结果。

诊断及 technicalProfile.facets 新增必填 round，保留产生/调查轮次。旧轮诊断、旧轮未调查画像面和未用于当前交接的失效历史读取，不自动阻断当前 completed；当前限制、当前失效读取、未完成补查响应、当前阻断缺口仍会阻断。gapRefs 为追踪关系，不作为画像内容的证据依赖；真正的 readRefs、evidenceRefs、状态/版本来源及关联调查项仍传播有效性。产品 checks 独立记录，不由 result/seriesResult 自动升级。

investigation_run.py 提供持久会话：每项读取/枚举/复查前保存pending意图，返回前原子保存回执、每文件累计量、总量、调用数、候选及时间；仅保存元数据，不保存源码正文。跨进程恢复同轮继续累计，默认把进程间间隔计为主动时间，等待用户需显式pause/resume-time。若上项操作只有pending，最终统计未知：只允许recover导出draft，再以新轮接续；禁止继续同轮绕过限额。确认可见也是独立持久操作。annotate仅接受JSON字段，校验失败保留原状态；不执行宿主拼接代码。
