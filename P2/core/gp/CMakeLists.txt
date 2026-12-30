p2_module(gp gp.cpp)
target_link_libraries(p2_gp PUBLIC P2::map)
p2_test(gp test.cpp P2::gp)
