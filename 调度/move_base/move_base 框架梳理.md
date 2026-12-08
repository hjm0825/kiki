# move_base 框架梳理

> 版本: 2.7.19
> 分析日期: 2026-02-02

## 项目概述

move_base 是一个基于 ROS 的导航控制包，提供机器人自主导航的核心功能。它接收目标位姿，通过全局规划器和局部控制器协调工作，实现机器人从当前位置到目标位置的自主导航。

## 项目结构

```
move_base_2.7.19/
├── include/move_base/     # 头文件
│   ├── move_base.h        # 核心导航类定义
│   ├── move_base_types.h  # 全局类型和变量定义
│   ├── state_manager.h    # 状态管理模块
│   └── wait_checker.h     # 等待点检查模块
├── src/                   # 源文件
│   ├── move_base_node.cpp # 程序入口
│   ├── move_base.cpp      # 核心导航实现
│   ├── state_manager.cpp  # 状态管理实现
│   └── wait_checker.cpp   # 等待点检查实现
├── cfg/                   # 动态配置
│   └── MoveBase.cfg       # 动态重配置参数定义
├── msg/                   # 消息定义
│   └── Control.msg        # 车辆控制消息
├── srv/                   # 服务定义
│   └── GetDeciderSceneService.srv  # 决策场景服务
├── scripts/               # Python脚本
│   ├── subtopic_forwarder.py      # 话题转发工具
│   ├── subtopic_forwarder_node.py # 话题转发节点
│   └── warner.py          # 警告输出工具
├── launch/                # 启动配置
│   └── move_base_0.3_to_0.2.launch
├── debian/                # Debian打包
│   └── control
├── CMakeLists.txt         # CMake构建配置
├── package.xml            # ROS包配置
├── make.sh                # 构建脚本
├── copy_extra.sh          # 复制脚本
├── CHANGELOG.md           # 变更日志
└── README.md              # 说明文档
```

## 文件功能详解

### 程序入口

| 文件 | 功能描述 |
|------|----------|
| **move_base_node.cpp** | 程序主入口，初始化ROS节点、glog日志系统、TF监听器，创建MoveBase实例并启动`ros::spin()`事件循环 |

### 核心导航模块

#### move_base.h / move_base.cpp

**核心类**: `MoveBase`

**主要功能**:
- `MoveBase(tf)` - 构造函数，初始化ActionServer、订阅者、发布者
- `executeCb()` - ActionServer执行回调，处理导航目标
- `requestPath()` - 向路径规划服务请求路径
- `reconfigurePath()` - 重配置路径（速度限制、交通信号等）
- `publishControlPath()` - 发布控制路径给局部控制器
- `publishZeroVelocity()` - 发布零速度命令停止机器人

**回调函数**:
| 回调函数 | 功能 |
|---------|------|
| `resetCB()` | 重置导航状态 |
| `pauseCB()` | 暂停导航 |
| `signalCB()` | 交通信号处理 |
| `routemapCB()` | 接收路网地图 |
| `odomCallback()` | 里程计数据处理 |
| `navpauseCB()` | 导航暂停控制 |
| `controlmodeCB()` | 控制模式切换（手动/自动）|
| `upObsCB()` | 障碍物检测处理 |

**ROS接口**:
- **ActionServer**: `/move_base` - 接收导航目标
- **服务客户端**: `/callroutepath`, `/callfreepath` - 路径规划请求
- **服务提供**: `GetDeciderSceneService` - 决策场景查询

---

#### move_base_types.h

**功能**: 集中定义全局类型、枚举和变量声明

**关键类型**:
```cpp
// 状态机枚举
enum MoveBaseState {
    PLANNING,    // 规划状态
    CONTROLLING, // 控制执行状态
    CLEARING     // 清除/恢复状态
};

// 导航信息结构
struct info_t {
    uint32_t time_total;    // 总时间
    uint32_t time_duration; // 持续时间
    uint32_t time_remain;   // 剩余时间
    double odom_total;      // 总里程
    double odom_remain;     // 剩余里程
};
```

**全局状态标志**:
- `ispause_`, `isreset_`, `isstop_`, `isobs_` - 基本状态标志
- `traffic_run_`, `traffic_wait_` - 交通信号等待状态
- `locate_run_`, `locate_wait_` - 定位切换等待状态
- `cross_run_`, `cross_wait_` - 路口等待状态

---

#### state_manager.h / state_manager.cpp

**功能**: 状态管理辅助模块

**核心函数**:
| 函数 | 功能 |
|------|------|
| `getRobotPose()` | 从TF获取机器人全局位姿 |
| `publishZeroVelocity()` | 发布零速度命令 |
| `resetState()` | 重置所有状态变量 |
| `publishEmptyPath()` | 发布空路径清除可视化 |
| `sendActionResult()` | 发送Action执行结果 |

---

#### wait_checker.h / wait_checker.cpp

**功能**: 等待点/停车点检测模块

**核心函数**:
| 函数 | 功能 |
|------|------|
| `checkTimeWait()` | 检查是否到达定时等待点 |
| `checkWait()` | 检查交通停车点，是否需要等待信号 |
| `checkLocateWait()` | 检查定位切换点，是否需要等待定位切换完成 |
| `checkCrossWait()` | 检查路口点，是否需要等待通行许可 |

---

### 消息和服务定义

#### Control.msg
```
Header header
float64 throttle    # 油门 (0~1)
float64 brake       # 刹车 (0~1)
float64 steer       # 转向 (-1~+1, +1为最大左转)
uint8 shift_gears   # 档位 (NEUTRAL/FORWARD/REVERSE)
```

#### GetDeciderSceneService.srv
```
uint32 scene_request   # 请求场景类型
---
uint32 decider_scene   # 返回决策场景
```

---

### 配置模块

#### MoveBase.cfg (动态重配置)

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `base_global_planner` | string | navfn/NavfnROS | 全局规划器插件 |
| `base_local_planner` | string | TrajectoryPlannerROS | 局部规划器插件 |
| `planner_frequency` | double | 0 | 规划频率(Hz) |
| `controller_frequency` | double | 20 | 控制频率(Hz) |
| `planner_patience` | double | 5.0 | 规划超时(秒) |
| `controller_patience` | double | 5.0 | 控制超时(秒) |
| `recovery_behavior_enabled` | bool | true | 启用恢复行为 |
| `obs_wait_time` | double | 1.0 | 障碍物等待时间 |

---

### Python工具脚本

#### subtopic_forwarder.py
**功能**: ROS话题转发工具，将一个话题的消息转发到另一个话题
**用法**: `subtopic_forwarder [source_topic] [destination_topic]`

#### warner.py
**功能**: 定期输出警告日志
**参数**:
- `~string`: 警告字符串
- `~period`: 输出周期（默认5秒）

---

### 构建配置

#### CMakeLists.txt 关键构建目标

```cmake
# 核心库
add_library(move_base
  src/move_base.cpp
  src/wait_checker.cpp
  src/state_manager.cpp
)

# 可执行节点
add_executable(move_base_node
  src/move_base_node.cpp
)
```

**依赖项**:
- actionlib, costmap_2d, pluginlib, roscpp, tf
- nav_planner_core (规划器接口)
- sta_nav_msgs, sta_control_msgs, sta_ui_msgs (自定义消息)
- decider (决策器模块)
- geo_lib (地理工具库)
- glog (日志库)

---

## 调用关系图

```
                        ┌─────────────────────────┐
                        │   move_base_node.cpp    │
                        │      (程序入口)          │
                        └───────────┬─────────────┘
                                    │ 创建实例
                                    ▼
┌───────────────────────────────────────────────────────────────────┐
│                    MoveBase (move_base.cpp)                       │
│                                                                   │
│  ┌─────────────────┐    ┌──────────────────┐    ┌──────────────┐ │
│  │ ActionServer    │    │ 路径规划请求      │    │ 状态发布     │ │
│  │ /move_base      │    │ route_path_client│    │ 心跳/状态    │ │
│  └────────┬────────┘    └────────┬─────────┘    └──────────────┘ │
│           │                      │                                │
│           ▼                      ▼                                │
│  ┌─────────────────────────────────────────────────────────────┐ │
│  │                    导航控制主循环                             │ │
│  │  - 接收目标 → 请求路径 → 重配置 → 发布控制路径 → 监控执行    │ │
│  └─────────────────────────────────────────────────────────────┘ │
└───────────────────────────────────────────────────────────────────┘
        │                       │                       │
        │ 使用                  │ 使用                  │ 使用
        ▼                       ▼                       ▼
┌───────────────┐      ┌───────────────┐      ┌───────────────────┐
│ move_base_    │      │ state_manager │      │   wait_checker    │
│ types.h       │      │               │      │                   │
│               │      │ - getRobotPose│      │ - checkWait       │
│ - 全局变量    │      │ - resetState  │      │ - checkLocateWait │
│ - 状态枚举    │      │ - 零速度发布  │      │ - checkCrossWait  │
│ - 路径数据    │      │               │      │ - checkTimeWait   │
└───────────────┘      └───────────────┘      └───────────────────┘
```

## 模块间依赖关系

| 模块 | 依赖 | 被依赖 |
|------|------|--------|
| move_base_node | move_base | - |
| move_base | move_base_types, state_manager, wait_checker | move_base_node |
| move_base_types | ROS消息类型 | move_base |
| state_manager | move_base_types | move_base |
| wait_checker | - | move_base |

## 外部依赖

### ROS包依赖
- **actionlib**: Action通信机制
- **costmap_2d**: 代价地图管理
- **nav_planner_core**: 规划器插件接口
- **pluginlib**: 插件加载
- **tf**: 坐标变换

### 自定义包依赖
- **sta_nav_msgs**: 导航消息（RoutePath, Curve等）
- **sta_control_msgs**: 控制消息（VehicleControl）
- **sta_ui_msgs**: UI消息（VehicleState）
- **decider**: 场景决策器
- **geo_lib**: 地理工具库

### 第三方库
- **glog**: Google日志库
- **Eigen**: 矩阵运算
- **Boost**: 多线程、智能指针

## 架构图

![[move_base架构图.canvas]]

## 状态机

```
          ┌─────────────┐
          │  PLANNING   │◄────────────────────┐
          │  (规划中)    │                     │
          └──────┬──────┘                     │
                 │ 规划成功                    │
                 ▼                            │
          ┌─────────────┐         规划失败    │
          │ CONTROLLING │─────────────────────┤
          │  (执行中)    │                     │
          └──────┬──────┘                     │
                 │ 障碍物/异常                 │
                 ▼                            │
          ┌─────────────┐                     │
          │  CLEARING   │─────────────────────┘
          │  (恢复中)    │     恢复完成后重新规划
          └─────────────┘
```

## 关键流程

### 1. 导航执行流程
1. ActionServer 接收 `MoveBaseGoal`
2. 调用 `requestPath()` 获取全局路径
3. `reconfigurePath()` 处理速度限制、交通信号点
4. 发布路径给局部控制器
5. 监控执行状态，处理暂停/障碍物/异常

### 2. 等待点处理流程
1. `wait_checker` 检测当前位置
2. 匹配交通停车点 → 等待交通信号
3. 匹配定位切换点 → 等待定位完成
4. 匹配路口检查点 → 等待通行许可

---

*相关文档: [[Route Planner 项目架构分析]]*
