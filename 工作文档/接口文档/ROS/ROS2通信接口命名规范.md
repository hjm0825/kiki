# ROS2通信接口命名规范

## 1.1 目的

ROS2接口命名用于定义自动驾驶系统各模块之间的通信标识，包括：

*   Topic
    
*   Service
    
*   Action
    

本规范只负责定义**通信接口名称及其组织方式**，不负责定义算法内部接口。

原则上：

> **ROS2接口名称描述“系统中的数据和能力是什么”，而不是描述“由哪个算法实现”。**

例如：

推荐：

```text
/localization/pose
/localization/status
/perception/objects
/planning/trajectory
/control/command

```

不推荐：

```text
/localization/ndt_result
/perception/yolo_objects
/planning/mpc_trajectory
/control/pid_command

```

原因是后者把算法实现直接暴露到了系统接口中，后续算法替换会导致接口名称变化。

---

## 1.2 ROS2接口命名总体结构

统一采用如下形式

模块间：

```text
/<domain>/<object>
/<domain>/<object>_debug
```

模块内部节点间：

```text
/<domain>/<sub_domain>/<object>
/<domain>/<sub_domain>/<object>_debug
```

例如：

```text
/localization/pose

/localization/status

/perception/objects

/perception/free_space

/planning/trajectory

/control/command

/vehicle/state

```

传感器类数据建议：

```text
/sensor/<sensor_type>/<sensor_position>

```

例如：

```text
/sensor/lidar/front
/sensor/lidar/rear

/sensor/camera/front
/sensor/camera/rear

/sensor/radar/front

```
---

## 1.3 Domain命名规范

Domain用于表示数据或功能所属的系统模块。

统一采用英文小写、单数形式。

| Domain | 含义 |
| --- | --- |
| sensor | 原始传感器数据 |
| localization | 定位 |
| perception | 感知 |
| map | 地图 |
| planning | 决策与规划 |
| control | 控制 |
| chassis | 车辆状态及车辆接口(MCU) |
| system | 系统运行状态 |
| cloud | 云端 |
| hmi | 交互 |

例如：

```text
/localization/pose
/perception/objects
/planning/trajectory
/control/command
/vehicle/state
/system/status

```
---

## 1.4 Object命名规范

Object描述Topic实际承载的数据或能力。

统一要求：

1.  使用英文小写；
    
2.  多单词使用下划线；
    
3.  使用业务含义命名；
    
4.  不使用算法名称；
    
5.  不使用ROS消息类型作为Topic名称的一部分；
    
6.  不使用缩写，除非已经形成统一行业约定。
    

例如：

推荐：

```text
/localization/pose
/localization/velocity
/localization/status

```

不推荐：

```text
/localization/odom_msg
/localization/ndt_pose
/localization/ekf_result

```
---

## 1.5 Topic命名规范

Topic主要用于：

> **连续发布的状态、观测和计算结果。**

统一格式：

```text
/<domain>/<object>

```

例如定位：

```text
/localization/pose
/localization/state
/localization/status

```

感知：

```text
/perception/objects
/perception/obstacles
/perception/free_space
/perception/traffic_elements

```

规划：

```text
/planning/decision
/planning/path
/planning/trajectory
/planning/status

```

控制：

```text
/control/command
/control/status

```

车辆：

```text
/vehicle/state
/vehicle/chassis

```
---

## 1.6 Service命名规范

Service用于：

> **一次请求、一次响应、短时操作。**

统一格式：

```text
/<domain>/<operation>

```

其中operation使用**动词**。

例如：

```text
/localization/reset
/localization/set_origin

/map/load
/map/unload

/planning/set_goal

/control/enable
/control/disable

/system/restart

```

推荐：

```text
/localization/reset

```

不推荐：

```text
/localization/reset_service
/localization/reset_srv

```

因为通信机制已经由ROS2 Service定义，不需要在名称中重复说明。

---

## 1.7 Action命名规范

Action用于：

> **持续执行、具有过程反馈、可取消的任务。**

统一格式：

```text
/<domain>/<operation>

```

例如：

```text
/navigation/navigate_to
/navigation/park
/navigation/dock

```

Action名称也不应体现具体算法：

推荐：

```text
/navigation/navigate_to

```

不推荐：

```text
/planning/a_star_navigate
/planning/mpc_navigate

```
---

## 1.8 Topic、Service、Action的选择原则

| 类型 | 典型用途 | 示例 |
| --- | --- | --- |
| Topic | 连续数据流 | `/localization/pose` |
| Service | 一次性请求 | `/localization/reset` |
| Action | 长时间任务 | `/navigation/navigate_to` |

简单判断：

```text
是否持续产生数据？
        │
       是
        ↓
      Topic

是否一次请求、快速返回？
        │
       是
        ↓
     Service

是否需要持续执行、反馈、取消？
        │
       是
        ↓
      Action

```
---

## 1.9 Topic命名中的“输入/输出”原则

不建议在Topic名称中直接使用：

```text
/input
/output
/result

```

例如不推荐：

```text
/perception/input
/perception/output
/localization/result

```

因为Topic名称应该表达**具体业务对象**。

推荐：

```text
/perception/objects
/localization/pose
/planning/trajectory

```

上下游关系由系统架构决定，而不是由Topic名称决定。

---

## 1.10 ROS2消息包命名

ROS2消息包建议统一采用：

```text
<company>_<domain>_msgs

```

例如：

```text
xxx_common_msgs
xxx_sensor_msgs
xxx_localization_msgs
xxx_perception_msgs
xxx_planning_msgs
xxx_control_msgs
xxx_vehicle_msgs

```

如果你们希望减少消息包数量，也可以采用统一：

```text
xxx_autonomy_msgs

```

内部再通过目录和消息类型区分。

例如：

```text
xxx_autonomy_msgs
├── msg
│   ├── LocalizationState.msg
│   ├── PerceptionObject.msg
│   ├── Trajectory.msg
│   └── ControlCommand.msg
│
├── srv
│   ├── ResetLocalization.srv
│   └── SetGoal.srv
│
└── action
    └── NavigateTo.action

```

对于你们当前阶段，我更建议**统一消息包**，避免项目很多以后产生大量小型ROS2 package。

---

## 1.11 Topic名称中不得出现的信息

以下内容原则上禁止直接写入Topic名称：

### 1. 算法名称

```text
/ndt_pose
/yolo_objects
/mppi_trajectory
/pid_command

```

### 2. 软件版本

```text
/localization/pose_v2
/planning/trajectory_v3

```

### 3. 公司项目名称

```text
/x0_localization/pose
/project_a/perception/objects

```

### 4. ROS2消息类型

```text
/localization/odometry_msg

```

原因是：

> ROS2消息类型可以变化，但业务接口名称应尽量保持稳定。

---

## 1.12 推荐的完整接口示例

### 定位

```text
/localization/pose
/localization/velocity
/localization/state
/localization/status

```

Service：

```text
/localization/reset
/localization/set_origin

```
---

### 感知

```text
/perception/objects
/perception/obstacles
/perception/free_space
/perception/traffic_elements
/perception/status

```
---

### 地图

```text
/map/local_map
/map/semantic_map
/map/lane
/map/status

```

Service：

```text
/map/load
/map/unload

```
---

### 规划

```text
/planning/route
/planning/decision
/planning/path
/planning/trajectory
/planning/status

```
---

### 控制

```text
/control/command
/control/status
/control/debug

```

Service：

```text
/control/enable
/control/disable

```
---

### 车辆

```text
/vehicle/state
/vehicle/chassis
/vehicle/status

```
---

## 1.13 一条重要规则：Topic名称描述“能力”，不描述“实现”

例如：

当前：

```text
NDT Localization

```

Topic：

```text
/localization/pose

```

以后换：

```text
LOAM
↓
ICP
↓
LIO
↓
多传感器融合
↓
学习定位

```

Topic始终保持：

```text
/localization/pose

```

同样：

```text
PID
↓
MPC
↓
LQR

```

输出永远是：

```text
/control/command

```

因此：

> **ROS2 Topic是系统级稳定接口，而具体算法是实现细节。**