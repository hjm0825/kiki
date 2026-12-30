# JSON serialization belongs only to the optional local simulator process.
find_path(P2_JSON_INCLUDE nlohmann/json.hpp REQUIRED)
add_executable(p2_sim planner.cpp)
p2_defaults(p2_sim)
target_link_libraries(p2_sim PRIVATE P2::pipeline)
target_include_directories(p2_sim SYSTEM PRIVATE "${P2_JSON_INCLUDE}")
