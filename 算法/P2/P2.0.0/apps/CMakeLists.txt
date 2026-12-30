p2_module(pipeline pipeline.cpp)
target_link_libraries(p2_pipeline PUBLIC P2::mission P2::navigation P2::operation P2::map
  P2::gp P2::ld P2::lp P2::validator)
p2_test(pipeline test.cpp P2::pipeline)

p2_module(execution execution.cpp runtime.cpp alternatives.cpp positioning.cpp visibility.cpp)
target_link_libraries(p2_execution PUBLIC P2::pipeline P2::orders P2::navigator P2::composition)
p2_test(execution test_execution.cpp P2::execution)
