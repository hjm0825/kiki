move_base.cpp 代码分析
## 一、文件整体功能

`move_base.cpp` 是 ROS 导航系统中的核心文件，实现了机器人自主导航的完整功能。主要职责包括：

1. **路径规划与管理**：接收目标点，请求全局路径规划，并根据不同场景（交通区域、定位切换区域、等待点等）对路径进行重新配置
2. **运动控制**：根据规划的路径计算速度指令，控制机器人沿路径行驶
3. **状态管理**：管理导航状态机（规划中、控制中、清除障碍等状态）
4. **障碍物处理**：检测障碍物并进行避障或等待重规划
5. **交通调度**：处理交通区域的进入/等待逻辑
6. **定位切换**：处理激光/GPS等不同定位方式的切换
7. **状态发布**：发布机器人状态、心跳、路径等信息

---

## 二、全局变量

| 变量名                 | 类型                                        | 功能描述                                 |
| ------------------- | ----------------------------------------- | ------------------------------------ |
| `ispause_`          | bool                                      | 暂停标志                                 |
| `isreset_`          | bool                                      | 重置标志                                 |
| `isstop_`           | bool                                      | 停止标志                                 |
| `isobs_`            | bool                                      | 障碍物标志                                |
| `state_`            | MoveBaseState                             | 状态机状态（PLANNING/CONTROLLING/CLEARING） |
| `traffic_run_`      | bool                                      | 交通区域通行标志                             |
| `traffic_wait_`     | bool                                      | 交通区域等待标志                             |
| `locate_run_`       | bool                                      | 定位切换通行标志                             |
| `locate_wait_`      | bool                                      | 定位切换等待标志                             |
| `cross_run_`        | bool                                      | 交叉口通行标志                              |
| `cross_wait_`       | bool                                      | 交叉口等待标志                              |
| `up_obs_control_`   | bool                                      | 上位障碍物控制标志                            |
| `nav_pause_signal_` | bool                                      | 导航暂停信号                               |
| `is_nav_`           | bool                                      | 是否正在导航                               |
| `global_route_`     | sta_nav_msgs::RoutePath                   | 全局路径                                 |
| `ori_route_`        | sta_nav_msgs::RoutePath                   | 原始路径                                 |
| `global_path_`      | vector&lt;geometry_msgs::Point&gt;        | 全局路径点集                               |
| `traffic_area_`     | vector&lt;vector&lt;Geolib::Point&gt;&gt; | 交通区域多边形                              |
| `stop_points_`      | vector&lt;geometry_msgs::Point&gt;        | 停车点                                  |
| `wait_points_`      | vector&lt;geometry_msgs::Point&gt;        | 等待点                                  |
| `cross_check_area_` | vector&lt;vector&lt;Geolib::Point&gt;&gt; | 交叉口检查区域                              |
| `locate_area_`      | vector&lt;vector&lt;Geolib::Point&gt;&gt; | 定位切换区域                               |
| `publish_control_`  | sta_control_msgs::VehicleControl          | 当前发布的控制指令                            |

---

## 三、函数列表及功能说明

### 3.1 构造函数与析构函数

| 函数名 | 功能描述 | 输入 | 输出 |
|--------|----------|------|------|
| `MoveBase(tf::TransformListener& tf)` | 构造函数，初始化所有ROS订阅者、发布者、服务、线程 | tf变换监听器 | 初始化的MoveBase对象 |
| `~MoveBase()` | 析构函数，释放资源、停止线程、发布零速度 | 无 | 无 |

### 3.2 回调函数（Callback Functions）

| 函数名                         | 触发Topic/Service                    | 功能描述          | 输入                              | 输出/影响                          |
| --------------------------- | ---------------------------------- | ------------- | ------------------------------- | ------------------------------ |
| `odomCallback`              | `/chassis/odom`                    | 更新机器人原始速度     | nav_msgs::Odometry              | 更新 `robot_raw_speed_`          |
| `controlmodeCB`             | `/chassis/state`                   | 更新控制模式（自动/手动） | std_msgs::UInt8MultiArray       | 更新 `control_mode_`             |
| `navrunstateCB`             | `/nav/up_run_stste`                | 更新上位运行状态      | geometry_msgs::PointStamped     | 更新 `up_run_state_`             |
| `gpsInfoCB`                 | `/nav/gps_info`                    | 更新GPS信息       | std_msgs::Float64MultiArray     | 更新 `gps_info_`                 |
| `navpauseCB`                | `/nav/nav_pause`                   | 设置导航暂停/继续     | geometry_msgs::PointStamped     | 更新 `nav_pause_signal_`         |
| `trafficstateCB`            | `/ui/traffic_state`                | 处理交通状态信号      | geometry_msgs::PointStamped     | 更新 `traffic_run_`              |
| `replantimesetCB`           | `/set_replan_time`                 | 设置重规划等待时间     | std_msgs::UInt32                | 更新 `wait_obs_time_`            |
| `pauseCB`                   | `/pause_point`                     | 暂停/继续切换       | 无参数触发                           | 切换 `ispause_`                  |
| `handleGoalCB`              | `/ui/goal_reached`                 | 手动确认到达目标      | 无参数触发                           | 设置 `haldle_goal_reached_=true` |
| `uipauseCB`                 | `/ui/pause`                        | UI暂停请求        | 无参数触发                           | 设置 `locate_pause_=true`        |
| `uicontinueCB`              | `/ui/continue`                     | UI继续请求        | 无参数触发                           | 设置 `locate_pause_=false`       |
| `resetCB`                   | `/reset_local_point`               | 重置导航状态        | 无参数触发                           | 设置 `isreset_=true`             |
| `signalCB`                  | `/ui/traffic_signal`               | 交通信号回调        | sta_traffic_msgs::TrafficSignal | 更新 `traffic_run_`              |
| `upcontrolCB`               | `/up_control`                      | 上位控制信号        | geometry_msgs::PointStamped     | 更新 `traffic_run_`              |
| `locatecontrolCB`           | `/locate_control`                  | 定位切换控制        | geometry_msgs::PointStamped     | 更新 `locate_run_`               |
| `crosscheckcontrolCB`       | `/crosscheck_control`              | 交叉口检查控制       | geometry_msgs::PointStamped     | 更新 `cross_run_`                |
| `upObsCB`                   | `/up_obs`                          | 上位障碍物状态       | geometry_msgs::PointStamped     | 更新 `up_obs_control_`           |
| `respawnPathCB`             | `/respawn_path`                    | 接收重生路径        | sta_nav_msgs::RoutePath         | 更新 `respawn_route_`            |
| `routemapCB`                | `/json_route_map`                  | 接收路网地图        | sta_nav_msgs::GeometryGraph     | 解析并存储交通区域、停车点等                 |
| `updateStaticObsDistanceCB` | `/environment/static_obs/distance` | 更新静态障碍物距离     | std_msgs::Float64               | 更新 `static_obs_distance_`      |

### 3.3 核心控制函数

| 函数名 | 功能描述 | 输入 | 输出 | 调用者 | 被调用函数 |
|--------|----------|------|------|--------|------------|
| `executeCb` | Action主执行函数，包含导航主循环 | move_base_msgs::MoveBaseGoalConstPtr | Action结果 | ActionServer | getRobotPose, requestPath, reconfigurePath, computeVelocityCommands等 |
| `requestPath` | 请求路径规划服务 | geometry_msgs::Pose start, MoveBaseGoal goal | sta_nav_msgs::RoutePath | executeCb | route_path_client_.call, reconfigurePath |
| `requestUnStopPath` | 请求多点不停车路径 | geometry_msgs::Pose start, vector停靠点 | sta_nav_msgs::RoutePath | executeCb | route_path_client_.call, reconfigurePath |

### 3.4 路径配置函数

| 函数名 | 功能描述 | 输入 | 输出 | 调用者 | 被调用函数 |
|--------|----------|------|------|--------|------------|
| `reconfigurePath` | 路径重配置主函数，处理拼接、交通、等待、定位切换 | sta_nav_msgs::RoutePath& plan | bool成功与否 | requestPath | createCurvePath, reconfigureTraffic, reconfigureWait, reconfigureChangeLocate, reconfigureCrossCheck, publishGlobalPath |
| `reconfigureTraffic` | 根据停车点打断路径 | sta_nav_msgs::RoutePath& plan | bool | reconfigurePath | - |
| `reconfigureWait` | 根据等待点打断路径 | sta_nav_msgs::RoutePath& plan | bool | reconfigurePath | - |
| `reconfigureChangeLocate` | 根据定位切换区域打断路径 | sta_nav_msgs::RoutePath& plan | bool | reconfigurePath | - |
| `reconfigureCrossCheck` | 根据交叉口检查区域打断路径 | sta_nav_msgs::RoutePath& plan | bool | reconfigurePath | - |
| `reconfigureVel` | 根据曲率配置速度（未完成） | sta_nav_msgs::Curve& curve | bool | - | - |
| `createCurvePath` | 创建曲线路径（预录点/矢量/文件/自由规划） | sta_nav_msgs::Curve& curve | bool | reconfigurePath | addpoints, free_path_client_.call |
| `controlpath2routepath` | 控制路径转换为路由路径格式 | ControlPath, RoutePath& | bool | executeCb | publishGlobalPath |

### 3.5 辅助函数（全局函数）

| 函数名 | 功能描述 | 输入 | 输出 |
|--------|----------|------|------|
| `addline` | 根据线段起点终点内插轨迹点 | start, end, path& | 填充path |
| `addarc` | 根据圆弧内插轨迹点 | start, end, center, radius, path& | 填充path |
| `addpoints` | 为曲线添加内插点（直线/圆弧） | sta_nav_msgs::Curve& | bool |
| `checkyaw` | 检查两个航向角是否在容差范围内 | yawrobot, yawgoal, theta_tolerance | bool |

### 3.6 状态与工具函数

| 函数名 | 功能描述 | 输入 | 输出 | 调用者 |
|--------|----------|------|------|--------|
| `getRobotPose` | 通过TF获取机器人当前位姿 | tf::Stamped&lt;tf::Transform&gt;& | bool | executeCb, pubStateThread |
| `getLimit` | 根据位置获取当前路段的限制参数 | x, y, NavLimit& | bool | executeCb |
| `getDefaultLimit` | 获取默认限制参数 | Curve& | bool | requestPath |
| `resetState` | 重置所有状态标志 | 无 | 无 | executeCb |
| `sendActionResult` | 发布Action结果 | bool result | 无 | executeCb |

### 3.7 发布函数

| 函数名 | 功能描述 | 发布Topic | 调用者 |
|--------|----------|-----------|--------|
| `publishZeroVelocity` | 发布零速度停车 | `cmd_vel`, `vehiclecontrol` | executeCb |
| `publishGlobalPath` | 发布全局路径用于可视化 | `/move_base/GlobalPlanner/plan` | reconfigurePath |
| `publishControlPath` | 发布控制路径 | `/control_path` | - |
| `publishEmptyPath` | 发布空路径清除显示 | `/move_base/GlobalPlanner/plan` | resetState |
| `pubStateThread` | 状态发布线程（10Hz） | `/vehicle_state`, `/task/realtime/info` | 构造函数(线程启动) |
| `pubheartbeatThread` | 心跳发布线程（1Hz） | `/nav/move_base/heartbeat` | 构造函数(线程启动) |
| `DeciderScenePub` | 发布决策场景 | `/decider_scene` | pubStateThread |

### 3.8 决策器相关函数

| 函数名 | 功能描述 | 输入 | 输出 |
|--------|----------|------|------|
| `setDeciderInput` | 设置决策器输入参数 | vehicle_pose | 无 |
| `DeciderSceneCallBack` | 决策场景服务回调 | Request | Response |
| `updateIntersectionSceneStatus` | 更新路口场景状态 | vehicle_pose, junction_check_area | bool |

---

## 四、函数调用关系

### 4.1 主要调用链

```
[ActionServer] executeCb()
    ├── getRobotPose()
    ├── requestPath()
    │   ├── route_path_client_.call()
    │   └── reconfigurePath()
    │       ├── createCurvePath()
    │       │   └── addpoints()
    │       ├── reconfigureTraffic()
    │       ├── reconfigureWait()
    │       ├── reconfigureChangeLocate()
    │       ├── reconfigureCrossCheck()
    │       └── publishGlobalPath()
    ├── wait_checker::checkWait()
    ├── wait_checker::checkLocateWait()
    ├── wait_checker::checkCrossWait()
    ├── auto_pursuit_control_->setPlan()
    ├── auto_pursuit_control_->isGoalReached()
    ├── setDeciderInput()
    │   ├── getLimit()
    │   ├── g_scene_decider.SetXXX()
    │   └── updateIntersectionSceneStatus()
    ├── g_scene_decider.SceneDeciderProcess()
    ├── auto_pursuit_control_->computeVelocityCommands()
    ├── publishZeroVelocity()
    ├── resetState()
    │   └── publishEmptyPath()
    └── sendActionResult()
```

### 4.2 线程函数调用

```
[Thread] pubStateThread()
    ├── DeciderScenePub()
    ├── tf_.lookupTransform()
    └── robot_state_pub_.publish()

[Thread] pubheartbeatThread()
    └── heartbeat_pub_.publish()
```

### 4.3 回调函数调用

```
[Topic Callbacks]
routemapCB()          → 解析并存储区域信息
pauseCB()             → 切换ispause_状态
resetCB()             → 触发isreset_
upObsCB()             → 触发up_obs_control_
trafficstateCB()      → 更新traffic_run_
locatecontrolCB()     → 更新locate_run_
crosscheckcontrolCB() → 更新cross_run_
```

---

## 五、输入输出关系

### 5.1 ROS订阅（输入）

| Topic | 消息类型 | 回调函数 | 功能 |
|-------|----------|----------|------|
| `/chassis/odom` | nav_msgs::Odometry | odomCallback | 获取里程计速度 |
| `/chassis/state` | std_msgs::UInt8MultiArray | controlmodeCB | 获取控制模式 |
| `/nav/up_run_stste` | geometry_msgs::PointStamped | navrunstateCB | 上位运行状态 |
| `/nav/gps_info` | std_msgs::Float64MultiArray | gpsInfoCB | GPS信息 |
| `/nav/nav_pause` | geometry_msgs::PointStamped | navpauseCB | 导航暂停信号 |
| `/up_control` | geometry_msgs::PointStamped | upcontrolCB | 上位控制信号 |
| `/up_obs` | geometry_msgs::PointStamped | upObsCB | 障碍物信号 |
| `/pause_point` | geometry_msgs::PointStamped | pauseCB | 暂停信号 |
| `/ui/pause` | geometry_msgs::PointStamped | uipauseCB | UI暂停 |
| `/ui/continue` | geometry_msgs::PointStamped | uicontinueCB | UI继续 |
| `/ui/goal_reached` | geometry_msgs::PointStamped | handleGoalCB | 手动到达确认 |
| `/ui/traffic_state` | geometry_msgs::PointStamped | trafficstateCB | 交通状态 |
| `/reset_local_point` | geometry_msgs::PointStamped | resetCB | 重置信号 |
| `/set_replan_time` | std_msgs::UInt32 | replantimesetCB | 重规划时间 |
| `/locate_control` | geometry_msgs::PointStamped | locatecontrolCB | 定位控制 |
| `/crosscheck_control` | geometry_msgs::PointStamped | crosscheckcontrolCB | 交叉口控制 |
| `/respawn_path` | sta_nav_msgs::RoutePath | respawnPathCB | 重生路径 |
| `/json_route_map` | sta_nav_msgs::GeometryGraph | routemapCB | 路网地图 |
| `/environment/static_obs/distance` | std_msgs::Float64 | updateStaticObsDistanceCB | 静态障碍物距离 |

### 5.2 ROS发布（输出）

| Topic                           | 消息类型                             | 功能      |
| ------------------------------- | -------------------------------- | ------- |
| `cmd_vel`                       | geometry_msgs::Twist             | 速度指令    |
| `/move_base/vehiclecontrol`     | sta_control_msgs::VehicleControl | 车辆控制指令  |
| `/move_base/GlobalPlanner/plan` | nav_msgs::Path                   | 全局路径可视化 |
| `/control_path`                 | nav_msgs::Path                   | 控制路径可视化 |
| `/vehicle_state`                | sta_ui_msgs::VehicleState        | 车辆状态    |
| `/task/realtime/info`           | std_msgs::UInt8MultiArray        | 任务实时信息  |
| `/nav/move_base/heartbeat`      | std_msgs::Bool                   | 心跳      |
| `/obstime_count`                | geometry_msgs::PointStamped      | 障碍物等待计数 |
| `/nav/current_limit`            | sta_nav_msgs::NavLimit           | 当前限制    |
| `/change_locate`                | std_msgs::String                 | 定位切换指令  |
| `/global_route_path`            | sta_nav_msgs::RoutePath          | 全局路由路径  |
| `/action_result`                | geometry_msgs::PointStamped      | 动作结果    |
| `/ui/traffic_state/reply`       | geometry_msgs::PointStamped      | 交通状态回复  |
| `/compute_time`                 | geometry_msgs::PointStamped      | 计算时间    |
| `/decider_scene`                | decider_msgs::DeciderScene       | 决策场景    |

### 5.3 ROS服务

| 服务 | 类型 | 功能 |
|------|------|------|
| `/callroutepath` | sta_nav_srvs::GetRoutePath | 请求路网路径规划 |
| `/callfreepath` | sta_nav_srvs::GetRoutePath | 请求自由路径规划 |
| `/decider_scene_service` | GetDeciderSceneService | 提供决策场景服务 |

---

## 六、状态机

```
PLANNING → CONTROLLING → CLEARING
    ↓          ↓            ↓
(规划中)    (控制中)    (清除障碍)
```

### 状态转换条件：
- **PLANNING → CONTROLLING**: 路径规划成功
- **CONTROLLING → CLEARING**: 遇到障碍物且需要重规划
- **CLEARING → PLANNING**: 障碍物清除或超时重规划
- **任意状态 → PLANNING**: 重置(resetState)

---

## 七、关联Canvas图

1. [[move_base_函数调用关系.canvas]] - 函数调用关系图
2. [[move_base_输入输出关系.canvas]] - ROS Topic/Service输入输出关系图
3. [[move_base_功能实现逻辑.canvas]] - 功能实现逻辑流程图

---

## 八、关键数据流

```
[外部输入]                    [内部处理]                    [外部输出]

MoveBaseGoal ──────────────► executeCb()
                                 │
/json_route_map ──► routemapCB() │
                        │        │
                        ▼        │
              解析traffic_area_  │
              stop_points_等     │
                                 │
                        ┌────────┴────────┐
                        ▼                 ▼
              requestPath()      getRobotPose()
                   │                    │
                   ▼                    │
             reconfigurePath()          │
                   │                    │
                   ▼                    │
          createCurvePath()             │
          reconfigureTraffic()          │
          reconfigureWait()             │
                   │                    │
                   ▼                    ▼
            ┌──────────────────────────────┐
            │   auto_pursuit_control_      │
            │   computeVelocityCommands()  │
            └──────────────────────────────┘
                         │
                         ▼
                   ┌─────────────┐
                   │ cmd_vel     │───────────► 底盘控制
                   │ vehiclecontrol│
                   └─────────────┘
```
