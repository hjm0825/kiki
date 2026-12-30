p2_module(operation operation.cpp)
p2_test(operation test.cpp P2::operation)

p2_module(actions actions.cpp)
target_link_libraries(p2_actions PUBLIC P2::diagnostics)
p2_test(actions test_actions.cpp P2::actions)
