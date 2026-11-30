# MPC 运动规划器详细设计方案

**版本**: 1.0
**日期**: 2026-06-22
**项目**: mpc_planner

---

## 一、项目概述

### 1.1 目标

本项目实现了一个基于 ROS/ROS2 的模块化模型预测控制器（MPC），用于 2D 移动机器人在动态环境中的运动规划。核心功能包括：

- 路径跟踪（沿参考路径运动）
- 动态障碍物避障（行人、车辆等）
- 拓扑感知规划（T-MPC，并行搜索多种绕障策略）
- 安全地平线规划（SH-MPC，处理运动不确定性）

### 1.2 适用机器人类型

| 机器人 | 驱动方式 | 推荐模型 | 控制输出 |
|--------|---------|---------|---------|
| Jackal | 差速驱动 | `SecondOrderUnicycleModel` | (v, ω) |
| Dingo | 全向底盘 | `ContouringPointMassModel` | (vx, vy) |
| 类车/Ackermann | 方向盘转向 | `BicycleModel2ndOrder` | (v, δ) 或 (a, ω) |
| 牵引车+拖斗 | Ackermann | 需扩展 `TractorTrailerModel` | 待定 |

### 1.3 核心约束

- **仅支持 2D 平面运动**
- **不依赖铰接传感器**（牵引车拖斗角需通过运动学观测器估计）

---

## 二、系统架构

### 2.1 整体架构

```
┌─────────────────────────────────────────────────────────────┐
│                    离线阶段（Python）                        │
│  settings.yaml ──→ solver_generator ──→ Acados/Forces 求解器│
│                    (CasADi 符号建模)        C++ 代码生成     │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│                    在线阶段（C++）                           │
│  ┌─────────┐   ┌─────────┐   ┌─────────┐   ┌──────────┐ │
│  │ 定位模块 │   │ 感知模块 │   │ 任务模块 │   │ 规划模块  │ │
│  └────┬────┘   └────┬────┘   └────┬────┘   └────┬─────┘ │
│       │             │             │              │        │
│       └─────────────┴─────── ROS Topics ────────┘        │
│                              ↓                            │
│  ┌──────────────────────────────────────────────────────┐ │
│  │                   MPC Planner 节点                     │ │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐           │ │
│  │  │  State   │→│ Planner  │→│ Solution  │           │ │
│  │  │ 实时状态  │  │ solveMPC │  │ 提取控制  │           │ │
│  │  └──────────┘  └──────────┘  └──────────┘           │ │
│  └──────────────────────────────────────────────────────┘ │
│                              ↓                            │
│  ┌──────────────────────────────────────────────────────┐ │
│  │              底盘控制 (v, ω) 或 (vx, vy)             │ │
│  └──────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 核心模块

| 模块 | 位置 | 职责 |
|------|------|------|
| `Planner` | `mpc_planner/` | 顶层调度：数据检查、暖启动、模块更新、求解、输出提取 |
| `Solver` | `mpc_planner_solver/` | 封装 Acados/Forces Pro：参数设置、NLP 求解、解提取 |
| `ControllerModule` | `mpc_planner_modules/` | 可插拔模块基类：ObjectiveModule（代价）/ ConstraintModule（约束） |
| `Configuration` | `mpc_planner_util/` | YAML 配置单例，全局访问 |
| `data_types` | `mpc_planner_types/` | 基础数据结构：Disc, DynamicObstacle, Trajectory 等 |

### 2.3 数据流

```
实时数据 ──→ 数据就绪检查 ──→ 暖启动初始化 ──→ 模块 update()
                                                          ↓
解提取 ←─── NLP 求解 ←─── 参数设置 ←─── 模块 setParameters()
     ↓
可视化 + 数据记录
     ↓
控制指令发布 (Twist)
```

---

## 三、输入输出详细定义

### 3.1 输入接口（外部 → MPC）

#### (1) 机器人状态 `/input/state`

| 消息类型 | 字段 | 单位 | 说明 |
|---------|------|------|------|
| `nav_msgs/Odometry` | `pose.pose.position.x` | m | 世界坐标 x |
| | `pose.pose.position.y` | m | 世界坐标 y |
| | `pose.pose.orientation` | - | 四元数 → ψ (航向角) |
| | `twist.twist.linear.x, y` | m/s | 线速度 → v = √(vx²+vy²) |

**频率要求**: 与 `control_frequency` 一致（默认 20Hz）

**代码映射**:
```cpp
_state.set("x",   msg->pose.pose.position.x);
_state.set("y",   msg->pose.pose.position.y);
_state.set("psi", quaternionToAngle(msg->pose.pose.orientation));
_state.set("v",   sqrt(vx*vx + vy*vy));
```

#### (2) 目标点 `/input/goal`

| 消息类型 | 字段 | 单位 |
|---------|------|------|
| `geometry_msgs/PoseStamped` | `pose.position.x` | m |
| | `pose.position.y` | m |

**频率**: 事件触发（目标变更时发布一次）

#### (3) 参考路径 `/input/reference_path`

| 消息类型 | 字段 | 说明 |
|---------|------|------|
| `nav_msgs/Path` | `poses[].pose.position.x` | 路径点 x 坐标 |
| | `poses[].pose.position.y` | 路径点 y 坐标 |

**要求**:
- 点数建议 ≥ 50，覆盖 `N × integrator_step × v_ref` 距离
- 仅需 (x, y)，ψ 和 s 由 MPC 内部样条拟合
- 路径变更时发布，相同路径不重复处理

#### (4) 动态障碍物 `/input/obstacles`

| 消息类型 | 字段 | 说明 |
|---------|------|------|
| `mpc_planner_msgs/ObstacleArray` | `obstacles[].id` | 障碍物唯一 ID |
| | `obstacles[].pose.position.x, y` | 当前时刻位置 |
| | `obstacles[].gaussians[].mean.poses[k].pose.position.x, y` | 第 k 步预测位置 |
| | `obstacles[].gaussians[].major_semiaxis[k]` | 第 k 步协方差长半轴 |
| | `obstacles[].gaussians[].minor_semiaxis[k]` | 第 k 步协方差短半轴 |
| | `obstacles[].probabilities[k]` | 多模态概率 |

**频率**: 20Hz（与控制频率一致）

**数量**: 最多 `max_obstacles`（默认 12），不足自动填充虚拟障碍物

**确定性障碍物**: `major_semiaxis` 全为 0

**高斯障碍物**: `major/minor > 0`，MPC 根据 `probabilistic.risk` 膨胀椭圆

**预测步数**: 应 ≥ `N`（默认 30）

#### (5) 可选：碰撞反馈 `/feedback/collisions`

| 消息类型 | 字段 | 说明 |
|---------|------|------|
| `std_msgs/Float64` | `data` | 碰撞侵入量，>0 表示碰撞 |

---

### 3.2 输出接口（MPC → 外部）

#### (1) 控制指令 `/output/command`

| 消息类型 | 字段 | 单位 | 说明 |
|---------|------|------|------|
| `geometry_msgs/Twist` | `linear.x` | m/s | 线速度 v 或 vx |
| | `linear.y` | m/s | 全向底盘横移速度 vy |
| | `angular.z` | rad/s | 角速度 ω |

**提取逻辑**:
```cpp
// 差速/类车: getSolution(1, "v"), getSolution(0, "w")
cmd.linear.x  = planner->getSolution(1, "v");
cmd.angular.z = planner->getSolution(0, "w");

// 全向底盘: getSolution(1, "vx"), getSolution(1, "vy")
Eigen::Vector2d v(planner->getSolution(1, "vx"), planner->getSolution(1, "vy"));
Eigen::Vector2d v_local = rotationMatrix(psi) * v;
cmd.linear.x = v_local(0);
cmd.linear.y = v_local(1);
```

**不可行时**: 制动 `v = max(v - decel × dt, 0)`, `ω = 0`

---

## 四、核心算法

### 4.1 优化问题 formulation

MPC 在每个控制周期求解以下非线性规划问题（NLP）：

```
min   Σₖ L(xₖ, uₖ) + Lₙ(xₙ)
s.t.  xₖ₊₁ = f(xₖ, uₖ)                     动力学约束
      x₀ = x_init                          初始状态约束
      gₖ(xₖ, uₖ, pₖ) ≤ 0                  不等式约束（避障、边界等）
      xₖ ∈ X, uₖ ∈ U                       箱约束（速度、加速度限制）

其中:
  xₖ ∈ ℝⁿˣ  = 状态 (位置, 航向, 速度, 路径参数...)
  uₖ ∈ ℝⁿᵘ  = 控制输入 (加速度, 角速度...)
  pₖ ∈ ℝⁿᵖ  = 参数 (障碍物位置, 样条系数, 权重...)
  L()     = 阶段代价 (轮廓误差, 输入惩罚...)
  Lₙ()    = 终端代价
  f()     = 离散动力学 (RK4 积分)
```

### 4.2 动力学模型

#### 模型对比

| 模型名称 | 状态 | 输入 | 适用场景 | 物理意义 |
|---------|------|------|---------|---------|
| `SecondOrderUnicycleModel` | [x, y, ψ, v] | [a, ω] | 差速驱动小车 | 速度是状态，由加速度控制 |
| `ContouringSecondOrderUnicycleModel` | [x, y, ψ, v, **s**] | [a, ω] | 差速+路径跟踪 | s = 路径参数，MPCC 核心 |
| `ContouringPointMassModel` | [x, y, vx, vy] | [ax, ay] | 全向底盘 | 质点模型，无航向约束 |
| `BicycleModel2ndOrder` | [x, y, ψ, v, **δ**, s] | [a, ω] | 类车/Ackermann | δ = 前轮转角，方向盘控制 |

#### 默认模型：二阶单轮模型（ContouringSecondOrderUnicycleModel）

```
状态: [x, y, ψ, v, s]
      x  = 世界坐标 x
      y  = 世界坐标 y
      ψ  = 航向角
      v  = 速度
      s  = 路径参数

输入: [a, ω]
      a  = 加速度
      ω  = 角速度

连续动力学:
  ẋ = v·cos(ψ)
  ẏ = v·sin(ψ)
  ψ̇ = ω
  v̇ = a
  ṡ = v

离散化: RK4 (4阶段, 3步/间隔)
```

### 4.3 代价函数

```
J = Σₖ ( J_mpc + J_contouring + J_goal )
  + J_terminal

J_mpc:        w_a·a² + w_ω·ω² + w_v·(v-v_ref)²
J_contouring: w_contour·e_contour² + w_lag·e_lag²
              e_contour = 横向轮廓误差 (Frenet 分解)
              e_lag     = 纵向滞后误差
J_goal:       w_goal·||pos - goal||²
J_terminal:   w_θ·(ψ - path_angle)² + w_tc·(e_contour² + e_lag²)
```

**Frenet 分解**:
```
n = [n_x, n_y]     = 路径单位法向量
t = [t_x, t_y]     = 路径单位切向量

e_contour = n·(pos - path_pos)    垂直于路径
e_lag     = t·(pos - path_pos)    沿路径方向
```

### 4.4 约束

| 约束类型 | 模块 | 公式 | 说明 |
|---------|------|------|------|
| 初始状态 | Planner | x₀ = x_init | 固定初始状态 |
| 动力学 | RK4 | xₖ₊₁ = f(xₖ, uₖ) | 状态转移 |
| 箱约束 | MPCBase | v ∈ [0, v_max], a ∈ [-a_max, a_max] | 物理限制 |
| 避障（硬） | EllipsoidConstraints | d ≥ 1.0 | 椭圆距离硬约束 |
| 避障（软） | ObstacleCost | cost = w·max(0, m-d)² | 二次惩罚 |
| 道路边界 | ContouringConstraints | 半空间约束 | 左右边界 |
| 拓扑锁定 | LinearizedConstraints | a₁x + a₂y ≤ b | T-MPC 拓扑约束 |

### 4.5 求解器配置

| 配置项 | 值 | 说明 |
|--------|-----|------|
| 求解器 | Acados (默认) / Forces Pro | 开源/商业 |
| NLP 求解器 | SQP_RTI | Real-Time Iteration，1次迭代/帧 |
| QP 求解器 | PARTIAL_CONDENSING_HPIPM | 可扩展性好 |
| 正则化 | MIRROR | 保证收敛 |
| 迭代次数 | 10 | SQP_RTI 模式下建议 5~15 |
| 容差 | 1e-3 | 最优性容差 |

---

## 五、模块说明

### 5.1 可用配置方案

| 配置函数 | 算法 | 避障方式 | 拓扑搜索 | 适用场景 |
|---------|------|---------|---------|---------|
| `configuration_no_obstacles` | MPCC | 无 | 无 | 仅有道路边界 |
| `configuration_basic` | MPCC | 椭圆硬约束 | 无 | 简单静态场景 |
| `configuration_soft_obstacle` | MPCC | 软代价 | 无 | 软避障优先 |
| `configuration_tmpc` | T-MPC | 椭圆硬约束 | ✓ | 开阔+动态障碍物 |
| `configuration_tmpc_soft_obstacle` | T-MPC | 软代价 | ✓ | 开阔+动态障碍物（软） |
| `configuration_safe_horizon` | SH-MPC | 场景约束+slack | 无 | 不确定性环境 |
| `configuration_lmpcc` | LMPCC | 椭圆硬约束 | 无 | 开阔+目标点 |

### 5.2 核心模块

#### (1) MPCBaseModule

代价：输入平滑 + 速度跟踪

```python
weigh_variable("a", "acceleration")           # w_a·a²
weigh_variable("w", "angular_velocity")       # w_ω·ω²
weigh_variable("v", ["velocity", "ref_v"], 
    cost_function=lambda x, w: w[0]*(x-w[1])²) # w_v·(v-v_ref)²
```

#### (2) ContouringModule

代价：路径跟踪（MPCC 核心）

```python
# 阶段代价
e_contour = n_y·(x-path_x) - n_x·(y-path_y)
e_lag     = n_x·(x-path_x) + n_y·(y-path_y)
cost = w_lag·e_lag² + w_contour·e_contour²

# 终端代价
cost += w_terminal_angle·(ψ-path_angle)²
cost += w_terminal_contouring·(w_lag·e_lag² + w_contour·e_contour²)
```

#### (3) EllipsoidConstraintModule

约束：动态障碍物避障（硬约束）

```python
# 椭圆障碍物距离
d = (pos - obst_cog)ᵀ · R(ψ_obs)ᵀ · diag(1/σ₁², 1/σ₂²) · R(ψ_obs) · (pos - obst_cog)

# 约束: d ≥ 1.0 (硬约束，不可违反)
# 不确定性膨胀: σ *= sqrt(chi), chi = ExponentialQuantile(0.5, 1-risk)
```

#### (4) ObstacleCostModule（新增）

代价：动态障碍物避障（软代价）

```python
# 软惩罚
d = 椭圆距离
margin = 1.0  # 安全边界
cost = w_obstacle · max(0, margin - d)²

# d ≥ margin: cost = 0 (安全)
# d < margin:  cost > 0 (惩罚)
```

#### (5) GuidanceConstraintModule + LinearizedConstraints

T-MPC 拓扑约束

```python
# 半空间约束 (在引导轨迹处线性化)
a1·x + a2·y - b ≤ 0

# a1, a2: 从暖启动位置指向障碍物的单位法向量
# b = a·obst_pos - (r_obst + r_robot)
```

---

## 六、外部依赖

### 6.1 系统依赖

| 依赖 | 版本 | 说明 |
|------|------|------|
| C++ | C++17 | 编译要求 |
| CMake | ≥ 3.10 | 构建系统 |
| Python | 3.8+ | 离线求解器生成 |
| ROS | Noetic / Foxy | 通信框架 |

### 6.2 C++ 依赖

| 依赖 | 来源 | 用途 |
|------|------|------|
| Eigen | 系统/Conan | 线性代数 |
| YAML-CPP | 系统/Conan | YAML 配置解析 |
| Acados 或 Forces Pro | 外部 | NLP 求解器 |
| `ros_tools` | 项目自带 | 日志/可视化/数学工具 |

### 6.3 Python 依赖

| 依赖 | 版本 | 用途 |
|------|------|------|
| casadi | 3.5.5 | 符号计算 |
| numpy | - | 数值计算 |
| scipy | - | 科学计算 |
| matplotlib | - | 可视化（仅生成阶段） |
| pyyaml | - | YAML 解析 |

### 6.4 ros_tools 工具层

`ros_tools` 是项目自带的通用工具库，位于编译产物中，不依赖 ROS 核心：

| 头文件 | 用途 | ROS 依赖 |
|--------|------|---------|
| `ros_tools/logging.h` | 日志输出 | 否（可替换） |
| `ros_tools/profiling.h` | 性能计时 | 否（可替换） |
| `ros_tools/math.h` | 数学工具 | 否 |
| `ros_tools/visuals.h` | RViz 可视化 | 是（仅发布用） |
| `ros_tools/data_saver.h` | 数据记录 | 否（可替换） |
| `ros_tools/spline.h` | 样条曲线 | 否 |

---

## 七、配置参数说明

### 7.1 系统参数

| 参数 | 默认值 | 说明 |
|------|-------|------|
| `N` | 30 | 预测步数 |
| `integrator_step` | 0.2 | 积分步长 [s]，总预测时长 = N × step |
| `n_discs` | 1 | 碰撞圆盘数，窄通道建议 ≥ 3 |
| `control_frequency` | 20 | 控制频率 [Hz] |
| `enable_output` | true | 是否输出控制指令 |
| `solver` | "acados" | 求解器：acados 或 forces |

### 7.2 权重参数

| 参数 | 默认值 | 代价项 | 调参建议 |
|------|-------|--------|---------|
| `weights.acceleration` | 0.34 | w_a·a² | ↑ 平滑加速 |
| `weights.angular_velocity` | 0.85 | w_ω·ω² | ↑ 平滑转向 |
| `weights.velocity` | 0.55 | w_v·(v-v_ref)² | ↑ 严格跟踪速度 |
| `weights.reference_velocity` | 2.0 | v_ref | ↑ 提高巡航速度 |
| `weights.contour` | 0.05 | w_c·e_contour² | ↑ 严格贴路径（窄通道 ↑ 到 0.2） |
| `weights.lag` | 0.75 | w_l·e_lag² | ↑ 积极前进 |
| `weights.terminal_angle` | 100.0 | w_θ·(ψ-path_ψ)² | ↑ 终端航向对齐 |
| `weights.terminal_contouring` | 10.0 | 终端放大倍数 | ↑ 终端位置精确 |
| `weights.slack` | 10000. | w_s·slack² | SH-MPC：↑ 近似硬约束 |
| `weights.obstacle` | 50.0 | w_o·max(0,m-d)² | 软避障：↑ 远离障碍物 |
| `weights.obstacle_safety_margin` | 1.0 | 安全边界 | 软避障：↑ 扩大惩罚区 |

### 7.3 安全参数

| 参数 | 默认值 | 说明 |
|------|-------|------|
| `probabilistic.risk` | 0.05 | 碰撞容忍概率，↓ 更保守（0.01） |
| `probabilistic.propagate_uncertainty` | true | 远处不确定性累积 |
| `robot_radius` | 0.325 | 碰撞圆半径 |
| `max_obstacles` | 12 | 最大障碍物数 |

### 7.4 T-MPC 参数

| 参数 | 默认值 | 说明 |
|------|-------|------|
| `t-mpc.use_t-mpc++` | true | 启用保底规划器 |
| `t-mpc.enable_constraints` | true | 启用拓扑约束 |
| `t-mpc.warmstart_with_mpc_solution` | false | 用 MPC 解暖启动（建议 false） |

---

## 八、集成指南

### 8.1 ROS Topic 集成（方式一）

外部模块通过 ROS 话题与 MPC 节点通信：

```
你的定位模块    ──→ /input/state
你的任务模块    ──→ /input/goal
你的规划模块    ──→ /input/reference_path
你的感知模块    ──→ /input/obstacles
                            ↓
                    MPC Planner 节点
                            ↓
外部订阅        ←── /output/command
```

**话题类型**: 见第三节输入输出定义。

### 8.2 C++ 库集成（方式二）

在非 ROS 进程中直接调用：

```cpp
#include <mpc_planner/planner.h>
#include <mpc_planner_util/parameters.h>

// 1. 初始化配置
Configuration::getInstance().initialize("/path/to/settings.yaml");

// 2. 创建 Planner
auto planner = std::make_unique<MPCPlanner::Planner>();

// 3. 准备数据
MPCPlanner::State state;
MPCPlanner::RealTimeData data;
data.robot_area = {MPCPlanner::Disc(0., CONFIG["robot_radius"].as<double>())};

// 4. 控制循环
while (true) {
    // 填充状态
    state.set("x",   current_x);
    state.set("y",   current_y);
    state.set("psi", current_heading);
    state.set("v",   current_velocity);

    // 填充环境数据
    data.goal = Eigen::Vector2d(goal_x, goal_y);
    data.reference_path = convertYourPath(your_path);
    data.dynamic_obstacles = convertYourObstacles(your_obstacles);

    // 求解
    auto output = planner->solveMPC(state, data);

    // 提取控制量
    if (output.success) {
        double v = planner->getSolution(1, "v");
        double w = planner->getSolution(0, "w");
        sendToVehicle(v, w);
    } else {
        emergencyBrake();
    }
}
```

### 8.3 数据适配器示例

```cpp
// 参考路径转换
MPCPlanner::ReferencePath toReferencePath(const YourPath& path) {
    MPCPlanner::ReferencePath ref;
    for (const auto& pt : path.points) {
        ref.x.push_back(pt.x);
        ref.y.push_back(pt.y);
    }
    return ref;
}

// 障碍物转换
std::vector<MPCPlanner::DynamicObstacle> toMPCObstacles(
    const std::vector<YourObstacle>& obstacles, int N, double dt) 
{
    std::vector<MPCPlanner::DynamicObstacle> result;
    for (const auto& obs : obstacles) {
        MPCPlanner::DynamicObstacle mpc_obs;
        mpc_obs.position = Eigen::Vector2d(obs.x, obs.y);
        mpc_obs.radius = obs.radius;
        mpc_obs.index = obs.id;
        mpc_obs.type = MPCPlanner::ObstacleType::DYNAMIC;

        // 恒速预测
        MPCPlanner::PredictionMode mode;
        Eigen::Vector2d vel(obs.vx, obs.vy);
        for (int k = 0; k < N; k++) {
            MPCPlanner::PredictionPoint pt;
            pt.position = mpc_obs.position + vel * dt * (k + 1);
            pt.angle = obs.heading;
            pt.major_radius = obs.sigma_major;
            pt.minor_radius = obs.sigma_minor;
            mode.push_back(pt);
        }
        mpc_obs.prediction.modes.push_back(mode);
        mpc_obs.prediction.type = MPCPlanner::PredictionType::GAUSSIAN;
        result.push_back(mpc_obs);
    }

    // 填充至 max_obstacles
    MPCPlanner::ensureObstacleSize(result, CONFIG["max_obstacles"].as<int>());
    return result;
}
```

---

## 十、场景调试方法

### 10.1 调试工具

#### (1) RQT Reconfigure（在线调参）

运行时动态修改权重，无需重启节点：

```bash
# ROS1
rosrun rqt_reconfigure rqt_reconfigure

# ROS2
ros2 run rqt_reconfigure rqt_reconfigure
```

所有 `weights.*` 和大部分求解器参数均支持在线调整。

#### (2) RViz 可视化

MPC 节点发布以下可视化话题：

| 话题 | 内容 |
|------|------|
| `visualization/ellipsoids` | 障碍物椭圆（膨胀后） |
| `visualization/robot_area` | 机器人碰撞圆盘 |
| `visualization/prediction` | 预测轨迹 |
| `visualization/reference_path` | 参考路径 |
| `visualization/road` | 道路边界 |
| `visualization/goal` | 目标点 |

#### (3) 日志输出

```
settings.yaml 中启用:
  debug_output: true     → 打印每帧求解状态
  debug_limits: true     → 打印约束违反情况
```

#### (4) 数据记录

```
settings.yaml 中启用:
  recording:
    enable: true
    folder: "/path/to/save"
    timestamp: true
```

记录每帧的：状态、求解时间、约束违反量、轨迹数据。

---

### 10.2 窄通道场景调试

#### 10.2.1 典型问题与解决方案

| 问题现象 | 原因 | 解决方案 |
|---------|------|---------|
| 机器人贴墙行驶 | `contour` 权重太低 | ↑ `weights.contour` |
| 机器人在通道入口停滞 | 初始状态离路径太远 | ↑ `weights.lag`，或提供更好的初始路径 |
| 求解器频繁不可行 | 预测时域太短或速度太快 | ↓ `reference_velocity`，↑ `N` |
| 机器人"甩尾"剐蹭墙壁 | `n_discs` 太少，圆盘近似不准 | ↑ `n_discs` |
| 低速仍不可行 | `robot_radius` 太小 | ↑ `robot_radius` |
| 出通道后震荡 | 终端代价设置不当 | ↑ `terminal_angle` |

#### 10.2.2 调参优先级（由高到低）

**第一优先级 — 路径贴合**

```yaml
weights:
  contour: 0.2          # 1. 从 0.05 开始，逐步增大
  lag: 0.5              # 2. contour/lag ≈ 0.4（优先贴合）
  reference_velocity: 1.0  # 3. 窄通道降速，留求解余量
```

**第二优先级 — 安全裕度**

```yaml
probabilistic:
  risk: 0.01            # 从 0.05 降到 0.01，更保守
robot_radius: 0.35      # 比实际值大 5%~10%

n_discs: 3              # 从 1 增到 3（矩形机器人必须）
```

**第三优先级 — 终端行为**

```yaml
weights:
  terminal_angle: 150.0     # 确保出通道航向对齐
  terminal_contouring: 10.0 # 终端位置精确
```

#### 10.2.3 调参流程

```
第1步：基础可运行
  reference_velocity = 0.5（极低速）
  → 确认机器人能通过通道

第2步：收紧贴合
  contour: 0.05 → 0.1 → 0.2
  → 观察 RViz 中机器人是否贴路径

第3步：提速
  reference_velocity: 0.5 → 0.8 → 1.0
  → 每档提速后观察是否仍可行

第4步：精细调整
  contour/lag 比值微调
  terminal_angle 微调
  → 直到速度和贴合度满意

全程：RQT 在线调参，实时观察 RViz
```

#### 10.2.4 窄通道关键参数对照表

| 场景 | `contour` | `lag` | `reference_velocity` | `risk` | `n_discs` | `robot_radius` |
|------|:---------:|:-----:|:-------------------:|:------:|:---------:|:--------------:|
| 极窄（< 2m） | 0.3 | 0.3 | 0.5 | 0.01 | 3 | 实际×1.1 |
| 普通（2~4m） | 0.2 | 0.5 | 1.0 | 0.02 | 3 | 实际×1.05 |
| 宽松（> 4m） | 0.1 | 0.6 | 1.5 | 0.05 | 2 | 实际 |

---

### 10.3 动态绕障场景调试

#### 10.3.1 典型问题与解决方案

| 问题现象 | 原因 | 解决方案 |
|---------|------|---------|
| 机器人总从同一侧绕障 | 暖启动锁定在错误拓扑 | `t-mpc.warmstart_with_mpc_solution: false` |
| 绕障时远离路径 | `contour` 太高，抑制绕障 | ↓ `contour` |
| 碰撞后不解 | 硬约束碰撞，NLP 不可行 | ↑ `slack`（SH-MPC）或启用软代价 |
| 预测轨迹不准确 | 障碍物预测模型差 | 改善感知模块的预测算法 |
| 远处绕障、近处撞上 | `propagate_uncertainty: false` | 开启不确定传播 |
| 行人突然横穿时反应慢 | 预测步数不够 | ↑ `N` 或 ↓ `integrator_step` |
| T-MPC 所有规划器都失败 | PRM 搜索失败 | 检查 `max_obstacles` 和障碍物消息 |

#### 10.3.2 调参优先级（由高到低）

**第一优先级 — 风险容忍度**

```yaml
probabilistic:
  enable: true
  risk: 0.05              # 1. 从 0.05 开始
  propagate_uncertainty: true  # 2. 远处不确定性累积
```

`risk` 是动态绕障最核心的参数：

| risk 值 | 椭圆膨胀程度 | 避障行为 | 适用场景 |
|---------|:-----------:|---------|---------|
| 0.01 | 极大 | 非常保守 | 低速、严格要求安全 |
| 0.05 | 中等 | 正常 | 一般动态场景（默认） |
| 0.10 | 较小 | 较激进 | 开阔、高速场景 |

**第二优先级 — 拓扑搜索（T-MPC）**

```yaml
t-mpc:
  use_t-mpc++: true           # 1. 保底规划器（必须开启）
  enable_constraints: true    # 2. 拓扑约束锁定
  warmstart_with_mpc_solution: false  # 3. 关键！用引导轨迹暖启动
```

**`warmstart_with_mpc_solution: false` 是避免拓扑锁定的关键**。设为 true 会导致机器人持续从上一帧的绕障方向求解，无法切换到更优方向。

**第三优先级 — 预测质量**

```yaml
N: 30
integrator_step: 0.2
# 总预测时长 = 30 × 0.2 = 6s
# 行人反应时间约 2~3s，6s 足够

# 如果障碍物移动快：
N: 40                          # 加长预测时域
integrator_step: 0.15          # 或缩小步长
```

**第四优先级 — 路径跟踪宽松度**

```yaml
weights:
  contour: 0.05          # 动态场景不需要太紧贴路径
  lag: 0.75              # 优先前进
  reference_velocity: 2.0 # 开阔场景可提速
```

#### 10.3.3 调参流程

```
第1步：静态障碍物验证
  用静态障碍物测试基础避障
  → 确认硬约束生效（不碰撞）
  → 不行则 ↓ risk

第2步：简单动态（行人，慢速）
  risk: 0.05, propagate_uncertainty: true
  → 观察椭圆大小是否覆盖行人预测
  → 调整 major/minor_semiaxis 与实际一致

第3步：T-MPC 拓扑验证
  设置两个障碍物（左右可通行）
  → 机器人能切换绕障方向
  → 检查 warmstart_with_mpc_solution = false
  → 用 RViz 观察各规划器的预测轨迹

第4步：复杂动态（多障碍物，快速）
  ↑ N 到 40，或 ↓ integrator_step
  → 观察是否来得及反应

第5步：提速
  reference_velocity: 1.0 → 1.5 → 2.0
  → 每档观察碰撞率和求解成功率
```

#### 10.3.4 动态绕障关键参数对照表

| 场景 | `risk` | `propagate_uncertainty` | `warmstart` | `contour` | `N` | `t-mpc++` |
|------|:------:|:----------------------:|:-----------:|:---------:|:---:|:---------:|
| 开阔+行人 | 0.05 | true | false | 0.05 | 30 | true |
| 开阔+车辆 | 0.05 | true | false | 0.05 | 35 | true |
| 密集行人 | 0.02 | true | false | 0.03 | 40 | true |
| 高速车辆 | 0.03 | true | false | 0.03 | 40 | true |
| 简单单障碍物 | 0.10 | false | false | 0.10 | 25 | false |

---

### 10.4 窄通道 + 动态障碍物组合场景

这是最复杂的场景，需要同时应用两类调参策略。

#### 10.4.1 调参原则

1. **窄通道优先安全**：先保证通道内不碰壁
2. **出通道后动态绕障**：出通道后再考虑绕障策略

#### 10.4.2 推荐配置

```yaml
# 通道贴合（来自窄通道调参）
weights:
  contour: 0.2           # 通道内严格贴合
  lag: 0.5
  terminal_angle: 100.0
  terminal_contouring: 5.0

probabilistic:
  risk: 0.02            # 比普通动态场景保守
  propagate_uncertainty: true

n_discs: 3              # 通道内碰撞检测精度

# 动态绕障（来自动态绕障调参）
t-mpc:
  use_t-mpc++: true
  enable_constraints: true
  warmstart_with_mpc_solution: false

reference_velocity: 1.0  # 通道内降速，出通道后可提速
```

#### 10.4.3 调试策略

```
场景：窄通道内有移动行人
          ┌────────────────┐
    ══════│                │══════
          │      ●行人      │
          │      ↓          │
          └────────────────┘

1. 先验证通道通过性（无行人）
   → contour=0.2, risk=0.02, reference_velocity=0.5
   → 确认能顺利通过

2. 加入静态行人（在通道内）
   → 观察 MPC 能否在通道内避让
   → 如果不可行：↓ reference_velocity

3. 加入移动行人
   → 观察椭圆是否覆盖行人预测
   → 必要时 ↑ N（给更多预测时间）

4. 出通道后提速
   → 通道内 reference_velocity 保持低
   → 出通道后（terminal_angle 触发后）可考虑动态提速
   → 需要上层任务模块协调控制
```

---

### 10.5 求解失败排查清单

当 MPC 频繁不可行（输出 `success = false`）时，按以下顺序排查：

```
□ 1. 检查数据就绪
     └─ 是否有数据未填充？（goal_received, dynamic_obstacles.size()）
     └─ 是否有 NaN 或 Inf？
     └─ 路径点是否覆盖预测时域？

□ 2. 检查约束冲突
     └─ debug_limits: true 查看具体哪个约束冲突
     └─ 最常见：椭圆约束冲突（障碍物太近）

□ 3. 检查数值范围
     └─ 状态/控制量是否超出 bound？
     └─ bound 设置是否合理？
     └─ N 和 integrator_step 是否合理？

□ 4. 尝试放宽约束
     └─ ↑ robot_radius（安全裕度）
     └─ ↓ risk（更大椭圆）
     └─ ↓ reference_velocity（更慢）
     └─ ↑ slack（SH-MPC）

□ 5. 检查求解器配置
     └─ iterations: 10（够用吗？）
     └─ tolstat: 1e-3（太紧了吗？）
     └─ solver_type: SQP_RTI（试试 SQP？）

□ 6. 开启 T-MPC++ 作为保底
     └─ use_t-mpc++: true
     └─ 即使主规划器失败，保底规划器可能成功
```

---

### 10.6 调试记录模板

建议每次调参实验记录以下信息：

```
实验日期: ___________
场景描述: ___________

参数配置:
  N: ___, integrator_step: ___, n_discs: ___
  contour: ___, lag: ___, reference_velocity: ___
  risk: ___, robot_radius: ___
  t-mpc++: ___, warmstart: ___

结果:
  成功率: ___/100 (求解器成功次数/总次数)
  平均求解时间: ___ ms
  碰撞次数: ___
  路径贴合误差: ___ m (平均)
  到达目标耗时: ___ s

观察现象:
  1. ___________
  2. ___________
  3. ___________

结论与下一步:
  ___________
```

---

## 九、附录

### A. 求解器生成流程

```
1. 修改 generate_*_solver.py
   └─ 选择动力学模型 (ContouringSecondOrderUnicycleModel 等)
   └─ 添加/删除模块 (ContouringModule, EllipsoidConstraints 等)
   └─ 选择配置函数 (configuration_basic 等)

2. 运行生成脚本
   $ python generate_*_solver.py
   └─ 生成 C 代码求解器
   └─ 生成 C++ 胶水代码
   └─ 生成 CMakeLists

3. 重新编译
   $ colcon build --packages-select mpc_planner
```

### B. 重新生成条件

| 修改类型 | 是否需要重新生成 |
|---------|---------------|
| 权重数值 (weights.*) | 否（重启即可） |
| N, integrator_step | 是 |
| 添加/删除模块 | 是 |
| 更换动力学模型 | 是 |
| n_discs, max_obstacles | 是 |
| 结构性 YAML 参数 | 是 |

### C. 推荐硬件配置

| 配置 | 最低 | 推荐 |
|------|------|------|
| CPU | 4 核 | 8 核（T-MPC 并行用） |
| 内存 | 4 GB | 8 GB |
| 实时性 | 软实时 | 硬实时（Linux PREEMPT_RT） |

### D. 联系方式

- 项目主页: (待补充)
- 文档: (待补充)
