"""单据包共用的本地文件保护与原子写入。"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import tempfile


def root_path(root):
    path = Path(root).expanduser().absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(f"路径含符号链接：{path}")
    if not path.is_dir() or path.resolve() == Path(path.anchor):
        raise ValueError(f"存储路径须为已存在的普通目录，不能是文件系统根：{path}")
    return path.resolve()


def relative_path(value):
    if not isinstance(value, str) or not value or "\\" in value:
        raise ValueError("需要非空的 POSIX 相对路径")
    path = PurePosixPath(value)
    if path.is_absolute() or path.as_posix() != value or any(
        part in ("", ".", "..") for part in value.split("/")
    ):
        raise ValueError(f"非规范或越界路径：{value}")
    return path


def component(value):
    path = relative_path(value)
    if len(path.parts) != 1 or value.startswith(".") or not value.isprintable():
        raise ValueError("单号和文件名须为单个可见路径分量")
    return value


def safe_path(root, relative, must_exist=True):
    current = root_path(root)
    for part in relative_path(relative).parts:
        if current.exists() and not current.is_dir():
            raise ValueError(f"路径祖先不是目录：{current}")
        current /= part
        if current.is_symlink():
            raise ValueError(f"拒绝符号链接：{current}")
    if must_exist and not current.is_file():
        raise ValueError(f"未找到普通文件：{current}")
    return current


def canonical(value):
    # 兼容已有附件来源标识的字节表示。
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def fingerprint(path):
    path = Path(path)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise ValueError(f"仅支持普通文件：{path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise ValueError(f"读取期间文件已替换：{path}")
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    after = path.lstat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns
    ):
        raise ValueError(f"读取期间文件发生变化：{path}")
    return {"bytes": before.st_size, "sha256": digest.hexdigest()}


@contextmanager
def directory_lock(directory):
    # 在目录 inode 上加锁，原子替换其中的索引文件不会使锁失效。
    fd = os.open(root_path(directory), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def load_json(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"需要普通 JSON 文件：{path}")
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(path, value):
    safe_path(path.parent, path.name, must_exist=False)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as stream:
        temp = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
            parent_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(parent_fd)
            finally:
                os.close(parent_fd)
        finally:
            temp.unlink(missing_ok=True)
