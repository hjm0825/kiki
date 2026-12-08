

> 版本: 2.3.427
> 分析日期: 2026-02-02

## 项目概述

这是一个基于ROS的路径规划项目，主要用于机器人/车辆的全局路径规划。项目实现了Dijkstra最短路径算法和TSP（旅行商问题）求解算法。

## 项目结构

```
route_planner_2.3.427/
├── include/route_planner/     # 头文件
│   ├── route_planner.h        # 核心规划器定义
│   ├── dji.h                  # Dijkstra算法定义
│   ├── tsp.h                  # TSP算法定义
│   ├── Dijkstra.h             # 旧版Dijkstra（未使用）
│   └── tsp_sa.h               # 旧版TSP（未使用）
├── src/                       # 源文件
│   ├── route_planner_node.cpp # 程序入口
│   ├── route_planner.cpp      # 核心规划器实现
│   ├── dji.cpp                # Dijkstra算法实现
│   └── tsp.cpp                # TSP算法实现
├── launch/                    # 启动配置
│   ├── RP_planner.launch
│   └── rp_planner.rviz
├── CMakeLists.txt             # 构建配置
└── package.xml                # ROS包配置
```

## 文件功能详解

### 程序入口

| 文件 | 功能描述 |
|------|----------|
| **route_planner_node.cpp** | 程序主入口，初始化ROS节点，创建RoutePlanner实例并启动`ros::spin()`事件循环 |

### 核心规划模块

#### route_planner.h / route_planner.cpp

**核心类**: `RoutePlanner`

**主要功能**:
- `initialize()` - 初始化节点、服务和订阅
- `route_path_callback()` - 路网规划服务回调
- `tsp_path_callback()` - TSP规划服务回调
- `updateGraph()` - 更新路网数据
- `reconfigurePlan()` - 根据规划结果配置输出路线
- `getRoutePlan()` - 获取路径规划
- `updatepointcloudobstacle()` - 障碍物点云更新路网
- `checkedgebypointcloud()` - 检测路网边是否有障碍物

**ROS服务接口**:
- `/callroutepath` - 路网规划服务
- `/calltsppath` - TSP规划服务
- `/callroutemap` - 路网地图客户端
- `/callfreepath` - 自由路径规划客户端

### 算法模块

#### dji.h / dji.cpp

**核心类**: `Dijkstra`

**主要功能**:
- `setMap()` - 设置路网地图
- `findShortestPath()` - 查找最短路径
- `findShortestPathWithAngle()` - 带角度约束的路径规划
- `findMulttPath()` - 计算多条轨迹（用于阿克曼底盘）
- `findAckermannPath()` - 阿克曼底盘专用路径
- `addedge()` - 添加边到图中

**特点**:
- 使用邻接表存储图结构
- 支持有向边和双向边
- 支持车辆朝向角度约束

#### tsp.h / tsp.cpp

**核心类**: `tsp`

**算法**: 模拟退火算法

**主要功能**:
- `setMap()` - 设置路网
- `findShortestPath()` - 使用模拟退火求解TSP
- `extenedpth()` - 扩展路径（在TSP点之间插入中间路径）
- `getlength()` - 计算路径总长度

**模式支持**:
- `mode=0`: 不固定节点
- `mode=1`: 只固定起点
- `mode=2`: 只固定终点
- `mode=3`: 固定起点和终点

**内部依赖**: 使用 `Dijkstra` 类计算点对之间的最短路径

### 旧版/未使用模块

| 文件 | 说明 |
|------|------|
| **Dijkstra.h** | 旧版基于邻接矩阵的Dijkstra实现，已注释不使用 |
| **tsp_sa.h** | 旧版模拟退火TSP实现，已注释不使用 |

## 调用关系图

```
route_planner_node.cpp (入口)
         │
         │ 创建实例
         ▼
┌─────────────────────────────────────┐
│     RoutePlanner (route_planner.cpp)│
│                                     │
│  - 路网规划服务                      │
│  - TSP规划服务                       │
│  - 障碍物处理                        │
└──────────────┬──────────────────────┘
               │
       ┌───────┴───────┐
       │               │
       ▼               ▼
┌──────────────┐  ┌──────────────┐
│   Dijkstra   │  │     tsp      │
│  (dji.cpp)   │  │  (tsp.cpp)   │
│              │  │              │
│ - 最短路径   │  │ - 模拟退火   │
│ - 角度约束   │  │ - TSP求解    │
└──────────────┘  └──────┬───────┘
       ▲                 │
       │     内部使用    │
       └─────────────────┘
```

## 关键数据结构

### dji_edge (边结构)
```cpp
struct dji_edge {
    int f, v, next;      // 起点、终点、下一条边索引
    double w;            // 权重
    double s_yaw, e_yaw; // 起始/结束朝向角
    int direct;          // 边的方向属性
};
```

### replanRuler (重规划规则)
```cpp
struct replanRuler {
    std::string first_id;   // 第一个点ID
    std::string second_id;  // 第二个点ID
    std::string add_id;     // 添加的点ID
};
```

## 配置参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `back_speed_limite` | false | 倒车路线速度限制 |
| `chassistype` | 20 | 车辆底盘类型 |
| `update_edge_dis` | 0.1 | 更新边距离阈值 |
| `planner_yaw` | 1.0 | 航向角检测阈值 |
| `node_check_dis` | 0.8 | 节点检测距离阈值 |
| `d_line` | 3.0 | 动态线保持距离 |
| `curve_factor` | 0.3 | 贝塞尔曲线因子 |

## 架构图

![[route_planner架构图.canvas]]

## 依赖库

- ROS (roscpp, tf, geometry_msgs, nav_msgs, sensor_msgs)
- PCL (点云处理)
- Eigen (矩阵运算)
- OpenMP (并行计算)
- glog (日志)
- Boost (多线程、文件系统)

[[route_planner_node功能]]
