#include "local_decision/constraint_builder.hpp"

#include <algorithm>

#include <glog/logging.h>

namespace local_decision {

DefaultConstraintBuilder::DefaultConstraintBuilder(
    const ConstraintBuilderConfig& config)
    : config_(config) {}

PlannerConstraint DefaultConstraintBuilder::BuildConstraint(
    const SceneRecognition& scene,
    const BehaviorDecision& behavior,
    const RoadWidthContext& road_width_context,
    const MapElementContext&,
    const EnvironmentContext& environment_context) {
  PlannerConstraint constraint;

  constraint.max_speed =
      std::min(config_.default_max_speed, behavior.target_speed);
  constraint.min_speed = 0.0;

  constraint.max_acceleration = config_.default_max_acc;
  constraint.max_deceleration = config_.default_max_dec;
  constraint.max_jerk = config_.default_max_jerk;
  constraint.max_curvature = config_.default_max_curvature;

  constraint.safety_buffer_static = config_.static_safety_buffer;
  constraint.safety_buffer_dynamic = config_.dynamic_safety_buffer;

  constraint.allow_reverse = behavior.allow_reverse;
  constraint.allow_cross_reference_line = false;
  constraint.strict_reference_tracking = false;

  if (road_width_context.road_width_valid) {
    constraint.lateral_bound_left =
        std::max(0.0, road_width_context.left_available_width);
    constraint.lateral_bound_right =
        std::max(0.0, road_width_context.right_available_width);
  } else {
    constraint.lateral_bound_left = 0.5;
    constraint.lateral_bound_right = 0.5;
  }

  if (scene.primary_scene == SceneType::SCENE_NARROW_PASSAGE) {
    constraint.max_speed = std::min(constraint.max_speed, 0.4);
    constraint.strict_reference_tracking = true;
    constraint.allow_cross_reference_line = false;

    // 窄通道场景下用识别到的左右可用空间作为横向边界（文档 §17）。
    const NarrowPassageInfo& narrow = scene.narrow_passage_info;
    if (narrow.is_narrow_passage) {
      constraint.lateral_bound_left =
          std::max(0.0, narrow.left_available_width);
      constraint.lateral_bound_right =
          std::max(0.0, narrow.right_available_width);
    }
    LOG(INFO) << "[ConstraintBuild] NARROW_PASSAGE: max_speed=" << constraint.max_speed
              << ", lat_left=" << constraint.lateral_bound_left
              << ", lat_right=" << constraint.lateral_bound_right
              << ", strict_ref=" << constraint.strict_reference_tracking;
  }

  if (scene.primary_scene == SceneType::SCENE_OBSTACLE_AVOIDANCE) {
    constraint.max_speed = std::min(constraint.max_speed, 0.6);
    constraint.allow_cross_reference_line = true;
    LOG(INFO) << "[ConstraintBuild] OBSTACLE_AVOIDANCE: max_speed=" << constraint.max_speed
              << ", cross_ref=" << constraint.allow_cross_reference_line;
  }

  if (scene.primary_scene == SceneType::SCENE_FIXED_INTERSECTION) {
    constraint.max_speed = std::min(constraint.max_speed, 0.5);
    constraint.allow_cross_reference_line = false;
    LOG(INFO) << "[ConstraintBuild] INTERSECTION: max_speed=" << constraint.max_speed;
  }

  if (scene.environment_risk_info.has_environment_risk) {
    double speed_ratio = scene.environment_risk_info.speed_limit_ratio;
    double safety_buffer_scale =
        scene.environment_risk_info.safety_buffer_scale;
    std::string env_reason;
    if (environment_context.severe_weather) {
      speed_ratio = std::min(speed_ratio, config_.severe_weather_speed_ratio);
      safety_buffer_scale =
          std::max(safety_buffer_scale, config_.environment_safety_buffer_scale);
      env_reason = "severe_weather";
    } else if (environment_context.slippery_road ||
               environment_context.weather_type == WeatherType::WEATHER_RAIN ||
               environment_context.weather_type == WeatherType::WEATHER_SNOW ||
               environment_context.weather_type == WeatherType::WEATHER_ICE) {
      speed_ratio = std::min(speed_ratio, config_.slippery_speed_ratio);
      safety_buffer_scale =
          std::max(safety_buffer_scale, config_.environment_safety_buffer_scale);
      env_reason = "slippery";
    } else if (environment_context.low_visibility ||
               environment_context.weather_type == WeatherType::WEATHER_FOG) {
      speed_ratio = std::min(speed_ratio, config_.low_visibility_speed_ratio);
      safety_buffer_scale =
          std::max(safety_buffer_scale, config_.environment_safety_buffer_scale);
      env_reason = "low_visibility";
    }

    constraint.max_speed = std::min(
        constraint.max_speed,
        config_.default_max_speed * speed_ratio);
    constraint.max_acceleration *=
        scene.environment_risk_info.acceleration_limit_ratio;
    constraint.max_deceleration *=
        scene.environment_risk_info.deceleration_limit_ratio;
    constraint.safety_buffer_static *= safety_buffer_scale;
    constraint.safety_buffer_dynamic *= safety_buffer_scale;

    if (scene.environment_risk_info.low_visibility ||
        scene.environment_risk_info.slippery_road ||
        scene.environment_risk_info.severe_weather) {
      constraint.allow_cross_reference_line = false;
    }

    LOG(INFO) << "[ConstraintBuild] ENV_RISK: reason=" << env_reason
              << ", speed_ratio=" << speed_ratio
              << ", safety_scale=" << safety_buffer_scale
              << ", max_speed=" << constraint.max_speed
              << ", max_acc=" << constraint.max_acceleration
              << ", max_dec=" << constraint.max_deceleration
              << ", static_buf=" << constraint.safety_buffer_static
              << ", dynamic_buf=" << constraint.safety_buffer_dynamic;
  }

  LOG(INFO) << "[ConstraintBuild] FINAL: scene=" << static_cast<int>(scene.primary_scene)
            << ", max_speed=" << constraint.max_speed
            << ", min_speed=" << constraint.min_speed
            << ", max_acc=" << constraint.max_acceleration
            << ", max_dec=" << constraint.max_deceleration
            << ", max_jerk=" << constraint.max_jerk
            << ", max_curv=" << constraint.max_curvature
            << ", lat_left=" << constraint.lateral_bound_left
            << ", lat_right=" << constraint.lateral_bound_right
            << ", reverse=" << constraint.allow_reverse
            << ", cross_ref=" << constraint.allow_cross_reference_line
            << ", strict_ref=" << constraint.strict_reference_tracking;

  return constraint;
}

}  // namespace local_decision
