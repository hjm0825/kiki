# MPC 算法接口与动态库交付实施方案

## 1. 目标

将当前 MPC 规划算法封装成可交付的算法接口和动态库，供其他模块调用。

交付目标：

```text
libmpc_planner_sdk.so        对外动态库
mpc_planner_sdk.h            对外稳定头文件
config/                      默认配置文件
solver/                      acados/forces 生成文件及依赖库
example/                     调用示例
README/接口说明              集成说明
```

其他模块不需要直接理解当前工程内部的 `Planner`、`Solver`、`ControllerModule`、`RealTimeData` 等复杂结构，只需要按接口填入车辆状态、参考线、障碍物、局部决策结果，然后调用一次 `solve` 得到轨迹和控制量。

## 2. 推荐总体方案

推荐采用“双层接口”：

```text
外部稳定接口层：mpc_planner_sdk.h / libmpc_planner_sdk.so
内部算法实现层：复用当前 Planner、Solver、modules、data_types
```

结构如下：

```text
其他模块
  |
  | include mpc_planner_sdk.h
  | link libmpc_planner_sdk.so
  v
MPC SDK Wrapper
  |
  | 类型转换、参数检查、异常保护、内存管理
  v
当前 MPC Planner 内部实现
  |
  | Planner::solveMPC(...)
  v
Solver / Modules / Acados
```

不建议其他模块直接链接当前 `Planner` 类作为长期接口，原因是：

- 当前接口暴露了 `Eigen`、`std::vector`、`std::string`、YAML、ROS 工具类等内部依赖。
- C++ ABI 对编译器版本、STL 版本、编译选项比较敏感。
- 后续内部模块重构会影响调用方。
- 外部模块只需要“输入状态/障碍物/参考线，输出轨迹/控制量”，不应该关心内部模块细节。

因此建议对外提供一个稳定的 C ABI 或轻量 C++ Facade。

## 3. 接口形式选择

### 3.1 方案 A：C++ 接口

适合场景：

```text
调用方和 MPC 使用相同编译器
同一套 Ubuntu/ROS 环境
同一家公司内部模块
允许暴露 Eigen/std::vector
```

优点：

- 开发快。
- 类型表达能力强。
- 和当前工程衔接方便。

缺点：

- ABI 稳定性弱。
- 调用方需要依赖 Eigen、yaml-cpp 等。
- 后续接口变更容易影响调用方编译。

### 3.2 方案 B：C ABI 接口

适合场景：

```text
作为正式动态库 SDK 交付
调用方可能是 C/C++/Python/其他语言
希望接口长期稳定
希望隐藏内部实现细节
```

优点：

- ABI 稳定。
- 调用方集成成本低。
- 可以隐藏内部 C++ 实现。
- 便于后续封装 Python/ROS2/其他语言接口。

缺点：

- 需要写一层 wrapper。
- 结构体需要使用 POD 类型，不能直接暴露 Eigen/std::vector。

推荐使用方案 B。

## 4. 推荐对外接口设计

### 4.1 头文件

建议新增：

```text
mpc_planner_sdk/include/mpc_planner_sdk/mpc_planner_sdk.h
```

对外头文件只暴露稳定结构体和函数。

示例：

```cpp
#pragma once

#ifdef __cplusplus
extern "C" {
#endif

typedef struct MpcPlannerHandle MpcPlannerHandle;

typedef enum MpcObstacleType
{
    MPC_OBSTACLE_STATIC = 0,
    MPC_OBSTACLE_DYNAMIC = 1
} MpcObstacleType;

typedef enum MpcAvoidDirection
{
    MPC_AVOID_NONE = 0,
    MPC_AVOID_LEFT = 1,
    MPC_AVOID_RIGHT = 2
} MpcAvoidDirection;

typedef struct MpcState
{
    double x;
    double y;
    double psi;
    double v;
    double delta;
} MpcState;

typedef struct MpcPathPoint
{
    double x;
    double y;
    double psi;
    double s;
    double v_ref;
} MpcPathPoint;

typedef struct MpcObstacle
{
    int id;
    int type;
    double x;
    double y;
    double vx;
    double vy;
    double yaw;
    double radius;
} MpcObstacle;

typedef struct MpcDecisionHint
{
    double reference_velocity;
    double goal_x;
    double goal_y;
    double obstacle_safety_margin;
    int need_stop;
    int need_yield;
    int avoid_direction;
} MpcDecisionHint;

typedef struct MpcTrajectoryPoint
{
    double x;
    double y;
    double psi;
    double v;
    double delta;
    double t;
} MpcTrajectoryPoint;

typedef struct MpcOutput
{
    int success;
    int exit_code;
    double solve_time_ms;

    double cmd_v;
    double cmd_w;
    double cmd_a;

    int trajectory_size;
    MpcTrajectoryPoint trajectory[128];
} MpcOutput;

MpcPlannerHandle* mpc_planner_create(const char* config_path);
void mpc_planner_destroy(MpcPlannerHandle* handle);

int mpc_planner_solve(
    MpcPlannerHandle* handle,
    const MpcState* state,
    const MpcPathPoint* reference_path,
    int reference_path_size,
    const MpcObstacle* obstacles,
    int obstacle_size,
    const MpcDecisionHint* decision,
    MpcOutput* output);

const char* mpc_planner_get_last_error(MpcPlannerHandle* handle);
const char* mpc_planner_get_version();

#ifdef __cplusplus
}
#endif
```

### 4.2 输入说明

调用方每个周期输入：

```text
MpcState            当前车辆状态
MpcPathPoint[]      局部参考线
MpcObstacle[]       障碍物列表
MpcDecisionHint     局部决策结果
```

其中 `MpcDecisionHint` 很重要，它承接局部决策层输出：

```text
reference_velocity      当前期望速度
goal_x / goal_y         局部目标点
need_stop               是否停车
need_yield              是否让行
avoid_direction         左绕/右绕/不绕
obstacle_safety_margin  障碍物安全膨胀
```

这样 MPC 不需要自己判断行为意图，只负责轨迹优化。

### 4.3 输出说明

MPC 输出：

```text
success                 是否规划成功
exit_code               solver 状态码
solve_time_ms           求解耗时
cmd_v                   建议速度
cmd_w                   建议角速度或转向相关命令
cmd_a                   建议加速度
trajectory[]            预测轨迹
```

控制模块可以优先使用：

```text
cmd_v
cmd_w 或 cmd_a
trajectory[0..N]
```

## 5. 内部实现方式

新增 SDK wrapper：

```text
mpc_planner_sdk/
  include/mpc_planner_sdk/mpc_planner_sdk.h
  src/mpc_planner_sdk.cpp
  CMakeLists.txt
```

内部实现类：

```cpp
class MpcPlannerSdkImpl
{
public:
    explicit MpcPlannerSdkImpl(const std::string& config_path);

    int solve(const MpcState& state,
              const MpcPathPoint* path, int path_size,
              const MpcObstacle* obstacles, int obstacle_size,
              const MpcDecisionHint& decision,
              MpcOutput& output);

    std::string last_error;

private:
    std::unique_ptr<MPCPlanner::Planner> planner_;
    MPCPlanner::RealTimeData data_;
    MPCPlanner::State state_;
};
```

Wrapper 内部负责：

```text
MpcState -> MPCPlanner::State
MpcPathPoint[] -> MPCPlanner::ReferencePath
MpcObstacle[] -> std::vector<DynamicObstacle>
MpcDecisionHint -> goal / reference_velocity / safety margin / local policy
PlannerOutput -> MpcOutput
```

所有异常都在 wrapper 内部捕获，不向外抛 C++ 异常。

## 6. 动态库组成

建议最终只给调用方一个主库：

```text
libmpc_planner_sdk.so
```

内部可以有两种组织方式。

### 6.1 单库方式

把核心源码统一编译进一个 `.so`：

```text
libmpc_planner_sdk.so
  包含：
    mpc_planner
    mpc_planner_types
    mpc_planner_solver
    mpc_planner_modules
    mpc_planner_util
    mpc_planner_sdk wrapper
```

优点：

- 调用方只链接一个库。
- 交付简单。

缺点：

- 构建脚本更复杂。
- 如果 solver 后端依赖 acados，还需要处理 acados 动态库路径。

### 6.2 多库方式

保持原有库拆分：

```text
libmpc_planner_sdk.so
libmpc_planner.so
libmpc_planner_solver.so
libmpc_planner_modules.so
libmpc_planner_types.so
libmpc_planner_util.so
libacados.so / libSolver.so
```

优点：

- 更贴近当前 catkin 包结构。
- 改造成本小。

缺点：

- 部署时要保证依赖库齐全。
- 调用方链接和运行时库路径管理更复杂。

推荐第一阶段采用多库方式，等接口稳定后再考虑合并为单库。

## 7. CMake 实施方案

### 7.1 新增 SDK 包

新增目录：

```text
mpc_planner_sdk/
  CMakeLists.txt
  package.xml
  include/mpc_planner_sdk/mpc_planner_sdk.h
  src/mpc_planner_sdk.cpp
```

`CMakeLists.txt` 示例：

```cmake
cmake_minimum_required(VERSION 3.0.2)
project(mpc_planner_sdk)

add_compile_options(-std=c++17)

find_package(catkin REQUIRED COMPONENTS
  roscpp
  mpc_planner
  mpc_planner_types
  mpc_planner_solver
  mpc_planner_modules
  mpc_planner_util
  ros_tools
)

catkin_package(
  INCLUDE_DIRS include
  LIBRARIES mpc_planner_sdk
  CATKIN_DEPENDS
    mpc_planner
    mpc_planner_types
    mpc_planner_solver
    mpc_planner_modules
    mpc_planner_util
)

include_directories(
  include
  ${catkin_INCLUDE_DIRS}
)

add_library(mpc_planner_sdk SHARED
  src/mpc_planner_sdk.cpp
)

target_link_libraries(mpc_planner_sdk
  ${catkin_LIBRARIES}
)

install(TARGETS mpc_planner_sdk
  LIBRARY DESTINATION ${CATKIN_PACKAGE_LIB_DESTINATION}
)

install(DIRECTORY include/${PROJECT_NAME}/
  DESTINATION ${CATKIN_PACKAGE_INCLUDE_DESTINATION}
)
```

### 7.2 调用方链接

其他 ROS/catkin 模块：

```cmake
find_package(catkin REQUIRED COMPONENTS
  mpc_planner_sdk
)

include_directories(${catkin_INCLUDE_DIRS})

add_executable(my_module src/my_module.cpp)
target_link_libraries(my_module ${catkin_LIBRARIES})
```

代码中：

```cpp
#include <mpc_planner_sdk/mpc_planner_sdk.h>
```

## 8. 非 ROS 动态库方案

如果后续要交付给非 ROS 模块，建议做 ROS-free 版本：

```text
mpc_planner_core
mpc_planner_sdk
```

需要处理：

```text
去掉 ros::Time、ros_tools::visuals、ROS logging
配置加载从 ROS package path 改为显式 config_path
可视化从核心库中剥离
日志改为回调或 stdout
```

推荐分阶段：

```text
第一阶段：catkin 动态库，供 ROS 内模块调用
第二阶段：独立 CMake 动态库，去 ROS 依赖
第三阶段：Debian 包或 SDK 压缩包交付
```

## 9. 实施步骤

### 阶段 1：确定接口边界

输出：

```text
mpc_planner_sdk.h
接口字段说明
错误码定义
版本号定义
```

确认内容：

```text
车辆状态字段
参考线路径字段
障碍物字段
局部决策字段
输出控制量字段
轨迹最大长度
最大障碍物数量
```

### 阶段 2：实现 SDK wrapper

新增：

```text
mpc_planner_sdk/src/mpc_planner_sdk.cpp
```

实现：

```text
mpc_planner_create
mpc_planner_destroy
mpc_planner_solve
mpc_planner_get_last_error
mpc_planner_get_version
```

重点：

```text
所有输入做空指针检查
所有数组长度做上限检查
所有异常捕获并转为错误码
输出结构体每次 solve 前清零
```

### 阶段 3：类型转换

实现转换函数：

```text
convertState
convertReferencePath
convertObstacles
applyDecisionHint
convertOutput
```

其中 `applyDecisionHint` 负责把局部决策结果转换为 MPC 内部输入。

例如：

```text
need_stop = true
  -> reference_velocity = 0
  -> goal = 停车点

avoid_direction = LEFT
  -> local_goal 选取障碍物左侧点
  -> 或设置局部参考线偏置
```

### 阶段 4：构建动态库

先在 catkin 内验证：

```bash
catkin build mpc_planner_sdk
```

产物：

```text
devel/lib/libmpc_planner_sdk.so
devel/include/mpc_planner_sdk/mpc_planner_sdk.h
```

### 阶段 5：编写调用示例

新增：

```text
mpc_planner_sdk/example/sdk_demo.cpp
```

示例内容：

```cpp
MpcPlannerHandle* planner = mpc_planner_create("/path/to/settings.yaml");

MpcState state{};
state.x = 0.0;
state.y = 0.0;
state.psi = 0.0;
state.v = 0.5;

MpcPathPoint path[100];
// 填充参考线

MpcObstacle obstacles[16];
// 填充障碍物

MpcDecisionHint decision{};
decision.reference_velocity = 0.8;
decision.goal_x = 10.0;
decision.goal_y = 0.0;

MpcOutput output{};
int ret = mpc_planner_solve(
    planner,
    &state,
    path,
    path_size,
    obstacles,
    obstacle_size,
    &decision,
    &output);

if (ret == 0 && output.success)
{
    // 使用 output.cmd_v / output.cmd_w / output.trajectory
}

mpc_planner_destroy(planner);
```

### 阶段 6：集成测试

测试场景：

```text
无障碍物直线跟踪
静态障碍物绕行
静态堵路停车
动态横穿让行
连续障碍物同向绕行
solver 失败回退
输入为空/长度越界
```

检查指标：

```text
solve 返回码
规划耗时
轨迹是否连续
是否碰撞
是否满足停车距离
cmd_v/cmd_w 是否合理
重复调用是否内存稳定
```

### 阶段 7：交付打包

第一阶段交付 catkin 产物：

```text
libmpc_planner_sdk.so
mpc_planner_sdk.h
依赖库列表
config/settings.yaml
config/parameter_map.yaml
config/model_map.yaml
config/solver_settings.yaml
示例代码
接口说明文档
```

第二阶段交付 Debian 包：

```text
libmpc-planner-sdk_1.0.0_arm64.deb
```

安装后目录建议：

```text
/usr/lib/libmpc_planner_sdk.so
/usr/include/mpc_planner_sdk/mpc_planner_sdk.h
/usr/share/mpc_planner_sdk/config/
/usr/share/mpc_planner_sdk/example/
```

## 10. 错误码建议

```cpp
enum MpcSdkErrorCode
{
    MPC_SDK_OK = 0,
    MPC_SDK_NULL_HANDLE = -1,
    MPC_SDK_NULL_INPUT = -2,
    MPC_SDK_INVALID_PATH = -3,
    MPC_SDK_INVALID_OBSTACLE_SIZE = -4,
    MPC_SDK_CONFIG_LOAD_FAILED = -5,
    MPC_SDK_SOLVER_FAILED = -6,
    MPC_SDK_INTERNAL_EXCEPTION = -100
};
```

`output.exit_code` 保留 solver 原始状态码。

`mpc_planner_solve` 返回 SDK 层错误码。

## 11. 线程安全建议

建议规则：

```text
一个 MpcPlannerHandle 只允许一个线程调用 solve
多个线程需要创建多个 MpcPlannerHandle
不要在多个线程共享同一个 Planner/Solver 实例
```

原因：

```text
Solver 内部有 warmstart、参数缓存、上一帧输出
Planner 内部有 module_data、output、warmstart
这些状态不是天然线程安全的
```

## 12. 配置文件管理

SDK 初始化时必须显式传入配置目录或配置文件：

```cpp
mpc_planner_create("/opt/mpc_planner_sdk/config/settings.yaml");
```

不要在 SDK 内部依赖 ROS package 路径。

配置文件至少包括：

```text
settings.yaml
parameter_map.yaml
model_map.yaml
solver_settings.yaml
```

如果使用 acados，还要带：

```text
acados/Solver/
libacados_ocp_solver_Solver.so
```

## 13. 当前工程推荐落地路线

结合当前工程状态，推荐这样实施：

```text
第一步：保持现有 mpc_planner / mpc_planner_solver 不大改
第二步：新增 mpc_planner_sdk 包
第三步：SDK 内部调用 Planner::solveMPC
第四步：对外只暴露 C ABI
第五步：先在 ROS/catkin 工作空间内生成 libmpc_planner_sdk.so
第六步：给其他模块接入验证
第七步：再推进 ROS-free 和 deb 打包
```

这样风险最低，因为不会一开始就大规模拆现有工程。

## 14. 总结

推荐方案：

```text
对外：C ABI + libmpc_planner_sdk.so
对内：复用当前 Planner/Solver/modules
交付：动态库 + 头文件 + 配置 + solver 依赖 + 示例
```

核心原则：

```text
接口稳定
实现隐藏
配置显式
错误码清晰
内存归属明确
局部决策结果作为输入传给 MPC
```

