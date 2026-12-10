#pragma once

#include "local_decision/local_decision_types.hpp"

namespace local_decision {

struct BehaviorSelectorConfig {
  double cruise_speed = 1.0;
  double narrow_passage_speed = 0.4;
  // 安全裕度较小时的窄通道极低速（文档 §17：极低速通行、严格跟踪参考线）。
  double narrow_passage_crawl_speed = 0.2;
  // 触发极低速的安全裕度阈值（available_width - vehicle_width 低于该值时降为爬行速度）。
  double narrow_passage_low_margin = 0.3;
  double following_min_speed = 0.2;
  double intersection_speed = 0.5;
  double avoidance_speed = 0.6;

  bool enable_behavior_debounce = true;
  int behavior_hold_frames = 3;
  int debounce_bypass_priority = 80;
};

struct BehaviorSelectorState {
  BehaviorDecision stable_decision;
  BehaviorDecision candidate_decision;
  int candidate_count = 0;
  bool has_stable_decision = false;
};

class IBehaviorSelector {
 public:
  virtual ~IBehaviorSelector() = default;

  virtual BehaviorDecision SelectBehavior(
      const SceneRecognition& scene,
      const VehicleState& vehicle_state,
      const RoadWidthContext& road_width_context,
      const EnvironmentContext& environment_context,
      const LocalPlannerStatus& planner_status) = 0;
};

class RuleBasedBehaviorSelector final : public IBehaviorSelector {
 public:
  explicit RuleBasedBehaviorSelector(const BehaviorSelectorConfig& config);

  BehaviorDecision SelectBehavior(
      const SceneRecognition& scene,
      const VehicleState& vehicle_state,
      const RoadWidthContext& road_width_context,
      const EnvironmentContext& environment_context,
      const LocalPlannerStatus& planner_status) override;

 private:
  BehaviorDecision BuildCruiseDecision() const;
  BehaviorDecision BuildNarrowPassageDecision(const SceneRecognition& scene) const;
  BehaviorDecision BuildFollowingDecision(const SceneRecognition& scene) const;
  BehaviorDecision BuildAvoidanceDecision(const SceneRecognition& scene) const;
  BehaviorDecision BuildLaneChangeDecision(const SceneRecognition& scene) const;
  BehaviorDecision BuildIntersectionDecision(const SceneRecognition& scene) const;
  BehaviorDecision BuildStopDecision() const;
  void ApplyEnvironmentAdjustment(
      const SceneRecognition& scene,
      const EnvironmentContext& environment_context,
      BehaviorDecision* decision) const;
  BehaviorDecision ApplyDebounce(
      const BehaviorDecision& raw_decision,
      const LocalPlannerStatus& planner_status);
  bool ShouldBypassDebounce(
      const BehaviorDecision& raw_decision,
      const LocalPlannerStatus& planner_status) const;

 private:
  BehaviorSelectorConfig config_;
  BehaviorSelectorState state_;
};

}  // namespace local_decision
