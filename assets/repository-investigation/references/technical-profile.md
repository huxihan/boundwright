中文 | [English](technical-profile.en.md)

# 基础技术画像

对每个 rootId / project 主动记录 environment、dependency、selection、middleware 四面。先检查组成项目声明、workspace、清单、锁文件、版本配置、CI/容器、ADR、导入/装配。每面给 investigated/not-found/not-investigated/not-applicable、实际所查范围、依据与原因。根级清单不能代替子项目调查；预算遗漏必须记 partial。只有规划文档则限定范围记 not-found，不能推断 Python 工具语言就是被调查业务栈。

完整合成字段示例见 [technical-profile.json](../contracts/examples/technical-profile.json)。四类独立条目不表示已构建业务模型。

environment 包含开发、测试、CI、部署、生产或显式未知。开发 compose 配置的中间件只能证明开发声明；生产缺口另记。只保存安全键名及结构，不保存凭据和完整连接串。

versions 的声明约束、锁定值、运行记录分别保存并带来源；例如 `>=1,<3`、`2.1`、历史日志 `2.0` 可以同时存在，不能任选实际版本。日志环境与时间限定到原始记录，并建立差异。采用依据 candidate/declared/integrated/runtime-recorded/unknown 各带范围与时间，不是自动递进等级。清单声明但未发现装配只说明本次范围内接入未发现，不能断言没有使用。

dependency 区分 direct/transitive/summary 和 runtime/development/build/optional/unknown。仅锁文件传递项可分类汇总并说明遗漏；关键流程涉及的依赖独立成条，给选择原因，不声称读过依赖源码。

usage、planning、rationale 分别引用来源。代码已装配与用户报告“未启用、准备迁移”并列，迁移不等于已经删除。历史理由没有 ADR 或用户直接说明就为 null+reason；常见技术优点不能补成历史动机。缓存、会话、协调等业务用途及失败影响交模块 2，当前只给调用与失败补查入口。

需要官方兼容资料但没有联网授权时建立 gap，保持未知。已有授权才查询一手来源，记录 URL、查阅日期和适用版本，作为 external-background。官方说支持持久化不能成为本项目已采用、已启用或具有可靠性的证据。不默认升级推荐、安全审计、性能测量或线上探测。
