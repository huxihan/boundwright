中文 | [English](investigation.en.md)

# 调查材料与定向补查

只接收用户或宿主明确给出的 JSON 路径；格式校验器不读 roots。`receive(record, path, input_id)` 先用模块 1 原校验器检查正式 1.0 调查包，记录文件摘要、series/round/bundleId、目标、范围、原 result/seriesResult、限制、对象索引和对象有效性。partial 可用部分进入草案，不升级为理解认可。不兼容版本和无效包报错，不能解释为空实现。

默认 validity=not-revalidated，说明重用历史材料而未重验原仓库。若显式采用 current，只能限定为调查当时已核对的范围及版本，不能表示现在的生产状态。`investigation_source` 对输入和对象取保守状态，引用包含 inputId 和 objectId；两包同名 observation-1 不会混用。找不到包内对象则拒绝建立依据；`unavailable` 可从已知历史元数据保留 inaccessible，不探测新根。输入元数据、来源与摘要历史不可覆盖，后续变化新分配 id 并建立 impact；原包文件不改动。

## 补查边界

将工作问题分流为 evidence/owner/both。纯目标或规划问题不导出源码请求。实现差异同时保留双方来源。

```python
from understanding_investigation import receive, export_followup, associate_response
record = receive(record, explicit_bundle_path, "input-round1")
record, question = export_followup(
    record, "question-readiness", "input-round1", "readiness-check-01",
    item_refs=["item-8"], gap_refs=["gap-1"],
    candidates=[{"rootId": "api", "path": "apps/api/src/health/health.service.ts"}],
    desired_observation="成功、依赖失败、超时及配置例外的直接观察", priority="high")
```

返回 question 是模块 1 契约 QUESTION，可放入模块 1 request.followup；宿主需使用显式完整 request，沿用授权根、范围、输出位置和预算，再单独调用模块 1 持久 Run。这个 API 不直接运行调查、不继承业务回答所暗示的新权限。候选包含新 rootId 时仍只是线索；未获授权不能读取。itemRefs/gapRefs 必须是所绑定输入包的 item/gap；只有模块 2 条目时留空，本地 questionId/entryRefs 另存关联。

补查包返回后先 receive 新包，再 `associate_response(record, followup_id, response_input_id, explicit_response_path)`。API 复核摘要、requestId 及响应包中的完整原请求正文，不能只凭相同 id 将不同请求配对；历史回放必须逐字段复用原 QUESTION，并明确未重新执行调查。关联后保留 processed/partial/unprocessed。processed 只表示模块 1 处理完成，不自动回答本地理解问题；Agent 仍需核查新增观察、记录答案来源、必要的修订与影响。partial/unprocessed 的未解决部分保持开放，其他有依据条目继续有效。后续补查另分配 requestId，不覆盖旧响应。

## 技术画像到业务解释

先从包内 profile 定位 environment、adoption、usage、rationale 及 evidenceRefs，再把它们与具体能力、场景和失败影响关联。记录时区分四件事：包实际说了什么、范围限定、AI 暂定解释、仍缺什么依据。`contracts/examples/technology-limits.json` 是合成演练。

- 仅开发配置出现缓存：能说明开发声明；不能升级成生产部署或所有业务的缓存链路。用途可以提出假设，但标 interpretation 并关联原始依据，implementation/usage/planning 分别记录。
- 当前接入存在但负责人说不用且计划废弃：代码接入、报告的使用状态、废弃计划并列，不推断代码已删除。
- 没有决策记录且负责人不记得历史选型：rationale 对应问题保留未知、已查范围与后续入口。不用“缓存通常提升性能”补造本项目历史。
