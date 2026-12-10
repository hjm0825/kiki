#include "local_decision/obstacle_decider.hpp"

#include <algorithm>
#include <cmath>

#include <glog/logging.h>

namespace local_decision {

RuleBasedObstacleDecider::RuleBasedObstacleDecider(
    const ObstacleDeciderConfig& config)
    : config_(config) {}

ObstacleDecisionList RuleBasedObstacleDecider::Decide(
    const DecisionInput& input,
    const LocalRouteContext&,
    const SceneRecognition& scene,
    const ObstacleAnalysis& obstacle_analysis,
    const BehaviorDecision& behavior) {
  ObstacleDecisionList decision_list;

  for (const auto& risk : obstacle_analysis.obstacle_risks) {
    const auto obstacle_it = std::find_if(
        input.obstacles.begin(),
        input.obstacles.end(),
        [&risk](const ObstacleInfo& obstacle) {
          return obstacle.obstacle_id == risk.obstacle_id;
        });
    if (obstacle_it == input.obstacles.end()) {
      continue;
    }
    const auto& obstacle = *obstacle_it;

    ObstacleDecision decision;
    decision.obstacle_id = obstacle.obstacle_id;
    decision.pass_side = PassSide::PASS_NONE;
    decision.safe_distance = SafeDistanceForObstacle(obstacle);

    decision.ignore = risk.distance_to_vehicle > config_.ignore_distance &&
                      risk.risk_level == ObstacleRiskLevel::RISK_LOW;

    const bool is_blocking_obstacle =
        scene.obstacle_info.blocking_obstacle_id == obstacle.obstacle_id ||
        risk.blocks_reference;
    const bool is_follow_target =
        scene.following_info.lead_object_id == obstacle.obstacle_id;

    if (is_blocking_obstacle) {
      decision.ignore = false;
      decision.pass_side = scene.obstacle_info.recommended_pass_side;
      decision.need_yield =
          scene.obstacle_info.recommended_pass_side == PassSide::PASS_WAIT ||
          behavior.need_stop;
    } else if (is_follow_target) {
      decision.ignore = false;
      decision.pass_side = PassSide::PASS_WAIT;
      decision.need_yield = true;
      if (scene.following_info.desired_follow_distance > 0.0) {
        decision.safe_distance = scene.following_info.desired_follow_distance;
      }
    } else if (!decision.ignore &&
               (obstacle.is_dynamic || obstacle.obstacle_velocity > 0.05)) {
      decision.pass_side = PassSide::PASS_WAIT;
      decision.need_yield =
          risk.risk_level == ObstacleRiskLevel::RISK_HIGH ||
          risk.risk_level == ObstacleRiskLevel::RISK_CRITICAL;
    }

    decision.safe_distance *=
        scene.environment_risk_info.safety_buffer_scale;

    LOG(INFO) << "[ObstacleDecide] id=" << decision.obstacle_id
              << ", pass_side=" << static_cast<int>(decision.pass_side)
              << ", yield=" << decision.need_yield
              << ", ignore=" << decision.ignore
              << ", safe_dist=" << decision.safe_distance
              << ", is_blocking=" << is_blocking_obstacle
              << ", is_follow=" << is_follow_target
              << ", risk_level=" << static_cast<int>(risk.risk_level)
              << ", dist=" << risk.distance_to_vehicle;

    decision_list.decisions.push_back(decision);
  }

  LOG(INFO) << "[ObstacleDecide] risks_in=" << obstacle_analysis.obstacle_risks.size()
            << ", decisions_out=" << decision_list.decisions.size();

  return decision_list;
}

double RuleBasedObstacleDecider::SafeDistanceForObstacle(
    const ObstacleInfo& obstacle) const {
  if (obstacle.is_dynamic || obstacle.obstacle_velocity > 0.05) {
    return config_.dynamic_safe_distance;
  }
  return config_.static_safe_distance;
}

double RuleBasedObstacleDecider::DistanceToVehicle(
    const VehicleState& vehicle_state,
    const ObstacleInfo& obstacle) const {
  return std::hypot(
      obstacle.obstacle_pose.x - vehicle_state.x,
      obstacle.obstacle_pose.y - vehicle_state.y);
}

}  // namespace local_decision
