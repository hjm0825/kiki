#!/usr/bin/env python3
"""按固定分支解析提交，按现场线索检索该提交并读取原文。"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile

from issue_files import directory_lock, relative_path, root_path, safe_path

REMOTE = "https://github.com/hjm0825/kiki.git"
BRANCH = "desktop-source-20261130"
CACHE = ".hutools-source"
# 其余普通文件（包括未知扩展名、无扩展名脚本）均参与 Git 的文本检测。
MEDIA = frozenset("""
.7z .a .avi .bag .blend .bmp .bz2 .class .db .db3 .dll .docx .dxf .exe .gif .gz
.ico .jar .jpeg .jpg .mcap .mesh .mov .mp3 .mp4 .obj .o .pdf .pgm .png .pptx
.rar .so .sqlite .sqlite3 .tar .tif .tiff .wav .webm .webp .xlsx .xz .zip .zst
""".split())
SHA = re.compile(r"[a-f0-9]{40}")
LINE_BYTES = 1024
BLOCK = 65536


def git_command(repo, *args):
    # 始终在裸缓存（或指定父目录）运行，隔离调用者工作树的 Git 环境。
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    env.update(GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    cmd = ["git", "-c", "core.hooksPath=/dev/null", "--literal-pathspecs", "-C", str(repo), *args]
    return cmd, env


def git(repo, *args, data=None):
    cmd, env = git_command(repo, *args)
    result = subprocess.run(cmd, input=data or b"", capture_output=True, timeout=180, env=env)
    if result.returncode:
        raise ValueError(f"Git {args[0]} 失败，请核对仓库、网络及当前账号访问权限")
    return result.stdout


def verify_cache(repo):
    if git(repo, "rev-parse", "--is-bare-repository").strip() != b"true":
        raise ValueError("源码缓存不是裸仓库")
    if git(repo, "config", "--local", "--get-all", "remote.origin.url").strip() != REMOTE.encode():
        raise ValueError("缓存 origin 与固定源码仓库不一致")


def sync(root, repo):
    with directory_lock(root):
        if not repo.exists():
            # 克隆失败时保留已有目录；只有完整的浅克隆才会成为本地缓存。
            with tempfile.TemporaryDirectory(dir=root) as temp:
                clone = Path(temp) / "repository"
                git(root, "clone", "--bare", "--depth=1", "--single-branch", "--no-tags",
                    "--branch", BRANCH, "--filter=blob:none", "--template=", REMOTE, str(clone))
                verify_cache(clone)
                sha = git(clone, "rev-parse", "--verify", f"refs/heads/{BRANCH}^{{commit}}").decode().strip()
                git(clone, "update-ref", f"refs/hutools/snapshots/{sha}", sha)
                clone.rename(repo)
                return sha
    with directory_lock(repo):
        verify_cache(repo)
        git(repo, "fetch", "-q", "--no-tags", "--no-recurse-submodules", "--depth=1",
            "--filter=blob:none", "origin", f"+refs/heads/{BRANCH}:refs/hutools/current")
        sha = git(repo, "rev-parse", "--verify", "refs/hutools/current^{commit}").decode().strip()
        git(repo, "update-ref", f"refs/hutools/snapshots/{sha}", sha)
        return sha


def paths(repo, commit, selected):
    if not SHA.fullmatch(commit):
        raise ValueError("请使用 sync 成功返回的完整提交号")
    source = git(repo, "rev-parse", "--verify", f"refs/hutools/snapshots/{commit}^{{commit}}")
    if source.decode().strip() != commit:
        raise ValueError("提交未经本工具在指定分支核实")
    args = ["ls-tree", "-r", "-z", "--full-tree", commit]
    if selected:
        relative_path(selected)
        args.extend(("--", selected))
    entries = []
    for entry in git(repo, *args).split(b"\0"):
        if not entry:
            continue
        header, path = entry.split(b"\t", 1)
        mode, kind, oid = header.split()
        name = path.decode("utf-8", errors="surrogateescape")
        if mode in (b"100644", b"100755") and kind == b"blob" and PurePosixPath(name).suffix.lower() not in MEDIA:
            entries.append((name, oid.decode()))
    if selected and not entries:
        raise ValueError("固定提交里没有这个普通源码文件或目录")
    return entries


def missing_objects(repo, commit):
    objects = git(repo, "rev-list", "--objects", "--no-object-names", "--missing=print", commit)
    return {row[1:].decode() for row in objects.splitlines() if row.startswith(b"?")}


def fetch_sources(repo, entries, missing):
    # 一次只补取所选文本候选，避免逐 blob 往返和下载 bag / 图片等历史资产。
    needed = sorted({oid for _, oid in entries}.intersection(missing))
    if needed:
        git(repo, "-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q", "--no-tags",
            "--no-recurse-submodules", "--no-write-fetch-head", "--no-filter", "--stdin",
            "origin", data=("\n".join(needed) + "\n").encode())
        missing.difference_update(needed)


def worktree(path):
    if not path:
        return None
    folder = root_path(path)
    if (git(folder, "config", "--local", "--get-all", "remote.origin.url").strip() != REMOTE.encode()
            or Path(os.fsdecode(git(folder, "rev-parse", "--show-toplevel").strip())).resolve() != folder):
        raise ValueError("本地源码副本必须是固定 origin 的工作树根目录")
    return folder


def file_stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def verified_files(folder, entries):
    """逐文件核实工作副本与查询提交的 blob；分支同名或 HEAD 相同都不足以证明文件一致。"""
    if folder is None:
        return {}
    candidates = {}
    for name, oid in entries:
        if not name.isprintable() or name.startswith('"'):
            continue
        try:
            path = safe_path(folder, name)
            candidates[name] = (oid, path, file_stamp(path.stat()))
        except (ValueError, OSError):
            continue
    if not candidates:
        return {}
    digests = git(folder, "hash-object", "--no-filters", "--stdin-paths",
                  data=b"".join(os.fsencode(p) + b"\n" for p in candidates)).splitlines()
    if len(digests) != len(candidates):
        raise ValueError("未能逐文件核实本地源码，无法使用该工作副本")
    return {name: (path, stamp) for (name, (expected, path, stamp)), digest in zip(candidates.items(), digests)
            if digest.decode() == expected}


@contextmanager
def verified_stream(item):
    path, expected = item
    with path.open("rb") as source:
        opened = os.fstat(source.fileno())
        if not stat.S_ISREG(opened.st_mode) or file_stamp(opened) != expected:
            raise ValueError("本地源码在核实后变动，请重新检索")
        try:
            yield source
        finally:
            if file_stamp(path.stat()) != expected:
                raise ValueError("本地源码在读取期间变动，请重新检索")


@contextmanager
def checkout(repo, commit, files):
    """某些宿主只能正常读取检出后的源文件。用私有索引检出固定提交，无需用户工作树。"""
    with tempfile.TemporaryDirectory(prefix="source-checkout-", dir=repo) as temp:
        folder = Path(temp) / "source"
        folder.mkdir()
        cmd, env = git_command(repo, f"--git-dir={repo}", f"--work-tree={folder}", "restore",
                               f"--source={commit}", "--staged", "--worktree", "--", *files)
        env["GIT_INDEX_FILE"] = str(Path(temp) / "index")
        result = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        if result.returncode:
            raise ValueError("固定提交的普通 Git 检出失败，请核实本地存储与宿主权限")
        yield folder


@contextmanager
def stream(repo, *args, empty_exit_ok=False):
    cmd, env = git_command(repo, *args)
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=env) as proc:
        try:
            yield proc.stdout
            code = proc.wait(timeout=15)
            if code and not (empty_exit_ok and code == 1):
                raise ValueError(f"Git {args[0]} 未完成，检索结果不可用")
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.stdout.close()


def bounded_lines(pipe, needle=None):
    # Git 输出可能有单行数 MB 的生成文件。保持内存有界，同时保留真实行号。
    while True:
        first = pipe.readline(BLOCK)
        if not first:
            break
        prefix = first.rstrip(b"\r\n")
        piece = first
        clipped = False
        found = needle is not None and needle in first
        while piece and len(piece) == BLOCK and not piece.endswith(b"\n"):
            overlap = piece[-len(needle):] if needle else b""
            piece = pipe.readline(BLOCK)
            if piece:
                clipped = True
                if needle and not found and needle in overlap + piece:
                    prefix = (overlap + piece).rstrip(b"\r\n")
                    found = True
        yield prefix, clipped, found


def snippet(data, shortened=False, needle=None):
    position = data.find(needle) if needle is not None else 0
    start = max(0, position - LINE_BYTES // 2) if position >= LINE_BYTES else 0
    value = data[start:start + LINE_BYTES].decode("utf-8", errors="replace")
    return ("…" if start else "") + value + ("…" if shortened or len(data) > start + LINE_BYTES else "")


class OutputComplete(Exception):
    """已取齐所需行，可主动停止正在流式读取的 Git 子进程。"""


def search(repo, args, entries):
    query = args.query
    if not query.strip() or len(query.encode()) > 500 or any(char in query for char in "\x00\r\n"):
        raise ValueError("搜索线索需要单行非空文本，最多 500 字节")
    if not 1 <= args.limit <= 100:
        raise ValueError("limit 范围为 1 到 100")
    missing = missing_objects(repo, args.commit)
    matches = []
    truncated = False
    needle = query.encode()
    coverage = {"candidate_files": len(entries), "worktree_text_files": 0, "git_text_files": 0,
                "checkout_candidates": 0, "checkout_text_files": 0,
                "empty_or_binary_files": 0, "unreadable_examples": []}

    def add(name, line, content, clipped):
        if len(matches) >= args.limit:
            raise OutputComplete
        matches.append({"path": name, "line": line, "text": snippet(content, clipped, needle)})

    def scan(name, out, origin):
        if b"\0" in out.peek(8192)[:8192]:
            return False
        coverage[origin] += 1
        for line, (content, clipped, found) in enumerate(bounded_lines(out, needle), 1):
            if found:
                add(name, line, content, clipped)
        return True

    try:
        for start in range(0, len(entries), 200):
            group = entries[start:start + 200]
            local = verified_files(args.worktree, group)
            remote = []
            for name, oid in group:
                if name in local:
                    with verified_stream(local[name]) as out:
                        if scan(name, out, "worktree_text_files"):
                            continue
                remote.append((name, oid))
            if not remote:
                continue
            fetch_sources(repo, remote, missing)
            names = [name for name, _ in remote]
            # -I 跳过的候选必须可见，空结果不能当作覆盖了非文本源码。
            with stream(repo, "grep", "-I", "-l", "-z", "-F", "--no-textconv", "-e", "",
                        args.commit, "--", *names, empty_exit_ok=True) as out:
                text_names = {os.fsdecode(label.split(b":", 1)[1]) for label in out.read().split(b"\0") if label}
            unavailable = [name for name in names if name not in text_names]
            coverage["git_text_files"] += len(text_names)
            if unavailable:
                with checkout(repo, args.commit, unavailable) as folder:
                    for name in unavailable:
                        coverage["checkout_candidates"] += 1
                        with safe_path(folder, name).open("rb") as out:
                            if scan(name, out, "checkout_text_files"):
                                continue
                        coverage["empty_or_binary_files"] += 1
                        if len(coverage["unreadable_examples"]) < 10:
                            coverage["unreadable_examples"].append(name)
            if not text_names:
                continue
            with stream(repo, "grep", "-n", "-I", "-z", "-F", "--no-color", "--no-textconv",
                        "-e", query, args.commit, "--", *sorted(text_names), empty_exit_ok=True) as out:
                for record, clipped, _ in bounded_lines(out):
                    label, line, content = record.split(b"\0", 2)
                    path = label.split(b":", 1)[1].decode("utf-8", errors="replace")
                    add(path, int(line), content, clipped)
    except OutputComplete:
        truncated = True
    return {"commit": args.commit, "matches": matches, "truncated": truncated, "coverage": coverage}


def read(repo, args, entries):
    if len(entries) != 1 or entries[0][0] != args.path:
        raise ValueError("read 需要精确的普通文件相对路径")
    if args.line < 1 or not 0 <= args.context <= 25:
        raise ValueError("需要有效的行号及 0 到 25 行上下文")
    local = verified_files(args.worktree, entries)
    if args.path in local:
        with verified_stream(local[args.path]) as out:
            if b"\0" not in out.peek(8192)[:8192]:
                return context(args, out, "verified_worktree")
    fetch_sources(repo, entries, missing_objects(repo, args.commit))
    try:
        with stream(repo, "cat-file", "blob", entries[0][1]) as out:
            if b"\0" in out.peek(8192)[:8192]:
                with checkout(repo, args.commit, [args.path]) as folder:
                    with safe_path(folder, args.path).open("rb") as normal:
                        if b"\0" in normal.peek(8192)[:8192]:
                            raise ValueError("固定提交的该文件在正常检出后仍为二进制，无法按行读取")
                        result = context(args, normal, "pinned_checkout")
            else:
                result = context(args, out, "git")
            # 完成局部读取后即终止 Git 管道，避免无谓读取大文件的剩余部分。
            raise OutputComplete
    except OutputComplete:
        return result


def context(args, out, source):
    first = max(1, args.line - args.context)
    last = args.line + args.context
    lines = []
    for line, (data, clipped, _) in enumerate(bounded_lines(out), 1):
        if line >= first:
            lines.append({"line": line, "text": snippet(data, clipped)})
        if line == last:
            break
    if not any(row["line"] == args.line for row in lines):
        raise ValueError("请求行号超出了源码范围")
    return {"commit": args.commit, "path": args.path, "lines": lines, "source": source}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("sync", "search", "read"):
        sub = commands.add_parser(name)
        sub.add_argument("--root", required=True, help="已确认的本地数据根目录")
        if name != "sync":
            sub.add_argument("--commit", required=True, help="sync 返回的完整提交")
            sub.add_argument("--path", required=(name == "read"))
            sub.add_argument("--worktree", help="可选的本机只读源码副本，逐文件核实后使用")
        if name == "search":
            sub.add_argument("--query", required=True, help="从单据获得的原文线索，按字面检索")
            sub.add_argument("--limit", type=int, default=25)
        if name == "read":
            sub.add_argument("--line", type=int, required=True)
            sub.add_argument("--context", type=int, default=3)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        root = root_path(args.root)
        repo = safe_path(root, CACHE, must_exist=False)
        if args.action == "sync":
            result = {"commit": sync(root, repo), "branch": BRANCH, "repository": REMOTE}
        else:
            with directory_lock(repo):
                verify_cache(repo)
                args.worktree = worktree(args.worktree)
                entries = paths(repo, args.commit, args.path)
                result = search(repo, args, entries) if args.action == "search" else read(repo, args, entries)
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"源码访问失败：{exc}\n")


if __name__ == "__main__":
    main()
