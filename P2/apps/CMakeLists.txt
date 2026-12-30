p2_module(pipeline pipeline.cpp)
target_link_libraries(p2_pipeline PUBLIC P2::mission P2::navigation P2::operation P2::map
  P2::gp P2::ld P2::lp P2::validator)
p2_test(pipeline test.cpp P2::pipeline)
