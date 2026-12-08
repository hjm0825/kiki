# computeVelocityCommands 函数工作流程分析

> 源码位置: `代码/auto_pursuit_local_planner_0.9.4222/src/auto_pursuit_planner.cpp`
> 函数行号: 6045-7079

---

## 函数签名

```cpp
bool AutoPursuitPlanner::computeVelocityCommands(
    sta_control_msgs::VehicleControl& control_cmd,
    geometry_msgs::Pose vehicle_pose,
    geometry_msgs::Pose target_pose,
    double target_speed,
    bool is_stop
)
```

### 参数说明

| 参数 | 类型 | 说明 |
|------|------|------|
| `control_cmd` | `VehicleControl&` | 输出参数，存储计算得到的控制指令 |
| `vehicle_pose` | `Pose` | 当前车辆位姿 |
| `target_pose` | `Pose` | 目标位姿（未直接使用） |
| `target_speed` | `double` | 目标速度 |
| `is_stop` | `bool` | 是否停车标志 |

### 返回值

| 返回值 | 含义 |
|--------|------|
| `true` | 控制指令有效，继续执行 |
| `false` | 出现异常/到达目标/需要重规划 |

---

## 时序工作流程

### 阶段 0: 初始化准备 (第6053-6083行)

```
开始执行
    │
    ▼
┌─────────────────────────────────────┐
│ 1. 获取占用位姿互斥锁               │
│    Occupancy_pose_local = Occupancy_pose_  │
│                                     │
│ 2. 调用 global_velocity.changeVelocity()  │
│    更新速度规划                     │
│                                     │
│ 3. 初始化 control_cmd 各字段为0     │
│    - linear.x/y = 0                 │
│    - angular.x/z = 0                │
│    - throttle/brake/steer = 0       │
│    - type = 2 (阿克曼模式)          │
│                                     │
│ 4. 更新风险等级 updateRiskLevel()   │
└─────────────────────────────────────┘
```

### 阶段 1: 位姿处理与预测 (第6095-6136行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ 1. 更新当前位姿                     │
│    current_pose_ = vehicle_pose     │
│    robot_pose.{x,y,yaw} 同步更新    │
│                                     │
│ 2. 检查定位状态                     │
│    checkLocation() [非首次控制时]   │
│                                     │
│ 3. 计算预测位姿                     │
│    predict_pose = current_pose_     │
│    + 转向延迟补偿                   │
│                                     │
│ 4. 记录日志信息                     │
│    control_log.ego_x/y/yaw等        │
└─────────────────────────────────────┘
```

### 阶段 2: 手动控制模式检查 (第6142-6187行)

```
    │
    ▼
┌──────────────────┐    是
│ is_handle_control_? ────────► 重新搜索最近点
│                  │            记录日志
└────────┬─────────┘            return true (退出)
         │ 否
         ▼
```

### 阶段 3: 角速度估计与启动延迟 (第6219-6242行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ 1. 估计角速度                       │
│    robot_w = Δyaw / Δtime           │
│    限幅 [-1.57, 1.57]               │
│                                     │
│ 2. 启动延迟处理                     │
│    if(first_control_)               │
│        记录启动时间                 │
│    if(启动时间 + 延迟 > 当前时间)   │
│        return true (等待延迟结束)   │
└─────────────────────────────────────┘
```

### 阶段 4: 搜索最近点索引 (第6245-6261行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ 在 [point_index_nearest-40,         │
│    point_index_nearest+200] 范围内  │
│ 搜索距离当前位置最近的路径点        │
│                                     │
│ 更新:                               │
│   - near_point_distance_            │
│   - point_index_nearest             │
│   - control_log.cte                 │
│                                     │
│ 生成预测轨迹                        │
│   generatePredictedTrajectory()     │
└─────────────────────────────────────┘
```

### 阶段 5: 目标检查 (第6265-6287行)

```
    │
    ▼
┌──────────────────────────────────────┐
│ 计算相对目标位置 local_goal_         │
│                                      │
│ if(接近终点 && 终点容差内)           │
│     if(距离目标太远)                 │
│         ► return false [远离目标]    │
│     else                             │
│         xy_tolerance_latch_ = true   │
└──────────────────────────────────────┘
```

### 阶段 6: 定位状态检查 (第6290-6322行)

```
    │
    ▼
┌──────────────────┐    locate_state_==2
│ 定位状态异常?    ├──────────────────► 制动停车
│                  │                    return true/false
│ locate_state_    │    locate_state_==3
│ == 2 or 3        ├──────────────────► 制动停车
└────────┬─────────┘                    return false
         │ 正常
         ▼
```

### 阶段 7: 横向偏差检查 (第6324-6394行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ 获取参考曲率 ref_curvature          │
│                                     │
│ 计算最小允许CTE:                    │
│   直线段用较小阈值                  │
│   弯道用较大阈值                    │
│                                     │
│ if(near_point_distance_ > min_cte)  │
│     ► return false [偏离路径太远]   │
└─────────────────────────────────────┘
```

### 阶段 8: 网格地图检查 (第6417-6440行)

```
    │
    ▼
┌──────────────────┐    > 5秒
│ gridmap 超时?    ├──────────────────► return false [无网格地图]
│                  │
│ (ros::Time::now()│    > 1秒
│  - gridmap_time_)├──────────────────► risk_ = 2 (降级)
└────────┬─────────┘
         │ 正常
         ▼
```

### 阶段 9: 差速底盘原地旋转 (第6442-6536行)

```
    │
    ▼
┌──────────────────┐    是 && chassistype_==10
│ 需要起始旋转?    ├──────────────────────────────┐
│ !is_first_fixed_ │                              │
└────────┬─────────┘                              ▼
         │ 否                          ┌─────────────────────┐
         │                             │ 检查航向角差        │
         │                             │ if(checkyaw OK)     │
         │                             │   is_first_fixed_   │
         │                             │   = true            │
         │                             │   return true       │
         │                             │                     │
         │                             │ 检查旋转路径障碍    │
         │                             │ if(有障碍)          │
         │                             │   return false      │
         │                             │                     │
         │                             │ 执行原地旋转        │
         │                             │ angular.z = ratio   │
         │                             │ return true         │
         │                             └─────────────────────┘
         ▼
```

### 阶段 10: 跟踪距离设置 (第6538-6552行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ 根据行驶方向设置跟踪距离:           │
│                                     │
│ if(direct_ == 2) [倒车]             │
│   followdis_ = speed * backward_ratio│
│   限制最小值                        │
│ else [前进]                         │
│   followdis_ = speed * forward_ratio│
│   限制最大最小值                    │
└─────────────────────────────────────┘
```

### 阶段 11: 风险等级处理 (第6556-6650行)

```
    │
    ▼
┌───────────────────────────────────────────────────────────┐
│                       risk_ == 1                          │
│ ┌──────────────────┐  紧急停车                            │
│ │ 风险等级判断     ├────────────────► brake=1             │
│ │                  │                  return false        │
│ │                  │                                      │
│ │ e_stop_ = true   │  急停按键                            │
│ │                  ├────────────────► brake=1             │
│ │                  │                  return true         │
│ │                  │                                      │
│ │ is_stop = true   │  停车状态(速度<0.05)                 │
│ │ && 低速          ├────────────────► 各指令=0            │
│ │                  │                  return false        │
│ └──────────────────┘                                      │
└───────────────────────────────────────────────────────────┘
         │ 正常
         ▼
```

### 阶段 12: 搜索跟踪点 (第6676-6711行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ 从最近点开始向前搜索                │
│ 找到距离 > followdis_ 的点          │
│ 作为跟踪点 point_index_follow       │
│                                     │
│ 获取跟踪点坐标                      │
│   follow_point.x/y                  │
│                                     │
│ 处理转向灯                          │
│   getTurnLight()                    │
└─────────────────────────────────────┘
```

### 阶段 13: 转向角计算 (第6712-6736行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ 计算曲率                            │
│   kappa = calcCurvature(            │
│       follow_point, predict_pose)   │
│                                     │
│ if(|kappa| > KAPPA_MIN_)            │
│   转弯半径 = 1/kappa                │
│   steer = atan2(车长, |半径|)       │
│   根据半径符号调整steer符号         │
└─────────────────────────────────────┘
```

### 阶段 14: 速度规划与平滑 (第6739-6847行)

```
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ 1. 获取基础规划速度                                         │
│    car_speed_set = new_velocity_plan_.vels[velocity_index]  │
│                                                             │
│ 2. CTE速度平滑                                              │
│    if(cte > max_cte_slow)                                   │
│        speed_by_cte = 最小速度                              │
│    else if(cte > min_cte_slow)                              │
│        线性插值降速                                         │
│                                                             │
│ 3. 加速限制                                                 │
│    car_speed_set ≤ start_speed + 0.1 * max_acc              │
│                                                             │
│ 4. 避障速度限制                                             │
│    if(is_avoid_)                                            │
│        限制最大避障速度                                     │
│                                                             │
│ 5. 风险降速                                                 │
│    if(risk_==2 || obstacle_type==2 || locate异常)           │
│        调用 decelerateWithSignal() 减速                     │
│                                                             │
│ 6. 最终加速度限制                                           │
│    car_speed_set ≤ last_speed_set + 0.1 * max_acc           │
│                                                             │
│ 7. 倒车速度限制                                             │
│    if(direct_==2)                                           │
│        car_speed_set = -min(|car_speed_set|, max_back)      │
└─────────────────────────────────────────────────────────────┘
```

### 阶段 15: 控制指令设置 (第6849-6880行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ 差速底盘控制指令:                   │
│   linear.x = car_speed_set          │
│   angular.x = kappa * ratio         │
│   angular.z = kappa * v * ratio     │
│   (低速时用设定速度替代实际速度)    │
│                                     │
│ 避障时增加角速度补偿                │
│   if(is_avoid_ && 差速底盘)         │
│       angular.z += 角度补偿         │
│                                     │
│ 低速时清零角速度                    │
│   if(|linear.x| < 0.001)            │
│       angular.x/z = 0               │
└─────────────────────────────────────┘
```

### 阶段 16: 阿克曼底盘指令设置 (第6896-6946行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ if(!xy_tolerance_latch_) [未到达]   │
│                                     │
│   throttle = car_speed_set * 3.6    │
│              (m/s → km/h)           │
│                                     │
│   steer = steer * ratio + offset    │
│   steer 限制变化率                  │
│   steer 限制最大角度                │
│                                     │
│   拖车模式额外限制转向角            │
│                                     │
│   检测打滑                          │
│     if(throttle与实际速度方向相反)  │
│         sliding_back_count_++       │
└─────────────────────────────────────┘
```

### 阶段 17: 障碍物停车检查 (第6949-6982行)

```
    │
    ▼
┌──────────────────┐    有障碍且速度≈0
│ 障碍物停车?      ├──────────────────► return false
│                  │
│ 越过终点?        ├──────────────────► return false
└────────┬─────────┘
         │ 正常
         ▼
```

### 阶段 18: 到达目标处理 (第6986-7069行)

```
    │
    ▼
┌──────────────────┐    否
│ xy_tolerance_latch_ ───────────────► [跳过]
│  (已到达容差范围)│
└────────┬─────────┘
         │ 是
         ▼
┌─────────────────────────────────────────────────┐
│ 1. 倒车入库保持                                 │
│    if(direct_==2 && keep_reverse_cnt>0)         │
│        return true                              │
│                                                 │
│ 2. 差速底盘终点旋转                             │
│    if(chassistype_==10 && !is_end_fixed_)       │
│        旋转至目标航向                           │
│        return true (旋转中)                     │
│                                                 │
│ 3. 停车                                         │
│    所有控制指令置零                             │
│    brake = 1.0                                  │
│    hold_brake_ = true                           │
│                                                 │
│ 4. 完成判断                                     │
│    if(|robot_real_speed_| < 0.005)              │
│        goal_reached_ = true                     │
└─────────────────────────────────────────────────┘
```

### 阶段 19: 结束与日志 (第7070-7078行)

```
    │
    ▼
┌─────────────────────────────────────┐
│ 设置 error_no = -7 (正常)           │
│ 记录 hold_brake_ 状态               │
│ 调用 recordLog()                    │
│                                     │
│ return true                         │
└─────────────────────────────────────┘
    │
    ▼
  结束
```

---

## 错误码对照表

| error_no | 含义 | 返回值 |
|----------|------|--------|
| -11 | 手动控制模式 | true |
| -8 | 启动延迟中 | true |
| -7 | 正常运行 | true |
| -6 | 保持倒车 | true |
| -5 | 终点旋转中 | true |
| -4 | 起始旋转中 | true |
| -3 | 起始旋转完成 | true |
| -2 | 从充电桩出发跳过旋转 | true |
| 1 | 无网格地图 | false |
| 2 | 转向饱和 | false |
| 3 | 偏离路径太远 | false |
| 4 | 旋转中有障碍 | false |
| 5 | 初始航向不可接受 | false |
| 7 | 紧急障碍 | false |
| 8 | 急停按键 | true |
| 9 | 障碍前方保持停止 | false |
| 10 | 障碍前方控制停止 | false |
| 11 | 越过终点 | false |
| 12 | 定位后退 | false |
| 13 | 滑行后退 | false |
| 15 | 远离目标 | false |
| 16 | 终点旋转时有障碍 | false |
| 21 | 定位异常(警告) | true |
| 22 | 定位异常(严重) | false |

---

## 关键成员变量

| 变量 | 作用 |
|------|------|
| `point_index_nearest` | 最近路径点索引 |
| `point_index_follow` | 跟踪目标点索引 |
| `followdis_` | 前视距离 |
| `near_point_distance_` | 横向偏差 (CTE) |
| `risk_` | 风险等级 (0正常, 1紧急, 2警告) |
| `direct_` | 行驶方向 (1前进, 2后退) |
| `is_avoid_` | 是否处于避障状态 |
| `xy_tolerance_latch_` | 是否进入**路径终点**容差范围（非跟踪点） |
| `goal_reached_` | 是否完成到达 |
| `hold_brake_` | 是否保持刹车 |
| `last_speed_set` | 上一周期设定速度 |
| `last_steer_set` | 上一周期设定转向角 |

---

## 调用的关键函数

| 函数 | 功能 |
|------|------|
| `global_velocity.changeVelocity()` | 更新速度规划 |
| `updateRiskLevel()` | 更新风险等级 |
| `checkLocation()` | 检查定位状态 |
| `generatePredictedTrajectory()` | 生成预测轨迹 |
| `calcRelativeCoordinate()` | 计算相对坐标 |
| `calcCurvature()` | 计算跟踪曲率 |
| `checkyaw()` | 检查航向角差异 |
| `searchObstacleInRotatePath()` | 检查旋转路径障碍 |
| `getTurnLight()` | 获取转向灯状态 |
| `decelerateWithSignal()` | 带信号减速 |
| `recordLog()` | 记录日志 |
| `displayObstacleLocation()` | 显示障碍物位置 |

---

## 总结

`computeVelocityCommands` 是自动追踪局部规划器的核心控制循环，按以下顺序执行：

1. **初始化** → 更新速度规划、清零指令、更新风险
2. **状态检查** → 手动模式、启动延迟、定位状态
3. **路径匹配** → 搜索最近点、检查目标/偏差
4. **安全检查** → 网格地图、风险等级、障碍物
5. **运动控制** → 旋转/跟踪点搜索/转向/速度规划
6. **指令输出** → 差速/阿克曼指令设置
7. **到达处理** → 终点旋转、停车完成

每个阶段都有明确的返回点和错误码，便于调试和状态追踪。
