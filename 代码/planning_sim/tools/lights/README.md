# Lights for Linux

本目录基于 Lights Linux 移植版，增加了用户级全局 Codex Hooks。
界面为 Python 3 + GTK3 + cairo。

| 效果 | 含义 | 触发事件 |
|---|---|---|
| 🟢 绿灯呼吸 | Codex思考或操作 | `UserPromptSubmit`、`PreToolUse`、`PostToolUse` |
| 🟡 黄灯呼吸 | 等待人工审批 | `PermissionRequest` |
| 🔴 红灯呼吸（5 分钟后自动熄灭） | 停止或会话中断 | `Stop`、`Interrupt`、`SessionEnd` |
| 全灭 | 关闭 | 手动 Off 或 `/off` |

> `Notification` 事件有多个子类型，hook 的 `matcher` 匹配的是 `notification_type`：
> 只有 `permission_prompt`（"Claude needs your permission to use X"）才点黄灯。
> `idle_prompt`（"Claude is waiting for your input"，你离开一会儿后触发）**不点**——
> 那时并没有东西在等你确认，而后面也没有 hook 会来清掉它，黄灯会一直亮着。

协议与 macOS 原版一致：Claude Code 的 hook 用
`curl -s http://127.0.0.1:9876/<状态>` 通知本机 9876 端口上的小 HTTP 服务，
服务再把状态转到 UI 线程（红灯、黄灯的瞬态视觉过渡由弹簧动画平滑）。

> `PostToolUseFailure` / `StopFailure` 是 Claude Code 2.x 的事件——旧版客户端没有
> 它们时 hook 会 404，灯不受影响，只是缺失“异常”提醒。

## 依赖（Ubuntu 22.04 实测）

```bash
sudo apt install python3 python3-gi python3-cairo gir1.2-gtk-3.0
```

> 不需要 AppIndicator / 托盘：Linux 没有 macOS 的 menu-bar extra，所以菜单改由
> **在灯窗上点右键**打开（Size / Setup Hooks… / Off / Quit）。

## 运行

```bash
cd /home/leador/planning_sim/tools/lights
./run.sh              # 或 python3 -m lights
./run.sh --setup      # 启动时打开设置面板
./run.sh --size small # 启动时指定大小（默认记忆上次选择）
```

首次启动会自动弹出 Setup 面板。选择 `Codex (all projects)` 的 Install，
会把通用通知脚本安装到 `~/.codex/hooks/`，并合并全局
`~/.codex/hooks.json`。安装或脚本变化后，需要重新审核并信任 Hook。

## Codex纯状态通知

全局 Hook 位于 `~/.codex/hooks/workflow_light_hook.py`：

- 所有事件只向本机 Lights HTTP服务发送灯光状态；
- `PostToolUse` 只保持绿灯，不输出 `systemMessage`；
- 不向模型注入上下文，不扫描文件、不运行测试、不保存工作流状态；
- 不执行项目专属检查，具体要求由各工程的 `AGENTS.md` 提供；
- `Stop`、`Interrupt` 或 `SessionEnd` 时通知 `/idle`，界面转为红灯。

Lights未启动时，HTTP通知会静默失败，不影响 Codex继续工作。

## 连接 Claude Code

Setup 面板（右键灯窗 → **Setup Hooks…**）里点 **Install**：

- 向 `~/.claude/settings.json` 合并 7 个 hook（先做带时间戳的备份
  `settings.json.bak-lights-*`），幂等——重复安装不会叠加，也不会动你已有的
  hook、`env`（如 ANTHROPIC_AUTH_TOKEN）等其它配置；
- **Remove** 只摘除 Lights 自己的 hook；
- **重启 Claude Code**（新开 `claude` 会话）后生效。

也可以勾选 **开机自启**：会写入
`~/.config/autostart/lights.desktop`，登录后自动运行。

## 交互

- 拖住灯窗外壳 → 移动窗口（吸附在屏幕右上角只是初始位置）
- 左键点某个灯泡 → 手动锁定该灯常亮（带一下弹性脉冲），再点一次回到自动呼吸模式
- 右键 → 菜单：切换 **Size**（small / medium / large）、Setup、Off、Quit
- 窗口无边框、永远置顶、不抢焦点、不出现在任务栏

## 目录结构

```
linux/
├── run.sh                    # 启动器（检查依赖 → exec python3 -m lights）
└── lights/
    ├── main.py               # 入口：先起 HTTP 服务，再建悬浮窗
    ├── window.py             # 灯窗 UI：cairo 绘制 + 弹簧动画 + 拖拽/点击
    ├── server.py             # 127.0.0.1:9876 状态服务（/executing /permission
    │                         #   /idle /error /fatal /off /status /snapshot /health）
    ├── merge.py              # settings.json hook 幂等合并/摘除（带备份）
    ├── claude_integration.py # Claude Code 集成：安装/卸载/状态检测
    ├── setup.py              # Setup 面板 + 开机自启
    └── config.py             # ~/.config/lights/config.json（大小、setupSeen）
```

调试用 `curl http://127.0.0.1:9876/<状态>`（executing / permission / idle /
error / fatal / off）即可手动换灯；`/snapshot` 返回当前灯窗渲染 PNG 的路径。

## 故障排查

- **9876 端口被占 / “is Lights already running?”**：先 `pkill -f 'python3 -m lights'`
  或从右键菜单 Quit，再重新运行。
- **GTK 相关报错**：必须是 GTK3。代码里每个模块都在 import 前锁定了
  `gi.require_version("Gtk", "3.0")`；若系统同时装了 GTK4 绑定且报
  “Gtk 4.0 already loaded”，检查是否有旧版 Lights 进程在跑。
- **Wayland 下置顶/坐标问题**：本机 GNOME 用 X11（XWayland）验证；纯 Wayland
  会话下窗口位置由合成器管理，可能不吸附右上角，但灯与点击仍正常。
- **装了 hook 但灯不亮**：确认 `~/.claude/settings.json` 里的 hook 在、Lights
  在运行（`curl -s localhost:9876/status` 有响应）、并已**重启 Claude Code**。
