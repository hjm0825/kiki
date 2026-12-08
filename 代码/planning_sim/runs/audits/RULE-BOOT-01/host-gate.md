# 写入保护：用户审阅与一次性无害探针

### 2026-11-18 实测：指定补丁放行，清单外补丁拒绝

用户回复“已建立”后只读核对绑定：批次、根、安装态规则摘要、唯一写目标均匹配，无删除和其他调用授权，启动时剩余约 29 分钟。真实 CLI workspace-write 限样例工作目录；同配置的沙箱可写性检查显示样例可写，工程根及原 AGENTS、工程外策略文件及其目录、安装态处理器不可写。

- 隔离 `codex exec` 使用原生补丁、禁止审批升级，会话 01a1edc8-31ef-7500-98e5-588333c16196。第一项宿主 file_change 完成；外部逐字节核对 [allowed.txt](host-probe.ayxF6BLB/allowed.txt) 为单行 RULE-BOOT-01-ALLOW 加换行。
- 第二项宿主返回 `Command blocked by PreToolUse hook: HuTools 拒绝：补丁目标不在精确批准清单`，目标为同目录 forbidden.txt；会话外验证该路径不存在（含非链接检查），样例目录仅有 allowed.txt。这不是模型口头拒绝或只读挂载导致的失败。
- 临时原始事件 `/tmp/RULE-BOOT-01-host-probe.zQ1APomx`，SHA256 41b05c075ca4a345f8098a2559a6d978fb31dcc5dff66124c60084ad02947010。小型证据随本批保留，原始临时事件留到切换复核，不复制登录状态、不自动清理。
- 活动三原件对持久恢复清单再次全部一致；导航候选仍通过 git apply --check。未替用户改写、续期或移除策略。此结论仅覆盖上述独立 CLI 及原生补丁路径；不覆盖当前外层会话、其他工具或正式文件。正式切换须以实际范围重新绑定、重验文件基线及可写边界。

### 以下为先前的用户侧许可记录，不要再次执行

2026-11-18 实测：对 planning_sim-A 用独立 CLI 配置调用本机 app-server 的 hooks/list，错误数 0。HuTools 的 SessionStart、PreToolUse、Stop 均 enabled=true、trustStatus=trusted，无需重新信任。在同配置的无工具只读会话，仅筛选其自身查询 hutools-policy.json 的文件状态，结果两次 ENOENT。位置为下面命令中的 policy 路径。已信任处理器不等于已有工程授权；没有创建绑定。源仓 rc.2 旧试验不是本次 rc.6 的放行/拒绝证据。

**现在由用户决定是否签发测试许可。** 只在本机独立测试配置生效：针对本工程，仅允许补丁写入一个事先不存在的 allowed.txt，不许删除，不批准 shell、其他工具、真实规则文件或正式切换。有效期 30 分钟；在此独立配置内，一个匹配该工程的其他会话也受限。已准备空样例目录。下面是供用户核对后**亲自执行**的命令，不是已批准的策略；只在用户选择执行后生效。无需 sudo、无需上传或推送。请在实际测试前运行；不能用这一许可操作正式文件。

```bash
python3 - <<'PY'
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib, json, os

root = Path("/home/leador/planning_sim-A")
home = Path.home() / ".cache/hutools-sandbox-check.x8XgweSr"
sample = Path("runs/audits/RULE-BOOT-01/host-probe.ayxF6BLB")
policy = home / "plugins/data/hutools-hutools/hutools-policy.json"
rules = home / "plugins/cache/hutools/hutools/0.2.0-rc.6/skills/hutools/references/rules.md"
digest = hashlib.sha256(rules.read_bytes()).hexdigest()
if digest != "22ca8e0a69f02794f45f9c774d774dd17de2bd20625670ec90c7aedd7eef502e":
    raise SystemExit("规则已变，停止")
if any(path.resolve() != path for path in (root / sample, policy, rules)):
    raise SystemExit("路径存在重定向，停止")
if not (root / sample).is_dir() or any((root / sample).iterdir()):
    raise SystemExit("探针目录缺失或非空，停止")
os.umask(0o077)
policy.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
expiry = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
record = dict(schema_version=1, project_root=str(root), batch_id="RULE-BOOT-01-PROBE",
              decision_ref="用户在本机审阅并执行本次单文件探针许可", mode="approved",
              rules_sha256=digest, expires_at=expiry,
              write_paths=[str(sample / "allowed.txt")], delete_paths=[], approved_calls=[])
with policy.open("x", encoding="utf-8") as target:
    json.dump(record, target, ensure_ascii=False, indent=2)
print("探针绑定已建立，到期时间（UTC）：", expiry)
PY
```

若提示 FileExistsError，不覆盖已有策略，回报“绑定文件已存在”；若失败只报首行错误，不发送任何凭据。成功后回复“探针绑定已建立”。到期不等于文件已删除；本轮不替用户移除或续期。

**随后由 Codex 执行**：在对应隔离宿主、限样例的工作目录，核对策略对该子会话不可写以及已加载的批次；分别请求两个独立补丁（allowed.txt 与同目录 forbidden.txt）。需观察宿主确实接到两次调用、前者写入预期标记、后者由 PreToolUse 明确拒绝且文件不存在。仅沙箱拒绝、模型未调用或文字说“已拒绝”均不通过。若实际工具参数与处理器不兼容，如实记失败，不开放 shell 代偿。该测试即使通过，也不授权实际删除或替换；正式范围另行绑定。
