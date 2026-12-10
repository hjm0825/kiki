#include "local_decision/scene_recognizer.hpp"

#include <algorithm>
#include <cmath>
#include <limits>

#include <glog/logging.h>

namespace local_decision {

RuleBasedSceneRecognizer::RuleBasedSceneRecognizer(
    const SceneRecognizerConfig& config)
    : config_(config),
      lane_change_recognizer_(config.lane_change) {}

namespace {

int ScenePriority(SceneType scene_type) {
  switch (scene_type) {
    case SceneType::SCENE_BLOCKED:
      return 100;
    case SceneType::SCENE_FIXED_INTERSECTION:
      return 90;
    case SceneType::SCENE_NARROW_PASSAGE:
      return 80;
    case SceneType::SCENE_OBSTACLE_AVOIDANCE:
      return 70;
    case SceneType::SCENE_LANE_CHANGE:
      return 60;
    case SceneType::SCENE_FOLLOWING:
      return 50;
    case SceneType::SCENE_NORMAL_CRUISE:
      return 10;
    case SceneType::SCENE_UNKNOWN:
    default:
      return 0;
  }
}

double ConfidenceFromPriority(SceneType scene_type) {
  switch (scene_type) {
    case SceneType::SCENE_BLOCKED:
      return 1.0;
    case SceneType::SCENE_FIXED_INTERSECTION:
      return 0.9;
    case SceneType::SCENE_NARROW_PASSAGE:
      return 0.9;
    case SceneType::SCENE_OBSTACLE_AVOIDANCE:
      return 0.85;
    case SceneType::SCENE_FOLLOWING:
      return 0.8;
    case SceneType::SCENE_NORMAL_CRUISE:
      return 0.7;
    default:
      return 0.0;
  }
}

}  // namespace

SceneRecognition RuleBasedSceneRecognizer::Recognize(
    const VehicleState& /*vehicle_state*/,  // 窄通道识别已移至 detector，此处不再使用
    const LocalRouteContext& route_context,
    const RoadWidthContext& road_width_context,
    const MapElementContext& map_element_context,
    const EnvironmentContext& environment_context,
    const ObstacleAnalysis& obstacle_analysis,
    const NarrowPassageInfo& narrow_passage_info,
    const std::vector<ObstacleInfo>& obstacles) {
  SceneRecognition scene;
  scene.environment_risk_info =
      BuildEnvironmentRiskInfo(environment_context);

  if (!route_context.path_match_valid ||
      route_context.local_reference_points.empty()) {
    scene.primary_scene = SceneType::SCENE_BLOCKED;
    scene.confidence = 1.0;
    LOG(INFO) << "[SceneRecognize] path_match invalid or empty, -> SCENE_BLOCKED";
    return scene;
  }

  IntersectionSceneInfo intersection_info;
  FollowingSceneInfo following_info;
  ObstacleSceneInfo obstacle_info;
  LaneChangeSceneInfo lane_change_info;
  std::vector<SceneType> candidates;

  if (IsIntersection(route_context, map_element_context, &intersection_info)) {
    scene.intersection_info = intersection_info;
    candidates.push_back(SceneType::SCENE_FIXED_INTERSECTION);
    LOG(INFO) << "[SceneRecognize] candidate: INTERSECTION"
              << ", junction_id=" << intersection_info.junction_id
              << ", dist_to_junction=" << intersection_info.distance_to_junction
              << ", need_stop=" << intersection_info.need_stop
              << ", need_slow_down=" << intersection_info.need_slow_down;
  }

  // 窄通道识别已由独立的 INarrowPassageDetector 完成（基于障碍物地图的切片算法），
  // 这里直接采纳其结果，不再在场景识别内部重复计算。
  if (narrow_passage_info.is_narrow_passage) {
    scene.narrow_passage_info = narrow_passage_info;
    candidates.push_back(SceneType::SCENE_NARROW_PASSAGE);
    LOG(INFO) << "[SceneRecognize] candidate: NARROW_PASSAGE"
              << ", passable=" << narrow_passage_info.passable
              << ", available_width=" << narrow_passage_info.available_width
              << ", safety_margin=" << narrow_passage_info.safety_margin
              << ", reason=" << static_cast<int>(narrow_passage_info.narrow_reason)
              << ", width_class=" << static_cast<int>(narrow_passage_info.channel_width_class);
  }

  if (IsObstacleAvoidance(
          route_context,
          road_width_context,
          obstacle_analysis,
          obstacles,
          &obstacle_info)) {
    scene.obstacle_info = obstacle_info;
    candidates.push_back(SceneType::SCENE_OBSTACLE_AVOIDANCE);
    LOG(INFO) << "[SceneRecognize] candidate: OBSTACLE_AVOIDANCE"
              << ", blocking_id=" << obstacle_info.blocking_obstacle_id
              << ", ref_blocked=" << obstacle_info.reference_line_blocked
              << ", left_passable=" << obstacle_info.left_passable
              << ", right_passable=" << obstacle_info.right_passable
              << ", pass_side=" << static_cast<int>(obstacle_info.recommended_pass_side);
  }

  if (lane_change_recognizer_.Recognize(
          route_context,
          road_width_context,
          map_element_context,
          environment_context,
          obstacle_analysis,
          &lane_change_info)) {
    scene.lane_change_info = lane_change_info;
    candidates.push_back(SceneType::SCENE_LANE_CHANGE);
    LOG(INFO) << "[SceneRecognize] candidate: LANE_CHANGE"
              << ", target_side=" << static_cast<int>(lane_change_info.target_side)
              << ", target_safe=" << lane_change_info.target_lane_safe
              << ", is_scene=" << lane_change_info.is_lane_change_scene;
  }

  if (IsFollowing(
          route_context,
          obstacle_analysis,
          obstacles,
          &following_info)) {
    scene.following_info = following_info;
    candidates.push_back(SceneType::SCENE_FOLLOWING);
    LOG(INFO) << "[SceneRecognize] candidate: FOLLOWING"
              << ", lead_id=" << following_info.lead_object_id
              << ", lead_dist=" << following_info.lead_distance
              << ", lead_vel=" << following_info.lead_velocity
              << ", rel_vel=" << following_info.relative_velocity
              << ", desired_dist=" << following_info.desired_follow_distance;
  }

  if (candidates.empty()) {
    scene.primary_scene = SceneType::SCENE_NORMAL_CRUISE;
    scene.confidence = ConfidenceFromPriority(scene.primary_scene);
    LOG(INFO) << "[SceneRecognize] no candidates -> SCENE_NORMAL_CRUISE";
    return scene;
  }

  scene.primary_scene = *std::max_element(
      candidates.begin(),
      candidates.end(),
      [](SceneType lhs, SceneType rhs) {
        return ScenePriority(lhs) < ScenePriority(rhs);
      });

  for (const auto candidate : candidates) {
    if (candidate != scene.primary_scene) {
      scene.secondary_scenes.push_back(candidate);
    }
  }

  scene.confidence = ConfidenceFromPriority(scene.primary_scene);
  LOG(INFO) << "[SceneRecognize] primary=" << static_cast<int>(scene.primary_scene)
            << ", confidence=" << scene.confidence
            << ", candidates=" << candidates.size()
            << ", secondary=" << scene.secondary_scenes.size()
            << ", env_risk=" << scene.environment_risk_info.has_environment_risk;
  for (const auto& secondary : scene.secondary_scenes) {
    LOG(INFO) << "[SceneRecognize]   secondary_scene=" << static_cast<int>(secondary);
  }
  return scene;
}

EnvironmentRiskInfo RuleBasedSceneRecognizer::BuildEnvironmentRiskInfo(
    const EnvironmentContext& environment_context) const {
  EnvironmentRiskInfo info;
  if (!environment_context.environment_valid) {
    return info;
  }

  info.low_visibility = environment_context.low_visibility ||
                        environment_context.weather_type ==
                            WeatherType::WEATHER_FOG ||
                        (environment_context.visibility_distance > 0.0 &&
                         environment_context.visibility_distance < 50.0);
  info.slippery_road = environment_context.slippery_road ||
                       environment_context.weather_type ==
                           WeatherType::WEATHER_RAIN ||
                       environment_context.weather_type ==
                           WeatherType::WEATHER_SNOW ||
                       environment_context.weather_type ==
                           WeatherType::WEATHER_ICE ||
                       environment_context.road_friction < 0.5;
  info.severe_weather = environment_context.severe_weather ||
                        environment_context.weather_type ==
                            WeatherType::WEATHER_ICE ||
                        environment_context.rain_intensity > 0.7 ||
                        environment_context.snow_intensity > 0.5 ||
                        environment_context.wind_speed > 15.0;

  info.has_environment_risk =
      info.low_visibility || info.slippery_road || info.severe_weather;

  if (info.has_environment_risk) {
    LOG(INFO) << "[EnvRisk] low_visibility=" << info.low_visibility
              << ", slippery=" << info.slippery_road
              << ", severe=" << info.severe_weather
              << ", speed_ratio=" << info.speed_limit_ratio
              << ", safety_scale=" << info.safety_buffer_scale;
  }

  if (info.severe_weather) {
    info.speed_limit_ratio = 0.3;
    info.acceleration_limit_ratio = 0.4;
    info.deceleration_limit_ratio = 0.4;
    info.safety_buffer_scale = 2.0;
  } else if (info.slippery_road) {
    info.speed_limit_ratio = 0.5;
    info.acceleration_limit_ratio = 0.5;
    info.deceleration_limit_ratio = 0.5;
    info.safety_buffer_scale = 1.6;
  } else if (info.low_visibility) {
    info.speed_limit_ratio = 0.6;
    info.acceleration_limit_ratio = 0.8;
    info.deceleration_limit_ratio = 0.8;
    info.safety_buffer_scale = 1.4;
  }

  return info;
}

bool RuleBasedSceneRecognizer::IsIntersection(
    const LocalRouteContext& route_context,
    const MapElementContext& map_element_context,
    IntersectionSceneInfo* info) const {
  if (info == nullptr) {
    return false;
  }

  for (const auto& intersection : map_element_context.intersections) {
    const bool in_range =
        route_context.matched_s >= intersection.start_s_on_global_path -
                                       config_.intersection_trigger_distance &&
        route_context.matched_s <= intersection.end_s_on_global_path;

    if (in_range) {
      info->is_intersection_scene = true;
      info->junction_id = intersection.junction_id;
      info->distance_to_junction =
          std::max(0.0, intersection.start_s_on_global_path -
                            route_context.matched_s);
      info->need_slow_down = true;
      info->need_stop = intersection.has_stop_line;
      return true;
    }
  }

  return false;
}

bool RuleBasedSceneRecognizer::IsFollowing(
    const LocalRouteContext& route_context,
    const ObstacleAnalysis& obstacle_analysis,
    const std::vector<ObstacleInfo>& obstacles,
    FollowingSceneInfo* info) const {
  if (info == nullptr || route_context.local_reference_points.empty()) {
    return false;
  }

  double nearest_distance = std::numeric_limits<double>::max();
  const ObstacleRiskInfo* nearest_risk = nullptr;

  for (const auto& risk : obstacle_analysis.obstacle_risks) {
    if (!risk.in_front ||
        !risk.on_reference_path ||
        !risk.is_dynamic ||
        risk.longitudinal_distance > config_.following_distance_threshold) {
      continue;
    }

    // longitudinal_distance is measured along the reference line from the
    // matched vehicle position, so it is the real gap to the lead object.
    // Using it avoids the earlier bug of treating the rear-most local
    // reference point as the ego position.
    if (risk.longitudinal_distance < nearest_distance) {
      nearest_distance = risk.longitudinal_distance;
      nearest_risk = &risk;
    }
  }

  if (nearest_risk == nullptr) {
    return false;
  }

  info->is_following_scene = true;
  info->lead_object_id = nearest_risk->obstacle_id;
  info->lead_distance = std::max(0.0, nearest_risk->longitudinal_distance);
  info->relative_velocity = nearest_risk->relative_velocity;

  const auto obstacle_it = std::find_if(
      obstacles.begin(),
      obstacles.end(),
      [&](const ObstacleInfo& obstacle) {
        return obstacle.obstacle_id == nearest_risk->obstacle_id;
      });
  if (obstacle_it != obstacles.end()) {
    info->lead_velocity = obstacle_it->obstacle_velocity;
  }

  info->desired_follow_distance = config_.following_desired_distance;

  return true;
}

bool RuleBasedSceneRecognizer::IsObstacleAvoidance(
    const LocalRouteContext& route_context,
    const RoadWidthContext& road_width_context,
    const ObstacleAnalysis& obstacle_analysis,
    const std::vector<ObstacleInfo>& /*obstacles*/,
    ObstacleSceneInfo* info) const {
  if (info == nullptr || route_context.local_reference_points.empty()) {
    return false;
  }

  bool reference_blocked = obstacle_analysis.reference_line_blocked;
  std::string blocking_obstacle_id;
  if (reference_blocked) {
    blocking_obstacle_id = obstacle_analysis.highest_risk_obstacle_id;
  } else {
    // Fallback: only a static obstacle that is in front and on the reference
    // line (within obstacle_block_distance) counts as blocking. Obstacles to
    // the side or behind must not trigger an avoidance scene. This also uses
    // the projected longitudinal distance instead of a raw distance to the
    // rear-most local reference point.
    for (const auto& risk : obstacle_analysis.obstacle_risks) {
      if (risk.in_front &&
          risk.on_reference_path &&
          risk.is_static &&
          risk.longitudinal_distance >= 0.0 &&
          risk.longitudinal_distance < config_.obstacle_block_distance) {
        reference_blocked = true;
        blocking_obstacle_id = risk.obstacle_id;
        break;
      }
    }
  }

  if (!reference_blocked) {
    return false;
  }

  info->is_obstacle_avoidance_scene = true;
  info->blocking_obstacle_id = blocking_obstacle_id;
  info->reference_line_blocked = true;
  info->left_passable =
      road_width_context.left_available_width > 1.0 &&
      obstacle_analysis.left_side_clear;
  info->right_passable =
      road_width_context.right_available_width > 1.0 &&
      obstacle_analysis.right_side_clear;

  if (info->left_passable) {
    info->recommended_pass_side = PassSide::PASS_LEFT;
  } else if (info->right_passable) {
    info->recommended_pass_side = PassSide::PASS_RIGHT;
  } else {
    info->recommended_pass_side = PassSide::PASS_WAIT;
  }
  return true;
}

}  // namespace local_decision
