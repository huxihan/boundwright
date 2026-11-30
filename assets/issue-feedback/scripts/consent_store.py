#!/usr/bin/env python3
"""条款版本绑定的默认关闭（Opt-in）双挡授权存储（consent_store.py）。

100% Python 3 标准库实现；在 <workspace>/.boundwright/feedback/consent.json 中使用 dir_fd + O_NOFOLLOW
沙箱兼容原子写维护授权状态，支持：
- 未配置默认严格 off（绝不静默创建文件或外发）；
- 显式同意条款（绑定 termsVersion 与 termsSha256）后切换 preview-confirm / auto-submit；
- 随时一键撤回至 off；
- 条款主版本升级（stored major < REQUIRED_TERMS_MAJOR）自动失效；
- 环境变量 BW_FEEDBACK_FORCE_OFF=1 最高优先级全局硬锁关闭。
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import uuid

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from validate_feedback import (  # noqa: E402
    CONSENT_MODES,
    CONTRACT_VERSION,
    REPO_SLUG_RE,
    TERMS_VER_RE,
    FeedbackContractError,
    loads_strict_json,
    validate_consent_record,
)

CURRENT_TERMS_VERSION = '1.0'
REQUIRED_TERMS_MAJOR = 1
DEFAULT_TARGET_REPO = 'huxihan/boundwright'
FORCE_OFF_ENV_VAR = 'BW_FEEDBACK_FORCE_OFF'
TERMS_TEMPLATE_PATH = THIS_DIR.parent / 'contracts/terms.md'
CONSENT_REL_DIR = '.boundwright/feedback'
CONSENT_FILENAME = 'consent.json'


class ConsentError(ValueError):
    """授权状态读写、符号链接拦截或显式同意约束校验异常。"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def encode_json(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def load_terms_template(terms_path: Path | None = None) -> dict:
    path = Path(terms_path) if terms_path is not None else TERMS_TEMPLATE_PATH
    raw = path.read_bytes()
    return {
        'termsVersion': CURRENT_TERMS_VERSION,
        'termsSha256': hashlib.sha256(raw).hexdigest(),
        'text': raw.decode('utf-8'),
        'path': str(path),
    }


@contextmanager
def safe_feedback_dir(authorized_root: Path | str, directory: Path | str, *, create: bool = False):
    """逐级 dir_fd + O_NOFOLLOW 打开受控目录；兼容标准 Agent 沙箱对授权根上层父目录的权限限制。"""
    root = Path(authorized_root)
    target = Path(directory)
    if not root.is_absolute() or not target.is_absolute() or '..' in root.parts or '..' in target.parts:
        raise ConsentError('受控目录必须是无 .. 的绝对路径')
    try:
        target.relative_to(root)
    except ValueError:
        raise ConsentError('受控目录越界：不在工作区授权根内') from None

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open('/', flags)
    deferred: list[str] = []
    cur = ''
    try:
        for index, part in enumerate(target.parts[1:], start=1):
            cur += '/' + part
            if not deferred:
                try:
                    new_fd = os.open(part, flags, dir_fd=fd)
                    os.close(fd)
                    fd = new_fd
                    continue
                except FileNotFoundError:
                    if not create or index < len(root.parts):
                        raise
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                    new_fd = os.open(part, flags, dir_fd=fd)
                    os.close(fd)
                    fd = new_fd
                    continue
                except PermissionError:
                    if index >= len(root.parts):
                        raise
            if index >= len(root.parts):
                raise PermissionError(cur)
            st = os.lstat(cur)
            if not stat.S_ISDIR(st.st_mode):
                raise ConsentError('路径组件不是真实目录（拒绝符号链接）')
            try:
                new_fd = os.open(cur, flags)
            except PermissionError:
                deferred.append(cur)
                continue
            if not os.path.samestat(st, os.fstat(new_fd)) or any(
                not stat.S_ISDIR(os.lstat(p).st_mode) for p in deferred
            ):
                os.close(new_fd)
                raise ConsentError('上层目录组件在打开期间发生变化')
            os.close(fd)
            fd = new_fd
            deferred.clear()
        if deferred:
            raise PermissionError(cur)
        yield fd
    except ConsentError:
        raise
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise ConsentError(f'受控目录或符号链接不可用: {exc}') from exc
    finally:
        os.close(fd)


def read_regular_file_in_dir(dir_fd: int, name: str) -> bytes:
    try:
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise ConsentError(f'{name}: 拒绝符号链接或不可读文件 ({exc})') from exc
    with os.fdopen(handle, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ConsentError(f'{name}: 拒绝硬链接或非普通文件')
        return stream.read()


def atomic_write_in_dir(dir_fd: int, name: str, data: bytes) -> None:
    try:
        info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ConsentError(f'{name}: 目标已存在且为链接或非普通文件，拒绝覆盖')
    except FileNotFoundError:
        pass

    temp_name = f'.tmp-{uuid.uuid4().hex}'
    handle = os.open(temp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dir_fd)
    try:
        with os.fdopen(handle, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        os.fsync(dir_fd)
    except Exception:
        try:
            os.unlink(temp_name, dir_fd=dir_fd)
        except OSError:
            pass
        raise


def is_force_off_enabled(env: dict | None = None) -> bool:
    source = os.environ if env is None else env
    raw = str(source.get(FORCE_OFF_ENV_VAR, '')).strip().lower()
    return raw in ('1', 'true', 'yes')


def _parse_terms_major(terms_version: str | None) -> int | None:
    if not isinstance(terms_version, str) or not TERMS_VER_RE.match(terms_version):
        return None
    return int(terms_version.split('.', 1)[0])


def _feedback_dir_for(workspace_root: Path, feedback_dir: Path | None = None) -> Path:
    return feedback_dir if feedback_dir is not None else (workspace_root / CONSENT_REL_DIR)


def load_raw_consent(workspace_root: Path | str, *, feedback_dir: Path | None = None) -> dict | None:
    """只读读取 consent.json；若目录或文件不存在则返回 None，不产生任何磁盘副作用。"""
    ws = Path(workspace_root)
    if not ws.is_absolute():
        ws = ws.resolve()
    fdir = _feedback_dir_for(ws, feedback_dir)
    try:
        with safe_feedback_dir(ws, fdir, create=False) as fd:
            raw_bytes = read_regular_file_in_dir(fd, CONSENT_FILENAME)
    except FileNotFoundError:
        return None

    try:
        record = loads_strict_json(raw_bytes.decode('utf-8'))
    except (UnicodeDecodeError, FeedbackContractError) as exc:
        raise ConsentError(f'consent.json 损坏或格式非法: {exc}') from exc

    errors = validate_consent_record(record)
    if errors:
        raise ConsentError('consent.json 违反契约: ' + '; '.join(errors))
    return record


def get_effective_consent(
    workspace_root: Path | str,
    *,
    env: dict | None = None,
    required_terms_major: int = REQUIRED_TERMS_MAJOR,
    feedback_dir: Path | None = None,
) -> dict:
    """计算当前有效授权状态（综合环境变量硬锁、文件存在性、模式与条款主版本有效性）。"""
    forced = is_force_off_enabled(env)
    record = None
    load_error = None
    try:
        record = load_raw_consent(workspace_root, feedback_dir=feedback_dir)
    except ConsentError as exc:
        load_error = str(exc)

    if forced:
        return {
            'authorized': False,
            'effectiveMode': 'off',
            'storedMode': record['mode'] if record else 'off',
            'forcedOff': True,
            'reason': 'forced-off-by-env',
            'requiredTermsMajor': required_terms_major,
            'termsVersion': record['termsVersion'] if record else None,
            'targetRepo': record['targetRepo'] if record else DEFAULT_TARGET_REPO,
        }

    if load_error is not None:
        return {
            'authorized': False,
            'effectiveMode': 'off',
            'storedMode': 'off',
            'forcedOff': False,
            'reason': 'invalid-consent-record-fail-closed',
            'error': load_error,
            'requiredTermsMajor': required_terms_major,
            'termsVersion': None,
            'targetRepo': DEFAULT_TARGET_REPO,
        }

    if record is None:
        return {
            'authorized': False,
            'effectiveMode': 'off',
            'storedMode': 'off',
            'forcedOff': False,
            'reason': 'not-configured-default-off',
            'requiredTermsMajor': required_terms_major,
            'termsVersion': None,
            'targetRepo': DEFAULT_TARGET_REPO,
        }

    if record['mode'] == 'off' or not record['explicitlyAgreed']:
        return {
            'authorized': False,
            'effectiveMode': 'off',
            'storedMode': record['mode'],
            'forcedOff': False,
            'reason': 'mode-off',
            'requiredTermsMajor': required_terms_major,
            'termsVersion': record['termsVersion'],
            'targetRepo': record['targetRepo'],
        }

    major = _parse_terms_major(record['termsVersion'])
    if major is None or major < required_terms_major:
        return {
            'authorized': False,
            'effectiveMode': 'off',
            'storedMode': record['mode'],
            'forcedOff': False,
            'reason': 'terms-major-version-outdated',
            'requiredTermsMajor': required_terms_major,
            'termsVersion': record['termsVersion'],
            'targetRepo': record['targetRepo'],
        }

    return {
        'authorized': True,
        'effectiveMode': record['mode'],
        'storedMode': record['mode'],
        'forcedOff': False,
        'reason': 'active',
        'requiredTermsMajor': required_terms_major,
        'termsVersion': record['termsVersion'],
        'termsSha256': record['termsSha256'],
        'consentedAt': record['consentedAt'],
        'targetRepo': record['targetRepo'],
    }


def grant_consent(
    workspace_root: Path | str,
    *,
    mode: str,
    explicitly_agreed: bool,
    terms_version: str = CURRENT_TERMS_VERSION,
    target_repo: str = DEFAULT_TARGET_REPO,
    required_terms_major: int = REQUIRED_TERMS_MAJOR,
    terms_path: Path | None = None,
    feedback_dir: Path | None = None,
    timestamp: str | None = None,
) -> dict:
    """记录显式勾选同意条款并设置 preview-confirm 或 auto-submit 模式。"""
    if mode not in ('preview-confirm', 'auto-submit'):
        raise ConsentError(f"grant_consent 仅接受 'preview-confirm' 或 'auto-submit'，实际为 {mode!r}")
    if explicitly_agreed is not True:
        raise ConsentError('启用开源诊断反馈前必须由用户显式勾选同意条款（explicitly_agreed=True）')
    if not isinstance(terms_version, str) or not TERMS_VER_RE.match(terms_version):
        raise ConsentError(f'非法的条款版本号格式: {terms_version!r}')
    major = _parse_terms_major(terms_version)
    if major is None or major < required_terms_major:
        raise ConsentError(
            f'所提交的条款版本 {terms_version} 低于当前要求的主版本 {required_terms_major}.x，拒绝生效'
        )
    if not isinstance(target_repo, str) or not REPO_SLUG_RE.match(target_repo):
        raise ConsentError(f'非法的目标开源仓库标识: {target_repo!r}')

    ws = Path(workspace_root)
    if not ws.is_absolute():
        ws = ws.resolve()
    fdir = _feedback_dir_for(ws, feedback_dir)
    terms_meta = load_terms_template(terms_path)
    existing = load_raw_consent(ws, feedback_dir=fdir)
    stamp = timestamp or utc_now_iso()
    consented_at = (
        existing['consentedAt']
        if (existing and existing.get('explicitlyAgreed') and existing.get('termsVersion') == terms_version and existing.get('consentedAt'))
        else stamp
    )

    record = {
        'contractVersion': CONTRACT_VERSION,
        'mode': mode,
        'explicitlyAgreed': True,
        'termsVersion': terms_version,
        'termsSha256': terms_meta['termsSha256'],
        'consentedAt': consented_at,
        'updatedAt': stamp,
        'targetRepo': target_repo,
    }
    errors = validate_consent_record(record)
    if errors:
        raise ConsentError('; '.join(errors))

    payload = encode_json(record)
    with safe_feedback_dir(ws, fdir, create=True) as fd:
        atomic_write_in_dir(fd, CONSENT_FILENAME, payload)
        written = read_regular_file_in_dir(fd, CONSENT_FILENAME)
        if written != payload:
            raise ConsentError('consent.json 写入回读核验不一致')
    return record


def revoke_consent(
    workspace_root: Path | str,
    *,
    feedback_dir: Path | None = None,
    timestamp: str | None = None,
) -> dict:
    """一键撤回诊断反馈授权，立即恢复为 off 并清空生效状态。"""
    ws = Path(workspace_root)
    if not ws.is_absolute():
        ws = ws.resolve()
    fdir = _feedback_dir_for(ws, feedback_dir)
    existing = load_raw_consent(ws, feedback_dir=fdir)
    stamp = timestamp or utc_now_iso()
    record = {
        'contractVersion': CONTRACT_VERSION,
        'mode': 'off',
        'explicitlyAgreed': False,
        'termsVersion': None,
        'termsSha256': None,
        'consentedAt': None,
        'updatedAt': stamp,
        'targetRepo': existing['targetRepo'] if existing else DEFAULT_TARGET_REPO,
    }
    errors = validate_consent_record(record)
    if errors:
        raise ConsentError('; '.join(errors))

    payload = encode_json(record)
    with safe_feedback_dir(ws, fdir, create=True) as fd:
        atomic_write_in_dir(fd, CONSENT_FILENAME, payload)
        written = read_regular_file_in_dir(fd, CONSENT_FILENAME)
        if written != payload:
            raise ConsentError('consent.json 撤回写入回读核验不一致')
    return record


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='consent_store.py', description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)

    p_terms = sub.add_parser('terms', help='输出开源脱敏诊断反馈同意条款原文与版本摘要')
    p_terms.add_argument('--json', action='store_true', help='以 JSON 格式输出条款元数据与正文')

    p_status = sub.add_parser('status', help='查询当前工作区的有效授权状态')
    p_status.add_argument('--workspace', default='.', help='目标工作区根目录')
    p_status.add_argument('--json', action='store_true', help='输出结构化 JSON')

    p_grant = sub.add_parser('grant', help='显式同意条款并启用 preview-confirm 或 auto-submit 模式')
    p_grant.add_argument('--workspace', default='.', help='目标工作区根目录')
    p_grant.add_argument('--mode', choices=('preview-confirm', 'auto-submit'), required=True)
    p_grant.add_argument('--agree-terms', action='store_true', help='确认用户已审阅并显式勾选同意当前条款')
    p_grant.add_argument('--terms-version', default=CURRENT_TERMS_VERSION, help='勾选的条款版本号')
    p_grant.add_argument('--target-repo', default=DEFAULT_TARGET_REPO, help='上游开源仓库 <owner>/<repo>')
    p_grant.add_argument('--json', action='store_true', help='输出结构化 JSON')

    p_revoke = sub.add_parser('revoke', help='一键撤回授权并恢复为默认关闭（off）')
    p_revoke.add_argument('--workspace', default='.', help='目标工作区根目录')
    p_revoke.add_argument('--json', action='store_true', help='输出结构化 JSON')
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == 'terms':
            meta = load_terms_template()
            if args.json:
                print(json.dumps(meta, ensure_ascii=False, indent=2))
            else:
                print(meta['text'], end='')
            return 0
        if args.command == 'status':
            status = get_effective_consent(Path(args.workspace).resolve())
            print(json.dumps(status, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'grant':
            rec = grant_consent(
                Path(args.workspace).resolve(),
                mode=args.mode,
                explicitly_agreed=bool(args.agree_terms),
                terms_version=args.terms_version,
                target_repo=args.target_repo,
            )
            eff = get_effective_consent(Path(args.workspace).resolve())
            print(json.dumps({'saved': rec, 'effective': eff}, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'revoke':
            rec = revoke_consent(Path(args.workspace).resolve())
            eff = get_effective_consent(Path(args.workspace).resolve())
            print(json.dumps({'saved': rec, 'effective': eff}, ensure_ascii=False, indent=2))
            return 0
    except ConsentError as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
