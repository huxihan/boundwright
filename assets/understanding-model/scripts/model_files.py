"""带摘要和原子指针的不可变本地包存储（macOS/POSIX）。"""
import json
import os
import re
import sys
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from model_common import ModelError, digest, encode, now

# 只复用模块 2 的文件边界原语，不调用其记录校验或存储格式。
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'system-understanding/scripts'))
from understanding_store import safe_directory, read_file, atomic_write, StoreError


def relative_path(name):
    if not isinstance(name, str) or not name or name.startswith('/') or '\\' in name or any(p in ('', '.', '..') for p in name.split('/')):
        raise ModelError(f'不安全的包内路径: {name!r}')
    return PurePosixPath(name).parts


@contextmanager
def parent_fd(base, name, create=False):
    parts = relative_path(name)
    fd = os.dup(base)
    try:
        for part in parts[:-1]:
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, parts[-1]
    finally:
        os.close(fd)


def read_nested(fd, name):
    with parent_fd(fd, name) as (parent, base):
        return read_file(parent, base)


def load_at(fd, kind):
    try:
        os.stat('CURRENT.json', dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None, None
    pointer = json.loads(read_file(fd, 'CURRENT.json'))
    version = pointer.get('revision') if isinstance(pointer, dict) else None
    if type(version) is not int or version < 1 or pointer.get('directory') != f'snapshots/snapshot-{version:08d}' or pointer.get('kind') != kind:
        raise ModelError('当前指针身份或路径无效')
    name = pointer['directory'] + '/commit.json'
    raw = read_nested(fd, name)
    if digest(raw) != pointer.get('digest'):
        raise ModelError('当前提交摘要不匹配')
    manifest = json.loads(raw)
    if (manifest.get('kind'), manifest.get('revision'), manifest.get('identity')) != (kind, version, pointer.get('identity')) or not isinstance(manifest.get('files'), dict):
        raise ModelError('提交身份/版本不匹配')
    files = {}
    for name, sha in manifest['files'].items():
        relative_path(name)
        value = read_nested(fd, pointer['directory'] + '/' + name)
        if digest(value) != sha:
            raise ModelError(f'{name}: 内容摘要改变，保留手写内容并报告冲突')
        files[name] = value
    return files, manifest


def load_files(root, directory, kind):
    with safe_directory(root, directory) as fd:
        files, manifest = load_at(fd, kind)
        if files is None:
            raise ModelError('没有已提交版本；不采用孤立快照')
        return files, manifest


def commit(root, directory, kind, identity, expected_revision, build, verify, before_publish=None):
    """build(version, old_files) -> bytes mapping；verify 检查完整候选包。"""
    if type(expected_revision) is not int or expected_revision < 0:
        raise ModelError('expected_revision 必须是非负整数')
    with safe_directory(root, directory, create=True) as fd:
        try:
            lock = os.open('.writer.lock', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        except FileExistsError as exc:
            raise ModelError('已有写入锁；确认旧写入进程结束后再处理残锁') from exc
        try:
            with os.fdopen(lock, 'w') as stream:
                stream.write(str(os.getpid()))
                stream.flush()
                os.fsync(stream.fileno())
            old_files, old = load_at(fd, kind)
            previous = old['revision'] if old else 0
            if previous != expected_revision or (old and old['identity'] != identity):
                raise ModelError('写前版本或包身份冲突')
            try:
                os.mkdir('snapshots', mode=0o700, dir_fd=fd)
            except FileExistsError:
                pass
            snapshots = os.open('snapshots', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                existing = [int(match.group(1)) for name in os.listdir(snapshots)
                            if (match := re.fullmatch(r'snapshot-(\d+)', name))]
                version = max([previous] + existing) + 1
                files = build(version, old_files)
                if not files or 'commit.json' in files:
                    raise ModelError('包为空或使用保留文件名')
                for name, value in files.items():
                    relative_path(name)
                    if type(value) is not bytes:
                        raise ModelError(f'{name}: 包内容必须为 bytes')
                verify(files)
                slot = f'snapshot-{version:08d}'
                os.mkdir(slot, mode=0o700, dir_fd=snapshots)
                target = os.open(slot, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=snapshots)
                try:
                    for name, value in files.items():
                        with parent_fd(target, name, create=True) as (parent, base):
                            atomic_write(parent, base, value)
                    written = {name: read_nested(target, name) for name in files}
                    if written != files:
                        raise ModelError('包写入后内容不同')
                    verify(written)
                    manifest = dict(contractVersion='1.0', kind=kind, identity=identity, revision=version,
                                    previousRevision=previous or None, savedAt=now(),
                                    files={name: digest(value) for name, value in sorted(files.items())})
                    raw = encode(manifest)
                    atomic_write(target, 'commit.json', raw)
                finally:
                    os.close(target)
                os.fsync(snapshots)
                if before_publish:
                    before_publish()
                pointer = dict(kind=kind, identity=identity, revision=version,
                               directory='snapshots/' + slot, digest=digest(raw))
                atomic_write(fd, 'CURRENT.json', encode(pointer))
                return manifest
            finally:
                os.close(snapshots)
        finally:
            os.unlink('.writer.lock', dir_fd=fd)
            os.fsync(fd)
