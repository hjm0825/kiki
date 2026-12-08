# 正式切换许可 · RULE-BOOT-01-CUTOVER

2026-11-18：仅完成签发准备，没有操作活动规则。探针的测试授权**不继承**。下面的用户操作将用 30 分钟正式许可替换独立 CLI 配置中那份准确识别的探针许可；匹配工程根的其他独立 CLI 会话也会受影响，请先结束其中无关的工作。当前日常客户端不作为执行端。

| 动作 | 精确范围 |
|---|---|
| 替换（不授予删除） | 根 AGENTS.md 使用 [v3 候选](AGENTS.v3.preview.txt)，不得改写候选内容 |
| 新建 | 根 .env.hutools-materials 只含已确认的本机资料库位置；不进 Git |
| 更新 | [已演练的七处导航差异](navigation.preview.diff)：根 README.md、docs/README.md、docs/内环/数据/README.md、project_issues/README.md、docs/外环/使用指南/一键启动与停止使用说明.md、runs/GIT_EVIDENCE_SCOPE.md、docs/内环/工程/运行与维护/工程迁移与当前开发状态.md |
| 最后退役 | 只删根 PROJECT_CONTRACT.md 和 PROJECT_CONTRACT.example.md。执行器校验删除须同时进入写、删清单，因此 write_paths 共 11 项，其中 delete_paths 仅 2 项。 |

不批准 shell、Git、源码、目录清理、其他工具或文件。策略约束的是**路径与调用**，不能自行保证补丁内容正确；切换以候选字节和导航预演结果外部比对，先核对 9 份有效文件，再退役两份旧文件。若不能用允许的工具精确实现，不用 shell 代偿，保留现场报告失败。

### 用户签发（不是执行切换）

在自己的终端审阅并执行这一整段。无需 sudo。它不会修改工程文件，约一秒完成；会核对本批恢复包、文件基线、候选及旧许可，保存探针许可原件，然后在私有配置中原子替换策略。**不要把这段作为工程脚本自动执行。**

```bash
python3 - <<'PY'
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib, json, os, tempfile

root = Path("/home/leador/planning_sim-A")
home = Path.home() / ".cache/hutools-sandbox-check.x8XgweSr"
save = Path.home() / ".local/state/planning_sim-RULE-BOOT-01-20261118.8R7WZysB/cutover-ullbeb36"
policy = home / "plugins/data/hutools-hutools/hutools-policy.json"
plugin = home / "plugins/cache/hutools/hutools/0.2.0-rc.6"
audit = root / "runs/audits/RULE-BOOT-01"
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def require(ok, message):
    if not ok:
        raise SystemExit(message)
require(all(p.resolve() == p for p in (root, save, policy, plugin, audit)), "路径发生重定向，停止")
identity = save / "identity.json"
require(digest(identity) == "4cb096612e95ea797b6749eea0f151afe130c0eaa9ea2b6174b750110ff88e5d", "恢复清单已变，停止")
info = json.loads(identity.read_text())
require(digest(save / "before.tar.gz") == info["archive_sha256"], "恢复包不符，停止")
require(digest(audit / "AGENTS.v3.preview.txt") == info["candidate_sha256"] and
        digest(audit / "navigation.preview.diff") == info["navigation_diff_sha256"], "候选差异已变，停止")
for name, expected in info["preimages"].items():
    target = root / name
    require(target.resolve() == target and target.is_file() and target.stat().st_nlink == 1 and
            digest(target) == expected, f"活动文件已变：{name}，停止")
binding = ".env.hutools-materials"
require(not os.path.lexists(root / binding), "本机位置文件已存在，停止")
old_hash = "e6ddd4dfede3d2787872554f90c2e74d7bb5603f90380f4ff75cc23cff606e86"
require(policy.stat().st_nlink == 1 and digest(policy) == old_hash, "当前不是本批已核对的探针许可，停止")
rules = digest(plugin / "skills/hutools/references/rules.md")
require(rules == "22ca8e0a69f02794f45f9c774d774dd17de2bd20625670ec90c7aedd7eef502e" and
        digest(plugin / "hooks/guard.py") == "d9d85b8e956775dd1eeb07745239b80463c37878c2043c9ee5a576bf952652e7", "插件已变，停止")
expiry = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
record = dict(schema_version=1, project_root=str(root), batch_id="RULE-BOOT-01-CUTOVER",
              decision_ref="用户亲自审阅签发 RULE-BOOT-01-CUTOVER 限定范围",
              mode="approved", rules_sha256=rules, expires_at=expiry,
              write_paths=sorted([*info["preimages"], binding]),
              delete_paths=["PROJECT_CONTRACT.md", "PROJECT_CONTRACT.example.md"], approved_calls=[])
os.umask(0o077)
with (save / "probe-policy.before.json").open("xb") as backup:
    backup.write(policy.read_bytes())
with tempfile.NamedTemporaryFile(dir=policy.parent, delete=False, mode="w", encoding="utf-8") as draft:
    json.dump(record, draft, ensure_ascii=False, indent=2)
    draft.flush()
    os.fsync(draft.fileno())
require(digest(policy) == old_hash, "签发期间旧许可已变，停止，不覆盖")
os.replace(draft.name, policy)
print("正式切换许可已建立；11 项写路径、仅 2 项可删除；UTC 到期：", expiry)
PY
```

成功后回复“正式切换许可已建立”。若出现不匹配、权限错误、已有备份等，保留现状，只回复第一条实际错误；不要手工删除或覆盖任何文件来让命令通过。许可到期不自动删除或续期。

### 实施与恢复边界

- 持久恢复点为上段 save 目录。before.tar.gz 与 identity.json（私有）保留原 10 文件实际字节和绑定原本不存在的事实；包含此前未跟踪或有差异的导航。压缩包 SHA256 为 f897329cac0b1ffebab7c8e292ab871141941671e5bb6bbf71d35fff1a86ad23；已逐成员对比源摘要。不是异机备份。
- 本机临时预演 /tmp/hutools-formal-rehearsal-tz60inc9：由上述归档成员恢复七个导航，git apply --check 和实际应用均通过；与候选根规则、单行绑定合成 9 份预期文件。没有将工程中删除的操作冒充为已验证。预演目录可失，按私有清单和候选重建。
- 用户签发后先复核批次/剩余时间、执行端不能写策略和保护组件、基线与当前补丁仍一致；正式操作只经已测宿主的原生补丁。先验证 9 个结果逐字节相符、绑定定位正常，再核对两个旧文件未变化并退役。中断时区分已改与未改，不自动回滚或延长权限。
- 需要恢复时先报告实际改动，检查冲突，从 before.tar.gz 独立提取指定成员，比对 identity.json 后按用户指示恢复；不得整树覆盖、reset 或删除其他改动。本次许可并不允许自动删除新建的本机位置文件。切换后另以不含旧契约的新会话核对规则，对活动引用及原证据作收尾检查。
