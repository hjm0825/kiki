cmake_minimum_required(VERSION 3.16)
project(route_planner_core LANGUAGES CXX)

include(CMakePackageConfigHelpers)
include(cmake/core_dependencies.cmake)

add_library(route_planner_core STATIC
  src/road_geometry.cpp
  src/plan_validation.cpp
  src/dji.cpp
  src/tsp.cpp
  src/planner.cpp)
add_library(route_planner_core::route_planner_core ALIAS route_planner_core)
target_compile_features(route_planner_core PUBLIC cxx_std_14)
set_target_properties(route_planner_core PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_include_directories(route_planner_core PUBLIC
  "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>"
  "$<INSTALL_INTERFACE:include>")
target_link_libraries(route_planner_core PUBLIC geo_lib::geo_lib
  PRIVATE glog::glog OpenMP::OpenMP_CXX)

# 单独构建时直接复用故障值类型的源文件，原 ROS 构建使用配套的库。
if(TARGET planning_fault::planning_fault)
  set(CORE_USES_PACKAGED_FAULT ON)
  target_link_libraries(route_planner_core PUBLIC planning_fault::planning_fault)
else()
  set(CORE_USES_PACKAGED_FAULT OFF)
  set(fault_source "${CMAKE_CURRENT_SOURCE_DIR}/../../planning_fault")
  target_sources(route_planner_core PRIVATE "${fault_source}/src/plan_fault.cpp")
  target_include_directories(route_planner_core PUBLIC "$<BUILD_INTERFACE:${fault_source}/include>")
  install(DIRECTORY "${fault_source}/include/planning_fault" DESTINATION include)
endif()

install(TARGETS route_planner_core EXPORT route_planner_coreTargets ARCHIVE DESTINATION lib)
install(DIRECTORY include/ DESTINATION include)
set(config_dir share/route_planner_core/cmake)
configure_package_config_file(cmake/route_planner_coreConfig.cmake.in
  "${CMAKE_CURRENT_BINARY_DIR}/route_planner_coreConfig.cmake" INSTALL_DESTINATION "${config_dir}")
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/route_planner_coreConfig.cmake"
  cmake/core_dependencies.cmake DESTINATION "${config_dir}")
install(EXPORT route_planner_coreTargets NAMESPACE route_planner_core:: DESTINATION "${config_dir}")
