# route_planner_node.cpp 功能分析

> 文件路径: `route_planner_2.3.427（第四次尝试成功）/src/route_planner_node.cpp`

[[Route Planner 项目架构分析]]

## 概述

`route_planner_node.cpp` 是 **ROS 路径规划节点的入口文件**，负责初始化并启动整个路径规划系统。它是一个轻量级的启动器，主要职责是设置运行环境并实例化核心规划器。

## 功能架构图

![[route_planner_node.canvas]]

---

## 核心功能模块

### 1. 头文件依赖

```cpp
#include <route_planner/route_planner.h>  // 核心路径规划类
#include <glog/logging.h>                  // Google日志库
```

| 头文件 | 用途 |
|--------|------|
| `route_planner.h` | 包含 `RoutePlanner` 类的定义，实现具体的路径规划算法 |
| `glog/logging.h` | Google 日志库，用于记录运行时信息和错误 |

---

### 2. 信号处理函数

```cpp
void SignalHandle(const char* data, int size) {
    std::string str = std::string(data, size);
    LOG(INFO) << str;
}
```

**功能说明：**
- 捕获程序崩溃时的信号
- 将崩溃信息（如堆栈跟踪）写入日志文件
- 便于事后调试和问题排查

---

### 3. Main 函数执行流程

#### 3.1 ROS 节点初始化

```cpp
ros::init(argc, argv, "route_planner_node");
```

- 初始化 ROS 通信
- 注册节点名称为 `"route_planner_node"`
- 处理命令行参数

#### 3.2 TF 坐标变换监听器

```cpp
tf::TransformListener tf(ros::Duration(10));
```

- 创建 TF 监听器，缓存 10 秒的变换数据
- 用于监听和查询不同坐标系之间的变换关系
- 支持机器人在地图坐标系和机器人坐标系之间的转换

#### 3.3 ROS 参数获取

```cpp
ros::NodeHandle nh;
std::string glogdir = "";
nh.param("/route_planner/glog_dir", glogdir, std::string("/opt/leador/logs/route_planner_"));
```

- 创建 ROS 节点句柄
- 从参数服务器获取日志目录配置
- 默认日志路径: `/opt/leador/logs/route_planner_`

#### 3.4 Google 日志系统配置

```cpp
google::InitGoogleLogging("ROUTE_PLANNER");           // 初始化日志系统
google::SetLogDestination(google::GLOG_INFO, glogdir.c_str());  // 设置日志输出目录
google::InstallFailureSignalHandler();                // 安装信号处理器
google::InstallFailureWriter(&SignalHandle);          // 注册自定义崩溃处理函数
FLAGS_logbufsecs = 0;                                 // 禁用日志缓冲，实时输出
```

| 配置项 | 作用 |
|--------|------|
| `InitGoogleLogging` | 初始化 glog，设置程序名 |
| `SetLogDestination` | 指定日志文件输出目录 |
| `InstallFailureSignalHandler` | 自动捕获 SIGSEGV 等崩溃信号 |
| `InstallFailureWriter` | 自定义崩溃信息写入方式 |
| `FLAGS_logbufsecs = 0` | 日志实时写入，不缓冲 |

#### 3.5 创建路径规划器实例

```cpp
route_planner::RoutePlanner planner("route_planner", &tf);
```

- 实例化核心路径规划类 `RoutePlanner`
- 传入节点名称和 TF 监听器引用
- 规划器内部会订阅相关话题、发布路径等

#### 3.6 进入 ROS 事件循环

```cpp
ros::spin();
```

- 进入阻塞式事件循环
- 持续处理 ROS 回调（订阅消息、服务请求等）
- 直到节点被关闭

---

## 执行流程总结

```
程序启动
    │
    ▼
ROS 节点初始化 (route_planner_node)
    │
    ▼
创建 TF 监听器 (10s 缓存)
    │
    ▼
读取参数配置 (日志目录)
    │
    ▼
配置 Google 日志系统
    ├── 初始化日志
    ├── 设置输出目录
    ├── 安装信号处理器
    └── 禁用日志缓冲
    │
    ▼
创建 RoutePlanner 实例
    │
    ▼
进入 ros::spin() 循环
    │
    ▼
等待回调/处理消息 (循环)
```

---

## 关键设计特点

### ✅ 优点

1. **关注点分离**: 入口文件只负责初始化，具体规划逻辑封装在 `RoutePlanner` 类中
2. **日志系统完善**: 使用 glog 提供专业的日志管理，支持崩溃时的堆栈追踪
3. **实时日志**: `FLAGS_logbufsecs = 0` 确保日志即时写入，便于实时监控
4. **配置灵活**: 通过 ROS 参数服务器配置日志目录，支持运行时定制

### ⚠️ 注意事项

1. TF 监听器的 10 秒缓存时间需要根据实际场景调整
2. 日志目录需要确保有写入权限
3. `ros::spin()` 是阻塞调用，所有业务逻辑需通过回调实现

---

## 相关文件

- [[route_planner.h]] - 核心规划器类定义
- [[route_planner.cpp]] - 核心规划器实现
- [[CMakeLists.txt]] - 编译配置

---

## 许可证

基于 BSD 许可证，原作者:
- Bhaskara Marthi (Willow Garage)
- David V. Lu!!
