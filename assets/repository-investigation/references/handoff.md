中文 | [English](handoff.en.md)

# 局部补查与交接

接收者先校验包主版本和引用，再读取 goal、roots、scope、handoff 及相关材料；不依赖旧聊天。previous 只追溯历史，不代替包内必要记录。根在本机不可用时保留失效缺口，跨宿主必须显式重绑定，不猜路径。

在新轮 request 中给 previous 与 followup；每个问题保存 requestId、question、itemRefs、gapRefs、candidates、desiredObservation、priority。`resume_bundle` 恢复完整记录与 idRegistry；根搬迁必须显式 mappings 且新位置已在 request 授权。新根未授权的问题 unprocessed，其余问题可独立处理。使用 allocate_id，删除的 id 仍留 registry，不复用；材料按 rootId+path 匹配，重命名默认新材料，不能凭内容相似自动延续身份。

`revalidate` 使用同轮 Session 和预算重新读取旧可见范围，产生新 readId；原记录 round/originRound 不改变。变化标记 stale 并传递到观察、关联项、画像及暂定解释。没有重读的历史来源 not-revalidated，不计本轮覆盖。不保证跨文件原子快照；读取期间变化为 changed-during-read，即使摘要碰巧一样也不能宣称一致。

新增观察必须由 Agent 检查可见片段后建立；机械复查不能自动证实旧文字。补查响应 processed/partial/unprocessed，指向新观察或说明未解决原因；更新缺口 resolved 需依据，deferred 不代表解决。

终结时按预算复查关键来源，用 result_for 结合明确输入判定：空目录初查可 completed，要求解释行为但无材料 failed，截断、单文件错误、预算耗尽、关键缺项 partial。有效部分保留；阻断和非阻断 gap 分开，handoff 仅引用有效或明确未重验对象。write_round 先保留 draft，校验后发布新轮，不能覆盖旧目录。

checks 分 mechanical、host、independent，各记 passed/failed/not-run、来源、日期、原因。机械通过不证明语义或覆盖，合成例不能代替真实项目调查；撰写 Agent 自评不能代替独立使用者。summary 只摘包内目标、结果、引用与未知，不引入包外事实，不批准模块 4。

## 本轮、系列结果与持久会话入口

本轮 result 对应当前request目标，seriesResult 则反映系列所有未解决阻断缺口。旧轮诊断保留 round，gap可用requestIds关联目标；当前补查显式引用gapRefs时，该问题纳入本轮处理。无关历史缺口继续保留，不因新目标已完成而删除，也不拖住本轮 completed。真正影响当前目标、当前读取失败、未处理补查和失效交接仍阻断。未完成轮会记录系列未决项，避免只换目标就把整个系列假装成功。

gapRefs只是追踪关系，不将当前已重读的画像降级成旧事实；版本、采用、状态与观察的真实证据依赖仍传播有效性。保留未知不等于所有轮次永远partial，明确的初查目标完成也不代表全系统理解完成。

正常操作使用 Run 的持久命令或API，不用临时共享命名空间的驱动。整理只提交JSON；错误不抹去机械回执。Run.open恢复同轮台账，Run.recheck累计复查；Run.export_draft处理未知中断，resume_bundle生成新轮，然后Run.start。发布会在目录独占写入，旧包不改写。格式、真实宿主和独立接续各有各的依据；独立Agent评估需明确身份及范围，不能冒充真人研究或目标运行验收。
