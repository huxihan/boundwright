#!/usr/bin/env python3
"""工具自身内部故障与目标仓库业务治理结论的确定性分流器（fault_classifier.py）。

100% Python 3 标准库实现：
- 允许进入反馈流（TOOL_INTERNAL_FAULT）：
  1) 顶层责任栈帧位于本工具 assets/ 或 ui/inspector/ 内部的未捕获运行时异常；
  2) 本工具生成产物未能通过自身下游契约校验器自检（contract-self-check-failure）；
  3) 状态图 SVG / 离线把关台节点出现 NaN/Infinity 坐标或同级节点包围盒碰撞（layout-geometry-collision）；
  4) 工具内部受控目录原子同步遭遇非预期的宿主沙箱系统调用兼容性异常（sandbox-io-incompatibility）。
- 机械阻断进入反馈流（USER_OR_DOMAIN_OUTCOME）：
  1) 目标业务仓库检出的 GAP、DRIFT、PLAN、UNHANDLED_GAP、Mini-TLC 反例、棘轮退步或门禁红灯；
  2) 用户输入参数错误、缺失输入文件或输入契约拒绝（ModelError / HardeningError / StoreError 等）；
  3) 责任栈帧位于外部业务代码而非本工具自身的异常。
"""
import argparse
import errno
import json
import math
from pathlib import Path
import sys
import traceback

THIS_DIR = Path(__file__).resolve().parent
DEFAULT_AEK_ROOT = THIS_DIR.parents[2]

CLASSIFICATION_INTERNAL = 'TOOL_INTERNAL_FAULT'
CLASSIFICATION_DOMAIN = 'USER_OR_DOMAIN_OUTCOME'

INPUT_REJECTION_EXCEPTION_NAMES = frozenset({
    'ModelError',
    'HardeningError',
    'StoreError',
    'Conflict',
    'FeedbackContractError',
    'ConsentError',
    'ArgumentError',
    'ArgumentTypeError',
})

DOMAIN_DIAGNOSTIC_STATUSES = frozenset({
    'GAP',
    'DRIFT',
    'PLAN',
    'VERIFIED',
    'FORBIDDEN',
    'UNHANDLED_GAP',
    'NOT_APPLICABLE',
    'TRANSITION',
})

DOMAIN_OUTCOME_KINDS = frozenset({
    'gap',
    'drift',
    'plan',
    'counterexample',
    'invariant-violation',
    'deadlock',
    'unreachable-state',
    'ratchet-regression',
    'diff-scope-violation',
    'out-of-scope-modification',
    'unauthorized-new-file',
    'static-boundary-violation',
    'cross-module-private-import',
    'pure-kernel-forbidden-import',
    'pure-kernel-dynamic-import',
    'shared-infra-reverse-import',
    'l1-entangled-inline-branch',
    'freshness-digest-mismatch',
    'missing-runtime-receipt',
    'failed-runtime-receipt',
    'stale-runtime-receipt',
    'governance-unapproved',
    'source-anchor-drift',
    'cli-usage-error',
    'input-validation-error',
})

SANDBOX_COMPAT_ERRNOS = frozenset({
    errno.EPERM,
    errno.EACCES,
    errno.EROFS,
    errno.EXDEV,
    errno.EBADF,
    errno.EINVAL,
    getattr(errno, 'ENOTSUP', 45),
    getattr(errno, 'EOPNOTSUPP', 102),
    getattr(errno, 'ELOOP', 62),
})


def _stdlib_roots() -> tuple[Path, ...]:
    roots = []
    for candidate in (Path(sys.__file__).parent if getattr(sys, '__file__', None) else None, Path(json.__file__).parent.parent):
        if candidate is not None:
            try:
                roots.append(candidate.resolve())
            except OSError:
                pass
    return tuple(roots)


STDLIB_ROOTS = _stdlib_roots()


def _classify_frame_origin(raw_filename: str, aek_root: Path) -> tuple[str, str | None]:
    """返回 ('aek', rel_posix) | ('stdlib', None) | ('external', None)。"""
    if not raw_filename or raw_filename.startswith('<'):
        return 'external', None
    try:
        resolved = Path(raw_filename).resolve()
    except OSError:
        return 'external', None

    try:
        rel = resolved.relative_to(aek_root).as_posix()
        if rel.startswith('assets/') or rel.startswith('ui/inspector/'):
            return 'aek', rel
    except ValueError:
        pass

    for sroot in STDLIB_ROOTS:
        try:
            resolved.relative_to(sroot)
            return 'stdlib', None
        except ValueError:
            continue
    return 'external', None


def extract_aek_frames(tb, *, aek_root: Path | None = None) -> tuple[list[dict], str | None]:
    """提取调用栈中归属本工具 assets/ 或 ui/inspector/ 的相对帧列表，并识别最内层非标准库责任归属。"""
    root = (Path(aek_root) if aek_root is not None else DEFAULT_AEK_ROOT).resolve()
    raw_frames = traceback.extract_tb(tb) if tb is not None else []
    aek_frames: list[dict] = []
    innermost_non_stdlib_origin: str | None = None

    for frame in raw_frames:
        origin, rel = _classify_frame_origin(frame.filename, root)
        if origin != 'stdlib':
            innermost_non_stdlib_origin = origin
        if origin == 'aek' and rel is not None:
            aek_frames.append({
                'relPath': rel,
                'line': int(frame.lineno or 1),
                'func': str(frame.name or '<module>'),
            })
    return aek_frames, innermost_non_stdlib_origin


def detect_layout_collisions(boxes: list[dict]) -> list[dict]:
    """检测状态图节点几何异常：NaN/Infinity/非正尺寸，或同一父容器下兄弟节点包围盒重叠。"""
    collisions: list[dict] = []
    valid_boxes: list[dict] = []

    for idx, box in enumerate(boxes or ()):
        node_id = str(box.get('id', f'node-{idx}'))
        x = box.get('x')
        y = box.get('y')
        w = box.get('width', box.get('w'))
        h = box.get('height', box.get('h'))
        nums = (x, y, w, h)
        if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) for v in nums):
            collisions.append({
                'kind': 'non-finite-coordinate',
                'nodeIds': [node_id],
            })
            continue
        if w <= 0 or h <= 0:
            collisions.append({
                'kind': 'non-positive-dimension',
                'nodeIds': [node_id],
            })
            continue
        valid_boxes.append({
            'id': node_id,
            'parentId': box.get('parentId'),
            'x': float(x),
            'y': float(y),
            'w': float(w),
            'h': float(h),
        })

    n = len(valid_boxes)
    for i in range(n):
        a = valid_boxes[i]
        for j in range(i + 1, n):
            b = valid_boxes[j]
            if a['parentId'] != b['parentId']:
                continue
            overlap_x = min(a['x'] + a['w'], b['x'] + b['w']) - max(a['x'], b['x'])
            overlap_y = min(a['y'] + a['h'], b['y'] + b['h']) - max(a['y'], b['y'])
            if overlap_x > 1e-6 and overlap_y > 1e-6:
                collisions.append({
                    'kind': 'sibling-bounding-box-overlap',
                    'nodeIds': [a['id'], b['id']],
                })
    return collisions


def classify_exception(
    exc: BaseException,
    tb=None,
    *,
    aek_root: Path | None = None,
    stage: str | None = None,
    operator: str | None = None,
) -> dict:
    """对捕获到的异常实例进行工具自身故障 vs 用户/业务输入错误的确定性分流（绝不输出 str(exc)）。"""
    active_tb = tb if tb is not None else getattr(exc, '__traceback__', None)
    aek_frames, innermost_origin = extract_aek_frames(active_tb, aek_root=aek_root)
    exc_type = type(exc).__name__

    # 显式标注为下游契约自检阶段：即使抛出的是校验类异常，也属于上游生成器输出违约的工具内部缺陷
    if stage == 'contract-self-check':
        entry = aek_frames[-1] if aek_frames else {
            'relPath': 'assets/issue-feedback/scripts/fault_classifier.py',
            'line': 1,
            'func': 'contract_self_check',
        }
        return {
            'classification': CLASSIFICATION_INTERNAL,
            'reportable': True,
            'category': 'contract-self-check-failure',
            'errorCode': 'AEK_CONTRACT_SELF_CHECK',
            'exceptionType': exc_type,
            'entryRelPath': entry['relPath'],
            'entryFunc': entry['func'],
            'operator': operator,
            'frames': aek_frames or [entry],
            'reason': 'tool-generated-artifact-failed-self-check',
        }

    # 用户输入拒绝、命令行退出或契约入参校验拒绝
    if (
        stage in ('cli-input', 'user-input', 'input-validation')
        or isinstance(exc, (SystemExit, KeyboardInterrupt))
        or exc_type in INPUT_REJECTION_EXCEPTION_NAMES
    ):
        return {
            'classification': CLASSIFICATION_DOMAIN,
            'reportable': False,
            'category': None,
            'errorCode': None,
            'exceptionType': exc_type,
            'entryRelPath': None,
            'entryFunc': None,
            'operator': operator,
            'frames': [],
            'reason': 'user-input-or-contract-rejection',
        }

    # 没有本工具栈帧，或最内层非标准库责任栈帧在外部目标仓库代码中
    if not aek_frames or innermost_origin == 'external':
        return {
            'classification': CLASSIFICATION_DOMAIN,
            'reportable': False,
            'category': None,
            'errorCode': None,
            'exceptionType': exc_type,
            'entryRelPath': None,
            'entryFunc': None,
            'operator': operator,
            'frames': [],
            'reason': 'external-or-non-aek-origin',
        }

    entry = aek_frames[-1]
    if isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
        err_no = getattr(exc, 'errno', None)
        if err_no is None or err_no in SANDBOX_COMPAT_ERRNOS or isinstance(exc, PermissionError):
            return {
                'classification': CLASSIFICATION_INTERNAL,
                'reportable': True,
                'category': 'sandbox-io-incompatibility',
                'errorCode': 'AEK_SANDBOX_IO',
                'exceptionType': exc_type,
                'entryRelPath': entry['relPath'],
                'entryFunc': entry['func'],
                'operator': operator,
                'frames': aek_frames,
                'reason': 'internal-sandbox-syscall-incompatibility',
            }

    return {
        'classification': CLASSIFICATION_INTERNAL,
        'reportable': True,
        'category': 'uncaught-runtime-exception',
        'errorCode': 'AEK_INTERNAL_EXCEPTION',
        'exceptionType': exc_type,
        'entryRelPath': entry['relPath'],
        'entryFunc': entry['func'],
        'operator': operator,
        'frames': aek_frames,
        'reason': 'uncaught-aek-internal-exception',
    }


def classify_outcome(event: dict, *, aek_root: Path | None = None) -> dict:
    """对结构化诊断结果、门禁结论、契约自检或布局几何核验结果执行分流。"""
    if not isinstance(event, dict):
        return {
            'classification': CLASSIFICATION_DOMAIN,
            'reportable': False,
            'category': None,
            'errorCode': None,
            'reason': 'non-dict-outcome-ignored',
        }

    kind = str(event.get('kind') or '').strip()

    # 1. 工具内部产物契约自检失败
    if kind == 'contract-self-check-failure':
        entry_rel = event.get('entryRelPath') or 'assets/document-expression/scripts/expression_check.py'
        entry_func = event.get('entryFunc') or 'validate'
        line_no = int(event.get('line') or 1)
        frames = event.get('frames') or [{'relPath': entry_rel, 'line': line_no, 'func': entry_func}]
        return {
            'classification': CLASSIFICATION_INTERNAL,
            'reportable': True,
            'category': 'contract-self-check-failure',
            'errorCode': 'AEK_CONTRACT_SELF_CHECK',
            'exceptionType': str(event.get('exceptionType') or 'ContractSelfCheckError'),
            'entryRelPath': entry_rel,
            'entryFunc': entry_func,
            'operator': event.get('operator') or 'contract.self_check',
            'frames': frames,
            'reason': 'tool-generated-artifact-failed-self-check',
        }

    # 2. 状态图 / 把关台布局节点几何碰撞或 NaN 坐标
    if kind == 'layout-geometry-collision' or 'layoutBoxes' in event:
        boxes = event.get('layoutBoxes')
        collisions = detect_layout_collisions(boxes) if boxes is not None else [ {'kind': 'reported-collision'} ]
        if collisions:
            entry_rel = event.get('entryRelPath') or 'assets/document-expression/scripts/expression_visuals.py'
            entry_func = event.get('entryFunc') or 'svg_statechart'
            line_no = int(event.get('line') or 1)
            frames = event.get('frames') or [{'relPath': entry_rel, 'line': line_no, 'func': entry_func}]
            return {
                'classification': CLASSIFICATION_INTERNAL,
                'reportable': True,
                'category': 'layout-geometry-collision',
                'errorCode': 'AEK_LAYOUT_COLLISION',
                'exceptionType': 'LayoutGeometryCollisionError',
                'entryRelPath': entry_rel,
                'entryFunc': entry_func,
                'operator': event.get('operator') or 'expression_visuals.layout',
                'frames': frames,
                'collisionCount': len(collisions),
                'reason': 'diagram-node-geometry-collision-or-nan',
            }
        return {
            'classification': CLASSIFICATION_DOMAIN,
            'reportable': False,
            'category': None,
            'errorCode': None,
            'reason': 'layout-geometry-clean',
        }

    # 3. 目标业务仓库的 GAP / DRIFT / Mini-TLC 反例 / 硬化门禁拦截 / 用户输入错误
    diag = event.get('diagnosticStatus') or event.get('result')
    if (
        kind in DOMAIN_OUTCOME_KINDS
        or diag in DOMAIN_DIAGNOSTIC_STATUSES
        or 'violations' in event
        or 'counterexamples' in event
        or 'regressions' in event
        or event.get('status') in ('rejected', 'blocked', 'awaiting-owner-understanding-review')
    ):
        return {
            'classification': CLASSIFICATION_DOMAIN,
            'reportable': False,
            'category': None,
            'errorCode': None,
            'reason': 'target-repo-governance-or-domain-outcome',
        }

    return {
        'classification': CLASSIFICATION_DOMAIN,
        'reportable': False,
        'category': None,
        'errorCode': None,
        'reason': 'normal-non-fault-outcome',
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='fault_classifier.py', description=__doc__)
    parser.add_argument('event_json', help='待分流的结构化事件 JSON 文件路径')
    args = parser.parse_args(argv)
    event = json.loads(Path(args.event_json).read_text(encoding='utf-8'))
    result = classify_outcome(event)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
