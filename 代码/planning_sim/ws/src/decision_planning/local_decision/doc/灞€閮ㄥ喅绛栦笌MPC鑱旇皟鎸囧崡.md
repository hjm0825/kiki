# 局部决策与 MPC 联调指南

## 1. 工作空间约定

本文采用当前目标机的单一 Catkin 工作空间：

```text
/opt/leador/planning_ws
  └─ src/
     ├─ ld_local_decision_output_msgs/
     ├─ local_decision/
     └─ mpc_planner-main/
        ├─ mpc_decision_adapter/
        ├─ mpc_planner_solver/
        └─ ...
```

所有消息、局部决策和 MPC 包共享同一个 `build/devel/logs`，不再使用两个工作空间之间的 underlay/overlay。

## 2. 编译原则

1. 先消息包，再局部决策，再 MPC adapter；
2. 整个 `/opt/leador/planning_ws` 使用 `catkin build`；其中包含 plain CMake 包，不能使用 `catkin_make`；
3. 修改任意 `.msg` 后，消息、局部决策和 adapter 必须使用同一轮生成代码重新编译；
4. 环境加载顺序是 ROS → `/opt/leador/planning_ws/devel/setup.bash`。

## 3. 分模块编译

### 3.1 编译消息包

```bash
cd /opt/leador/planning_ws
source /opt/ros/noetic/setup.bash

catkin build ld_local_decision_output_msgs \
  --cmake-args -DCMAKE_BUILD_TYPE=Release

source /opt/leador/planning_ws/devel/setup.bash
rosmsg show ld_local_decision_output_msgs/LocalDecisionFrameMsg
```

若出现 `The dependencies ... have changed. Please rerun cmake`：

```bash
cd /opt/leador/planning_ws
catkin clean -y ld_local_decision_output_msgs local_decision
catkin build ld_local_decision_output_msgs --force-cmake \
  --cmake-args -DCMAKE_BUILD_TYPE=Release
```

### 3.2 编译局部决策

```bash
cd /opt/leador/planning_ws
source /opt/ros/noetic/setup.bash
source /opt/leador/planning_ws/devel/setup.bash

catkin build local_decision \
  --cmake-args -DCMAKE_BUILD_TYPE=Release

test -x devel/lib/local_decision/narrow_channel_closed_loop_test
rospack find local_decision
```

运行单元测试：

```bash
catkin run_tests local_decision
catkin_test_results build/local_decision
```

当前单元测试包含局部决策主流程、窄通道检测、ROS 消息转换和闭环场景定义。若测试日志显示求解程序正常运行但 GTest 断言失败，应先判断是算法回归还是测试场景定义已经更新，不能仅为通过测试而放宽断言。

### 3.3 编译 MPC 和 adapter

```bash
cd /opt/leador/planning_ws
source /opt/ros/noetic/setup.bash
source /opt/leador/planning_ws/devel/setup.bash

catkin build mpc_decision_adapter -j2
source /opt/leador/planning_ws/devel/setup.bash

test -x devel/lib/mpc_decision_adapter/local_decision_bridge_node
rospack find mpc_decision_adapter
```

### 3.4 干净全量编译

仅在确认目录正确后清理：

```bash
source /opt/ros/noetic/setup.bash

cd /opt/leador/planning_ws
catkin clean -y
catkin build --cmake-args -DCMAKE_BUILD_TYPE=Release
source /opt/leador/planning_ws/devel/setup.bash
```

## 4. 每个新终端的环境

```bash
source /opt/ros/noetic/setup.bash
source /opt/leador/planning_ws/devel/setup.bash
```

检查所有包是否解析到 `/opt/leador/planning_ws`，并排除旧工作空间残留：

```bash
rospack find local_decision
rospack find ld_local_decision_output_msgs
rospack find mpc_decision_adapter
echo "$CMAKE_PREFIX_PATH" | tr ':' '\n'
```

## 5. 推荐一键启动

### 5.1 生产独立节点

只启动局部决策生产节点：

```bash
roslaunch local_decision local_decision.launch
```

该 launch 加载 `config/local_decision.yaml`，订阅车辆、路径、道路/地图、环境、障碍物和规划反馈，发布三路统一命名空间输出：

```text
/local_decision/local_decision_frame
/local_decision/local_scene_status
/local_decision/debug_output
```

检查：

```bash
rosnode info /local_decision_node
rostopic hz /local_decision/local_decision_frame
rostopic hz /local_decision/local_scene_status
rostopic hz /local_decision/debug_output
```

### 5.2 窄通道闭环测试

闭环测试节点内部已经运行 `LocalDecisionEngine`，不要额外启动 `local_decision_node`。

```bash
roslaunch local_decision narrow_channel_closed_loop.launch \
  scenario_number:=1 \
  rviz:=false
```

场景编号范围是 `1~11`。每次只运行一个场景，场景完成后测试节点自动结束。

另开终端启动 RViz：

```bash
rviz -d "$(rospack find mpc_decision_adapter)/rviz/local_decision_mpc.rviz"
```

`Fixed Frame` 应为 `map`。

## 6. 手动分终端启动顺序

### 终端1：ROS Master

```bash
roscore
```

### 终端2：MPC bridge

```bash
source /opt/ros/noetic/setup.bash
source /opt/leador/planning_ws/devel/setup.bash

roslaunch mpc_decision_adapter local_decision_mpc_bridge.launch rviz:=false
```

### 终端3：闭环场景

```bash
source /opt/ros/noetic/setup.bash
source /opt/leador/planning_ws/devel/setup.bash

rosparam load "$(rospack find local_decision)/config/narrow_channel_closed_loop.yaml" \
  /narrow_channel_closed_loop_test
rosrun local_decision narrow_channel_closed_loop_test _scenario_number:=1
```

### 终端4：RViz

```bash
source /opt/ros/noetic/setup.bash
source /opt/leador/planning_ws/devel/setup.bash

rviz -d "$(rospack find mpc_decision_adapter)/rviz/local_decision_mpc.rviz"
```

## 7. Topic 数据链

| Topic | 发布方 | 订阅方/用途 |
|---|---|---|
| `/local_decision/local_decision_frame` | 闭环测试节点/生产局部决策 | MPC bridge 的决策输入 |
| `/local_decision/local_scene_status` | 闭环测试节点/生产局部决策 | 系统状态机和故障监控 |
| `/planning/local_planner_status` | MPC bridge | 局部决策反馈、完成和失败状态 |
| `/mpc/trajectory` | MPC bridge | MPC预测轨迹 |
| `/mpc/control_cmd` | MPC bridge | 控制输出 |
| `/mpc/visualization` | MPC bridge | MPC参考线、边界、障碍、轨迹、目标和状态文字 |
| `/narrow_channel_sim/markers` | 闭环测试节点 | 场景、检测边界、自车、历史轨迹和决策文字 |
| `/local_decision/debug_output` | 生产局部决策节点 | 全量算法输入、中间结果和最终结果；闭环节点是否发布以实际节点实现为准 |

生产节点的默认输入链如下：

| Topic | 默认策略 |
|---|---|
| `/vehicle/state` | 必需，`0.2 s` 超时 |
| `/planning/global_path` | 必需，静态保持 |
| `/map/road_width_context` | 可选，`1.0 s` 超时 |
| `/map/map_element_context` | 可选，静态保持 |
| `/environment/context` | 可选，`2.0 s` 超时 |
| `/perception/obstacle_map` | 生产配置必需，`0.5 s` 超时 |
| `/perception/obstacles` | 可选，`0.5 s` 超时 |
| `/planning/local_planner_status` | 可选反馈，`0.5 s` 超时 |

检查：

```bash
rosnode list
rostopic info /local_decision/local_decision_frame
rostopic info /planning/local_planner_status
rostopic hz /local_decision/local_decision_frame
rostopic hz /mpc/trajectory
rostopic echo -n 1 /planning/local_planner_status
```

正常至少应有：

```text
/local_decision_bridge_node
/narrow_channel_closed_loop_test
```

## 8. RViz颜色和物理含义

### 8.1 场景与局部决策 Marker

| 颜色/形状 | Marker namespace | 物理含义 |
|---|---|---|
| 浅蓝色细线 | `reference` | 原始全局/路网中心参考路径 |
| 黄色线 | `road_boundary` | 仿真道路左右真实边界 |
| 洋红色细线 | `detected_narrow_boundary` | 窄通道检测器输出的左右物理可通行内边界；两侧同色 |
| 橙红色二维实心矩形/点 | `obstacles` | 障碍物地图中的静态障碍物、水马或占用点，不是车辆规划轨迹 |
| 绿色矩形 | `ego` | 自车实际长宽包络 |
| 绿色细线 | `history` | 仿真车辆实际行驶历史 |
| 正常浅绿色文字 | 决策文本 | 当前场景、行为、速度、宽度和MPC状态正常 |
| 红色文字 | 决策文本 | 场景不匹配、不可通行、规划失败或后验安全验收失败 |

### 8.2 MPC可视化 Marker

| 颜色/形状 | Marker namespace | 物理含义 |
|---|---|---|
| 深蓝色线 | `reference_path` | MPC本帧实际收到的参考线；窄通道内优先来自 `generated_centerline` |
| 黄橙色线 | `road_boundaries` | MPC本帧实际使用的左右规划边界；与仿真黄色真实道路边界不是同一概念 |
| 绿色轨迹 | `mpc_trajectory` | MPC求解且命令被接受的预测轨迹 |
| 红色轨迹 | `mpc_trajectory` | MPC输出失败或命令未接受 |
| 橙/红色轮廓 | `obstacles` | 实际送入MPC的结构化障碍物轮廓；动态目标颜色更偏红 |
| 粉红色线 | `obstacle_predictions` | 动态障碍物预测轨迹 |
| 青绿色矩形 | `ego_vehicle` | MPC侧使用的自车包络；停车请求时为灰色 |
| 洋红色球 | `goal` | MPC本帧目标点 |
| 白色文字 | `state` | 正常速度和位置 |
| 红色文字 | `state` | MPC失败或后验安全验收失败及错误原因 |

同时出现浅蓝、深蓝和绿色线时分别表示原路网中心线、MPC输入参考线和实际/MPC轨迹，并不是重复中心线。

## 9. 推荐诊断顺序

### 9.1 决策层

```bash
rostopic echo -n 1 /local_decision/local_decision_frame
```

依次检查：

1. `local_route_context.matched_s/path_match_valid`；
2. `scene_recognition.primary_scene`；
3. 窄通道 `width_ratio/available_width/narrow_reason`；
4. `geometry_passable/kinematic_passable`；
5. `behavior_decision.target_speed/target_lookahead_distance/need_stop`；
6. `planner_constraint.max_speed/lateral_bound_left/right`。

### 9.2 MPC求解层

日志中的：

```text
Solver_acados_solve(): SUCCESS!
```

只表示求解器收敛。继续检查：

- `solver_called`；
- `solver_success`；
- `reference_v/planned_v/published_v`；
- `command_accepted`；
- `post_solve_safety`；
- `trajectory_safe`；
- `safety_result`。

### 9.3 后验安全层

常见结果：

| 结果 | 含义 |
|---|---|
| `MPC_TRAJECTORY_BOUNDARY_COLLISION` | 实际车身包络越过规划边界 |
| `MPC_TRAJECTORY_OBSTACLE_COLLISION` | 与障碍物包络相交 |
| `MPC_TRAJECTORY_CLEARANCE_TOO_SMALL` | 未碰撞但净空小于阈值 |
| `MPC_TRAJECTORY_REVERSE_MOTION` | 非倒车行为中轨迹出现负向进度/速度 |
| `MPC_TRAJECTORY_STALLED` | 求解轨迹缺少有效前向进度 |

只有求解成功、命令接受和后验安全均通过，控制速度才会发布。

## 10. 常见问题

### 10.1 消息依赖改变或MD5不一致

停止所有节点，清理并按“消息 → local_decision → adapter”重新编译，关闭加载旧 `devel` 的终端后重新 source。

### 10.2 RViz残留旧场景Marker

确认 `/narrow_channel_sim/markers` 每次启动包含 `DELETEALL`；停止旧仿真节点，检查同一Topic是否有多个发布者：

```bash
rostopic info /narrow_channel_sim/markers
rosnode list | grep narrow
```

### 10.3 有多个决策帧发布者

闭环测试中不要启动 `local_decision_node`。检查：

```bash
rostopic info /local_decision/local_decision_frame
```

只应有当前闭环测试节点作为发布者。

### 10.4 修改代码后显示没有变化

检查 `rospack find` 是否全部指向 `/opt/leador/planning_ws/src` 下的当前源码；重新编译相应包，并在新终端只加载 ROS 和 `/opt/leador/planning_ws/devel/setup.bash`。

### 10.5 独立节点持续发布停车决策

查看：

```bash
rostopic echo -n 1 /local_decision/debug_output
```

若原因包含 `INPUT_NOT_READY`，依次检查必需输入是否存在、频率是否满足超时配置，以及 `/use_sim_time` 下 `/clock` 是否连续。输入异常时发布停车帧是设计行为，不代表算法求解器自身失败。

### 10.6 窄通道原因测试误报混合约束

窄通道形成原因现在按整段最窄的瓶颈切片判断，不再把障碍物前后普通道路切片的 `boundary_limited` 状态 OR 到整段。双侧连续障碍物瓶颈应输出 `CONTINUOUS_OBSTACLE_NARROW`；只有瓶颈处确实由障碍物和至少一侧道路边界共同约束时才输出 `ROAD_BOUNDARY_AND_OBSTACLE_NARROW`。

## 11. 停止顺序

一键 launch：在启动 `roslaunch` 的终端按一次 `Ctrl-C`，等待所有节点退出。

手动启动：

1. 闭环测试节点；
2. RViz；
3. MPC bridge；
4. `roscore`。
