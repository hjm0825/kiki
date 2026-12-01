"""从普通 CLI 检查首次配置、目录恢复和跨次运行的批量状态。"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parents[1] / "plugins/hutools/tools"


class WorkspaceAndBatchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.root = self.home / "本地数据"
        self.root.mkdir()
        self.env = dict(os.environ, XDG_CONFIG_HOME=str(self.home / "个人配置"))

    def cli(self, tool, *args, body=None, ok=True):
        result = subprocess.run(
            [sys.executable, "-B", str(TOOLS / (tool + ".py")), *map(str, args)],
            cwd=self.home, env=self.env, input=json.dumps(body) if body is not None else None,
            capture_output=True, text=True, timeout=10,
        )
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        return result.stderr

    def workspace(self, *args, **kw):
        return self.cli("issue_workspace", *args, **kw)

    def batch(self, action, *args, **kw):
        return self.cli("issue_batch", action, "--root", self.root, "--owner", "张三", *args, **kw)

    def test_first_use_moved_root_preserves_name_and_issue_materials(self):
        self.assertEqual(self.workspace("show")["status"], "unconfigured")
        self.workspace("configure", "--name", "张三", "--root", self.root)
        record = self.workspace("show")
        self.assertEqual((record["status"], record["name"], record["root"]),
                         ("ready", "张三", str(self.root)))
        for issue in ("SIM-2", "SIM-3"):
            self.cli("yunxiao_issue", "inspect", "--parent", self.root, "--issue", issue)
        (self.root / "SIM-2/现场.log").write_text("历史材料")
        moved = self.home / "归档"
        self.root.rename(moved)
        inaccessible = self.workspace("show")
        self.assertEqual(inaccessible["status"], "root_unavailable")
        self.assertEqual(inaccessible["root"], str(self.root))
        self.assertFalse(self.root.exists())
        record = self.workspace("configure", "--root", moved)
        self.assertEqual(record["name"], "张三")
        contents = self.cli("yunxiao_issue", "inspect", "--parent", moved, "--issue", "SIM-2")
        self.assertIn("现场.log", [entry["path"] for entry in contents["files"]])
        self.assertEqual(self.workspace("configure", "--name", "李四")["root"], str(moved))

    def test_profile_rejects_invalid_path_without_replacing_previous_values(self):
        self.workspace("configure", "--name", "张三", "--root", self.root)
        link = self.home / "链接"
        link.symlink_to(self.root, target_is_directory=True)
        self.workspace("configure", "--root", link, "--name", "李四", ok=False)
        self.assertEqual(self.workspace("show")["name"], "张三")
        self.workspace("configure", "--root", "/", ok=False)

    def test_explicit_confirmation_can_create_a_new_storage_root(self):
        requested = self.home / "新建" / "单据"
        self.workspace("configure", "--name", "张三", "--root", requested)
        self.assertTrue(requested.is_dir())
        requested.rmdir()
        self.workspace("configure", "--name", "李四", ok=False)
        self.assertFalse(requested.exists())
        self.assertEqual(self.workspace("show")["name"], "张三")

    def row(self, issue, day, owner="张三"):
        return {"issue": issue, "created": f"2026-06-{day:02}T09:08:07+08:00", "owner": owner}

    def test_batch_snapshot_blocked_transfer_pause_restore_and_new_arrival(self):
        pages = [[self.row("A", 1), self.row("X", 4, "李四")],
                 [self.row("B", 3), self.row("A", 1), self.row("C", 2)]]
        self.assertEqual(self.batch("summary")["status"], "none")
        begun = self.batch("start", body={"pages": pages, "complete": True})
        token = begun["batch"]
        key = ("--batch", token)
        self.assertEqual(self.batch("next")["issue"], "B")
        self.batch("finish", *key, "--issue", "A", "--outcome", "skipped", ok=False)
        self.batch("finish", *key, "--issue", "B", "--outcome", "blocked",
                   "--reason", "日志拒绝下载")
        self.batch("pause", *key, "--issue", "C", "--reason", "会话到期")
        self.assertEqual(self.batch("next")["status"], "paused")
        again = self.batch("start", body={"pages": [[self.row("NEW", 6)]], "complete": True})
        self.assertEqual(again["batch"], token)
        self.batch("resume", *key)
        self.assertEqual(self.batch("next")["issue"], "C")
        self.batch("finish", *key, "--issue", "C", "--outcome", "transferred")
        self.batch("finish", *key, "--issue", "A", "--outcome", "skipped")
        summary = self.batch("summary")
        self.assertEqual(summary["status"], "complete")
        self.assertEqual(summary["blocked"], [{"issue": "B", "reason": "日志拒绝下载"}])
        self.assertEqual(summary["counts"], {"blocked": 1, "transferred": 1, "skipped": 1})
        later = self.batch("start", body={"pages": [[self.row("A", 1)]], "complete": True})
        self.assertNotEqual(later["batch"], token)
        self.batch("finish", *key, "--issue", "A", "--outcome", "published", ok=False)

    def test_batch_requires_complete_pages_and_handles_zero_matching_issues(self):
        self.batch("start", body={"complete": False, "pages": [[self.row("A", 1)]]}, ok=False)
        self.assertEqual(self.batch("summary")["status"], "none")
        self.batch("start", body={"complete": True, "pages": [[self.row("../A", 1)]]}, ok=False)
        result = self.batch("start", body={"complete": True, "pages": [[self.row("X", 1, "李四")]]})
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["total"], 0)


if __name__ == "__main__":
    unittest.main()
