# trafficstateCB 函数分析

> 源文件: `move_base_2.7.19/src/move_base.cpp` (第384-452行)

## 1. 功能概述

`trafficstateCB` 是一个 **ROS 回调函数**，用于处理来自交通管制系统的信号。当 AMR（自主移动机器人）收到交通状态消息时，该函数判断：

1. 机器人当前是否位于某个交通管制区域内
2. 收到的交通信号是否针对机器人所在区域
3. 如果匹配，则允许机器人通行

**核心目的**: 实现路口/交通管制区域的车辆通行控制，防止多车冲突。

---

## 2. 输入输出

### 2.1 输入参数

| 参数 | 类型 | 说明 |
|------|------|------|
| `navsignal` | `geometry_msgs::PointStamped::ConstPtr&` | 交通状态消息 |

**消息字段说明**:
- `navsignal->point.x`: 交通区域ID的数字部分（如区域名为 `s_1`，则 `point.x = 1`）

### 2.2 使用的全局变量（输入）

| 变量 | 类型 | 说明 |
|------|------|------|
| `global_pose_x_` | `double` | 机器人当前X坐标 |
| `global_pose_y_` | `double` | 机器人当前Y坐标 |
| `traffic_area_` | `vector<vector<Geolib::Point>>` | 所有交通管制区域的多边形定义 |
| `traffic_area_name_` | `vector<string>` | 交通区域名称列表（格式: `s_N`） |
| `stop_points_` | `vector<geometry_msgs::Point>` | 所有交通停车点 |

### 2.3 输出/副作用

| 变量/操作 | 类型 | 说明 |
|-----------|------|------|
| `traffic_run_` | `bool` | **核心输出**：设为 `true` 表示收到通行许可 |
| `amr_traffic_info_pub_.publish()` | ROS话题发布 | 当信号匹配时发布确认消息 |
| 日志输出 | `ROS_INFO` / `LOG(INFO)` | 记录交通状态信息 |

---

## 3. 调用关系

### 3.1 谁调用了 trafficstateCB

```
ROS Master (话题: /ui/traffic_state)
       │
       ▼
   amr_traffic_info_sub_ (订阅器)
       │
       ▼
   trafficstateCB() ← 回调触发
```

**订阅器注册位置** (`MoveBase` 构造函数，第183行):
```cpp
amr_traffic_info_sub_ = nh.subscribe<geometry_msgs::PointStamped>(
    "/ui/traffic_state", 1,
    boost::bind(&MoveBase::trafficstateCB, this, _1));
```

### 3.2 trafficstateCB 调用的函数

| 函数 | 来源 | 作用 |
|------|------|------|
| `Geolib::isInPolygonClose()` | geo_lib库 | 判断点是否在多边形内 |
| `amr_traffic_info_pub_.publish()` | ROS Publisher | 发布交通回复消息 |
| `ROS_INFO()` | ROS | 输出日志到ROS控制台 |
| `LOG(INFO)` | glog | 输出日志到文件 |

### 3.3 traffic_run_ 的消费者

`traffic_run_` 变量被以下位置读取：

```cpp
// executeCb 函数中 (第2572行)
if(wait_checker::checkWait(robot_pose.pose.position.x, robot_pose.pose.position.y,
                           stop_points_, point_check_dis_, traffic_run_, traffic_wait_))
{
    // 等待交通信号
    r.sleep();
    continue;
}
```

---

## 4. 代码实现详解

### 4.1 流程图

```
┌─────────────────────────────────────────────────────────────────┐
│                    trafficstateCB 执行流程                       │
└─────────────────────────────────────────────────────────────────┘

  【确定 robot_area_id】                    【确定 msg_id】
  (机器人在哪个区域?)                       (交通系统说哪个区域可通行?)
         │                                        │
         ▼                                        │
┌─────────────────────────┐                       │
│ 1. 获取机器人当前位置    │                       │
│    pt(x, y)             │                       │
│    robot_area_id="XXXX" │                       │
└─────────────────────────┘                       │
         │                                        │
         ▼                                        │
┌─────────────────────────┐                       │
│ 2. 遍历 traffic_area_   │                       │
│    找到 → 记录名称      │                       │
│    找到后立即 break     │                       │
└─────────────────────────┘                       │
         │                                        │
         ▼                                        │
┌─────────────────────────┐                       │
│ 3. 若仍为"XXXX"         │                       │
│    → 查找最近停车点     │                       │
│    → 使用该点所在区域   │                       │
└─────────────────────────┘                       │
         │                                        │
         │  robot_area_id 确定完成                │
         │  (只有一个值)                          │
         │                                        ▼
         │                              ┌─────────────────────────┐
         │                              │ 4. 从消息构建 msg_id    │
         │                              │    (只执行一次)         │
         │                              │    msg_id = "s_" +      │
         │                              │    point.x              │
         │                              └─────────────────────────┘
         │                                        │
         └──────────────┬─────────────────────────┘
                        │
                        ▼
              ┌───────────────────────────┐
              │ 5. 比较两个字符串          │
              │    msg_id == robot_area_id │
              │    (交通系统说的区域 ==    │
              │     机器人所在区域?)       │
              └───────────────────────────┘
                        │
         ┌──────────────┴──────────────┐
         ▼                              ▼
  ┌──────────────┐              ┌──────────────┐
  │ 匹配 ✅      │              │ 不匹配 ❌    │
  │ traffic_run_ │              │ traffic_run_ │
  │ = true       │              │ = false      │
  │ 发布确认消息  │              │ 继续等待     │
  └──────────────┘              └──────────────┘
                        │
                        ▼
              ┌───────────────────────────┐
              │ 6. 输出日志                │
              └───────────────────────────┘
```

### 4.2 源代码（带注释）

```cpp
void MoveBase::trafficstateCB(const geometry_msgs::PointStamped::ConstPtr & navsignal)
{
    // ========== Step 1: 获取机器人当前位置 ==========
    Geolib::Point pt(global_pose_x_, global_pose_y_);
    std::string robot_area_id = "XXXX";  // 默认值，表示不在任何交通区域

    // ========== Step 2: 判断机器人在哪个交通管制区域 ==========
    for(int i=0; i<traffic_area_.size(); i++)
    {
        if(Geolib::isInPolygonClose(pt, traffic_area_[i]))
        {
            robot_area_id = traffic_area_name_[i];  // 记录区域名称
            break;
        }
    }

    // ========== Step 3: 若不在区域内，尝试使用最近的停车点 ==========
    if(robot_area_id == "XXXX")
    {
        bool instopPoint = false;
        double near_x = 0, near_y = 0;
        double near_dis = 10000.0;  // 初始化为大值

        // 查找最近的停车点
        for(int i=0; i<stop_points_.size(); i++)
        {
            double dis2 = (stop_points_[i].x - global_pose_x_) *
                          (stop_points_[i].x - global_pose_x_) +
                          (stop_points_[i].y - global_pose_y_) *
                          (stop_points_[i].y - global_pose_y_);
            if(dis2 < near_dis)
            {
                near_x = stop_points_[i].x;
                near_y = stop_points_[i].y;
                near_dis = dis2;
            }
        }

        // 如果最近停车点距离小于2.5m，使用该点所在区域
        if(near_dis < 2.5)
        {
            LOG(INFO) << "robot_area_id XXX but got " << near_x
                      << "  " << near_y << "  " << near_dis;
            Geolib::Point pt(near_x, near_y);
            for(int i=0; i<traffic_area_.size(); i++)
            {
                if(Geolib::isInPolygonClose(pt, traffic_area_[i]))
                {
                    robot_area_id = traffic_area_name_[i];
                    break;
                }
            }
        }
    }

    // ========== Step 4: 构建消息中的区域ID ==========
    std::string msg_id = "s_" + std::to_string(int(navsignal->point.x));

    ROS_INFO("[move_base] : robot_area_id: %s,  msg_id: %s",
             robot_area_id.c_str(), msg_id.c_str());

    // ========== Step 5: 比较并设置通行标志 ==========
    traffic_run_ = false;  // 默认不通行
    if(msg_id == robot_area_id)
    {
        amr_traffic_info_pub_.publish(*navsignal);  // 发布确认消息
        traffic_run_ = true;  // 允许通行
    }

    // ========== Step 6: 输出日志 ==========
    if(traffic_run_)
    {
        ROS_INFO("[move_base] : <1>got run singal");
        LOG(INFO) << "got traffic run singal";
    }
    else
    {
        ROS_INFO("[move_base] : <1>got wait singal");
        LOG(INFO) << "got traffic wait singal";
    }
    LOG(INFO) << "robot_area_id: " << robot_area_id
              << "  msg_id: " << msg_id
              << "  traffic_wait: " << traffic_wait_
              << "  traffic_run_: " << traffic_run_;
}
```

---

## 5. 数据流关系

```
┌─────────────────────────────────────────────────────────────────────┐
│                          数据流图                                    │
└─────────────────────────────────────────────────────────────────────┘

    [交通管制系统]                     [路网地图]
          │                                │
          │ /ui/traffic_state              │ routemapCB
          ▼                                ▼
    ┌─────────────┐              ┌─────────────────┐
    │ navsignal   │              │ traffic_area_   │
    │ (point.x)   │              │ stop_points_    │
    └─────────────┘              └─────────────────┘
          │                                │
          └────────────┬───────────────────┘
                       │
                       ▼
              ┌────────────────┐
              │ trafficstateCB │
              └────────────────┘
                       │
          ┌────────────┴────────────┐
          │                         │
          ▼                         ▼
    ┌─────────────┐        ┌───────────────────────┐
    │ traffic_run_│        │ /ui/traffic_state/    │
    │ (bool)      │        │ reply                 │
    └─────────────┘        └───────────────────────┘
          │
          │ 被 checkWait() 使用
          ▼
    ┌─────────────────────────┐
    │ executeCb 导航主循环     │
    │ 决定是否在停车点等待     │
    └─────────────────────────┘
```

---

## 6. 相关ROS话题

| 话题名称 | 方向 | 消息类型 | 说明 |
|----------|------|----------|------|
| `/ui/traffic_state` | 订阅 | `geometry_msgs/PointStamped` | 接收交通通行信号 |
| `/ui/traffic_state/reply` | 发布 | `geometry_msgs/PointStamped` | 发送确认消息 |

---

## 7. 与其他函数的协作关系

| 函数 | 关系 | 说明 |
|------|------|------|
| `routemapCB` | 数据提供者 | 加载路网时填充 `traffic_area_`, `stop_points_` |
| `signalCB` | 类似功能 | 另一种交通信号回调（使用 `TrafficSignal` 消息） |
| `upcontrolCB` | 类似功能 | 上位控制回调，也可设置 `traffic_run_` |
| `wait_checker::checkWait` | 消费者 | 使用 `traffic_run_` 决定是否在停车点等待 |
| `resetState` | 重置 | 重置时将 `traffic_run_` 设为 `false` |

---

## 8. 核心概念：msg_id 与 robot_area_id 的区别

> [!important] 关键理解
> 这两个变量是**完全独立**的，分别代表"交通系统说什么"和"机器人在哪里"。

### 8.1 变量对比

| 变量 | 含义 | 数据来源 | 生成次数 | 示例 |
|------|------|----------|----------|------|
| `msg_id` | 交通系统广播"哪个区域可以通行" | 从输入参数 `navsignal->point.x` 构建 | **1次** | `"s_3"` |
| `robot_area_id` | 机器人"实际在哪个区域" | 遍历 `traffic_area_` 匹配得到 | **1次**（找到即break） | `"s_3"` 或 `"XXXX"` |

### 8.2 生成逻辑

```cpp
// ===== robot_area_id 的确定 =====
// 遍历目的：找出机器人当前在哪个交通区域
std::string robot_area_id = "XXXX";  // 默认不在任何区域
for(int i=0; i<traffic_area_.size(); i++)
{
    if(Geolib::isInPolygonClose(pt, traffic_area_[i]))
    {
        robot_area_id = traffic_area_name_[i];  // 找到了！
        break;  // 立即退出，不再继续遍历
    }
}
// 遍历结束后，robot_area_id 只有一个值

// ===== msg_id 的确定 =====
// 与遍历无关，直接从消息构建，只执行一次
std::string msg_id = "s_" + std::to_string(int(navsignal->point.x));

// ===== 最终比较 =====
if(msg_id == robot_area_id)  // 两个字符串比较
    traffic_run_ = true;     // 匹配 → 允许通行
```

### 8.3 场景举例

想象一个十字路口有4个交通管制区域（`s_1`, `s_2`, `s_3`, `s_4`）：

| 场景 | 交通系统广播 | 机器人位置 | msg_id | robot_area_id | 结果 |
|------|-------------|-----------|--------|---------------|------|
| 1 | "s_3 可通行" | 在 s_3 区域内 | `"s_3"` | `"s_3"` | ✅ 通行 |
| 2 | "s_3 可通行" | 在 s_1 区域内 | `"s_3"` | `"s_1"` | ❌ 等待 |
| 3 | "s_2 可通行" | 不在任何区域 | `"s_2"` | `"XXXX"` | ❌ 等待 |
| 4 | "s_1 可通行" | 靠近 s_1 停车点(< 2.5m) | `"s_1"` | `"s_1"` | ✅ 通行 |

---

## 9. 关键设计要点

1. **区域匹配优先级**: 先检查机器人是否在交通区域内，若不在则查找最近停车点（2.5m内）
2. **字符串匹配**: 使用 `s_N` 格式的区域名称进行匹配
3. **确认机制**: 匹配成功时发布确认消息，形成双向通信
4. **状态分离**: `traffic_run_` 表示收到通行信号，`traffic_wait_` 表示当前等待状态（由 `checkWait` 设置）
5. **单次生成**: `msg_id` 和 `robot_area_id` 各只生成一次，遍历 `traffic_area_` 是为了确定 `robot_area_id`，与 `msg_id` 无关

---

## 10. Canvas 图

详细的函数功能可视化图请参见：[[move_base/trafficstateCB.canvas]]
