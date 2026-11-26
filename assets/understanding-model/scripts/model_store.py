"""标准模型、任务和接续摘要的同版保存（单轨 3.0）。"""
import argparse
import copy
import json
from pathlib import Path
from model_common import GROUPS, SEMANTIC_GROUPS, ModelError, encode, digest, ref, current, now, require_contract
from model_files import commit, load_files
from validate_model import checked

APPEND_ONLY = ('inputs', *SEMANTIC_GROUPS, 'revisions', 'reanchors', 'comparisons', 'semanticReviews')


def transition(old, model, old_tasks, tasks):
    if old['modelId'] != model['modelId'] or old['project']['id'] != model['project']['id']:
        raise ModelError('模型系列身份不能改变')
    if old['contractVersion'] != model['contractVersion']:
        raise ModelError('契约版本不能就地改变；旧版本不做兼容')
    for group in APPEND_ONLY:
        versioned = group in GROUPS
        new = {ref(x) if versioned else x.get('id', x.get('inputId')): x for x in model[group]}
        for obj in old[group]:
            key = ref(obj) if versioned else obj.get('id', obj.get('inputId'))
            if new.get(key) != obj:
                raise ModelError(f'{group}/{key}: 历史内容不可覆盖或删除')
    old_modules = {ref(x): x for x in old['modules']}
    new_modules = {ref(x): x for x in model['modules']}
    if any(new_modules.get(k) != v for k, v in old_modules.items()):
        raise ModelError('历史模块版本不可覆盖；覆盖索引变更也需修订')
    for group in ('questions', 'impacts'):
        if not {x['id'] for x in old[group]} <= {x['id'] for x in model[group]}:
            raise ModelError(f'{group}: 不得删除历史事件')
    if not {x['id'] for x in old_tasks['tasks']} <= {x['id'] for x in tasks['tasks']}:
        raise ModelError('不得删除任务历史')


def summaries(model, tasks):
    """单一接续入口摘要；结构化语义以 model.json 为唯一权威，不生成逐叶或代码块副本。"""
    model, tasks = json.loads(encode(model)), json.loads(encode(tasks))
    binding = f"模型 {model['modelId']}；契约 {model['contractVersion']}；版本 {model['revision']}；摘要 {digest(model)}"
    lines = ['# 标准模型接续入口', '', binding, '', model['project']['name'], '',
             '范围：' + model['scope'], '', '这是模型与任务摘要，蓝图就绪需单独检查；结构化语义以 model.json 为准。', '',
             '## 模块与任务', '']
    taskmap = {t['moduleId']: t for t in tasks['tasks'] if t['status'] != 'retired'}
    sms = current(model['stateMachines'])
    smells = current(model['architectureSmells'])
    for module in current(model['modules']):
        task = taskmap.get(module['id'])
        lines += [f"### {module['name']} · {ref(module)}", '', module['purpose'], '', '边界：' + module['boundary'], '',
                  '任务：' + (task['status'] + '；下一步：' + task['next'] if task else module['status']), '']
        lines += [f"- {k}: {v['status']}；{v['reason']}；引用 {', '.join(v['refs'])}" for k, v in module['coverage'].items()]
        lines += [f"- 病灶 {k}: {v['status']}；{v['reason']}" for k, v in module['smellReview'].items()]
        lines += [f"- 状态机 {ref(s)}：{s['name']}（{s['kind']}）；状态 {len(s['states'])}，迁移 {len(s['transitions'])}，缺口 {len(s['gaps'])}"
                  for s in sms if module['id'] in s['moduleIds']]
        lines.append('')
    own = model['codeOwnership']
    lines += ['## 代码归属三桶', '']
    lines += [f"- owned {u['id']}：{u['moduleId']} {u['paths']}" for u in own['owned']]
    lines += [f"- shared-infra {u['id']}：{u['paths']}；反向依赖 {len(u['reverseDependencies'])}" for u in own['sharedInfra']]
    lines += [f"- entangled-drift {u['id']}：{u['moduleIds']} {u['paths']}；{u['reason']}" for u in own['entangledDrift']]
    lines += ['', '## 架构病灶', '']
    lines += [f"- {ref(s)} [{s['kind']}] 模块 {s['moduleIds']}：{s['description']}" for s in smells]
    lines += ['', '## 共享关系与阶段', '']
    for obj in current(model['relations']) + [x for x in current(model['elements']) if x['kind'] == 'stage']:
        lines.append(f"- {ref(obj)}：{obj.get('name', obj['kind'])}；模块 {obj['moduleIds']}；断言 {obj['claimRefs']}")
    lines += ['', '## 断言与来源', '']
    for c in current(model['claims']):
        lines += [f"- {ref(c)} [{c['kind']}/{c['review']['status']}/{c['validity']['status']}] {c['statement']}；依据 {c['basis']}；冻结 {c['freezeRefs']}"]
    lines += ['', '## 未决、需复核与重锚定', '']
    lines += [f"- {q['id']} [{q['status']}] {q['question']}；{q['next']}" for q in model['questions']]
    lines += [f"- {i['id']} [{i['status']}] {i['reason']}；{i['refs']}" for i in model['impacts']]
    lines += [f"- 重锚定 {r['beforeRef']} → {r['afterRef']}：{r['reason']}" for r in model['reanchors']]
    lines += ['', '## 输入与限制', '']
    lines += [f"- {i['id']}：{i['recordId']}@{i['snapshotVersion']}；{i['digest']}；{i['locator']}" for i in model['inputs']]
    lines += ['- ' + limit for limit in model['limitations']]
    lines += [f"- {k}：{v['status']}；{v['reason']}" for k, v in model['checks'].items()]
    text = '\n'.join(line.rstrip() for line in lines) + '\n'
    return {'handoff.md': text.encode()}


def verify(files):
    if set(files) != {'model.json', 'tasks.json', 'handoff.md'}:
        raise ModelError('模型包文件集合无效（单轨包只含 model.json、tasks.json、handoff.md）')
    model, tasks = json.loads(files['model.json']), json.loads(files['tasks.json'])
    require_contract(model)
    checked(model, tasks)
    if any(files[name] != body for name, body in summaries(model, tasks).items()):
        raise ModelError('摘要与模型版本不同')


def load(root, directory):
    files, _ = load_files(root, directory, 'understanding-model')
    verify(files)
    return json.loads(files['model.json']), json.loads(files['tasks.json'])


def save(root, directory, model, tasks, expected_revision, before_publish=None):
    require_contract(model)
    checked(model, tasks)

    def build(version, old_files):
        m, t = copy.deepcopy(model), copy.deepcopy(tasks)
        if old_files:
            old = json.loads(old_files['model.json'])
            require_contract(old)
            old_tasks = json.loads(old_files['tasks.json'])
            if model['revision'] != expected_revision:
                raise ModelError('输入模型与写前版本不一致')
            transition(old, m, old_tasks, t)
        elif expected_revision != 0 or model['previousRevision'] is not None:
            raise ModelError('新存储需要独立初版')
        m.update(revision=version, previousRevision=expected_revision or None, savedAt=now())
        t['revision'] = version
        checked(m, t)
        return dict({'model.json': encode(m), 'tasks.json': encode(t)}, **summaries(m, t))
    commit(root, directory, 'understanding-model', model['modelId'], expected_revision, build, verify, before_publish)
    return load(root, directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['save', 'load'])
    parser.add_argument('--root', required=True)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--model')
    parser.add_argument('--tasks')
    parser.add_argument('--expected-revision', type=int, default=0)
    args = parser.parse_args()
    if args.operation == 'save':
        if not args.model or not args.tasks:
            parser.error('save 需要 --model 和 --tasks')
        model = json.loads(Path(args.model).read_text())
        tasks = json.loads(Path(args.tasks).read_text())
        model, tasks = save(args.root, args.directory, model, tasks, args.expected_revision)
    else:
        model, tasks = load(args.root, args.directory)
    print(json.dumps(dict(modelId=model['modelId'], revision=model['revision'], digest=digest(model),
                          activeTasks=sum(t['status'] != 'retired' for t in tasks['tasks'])), ensure_ascii=False))


if __name__ == '__main__':
    main()
