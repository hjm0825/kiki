# MPC Planner 核心算法库 — Debian 打包部署方案

> 输出：算法动态库 + 头文件 + 配置文件，供其他节点的逻辑分支调用

---

## 一、交付物

| 交付物 | 用途 | 使用方 |
|--------|------|--------|
| `libmpc-planner-core_X.X.X_amd64.deb` | **唯一交付包**，内含所有 .so + 头文件 + cmake config | 其他节点开发者 |
| 安装后的文件 | 见下方目录结构 | 运行时动态链接 |

**无 ROS 节点、无 launch 文件、无 ROS 依赖。** 其他团队通过 `#include <mpc-planner/planner.h>` + 链接 `.so` 调用算法。

---

## 二、安装后的目录结构

```
/usr/
├── lib/
│   ├── libmpc-planner-core.so.1.0.0       ← 顶层 API（唯一需要链接的库）
│   ├── libmpc-planner-types.so.1.0.0      ← 类型库（自动被 core 依赖）
│   ├── libmpc-planner-solver.so.1.0.0     ← 求解器接口（自动被 core 依赖）
│   ├── libmpc-planner-modules.so.1.0.0    ← 模块库（自动被 core 依赖）
│   ├── libmpc-planner-util.so.1.0.0       ← 工具库（自动被 core 依赖）
│   ├── libSolver.so                        ← Forces Pro 求解器
│   └── libacados.so                        ← 如使用 Acados
│
├── include/
│   └── mpc-planner/
│       ├── planner.h                        ← ★ 主要 API（调用方最关心的头文件）
│       ├── data_types.h                     ← 类型定义
│       ├── state.h                          ← 状态接口
│       ├── solver_interface.h               ← 求解器接口
│       ├── controller_module.h              ← 模块接口
│       ├── realtime_data.h                  ← 实时数据接口
│       ├── module_data.h                    ← 模块数据接口
│       ├── data_visualization.h             ← 可视化工具
│       ├── parameters.h                     ← 配置加载
│       ├── load_yaml.hpp                    ← YAML 加载宏
│       └── solver_generated/               ← 求解器自动生成的头文件
│
├── lib/cmake/
│   └── mpc-planner/
│       └── mpc-planner-config.cmake         ← find_package(mpc-planner REQUIRED)
│
└── share/
    └── mpc-planner/
        └── config/
            └── settings.yaml                ← ★ 默认配置文件（实车调试修改）
```

---

## 三、对外调用接口（调用方需要知道的）

### 3.1 核心 API 入口

调用方只需包含一个头文件，调用一个主函数：

```cpp
#include <mpc-planner/planner.h>          // 唯一的入口头文件
#include <mpc-planner/realtime_data.h>     // 需要填充的数据结构
#include <mpc-planner/state.h>             // 状态接口

using namespace MPCPlanner;

// Step 1: 创建规划器
auto planner = std::make_unique<Planner>();

// Step 2: 填充状态和实时数据（在控制循环中，例如 20Hz）
State state;
state.set("x", odom_x);
state.set("y", odom_y);
state.set("psi", odom_yaw);
state.set("v", odom_velocity);
state.set("delta", steering_angle);   // 牵引车特有

RealTimeData data;
data.reference_path = /* 参考路径 */;
data.dynamic_obstacles = /* 障碍物列表 */;
data.goal = /* 目标点 */;

// Step 3: 调用求解
auto output = planner->solveMPC(state, data);

// Step 4: 读取控制命令
if (output.success) {
    double cmd_velocity = planner->getSolution(1, "v");       // 速度
    double cmd_steering_rate = planner->getSolution(0, "w");  // 转向速率
    // 发送给底盘
} else {
    // 处理不可行（刹车或保持上一帧输出）
}

// Step 5: 可视化（获取预测时域内全部轨迹点，供 Rviz / 自研可视化模块绘制）
// 方式一：使用框架自带的可视化函数（如果接入了 ROS 发布器）
planner->visualize(state, data);
// 自动发布：planned_trajectory, obstacles, obstacle_predictions,
//           robot_area, robot_rect_area, robot_area_trajectory

// 方式二：手动读取轨迹点数据，接入自研可视化系统
std::vector<Eigen::Vector2d> predicted_trajectory;
std::vector<double> predicted_velocities;
std::vector<double> predicted_headings;
for (int k = 0; k < planner->N; k++) {
    predicted_trajectory.emplace_back(
        planner->getSolution(k, "x"),
        planner->getSolution(k, "y")
    );
    predicted_velocities.push_back(planner->getSolution(k, "v"));
    predicted_headings.push_back(planner->getSolution(k, "psi"));
}
// 将 predicted_trajectory 发给可视化模块绘制
```

**getSolution 参数说明：**

| 调用 | 返回 | 用途 |
|------|------|------|
| `getSolution(0, "w")` | 第 0 步的转向速率 | **控制命令** |
| `getSolution(1, "v")` | 第 1 步的速度 | **控制命令** |
| `getSolution(k, "x")` | 第 k 步的 X 位置 | **轨迹可视化** |
| `getSolution(k, "y")` | 第 k 步的 Y 位置 | **轨迹可视化** |
| `getSolution(k, "psi")` | 第 k 步的航向角 | **可视化/监控** |
| `getSolution(k, "delta")` | 第 k 步的转向角 | **可视化/监控** |

### 3.2 调用方需要提供的输入

调用方需要自己实现 ROS 节点或其他通信层，填充以下数据结构：

| 数据 | 类型 | 来源 |
|------|------|------|
| `State` | 各变量名索引 | 里程计、传感器 |
| `RealTimeData::reference_path` | `ReferencePath` | 上游路径规划 |
| `RealTimeData::dynamic_obstacles` | `vector<DynamicObstacle>` | 障碍物感知 |
| `RealTimeData::goal` | `Eigen::Vector2d` | 目标点 |
| `RealTimeData::robot_area` | `vector<Disc>` | 初始化时设置 |

---

## 四、CMake 重构（生成单一 libmpc-planner-core.so）

### 4.1 依赖关系

```
调用方代码 (caller's node)
    │ link: -lmpc-planner-core
    ▼
libmpc-planner-core.so          ← 合并编译，对外只有一个库
    │
    ├── mpc_planner/             ← planner.cpp, data_preparation.cpp ...
    ├── mpc_planner_types/      ← data_types.cpp
    ├── mpc_planner_util/       ← data_visualization.cpp
    ├── mpc_planner_solver/     ← forces_solver_interface.cpp ...
    ├── mpc_planner_modules/    ← contouring.cpp, ellipsoid_constraints.cpp ...
    │
    └── 外部依赖:
        ├── Eigen3              ← header-only，只需编译时
        ├── yaml-cpp            ← 系统安装或打包带入
        ├── libSolver.so        ← Forces Pro（需随包分发）
        └── OpenMP              ← 系统自带
```

### 4.2 顶层 CMakeLists.txt

```cmake
cmake_minimum_required(VERSION 3.18)
project(mpc-planner-core VERSION 1.0.0 LANGUAGES CXX C)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# ============================================================
# 外部依赖
# ============================================================
find_package(Eigen3 REQUIRED)
find_package(yaml-cpp REQUIRED)
find_package(OpenMP REQUIRED)

# 求解器后端
set(SOLVER_BACKEND "forces" CACHE STRING "Solver backend: forces or acados")
if(SOLVER_BACKEND STREQUAL "forces")
    find_library(FORCES_LIB Solver PATHS ${CMAKE_CURRENT_SOURCE_DIR}/Solver/lib REQUIRED)
    add_definitions(-DFORCES_SOLVER)
elseif(SOLVER_BACKEND STREQUAL "acados")
    find_library(ACADOS_LIB acados PATHS /opt/acados/lib REQUIRED)
    find_library(BLASFEO_LIB blasfeo PATHS /opt/acados/lib REQUIRED)
    find_library(HPIPM_LIB hpipm PATHS /opt/acados/lib REQUIRED)
    add_definitions(-DACADOS_SOLVER)
endif()

# 内联 logging（替代 ros_tools）
add_definitions(-DMPC_PLANNER_ROS)
include_directories(${CMAKE_CURRENT_SOURCE_DIR}/ros_tools/include)

# ============================================================
# 合并为一个动态库
# ============================================================
file(GLOB_RECURSE MPC_PLANNER_SOURCES
    mpc_planner/src/*.cpp
    mpc_planner_types/src/*.cpp
    mpc_planner_util/src/*.cpp
    mpc_planner_solver/src/forces_solver_interface.cpp
    mpc_planner_solver/src/mpc_planner_parameters.cpp
    mpc_planner_solver/src/state.cpp
    mpc_planner_modules/src/*.cpp
)

# 排除不需要的文件
list(REMOVE_ITEM MPC_PLANNER_SOURCES
    ${CMAKE_CURRENT_SOURCE_DIR}/mpc_planner_solver/src/acados_solver_interface.cpp
)

add_library(mpc_planner_core SHARED ${MPC_PLANNER_SOURCES})

target_include_directories(mpc_planner_core PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/mpc_planner/include>
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/mpc_planner_types/include>
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/mpc_planner_util/include>
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/mpc_planner_solver/include>
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/mpc_planner_modules/include>
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/Solver/include>
    $<INSTALL_INTERFACE:include/mpc-planner>
)

target_link_libraries(mpc_planner_core PUBLIC
    Eigen3::Eigen
    yaml-cpp::yaml-cpp
    ${FORCES_LIB}
    OpenMP::OpenMP_CXX
)

set_target_properties(mpc_planner_core PROPERTIES
    OUTPUT_NAME "mpc-planner-core"
    VERSION ${PROJECT_VERSION}
    SOVERSION 1
)

# ============================================================
# 安装规则
# ============================================================
# .so → /usr/lib/
install(TARGETS mpc_planner_core
    LIBRARY DESTINATION lib
)

# 头文件 → /usr/include/mpc-planner/
install(DIRECTORY
    mpc_planner/include/mpc_planner/
    mpc_planner_types/include/mpc_planner_types/
    mpc_planner_util/include/mpc_planner_util/
    mpc_planner_solver/include/mpc_planner_solver/
    mpc_planner_modules/include/mpc_planner_modules/
    DESTINATION include/mpc-planner
    FILES_MATCHING PATTERN "*.h"
)

# 求解器生成的头文件
install(DIRECTORY
    Solver/include/
    DESTINATION include/mpc-planner/solver_generated
    FILES_MATCHING PATTERN "*.h"
)

# 默认配置文件
install(FILES
    mpc_planner_tractor/config/settings.yaml
    DESTINATION share/mpc-planner/config
)

# CMake config（供第三方 find_package 使用）
install(TARGETS mpc_planner_core
    EXPORT mpc-planner-targets
    LIBRARY DESTINATION lib
)

install(EXPORT mpc-planner-targets
    FILE mpc-planner-config.cmake
    NAMESPACE MPCPlanner::
    DESTINATION lib/cmake/mpc-planner
)
```

---

## 五、调用方的使用方式

### 5.1 在 CMake 中链接

```cmake
# 其他团队的项目中：
find_package(mpc-planner REQUIRED)

add_executable(my_planning_node src/my_node.cpp)
target_link_libraries(my_planning_node PRIVATE MPCPlanner::mpc_planner_core)
```

### 5.2 编译运行命令

```bash
# 编译项目
g++ -o my_node my_node.cpp -lmpc-planner-core -lyaml-cpp

# 运行（需指定配置文件路径）
export MPC_PLANNER_CONFIG_PATH=/opt/mpc-planner/config/settings.yaml
./my_node
```

---

## 六、Debian 打包

### 6.1 CPack 配置（追加在 CMakeLists.txt 末尾）

```cmake
# ============================================================
# CPack
# ============================================================
set(CPACK_GENERATOR "DEB")
set(CPACK_DEBIAN_PACKAGE_NAME "libmpc-planner-core")
set(CPACK_DEBIAN_PACKAGE_VERSION ${PROJECT_VERSION})
set(CPACK_DEBIAN_PACKAGE_ARCHITECTURE "amd64")
set(CPACK_DEBIAN_PACKAGE_MAINTAINER "your-team@company.com")
set(CPACK_DEBIAN_PACKAGE_DESCRIPTION "MPC Planner Core Library")
set(CPACK_DEBIAN_PACKAGE_SECTION "libs")
set(CPACK_DEBIAN_PACKAGE_SHLIBDEPS ON)
set(CPACK_DEBIAN_PACKAGE_DEPENDS
    "libyaml-cpp-dev (>= 0.6), libeigen3-dev (>= 3.3)"
)
set(CPACK_PACKAGE_FILE_NAME
    "${CPACK_DEBIAN_PACKAGE_NAME}_${CPACK_DEBIAN_PACKAGE_VERSION}_${CPACK_DEBIAN_PACKAGE_ARCHITECTURE}"
)
include(CPack)
```

### 6.2 一键打包脚本

```bash
#!/bin/bash
# package_core.sh

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/build"
OUTPUT_DIR="${SCRIPT_DIR}/output"

rm -rf "${BUILD_DIR}" "${OUTPUT_DIR}"
mkdir -p "${BUILD_DIR}" "${OUTPUT_DIR}"

# Step 1: 生成求解器
echo "=== [1/3] 生成 Forces Pro 求解器 ==="
cd "${SCRIPT_DIR}"
python3 mpc_planner_tractor/scripts/generate_tractor_solver.py

# Step 2: 编译
echo "=== [2/3] 编译 ==="
cd "${BUILD_DIR}"
cmake "${SCRIPT_DIR}" \
    -DCMAKE_BUILD_TYPE=Release \
    -DSOLVER_BACKEND=forces \
    -DCMAKE_INSTALL_PREFIX=/usr
make -j$(nproc)

# Step 3: 打包
echo "=== [3/3] 打包 deb ==="
cpack -G DEB
cp *.deb "${OUTPUT_DIR}/"

echo "完成！输出: ${OUTPUT_DIR}/"
ls -lh "${OUTPUT_DIR}/"
```

### 6.3 生成

```bash
./package_core.sh
# 输出: output/libmpc-planner-core_1.0.0_amd64.deb
```

---

## 七、实车部署

```bash
# 在工控机上安装
sudo dpkg -i libmpc-planner-core_1.0.0_amd64.deb
sudo apt-get install -f    # 补依赖
sudo ldconfig

# 验证
ldconfig -p | grep mpc-planner
# 输出: libmpc-planner-core.so.1 => /usr/lib/libmpc-planner-core.so.1.0.0

ls /usr/include/mpc-planner/
# 输出：planner.h  data_types.h  state.h  solver_interface.h ...
```

其他团队在他们的 CMake 中添加 `find_package(mpc-planner REQUIRED)` 即可链接使用。

---

## 八、交付物清单

| 交付物 | 说明 |
|--------|------|
| `libmpc-planner-core_1.0.0_amd64.deb` | **唯一 deb 包**，包含全部 .so + 头文件 + cmake config |
| `settings.yaml` | 默认配置文件，实车调试时修改 `/usr/share/mpc-planner/config/settings.yaml` 或拷贝到 `/opt/mpc-planner/config/` |
| `package_core.sh` | 一键打包脚本 |
