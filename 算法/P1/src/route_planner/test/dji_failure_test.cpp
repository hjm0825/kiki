#include <gtest/gtest.h>

#include <route_planner/dji.h>
#include <planning_fault/plan_fault.h>
#include <cmath>

namespace
{

sta_nav_msgs::msg::GeometryGraph makeGraph(int node_count)
{
  sta_nav_msgs::msg::GeometryGraph graph;
  for (int i = 0; i < node_count; ++i) {
    sta_nav_msgs::msg::Node node;
    node.point.x = static_cast<double>(i);
    graph.nodes.push_back(node);
  }
  return graph;
}

void addForwardEdge(
  sta_nav_msgs::msg::GeometryGraph & graph, int source, int target, double weight)
{
  sta_nav_msgs::msg::Edge edge;
  edge.start_node_id = source;
  edge.end_node_id = target;
  edge.type = 2;
  edge.weight = weight;
  edge.limit.direct = 3;
  graph.edges.push_back(edge);
}

TEST(DijkstraFailureResult, KeepsSuccessfulShortestPathUnchanged)
{
  auto graph = makeGraph(3);
  addForwardEdge(graph, 0, 1, 1.0);
  addForwardEdge(graph, 1, 2, 1.0);

  Dijkstra legacy_search(graph);
  const auto legacy_path = legacy_search.findShortestPath(0, 2);

  Dijkstra result_search(graph);
  const auto result = result_search.findShortestPathResult(0, 2);

  EXPECT_TRUE(result.ok());
  EXPECT_EQ(result.path, legacy_path);
  EXPECT_EQ(result.path, (std::vector<int>{0, 1, 2}));
}

TEST(DijkstraFailureResult, ReportsObstacleClosureOnlyWhenRawTopologyIsReachable)
{
  auto graph = makeGraph(3);
  addForwardEdge(graph, 0, 1, 1.0);
  addForwardEdge(graph, 1, 2, 1.0e7);

  Dijkstra search(graph);
  const auto result = search.findShortestPathResult(0, 2);

  Dijkstra length_search(graph);
  double length = 0.0;
  EXPECT_TRUE(length_search.findShortestPath(0, 2, length).empty());

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(
    result.failure.code(),
    planning_fault::PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES);
  EXPECT_TRUE(result.diagnostics.topology_reachable);
  EXPECT_FALSE(result.diagnostics.traversable_reachable);
  EXPECT_EQ(result.diagnostics.blocked_edge_count, 1);
}

TEST(DijkstraFailureResult, KeepsDisconnectedTopologyDistinctFromObstacleClosure)
{
  auto graph = makeGraph(4);
  addForwardEdge(graph, 0, 1, 1.0);
  addForwardEdge(graph, 2, 3, 1.0e13);

  Dijkstra search(graph);
  const auto result = search.findShortestPathResult(0, 3);

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(
    result.failure.code(),
    planning_fault::PlanErrorCode::GP5003_TOPOLOGY_UNREACHABLE);
  EXPECT_FALSE(result.diagnostics.topology_reachable);
}

TEST(DijkstraFailureResult, ReportsObstacleClosureForAckermannSearch)
{
  auto graph = makeGraph(3);
  addForwardEdge(graph, 0, 1, 1.0);
  addForwardEdge(graph, 1, 2, 1.0e7);

  Dijkstra search(graph);
  const auto result = search.findAckermannPathResult(0, 2, 0.0, M_PI);

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(
    result.failure.code(),
    planning_fault::PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES);
  EXPECT_TRUE(result.diagnostics.topology_reachable);
  EXPECT_FALSE(result.diagnostics.traversable_reachable);
}

TEST(DijkstraFailureResult, ReportsAckermannSourceWithoutFirstEdge)
{
  const auto graph = makeGraph(2);

  Dijkstra search(graph);
  const auto result = search.findAckermannPathResult(0, 1, 0.0, M_PI);

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(
    result.failure.code(),
    planning_fault::PlanErrorCode::GP6001_ACKERMANN_SOURCE_HAS_NO_FIRST_EDGE);
}

TEST(DijkstraFailureResult, AckermannIgnoresBlockedFirstEdgeWhenUsableRouteExists)
{
  auto graph = makeGraph(4);
  addForwardEdge(graph, 0, 1, 1.0e7);
  addForwardEdge(graph, 1, 3, 1.0);
  addForwardEdge(graph, 0, 2, 1.0);
  addForwardEdge(graph, 2, 3, 1.0);

  Dijkstra search(graph);
  const auto result = search.findAckermannPathResult(0, 3, 0.0, M_PI);

  ASSERT_TRUE(result.ok());
  EXPECT_EQ(result.path, (std::vector<int>{0, 2, 3}));
}

}  // namespace
