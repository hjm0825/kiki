#include "local_decision/scene_fusion_policy.hpp"

#include <algorithm>

#include <glog/logging.h>

namespace local_decision {

RuleBasedSceneFusionPolicy::RuleBasedSceneFusionPolicy(
    const SceneFusionPolicyConfig& config)
    : config_(config) {}

BehaviorDecision RuleBasedSceneFusionPolicy::Fuse(
    const SceneRecognition& scene,
    const ObstacleAnalysis& obstacle_analysis,
    const ObstacleDecisionList& obstacle_decisions,
    const BehaviorDecision& raw_behavior,
    const EnvironmentContext& environment_context,
    const LocalPlannerStatus& planner_status) {
  if (environment_context.severe_weather ||
      scene.environment_risk_info.severe_weather ||
      obstacle_analysis.highest_risk_level ==
          ObstacleRiskLevel::RISK_CRITICAL ||
      planner_status.planner_status == PlannerStatus::PLANNER_FAILED ||
      planner_status.planner_status ==
          PlannerStatus::PLANNER_NO_VALID_TRAJECTORY) {
    LOG(INFO) << "[SceneFusion] emergency stop triggered"
              << ", severe_weather=" << environment_context.severe_weather
              << ", env_severe=" << scene.environment_risk_info.severe_weather
              << ", highest_risk=" << static_cast<int>(obstacle_analysis.highest_risk_level)
              << ", planner_status=" << static_cast<int>(planner_status.planner_status);
    return BuildStopDecision(raw_behavior, config_.emergency_stop_priority);
  }

  // A lane-change scene must not release an existing stop/non-passable decision.
  if (raw_behavior.need_stop ||
      raw_behavior.behavior_type == BehaviorType::BEHAVIOR_STOP_WAIT ||
      raw_behavior.planner_mode == PlannerMode::PLANNER_MODE_STOP) {
    return BuildStopDecision(raw_behavior, raw_behavior.priority);
  }

  const bool lane_change_allowed_by_behavior =
      raw_behavior.allow_lane_change ||
      scene.primary_scene == SceneType::SCENE_OBSTACLE_AVOIDANCE;

  if ((scene.lane_change_info.is_lane_change_scene ||
       HasLaneChangeSecondaryScene(scene)) &&
      scene.lane_change_info.target_lane_safe &&
      lane_change_allowed_by_behavior &&
      !scene.environment_risk_info.has_environment_risk) {
    LOG(INFO) << "[SceneFusion] lane change decision built"
              << ", is_scene=" << scene.lane_change_info.is_lane_change_scene
              << ", has_secondary=" << HasLaneChangeSecondaryScene(scene)
              << ", target_safe=" << scene.lane_change_info.target_lane_safe
              << ", allowed_by_behavior=" << lane_change_allowed_by_behavior
              << ", target_side=" << static_cast<int>(scene.lane_change_info.target_side);
    return BuildLaneChangeDecision(scene.lane_change_info, raw_behavior);
  }

  if (HasYieldDecision(obstacle_decisions)) {
    LOG(INFO) << "[SceneFusion] yield/stop decision from obstacle decisions";
    for (const auto& d : obstacle_decisions.decisions) {
      if (!d.ignore && d.need_yield) {
        LOG(INFO) << "[SceneFusion]   yield_obstacle=" << d.obstacle_id
                  << ", pass_side=" << static_cast<int>(d.pass_side);
      }
    }
    return BuildStopDecision(raw_behavior, config_.yield_priority);
  }

  LOG(INFO) << "[SceneFusion] pass through raw behavior"
            << ", type=" << static_cast<int>(raw_behavior.behavior_type)
            << ", speed=" << raw_behavior.target_speed;
  return raw_behavior;
}

BehaviorDecision RuleBasedSceneFusionPolicy::BuildLaneChangeDecision(
    const LaneChangeSceneInfo& lane_change_info,
    const BehaviorDecision& raw_behavior) const {
  BehaviorDecision decision = raw_behavior;
  decision.behavior_type =
      lane_change_info.target_side == PassSide::PASS_RIGHT
          ? BehaviorType::BEHAVIOR_LANE_CHANGE_RIGHT
          : BehaviorType::BEHAVIOR_LANE_CHANGE_LEFT;
  decision.planner_mode = PlannerMode::PLANNER_MODE_LANE_CHANGE;
  decision.allow_lane_change = true;
  decision.allow_obstacle_avoidance = true;
  decision.need_stop = false;
  decision.priority = std::max(decision.priority, config_.lane_change_priority);
  return decision;
}

BehaviorDecision RuleBasedSceneFusionPolicy::BuildStopDecision(
    const BehaviorDecision& raw_behavior,
    int priority) const {
  BehaviorDecision decision = raw_behavior;
  decision.behavior_type = BehaviorType::BEHAVIOR_STOP_WAIT;
  decision.planner_mode = PlannerMode::PLANNER_MODE_STOP;
  decision.target_speed = 0.0;
  decision.need_stop = true;
  decision.allow_lane_change = false;
  decision.allow_obstacle_avoidance = false;
  decision.priority = std::max(decision.priority, priority);
  return decision;
}

bool RuleBasedSceneFusionPolicy::HasYieldDecision(
    const ObstacleDecisionList& obstacle_decisions) const {
  for (const auto& decision : obstacle_decisions.decisions) {
    if (!decision.ignore && decision.need_yield) {
      return true;
    }
  }
  return false;
}

bool RuleBasedSceneFusionPolicy::HasLaneChangeSecondaryScene(
    const SceneRecognition& scene) const {
  return std::find(
             scene.secondary_scenes.begin(),
             scene.secondary_scenes.end(),
             SceneType::SCENE_LANE_CHANGE) != scene.secondary_scenes.end();
}

}  // namespace local_decision
