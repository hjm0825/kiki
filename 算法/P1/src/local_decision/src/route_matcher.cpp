#include "local_decision/route_matcher.hpp"

#include <algorithm>
#include <cmath>
#include <limits>

namespace local_decision {

LocalRouteContext NearestPointRouteMatcher::Match(
    const VehicleState& vehicle_state,
    const GlobalPath& global_path,
    double look_forward_distance,
    double look_backward_distance) {
  LocalRouteContext context;
  context.global_path_id = global_path.global_path_id;
  context.look_forward_distance = look_forward_distance;
  context.look_backward_distance = look_backward_distance;

  if (!global_path.path_valid || global_path.global_path_points.empty()) {
    context.path_match_valid = false;
    context.on_global_path = false;
    return context;
  }

  const int nearest_idx = FindNearestPathPoint(
      vehicle_state, global_path.global_path_points);

  if (nearest_idx < 0) {
    context.path_match_valid = false;
    context.on_global_path = false;
    return context;
  }

  const auto& nearest = global_path.global_path_points[nearest_idx];

  context.matched_s = nearest.s;
  context.lateral_offset_to_global_path =
      std::hypot(vehicle_state.x - nearest.x, vehicle_state.y - nearest.y);

  double heading_error = vehicle_state.yaw - nearest.yaw;
  while (heading_error > M_PI) heading_error -= 2.0 * M_PI;
  while (heading_error < -M_PI) heading_error += 2.0 * M_PI;
  context.heading_error_to_global_path = heading_error;

  context.local_reference_points = ExtractLocalReference(
      global_path.global_path_points,
      nearest_idx,
      look_forward_distance,
      look_backward_distance);

  context.path_match_valid = !context.local_reference_points.empty();
  context.on_global_path = context.path_match_valid &&
                           context.lateral_offset_to_global_path < 2.0;

  return context;
}

int NearestPointRouteMatcher::FindNearestPathPoint(
    const VehicleState& vehicle_state,
    const std::vector<PathPoint>& points) const {
  if (points.empty()) {
    return -1;
  }

  int nearest_idx = -1;
  double min_distance = std::numeric_limits<double>::max();

  for (size_t i = 0; i < points.size(); ++i) {
    const double dx = vehicle_state.x - points[i].x;
    const double dy = vehicle_state.y - points[i].y;
    const double distance = dx * dx + dy * dy;

    if (distance < min_distance) {
      min_distance = distance;
      nearest_idx = static_cast<int>(i);
    }
  }

  return nearest_idx;
}

std::vector<PathPoint> NearestPointRouteMatcher::ExtractLocalReference(
    const std::vector<PathPoint>& points,
    int nearest_index,
    double look_forward_distance,
    double look_backward_distance) const {
  std::vector<PathPoint> local_points;

  if (nearest_index < 0 || nearest_index >= static_cast<int>(points.size())) {
    return local_points;
  }

  const double current_s = points[nearest_index].s;
  const double start_s = current_s - look_backward_distance;
  const double end_s = current_s + look_forward_distance;

  for (const auto& point : points) {
    if (point.s >= start_s && point.s <= end_s) {
      local_points.push_back(point);
    }
  }

  return local_points;
}

}  // namespace local_decision
