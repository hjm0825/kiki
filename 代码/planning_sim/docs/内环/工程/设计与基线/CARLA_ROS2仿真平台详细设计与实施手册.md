# CARLA + ROS2 仿真平台详细设计与实施手册

版本：V1.0｜日期：2026-09-15｜适用阶段：单车阿克曼物理闭环首期

> 2026-10-10状态与扩展索引：本手册保留首期设计时的事实与范围；其中“未安装/未实现/待实测”是2026-09-15状态，不代表当前工程。S0–S8与ET1已验收，当前能力见[S0–S8复盘](../../阶段/S/基础仿真建设复盘.md)及[ET1验收记录](../../阶段/E/ET1/动态地图原子切换实施与验收记录.md)。新增道路、绕障、障碍编辑与诊断范围以[ET1～ET7阶段需求基线](../../阶段/E/Extra-Task-1至7阶段需求基线与决定记录.md)为准，新阶段尚未实施验收。

## 0. 文档用途与当前状态

本手册把已经确认的需求拆成可开发、可逐项联调、可估算工作量的实施步骤。目标是在独立 Ubuntu 主机上加载用户的实际业务 JSON 路网，通过 RViz2 设置车辆和障碍、下发任务，由现有全局规划、决策、局部规划和用户轨迹跟踪器驱动 CARLA 车辆，完成到点停车和静态障碍停车。

本轮交付是设计文档；没有在 Ubuntu 目标主机安装软件、编译工程或实现适配包，也没有验证用户的实际 JSON。下文严格区分：

| 标记 | 含义 |
| --- | --- |
| 已有 | 在当前源码中查到的包、消息、服务或行为，仍需运行验证 |
| 待开发 | 本手册定义的新包、接口、工具或配置；不是当前已经可执行的功能 |
| 待实测 | 需要在目标主机、实际路网和所选车辆上确认的数据 |
| 工程初值 | 用于首次调试的建议值，验收前冻结，不能事后为通过测试而放宽 |

**阅读与执行顺序：** 先看第 1～3 节理解范围和架构；按第 4 节阶段表执行第 5～15 节；开发时对照第 8～12 节接口契约；用第 16 节验收；按第 17 节估算排期。

本手册继承[原需求与搭建方案](CARLA_ROS2仿真平台需求.md)的软件和硬件基线。本次确认的地图与交互方案替代原文中“沿 CARLA 内置道路生成工程路网”“RViz2 仅供调试”的安排；发生冲突时，以本手册为准。

### 0.1 不能提前宣称完成的四件事

1. 用户实际 JSON 尚未提供到本工作区，格式、坐标单位、覆盖范围、阿克曼可行性尚未检查。
2. 平坦地面有明确的生成候选方案，但需要先做车辆落地、跨区域行驶和碰撞验证。
3. 用户负责轨迹跟踪器；其现有代码及输出消息尚未在本工作区确认。
4. 当前主机是文档和源码工作区；实际部署目标是此前确认的 Ubuntu 工作站。

以上不会阻止设计工作，但分别是地图导入、场地验收、控制闭环和部署验证的前置条件。

## 1. 已确认需求与操作效果

### 1.1 首期范围

| 项目 | 本轮确认的设计 |
| --- | --- |
| 验收路网 | 用户已有的实际业务 `.json`；由导入模块读取并校验，不以仓库测试地图替代最终验收 |
| 场景地面 | CARLA 内可行驶的平坦物理地面，覆盖路网和车辆运动余量 |
| JSON 与地面关系 | JSON 提供工程路网；在 CARLA 地面上显示路网，不按业务拓扑生成道路、路口或路沿 |
| 场地通行规则 | 有效测试区域内地面整体可通行；路网指导任务路线，明确摆放的实体作为障碍；不从路宽或 Polygon 自动推导路外障碍 |
| 操作界面 | RViz2 加自定义面板：加载路网、设置起点与朝向、设置目标、增删移动障碍、开始、取消、重置、保存和恢复场景 |
| 三维观察 | CARLA 显示车辆、实体障碍、路网、全局路径、局部轨迹、实际轨迹和目标位置 |
| 起终点范围 | 路网节点或边上有效位置；提示吸附后的实际位置，离网过远拒绝，不增加自由空间接入规划 |
| 修改时机 | 开始前编辑；运行中先取消并确认车辆停稳，再编辑；移动起点按场景重置处理 |
| 状态范围 | CARLA 实际状态送入算法与界面；跟踪器控制送入 CARLA；首期不增加人工故障注入面板 |
| 验证车辆 | 单辆通用四轮阿克曼车辆，前进，平地，初始限速 1 m/s，最高 2 m/s |
| 必须跑通 | 含转弯的 A→B 到点停车；前方静态实体障碍停车；两个场景各重复 3 次 |
| 控制责任 | 用户提供轻量轨迹跟踪器，消费 `/trajectory_infos`；平台负责状态、场景、控制执行和联调 |
| 排期口径 | 单人顺序实施；轨迹跟踪器开发单独列项，接入联调计入平台工作 |

首期不包含倒车、原地转向、动态交通、绕障、多车、噪声感知、实车动力学标定、暂停单步加速一致性、一体化 CARLA 场景编辑器、业务 JSON 自动生成真实三维道路。

### 1.2 用户最终操作流程

1. 启动 CARLA 和仿真平台，打开配置好的 RViz2。
2. 面板选择实际 JSON 文件。等待校验结果、地面准备、地图服务加载；两边显示同一份路网。
3. 在 RViz2 点选起点并拖出朝向。界面显示有效位置；应用后 CARLA 车辆真实出现在对应位置，TF 随之更新。
4. 选择路网上目标。首期目标有效朝向按路网的可行行驶方向确定，并在界面画箭头；不承诺在普通路网任意指定停车朝向。
5. 空场景直接保存；障碍场景通过面板选用已验证的碰撞实体，在 RViz2 调整位置与朝向，应用后在 CARLA 中确认。
6. 点击“开始”。平台检查所有输入就绪，再调用现有任务 Action。
7. 同时观察规划轨迹与真实行驶轨迹、目标速度与实际速度、任务阶段、停车原因。
8. 到点后查看任务结果和独立真值验收结果；有障碍时应停车等待，不能显示“到达终点”。
9. 点击取消，停稳后才能修改；点击重置恢复已保存场景，开始下一次试验。
10. 每次运行自动保存场景、参数、消息和指标，能查到失败发生在哪个环节。

## 2. 软件基线、目录与开发边界

### 2.1 目标主机基线

| 项目 | 基线 |
| --- | --- |
| 主机 | Lenovo ThinkStation P5，Xeon w5-2455X，128 GiB RAM |
| GPU | 用户已确认 RTX A4000；显存和驱动以 `nvidia-smi` 实测记录 |
| 操作系统 | Ubuntu 22.04.4 LTS，64 位 |
| ROS2 | Humble，安装 Desktop 以包含 RViz2 |
| CARLA | 0.9.16，Linux UE4 预编译包，Python API 同版本 |
| Python | 系统 Python 3.10；适配包使用带系统包访问能力的 venv |
| 开发语言 | 原工程和 RViz2 面板 C++17；CARLA 适配与场景工具 Python |
| 图形设置 | Low，1280×720，有渲染窗口 |
| 仿真连接 | 同机 Python API 连接 `127.0.0.1:2000`；适配节点与算法通过 ROS2 通信 |
| 磁盘预算 | 初始空闲空间至少按 100 GB 规划；大路网、发布包解压和录包实测后重估 |

采用 Python API 直接适配已有自定义消息。首期不引入官方 ROS Bridge 或 CARLA 原生 ROS2 传感器通道；不需要编译 CARLA 或 Unreal Engine。ROS2 和 CARLA 的安装入口见第 19 节。

### 2.2 目标目录

```text
~/planning_sim/
  vendor/carla-0.9.16/             CARLA 发布包
  source_snapshot/                原工程快照，只读保存
  ws/src/                        原工程构建副本及新包
    messages/                    按需准备 ROS2 模板
    global_path_planner/          保留原目录层级
    local_path_planner/
    move_base/ decider/ route_map_server/ geo_lib/
    carla_sim_interfaces/        待开发：统一消息/服务定义
    carla_sim_adapter/           待开发：适配节点、launch、工具
    carla_sim_rviz/              待开发：RViz2 插件及配置
    <用户跟踪器包>/
  venv/
  maps/<map_hash>/
    original.json                用户文件原样归档
    effective.json               实际加载版本；不修改原文件
    import_report.json           校验、单位、范围、兼容性说明
    transform.yaml               map 与 CARLA 之间的固定变换
    ground.xodr                  覆盖路网的平坦地面定义
  scenes/                        场景配置
  patches/                       构建与必要兼容补丁
  log/startup-<timestamp>/        客户日常运行会话日志；含S8的tasks/<task_id>/
  runs/<stage>/                   研发、调试和阶段验收证据
```

### 2.3 新增包与原代码的边界

原方案提出集中 `carla_sim_adapter`。考虑本轮新增 C++ RViz2 面板和消息生成，实施时将同一仿真子系统拆为三个构建包，职责仍集中，不把转换逻辑散落到算法包。

| 包 | 构建方式 | 文件/模块与交付内容 |
| --- | --- | --- |
| `carla_sim_interfaces` | ament_cmake、rosidl | 第 10 节中的消息和服务；独立于 CARLA Python 依赖 |
| `carla_sim_adapter` | ament_python | `runtime.py`、`coordinates.py`、`map_import.py`、`ground_builder.py`、`state_adapter.py`、`obstacle_adapter.py`、`task_gateway.py`、`control_executor.py`、`visualization.py`、`recorder.py`；launch/config/工具 |
| `carla_sim_rviz` | ament_cmake、Qt5、pluginlib | `SimPanel`、插件描述 XML、安装规则、`simulation.rviz`；异步服务调用与交互标记 |

默认保留算法代码。允许在独立构建副本修复缺失依赖、参数入口和经证据确认的兼容问题，每项保存补丁与原因。不能用内部假定位、预制规划结果、强制运动或屏蔽异常来替代闭环。

## 3. 模块、数据流与进程责任

### 3.1 总体链路

```mermaid
flowchart TD
    UI[RViz2 面板和交互工具] -->|场景编辑与任务操作| GW[场景管理与任务入口]
    JSON[实际业务 JSON] --> IMP[导入和校验]
    IMP --> MAP[route_map_server]
    IMP --> GROUND[平坦地面准备与坐标映射]
    GROUND --> RT[唯一 CARLA 运行节点]
    GW --> RT
    GW -->|MoveBase Action| MB[move_base 内嵌 decider]
    MAP --> GP[route_planner]
    GP -->|真实全局路径| MB
    MB -->|PlanningInput 和 DeciderOutput| LP[local_path_planner]
    LP -->|PlanningResult| MB
    LP -->|TrajectoryInfos| TC[用户轨迹跟踪器]
    TC -->|ControlFeedback| LP
    TC -->|归一化控制| CE[控制执行与超时检查]
    CE --> RT
    RT -->|VehicleControl 与 tick| C[CARLA 物理世界]
    C -->|同帧车辆和障碍状态| STATE[状态与障碍转换]
    STATE --> MB
    STATE --> LP
    STATE --> TC
    STATE --> UI
    LP --> VIS[轨迹显示和记录]
    STATE --> VIS
    VIS --> RT
```

CARLA 是车辆运动、碰撞和状态的来源。RViz2 不承担物理仿真。显示模块将轨迹转换成 CARLA 绘图请求；不把路径坐标逐帧设置为车辆位置。

### 3.2 已有节点与真实入口

| ROS2 包 | executable | 作用与源码依据 |
| --- | --- | --- |
| `route_map_server` | `route_map_server` | 读取工程 JSON，提供地图服务；[map_server.cpp](../../../../ws/src/route_map_server/src/map_server.cpp) |
| `route_planner` | `route_planner_node` | 真实全局规划；[CMakeLists.txt](../../../../ws/src/global_path_planner/route_planner/CMakeLists.txt)、[route_planner.cpp](../../../../ws/src/global_path_planner/route_planner/src/route_planner.cpp) |
| `move_base` | `move_base` | 任务 Action、全局/局部流程、调用 decider；[CMakeLists.txt](../../../../ws/src/move_base/CMakeLists.txt)、[move_base.cpp](../../../../ws/src/move_base/src/move_base.cpp) |
| `local_path_planner` | `local_path_planner` | 局部规划、轨迹发布和执行反馈处理；[源码](../../../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp) |
| `decider` | 库，无独立 executable | 由 move_base 使用，不安排独立“决策节点”启动命令 |

实际安装后用 `ros2 pkg executables <包名>` 复核。ROS 节点名、包名和 executable 并不总相同，尤其全局规划参数作用节点为 `/route_planner_node`。

### 3.3 CARLA 与 ROS2 的运行责任

- `sim_runtime` 是唯一 `world.tick()` 调用者、唯一 `/clock` 发布者、唯一场景写入者、唯一车辆控制执行者。
- ROS 回调把请求提交给运行队列，不在 RViz Qt 线程或 ROS 回调中直接阻塞等待一帧。
- 地图解析、文件校验和记录可独立运行；结果经场景事务交给运行节点应用。
- tick 后获取快照，在下一 tick 前收集轮角等补充量；按 frame ID 关联，不能声称所有 getter 都属于 `WorldSnapshot`。
- 所有位置、速度、障碍和显示共享 `coordinates.py`；禁止各模块自行决定是否取反 y。
- 同时仅有一个任务。CARLA actors 由平台登记管理；清理时只销毁本次创建的对象。

## 4. 实施阶段与完成门槛

| 阶段 | 工作 | 前置条件 | 本阶段交付物 | 通过后才能做什么 |
| --- | --- | --- | --- | --- |
| S0 | 主机检查、安装环境、CARLA 冒烟 | 目标工作站可访问 | 环境记录、版本清单、连接截图/日志 | 编译和 API 开发 |
| S1 | 原源码构建闭合 | S0 | 编译日志、依赖清单、最小补丁、可执行节点 | 启动原工程 |
| S2 | 实际 JSON 导入审计 | 实际文件可读，S1 地图解析可用 | 导入报告、有效地图、坐标变换 | 生成最终场地与选择任务 |
| S3 | 平坦地面与车辆物理验证 | S0、S2 范围 | ground.xodr、车辆规格、地面验收 | 建立真值输入 |
| S4 | 时钟、状态、障碍和控制执行适配 | S1、S3 | 真值消息、控制脉冲记录、转换测试 | 接决策规划与 RViz |
| S5 | 真实全局、决策和局部数据流 | S2、S4 | 转弯路径、有效轨迹、状态解释 | 接跟踪器闭环 |
| S6 | 跟踪器接入与 A→B | S5、用户跟踪器 | 行驶和停车记录、控制符号确认 | 验收基本物理闭环 |
| S7 | RViz2 操作面板与场景编辑 | S2～S5 的后端接口 | 可加载、摆车、选点、摆障碍和保存 | 按界面操作端到端验收 |
| S8 | 障碍停车、重复运行、交付 | S6、S7 | 零参数入口、客户运行日志、任务阶段反馈、逐任务记录、两场景各 3 次、指标和完整手册补录 | 首期交付 |

S5、S6 可先用待开发的 CLI 调用同一后端，以减少联调变量；S7 最终必须接通界面，不能以命令行验证替代用户已确认的 UI 交付。

## 5. S0：软件环境准备

以下命令在目标 Ubuntu 的 Bash 中执行，不是在当前 Windows PowerShell 中执行。系统已安装的步骤先检查再决定是否补装。

### 5.1 主机和目录检查

```bash
cat /etc/os-release
uname -m
nvidia-smi
free -h
df -h
python3 --version
ls /opt/ros
mkdir -p ~/planning_sim/{vendor,source_snapshot,ws/src,maps,scenes,runs,patches}
mkdir -p ~/planning_sim/runs/environment
nvidia-smi -q > ~/planning_sim/runs/environment/gpu.txt
```

记录驱动、剩余磁盘、桌面会话、Python 和 ROS2。保留可用显卡驱动；只有渲染失败且证据指向驱动时才处理驱动。不要把系统或 CARLA 默认装到业务工程目录中。

### 5.2 ROS2 Humble 与开发依赖

首次安装按 [ROS2 Humble 官方安装文档](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debs.html)配置 UTF-8 locale、Universe 与 ROS apt 源。官方页面暂不可访问时可读其[官方源码](https://github.com/ros2/ros2_documentation/blob/humble/source/Installation/Ubuntu-Install-Debs.rst)。当前源配置采用 `ros2-apt-source` 包；以下命令从官方仓库获取该包的版本，下载文件及版本信息留存。

```bash
sudo apt update
sudo apt install -y locales software-properties-common curl python3
sudo locale-gen en_US en_US.UTF-8
export LANG=en_US.UTF-8
sudo add-apt-repository universe
cd ~/planning_sim/vendor
curl -fsSL https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest \
  -o ros-apt-source-release.json
sim_apt_version=$(python3 -c 'import json; print(json.load(open("ros-apt-source-release.json"))["tag_name"])')
curl -fL "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${sim_apt_version}/ros2-apt-source_${sim_apt_version}.jammy_all.deb" \
  -o ros2-apt-source.deb
sha256sum ros2-apt-source.deb
sudo dpkg -i ros2-apt-source.deb
sudo apt update
```

源配置方法依据 [ROS2 官方源配置说明](https://github.com/ros2/ros2_documentation/blob/humble/source/Installation/_Apt-Repositories.rst)。旧的 Ubuntu 22.04 镜像在安装 ROS 前应按官方说明完成系统更新检查，尤其 systemd/udev；审阅 apt 拟变更列表后再执行系统更新。已存在 ROS 源时不重复加入一套源。

```bash
sudo apt install ros-humble-desktop ros-dev-tools \
  build-essential cmake git pkg-config python3-venv python3-pip \
  python3-colcon-common-extensions python3-rosdep \
  libeigen3-dev libboost-system-dev libboost-thread-dev \
  libgoogle-glog-dev libjsoncpp-dev libpcl-dev libopencv-dev \
  libflann-dev libqhull-dev qtbase5-dev \
  ros-humble-navigation2 ros-humble-pcl-ros ros-humble-pcl-conversions \
  ros-humble-cv-bridge ros-humble-rosbag2 \
  ros-humble-interactive-markers ros-humble-pluginlib
source /opt/ros/humble/setup.bash
```

这是源码已知依赖的起始集合，递归消息依赖仍由 S1 的 rosdep 审计闭合。只在 `/etc/ros/rosdep/sources.list.d/20-default.list` 不存在时执行 `sudo rosdep init`，随后普通用户执行 `rosdep update`。

两个终端分别运行 `ros2 run demo_nodes_cpp talker` 和 `ros2 run demo_nodes_py listener`。看到收发后，再打开 `rviz2` 验证图形环境。

### 5.3 CARLA 发布包与 Python 环境

从 [CARLA 0.9.16 官方发布页](https://github.com/carla-simulator/carla/releases/tag/0.9.16)下载 Linux 包，记录下载 URL、文件名和 SHA256，将内容解压至 `~/planning_sim/vendor/carla-0.9.16/`，确认此目录下有 `CarlaUE4.sh`。不把版本号不同的 Python wheel 与服务端混用。

```bash
source /opt/ros/humble/setup.bash
python3 -m venv --system-site-packages ~/planning_sim/venv
source ~/planning_sim/venv/bin/activate
python -m pip install 'carla==0.9.16'
python -c 'import carla, rclpy; print("CARLA / ROS2 imports OK")'
python -m pip freeze > ~/planning_sim/runs/environment/python-freeze.txt
dpkg-query -W > ~/planning_sim/runs/environment/dpkg-versions.txt
```

终端 1：

```bash
cd ~/planning_sim/vendor/carla-0.9.16
./CarlaUE4.sh -quality-level=Low -windowed -ResX=1280 -ResY=720 -nosound
```

终端 2，激活上述 venv 后：

```python
import carla
client = carla.Client('127.0.0.1', 2000)
client.set_timeout(15.0)
assert client.get_client_version() == client.get_server_version()
print(client.get_server_version())
print(client.get_world().get_map().name)
print(client.get_available_maps())
```

验收：窗口正常、版本一致、地图可查询、Python 同时能导入 carla/rclpy。此时随包地图仅用于软件冒烟，不作为最终业务路网的承载场地。

## 6. S1：源码准备、依赖修正与编译

### 6.1 保留快照并准备 ROS2 构建文件

将本工作区中 `messages`、`global_path_planner`、`local_path_planner`、`move_base`、`decider`、`route_map_server`、`geo_lib` 原样复制到目标 `source_snapshot`，再复制到 `ws/src`。具体传输用目标主机已有的文件传输方式；保存压缩包校验和或文件清单。以下操作只针对 `ws/src`。

```bash
source /opt/ros/humble/setup.bash
cd ~/planning_sim/ws
for pkg in src/messages/*; do
  [ -d "$pkg" ] || continue
  if [ ! -f "$pkg/package.xml" ] && [ -f "$pkg/package/package_ros2.xml" ]; then
    cp "$pkg/package/package_ros2.xml" "$pkg/package.xml"
  fi
  if [ ! -f "$pkg/CMakeLists.txt" ] && [ -f "$pkg/cmake/CMakeLists_ros2.txt" ]; then
    cp "$pkg/cmake/CMakeLists_ros2.txt" "$pkg/CMakeLists.txt"
  fi
done
colcon list
```

检查重复包名、被识别为 ROS1 的包、缺失目录。不要批量执行各包 `make.sh`，其中可能带系统安装、打包和非本次需要的步骤。

### 6.2 当前已知构建问题

| 检查项 | 当前证据 | 处理方式与完成判据 |
| --- | --- | --- |
| `vehicle_msgs` 缺失 | `ld_planning_msgs/package.xml` 声明，但根 CMake 和消息未见引用 | 再查所有本包消息和模板；若确认陈旧声明，在构建副本移除 build/exec 声明并留补丁；确有使用则补齐包 |
| move_base 依赖元数据不全 | CMake 使用 `move_base_msgs`、`sta_common_msgs`，package.xml 未完整列出 | 补齐 `<depend>`，使 colcon 能正确计算顺序 |
| 消息包 ROS2 模板 | 多目录无根级构建文件 | 只复制 ROS2 模板；检查 rosidl、接口生成和运行时导出 |
| geo_lib | 当前已有根构建文件，依赖 Eigen、Boost | 确认 colcon 可识别和运行时动态库可加载 |
| 系统库与 manifest 不一致 | CMake 涉及 PCL、OpenCV、FLANN、Qhull、Nav2、glog | 以实际 CMake 为核对依据，补元数据或明确 apt 包，不能忽略错误 |
| C++/ROS2 API 兼容 | 尚未在目标主机完整编译 | 保存首个失败包及首个错误，逐项修正，不用替换算法解决元数据错误 |

### 6.3 递归依赖和构建命令

```bash
cd ~/planning_sim/ws
mapfile -t sim_pkg_paths < <(colcon list --packages-up-to \
  route_map_server route_planner move_base local_path_planner --paths-only)
test "${#sim_pkg_paths[@]}" -gt 0
rosdep install --from-paths "${sim_pkg_paths[@]}" --ignore-src --rosdistro humble -y
rosdep check --from-paths "${sim_pkg_paths[@]}" --ignore-src --rosdistro humble
set -o pipefail
colcon build --symlink-install --parallel-workers 4 --packages-up-to \
  route_map_server route_planner move_base local_path_planner \
  --cmake-args -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  2>&1 | tee ~/planning_sim/runs/environment/build.log
source install/setup.bash
ros2 pkg executables route_map_server
ros2 pkg executables route_planner
ros2 pkg executables move_base
ros2 pkg executables local_path_planner
ros2 interface show ld_planning_msgs/msg/TrajectoryInfos
ros2 interface show move_base_msgs/action/MoveBase
```

`--parallel-workers 4` 是初始资源控制，按构建内存占用调整。构建日志中出现缺失本地包时，回到依赖声明检查，不给 rosdep 随意加 `--skip-keys` 后认定成功。

验收：依赖检查通过、主链路构建成功、消息可导入、节点可启动并保持运行。每项修正存入 `patches/`，包含原因、影响包及验证命令。现有算法测试应按包运行；本轮写文档没有执行这些测试。

## 7. S2～S3：业务 JSON、平坦物理场地与统一坐标

### 7.1 导入流水线

面板选择文件 → 复制原文件并计算 SHA256 → 结构/语义检查 → 得到有效路网 → 计算范围和固定坐标变换 → 准备物理地面 → 安装地图服务副本 → 重启关联节点 → 等待地图和状态一致 → 显示“地图已就绪”。

导入是一个事务。新地图失败时不能留下“RViz 是新地图、全局规划是旧地图”的混合状态；进入错误状态、保持制动，展示失败环节，允许恢复上一份完整场景。

### 7.2 必须检查哪些内容

| 类别 | 检查内容 | 失败处理 |
| --- | --- | --- |
| 文件结构 | JSON 可解析、FeatureCollection/实际解析器支持的结构、必要字段存在且类型正确 | 报 feature 索引和字段路径 |
| 坐标 | 有限数值、长度单位、原点、平面坐标系；不能凭 `.json` 或 GeoJSON 外观推断经纬度 | 单位/坐标来源未知时不能开始物理验收 |
| 拓扑 | 节点 ID 唯一，startid/endid 存在，连接点吻合，路线可达 | 标出孤立节点、断边和无效连接 |
| 几何 | Point、LineString、Bezier/MultiPoint 的工程语义一致；去除零长度和非数值仅能通过有记录的修复副本 | 不把 Bezier 控制点直接连线当作行驶轨迹 |
| 阿克曼能力 | 边允许车辆类型、前进方向、曲率/转弯半径、禁止原地旋转、所选模型尺寸 | 不可行路线显示原因；不能通过改跟踪器伪装可行 |
| 业务属性 | controltype、plantype、direct、maxspeed、obstype 等与现有代码一致 | 首期不支持的业务类型拒绝执行；属性更改写入兼容报告 |
| 区域 | Polygon 等区域仍按工程语义保留；不据此自动生成 CARLA 墙体或障碍 | 特殊区域可能触发自由规划，单独标记兼容性 |
| 范围 | 全部有效几何的包围范围、场地安全余量、坐标量级、生成网格预算 | 过大时先报告，不缩放业务几何冒充完整导入 |

原始依据：[map_parser.cpp](../../../../ws/src/route_map_server/src/map_parser.cpp)。当前解析器直接读取 x/y 并置 z=0；节点 yaw 按弧度使用。MultiPoint 用于 Bezier 控制点处理。普通 LineString 与局部规划对直线点数的约定也需检查，不能无条件承诺任意多段折线可用。

**兼容策略：** 原始 JSON 永久保留。`effective.json` 默认与其内容一致；只有明确识别出的首期兼容转换才生成差异，例如有效测试边的控制模式和限速覆盖。每个变更记录 feature ID、旧值、新值及原因并在导入预览中显示。不得静默更改拓扑、曲线形状或把全部边强制改成阿克曼后宣称原业务路网通过。需要几何重做的地图作为额外适配工作评估。

### 7.3 路网服务装载

已有 `route_map_server` 从 `last_map_path` 指定的文件读取地图名，再拼接 `/opt/leador/maps/<地图名>/shapefile/map.json`。`/callroutemap` 请求虽然含 `responsetype/shpfiledir`，当前回调没有用它来加载任意文件，不能把文件路径发给该服务就当作完成换图。

部署时只为本仿真创建独立目录，例如 `/opt/leador/maps/carla_sim_<hash>/shapefile/`；普通运行进程只拥有该目录所需权限，不使用 `chmod -R 777 /opt`。

```bash
# 部署模板：先把 sim_map_id 改为导入报告给出的实际地图标识。
sim_map_id='carla_sim_example'
sudo install -d -o "$USER" -g "$(id -gn)" "/opt/leador/maps/${sim_map_id}/shapefile"
sudo install -d -o "$USER" -g "$(id -gn)" /opt/leador/logs/carla_sim
if [ ! -d /opt/leador/data/control ]; then
  sudo install -d -o "$USER" -g "$(id -gn)" /opt/leador/data/control
fi
test -w /opt/leador/data/control
```

仿真导入器将有效地图写入仿真专用目录，`last_map_path` 指向 `~/planning_sim/maps/active_last_map.txt`。先检查已有 `/opt/leador/data/control` 是否属于业务环境；若已存在，不改变所有者，只给本进程实际需要的最小访问权限。其他日志绝对路径按节点支持的参数覆盖，无法覆盖的才单独准备目录。

首期换图统一取消任务并停车，重启地图服务、全局规划、move_base、局部规划和跟踪器；不依赖尚未验证的热更新回调来维持一致性。必须核对服务返回图的节点、边和已加载地图指纹，不能只看服务端是否存在。

### 7.4 平坦地面如何得到

**实施候选：生成一块矩形地面的 OpenDRIVE 定义，交给 CARLA 0.9.16 生成可碰撞网格。** 这只是场地载体，不从业务 JSON 拓扑生成真实道路，也不使用它的车道中心线给算法规划。

CARLA 官方支持通过 `client.generate_opendrive_world()` 根据 OpenDRIVE 生成可行驶网格。[官方说明](https://carla.readthedocs.io/en/0.9.16/adv_opendrive/)

下面“单条直线参考线＋恒定宽度车道生成矩形地面”是本项目工程方案，尚未在目标版本实测，必须通过本节末的门槛后才能作为最终地面生成器。

待开发 `ground_builder.py` 的输入为有效路网包围范围和边缘余量，输出 `ground.xodr`：

1. 计算路网中心作为 map→CARLA 平移锚点，不缩放距离。
2. 计算覆盖长度 L、宽度 W；四边初始各留 20 m，并进一步覆盖车辆尺寸、终点延长段和控制失效后的停车距离。
3. OpenDRIVE 使用零高程、零横坡、直线参考线、恒定车道宽度；不放置路口、交通灯、车流、路沿或内部障碍。
4. 先验证一块 100 m × 100 m 地面，再按实际路网范围生成最终场地。100 m 是冒烟尺寸，不是实际路网支持上限，也不是对用户路网进行裁剪。
5. CARLA 生成参数采用有限网格分段，例如 `vertex_distance=2.0`、`max_road_length=50.0` 初值；物理/渲染验证后固定。边界墙若保留在场外，必须不进入测试区域；不得在有效区域存在未输入算法的隐藏碰撞体。
6. 场地有限，面板禁止把车或障碍放到场地外，轨迹越出已验证区域则停止本次测试并报告。所谓“地面整体可通行”指有效测试区域，不表示无限平面。

用于说明 100 m × 100 m 几何构造的 XML 核心如下；完整文件头、边界元数据和参数化输出由生成器补齐并校验：

```xml
<road name="sim_flat_ground" length="100.0" id="1" junction="-1">
  <planView>
    <geometry s="0.0" x="-50.0" y="50.0" hdg="0.0" length="100.0">
      <line/>
    </geometry>
  </planView>
  <elevationProfile>
    <elevation s="0.0" a="0.0" b="0.0" c="0.0" d="0.0"/>
  </elevationProfile>
  <lanes>
    <laneSection s="0.0">
      <center><lane id="0" type="none" level="false"/></center>
      <right>
        <lane id="-1" type="driving" level="false">
          <width sOffset="0.0" a="100.0" b="0.0" c="0.0" d="0.0"/>
        </lane>
      </right>
    </laneSection>
  </lanes>
</road>
```

API 调用示意：

```python
from pathlib import Path
params = carla.OpendriveGenerationParameters(
    vertex_distance=2.0, max_road_length=50.0,
    wall_height=0.0, additional_width=0.0,
    smooth_junctions=False, enable_mesh_visibility=True)
world = client.generate_opendrive_world(
    Path(ground_path).read_text(encoding='utf-8'), params)
# 世界已更换：重新获取 world/settings/blueprint_library，不复用旧 actor。
```

**必须通过的场地验证：** 在中心和四角内侧放车并自然落地，制动静置 10 s；检查无下落、穿地、异常倾斜。低速沿纵向、横向、斜线通过若干网格分段，检查没有看不见的台阶；放置已验证障碍，单独进行碰撞检测。记录对应路网尺寸下的生成时间和资源占用。

如果宽车道网格在实际尺寸下失败，先验证相邻共面车道分块、无内部路沿的方案；仍失败则需要单独平地资产及其打包流程。该风险必须在 S3 解决并重估，不能拖到末期才发现，也不能默认目标主机已有任意大小空地。

### 7.5 坐标和车辆参考点

首期保留业务路网的 map 坐标，CARLA 世界放在局部原点附近。设 map 锚点为 `(ox, oy)`，地面高程为 `zg`：

```text
x_carla = x_map - ox
y_carla = -(y_map - oy)
yaw_carla_deg = -yaw_map_rad × 180/π

x_map = x_carla + ox
y_map = -y_carla + oy
yaw_map_rad = -yaw_carla_deg × π/180
```

位置和方向的左右手系转换依据 [CARLA 坐标/API 说明](https://carla.readthedocs.io/en/0.9.16/python_api/)。以上是平面公式，z 用地面和车辆参考点高度另行处理；不是把任意三维姿态的三个欧拉角一起取反。完整姿态使用换基矩阵实现。

- `base_link` 统一取后轴中心；配置中保存 actor 原点到后轴中心的固定外参，不能默认 actor 原点就是后轴。
- 摆车请求给出后轴中心目标，运行节点用外参反算 actor 位姿。模型落地后重新测量实际后轴位姿。
- `map → odom` 首期单位变换；`odom → base_link` 来自真值；禁止多个发布者。
- 车辆速度来自 actor 世界速度，必要时用 `v_ref = v_actor + ω × r` 修正到后轴参考点，再转到车体坐标。`odom.twist.linear.x` 是前向有符号速度，不是世界 x 分量。
- ROS `map` 中的车辆位姿、JSON、任务点、全局/局部路径、障碍和实际轨迹使用同一坐标；显示到 CARLA 时才做固定变换。
- 很大绝对坐标可能影响 RViz/浮点几何精度；如实际文件出现此问题，生成有完整变换记录的局部坐标有效副本，不能只平移显示而保留其他输入不变。

验收：选三个不共线的路网点，往返转换一致；朝 map +x/+y 摆车，CARLA 朝向正确；对车前、左、右各放一物体，两边相对关系一致。

## 8. S4：CARLA 真值如何构造源码所需输入

### 8.1 输入适配接口表

以下均为已有算法接口。频率是仿真发布初值；算法本身的计算频率以运行测量为准。

| 接口/类型 | 发布者 → 消费者 | 字段、单位、坐标及生成方法 | 初始频率 |
| --- | --- | --- | --- |
| `/clock`：`rosgraph_msgs/Clock` | runtime → 所有启用仿真时间的节点 | 当前 CARLA 帧仿真经过时间；同一帧消息使用同一时间戳 | 20 Hz |
| TF：`map→odom→base_link` | state_adapter → move_base、局部规划、跟踪器、RViz | 静态 map→odom；后轴真值生成 odom→base_link；z 用一致的参考点高程 | 动态 20 Hz |
| `/chassis/odom`：`nav_msgs/Odometry` | state_adapter → move_base、局部规划、跟踪器 | `header.frame_id=odom`、`child_frame_id=base_link`；pose 在 odom；twist 在车体；纵向速度 m/s、角速度 rad/s | 20 Hz |
| `/pose`：`location_msgs/Location` | state_adapter → 局部规划 | `header.frame_id=map`；pose 填真值；`x_dev=0` 表示当前源码的正常定位状态 | 20 Hz |
| `/chassis_info`：`vcu_msgs/ChassisInfo` | state_adapter → 局部规划 | `real_speed=3.6×车体纵向m/s`；`real_angle` 按消息约定为度、右正；见 8.2 | 20 Hz |
| `/occupancy_grid`：`nav_msgs/OccupancyGrid` | obstacle_adapter → 局部规划 | 同帧障碍真值转换到 base_link；实际填充自由0、占据100；见 8.3 | 10 Hz |
| `/segmented_cloud_pure`：`sensor_msgs/PointCloud2` | obstacle_adapter → 全局与局部规划 | 同一批障碍生成 XYZ 点，base_link、米；数据布局合法；激光外参覆盖为0 | 10 Hz |
| `/locate_type`：`std_msgs/UInt8` | compatibility 状态模块 → 局部规划 | 首期沿用初始化的非 GPS 分支，配置值0；记录是接口兼容模式，不宣称在运行实际定位设备 | 1 Hz |
| `/chassis/state`：`std_msgs/UInt8MultiArray` | 状态模块 → 局部规划 | 自动模式数组首元素为1；数组不可为空；运行节点确认车辆由平台控制时发布 | 1 Hz |
| `/up_control_stop`、`/up_control_stop_all`：`std_msgs/UInt8` | 状态模块 → 局部规划 | 未模拟外部风控设备时正常初值0，实际平台故障由统一故障处理；不能覆盖其他真实发布者 | 1 Hz |
| `/trouble/diagnose`：`std_msgs/UInt16` | 故障汇总模块 → 局部规划 | bit0 为急停；正常0；本平台发现碰撞等故障时合成状态，不能另一线程周期发布0将其清除 | 1 Hz＋变化时 |

辅助接口的选择依据当前消费代码，并非所有订阅都需要伪造输入。`/footprint_switch`、`/stop_distance`、`/cte_switch` 等属于可选覆盖入口，首期用参数设置；`/rain/gauge` 等先核对无雨默认初始化是否足够。实际发现阻止运行的附加条件必须补入本表及来源说明。

代码依据：[局部规划订阅与回调](../../../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp)、[Location.msg](../../../../ws/src/messages/location_msgs/msg/Location.msg)、[ChassisInfo.msg](../../../../ws/src/messages/vcu_msgs/msg/ChassisInfo.msg)。`/pose` 回调主要读 `x_dev`，因此“有 pose 消息”不能替代 TF 可用性验收。

### 8.2 底盘状态、轮角与车辆尺寸

1. 选择随包存在的一辆四轮车辆，固定 blueprint ID；测量长宽、轴距、后轴到车尾距离、actor 原点外参，保存 `vehicle_spec.yaml`。不要使用原差速底盘尺寸直接运行。
2. 车速取物理真值。轮角优先读取 `get_wheel_steer_angle()` 的物理角度；不能把归一化控制值 steer 当作实际角度。该 API 返回物理轮角而不是轮胎外观转角。[官方 API](https://carla.readthedocs.io/en/0.9.16/python_api/#carlavehicle)
3. 将前轮角转换成模型需要的等效前轮转角；小转角下可先用左右轮角均值作为近似，但记录近似方法并通过低速圆弧检验。不得把单个内轮角直接当作自行车模型中心转角而不验证。
4. `ChassisInfo.real_angle` 注释是右转正、度；当前局部预测将这个值换成弧度后正向加到 ROS yaw，存在符号冲突风险。S4 必须做左转/右转测试，确认每个消费者需要什么；若证实源码与消息契约冲突，在构建副本作集中、可解释的最小修正并留补丁，不能多个接口反复取负。
5. 电池、电压、电流等没有真实来源的字段不得展示成实测值。若当前消费者不用，消息按默认值填充，平台状态同时标记“未模拟”，UI 显示 `N/A`；若后续发现消费者依赖，则必须明确兼容策略后才通过输入门槛。
6. 轴距与车宽必须同时进入全局可行性、局部轮廓和用户跟踪器；由同一车辆规格文件生成覆盖参数，避免三个模块各有一套尺寸。

### 8.3 障碍实体 → 栅格与点云

**实体是数据源，RViz 标记只是显示或编辑请求。** 首期障碍从经过验证、有碰撞的 CARLA 内置静态道具目录选择。界面只能选择目录中真实存在的模型；若该模型没有运行时缩放能力，尺寸只读显示，不能在 RViz 拉大方块却保留 CARLA 原尺寸。

每一障碍保存稳定的 `obstacle_id`、blueprint ID、actor ID、实际位姿、包围盒、碰撞验证状态。只做静态障碍：应用后固定、不启用运动控制；具体静止方式与碰撞保持能力需要逐模型检查。

转换步骤：

1. 运行节点完成实体创建或移动，取得实际位姿和包围盒，回传操作结果；失败则 RViz 保留旧实际状态并显示错误。
2. 用 actor 位姿与局部包围盒组合得到世界几何，排除本车和非障碍显示对象。
3. 变换到 map，再用同一帧后轴位姿变换到 base_link。
4. 按障碍包围盒与车体高度范围的交叠生成二维占据区域，栅格化时做单元与多边形相交处理，避免薄障碍落在格缝中。
5. 从同一几何采样侧面点，生成 XYZ `float32` PointCloud2。不要直接用地面点云，否则整块地面可能被当作障碍。
6. 栅格和点云使用相同时间戳与几何版本；更改/删除障碍后重新生成，不残留上次占据格。

工程初值：分辨率0.05 m，前向25 m、后向5 m，横向左右各10 m；对应 `width=600`、`height=400`、`origin.x=-5`、`origin.y=-10`，单位四元数，`data` 长度240000，索引 `row*width+col`。这组窗口需与局部源码实际使用范围、配置和车体轮廓共同验证，必要时调整。

当前 `XY2map` 对 y 使用 `height/2+y/resolution`，所以 y 原点必须保持居中且行数为偶数；不能任意移动 y 原点。数据已经变到 base_link 后，局部点云外参 `x/y/z/yaw` 必须覆盖为0；仅改 frame_id 不构成坐标转换。

点云初始采样间距可取0.05～0.1 m，按实际检测点数阈值验证；空场景周期发布合法空云和全自由栅格。有物体但点数少到未触发检测，不能当作“算法忽略障碍”的结论。

不自动添加路网两侧禁行栅格，也不重复做未记录的安全膨胀。算法已有安全余量时，应明确几何本体和安全距离分别在哪层生效。

### 8.4 QoS、时间戳和数据有效性

| 数据 | QoS 初值 | 原因/验证 |
| --- | --- | --- |
| odom、pose、底盘、栅格、点云 | reliable、volatile、keep_last 10 | 兼容当前多个默认 reliable 订阅；不要直接使用 best_effort SensorDataQoS 导致不匹配 |
| 新控制消息 | reliable、volatile、keep_last 1 | 只接受最新有效控制，不重放历史控制 |
| 场景状态/障碍列表/任务上下文 | reliable、transient_local、keep_last 1 | RViz 新打开能取得当前场景；消费者仍需检查版本 |
| 动态 TF | 使用 tf2 broadcaster 默认 QoS | 单一发布者，检查时间和 frame |
| 静态 TF | 使用 StaticTransformBroadcaster 默认 transient_local | 录包与晚加入订阅需保留 |
| `/clock` | 明确采用 ClockQoS 对应的兼容配置 | 检查所有节点能更新 ROS 时间，不凭界面存在判断 |

通过 `ros2 topic info <topic> --verbose` 核对实际发布者、订阅者及 QoS。现有节点发布的规划消息保留原 QoS，适配订阅端与之匹配。

同一帧发布 clock、TF、odom、pose 等；下游可能先收到 odom 后收到 TF，应使用 tf2 查询等待/有限缓存，不把网络到达顺序当作同帧一致性的保证。状态超时、TF 查询失败、NaN 或 frame 错误都进入显式错误状态。

**已有消费端的时间限制：** 当前全局规划 `processPointcloud()` 查询的是 `tf2::TimePointZero`，即最新TF，而非输入点云时间戳。因此同帧发布不能自动保证该消费端严格按采样帧变换。S4必须记录点云帧与实际使用TF之间的偏差，移动时检查障碍是否漂移；若偏差影响障碍位置，在构建副本将该路径改为按点云stamp查询TF并设置有限等待，保留错误反馈。此类改动属于有依据的时间兼容补丁，需要对移动中静态障碍位置稳定性做回归。

## 9. S5：任务、全局规划、决策与局部规划

### 9.1 已有算法之间的链路

| 接口 | 类型 | 生产者 → 消费者 | 接入与验收 |
| --- | --- | --- | --- |
| `/callroutemap` | `route_map_srvs/srv/GetRouteMap` | 地图服务 → 全局规划 | 响应 `routemap` 内容有效；请求路径字段当前不负责切图 |
| `/json_route_map` | `sta_nav_msgs/msg/GeometryGraph` | 地图服务 → move_base 等 | 原服务默认每秒发布；检查当前地图节点/边，不另造同名发布者 |
| `/move_base_action` | `move_base_msgs/action/MoveBase` | task_gateway → move_base | `actiontype=10`，start/goal 均按 map 解释；结果字段是 `finsh` |
| `/callroutepath` | `sta_nav_srvs/srv/GetRoutePath` | move_base → route_planner | `plantype=10` 的普通路网任务；start 来自实际位姿，goal 来自当前任务 |
| `/global_route_path` | `sta_nav_msgs/msg/RoutePath` | move_base → 显示/记录 | 保存原业务曲线与限制；不能以预制路径代替真实响应 |
| `/move_base/GlobalPlanner/plan` | `nav_msgs/msg/Path` | move_base → 显示 | 可用于普通全局路径显示；与 RoutePath 语义核对 |
| `/local_planner/planning_input` | `ld_decider_msgs/msg/PlanningInput` | move_base → 局部规划 | robot_pose、nav_limit、has_curve、curve 等保持原链路 |
| `/local_planner/decider_output` | `ld_decider_msgs/msg/DeciderOutput` | move_base → 局部规划 | target_pose、target_speed、is_stop 等；不由适配层伪造决策 |
| `/local_planner/planning_result` | `ld_decider_msgs/msg/PlanningResult` | 局部规划 → move_base | goal_reached、error_code、compute_success、compute_stamp 等用于反馈和诊断 |
| `/trajectory_infos` | `ld_planning_msgs/msg/TrajectoryInfos` | 局部规划 → 跟踪器 | 见第 11 节 |
| `/control_feedback` | `ld_control_feedback_msgs/msg/ControlFeedback` | 跟踪器 → 局部规划 | 当前目标完成/取消反馈；不能由 UI 伪造到点 |

消息定义依据：[MoveBase.action](../../../../ws/src/messages/move_base_msgs/action/MoveBase.action)、[GetRoutePath.srv](../../../../ws/src/messages/sta_nav_srvs/srv/GetRoutePath.srv)、[PlanningInput.msg](../../../../ws/src/messages/ld_decider_msgs/msg/PlanningInput.msg)、[PlanningResult.msg](../../../../ws/src/messages/ld_decider_msgs/msg/PlanningResult.msg)、[DeciderOutput.msg](../../../../ws/src/messages/ld_decider_msgs/msg/DeciderOutput.msg)。

### 9.2 路网选点与任务入口

当前全局规划 `updateGraph()` 支持把近边位置投影到边上，插入临时节点并拆边；并非只能选已有节点。超过节点和边距离门槛会返回离网错误。当前配置门槛来自 `max(0.1, move_base.control.cte_stop - 0.05)`；配置0.8对应0.75 m，仅作为源码现状，UI 应读取有效配置而非永久写死0.75。

界面点选流程：

1. RViz 固定坐标为 map，取得位置与方向。
2. task_gateway 按导入后的路网做候选点查找，展示节点/边 ID 和有效位置；交叉点存在多条候选边时要求选择，不自动挑错道路。
3. 起点同时检查朝向与允许方向、阿克曼起步可行性、与障碍和场地边界的间距。
4. 起点应用后请求 runtime 摆车并更新 TF；等车辆落地停稳与新真值连续有效后更新“起点已应用”。
5. 目标先存为候选，普通路网任务的有效目标朝向根据路网生成并显示。用户箭头与路网约束冲突时提示，不假装源码会执行任意终点朝向。
6. 点击开始后再次以实际 TF 检查起点，发送 Action；有效 start 填实际后轴位姿，而不是旧点击值。

`/ui/goal_reached` 是现有人工到点回调，不是导航目标入口，不绑定 RViz 选点。RViz `/initialpose` 或 `/goal_pose` 也不会天然驱动本工程；统一重映射到 `/sim/ui/initial_pose` 和 `/sim/ui/goal_pose`，仅由 task_gateway 解释。`/goal_pose` 使用 PoseStamped；初始位姿使用 PoseWithCovarianceStamped；两者都要验证 frame。

### 9.3 仿真参数覆盖

统一 launch 按“原参数文件 → 仿真覆盖文件 → 已测车辆规格”的顺序加载。局部规划原 launch 未提供通用 override 文件入口，因此直接用原 executable 构建统一 launch。

| 作用节点 | 必须覆盖或核对的参数 |
| --- | --- |
| `/route_planner_node` | `move_base.vehicle.chassis_type=20`；`move_base.control.cte_stop`；`route_planner.angle`；glog目录；保留路网方向和半径约束 |
| `/move_base` | `just_for_plan=false`；`route_map_server.edge.control_type=0`；`route_map_server.edge.chassistype=20`；`control.max_linear_drive=1.0` 初值 |
| `/local_path_planner` | `debug_enable_1=0`、`debug_enable_2=0`；`vehicle.chassis_type=20`；`vehicle.vehicle_width/vehicle_length/wheel_base/base_link2back`；`control.max_linear_drive=1.0`；点云外参 `x/y/z/yaw=0` |
| 全部 ROS 仿真消费者 | `use_sim_time=true`；统一 map/odom/base_link；消息话题名和 QoS |

原局部 `vehicle.yaml` 中 `vehicle.chassis_width/length` 与当前源码实际读取参数名不一致，仿真使用有效的 `vehicle.vehicle_width/length`。当前代码中变量 `vehicle_length_` 从 `vehicle.wheel_base` 读入，不要根据变量名再次把它错误设置成车身长度。

地图每条实际执行曲线的 `limit.control_type` 也要为首期支持的 AUTO_PURSUIT=0；只覆盖 move_base 默认值不一定改变 JSON 中已有属性。源码对不支持的控制模式可能中止任务，必须在导入阶段报告。

### 9.4 无控制联调的验收

runtime 保持制动，发出真实 A→B 任务，观察地图服务请求、全局曲线、PlanningInput、DeciderOutput、PlanningResult、TrajectoryInfos。选择需转弯的有效路线，确认输出位置、方向、速度和当前目标。

如果调用 `/callfreepath`，说明实际业务类型或流程进入自由路径分支；首期未提供该服务。定位触发条件，改选首期支持的有效路网任务或评估缺失能力，不能伪造服务成功、返回直线或绕过全局规划。

验收只表示算法数据流贯通。车辆没有运动时不会正常到达目标；不能在此阶段手工发送 ARRIVE_DEST 来完成验收。

## 10. 待开发的场景、UI 与控制接口

本节名称均为设计接口，当前源码没有这些服务。实现时在 `carla_sim_interfaces` 中生成类型，面板和 CLI 复用相同后端。

### 10.1 场景命令接口

耗时操作采用“服务受理 → operation_id → 状态回报”的方式。服务调用成功仅表示受理，场景真正落地后才能显示完成。

| 接口 | 关键请求字段 | 实际操作和完成条件 |
| --- | --- | --- |
| `/sim/import_map`：`ImportMap.srv` | `string file_path` | 执行第 7 节事务，完成后发布新的 map_hash/scene_epoch；路径在同一 Ubuntu 主机可读 |
| `/sim/set_initial_pose`：`SetInitialPose.srv` | `uint64 scene_epoch`、`PoseStamped pose` | EDITABLE 状态下重置车辆，实测落地停稳、TF一致后成功 |
| `/sim/set_goal`：`SetGoal.srv` | `uint64 scene_epoch`、`PoseStamped pose` | 校验路网候选和方向，返回有效目标，尚不下发导航 |
| `/sim/upsert_obstacle`：`UpsertObstacle.srv` | `uint64 scene_epoch`、`string obstacle_id`、`string blueprint_id`、`PoseStamped pose` | 创建/移动碰撞实体，回读真实位姿和尺寸，再更新标记和输入 |
| `/sim/delete_obstacle`：`DeleteObstacle.srv` | epoch、obstacle_id | 实体销毁确认，下一次栅格和点云中移除 |
| `/sim/start_task`：`StartTask.srv` | epoch | 从当前有效场景生成 task_id、调用 Action，返回受理信息 |
| `/sim/cancel_task`：`CancelTask.srv` | epoch、task_id | 先锁定控制为制动，同时取消真实 Action；停稳且算法终止后完成 |
| `/sim/reset_scene`：`ResetScene.srv` | epoch、`string scene_path` | 清理旧运行状态并恢复场景；不是仿真暂停 |
| `/sim/save_scene`：`SaveScene.srv` | epoch、`string output_path` | 保存已应用的实体状态与当前目标；不保存尚未应用的拖动预览 |
| `/sim/load_scene`：`LoadScene.srv` | `string scene_path` | 校验地图和版本引用后走重置流程 |

统一响应包含 `bool accepted`、`string operation_id`、`string error_code`、`string message`。`/sim/operation_status` 消息包含 operation_id、状态 QUEUED/APPLYING/SUCCEEDED/FAILED、实际 scene_epoch、错误说明及必要的有效位姿。详细校验报告保存在磁盘并返回路径。

位姿中时间戳用于追踪，不允许用旧 epoch 修改新场景。所有服务检查状态机；拒绝运行中编辑、重复开始、非法模型、NaN 坐标及场地外目标。

### 10.2 控制接口定义

推荐新增 `carla_sim_interfaces/msg/ControlCommand`，作为本期跟踪器交付契约：

```text
std_msgs/Header header
uint64 scene_epoch
string task_id
uint64 sequence
float32 throttle
float32 brake
float32 steer
```

- 话题 `/sim/control_cmd`，20 Hz 初值，header 使用仿真时间，frame_id=`base_link`。
- throttle/brake 范围 [0,1]，steer 范围 [-1,1]，明确采用 CARLA 的归一化控制语义，右转为正。
- 首期仅前进，执行端固定 `reverse=false`、`manual_gear_shift=false`；运动中不使用手刹控制普通停车。
- task_id 与 scene_epoch 必须来自平台发布的 `/sim/task_context`，sequence 在一次任务内递增。
- `/sim/applied_control` 使用同样控制字段并增加 applied_frame、reason、源命令sequence，记录真正送到 CARLA 的值；不能只录跟踪器希望发送的值。

现有 [sta_control_msgs/VehicleControl.msg](../../../../ws/src/messages/sta_control_msgs/msg/VehicleControl.msg) 的 throttle 注释为 km/h，steer 为弧度且左正，**不能作为同语义消息直接透传**。如果用户已有跟踪器只输出目标速度/轮角，则它还缺少速度控制到油门/刹车、轮角到归一化转向的步骤。该转换归入用户跟踪器或其明确的控制转换模块，并计入跟踪器工作；执行层不偷偷补一套未约定的速度控制器。

### 10.3 状态与可观察性接口

| 新话题 | 内容 |
| --- | --- |
| `/sim/status` | scene_epoch、map_hash、运行状态、ready项目、故障原因、CARLA frame、实际速度、ROS输入新鲜度 |
| `/sim/task_context` | epoch、task_id、允许控制标志、任务最终目标、当前阶段标识；任务开始/取消/重置时更新 |
| `/sim/obstacles` | 稳定ID、actor ID、实际 Pose、实际包围盒、模型ID、是否已应用；供显示/保存使用 |
| `/sim/actual_path` | `nav_msgs/Path`，后轴真值历史，map坐标，按任务重置 |
| `/sim/route_markers` | `visualization_msgs/MarkerArray`，路网节点、边、方向和不可执行区域提示 |
| `/sim/local_path` | `nav_msgs/Path`，从 TrajectoryInfos 的有效点转换，map坐标 |
| `/sim/collision_event` | 本车碰撞时间、frame、对方actor、冲量等，来自碰撞传感器 |

所有自定义状态有明确类型，不用 JSON 字符串塞满核心 ROS 接口。文件报告可使用 JSON；原业务消息不为加平台元数据而批量改类型。

## 11. S6：轨迹跟踪器与 CARLA 控制执行

实施状态（2026-09-23）：短直线、转弯和取消停稳联机验收均已通过，详见 [S6 跟踪器接入与物理闭环实施记录](../../阶段/S/S6/跟踪器接入与物理闭环实施记录.md)。

### 11.1 跟踪器实际能从轨迹取到什么

| 字段 | 当前消费要求 |
| --- | --- |
| `TrajectoryInfos.header` | 作为整条轨迹的时间和 map frame 依据；检查有效和新鲜 |
| `trajectory.points[i].pose` | 规划点位置与朝向，map坐标 |
| `trajectory.points[i].longitudinal_velocity_mps` | 当前有效目标速度字段，单位 m/s |
| `chassis_type.type` | 使用 `ChassisType.ACKERMAN`，当前消息枚举值为0，不填参数20 |
| `run_direction_type.type` | FORWARD=0；首期收到 REVERSE 或原地转向指令应停止并报不支持 |
| `destination_info.command/position` | 当前规划阶段的停车指令及目标 Pose，不能用轨迹最后一个点替代 |
| `estop_command.command` | ESTOP_COMMAND=1 必须立即进入制动处理 |
| `task_type.command` | 处理源码实际发布的取消/暂停语义；普通轨迹当前通常为 NO_COMMAND |

`kappa`、前后轮角、加速度等字段虽在 [TrajectoryPoint.msg](../../../../ws/src/messages/ld_planning_msgs/msg/TrajectoryPoint.msg) 中定义，当前发布函数未保证全部赋有效值；不能直接拿默认0作为可信前馈。内层 header 也不能替代外层 header 未经验证地使用。

局部规划存在终点后的8 m延长段。到点判定使用 `destination_info.position` 与实际位姿/速度；“跟踪到轨迹末点”可能越过真正停车点。

### 11.2 控制算法最小职责

1. 订阅轨迹、TF、odom、平台任务上下文，选择最近有效轨迹段并构造前视点。
2. 横向可用 Pure Pursuit 等轻量方法：把前视点转到后轴车体系，计算曲率与目标轮角；依据所选车辆规格、转向限幅和符号映射输出归一化 steer。低速近似映射须通过静态轮角与圆弧实验标定。
3. 纵向依据轨迹目标速度和实测速度闭环输出 throttle/brake；处理加减速限制，避免同时加油和制动。
4. 接近当前目标执行减速和停车。ESTOP、零速轨迹、空轨迹、过期轨迹、状态丢失、取消请求都清除旧油门。
5. 以实际位置、实际速度和有效目标方向判断当前阶段到达，再发 `/control_feedback`。
6. 每个新任务/场景重置完成标志、滤波和积分状态。不得把上一任务的 ARRIVE_DEST 或旧控制带入下一次。

这是用户跟踪器需要交付的内容，不是 CARLA 自动消费 `/trajectory_infos` 的能力。仿真执行层只执行明确控制，不从轨迹偷偷生成另外一条驾驶链路。

### 11.3 阶段到点与整个任务完成

工程任务可能分多段曲线执行，`destination_info.position` 是当前规划阶段目标，不应一律当作 UI 的最终 B 点。跟踪器对当前有效阶段满足停车条件后发布 ARRIVE_DEST；局部规划和 move_base 决定是否推进到下一段。

平台最终“任务成功”要求三项同时满足：真实 Action 正常成功且 `finsh=true`、当前任务没有碰撞/控制故障、车辆真值满足最终 B 点验收。不能仅收到一次 ARRIVE_DEST 就显示整任务成功。

现有 ControlFeedback 只有 header/feedback，没有 task_id/segment_id。首期通过单任务、任务边界重启跟踪器、清空状态和校验消息时间隔离旧反馈；同任务内的阶段更替必须根据真实 PlanningInput/目标变化确认。对连续同位置阶段、重复目标等歧义安排专项联调；无法可靠区分时作为明确兼容补丁处理，不能只按目标坐标相同就永远抑制新到点事件。

障碍停车不发送 ARRIVE_DEST；取消停稳后按现有契约发送 TASK_CANCELED=9，并完成 Action 取消链路。只发布该反馈不能代替取消 Action。

### 11.4 控制执行规则

执行优先级从高到低：碰撞/连接或输入故障 → 取消/重置 → 控制超时 → 当前任务有效控制。

- 无 RUNNING 许可、epoch/task不匹配、sequence倒退、非有限数值、非法挡位、未来时间戳或控制超时：拒绝驱动并记录原因。
- 正常数值做范围限制；明显异常值应报告。刹车优先时将 throttle 置0；不沿用上一次未制动油门。
- 控制超时初值0.5 s，同时检查仿真时间差和本机单调时间的接收间隔，避免仿真停止推进后失去超时检测。
- 轨迹与位姿的过期门槛也分别配置，初值0.5 s，S5 按实测规划周期验证后冻结；不能因为局部规划没更新就重复给旧轨迹刷新时间戳。
- 超时或取消制动初值 `throttle=0, brake=1, steer=0`，普通轨迹停车由跟踪器调节制动力。停车后保持制动，先不使用手刹作为控制替代。
- CARLA 连接断开时可能无法成功发送制动，必须报告“控制未送达/状态未知”；不能仅因发起制动请求就声称物理车辆已停稳。

runtime 中的核心顺序示意，非当前已实现代码：

```python
command = control_gate.latest_valid_or_brake(scene_epoch, task_id)
ego.apply_control(carla.VehicleControl(
    throttle=command.throttle, brake=command.brake,
    steer=command.steer, reverse=False,
    hand_brake=False, manual_gear_shift=False))
frame_id = world.tick()
snapshot = world.get_snapshot()
assert snapshot.frame == frame_id
publish_clock_and_state(snapshot)
record_applied_control(command, frame_id)
```

控制归一化范围和 apply_control 作用方式依据 [CARLA VehicleControl](https://carla.readthedocs.io/en/0.9.16/python_api/#carlavehiclecontrol)。正式实现需补超时、异常捕获、对象有效性和异步记录，tick只能由运行节点调用。

## 12. 仿真时序、任务状态机与重置

### 12.1 固定步长与调度

runtime 设置同步模式、固定步长0.05 s；物理子步0.01 s、最多10步，满足 `fixed_delta_seconds <= max_substep_delta_time * max_substeps`。只有一个客户端步进。[CARLA 同步与子步说明](https://carla.readthedocs.io/en/0.9.16/adv_synchrony_timestep/)

平台运行顺序定义为：处理已受理的场景操作 → 应用最新有效控制或制动 → tick → 取得并发布本帧状态 → 独立 ROS executor 处理回调、算法和控制输出 → 下一帧应用最新结果。记录“控制基于哪一帧状态、应用到哪一帧”，不要求整条 ROS2 链路在同一帧内同步完成。

墙钟节拍限制在接近20 Hz，超出预算则记录落后；不通过连续快速 tick 追赶导致算法输入和控制关系失真。CARLA 服务器异常卡顿时需要超时退出/故障处理，不能无限阻塞。

move_base 中存在等待局部结果的500 ms墙钟超时。`use_sim_time=true` 不会自动改变它。首期以接近实时运行作为约束，保留原超时并测量；如果性能无法满足，先减少绘图/点云/录包负荷，再定位调度瓶颈，需要修改算法超时语义时单列补丁和回归验证。

### 12.2 平台状态机

```mermaid
stateDiagram-v2
    [*] --> DISCONNECTED
    DISCONNECTED --> PREPARING: 连接并加载场景
    PREPARING --> EDITABLE: 地面、地图、实体和状态一致
    EDITABLE --> READY: 起点目标有效且算法就绪
    READY --> RUNNING: Action受理且控制链就绪
    RUNNING --> STOPPING: 取消或结束
    STOPPING --> FINISHED: 到点验收和Action成功
    STOPPING --> EDITABLE: 取消完成并停稳
    FINISHED --> PREPARING: 重置或重新设置
    EDITABLE --> PREPARING: 换图或摆车重置
    RUNNING --> FAULT: 故障或碰撞
    PREPARING --> FAULT: 准备失败
    FAULT --> PREPARING: 处理原因后重置
```

UI 的“已选起点/目标”和“场景已实际应用”必须分别显示。候选设置不能直接将状态改成 READY。运行时的障碍停车是 RUNNING 下的等待状态，显示原因和速度，不能伪装成任务成功。

### 12.3 开始任务的 ready 检查

- CARLA 连通、正确版本、所需 actors 存活、地面已验证。
- map_hash、坐标变换、地图服务图和 RViz 当前显示属于同一 scene_epoch。
- 本车落地停稳，无碰撞，实际后轴位置/朝向满足有效起点。
- clock已经前进，TF、odom、pose、底盘、栅格和点云连续有效，建议至少1 s稳定窗口。
- 地图服务、全局规划服务和 MoveBase Action 可用；局部规划关键输入订阅匹配。
- 跟踪器已启动并报告就绪；RUNNING前没有新轨迹时保持制动，不把“已有油门命令”作为就绪条件。
- 目标可达性检查通过，没有首期不支持的倒车、旋转或自由路径依赖。
- 日志和录包输出目录可写，已生成新的 run_id/task_id。

### 12.4 取消、摆车和场景重置的完整步骤

1. 将任务控制许可关闭，控制门保持制动，同时调用实际 Action 的 cancel。
2. 继续 tick 和发布真值，直到实际速度低于0.05 m/s并持续1 s；如果取消超时或节点失联，进入FAULT，不直接移动行驶车辆。
3. 等待原算法任务终止和跟踪器取消反馈；保存本次任务状态及实际停止结果。
4. 停止本次启动的 move_base、局部规划和跟踪器进程，清除旧轨迹、目标完成标志及控制缓存。换地图时同时停止地图服务和全局规划。
5. 按保存场景重新创建/摆放本车、障碍及本车碰撞传感器，设置零初始运动状态，仅此初始化阶段允许设置位姿/速度。
6. scene_epoch递增、task_id清空。若 world重新生成导致仿真时间回退，重新建立所有时间相关节点和TF缓存，录包切换到新运行目录。
7. 重启算法和跟踪器，发布新的上下文；等待真值、TF和地图连续一致后允许编辑或开始。

普通障碍编辑在 EDITABLE 且车已停稳时执行，不必每次重新生成整个世界；修改起点后必须清理相关算法状态。场景重置与“暂停仿真”不同，本期不提供保证原任务能继续的暂停/单步功能。

runtime 基础进程可保持运行；由待开发的进程管理模块记录本次 launch 的子进程句柄并有序停止/重启算法组。不得用 `killall ros2` 或按名称杀掉其他业务节点。

## 13. S7：RViz2 面板、障碍编辑和双端显示

实施进度（2026-09-23）：接口契约、场景状态机、CARLA 编辑后端、任务网关和 RViz2/Qt5 面板首版已完成；正式工作区三个包构建、launch 安装态解析、面板插件发现及适配层 87 项离线测试均已通过。首次联机发现的 runtime 空参数启动错误已修复并加入回归检查；CARLA 按界面端到端验收尚未完成。详见 [S7 RViz2 操作面板与场景编辑实施记录](../../阶段/S/S7/_RViz2操作面板与场景编辑实施记录.md)。

### 13.1 面板布局与控件

| 区域 | 控件与信息 | 点击后的真实行为 |
| --- | --- | --- |
| 连接与就绪 | CARLA连接、地图名、ready项目、当前错误 | 显示 `/sim/status`，不靠进程是否存在猜测就绪 |
| 地图 | 选择JSON、导入、查看校验报告 | 调 `/sim/import_map`，显示操作进度；完成后刷新地图 |
| 车辆 | 设置起点、朝向、应用、当前实际位姿 | 点选产生候选；应用调用 SetInitialPose；以回读真值为准 |
| 目标 | 选目标、有效边/节点、有效方向 | 调 SetGoal，显示吸附位置；“选目标”不自动开始行驶 |
| 障碍 | 选择模型、添加、移动、旋转、删除、应用 | 更新候选标记，应用时操作 CARLA 实体，成功后刷新实际标记 |
| 任务 | 开始、取消、重置 | 调真实后端，运行时编辑控件禁用 |
| 场景 | 保存、恢复 | 保存已应用配置、地图hash、车辆规格和障碍列表 |
| 运行显示 | 目标/实际速度、位置误差、任务阶段、停车原因 | 从真实消息和独立指标读取；未模拟字段显示N/A |
| 记录 | 当前run_id、录包状态、结果目录 | 明确是否正在记录，失败原因可见 |

UI 不显示内部服务名让操作者手动选择，也不要求操作者知道坐标取反或枚举值。技术细节写入日志、报告及本手册。

### 13.2 RViz2 实现分工

- 面板继承 `rviz_common::Panel`，用 Qt5 按钮/文件选择器、pluginlib 导出插件；安装插件XML和默认RViz配置。面板扩展点见 [RViz2 官方 Panel 定义](https://github.com/ros2/rviz/blob/humble/rviz_common/include/rviz_common/panel.hpp)。
- RViz自带位姿工具通过独立仿真话题提交候选起点和目标；障碍使用 `interactive_markers` 实现平面移动与绕z旋转。该库提供RViz交互标记和反馈通道。[官方接口](https://docs.ros.org/en/humble/p/interactive_markers/)
- UI使用异步服务future，不在Qt主线程等待CARLA或阻塞ROS executor。线程间结果通过Qt信号更新控件。
- 拖动只更新候选预览；点击“应用”或明确的拖动结束提交策略才调用后端。首期采用显式“应用”，避免每次鼠标移动都修改世界。
- 已应用障碍标记根据 `/sim/obstacles` 的真实位置刷新；候选和已应用状态用不同外观区分，失败时不留下虚假的成功图形。

### 13.3 RViz2 和 CARLA 各显示哪些内容

| 内容 | RViz2 | CARLA |
| --- | --- | --- |
| 工程路网 | 节点、边、方向、ID提示、选择高亮 | 地面上绘制节点和采样后的真实曲线 |
| 全局路径 | Path与必要曲线说明 | 转换到CARLA坐标后绘制路径 |
| 当前局部轨迹 | `/sim/local_path`，另显示目标速度 | 当前轨迹短线段，限频刷新 |
| 实际轨迹 | `/sim/actual_path` | 后轴真实经过的位置 |
| 起点/目标 | 可交互候选和有效方向箭头 | 对应位置标记及目标箭头 |
| 车辆与障碍 | 真实位姿的标记/轮廓 | 真实模型和碰撞实体 |
| 栅格、点云、TF | 调试显示可开关 | 不要求把栅格点云全部绘制到三维画面 |

显示初值：局部轨迹和实际轨迹5 Hz，静态路网加载时生成并限时刷新；实际轨迹画面只保留最近60 s或固定点数，完整历史另存文件。绘图线条离地面略抬高避免闪烁，不能改变物理路径坐标；颜色图例固定并在RViz中注明。

CARLA 的观察视角由 runtime 设置为俯视/跟车模式，世界变更后重新绑定。绘图操作只请求 runtime，不引入第二个tick调用者。

### 13.4 场景配置设计

下列是待实现的schema示例，不是可直接运行的实际业务场景。`null` 表示必须通过导入或车辆测量填入的值，保存可执行场景时不得保留必填空值。

```yaml
schema_version: 1
scene_name: business_route_ab
map:
  original_path: null
  original_sha256: null
  effective_path: null
  effective_sha256: null
  coordinate_unit: m
  anchor_map_xy: null
  import_report: null
ground:
  method: opendrive_rectangle
  xodr_path: null
  xodr_sha256: null
  edge_margin_m: 20.0
  validated_extent_xy: null
vehicle:
  blueprint_id: null
  spec_path: null
  reference_point: rear_axle_center
  initial_pose_map_xy_yaw: null
goal:
  pose_map_xy_yaw: null
  route_element_id: null
obstacles: []
simulation:
  fixed_delta_seconds: 0.05
  max_substep_delta_time: 0.01
  max_substeps: 10
  target_wall_rate_hz: 20.0
  seed: 42
control:
  forward_only: true
  max_speed_mps: 1.0
  command_timeout_sec: 0.5
  trajectory_timeout_sec: 0.5
  state_timeout_sec: 0.5
grid:
  resolution_m: 0.05
  width_cells: 600
  height_cells: 400
  origin_xy_m: [-5.0, -10.0]
acceptance:
  final_position_tolerance_m: 0.3
  final_heading_tolerance_deg: 10.0
  stopped_speed_mps: 0.05
  stopped_hold_sec: 1.0
  obstacle_clearance_m: 0.5
```

每个障碍项保存模型ID、稳定ID、实际map位姿、已验证尺寸和静止策略。CARLA actor ID会随重建变化，不作为恢复场景的稳定标识。模型版本、参数文件hash、代码版本和驱动记录在运行manifest中。

## 14. 逐阶段启动、验证与最终日常运行

### 14.1 统一启动入口的交付要求

当前 `carla_sim_adapter/launch/` 中的入口：

| launch | 启动内容 |
| --- | --- |
| `infrastructure.launch.py` | runtime、场景/任务管理、状态与障碍适配、控制门、显示和记录；不自动发导航 |
| `algorithm.launch.py` | 地图服务、route_planner、move_base、局部规划，加载原参数和仿真覆盖 |
| `simulation.launch.py` | 基础设施、算法管理、用户跟踪器、RViz2，按ready条件组织启动；是否恢复场景可配置 |

最终用户入口为工程根目录的 `start_simulation.sh`。它使用工程内固定路径和已验收默认值，自动检查依赖、启动或复用 CARLA、等待服务端、加载业务 OpenDRIVE 场地、加载 ROS2 环境，并通过 `simulation.launch.py` 启动算法、跟踪控制器和 RViz2。配套 `stop_simulation.sh` 只停止该入口记录的进程。完整说明见 [一键启动与停止使用说明](../../../外环/使用指南/一键启动与停止使用说明.md)。

Python适配进程固定使用可同时导入 carla/rclpy 的工程解释器；构建 ament_python 时仍须确认脚本 shebang 和运行环境，不能只激活 venv 就假定 colcon 生成入口自动使用该解释器。

面向最终用户的零参数启动命令为：

```bash
cd /home/leador/planning_sim
./start_simulation.sh
```

### 14.2 S3：先证明车可以在场地中运动

前置：CARLA窗口和Python API已通；实际路网范围已知；场地生成器已实现。

操作：生成平地并验证落地 → 创建车辆/碰撞传感器 → 应用车辆规格 → 用受限控制脉冲依次直行、左转、右转和制动 → 保存真值 → 重置。

控制脉冲工具是独立验收模式，由控制门互斥授权；不与任务跟踪器同时写车辆控制。该模式只是执行器调试，不能用它完成A→B规划验收。

通过：轮胎接触地面、位置连续变化、转向与ROS符号一致、制动停稳、碰撞传感器有效。此阶段失败先处理地面、模型和执行器，暂不启动算法。

### 14.3 S4：证明输入适配正确

```bash
ros2 topic hz /chassis/odom
ros2 topic hz /occupancy_grid
ros2 topic echo /pose --once
ros2 topic echo /chassis_info --once
ros2 topic info /segmented_cloud_pure --verbose
ros2 run tf2_ros tf2_echo map base_link --ros-args -p use_sim_time:=true
```

在停止、直行、左右转时分别检查数据。前/左/右各放一个已知障碍，通过RViz核对栅格和点云方向；删除后检查输入清空。用导出的frame/time日志检查同帧关联和消息年龄。

通过：TF/odom/pose一致、m/s与km/h转换正确、左右转预测一致、空地图仍周期发布、实体与算法障碍一致、QoS匹配。此时可以生成 `state_adaptation_acceptance.json`。

### 14.4 S5：证明现有算法链路真实工作

启动算法组，检查：

```bash
ros2 service list -t
ros2 action list -t
ros2 service call /callroutemap route_map_srvs/srv/GetRouteMap \
  '{responsetype: 0, shpfiledir: ""}'
ros2 topic echo /json_route_map --once
ros2 topic info /local_planner/planning_input --verbose
ros2 topic echo /local_planner/planning_result --once
ros2 topic echo /trajectory_infos --once
```

由面板或待开发CLI选取实际路网中的起终点。调试时也可用 `ros2 action send_goal /move_base_action move_base_msgs/action/MoveBase ... --feedback`，但goal YAML必须从本次有效场景生成，不复制任意示例坐标。

通过：真实路网服务和全局规划被调用；全局路径包含转弯；局部轨迹连续有效；反馈回到move_base。对于零速轨迹必须能解释是等待、定位、栅格过期、障碍还是急停。

### 14.5 S6：证明轨迹真正控制了车辆

实施进度（2026-09-23）：轻量 Pure Pursuit＋PI 跟踪器已完成，短直线、转弯和取消停稳的 CARLA 联机验收全部通过；证据、参数与复现步骤见 [S6 跟踪器接入与物理闭环实施记录](../../阶段/S/S6/跟踪器接入与物理闭环实施记录.md)。

接用户跟踪器，先选业务路网中的短直线，再选宽缓转弯A→B，限速1 m/s。同步记录trajectory、控制请求、实际执行控制和车辆真值，核对因果关系。

通过：实际位置随物理控制推进，轨迹跟踪误差可测，接近目标减速，实际到点停稳，阶段反馈和最终Action成功一致。无Autopilot、无运动中位姿/速度强设、无碰撞。达到稳定结果后可在不超过2 m/s范围扩展，重新冻结验收配置。

### 14.6 S7～S8：完全通过界面操作

从关闭的初始状态启动平台，通过RViz面板加载业务JSON、设置车、设置目标、保存场景，完成一次A→B。取消并停稳，重置后通过面板放置障碍，再保存第二个场景并执行停车验证。

验收必须覆盖：换图失败信息、离网选点拒绝、不合法朝向提示、障碍创建失败恢复、运行中禁止编辑、取消后再摆车、重复加载场景。最后分别从保存场景重置并连续执行3次，不能依赖开发者手动修复中间状态。

S8 还必须核对以下交付体验：导入后的路网使用规划器同源的稠密曲线并完整显示
所有可规划中心线；全局路径为蓝色、滚动局部路径为粉色、实际轨迹为绿色。点击
开始后，面板按真实事件依次显示“任务已受理、全局规划中、等待首帧局部轨迹、
控制器已接管、车辆运行中、已到达目标”，失败和取消使用独立终态，并显示当前
阶段等待秒数。规划或接管期间车辆未立即移动时，不能只留下无法解释的
`RUNNING`。

### 14.7 日常运行顺序

1. 在工程根目录执行零参数入口 `./start_simulation.sh`；用户不手工 source 环境、
   设置参数或分别启动 CARLA、算法、控制器和 RViz2。
2. 等一键入口报告 CARLA、真值、地图、算法和跟踪器全部 ready。
3. 加载已保存场景或选择实际 JSON，必要时设置车、目标和障碍并应用。
4. 点击开始，根据面板阶段提示观察规划、控制接管、车辆运行和任务结果。
5. 取消或结束后等待车辆实际停稳，再编辑、重置或开始下一任务。
6. 结束时在启动终端按 `Ctrl+C`，或执行 `./stop_simulation.sh`。停止入口只处理本次
   启动所管理的进程；复用的外部 CARLA 不由它关闭。
7. 本次基础会话日志位于 `log/startup-YYYYmmdd-HHMMSS/`；每个任务的数据由S8
   记录器写入该会话的 `tasks/<task_id>/`。

仅恢复运行节点实际修改的仿真设置。重新生成world后不能把旧世界actor引用或无效设置对象强行恢复到新world。

## 15. 记录、指标与故障定位

### 15.1 客户运行日志与研发证据分层

```text
log/startup-YYYYmmdd-HHMMSS/
  one-click-launch.log          一键入口及全部组件控制台输出
  carla-server.log              本入口自行启动CARLA时的服务端日志
  world.json                    物理场地、地图名和文件摘要
  ros-log/                      ROS2 launch与节点日志
  glog/                         原规划节点及相关组件日志
  tasks/                        S8记录器按任务开始创建；待CARLA联机复核
    <task_id>/
      manifest.json             版本、地图/场景/参数hash和会话关联
      scene.yaml                本任务实际起终点、车辆和障碍
      task_events.jsonl         受理、阶段切换、取消和结果
      frame_state.csv           仿真/单调时间、真值与控制关联
      trajectory_samples/       全局、局部时间序列和实际轨迹
      rosbag/                   本任务ROS2消息（按最终保留策略）
      metrics.json              跟踪、到点、净距、延迟和资源指标
      result.md                 通过/失败及首个原因

runs/<stage>/                   研发、调试、构建和阶段验收证据
ws/log/                         Colcon构建、测试等工作区工具日志
```

基础会话日志已经改为写入 `log/startup-*`，历史 `runs/s8/startup-*` 不迁移。
`tasks/<task_id>/` 及其中的结构化轨迹/控制数据已于2026-09-28完成第一批实现和
离线验证，仍需正式工作区重建、CARLA联机及rosbag回放复核；在这些复核通过前，
不能把现有普通文本日志当作已通过的完整逐任务归档。

任务 manifest 至少包括所属 startup 会话、CARLA服务端/Python版本、ROS包版本、
代码提交或文件摘要、GPU驱动、车辆规格、地面hash、原始/有效JSONhash、坐标变换、
实际参数、随机种子。未提供实际版本的项目不能填虚构值。

### 15.2 rosbag2 录制清单

```text
/clock /tf /tf_static
/chassis/odom /pose /chassis_info /occupancy_grid /segmented_cloud_pure
/locate_type /chassis/state /up_control_stop /up_control_stop_all /trouble/diagnose
/json_route_map /global_route_path /move_base/GlobalPlanner/plan
/local_planner/planning_input /local_planner/decider_output /local_planner/planning_result
/trajectory_infos /control_feedback
/sim/control_cmd /sim/applied_control /sim/task_context /sim/status
/sim/obstacles /sim/actual_path /sim/collision_event /sim/operation_status
```

本节录包和逐任务结构化文件已进入S8第一批实现；任务入口另外记录Action请求、
UUID、反馈、取消和最终结果，不能假定服务或Action调用自动完整录进普通话题bag。
静态TF录制显式验证transient_local QoS和回放可见性；在READY后、发任务前开始
录制。仿真时间回退时切换新bag，避免同一次记录混合两个时间纪元。

显示和记录采用限长队列；写盘慢不能阻塞tick。记录队列溢出必须计数并让验收知道数据不完整。先录1分钟检查吞吐和文件增长，再测10分钟，用实测速率确定磁盘预算及保留策略。

### 15.3 指标怎么计算

- **实际轨迹：** 每帧后轴中心真值，保留原始时间戳；RViz显示可以降采样，验收记录不能只取画面采样。
- **横向误差：** 将该帧实际位置投影到当时有效的局部轨迹线段，不投影到未来重规划结果或整条无限历史路径；记录有效样本数、均值、P95、最大值。
- **最终到点：** 后轴到任务最终目标位置的距离、与有效目标方向的角度误差、实测速度及持续停稳时间。
- **障碍净距：** 车体轮廓与实体障碍投影轮廓的最短距离，不使用中心点距离；独立于规划器自己报告的障碍距离。
- **链路延迟：** 记录状态帧发布时间、局部规划compute_stamp/sequence、轨迹接收、控制生成/接收/执行帧、首次制动及实际停稳；仿真时差与单调墙钟时差分别统计。
- **实时因子：** 仿真经过时间/墙钟经过时间；另记tick帧耗时P95、CPU/RAM/GPU/显存峰值。画面FPS不等于物理步频。
- **成功归因：** 障碍停车必须由算法零速/停车结果→跟踪器制动引起。若只因控制门超时兜底而停住，本次算法障碍停车验收失败。

### 15.4 故障定位表

| 现象 | 首先检查 | 定位方向 |
| --- | --- | --- |
| CARLA窗口起不来 | S0日志、nvidia-smi、桌面会话、渲染错误 | 环境/驱动，先别改算法 |
| import carla/rclpy失败 | 运行解释器、venv系统包、wheel版本 | Python环境，不复制其他版本二进制 |
| 编译缺包 | 首个失败包、package.xml与CMake、colcon清单 | 缺包或声明不全 |
| 地图服务存在但图为空 | last_map_path、真实文件、导入报告、服务响应 | 服务存在不代表加载成功 |
| RViz新图但算法旧图 | map_hash、算法进程、地图服务内容 | 换图事务不完整 |
| 车辆落下去/穿地 | 地面网格范围、轮胎高度、地面碰撞 | 路网绘线不提供物理地面 |
| 在RViz摆车但CARLA不动 | SetInitialPose操作状态、runtime队列、epoch | 未执行实体操作或请求被拒绝 |
| 起点总回到旧位置 | TF发布源、actual pose、旧算法缓存 | Action.start不是实际摆车接口 |
| 全局规划离网 | 有效边、坐标单位、变换、当前TF、阈值 | 选点/坐标错误 |
| 要求 `/callfreepath` | JSON业务类型、实际请求分支 | 首期能力外的自由规划依赖 |
| 有pose却不规划 | TF、use_sim_time、x_dev语义 | 定位依赖未满足 |
| 轨迹一直零速 | PlanningResult.error_code、栅格年龄、急停/底盘模式 | 从源头查停车原因，不强塞非零速度 |
| 左转变右转 | CARLA控制、轮角、ROS yaw、ChassisInfo消费 | 坐标/单位/符号冲突 |
| 障碍可见但算法不停 | 实体几何、栅格100值、点云点数、外参、同帧关系 | 显示与算法输入不同步 |
| RViz有障碍但CARLA没有 | 操作状态、blueprint、spawn失败 | 标记误当实体 |
| 有控制但车不动 | applied_control、控制许可、刹车、前进挡、物理启用 | 控制被拒绝或执行配置错误 |
| 越过目标 | destination_info、8m延长段、速度闭环、制动能力 | 错用轨迹末点或停车逻辑失效 |
| 车停了任务不结束 | 当前阶段目标、反馈、PlanningResult、Action结果 | 完成反馈链未闭合 |
| 第二次任务立即成功 | 旧ARRIVE_DEST、epoch、跟踪器完成标志 | 重置隔离失败 |
| 地图/轨迹镜像错位 | map↔CARLA变换是否共享、actor外参 | 禁止各模块自行取反 |
| 运行卡顿或500ms超时 | tick耗时、点云/绘图量、日志写盘、CPU | 保持物理步长，先降低非物理负载 |

## 16. 验收矩阵与交付清单

### 16.1 可执行验收用例

| 编号 | 用例 | 通过条件 |
| --- | --- | --- |
| T01 | 环境和构建 | S0/S1通过，版本和补丁可复现 |
| T02 | 导入实际JSON | 原文件保留，报告完整，算法与两端显示同一有效路网 |
| T03 | 场地物理验证 | 指定点落地稳定，跨网格行驶正常，没有测试区内未建模障碍 |
| T04 | 坐标/状态 | 三个非共线点、前左右障碍与转向检查通过，速度单位正确 |
| T05 | UI设置车和目标 | 应用后CARLA实际位姿与TF一致；非法位置/方向有明确提示 |
| T06 | UI障碍编辑 | 新增、移动、旋转、删除同时影响实体、真实列表、栅格和点云 |
| T07 | 真实规划 | 含转弯全局路径，原决策/局部链路连续工作，无预制结果替代 |
| T08 | A→B | 真实行驶、到点停稳、阶段反馈与最终Action结果一致，无碰撞 |
| T09 | 静态障碍停车 | 能追踪算法停车→控制制动→实际停稳，净距满足要求，无误报到点 |
| T10 | 取消/重置 | 取消后先实际停稳再可编辑；新任务不受旧轨迹/控制/反馈污染 |
| T11 | 输入/控制过期 | 缺失或过期被发现，执行门不沿用旧油门，原因和实际执行可查 |
| T12 | 重复与性能 | 两场景分别重置连续成功3次；完整闭环至少10分钟资源记录 |
| T13 | 一键启动与日志分层 | 从关闭状态零参数启动全部组件；新会话只写 `log/startup-*`，`runs/` 不产生客户运行目录，基础日志齐全 |
| T14 | 任务阶段与规划显示 | 规划/接管等待阶段及秒数可见；路网曲线完整，全局蓝、局部粉、实际绿，局部停止刷新有原因 |
| T15 | 逐任务归档 | 每个 `task_id` 有独立目录，可关联启动会话并保存请求、三类路径、控制、事件和结果；回放抽查可读 |

T11 是实现验证，不增加用户未要求的运行时故障注入面板。通过受控测试停止对应发布者或使用测试输入验证即可；不把这些调试输入用于正常场景验收。

### 16.2 量化门槛

| 指标 | 首期门槛或记录要求 |
| --- | --- |
| 速度 | 首次1 m/s，验证范围最高2 m/s |
| 最终位置 | 后轴中心距目标≤0.3 m；与源码当前有效停车阈值取更严格者 |
| 最终航向 | 相对路网有效目标方向≤10°；不考核未支持的任意鼠标目标朝向 |
| 停稳 | 实测速度绝对值≤0.05 m/s持续1 s；原算法更严格完成门槛仍须满足 |
| 横向误差 | 记录均值/P95/最大；初始检查门槛最大≤0.5 m，超标分析路径可行性和控制误差 |
| 障碍净距 | 车体与障碍边界≥0.5 m，并满足实际参数中更大的停车间距；无碰撞 |
| 状态频率 | TF/odom20 Hz，栅格/点云10 Hz初值；记录实际频率和输入年龄 |
| 实时性 | 尽量接近实时因子1，报告实测；不能持续触发算法超时或控制过期 |
| 重复性 | A→B与障碍场景各3次连续成功，固定场景/参数/版本 |
| 证据完整 | 每个纳入验收的任务有manifest、任务事件、bag、真值、执行控制、指标和首个失败原因；普通文本日志不能替代轨迹记录 |

障碍放置距离须大于实测制动距离＋链路延迟行驶距离＋车辆前悬及安全余量。最初从低速、远距离静态障碍开始，不能把物理上无法停下的突现近障碍作为首个验收场景。

### 16.3 必交付文件

- [ ] 三个仿真包及其安装/launch/RViz配置，用户跟踪器接入说明。
- [ ] 原工程独立构建副本、最小补丁、依赖与软件版本清单。
- [ ] 业务JSON原件及有效副本、导入报告、坐标变换、平地定义及验证记录。
- [ ] 所选车辆和障碍模型清单、物理尺寸、参考点外参、转向校验记录。
- [ ] 无障碍A→B和静态障碍两个可恢复场景文件。
- [ ] topic/service/action契约、QoS、频率、异常处理与责任说明。
- [ ] 零参数启动/停止脚本、`log/startup-*` 日志目录说明和任务阶段状态说明。
- [ ] 按 `task_id` 组织的逐任务记录器、目录契约及至少一组回放抽查结果。
- [ ] 两场景各3次结果及10分钟完整闭环性能记录。
- [ ] 可按步骤执行的安装、启动、操作、取消重置、录包回看和故障定位说明。

## 17. 工作分解、单人估算与关键路径

### 17.1 估算假设

以下是设计阶段的工程估算，不是实测工时或固定交付承诺。按1名熟悉ROS2/C++、能编写Python、需要熟悉CARLA和RViz插件的工程师，1人日约8小时有效工作估算。用户未补充实际熟练度，因此该假设明确列出；若人员对ROS2或C++也需从头学习，另行增加学习时间。

首批实际JSON属于现有解析器可兼容的业务格式，能够选出阿克曼前进可行路线；平坦网格候选在S3可通过；未包含大规模算法修复、地图重绘、UE资产开发、实车标定和长期主机访问等待。用户跟踪器开发单列。

### 17.2 工作量表

| 工作包 | 主要产出 | 基础人日区间 |
| --- | --- | --- |
| W01 环境与CARLA冒烟 | 软件、版本、图形/API验证 | 2～3 |
| W02 工程编译与依赖修正 | 原节点、消息、补丁与构建记录 | 3～6 |
| W03 实际路网导入 | 校验、业务属性、坐标、地图服务集成 | 3～5 |
| W04 平地和模型 | 地面生成验证、车/障碍规格 | 2～4 |
| W05 运行与状态适配 | 单tick、clock、TF、odom、定位和底盘 | 4～6 |
| W06 障碍真值适配 | 实体管理、局部栅格、点云一致性 | 3～5 |
| W07 原算法链路 | 全局任务、决策、局部轨迹与参数联调 | 3～5 |
| W08 控制执行与跟踪器接入 | 控制契约、执行门、取消、到点联调 | 2～4 |
| W09 RViz面板和编辑 | 加载、摆车选点、障碍编辑、状态与场景保存 | 5～8 |
| W10 显示与记录 | 双端轨迹、bag、指标、运行manifest | 2～4 |
| W11 场景回归与交付 | 端到端验收、重复运行、性能和操作手册补录 | 4～6 |
| **平台基础合计** | **不含跟踪器本体开发** | **33～56** |
| 联调不确定性预留 | 按基础约25%取整，用于已列风险 | **9～14** |
| **平台计划区间** | **基础＋预留** | **42～70** |
| 用户跟踪器本体 | 轨迹消费、横纵向控制、停稳反馈和自身调试；已有成熟实现则重估 | **另计6～12** |

按每周5个有效工作日，平台约8.4～14周。如果同一个人还从零完成跟踪器，合计约48～82人日，即9.6～16.4周；主机访问、文件等待和非项目工作不包含在内。不要把“单车”误解为只需几个脚本：本次明确包含原工程编译、自定义接口、物理地面、交互面板和可复现验收。

### 17.3 关键路径与重新估算点

关键路径：S0 → S1 → 实际JSON确认 → 平地验证 → 真值输入 → 真实算法轨迹 → 用户跟踪器接入 → 全界面流程 → 重复验收。

| 风险 | 应最早在哪发现 | 对排期的处理 |
| --- | --- | --- |
| 实际JSON格式/坐标/曲线语义不同 | S2 | 列出转换规则和额外字段，重估W03，不靠猜测坐标继续 |
| 业务路线不适合阿克曼 | S2/S5 | 提供不可行边/转弯证据，另列地图或算法调整，不能改验收车为差速 |
| 平坦网格尺寸/碰撞问题 | S3 | 优先做候选验证；若需UE资产，重新定义依赖和W04 |
| 原代码编译或运行缺陷超出元数据 | S1/S5 | 分离环境/兼容/算法故障，按修复范围新增工作 |
| 跟踪器输出仍是速度/轮角 | 接口冻结时 | 明确转换责任，补纵向闭环与归一化转向，不重复计入执行器 |
| ROS墙钟超时与仿真负载冲突 | S4/S5 | 先降非关键负载；必要的超时改造单列 |
| 旧反馈污染新任务/阶段 | S6 | 优先做任务隔离；若现有消息无法表达需明确兼容补丁 |

在S1编译通过、S2实际文件审计、S3物理地面验证、S6首次闭环四个节点更新估算。首次性能结果出来前，不承诺更大地图、更高车速或多车能力。

## 18. 下一步执行清单与待补数据

### 18.1 从本手册开始的顺序

1. 将实际业务JSON放入可读取目录，执行导入审计，保存原文件摘要；这不要求马上启动整个系统。
2. 在目标Ubuntu记录S0环境并完成CARLA窗口/API验证。
3. 按S1准备构建副本，闭合主链路依赖和编译，冻结补丁。
4. 用实际路网范围验证平地生成、所选车辆落地和控制脉冲。
5. 实现第8、10、12节后端契约，完成状态、障碍和控制执行验收。
6. 按S5、S6跑通真实规划与物理闭环，再完成S7界面操作和S8重复验收。

### 18.2 实施前后需要补入的事实

| 数据 | 获取方式 | 影响阶段 |
| --- | --- | --- |
| 实际业务JSON及坐标来源 | 用户提供路径/文件；程序解析范围、结构和业务属性；坐标来源无法从文件判定时再询问 | S2 |
| 目标主机环境 | 在目标机运行S0命令，不凭当前Windows环境判断 | S0 |
| 用户跟踪器接口和成熟度 | 阅读实际代码/消息，核对第11节职责 | S6与工时更新 |
| 可用车辆与障碍模型 | 查询目标CARLA蓝图库，逐模型做尺寸和碰撞验证 | S3/S4 |
| 地面覆盖尺寸与性能 | 根据实际JSON生成并实测 | S3 |
| 速度、转角、时延与停车能力 | 直行/圆弧/制动和完整闭环记录 | S4～S6 |

文档编写阶段不以这些待补事实为理由推迟完整设计；但实际执行对应阶段时，缺少必要输入就不能把该阶段标记完成。

## 19. 依据与维护说明

### 19.1 当前工程依据

| 依据 | 核实内容 |
| --- | --- |
| [map_server.cpp](../../../../ws/src/route_map_server/src/map_server.cpp) | 地图绝对路径、last_map参数、服务请求字段未用于任意文件导入、地图发布 |
| [map_parser.cpp](../../../../ws/src/route_map_server/src/map_parser.cpp) | JSON几何、业务属性、坐标、Bezier处理 |
| [route_planner.cpp](../../../../ws/src/global_path_planner/route_planner/src/route_planner.cpp) | 节点/边定位、投影拆边、离网错误、阿克曼方向约束 |
| [route_planner_config.cpp](../../../../ws/src/global_path_planner/route_planner/src/route_planner_config.cpp) | 离网门槛与底盘/方向参数 |
| [move_base.cpp](../../../../ws/src/move_base/src/move_base.cpp) | 真实TF作为起点、Action、全局/局部消息、500ms等待、控制类型默认值 |
| [local_path_planner.cpp](../../../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp) | 真值输入、停车条件、轨迹发布、8m延长段、转角消费、控制反馈 |
| [TrajectoryInfos.msg](../../../../ws/src/messages/ld_planning_msgs/msg/TrajectoryInfos.msg) | 跟踪器输入结构 |
| [ControlFeedback.msg](../../../../ws/src/messages/ld_control_feedback_msgs/msg/ControlFeedback.msg) | 阶段到点/取消反馈，无任务ID |
| [VehicleControl.msg](../../../../ws/src/messages/sta_control_msgs/msg/VehicleControl.msg) | 既有字段和CARLA归一化控制语义不同 |

这些结论来自当前工作区静态检查，不代表在目标主机运行验证通过。源码变更后重新核对行文和接口表，不把文档当成替代实现的真相来源。

### 19.2 官方资料入口

- [CARLA 0.9.16发布包](https://github.com/carla-simulator/carla/releases/tag/0.9.16)、[安装说明](https://carla.readthedocs.io/en/0.9.16/start_quickstart/)、[Python包](https://pypi.org/project/carla/0.9.16/)。
- [CARLA Python API](https://carla.readthedocs.io/en/0.9.16/python_api/)、[实体与蓝图](https://carla.readthedocs.io/en/0.9.16/core_actors/)、[渲染设置](https://carla.readthedocs.io/en/0.9.16/adv_rendering_options/)。
- [CARLA OpenDRIVE网格生成](https://carla.readthedocs.io/en/0.9.16/adv_opendrive/)、[同步与物理子步](https://carla.readthedocs.io/en/0.9.16/adv_synchrony_timestep/)。
- [ROS2 Humble安装](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debs.html)、[官方安装文档源码](https://github.com/ros2/ros2_documentation/tree/humble/source/Installation)。
- [RViz2 Panel扩展定义](https://github.com/ros2/rviz/blob/humble/rviz_common/include/rviz_common/panel.hpp)、[Interactive Markers](https://docs.ros.org/en/humble/p/interactive_markers/)。

后续每通过一个实施阶段，补录实际命令、版本、配置值、运行输出与失败修复，并把对应“待开发/待实测”更新为实际状态。保留需求范围和验收标准的变更记录，防止为通过测试静默缩小交付内容。
