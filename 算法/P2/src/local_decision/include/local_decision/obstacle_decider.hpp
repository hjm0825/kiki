#pragma once

#include "local_decision/local_decision_types.hpp"

namespace local_decision {

struct ObstacleDeciderConfig {
  double static_safe_distance = 0.8;
  double dynamic_safe_distance = 1.5;
  double ignore_distance = 30.0;
};

class IObstacleDecider {
 public:
  virtual ~IObstacleDecider() = default;

  virtual ObstacleDecisionList Decide(
      const DecisionInput& input,
      const LocalRouteContext& route_context,
      const SceneRecognition& scene,
      const ObstacleAnalysis& obstacle_analysis,
      const BehaviorDecision& behavior) = 0;
};

class RuleBasedObstacleDecider final : public IObstacleDecider {
 public:
  explicit RuleBasedObstacleDecider(const ObstacleDeciderConfig& config);

  ObstacleDecisionList Decide(
      const DecisionInput& input,
      const LocalRouteContext& route_context,
      const SceneRecognition& scene,
      const ObstacleAnalysis& obstacle_analysis,
      const BehaviorDecision& behavior) override;

 private:
  double SafeDistanceForObstacle(const ObstacleInfo& obstacle) const;
  double DistanceToVehicle(
      const VehicleState& vehicle_state,
      const ObstacleInfo& obstacle) const;

 private:
  ObstacleDeciderConfig config_;
};

}  // namespace local_decision
