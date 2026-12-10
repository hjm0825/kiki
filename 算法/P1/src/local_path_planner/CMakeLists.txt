cmake_minimum_required(VERSION 3.8)
project(local_path_planner)

# Match the module's native make.sh entry while keeping explicit developer
# configurations and multi-config generators under the caller's control.
if(NOT CMAKE_CONFIGURATION_TYPES AND NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build configuration" FORCE)
endif()

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# find dependencies
find_package(ament_cmake REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(rclcpp REQUIRED)
find_package(carla_sim_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)  
find_package(tf2_geometry_msgs REQUIRED) 
find_package(tf2 REQUIRED) 
find_package(tf2_ros REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(nav2_costmap_2d REQUIRED)

find_package(sta_common_msgs REQUIRED)
find_package(ld_sensor_msgs REQUIRED)
find_package(location_msgs REQUIRED)
find_package(sta_control_msgs REQUIRED)
find_package(sta_graph_msgs REQUIRED)
find_package(sta_nav_msgs REQUIRED)
find_package(vcu_msgs REQUIRED)
find_package(PkgConfig REQUIRED)
find_package(nav2_core REQUIRED)
find_package(nav2_msgs REQUIRED)
find_package(nav2_util REQUIRED)
find_package(nav2_planner REQUIRED)
find_package(geo_lib REQUIRED)
find_package(PCL REQUIRED)
find_package(pcl_conversions REQUIRED)
find_package(OpenCV REQUIRED)
find_package(cv_bridge REQUIRED)
find_package(sta_nav_srvs REQUIRED)
find_package(rosbag2_cpp REQUIRED)
find_package(std_msgs REQUIRED)
find_package(visualization_msgs REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(ld_planning_msgs REQUIRED)
find_package(ld_control_feedback_msgs REQUIRED)
find_package(ld_decider_msgs REQUIRED)
find_package(ld_local_decision_output_msgs REQUIRED)
find_package(glog REQUIRED)
find_package(communication_msgs REQUIRED)

add_executable(local_path_planner  
        src/main.cpp
        src/local_path_planner.cpp
        src/transform_global_plan.cpp
        src/debug.cpp
        src/strategy.cpp
        src/hermite_curve.cpp
        src/velocity_set.cpp
        src/object_collision.cpp
        src/rolling_log.cpp
)

ament_target_dependencies(local_path_planner 
    PUBLIC
  carla_sim_msgs
    rclcpp
    builtin_interfaces
    geometry_msgs 
    tf2 
    nav_msgs
    nav2_costmap_2d
    nav2_core 
    nav2_msgs  
    nav2_util 
    nav2_planner
    std_msgs
    sta_common_msgs
    ld_sensor_msgs
    location_msgs
    sta_control_msgs
    sta_graph_msgs
    sta_nav_msgs
    vcu_msgs
    geo_lib
    PCL 
    tf2_ros 
    pcl_conversions
    OpenCV          
    cv_bridge  
    sta_nav_srvs    
    rosbag2_cpp 
    tf2_geometry_msgs
    visualization_msgs
    sensor_msgs
    ld_planning_msgs
    ld_control_feedback_msgs
    ld_decider_msgs
	ld_local_decision_output_msgs
	communication_msgs
)

include_directories(${PCL_INCLUDE_DIRS})
link_directories(${PCL_LIBRARY_DIRS})
add_definitions(${PCL_DEFINITIONS})
include_directories(${OpenCV_INCLUDE_DIRS})

target_include_directories(local_path_planner PUBLIC
  PRIVATE ${ld_planning_msgs_INCLUDE_DIRS}
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include>
)

target_compile_features(local_path_planner PUBLIC c_std_99 cxx_std_17)
add_definitions(-DGLOG_USE_GLOG_EXPORT)
target_link_libraries(local_path_planner
  PUBLIC ${OpenCV_LIBS}
  tf2::tf2
  tf2_geometry_msgs::tf2_geometry_msgs
  -lglog
)

# 安装可执行文件
install(TARGETS local_path_planner
  DESTINATION lib/${PROJECT_NAME})

# 安装 config 目录（包含 vehicle.yaml, gridmap_generator.yaml, lidar.yaml, control.yaml）
install(DIRECTORY config
  DESTINATION share/${PROJECT_NAME})

# 安装 launch 目录（只保留一次）
install(DIRECTORY launch
  DESTINATION share/${PROJECT_NAME})

if(BUILD_TESTING)
  find_package(module_diagnostics REQUIRED)
  # Compile the same production sources into the finite method fixture.
  # The installed executable and its entry point remain unchanged.
  get_target_property(candidate_test_sources local_path_planner SOURCES)
  list(REMOVE_ITEM candidate_test_sources src/main.cpp)
  add_executable(candidate_behavior_test test/candidate_behavior_test.cpp test/avoidance_connection_test.cpp test/input_boundary_test.cpp test/collision_consistency_test.cpp ${candidate_test_sources})
  target_include_directories(candidate_behavior_test PRIVATE $<TARGET_PROPERTY:local_path_planner,INCLUDE_DIRECTORIES>)
  target_compile_definitions(candidate_behavior_test PRIVATE $<TARGET_PROPERTY:local_path_planner,COMPILE_DEFINITIONS>)
  target_compile_features(candidate_behavior_test PRIVATE cxx_std_17)
  target_link_libraries(candidate_behavior_test PRIVATE $<TARGET_PROPERTY:local_path_planner,LINK_LIBRARIES>)
  add_test(NAME candidate_behavior_test COMMAND candidate_behavior_test)
  set_tests_properties(candidate_behavior_test PROPERTIES TIMEOUT 45)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(diagnostic_trajectory_test test/diagnostic_trajectory_test.cpp TIMEOUT 30)
  ament_target_dependencies(diagnostic_trajectory_test module_diagnostics)
  target_include_directories(diagnostic_trajectory_test PRIVATE include)
  ament_target_dependencies(diagnostic_trajectory_test carla_sim_msgs ld_planning_msgs rclcpp)
  ament_add_gtest(diagnostic_input_test test/diagnostic_input_test.cpp TIMEOUT 30)
  ament_target_dependencies(diagnostic_input_test module_diagnostics)
  target_include_directories(diagnostic_input_test PRIVATE include)
  ament_target_dependencies(diagnostic_input_test carla_sim_msgs std_msgs rclcpp)
  find_package(ament_lint_auto REQUIRED)
  set(ament_cmake_copyright_FOUND TRUE)
  set(ament_cmake_cpplint_FOUND TRUE)
  ament_lint_auto_find_test_dependencies()
endif()

ament_package()
