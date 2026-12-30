p2_module(gp gp.cpp)
target_link_libraries(p2_gp PUBLIC P2::map)
p2_test(gp test.cpp P2::gp)

p2_module(routing routing.cpp graph.cpp search.cpp delivery.cpp integrity.cpp closures.cpp)
target_link_libraries(p2_routing PUBLIC P2::road)
p2_test(routing test_routing.cpp P2::routing)
