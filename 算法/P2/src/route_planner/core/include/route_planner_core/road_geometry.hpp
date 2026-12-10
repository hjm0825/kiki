#pragma once

#include <cstddef>
#include <route_planner_core/types.hpp>

namespace gp_core {
struct RoadProjection {
  bool valid = false;
  Point point;
  double yaw = 0.0;
  double distance = 0.0;
  double fraction = 0.0;  // XY arclength from start / total arclength
  std::size_t segment = 0;  // sampled edge segment containing the projection
  double segment_fraction = 0.0;
};
// Non-owning view over the sample sequence used during a single projection.
struct PointSamples {
  const void* data;
  std::size_t size;
  Point (*read)(const void*, std::size_t);

  template <class T>
  static PointSamples view(const std::vector<T>& samples) {
    return {samples.data(), samples.size(), [](const void* data, std::size_t i) {
      const auto& p = static_cast<const T*>(data)[i];
      return Point{p.x, p.y, p.z};
    }};
  }
};

RoadProjection projectRoad(const Point& start, const Point& end, int type,
                           const NavLimit& limit, const std::vector<double>& params,
                           PointSamples samples, const Point& query);

// Finite road strips: no longitudinal extension or endpoint caps.
RoadProjection projectRoad(const GeometryGraph& graph,
                           const Edge& edge,
                           const Point& point);
// Caller supplies a valid projection on this edge. Reuses an endpoint or
// inserts a node; never changes the source graph held by the map service.
int attachRoad(GeometryGraph& graph, std::size_t edge_index,
               const RoadProjection& projection, double snap_distance);
}
