#pragma once

#include "local_decision/local_decision_types.hpp"

namespace local_decision {

struct FailureMonitorConfig {
  int continuous_failure_count_threshold = 5;
  double failure_duration_threshold = 3.0;
};

class FailureMonitor {
 public:
  explicit FailureMonitor(const FailureMonitorConfig& config);

  LocalSceneStatus Update(
      const GlobalPathSummary& global_path_summary,
      const LocalRouteContext& route_context,
      const SceneRecognition& scene,
      const BehaviorDecision& behavior,
      const LocalPlannerStatus& planner_status,
      double current_time);

 private:
  bool IsPlannerFailed(const LocalPlannerStatus& planner_status) const;

 private:
  FailureMonitorConfig config_;

  int failure_count_ = 0;
  double first_failure_time_ = -1.0;
};

}  // namespace local_decision
