## 1. 函数概述

### 1.1 基本信息

| 项目 | 说明 |
|------|------|
| **函数名** | `searchObstacleInPath` |
| **所属类** | `AutoPursuitPlanner` |
| **代码位置** | 第 4380-5400+ 行 |
| **代码行数** | 约 600+ 行 |

### 1.2 函数签名

```cpp
int AutoPursuitPlanner::searchObstacleInPath(geometry_msgs::Pose vehicle_pose)
```

### 1.3 返回值

| 返回值 | 含义 |
|--------|------|
| 0 | 无障碍物 / 成功规划绕障路径 |
| 1 | 有障碍物且无法绕避，需要停车 |
| 2 | 需要延时等待后再换道 |

### 1.4 核心功能

这是一个**复杂的动态路径规划函数**，主要功能包括：
1. 检测当前路径上的障碍物
2. 计算路径相对于参考线的偏移量
3. 尝试换道避障
4. 生成回归路线（避障后返回原路径）
5. 处理各种边界情况

---

## 2. 关键变量说明

### 2.1 路径相关

| 变量 | 类型 | 说明 |
|------|------|------|
| `global_plan_` | `vector<PoseStamped>` | **当前执行路径**（可动态修改） |
| `static_global_plan_` | `vector<PoseStamped>` | **静态参考路径**（原始路径，不变） |
| `local_plan` | `vector<PoseStamped>` | 当前路径的局部片段 |
| `local_static_plan` | `vector<PoseStamped>` | 静态路径的局部片段 |

### 2.2 偏移量相关

| 变量 | 类型 | 说明 |
|------|------|------|
| `local_offset` | `vector<double>` | 每个路径点相对参考线的**横向偏移量** |
| `offset_dis_` | `double` | 当前偏移距离（第一个点的偏移） |

### 2.3 索引相关

| 变量 | 类型 | 说明 |
|------|------|------|
| `point_index_nearest` | `unsigned int` | 距离车辆最近的路径点索引 |
| `look_ahead` | `unsigned int` | 前视点索引（检测范围终点） |
| `zero_lane_index` | `int` | 无车道区域的起始索引 |
| `local_obs_start` | `int` | 障碍物起始索引（局部） |
| `local_obs_end` | `int` | 障碍物结束索引（局部） |

### 2.4 车道相关

| 变量 | 类型 | 说明 |
|------|------|------|
| `left_lane_num_` | `int` | 左侧可用车道数 |
| `right_lane_num_` | `int` | 右侧可用车道数 |
| `lane_width_` | `double` | 车道宽度 |
| `obstype_` | `int` | 障碍物类型（0/2=停车模式，1=换道模式） |

---

## 3. 代码逻辑分解

### 3.1 阶段一：初始化与前置检查（4380-4434行）

```cpp
// 计算前视距离
double obs_detect_distance = cfg_obs_dist;
unsigned int look_ahead = point_index_nearest + int(obs_detect_distance/path_resolution_);

// 终点障碍检测
if(look_ahead > global_path_size_) {
    look_ahead = global_path_size_;
    if(cv_checkPointObs(static_global_plan_[look_ahead - 1], ...)) {
        return 1;  // 终点有障碍，无法到达
    }
}

// 检查换道模式
if(obstype_ == 0 || obstype_ == 2) {
    return 1;  // 停车模式，不换道
}

// 检查车道数
if(left_lane_num_ == 0 && right_lane_num_ == 0) {
    return 1;  // 无可用车道
}
```

**判断逻辑**：
- 若终点有障碍 → 返回1（停车）
- 若为停车模式 → 返回1
- 若无可用车道 → 返回1

---

### 3.2 阶段二：偏移量计算（4436-4474行）

```cpp
// 遍历路径点，计算每个点相对参考线的横向偏移
for(int i=point_index_nearest; i<(int)look_ahead; i++) {
    // 当前路径点
    Geolib::Point pt(global_plan_[i].pose.position.x, global_plan_[i].pose.position.y);
    // 参考路径点
    Geolib::Point refer_pt(static_global_plan_[i].pose.position.x,
                           static_global_plan_[i].pose.position.y,
                           tf::getYaw(static_global_plan_[i].pose.orientation));

    // 计算距离
    double dis1 = pt.distance(refer_pt);

    // 判断偏移方向（左正右负）
    if(Geolib::lineSideOfPoint(refer_pt, pt2, pt) == -1)
        local_offset.push_back(-dis1);
    else
        local_offset.push_back(dis1);
}
```

**偏移量含义**：
```
        ← 正偏移（左）
参考线 ═══════════════════
        → 负偏移（右）
```

---

### 3.3 阶段三：路径回归检测（4512-4560行）

当车辆距离静态路径较近（<0.4m）且静态路径无障碍时，重置当前路径为静态路径。

```cpp
double dis2staticplan = sqrt(...);  // 计算车辆到静态路径的距离

if(dis2staticplan < 0.4) {
    // 检测静态路径是否有障碍
    int obs_index = cv_getPointObs(check_path, ...);

    if(obs_index == -1) {  // 无障碍
        global_plan_ = static_global_plan_;  // 重置路径
        is_avoid_ = false;
        return 0;  // 成功回归
    }
}
```

**作用**：避障完成后，自动回归到原始参考路径。

---

### 3.4 阶段四：偏移量平滑处理（4562-4650行）

#### 3.4.1 末端偏移传播

反向遍历，将较大的偏移量向后传播，确保路径连续：

```cpp
for(int i=look_ahead; i>(int)point_index_nearest; i--) {
    if(fabs(local_offset[i - point_index_nearest]) > 0.005) {
        if(fabs(local_offset[i - point_index_nearest]) < 0.05) {
            break;  // 偏移较小，不需要处理
        }
        // 将偏移量向后传播
        for(int j=i; j<(int)look_ahead; j++) {
            local_offset[j - point_index_nearest] = local_offset[i - point_index_nearest];
            // 更新路径点坐标
        }
    }
}
```

#### 3.4.2 偏移突变修正

检测相邻点偏移量差值，若>0.5m则重新计算：

```cpp
for(int i=1; i<(int)local_offset.size()/2; i++) {
    if(fabs(local_offset[i] - local_offset[i-1]) > 0.5) {
        // 重新计算所有偏移量
        double tmp_robot_dis = ...; // 基于车辆当前位置计算
        for(int j=0; j<(int)local_offset.size(); j++) {
            local_offset[j] = tmp_robot_dis;
        }
        break;
    }
}
```

---

### 3.5 阶段五：障碍物检测（4653-4728行）

```cpp
// 1. 坐标系转换（map -> base_link）
for(int i=0; i<(int)local_plan.size(); i++) {
    tf::Pose current_pose_tf;
    tf::poseMsgToTF(Occupancy_pose_local, current_pose_tf);
    tf::Pose hermite_pose;
    tf::poseMsgToTF(local_plan[i].pose, hermite_pose);
    hermite_pose = current_pose_tf.inverse() * hermite_pose;
    tf::poseTFToMsg(hermite_pose, check_path[i].pose);
}

// 2. 碰撞检测
int obs_index = cv_getPointObs(check_path, chassis_left_width_, chassis_right_width_,
                                chassis_length_, chassis_baselink2back_);

// 3. 记录障碍物信息
if(obs_index != -1) {
    isstart = true;
    local_obs_start = obs_index;
    obstacle_index_ = obs_index + point_index_nearest;
    obstacle_distance_ = hypot(...);
}
```

---

### 3.6 阶段六：回归路线生成（4731-4834行）

当**当前路径无障碍**时，尝试生成回归路线：

```cpp
if(!isstart) {  // 当前路径无障碍
    int back_res = creatBackLine(local_static_plan, local_offset, back_path);

    if(back_res == 0) {
        // 不需要生成回归路线
    }
    else if(back_res == 1) {
        // 更新全局路径
        // 分割为三部分：已通过 + 新路径 + 未到达
        global_plan_ = ahead_point + back_path + left_point;
    }
    else {
        // 无法回归，返回停车
        return 1;
    }
    return 0;
}
```

**路径拼接示意**：
```
已通过部分    新生成路径(back_path)    未到达部分
[0...nearest] + [back_path]          + [end...goal]
     ↓              ↓                      ↓
  ahead_point   新的回归路线           left_point
```

---

### 3.7 阶段七：近距离障碍物处理（4882-5011行）

当障碍物距离太近（`local_obs_start < 10`）时：

```cpp
if(local_obs_start < 10) {
    // 尝试小幅偏移方案
    for(double fix_offset = -0.2; fix_offset <= 0.2; fix_offset += 0.05) {
        // 生成偏移后的路径
        // 检测是否有碰撞
        int obs_index = cv_getPointObs(check_path, ...);
        if(obs_index == -1) {
            // 找到可行路径
            return 0;
        }
    }
    return 1;  // 无法避障
}
```

---

### 3.8 阶段八：换道规划（5103-5400+行）

当有障碍物且可以换道时，进行换道规划：

```cpp
// 计算车道边界
double left_bound = 0.5*lane_width_ + left_lane_num_*lane_width_;
double right_bound = -0.5*lane_width_ - right_lane_num_*lane_width_;

// 遍历所有可能的车道
for(int i = 0; i < (left_lane_num_ + right_lane_num_ + 2); i++) {
    double tmp_offset = tmp_index * lane_width_;

    // 检查该偏移下是否有碰撞
    // 如果无碰撞，生成换道路径
    // 更新 global_plan_
}
```

---

## 4. 调用的关键函数

| 函数 | 功能 |
|------|------|
| `cv_checkPointObs()` | 单点碰撞检测 |
| `cv_getPointObs()` | 路径碰撞检测，返回第一个障碍物索引 |
| `creatBackLine()` | 生成回归路线 |
| `vehicle_move_point()` | 根据偏移量计算新的路径点坐标 |
| `checkAvoid()` | 检查避障状态 |
| `getTurnLightAvoid()` | 获取转向灯状态 |

---

## 5. 流程图

详见 [[Auto_Pursuit/searchObstacleInPath_flowchart.canvas]]

---

## 6. 使用场景

1. **正常行驶**：当前路径无障碍 → 检查是否需要回归静态路径
2. **换道避障**：检测到障碍物 → 计算换道路径 → 更新global_plan_
3. **近距离避障**：障碍物太近 → 尝试小幅偏移
4. **无法避障**：所有方案都失败 → 返回1，停车等待

---

## 7. 与其他函数的区别

| 特性 | searchObstacleInPath | searchObstacleInGlobalPath |
|------|---------------------|---------------------------|
| 换道功能 | ✅ 有 | ❌ 无 |
| 修改路径 | ✅ 动态修改 global_plan_ | ❌ 只读检测 |
| 复杂度 | 高（600+行） | 中等（150行） |
| 使用场景 | 需要动态避障时 | 简单障碍检测时 |
