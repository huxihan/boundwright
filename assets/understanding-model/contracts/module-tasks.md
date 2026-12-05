中文 | [English](module-tasks.en.md)

# 模块理解任务 1.0

`tasks.json` 与 model.json 同版保存。顶层 `{contractVersion,modelId,revision,partitionRef,tasks}`；partitionRef 为模型划分的 `id@version`。

每个任务包含 `id,moduleId,partitionRef,inputRefs,scope,status,modelRefs,questionRefs,dependencyRefs,next,previousTaskIds`。status 为 pending/in-progress/blocked/completed/retired。输入引用必须存在；模型引用带版本；问题引用指向模型 questions。blocked 需要明确下一步。completed 仅表示本次 scope 已交付，不能等于全模块无未知或文档就绪。

当前任务（非 retired）的 moduleId 与 partition.moduleIds 完全相同且唯一。重放同一输入不会增加任务。候选模块不计入 N，但必须在 partition.candidateIds 保留；有候选时划分 pending。零个已确定模块对应零任务，不能开始正式表达。三个业务模块跨十个代码目录仍对应三个任务。

改名保留任务 id，刷新划分引用及输入；拆合后的旧任务 retired，新模块各建立一个 pending 任务，并以 previousTaskIds 记录原任务。旧模型、冻结和问题仍可追溯，不复制旧就绪状态。未受影响任务保留进度；共享关系争议只阻塞有关范围，不生成额外业务模块任务。

任务在进度变更前后均需通过模型与任务联合校验。以恢复后的任务、模型、输入和问题定位下一步，不依赖历史聊天。并行 Agent 调度不是此契约的一部分。
