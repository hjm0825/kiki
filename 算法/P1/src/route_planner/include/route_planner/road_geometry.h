#ifndef ROUTE_PLANNER_ROAD_GEOMETRY_H_
#define ROUTE_PLANNER_ROAD_GEOMETRY_H_
#include <sta_nav_msgs/msg/geometry_graph.hpp>
#include <cstddef>
namespace route_planner {
struct RoadProjection {
  bool valid = false;
  geometry_msgs::msg::Point point;
  double yaw = 0.0;
  double distance = 0.0;
  double fraction = 0.0;  // XY arclength from start / total arclength
  std::size_t segment = 0;  // sampled edge segment containing the projection
  double segment_fraction = 0.0;
};
// Finite road strips: no longitudinal extension or endpoint caps.
RoadProjection projectRoad(const sta_nav_msgs::msg::GeometryGraph& graph,
                           const sta_nav_msgs::msg::Edge& edge,
                           const geometry_msgs::msg::Point& point);
// Caller supplies a valid projection on this edge. Reuses an endpoint or
// inserts a node; never changes the source graph held by the map service.
int attachRoad(sta_nav_msgs::msg::GeometryGraph& graph, std::size_t edge_index,
               const RoadProjection& projection, double snap_distance);
}
#endif
