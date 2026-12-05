中文 | [English](storage.en.md)

# 保存、恢复与版本绑定摘要

在仓库根执行以下命令。输出必须使用宿主已授权的根，示例采用当前仓库根；`pwd -P` 使用真实路径，macOS 的 `/tmp` 是链接，须显式使用 `/private/tmp`。工具不会从调查根推断写权限。

```sh
TASK_ROOT="$(pwd -P)"
python3 assets/system-understanding/scripts/understanding_store.py save "$TASK_ROOT/.boundwright/understanding/demo" --authorized-root "$TASK_ROOT" --record assets/system-understanding/contracts/examples/minimal.json --expected-version 0
python3 assets/system-understanding/scripts/understanding_store.py load "$TASK_ROOT/.boundwright/understanding/demo" --authorized-root "$TASK_ROOT"
python3 assets/system-understanding/scripts/understanding_store.py render "$TASK_ROOT/.boundwright/understanding/demo" --authorized-root "$TASK_ROOT"
python3 assets/system-understanding/scripts/understanding_store.py summary-status "$TASK_ROOT/.boundwright/understanding/demo" --authorized-root "$TASK_ROOT"
```

`save` 首次要求 expected-version=0，后续必须传实际加载的 snapshotVersion。示例目录已存在时先 load，不能原样重复首次 save。save 不改传入对象，返回新快照；render 是独立派生步骤，失败不会退回快照。summary-status 对比当前快照生成内容与现有 Markdown，false 表示缺失、过期、被编辑或无法安全读取；可以重新 render，不编辑 Markdown 修复权威记录。

保存布局：`CURRENT.json` 只指向 `snapshots/snapshot-NNNNNNNN.json` 并绑定摘要、工作身份和版本。读记录只认指针。原子替换前出现中断时可能留有临时文件或孤立快照；不自动提升为当前版本，也不重用版本号。若目录同步期间报告错误，重新 load 判断指针实际版本，不能推定失败或成功。损坏指针/快照会报错，不猜测另一个文件为当前；旧快照仍可在副本中经校验后人工恢复，需另记恢复来源。

写入锁只限制保存，不妨碍接续读取。进程硬退出可能留下 `.writer.lock`；load 仍返回最后持久版。须先核对锁内 PID 和宿主进程状态、确认没有活跃写入者，再人工移除锁并用已加载版本重试。工具不按超时自动删锁。不要把工作目录交给不可信进程同时改写；当前不是多用户存储服务。

在 Python 中将 `assets/system-understanding/scripts` 加入 sys.path 后：

```python
from understanding_store import load, save, render
from understanding_records import add_source, confirm, freeze, revise
record = load(authorized_root, directory)
# source 包含 actor/date/scope/statement/representation/synthetic/intent 等必填字段。
record = add_source(record, source)
# 普通认可只 confirm；明确冻结且范围可确定才 freeze。
record = freeze(record, ["cancel@1"], source["id"], "已展示的取消规则", ["批量规则开放"])
new = save(authorized_root, directory, record, expected_version)
render(authorized_root, directory)
```

记录 API 返回副本，不自行保存。`revise(record, key, changes, source_refs, reason)` 保留旧内容与冻结，新增版本及影响记录；显式 relatedEntryRefs 传播需复核。无关条目不变，未知依赖写入 handoff.limitations。`rename_module` 保留模块 id；`restructure` 用 split/merge、新模块完整对象和所有当前条目的新归属，保留退役模块、问题旧关联与冻结旧基准。新版本一律不继承冻结，需复核问题不能靠普通新证据存在就自动关闭。

接续只需工作目录和明确列出的材料。先 load 确认版本，再核对/重建摘要：
- `overview.md` 展示模块索引（含状态与 `relatedModuleIds`）、跨模块关联映射（`kind=connection`）、项目阶段与规划（`kind=plan`）以及全部当前条目的 `[kind]`、`relatedModuleIds`、`relatedEntryRefs`、三维状态与校对/冻结标记，支持直接按模块标识回查关联与阶段依据，不把候选草案升级为确认。
- `handoff.md` 汇总三项业务成果定位（已确定/候选/退役模块、关联映射与项目阶段引用）、已答与开放问题、冻结基准、需复核影响与客观下游边界（声明工作记录仅为模块 2 过程记录，不等同模块 3 标准理解模型，也不自动批准模块 4 文档表达），按 id 展开 JSON 来源。

未落盘的对话无法恢复，必须明确“最后持久版本为 N；其后内容未确认保存”，不能以聊天记忆补成既成记录。
