cmake_minimum_required(VERSION 3.8)
project(local_decision)

add_compile_options(-std=c++17 -Wall -Wextra -Wpedantic)

# 中文动态绕障日志保持 UTF-8，与构建机 locale 无关。
if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
  set_source_files_properties(
    src/dynamic_decision.cpp
    src/dynamic_decision_interface.cpp
    src/local_decision_node.cpp
    src/dynamic_decision_ros_adapter.cpp
    PROPERTIES COMPILE_OPTIONS "-finput-charset=UTF-8;-fexec-charset=UTF-8"
  )
endif()

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(carla_sim_msgs REQUIRED)
find_package(tf2 REQUIRED)
find_package(tf2_ros REQUIRED)
find_package(ld_planning_msgs REQUIRED)
find_package(ld_decider_msgs REQUIRED)
find_package(perception_fuse_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(visualization_msgs REQUIRED)
find_package(std_msgs REQUIRED)
find_package(ld_local_decision_output_msgs REQUIRED)
find_package(glog REQUIRED)

include_directories(
  include
)

# ---------------------------------------------------------------------------
# Core library
# ---------------------------------------------------------------------------
add_library(local_decision_core
  src/dynamic_decision.cpp
  src/dynamic_decision_interface.cpp
  src/route_matcher.cpp
  src/scene_recognizer.cpp
  src/behavior_selector.cpp
  src/obstacle_analyzer.cpp
  src/obstacle_decider.cpp
  src/narrow_passage_detector.cpp
  src/lane_change_scene_recognizer.cpp
  src/scene_fusion_policy.cpp
  src/constraint_builder.cpp
  src/failure_monitor.cpp
  src/local_decision_engine.cpp
  src/ros_msg_converter.cpp
)
ament_target_dependencies(local_decision_core
  rclcpp
  geometry_msgs
  nav_msgs
  visualization_msgs
  std_msgs
  ld_local_decision_output_msgs
)
target_link_libraries(local_decision_core glog::glog)

# ---------------------------------------------------------------------------
# Simulation library
# ---------------------------------------------------------------------------
add_library(local_decision_simulation
  src/simulation/narrow_channel_simulation.cpp
)
target_link_libraries(local_decision_simulation
  local_decision_core
)
ament_target_dependencies(local_decision_simulation
  rclcpp
  geometry_msgs
  nav_msgs
  visualization_msgs
  std_msgs
  ld_local_decision_output_msgs
)

# ---------------------------------------------------------------------------
# Executables
# ---------------------------------------------------------------------------
add_library(local_decision_dynamic_ros_adapter src/dynamic_decision_ros_adapter.cpp)
target_link_libraries(local_decision_dynamic_ros_adapter local_decision_core glog::glog)
ament_target_dependencies(local_decision_dynamic_ros_adapter rclcpp tf2 tf2_ros geometry_msgs visualization_msgs ld_planning_msgs perception_fuse_msgs)

add_executable(local_decision_node
  src/local_decision_node.cpp
)
target_link_libraries(local_decision_node
  local_decision_core
  local_decision_dynamic_ros_adapter
  glog::glog
)
ament_target_dependencies(local_decision_node
  carla_sim_msgs
  ld_decider_msgs
  rclcpp
  ld_planning_msgs
  perception_fuse_msgs
  geometry_msgs
  nav_msgs
  visualization_msgs
  std_msgs
  ld_local_decision_output_msgs
)

add_executable(narrow_channel_closed_loop_test
  src/simulation/narrow_channel_closed_loop_test.cpp
)
target_link_libraries(narrow_channel_closed_loop_test
  local_decision_simulation
  local_decision_core
)
ament_target_dependencies(narrow_channel_closed_loop_test
  rclcpp
  geometry_msgs
  nav_msgs
  visualization_msgs
  std_msgs
  ld_local_decision_output_msgs
)

# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(test_dynamic_decision_algorithm test/test_dynamic_decision_algorithm.cpp)
  target_link_libraries(test_dynamic_decision_algorithm local_decision_core)
  ament_add_gtest(test_dynamic_decision_gate test/test_dynamic_decision_gate.cpp)
  target_link_libraries(test_dynamic_decision_gate local_decision_core)
  ament_add_gtest(test_local_decision_engine
    test/test_local_decision_engine.cpp
    test/test_ros_msg_converter.cpp
    test/test_main.cpp
  )
  if(TARGET test_local_decision_engine)
    target_link_libraries(test_local_decision_engine
      local_decision_core
    )
    ament_target_dependencies(test_local_decision_engine
      rclcpp
      geometry_msgs
      nav_msgs
      visualization_msgs
      std_msgs
      ld_local_decision_output_msgs
    )
  endif()

  ament_add_gtest(test_scenario_runner
    test/test_scenario_runner.cpp
    test/test_narrow_entry_path.cpp
    test/test_narrow_stability.cpp
    test/test_main.cpp
  )
  add_executable(replay_narrow_frames test/replay_narrow_frames.cpp)
  target_link_libraries(replay_narrow_frames local_decision_core)
  ament_target_dependencies(replay_narrow_frames rclcpp ld_local_decision_output_msgs)
  if(TARGET test_scenario_runner)
    target_link_libraries(test_scenario_runner
      local_decision_simulation
      local_decision_core
    )
    ament_target_dependencies(test_scenario_runner
      rclcpp
      geometry_msgs
      nav_msgs
      visualization_msgs
      std_msgs
      ld_local_decision_output_msgs
    )
  endif()

  add_executable(narrow_passage_test
    test/narrow_passage_test.cpp
  )
  target_link_libraries(narrow_passage_test
    local_decision_core
  )
  ament_target_dependencies(narrow_passage_test
    rclcpp
    geometry_msgs
    nav_msgs
    visualization_msgs
    std_msgs
    ld_local_decision_output_msgs
  )
endif()

# ---------------------------------------------------------------------------
# Install
# ---------------------------------------------------------------------------
install(TARGETS local_decision_core local_decision_simulation local_decision_dynamic_ros_adapter
  ARCHIVE DESTINATION lib/${PROJECT_NAME}
  LIBRARY DESTINATION lib/${PROJECT_NAME}
  RUNTIME DESTINATION bin/${PROJECT_NAME}
)

install(TARGETS local_decision_node narrow_channel_closed_loop_test
  DESTINATION lib/${PROJECT_NAME}
)

install(DIRECTORY include/${PROJECT_NAME}/
  DESTINATION include/${PROJECT_NAME}
)

# Offline replay is explicit; never started by the production launch.
install(PROGRAMS test/replay_dynamic_decision_bag.py
  DESTINATION lib/${PROJECT_NAME}
)

install(DIRECTORY config/
  DESTINATION share/${PROJECT_NAME}/config
)

install(DIRECTORY launch/
  DESTINATION share/${PROJECT_NAME}/launch
)

# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
ament_export_include_directories(include)
ament_export_libraries(local_decision_core local_decision_simulation local_decision_dynamic_ros_adapter)
ament_export_dependencies(
  rclcpp
  tf2
  tf2_ros
  ld_planning_msgs
  perception_fuse_msgs
  geometry_msgs
  nav_msgs
  visualization_msgs
  std_msgs
  ld_local_decision_output_msgs
  glog
)

ament_package()
