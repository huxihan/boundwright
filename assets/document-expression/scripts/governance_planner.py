"""病灶 → 标准设计模式处方的确定性映射、存量豁免棘轮与 L0–L3 可控硬化梯度。

只对有本仓证据的 DRIFT 路径、纠缠单元、共享底座反向依赖与四类病灶生成治理项；不输出无证据的通用教条，
不输出缺铺装路的裸禁令，也不默认要求全仓休克重构。负责人决策必须绑定模块治理摘要，摘要过期即需复核。
"""
import copy
import json
import posixpath
import re
import sys
from pathlib import PurePosixPath, Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'understanding-model/scripts'))
from understanding_model_api import ModelError, digest  # noqa: E402

LEVELS = ('L0', 'L1', 'L2', 'L3')
CONTAINER_DIRS = {'', '.', 'src', 'app', 'apps', 'server', 'packages', 'libs', 'assets', 'modules', 'services'}
DEFAULT_FORBIDDEN_IMPORTS = (
    '@nestjs/*', '@prisma/client', 'aiohttp', 'axios', 'child_process', 'fs', 'http', 'https',
    'httpx', 'importlib', 'ioredis', 'mongoose', 'net', 'node:child_process', 'node:fs',
    'node:http', 'node:https', 'node:net', 'playwright', 'prisma', 'psycopg', 'psycopg2',
    'pymongo', 'pymysql', 'redis', 'requests', 'sequelize', 'socket', 'socket.io',
    'socket.io-client', 'sqlalchemy', 'subprocess', 'typeorm', 'urllib', 'ws',
)
HEAVY_HINT_IMPORTS = {
    'react': ('react', 'react-dom'),
    'prisma': ('@prisma/client', 'prisma'),
    'ioredis': ('ioredis', 'redis'),
    'redis': ('ioredis', 'redis'),
    'socket.io': ('socket.io', 'socket.io-client'),
    'websocket': ('ws', 'socket.io', 'socket.io-client'),
    'nestjs': ('@nestjs/*',),
    'playwright': ('playwright', '@playwright/test'),
}
SMELL_TO_PATTERN = {
    'implicit-state-flags': 'state-pattern-kernel',
    'cross-aggregate-mutation': 'bounded-context-write-gate',
    'io-entangled-decision': 'functional-core-imperative-shell',
    'variation-branch-sprawl': 'strategy-policy-seam',
}
SOURCE_TO_PATTERN = {
    'drift-transition': 'state-pattern-kernel',
    'drift-relation': 'bounded-context-write-gate',
    'entangled-drift': 'bounded-context-write-gate',
    'shared-infra-reverse': 'bounded-context-write-gate',
}
PATTERNS = {
    'state-pattern-kernel': dict(
        name='显式状态模式纯核',
        pavedRoad='收敛为显式状态枚举/可辨识联合，所有迁移经集中纯转换函数 transition(state, event) -> state | Rejected，禁止旁路直改状态字段',
        L2='原位抽出零 IO 的状态转换纯函数，外层框架不动，并以 State x Event 完备性矩阵生成毫秒级表驱动测试',
        L3='状态核独立成纯模块，所有入口（含旧接口）只能调用该核；无头 Harness 覆盖矩阵与不变量反例'),
    'bounded-context-write-gate': dict(
        name='限界上下文聚合根写保护',
        pavedRoad='封禁跨模块直写他方存储，改调目标模块聚合根公开入口或发布领域事件交接；共享底座经端口接口反转依赖，不 import 业务实现',
        L2='在越权写入点外包一层目标模块公开入口适配器，原调用改走适配器，直写语句冻结为存量豁免',
        L3='物理隔离数据访问：他方存储仅能经公开入口或事件访问，依赖方向由静态检查门禁'),
    'functional-core-imperative-shell': dict(
        name='函数式纯核 + 命令式外壳接缝',
        pavedRoad='把状态/规则判断剥离为零 IO 纯函数（输入快照 → 决策），事务、网络、UI 副作用留在外壳按决策执行',
        L2='原位剥离决策纯函数接缝，副作用钩子只调用纯函数并执行其结果，挂载毫秒级纯函数测试',
        L3='决策核与外壳分包，外壳只做 IO 编排；无头 Harness 以录制输入回放决策'),
    'strategy-policy-seam': dict(
        name='策略/规则插件扩展点',
        pavedRoad='抽离统一策略接口（按业务变体注册实现），主流程只做选择与调用；新增变体以新策略实现挂载，不再膨胀主分支',
        L2='在现有分支入口外抽出策略分派表，旧分支逐个包装为策略实现，新增变体只能新增策略',
        L3='策略实现独立注册与测试，主状态机/守卫不出现变体判断'),
}


def item_id(kind, source):
    return 'gov-' + kind + '-' + source


def levels(pattern, scope_paths, entangled_paths):
    p = PATTERNS[pattern]
    return {
        'L0': dict(label='风险已知并显式暂缓', status='deferred', gates=[],
                   action='记录风险与暂缓依据，不生成强制门禁任务；作为黑盒禁区保护'),
        'L1': dict(label='零存量重构', action='冻结存量豁免棘轮基线（只降不升），新增逻辑一律旁路纯单元生芽挂载',
                   sprout=dict(rule='新增业务逻辑写入新的零依赖纯单元（Sprout），由原调用点单行接入',
                               forbidInlineInto=sorted(entangled_paths), pattern=pattern),
                   gates=['ratchet-no-increase', 'sprout-only-new-logic']),
        'L2': dict(label='微创抽核', action=p['L2'], gates=['ratchet-no-increase', 'pure-seam-matrix-tests'],
                   scopePaths=sorted(scope_paths)),
        'L3': dict(label='完全体', action=p['L3'], gates=['ratchet-no-increase', 'boundary-isolation', 'headless-harness']),
    }


def make_item(kind, source, *, problem, module_ids, paths, evidence, locations, smell=None, entangled_paths=(), extra=None):
    pattern = SMELL_TO_PATTERN[smell] if smell else SOURCE_TO_PATTERN[kind]
    item = dict(id=item_id(kind, source), source=dict(kind=kind, ref=source, smellKind=smell), problem=problem,
                pattern=pattern, patternName=PATTERNS[pattern]['name'], pavedRoad=PATTERNS[pattern]['pavedRoad'],
                evidenceRefs=sorted(set(evidence)), codeLocations=copy.deepcopy(locations),
                targetScope=dict(moduleIds=sorted(set(module_ids)), paths=sorted(set(paths))),
                ratchetPolicy=dict(metric=kind if not smell else smell, baseline=max(1, len(locations) or len(set(paths))),
                                   rule='no-increase', scopePaths=sorted(set(paths)),
                                   exemption='存量违规冻结为豁免基线，只拦截增量；基线只降不升'),
                levels=levels(pattern, paths, entangled_paths))
    if extra:
        item.update(extra)
    return item


def check_item(item):
    """治理项四要素机械校验：本仓证据、精确作用域、模式级铺装路、存量豁免棘轮，以及完整四挡。"""
    errors = []
    if not item['evidenceRefs']:
        errors.append(item['id'] + ': 缺少本仓证据，不能输出通用教条')
    if not item['targetScope']['moduleIds'] or not item['targetScope']['paths']:
        errors.append(item['id'] + ': 缺少精确受控模块/路径作用域')
    expected = SMELL_TO_PATTERN.get(item['source']['smellKind']) or SOURCE_TO_PATTERN.get(item['source']['kind'])
    if item['pattern'] != expected or not item['pavedRoad'].strip():
        errors.append(item['id'] + ': 设计模式处方与病灶映射不符或缺铺装路')
    ratchet = item['ratchetPolicy']
    if ratchet['rule'] != 'no-increase' or type(ratchet['baseline']) is not int or ratchet['baseline'] < 0 or not ratchet['scopePaths']:
        errors.append(item['id'] + ': 缺少存量豁免棘轮策略')
    if set(item['levels']) != set(LEVELS):
        errors.append(item['id'] + ': 缺少 L0–L3 四挡梯度')
    elif 'sprout' not in item['levels']['L1'] or 'forbidInlineInto' not in item['levels']['L1']['sprout']:
        errors.append(item['id'] + ': L1 必须规定旁路生芽并禁止向纠缠单元内联')
    return errors


def module_binding(ir_module, items, machines, boundaries):
    """模块治理摘要：病灶、漂移、矩阵与反例任何变化都会使既有挡位决策失配。"""
    slice_ = dict(module=ir_module['id'],
                  items=[dict(id=i['id'], evidence=i['evidenceRefs'], paths=i['targetScope']['paths']) for i in items],
                  machines=[dict(id=sm['ref'], diagnostics={t['id']: t['diagnosticStatus'] for t in sm['transitions']},
                                 summary=sm['summary']) for sm in machines],
                  boundaries=sorted((b['id'], b['diagnosticStatus']) for b in boundaries))
    return digest(slice_)


def check_decision(decision):
    for key in ('moduleId', 'level', 'owner', 'reason', 'bindingDigest'):
        if key not in decision or not isinstance(decision[key], str) or not decision[key].strip():
            raise ModelError(f'治理决策缺少 {key}')
    if decision['level'] not in LEVELS:
        raise ModelError('治理挡位只能为 L0–L3')


def _slug_tokens(module_id):
    clean = re.sub(r'[^A-Za-z0-9_-]+', '-', str(module_id)).strip('-_') or 'module'
    variants = {clean, clean.replace('-', '_')}
    return sorted(variants)


def allowed_new_file_globs(module):
    """按模块 owned 目录与模块标识生成默认拒绝下的合法新建路径白名单模式（纯核/Sprout + 三层原生测试）。"""
    owned_paths = sorted({p for u in module['ownership']['owned'] for p in u['paths']})
    tokens = _slug_tokens(module['id'])
    globs = set()
    if owned_paths:
        parents = sorted({posixpath.dirname(p) or '.' for p in owned_paths})
        specific_parents = [d for d in parents if PurePosixPath(d).name not in CONTAINER_DIRS]
        container_parents = [d for d in parents if PurePosixPath(d).name in CONTAINER_DIRS]
        scoped_dirs = set(specific_parents)
        if len(specific_parents) > 1:
            try:
                common = posixpath.commonpath(specific_parents)
            except ValueError:
                common = ''
            if common and PurePosixPath(common).name not in CONTAINER_DIRS and '/' in common:
                scoped_dirs = {common}
        for d in sorted(scoped_dirs):
            for pattern in ('**/*kernel*', '**/*sprout*', '**/*seam*', '**/*policy*',
                            '**/*.spec.*', '**/*.test.*', '**/test_*'):
                globs.add(f'{d}/{pattern}')
        for d in sorted(container_parents):
            stems = {PurePosixPath(p).stem.split('.')[0] for p in owned_paths if (posixpath.dirname(p) or '.') == d}
            for token in sorted(stems | set(tokens)):
                prefix = '' if d == '.' else f'{d}/'
                globs.add(f'{prefix}*{token}*kernel*')
                globs.add(f'{prefix}*{token}*sprout*')
                globs.add(f'{prefix}*{token}*seam*')
                globs.add(f'{prefix}*{token}*.spec.*')
                globs.add(f'{prefix}*{token}*.test.*')
                globs.add(f'{prefix}test_*{token}*')
    else:
        for token in tokens:
            globs.add(f'src/{token}/**')
    for token in tokens:
        globs.add(f'tests/{token}/**')
        globs.add(f'test/{token}/**')
        globs.add(f'tests/contracts/*{token}*')
        globs.add(f'test/contracts/*{token}*')
        globs.add(f'tests/e2e/*{token}*')
        globs.add(f'test/e2e/*{token}*')
        globs.add(f'e2e/*{token}*')
    return sorted(globs)


def forbidden_imports(module):
    """纯状态核与 Sprout 旁路单元严禁引入的 IO/框架/数据库/网络/动态导入依赖列表。"""
    banned = set(DEFAULT_FORBIDDEN_IMPORTS)
    for smell in module.get('smells', ()):
        for dep in smell.get('heavyDependencies', ()):
            low = dep.lower()
            for key, pkgs in HEAVY_HINT_IMPORTS.items():
                if key in low:
                    banned.update(pkgs)
            if re.fullmatch(r'[@A-Za-z0-9_./*-]+', dep.strip()):
                banned.add(dep.strip())
    return sorted(banned)


def contract_targets(module, edges, shared_objects=(), level=None, peer_levels=None):
    """导出与当前模块关联的跨模块边界契约测试靶点（含量化 L0 邻接隔离需求）。"""
    peer_levels = peer_levels or {}
    targets = []
    for b in sorted(edges, key=lambda x: x['id']):
        if b['kind'] != 'relation':
            continue
        peers = [mid for mid in b['moduleIds'] if mid != module['id']]
        p_levels = {mid: peer_levels.get(mid) for mid in peers}
        has_l0_peer = any(lv == 'L0' for lv in p_levels.values())
        shared_refs = sorted(
            o['ref'] for o in shared_objects
            if module['id'] in o['moduleIds'] and (not peers or set(peers) & set(o['moduleIds']))
        )
        required = bool(
            b['aligned']
            and b['diagnosticStatus'] in ('VERIFIED', 'DRIFT')
            and (level in ('L2', 'L3') or has_l0_peer)
        )
        targets.append(dict(
            boundaryId=b['id'],
            relationKind=b['relationKind'],
            moduleIds=list(b['moduleIds']),
            peerModuleIds=peers,
            peerGovernanceLevels=p_levels,
            diagnosticStatus=b['diagnosticStatus'],
            aligned=b['aligned'],
            sharedObjectRefs=shared_refs,
            required=required,
        ))
    return targets


def build_test_targets(machines, c_targets, level):
    """按三层原生测试网组织模块测试靶点：Tier 1 状态矩阵单测、Tier 2 跨模块契约、Tier 3 定向协调冒烟。"""
    tier1 = []
    tier3 = []
    for sm in machines:
        non_entry = [t for t in sm['transitions'] if not t.get('entry')]
        tier1.append(dict(
            stateMachineId=sm['id'],
            kind=sm['kind'],
            verifiedTransitions=sorted(t['id'] for t in non_entry if t['kind'] == 'allowed' and t['diagnosticStatus'] == 'VERIFIED'),
            forbiddenTransitions=sorted(t['id'] for t in non_entry if t['kind'] == 'forbidden'),
            driftTransitions=sorted(t['id'] for t in non_entry if t['kind'] == 'allowed' and t['diagnosticStatus'] == 'DRIFT'),
            planTransitions=sorted(t['id'] for t in non_entry if t['kind'] == 'allowed' and t['diagnosticStatus'] == 'PLAN'),
            gapTransitions=sorted(t['id'] for t in non_entry if t['kind'] == 'allowed' and t['diagnosticStatus'] == 'GAP'),
            invariants=[v['id'] for v in sm['invariants']],
            required=level in ('L2', 'L3'),
        ))
        if sm['kind'] == 'coordination-protocol' or len(set(sm['moduleIds'])) > 1:
            tier3.append(dict(
                stateMachineId=sm['id'],
                kind=sm['kind'],
                moduleIds=list(sm['moduleIds']),
                required=level in ('L2', 'L3'),
            ))
    return dict(tier1UnitMatrix=tier1, tier2Boundaries=copy.deepcopy(c_targets), tier3TargetedSmoke=tier3)


def ratchet_metadata(module, items, machines, edges):
    """区分模型级违规条目计数（不随多文件 codeUnit 放大）与受控文件级棘轮特征列表。"""
    drift_transitions = sorted(
        f"{sm['id']}#{t['id']}"
        for sm in machines
        for t in sm['transitions']
        if not t.get('entry') and t['diagnosticStatus'] == 'DRIFT'
    )
    drift_boundaries = sorted(b['id'] for b in edges if b['diagnosticStatus'] == 'DRIFT')
    smell_refs = sorted(s['id'] for s in module['smells'])
    model_metrics = dict(
        driftTransitions=dict(baseline=len(drift_transitions), rule='no-increase', refs=drift_transitions),
        driftBoundaries=dict(baseline=len(drift_boundaries), rule='no-increase', refs=drift_boundaries),
        architectureSmells=dict(baseline=len(smell_refs), rule='no-increase', refs=smell_refs),
    )
    all_paths = sorted({p for i in items for p in i['targetScope']['paths']})
    file_metrics = [
        dict(
            path=p,
            metrics=sorted({i['ratchetPolicy']['metric'] for i in items if p in i['targetScope']['paths']}),
            itemIds=sorted(i['id'] for i in items if p in i['targetScope']['paths']),
            symbolCount=sum(1 for i in items for loc in i['codeLocations'] if loc['path'] == p and loc.get('symbol')),
            rule='no-increase',
        )
        for p in all_paths
    ]
    return model_metrics, file_metrics


def handoff(level, items, machines, module, *, edges=(), shared_objects=(), peer_levels=None):
    entangled = sorted({p for u in module['ownership']['entangledDrift'] for p in u['paths']})
    baselines = [dict(itemId=i['id'], metric=i['ratchetPolicy']['metric'], baseline=i['ratchetPolicy']['baseline'],
                      scopePaths=i['ratchetPolicy']['scopePaths']) for i in items]
    if level == 'L0':
        return dict(level='L0', status='deferred', gates=[], reason='负责人显式暂缓；只作为邻接黑盒禁区，不生成强制门禁任务')
    new_globs = allowed_new_file_globs(module)
    banned_imports = forbidden_imports(module)
    c_targets = contract_targets(module, edges, shared_objects, level=level, peer_levels=peer_levels)
    t_targets = build_test_targets(machines, c_targets, level)
    model_metrics, file_metrics = ratchet_metadata(module, items, machines, edges)
    base = dict(level=level, ratchetBaselines=baselines,
                modelMetrics=model_metrics, fileMetrics=file_metrics,
                allowedNewFileGlobs=new_globs, forbiddenImports=banned_imports,
                contractTargets=c_targets, testTargets=t_targets,
                sprout=dict(rule='新增逻辑以零依赖纯单元旁路挂载', forbidInlineInto=entangled))
    if level == 'L1':
        return dict(base, gates=['ratchet-no-increase', 'sprout-only-new-logic'])
    seams = [dict(itemId=i['id'], pattern=i['pattern'], paths=i['targetScope']['paths']) for i in items]
    tests = [dict(stateMachineId=sm['id'], events=[e['id'] for e in sm['events']],
                  cells=sum(len(r['cells']) for r in sm['matrix']), invariants=[v['id'] for v in sm['invariants']])
             for sm in machines]
    if level == 'L2':
        return dict(base, seamExtraction=seams, matrixTests=tests, gates=['ratchet-no-increase', 'pure-seam-matrix-tests'])
    return dict(base, seamExtraction=seams, matrixTests=tests,
                boundaryIsolation=sorted({p for u in module['ownership']['owned'] for p in u['paths']}),
                gates=['ratchet-no-increase', 'boundary-isolation', 'headless-harness'])


def plan(ir, proj, decisions=()):
    claims = {f"{c['id']}@{c['version']}": c for c in proj['claims']}
    entangled_all = {u['id']: u for u in proj['codeOwnership']['entangledDrift']}
    items = []
    for sm in ir['stateMachines']:
        for t in sm['transitions']:
            if t['diagnosticStatus'] != 'DRIFT':
                continue
            paths = sorted({p for u in t['codeUnits'] for p in u['paths']})
            ent = sorted({p for u in t['codeUnits'] if u['bucket'] == 'entangledDrift' for p in u['paths']})
            items.append(make_item('drift-transition', f"{sm['id']}#{t['id']}",
                                   problem=f"{sm['name']}：{t['fromStateId']} --{t['eventId']}--> {t['target']} 为 DRIFT；" + '；'.join(t['reasons']),
                                   module_ids=sm['moduleIds'], paths=paths, evidence=t['evidenceRefs'],
                                   locations=[dict(path=p, symbol='') for p in paths], entangled_paths=ent))
    for b in ir['boundaries']:
        if b['diagnosticStatus'] != 'DRIFT':
            continue
        if b['kind'] == 'relation':
            owned = [u for u in proj['codeOwnership']['owned'] if u['moduleId'] in b['fromModuleIds']]
            paths = sorted({p for u in owned for p in u['paths']})
            items.append(make_item('drift-relation', b['id'], problem=f"{b['fromName']} {b['relationKind']} {b['toName']}：" + '；'.join(b['reasons']),
                                   module_ids=b['moduleIds'], paths=paths, evidence=b['evidenceRefs'],
                                   locations=[dict(path=p, symbol='') for p in paths]))
        elif b['kind'] == 'entangled-drift':
            unit = entangled_all[b['id']]
            items.append(make_item('entangled-drift', b['id'], problem='；'.join(b['reasons']), module_ids=unit['moduleIds'],
                                   paths=unit['paths'], evidence=unit['sourceRefs'] + b['evidenceRefs'],
                                   locations=[dict(path=p, symbol='') for p in unit['paths']], entangled_paths=unit['paths']))
        else:
            items.append(make_item('shared-infra-reverse', b['id'], problem='；'.join(b['reasons']), module_ids=b['moduleIds'],
                                   paths=b['paths'], evidence=b['evidenceRefs'],
                                   locations=[dict(path=p, symbol='') for p in b['paths']]))
    for module in ir['modules']:
        for s in module['smells']:
            if any(i['source']['ref'] == s['id'] for i in items):
                continue
            ent = sorted({p for u in proj['codeOwnership']['entangledDrift'] if set(u['moduleIds']) & {module['id']} for p in u['paths']})
            evidence = sorted({r for loc in s['locations'] for r in loc['sourceRefs']})
            smell_modules = sorted({m['id'] for m in ir['modules'] if any(x['id'] == s['id'] for x in m['smells'])})
            items.append(make_item('smell', s['id'], problem=s['description'], module_ids=smell_modules,
                                   paths=[loc['path'] for loc in s['locations']], evidence=evidence,
                                   locations=[dict(path=loc['path'], symbol=loc['symbol']) for loc in s['locations']],
                                   smell=s['kind'], entangled_paths=ent,
                                   extra=dict(heavyDependencies=list(s['heavyDependencies']))))
    accepted, rejected = [], []
    for item in sorted(items, key=lambda i: i['id']):
        problems = check_item(item)
        (rejected if problems else accepted).append(dict(id=item['id'], problems=problems) if problems else item)
    by_module = {}
    for decision in decisions:
        check_decision(decision)
        if decision['moduleId'] in by_module:
            raise ModelError('同一模块只能有一条当前治理决策')
        by_module[decision['moduleId']] = decision
    modules = []
    for module in ir['modules']:
        mine = [i for i in accepted if module['id'] in i['targetScope']['moduleIds']]
        machines = [sm for sm in ir['stateMachines'] if module['id'] in sm['moduleIds']]
        edges = [b for b in ir['boundaries'] if module['id'] in b['moduleIds']]
        binding = module_binding(module, mine, machines, edges)
        decision = by_module.get(module['id'])
        if decision is None:
            state = dict(status='draft', level=None, owner=None, reason='尚无负责人拍板；保持草案', approvedDigest=None)
            output = None
        elif decision['bindingDigest'] != binding:
            state = dict(status='needs-review', level=None, previousLevel=decision['level'], owner=decision['owner'],
                         reason='模型或检验结果变化，原决策绑定的模块摘要已过期；须负责人复核后才能放行',
                         approvedDigest=decision['bindingDigest'])
            output = None
        else:
            state = dict(status='deferred' if decision['level'] == 'L0' else 'approved', level=decision['level'],
                         owner=decision['owner'], reason=decision['reason'], approvedDigest=binding)
            peer_levels = {mid: dec['level'] for mid, dec in by_module.items() if mid != module['id']}
            output = handoff(decision['level'], mine, machines, module,
                             edges=edges, shared_objects=ir.get('sharedObjects', ()), peer_levels=peer_levels)
        recommended = 'L0' if not mine else 'L2' if any(i['source']['kind'] == 'drift-transition' or i['pattern'] == 'functional-core-imperative-shell' for i in mine) else 'L1'
        modules.append(dict(moduleId=module['id'], itemIds=[i['id'] for i in mine], bindingDigest=binding,
                            recommendedLevel=recommended, decision=state, handoff=output))
    unknown = set(by_module) - {m['id'] for m in ir['modules']}
    if unknown:
        raise ModelError('治理决策指向不存在的模块: ' + ', '.join(sorted(unknown)))
    return dict(plannerVersion='1.0', smellToPattern=dict(SMELL_TO_PATTERN), sourceToPattern=dict(SOURCE_TO_PATTERN),
                items=accepted, rejected=rejected, modules=modules,
                policy='只对有本仓证据的病灶与漂移出处方；未经负责人确认的模块保持草案，摘要过期须复核。')


def decision_for(ir, module_id, level, owner, reason):
    """按当前模块治理摘要生成决策记录（负责人拍板后保存）。"""
    module = next((m for m in ir['governance']['modules'] if m['moduleId'] == module_id), None)
    if module is None:
        raise ModelError('模块不存在')
    decision = dict(moduleId=module_id, level=level, owner=owner, reason=reason, bindingDigest=module['bindingDigest'])
    check_decision(decision)
    return decision


if __name__ == '__main__':
    print(json.dumps(dict(smellToPattern=SMELL_TO_PATTERN, patterns=PATTERNS), ensure_ascii=False, indent=2))
