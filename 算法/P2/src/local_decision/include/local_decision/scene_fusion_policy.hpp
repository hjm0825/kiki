#pragma once

#include "local_decision/local_decision_types.hpp"

namespace local_decision {

struct SceneFusionPolicyConfig {
  int lane_change_priority = 75;
  int yield_priority = 85;
  int emergency_stop_priority = 100;
};

class ISceneFusionPolicy {
 public:
  virtual ~ISceneFusionPolicy() = default;

  virtual BehaviorDecision Fuse(
      const SceneRecognition& scene,
      const ObstacleAnalysis& obstacle_analysis,
      const ObstacleDecisionList& obstacle_decisions,
      const BehaviorDecision& raw_behavior,
      const EnvironmentContext& environment_context,
      const LocalPlannerStatus& planner_status) = 0;
};

class RuleBasedSceneFusionPolicy final : public ISceneFusionPolicy {
 public:
  explicit RuleBasedSceneFusionPolicy(const SceneFusionPolicyConfig& config);

  BehaviorDecision Fuse(
      const SceneRecognition& scene,
      const ObstacleAnalysis& obstacle_analysis,
      const ObstacleDecisionList& obstacle_decisions,
      const BehaviorDecision& raw_behavior,
      const EnvironmentContext& environment_context,
      const LocalPlannerStatus& planner_status) override;

 private:
  BehaviorDecision BuildLaneChangeDecision(
      const LaneChangeSceneInfo& lane_change_info,
      const BehaviorDecision& raw_behavior) const;

  BehaviorDecision BuildStopDecision(
      const BehaviorDecision& raw_behavior,
      int priority) const;

  bool HasYieldDecision(
      const ObstacleDecisionList& obstacle_decisions) const;

  bool HasLaneChangeSecondaryScene(
      const SceneRecognition& scene) const;

 private:
  SceneFusionPolicyConfig config_;
};

}  // namespace local_decision
