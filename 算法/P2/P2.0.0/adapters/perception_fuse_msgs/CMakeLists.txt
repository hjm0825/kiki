# P2 simulation-only overlay of perception_fuse_msgs 2.0.0.
# Only the transitive dependencies of DetectedObjectArray are generated.
cmake_minimum_required(VERSION 3.8)
project(perception_fuse_msgs)
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(sensor_msgs REQUIRED)
rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/DTLane.msg"
  "msg/DetectedObject.msg"
  "msg/DetectedObjectArray.msg"
  "msg/Lane.msg"
  "msg/LaneArray.msg"
  "msg/WayPoint.msg"
  "msg/WayPointState.msg"
  DEPENDENCIES std_msgs geometry_msgs sensor_msgs
)
ament_export_dependencies(rosidl_default_runtime)
ament_package()
