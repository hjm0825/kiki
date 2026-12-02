find_package(OpenMP REQUIRED COMPONENTS CXX)
find_package(glog REQUIRED CONFIG)

# geo_lib 的几何 API 和共享库均为普通 C++。独立消费者无需加载其 ament 导出。
if(NOT TARGET geo_lib::geo_lib)
  find_path(ROUTE_CORE_GEO_INCLUDE geo_lib/geo_ulti.h)
  find_library(ROUTE_CORE_GEO_LIBRARY geo_lib)
  if(NOT ROUTE_CORE_GEO_INCLUDE OR NOT ROUTE_CORE_GEO_LIBRARY)
    message(FATAL_ERROR "Provide the geo_lib headers and library through CMAKE_PREFIX_PATH")
  endif()
  add_library(geo_lib::geo_lib UNKNOWN IMPORTED)
  set_target_properties(geo_lib::geo_lib PROPERTIES
    IMPORTED_LOCATION "${ROUTE_CORE_GEO_LIBRARY}"
    INTERFACE_INCLUDE_DIRECTORIES "${ROUTE_CORE_GEO_INCLUDE}")
endif()
