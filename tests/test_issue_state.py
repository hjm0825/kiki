"""通过插件 CLI 验证持久化、材料比较和每次确认的发送边界。"""
import concurrent.futures
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "plugins/hutools/tools/issue_state.py"
PROJECT = "1ee33a9ddb6eabc693a2fa29c4"


class IssueStateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.issue = "BUG-123"
        self.page = {
            "project": PROJECT, "issue": self.issue, "body": "停车两次",
            "fields": {"title": "路口停车"},
            "comments": [{"id": "c1", "author": "现场", "text": "14:32 故障"}],
            "attachments": [{"id": "a1", "name": "planner.log", "revision": "r1"}],
        }
        self.text = "问题根因\n触发原因未查明。\n解决方案\n请补充 14:32 的决策记录。"

    def command(self, action, data=None, root=None, issue=None):
        return subprocess.run(
            [sys.executable, str(CLI), action, "--root", str(root or self.root),
             "--issue", issue or self.issue],
            input=json.dumps(data or {}, ensure_ascii=False), text=True,
            capture_output=True, cwd=self.root, timeout=10)

    def call(self, action, data=None, **opts):
        result = self.command(action, data, **opts)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def draft(self, page=None):
        return self.call("draft", {"snapshot": page or self.page, "text": self.text,
                                   "evidence": ["planner.log#14:32"]})["draft_id"]

    def prepare_data(self, draft):
        return {"draft_id": draft, "text": self.text, "actor": "user42", "snapshot": self.page}

    def test_timeout_and_restart_reconcile_before_next_run(self):
        draft = self.draft()
        attempt = self.call("prepare", self.prepare_data(draft))
        self.assertEqual(attempt["action"], "send_once")
        # 独立进程模拟第二天；单据目录整体搬迁后发现同一未决提交。
        moved = self.root / "moved"
        moved.mkdir()
        (self.root / self.issue).rename(moved / self.issue)
        self.assertEqual(self.call("status", root=moved)["pending"]["attempt_id"], attempt["attempt_id"])
        self.assertEqual(self.call("check", {"snapshot": self.page, "mode": "single"}, root=moved)["action"],
                         "verify_pending")
        self.assertEqual(self.call("reconcile", {"snapshot": self.page, "attempt_id": attempt["attempt_id"]},
                                   root=moved)["action"], "verify_pending")
        self.page["comments"].append({"id": "posted", "author": "user42", "text": self.text})
        self.assertEqual(self.call("reconcile", {"snapshot": self.page, "attempt_id": attempt["attempt_id"]},
                                   root=moved)["action"], "published")
        # 本地成功回执也可能丢失，重复核实应返回同一结果。
        self.assertEqual(self.call("reconcile", {"snapshot": self.page, "attempt_id": attempt["attempt_id"]},
                                   root=moved)["comment_id"], "posted")
        self.assertEqual(self.call("check", {"snapshot": self.page, "mode": "batch"}, root=moved)["action"],
                         "unchanged")
        self.assertEqual(self.call("check", {"snapshot": self.page, "mode": "single"}, root=moved)["action"],
                         "analyze")

    def test_concurrent_double_confirm_only_one_may_send(self):
        args = self.prepare_data(self.draft())
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(lambda _: self.call("prepare", args)["action"], range(4)))
        self.assertEqual(outcomes.count("send_once"), 1)
        self.assertEqual(outcomes.count("verify_pending"), 3)
        self.assertNotEqual(self.command("draft", {"snapshot": self.page, "text": "新稿", "evidence": ["a"]}).returncode, 0)

    def test_edits_and_skip_never_advance_success_baseline(self):
        attempt = self.call("prepare", self.prepare_data(self.draft()))
        self.page["comments"].append({"id": "posted", "author": "user42", "text": self.text})
        self.call("reconcile", {"snapshot": self.page, "attempt_id": attempt["attempt_id"]})
        # 同一登录用户手工发的另一条评论不能当作工具评论忽略。
        variations = [copy.deepcopy(self.page) for _ in range(4)]
        variations[0]["comments"][0]["text"] = "更正为14:33"
        variations[1]["attachments"][0]["revision"] = "r2"
        variations[2]["body"] = "更正次数"
        variations[3]["comments"].append({"id": "manual", "author": "user42", "text": self.text})
        for page in variations:
            with self.subTest(page=page):
                self.assertEqual(self.call("check", {"snapshot": page, "mode": "batch"})["action"], "analyze")
                self.call("skip", {"draft_id": self.draft(page)})
                self.assertEqual(self.call("check", {"snapshot": page, "mode": "batch"})["action"], "analyze")

    def test_preflight_edits_require_updated_draft_and_fresh_confirmation(self):
        first = self.draft()
        data = self.prepare_data(first)
        self.page["attachments"].append({"id": "a2", "name": "补证.bag", "sha256": "c" * 64})
        self.assertEqual(self.call("prepare", data)["action"], "review_changes")
        second = self.draft()
        self.assertNotEqual(first, second)
        self.assertNotEqual(self.command("prepare", self.prepare_data(first)).returncode, 0)
        data = self.prepare_data(second)
        data["text"] = "错稿"
        self.assertNotEqual(self.command("prepare", data).returncode, 0)
        data["text"] = self.text
        self.page["comments"].append({"id": "thank", "text": "谢谢", "author": "现场"})
        data["unchanged_reason"] = "新增致谢，与分析结论、补证范围无关"
        self.assertEqual(self.call("prepare", data)["action"], "send_once")

    def test_old_comment_wrong_author_and_ambiguous_outcome_do_not_prove_publication(self):
        self.page["comments"].append({"id": "old", "author": "user42", "text": self.text})
        attempt = self.call("prepare", self.prepare_data(self.draft()))
        verify = {"attempt_id": attempt["attempt_id"], "snapshot": self.page}
        self.page["comments"].append({"id": "other", "author": "外部", "text": self.text})
        self.assertEqual(self.call("reconcile", verify)["action"], "verify_pending")
        for name in ["one", "two"]:
            self.page["comments"].append({"id": name, "author": "user42", "text": self.text})
        self.assertEqual(self.call("reconcile", verify)["action"], "verify_pending")
        self.assertNotEqual(self.command("reconcile", dict(verify, comment_id="old")).returncode, 0)
        self.assertEqual(self.call("reconcile", dict(verify, comment_id="two"))["action"], "published")

    def test_yunxiao_empty_paragraph_filler_in_published_comment(self):
        self.text = "问题根因\n已核实的记录\n\n解决方案\n请补日志。"
        attempt = self.call("prepare", self.prepare_data(self.draft()))["attempt_id"]
        posted = {"id": "posted", "author": "user42", "text": self.text.replace("\n\n", "\n\ufeff\n")}
        self.page["comments"].append(posted)
        result = self.call("reconcile", {"attempt_id": attempt, "snapshot": self.page})
        self.assertEqual(result["action"], "published")

    def test_rejection_requires_explicit_receipt_then_fresh_draft(self):
        data = self.prepare_data(self.draft())
        attempt = self.call("prepare", data)
        self.assertNotEqual(self.command("reject", {"attempt_id": attempt["attempt_id"]}).returncode, 0)
        self.call("reject", {"attempt_id": attempt["attempt_id"], "receipt": "403: 项目拒绝发表评论"})
        self.assertNotEqual(self.command("prepare", data).returncode, 0)
        self.assertEqual(self.call("check", {"snapshot": self.page, "mode": "batch"})["action"], "analyze")

    def test_boundaries_and_incomplete_materials(self):
        for altered in [dict(self.page, issue="别单"), dict(self.page, project="别的项目"),
                        dict(self.page, attachments=[{"id": "a1", "name": "同名"}]),
                        dict(self.page, comments=[self.page["comments"][0]] * 2)]:
            self.assertNotEqual(self.command("check", {"snapshot": altered, "mode": "single"}).returncode, 0)
        self.assertNotEqual(self.command("status", issue="../逃逸").returncode, 0)
        missing = self.root / "missing"
        self.assertNotEqual(self.command("status", root=missing).returncode, 0)
        self.assertFalse(missing.exists())
        remote = self.root / "remote"
        remote.mkdir()
        os.symlink(remote, self.root / "linked")
        self.assertNotEqual(self.command("status", issue="linked").returncode, 0)
        self.assertEqual(list(remote.iterdir()), [])
        link = self.root / "alias"
        link.symlink_to(remote, target_is_directory=True)
        self.assertNotEqual(self.command("status", root=link).returncode, 0)

    def test_unused_unversioned_attachment_allows_analysis_but_never_proves_unchanged(self):
        self.page["attachments"].append({
            "id": "unrelated", "name": "另一车辆的地图.bag",
            "unused_reason": "附件所属车辆与本单不同，分析仅使用本单已有的日志",
        })
        self.assertEqual(self.call("check", {"mode": "single", "snapshot": self.page})["action"], "analyze")
        draft = self.draft()
        attempt = self.call("prepare", self.prepare_data(draft))
        self.assertEqual(attempt["action"], "send_once")
        self.page["comments"].append({"id": "sent", "text": self.text, "author": "user42"})
        self.call("reconcile", {"attempt_id": attempt["attempt_id"], "snapshot": self.page})
        self.assertEqual(self.call("check", {"mode": "batch", "snapshot": self.page})["action"], "analyze")
        self.page["attachments"][-1]["unused_reason"] = ""
        self.assertNotEqual(self.command("draft", {"snapshot": self.page, "text": self.text,
                                                   "evidence": ["planner.log"]}).returncode, 0)

    def test_partial_readback_verifies_comment_when_attachment_fails(self):
        attempt = self.call("prepare", self.prepare_data(self.draft()))
        # 已从正确单号回读全部评论，即使此刻附件无权限也能确定发布结果。
        page = {"project": PROJECT, "issue": self.issue, "comments": [
            {"id": "prior", "text": "现场说明", "author": "现场"},
            {"id": "sent", "text": self.text, "author": "user42"}]}
        out = self.call("reconcile", {"snapshot": page, "attempt_id": attempt["attempt_id"]})
        self.assertEqual(out["comment_id"], "sent")

    def test_draft_directory_and_attachment_hash_survive_change_of_order(self):
        self.page["attachments"][0].pop("revision")
        self.page["attachments"][0]["sha256"] = "a" * 64
        self.page["comments"].append({"id": "c2", "author": "现场", "text": "补充说明"})
        self.page["attachments"].append({"id": "a2", "name": "planner.log", "revision": "r2"})
        attempt = self.call("prepare", self.prepare_data(self.draft()))
        self.assertTrue((self.root / self.issue / "issue.sqlite3").is_file())
        self.page["comments"].append({"id": "sent", "text": self.text, "author": "user42"})
        self.call("reconcile", {"snapshot": self.page, "attempt_id": attempt["attempt_id"]})
        self.page["comments"].reverse()
        self.page["attachments"].reverse()
        self.assertEqual(self.call("check", {"mode": "batch", "snapshot": self.page})["action"], "unchanged")
        self.page["attachments"][-1]["sha256"] = "b" * 64
        self.assertEqual(self.call("check", {"mode": "batch", "snapshot": self.page})["action"], "analyze")
