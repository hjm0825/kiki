#!/usr/bin/env python3
"""查看或保存已确认的使用者姓名和单据存储目录。"""
import argparse
import json
import os
from pathlib import Path

from issue_files import directory_lock, load_json, root_path, write_json


def config_file():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    base = Path(base)
    if not base.is_absolute():
        raise ValueError("XDG_CONFIG_HOME 须为绝对路径")
    return base / "hutools" / "issue-profile.json"


def writable_root(value):
    path = root_path(value)
    if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
        raise ValueError(f"当前用户不能读写此目录：{path}")
    return path


def profile(path):
    if path.is_symlink() or any(p.is_symlink() for p in path.parents):
        raise ValueError(f"配置路径含符号链接：{path}")
    if not path.exists():
        return {"status": "unconfigured"}
    data = load_json(path)
    if not isinstance(data, dict) or any(
        not isinstance(data.get(k), str) or not data[k].strip() for k in ("name", "root")
    ):
        raise ValueError(f"配置格式有误：{path}")
    result = {"name": data["name"], "root": data["root"]}
    try:
        writable_root(result["root"])
    except (ValueError, OSError) as exc:
        return {**result, "status": "root_unavailable", "reason": str(exc)}
    return {**result, "status": "ready"}


def configure(path, name, root):
    if name is None and root is None:
        raise ValueError("请提供本次确认的姓名或根目录")
    if any(p.is_symlink() for p in path.parents):
        raise ValueError(f"配置路径含符号链接：{path}")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with directory_lock(path.parent):
        saved = profile(path)
        name = name.strip() if name is not None else saved.get("name")
        if not name or not name.isprintable():
            raise ValueError("请输入已确认的姓名")
        confirmed_root = root is not None
        root = root if confirmed_root else saved.get("root")
        if not root or not Path(root).expanduser().is_absolute():
            raise ValueError("请输入已确认的绝对目录")
        root = Path(root).expanduser()
        if confirmed_root and not root.exists():
            if ".." in root.parts or any(p.is_symlink() for p in (root, *root.parents)):
                raise ValueError(f"拒绝经链接或上级路径创建存储目录：{root}")
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
        root = writable_root(root)
        write_json(path, {"name": name, "root": str(root)})
        return profile(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("show")
    save = actions.add_parser("configure")
    save.add_argument("--name")
    save.add_argument("--root")
    args = parser.parse_args()
    try:
        path = config_file()
        result = profile(path) if args.action == "show" else configure(path, args.name, args.root)
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"读取或保存本地配置失败：{exc}\n")


if __name__ == "__main__":
    main()
