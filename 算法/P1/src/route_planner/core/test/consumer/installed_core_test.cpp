#include <gtest/gtest.h>
#include <route_planner_core/planner.hpp>

#include <cmath>
#include <limits>
#include <string>
#include <vector>

namespace {
using namespace gp_core;
using planning_fault::PlanErrorCode;

Pose pose(double x, double y = 0) {
  Pose value;
  value.position.x = x;
  value.position.y = y;
  value.orientation.w = 1;
  return value;
}

// G0 四点图：S-A-B 是短路，S-C-B 是避开 SA 的备用路。
GeometryGraph roads() {
  GeometryGraph graph;
  for (auto p : {pose(0), pose(10), pose(20), pose(10, 5)}) {
    Node node;
    node.id = "p_" + std::to_string(graph.nodes.size());
    node.point = p.position;
    graph.nodes.push_back(node);
  }
  graph.nodes[2].name = "park";
  auto add = [&](int from, int to, const char* id) {
    Edge edge;
    edge.id = id;
    edge.type = 2;
    edge.start_node_id = from;
    edge.end_node_id = to;
    edge.start_id = graph.nodes[from].id;
    edge.end_id = graph.nodes[to].id;
    const auto& a = graph.nodes[from].point;
    const auto& b = graph.nodes[to].point;
    edge.weight = std::hypot(a.x - b.x, a.y - b.y);
    edge.limit.direct = 1;
    edge.limit.lanewidth = 1;
    edge.limit.maxspeed = 1.25;
    graph.edges.push_back(edge);
  };
  add(0, 1, "SA");
  add(1, 2, "AB");
  add(0, 3, "SC");
  add(3, 2, "CB");
  return graph;
}

struct InstalledCore : testing::Test {
  Planner planner;
  GeometryGraph graph = roads();
  RouteRequest req;
  RouteResponse result;

  void SetUp() override {
    planner.chassistype_ = 10;
    req.plantype = 10;
    req.start = pose(0);
    req.goal = pose(20);
  }
  std::vector<std::string> ids() const {
    std::vector<std::string> ids;
    for (const auto& curve : result.routepath.curves) ids.push_back(curve.id);
    return ids;
  }
  bool plan() {
    result = RouteResponse{};
    return planner.route(req, graph, result);
  }
};

TEST_F(InstalledCore, OrdinaryRouteRetainsOrderedEdgesAndLimits) {
  ASSERT_TRUE(plan());
  EXPECT_EQ((std::vector<std::string>{"SA", "AB"}), ids());
  EXPECT_EQ("map", result.routepath.header.frame_id);
  const auto& first = result.routepath.curves.front();
  EXPECT_EQ(3, first.limit.direct);
  EXPECT_DOUBLE_EQ(1.25, first.limit.maxspeed);
  EXPECT_EQ("p_0", first.startnode.id);
  EXPECT_EQ("p_1", first.endnode.id);
}

TEST_F(InstalledCore, ReplanNeedsHistory) {
  req.plantype = 11;
  ASSERT_FALSE(plan());
  EXPECT_EQ(PlanErrorCode::GP2010_REPLAN_WITHOUT_HISTORY, planner.current_fault_.code());
  EXPECT_TRUE(ids().empty());
}

TEST_F(InstalledCore, ConsecutiveReplansUseCurrentObstacleAndPreserveInputMap) {
  ASSERT_TRUE(plan());
  req.goal = req.start;
  ASSERT_TRUE(plan());
  EXPECT_EQ("same_mode", result.routepath.header.frame_id);
  req.plantype = 11;
  req.goal = pose(20);
  planner.obs_points_.emplace_back(5, 0);
  ASSERT_TRUE(plan());
  EXPECT_EQ((std::vector<std::string>{"SC", "CB"}), ids());
  planner.obs_points_.clear();
  ASSERT_TRUE(plan());
  EXPECT_EQ((std::vector<std::string>{"SA", "AB"}), ids());
  EXPECT_DOUBLE_EQ(10, graph.edges[0].weight);
}

TEST_F(InstalledCore, ParkingModeSelectsOnlyParkNode) {
  req.plantype = 12;
  req.goal = pose(10);
  ASSERT_TRUE(plan());
  EXPECT_EQ((std::vector<std::string>{"SA", "AB"}), ids());
}

TEST_F(InstalledCore, ParkingModeReportsMissingDestination) {
  req.plantype = 12;
  graph.nodes[2].name.clear();
  EXPECT_FALSE(plan());
  EXPECT_EQ(PlanErrorCode::GP2009_NO_PARK_NODE, planner.current_fault_.code());
}

TEST_F(InstalledCore, OrderedWaypointsUseSpecifiedBranch) {
  req.plantype = 40;
  req.points = {req.start, pose(10, 5), pose(20)};
  ASSERT_TRUE(plan());
  EXPECT_EQ((std::vector<std::string>{"SC", "CB"}), ids());
}

TEST_F(InstalledCore, OrderedWaypointsBeginAtFirstListedPoint) {
  req.plantype = 40;
  req.points = {pose(10, 5), pose(20)};
  ASSERT_TRUE(plan());
  EXPECT_EQ((std::vector<std::string>{"CB"}), ids());
}

TEST_F(InstalledCore, TspReturnsSortedPositionsAndTheirIdentifiers) {
  TspRequest request;
  request.points = {pose(0), pose(20), pose(10)};
  request.id = {"S", "B", "A"};
  TspResponse response;
  ASSERT_TRUE(planner.sortWaypoints(request, graph, response));
  EXPECT_EQ((std::vector<std::string>{"A", "B"}), response.id);
  ASSERT_EQ(2u, response.tsppath.size());
  EXPECT_DOUBLE_EQ(10, response.tsppath[0].position.x);
  EXPECT_DOUBLE_EQ(20, response.tsppath[1].position.x);
}

TEST_F(InstalledCore, TspRejectsEmptyRequest) {
  TspRequest request;
  TspResponse response;
  EXPECT_FALSE(planner.sortWaypoints(request, graph, response));
  EXPECT_EQ(PlanErrorCode::GP2008_TOO_FEW_WAYPOINTS, planner.current_fault_.code());
}

TEST_F(InstalledCore, AReusedResponseCannotExposeAnEarlierRouteAfterFailure) {
  ASSERT_TRUE(planner.route(req, graph, result));
  ASSERT_FALSE(ids().empty());
  req.start.position.x = std::numeric_limits<double>::quiet_NaN();
  ASSERT_FALSE(planner.route(req, graph, result));
  EXPECT_TRUE(ids().empty());
  req.start = pose(0);
  ASSERT_TRUE(planner.route(req, graph, result));
  EXPECT_TRUE(planner.current_fault_.ok());
  EXPECT_EQ((std::vector<std::string>{"SA", "AB"}), ids());
}

TEST_F(InstalledCore, InvalidStartPrecedesInvalidMap) {
  graph.nodes.clear();
  req.start.position.x = std::numeric_limits<double>::quiet_NaN();
  EXPECT_FALSE(plan());
  EXPECT_EQ(PlanErrorCode::GP2001_INVALID_START_POSE, planner.current_fault_.code());
}
}  // namespace
