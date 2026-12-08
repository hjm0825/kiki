# 起点规划功能迁移方案

## 1. 迁移范围

将 `local_path_planner（国轩）` 中已封装到 `startPlanning()` 的起点规划功能迁移到 `local_path_planner（胜宏）`。

本次只修改胜宏版中的以下两个文件：

- `auto_pursuit_local_planner/include/auto_pursuit_local_planner/auto_pursuit_planner.h`
- `auto_pursuit_local_planner/src/auto_pursuit_planner.cpp`

不修改 `CMakeLists.txt`、`package.xml` 和 `cfg/AutoPursuitPlanner.cfg`。

## 2. 头文件迁移

### 2.1 增加起点规划参数结构体

```cpp
struct startPlanningParams {
    int point_index_nearest;
    int look_ahead;
    double all_width;
    double left_bound;
    double right_bound;
    double dis2staticplan;
    double deviate_distance;
    double max_deviate_distance;
};
```

### 2.2 增加起点规划函数声明

```cpp
int startPlanning(
    bool& is_start_planning,
    startPlanningParams start_planning_params,
    geometry_msgs::Pose vehicle_pose,
    std::vector<geometry_msgs::PoseStamped> local_static_plan,
    std::vector<double>& local_offset);

int startPlanningProcess(
    geometry_msgs::Pose vehicle_pose,
    int point_index_nearest,
    int look_ahead,
    double all_width,
    double left_bound,
    double right_bound,
    std::vector<geometry_msgs::PoseStamped> local_static_plan,
    std::vector<double>& local_offset);

bool checkBackLine(
    int point_index_nearest,
    const std::vector<double>& local_offset);

bool generateBackLine(
    geometry_msgs::Pose vehicle_pose,
    int point_index_nearest,
    const std::vector<double>& local_offset,
    const std::vector<geometry_msgs::PoseStamped>& local_static_plan,
    std::vector<geometry_msgs::PoseStamped>& path);

void updateLocalPath(
    int point_index_nearest,
    std::vector<geometry_msgs::PoseStamped> best_path);
```

### 2.3 增加适配后的起点绕障接口

胜宏版 `generateAvoidObsatclePath()` 同时接收 `local_obs_start` 和 `local_obs_end`：

```cpp
bool generateAvoidObsatclePath(
    double offset_dis,
    double all_width,
    double sample_dis,
    int local_obs_start,
    int local_obs_end,
    double left_boundary,
    double right_boundary,
    std::vector<double>& local_offset,
    std::vector<geometry_msgs::PoseStamped> local_static_plan,
    std::vector<geometry_msgs::PoseStamped>& best_path);
```

### 2.4 增加起点规划状态

```cpp
bool is_start_planning = true;
```

保持与国轩版头文件中的定义一致。

## 3. 增加状态控制

### 3.1 `initialize()` 中关闭起点规划

```cpp
is_start_planning = false;
```

### 3.2 `setPlan()` 中打开起点规划

在新路径初始化完成后增加：

```cpp
is_start_planning = true;
```

### 3.3 `pathDeciderAndPlanning()` 放开起点规划入口

将胜宏当前的：

```cpp
if (is_bypass_status)
```

修改为：

```cpp
if (is_bypass_status || is_start_planning)
```

这样新路径下发后，即使当前不满足普通绕障条件，也可以进入 `searchObstacleInPath()` 执行起点规划。

## 4. `searchObstacleInPath()` 中的迁移

不增加或迁移 `getNearestPointIndex()`，继续使用胜宏现有流程维护的 `point_index_nearest`。

在生成 `local_plan`、`local_static_plan` 和 `local_offset` 之后，增加车道边界与总宽度计算：

```cpp
double left_bound =
    0.5 * lane_width_ + left_lane_num_ * lane_width_;

double right_bound =
    -0.5 * lane_width_ - right_lane_num_ * lane_width_;

double all_width =
    (left_lane_num_ + right_lane_num_ + 1) * lane_width_;
```

计算车辆到静态路网最近点的距离：

```cpp
double deviate_distance = 0.4;
double max_deviate_distance = 10.0;

double dis2staticplan =
    sqrt(
        pow(static_global_plan_[point_index_nearest].pose.position.x -
                vehicle_pose.position.x,
            2) +
        pow(static_global_plan_[point_index_nearest].pose.position.y -
                vehicle_pose.position.y,
            2));
```

组装参数并调用 `startPlanning()`：

```cpp
startPlanningParams start_planning_params;

start_planning_params.point_index_nearest = point_index_nearest;
start_planning_params.look_ahead = look_ahead;
start_planning_params.all_width = all_width;
start_planning_params.left_bound = left_bound;
start_planning_params.right_bound = right_bound;
start_planning_params.dis2staticplan = dis2staticplan;
start_planning_params.deviate_distance = deviate_distance;
start_planning_params.max_deviate_distance = max_deviate_distance;

int start_planning_status = startPlanning(
    is_start_planning,
    start_planning_params,
    vehicle_pose,
    local_static_plan,
    local_offset);

if (start_planning_status != 2) {
    return start_planning_status;
}
```

### 4.1 返回值语义

- `0`：起点规划成功，路径已经更新。
- `1`：起点规划失败，本周期停车。
- `2`：不需要或已经退出起点规划，继续胜宏原有规划流程。

## 5. 调整提前返回顺序

为了让起点规划优先执行，将以下判断移到 `startPlanning()` 调用之后：

```cpp
if (obstype_ == 0 || obstype_ == 2)
```

```cpp
if (left_lane_num_ == 0 && right_lane_num_ == 0)
```

以及胜宏当前在 `look_ahead` 到达路径末端时执行的终点障碍检测。

最终执行顺序：

```text
计算 look_ahead
    ↓
生成 local_static_plan/local_offset
    ↓
调用 startPlanning
    ↓
返回值不是 2 则直接返回
    ↓
执行 obstype_ 判断
    ↓
执行无车道判断
    ↓
执行终点障碍判断
    ↓
继续胜宏原有普通绕障
```

## 6. 迁移主体函数

从国轩版迁移并适配以下函数：

- `startPlanning()`
- `startPlanningProcess()`
- `checkBackLine()`
- `generateBackLine()`
- `generateAvoidObsatclePath()`
- `updateLocalPath()`

不迁移或覆盖胜宏已有的：

- `generateLeftSampleOffset()`
- `generateRightSampleOffset()`
- `optimizationofAvoidingObstacle()`
- `check_line_ok()`
- `check_line_ok_avoid()`
- `cv_getPointObs()`
- `cv_checkPathObs()`

不迁移终点规划相关函数：

- `reExtendGlobalPlan()`
- `endAreaAvoidObsatcleProcess()`
- `endAreaCreatBackLine()`

## 7. 适配胜宏左右采样接口

在 `startPlanningProcess()` 中检测到障碍后，保持国轩原有的起点计算：

```cpp
int obs_index = cv_getPointObs(...);

int front_index = int(path_dis_front_ / 0.05);

int local_obs_start = obs_index - front_index;

if (local_obs_start <= 0) {
    local_obs_start = 0;
}
```

胜宏版增加：

```cpp
int local_obs_end = obs_index;
```

然后调用适配后的 `generateAvoidObsatclePath()`：

```cpp
generateAvoidObsatclePath(
    offset_dis,
    all_width,
    sample_dis,
    local_obs_start,
    local_obs_end,
    left_bound,
    right_bound,
    local_offset,
    local_static_plan,
    best_path);
```

在 `generateAvoidObsatclePath()` 内调用胜宏现有左侧采样函数：

```cpp
generateLeftSampleOffset(
    tmp_offset,
    local_obs_start,
    local_obs_end,
    left_boundary,
    right_boundary,
    left_local_offset,
    local_static_plan,
    best_path);
```

右侧同样调用：

```cpp
generateRightSampleOffset(
    tmp_offset,
    local_obs_start,
    local_obs_end,
    left_boundary,
    right_boundary,
    right_local_offset,
    local_static_plan,
    best_path);
```

不新增不带 `local_obs_end` 的左右采样函数。

## 8. 碰撞检测坐标转换

只修改起点规划新增代码中的坐标转换。

### 8.1 `startPlanningProcess()` 中

将国轩形式：

```cpp
tf::poseMsgToTF(vehicle_pose, current_pose_tf);
```

修改为：

```cpp
tf::poseMsgToTF(Occupancy_pose_local, current_pose_tf);
```

### 8.2 `checkBackLine()` 中

将国轩形式：

```cpp
tf::poseMsgToTF(current_pose_, current_pose_tf);
```

修改为：

```cpp
tf::poseMsgToTF(Occupancy_pose_local, current_pose_tf);
```

其他用途不修改：

- 车辆到路网线的距离仍使用 `vehicle_pose.position`。
- 车辆与路网线的横向偏移仍使用 `vehicle_pose.position`。
- `generateBackLine()` 中车辆航向仍使用 `vehicle_pose.orientation`。
- 胜宏其他非起点规划代码中的 `current_pose_` 和 `vehicle_pose` 不修改。

统一的是“碰撞检测前将地图路径转换到栅格局部坐标”这一环节。

## 9. 修正 `startPlanningProcess()` 中的风险下标

国轩风险代码：

```cpp
Geolib::Point local_point =
    vehicle_move_point(
        local_static_plan[i + point_index_nearest],
        local_offset[i]);
```

迁移到胜宏时修改为：

```cpp
Geolib::Point local_point =
    vehicle_move_point(
        static_global_plan_[point_index_nearest + i],
        local_offset[i]);
```

对应朝向也使用相同的全局下标：

```cpp
pt.pose.orientation =
    static_global_plan_[point_index_nearest + i].pose.orientation;
```

确保位置和朝向采用相同索引体系。

## 10. 本次明确不做的内容

- 不迁移或新增最近点搜索函数。
- 不修改最近点搜索算法。
- 不修改无符号下标计算。
- 不把 `0.4`、`10.0` 和 `0.3` 改成配置参数。
- 不把代码中的 `0.05` 替换成 `path_resolution_`。
- 不额外增加输入、数组下标、短路径和采样步长保护。
- 不修改 `CMakeLists.txt`、`package.xml` 和 `cfg/AutoPursuitPlanner.cfg`。

## 11. 预期的起点规划流程

```text
setPlan()
  └─ is_start_planning = true
       ↓
pathDeciderAndPlanning()
  └─ is_bypass_status || is_start_planning
       ↓
searchObstacleInPath()
  └─ startPlanning()
       ├─ 距路网 < 0.4m：退出起点规划，继续正常规划
       ├─ 0.4m ≤ 距路网 ≤ 10m：执行 startPlanningProcess()
       │    ├─ 无障碍：生成回归路网线或保持当前偏移路径
       │    └─ 有障碍：调用胜宏左右采样函数生成起点绕障路径
       └─ 距路网 > 10m：规划失败，保持起点规划状态并在后续周期重试
```
