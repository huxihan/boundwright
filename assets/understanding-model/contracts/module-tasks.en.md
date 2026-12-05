[中文](module-tasks.md) | English

# Module Understanding Tasks 1.0

`tasks.json` is saved in the same version as model.json. Top level: `{contractVersion,modelId,revision,partitionRef,tasks}`; partitionRef is the model partition's `id@version`.

Each task contains `id,moduleId,partitionRef,inputRefs,scope,status,modelRefs,questionRefs,dependencyRefs,next,previousTaskIds`. status is pending/in-progress/blocked/completed/retired. Input references must exist; model references carry versions; question references point to model questions. blocked requires an explicit next step. completed only means this scope has been delivered; it cannot equal "no unknowns for the whole module" or "documentation ready".

The moduleIds of current tasks (non-retired) are exactly identical to and unique against partition.moduleIds. Replaying the same input does not add tasks. Candidate modules are not counted in N, but must be kept in partition.candidateIds; with candidates present the partition is pending. Zero confirmed modules correspond to zero tasks, and formal expression cannot begin. Three business modules spanning ten code directories still correspond to three tasks.

Renaming keeps the task id and refreshes the partition reference and inputs; after a split/merge the old tasks are retired, each new module gets one new pending task, and previousTaskIds records the original tasks. Old models, freezes, and questions remain traceable; old readiness states are not copied. Unaffected tasks keep their progress; disputes over shared relations only block the affected scopes and do not generate additional business-module tasks.

Tasks must pass the joint model-and-task validation both before and after progress changes. Locate the next step from the restored tasks, model, inputs, and questions — not from chat history. Parallel Agent scheduling is not part of this contract.
