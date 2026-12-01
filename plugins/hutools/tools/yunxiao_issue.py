#!/usr/bin/env python3
"""盘点云效单号目录及保存或复用可核验附件。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
from uuid import uuid4

from issue_files import (
    canonical, component, directory_lock, fingerprint, load_json, root_path, safe_path, write_json,
)


def inventory(directory):
    files = []
    skipped = []

    def walk_error(error):
        raise error

    for base, dirs, names in os.walk(directory, onerror=walk_error):
        base = Path(base)
        for name in dirs[:]:
            if (base / name).is_symlink():
                dirs.remove(name)
                skipped.append(str((base / name).relative_to(directory)))
        for name in names:
            path = base / name
            rel = str(path.relative_to(directory))
            info = path.lstat()
            if stat.S_ISREG(info.st_mode):
                files.append({"path": rel, "size": info.st_size})
            else:
                skipped.append(rel)
    return {"path": str(directory), "files": sorted(files, key=lambda f: f["path"]),
            "skipped": sorted(skipped)}


def attachment(directory, args):
    download_fingerprint = None
    if args.action == "store":
        name = component(args.name)
        download_fingerprint = fingerprint(args.file)
        if args.revision is None:
            # 云效缺少可靠修订号时，用本次真实下载的内容区分同名替换件。
            args.revision = "sha256:" + download_fingerprint["sha256"]
    identity = {k: getattr(args, k) for k in ("project", "attachment", "revision")}
    if not all(v.strip() for v in identity.values()):
        raise ValueError("项目、附件和修订标识须来自本单")
    key = hashlib.sha256(canonical(identity)).hexdigest()
    folder = safe_path(directory, f"云效附件/{key}", must_exist=False)
    record = safe_path(directory, f"云效附件/{key}/来源.json", must_exist=False)
    expected = None
    if record.exists():
        meta = load_json(record)
        if not isinstance(meta, dict) or meta.get("source") != identity:
            raise ValueError(f"请核对附件来源记录：{record}")
        generation = component(meta["copy"])
        name = component(meta["name"])
        copy = safe_path(folder, f"{generation}/{name}", must_exist=False)
        expected = meta["fingerprint"]
        if download_fingerprint is not None and download_fingerprint != expected:
            raise ValueError("同一修订的下载内容已变化，请核对修订标识，或省略修订号按内容归档")
        if copy.is_file() and fingerprint(copy) == expected:
            return {"path": str(copy), "revision": args.revision}
    if args.action == "lookup":
        return {"path": None}

    folder.mkdir(parents=True, exist_ok=True)
    generation = uuid4().hex
    destination = folder / generation
    # 文件写完并核对后才提交来源记录。修复损坏附件时保留此前的副本。
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        staged = Path(staging) / "payload"
        shutil.copyfile(args.file, staged)
        digest = fingerprint(staged)
        if digest != download_fingerprint:
            raise ValueError("下载文件在归档期间变化，请重新核对附件")
        destination.mkdir()
        copy = destination / name
        staged.replace(copy)
    write_json(record, {"source": identity, "copy": generation, "name": name,
                        "fingerprint": digest})
    return {"path": str(copy), "revision": args.revision}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("inspect", "lookup", "store"):
        cmd = actions.add_parser(name)
        cmd.add_argument("--parent", type=Path, required=True)
        cmd.add_argument("--issue", required=True)
        if name in ("lookup", "store"):
            for field in ("project", "attachment"):
                cmd.add_argument("--" + field, required=True)
            cmd.add_argument("--revision", required=name == "lookup")
        if name == "store":
            cmd.add_argument("--file", type=Path, required=True)
            cmd.add_argument("--name", required=True)
    args = parser.parse_args()
    try:
        parent = root_path(args.parent)
        directory = safe_path(parent, component(args.issue), must_exist=False)
        if args.action == "inspect":
            directory.mkdir(mode=0o700, exist_ok=True)

        with directory_lock(directory):
            if args.action == "inspect":
                result = inventory(directory)
            else:
                result = attachment(directory, args)
        print(json.dumps(result, ensure_ascii=False))
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.exit(1, f"云效单据归档失败：{exc}\n")


if __name__ == "__main__":
    main()
