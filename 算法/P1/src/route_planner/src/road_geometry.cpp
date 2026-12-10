#include <route_planner/road_geometry.h>
#include <route_planner/core_conversion.hpp>
#include <route_planner_core/road_geometry.hpp>

namespace route_planner {

RoadProjection projectRoad(const sta_nav_msgs::msg::GeometryGraph& graph,
                           const sta_nav_msgs::msg::Edge& edge,
                           const geometry_msgs::msg::Point& point) {
  if (edge.start_node_id >= graph.nodes.size() || edge.end_node_id >= graph.nodes.size())
    return RoadProjection();
  gp_core::NavLimit width;
  width.left_lanenum = edge.limit.left_lanenum;
  width.right_lanenum = edge.limit.right_lanenum;
  width.lanewidth = edge.limit.lanewidth;
  const auto projection = gp_core::projectRoad(
      toCore(graph.nodes[edge.start_node_id].point), toCore(graph.nodes[edge.end_node_id].point),
      edge.type, width, edge.params, gp_core::PointSamples::view(edge.points), toCore(point));
  return {projection.valid, fromCore(projection.point), projection.yaw, projection.distance,
          projection.fraction, projection.segment, projection.segment_fraction};
}

int attachRoad(sta_nav_msgs::msg::GeometryGraph& graph, std::size_t edge_index,
               const RoadProjection& projection, double snap_distance) {
  auto work = toCore(graph);
  gp_core::RoadProjection q{projection.valid, toCore(projection.point), projection.yaw,
                            projection.distance, projection.fraction, projection.segment,
                            projection.segment_fraction};
  const int index = gp_core::attachRoad(work, edge_index, q, snap_distance);
  if (work.nodes.size() != graph.nodes.size()) {
    graph.nodes.push_back(fromCore(work.nodes.back()));
    graph.edges[edge_index] = fromCore(work.edges[edge_index]);
    graph.edges.push_back(fromCore(work.edges.back()));
  }
  return index;
}

}  // namespace route_planner
