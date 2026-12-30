p2_module(map map.cpp)
p2_test(map test.cpp P2::map)

p2_module(road road.cpp road_syntax.cpp geojson.cpp opendrive.cpp)
target_link_libraries(p2_road PUBLIC P2::map)
p2_test(road test_road.cpp P2::road)
