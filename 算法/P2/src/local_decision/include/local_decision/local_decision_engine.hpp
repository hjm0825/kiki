#pragma once

#include <functional>
#include <memory>
#include <string>

#include "local_decision/behavior_selector.hpp"
#include "local_decision/constraint_builder.hpp"
#include "local_decision/failure_monitor.hpp"
#include "local_decision/local_decision_types.hpp"
#include "local_decision/narrow_passage_detector.hpp"
#include "local_decision/obstacle_analyzer.hpp"
#include "local_decision/obstacle_decider.hpp"
#include "local_decision/route_matcher.hpp"
#include "local_decision/scene_fusion_policy.hpp"
#include "local_decision/scene_recognizer.hpp"

namespace local_decision {

struct LocalDecisionEngineConfig {
  double look_forward_distance = 20.0;
  double look_backward_distance = 3.0;
  bool force_all_scenes = false;
  // When enabled, dynamic_decision is the only obstacle-behavior authority.
  // The legacy obstacle pipeline may still run for shadow diagnostics, but it
  // must not override the final KEEP/FOLLOW/STOP/OVERTAKE action.
  bool authoritative_obstacle_behavior = false;
  // A STOP is released only after this many consecutive valid non-STOP
  // dynamic results. STOP entry remains immediate.
  int dynamic_stop_release_confirm_cycles = 3;
  // Used only when a non-STOP authoritative result inherits a zero speed from
  // a legacy STOP/blocked scene.
  double authoritative_default_motion_speed = 0.5;
};

// Owned by one timer cycle. Never retain this result across cycles.
struct DynamicDecisionCycleResult {
  bool called = false;
  std::uint64_t sequence = 0;
  dynamic_decision::DynamicDecisionOutput output;
  std::string status = "dynamic_disabled";
};

std::string DescribeDynamicCycle(const DynamicDecisionCycleResult& result);

class LocalDecisionEngine {
 public:
  LocalDecisionEngine(
      const LocalDecisionEngineConfig& config,
      std::unique_ptr<IRouteMatcher> route_matcher,
      std::unique_ptr<IObstacleAnalyzer> obstacle_analyzer,
      std::unique_ptr<INarrowPassageDetector> narrow_passage_detector,
      std::unique_ptr<ISceneRecognizer> scene_recognizer,
      std::unique_ptr<IBehaviorSelector> behavior_selector,
      std::unique_ptr<IObstacleDecider> obstacle_decider,
      std::unique_ptr<ISceneFusionPolicy> scene_fusion_policy,
      std::unique_ptr<IConstraintBuilder> constraint_builder,
      std::unique_ptr<FailureMonitor> failure_monitor);

  // Registered before processing starts. Forced mode runs before baseline checks.
  using DynamicEvaluator = std::function<bool(
      std::uint64_t, dynamic_decision::DynamicDecisionOutput*, std::string*)>;
  void SetDynamicEvaluator(DynamicEvaluator evaluator);
  DynamicDecisionCycleResult EvaluateDynamicForCycle();

  bool Process(
      const DecisionInput& input,
      double current_time,
      DecisionOutput* output);

  bool ProcessToContext(
      const DecisionInput& input,
      double current_time,
      DecisionContext* context,
      const DynamicDecisionCycleResult* prepared = nullptr);

  DecisionOutput BuildOutput(const DecisionContext& context) const;

  LocalDecisionDebugOutput BuildDebugOutput(
      const DecisionContext& context) const;

  LocalDecisionDebugOutput BuildDebugOutput(
      const DecisionInput& input,
      const DecisionOutput& output,
      const std::string& reason,
      double latency_ms) const;

 private:
  bool ValidateInput(const DecisionInput& input, std::string* error) const;

  dynamic_decision::DynamicDecisionOutput StabilizeDynamicOutput(
      const dynamic_decision::DynamicDecisionOutput& output);

  BehaviorDecision BuildAuthoritativeDynamicBehavior(
      const DecisionInput& input,
      const BehaviorDecision& motion_seed,
      const dynamic_decision::DynamicDecisionOutput& output,
      std::uint64_t decision_sequence) const;

  BehaviorDecision BuildAuthoritativeFallbackStop(
      const DynamicDecisionCycleResult& cycle) const;

  GlobalPathSummary BuildGlobalPathSummary(
      const GlobalPath& global_path) const;

  LocalDecisionFrame BuildDecisionFrame(const DecisionContext& context) const;

  std::string BuildDecisionReason(const DecisionContext& context) const;

 private:
  LocalDecisionEngineConfig config_;
  DynamicEvaluator dynamic_evaluator_;
  std::uint64_t dynamic_sequence_ = 0;
  dynamic_decision::DynamicDecisionOutput stable_dynamic_output_;
  bool has_stable_dynamic_output_ = false;
  int dynamic_stop_clear_count_ = 0;

  std::unique_ptr<IRouteMatcher> route_matcher_;
  std::unique_ptr<IObstacleAnalyzer> obstacle_analyzer_;
  std::unique_ptr<INarrowPassageDetector> narrow_passage_detector_;
  std::unique_ptr<ISceneRecognizer> scene_recognizer_;
  std::unique_ptr<IBehaviorSelector> behavior_selector_;
  std::unique_ptr<IObstacleDecider> obstacle_decider_;
  std::unique_ptr<ISceneFusionPolicy> scene_fusion_policy_;
  std::unique_ptr<IConstraintBuilder> constraint_builder_;
  std::unique_ptr<FailureMonitor> failure_monitor_;
};

}  // namespace local_decision
