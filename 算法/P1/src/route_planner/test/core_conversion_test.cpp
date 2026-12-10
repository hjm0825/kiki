#include <gtest/gtest.h>

#include <route_planner/core_conversion.hpp>
#include <route_planner/road_geometry.h>
#include <route_planner/plan_validation.h>
#include <route_planner_core/road_geometry.hpp>
#include <route_planner_core/plan_validation.hpp>

namespace {
using route_planner::fromCore;
using route_planner::toCore;

sta_nav_msgs::msg::GeometryGraph sampleGraph() {
  sta_nav_msgs::msg::GeometryGraph graph;
  graph.header.frame_id = "map";
  graph.header.stamp.sec = -2;
  graph.header.stamp.nanosec = 17;
  sta_nav_msgs::msg::Node first;
  first.id = "first";
  first.gpspoint.z = 1.5;
  first.limit.direct_fix = true;
  first.limit.pointtype = "station";
  first.other.resize(1);
  first.other[0].value = "payload";
  auto last = first;
  last.id = "last";
  last.point.x = 10;
  graph.nodes = {first, last};

  sta_nav_msgs::msg::Edge road;
  road.id = "road";
  road.name = "test lane";
  road.start_id = first.id;
  road.end_id = last.id;
  road.end_node_id = 1;
  road.type = 1;
  road.points = {first.point, last.point};
  road.orientations = {first.orientation, last.orientation};
  road.weight = 20.0;
  road.limit.direct = 108;
  road.limit.left_lanenum = 1;
  road.limit.right_lanenum = 2;
  road.limit.lanewidth = 3.0;
  road.limit.obstime = 1.25;
  road.limit.pathfile = "path.bag";
  road.limit.other.resize(1);
  road.limit.other[0].key = "custom";
  graph.edges = {road};
  graph.areas.resize(1);
  graph.areas[0].category = "loading";
  graph.areas[0].safety_distance = 2.25;
  graph.areas[0].points = road.points;
  return graph;
}

TEST(CoreConversion, GraphAttributesAndQuaternionDefaultsRoundTrip) {
  const auto graph = sampleGraph();
  const auto core = toCore(graph);
  EXPECT_EQ(core.header.stamp.sec, -2);
  EXPECT_EQ(core.nodes.front().orientation.w, gp_core::Node().orientation.w);
  EXPECT_EQ(core.edges.front().limit.left_lanenum, 1);
  EXPECT_EQ(core.edges.front().limit.right_lanenum, 2);
  EXPECT_EQ(core.edges.front().limit.other.front().key, "custom");
  EXPECT_EQ(core.nodes.back().id, "last");
  EXPECT_DOUBLE_EQ(core.areas.front().safety_distance, 2.25);
  EXPECT_TRUE(fromCore(core) == graph);
}

TEST(CoreConversion, ServiceShapesPreserveOrderAndSpecialResults) {
  sta_nav_srvs::srv::GetRoutePath::Request route;
  route.plantype = 40;
  route.points.resize(2);
  route.points[1].position.x = 23;
  route.start.orientation.z = 0.4;
  route.goal.position.z = 1.5;
  route.id = {"st2", "st1"};
  EXPECT_TRUE(fromCore(toCore(route)) == route);

  sta_nav_srvs::srv::GetRoutePath::Response reply;
  reply.routepath.header.frame_id = "same_mode";
  reply.routepath.curves.resize(1);
  auto& curve = reply.routepath.curves[0];
  curve.id = "curve";
  curve.resolution = .05f;
  curve.curs = {1, 2};
  curve.vels = {-1, 3};
  curve.rlanenum = {2, 1};
  curve.llanenum = {1, 0};
  curve.lanewidth = {3, 6};
  curve.endnode = sampleGraph().nodes.back();
  reply.tsppath = route.points;
  reply.id = route.id;
  EXPECT_TRUE(fromCore(toCore(reply)) == reply);

  sta_nav_srvs::srv::GetTspPath::Request tsp;
  tsp.plantype = 1;
  tsp.points = route.points;
  tsp.id = route.id;
  sta_nav_srvs::srv::GetTspPath::Response sorted;
  sorted.tsppath = {route.points[1], route.points[0]};
  sorted.allpath = route.points;
  sorted.id = {"st1", "st2"};
  EXPECT_TRUE(fromCore(toCore(tsp)) == tsp);
  EXPECT_TRUE(fromCore(toCore(sorted)) == sorted);
}

TEST(CoreConversion, LegacyAndCppEntryUseTheSameSplitAndFault) {
  auto ros = sampleGraph();
  auto core = toCore(ros);
  geometry_msgs::msg::Point p;
  p.x = 2.0;
  const auto legacy = route_planner::projectRoad(ros, ros.edges.front(), p);
  const auto standalone = gp_core::projectRoad(core, core.edges.front(), toCore(p));
  ASSERT_TRUE(legacy.valid);
  ASSERT_TRUE(standalone.valid);
  EXPECT_DOUBLE_EQ(legacy.fraction, standalone.fraction);
  ASSERT_EQ(route_planner::attachRoad(ros, 0, legacy, 0.1), 2);
  ASSERT_EQ(gp_core::attachRoad(core, 0, standalone, 0.1), 2);
  EXPECT_TRUE(ros == fromCore(core));
  EXPECT_DOUBLE_EQ(core.edges.back().weight, 16.0);
  ros.edges[1].limit.lanewidth = 0.0;
  core.edges[1].limit.lanewidth = 0.0;
  const auto legacy_fault = route_planner::validateRouteMap(ros, "after_split");
  const auto core_fault = gp_core::validateRouteMap(core, "after_split");
  EXPECT_EQ(core_fault.code(), planning_fault::PlanErrorCode::GP3015_INVALID_ROAD_WIDTH);
  EXPECT_EQ(legacy_fault.format(), core_fault.format());
}
}  // namespace
