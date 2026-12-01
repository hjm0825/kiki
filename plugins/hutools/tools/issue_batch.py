#!/usr/bin/env python3
"""固定当前项目负责人的批量清单，逐单保存处理结果。"""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import sys
from uuid import uuid4

from issue_files import component, directory_lock, load_json, root_path, safe_path, write_json


OUTCOMES = ("published", "skipped", "unchanged", "transferred", "blocked")


def snapshot(document, owner):
    if not isinstance(document, dict) or document.get("complete") is not True:
        raise ValueError("取齐云效全部页面后才能开始本批")
    pages = document.get("pages")
    if not isinstance(pages, list):
        raise ValueError("pages 应为各页单据列表")
    entries = {}
    for page in pages:
        if not isinstance(page, list):
            raise ValueError("每一页应为单据列表")
        for row in page:
            if not isinstance(row, dict) or not isinstance(row.get("owner"), str):
                raise ValueError("每条单据须有可核对的负责人字段")
            if row["owner"] != owner:
                continue
            issue = component(row.get("issue"))
            created = row.get("created")
            if not isinstance(created, str):
                raise ValueError(f"{issue} 缺少创建时间")
            created_at = datetime.fromisoformat(created.replace("Z", "+00:00"))
            if created_at.utcoffset() is None:
                raise ValueError(f"{issue} 缺少创建时间的时区")
            if issue in entries and entries[issue] != created_at:
                raise ValueError(f"{issue} 跨页的创建时间冲突，请核对云效原单")
            entries[issue] = created_at
    # 同时创建的单按单号固定顺序，否则遵循创建时间从新到旧。
    return sorted(sorted(entries), key=entries.get, reverse=True)


def view(record, detailed=False):
    if not record:
        return {"status": "none"}
    index = len(record["finished"])
    total = len(record["issues"])
    issue = record["issues"][index] if index < total else None
    result = {
        "owner": record["owner"], "batch": record["batch"], "total": total,
        "finished": index, "issue": issue, "status": "running",
    }
    if issue is None:
        result["status"] = "complete"
    elif record["pause_reason"]:
        result.update(status="paused", reason=record["pause_reason"])
    if detailed or issue is None:
        finished = record["finished"]
        result["counts"] = dict(Counter(row["outcome"] for row in finished))
        result["blocked"] = [
            {"issue": row["issue"], "reason": row["reason"]}
            for row in finished if row["outcome"] == "blocked"
        ]
        result["transferred"] = [row["issue"] for row in finished if row["outcome"] == "transferred"]
    return result


def run(args):
    owner = args.owner.strip()
    if not owner or not owner.isprintable():
        raise ValueError("请输入已确认的姓名")
    root = root_path(args.root)
    owner_key = hashlib.sha256(owner.encode()).hexdigest()
    path = safe_path(root, f".hutools/batches/{owner_key}.json", must_exist=False)
    with directory_lock(root):
        record = load_json(path) if path.exists() else None
        if record is not None and record.get("owner") != owner:
            raise ValueError("本地清单负责人不匹配，请核对原文件")
        current = view(record, args.action == "summary")
        if args.action in ("next", "summary"):
            return current
        if args.action == "start":
            if current["status"] in ("running", "paused"):
                return current
            issues = snapshot(json.load(sys.stdin), owner)
            record = {"batch": uuid4().hex, "owner": owner, "issues": issues,
                      "finished": [], "pause_reason": ""}
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        else:
            if record is None or record["batch"] != args.batch or current["status"] == "complete":
                raise ValueError("本次操作与当前批次不匹配，请重新查看批次状态")
            if args.action == "resume":
                record["pause_reason"] = ""
            else:
                if args.issue != current["issue"]:
                    raise ValueError("本次操作与当前问题单不匹配，请重新查看批次状态")
                reason = args.reason.strip() if args.reason else ""
                if args.action == "pause":
                    if not reason:
                        raise ValueError("请记录项目整体访问受阻的具体原因")
                    record["pause_reason"] = reason
                else:
                    if current["status"] == "paused":
                        raise ValueError("请先恢复暂停的批次")
                    if args.outcome == "blocked" and not reason:
                        raise ValueError("请记录当前单据受阻的具体原因")
                    record["finished"].append({
                        "issue": args.issue, "outcome": args.outcome, "reason": reason,
                    })
        write_json(path, record)
        return view(record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("start", "next", "pause", "resume", "finish", "summary"):
        sub = actions.add_parser(action)
        sub.add_argument("--root", required=True, help="已确认的本地存储根目录")
        sub.add_argument("--owner", required=True)
        if action in ("pause", "resume", "finish"):
            sub.add_argument("--batch", required=True)
        if action in ("pause", "finish"):
            sub.add_argument("--issue", required=True)
            sub.add_argument("--reason", required=action == "pause")
        if action == "finish":
            sub.add_argument("--outcome", choices=OUTCOMES, required=True)
    try:
        print(json.dumps(run(parser.parse_args()), ensure_ascii=False))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.exit(1, f"批量清单操作失败：{exc}\n")


if __name__ == "__main__":
    main()
