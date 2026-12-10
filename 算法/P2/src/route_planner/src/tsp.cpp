#include <route_planner/tsp.h>
#include <utility>

tsp::tsp() : TspSearch(200000, route_planner::algorithmLog) {}

tsp::tsp(sta_nav_msgs::msg::GeometryGraph map)
  : TspSearch(20000, route_planner::algorithmLog), djiplanner_(std::move(map)) {}

tsp::~tsp() = default;
