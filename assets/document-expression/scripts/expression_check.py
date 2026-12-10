"""蓝图交付包机械校验、离线零外部请求检查、影响分析与跨快照 blueprint_diff 演进进退对比。"""
import argparse
import copy
from html.parser import HTMLParser
import json
import posixpath
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'understanding-model/scripts'))
from understanding_model_api import (ModelError, affected, current, current_refs, digest, index,  # noqa: E402
                                     reanchor_successors, ref, relative_path)
from expression_readiness import verify_readiness, check_config, binding  # noqa: E402

LEVEL_RANK = {'L0': 0, 'L1': 1, 'L2': 2, 'L3': 3}
REQUIRED_JSON = ('model.json', 'config.json', 'readiness.json', 'decisions.json', 'statechart-ir.json', 'manifest.json')


class _CssContextExtractor(HTMLParser):
    """提取 HTML 中所有 <style> 块正文与元素内联 style 属性值，忽略 <script> 脚本文本。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._in_style = False
        self.chunks = []

    def _collect_inline_style(self, attrs):
        for name, value in attrs:
            if name and name.lower() == 'style' and value:
                self.chunks.append(value)

    def handle_starttag(self, tag, attrs):
        if tag.lower() == 'style':
            self._in_style = True
        self._collect_inline_style(attrs)

    def handle_startendtag(self, tag, attrs):
        self._collect_inline_style(attrs)

    def handle_endtag(self, tag):
        if tag.lower() == 'style':
            self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            self.chunks.append(data)


def check_offline_html(text, path, errors):
    """机械检查单文件 HTML 不含外部 CDN、远程样式/脚本、运行时网络请求或未替换的模板占位符。"""
    legacy_ns = 'A' + 'EK'
    if re.search(rf'<script[^>]*id="statechart-ir-data"[^>]*>\s*__(?:BW|{legacy_ns})_[A-Z0-9_]+__\s*</script>', text, flags=re.I):
        errors.append(path + ': 离线检查器存在未替换的数据占位符')
    stripped = re.sub(r'<script[^>]*type="application/json"[^>]*>.*?</script>', '', text, flags=re.S | re.I)
    stripped = stripped.replace('http://www.w3.org/2000/svg', '')
    if re.search(rf'__(?:BW_(?!RUNTIME__)[A-Z0-9_]+|{legacy_ns}_[A-Z0-9_]+)__', stripped):
        errors.append(path + ': 离线检查器存在未替换的模板占位符')
    if re.search(r'(?:src|href)\s*=\s*["\']\s*(?:https?:|//)', stripped, flags=re.I):
        errors.append(path + ': 离线检查器禁止引用外部网络资源')
    css_extractor = _CssContextExtractor()
    css_extractor.feed(stripped)
    css_extractor.close()
    css_text = '\n'.join(css_extractor.chunks)
    if re.search(r'@import\s+url\(|@import\s+["\']\s*(?:https?:|//)|url\(\s*["\']?\s*(?:https?:|//)', css_text, flags=re.I):
        errors.append(path + ': 离线检查器禁止加载远程样式或字体')
    if re.search(r'\b(?:fetch\s*\(|new\s+XMLHttpRequest\b|new\s+WebSocket\b)', stripped):
        errors.append(path + ': 离线检查器禁止发起运行时网络请求')


def validate(files, *, check_regeneration=True):
    errors = []
    try:
        for name in files:
            relative_path(name)
        missing_core = [k for k in REQUIRED_JSON if k not in files]
        if missing_core:
            return ['缺少核心交付文件: ' + ', '.join(missing_core)]
        model, config, readiness, decisions, ir, manifest = [json.loads(files[name]) for name in REQUIRED_JSON]
        for label, obj in [('model', model), ('config', config), ('statechart-ir', ir), ('manifest', manifest)]:
            if not isinstance(obj, dict) or obj.get('contractVersion') != '1.0':
                errors.append(f'{label}: 不支持的契约版本；第四模块只接受 1.0 单轨契约')
        if errors:
            return errors

        errors += check_config(config, model)
        if not isinstance(readiness, list) or not readiness:
            errors.append('readiness: 必须为非空数组')
            return errors
        for ready in readiness:
            verify_readiness(model, ready)

        if manifest['model'] != binding(model) or manifest['configId'] != config['id']:
            errors.append('manifest: 模型或配置绑定不匹配')
        if manifest['readinessIds'] != [r['id'] for r in readiness]:
            errors.append('manifest: 就绪记录不匹配')
        if manifest.get('statechartIr') != dict(path='statechart-ir.json', digest=digest(files['statechart-ir.json'])):
            errors.append('manifest: statechart-ir 摘要不匹配')

        allowed = {r for x in readiness if x['status'] == 'eligible' for r in x['includedRefs']}
        allowed |= {ref(m) for m in current(model['modules']) if m['status'] != 'retired'}
        latest = current_refs(model) | set(reanchor_successors(model))

        def check_refs(values, label):
            for value in values:
                if value not in latest or value not in allowed:
                    errors.append(label + ': 失效或未就绪模型引用 ' + value)

        pages = {p['path']: p for p in manifest['pages']}
        if len(pages) != len(manifest['pages']):
            errors.append('manifest: 页面路径重复')
        for path, page in pages.items():
            if path not in files:
                errors.append(path + ': 页面文件缺失')
                continue
            text = files[path].decode('utf-8')
            check_refs(page['modelRefs'], path)
            for anchor in page['anchors']:
                check_refs(anchor['modelRefs'], path)
                if not set(anchor['modelRefs']) <= set(page['modelRefs']) or f'id="{anchor["id"]}"' not in text:
                    errors.append(path + ': 锚点或映射缺失 ' + anchor['id'])
            for destination in re.findall(r'\]\(([^)]+)\)', text):
                split = urlsplit(destination)
                if split.scheme or split.netloc:
                    errors.append(path + ': 核心资源不能依赖外部链接 ' + destination)
                    continue
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(split.path))) if split.path else path
                relative_path(target)
                if target not in files:
                    errors.append(path + ': 坏链接/缺失资源 ' + target)
                elif split.fragment and f'id="{unquote(split.fragment)}"' not in files[target].decode('utf-8'):
                    errors.append(path + ': 目标锚点不存在 ' + destination)

        assets = {a['path']: a for a in manifest['assets']}
        if len(assets) != len(manifest['assets']):
            errors.append('manifest: 资源路径重复')
        for path, asset in assets.items():
            if path not in files or digest(files[path]) != asset['digest']:
                errors.append(path + ': 资源缺失或摘要变化')
            if asset['fallbackPath'] not in pages:
                errors.append(path + ': 缺少可读静态替代页')

        insp_meta = manifest.get('inspector', {})
        insp_path = insp_meta.get('path', 'inspector.html')
        if insp_path not in assets or insp_path not in files or digest(files[insp_path]) != insp_meta.get('digest'):
            errors.append('inspector.html: 离线把关台缺失或摘要不匹配')
        else:
            check_offline_html(files[insp_path].decode('utf-8'), insp_path, errors)

        for diagram in manifest['diagrams']:
            check_refs(diagram['modelRefs'], diagram['id'])
            for key in ('sourcePath', 'imagePath'):
                if diagram[key] not in assets or diagram[key] not in files:
                    errors.append(diagram['id'] + ': 图源或静态图像未登记或缺失 ' + diagram[key])
            fb = diagram['fallbackPath']
            if fb not in pages or fb not in files:
                errors.append(diagram['id'] + ': 图形缺少可读替代页')
            elif diagram['kind'] == 'statechart':
                fb_text = files[fb].decode('utf-8')
                if 'State x Event 完备性矩阵' not in fb_text or '迁移契约明细卡' not in fb_text:
                    errors.append(fb + ': 状态图静态兜底残缺（缺少完备性矩阵表或迁移契约卡）')

        declared = set(pages) | set(assets) | set(REQUIRED_JSON)
        peers = None
        if 'peers.json' in files or 'peers' in manifest:
            declared.add('peers.json')
            if 'peers.json' not in files:
                errors.append('peers.json: manifest 已声明跨仓对端配置但文件缺失')
            elif manifest.get('peers') != dict(path='peers.json', digest=digest(files['peers.json'])):
                errors.append('manifest: peers.json 摘要不匹配')
            else:
                peers = json.loads(files['peers.json'])
        if set(files) != declared:
            errors.append('包包含未登记文件或缺少声明文件')
        if not errors and check_regeneration:
            from expression_package import generate
            expected = generate(model, config, readiness, decisions, peers=peers)
            if files != expected:
                diff_names = sorted(k for k in set(files) ^ set(expected)) or sorted(
                    k for k in files if files[k] != expected[k]
                )
                errors.append('派生蓝图内容与模型/配置不一致（保留手改并报告冲突）: ' + ', '.join(diff_names))
    except ModelError as exc:
        errors.append(str(exc))
    except (KeyError, TypeError, ValueError, UnicodeError) as exc:
        errors.append('包结构/引用错误: ' + str(exc))
    return errors


def verify(files, *, check_regeneration=True):
    errors = validate(files, check_regeneration=check_regeneration)
    if errors:
        raise ModelError('\n'.join(errors))


def _check_ir(ir, label):
    if not isinstance(ir, dict) or ir.get('contractVersion') != '1.0' or 'stateMachines' not in ir or 'governance' not in ir:
        raise ModelError(f'{label}: 无效或不支持的 statechart-ir 版本')


def blueprint_diff(old_ir, new_ir):
    """跨快照 statechart-ir 确定性演进进退对比与退步红灯判定。"""
    _check_ir(old_ir, 'old_ir')
    _check_ir(new_ir, 'new_ir')
    progress, regressions = [], []

    old_sms = {sm['id']: sm for sm in old_ir['stateMachines']}
    new_sms = {sm['id']: sm for sm in new_ir['stateMachines']}

    for sm_id in sorted(set(old_sms) | set(new_sms)):
        osm, nsm = old_sms.get(sm_id), new_sms.get(sm_id)
        old_tr = {t['id']: t for t in (osm['transitions'] if osm else ()) if not t['entry']}
        new_tr = {t['id']: t for t in (nsm['transitions'] if nsm else ()) if not t['entry']}
        for tid in sorted(set(old_tr) | set(new_tr)):
            ot, nt = old_tr.get(tid), new_tr.get(tid)
            key = f'{sm_id}#{tid}'
            ob = 'FORBIDDEN' if (ot and ot['kind'] == 'forbidden') else (ot['diagnosticStatus'] if ot else None)
            nb = 'FORBIDDEN' if (nt and nt['kind'] == 'forbidden') else (nt['diagnosticStatus'] if nt else None)
            if ob == nb:
                continue
            if ob == 'PLAN' and nb == 'VERIFIED':
                progress.append(dict(kind='plan-realized', scope='transition', ref=key, before=ob, after=nb,
                                     detail='规划迁移已补齐实现证据并转为 VERIFIED'))
            elif ob == 'DRIFT' and nb in (None, 'VERIFIED', 'FORBIDDEN'):
                progress.append(dict(kind='drift-removed', scope='transition', ref=key, before=ob, after=nb or 'REMOVED',
                                     detail='DRIFT 腐化或绕行路径已清除或收口'))
            elif ob == 'GAP' and nb in ('VERIFIED', 'PLAN', 'FORBIDDEN'):
                progress.append(dict(kind='gap-closed', scope='transition', ref=key, before=ob, after=nb,
                                     detail='未知去向 GAP 迁移已明确契约'))
            elif ob == 'VERIFIED' and nb in ('DRIFT', 'GAP'):
                regressions.append(dict(kind='verified-degraded', scope='transition', ref=key, before=ob, after=nb,
                                        detail=f'原 VERIFIED 迁移退化为 {nb}'))
            elif nb == 'DRIFT' and ob != 'DRIFT':
                regressions.append(dict(kind='new-drift', scope='transition', ref=key, before=ob or 'ABSENT', after=nb,
                                        detail='新增或恶化为 DRIFT 迁移路径'))
            elif nb == 'GAP' and ob != 'GAP':
                regressions.append(dict(kind='new-gap', scope='transition', ref=key, before=ob or 'ABSENT', after=nb,
                                        detail='引入新的 GAP 未知迁移分支'))

        # 完备性矩阵盲区对比
        old_cells = {(r['stateId'], c['eventId']): c['result'] for r in (osm['matrix'] if osm else ()) for c in r['cells']}
        new_cells = {(r['stateId'], c['eventId']): c['result'] for r in (nsm['matrix'] if nsm else ()) for c in r['cells']}
        for pair in sorted(set(old_cells) | set(new_cells)):
            oc, nc = old_cells.get(pair), new_cells.get(pair)
            ckey = f'{sm_id}:{pair[0]}×{pair[1]}'
            if oc == 'UNHANDLED_GAP' and nc in ('TRANSITION', 'FORBIDDEN', 'NOT_APPLICABLE'):
                progress.append(dict(kind='unhandled-gap-closed', scope='matrix', ref=ckey, before=oc, after=nc,
                                     detail='状态×事件未定义盲区已闭合'))
            elif nc == 'UNHANDLED_GAP' and oc != 'UNHANDLED_GAP':
                regressions.append(dict(kind='new-unhandled-gap', scope='matrix', ref=ckey, before=oc or 'ABSENT', after=nc,
                                        detail='引入新的 UNHANDLED_GAP 未定义事件盲区'))

        # 死锁、不可达与不变量反例对比
        old_dl = {d['stateId'] for d in (osm['verification']['deadlocks'] if osm else ())}
        new_dl = {d['stateId'] for d in (nsm['verification']['deadlocks'] if nsm else ())}
        for sid in sorted(old_dl - new_dl):
            progress.append(dict(kind='risk-eliminated', scope='deadlock', ref=f'{sm_id}:{sid}', before='DEADLOCK', after='CLEAR',
                                 detail='非终态死锁已消除'))
        for sid in sorted(new_dl - old_dl):
            regressions.append(dict(kind='new-deadlock', scope='deadlock', ref=f'{sm_id}:{sid}', before='CLEAR', after='DEADLOCK',
                                    detail='引入新的非终态死锁状态'))

        old_ur = set(osm['verification']['unreachable'] if osm else ())
        new_ur = set(nsm['verification']['unreachable'] if nsm else ())
        for sid in sorted(old_ur - new_ur):
            progress.append(dict(kind='risk-eliminated', scope='unreachable', ref=f'{sm_id}:{sid}', before='UNREACHABLE', after='CLEAR',
                                 detail='孤立不可达状态已消除'))
        for sid in sorted(new_ur - old_ur):
            regressions.append(dict(kind='new-unreachable', scope='unreachable', ref=f'{sm_id}:{sid}', before='CLEAR', after='UNREACHABLE',
                                    detail='引入新的不可达孤立状态'))

        old_vi = {v['invariantId'] for v in (osm['verification']['violations'] if osm else ())}
        new_vi = {v['invariantId'] for v in (nsm['verification']['violations'] if nsm else ())}
        for inv_id in sorted(old_vi - new_vi):
            progress.append(dict(kind='risk-eliminated', scope='counterexample', ref=f'{sm_id}#{inv_id}', before='VIOLATED', after='SATISFIED',
                                 detail='不变量反例路径已消除'))
        for inv_id in sorted(new_vi - old_vi):
            regressions.append(dict(kind='new-counterexample', scope='counterexample', ref=f'{sm_id}#{inv_id}', before='SATISFIED', after='VIOLATED',
                                    detail='引入新的违反不变量反例路径'))

    # 跨模块边界、纠缠归属与底座反向依赖对比
    old_b = {(b['kind'], b['id']): b for b in old_ir['boundaries']}
    new_b = {(b['kind'], b['id']): b for b in new_ir['boundaries']}
    for bkey in sorted(set(old_b) | set(new_b)):
        ob, nb = old_b.get(bkey), new_b.get(bkey)
        ost = ob['diagnosticStatus'] if ob else None
        nst = nb['diagnosticStatus'] if nb else None
        if ost == nst:
            continue
        ref_id = f'{bkey[0]}:{bkey[1]}'
        if ost == 'PLAN' and nst == 'VERIFIED':
            progress.append(dict(kind='plan-realized', scope='boundary', ref=ref_id, before=ost, after=nst,
                                 detail='跨模块规划契约已兑现为 VERIFIED'))
        elif ost == 'DRIFT' and nst in (None, 'VERIFIED'):
            pkind = 'entangled-cleared' if bkey[0] in ('entangled-drift', 'shared-infra-reverse') else 'drift-removed'
            progress.append(dict(kind=pkind, scope='boundary', ref=ref_id, before=ost, after=nst or 'REMOVED',
                                 detail='跨模块越界、纠缠单元或底座反向依赖已清除'))
        elif ost == 'GAP' and nst in ('VERIFIED', 'PLAN'):
            progress.append(dict(kind='gap-closed', scope='boundary', ref=ref_id, before=ost, after=nst,
                                 detail='跨模块边界 GAP 已闭合'))
        elif ost == 'VERIFIED' and nst in ('DRIFT', 'GAP'):
            regressions.append(dict(kind='verified-degraded', scope='boundary', ref=ref_id, before=ost, after=nst,
                                    detail=f'原 VERIFIED 跨模块边界退化为 {nst}'))
        elif nst == 'DRIFT' and ost != 'DRIFT':
            regressions.append(dict(kind='new-boundary-drift', scope='boundary', ref=ref_id, before=ost or 'ABSENT', after=nst,
                                    detail='新增未豁免跨模块越界、纠缠归属或底座反向依赖'))
        elif nst == 'GAP' and ost != 'GAP':
            regressions.append(dict(kind='new-gap', scope='boundary', ref=ref_id, before=ost or 'ABSENT', after=nst,
                                    detail='引入新的跨模块边界 GAP'))

    # 模块治理挡位对比
    old_gov = {m['moduleId']: m['decision'] for m in old_ir['governance']['modules']}
    new_gov = {m['moduleId']: m['decision'] for m in new_ir['governance']['modules']}
    for mid in sorted(set(old_gov) | set(new_gov)):
        od, nd = old_gov.get(mid), new_gov.get(mid)
        if not od or not nd:
            continue
        ol, nl = od.get('level'), nd.get('level')
        if ol != nl and nl in LEVEL_RANK and (ol is None or LEVEL_RANK[nl] > LEVEL_RANK.get(ol, -1)):
            progress.append(dict(kind='governance-upgraded', scope='governance', ref=mid, before=ol or od['status'], after=nl,
                                 detail=f'模块治理挡位升挡至 {nl}'))
        elif ol in LEVEL_RANK and (nd['status'] == 'needs-review' or (nl in LEVEL_RANK and LEVEL_RANK[nl] < LEVEL_RANK[ol])):
            regressions.append(dict(kind='governance-degraded', scope='governance', ref=mid, before=ol, after=nl or nd['status'],
                                    detail='模块治理挡位降挡或因模型漂移失配待复核'))

    # 无主实现（ORPHAN_IMPL）澄清闭合进展对比
    old_orphans = {item['clusterId']: item for item in old_ir.get('understanding', {}).get('orphanTodos', ())}
    new_orphans = {item['clusterId']: item for item in new_ir.get('understanding', {}).get('orphanTodos', ())}
    new_impl_status = {
        im['id']: im['alignmentStatus']
        for m in new_ir.get('understanding', {}).get('modules', ())
        for im in m.get('implementations', ())
    }
    for cid in sorted(set(old_orphans) - set(new_orphans)):
        unit_ids = old_orphans[cid].get('unitIds', ())
        statuses = sorted({new_impl_status.get(uid, 'RESOLVED') for uid in unit_ids})
        after_label = '/'.join(statuses) if statuses else 'ALIGNED'
        progress.append(dict(
            kind='orphan-clarified',
            scope='understanding',
            ref=cid,
            before='ORPHAN_IMPL',
            after=after_label,
            detail='无主实现已完成业务澄清并转为正式需求对齐项或计划清理项',
        ))

    rationale_progress, rationale_regressions = rationale_diff(old_ir, new_ir)
    progress += rationale_progress
    regressions += rationale_regressions

    has_reg = bool(regressions)
    return dict(
        diffVersion='1.0',
        previousModel=copy.deepcopy(old_ir['model']),
        currentModel=copy.deepcopy(new_ir['model']),
        hasRegression=has_reg,
        progress=progress,
        regressions=regressions,
        summary=dict(progressCount=len(progress), regressionCount=len(regressions), hasRegression=has_reg),
    )


def _rationale_layers(ir):
    r = (ir.get('understanding') or {}).get('rationale') or {}
    layers = {}
    project = r.get('project') or {}
    for name, key in (('requirement', 'problem'), ('solution', 'approach'), ('design', 'design')):
        if project.get(key):
            layers[('project', name)] = project[key]
    for m in r.get('modules', ()):
        for name in ('requirement', 'solution', 'design'):
            layers[(m['moduleId'], name)] = m[name]
    stale = {(d['targetId'], d['statement']) for d in project.get('staleDocs', ())}
    stale |= {(d['targetId'], d['statement']) for m in r.get('modules', ()) for d in m['implementation']['staleDocs']}
    drift = {(m['moduleId'], d['kind'], d['id']): d for m in r.get('modules', ()) for d in m['implementation']['designDrift']}
    return layers, stale, drift


def rationale_diff(old_ir, new_ir):
    """设计脉络进退：确认、冲突判定、文档隔离为进展；新增文档与代码冲突、实现偏离已确认设计为回退。

    一次判定只计一条：冲突判定同时隔离过期文档时记为文档隔离，不重复计冲突判定。
    """
    progress, regressions = [], []
    if not all((ir.get('understanding') or {}).get('rationale') for ir in (old_ir, new_ir)):
        return progress, regressions  # 旧快照尚无脉络投影：不把首次建立的脉络误计为进退
    old_layers, old_stale, old_drift = _rationale_layers(old_ir)
    new_layers, new_stale, new_drift = _rationale_layers(new_ir)
    new_stale_targets = {t for t, _ in new_stale - old_stale}
    for key in sorted(set(old_layers) | set(new_layers)):
        o, n = old_layers.get(key), new_layers.get(key)
        ost, nst = (o or {}).get('status', 'missing'), (n or {}).get('status', 'missing')
        if ost == nst:
            continue
        label = f'{key[0]}:{key[1]}'
        if ost == 'conflict' and nst != 'conflict':
            if (n or {}).get('targetId') in new_stale_targets:
                continue
            progress.append(dict(kind='rationale-conflict-resolved', scope='understanding', ref=label, before=ost, after=nst,
                                 detail='文档与代码冲突已由负责人判定现行方案'))
        elif nst == 'conflict':
            regressions.append(dict(kind='rationale-conflict-added', scope='understanding', ref=label, before=ost, after=nst,
                                    detail='新增文档与代码冲突，设计脉络待重新对齐'))
        elif nst == 'confirmed' and ost in ('inferred', 'pending', 'missing'):
            progress.append(dict(kind='rationale-confirmed', scope='understanding', ref=label, before=ost, after=nst,
                                 detail='待确认的设计脉络已经负责人确认'))
    for target, statement in sorted(new_stale - old_stale):
        progress.append(dict(kind='doc-stale-isolated', scope='understanding', ref=target, before='CLAIMED', after='STALE',
                             detail=f'过期文档已隔离：{statement}'))
    for key in sorted(set(new_drift) - set(old_drift)):
        regressions.append(dict(kind='rationale-design-drift', scope='understanding', ref=f'{key[0]}:{key[2]}',
                                before='CONFORMS', after='DRIFT',
                                detail='实现偏离已确认设计：' + new_drift[key]['reason']))
    return progress, regressions


def impact_report(files, new_model):
    """沿显式依赖计算新模型对既有蓝图页面与图形的影响；纯证据重锚定不误标为语义失效。"""
    verify(files, check_regeneration=False)
    old = json.loads(files['model.json'])
    manifest = json.loads(files['manifest.json'])
    before, after = index(old), index(new_model)
    latest = current_refs(new_model)
    successors = reanchor_successors(new_model)
    changed = {
        key for key in current_refs(old)
        if key not in successors and (key not in latest or after.get(key) != before[key])
    }
    for impact in new_model['impacts']:
        if impact['status'] == 'review':
            changed.update(impact['refs'])
    changed = set(affected(old, changed & set(before))) | (changed - set(before))
    output = dict(
        previous=manifest['model'],
        current=binding(new_model),
        readiness='outdated' if binding(old) != binding(new_model) else 'current',
        changedRefs=sorted(changed),
        affectedPages=[],
        unaffectedPages=[],
        affectedDiagrams=[],
        unaffectedDiagrams=[],
        limitations=['只沿显式引用比较；未检查的隐式关系仍需语义核对。'],
    )
    for label, entries in [('Pages', manifest['pages']), ('Diagrams', manifest['diagrams'])]:
        for entry in entries:
            output[('affected' if set(entry['modelRefs']) & changed else 'unaffected') + label].append(entry['id'])
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p_val = sub.add_parser('validate')
    p_val.add_argument('directory', help='蓝图快照目录')
    p_diff = sub.add_parser('diff')
    p_diff.add_argument('--old-ir', required=True)
    p_diff.add_argument('--new-ir', required=True)
    args = parser.parse_args()
    if args.command == 'validate':
        base = Path(args.directory)
        files = {str(p.relative_to(base).as_posix()): p.read_bytes() for p in base.rglob('*') if p.is_file() and p.name != 'commit.json'}
        errs = validate(files)
        print(json.dumps({'valid': not errs, 'errors': errs}, ensure_ascii=False, indent=2))
        raise SystemExit(bool(errs))
    old_ir = json.loads(Path(args.old_ir).read_text())
    new_ir = json.loads(Path(args.new_ir).read_text())
    diff = blueprint_diff(old_ir, new_ir)
    print(json.dumps(diff, ensure_ascii=False, indent=2))
    raise SystemExit(diff['hasRegression'])


if __name__ == '__main__':
    main()
