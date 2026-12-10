cmake_minimum_required(VERSION 3.8)
project(move_base)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# 设置 C++ 标准
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# 查找依赖包
find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rcl_interfaces REQUIRED)
find_package(carla_sim_msgs REQUIRED)
find_package(rclcpp_action REQUIRED)
find_package(rclcpp_components REQUIRED)
find_package(tf2 REQUIRED)
find_package(tf2_ros REQUIRED)
find_package(tf2_geometry_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(std_msgs REQUIRED)
find_package(communication_msgs REQUIRED)

# 自定义消息包（需要存在）
find_package(sta_control_msgs REQUIRED)
find_package(sta_nav_msgs REQUIRED)
find_package(sta_ui_msgs REQUIRED)
find_package(sta_common_msgs REQUIRED)
find_package(move_base_msgs REQUIRED)
find_package(ld_decider_msgs REQUIRED)
# find_package(ld_planning_msgs REQUIRED)
find_package(sta_nav_srvs REQUIRED)
find_package(geo_lib REQUIRED)
find_package(decider REQUIRED)
find_package(ld_local_decision_output_msgs REQUIRED)
find_package(perception_fuse_msgs REQUIRED)

# 第三方库
find_package(Eigen3 REQUIRED)
find_package(glog REQUIRED)
find_package(Boost REQUIRED COMPONENTS thread system)

add_definitions(-DGLOG_USE_GLOG_EXPORT)

# 包含目录
include_directories(
  include
  ${Eigen3_INCLUDE_DIRS}
  ${GLOG_INCLUDE_DIR}
  # ${ld_planning_msgs_INCLUDE_DIRS}
  ${ld_decider_msgs_INCLUDE_DIRS}
  ${move_base_msgs_INCLUDE_DIRS}
  ${sta_common_msgs_INCLUDE_DIRS}
  ${decider_INCLUDE_DIRS}
  ${geo_lib_INCLUDE_DIRS}
  ${ld_local_decision_output_msgs_INCLUDE_DIRS}
)

# 创建库
add_library(${PROJECT_NAME}_core
  src/move_base.cpp
)

target_include_directories(${PROJECT_NAME}_core PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include/${PROJECT_NAME}>
)

target_compile_features(${PROJECT_NAME}_core PUBLIC cxx_std_17)

# 链接依赖
target_link_libraries(${PROJECT_NAME}_core
  ${Boost_LIBRARIES}
  ${Eigen3_LIBRARIES}
  ${GLOG_LIBRARIES}
  ${geo_lib_LIBRARIES}
)

ament_target_dependencies(${PROJECT_NAME}_core
  carla_sim_msgs
  rclcpp
  rcl_interfaces
  rclcpp_action
  rclcpp_components
  tf2
  tf2_ros
  tf2_geometry_msgs
  geometry_msgs
  nav_msgs
  std_msgs
  # ld_planning_msgs
  move_base_msgs
  sta_common_msgs
  sta_control_msgs
  sta_nav_msgs
  sta_ui_msgs
  ld_decider_msgs
  sta_nav_srvs
  geo_lib
  decider
  glog
  communication_msgs
  ld_local_decision_output_msgs
  perception_fuse_msgs
)

# 创建可执行文件
add_executable(${PROJECT_NAME}_node
  src/move_base_node.cpp
)

target_link_libraries(${PROJECT_NAME}_node
  ${PROJECT_NAME}_core
  glog::glog
)

ament_target_dependencies(${PROJECT_NAME}_node
  rclcpp
  tf2_ros
)

# 设置输出名称
set_target_properties(${PROJECT_NAME}_node PROPERTIES
  OUTPUT_NAME ${PROJECT_NAME}
)

# 安装
install(TARGETS
  ${PROJECT_NAME}_core
  ${PROJECT_NAME}_node
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION lib/${PROJECT_NAME}
)

# 安装头文件
install(DIRECTORY
  include/
  DESTINATION include/${PROJECT_NAME}
  FILES_MATCHING PATTERN "*.hpp" PATTERN "*.h"
)

# 安装 launch 文件
install(DIRECTORY
  launch
  config
  DESTINATION share/${PROJECT_NAME}
)

# 安装 Python 脚本
# 已删除未使用的 ROS1 兼容脚本:
# - scripts/subtopic_forwarder.py
# - scripts/subtopic_forwarder_node.py
# - scripts/warner.py

# 测试
if(BUILD_TESTING)
  find_package(module_diagnostics REQUIRED)
  add_executable(road_width_conversion_test test/road_width_conversion_test.cpp)
  target_link_libraries(road_width_conversion_test ${PROJECT_NAME}_core glog::glog)
  add_test(NAME road_width_conversion_test COMMAND road_width_conversion_test)
  set_tests_properties(road_width_conversion_test PROPERTIES TIMEOUT 30)
  add_executable(replan_state_test test/replan_state_test.cpp)
  target_link_libraries(replan_state_test ${PROJECT_NAME}_core glog::glog)
  add_test(NAME replan_state_test COMMAND replan_state_test)
  set_tests_properties(replan_state_test PROPERTIES TIMEOUT 30)
  find_package(ament_cmake_pytest REQUIRED)
  ament_add_pytest_test(local_decision_bridge_test test/test_local_decision_bridge.py
    TIMEOUT 70 ENV "MOVE_BASE_EXPECTED_PREFIX=${CMAKE_INSTALL_PREFIX}")
  add_executable(diagnostic_decider_input_test test/diagnostic_decider_input_test.cpp)
  ament_target_dependencies(diagnostic_decider_input_test module_diagnostics)
  target_link_libraries(diagnostic_decider_input_test ${PROJECT_NAME}_core glog::glog)
  add_test(NAME diagnostic_decider_input_test COMMAND diagnostic_decider_input_test)
  set_tests_properties(diagnostic_decider_input_test PROPERTIES TIMEOUT 40)
  add_executable(diagnostic_cycle_timing_test test/diagnostic_cycle_timing_test.cpp)
  add_test(NAME diagnostic_cycle_timing_test COMMAND diagnostic_cycle_timing_test)
  add_executable(diagnostic_work_budget_test test/diagnostic_work_budget_test.cpp)
  ament_target_dependencies(diagnostic_work_budget_test module_diagnostics)
  target_include_directories(diagnostic_work_budget_test PRIVATE include)
  ament_target_dependencies(diagnostic_work_budget_test carla_sim_msgs rclcpp)
  add_test(NAME diagnostic_work_budget_test COMMAND diagnostic_work_budget_test)
  set_tests_properties(diagnostic_work_budget_test PROPERTIES TIMEOUT 45)
  add_executable(diagnostic_tf_dependency_test test/diagnostic_tf_dependency_test.cpp)
  ament_target_dependencies(diagnostic_tf_dependency_test module_diagnostics)
  target_link_libraries(diagnostic_tf_dependency_test ${PROJECT_NAME}_core glog::glog)
  add_test(NAME diagnostic_tf_dependency_test COMMAND diagnostic_tf_dependency_test)
  set_tests_properties(diagnostic_tf_dependency_test PROPERTIES TIMEOUT 30)
  add_executable(diagnostic_service_budget_test test/diagnostic_service_budget_test.cpp)
  ament_target_dependencies(diagnostic_service_budget_test module_diagnostics)
  target_link_libraries(diagnostic_service_budget_test ${PROJECT_NAME}_core glog::glog)
  add_test(NAME diagnostic_service_budget_test COMMAND diagnostic_service_budget_test)
  set_tests_properties(diagnostic_service_budget_test PROPERTIES TIMEOUT 75)
  find_package(ament_lint_auto REQUIRED)
  ament_lint_auto_find_test_dependencies()
endif()

# 导出依赖，使依赖 move_base_ros2 的包也能使用 ld_planning_msgs
# ament_export_dependencies(ld_planning_msgs)

# 导出
ament_package()
