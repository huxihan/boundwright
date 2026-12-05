中文 | [English](evidence.en.md)

# 证据与调查项

发现路径、搜索命中、目录名称只能建立 lead。实际读取后，宿主确认显示范围、回执 readId 及摘要可核对，才可建立 observation；scope 必须限定到根、材料及片段。全文读完不证明所有行为都理解。

用户报告和规划存 context，保留来源、时间、原意/归纳、确认状态；不计代码覆盖。README 的已读文字可成为“文档声称”的 observation 和 document-claim，不能直接证明实现。运行日志记录产生环境与时间，测试文件只记 test-definition，不能宣称本轮测试通过。推断只进 tentativeInterpretations，附来源及反例或未知。

合成演练一：候选 `service/orders.py` 尚未读取，只能记录“可能有关，需读取装配与实现”。不能宣布独立服务、模块边界或调用关系。若初步解释有用，也只能是有未知的暂定解释。

合成演练二：README 已读 read-1 声明任意状态可取消；read-2 的实现是 `if state != 'pending': raise ValueError()`。分别形成文档观察和函数条件观察，差异保存两个来源，不在当前宣布系统行为；路由及其他取消入口未读，保持线索与缺口。用户说“不知道”保留未知。

按目标检查八类 item：entry、condition（含权限）、state、write、side-effect、failure、config、connection。每项至少关联 observationRefs 或 leadRefs，相关项用 relatedItemRefs，未读目标用 untraced。不要把直接可见的函数调用升级成完整链路。

合成片段：

```python
if not allowed: raise PermissionError()
if state != 'pending': raise ValueError()
store.save(record)
notify(record)
```

读取并确认上述四行后，权限拒绝及状态拒绝建立 condition/failure 项，save 建立 write 调用观察，notify 建立 side-effect 调用线索；store.save 和 notify 的实际持久化、远程副作用及异常恢复未读，保留 connection lead 与失败缺口。动态加载目标或陌生语言也建立关联本轮 goal 的 gap，说明影响和下一步；不凭熟悉其他语言推断异常语义。

resolved 必须有实际处理依据；deferred 是未解决。当前有效交接不得引用 stale。历史来源保留原轮次；是否重新验证必须显式表示。文字语义仍需后续使用者核对，格式校验不能证明陈述忠实。

## 设计意图与文档时效线索

设计文档、架构决策记录、README 设计说明与源码意图 / 弃用标注解释「为什么这么设计」，但只是文档声称。记法：

| 线索 | 记法 | 不得 |
| --- | --- | --- |
| 文档声称（设计文档、ADR、README 设计段落） | 以 `documentation` 类型读取；建立 observation（「文档声称：…」）与 `context.kind=document-claim`，写明位置及可获得的日期、编号或版本 | 不得作为 item（实现事实）；校验器拒绝仅由文档读取支撑的调查项 |
| 源码意图与弃用标注 | 读取代码后建立 observation（「源码标注：…」），记录位置、标注原文要点与写明的替代者 | 不把标注当作已停用的证据 |
| 文档与实现差异 | discrepancy 的 `refs` 至少同时引用文档观察与实现观察，`status=open` | 不在调查阶段判定哪一方现行有效 |
| 疑似旧方案残留 | 同一职责存在两套入口、其中一套无调用方或带弃用标注时，建立 lead（`reason` 以「疑似旧方案残留」开头并附依据），`question` 写明待核对的调度或调用方 | 不推断其已停用，不建立实现事实 item |

合成演练三：`docs/sync.md` 写「定时轮询同步支付结果」，`payment_callback.py` 实现回调幂等对账，`poll_job.py` 带 `@deprecated` 且未读到调用方。分别形成文档观察与 document-claim、两方来源的差异条目、以及指向 `poll_job.py` 的疑似残留线索；只有回调实现的写入建立 item。系统理解随后据此请负责人判定现行方案。
