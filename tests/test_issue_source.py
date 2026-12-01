"""通过固定 URL 的本地 Git 镜像验收真实的浅克隆、分支固定和源码检索。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "plugins/hutools/tools/issue_source.py"
REMOTE = "https://github.com/hjm0825/kiki.git"
BRANCH = "desktop-source-20261130"


class IssueSourceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "资料"
        self.root.mkdir()
        self.remote = self.base / "fixture"
        self.remote.mkdir()
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=str(self.base / "gitconfig"),
                        GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
        self.git("init", "-q", "-b", BRANCH)
        self.git("config", "uploadpack.allowFilter", "true")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        self.git("config", "--global", f"url.{self.remote.as_uri()}.insteadOf", REMOTE)
        for name, body in [
                ("源代码/ROS1/停车.cpp", "enter\nmanual STOP[3]\nreturn true;\n"),
                ("源代码/ROS2/config.launch", "STOP[3]\n"),
                ("root.sh", "echo 'STOP[3]'\n"),
                ("record.bag", "STOP[3]" * 4096),
                ("huge.cpp", "x" * 25000 + "STOP[3]"),
                ("二进制.c", "binary\x00STOP[3]")]:
            target = self.remote / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body)
        (self.remote / "链接.cpp").symlink_to("源代码/ROS1/停车.cpp")
        self.first = self.commit("first")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.remote, env=self.env, text=True,
                              check=True, capture_output=True).stdout.strip()

    def commit(self, msg):
        self.git("add", ".")
        self.git("-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", msg)
        return self.git("rev-parse", "HEAD")

    def command(self, action, *args):
        return subprocess.run([sys.executable, str(CLI), action, "--root", str(self.root), *args],
                              env=self.env, cwd=self.base, text=True, capture_output=True, timeout=25)

    def call(self, action, *args):
        proc = self.command(action, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_full_branch_literal_search_and_context(self):
        head = self.call("sync")
        self.assertEqual((head["branch"], head["commit"]), (BRANCH, self.first))
        result = self.call("search", "--commit", self.first, "--query", "STOP[3]")
        paths = [row["path"] for row in result["matches"]]
        self.assertCountEqual(paths, ["源代码/ROS1/停车.cpp", "源代码/ROS2/config.launch", "huge.cpp", "root.sh"])
        self.assertEqual(result["commit"], self.first)
        self.assertLess(len(result["matches"][paths.index("huge.cpp")]["text"]), 2000)
        read = self.call("read", "--commit", self.first, "--path", "源代码/ROS1/停车.cpp", "--line", "2",
                         "--context", "1")
        self.assertEqual([(r["line"], r["text"]) for r in read["lines"]],
                         [(1, "enter"), (2, "manual STOP[3]"), (3, "return true;")])
        self.assertEqual(self.call("search", "--commit", self.first, "--query", "STOP[3]",
                                   "--path", "源代码/ROS2")["matches"][0]["line"], 1)
        limited = self.call("search", "--commit", self.first, "--query", "STOP[3]", "--limit", "1")
        self.assertEqual(len(limited["matches"]), 1)
        self.assertTrue(limited["truncated"])
        self.assertIn("二进制.c", result["coverage"]["unreadable_examples"])
        self.assertGreater(result["coverage"]["checkout_candidates"], 0)

    def test_matching_worktree_file_is_reused_but_different_bytes_never_replace_pin(self):
        self.call("sync")
        self.git("remote", "add", "origin", REMOTE)
        (self.remote / "源代码/ROS1/停车.cpp").write_text("not the pinned source")
        result = self.call("search", "--commit", self.first, "--worktree", str(self.remote),
                           "--query", "STOP[3]", "--path", "源代码")
        self.assertCountEqual([r["path"] for r in result["matches"]],
                              ["源代码/ROS1/停车.cpp", "源代码/ROS2/config.launch"])
        self.assertEqual(result["coverage"]["worktree_text_files"], 1)
        read = self.call("read", "--commit", self.first, "--worktree", str(self.remote),
                         "--path", "源代码/ROS1/停车.cpp", "--line", "2")
        self.assertEqual(read["source"], "git")
        self.assertIn("manual STOP[3]", [r["text"] for r in read["lines"]])

    def test_refresh_failure_and_old_pin(self):
        self.call("sync")
        (self.remote / "new.fresh").write_text("new branch event\n")
        self.second = self.commit("next")
        self.assertEqual(self.call("sync")["commit"], self.second)
        self.assertEqual(self.call("search", "--commit", self.first,
                                   "--query", "new branch event")["matches"], [])
        self.assertEqual(self.call("search", "--commit", self.second, "--query", "new branch event",
                                   "--path", "new.fresh")["matches"][0]["line"], 1)
        self.git("switch", "-qc", "other")
        self.git("branch", "-D", BRANCH)
        self.assertNotEqual(self.command("sync").returncode, 0)
        self.assertNotEqual(self.command("search", "--commit", "HEAD", "--query", "event").returncode, 0)

    def test_paths_sources_and_invalid_lines(self):
        self.call("sync")
        for path in ("../bad", "/etc/passwd", ".git/config", "链接.cpp", "record.bag", "二进制.c"):
            with self.subTest(path=path):
                self.assertNotEqual(self.command("read", "--commit", self.first, "--path", path,
                                                 "--line", "1").returncode, 0)
        self.assertNotEqual(self.command("search", "--commit", self.first, "--query", "x",
                                         "--limit", "99999").returncode, 0)
        self.assertNotEqual(self.command("read", "--commit", self.first, "--path", "root.sh",
                                         "--line", "10000").returncode, 0)

    def test_wrong_origin_cache_is_not_used(self):
        self.call("sync")
        subprocess.run(["git", "--git-dir", str(self.root / ".hutools-source"), "config",
                        "remote.origin.url", self.remote.as_uri()], env=self.env, check=True)
        self.assertNotEqual(self.command("sync").returncode, 0)
        self.assertNotEqual(self.command("search", "--commit", self.first,
                                         "--query", "STOP[3]").returncode, 0)
