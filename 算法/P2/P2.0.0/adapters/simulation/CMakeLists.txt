# JSON serialization belongs only to the optional local simulator process.
find_path(P2_JSON_INCLUDE nlohmann/json.hpp REQUIRED)
add_executable(p2_sim planner.cpp)
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  # Deployment attestation is local to the Linux adapter. Nothing is
  # added to exported core link interfaces or to the portable SDK.
  find_package(OpenSSL REQUIRED COMPONENTS Crypto)
  target_sources(p2_sim PRIVATE isolated_lp.cpp deployment.cpp)
  target_link_libraries(p2_sim PRIVATE OpenSSL::Crypto)
  target_compile_definitions(p2_sim PRIVATE P2_LINUX_LP_WORKER=1)
endif()
p2_defaults(p2_sim)
target_link_libraries(p2_sim PRIVATE P2::execution)
target_include_directories(p2_sim SYSTEM PRIVATE "${P2_JSON_INCLUDE}")

if(BUILD_TESTING AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
  p2_test(isolated_lp test_isolated_lp.cpp P2::execution)
  target_sources(test_isolated_lp PRIVATE isolated_lp.cpp deployment.cpp)
  target_link_libraries(test_isolated_lp PRIVATE OpenSSL::Crypto)
  target_include_directories(test_isolated_lp SYSTEM PRIVATE "${P2_JSON_INCLUDE}")
  set_tests_properties(isolated_lp PROPERTIES TIMEOUT 15)
endif()

if(BUILD_TESTING)
  p2_test(actor_drive test_actor_drive.cpp P2::execution)
  target_include_directories(test_actor_drive SYSTEM PRIVATE "${P2_JSON_INCLUDE}")
endif()
