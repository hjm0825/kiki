
## 概述

这三个函数都是 `AutoPursuitPlanner` 类中用于障碍物检测的核心函数，但它们的使用场景和检测策略各有不同。

---

## 1. searchObstacleInGlobalPath

### 函数签名

```cpp
unsigned int searchObstacleInGlobalPath();
unsigned int searchObstacleInGlobalPath(double left_width, double right_width, double chassis_length);
```

### 功能描述

在**全局路径（global_plan_）**上进行障碍物检测，判断机器人沿着当前全局路径行驶时是否会遇到障碍物。

### 返回值

| 返回值 | 含义 |
|--------|------|
| 0 | 未遇障 |
| 1 | 遇障 |
| 2 | 未遇障但需要减速 |

### 核心逻辑

1. **紧急停止检测**：首先检查 `e_stop_`、`e_stop_first_`、`risk_` 标志位，如果有紧急情况直接返回遇障

2. **计算检测范围**：
   - 前进模式：使用 `cfg_obs_dist` 作为检测距离
   - 后退模式（`direct_ == 2`）：使用 `cfg_obs_dist_back` 作为检测距离
   - 计算前视点 `look_ahead = point_index_nearest + obs_detect_distance / path_resolution_`

3. **路径提取与坐标转换**：
   - 从全局路径中提取 `point_index_nearest` 到 `look_ahead` 范围内的点
   - 将路径点从地图坐标系（map frame）转换到机器人坐标系（base_link frame）

4. **碰撞检测**：
   - 调用 `cv_getPointObs()` 函数进行碰撞检测
   - 使用底盘尺寸参数（`chassis_left_width_`, `chassis_right_width_`, `chassis_length_`, `chassis_baselink2back_`）

5. **结果处理**：
   - 如果检测到障碍物，记录障碍物索引（`obstacle_index_`）和距离（`obstacle_distance_`）
   - 调用 `pubDisplayObstacle()` 发布障碍物可视化信息

### 代码位置

- 第 2599-2740 行（带参数版本）
- 第 2744-2881 行（无参数版本）

---

## 2. searchObstacleInPath

### 函数签名

```cpp
int searchObstacleInPath(geometry_msgs::Pose vehicle_pose);
```

### 功能描述

在**动态规划路径**上进行障碍物检测，同时包含**换道避障**的逻辑。这是一个更复杂的函数，不仅检测障碍物，还会尝试生成绕障路径。

### 返回值

| 返回值 | 含义 |
|--------|------|
| 0 | 无障碍（或成功规划绕障路径） |
| 1 | 有障碍且无法绕避 |

### 核心逻辑

1. **终点障碍检测**：
   - 如果 `look_ahead > global_path_size_`，检查终点是否有障碍物

2. **换道条件判断**：
   - 检查 `obstype_`（障碍物类型）是否允许换道
   - 检查 `left_lane_num_` 和 `right_lane_num_` 是否有可用车道

3. **偏移量计算**：
   - 计算当前全局路径相对于静态参考路径（`static_global_plan_`）的横向偏移 `local_offset`
   - 检测偏移量突变并修正

4. **路径重置逻辑**：
   - 当车辆距离静态路径较近（< 0.4m）且无障碍时，将全局路径重置为静态路径

5. **障碍物检测与规划**：
   - 将局部路径转换到机器人坐标系
   - 调用 `cv_getPointObs()` 检测障碍物
   - 如果未检测到障碍物，调用 `creatBackLine()` 生成回归路线
   - 更新全局路径并发布

6. **全局路径更新**：
   - 将路径分为三部分：已通过部分、新生成路径、未到达部分
   - 重新组合并发布

### 关键特点

- **换道功能**：支持左右换道避障
- **路径平滑**：检测并修正偏移量突变
- **动态规划**：可以动态调整全局路径

### 代码位置

- 第 4380-4819 行

---

## 3. searchObstacleInRotatePath

### 函数签名

```cpp
bool searchObstacleInRotatePath(const double& sign);
```

### 功能描述

检测机器人在**原地旋转**时的路径上是否有障碍物。用于机器人需要原地转向调整朝向时的安全检测。

### 参数

- `sign`：旋转方向，正值为逆时针，负值为顺时针

### 返回值

| 返回值 | 含义 |
|--------|------|
| false | 旋转路径无障碍 |
| true | 旋转路径有障碍 |

### 核心逻辑

1. **生成旋转路径**：
   - 位置固定在原点 `(0, 0, 0)`
   - 每 5 度（0.017 * 5 弧度）采样一个检测点
   - 最多采样 7 个点（约 35 度范围）
   - 采样直到角度差超过 0.084 弧度（约 4.8 度）

2. **碰撞检测**：
   - 调用 `cv_getPointObs()` 检测每个旋转姿态下是否会发生碰撞

3. **结果处理**：
   - 使用静态变量 `findObstacle` 控制日志输出频率（每 200 次打印一次）

### 关键特点

- **位置不变**：只改变朝向，位置保持原点
- **角度采样**：使用固定步长（5 度）采样
- **轻量级检测**：检测逻辑相对简单

### 代码位置

- 第 2889-2937 行

---

## 三个函数的对比

| 特性 | searchObstacleInGlobalPath | searchObstacleInPath | searchObstacleInRotatePath |
|------|--------------------------|---------------------|--------------------------|
| **检测场景** | 沿全局路径直行 | 沿动态规划路径行驶 | 原地旋转 |
| **返回类型** | unsigned int (0/1/2) | int (0/1) | bool |
| **换道功能** | ❌ 无 | ✅ 有 | ❌ 无 |
| **路径修改** | ❌ 不修改 | ✅ 可动态修改全局路径 | ❌ 不修改 |
| **检测范围** | 配置的检测距离内 | 配置的检测距离内 | 35 度旋转范围 |
| **坐标系** | 需要坐标转换 | 需要坐标转换 | 机器人坐标系 |
| **复杂度** | 中等 | 高 | 低 |

---

## 调用关系

```
主控制循环
├── searchObstacleInPath(vehicle_pose)     // 动态规划时调用
│   └── cv_getPointObs()                   // 返回障碍物索引
│   └── cv_checkPointObs()                 // 单点碰撞检测（终点检测）
│   └── creatBackLine()                    // 生成回归路线
│
├── searchObstacleInGlobalPath()           // 沿全局路径检测
│   └── cv_getPointObs()                   // 返回障碍物索引
│
└── searchObstacleInRotatePath(sign)       // 原地旋转时调用
    └── cv_getPointObs()                   // 返回障碍物索引
```

---

## 底层碰撞检测函数说明

### cv_getPointObs vs cv_checkPathObs

这两个函数是**独立的**碰撞检测函数，功能相似但返回值不同：

| 函数 | 返回值 | 功能 |
|------|--------|------|
| `cv_getPointObs()` | `int` (索引 / -1) | 返回路径上**第一个**检测到障碍物的点的索引，无障碍返回 -1 |
| `cv_checkPathObs()` | `bool` | 只判断路径**是否有**障碍物，不返回具体位置 |

**注意**：虽然 `cv_getPointObs` 内部曾有调用 `cv_checkPathObs` 的代码，但该调用**已被注释掉**（第 4129-4134 行），因此两个函数目前是完全独立的实现。

### 实现原理

两个函数都使用 OpenCV 进行碰撞检测：
1. 根据底盘尺寸参数绘制矩形轮廓
2. 将轮廓与障碍物地图（`cv_map_`）做位与运算
3. 根据重叠像素判断是否碰撞

---

## 使用场景总结

1. **searchObstacleInGlobalPath**：
   - 机器人正常沿路径行驶时使用
   - 快速判断前方是否有障碍物
   - 用于静态避障决策

2. **searchObstacleInPath**：
   - 需要动态调整路径时使用
   - 支持换道避障
   - 用于复杂场景下的动态规划

3. **searchObstacleInRotatePath**：
   - 机器人需要原地转向时使用
   - 确保旋转过程中不会碰撞
   - 用于启动前或路径跟踪前的朝向调整
