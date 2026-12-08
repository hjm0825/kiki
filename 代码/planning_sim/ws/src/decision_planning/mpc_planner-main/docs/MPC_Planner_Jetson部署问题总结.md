# MPC Planner 部署问题总结

## 概述

本文档记录了在 NVIDIA Jetson（ARM64, Ubuntu 20.04）上部署 MPC Planner 并生成 Jackal 仿真求解器，以及后续运行时遇到的全部问题及解决方案。

---

## 第一部分：求解器生成问题

---

### 一、Acados Python接口兼容性问题

#### 问题描述
```
TypeError: __init__() got an unexpected keyword argument 'acados_ocp'
```

#### 原因
acados-template 0.5.1 版本的 API 发生了变更：
- **旧版本**: `AcadosOcpSolver(acados_ocp=ocp, json_file=json_file_name)`
- **新版本**: `AcadosOcpSolver(ocp, json_file=json_file_name)`

#### 解决方案
修改 `solver_generator/generate_acados_solver.py` 第190行：

```python
# 修改前
solver = AcadosOcpSolver(acados_ocp=ocp, json_file=json_file_name)

# 修改后
solver = AcadosOcpSolver(ocp, json_file=json_file_name)
```

---

### 二、Terminal Cost依赖控制量问题

#### 问题描述
```
ValueError: cost_expr_ext_cost_e can not depend on u or z.
```

#### 原因
acados 0.5.1 新增了严格验证，terminal cost 不能依赖控制量 `u` 或代数变量 `z`。但默认的 objective 函数会包含控制量惩罚（如加速度、角速度）。

#### 解决方案

##### 1. 修改 `solver_generator/control_modules.py`

给 `ObjectiveModule` 和 `Objective` 类添加 `get_terminal_value` 方法：

```python
# 在 ObjectiveModule 类中添加
def get_terminal_value(self, model, params, settings, stage_idx):
    cost = 0.0
    for objective in self.objectives:
        if hasattr(objective, 'get_terminal_value'):
            cost += objective.get_terminal_value(model, params, settings, stage_idx)
    return cost

# 在 Objective 基类中添加（返回0表示终端代价不含控制量）
def get_terminal_value(self, model, params, settings, stage_idx) -> float:
    return 0.0
```

##### 2. 修改 `solver_generator/solver_definition.py`

添加 `terminal_objective` 函数：

```python
def terminal_objective(modules, z, p, model, settings, stage_idx):
    """Terminal cost: only includes state costs, not control inputs"""
    cost = 0.0
    params = settings["params"]
    params.load(p)
    model.load(z)
    for module in modules.modules:
        if module.type == "objective":
            cost += module.get_terminal_value(model, params, settings, stage_idx)
    return cost
```

##### 3. 修改 `solver_generator/generate_acados_solver.py`

```python
# 修改import语句
from solver_definition import define_parameters, objective, terminal_objective, constraints, ...

# 修改终端代价计算（第51行）
cost_e = terminal_objective(modules, z, p, model, settings, settings["N"] - 1)
```

---

### 三、Tera Renderer下载问题

#### 问题描述
Solver 生成过程需要 t_renderer 工具来渲染 C 代码模板，但下载失败或速度极慢：
```
Downloading https://github.com/acados/tera_renderer/releases/download/v0.2.0/t_renderer-v0.2.0-linux-arm64
卡住/超时
```

#### 原因
GitHub 下载速度慢或网络不稳定。

#### 解决方案

**方法1：使用 wget 下载**
```bash
cd /opt/leador/mpc_planner/src/acados/bin/
wget https://github.com/acados/tera_renderer/releases/download/v0.2.0/t_renderer-v0.2.0-linux-arm64 -O t_renderer
chmod +x t_renderer
```

**方法2：使用 curl 断点续传**
```bash
curl -L -C - -o t_renderer https://github.com/acados/tera_renderer/releases/download/v0.2.0/t_renderer-v0.2.0-linux-arm64
chmod +x t_renderer
```

---

### 四、Tera Renderer GLIBC版本不兼容

#### 问题描述
```
/opt/leador/mpc_planner/src/acados/bin/t_renderer: /lib/aarch64-linux-gnu/libc.so.6: version `GLIBC_2.33' not found
required by t_renderer-v0.2.0-linux-arm64
```

#### 原因
Jetson 上的 glibc 版本是 2.31，而 t_renderer v0.2.0 需要 glibc 2.33+。

#### 环境信息
- Jetson: glibc 2.31（Ubuntu 20.04）
- t_renderer v0.2.0: 需要 glibc 2.33+
- t_renderer v0.0.34: 需要 glibc 2.32+（无ARM64版本）

#### 解决方案：从源码编译 t_renderer

##### 1. 安装 Rust 编译器
```bash
sudo apt update
sudo apt install -y rustc cargo
```

##### 2. 下载新版 Rust
```bash
cd /tmp
curl -LO https://static.rust-lang.org/dist/rust-1.83.0-aarch64-unknown-linux-gnu.tar.gz
tar xzf rust-1.83.0-aarch64-unknown-linux-gnu.tar.gz
cd rust-1.83.0-aarch64-unknown-linux-gnu
sudo ./install.sh
rustc --version  # 应显示 1.83.0
```

##### 3. 克隆并编译 tera_renderer
```bash
cd /opt/leador/mpc_planner/src/
git clone --branch v0.0.31 https://github.com/acados/tera_renderer.git
cd tera_renderer
cargo build --release
cp target/release/t_renderer /opt/leador/mpc_planner/src/acados/bin/t_renderer
chmod +x /opt/leador/mpc_planner/src/acados/bin/t_renderer
/opt/leador/mpc_planner/src/acados/bin/t_renderer --version
```

---

### 五、Rust版本问题

#### 问题描述
```
error: rustc 1.75.0 is not supported by the following packages:
  clap_lex@1.1.0 requires rustc with edition2024 feature
```

#### 原因
Rust 1.75 不支持新版依赖包的 `edition2024` 特性。需要 Rust 1.82+。

#### 解决方案
安装新版 Rust（见第四节的步骤）。

---

## 第二部分：运行时问题

---

### 六、机器人收到目标点但不移动

#### 现象
- 使用 RViz 或 `rostopic pub` 发送目标点后，`/cmd_vel` 话题有正常输出的控制指令
- 但 Gazebo 中的 Jackal 机器人不移动

#### 原因分析
MPC 规划器输出的控制指令发布在 `/cmd_vel` 话题，但 **Gazebo 的 Jackal 控制器订阅的是 `/jackal_velocity_controller/cmd_vel`**，两个话题不匹配。

#### 解决方案

**方案 1：临时桥接（快速验证）**
```bash
rosrun topic_tools relay /cmd_vel /jackal_velocity_controller/cmd_vel
```

**方案 2：修改 launch 文件（推荐）**

修改 `mpc_planner_jackalsimulator/launch/ros1_jackalsimulator.launch`，将：
```xml
<remap from="/output/command" to="/cmd_vel"/>
```
改为：
```xml
<remap from="/output/command" to="/jackal_velocity_controller/cmd_vel"/>
```

修改命令：
```bash
sed -i 's|<remap from="/output/command" to="/cmd_vel"/>|<remap from="/output/command" to="/jackal_velocity_controller/cmd_vel"/>|' /opt/leador/mpc_planner/src/mpc_planner-main/mpc_planner_jackalsimulator/launch/ros1_jackalsimulator.launch
```

---

### 七、Roadmap 路径与机器人位置不匹配

#### 现象
- 机器人里程计显示位置在 `(0, 0)` 附近
- Roadmap 参考路径在 `(27.7, 27.7)` 附近
- 发送目标点后报错：`Could not find a goal far enough away from the start position!`

#### 原因分析
Roadmap 地图配置覆盖的区域与机器人实际位置不匹配。

#### 解决方法
发送目标点时，确保目标点在 roadmap 覆盖的区域内：
```bash
rostopic pub /move_base_simple/goal geometry_msgs/PoseStamped '{header: {frame_id: "map"}, pose: {position: {x: 28.0, y: 27.5, z: 0.0}, orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}}}' -1
```

---

### 八、RViz 界面卡顿

#### 现象
使用 `topic_tools` 桥接（方案 1）后，RViz 界面卡顿不流畅。

#### 原因
临时桥接方案有延迟，不是最优解。

#### 解决方法
使用**方案 2**（修改 launch 文件），重启 launch 文件即可。

---

## 第三部分：调试与参考

---

### 关键话题对照表

| 功能 | MPC 规划器话题 | Jackal 控制器话题 |
|------|----------------|-------------------|
| 接收控制指令 | `/cmd_vel` | `/jackal_velocity_controller/cmd_vel` |
| 机器人状态 | `/robot_state` | `/odometry/filtered` |

---

### 调试命令汇总

```bash
# 检查话题列表
rostopic list | grep -E "(input|output|robot_state|cmd_vel|roadmap)"

# 检查控制指令输出
rostopic echo /cmd_vel

# 检查机器人状态
rostopic echo /robot_state

# 检查 roadmap 路径
rostopic echo /roadmap/reference

# 发送目标点
rostopic pub /move_base_simple/goal geometry_msgs/PoseStamped '{header: {frame_id: "map"}, pose: {position: {x: 28.0, y: 27.5, z: 0.0}, orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}}}' -1

# 检查 Jackal 控制器是否收到命令
rostopic echo /jackal_velocity_controller/cmd_vel
```

---

### 完整部署流程

#### 前置条件
- Ubuntu 20.04 (ARM64)
- ROS Noetic 已安装
- Python 3.8+
- acados C 库已编译安装

#### 1. 安装 Rust 编译器
```bash
sudo apt update
sudo apt install -y rustc cargo

# 如果 apt 版本太旧，下载新版
cd /tmp
curl -LO https://static.rust-lang.org/dist/rust-1.83.0-aarch64-unknown-linux-gnu.tar.gz
tar xzf rust-1.83.0-aarch64-unknown-linux-gnu.tar.gz
cd rust-1.83.0-aarch64-unknown-linux-gnu
sudo ./install.sh
```

#### 2. 编译并安装 t_renderer
```bash
cd /opt/leador/mpc_planner/src/
git clone --branch v0.0.31 https://github.com/acados/tera_renderer.git
cd tera_renderer
cargo build --release
cp target/release/t_renderer /opt/leador/mpc_planner/src/acados/bin/t_renderer
chmod +x /opt/leador/mpc_planner/src/acados/bin/t_renderer
```

#### 3. 修复 acados Python 接口代码
```bash
sed -i 's/AcadosOcpSolver(acados_ocp=ocp, json_file=json_file_name)/AcadosOcpSolver(ocp, json_file=json_file_name)/' \
  /opt/leador/mpc_planner/src/mpc_planner-main/solver_generator/generate_acados_solver.py
```

#### 4. 生成 Solver
```bash
cd /opt/leador/mpc_planner/src/mpc_planner-main/mpc_planner_jackalsimulator/scripts

export ACADOS_SOURCE_DIR="/opt/leador/mpc_planner/src/acados"
export LD_LIBRARY_PATH="/opt/leador/mpc_planner/src/acados/lib:$LD_LIBRARY_PATH"

python3 generate_jackalsimulator_solver.py
```

#### 5. 编译 MPC Planner
```bash
cd /opt/leador/mpc_planner
source /opt/ros/noetic/setup.bash
catkin build
```

#### 6. 修改 launch 文件解决话题不匹配
```bash
sed -i 's|<remap from="/output/command" to="/cmd_vel"/>|<remap from="/output/command" to="/jackal_velocity_controller/cmd_vel"/>|' /opt/leador/mpc_planner/src/mpc_planner-main/mpc_planner_jackalsimulator/launch/ros1_jackalsimulator.launch
```

---

### 可用版本速查表

| 组件 | 推荐版本 | 兼容环境 |
|------|----------|----------|
| Ubuntu | 20.04 LTS | glibc 2.31 |
| ROS | Noetic | Python 3.8+ |
| glibc | 2.31 | Ubuntu 20.04 |
| Rust | 1.83+ | 编译 tera_renderer |
| t_renderer | v0.0.31 | 从源码编译 |
| acados | 0.5.1 | 最新版本 |
| acados-template | 0.5.1 | 与 acados 匹配 |

---

### 常见错误速查

| 错误信息 | 来源阶段 | 解决方案 |
|----------|----------|----------|
| `TypeError: acados_ocp` | 求解器生成 | 修改 API 调用参数 |
| `cost_expr_ext_cost_e can not depend on u or z` | 求解器生成 | 添加 terminal_objective 函数 |
| `GLIBC_2.33 not found` | 求解器生成 | 从源码编译 t_renderer |
| `edition2024 is required` | 求解器生成 | 升级 Rust 到 1.83+ |
| `t_renderer: Exec format error` | 求解器生成 | 下载了 x86 版本而非 ARM64 |
| `Could not find a goal far enough away` | 运行时 | 目标点在 roadmap 覆盖区域外 |
| Robot not moving but cmd_vel has data | 运行时 | 话题不匹配，修改 launch 文件 |

---

### 参考链接

- [acados GitHub](https://github.com/acados/acados)
- [tera_renderer Releases](https://github.com/acados/tera_renderer/releases)
- [Rust下载](https://static.rust-lang.org/dist/)
- [MPC Planner](https://github.com/tud-amr/mpc_planner)

---

*文档版本: 2.0*
*创建日期: 2026-06-24*
*适用平台: NVIDIA Jetson (ARM64, Ubuntu 20.04)*
