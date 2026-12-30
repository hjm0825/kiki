p2_module(ld ld.cpp)
p2_test(ld test.cpp P2::ld)

p2_module(rules rules.cpp perception.cpp)
target_link_libraries(p2_rules PUBLIC P2::vehicle)
p2_test(rules test_rules.cpp P2::rules)
