#!/usr/bin/env python3
"""云效单据本地草稿、材料比较和提交核对。输入、输出均为 JSON。"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
import re
import sqlite3
import stat
import sys
from uuid import uuid4
from issue_files import component, root_path, safe_path


PROJECT = "1ee33a9ddb6eabc693a2fa29c4"
DATABASE = "issue.sqlite3"
ACTIONS = ("status", "check", "draft", "skip", "prepare", "reconcile", "reject")


def dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def string(data, field, allow_empty=False):
    value = data.get(field)
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValueError(f"{field} 需要字符串" if allow_empty else f"{field} 需要非空字符串")
    return value


def records(snapshot, field):
    items = snapshot.get(field)
    if not isinstance(items, list):
        raise ValueError(f"{field} 需要完整列表，空列表用 []")
    result = {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"{field} 含无效记录")
        identity = string(item, "id")
        if identity in result:
            raise ValueError(f"{field} 存在重复 ID，请核实分页")
        result[identity] = item
    return result


def issue_page(data, issue):
    page = data.get("snapshot")
    if not isinstance(page, dict) or page.get("project") != PROJECT or page.get("issue") != issue:
        raise ValueError("材料所属项目或单号不符")
    return page


def comments(page):
    return {key: {"author": string(row, "author"), "text": string(row, "text", allow_empty=True)}
            for key, row in records(page, "comments").items()}


def material(data, issue):
    page = issue_page(data, issue)
    fields = page.get("fields", {})
    if not isinstance(fields, dict):
        raise ValueError("fields 需要稳定的单据分析字段")
    attachments = {}
    for key, row in records(page, "attachments").items():
        record = {"name": string(row, "name")}
        if "sha256" in row:
            digest = string(row, "sha256").lower()
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("附件 sha256 必须是 64 位十六进制串")
            record["sha256"] = digest
        if "revision" in row:
            record["revision"] = string(row, "revision")
        if "unused_reason" in row:
            if "sha256" in record or "revision" in record:
                raise ValueError("unused_reason 仅用于本单无需使用且无法核实版本的附件")
            record["unused_reason"] = string(row, "unused_reason")
        elif len(record) == 1:
            raise ValueError("附件须有可靠修订或实际 sha256，本单无需使用的未核验附件须说明 unused_reason")
        attachments[key] = record
    return {"body": string(page, "body", allow_empty=True), "fields": fields,
            "comments": comments(page), "attachments": attachments}


def database_path(root, issue):
    directory = safe_path(root_path(root), component(issue), must_exist=False)
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("单号路径必须是根目录中的普通目录")
    for suffix in ("", "-journal", "-shm", "-wal"):
        candidate = directory / (DATABASE + suffix)
        if candidate.is_symlink():
            raise ValueError("状态数据库及其辅助文件不支持符号链接")
        if candidate.exists():
            info = candidate.stat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("状态存储需要独立的普通文件")
    return directory / DATABASE


def initialize(db, issue):
    # 身份绑定可防止复制或误用另一单目录后，继承错误的发布记录。
    db.execute("CREATE TABLE IF NOT EXISTS identity(project TEXT, issue TEXT)")
    row = db.execute("SELECT project,issue FROM identity").fetchone()
    if row is None:
        db.execute("INSERT INTO identity VALUES(?,?)", (PROJECT, issue))
    elif tuple(row) != (PROJECT, issue):
        raise ValueError("数据库所属项目或单号与当前请求不符")
    db.execute("""
        CREATE TABLE IF NOT EXISTS drafts (
            seq INTEGER PRIMARY KEY, draft_id TEXT UNIQUE NOT NULL, text TEXT NOT NULL,
            evidence TEXT NOT NULL, snapshot TEXT NOT NULL, state TEXT NOT NULL,
            attempt_id TEXT UNIQUE, actor TEXT, prepared_at TEXT, preflight TEXT,
            unchanged_reason TEXT, comment_id TEXT UNIQUE, receipt TEXT
        )
    """)
    # 重跑、两个会话同时确认时，只有提交事务成功的一个调用能取得发送许可。
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON drafts(state) WHERE state='pending'")


def read_state(db, state):
    return db.execute("SELECT * FROM drafts WHERE state=? ORDER BY seq DESC LIMIT 1", (state,)).fetchone()


def details(row):
    if row is None:
        return None
    result = {key: row[key] for key in
              ("draft_id", "text", "state", "attempt_id", "prepared_at", "actor", "comment_id")}
    result["evidence"] = json.loads(row["evidence"])
    return result


def comparable(db, snapshot):
    own_ids = {row[0] for row in db.execute("SELECT comment_id FROM drafts WHERE state='published'")}
    result = dict(snapshot)
    result["comments"] = {k: v for k, v in snapshot["comments"].items() if k not in own_ids}
    return result


def require_draft(db, data):
    row = db.execute("SELECT * FROM drafts WHERE draft_id=? AND state='draft'",
                     (string(data, "draft_id"),)).fetchone()
    if row is None:
        raise ValueError("原草稿已修改、跳过或提交，请重新查看当前单据")
    return row


def prepare(db, data, issue):
    row = require_draft(db, data)
    text = string(data, "text")
    if text != row["text"]:
        raise ValueError("已确认的全文与当前草稿不一致")
    actor = string(data, "actor")
    latest = material(data, issue)
    reason = data.get("unchanged_reason")
    if comparable(db, latest) != comparable(db, json.loads(row["snapshot"])):
        if not isinstance(reason, str) or not reason.strip():
            return {"action": "review_changes", "draft_id": row["draft_id"]}
    attempt = uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    db.execute("""UPDATE drafts SET state='pending', attempt_id=?, actor=?, prepared_at=?,
                  preflight=?, unchanged_reason=? WHERE draft_id=?""",
               (attempt, actor, now, dump(latest), reason, row["draft_id"]))
    return {"action": "send_once", "attempt_id": attempt, "draft_id": row["draft_id"], "text": text}


def reconcile(db, data, issue, row):
    current = comments(issue_page(data, issue))
    old = json.loads(row["preflight"])["comments"]
    # 云效富文本的空段落回读为单独一行 U+FEFF，保留所有其他正文与换行。
    def displayed(text):
        return re.sub(r"(?m)^\ufeff+$", "", text)

    candidates = [cid for cid, comment in current.items()
                  if cid not in old and comment["author"] == row["actor"]
                  and displayed(comment["text"]) == displayed(row["text"])]
    if "comment_id" in data:
        selected = string(data, "comment_id")
        if selected not in candidates:
            raise ValueError("云效回执定位的评论与待核实提交不符")
    elif len(candidates) == 1:
        selected = candidates[0]
    else:
        return {"action": "verify_pending", "pending": details(row), "candidates": candidates}
    db.execute("UPDATE drafts SET state='published', comment_id=? WHERE attempt_id=?",
               (selected, row["attempt_id"]))
    return {"action": "published", "comment_id": selected, "attempt_id": row["attempt_id"]}


def action(db, name, data, issue):
    pending = read_state(db, "pending")
    if name == "status":
        return {"pending": details(pending), "draft": details(read_state(db, "draft")),
                "published": details(read_state(db, "published"))}
    if name in ("reconcile", "reject"):
        attempt = string(data, "attempt_id")
        if pending is None or pending["attempt_id"] != attempt:
            known = db.execute("SELECT state,comment_id FROM drafts WHERE attempt_id=?", (attempt,)).fetchone()
            if name == "reconcile" and known and known["state"] == "published":
                issue_page(data, issue)
                return {"action": "published", "comment_id": known["comment_id"], "attempt_id": attempt}
            if name == "reject" and known and known["state"] == "rejected":
                return {"action": "rejected", "attempt_id": attempt}
            raise ValueError("本单没有该待核实提交")
        if name == "reconcile":
            return reconcile(db, data, issue, pending)
        receipt = string(data, "receipt")
        db.execute("UPDATE drafts SET state='rejected',receipt=? WHERE attempt_id=?", (receipt, attempt))
        return {"action": "rejected", "attempt_id": attempt}
    if pending is not None:
        if name in ("prepare", "check"):
            return {"action": "verify_pending", "pending": details(pending)}
        raise ValueError("有待核实的提交，请先核对云效再处理")
    if name == "check":
        mode = string(data, "mode")
        if mode not in ("single", "batch"):
            raise ValueError("mode 必须为 single 或 batch")
        snapshot = material(data, issue)
        prior = read_state(db, "published")
        if mode == "batch" and prior:
            # 未使用的无版本附件不阻碍本单出评论，但现有信息不足以证明下轮材料完全相同。
            versions_known = all("unused_reason" not in file for file in snapshot["attachments"].values())
            if versions_known and comparable(db, json.loads(prior["preflight"])) == comparable(db, snapshot):
                return {"action": "unchanged", "comment_id": prior["comment_id"]}
        return {"action": "analyze"}
    if name == "draft":
        snapshot = material(data, issue)
        text = string(data, "text")
        sources = data.get("evidence")
        if not isinstance(sources, list) or not sources or not all(isinstance(s, str) and s.strip() for s in sources):
            raise ValueError("evidence 需要至少一条本单可复核的证据或取证位置")
        draft_id = uuid4().hex
        db.execute("UPDATE drafts SET state='superseded' WHERE state='draft'")
        db.execute("INSERT INTO drafts(draft_id,text,evidence,snapshot,state) VALUES(?,?,?,?,'draft')",
                   (draft_id, text, dump(sources), dump(snapshot)))
        return {"action": "review", "draft_id": draft_id, "text": text}
    if name == "skip":
        row = require_draft(db, data)
        db.execute("UPDATE drafts SET state='skipped' WHERE draft_id=?", (row["draft_id"],))
        return {"action": "skipped", "draft_id": row["draft_id"]}
    return prepare(db, data, issue)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--root", required=True, help="用户已确认的存储根目录")
    parser.add_argument("--issue", required=True, help="云效单号")
    args = parser.parse_args()
    try:
        os.umask(0o077)
        data = {} if args.action == "status" else json.load(sys.stdin)
        if not isinstance(data, dict):
            raise ValueError("输入须为 JSON 对象")
        path = database_path(args.root, args.issue)
        with closing(sqlite3.connect(path, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN IMMEDIATE")
            initialize(db, args.issue)
            result = action(db, args.action, data, args.issue)
            db.commit()
        print(dump(result))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"云效单据状态操作失败：{exc}\n")


if __name__ == "__main__":
    main()
