#include "local_decision/behavior_selector.hpp"

#include <algorithm>

#include <glog/logging.h>

namespace local_decision {

RuleBasedBehaviorSelector::RuleBasedBehaviorSelector(
    const BehaviorSelectorConfig& config)
    : config_(config) {}

BehaviorDecision RuleBasedBehaviorSelector::SelectBehavior(
    const SceneRecognition& scene,
    const VehicleState&,
    const RoadWidthContext&,
    const EnvironmentContext& environment_context,
    const LocalPlannerStatus& planner_status) {
  BehaviorDecision raw_decision;

  switch (scene.primary_scene) {
    case SceneType::SCENE_NARROW_PASSAGE:
      raw_decision = BuildNarrowPassageDecision(scene);
      break;

    case SceneType::SCENE_FOLLOWING:
      raw_decision = BuildFollowingDecision(scene);
      break;

    case SceneType::SCENE_OBSTACLE_AVOIDANCE:
      raw_decision = BuildAvoidanceDecision(scene);
      break;

    case SceneType::SCENE_LANE_CHANGE:
      raw_decision = BuildLaneChangeDecision(scene);
      break;

    case SceneType::SCENE_FIXED_INTERSECTION:
      raw_decision = BuildIntersectionDecision(scene);
      break;

    case SceneType::SCENE_BLOCKED:
      raw_decision = BuildStopDecision();
      break;

    case SceneType::SCENE_NORMAL_CRUISE:
    default:
      raw_decision = BuildCruiseDecision();
      break;
  }

  ApplyEnvironmentAdjustment(scene, environment_context, &raw_decision);

  LOG(INFO) << "[BehaviorSelect] primary_scene=" << static_cast<int>(scene.primary_scene)
            << ", raw_behavior=" << static_cast<int>(raw_decision.behavior_type)
            << ", mode=" << static_cast<int>(raw_decision.planner_mode)
            << ", speed=" << raw_decision.target_speed
            << ", need_stop=" << raw_decision.need_stop
            << ", priority=" << raw_decision.priority
            << ", allow_lane_change=" << raw_decision.allow_lane_change
            << ", env_risk=" << scene.environment_risk_info.has_environment_risk;

  const BehaviorDecision debounced = ApplyDebounce(raw_decision, planner_status);
  if (debounced.behavior_type != raw_decision.behavior_type) {
    LOG(INFO) << "[BehaviorSelect] debounce HOLD: raw="
              << static_cast<int>(raw_decision.behavior_type)
              << " -> held=" << static_cast<int>(debounced.behavior_type)
              << ", candidate_count=" << state_.candidate_count;
  } else if (state_.candidate_count > 0) {
    LOG(INFO) << "[BehaviorSelect] debounce tracking: candidate="
              << static_cast<int>(state_.candidate_decision.behavior_type)
              << ", count=" << state_.candidate_count
              << "/" << config_.behavior_hold_frames;
  }

  return debounced;
}

BehaviorDecision RuleBasedBehaviorSelector::BuildCruiseDecision() const {
  BehaviorDecision decision;
  decision.behavior_type = BehaviorType::BEHAVIOR_KEEP_LANE;
  decision.planner_mode = PlannerMode::PLANNER_MODE_CRUISE;
  decision.target_speed = config_.cruise_speed;
  decision.allow_lane_change = true;
  decision.allow_obstacle_avoidance = true;
  decision.need_stop = false;
  decision.priority = 10;
  return decision;
}

BehaviorDecision RuleBasedBehaviorSelector::BuildNarrowPassageDecision(
    const SceneRecognition& scene) const {
  const NarrowPassageInfo& narrow = scene.narrow_passage_info;

  BehaviorDecision decision;
  decision.behavior_type = BehaviorType::BEHAVIOR_NARROW_PASSAGE_PASS;
  decision.planner_mode = PlannerMode::PLANNER_MODE_NARROW_PASSAGE;

  // 依据窄通道识别结果选择速度（文档 §17）：
  //   - 不可通行/需停车 -> 停车等待
  //   - 安全裕度较小   -> 极低速爬行
  //   - 其余窄通道     -> 低速通行
  if (!narrow.passable || narrow.need_stop) {
    decision.behavior_type = BehaviorType::BEHAVIOR_STOP_WAIT;
    decision.planner_mode = PlannerMode::PLANNER_MODE_STOP;
    decision.target_speed = 0.0;
    decision.need_stop = true;
  } else if (narrow.is_narrow_passage &&
             narrow.safety_margin < config_.narrow_passage_low_margin) {
    decision.target_speed = config_.narrow_passage_crawl_speed;
    decision.need_stop = false;
  } else {
    decision.target_speed = config_.narrow_passage_speed;
    decision.need_stop = narrow.need_yield;
  }

  // The detector's speed is continuously derived from channel width and the
  // curvature of the validated centerline.  Keep the behavior configuration
  // as an upper bound instead of overwriting the detector result.
  if (!decision.need_stop && narrow.recommended_speed > 0.0) {
    decision.target_speed =
        std::min(decision.target_speed, narrow.recommended_speed);
  }

  decision.allow_lane_change = false;
  decision.allow_obstacle_avoidance = false;
  decision.priority = 80;
  return decision;
}

BehaviorDecision RuleBasedBehaviorSelector::BuildFollowingDecision(
    const SceneRecognition& scene) const {
  BehaviorDecision decision;
  decision.behavior_type = BehaviorType::BEHAVIOR_FOLLOW;
  decision.planner_mode = PlannerMode::PLANNER_MODE_FOLLOW;
  decision.target_speed =
      std::max(config_.following_min_speed,
               scene.following_info.lead_velocity);
  decision.allow_lane_change = true;
  decision.allow_obstacle_avoidance = true;
  decision.need_stop = false;
  decision.priority = 40;
  return decision;
}

BehaviorDecision RuleBasedBehaviorSelector::BuildAvoidanceDecision(
    const SceneRecognition& scene) const {
  BehaviorDecision decision;
  decision.behavior_type = BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE;
  decision.planner_mode = PlannerMode::PLANNER_MODE_AVOIDANCE;
  decision.target_speed = config_.avoidance_speed;
  decision.allow_lane_change = false;
  decision.allow_obstacle_avoidance = true;
  decision.need_stop =
      scene.obstacle_info.recommended_pass_side == PassSide::PASS_WAIT;
  decision.priority = 60;
  return decision;
}

BehaviorDecision RuleBasedBehaviorSelector::BuildLaneChangeDecision(
    const SceneRecognition& scene) const {
  BehaviorDecision decision;
  decision.behavior_type =
      scene.lane_change_info.target_side == PassSide::PASS_RIGHT
          ? BehaviorType::BEHAVIOR_LANE_CHANGE_RIGHT
          : BehaviorType::BEHAVIOR_LANE_CHANGE_LEFT;
  decision.planner_mode = PlannerMode::PLANNER_MODE_LANE_CHANGE;
  decision.target_speed = config_.avoidance_speed;
  decision.allow_lane_change = true;
  decision.allow_obstacle_avoidance = true;
  decision.need_stop = !scene.lane_change_info.target_lane_safe;
  decision.priority = 65;
  return decision;
}

BehaviorDecision RuleBasedBehaviorSelector::BuildIntersectionDecision(
    const SceneRecognition& scene) const {
  BehaviorDecision decision;
  decision.behavior_type = BehaviorType::BEHAVIOR_INTERSECTION_PASS;
  decision.planner_mode = PlannerMode::PLANNER_MODE_INTERSECTION;
  decision.target_speed = config_.intersection_speed;
  decision.need_stop = scene.intersection_info.need_stop;
  decision.stop_distance = scene.intersection_info.distance_to_stop_line;
  decision.allow_lane_change = false;
  decision.allow_obstacle_avoidance = false;
  decision.priority = 90;
  return decision;
}

BehaviorDecision RuleBasedBehaviorSelector::BuildStopDecision() const {
  BehaviorDecision decision;
  decision.behavior_type = BehaviorType::BEHAVIOR_STOP_WAIT;
  decision.planner_mode = PlannerMode::PLANNER_MODE_STOP;
  decision.target_speed = 0.0;
  decision.need_stop = true;
  decision.allow_lane_change = false;
  decision.allow_obstacle_avoidance = false;
  decision.priority = 100;
  return decision;
}

void RuleBasedBehaviorSelector::ApplyEnvironmentAdjustment(
    const SceneRecognition& scene,
    const EnvironmentContext& environment_context,
    BehaviorDecision* decision) const {
  if (decision == nullptr ||
      !environment_context.environment_valid ||
      !scene.environment_risk_info.has_environment_risk) {
    return;
  }

  const double original_speed = decision->target_speed;
  const auto original_type = decision->behavior_type;

  decision->target_speed *= scene.environment_risk_info.speed_limit_ratio;

  if (scene.environment_risk_info.severe_weather) {
    decision->allow_lane_change = false;
    decision->allow_obstacle_avoidance = false;
    decision->priority = std::max(decision->priority, 95);
  } else if (scene.environment_risk_info.low_visibility ||
             scene.environment_risk_info.slippery_road) {
    decision->allow_lane_change = false;
    decision->priority = std::max(decision->priority, 70);
  }

  if (scene.environment_risk_info.severe_weather &&
      (decision->behavior_type == BehaviorType::BEHAVIOR_KEEP_LANE ||
       decision->behavior_type == BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE ||
       decision->behavior_type == BehaviorType::BEHAVIOR_LANE_CHANGE_LEFT ||
       decision->behavior_type == BehaviorType::BEHAVIOR_LANE_CHANGE_RIGHT)) {
    decision->behavior_type = BehaviorType::BEHAVIOR_STOP_WAIT;
    decision->planner_mode = PlannerMode::PLANNER_MODE_STOP;
    decision->target_speed = 0.0;
    decision->need_stop = true;
    decision->allow_lane_change = false;
    decision->allow_obstacle_avoidance = false;
  }

  LOG(INFO) << "[EnvAdjust] speed: " << original_speed << " -> " << decision->target_speed
            << ", ratio=" << scene.environment_risk_info.speed_limit_ratio
            << ", type_changed=" << (original_type != decision->behavior_type)
            << ", severe=" << scene.environment_risk_info.severe_weather
            << ", low_vis=" << scene.environment_risk_info.low_visibility
            << ", slippery=" << scene.environment_risk_info.slippery_road;
}

BehaviorDecision RuleBasedBehaviorSelector::ApplyDebounce(
    const BehaviorDecision& raw_decision,
    const LocalPlannerStatus& planner_status) {
  if (!config_.enable_behavior_debounce ||
      config_.behavior_hold_frames <= 1 ||
      ShouldBypassDebounce(raw_decision, planner_status)) {
    state_.stable_decision = raw_decision;
    state_.candidate_decision = BehaviorDecision();
    state_.candidate_count = 0;
    state_.has_stable_decision = true;
    return raw_decision;
  }

  if (!state_.has_stable_decision) {
    state_.stable_decision = raw_decision;
    state_.has_stable_decision = true;
    return raw_decision;
  }

  if (raw_decision.behavior_type ==
      state_.stable_decision.behavior_type) {
    state_.candidate_decision = BehaviorDecision();
    state_.candidate_count = 0;
    state_.stable_decision = raw_decision;
    return raw_decision;
  }

  if (raw_decision.behavior_type !=
      state_.candidate_decision.behavior_type) {
    state_.candidate_decision = raw_decision;
    state_.candidate_count = 1;
    LOG(INFO) << "[Debounce] new candidate="
              << static_cast<int>(raw_decision.behavior_type)
              << " vs stable=" << static_cast<int>(state_.stable_decision.behavior_type)
              << ", count=1/" << config_.behavior_hold_frames;
    return state_.stable_decision;
  }

  ++state_.candidate_count;
  if (state_.candidate_count >= config_.behavior_hold_frames) {
    LOG(INFO) << "[Debounce] candidate accepted: "
              << static_cast<int>(raw_decision.behavior_type)
              << ", held for " << state_.candidate_count << " frames";
    state_.stable_decision = raw_decision;
    state_.candidate_decision = BehaviorDecision();
    state_.candidate_count = 0;
    return raw_decision;
  }

  LOG(INFO) << "[Debounce] candidate waiting: "
            << static_cast<int>(state_.candidate_decision.behavior_type)
            << ", count=" << state_.candidate_count
            << "/" << config_.behavior_hold_frames;
  return state_.stable_decision;
}

bool RuleBasedBehaviorSelector::ShouldBypassDebounce(
    const BehaviorDecision& raw_decision,
    const LocalPlannerStatus& planner_status) const {
  if (raw_decision.need_stop ||
      raw_decision.priority >= config_.debounce_bypass_priority) {
    return true;
  }

  return planner_status.planner_status == PlannerStatus::PLANNER_FAILED ||
         planner_status.planner_status == PlannerStatus::PLANNER_BLOCKED ||
         planner_status.planner_status ==
             PlannerStatus::PLANNER_NO_VALID_TRAJECTORY ||
         planner_status.planner_status ==
             PlannerStatus::PLANNER_REPLAN_REQUIRED;
}

}  // namespace local_decision
