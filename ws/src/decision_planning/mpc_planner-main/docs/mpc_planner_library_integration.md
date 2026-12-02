# MPC Planner 头文件与动态库集成

## 1. 交付物

编译并安装 `mpc_planner` 后，对外使用：

```text
include/mpc_planner/mpc_planner.h
lib/libmpc_planner.so
lib/libacados_ocp_solver_Solver.so
share/mpc_planner/config/mpc_planner.yaml
```

不新增 SDK 包，也不生成第二个同名动态库。原 `mpc_planner` target 继续生成唯一的 `libmpc_planner.so`。
`libacados_ocp_solver_Solver.so` 是 acados 生成的运行时依赖，不是第二个
MPC 公共接口库；业务代码仍只包含 `mpc_planner.h` 并链接
`libmpc_planner.so`。

## 2. 公共接口

```cpp
#include <mpc_planner/mpc_planner.h>

MPCPlanner::MpcPlanner planner;
MPCPlanner::MpcPlannerConfig config;
config.config_path = "/path/to/mpc_planner.yaml";

std::string error;
if (!planner.initialize(config, &error)) {
  // 处理初始化失败
}

MPCDecision::DecisionInput request;
// 填充车辆状态、参考线、边界、障碍物、目标和运行参数。

MPCPlanner::MpcPlanResult result = planner.plan(request);
if (result.command_accepted) {
  // 使用 result.trajectory 和 result.command。
}
```

完整示例位于：

```text
mpc_planner/examples/mpc_planner_example.cpp
```

公共门面内部执行：

1. 输入合法性检查；
2. `DecisionInput` 到 MPC 内部状态转换；
3. MPC 求解和 warm start；
4. 倒车判定；
5. 实际车身包络、道路边界和障碍物后验安全验收；
6. 非安全结果按配置以 50% 速度重试一次；
7. 不接受结果输出减速停车命令。

## 3. Catkin 工程调用

调用方 `package.xml`：

```xml
<depend>mpc_planner</depend>
```

调用方 `CMakeLists.txt`：

```cmake
find_package(catkin REQUIRED COMPONENTS
  mpc_planner
)

include_directories(${catkin_INCLUDE_DIRS})

add_executable(my_local_planner src/my_local_planner.cpp)
target_link_libraries(my_local_planner
  ${catkin_LIBRARIES}
)
```

## 4. 普通 CMake 工程调用

先把 Catkin install 空间作为 CMake 前缀：

```bash
source /opt/ros/noetic/setup.bash
source /opt/leador/planning_ws/install/setup.bash
```

推荐仍通过 `find_package(catkin)` 获取 `libmpc_planner.so` 的传递依赖：

```cmake
cmake_minimum_required(VERSION 3.8)
project(mpc_planner_consumer)

set(CMAKE_CXX_STANDARD 17)

find_package(catkin REQUIRED COMPONENTS mpc_planner)

add_executable(mpc_consumer main.cpp)
target_include_directories(mpc_consumer PRIVATE ${catkin_INCLUDE_DIRS})
target_link_libraries(mpc_consumer PRIVATE ${catkin_LIBRARIES})
```

也可以直接使用 Catkin 生成的 `pkg-config` 信息编译单文件调用程序：

```bash
g++ -std=c++17 main.cpp -o mpc_consumer \
  $(pkg-config --cflags mpc_planner) \
  $(pkg-config --libs mpc_planner)
```

虽然业务代码只包含 `mpc_planner.h`，动态库仍依赖 acados、生成的 solver、Eigen、yaml-cpp 和 MPC 基础库；不能只复制单个 `.so` 而忽略其运行依赖。

## 5. 编译与安装

```bash
cd /opt/leador/planning_ws
source /opt/ros/noetic/setup.bash

catkin build mpc_planner mpc_decision_adapter \
  --cmake-args -DCMAKE_BUILD_TYPE=Release

catkin config --install
catkin build mpc_planner mpc_decision_adapter \
  --cmake-args -DCMAKE_BUILD_TYPE=Release

source install/setup.bash
```

示例程序默认不编译，以保持交付轻量。需要构建示例时增加：

```bash
catkin build mpc_planner --force-cmake \
  --cmake-args -DCMAKE_BUILD_TYPE=Release \
               -DBUILD_MPC_PLANNER_EXAMPLE=ON
```

检查：

```bash
test -f install/include/mpc_planner/mpc_planner.h
test -f install/lib/libmpc_planner.so
test -f install/lib/libacados_ocp_solver_Solver.so
test -f install/share/mpc_planner/config/mpc_planner.yaml
ldd install/lib/libmpc_planner.so
```

运行示例：

```bash
# 需要先使用 BUILD_MPC_PLANNER_EXAMPLE=ON 编译
rosrun mpc_planner mpc_planner_example \
  "$(rospack find mpc_planner)/config/mpc_planner.yaml"
```

## 6. 生命周期与线程约定

- 必须先 `initialize()`，再调用 `plan()`。
- 一个 `MpcPlanner` 对象拥有一个求解器和一份 warm start。
- 同一个对象的 `plan()` 与 `reset()` 已串行化。
- 独立规划任务应使用不同实例。
- 当前底层配置仍由 MPC 工程全局 `Configuration` 管理，因此同一进程内多个实例必须使用相同配置文件。
- 参考线或目标发生不连续跳变时，调用方应调用 `reset()` 清除 warm start。

## 7. 与 ROS bridge 的关系

`mpc_decision_adapter` 继续负责：

- `/local_decision/local_decision_frame` 订阅；
- ROS 消息转换；
- 轨迹、控制、状态和 Marker 发布。

bridge 只包含公共入口 `mpc_planner/mpc_planner.h`，不再直接持有
`MpcAlgorithmInterface`、`DecisionAdapter` 或
`TrajectorySafetyValidator`。求解、通用输入适配、轨迹安全验收和命令
后处理的实现归属 `libmpc_planner.so`。

为保证既有闭环仿真行为不变，bridge 原有的目标点单调推进、参考线/目标
跳变清 warm start、停滞重算、safe creep、50% 降速重算、完成判定及 ROS
状态发布顺序仍保留。公共门面为这种已有恢复状态机提供
`solveUnchecked()`、`validateTrajectory()`、`postProcess()` 和 `reset()`；
一般外部调用方应优先使用一体化的 `plan()`。
