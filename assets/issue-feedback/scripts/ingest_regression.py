#!/usr/bin/env python3
"""将社区脱敏 Issue 中的 aek-repro-v1 匿名最小拓扑复现包防投毒校验后固化为永久回归夹具（ingest_regression.py）。

100% Python 3 标准库实现：
- 仅使用严格 json.loads（拒绝 NaN/Infinity，严禁 eval/exec 或动态导入）；
- 强制执行闭合白名单 Schema 校验、^(M|S|E|G|I)[1-9]\\d*$ 纯匿名标识符正则与阶段 B 无敏感特征复核；
- 校验通过后原子写入 tests/crowdsourced-regressions/cases/issue-<id>-<12hex>.json。
"""
import argparse
import json
from pathlib import Path
import re
import sys

THIS_DIR = Path(__file__).resolve().parent
DEFAULT_AEK_ROOT = THIS_DIR.parents[2]
DEFAULT_CASES_DIR = DEFAULT_AEK_ROOT / 'tests/crowdsourced-regressions/cases'
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from consent_store import ConsentError, atomic_write_in_dir, encode_json, safe_feedback_dir  # noqa: E402
from feedback_scrubber import ScrubbingBreachError, enforce_stage_b_gate  # noqa: E402
from validate_feedback import (  # noqa: E402
    ANON_ID_RE,
    FeedbackContractError,
    loads_strict_json,
    require_valid_repro,
)

REPRO_FENCE_RE = re.compile(
    r'```json[ \t]+aek-repro-v1[ \t]*\r?\n(.*?)\r?\n```',
    flags=re.DOTALL,
)
ISSUE_ID_RE = re.compile(r'^[1-9]\d{0,8}$')


class IngestError(ValueError):
    """众包复现包提取、反投毒白名单校验或落盘异常。"""


def extract_repro_block_from_markdown(markdown_text: str) -> dict:
    """从脱敏 Issue Markdown 正文中提取唯一的 ```json aek-repro-v1 代码块并严格解析。"""
    if not isinstance(markdown_text, str) or not markdown_text.strip():
        raise IngestError('输入内容为空，未找到 aek-repro-v1 代码块')

    matches = REPRO_FENCE_RE.findall(markdown_text)
    if not matches:
        raise IngestError('未在 Markdown 中找到标记为 ```json aek-repro-v1 的代码块')
    if len(matches) > 1:
        raise IngestError('检测到多个 aek-repro-v1 代码块，拒绝存在歧义的载荷')

    raw_json = matches[0].strip()
    try:
        bundle = loads_strict_json(raw_json)
    except FeedbackContractError as exc:
        raise IngestError(f'aek-repro-v1 JSON 解析失败: {exc}') from exc
    return bundle


def _verify_all_topology_ids_strictly_anonymous(bundle: dict) -> None:
    topo = bundle['topology']
    for mod in topo['modules']:
        if not ANON_ID_RE.match(mod['id']):
            raise IngestError(f"模块标识符违反匿名正则: {mod['id']!r}")
    for sm in topo['stateMachines']:
        for mid in sm['moduleIds']:
            if not ANON_ID_RE.match(mid):
                raise IngestError(f'状态机引用非匿名模块 ID: {mid!r}')
        for st in sm['states']:
            if not ANON_ID_RE.match(st['id']):
                raise IngestError(f"状态标识符违反匿名正则: {st['id']!r}")
            if st['parentStateId'] is not None and not ANON_ID_RE.match(st['parentStateId']):
                raise IngestError(f"父状态标识符违反匿名正则: {st['parentStateId']!r}")
        for ev in sm['events']:
            if not ANON_ID_RE.match(ev['id']):
                raise IngestError(f"事件标识符违反匿名正则: {ev['id']!r}")
        for gd in sm['guards']:
            if not ANON_ID_RE.match(gd['id']):
                raise IngestError(f"守卫标识符违反匿名正则: {gd['id']!r}")
        for inv in sm['invariants']:
            if not ANON_ID_RE.match(inv['id']):
                raise IngestError(f"不变量标识符违反匿名正则: {inv['id']!r}")


def validate_and_sanitize_repro_for_ingest(bundle: dict) -> dict:
    """执行完整契约白名单、纯匿名标识符正则与阶段 B 零敏感残留校验。"""
    try:
        require_valid_repro(bundle, verify_fingerprint=True)
    except FeedbackContractError as exc:
        raise IngestError(f'复现包未通过白名单契约校验: {exc}') from exc

    _verify_all_topology_ids_strictly_anonymous(bundle)

    serialized = json.dumps(bundle, ensure_ascii=False, sort_keys=True, indent=2)
    try:
        enforce_stage_b_gate('aek-repro-v1', serialized, lexicon=None)
    except ScrubbingBreachError as exc:
        raise IngestError(f'复现包内检测到疑似敏感路径/凭据/非匿名文本，拒绝入库: {exc}') from exc
    return bundle


def ingest_from_markdown_text(
    markdown_text: str,
    *,
    issue_id: str | int,
    output_dir: Path | str | None = None,
    authorized_root: Path | str | None = None,
) -> dict:
    """从 Issue Markdown 文本提取、校验并原子落盘至众包回归目录。"""
    issue_id_str = str(issue_id).strip().lstrip('#')
    if not ISSUE_ID_RE.match(issue_id_str):
        raise IngestError(f'Issue 编号必须为正整数，实际为 {issue_id!r}')
    issue_num = int(issue_id_str)

    bundle = extract_repro_block_from_markdown(markdown_text)
    validate_and_sanitize_repro_for_ingest(bundle)

    hex12 = bundle['fingerprint'].split(':', 1)[1]
    filename = f'issue-{issue_num}-{hex12}.json'

    target_dir = Path(output_dir).resolve() if output_dir is not None else DEFAULT_CASES_DIR.resolve()
    auth_root = Path(authorized_root).resolve() if authorized_root is not None else target_dir.anchor or Path('/')
    # 若 target_dir 位于本仓内，则以本仓根作为受控授权根；若单测传入临时目录，则以 target_dir 父目录作为授权根
    try:
        target_dir.relative_to(DEFAULT_AEK_ROOT.resolve())
        auth_root = DEFAULT_AEK_ROOT.resolve()
    except ValueError:
        if authorized_root is None:
            auth_root = target_dir.parent

    payload = encode_json(bundle)
    try:
        with safe_feedback_dir(auth_root, target_dir, create=True) as fd:
            atomic_write_in_dir(fd, filename, payload)
    except ConsentError as exc:
        raise IngestError(f'写入众包回归夹具失败: {exc}') from exc

    written_path = target_dir / filename
    return {
        'status': 'ingested',
        'issueNumber': issue_num,
        'fingerprint': bundle['fingerprint'],
        'caseFile': str(written_path),
        'filename': filename,
    }


def ingest_from_file(
    source_path: Path | str,
    *,
    issue_id: str | int,
    output_dir: Path | str | None = None,
    authorized_root: Path | str | None = None,
) -> dict:
    text = Path(source_path).read_text(encoding='utf-8')
    return ingest_from_markdown_text(
        text,
        issue_id=issue_id,
        output_dir=output_dir,
        authorized_root=authorized_root,
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='ingest_regression.py', description=__doc__)
    parser.add_argument('--from-file', required=True, help='包含 ```json aek-repro-v1 代码块的脱敏 Issue Markdown 文件')
    parser.add_argument('--id', required=True, help='关联的开源仓 Issue 编号（正整数）')
    parser.add_argument(
        '--output-dir',
        default=str(DEFAULT_CASES_DIR),
        help='回归夹具输出目录（默认 tests/crowdsourced-regressions/cases）',
    )
    args = parser.parse_args(argv)

    try:
        res = ingest_from_file(args.from_file, issue_id=args.id, output_dir=args.output_dir)
    except (OSError, IngestError) as exc:
        print(json.dumps({'status': 'rejected', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
