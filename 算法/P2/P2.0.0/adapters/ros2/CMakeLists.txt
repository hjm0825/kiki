cmake_minimum_required(VERSION 3.16)
project(p2_control_interfaces)
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/RunContext.msg"
  "msg/BusinessHeader.msg"
  "msg/Pose.msg"
  "msg/Ego.msg"
  "msg/Permission.msg"
  "msg/TrajectoryColumns.msg"
  "msg/Receipt.msg"
  "msg/StopView.msg"
  "srv/StepV3.srv")
ament_export_dependencies(rosidl_default_runtime)
ament_package()
