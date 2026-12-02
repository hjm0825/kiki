# robot_localization_msgs

## 概述

`robot_localization_msgs` 是一个合并了多个autoware消息包的功能包，专门用于机器人定位系统。该包整合了以下原始autoware消息包的所有消息和服务：

## 合并的消息包

### 1. autoware_common_msgs
- **ResponseStatus.msg** - 响应状态消息，包含错误代码、警告代码和状态信息

### 2. autoware_internal_debug_msgs
- **Float32Stamped.msg** - 带时间戳的浮点数消息
- **Int32Stamped.msg** - 带时间戳的整数消息

### 3. autoware_localization_msgs
- **KinematicState.msg** - 运动学状态消息，包含位置、速度和加速度估计
- **InitializeLocalization.srv** - 初始化定位服务

### 4. autoware_internal_localization_msgs
- **PoseWithCovarianceStamped.srv** - 带协方差的位姿服务

### 5. autoware_map_msgs
- **AreaInfo.msg** - 区域信息消息
- **LaneletMapBin.msg** - Lanelet地图二进制数据
- **LaneletMapCellMetaData.msg** - Lanelet地图单元元数据
- **LaneletMapMetaData.msg** - Lanelet地图元数据
- **MapProjectorInfo.msg** - 地图投影信息
- **PointCloudMapCellMetaData.msg** - 点云地图单元元数据
- **PointCloudMapCellMetaDataWithID.msg** - 带ID的点云地图单元元数据
- **PointCloudMapCellWithID.msg** - 带ID的点云地图单元
- **PointCloudMapMetaData.msg** - 点云地图元数据
- **GetDifferentialPointCloudMap.srv** - 获取差分点云地图服务
- **GetPartialPointCloudMap.srv** - 获取部分点云地图服务
- **GetSelectedLanelet2Map.srv** - 获取选定的Lanelet2地图服务
- **GetSelectedPointCloudMap.srv** - 获取选定的点云地图服务

## 依赖关系

该包依赖以下ROS包：
- `std_msgs`
- `geometry_msgs`
- `sensor_msgs`
- `uuid_msgs`
- `geographic_msgs`

## 编译

```bash
cd /opt/leador/workspace/Localizer
catkin_make --pkg robot_localization_msgs
```

## 使用

在您的代码中，现在可以使用 `robot_localization_msgs` 命名空间来访问所有合并的消息和服务：

```cpp
#include <robot_localization_msgs/ResponseStatus.h>
#include <robot_localization_msgs/KinematicState.h>
#include <robot_localization_msgs/InitializeLocalization.h>
// ... 其他头文件
```

## 注意事项

1. 所有原始autoware消息包中的消息和服务都已完整合并
2. 消息结构、字段和功能保持与原始实现完全一致
3. 服务文件中的包引用已更新为 `robot_localization_msgs`
4. 该包已通过编译测试，确保所有消息和服务正确生成

## 版本信息

- 版本: 1.0.0
- 许可证: Apache-2.0
- 兼容性: ROS Kinetic







