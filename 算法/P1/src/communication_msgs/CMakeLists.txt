cmake_minimum_required(VERSION 3.8)
project(communication_msgs)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
  set(CMAKE_CXX_STANDARD_REQUIRED ON)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# ========== 关键新增：查找Python3 ==========
find_package(Python3 REQUIRED COMPONENTS Interpreter)

# 查找ROS2核心依赖
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(std_msgs REQUIRED)

set(MSG_FILES
  "msg/ErrorState.msg"
  "msg/HeartBeat.msg"
  "msg/GlobalPlannerFault.msg"
)

rosidl_generate_interfaces(${PROJECT_NAME}
  ${MSG_FILES}
  DEPENDENCIES std_msgs
  ADD_LINTER_TESTS
)

# Modern ament consumers use the exported generator target's include paths.
# Export our hand-written diagnostic header root on that same target as well.
target_include_directories(${PROJECT_NAME}__rosidl_generator_cpp INTERFACE
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include>
)

# ========== 关键新增：安装C++库 ==========
install(
  TARGETS ${PROJECT_NAME}__rosidl_typesupport_cpp
  EXPORT export_${PROJECT_NAME}
  LIBRARY DESTINATION lib
  ARCHIVE DESTINATION lib
  RUNTIME DESTINATION bin
)

# ========== 关键新增：安装Python绑定 ==========
install(
  DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}/rosidl_generator_py/${PROJECT_NAME}
  DESTINATION lib/python${Python3_VERSION_MAJOR}.${Python3_VERSION_MINOR}/site-packages/
)

# 安装头文件
install(DIRECTORY include/
  DESTINATION include
)

# 导出 include 路径
ament_export_include_directories(include include/${PROJECT_NAME})

# 导出依赖
ament_export_dependencies(rosidl_default_runtime)
ament_export_dependencies(std_msgs)

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(global_planner_fault_test test/global_planner_fault_test.cpp)
  target_include_directories(global_planner_fault_test PRIVATE include)
  target_link_libraries(global_planner_fault_test ${PROJECT_NAME}__rosidl_typesupport_cpp)
endif()

ament_package()
