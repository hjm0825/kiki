cmake_minimum_required(VERSION 3.8)
project(ld_planning_msgs)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)

find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)

# 直接列出所有 msg 文件，不使用 GLOB
set(msg_files
  msg/Rotation.msg
  msg/RotationPoint.msg
  msg/Trajectory.msg
  msg/TrajectoryInfos.msg
  msg/TrajectoryPoint.msg
  msg/DestinationInfo.msg
  msg/EStopCommand.msg
  msg/RunDirectionType.msg
  msg/TaskType.msg
  msg/ChassisType.msg
  msg/VehicleType.msg
  msg/ErrorCode.msg
)

rosidl_generate_interfaces(${PROJECT_NAME}
  ${msg_files}
  DEPENDENCIES std_msgs geometry_msgs
)

ament_export_dependencies(rosidl_default_runtime)

ament_package()
