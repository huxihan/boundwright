"""标准模型模块、场景、状态机、术语的精确定位；不做语义猜测或模糊替代。"""
import argparse
import copy
import json
from pathlib import Path
from model_common import ModelError, current, current_refs, index, ref, digest, filename, encode, require_contract
from validate_model import checked

RULE_VERSION = '1.0'
VIEW_FOLDERS = {'modules': 'modules/', 'stateMachines': 'state-machines/', 'architectureSmells': 'knowledge/'}


def binding(model):
    return dict(modelId=model['modelId'], contractVersion=model['contractVersion'],
                revision=model['revision'], digest=digest(model), generationVersion=RULE_VERSION)


def require_current(model):
    require_contract(model)
    checked(model)


def view_path(group, obj):
    if group == 'elements':
        folder = 'scenarios/' if obj['kind'] == 'scenario' else 'knowledge/'
    else:
        folder = VIEW_FOLDERS[group]
    return folder + filename(ref(obj))


def label(group, obj):
    if group == 'architectureSmells':
        return obj['kind'] + ' · ' + obj['id']
    return obj['name']


def build(model, *, historical=False):
    require_current(model)
    objects, latest = index(model), current_refs(model)
    modules = {m['id']: m for m in current(model['modules'])}
    entries = []
    for group in ('modules', 'elements', 'stateMachines', 'architectureSmells'):
        for obj in model[group] if historical else current(model[group]):
            key = ref(obj)
            mids = obj.get('moduleIds', [obj['id']])
            kind = {'modules': 'module', 'stateMachines': 'state-machine', 'architectureSmells': 'smell'}.get(group, obj.get('kind'))
            definitions = obj.get('definitionRefs', []) if group == 'elements' else obj.get('claimRefs', []) if group != 'modules' else []
            entries.append(dict(ref=key, id=obj['id'], name=label(group, obj), kind=kind, subKind=obj.get('kind') if group != 'modules' else None,
                current=key in latest, moduleIds=mids, aliases=copy.deepcopy(obj.get('aliases', [])),
                definitions=[dict(ref=r, statement=objects[r]['statement']) for r in definitions],
                moduleContext=[dict(ref=ref(modules[mid]), name=modules[mid]['name'], purpose=modules[mid]['purpose'],
                                    boundary=modules[mid]['boundary'], status=modules[mid]['status']) for mid in mids],
                gaps=copy.deepcopy(obj['gaps']),
                questions=[copy.deepcopy(q) for q in model['questions'] if key in q['refs']],
                view=view_path(group, obj)))
    return dict(contractVersion=RULE_VERSION, model=binding(model), project=copy.deepcopy(model['project']),
                scope=model['scope'], limitations=copy.deepcopy(model['limitations']), historical=historical, entries=entries)


def find(catalog, query, *, module_id=None):
    if not isinstance(query, str) or not query.strip():
        raise ModelError('查询必须是非空精确名称、别名或引用')
    hits = []
    for item in catalog['entries']:
        if module_id and module_id not in item['moduleIds']:
            continue
        names = [item['ref'], item['id'], item['name']]
        names += [a['name'] for a in item['aliases'] if not module_id or module_id in a['moduleIds']]
        if query in names:
            hits.append(copy.deepcopy(item))
    return dict(status='not-found' if not hits else 'found' if len(hits) == 1 else 'ambiguous',
                query=query, moduleId=module_id, model=catalog['model'], candidates=hits)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('model'); p.add_argument('--query'); p.add_argument('--module'); p.add_argument('--historical', action='store_true')
    args = p.parse_args()
    catalog = build(json.loads(Path(args.model).read_text()), historical=args.historical)
    print(encode(find(catalog, args.query, module_id=args.module) if args.query else catalog).decode(), end='')


if __name__ == '__main__':
    main()
