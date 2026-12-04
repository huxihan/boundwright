"""模块 5 变更波及驱动的最小回归命令路由器（regression_router）。

按三级变更半径将 git diff 变更文件集或模块 4 change-control-packet 映射为最小必跑宿主命令：
- Radius 0 (out-of-scope-blocked)：触碰非受控路径或 L0 黑盒禁区 → 立即阻断，不跑慢测试；
- Radius 1 (module-internal)：仅触及单模块私有实现/纯核/单测 → 仅跑本模块静态边界检查 + Tier 1 原生单测 + watchedPaths 精确命中的 active 回归防线；
- Radius 2 (cross-boundary-escalated)：触及模块公开交接入口、跨模块边界、共享对象或跨模块派生模板 → 自动升级加跑关联 Tier 2 契约测试与 Tier 3 定向 E2E 冒烟测试。
"""
import sys
from pathlib import Path

from hardening_store import HardeningError
from hardening_gates import check_diff_scope, collect_git_changes, matches_any_glob


def _guard_matches_path(guard: dict, rel_path: str) -> bool:
    if rel_path == guard.get('boundTestFile'):
        return True
    rel_prefix = rel_path.rstrip('/') + '/'
    for wp in guard.get('watchedPaths', ()):
        if not wp:
            continue
        wp_prefix = wp.rstrip('/') + '/'
        if rel_path == wp or rel_path.startswith(wp_prefix) or wp.startswith(rel_prefix):
            return True
    return False


def _guard_matches_changes(guard: dict, changed_list: list[str]) -> bool:
    return any(_guard_matches_path(guard, rel) for rel in changed_list)


def _file_owner_modules(rel_path: str, manifest: dict):
    owners = []
    mod_by_id = {m['moduleId']: m for m in manifest.get('modules', ())}
    for mod in manifest.get('modules', ()):
        if mod.get('mode') != 'active-hardening':
            continue
        mid = mod['moduleId']
        if (
            rel_path in set(mod.get('ownedPaths', ()))
            or rel_path in set(mod.get('pureKernelPaths', ()))
            or matches_any_glob(rel_path, mod.get('allowedNewFileGlobs', ()))
        ):
            owners.append(mid)
    for guard in manifest.get('coverageLedger', {}).get('regressionGuards', ()):
        if guard.get('status') != 'active':
            continue
        mid = guard.get('moduleId')
        if mid in mod_by_id and mod_by_id[mid].get('mode') == 'active-hardening' and _guard_matches_path(guard, rel_path):
            if mid not in owners:
                owners.append(mid)
    for gate in manifest.get('freshnessGates', ()):
        watch = list(gate.get('sourcePaths', ())) + [gate.get('targetPath', '')]
        if any(rel_path == wp or rel_path.startswith(wp.rstrip('/') + '/') for wp in watch if wp):
            for mid in gate.get('moduleIds', ()):
                if mid not in owners:
                    owners.append(mid)
    return owners


def _collect_all_active_commands(manifest: dict, module_filter=None):
    selected = set(module_filter) if module_filter else {
        m['moduleId'] for m in manifest['modules'] if m.get('mode') == 'active-hardening'
    }
    mod_by_id = {m['moduleId']: m for m in manifest['modules']}
    ordered = []
    by_cmd: dict[str, dict] = {}

    def _add(cmd, tier, mids, reason, guard_id=None):
        if not cmd:
            return
        if cmd in by_cmd:
            existing = by_cmd[cmd]
            existing['moduleIds'] = sorted(set(existing['moduleIds']) | set(mids))
            if guard_id:
                gids = existing.setdefault('guardIds', [])
                if guard_id not in gids:
                    gids.append(guard_id)
            return
        entry = dict(command=cmd, tier=tier, moduleIds=sorted(set(mids)), reason=reason)
        if guard_id:
            entry['guardIds'] = [guard_id]
        by_cmd[cmd] = entry
        ordered.append(entry)

    for mod in manifest['modules']:
        mid = mod['moduleId']
        if mid not in selected or mod.get('mode') != 'active-hardening':
            continue
        for scmd in mod.get('staticCheckCommands', ()):
            _add(scmd, 'static', [mid], f'模块 {mid} 静态边界/类型检查')
    for mod in manifest['modules']:
        mid = mod['moduleId']
        if mid not in selected or mod.get('mode') != 'active-hardening':
            continue
        for ucmd in mod['testSuites'].get('tier1Unit', ()):
            _add(ucmd, 'tier1', [mid], f'模块 {mid} Tier 1 原生单测')
    for guard in manifest.get('coverageLedger', {}).get('regressionGuards', ()):
        if guard.get('status') != 'active':
            continue
        mid = guard.get('moduleId')
        if mid not in selected or mod_by_id.get(mid, {}).get('mode') != 'active-hardening':
            continue
        _add(
            guard.get('command'),
            'guard',
            [mid],
            f"模块 {mid} 回归防线 {guard['guardId']}：{guard.get('scenario', '')}",
            guard_id=guard['guardId'],
        )
    for mod in manifest['modules']:
        mid = mod['moduleId']
        if mid not in selected or mod.get('mode') != 'active-hardening':
            continue
        for citem in mod['testSuites'].get('tier2Contracts', ()):
            _add(citem['command'], 'tier2', [mid] + list(citem.get('peerModuleIds', ())),
                 f"跨模块边界 {citem['boundaryId']} Tier 2 契约测试")
    for mod in manifest['modules']:
        mid = mod['moduleId']
        if mid not in selected or mod.get('mode') != 'active-hardening':
            continue
        for sitem in mod['testSuites'].get('tier3Smoke', ()):
            _add(sitem['command'], 'tier3', [mid],
                 f"高风险协调链路 {sitem.get('stateMachineId', mid)} Tier 3 定向冒烟测试")
    return ordered


def compute_minimal_route(manifest: dict, *, change_packet: dict | None = None,
                          changed_files=None, added_files=None,
                          workspace_root: Path | None = None,
                          module_ids=None, base_ref: str | None = None):
    """计算最小必跑宿主回归命令组合。"""
    if change_packet is not None and change_packet.get('status') == 'blocked':
        return dict(
            status='blocked',
            radius=0,
            classification='upstream-packet-blocked',
            touchedModules=[change_packet['scope']['moduleId']],
            escalationReasons=[],
            violations=list(change_packet.get('blockers', ())),
            commands=[],
        )

    if changed_files is None and workspace_root is not None and (Path(workspace_root) / '.git').exists():
        changed_files, git_added = collect_git_changes(Path(workspace_root), base_ref=base_ref)
        if added_files is None:
            added_files = git_added
    changed_list = sorted(set(changed_files or ()))
    added_list = sorted(set(added_files or ()))

    scoped_mids = list(module_ids) if module_ids else (
        [change_packet['scope']['moduleId']] if change_packet is not None else None
    )

    # 若提供了施工契约包或显式变更文件，先过默认拒绝范围守卫（Radius 0）
    if changed_list:
        scope_target = change_packet if change_packet is not None else manifest
        scope_res = check_diff_scope(
            scope_target,
            changed_files=changed_list,
            added_files=added_list,
            module_ids=scoped_mids,
        )
        if not scope_res['passed']:
            return dict(
                status='blocked',
                radius=0,
                classification='out-of-scope-blocked',
                touchedModules=scoped_mids or [],
                escalationReasons=[],
                violations=scope_res['violations'],
                commands=[],
            )

    # 识别触及的模块
    touched = set(scoped_mids or ())
    for rel in changed_list:
        touched.update(_file_owner_modules(rel, manifest))
    if not touched and change_packet is not None:
        touched.add(change_packet['scope']['moduleId'])

    mod_by_id = {m['moduleId']: m for m in manifest['modules']}
    active_touched = sorted(mid for mid in touched if mid in mod_by_id and mod_by_id[mid].get('mode') == 'active-hardening')

    # 判定是否触发跨界升级（Radius 2）
    escalation_reasons = []
    touched_boundaries = set()
    triggered_freshness = []

    if change_packet is not None:
        if change_packet.get('changesHandoff') or change_packet.get('request', {}).get('changesHandoff'):
            escalation_reasons.append('施工契约包显式声明修改跨模块交接（changesHandoff=true）')
        for bid in change_packet.get('request', {}).get('boundaryIds', ()):
            touched_boundaries.add(bid)
            escalation_reasons.append(f'施工契约包触及跨模块边界 {bid}')

    if len(active_touched) > 1:
        escalation_reasons.append('单次变更同时触及多个业务模块: ' + ', '.join(active_touched))

    shared_paths = {
        p
        for paths in manifest.get('routingIndex', {}).get('sharedObjectPaths', {}).values()
        for p in paths
    }
    infra_paths = {
        p
        for z in manifest.get('protectedZones', ())
        if z.get('kind') == 'shared-infra'
        for p in z.get('paths', ())
    }

    for rel in changed_list:
        if rel in shared_paths or rel in infra_paths:
            escalation_reasons.append(f'修改了共享对象或共享技术底座文件 {rel}')
        for mid in active_touched:
            if rel in set(mod_by_id[mid].get('publicEntryPaths', ())):
                escalation_reasons.append(f'修改了模块 {mid} 的跨模块公开交接入口 {rel}')
        for gate in manifest.get('freshnessGates', ()):
            watch = list(gate.get('sourcePaths', ())) + [gate.get('targetPath', '')]
            if any(rel == wp or rel.startswith(wp.rstrip('/') + '/') for wp in watch if wp):
                triggered_freshness.append(gate['id'])
                escalation_reasons.append(f"触及跨模块派生资产门禁 {gate['id']} 监控路径 {rel}")

    escalated = bool(escalation_reasons)
    radius = 2 if escalated else 1
    classification = 'cross-boundary-escalated' if escalated else 'module-internal'

    commands = []
    by_cmd: dict[str, dict] = {}

    def _emit(cmd, tier, mids, reason, guard_id=None):
        if not cmd:
            return
        if cmd in by_cmd:
            existing = by_cmd[cmd]
            existing['moduleIds'] = sorted(set(existing['moduleIds']) | set(mids))
            if guard_id:
                gids = existing.setdefault('guardIds', [])
                if guard_id not in gids:
                    gids.append(guard_id)
            return
        entry = dict(command=cmd, tier=tier, moduleIds=sorted(set(mids)), reason=reason)
        if guard_id:
            entry['guardIds'] = [guard_id]
        by_cmd[cmd] = entry
        commands.append(entry)

    for mid in active_touched:
        mod = mod_by_id[mid]
        for scmd in mod.get('staticCheckCommands', ()):
            _emit(scmd, 'static', [mid], f'模块 {mid} 原生静态边界检查')
        for ucmd in mod['testSuites'].get('tier1Unit', ()):
            _emit(ucmd, 'tier1', [mid], f'模块 {mid} 模块内 Tier 1 原生单测')

    # 按 watchedPaths（及防线绑定测试文件）精确匹配 active 回归防线命令，跳过无关源文件的防线
    if changed_list:
        active_set = set(active_touched)
        for guard in manifest.get('coverageLedger', {}).get('regressionGuards', ()):
            if guard.get('status') != 'active':
                continue
            gmid = guard.get('moduleId')
            if gmid not in active_set:
                continue
            if _guard_matches_changes(guard, changed_list):
                _emit(
                    guard.get('command'),
                    'guard',
                    [gmid],
                    f"受保护路径命中回归防线 {guard['guardId']}：{guard.get('scenario', '')}",
                    guard_id=guard['guardId'],
                )

    if escalated:
        # 追加关联边界的 Tier 2 契约测试（本模块及对端已获批模块登记的同一边界契约测试）与 Tier 3 定向冒烟测试
        for mid in active_touched:
            mod = mod_by_id[mid]
            for citem in mod['testSuites'].get('tier2Contracts', ()):
                if not touched_boundaries or citem['boundaryId'] in touched_boundaries:
                    _emit(
                        citem['command'],
                        'tier2',
                        [mid] + list(citem.get('peerModuleIds', ())),
                        f"跨界改动升级：边界 {citem['boundaryId']} Tier 2 契约测试",
                    )
            for sitem in mod['testSuites'].get('tier3Smoke', ()):
                _emit(
                    sitem['command'],
                    'tier3',
                    [mid],
                    f"跨界改动升级：协调链路 {sitem.get('stateMachineId', mid)} Tier 3 定向 E2E 冒烟",
                )
        for other_mod in manifest['modules']:
            omid = other_mod['moduleId']
            if omid in active_touched or other_mod.get('mode') != 'active-hardening':
                continue
            for citem in other_mod['testSuites'].get('tier2Contracts', ()):
                if set(citem.get('peerModuleIds', ())) & set(active_touched):
                    if not touched_boundaries or citem['boundaryId'] in touched_boundaries:
                        _emit(
                            citem['command'],
                            'tier2',
                            [omid] + list(citem.get('peerModuleIds', ())),
                            f"邻接对端边界保护：{citem['boundaryId']} Tier 2 契约测试",
                        )

    return dict(
        status='ready',
        radius=radius,
        classification=classification,
        touchedModules=active_touched,
        triggeredFreshnessGates=sorted(set(triggered_freshness)),
        escalationReasons=sorted(set(escalation_reasons)),
        violations=[],
        commands=commands,
    )
