p2_module(mission mission.cpp)
p2_test(mission test.cpp P2::mission)

p2_module(orders orders.cpp)
target_link_libraries(p2_orders PUBLIC P2::actions)
p2_test(orders test_orders.cpp P2::orders)
