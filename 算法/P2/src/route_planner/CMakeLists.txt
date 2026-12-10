cmake_minimum_required(VERSION 3.8)
project(route_planner)

# One switch is resolved before colcon reads package.xml: use the environment.
# Bare colcon is the simulation build (ON); make.sh explicitly defaults to OFF.
set(_diagnostics_mode "ON")
if(DEFINED ENV{ENABLE_MODULE_DIAGNOSTICS})
  set(_diagnostics_mode "$ENV{ENABLE_MODULE_DIAGNOSTICS}")
endif()
if(NOT _diagnostics_mode MATCHES "^(ON|OFF)$")
  message(FATAL_ERROR "ENABLE_MODULE_DIAGNOSTICS must be ON or OFF")
endif()
if(DEFINED ENABLE_MODULE_DIAGNOSTICS AND
   NOT "${ENABLE_MODULE_DIAGNOSTICS}" STREQUAL "${_diagnostics_mode}")
  message(FATAL_ERROR "Diagnostic mode conflicts with environment/cache; use a separate build directory and set ENABLE_MODULE_DIAGNOSTICS in the environment")
endif()
set(ENABLE_MODULE_DIAGNOSTICS "${_diagnostics_mode}" CACHE STRING "Resolved diagnostic mode; set via environment")
set(ENV{ENABLE_MODULE_DIAGNOSTICS} "${_diagnostics_mode}")
set(ROUTE_PLANNER_MODULE_DIAGNOSTICS ${ENABLE_MODULE_DIAGNOSTICS})
configure_file(cmake/diagnostics_config.hpp.in
  generated/route_planner/diagnostics_config.hpp @ONLY)
set(_diagnostics_dependencies)
if(ENABLE_MODULE_DIAGNOSTICS)
  find_package(module_diagnostics REQUIRED)
  list(APPEND _diagnostics_dependencies module_diagnostics)
endif()
message(STATUS "route_planner module diagnostics: ${ENABLE_MODULE_DIAGNOSTICS}")

# ------------------------------------------------------------------------------
# C++ Standard & Compiler Flags
# ------------------------------------------------------------------------------
if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 14)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-O2 -Wall -Wextra -fopenmp)
endif()

# ------------------------------------------------------------------------------
# Find ROS 2 & Dependencies
# ------------------------------------------------------------------------------
find_package(ament_cmake REQUIRED)
find_package(planning_fault REQUIRED)
find_package(rclcpp REQUIRED)

find_package(geometry_msgs REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(std_srvs REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(visualization_msgs REQUIRED)

find_package(tf2 REQUIRED)
find_package(tf2_ros REQUIRED)
find_package(tf2_geometry_msgs REQUIRED)

# Custom messages & services
find_package(sta_nav_msgs REQUIRED)
find_package(sta_nav_srvs REQUIRED)
find_package(route_map_srvs REQUIRED)

# 统一心跳消息/发布器（leador communication_msgs deb 包）
find_package(communication_msgs REQUIRED)
find_package(ld_logger_msgs REQUIRED)

# PCL
find_package(PCL REQUIRED COMPONENTS common io)
find_package(pcl_conversions REQUIRED)
find_package(pcl_ros REQUIRED)

# Third-party
find_package(OpenMP REQUIRED)
find_package(FLANN REQUIRED)
find_package(PkgConfig REQUIRED)

pkg_check_modules(GLOG REQUIRED libglog)
pkg_check_modules(QHULL REQUIRED qhull_r)

# ------------------------------------------------------------------------------
# QHULL Alias
# ------------------------------------------------------------------------------
if(NOT TARGET QHULL::QHULL)
  add_library(QHULL::QHULL INTERFACE IMPORTED)
  target_include_directories(QHULL::QHULL INTERFACE ${QHULL_INCLUDE_DIRS})
  target_link_libraries(QHULL::QHULL INTERFACE ${QHULL_LIBRARIES})
endif()

# ------------------------------------------------------------------------------
# geo_lib：自动查找 + 自动导入路径（不写死，兼容不规范的CMake库）
# ------------------------------------------------------------------------------
find_package(geo_lib QUIET)
if(geo_lib_FOUND)
  message(STATUS "geo_lib found via CMake")
else()
  message(FATAL_ERROR "geo_lib not found! Please build geo_lib first.")
endif()

# ------------------------------------------------------------------------------
# Library
# ------------------------------------------------------------------------------
add_subdirectory(core)

add_library(${PROJECT_NAME}
  src/road_geometry.cpp
  src/plan_validation.cpp
  src/route_planner_config.cpp
  src/route_planner.cpp
  src/dji.cpp
  src/tsp.cpp
)
add_library(${PROJECT_NAME}::${PROJECT_NAME} ALIAS ${PROJECT_NAME})

# Read the version from package.xml and expose it to the heartbeat publisher.
ament_package_xml()
target_compile_definitions(${PROJECT_NAME}
  PRIVATE
    ROUTE_PLANNER_VERSION="v${${PROJECT_NAME}_VERSION}"
)
message(STATUS "${PROJECT_NAME} version: ${${PROJECT_NAME}_VERSION}")

# 头文件路径
target_include_directories(${PROJECT_NAME}
  PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<BUILD_INTERFACE:${CMAKE_CURRENT_BINARY_DIR}/generated>
    $<INSTALL_INTERFACE:include>
  PRIVATE
    ${geo_lib_INCLUDE_DIRS}
    ${GLOG_INCLUDE_DIRS}
)

# ROS 2 依赖
ament_target_dependencies(${PROJECT_NAME}
  planning_fault
  rclcpp
  ${_diagnostics_dependencies}
  geometry_msgs
  sensor_msgs
  std_srvs
  nav_msgs
  visualization_msgs
  tf2
  tf2_ros
  tf2_geometry_msgs
  sta_nav_msgs
  sta_nav_srvs
  route_map_srvs
  communication_msgs
  ld_logger_msgs
  pcl_ros
  pcl_conversions
  PCL
  FLANN
)

# 链接库
target_link_libraries(${PROJECT_NAME}
  route_planner_core::route_planner_core
  geo_lib::geo_lib
  OpenMP::OpenMP_CXX
  QHULL::QHULL
  ${GLOG_LIBRARIES}
)

# ------------------------------------------------------------------------------
# Executable
# ------------------------------------------------------------------------------
add_executable(${PROJECT_NAME}_node
  src/route_planner_node.cpp
)

target_include_directories(${PROJECT_NAME}_node
  PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<BUILD_INTERFACE:${CMAKE_CURRENT_BINARY_DIR}/generated>
    $<INSTALL_INTERFACE:include>
  PRIVATE
    ${geo_lib_INCLUDE_DIRS}
    ${GLOG_INCLUDE_DIRS}
)

ament_target_dependencies(${PROJECT_NAME}_node
  rclcpp
  ${_diagnostics_dependencies}
  communication_msgs
  ld_logger_msgs
)

target_link_libraries(${PROJECT_NAME}_node
  ${PROJECT_NAME}
)

# ------------------------------------------------------------------------------
# Install
# ------------------------------------------------------------------------------
install(TARGETS
  ${PROJECT_NAME}
  ${PROJECT_NAME}_node
  EXPORT export_${PROJECT_NAME}
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION lib/${PROJECT_NAME}
)

install(DIRECTORY include/
  DESTINATION include/
)

install(DIRECTORY launch config
  DESTINATION share/${PROJECT_NAME}
  OPTIONAL
)

# ------------------------------------------------------------------------------
# Tests
# ------------------------------------------------------------------------------
if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(core_conversion_test test/core_conversion_test.cpp)
  target_link_libraries(core_conversion_test ${PROJECT_NAME})

  ament_add_gtest(road_geometry_test test/road_geometry_test.cpp)
  target_link_libraries(road_geometry_test ${PROJECT_NAME})

  ament_add_gtest(direct_decoder_test
    test/direct_decoder_test.cpp
  )
  target_link_libraries(direct_decoder_test
    ${PROJECT_NAME}
  )

  ament_add_gtest(dji_failure_test
    test/dji_failure_test.cpp
  )
  target_link_libraries(dji_failure_test
    ${PROJECT_NAME}
  )

  ament_add_gtest(plan_validation_test
    test/plan_validation_test.cpp
  )
  target_link_libraries(plan_validation_test
    ${PROJECT_NAME}
  )

  ament_add_gtest(route_planner_config_test
    test/route_planner_config_test.cpp
  )
  target_link_libraries(route_planner_config_test
    ${PROJECT_NAME}
  )
endif()

# ------------------------------------------------------------------------------
# Export
# ------------------------------------------------------------------------------
ament_export_include_directories(include)
ament_export_targets(export_${PROJECT_NAME} HAS_LIBRARY_TARGET)
ament_export_dependencies(
  planning_fault
  ament_cmake
  rclcpp
  ${_diagnostics_dependencies}
  geometry_msgs
  sensor_msgs
  std_srvs
  nav_msgs
  visualization_msgs
  tf2
  tf2_ros
  tf2_geometry_msgs
  sta_nav_msgs
  sta_nav_srvs
  route_map_srvs
  communication_msgs
  ld_logger_msgs
  pcl_ros
  pcl_conversions
  PCL
  FLANN
  geo_lib
  OpenMP
)

ament_package(CONFIG_EXTRAS "cmake/core_dependency.cmake")

# Freeze the installed manifest to the built variant, independent of the
# environment of a downstream consumer. Never rewrite the source manifest.
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/package.xml" _installed_manifest)
set(_diagnostic_tag "<depend condition=\"$ENABLE_MODULE_DIAGNOSTICS != 'OFF'\">module_diagnostics</depend>")
set(_installed_diagnostic_tag "")
if(ENABLE_MODULE_DIAGNOSTICS)
  set(_installed_diagnostic_tag "<depend>module_diagnostics</depend>")
endif()
string(REPLACE "${_diagnostic_tag}" "${_installed_diagnostic_tag}"
  _installed_manifest "${_installed_manifest}")
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/generated/package.xml" "${_installed_manifest}")
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/generated/package.xml"
  DESTINATION share/${PROJECT_NAME})
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/generated/route_planner/diagnostics_config.hpp"
  DESTINATION include/route_planner)
