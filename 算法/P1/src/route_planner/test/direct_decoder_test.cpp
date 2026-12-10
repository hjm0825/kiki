#include <gtest/gtest.h>

#include <route_planner/dji.h>
#include <route_planner/direct_decoder.h>
#include <cmath>
#include <vector>

namespace {

struct DecodeCase
{
    int raw;
    int a_to_b;
    int b_to_a;
};

TEST(DirectDecoder, DecodesAllNewDirectValues)
{
    const DecodeCase cases[] = {
        {100, 0, 0}, {101, 0, 2}, {102, 0, 3}, {103, 0, 5},
        {104, 2, 0}, {105, 2, 2}, {106, 2, 3}, {107, 2, 5},
        {108, 3, 0}, {109, 3, 2}, {110, 3, 3}, {111, 3, 5},
        {112, 5, 0}, {113, 5, 2}, {114, 5, 3}, {115, 5, 5}
    };

    for(const DecodeCase& test_case : cases) {
        route_planner::DecodedDirect decoded;
        ASSERT_TRUE(route_planner::decodeDirect(test_case.raw, decoded));
        EXPECT_EQ(test_case.a_to_b, decoded.a_to_b) << "raw=" << test_case.raw;
        EXPECT_EQ(test_case.b_to_a, decoded.b_to_a) << "raw=" << test_case.raw;
        EXPECT_EQ(decoded.a_to_b,
                  route_planner::directForTraversal(decoded, true));
        EXPECT_EQ(decoded.b_to_a,
                  route_planner::directForTraversal(decoded, false));
    }
}

TEST(DirectDecoder, RejectsValuesOutsideNewEncodingRange)
{
    route_planner::DecodedDirect decoded;
    decoded.a_to_b = 3;
    decoded.b_to_a = 2;

    EXPECT_FALSE(route_planner::decodeDirect(99, decoded));
    EXPECT_EQ(0, decoded.a_to_b);
    EXPECT_EQ(0, decoded.b_to_a);

    decoded.a_to_b = 3;
    decoded.b_to_a = 2;
    EXPECT_FALSE(route_planner::decodeDirect(116, decoded));
    EXPECT_EQ(0, decoded.a_to_b);
    EXPECT_EQ(0, decoded.b_to_a);
}

struct BuiltEdgeExpectation
{
    int from;
    int to;
    int direct;
};

sta_nav_msgs::msg::GeometryGraph makeDirectGraph(int direct)
{
    sta_nav_msgs::msg::GeometryGraph graph;
    for(int i = 0; i < 2; ++i) {
        sta_nav_msgs::msg::Node node;
        node.point.x = static_cast<double>(i);
        graph.nodes.push_back(node);
    }

    sta_nav_msgs::msg::Edge edge;
    edge.start_node_id = 0;
    edge.end_node_id = 1;
    edge.type = 2;
    edge.weight = 1.0;
    edge.limit.direct = direct;
    graph.edges.push_back(edge);
    return graph;
}

void expectBuiltEdges(int raw_direct,
                      const std::vector<BuiltEdgeExpectation>& expected)
{
    Dijkstra search(makeDirectGraph(raw_direct));
    ASSERT_EQ(expected.size(), search.edges_.size()) << "raw=" << raw_direct;
    for(size_t i = 0; i < expected.size(); ++i) {
        EXPECT_EQ(expected[i].from, search.edges_[i].f) << "raw=" << raw_direct;
        EXPECT_EQ(expected[i].to, search.edges_[i].v) << "raw=" << raw_direct;
        EXPECT_EQ(expected[i].direct, search.edges_[i].direct) << "raw=" << raw_direct;
    }
}

TEST(DirectDecoder, DijkstraBuildsDecodedDirections)
{
    expectBuiltEdges(100, {});
    expectBuiltEdges(101, {{1, 0, 2}});
    expectBuiltEdges(104, {{0, 1, 2}});
    expectBuiltEdges(105, {{0, 1, 2}, {1, 0, 2}});
    expectBuiltEdges(106, {{0, 1, 2}, {1, 0, 3}});
    expectBuiltEdges(109, {{0, 1, 3}, {1, 0, 2}});
    expectBuiltEdges(110, {{0, 1, 3}, {1, 0, 3}});
    expectBuiltEdges(103, {{1, 0, 5}});
    expectBuiltEdges(112, {{0, 1, 5}});
    expectBuiltEdges(115, {{0, 1, 5}, {1, 0, 5}});
}

TEST(DirectDecoder, DijkstraKeepsLegacyDirectionsCompatible)
{
    expectBuiltEdges(1, {{0, 1, 3}, {1, 0, 3}});
    expectBuiltEdges(2, {{0, 1, 3}, {1, 0, 3}});
    expectBuiltEdges(3, {{0, 1, 3}});
    expectBuiltEdges(4, {{1, 0, 3}});
}

sta_nav_msgs::msg::GeometryGraph makeThreeNodeGraph(
    double goal_x, int first_direct, int second_direct)
{
    sta_nav_msgs::msg::GeometryGraph graph;
    const double coordinates[][2] = {{0.0, 0.0}, {1.0, 0.0}, {goal_x, 0.0}};
    for(int i = 0; i < 3; ++i) {
        sta_nav_msgs::msg::Node node;
        node.point.x = coordinates[i][0];
        node.point.y = coordinates[i][1];
        graph.nodes.push_back(node);
    }
    sta_nav_msgs::msg::Edge first;
    first.start_node_id = 0;
    first.end_node_id = 1;
    first.type = 2;
    first.weight = 1.0;
    first.limit.direct = first_direct;
    graph.edges.push_back(first);
    sta_nav_msgs::msg::Edge second = first;
    second.start_node_id = 1;
    second.end_node_id = 2;
    second.limit.direct = second_direct;
    graph.edges.push_back(second);
    return graph;
}

TEST(AckermannSearch, ForwardOnlyUsesGeometricYaw)
{
    Dijkstra search(makeThreeNodeGraph(2.0, 108, 108));
    search.setTurnAngleThreshold(0.1);
    const route_planner::AckermannSearchResult result =
        search.findAckermannPathResult(0, 1, 0.0, 0.1);

    ASSERT_TRUE(result.ok());
    ASSERT_EQ(result.segments.size(), 1u);
    EXPECT_EQ(result.segments[0].drive_direct, 3);
}

TEST(AckermannSearch, ReverseOnlyAddsPiToGeometricYaw)
{
    Dijkstra search(makeThreeNodeGraph(2.0, 104, 108));
    search.setTurnAngleThreshold(0.1);
    const route_planner::AckermannSearchResult result =
        search.findAckermannPathResult(0, 1, M_PI, 0.1);

    ASSERT_TRUE(result.ok());
    ASSERT_EQ(result.segments.size(), 1u);
    EXPECT_EQ(result.segments[0].drive_direct, 2);
}

TEST(AckermannSearch, BothPermissionSelectsForwardAtStart)
{
    Dijkstra search(makeThreeNodeGraph(2.0, 112, 108));
    search.setTurnAngleThreshold(0.1);
    const route_planner::AckermannSearchResult result =
        search.findAckermannPathResult(0, 2, 0.0, 0.1);
    ASSERT_TRUE(result.ok());
    ASSERT_EQ(result.segments.size(), 2u);
    EXPECT_EQ(result.segments[0].route_edge_index, 0);
    EXPECT_EQ(result.segments[1].route_edge_index, 1);
    EXPECT_EQ(result.segments[0].drive_direct, 3);
    EXPECT_EQ(result.segments[1].drive_direct, 3);
}

TEST(AckermannSearch, BothPermissionSelectsReverseAtStart)
{
    Dijkstra search(makeThreeNodeGraph(2.0, 112, 108));
    search.setTurnAngleThreshold(0.1);
    const route_planner::AckermannSearchResult result =
        search.findAckermannPathResult(0, 1, M_PI, 0.1);
    ASSERT_TRUE(result.ok());
    ASSERT_EQ(result.segments.size(), 1u);
    EXPECT_EQ(result.segments[0].drive_direct, 2);
}

TEST(AckermannSearch, BothPassingStatesRemainDistinctForLaterExpansion)
{
    Dijkstra search(makeThreeNodeGraph(0.0, 112, 108));
    search.setTurnAngleThreshold(0.1);
    const route_planner::AckermannSearchResult result =
        search.findAckermannPathResult(0, 2, M_PI / 2.0, M_PI / 2.0);
    ASSERT_TRUE(result.ok());
    ASSERT_EQ(result.segments.size(), 2u);
    EXPECT_EQ(result.segments[0].drive_direct, 2);
    EXPECT_EQ(result.segments[1].drive_direct, 3);
    EXPECT_GE(result.diagnostics.turn_block_count, 1);
}

TEST(AckermannSearch, MayReturnToSourceWithoutClosingItsEdges)
{
    sta_nav_msgs::msg::GeometryGraph graph;
    const double coordinates[][2] = {{0.0, 0.0}, {1.0, 0.0}, {-1.0, 0.0}};
    for(int i = 0; i < 3; ++i) {
        sta_nav_msgs::msg::Node node;
        node.point.x = coordinates[i][0];
        node.point.y = coordinates[i][1];
        graph.nodes.push_back(node);
    }
    sta_nav_msgs::msg::Edge loop_edge;
    loop_edge.start_node_id = 0;
    loop_edge.end_node_id = 1;
    loop_edge.type = 2;
    loop_edge.weight = 1.0;
    loop_edge.limit.direct = 110;
    graph.edges.push_back(loop_edge);
    sta_nav_msgs::msg::Edge goal_edge = loop_edge;
    goal_edge.end_node_id = 2;
    goal_edge.limit.direct = 108;
    graph.edges.push_back(goal_edge);

    Dijkstra search(graph);
    search.setTurnAngleThreshold(M_PI);
    const route_planner::AckermannSearchResult result =
        search.findAckermannPathResult(0, 2, 0.0, 0.1);
    ASSERT_TRUE(result.ok());
    EXPECT_EQ(search.route_map_.edges[0].limit.direct, 110);
    EXPECT_EQ(search.route_map_.edges[1].limit.direct, 108);
    EXPECT_EQ(result.path, (std::vector<int>{0, 1, 0, 2}));
    ASSERT_EQ(result.segments.size(), 3u);
    EXPECT_EQ(result.segments[0].route_edge_index, 0);
    EXPECT_EQ(result.segments[1].route_edge_index, 0);
    EXPECT_EQ(result.segments[2].route_edge_index, 1);
    for(const route_planner::PathSegmentSelection& segment : result.segments) {
        EXPECT_TRUE(segment.drive_direct == 2 || segment.drive_direct == 3);
    }
}

TEST(AckermannSearch, KeepsExactParallelEdgeSelection)
{
    sta_nav_msgs::msg::GeometryGraph graph;
    for(int i = 0; i < 3; ++i) {
        sta_nav_msgs::msg::Node node;
        node.point.x = static_cast<double>(i);
        graph.nodes.push_back(node);
    }

    sta_nav_msgs::msg::Edge slow_edge;
    slow_edge.start_node_id = 0;
    slow_edge.end_node_id = 1;
    slow_edge.type = 2;
    slow_edge.weight = 10.0;
    slow_edge.limit.direct = 108;
    graph.edges.push_back(slow_edge);

    sta_nav_msgs::msg::Edge fast_edge = slow_edge;
    fast_edge.weight = 1.0;
    graph.edges.push_back(fast_edge);

    sta_nav_msgs::msg::Edge tail_edge = fast_edge;
    tail_edge.start_node_id = 1;
    tail_edge.end_node_id = 2;
    graph.edges.push_back(tail_edge);

    Dijkstra search(graph);
    search.setTurnAngleThreshold(0.1);
    const route_planner::AckermannSearchResult result =
        search.findAckermannPathResult(0, 2, 0.0, 0.1);

    ASSERT_TRUE(result.ok());
    ASSERT_EQ(result.segments.size(), 2u);
    EXPECT_EQ(result.segments[0].route_edge_index, 1);
    EXPECT_EQ(result.segments[1].route_edge_index, 2);
    EXPECT_EQ(result.segments[0].drive_direct, 3);
    EXPECT_EQ(result.segments[1].drive_direct, 3);
}

}  // namespace
