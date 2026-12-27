"""Lossless outer storage for closed, locked campaign runs. SQLite offsets stay logical."""
import ctypes as c
import fcntl
import hashlib
import io
import json
import os
from functools import lru_cache
from pathlib import Path
import shutil
import tempfile
from contextlib import contextmanager

import retention

STORE = '.zstd-v1'
CHUNK = 4 * 1024**2
STREAMS = ('sdk.blocks', 'diagnostics.blocks')
LOGS = ('native-planning.log', 'native-control.log')


@lru_cache(maxsize=1)
def _library():
    lib = c.CDLL('libzstd.so.1')
    for name in ('ZSTD_compress', 'ZSTD_decompress'):
        fn = getattr(lib, name)
        fn.argtypes = [c.c_void_p, c.c_size_t, c.c_void_p, c.c_size_t]
        if name == 'ZSTD_compress':
            fn.argtypes.append(c.c_int)
        fn.restype = c.c_size_t
    return lib


def _transform(data, compress):
    # Both input and output are bounded independently of the archive header.
    lib = _library()
    out = c.create_string_buffer(CHUNK * 2 if compress else CHUNK)
    fn = lib.ZSTD_compress if compress else lib.ZSTD_decompress
    n = fn(out, len(out), data, len(data), *([6] if compress else []))
    if n > len(out):  # libzstd encodes errors as negative size_t values.
        raise OSError('Zstd 压缩或解压失败')
    return out[:n]


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _sync(folder):
    fd = os.open(folder, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _identity(path):
    st = path.lstat()
    return st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns


def _member(folder, name):
    parts = Path(name).parts
    if (not parts or Path(name).is_absolute() or '..' in parts or
            (name not in STREAMS + LOGS and not (len(parts) > 1 and parts[0] == 'glog'))):
        raise OSError('无效归档成员')
    if folder.is_symlink() or any((folder / Path(*parts[:i])).is_symlink()
                                  for i in range(1, len(parts))):
        raise OSError('拒绝跨链接访问录制')
    return folder / name


def _archive_file(folder, name):
    file = _member(folder, name)
    file = file.with_name(file.name + '.zst')
    if file.is_symlink():
        raise OSError('归档数据文件不能是链接')
    return file


def _write(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    chunks = []
    with source.open('rb') as original, target.open('xb') as packed:
        while raw := original.read(CHUNK):
            encoded = _transform(raw, True)
            chunks.append([packed.tell(), len(encoded), len(raw), _sha(raw)])
            packed.write(encoded)
        packed.flush()
        os.fsync(packed.fileno())
    return chunks


@lru_cache(maxsize=32)
def _index(folder, identity):
    file = folder / 'index.json'
    if folder.is_symlink() or file.is_symlink():
        raise OSError('无效的归档索引路径')
    try:
        checksum, data = file.read_bytes().split(b'\n', 1)
        if checksum != _sha(data).encode():
            raise ValueError
        result = json.loads(data)
        if (result['chunk'] != CHUNK or result['version'] != 1
                or not set(STREAMS) <= result['files'].keys()
                or not isinstance(result['links'],dict)):
            raise ValueError
        for name, chunks in result['files'].items():
            _member(folder, name)
            offset = 0
            for i, (pos, size, length, sha) in enumerate(chunks):
                if (pos != offset or not 0 < size <= CHUNK*2 or not 0 < length <= CHUNK
                        or len(sha) != 64 or (i < len(chunks)-1 and length != CHUNK)):
                    raise ValueError
                offset += size
        return result
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise OSError('归档索引校验失败') from exc


def index(folder):
    return _index(folder, _identity(folder / 'index.json'))


@lru_cache(maxsize=8)
def _chunk(path, identity, offset, size, length, sha):
    with path.open('rb') as f:
        f.seek(offset)
        packed = f.read(size)
    if len(packed) != size:
        raise OSError('归档块截断')
    raw = _transform(packed, False)
    if len(raw) != length or _sha(raw) != sha:
        raise OSError('归档块校验失败')
    return raw


class Reader(io.RawIOBase):
    def __init__(self, folder, name):
        self.path = _archive_file(folder, name)
        self.identity = _identity(self.path)
        self.parts = index(folder)['files'].get(name)
        if self.parts is None or self.identity[2] != (sum(self.parts[-1][:2]) if self.parts else 0):
            raise OSError('录制成员缺失或长度不符')
        self.position = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        if whence != 0 or offset < 0:
            raise OSError('无效录制偏移')
        self.position = offset
        return offset

    def readinto(self, buf):
        done = 0
        while done < len(buf):
            i, pos = divmod(self.position, CHUNK)
            if i >= len(self.parts):
                break
            raw = _chunk(self.path, self.identity, *self.parts[i])
            n = min(len(buf)-done, len(raw)-pos)
            if n <= 0:
                break
            buf[done:done+n] = raw[pos:pos+n]
            self.position += n
            done += n
        return done


def open_binary(path, name):
    try:
        return (path / name).open('rb')
    except FileNotFoundError:
        folder = path / STORE
        target = index(folder)['links'].get(name)
        if target is not None:
            name = str(Path(name).parent / target)
        return Reader(folder, name)


def logs(path, pattern):
    matches = set(path.glob(pattern))
    if (path / STORE).exists():
        matches.update(path / name for name in index(path / STORE)['files']
                       if Path(name).match(pattern))
    return sorted(matches)


def open_log(path, file):
    return io.TextIOWrapper(io.BufferedReader(open_binary(path, str(file.relative_to(path)))),
                            encoding='utf-8', errors='replace')


def _targets(path):
    files = [path / n for n in STREAMS + LOGS if (path / n).exists()]
    if (path / 'glog').is_symlink():
        raise OSError('拒绝归档外部日志目录')
    files.extend((path / 'glog').rglob('*'))
    members, links = {}, {}
    for file in files:
        name = str(file.relative_to(path))
        if file.is_symlink():
            target = file.readlink()
            if (not name.startswith('glog/') or len(target.parts) != 1 or target.name in ('', '..')
                    or not (file.parent / target).is_file() or (file.parent / target).is_symlink()):
                raise OSError('无效的日志链接')
            links[name] = str(target)
        elif file.is_file():
            members[name] = file
        elif not file.is_dir():
            raise OSError('无效的录制文件')
    return members, links


def _verify(path, folder, require_original):
    """Re-read persisted frames before retiring any source. Retry tolerates partial retirement."""
    info = index(folder)
    if (info['run'] != path.name or info['manifest'] != _sha((path/'manifest.json').read_bytes())
            or info['files'].keys() & info['links'].keys()):
        raise OSError('归档身份不匹配')
    for name in info['files']:
        source = _member(path, name)
        if source.is_symlink():
            raise OSError('原始文件变为链接')
        with Reader(folder, name) as packed:
            if require_original or source.exists():
                with source.open('rb') as original:
                    while raw := original.read(CHUNK):
                        if packed.read(len(raw)) != raw:
                            raise OSError('归档与原件不一致')
                    if packed.read(1):
                        raise OSError('归档含多余内容')
            else:
                while packed.read(CHUNK):
                    pass
    for name, target in info['links'].items():
        file = _member(path, name)
        if (not name.startswith('glog/') or Path(target).name != target
                or str(Path(name).parent / target) not in info['files']
                or ((require_original or os.path.lexists(file)) and file.readlink() != Path(target))):
            raise OSError('日志链接不一致')
    return info


@contextmanager
def _staging(path):
    # Only the closed run's writer-lock owner uses this reserved scratch directory.
    # A kill before rename leaves both original streams intact.
    stage = path / (STORE + '.pending')
    if stage.exists():
        if stage.is_symlink() or not all((path / n).is_file() for n in STREAMS):
            raise OSError('无法确认未完成归档的原件')
        shutil.rmtree(stage)
    stage.mkdir(mode=0o700)
    try:
        yield stage
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def _publish(path, folder, reserve):
    files, links = _targets(path)
    if not set(STREAMS) <= files.keys():
        raise OSError('录制流不完整')
    size = sum(f.stat().st_size for f in files.values())
    with _staging(path) as stage:
        if shutil.disk_usage(path).free < reserve + size + size//50 + 1024**2:
            raise OSError('无损归档临时空间不足')
        parts = {n:_write(f, _archive_file(stage,n)) for n,f in files.items()}
        info = dict(version=1, chunk=CHUNK, run=path.name, files=parts, links=links,
                    manifest=_sha((path/'manifest.json').read_bytes()), source_bytes=size)
        data = json.dumps(info, sort_keys=True, ensure_ascii=False).encode()
        with (stage/'index.json').open('xb') as meta:
            meta.write(_sha(data).encode() + b'\n' + data)
            meta.flush()
            os.fsync(meta.fileno())
        for parent, _, _ in os.walk(stage, topdown=False):
            _sync(parent)
        _verify(path, stage, True)
        if shutil.disk_usage(path).free < reserve:
            raise OSError('无损归档空间低于预留量')
        stage.rename(folder)
        _sync(path)


def seal(run, reserve, *, keep_sources=False):
    """Recheck the locked files locally, independent of any batch result dictionary."""
    path = run.path
    folder = path / STORE
    if type(reserve) is not int or reserve < 0 or type(keep_sources) is not bool:
        raise ValueError('预留空间无效')
    with retention.guard(path.parent), (path/'.writer').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        wal = path / 'history.db-wal'
        if (path.is_symlink() or folder.is_symlink() or run.schema != 2 or run.status != 'complete' or
                run.manifest.get('mode') not in ('pilot','formal') or
                run.manifest.get('request_id') != path.name or not run.manifest.get('record') or
                json.loads((path/'manifest.json').read_bytes()) != run.manifest or
                run.manifest.get('recording') != 'locked' or not run.locked or
                retention._writing(run) or (wal.exists() and wal.stat().st_size)):
            raise ValueError('只允许归档关闭且锁定的完整录制')
        sources, links = _targets(path)
        identities = {n:_identity(file) for n,file in sources.items()}
        if run.audit()['status'] != 'verified':
            raise ValueError('录制审计缺失，拒绝归档')
        if not folder.exists():
            _publish(path, folder, reserve)
            info = index(folder)
        else:
            info = _verify(path, folder, False)
            _sync(path)
        if (not identities.keys() <= info['files'].keys() or not links.items() <= info['links'].items()
                or any(_identity(sources[n]) != key for n,key in identities.items())):
            raise OSError('归档期间原件发生变化')
        if keep_sources:
            # 停派事故补封时原件仍作为独立证据保留，重试也须逐字节核验。
            _verify(path, folder, True)
        else:
            for name in [*links, *sources]:
                _member(path, name).unlink()
            for parent in {file.parent for file in sources.values()}:
                _sync(parent)
        _sync(path)
        return dict(format='zstd-v1', source_bytes=info['source_bytes'],
                    stored_bytes=retention._usage(folder))


def restore(path, dest):
    """Recreate the original file tree at a new location without touching the archive."""
    if (dest.name != path.name or os.path.lexists(dest) or
            dest.resolve().is_relative_to(path.resolve())):
        raise ValueError('请指定录制目录之外的新路径，末级目录须为原运行号')
    folder = path / STORE
    info = _verify(path, folder, False)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / path.name
        shutil.copytree(path, stage, symlinks=True, ignore=lambda p,n: [STORE] if Path(p)==path else [])
        for name in info['files']:
            file = _member(stage, name)
            if not file.exists():
                with Reader(folder, name) as src, file.open('xb') as output:
                    shutil.copyfileobj(src, output)
        for name, target in info['links'].items():
            file = _member(stage, name)
            if not file.is_symlink():
                file.symlink_to(target)
        from history import read_run
        if read_run(stage.parent, stage.name).audit()['status'] != 'verified':
            raise OSError('还原录制未通过审计')
        stage.rename(dest)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='将无损录制恢复至新目录')
    parser.add_argument('run', type=Path)
    parser.add_argument('dest', type=Path)
    args = parser.parse_args()
    restore(args.run, args.dest)
