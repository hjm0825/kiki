#include "local_decision/local_decision_engine.hpp"
#include "local_decision/dynamic_decision_interface.hpp"

#include <algorithm>
#include <cmath>
#include <utility>
#include <sstream>

#include <glog/logging.h>

namespace local_decision {

namespace {

void ApplyGeometryMotionTarget(const VehicleState& vehicle,
                               const LocalRouteContext& route,
                               const RoadWidthContext& road,
                               const ObstacleMapContext& obstacle_map,
                               const NarrowPassageInfo& narrow,
                               BehaviorDecision* behavior) {
  if (behavior == nullptr || behavior->need_stop ||
      (narrow.is_narrow_passage && !narrow.passable)) {
    return;
  }

  constexpr double kAnalysisDistance = 6.0;
  constexpr double kBaseSpeed = 0.30;
  constexpr double kMinSpeed = 0.10;
  constexpr double kBaseLookahead = 6.0;
  constexpr double kMinLookahead = 2.0;
  constexpr double kCurvatureGain = 8.0;
  constexpr double kFullClearance = 0.50;
  constexpr double kObstacleBuffer = 0.20;

  double max_curvature = 0.0;
  const auto& points = route.local_reference_points;
  for (size_t i = 1; i < points.size(); ++i) {
    if (points[i].s < route.matched_s) continue;
    if (points[i].s > route.matched_s + kAnalysisDistance) break;
    const double ds = std::max(points[i].s - points[i - 1].s, 1.0e-3);
    double dyaw = points[i].yaw - points[i - 1].yaw;
    dyaw = std::atan2(std::sin(dyaw), std::cos(dyaw));
    max_curvature = std::max(max_curvature, std::abs(dyaw) / ds);
  }

  const double road_left = road.left_available_width > 0.0
                               ? road.left_available_width
                               : road.available_drivable_width * 0.5;
  const double road_right = road.right_available_width > 0.0
                                ? road.right_available_width
                                : road.available_drivable_width * 0.5;
  double available_width = road_left + road_right;
  bool nearby_obstacle = false;
  // Compute a width for each reference-line slice. Left and right limits must
  // come from the same longitudinal slice; combining global left/right minima
  // creates a fictitious bottleneck in an S bend.
  for (const auto& point : points) {
    if (point.s < route.matched_s - vehicle.vehicle_length * 0.5) continue;
    if (point.s > route.matched_s + kAnalysisDistance) break;
    double slice_left = road_left;
    double slice_right = road_right;
    bool slice_has_obstacle = false;
    for (const auto& region : obstacle_map.occupied_regions) {
      if (!region.occupied) continue;
      const double dx = region.center.x - point.x;
      const double dy = region.center.y - point.y;
      const double longitudinal = std::cos(point.yaw) * dx +
                                  std::sin(point.yaw) * dy;
      const double half_length = std::max(region.length * 0.5, 0.0);
      if (std::abs(longitudinal) > half_length + 0.35) continue;
      const double lateral = -std::sin(point.yaw) * dx +
                              std::cos(point.yaw) * dy;
      const double delta_yaw = region.center.yaw - point.yaw;
      const double lateral_extent =
          half_length * std::abs(std::sin(delta_yaw)) +
          std::max(region.width * 0.5, 0.0) *
              std::abs(std::cos(delta_yaw));
      if (lateral >= 0.0)
        slice_left = std::min(slice_left,
            std::max(0.0, lateral - lateral_extent - kObstacleBuffer));
      else
        slice_right = std::min(slice_right,
            std::max(0.0, -lateral - lateral_extent - kObstacleBuffer));
      slice_has_obstacle = true;
    }
    if (slice_has_obstacle) {
      nearby_obstacle = true;
      available_width = std::min(available_width,
                                 slice_left + slice_right);
    }
  }

  double required_width = vehicle.vehicle_width + 0.8;
  if (narrow.is_narrow_passage && narrow.available_width > 0.0) {
    available_width = std::min(available_width, narrow.available_width);
    if (narrow.vehicle_required_width > 0.0)
      required_width = narrow.vehicle_required_width;
  }
  const bool geometry_risk = narrow.is_narrow_passage || nearby_obstacle ||
                             max_curvature > 0.01 ||
                             available_width < required_width + 0.8;
  if (!geometry_risk) return;

  // Clearance changes as the passage narrows/widens. A low-clearance section
  // reduces both speed and preview every decision cycle, even if semantic
  // narrow-passage recognition has not latched yet.
  const double clearance = std::max(0.0, available_width - required_width);
  // Monotonic width factor: when available width approaches the required
  // vehicle width, motion targets continuously approach their safe minima.
  const double width_scale =
      std::max(0.0, std::min(1.0, clearance / kFullClearance));
  const double curvature_scale = 1.0 / (1.0 + kCurvatureGain * max_curvature);
  const double motion_scale = width_scale * curvature_scale;

  double target_speed =
      kMinSpeed + (kBaseSpeed - kMinSpeed) * motion_scale;
  double target_lookahead =
      kMinLookahead +
      (kBaseLookahead - kMinLookahead) * motion_scale;
  // A curved path with nearby obstacles needs a shorter target and a lower
  // speed even when semantic narrow-channel recognition is false (S03).
  if (nearby_obstacle && max_curvature > 0.01) {
    target_speed = std::min(target_speed, 0.15);
    target_lookahead = std::min(target_lookahead, 3.0);
  }
  behavior->target_speed = behavior->target_speed > 1.0e-6
                               ? std::min(behavior->target_speed, target_speed)
                               : target_speed;
  behavior->target_lookahead_distance = target_lookahead;
}

}  // namespace

LocalDecisionEngine::LocalDecisionEngine(
    const LocalDecisionEngineConfig& config,
    std::unique_ptr<IRouteMatcher> route_matcher,
    std::unique_ptr<IObstacleAnalyzer> obstacle_analyzer,
    std::unique_ptr<INarrowPassageDetector> narrow_passage_detector,
    std::unique_ptr<ISceneRecognizer> scene_recognizer,
    std::unique_ptr<IBehaviorSelector> behavior_selector,
    std::unique_ptr<IObstacleDecider> obstacle_decider,
    std::unique_ptr<ISceneFusionPolicy> scene_fusion_policy,
    std::unique_ptr<IConstraintBuilder> constraint_builder,
    std::unique_ptr<FailureMonitor> failure_monitor)
    : config_(config),
      route_matcher_(std::move(route_matcher)),
      obstacle_analyzer_(std::move(obstacle_analyzer)),
      narrow_passage_detector_(std::move(narrow_passage_detector)),
      scene_recognizer_(std::move(scene_recognizer)),
      behavior_selector_(std::move(behavior_selector)),
      obstacle_decider_(std::move(obstacle_decider)),
      scene_fusion_policy_(std::move(scene_fusion_policy)),
      constraint_builder_(std::move(constraint_builder)),
      failure_monitor_(std::move(failure_monitor)) {}

bool LocalDecisionEngine::Process(
    const DecisionInput& input,
    double current_time,
    DecisionOutput* output) {
  if (output == nullptr) {
    return false;
  }

  DecisionContext context;
  if (!ProcessToContext(input, current_time, &context)) {
    return false;
  }

  *output = BuildOutput(context);
  return true;
}

void LocalDecisionEngine::SetDynamicEvaluator(DynamicEvaluator evaluator) {
  dynamic_evaluator_ = std::move(evaluator);
}

std::string DescribeDynamicCycle(const DynamicDecisionCycleResult& result) {
  std::ostringstream text;
  text << result.status << " dynamic_called=" << result.called
       << " seq=" << result.sequence << " raw_valid=" << result.output.valid
       << " raw_action=" << dynamic_decision::actionName(result.output.action)
       << " raw_reason=" << result.output.reason;
  return text.str();
}

DynamicDecisionCycleResult LocalDecisionEngine::EvaluateDynamicForCycle() {
  DynamicDecisionCycleResult result;
  if (!dynamic_evaluator_) return result;
  result.called = true;
  result.sequence = ++dynamic_sequence_;
  std::string error;
  const bool ok = dynamic_evaluator_(result.sequence, &result.output, &error);
  if (!ok) result.output.valid = false;
  result.status = ok && result.output.valid ? "dynamic_evaluated"
      : "dynamic_failed:" + (error.empty() ? result.output.reason : error);
  return result;
}

dynamic_decision::DynamicDecisionOutput
LocalDecisionEngine::StabilizeDynamicOutput(
    const dynamic_decision::DynamicDecisionOutput& output) {
  if (!config_.authoritative_obstacle_behavior || !output.valid) {
    return output;
  }

  if (output.action == dynamic_decision::Action::STOP) {
    stable_dynamic_output_ = output;
    has_stable_dynamic_output_ = true;
    dynamic_stop_clear_count_ = 0;
    return output;
  }

  const int release_cycles =
      std::max(1, config_.dynamic_stop_release_confirm_cycles);
  if (has_stable_dynamic_output_ &&
      stable_dynamic_output_.valid &&
      stable_dynamic_output_.action == dynamic_decision::Action::STOP &&
      release_cycles > 1) {
    ++dynamic_stop_clear_count_;
    if (dynamic_stop_clear_count_ < release_cycles) {
      auto held = stable_dynamic_output_;
      // The held decision is associated with the current trajectory request,
      // otherwise the planner would reject it as an old revision.
      held.source_trajectory_stamp_ns = output.source_trajectory_stamp_ns;
      held.reason = "stop_release_hold:" + output.reason;
      LOG(INFO) << "[动态绕障] [权威稳定] 保持上一STOP"
                << " clear_count=" << dynamic_stop_clear_count_
                << '/' << release_cycles
                << " target=" << held.target_id
                << " current_action="
                << dynamic_decision::actionName(output.action)
                << " current_reason=" << output.reason;
      return held;
    }
  }

  stable_dynamic_output_ = output;
  has_stable_dynamic_output_ = true;
  dynamic_stop_clear_count_ = 0;
  return output;
}

BehaviorDecision LocalDecisionEngine::BuildAuthoritativeDynamicBehavior(
    const DecisionInput& input,
    const BehaviorDecision& motion_seed,
    const dynamic_decision::DynamicDecisionOutput& output,
    std::uint64_t decision_sequence) const {
  // Do not clone the legacy behavior here. It may contain an obstacle-derived
  // STOP, lane-change result, target speed or permission bit. In authoritative
  // mode that complete obstacle behavior is shadow-only. Start from a neutral
  // motion contract and retain only fields that are not obstacle semantics.
  BehaviorDecision behavior;
  behavior.target_speed = config_.authoritative_default_motion_speed;
  behavior.target_acceleration = motion_seed.target_acceleration;
  behavior.target_lookahead_distance =
      motion_seed.target_lookahead_distance;
  behavior.allow_reverse = motion_seed.allow_reverse;
  behavior.allow_lane_change = true;
  behavior.allow_obstacle_avoidance = true;
  behavior.target_reference_line_id =
      motion_seed.target_reference_line_id;

  DynamicDecisionInterface mapper{DynamicDecisionInterfaceConfig{}};
  std::string error;
  if (!mapper.ApplyOutput(output, decision_sequence, &behavior, &error,
                          nullptr)) {
    DynamicDecisionCycleResult cycle;
    cycle.called = true;
    cycle.sequence = decision_sequence;
    cycle.output = output;
    cycle.status = error.empty() ? "authoritative_mapping_failed" : error;
    return BuildAuthoritativeFallbackStop(cycle);
  }

  if (output.action == dynamic_decision::Action::STOP) {
    behavior.target_speed = 0.0;
    behavior.target_acceleration = 0.0;
  }

  if (!behavior.need_stop &&
      (!std::isfinite(behavior.target_speed) || behavior.target_speed <= 0.0)) {
    behavior.target_speed = config_.authoritative_default_motion_speed;
  }

  // FOLLOW needs an executable non-negative speed. Prefer the selected
  // target's measured speed while retaining the existing motion seed as an
  // upper bound. A stopped lead therefore produces a valid zero-speed FOLLOW.
  if (output.action == dynamic_decision::Action::FOLLOW) {
    const auto target = std::find_if(
        input.obstacles.begin(), input.obstacles.end(),
        [&output](const ObstacleInfo& obstacle) {
          return obstacle.obstacle_id == output.target_id;
        });
    if (target != input.obstacles.end() &&
        std::isfinite(target->obstacle_velocity) &&
        target->obstacle_velocity >= 0.0) {
      behavior.target_speed = std::min(
          std::max(0.0, behavior.target_speed),
          target->obstacle_velocity);
    }
  }

  behavior.decision_reason = "authoritative_dynamic:" + output.reason;
  return behavior;
}

BehaviorDecision LocalDecisionEngine::BuildAuthoritativeFallbackStop(
    const DynamicDecisionCycleResult& cycle) const {
  BehaviorDecision behavior;
  behavior.behavior_type = BehaviorType::BEHAVIOR_STOP_WAIT;
  behavior.planner_mode = PlannerMode::PLANNER_MODE_STOP;
  behavior.target_speed = 0.0;
  behavior.need_stop = true;
  behavior.allow_lane_change = false;
  behavior.allow_obstacle_avoidance = false;
  // This is a valid local safety decision even though the dynamic evaluation
  // failed. Marking it executable makes the unchanged planner enter HOLD_STOP
  // instead of treating the frame as an unknown action.
  behavior.decision_valid = true;
  behavior.decision_sequence = cycle.sequence;
  behavior.source_trajectory_stamp_ns =
      cycle.output.source_trajectory_stamp_ns;
  behavior.target_obstacle_id = cycle.output.target_id;
  behavior.decision_reason = "safety:authoritative_dynamic_unavailable:" +
      (cycle.status.empty() ? cycle.output.reason : cycle.status);
  behavior.priority = 100;
  return behavior;
}

bool LocalDecisionEngine::ProcessToContext(
    const DecisionInput& input,
    double current_time,
    DecisionContext* context,
    const DynamicDecisionCycleResult* prepared) {
  if (context == nullptr) return false;
  *context = DecisionContext{};
  // A prepared result is accepted only in forced mode. Legacy callers cannot
  // bypass the detector/map gates by supplying a result.
  DynamicDecisionCycleResult cycle;
  if (config_.force_all_scenes) {
    cycle = prepared ? *prepared : EvaluateDynamicForCycle();
    context->dynamic_decision_called = cycle.called;
    context->dynamic_decision_sequence = cycle.sequence;
    context->dynamic_output = cycle.output;
    context->dynamic_decision_status = cycle.status;
  }

  std::string error;
  if (!ValidateInput(input, &error)) {
    LOG(WARNING) << "[ProcessToContext] ValidateInput failed: " << error;
    return false;
  }

  context->input = input;
  context->current_time = current_time;
  context->global_path_summary = BuildGlobalPathSummary(input.global_path);

  LOG(INFO) << "[ProcessToContext] === Input Summary ==="
            << ", vehicle=(" << input.vehicle_state.x << "," << input.vehicle_state.y
            << "), yaw=" << input.vehicle_state.yaw
            << ", speed=" << input.vehicle_state.velocity
            << ", path_valid=" << input.global_path.path_valid
            << ", path_points=" << input.global_path.global_path_points.size()
            << ", obstacles=" << input.obstacles.size()
            << ", road_width_valid=" << input.road_width_context.road_width_valid
            << ", env_valid=" << input.environment_context.environment_valid
            << ", obstacle_map_valid=" << input.obstacle_map_context.obstacle_map_valid
            << ", planner_status=" << static_cast<int>(input.planner_status.planner_status);

  context->route_context = route_matcher_->Match(
      input.vehicle_state,
      input.global_path,
      config_.look_forward_distance,
      config_.look_backward_distance);
  LOG(INFO) << "[ProcessToContext] route_match: valid="
            << context->route_context.path_match_valid
            << ", matched_s=" << context->route_context.matched_s
            << ", ref_points=" << context->route_context.local_reference_points.size()
            << ", lookahead_s_range=["
            << (context->route_context.local_reference_points.empty() ? 0.0 : context->route_context.local_reference_points.front().s)
            << ","
            << (context->route_context.local_reference_points.empty() ? 0.0 : context->route_context.local_reference_points.back().s)
            << "]";

  context->obstacle_analysis = obstacle_analyzer_->Analyze(
      input,
      context->route_context);
  LOG(INFO) << "[ProcessToContext] obstacle_analysis: risks="
            << context->obstacle_analysis.obstacle_risks.size()
            << ", ref_blocked=" << context->obstacle_analysis.reference_line_blocked
            << ", has_blocking=" << context->obstacle_analysis.has_blocking_obstacle
            << ", has_dynamic=" << context->obstacle_analysis.has_dynamic_risk
            << ", left_clear=" << context->obstacle_analysis.left_side_clear
            << ", right_clear=" << context->obstacle_analysis.right_side_clear
            << ", nearest_static=" << context->obstacle_analysis.nearest_static_distance
            << ", nearest_dynamic=" << context->obstacle_analysis.nearest_dynamic_distance;

  // 窄通道识别在场景识别之前完成，结果保存在 context 中供场景识别及下游共享。
  if (!config_.force_all_scenes) {
    context->narrow_passage_info = narrow_passage_detector_->Detect(
        input.vehicle_state, context->route_context, input.road_width_context,
        input.map_element_context, input.obstacle_map_context, input.obstacles);
  }
  LOG(INFO) << "[ProcessToContext] narrow_passage: is_narrow="
            << context->narrow_passage_info.is_narrow_passage
            << ", passable=" << context->narrow_passage_info.passable
            << ", available_width=" << context->narrow_passage_info.available_width
            << ", reason=" << static_cast<int>(context->narrow_passage_info.narrow_reason);

  if (!config_.force_all_scenes) {
    if (!dynamic_evaluator_) {
      cycle.status = "dynamic_disabled";
    } else if (context->narrow_passage_info.is_narrow_passage) {
      cycle.status = "dynamic_skipped_detected_narrow";
    } else if (!input.map_scene_valid) {
      cycle.status = "dynamic_skipped_map_scene_unavailable";
    } else if (input.map_scene_narrow) {
      cycle.status = "dynamic_skipped_map_narrow";
    } else {
      cycle = EvaluateDynamicForCycle();
    }
    context->dynamic_decision_called = cycle.called;
    context->dynamic_decision_sequence = cycle.sequence;
    context->dynamic_output = cycle.output;
    context->dynamic_decision_status = cycle.status;
  }

  context->scene_recognition = scene_recognizer_->Recognize(
      input.vehicle_state,
      context->route_context,
      input.road_width_context,
      input.map_element_context,
      input.environment_context,
      context->obstacle_analysis,
      context->narrow_passage_info,
      input.obstacles);
  LOG(INFO) << "[ProcessToContext] scene: primary="
            << static_cast<int>(context->scene_recognition.primary_scene)
            << ", confidence=" << context->scene_recognition.confidence
            << ", secondary_count=" << context->scene_recognition.secondary_scenes.size();

  context->raw_behavior_decision = behavior_selector_->SelectBehavior(
      context->scene_recognition,
      input.vehicle_state,
      input.road_width_context,
      input.environment_context,
      input.planner_status);

  context->obstacle_decision_list = obstacle_decider_->Decide(
      input,
      context->route_context,
      context->scene_recognition,
      context->obstacle_analysis,
      context->raw_behavior_decision);
  LOG(INFO) << "[ProcessToContext] obstacle_decisions: count="
            << context->obstacle_decision_list.decisions.size();
  for (const auto& d : context->obstacle_decision_list.decisions) {
    LOG(INFO) << "[ProcessToContext]   obs_id=" << d.obstacle_id
              << ", pass_side=" << static_cast<int>(d.pass_side)
              << ", yield=" << d.need_yield
              << ", ignore=" << d.ignore
              << ", safe_dist=" << d.safe_distance;
  }

  context->behavior_decision = scene_fusion_policy_->Fuse(
      context->scene_recognition,
      context->obstacle_analysis,
      context->obstacle_decision_list,
      context->raw_behavior_decision,
      input.environment_context,
      input.planner_status);
  LOG(INFO) << "[ProcessToContext] fused_behavior: type="
            << static_cast<int>(context->behavior_decision.behavior_type)
            << ", mode=" << static_cast<int>(context->behavior_decision.planner_mode)
            << ", speed=" << context->behavior_decision.target_speed
            << ", need_stop=" << context->behavior_decision.need_stop
            << ", priority=" << context->behavior_decision.priority
            << ", raw_type=" << static_cast<int>(context->raw_behavior_decision.behavior_type)
            << ", changed=" << (context->raw_behavior_decision.behavior_type != context->behavior_decision.behavior_type);

  ApplyGeometryMotionTarget(
      input.vehicle_state,
      context->route_context,
      input.road_width_context,
      input.obstacle_map_context,
      context->narrow_passage_info,
      &context->behavior_decision);

  // In authoritative mode the legacy obstacle pipeline above is shadow-only:
  // it remains available for diagnostics, scene labels and rollback, but it
  // cannot preserve a second obstacle STOP over the dynamic result.
  if (context->dynamic_decision_called && context->dynamic_output.valid) {
    const auto legacy_shadow = context->behavior_decision;
    const auto stabilized = StabilizeDynamicOutput(context->dynamic_output);
    context->dynamic_output = stabilized;

    const bool severe_environment =
        input.environment_context.severe_weather ||
        context->scene_recognition.environment_risk_info.severe_weather;
    if (config_.authoritative_obstacle_behavior && !severe_environment) {
      context->behavior_decision = BuildAuthoritativeDynamicBehavior(
          input, context->raw_behavior_decision, stabilized,
          context->dynamic_decision_sequence);
      // Geometry-derived motion limits are constraints, not a second
      // obstacle behavior decision. Reapply them after replacing a shadow STOP.
      ApplyGeometryMotionTarget(
          input.vehicle_state, context->route_context,
          input.road_width_context, input.obstacle_map_context,
          context->narrow_passage_info, &context->behavior_decision);
      LOG(INFO) << "[动态绕障] [权威输出] legacy_shadow_action="
                << static_cast<int>(legacy_shadow.behavior_type)
                << " legacy_shadow_stop=" << legacy_shadow.need_stop
                << " final_action="
                << static_cast<int>(context->behavior_decision.behavior_type)
                << " final_stop=" << context->behavior_decision.need_stop
                << " reason=" << context->behavior_decision.decision_reason;
    } else if (config_.authoritative_obstacle_behavior) {
      context->behavior_decision = legacy_shadow;
      context->behavior_decision.behavior_type =
          BehaviorType::BEHAVIOR_STOP_WAIT;
      context->behavior_decision.planner_mode =
          PlannerMode::PLANNER_MODE_STOP;
      context->behavior_decision.target_speed = 0.0;
      context->behavior_decision.need_stop = true;
      context->behavior_decision.allow_lane_change = false;
      context->behavior_decision.allow_obstacle_avoidance = false;
      context->behavior_decision.decision_valid = true;
      context->behavior_decision.decision_sequence =
          context->dynamic_decision_sequence;
      context->behavior_decision.source_trajectory_stamp_ns =
          stabilized.source_trajectory_stamp_ns;
      context->behavior_decision.target_obstacle_id = stabilized.target_id;
      context->behavior_decision.decision_reason =
          "safety:severe_environment;dynamic=" + stabilized.reason;
      context->behavior_decision.priority = 100;
    } else {
      const auto baseline = context->behavior_decision;
      DynamicDecisionInterface mapper{DynamicDecisionInterfaceConfig{}};
      std::string error;
      mapper.ApplyOutput(stabilized, context->dynamic_decision_sequence,
                         &context->behavior_decision, &error, &baseline);
    }
  } else if (config_.authoritative_obstacle_behavior &&
             context->dynamic_decision_called) {
    context->behavior_decision = BuildAuthoritativeFallbackStop(cycle);
    // Treat the fail-safe STOP as the current stable state. When valid input
    // returns, motion is released only after the same clear-frame confirmation
    // used for an algorithmic STOP; a single recovered frame cannot cause a
    // stop/go pulse.
    stable_dynamic_output_ = cycle.output;
    stable_dynamic_output_.valid = true;
    stable_dynamic_output_.action = dynamic_decision::Action::STOP;
    stable_dynamic_output_.reason =
        "authoritative_dynamic_unavailable:" +
        (cycle.status.empty() ? cycle.output.reason : cycle.status);
    has_stable_dynamic_output_ = true;
    dynamic_stop_clear_count_ = 0;
    LOG(WARNING) << "[动态绕障] [权威降级] 动态结果无效，输出可执行安全STOP"
                 << " status=" << cycle.status
                 << " reason=" << cycle.output.reason;
  } else {
    context->behavior_decision.decision_valid = false;
    context->behavior_decision.decision_sequence = context->dynamic_decision_sequence;
    context->behavior_decision.decision_reason = context->dynamic_decision_status;
  }

  context->planner_constraint = constraint_builder_->BuildConstraint(
      context->scene_recognition,
      context->behavior_decision,
      input.road_width_context,
      input.map_element_context,
      input.environment_context);

  context->scene_status = failure_monitor_->Update(
      context->global_path_summary,
      context->route_context,
      context->scene_recognition,
      context->behavior_decision,
      input.planner_status,
      current_time);

  context->decision_confidence = context->scene_recognition.confidence;
  context->decision_reason = BuildDecisionReason(*context) + "; " +
      DescribeDynamicCycle(cycle) + "; " + context->behavior_decision.decision_reason;
  LOG(INFO) << "[动态绕障] [最终融合] force_all_scenes=" << config_.force_all_scenes
            << ' ' << DescribeDynamicCycle(cycle)
            << " final_action=" << static_cast<int>(context->behavior_decision.behavior_type)
            << " final_stop=" << context->behavior_decision.need_stop
            << " final_reason=" << context->behavior_decision.decision_reason;

  LOG(INFO) << "[ProcessToContext] === Pipeline Complete ==="
            << ", confidence=" << context->decision_confidence
            << ", reason=\"" << context->decision_reason << "\"";

  return true;
}

DecisionOutput LocalDecisionEngine::BuildOutput(
    const DecisionContext& context) const {
  DecisionOutput output;
  output.decision_frame = BuildDecisionFrame(context);
  output.scene_status = context.scene_status;
  return output;
}

bool LocalDecisionEngine::ValidateInput(
    const DecisionInput& input,
    std::string* error) const {
  if (!route_matcher_ || !obstacle_analyzer_ ||
      (!config_.force_all_scenes && !narrow_passage_detector_) ||
      !scene_recognizer_ || !behavior_selector_ || !obstacle_decider_ ||
      !scene_fusion_policy_ || !constraint_builder_ || !failure_monitor_) {
    if (error) {
      *error = "local decision engine module is missing";
    }
    return false;
  }

  if (!input.global_path.path_valid ||
      input.global_path.global_path_points.empty()) {
    LOG(WARNING) << "[ValidateInput] Invalid global path, continue with recovery context";
    if (error) {
      *error = "invalid global path, continue with recovery context";
    }
    return true;
  }

  return true;
}

GlobalPathSummary LocalDecisionEngine::BuildGlobalPathSummary(
    const GlobalPath& global_path) const {
  GlobalPathSummary summary;
  summary.global_path_id = global_path.global_path_id;
  summary.task_id = global_path.task_id;
  summary.mission_id = global_path.mission_id;
  summary.goal_pose = global_path.goal_pose;
  summary.total_length = global_path.total_length;
  summary.remaining_length = global_path.remaining_length;
  summary.path_valid = global_path.path_valid;
  return summary;
}

LocalDecisionFrame LocalDecisionEngine::BuildDecisionFrame(
    const DecisionContext& context) const {
  LocalDecisionFrame frame;
  frame.header.timestamp = context.current_time;
  frame.header.frame_id = "map";
  frame.header.source = "local_decision";

  frame.vehicle_state = context.input.vehicle_state;
  frame.global_path_summary = context.global_path_summary;
  frame.local_route_context = context.route_context;
  frame.road_width_context = context.input.road_width_context;
  frame.map_element_context = context.input.map_element_context;
  frame.obstacle_map_context = context.input.obstacle_map_context;
  frame.environment_context = context.input.environment_context;
  frame.scene_recognition = context.scene_recognition;
  frame.obstacle_analysis = context.obstacle_analysis;
  frame.behavior_decision = context.behavior_decision;
  frame.planner_constraint = context.planner_constraint;
  frame.obstacle_decision_list = context.obstacle_decision_list;

  return frame;
}

LocalDecisionDebugOutput LocalDecisionEngine::BuildDebugOutput(
    const DecisionContext& context) const {
  LocalDecisionDebugOutput debug;
  debug.header.timestamp = context.current_time;
  debug.header.frame_id = "map";
  debug.header.source = "local_decision";

  debug.input_global_path = context.input.global_path;
  debug.input_obstacles = context.input.obstacles;
  debug.input_planner_status = context.input.planner_status;

  debug.vehicle_state = context.input.vehicle_state;
  debug.global_path_summary = context.global_path_summary;
  debug.local_route_context = context.route_context;
  debug.road_width_context = context.input.road_width_context;
  debug.map_element_context = context.input.map_element_context;
  debug.obstacle_map_context = context.input.obstacle_map_context;
  debug.environment_context = context.input.environment_context;

  debug.narrow_passage_info = context.narrow_passage_info;
  debug.scene_recognition = context.scene_recognition;
  debug.obstacle_analysis = context.obstacle_analysis;
  debug.raw_behavior_decision = context.raw_behavior_decision;
  debug.behavior_decision = context.behavior_decision;
  debug.planner_constraint = context.planner_constraint;
  debug.obstacle_decision_list = context.obstacle_decision_list;
  debug.scene_status = context.scene_status;

  debug.decision_reason = context.decision_reason;
  debug.decision_confidence = context.decision_confidence;
  debug.decision_latency_ms = context.decision_latency_ms;

  return debug;
}

LocalDecisionDebugOutput LocalDecisionEngine::BuildDebugOutput(
    const DecisionInput& input,
    const DecisionOutput& output,
    const std::string& reason,
    double latency_ms) const {
  LocalDecisionDebugOutput debug;
  debug.header = output.decision_frame.header;

  debug.input_global_path = input.global_path;
  debug.input_obstacles = input.obstacles;
  debug.input_planner_status = input.planner_status;

  debug.vehicle_state = input.vehicle_state;
  debug.global_path_summary = output.decision_frame.global_path_summary;
  debug.local_route_context = output.decision_frame.local_route_context;
  debug.road_width_context = input.road_width_context;
  debug.map_element_context = input.map_element_context;
  debug.obstacle_map_context = input.obstacle_map_context;
  debug.environment_context = input.environment_context;

  debug.narrow_passage_info =
      output.decision_frame.scene_recognition.narrow_passage_info;
  debug.scene_recognition = output.decision_frame.scene_recognition;
  debug.obstacle_analysis = output.decision_frame.obstacle_analysis;
  debug.raw_behavior_decision = output.decision_frame.behavior_decision;
  debug.behavior_decision = output.decision_frame.behavior_decision;
  debug.planner_constraint = output.decision_frame.planner_constraint;
  debug.obstacle_decision_list = output.decision_frame.obstacle_decision_list;
  debug.scene_status = output.scene_status;

  debug.decision_reason = reason;
  debug.decision_confidence =
      output.decision_frame.scene_recognition.confidence;
  debug.decision_latency_ms = latency_ms;

  return debug;
}

std::string LocalDecisionEngine::BuildDecisionReason(
    const DecisionContext& context) const {
  if (!context.route_context.path_match_valid) {
    return "path match invalid, request safe stop or recovery";
  }
  if (context.raw_behavior_decision.behavior_type !=
      context.behavior_decision.behavior_type) {
    return "fused primary scene, secondary scenes, and obstacle risks";
  }
  if (context.behavior_decision.need_stop) {
    return "selected stop-capable behavior for current scene";
  }
  if (context.scene_recognition.environment_risk_info.has_environment_risk) {
    return "selected behavior with environment risk adjustment";
  }
  if (!context.obstacle_decision_list.decisions.empty()) {
    return "selected behavior with obstacle-level decisions";
  }
  return "selected behavior from scene recognition result";
}

}  // namespace local_decision
