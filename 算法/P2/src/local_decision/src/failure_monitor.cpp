#include "local_decision/failure_monitor.hpp"

#include <glog/logging.h>

namespace local_decision {

FailureMonitor::FailureMonitor(const FailureMonitorConfig& config)
    : config_(config) {}

LocalSceneStatus FailureMonitor::Update(
    const GlobalPathSummary& global_path_summary,
    const LocalRouteContext& route_context,
    const SceneRecognition& scene,
    const BehaviorDecision& behavior,
    const LocalPlannerStatus& planner_status,
    double current_time) {
  LocalSceneStatus status;
  status.header.timestamp = current_time;
  status.header.frame_id = "map";
  status.header.source = "local_decision";

  status.task_id = global_path_summary.task_id;
  status.mission_id = global_path_summary.mission_id;
  status.global_path_id = global_path_summary.global_path_id;

  status.current_scene = scene.primary_scene;
  status.current_behavior = behavior.behavior_type;

  status.path_match_valid = route_context.path_match_valid;
  status.failure_code = planner_status.failure_code;
  status.reference_blocked = planner_status.reference_line_blocked;
  status.blocking_obstacle_id = planner_status.blocking_obstacle_id;

  const bool planner_failed = IsPlannerFailed(planner_status);
  status.local_planner_failed = planner_failed;
  status.no_valid_trajectory =
      planner_status.planner_status == PlannerStatus::PLANNER_NO_VALID_TRAJECTORY;

  if (planner_failed) {
    if (failure_count_ == 0) {
      first_failure_time_ = current_time;
      LOG(WARNING) << "[FailureMonitor] planner failure FIRST detected"
                   << ", status=" << static_cast<int>(planner_status.planner_status)
                   << ", failure_code=" << static_cast<int>(planner_status.failure_code)
                   << ", ref_blocked=" << planner_status.reference_line_blocked
                   << ", blocking_obs=" << planner_status.blocking_obstacle_id;
    }
    ++failure_count_;
    if (failure_count_ % 10 == 0) {
      LOG(WARNING) << "[FailureMonitor] planner failure CONTINUOUS"
                   << ", count=" << failure_count_
                   << ", duration=" << (current_time - first_failure_time_) << "s"
                   << ", status=" << static_cast<int>(planner_status.planner_status);
    }
  } else {
    if (failure_count_ > 0) {
      LOG(INFO) << "[FailureMonitor] planner recovered after "
                << failure_count_ << " failures"
                << ", duration=" << (current_time - first_failure_time_) << "s";
    }
    failure_count_ = 0;
    first_failure_time_ = -1.0;
  }

  status.failure_count = failure_count_;

  if (first_failure_time_ > 0.0) {
    status.failure_duration = current_time - first_failure_time_;
  }

  status.continuous_planner_failed =
      failure_count_ >= config_.continuous_failure_count_threshold ||
      status.failure_duration >= config_.failure_duration_threshold;

  // 窄通道识别为不可通行时，请求 Recovery（文档 §17：停车等待 / 请求重规划）。
  const bool narrow_blocked =
      scene.primary_scene == SceneType::SCENE_NARROW_PASSAGE &&
      scene.narrow_passage_info.is_narrow_passage &&
      !scene.narrow_passage_info.passable;
  if (narrow_blocked && status.failure_code == FailureCode::FAIL_NONE) {
    status.failure_code = FailureCode::FAIL_NARROW_PASSAGE_BLOCKED;
  }

  status.recovery_required =
      !route_context.path_match_valid ||
      status.continuous_planner_failed ||
      status.no_valid_trajectory ||
      narrow_blocked;

  if (status.recovery_required) {
    LOG(WARNING) << "[FailureMonitor] recovery_required=" << status.recovery_required
                 << ", planner_failed=" << status.local_planner_failed
                 << ", continuous_failed=" << status.continuous_planner_failed
                 << ", no_valid_trajectory=" << status.no_valid_trajectory
                 << ", narrow_blocked=" << narrow_blocked
                 << ", path_valid=" << route_context.path_match_valid
                 << ", failure_count=" << status.failure_count
                 << ", failure_duration=" << status.failure_duration
                 << ", failure_code=" << static_cast<int>(status.failure_code);
  }

  return status;
}

bool FailureMonitor::IsPlannerFailed(
    const LocalPlannerStatus& planner_status) const {
  return planner_status.planner_status == PlannerStatus::PLANNER_FAILED ||
         planner_status.planner_status == PlannerStatus::PLANNER_BLOCKED ||
         planner_status.planner_status ==
             PlannerStatus::PLANNER_NO_VALID_TRAJECTORY ||
         planner_status.planner_status ==
             PlannerStatus::PLANNER_REPLAN_REQUIRED;
}

}  // namespace local_decision
