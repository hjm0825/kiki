p2_module(diagnostics diagnostics.cpp)
target_link_libraries(p2_diagnostics PUBLIC P2::vehicle)
p2_test(diagnostics test_diagnostics.cpp P2::diagnostics)
