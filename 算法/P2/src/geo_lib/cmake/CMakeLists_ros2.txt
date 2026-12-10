cmake_minimum_required(VERSION 3.8)
project(geo_lib)

# 设置C++标准
if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 14)
  set(CMAKE_CXX_STANDARD_REQUIRED ON)
endif()

# 查找依赖
find_package(ament_cmake REQUIRED)
find_package(Eigen3 REQUIRED)
find_package(Boost REQUIRED COMPONENTS system)

# 包含目录
include_directories(
  include
  ${EIGEN3_INCLUDE_DIR}
  ${Boost_INCLUDE_DIRS}
)

# 源文件
set(SOURCES
  src/geo_ulti.cpp
)

# 动态库
add_library(${PROJECT_NAME} SHARED ${SOURCES})

# 链接依赖
target_link_libraries(${PROJECT_NAME}
  PRIVATE
  Eigen3::Eigen
  ${Boost_LIBRARIES}
)

# 设置版本
set_target_properties(${PROJECT_NAME} PROPERTIES
  VERSION 2.3.426
  SOVERSION 1
)

# 导出包含目录
target_include_directories(${PROJECT_NAME} PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include>
)

# 安装头文件
install(DIRECTORY include/
  DESTINATION include
)

# 安装库
install(TARGETS ${PROJECT_NAME}
  EXPORT export_${PROJECT_NAME}
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION bin
)

# 导出配置
ament_export_include_directories(include)
ament_export_libraries(${PROJECT_NAME})
ament_export_targets(export_${PROJECT_NAME} HAS_LIBRARY_TARGET)

# 生成 CMake 配置文件
ament_package()
