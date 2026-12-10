#include <gtest/gtest.h>

#include <limits>

#include <route_planner/plan_validation.h>

namespace {

using planning_fault::PlanErrorCode;

sta_nav_msgs::msg::GeometryGraph makeValidGraph()
{
  sta_nav_msgs::msg::GeometryGraph graph;

  sta_nav_msgs::msg::Node first;
  first.id = "first";
  first.point.x = 0.0;
  first.orientation.w = 1.0;
  graph.nodes.push_back(first);

  sta_nav_msgs::msg::Node second;
  second.id = "second";
  second.point.x = 1.0;
  second.orientation.w = 1.0;
  graph.nodes.push_back(second);

  sta_nav_msgs::msg::Edge edge;
  edge.id = "edge";
  edge.start_node_id = 0;
  edge.end_node_id = 1;
  edge.type = 2;
  edge.weight = 1.0;
  edge.limit.direct = 3;
  edge.limit.lanewidth = 3.0;
  graph.edges.push_back(edge);
  return graph;
}

void expectCode(const sta_nav_msgs::msg::GeometryGraph& graph,
                PlanErrorCode expected)
{
  const auto fault = route_planner::validateRouteMap(graph, "test_validation");
  ASSERT_FALSE(fault.ok());
  EXPECT_EQ(fault.code(), expected);
  EXPECT_EQ(fault.stage(), "test_validation");
}

TEST(PlanValidation, AcceptsValidMap)
{
  const auto fault =
      route_planner::validateRouteMap(makeValidGraph(), "valid_map");
  EXPECT_TRUE(fault.ok());
}

TEST(PlanValidation, ReportsEmptyNodes)
{
  sta_nav_msgs::msg::GeometryGraph graph;
  expectCode(graph, PlanErrorCode::GP3001_EMPTY_MAP_NODES);
}

TEST(PlanValidation, ReportsEmptyEdges)
{
  auto graph = makeValidGraph();
  graph.edges.clear();
  expectCode(graph, PlanErrorCode::GP3002_EMPTY_MAP_EDGES);
}

TEST(PlanValidation, ReportsInvalidNodePose)
{
  auto graph = makeValidGraph();
  graph.nodes[0].point.x = std::numeric_limits<double>::quiet_NaN();
  expectCode(graph, PlanErrorCode::GP3004_INVALID_NODE_POSE);
}

TEST(PlanValidation, ReportsEdgeEndpointOutOfRange)
{
  auto graph = makeValidGraph();
  graph.edges[0].end_node_id = 99;
  expectCode(graph, PlanErrorCode::GP3005_EDGE_ENDPOINT_OUT_OF_RANGE);
}

TEST(PlanValidation, ReportsInvalidEdgeWeight)
{
  auto graph = makeValidGraph();
  graph.edges[0].weight = -1.0;
  expectCode(graph, PlanErrorCode::GP3006_INVALID_EDGE_WEIGHT);
}

TEST(PlanValidation, ReportsInvalidDirect)
{
  auto graph = makeValidGraph();
  graph.edges[0].limit.direct = 99;
  expectCode(graph, PlanErrorCode::GP3007_INVALID_EDGE_DIRECT);
}

TEST(PlanValidation, ReportsInvalidEdgeType)
{
  auto graph = makeValidGraph();
  graph.edges[0].type = 4;
  expectCode(graph, PlanErrorCode::GP3008_INVALID_EDGE_TYPE);
}

TEST(PlanValidation, ReportsType1TooFewPoints)
{
  auto graph = makeValidGraph();
  graph.edges[0].type = 1;
  expectCode(graph, PlanErrorCode::GP3009_TYPE1_TOO_FEW_POINTS);
}

TEST(PlanValidation, ReportsType1SizeMismatch)
{
  auto graph = makeValidGraph();
  graph.edges[0].type = 1;
  graph.edges[0].points.push_back(graph.nodes[0].point);
  graph.edges[0].points.push_back(graph.nodes[1].point);
  expectCode(graph, PlanErrorCode::GP3010_TYPE1_SIZE_MISMATCH);
}

TEST(PlanValidation, ReportsType1InvalidSample)
{
  auto graph = makeValidGraph();
  graph.edges[0].type = 1;
  graph.edges[0].points.push_back(graph.nodes[0].point);
  graph.edges[0].points.push_back(graph.nodes[1].point);
  graph.edges[0].orientations.push_back(graph.nodes[0].orientation);
  graph.edges[0].orientations.push_back(graph.nodes[1].orientation);
  graph.edges[0].points[1].y = std::numeric_limits<double>::infinity();
  expectCode(graph, PlanErrorCode::GP3011_TYPE1_INVALID_SAMPLE);
}

TEST(PlanValidation, ReportsType2ZeroLength)
{
  auto graph = makeValidGraph();
  graph.nodes[1].point = graph.nodes[0].point;
  expectCode(graph, PlanErrorCode::GP3012_TYPE2_ZERO_LENGTH);
}

TEST(PlanValidation, ReportsType3TooFewParams)
{
  auto graph = makeValidGraph();
  graph.edges[0].type = 3;
  graph.edges[0].params.push_back(0.0);
  graph.edges[0].params.push_back(0.0);
  expectCode(graph, PlanErrorCode::GP3013_TYPE3_TOO_FEW_PARAMS);
}

TEST(PlanValidation, ReportsType3InvalidParam)
{
  auto graph = makeValidGraph();
  graph.edges[0].type = 3;
  graph.edges[0].params.push_back(0.0);
  graph.edges[0].params.push_back(0.0);
  graph.edges[0].params.push_back(std::numeric_limits<double>::quiet_NaN());
  expectCode(graph, PlanErrorCode::GP3014_TYPE3_INVALID_PARAM);
}

}  // namespace
