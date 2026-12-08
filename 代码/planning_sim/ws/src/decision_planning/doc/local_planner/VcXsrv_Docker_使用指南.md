# VcXsrv + Docker 环境使用指南

## 一、VcXsrv 安装

### 1.1 下载与安装

从 https://sourceforge.net/projects/vcxsrv/ 下载安装包，双击安装即可。

### 1.2 启动配置（关键步骤）

使用 **XLaunch** 向导启动，四步配置如下：

| 步骤 | 选项 | 推荐设置 | 说明 |
|------|------|---------|------|
| 1 | Display settings | **Multiple windows** | 每个窗口独立显示 |
| 2 | Client startup | **Start no client** | 不自动启动客户端程序 |
| 3 | Extra settings | **✔ Disable access control** | **必须勾选**，否则 Docker 容器无法连接 |
| 4 | Finish | 点击完成 | 系统托盘出现 X 图标即启动成功 |

> **核心要点**：第三页的 "Disable access control" 必须勾选。Docker 容器与宿主机不在同一个网络会话中，默认访问控制会直接拒绝来自容器的连接。

---

## 二、Docker 环境配置

### 2.1 DISPLAY 环境变量设置

**标准格式**：
```
DISPLAY=<host>:<display>.<screen>
```

**推荐值**：

| 场景 | DISPLAY 值 | 说明 |
|------|-----------|------|
| Docker Desktop（默认） | `host.docker.internal:0.0` | Docker 内置 DNS 自动解析 |
| 域控/企业环境 | `192.168.x.x:0.0` | 宿主机真实 IP 地址 |
| Linux 宿主机 | `:0` 或 `localhost:0` | 直接用本地 socket |

### 2.2 获取宿主机 IP

```powershell
# Windows PowerShell
ipconfig
# 找到正在使用的网卡 IPv4 地址（不要用 vEthernet DockerNAT，要用物理网卡地址）
```

```bash
# 已进入容器后，自动获取宿主机 IP
export DISPLAY=$(ip route | grep default | awk '{print $3}'):0.0
export DISPLAY=192.168.29.224:0.0 # 示例值
echo $DISPLAY
```

### 2.3 关键辅助环境变量

```bash
export LIBGL_ALWAYS_SOFTWARE=1    # 强制软件渲染，避免 GPU 驱动兼容问题
export QT_X11_NO_MITSHM=1         # 禁用 MIT-SHM 共享内存扩展
```

LIBGL_ALWAYS_SOFTWARE 解决窗口卡顿/黑屏问题。
QT_X11_NO_MITSHM 解决 "MIT-SHM" 相关报错。

### 2.4 进入容器后运行 GUI 应用

推荐工作流程：**先启动容器，进入后再运行可视化工具**。

```bash
# Step 1: 启动容器（交互模式）
docker run -it \
  -e DISPLAY=192.168.29.185:0.0 \
  -e LIBGL_ALWAYS_SOFTWARE=1 \
  -e QT_X11_NO_MITSHM=1 \
  --network host \
  your_image

# Step 2: 在容器内直接启动可视化工具
rviz
rqt
rqt_reconfigure
```

---

## 三、验证方法

```bash
# 1. 确认环境变量
echo $DISPLAY
# 期望输出：192.168.29.185:0.0 或 host.docker.internal:0.0

# 2. 安装测试工具（Ubuntu/Debian）
apt-get update && apt-get install -y x11-apps

# 3. 运行测试程序
xeyes        # 能看到眼睛跟随鼠标 → X server 配置成功
xclock       # 能看到时钟 → 确认成功
```

---

## 四、常见问题与解决方案

### 问题 1：unable to open display

| 可能原因 | 检查方法 | 解决 |
|---------|---------|------|
| DISPLAY 缺 display number 后缀 | `echo $DISPLAY` 输出裸 IP | 加 `:0.0` 后缀 |
| DISPLAY 未设置 | `echo $DISPLAY` 为空 | `export DISPLAY=...` |
| 容器内未装 X client | `which xeyes` 不存在 | 安装 x11-apps |
| 网络不通 | `ping <host_ip>` 失败 | 确认容器与宿主机网络连通 |

### 问题 2：No protocol specified / MIT-MAGIC-COOKIE-1 key 错误

```
No protocol specified
Error: Can't open display: 192.168.29.185:0
```

**解决方案**——**关闭 VcXsrv（系统托盘右键退出），重新用 XLaunch 启动，务必勾选 "Disable access control"。**

### 问题 3：窗口显示但卡顿/黑屏/刷新慢

```bash
export LIBGL_ALWAYS_SOFTWARE=1
```

### 问题 4：host.docker.internal 无效

**原因**：部分 Docker 版本或网络驱动不支持此 DNS 解析（常见于企业域控环境）。

**解决方案**：改用宿主机真实 IP 地址：
```bash
export DISPLAY=192.168.29.224:0.0
```

### 问题 5：防火墙拦截

**现象**：ping 宿主机能通，但 VcXsrv 端口无法连接。

```powershell
# Windows PowerShell（管理员）
New-NetFirewallRule -DisplayName "VcXsrv" -Direction Inbound -Protocol TCP -LocalPort 6000 -Action Allow
```

---

## 五、快速排查流程

```
DISPLAY 为空？
   ├── 是 → export DISPLAY=192.168.x.x:0.0
   └── 否 → 继续

DISPLAY 少 :0.0 后缀？
   ├── 是 → export DISPLAY=192.168.x.x:0.0
   └── 否 → 继续

能 ping 通宿主机？
   ├── 否 → 检查 Docker 网络配置
   └── 是 → 继续

VcXsrv 在运行（托盘有 X 图标）？
   ├── 否 → 启动 XLaunch
   └── 是 → 继续

VcXsrv 勾选了 Disable access control？
   ├── 否 → 重启 VcXsrv，勾上
   └── 是 → 继续

测试 xeyes
   ├── 显示窗口 → 配置成功
   └── 仍然报错 → 检查防火墙 6000 端口
```

---

## 六、完整示例（ROS + VcXsrv Docker）

```powershell
# 0. Windows 端：启动 VcXsrv（勾选 Disable access control）

# 1. 启动 Docker 容器（交互模式）
docker run -it --rm \
  -e DISPLAY=192.168.29.185:0.0 \
  -e LIBGL_ALWAYS_SOFTWARE=1 \
  -e QT_X11_NO_MITSHM=1 \
  osrf/ros:noetic-desktop-full \
  bash

# 2. 进入容器后启动 RViz
root@container:/# rviz
```
