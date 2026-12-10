#pragma once

#include "local_decision/local_decision_types.hpp"

namespace local_decision {

class IRouteMatcher {
 public:
  virtual ~IRouteMatcher() = default;

  virtual LocalRouteContext Match(
      const VehicleState& vehicle_state,
      const GlobalPath& global_path,
      double look_forward_distance,
      double look_backward_distance) = 0;
};

class NearestPointRouteMatcher final : public IRouteMatcher {
 public:
  LocalRouteContext Match(
      const VehicleState& vehicle_state,
      const GlobalPath& global_path,
      double look_forward_distance,
      double look_backward_distance) override;

 private:
  int FindNearestPathPoint(
      const VehicleState& vehicle_state,
      const std::vector<PathPoint>& points) const;

  std::vector<PathPoint> ExtractLocalReference(
      const std::vector<PathPoint>& points,
      int nearest_index,
      double look_forward_distance,
      double look_backward_distance) const;
};

}  // namespace local_decision
