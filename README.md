# T100 城区仿真 · sim-dev

## 三分钟快速安装与启动

换到 **Ubuntu 22.04 桌面版、x86-64（amd64）** 的电脑，可以从这个分支装起。仓库带有规划和控制源码、T100 模型和两个示例场景。首次安装会下载约 862 MiB 的腾讯 TAD Sim 1.0.0 安装包（含城区地图），并在本机编译 P1、P2、C1、C2。三分钟指看完并开始操作，下载和编译另计。请在图形桌面的终端中用普通用户执行以下步骤。

### 1. 新电脑准备 ROS 2 Humble 软件源

如果已经能用 APT 安装 `ros-humble-desktop`，直接到第 2 步。全新 Ubuntu 22.04 执行：

```bash
sudo apt update
sudo apt install -y ca-certificates curl software-properties-common
sudo add-apt-repository -y universe
ros_source_version=$(curl -fsSL https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | python3 -c 'import json, sys; print(json.load(sys.stdin)["tag_name"])')
curl -fL "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${ros_source_version}/ros2-apt-source_${ros_source_version}.jammy_all.deb" -o /tmp/ros2-apt-source.deb &&
  sudo dpkg -i /tmp/ros2-apt-source.deb
sudo apt update
sudo apt upgrade
```

这一步按 [ROS 2 Humble 官方 Ubuntu 安装说明](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debs.html) 配置软件源并更新系统。

### 2. 安装依赖、拉取分支、构建仿真

```bash
sudo apt update
sudo apt install -y git curl build-essential cmake pkg-config python3-venv python3-yaml \
  python3-colcon-common-extensions ros-humble-desktop ros-humble-nav2-core \
  ros-humble-nav2-planner ros-humble-pcl-ros ros-humble-cv-bridge \
  ros-humble-image-transport ros-humble-rosbag2 libeigen3-dev libflann-dev \
  libpcl-dev libopencv-dev libboost-all-dev libgoogle-glog-dev libjsoncpp-dev libqhull-dev \
  gconf2 gconf-service libnotify4 libxtst6 libnss3 libgtk-3-0 libgbm1 libasound2 \
  libxss1 libgl1-mesa-dri python3-gi gir1.2-wnck-3.0 xdg-user-dirs zenity

cd ~
git clone --single-branch --branch sim-dev https://github.com/hjm0825/kiki.git kiki-sim
cd ~/kiki-sim
./S/setup.sh
```

首次安装需要访问 Ubuntu、ROS、GitHub（含 Releases 和源码下载）及 Python 软件源。等 `setup.sh` 成功退出再启动。下载或构建中断时，回到 `~/kiki-sim` 重跑 `./S/setup.sh` 即可复用已下载的安装包和已完成的构建。

### 3. 启动并跑一次 A 到 B

首次安装完成后，以及以后每次启动，都运行：

```bash
cd ~/kiki-sim
./S/start.sh
```

1. 在 TAD Sim 窗口点 **打开场景 → 路口转弯**。这个示例已有主车起点和终点，可以直接试跑。
2. 点 **主车配置**，选择 **P1_Planning** 和 **C1_Control**，点 **应用到 T100**。如果改过场景，先保存。
3. 点右上角原有的 **播放**。中央地图上 T100 开始沿路线行驶，即已发出这次导航任务。结束后点 **历史回放**，选择刚才的录制即可回看。新录制在本机 `S/runs/tad-sim/runs/`，随录制保存本次使用的规划和控制版本。

想从桌面双击启动，可在仓库根目录运行一次 `./S/install-desktop.sh`，之后双击 **T100 仿真**。更多场景编辑、算法导入与双视图回放操作见 [仿真使用说明](S/README.md)。
