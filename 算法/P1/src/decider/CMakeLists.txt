cmake_minimum_required(VERSION 3.8)
project(decider)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic -fPIC)
endif()

set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

find_package(ament_cmake REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(sta_nav_msgs REQUIRED)

add_library(decider SHARED
    src/decider.cpp
    src/common_decider.cpp
    src/decision_manager.cpp
    src/general_scene_handler.cpp
    src/intersection_scene_handler.cpp
    src/obstacle_scene_handler.cpp
    src/narrow_scene_handler.cpp
    src/platform_scene_handler.cpp
)

target_include_directories(decider PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>
)

ament_target_dependencies(decider
    geometry_msgs
    sta_nav_msgs
)

target_link_libraries(decider glog)

install(TARGETS decider
    EXPORT export_${PROJECT_NAME}
    ARCHIVE DESTINATION lib
    LIBRARY DESTINATION lib
    RUNTIME DESTINATION bin
)

install(DIRECTORY include/
    DESTINATION include
)

if(BUILD_TESTING)
    find_package(ament_cmake_gtest REQUIRED)
    ament_add_gtest(test_decider test/test_scene_decider.cpp)
    target_link_libraries(test_decider decider glog)
    ament_target_dependencies(test_decider geometry_msgs sta_nav_msgs)
endif()

ament_export_targets(export_${PROJECT_NAME} HAS_LIBRARY_TARGET)
ament_export_dependencies(geometry_msgs sta_nav_msgs)
ament_export_include_directories(include)

ament_package()

