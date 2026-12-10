cmake_minimum_required(VERSION 3.8)
project(route_map_server)

# Default to C++17
if(NOT CMAKE_CXX_STANDARD)
    set(CMAKE_CXX_STANDARD 17)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# Find dependencies
find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(carla_sim_msgs REQUIRED)
find_package(geo_lib REQUIRED)
find_package(route_map_srvs REQUIRED)
find_package(communication_msgs REQUIRED)
find_package(tf2 REQUIRED)
find_package(tf2_geometry_msgs REQUIRED)
find_package(glog REQUIRED)

# Include directories
include_directories(include)
include_directories(${route_map_srvs_INCLUDE_DIRS})
include_directories(${geo_lib_INCLUDE_DIRS})
include_directories(${communication_msgs_INCLUDE_DIRS})

# 版本号获取
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/package.xml" PACKAGE_XML_CONTENT)
string(REGEX MATCH "<version>(.*)</version>" VERSION_MATCH ${PACKAGE_XML_CONTENT})
string(REGEX REPLACE "<version>(.*)</version>" "\\1" PRJ_VERSION ${VERSION_MATCH})
add_definitions(-DPRJ_VERSION="${PRJ_VERSION}")

# 可执行文件：route_map_server
add_executable(route_map_server
    src/main.cpp
    src/map_server.cpp
    src/route_map.cpp
    src/map_parser.cpp
)

ament_target_dependencies(route_map_server
    rclcpp
    carla_sim_msgs
    geo_lib
    route_map_srvs
    communication_msgs
    tf2
    tf2_geometry_msgs
)

target_link_libraries(route_map_server
    jsoncpp
    glog::glog
)

# 安装可执行文件
install(TARGETS
    route_map_server
    DESTINATION lib/${PROJECT_NAME}
)

# 安装launch启动脚本
install(DIRECTORY
    launch
    DESTINATION share/${PROJECT_NAME}
)

if(BUILD_TESTING)
    message("BUILD_TESTING")
    find_package(ament_lint_auto REQUIRED)
    find_package(ament_cmake_gtest REQUIRED)
    set(ament_cmake_copyright_FOUND TRUE)
    set(ament_cmake_cpplint_FOUND TRUE)
    ament_lint_auto_find_test_dependencies()

    ament_add_gtest(route_map_test
        test/route_map_test.cpp
        src/route_map.cpp
        src/map_parser.cpp
    )
    target_compile_definitions(route_map_test
        PRIVATE
        TEST_BUILD=1
    )
    target_link_libraries(route_map_test
        glog::glog
        jsoncpp
    )
    ament_target_dependencies(route_map_test
        rclcpp
        carla_sim_msgs
        geo_lib
        route_map_srvs
        communication_msgs
        tf2
        tf2_geometry_msgs
    )

    ament_add_gtest(map_server_test
        test/map_server_test.cpp
        src/map_server.cpp
        src/route_map.cpp
        src/map_parser.cpp
    )
    target_compile_definitions(map_server_test
        PRIVATE
        TEST_BUILD=1
    )
    target_link_libraries(map_server_test
        glog::glog
        jsoncpp
    )
    ament_target_dependencies(map_server_test
        rclcpp
        carla_sim_msgs
        geo_lib
        route_map_srvs
        communication_msgs
        tf2
        tf2_geometry_msgs
    )
endif()

ament_package()
