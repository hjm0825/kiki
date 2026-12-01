#!/usr/bin/env python3
"""检查实际 marketplace 安装目录、入口、分发边界和包内引用。"""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


PLUGIN = Path("plugins/hutools")
ENTRY = "skills/hutools/SKILL.md"
REQUIRED = {
    ".codex-plugin/plugin.json", "AGENTS.md", "LICENSE", "THIRD_PARTY_NOTICES.md",
    "licenses/mattpocock-MIT.txt", ENTRY, "skills/hutools/agents/openai.yaml",
    "skills/hutools/references/yunxiao.md", "tools/yunxiao_issue.py",
    "tools/issue_workspace.py", "tools/issue_batch.py", "tools/issue_state.py",
    "tools/issue_source.py", "tools/issue_files.py",
}
LINK = re.compile(r"\[[^\]\n]*\]\(([^)\n]+)\)")


def read_object(path):
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"{path.name} 的顶层须为对象")
    return doc


def validate(root):
    root = Path(root).resolve()
    plugin = root / PLUGIN
    registry = root / ".agents/plugins/marketplace.json"
    manifest = plugin / ".codex-plugin/plugin.json"
    errors = []
    try:
        for path in (registry, plugin, manifest):
            if path.resolve() != path:
                return [f"不支持符号链接：{path.relative_to(root)}"]
        market = read_object(registry)
        entries = market.get("plugins")
        if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
            return ["marketplace 必须包含一个 HuTools 插件"]
        entry = entries[0]
        if market.get("name") != "hutools" or entry.get("name") != "hutools":
            errors.append("marketplace 和插件标识须为 hutools")
        if entry.get("source") != {"source": "local", "path": "./plugins/hutools"}:
            errors.append("marketplace.source 必须指向 ./plugins/hutools")
        if entry.get("policy", {}) != {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}:
            errors.append("marketplace 安装策略与插件不匹配")
        meta = read_object(manifest)
        if (meta.get("name") != "hutools" or meta.get("license") != "MIT"
                or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[\w.-]+)?", str(meta.get("version", "")))):
            errors.append("plugin.json 的插件名称、版本或许可无效")
        if meta.get("onboardingSkill") != "./" + ENTRY or "hooks" in meta:
            errors.append("plugin.json 应仅从问题分析技能启动")
    except (OSError, ValueError) as exc:
        return errors + [f"marketplace.json 或 plugin.json 读取失败：{exc}"]

    actual = set()
    for path in plugin.rglob("*"):
        name = path.relative_to(plugin).as_posix()
        if path.is_symlink():
            errors.append(f"包内含符号链接：{name}")
        elif path.is_file() and "__pycache__" not in path.parts:
            actual.add(name)
    errors.extend(f"缺少运行资源：{name}" for name in sorted(REQUIRED - actual))
    errors.extend(f"不属于本版的资源：{name}" for name in sorted(actual - REQUIRED))
    for name in sorted(actual & REQUIRED):
        if not name.endswith(".md"):
            continue
        path = plugin / name
        for link in LINK.findall(path.read_text(encoding="utf-8")):
            url = urlsplit(link)
            if url.scheme in ("http", "https") or not url.path:
                continue
            target = (path.parent / unquote(url.path)).resolve()
            if not target.is_relative_to(plugin):
                errors.append(f"{name} 引用了包外资源：{link}")
            elif not target.is_file():
                errors.append(f"{name} 引用不存在：{link}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    errors = validate(parser.parse_args().root)
    print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
