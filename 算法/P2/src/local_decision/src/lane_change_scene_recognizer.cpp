#include "local_decision/lane_change_scene_recognizer.hpp"

#include <algorithm>

namespace local_decision {

RuleBasedLaneChangeSceneRecognizer::RuleBasedLaneChangeSceneRecognizer(
    const LaneChangeSceneRecognizerConfig& config)
    : config_(config) {}

bool RuleBasedLaneChangeSceneRecognizer::Recognize(
    const LocalRouteContext&,
    const RoadWidthContext& road_width_context,
    const MapElementContext& map_element_context,
    const EnvironmentContext& environment_context,
    const ObstacleAnalysis& obstacle_analysis,
    LaneChangeSceneInfo* info) const {
  if (info == nullptr) {
    return false;
  }

  if (!obstacle_analysis.reference_line_blocked ||
      environment_context.severe_weather ||
      environment_context.low_visibility ||
      environment_context.slippery_road ||
      environment_context.weather_type == WeatherType::WEATHER_FOG ||
      environment_context.weather_type == WeatherType::WEATHER_RAIN ||
      environment_context.weather_type == WeatherType::WEATHER_SNOW ||
      environment_context.weather_type == WeatherType::WEATHER_ICE) {
    return false;
  }

  // Target-lane availability is governed by lateral space and legality only.
  // Occupancy on the target side is handled by the front/rear gap check below,
  // so it must not be an availability precondition here (otherwise the gap
  // estimation would always see an empty target side and be dead logic).
  const bool left_available =
      road_width_context.left_available_width >= config_.min_lateral_space &&
      LaneChangeAllowed(map_element_context, PassSide::PASS_LEFT);
  const bool right_available =
      road_width_context.right_available_width >= config_.min_lateral_space &&
      LaneChangeAllowed(map_element_context, PassSide::PASS_RIGHT);

  PassSide target_side = PassSide::PASS_NONE;
  if (left_available) {
    target_side = PassSide::PASS_LEFT;
  } else if (right_available) {
    target_side = PassSide::PASS_RIGHT;
  } else {
    return false;
  }

  double front_gap = 1000.0;
  double rear_gap = 1000.0;
  EstimateTargetLaneGaps(
      obstacle_analysis,
      target_side,
      &front_gap,
      &rear_gap);

  const bool target_safe =
      front_gap >= config_.min_front_gap &&
      rear_gap >= config_.min_rear_gap;

  info->is_lane_change_scene = true;
  info->target_lane_available = true;
  info->target_lane_safe = target_safe;
  info->target_side = target_side;
  info->target_lane_gap_front = front_gap;
  info->target_lane_gap_rear = rear_gap;

  return target_safe;
}

bool RuleBasedLaneChangeSceneRecognizer::LaneChangeAllowed(
    const MapElementContext& map_element_context,
    PassSide side) const {
  if (map_element_context.lane_boundaries.empty()) {
    return true;
  }

  for (const auto& lane : map_element_context.lane_boundaries) {
    if (side == PassSide::PASS_LEFT && lane.lane_change_left_allowed) {
      return true;
    }
    if (side == PassSide::PASS_RIGHT && lane.lane_change_right_allowed) {
      return true;
    }
  }

  return false;
}

void RuleBasedLaneChangeSceneRecognizer::EstimateTargetLaneGaps(
    const ObstacleAnalysis& obstacle_analysis,
    PassSide side,
    double* front_gap,
    double* rear_gap) const {
  if (front_gap == nullptr || rear_gap == nullptr) {
    return;
  }

  for (const auto& risk : obstacle_analysis.obstacle_risks) {
    const bool on_target_side =
        (side == PassSide::PASS_LEFT && risk.lateral_offset > 0.5) ||
        (side == PassSide::PASS_RIGHT && risk.lateral_offset < -0.5);
    if (!on_target_side) {
      continue;
    }

    if (risk.longitudinal_distance >= 0.0) {
      *front_gap = std::min(*front_gap, risk.longitudinal_distance);
    } else {
      *rear_gap = std::min(*rear_gap, -risk.longitudinal_distance);
    }
  }
}

}  // namespace local_decision
