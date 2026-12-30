p2_module(navigation navigation.cpp)
p2_test(navigation test.cpp P2::navigation)

p2_module(navigator navigator.cpp)
target_link_libraries(p2_navigator PUBLIC P2::diagnostics P2::routing)
p2_test(navigator test_navigator.cpp P2::navigator)
