"""纯 JSON 知识包的原子发布与派生一致性回放；不生成伪 Markdown 副本。"""
import argparse
import json
from pathlib import Path
from model_common import ModelError, encode, current, ref, digest
from model_files import commit, load_files
from knowledge_index import binding, build, require_current, view_path, RULE_VERSION
from knowledge_views import view, projection
from context_package import make, evidence
import knowledge_reader as reader


def artifacts(model, requests):
    require_current(model)
    values = {'index': build(model), 'evidence-index': evidence(model, [ref(c) for c in model['claims']])}
    for group in ('modules', 'elements', 'stateMachines', 'architectureSmells'):
        for obj in current(model[group]):
            values[view_path(group, obj)] = view(model, ref(obj))
    for i, request in enumerate(requests):
        values[f'contexts/{i:04d}'] = make(model, **request)
    values['semantic-projection'] = projection(model, sorted(ref(o) for group in ('modules', 'claims', 'elements', 'relations',
                                                                                  'stateMachines', 'architectureSmells')
                                                             for o in current(model[group])))
    files = {'model.json': encode(model), 'requests.json': encode(requests)}
    for key, value in values.items():
        files[key + '.json'] = encode(value)
    docs = {}
    files['consumer/index.json'] = encode(values['index'])
    for key, value in list(values.items()):
        if 'payload' not in value:
            continue
        packet, extra = reader.from_context(value)
        docs.update(extra)
        files['consumer/' + key + '.json'] = encode(packet)
    for key, value in docs.items():
        files['consumer/evidence/' + key + '.json'] = encode(value)
    files['manifest.json'] = encode(dict(contractVersion=RULE_VERSION, kind='knowledge', model=binding(model),
        consumerProfile=reader.PROFILE, representation='json-only',
        files={k: digest(v) for k, v in sorted(files.items())},
        facts='model.json 是唯一事实来源；派生文件不能独立修改业务含义；面向人类的 Markdown 与状态图由第四模块生成'))
    return files


def verify(files):
    try:
        if any(not name.endswith('.json') for name in files):
            raise ModelError('知识包只允许纯 JSON；拒绝伪 Markdown 副本或旧版包格式')
        manifest = json.loads(files['manifest.json'])
        if manifest.get('contractVersion') != RULE_VERSION or manifest.get('representation') != 'json-only':
            raise ModelError('不支持的知识包契约版本')
        model, requests = json.loads(files['model.json']), json.loads(files['requests.json'])
        expected = artifacts(model, requests)
        if files != expected:
            raise ModelError('知识包绑定或派生内容改变；保留手改文件并报告冲突')
    except (KeyError, ValueError, TypeError) as exc:
        raise ModelError('知识包不完整或被改写: ' + str(exc)) from exc


def save(root, directory, model, requests=(), expected_revision=0, before_publish=None):
    files = artifacts(model, list(requests))

    def candidate(version, old):
        if old:
            verify(old)
        return files
    commit(root, directory, 'understanding-knowledge', model['modelId'], expected_revision, candidate, verify, before_publish)
    return load(root, directory)


def load(root, directory):
    files, manifest = load_files(root, directory, 'understanding-knowledge')
    verify(files)
    return files, manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation', choices=['export', 'load']); p.add_argument('--root', required=True)
    p.add_argument('--directory', required=True); p.add_argument('--model'); p.add_argument('--requests')
    p.add_argument('--expected-revision', type=int, default=0)
    a = p.parse_args()
    if a.operation == 'export':
        if not a.model:
            p.error('export 需要 --model')
        requests = json.loads(Path(a.requests).read_text()) if a.requests else []
        files, manifest = save(a.root, a.directory, json.loads(Path(a.model).read_text()), requests, a.expected_revision)
    else:
        files, manifest = load(a.root, a.directory)
    print(json.dumps(dict(model=json.loads(files['manifest.json'])['model'], packageRevision=manifest['revision'], files=len(files)), ensure_ascii=False))


if __name__ == '__main__':
    main()
