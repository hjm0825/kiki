## 1. 整体功能概述

`auto_pursuit_planner.cpp` 是一个基于 ROS（Robot Operating System）的**本地路径规划器**，实现了 Pure Pursuit（纯跟踪）算法。该模块作为 `nav_planner_core::BaseLocalPlanner` 的插件，负责：

1. **路径跟踪控制** - 根据全局规划路径，计算车辆的速度和转向命令
2. **障碍物检测与避障** - 实时检测路径上的障碍物，进行避障决策
3. **速度规划** - 根据路径曲率、障碍物距离等因素动态调整速度
4. **状态管理** - 处理各种异常状态（急停、定位异常、偏离路径等）

### 支持的底盘类型
- **差速底盘** (chassistype = 10) - 支持原地旋转
- **阿克曼底盘** (chassistype = 20) - 车辆式转向

---

## 2. 函数分类与功能说明

### 2.1 初始化与配置类

| 函数名 | 功能说明 | 输入 | 输出 |
|--------|----------|------|------|
| `AutoPursuitPlanner()` | 构造函数，初始化成员变量 | 无 | 无 |
| `~AutoPursuitPlanner()` | 析构函数 | 无 | 无 |
| `initialize(name, tf, costmap_ros)` | 初始化函数（带costmap） | 名称, TF监听器, costmap | 无 |
| `initialize(name, tf)` | 核心初始化函数，加载参数、订阅话题、初始化发布器 | 名称, TF监听器 | 无 |

### 2.2 路径设置类

| 函数名 | 功能说明 | 输入 | 输出 |
|--------|----------|------|------|
| `setPlan(RoutePath, ind)` | 设置整条路径中的某一段 | 完整路径, 段索引 | bool |
| `setPlan(Curve)` | **核心函数**：设置当前路径段，初始化速度规划 | 曲线数据 | bool |
| `setLimit(Curve)` | 设置路径限制参数（速度、方向等） | 曲线数据 | bool |
| `setGlobalLimit(NavLimit)` | 设置全局限制参数 | 导航限制 | bool |

### 2.3 ROS回调函数（订阅者）

| 函数名 | 订阅话题 | 功能说明 |
|--------|----------|----------|
| `odomCallback` | `/odom` | 接收里程计数据，更新车辆实际速度 |
| `gridmapCallback` | `/occupancy_grid` | 接收栅格地图，用于障碍物检测 |
| `chassisCallback` | `/chassis_info` | 接收底盘信息（转向角） |
| `cloudCB` | `/segmented_cloud_pure` | 接收点云数据 |
| `locateTypeCallback` | `/locate_type` | 接收定位类型（GPS/DR） |
| `lidarPoseCallback` | `/pose` | 接收激光定位状态 |
| `riskCallback` | `/up_control_stop` | 接收风险等级（一级） |
| `riskAllCallback` | `/up_control_stop_all` | 接收风险等级（二级） |
| `eStopCallback` | `/trouble/diagnose` | 接收急停信号 |
| `contourCallback` | `/footprint_switch` | 动态调整车辆轮廓 |
| `stopDistanceCallback` | `/stop_distance` | 动态调整停车距离 |
| `cteStopCallback` | `/cte_switch` | 动态调整横向误差阈值 |
| `rainGradeCallback` | `/rain/gauge` | 接收雨量信息 |
| `tele_typeCB` | `/chassis/state` | 接收底盘状态（自动/手动） |
| `changeobsCB` | `/change_obs` | 动态调整障碍物检测距离 |

### 2.4 核心控制函数

| 函数名                                                                                      | 功能说明                | 输入                         | 输出   |
| ---------------------------------------------------------------------------------------- | ------------------- | -------------------------- | ---- |
| `computeVelocityCommands(control_cmd, vehicle_pose)`                                     | **主控制循环**：计算速度和转向命令 | 控制命令引用, 车辆位姿               | bool |
| `computeVelocityCommands(control_cmd, vehicle_pose, target_pose, target_speed, is_stop)` | 带目标参数的控制函数          | 控制命令, 位姿, 目标位姿, 目标速度, 停止标志 | bool |
| `isGoalReached()`                                                                        | 检查是否到达目标点           | 无                          | bool |
| `getError()`                                                                             | 获取错误码               | 无                          | int  |
| `getRunState()`                                                                          | 获取运行状态（是否绕障）        | 无                          | int  |

### 2.5 障碍物检测类

| 函数名 | 功能说明 | 输入 | 输出 |
|--------|----------|------|------|
| `searchObstacleInGlobalPath()` | 在全局路径上搜索障碍物 | 无 | unsigned int (0:无障, 1:有障, 2:减速) |
| `searchObstacleInGlobalPath(left_width, right_width, length)` | 自定义宽度的障碍物搜索 | 左右宽度, 长度 | unsigned int |
| `searchObstacleInPath(vehicle_pose)` | 在路径上搜索障碍物并尝试绕障 | 车辆位姿 | int |
| `searchObstacleInRotatePath(sign)` | 检查旋转路径是否有障碍物 | 旋转方向 | bool |
| `cv_getPointObs(path, left_width, right_width, length, back_dis)` | 使用OpenCV检测路径上的障碍物索引 | 路径点, 车辆尺寸 | int (-1:无障) |
| `cv_checkPathObs(path, widths, length, back_dis)` | 检查整条路径是否有障碍 | 路径, 尺寸参数 | bool |
| `cv_checkPointObs(point, widths, length, back_dis)` | 检查单点是否有障碍 | 点位, 尺寸参数 | bool |

### 2.6 几何计算类

| 函数名 | 功能说明 | 输入 | 输出 |
|--------|----------|------|------|
| `calcCurvature(target, robot_pose)` | 计算Pure Pursuit曲率 | 目标点, 机器人位姿 | double (曲率) |
| `calcRelativeCoordinate(point, current_pose)` | 计算点在机器人坐标系下的位置 | 世界点, 当前位姿 | geometry_msgs::Point |
| `calcAbsoluteCoordinate(current_pose, relative_pose)` | 相对坐标转绝对坐标 | 当前位姿, 相对位姿 | geometry_msgs::Pose |
| `calcInverseCoordinate(current_pose, abs_pose)` | 绝对坐标转相对坐标 | 当前位姿, 绝对位姿 | geometry_msgs::Pose |
| `calcNextPose(current_pose, ds, curv)` | 计算下一个位姿 | 当前位姿, 弧长, 曲率 | geometry_msgs::Pose |
| `normalize2pi(angle)` | 角度归一化到[-π, π] | 角度 | double |
| `checkyaw(yawrobot, yawgoal)` | 检查航向角是否满足容差 | 机器人航向, 目标航向 | bool |
| `getCollisionWidth(speed, ratio)` | 根据速度计算碰撞检测宽度 | 速度, 比例 | double |

### 2.7 速度规划类

| 函数名 | 功能说明 | 输入 | 输出 |
|--------|----------|------|------|
| `smoothAccelerate(expect_speed)` | 平滑加速处理 | 期望速度 | double |
| `smoothAccelerateInit()` | 初始化加速器 | 无 | 无 |
| `smoothAccelerateReset()` | 重置加速器 | 无 | 无 |
| `decelerateWithSignal(last_speed, end_speed, deceleration)` | 带信号的减速 | 上一速度, 目标速度, 减速度 | double |
| `speedPlanning(target_pose, target_speed, is_stop)` | 速度规划 | 目标位姿 | 目标速度, 停止标志 |

### 2.8 路径处理类

| 函数名 | 功能说明 | 输入 | 输出 |
|--------|----------|------|------|
| `smoothPath(path, weight_data, weight_smooth, tolerance)` | 路径平滑 | 路径, 权重参数 | 平滑后的路径 |
| `generatePredictedTrajectory()` | 生成预测轨迹 | 无 | 无 (发布) |
| `creatbeziercurve(mode, endpose, pointsize, path)` | 创建贝塞尔曲线 | 模式, 终点, 点数 | bool, 路径 |
| `check_line_ok(ori_path, offset, path, start_index, end_index)` | 检查偏移路径是否可行 | 原路径, 偏移量 | bool |
| `check_line_ok_new(...)` | 新版路径检查 | 同上 | bool |
| `updateClosestWaypoint(path, pose, waypoint_min, distance_min)` | 更新最近路径点 | 路径, 位姿 | 索引, 距离 |

### 2.9 状态检查与日志类

| 函数名 | 功能说明 | 输入 | 输出 |
|--------|----------|------|------|
| `checkLocation()` | 检查定位状态 | 无 | 无 |
| `updateRiskLevel()` | 更新风险等级 | 无 | 无 |
| `recordLog()` | 记录日志 | 无 | 无 |
| `resetLog()` | 重置日志数据 | 无 | 无 |
| `getRobotPose(global_pose)` | 获取机器人位姿 | 无 | bool, 位姿 |

### 2.10 可视化与发布类

| 函数名 | 功能说明 | 输入 | 输出 |
|--------|----------|------|------|
| `getTurnLight(turn_light)` | 获取转向灯状态 | 无 | 转向灯消息 |
| `getTurnLightAvoid(local_offset)` | 绕障时的转向灯 | 偏移量 | 无 |
| `displayObstacleLocation(widths, length, back_dis)` | 显示障碍物位置 | 尺寸参数 | 无 |
| `pubDisplayObstacle(obs_distance, baselink2front)` | 发布障碍物显示信息 | 距离, 前端距离 | 无 |
| `trajectoryToMarkers(paths, frame_id, markerArray)` | 轨迹转Marker | 轨迹, frame | MarkerArray |
| `footPrintToMarker(foot_print, frame_id, markerArray)` | 足迹转Marker | 足迹, frame | MarkerArray |

### 2.11 绕障决策类

| 函数名 | 功能说明 | 输入 | 输出 |
|--------|----------|------|------|
| `pathDecider()` | 绕障决策 | 无 | bool (是否绕障状态) |
| `pathDeciderAndPlanning(is_bypass_status, is_narrow, plan_speed, vehicle_pose)` | 绕障决策与规划 | 车辆位姿 | int, 状态, 速度 |
| `checkAvoid(local_offset)` | 检查绕障状态 | 偏移量 | 无 |
| `getBypassPlanStatusAndPath(is_planning_success, local_bypass_path)` | 获取绕障规划状态 | 无 | 状态, 路径 |
| `getAvoidancePoint(has_avoid_point, avoid_point)` | 获取绕障点 | 无 | 状态, 点 |
| `getLocalPath(local_plan_path)` | 获取局部路径 | 无 | 路径 |
| `getObstacleInfo(vehicle_index, obstacle_index, obstacle_distance)` | 获取障碍物信息 | 无 | 索引, 距离 |

---

## 3. 核心控制流程

```
computeVelocityCommands() 主循环
│
├── 1. 更新风险等级 updateRiskLevel()
├── 2. 获取当前位姿
├── 3. 检查定位状态 checkLocation()
├── 4. 搜索最近路径点
├── 5. 生成预测轨迹 generatePredictedTrajectory()
├── 6. 检查目标到达
├── 7. 检查定位/偏离异常
├── 8. 差速底盘：起始旋转对齐
├── 9. 计算跟踪距离
├── 10. 障碍物检测
│   ├── obstype=1: searchObstacleInPath() 绕障
│   └── 其他: searchObstacleInGlobalPath() 避停
├── 11. 速度规划 global_velocity.changeVelocity()
├── 12. 处理急停/风险停车
├── 13. 搜索跟踪点
├── 14. 计算曲率 calcCurvature()
├── 15. 计算转向角/角速度
├── 16. 速度平滑与限制
├── 17. 发送控制命令
└── 18. 记录日志 recordLog()
```

---

## 4. 关键变量说明

### 4.1 配置参数
| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| `cfg_max_linear` | 最大前进速度 | 1.0 m/s |
| `cfg_max_linear_back` | 最大后退速度 | 0.2 m/s |
| `cfg_max_steering` | 最大转向角 | 0.758 rad |
| `cfg_forward_followdis_max/min` | 前进跟踪距离范围 | 0.6-2.5 m |
| `cfg_obs_dist` | 前方障碍物检测距离 | 2.5 m |
| `cfg_cte_stop` | 横向误差停车阈值 | 0.6 m |
| `cfg_max_acc` | 最大加速度 | 0.25 m/s² |
| `cfg_max_deacc` | 最大减速度 | 0.1 m/s² |

### 4.2 状态变量
| 变量名 | 说明 |
|--------|------|
| `point_index_nearest` | 最近路径点索引 |
| `point_index_follow` | 跟踪点索引 |
| `obstacle_index_` | 障碍物点索引 |
| `obstacle_distance_` | 障碍物距离 |
| `is_avoid_` | 是否处于绕障状态 |
| `risk_` | 风险等级 (0/1/2) |
| `direct_` | 行驶方向 (1:前进, 2:后退) |
| `goal_reached_` | 是否到达目标 |

---

## 5. Canvas 图表

- [[auto_pursuit_call_graph.canvas]] - 函数调用关系图
- [[auto_pursuit_io_graph.canvas]] - 输入输出关系图
- [[auto_pursuit_logic_flow.canvas]] - 功能实现逻辑图

---

## 6. 依赖关系

### 外部依赖
- ROS (ros/ros.h, tf, nav_msgs, geometry_msgs, std_msgs)
- OpenCV (cv::Mat 用于障碍物检测)
- PCL (点云处理)
- Glog (日志系统)

### 内部依赖
- `velocity_set.cpp` - 速度规划模块
- `hermite_curve.cpp` - Hermite曲线生成
- `object_collision.cpp` - 碰撞检测
- `strategy.cpp` - 策略模块
- `debug.cpp` - 调试模块

---

## 7. 错误码说明

| error_no | 说明 |
|----------|------|
| -1 ~ -8 | 正常状态 (延迟、旋转等) |
| 1 | 无栅格地图 |
| 2 | 转向角饱和 |
| 3 | 偏离路径太远 |
| 4 | 旋转时遇障 |
| 5 | 初始航向不可接受 |
| 6 | 绕障失败 |
| 7 | 紧急停车 (risk=1) |
| 8 | 急停按钮 |
| 9 | 前方障碍物停车 |
| 10 | 控制停车 |
| 11 | 超过目标点 |
| 12 | 定位后移 |
| 15 | 距离目标太远 |
| 21/22 | 定位异常 |
