cmake_minimum_required(VERSION 3.8)
project(sta_nav_srvs)

# 设置C++标准
if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
  set(CMAKE_CXX_STANDARD_REQUIRED ON)
endif()

# 编译警告配置
if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# 查找ROS2核心依赖
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(sta_common_msgs REQUIRED) 
find_package(sta_nav_msgs REQUIRED) 

# 合并接口文件
set(INTERFACE_FILES
  "srv/GetFreePath.srv"
  "srv/GetRoutePath.srv"
  "srv/GetTspPath.srv"
)

# 生成ROS2接口
if(INTERFACE_FILES)
  rosidl_generate_interfaces(${PROJECT_NAME}
    ${INTERFACE_FILES}
    DEPENDENCIES std_msgs geometry_msgs sta_common_msgs sta_nav_msgs
    ADD_LINTER_TESTS
  )

  # 安装接口头文件到系统标准路径
  install(
    DIRECTORY $<TARGET_FILE_DIR:${PROJECT_NAME}__rosidl_typesupport_cpp>/../include/
    DESTINATION include
    FILES_MATCHING PATTERN "*.h"
    PATTERN "*.cpp" EXCLUDE
  )

  # 安装接口库文件
  install(
    TARGETS ${PROJECT_NAME}__rosidl_typesupport_cpp
    EXPORT export_${PROJECT_NAME}
    LIBRARY DESTINATION lib
    ARCHIVE DESTINATION lib
    RUNTIME DESTINATION bin
  )
endif()

# 导出依赖
ament_export_dependencies(rosidl_default_runtime std_msgs geometry_msgs sta_common_msgs sta_nav_msgs)  
ament_export_include_directories(include)
ament_export_libraries(${PROJECT_NAME}__rosidl_typesupport_cpp)

# ROS2包收尾
ament_package()
