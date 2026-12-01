"""从 marketplace 实际指向的插件目录检查分发范围和离开源码树后的行为。"""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("bundle_checker", ROOT / "scripts/check_bundle.py")
CHECKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKER)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "marketplace with spaces"
        self.market = self.root / ".agents/plugins/marketplace.json"
        self.market.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / ".agents/plugins/marketplace.json", self.market)
        self.plugin = self.root / "plugins/hutools"
        shutil.copytree(ROOT / "plugins/hutools", self.plugin,
                        ignore=shutil.ignore_patterns("__pycache__"), symlinks=True,
                        copy_function=shutil.copyfile)

    def test_marketplace_install_has_one_discoverable_skill(self):
        self.assertEqual([], CHECKER.validate(self.root))
        files = sorted(path.relative_to(self.plugin).as_posix()
                       for path in self.plugin.rglob("SKILL.md"))
        self.assertEqual(["skills/hutools/SKILL.md"], files)
        manifest = json.loads((self.plugin / ".codex-plugin/plugin.json").read_text())
        self.assertEqual("./skills/hutools/SKILL.md", manifest["onboardingSkill"])
        self.assertNotIn("hooks", manifest)

    def test_rejects_reintroduced_skill_or_executable(self):
        for relative in ["skills/grilling/SKILL.md", "tools/catalog.py", "hooks/guard.py"]:
            with self.subTest(relative=relative):
                path = self.plugin / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("legacy", encoding="utf-8")
                self.assertTrue(any(relative in error for error in CHECKER.validate(self.root)))
                path.unlink()

    def test_rejects_missing_required_file(self):
        (self.plugin / "LICENSE").unlink()
        self.assertTrue(any("LICENSE" in error for error in CHECKER.validate(self.root)))

    def test_rejects_outside_link_and_broken_skill_reference(self):
        outside = self.base / "unrelated"
        outside.write_text("private fixture")
        (self.plugin / "external").symlink_to(outside)
        self.assertTrue(any("符号链接" in error for error in CHECKER.validate(self.root)))
        (self.plugin / "external").unlink()
        path = self.plugin / "skills/hutools/SKILL.md"
        with path.open("a") as source:
            source.write("\n[missing](missing.md) [outside](../../../../unrelated)\n")
        errors = CHECKER.validate(self.root)
        self.assertTrue(any("missing.md" in error for error in errors))
        self.assertTrue(any("包外" in error for error in errors))

    def test_rejects_invalid_marketplace_and_corrupt_manifest(self):
        path = self.plugin / ".codex-plugin/plugin.json"
        path.write_text("{broken")
        self.assertTrue(any("plugin.json" in e for e in CHECKER.validate(self.root)))
        registry = json.loads(self.market.read_text())
        registry["plugins"][0]["source"]["path"] = "./../outside"
        self.market.write_text(json.dumps(registry))
        self.assertTrue(any("source" in e for e in CHECKER.validate(self.root)))

    def test_direct_clis_load_from_clean_installation(self):
        installed = self.base / "isolated plugin"
        self.plugin.rename(installed)
        shutil.rmtree(self.root)
        workdir = self.base / "unrelated"
        workdir.mkdir()
        env = {key: value for key, value in os.environ.items()
               if key not in {"PYTHONHOME", "PYTHONPATH"}}
        for path in sorted((installed / "tools").glob("*.py")):
            with self.subTest(tool=path.name):
                result = subprocess.run([sys.executable, "-B", str(path), "--help"],
                                        cwd=workdir, env=env, capture_output=True,
                                        text=True, timeout=10)
                self.assertEqual(0, result.returncode, result.stderr)


if __name__ == "__main__":
    unittest.main()
