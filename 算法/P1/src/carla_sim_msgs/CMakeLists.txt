cmake_minimum_required(VERSION 3.8)
project(carla_sim_msgs)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(std_msgs REQUIRED)
find_package(rcl REQUIRED)
find_package(rmw REQUIRED)
find_package(rclcpp REQUIRED)
find_package(module_diagnostics REQUIRED)

# Compatibility bridge for Humble rclpy's missing per-message publisher GID.
add_library(et7_diagnostic_take SHARED diagnostic_take.c)
ament_target_dependencies(et7_diagnostic_take rcl rmw)
install(TARGETS et7_diagnostic_take LIBRARY DESTINATION lib)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/DiagnosticIssue.msg"
  "msg/ModuleLaunchIdentity.msg"
  "msg/ModuleLaunchIdentityArray.msg"
  "msg/ModuleHealth.msg"
  "msg/ControlCommand.msg"
  "msg/AppliedControl.msg"
  "msg/ControlLease.msg"
  "msg/VehicleGeometry.msg"
  "msg/OperationStatus.msg"
  "msg/SimStatus.msg"
  "msg/TaskContext.msg"
  "msg/MotionConfig.msg"
  "msg/MotionState.msg"
  "msg/MotionStateArray.msg"
  "msg/ObstacleState.msg"
  "msg/ObstacleStateArray.msg"
  "msg/CollisionEvent.msg"
  "msg/RoadSegmentConfig.msg"
  "srv/GetRoadConfiguration.srv"
  "srv/PreviewRoadConfiguration.srv"
  "srv/ApplyRoadConfiguration.srv"
  "srv/ImportMap.srv"
  "srv/SetInitialPose.srv"
  "srv/SetGoal.srv"
  "srv/UpsertObstacle.srv"
  "srv/DeleteObstacle.srv"
  "srv/StartTask.srv"
  "srv/PrepareTaskRecording.srv"
  "srv/CancelTask.srv"
  "srv/ResetScene.srv"
  "srv/SaveScene.srv"
  "srv/LoadScene.srv"
  "srv/ConfigureMotion.srv"
  "srv/ControlMotion.srv"
  DEPENDENCIES geometry_msgs std_msgs
)

# ament prefers exported interface targets over legacy include/library variables.
# Attach the compatibility header and shared implementation to that real target.
target_include_directories(${PROJECT_NAME}__rosidl_generator_cpp INTERFACE
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include>)
target_link_libraries(${PROJECT_NAME}__rosidl_generator_cpp INTERFACE
  module_diagnostics::et7_diagnostic_source)

# Old callers keep their include while linking the one public implementation.
install(DIRECTORY include/ DESTINATION include)
ament_export_include_directories(include)
ament_export_dependencies(rosidl_default_runtime rclcpp module_diagnostics)
ament_package()
