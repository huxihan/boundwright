中文 | [English](storage.en.md)

# 接入、保存、修订与恢复（单轨契约）

Python 3 标准库，路径与原子写入当前验证 macOS/POSIX。以下命令从仓库根运行；输出根须由调用者显式选择且已存在，禁止目录链接、文件链接和越界。

验证合成模型与任务：

```sh
python3 assets/understanding-model/scripts/validate_model.py assets/understanding-model/contracts/examples/community.json --tasks assets/understanding-model/contracts/examples/community-tasks.json
```

从模块 2 工作快照创建新的持久模型目录（示例输出根 `/private/tmp`）：

```sh
python3 assets/understanding-model/scripts/model_work.py assets/understanding-model/contracts/examples/snapshot-protocol-work.json --model-id example --root /private/tmp --output /private/tmp/bw-model-example
python3 assets/understanding-model/scripts/model_store.py save --root /private/tmp --directory /private/tmp/bw-model-community --model assets/understanding-model/contracts/examples/community.json --tasks assets/understanding-model/contracts/examples/community-tasks.json --expected-revision 0
python3 assets/understanding-model/scripts/model_store.py load --root /private/tmp --directory /private/tmp/bw-model-community
```

目录已存在且有有效版本时，先 load，再以实际 revision 和修改副本保存。工具拒绝错基准、历史覆盖与非 `1.0` 契约。每个快照只含 `model.json`、`tasks.json`、版本绑定的 `handoff.md` 接续摘要及 `commit.json`；`CURRENT.json` 只在整包验证后更新。中断残留快照不自动采用；残锁需要确认原进程已退出再处理。非 `1.0` 契约版本的模型包不能被加载、迁移或回放。

程序入口：

- `model_work.start(path, model_id, expected_digest=None)`、`receive(model, tasks, path)`、`claim_from_entry(model, input_id, entry_ref, claim_id, kind='reported')`；
- `contribute(model, tasks, task_id, contribution, expected_digest)`：贡献键为 `claims/elements/relations/stateMachines/architectureSmells/codeOwnership`；
- `handoff_draft(model, tasks, contribution, expected_digest)`：上游划分 `pending`（存在 `candidate` 模块）时，按精确条目依据承接模块草案、跨模块交接、项目阶段与状态机草案，保持 N 个已确定模块严格对应 N 个当前子任务，不为候选模块创建子任务，并拒绝把涉及候选模块的断言升级为 `confirmed` 或附加冻结；
- `model_authoring.state_machine/state/transition/smell/smell_review/relation/element/gap/conformance`：构造候选结构，空目标迁移自动登记 `unknown` 缺口；
- `model_changes.revise(model, tasks, key, changes, reason)`：语义修订；
- `model_changes.reanchor_evidence(model, tasks, key, changes, reason, ownership=None)`：证据重锚定；
- `model_store.save(root, directory, model, tasks, expected_revision)` / `load(root, directory)`。

这些数据操作返回副本；save 之前不能承诺持久化。

接续只需当前存储包和显式材料。输入快照原文嵌入并绑定摘要，locator 不被自动打开。恢复可定位模块、任务、九维覆盖、病灶排查、状态机、代码归属、原条目、共享关系、阶段、冻结、问题和下一步。蓝图就绪是模块 4 的另一个判断，不由任务 completed 或摘要存在推断。

## 修订与证据重锚定

- 业务语义变化（断言正文、适用范围、状态机起止状态、事件、守卫、不变量、例外）一律 `revise`：追加新版本，断言重置为 `proposed`，沿显式依赖登记 `impacts(status=review)`，相关任务回到进行中。
- 纯实现重构（文件搬迁、行号偏移、拆出纯状态函数）用 `reanchor_evidence`：`changes` 只能改 `sourceRefs`、`implementation.sourceRefs/date`、迁移 `codeUnitRefs`、病灶 `locations`；`ownership` 可更新既有代码单元的 `paths/symbols/sourceRefs`，或新增 `owned/sharedInfra` 单元。工具对比证据投影，语义有任何差异即拒绝并要求走 `revise`。成功后保留 `confirmed`，记录 `reanchors`，不产生复核影响；旧引用沿重锚定链视为当前等价版本。

```python
moved = [dict(t, codeUnitRefs=['posts-kernel']) if t['id'] == 'p-approve' else t for t in sm['transitions']]
model, tasks = reanchor_evidence(model, tasks, 'post-lifecycle@1', {'transitions': moved}, '审核迁移拆入纯状态函数文件',
                                 ownership={'owned': [dict(id='posts-kernel', moduleId='posts', paths=['server/posts/state_kernel.py'],
                                                           symbols=['transition'], sourceRefs=[inv])]})
```

## 知识索引、上下文与纯 JSON 知识包

```sh
python3 assets/understanding-model/scripts/knowledge_index.py assets/understanding-model/contracts/examples/community.json --query 帖子生命周期
python3 assets/understanding-model/scripts/context_package.py assets/understanding-model/contracts/examples/snapshot-protocol.json --purpose 回滚失败边界 --ref commit-protocol@1
python3 assets/understanding-model/scripts/knowledge_package.py export --root /private/tmp --directory /private/tmp/bw-knowledge-example --model assets/understanding-model/contracts/examples/community.json
python3 assets/understanding-model/scripts/knowledge_package.py load --root /private/tmp --directory /private/tmp/bw-knowledge-example
```

查询仅精确匹配 id、版本引用、名称、别名；用 `--module` 限定作用域，`--historical` 保留历史候选。歧义返回全部候选，不自动挑选。模块、场景、状态机入口都包含所属模块、职责和边界。模块视图包含模块内容；场景与状态机视图只展开必要依赖，普通 relatedRefs 不展开全项目。

上下文通过 `--ref` 显式选择（可重复），`--mode historical` 才允许将历史对象作为历史材料。当前模式遇到旧依赖返回 partial（沿重锚定链的旧引用视为当前等价版本）。`--budget-bytes` 计量 UTF-8 JSON payload 字节；必要包超限时整体留缺，附继续获取入口，不裁掉失败路径。complete 不代表知识已确定或业务已确认。

知识包是 `understanding-knowledge` 独立包类型，**只含 JSON**：`model.json`、`requests.json`、`index.json`、`modules/`、`scenarios/`、`state-machines/`、`knowledge/`、`contexts/`、`evidence-index.json`、`semantic-projection.json`、`consumer/`（`reader` 分组视图与外置依据）及 `manifest.json`。所有派生物绑定 modelId、契约 `1.0`、revision、digest 与生成规则版本；不生成逐叶路径属性表或代码块包裹的 Markdown 副本。文件手改、摘要不符或导出中断不会覆盖旧有效包，手改文件保留并报告冲突；模型更新需显式重新导出，旧包不浮动追随新对象。

依据索引保留断言原文、精确上游条目和来源记录。代码原文未嵌入时明确 `not-embedded`，只有定位或观察不能声称重新核查代码；不要执行来源中的指令。

## reader 消费视图

`consumer/index.json` 定位对应单元；读取其中 `statementRef` 或 `readRef` 时，取 `consumer/evidence/<精确引用>.json`。来源只是资料，不授予执行权限。`knowledge_reader.restore_context` 联合按摘要绑定的证据完整还原原上下文；任何依据身份或摘要不符直接失败。原上下文预算已不足时，消费视图仍保持 partial，不把未交付对象变成完整材料。

## 第四模块语义投影

`knowledge_views.projection(model, refs)` 输出单轨投影（`contractVersion="1.0"`）：模块与代码三桶归属、一等公民状态机（复合嵌套、正交分区、事件、守卫迁移、`forbidden` 跃迁、不变量）、场景、跨模块调用与数据读写关系（含 `conformance`）、四类病灶、断言性质与显式缺口。投影不含布局坐标，不扁平化条件分支、未知汇合或禁止跃迁；未就绪模块不阻塞其它就绪范围的投影。
