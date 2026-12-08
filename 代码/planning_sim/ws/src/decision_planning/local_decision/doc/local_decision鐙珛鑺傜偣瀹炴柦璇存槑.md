# local_decision独立节点实施说明

## 1. 实施结果

`local_decision`已经整理为可独立编译和启动的ROS1节点包。本阶段不依赖MPC算法实现，节点边界如下：

```text
ROS输入消息
  → 输入回调与接收时间记录
  → ConvertFromRos
  → DecisionInput一致快照
  → LocalDecisionEngine
  → ConvertToRos
  → 决策、场景状态和Debug发布
```

节点可执行文件为：

```text
devel/lib/local_decision/local_decision_node
```

生产launch为：

```text
local_decision/launch/local_decision.launch
```

## 2. 已完成的工程修改

### 2.1 输入消息

复用`ld_local_decision_output_msgs`已有消息，并新增：

```text
ObstacleInfoArrayMsg.msg
  HeaderMsg header
  ObstacleInfoMsg[] obstacles
```

### 2.2 输入订阅

| 默认Topic | 消息 | 默认要求 |
|---|---|---|
| `/vehicle/state` | `VehicleStateMsg` | 必需 |
| `/planning/global_path` | `GlobalPathMsg` | 必需 |
| `/map/road_width_context` | `RoadWidthContextMsg` | 可选 |
| `/map/map_element_context` | `MapElementContextMsg` | 可选 |
| `/environment/context` | `EnvironmentContextMsg` | 可选 |
| `/perception/obstacle_map` | `ObstacleMapContextMsg` | 必需 |
| `/perception/obstacles` | `ObstacleInfoArrayMsg` | 可选 |
| `/planning/local_planner_status` | `LocalPlannerStatusMsg` | 可选反馈 |

必需性可在`local_decision.yaml`的`require`字段中配置。车辆状态和全局路径始终是算法运行的基础输入。

### 2.3 输出发布

| Topic | 消息 | 说明 |
|---|---|---|
| `/local_decision/local_decision_frame` | `LocalDecisionFrameMsg` | 正式决策结果 |
| `/local_decision/local_scene_status` | `LocalSceneStatusMsg` | 场景、行为和故障摘要 |
| `/local_decision/debug_output` | `LocalDecisionDebugOutputMsg` | 输入、中间过程、最终决策、原因和耗时 |

当必需输入缺失或超时时，节点不再静默停发，而是发布安全停车决策：

- `BEHAVIOR_STOP_WAIT`；
- `PLANNER_MODE_STOP`；
- `need_stop=true`；
- `max_speed=0`；
- `allow_reverse=false`；
- Debug原因以`INPUT_NOT_READY:`开头。

### 2.4 ROS转换层

已经实现以下ROS消息到内部结构转换：

- `VehicleStateMsg → VehicleState`；
- `GlobalPathMsg → GlobalPath`；
- `RoadWidthContextMsg → RoadWidthContext`；
- `MapElementContextMsg → MapElementContext`；
- `EnvironmentContextMsg → EnvironmentContext`；
- `ObstacleMapContextMsg → ObstacleMapContext`；
- `ObstacleInfoArrayMsg → vector<ObstacleInfo>`；
- `LocalPlannerStatusMsg → LocalPlannerStatus`。

转换覆盖路径点、线、多边形、地图元素、栅格单元、矩形区域、结构化障碍物及预测轨迹等嵌套类型。

### 2.5 输入超时

配置位于：

```yaml
input_timeout:
  vehicle_state: 0.2
  global_path: 0.0
  road_width: 1.0
  map_elements: 0.0
  environment: 2.0
  obstacle_map: 0.5
  obstacles: 0.5
  planner_status: 0.5
```

超时小于等于0表示不进行年龄检查，适合只在路径变化时发布一次的全局路径和静态地图元素。动态车辆状态、障碍地图和障碍物必须设置有限超时。

### 2.6 线程模型

节点使用三个ROS回调线程：

- 输入回调只转换并更新缓存；
- 决策周期在锁内复制快照，算法在锁外运行；
- `processing_mutex`保证同一时刻最多执行一个决策周期；
- 如果前一周期未结束，新Timer周期会跳过并输出限频警告。

## 3. 独立编译

目标机目录：

```text
/opt/leador/planning_ws/src/
  ├─ ld_local_decision_output_msgs/
  └─ local_decision/
```

修改消息后必须先重新生成消息：

```bash
cd /opt/leador/planning_ws
source /opt/ros/noetic/setup.bash

catkin clean -y ld_local_decision_output_msgs local_decision

catkin build ld_local_decision_output_msgs \
  --force-cmake \
  --cmake-args -DCMAKE_BUILD_TYPE=Release

source devel/setup.bash

catkin build local_decision \
  --force-cmake \
  --cmake-args -DCMAKE_BUILD_TYPE=Release

source devel/setup.bash
```

检查：

```bash
test -x devel/lib/local_decision/local_decision_node
rospack find local_decision
rosmsg show ld_local_decision_output_msgs/ObstacleInfoArrayMsg
rosmsg show ld_local_decision_output_msgs/LocalDecisionFrameMsg
```

`local_decision/package.xml`已取消对`mpc_decision_adapter`的运行依赖，因此可以只编译消息包和`local_decision`。

## 4. 单元测试

已增加ROS输入转换测试，并接入`test_local_decision_engine`目标：

```bash
cd /opt/leador/planning_ws
source devel/setup.bash

catkin build local_decision --catkin-make-args run_tests
catkin_test_results
```

测试覆盖：

- 车辆状态；
- 全局路径和路径点；
- 障碍物地图及矩形区域；
- 结构化障碍物数组。

## 5. 启动

```bash
source /opt/ros/noetic/setup.bash
source /opt/leador/planning_ws/devel/setup.bash

roslaunch local_decision local_decision.launch
```

使用其他配置文件：

```bash
roslaunch local_decision local_decision.launch \
  config_file:=/absolute/path/to/local_decision.yaml
```

## 6. 运行检查

### 6.1 节点和Topic

```bash
rosnode info /local_decision_node

rostopic info /vehicle/state
rostopic info /planning/global_path
rostopic info /perception/obstacle_map

rostopic hz /local_decision/local_decision_frame
rostopic hz /local_decision/local_scene_status
rostopic hz /local_decision/debug_output
```

### 6.2 输入未就绪

未提供必需输入时：

```bash
rostopic echo -n 1 /local_decision/debug_output/decision_reason
```

预期：

```text
INPUT_NOT_READY: vehicle_state missing or stale
```

或：

```text
INPUT_NOT_READY: global_path missing or stale
INPUT_NOT_READY: required obstacle_map missing or stale
```

### 6.3 正常输出

输入齐全后检查：

```bash
rostopic echo -n 1 /local_decision/local_decision_frame
rostopic echo -n 1 /local_decision/local_scene_status
rostopic echo -n 1 /local_decision/debug_output
```

重点确认：

- `header.timestamp`持续更新；
- `global_path_summary.global_path_id`与输入一致；
- `local_route_context.path_match_valid=true`；
- `behavior_decision`和`planner_constraint`有效；
- `decision_reason`不再是`INPUT_NOT_READY`；
- `decision_latency_ms`在目标周期内。

## 7. 上游接入要求

1. 所有几何数据统一到`map`坐标系；
2. 距离单位为m、速度为m/s、角度为rad；
3. 障碍地图中的`occupancy_grid`按行优先，取值语义为`-1/0/100`；
4. `GlobalPathMsg.path_valid=true`且路径点数量满足匹配要求；
5. 车辆长宽必须为有效正数；
6. 动态输入的发布频率必须高于相应超时阈值要求；
7. 空障碍物列表也应周期发布空的`ObstacleInfoArrayMsg`，用于明确表达“当前没有障碍物”。

## 8. 当前验证边界

本地Windows环境没有ROS Noetic、Catkin和生成后的ROS消息头，因此本次完成了：

- XML语法检查；
- 消息文件与CMake注册检查；
- Subscriber、回调和转换函数覆盖检查；
- 配置名称与代码参数名称一致性检查；
- C++转换单元测试代码补充。

最终编译和运行测试必须在目标机`/opt/leador/planning_ws`执行第3～6节命令。
