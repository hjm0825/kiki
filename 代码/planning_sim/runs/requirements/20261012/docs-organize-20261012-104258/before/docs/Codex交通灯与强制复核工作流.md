# Codex全局纯状态交通灯

## 目标

本机使用用户级全局 Codex生命周期 Hooks驱动 Linux悬浮交通灯。它适用于
所有工程，只显示生命周期状态，不向模型注入提示或上下文。

| 灯色 | 含义 |
|---|---|
| 绿灯 | Codex正在思考或执行操作 |
| 黄灯 | 等待人工审批 |
| 红灯 | Codex停止，或者会话被中断 |

## 文件

- `~/.codex/hooks.json`：用户级全局 Hook注册。
- `~/.codex/hooks/workflow_light_hook.py`：纯状态通知脚本。
- `tools/lights/`：从 Lights Linux版派生的悬浮窗口。

原始第三方工程保留在 `/home/leador/Lights-main/`，本工程只修改
`/home/leador/planning_sim/tools/lights/` 中的独立副本。

## 状态流程

1. `UserPromptSubmit` 将状态设为工作中并通知 `/executing`。
2. `PreToolUse` 保持绿灯。
3. `PermissionRequest` 通知 `/permission`，显示黄灯。
4. `PostToolUse` 只保持绿灯，不产生任何标准输出。
5. `Stop`、`Interrupt`、`SessionEnd` 通知 `/idle`，显示红灯。

所有 Hook均以退出码 `0` 且无输出结束，不向模型提供 `systemMessage`、
`additionalContext`、阻断决定或工具结果替换。全局 Hook不包含任何工程专属
规则；各工程的特殊要求、测试方式和验收标准继续写在对应工程的 `AGENTS.md` 中。

## 启动

```bash
cd /home/leador/planning_sim/tools/lights
./run.sh
```

第一次启动会显示 Setup窗口。`Codex (all projects)` 显示 `Hooks configured` 即表示全局配置已写入。

也可以检查 HTTP服务：

```bash
curl -s http://127.0.0.1:9876/health
curl -s http://127.0.0.1:9876/status
```

## 信任 Hooks

全局 Hook定义获得信任后才会运行。重启 Codex会话后审核 Hook：

当前本机 Codex VS Code扩展 `26.5908.31748` 将 Hooks功能默认关闭。需先在
`~/.codex/config.toml` 中启用：

```toml
[features]
hooks = true
```

VS Code聊天面板不支持 `/hooks` 斜杠命令；该命令是 CLI界面的审核入口。
在 IDE中应重载窗口并新建会话，然后根据启动时的 Hook审核提示操作。

1. 检查来源为 `/home/leador/.codex/hooks.json`；
2. 阅读命令，确认只调用 `~/.codex/hooks/workflow_light_hook.py`；
3. 选择信任并启用；
4. Hook脚本或 `hooks.json` 后续发生变化时重新审核。

不使用 `--dangerously-bypass-hook-trust`。

## 手动检查灯色

```bash
curl -s http://127.0.0.1:9876/executing   # 绿灯
curl -s http://127.0.0.1:9876/permission  # 黄灯
curl -s http://127.0.0.1:9876/idle        # 红灯
curl -s http://127.0.0.1:9876/off         # 熄灭
```

## 停止和恢复

- 从悬浮灯右键菜单选择 Quit可停止 GUI。
- GUI停止只会让 HTTP通知静默失败，不影响 Codex工作。
- 重新执行 `tools/lights/run.sh` 即可恢复显示。
