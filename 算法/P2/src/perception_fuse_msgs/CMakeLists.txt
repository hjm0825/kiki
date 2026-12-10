cmake_minimum_required(VERSION 3.8)
project(perception_fuse_msgs)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(sensor_msgs REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/CameraDetections.msg"
  "msg/CameraInfo.msg"
  "msg/Centroids.msg"
  "msg/CloudCluster.msg"
  "msg/CloudClusterArray.msg"
  "msg/DTLane.msg"
  "msg/DetectedObject.msg"
  "msg/DetectedObjectArray.msg"
  "msg/Detection2d.msg"
  "msg/Detection3d.msg"
  "msg/Lane.msg"
  "msg/LaneArray.msg"
  "msg/LidarDetections.msg"
  "msg/Object.msg"
  "msg/ObjectsInfo.msg"
  "msg/WayPoint.msg"
  "msg/WayPointState.msg"
  "msg/BoundingBox.msg"
  DEPENDENCIES std_msgs geometry_msgs sensor_msgs
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()
