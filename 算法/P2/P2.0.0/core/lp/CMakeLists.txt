p2_module(validator validator.cpp)
p2_module(lp lp.cpp)
target_link_libraries(p2_lp PUBLIC P2::validator)
p2_test(lp test.cpp P2::lp)
p2_test(validator test_validator.cpp P2::validator)

p2_module(inspector inspector.cpp protection.cpp)
target_link_libraries(p2_inspector PUBLIC P2::rules)

p2_module(motion motion.cpp path.cpp)
target_link_libraries(p2_motion PUBLIC P2::inspector)

p2_test(motion test_motion.cpp P2::motion)
p2_test(inspector test_inspector.cpp P2::motion)

p2_module(composition feedback.cpp composition.cpp)
target_link_libraries(p2_composition PUBLIC P2::motion P2::diagnostics P2::routing P2::orders)
p2_test(composition test_composition.cpp P2::composition)
if(BUILD_TESTING)
  target_sources(test_composition PRIVATE test_feedback.cpp)
endif()
