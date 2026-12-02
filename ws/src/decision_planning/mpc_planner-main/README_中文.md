# MPC 运动规划器

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)

本工程实现了基于 ROS/ROS2 C++ 的模型预测控制（MPC），用于 2D 动态环境中的移动机器人运动规划。完整的 VSCode Docker 开发环境请访问 [mpc_planner_ws](https://github.com/tud-amr/mpc_planner_ws)。

---

## 论文引用

**期刊论文：** O. de Groot, L. Ferranti, D. M. Gavrila, and J. Alonso-Mora, *Topology-Driven Parallel Trajectory Optimization in Dynamic Environments.* **IEEE Transactions on Robotics (T-RO)**, 2024. [链接](https://doi.org/10.1109/TRO.2024.3475047)

**会议论文：** O. de Groot, L. Ferranti, D. M. Gavrila, and J. Alonso-Mora, *Globally Guided Trajectory Optimization in Dynamic Environments.* **IEEE International Conference on Robotics and Automation (ICRA)**, 2023. [链接](https://doi.org/10.1109/ICRA48891.2023.10160379)

本工程包含 **T-MPC++（拓扑驱动 MPC）** 的实现，它并行计算多条不同的轨迹，每条轨迹以不同方式穿越动态障碍物。

> **更新：** 本工程还包含 **SH-MPC（安全地平线 MPC）** 的实现，用于处理障碍物运动预测中的非高斯不确定性。参见 [scenario_module](https://github.com/oscardegroot/scenario_module)。

---

## 目录

1. [功能特性](#功能特性)
2. [安装](#安装)
3. [使用](#使用)
4. [配置](#配置)
5. [示例](#示例)
6. [许可证](#许可证)
7. [引用](#引用)
8. [编译与部署](#编译与部署)

---

## 功能特性

本工程是面向 2D 动态环境移动机器人导航的运动规划器，具有以下特性：

- **模块化** - 代价和约束组件均为模块化设计，支持功能堆叠。
- **机器人无关** - ROS 中的机器人功能封装了底层 C++ 规划器，支持自定义控制循环、输入输出话题和可视化。
- **ROS/ROS2 兼容** - ROS 功能封装在 `ros_tools` 中，同时支持 ROS 和 ROS2。
- **计算效率高** - 支持动态和静态障碍物避障的实时控制频率约 20~30 Hz

MPC 求解器支持商业版 **Forces Pro** 和开源版 **Acados**，两者可一键切换。求解器通过 Python 生成 C++ 代码。

### 已实现的 MPC 模块

- **参考路径跟踪代价** - 跟踪 2D 路径
  - 模型预测轮廓控制（MPCC）
  - 曲率感知 MPC（CA-MPC）
- **目标跟踪代价** - 跟踪用户指定的目标位置
- **状态/输入惩罚** - 限制控制输入和跟踪参考值
- **动态障碍物避障约束** - 避让人
  - 椭圆约束
  - 线性化约束
- **机会约束障碍物避障** - 考虑人未来运动的不确定性
  - 高斯预测（CC-MPC）
  - 高斯混合预测（Safe Horizon MPC）
- **静态障碍物避障约束** - 避让环境中静止障碍物

---

## 安装

推荐使用官方提供的完整 VSCode Docker 开发环境：[mpc_planner_ws](https://github.com/tud-amr/mpc_planner_ws)

> **注意：** 虽然同时支持 Forces Pro 和 Acados，但论文结果使用 Forces Pro。
> **注意：** 使用 Docker 中的 Forces Pro 需要浮动许可证。

以下为手动安装步骤。

---

### 步骤 1：克隆仓库

在 ROS/ROS2 工作空间 `ws/src` 中克隆以下仓库：

```bash
# 规划器核心
git clone https://github.com/tud-amr/mpc_planner.git
git clone https://github.com/oscardegroot/ros_tools.git

# T-MPC 依赖
git clone https://github.com/tud-amr/guidance_planner.git
git clone https://github.com/oscardegroot/DecompUtil.git

# 行人仿真器
git clone https://github.com/oscardegroot/pedestrian_simulator.git
git clone https://github.com/oscardegroot/pedsim_original.git
git clone https://github.com/oscardegroot/asr_rapidxml.git

# 其他仿真包
git clone https://github.com/oscardegroot/roadmap.git
git clone https://github.com/oscardegroot/jackal_simulator.git
```

---

### 步骤 2：切换 ROS 版本

ROS1（Noetic）或 ROS2（Foxy/Humble），选择一个：

```bash
# ROS1
cd mpc_planner && python3 switch_to_ros.py 1 && cd ..
cd ros_tools && python3 switch_to_ros.py 1 && cd ..
cd guidance_planner && python3 switch_to_ros.py 1 && cd ..
cd pedestrian_simulator && python3 switch_to_ros.py 1 && cd ..

# ROS1 专用
cd asr_rapidxml && git checkout ros1 && cd ..
```

---

### 步骤 3：安装依赖

```bash
cd ~/catkin_ws
rosdep install -y -r --from-paths src --ignore-src --rosdistro noetic
```

---

### 步骤 4：安装求解器

#### Python 环境

```bash
# Conda 方式（推荐）
cd mpc_planner
conda create -n mpc_planner --file requirements.txt
conda activate mpc_planner

# 或 pip 方式
pip3 install casadi numpy scipy matplotlib pyyaml
```

#### Acados（开源）

```bash
# 克隆并编译
git clone https://github.com/acados/acados.git
cd acados
git submodule update --recursive --init
mkdir -p build && cd build
cmake -DACADOS_SILENT=ON ..
make install -j4

# 链接到 Python 环境
pip install -e <path_to_acados>/interfaces/acados_template

# 添加环境变量
echo 'export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:<path_to_acados>/lib"' >> ~/.bashrc
echo 'export ACADOS_SOURCE_DIR="<path_to_acados>"' >> ~/.bashrc
```

#### Forces Pro（商业）

访问 [my.embotech.com](https://my.embotech.com) 下载客户端，保存到 `~/forces_pro_client/`。

---

### 步骤 5：生成求解器

在 `settings.yaml` 中选择求解器后，生成求解器：

```bash
# 生成 Jackal 仿真求解器
cd mpc_planner/mpc_planner_jackalsimulator/scripts
python3 generate_jackalsimulator_solver.py
```

---

### 步骤 6：编译

```bash
cd ~/catkin_ws
source /opt/ros/noetic/setup.bash

# Release 模式（推荐用于运行）
catkin config --cmake-args -DCMAKE_BUILD_TYPE=Release
catkin build mpc_planner_jackalsimulator
```

---

## 使用

每个机器人类型有独立的包（`mpc_planner_<system>`），包含：

- 主程序文件（`src/mpc_planner_<system>.cpp`）
- 配置文件（`config/settings.yaml`）
- 启动文件（`launch/ros1_<system>.launch`）
- 求解器定义脚本（`scripts/generate_<system>_solver.py`）

启动：

```bash
roslaunch mpc_planner_jackalsimulator ros1_jackalsimulator.launch
```

---

## 配置

MPC 问题在求解器定义脚本中配置。关键参数：

| 参数 | 说明 |
|------|------|
| `N` | 预测步数 |
| `integrator_step` | 积分步长 [s] |
| `n_discs` | 碰撞圆盘数量 |
| `solver_settings/solver` | 求解器：acados 或 forces |
| `control_frequency` | 控制频率 [Hz] |
| `max_obstacles` | 最大动态障碍物数量 |
| `t-mpc/use_t-mpc++` | 启用 T-MPC++ |
| `weights/` | 代价权重，可通过 rqt_reconfigure 在线调整 |

---

## 示例

详见 [mpc_planner_jackalsimulator](mpc_planner_jackalsimulator/) 包，包含：
- [C++ 主程序](mpc_planner_jackalsimulator/src/ros1_jackalsimulator.cpp)
- [Python 求解器生成](mpc_planner_jackalsimulator/scripts/generate_jackalsimulator_solver.py)
- [参数配置](mpc_planner_jackalsimulator/config/settings.yaml)
- [启动文件](mpc_planner_jackalsimulator/launch/ros1_jackalsimulator.launch)

---

## 许可证

Apache 2.0 许可证

---

## 引用

本工程由代尔夫特理工大学认知机器人组开发。

如果您使用了本工程，请引用：

- [1] O. de Groot et al., *Topology-Driven Parallel Trajectory Optimization in Dynamic Environments.* **IEEE T-RO** 2024.
- [2] O. de Groot et al., *Scenario-Based Trajectory Optimization with Bounded Probability of Collision.* **IJRR** 2024.

---

## 编译与部署

### 一、系统要求

| 项目 | 要求 |
|------|------|
| 操作系统 | Ubuntu 20.04 |
| ROS | Noetic |
| Python | 3.8+ |
| CMake | ≥ 3.8 |
| C++ | C++17 |

### 二、完整编译步骤

```bash
# 1. 克隆代码
mkdir -p ~/catkin_ws/src && cd ~/catkin_ws/src
git clone https://github.com/tud-amr/mpc_planner.git
git clone https://github.com/oscardegroot/ros_tools.git
git clone https://github.com/tud-amr/guidance_planner.git
git clone https://github.com/oscardegroot/DecompUtil.git

# 2. 切换 ROS1
cd mpc_planner && python3 switch_to_ros.py 1 && cd ..
cd ros_tools && python3 switch_to_ros.py 1 && cd ..
cd guidance_planner && python3 switch_to_ros.py 1 && cd ..

# 3. 安装 Python 依赖
pip3 install casadi numpy scipy matplotlib pyyaml

# 4. 安装 Acados
cd ~
git clone https://github.com/acados/acados.git
cd acados && git submodule update --recursive --init
mkdir build && cd build && cmake -DACADOS_SILENT=ON .. && make install -j4
pip install -e ~/acados/interfaces/acados_template
echo 'export ACADOS_SOURCE_DIR="$HOME/acados"' >> ~/.bashrc
echo 'export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$HOME/acados/lib"' >> ~/.bashrc

# 5. 安装 ROS 依赖
cd ~/catkin_ws
rosdep install -y -r --from-paths src --ignore-src --rosdistro noetic

# 6. 生成求解器
cd src/mpc_planner/mpc_planner_jackalsimulator/scripts
python3 generate_jackalsimulator_solver.py

# 7. 编译
cd ~/catkin_ws
source /opt/ros/noetic/setup.bash
catkin config --cmake-args -DCMAKE_BUILD_TYPE=Release
catkin build
```

### 三、运行

```bash
source ~/catkin_ws/devel/setup.bash
roslaunch mpc_planner_jackalsimulator ros1_jackalsimulator.launch
```

### 四、调试工具

```bash
# 在线调参（RQT）
rosrun rqt_reconfigure rqt_reconfigure

# RViz 可视化
rviz -d ~/catkin_ws/src/mpc_planner/mpc_planner_jackalsimulator/rviz/test.rviz
```

### 五、不同机器人配置

| 机器人 | 命令 |
|--------|------|
| Jackal 仿真 | `roslaunch mpc_planner_jackalsimulator ros1_jackalsimulator.launch` |
| Jackal 实物 | `roslaunch mpc_planner_jackal ros1_jackal.launch` |
| Dingo 仿真 | `roslaunch mpc_planner_dingo ros1_dingo.launch` |

### 六、修改配置后重新编译

| 修改类型 | 操作 |
|---------|------|
| 权重参数 | 直接重启，无需重新编译 |
| `N`、`integrator_step`、`n_discs` | 重新生成求解器 + 重新编译 |
| 添加/删除模块 | 重新生成求解器 + 重新编译 |
| 更换动力学模型 | 重新生成求解器 + 重新编译 |
