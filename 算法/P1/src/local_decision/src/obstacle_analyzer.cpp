#include "local_decision/obstacle_analyzer.hpp"

#include <algorithm>
#include <cmath>
#include <limits>

#include <glog/logging.h>

namespace local_decision {

namespace {

int RiskRank(ObstacleRiskLevel level) {
  switch (level) {
    case ObstacleRiskLevel::RISK_CRITICAL:
      return 4;
    case ObstacleRiskLevel::RISK_HIGH:
      return 3;
    case ObstacleRiskLevel::RISK_MEDIUM:
      return 2;
    case ObstacleRiskLevel::RISK_LOW:
      return 1;
    case ObstacleRiskLevel::RISK_NONE:
    default:
      return 0;
  }
}

}  // namespace

RuleBasedObstacleAnalyzer::RuleBasedObstacleAnalyzer(
    const ObstacleAnalyzerConfig& config)
    : config_(config) {}

ObstacleAnalysis RuleBasedObstacleAnalyzer::Analyze(
    const DecisionInput& input,
    const LocalRouteContext& route_context) {
  ObstacleAnalysis analysis;

  // 障碍物地图（ObstacleMapContext）不在此处理：窄通道识别已由独立的
  // INarrowPassageDetector 完成。障碍物分析器只负责障碍物列表的风险评估。
  for (const auto& obstacle : input.obstacles) {
    auto risk = AnalyzeObstacle(input, route_context, obstacle);
    if (risk.distance_to_vehicle > config_.analysis_distance &&
        risk.predicted_min_distance > config_.analysis_distance) {
      continue;
    }

    LOG(INFO) << "[ObstacleAnalyze] id=" << risk.obstacle_id
              << ", dist=" << risk.distance_to_vehicle
              << ", lon_dist=" << risk.longitudinal_distance
              << ", lat_offset=" << risk.lateral_offset
              << ", in_front=" << risk.in_front
              << ", on_ref=" << risk.on_reference_path
              << ", blocks_ref=" << risk.blocks_reference
              << ", static=" << risk.is_static
              << ", dynamic=" << risk.is_dynamic
              << ", vel=" << obstacle.obstacle_velocity
              << ", rel_vel=" << risk.relative_velocity
              << ", ttc=" << risk.time_to_collision
              << ", pred_min_dist=" << risk.predicted_min_distance
              << ", risk_level=" << static_cast<int>(risk.risk_level)
              << ", risk_score=" << risk.risk_score;

    if (risk.is_static) {
      analysis.nearest_static_distance =
          std::min(analysis.nearest_static_distance, risk.distance_to_vehicle);
    }
    if (risk.is_dynamic) {
      analysis.nearest_dynamic_distance =
          std::min(analysis.nearest_dynamic_distance, risk.distance_to_vehicle);
    }

    analysis.has_blocking_obstacle =
        analysis.has_blocking_obstacle || risk.blocks_reference;
    analysis.reference_line_blocked =
        analysis.reference_line_blocked || risk.blocks_reference;
    analysis.has_dynamic_risk =
        analysis.has_dynamic_risk ||
        (risk.is_dynamic &&
         RiskRank(risk.risk_level) >= RiskRank(ObstacleRiskLevel::RISK_MEDIUM));

    if (risk.in_front && risk.lateral_offset > config_.side_occupancy_lateral_threshold) {
      analysis.left_side_clear = false;
    }
    if (risk.in_front && risk.lateral_offset < -config_.side_occupancy_lateral_threshold) {
      analysis.right_side_clear = false;
    }

    analysis.obstacle_risks.push_back(risk);
  }

  std::sort(
      analysis.obstacle_risks.begin(),
      analysis.obstacle_risks.end(),
      [](const ObstacleRiskInfo& lhs, const ObstacleRiskInfo& rhs) {
        if (RiskRank(lhs.risk_level) != RiskRank(rhs.risk_level)) {
          return RiskRank(lhs.risk_level) > RiskRank(rhs.risk_level);
        }
        return lhs.risk_score > rhs.risk_score;
      });

  if (!analysis.obstacle_risks.empty()) {
    analysis.highest_risk_obstacle_id =
        analysis.obstacle_risks.front().obstacle_id;
    analysis.highest_risk_level = analysis.obstacle_risks.front().risk_level;
  }

  LOG(INFO) << "[ObstacleAnalyze] total_obstacles=" << input.obstacles.size()
            << ", risks_found=" << analysis.obstacle_risks.size()
            << ", highest_risk=" << static_cast<int>(analysis.highest_risk_level)
            << ", ref_blocked=" << analysis.reference_line_blocked
            << ", nearest_static=" << analysis.nearest_static_distance
            << ", nearest_dynamic=" << analysis.nearest_dynamic_distance;

  return analysis;
}

ObstacleRiskInfo RuleBasedObstacleAnalyzer::AnalyzeObstacle(
    const DecisionInput& input,
    const LocalRouteContext& route_context,
    const ObstacleInfo& obstacle) const {
  ObstacleRiskInfo risk;
  risk.obstacle_id = obstacle.obstacle_id;
  risk.is_static = obstacle.is_static || obstacle.obstacle_velocity < 0.05;
  risk.is_dynamic = obstacle.is_dynamic || obstacle.obstacle_velocity >= 0.05;

  const double dx = obstacle.obstacle_pose.x - input.vehicle_state.x;
  const double dy = obstacle.obstacle_pose.y - input.vehicle_state.y;
  risk.distance_to_vehicle = std::hypot(dx, dy);
  risk.relative_velocity = input.vehicle_state.velocity - obstacle.obstacle_velocity;

  ProjectPointToReference(
      input,
      route_context,
      obstacle.obstacle_pose.x,
      obstacle.obstacle_pose.y,
      &risk.s_on_reference,
      &risk.longitudinal_distance,
      &risk.lateral_offset);

  risk.in_front = risk.longitudinal_distance >= -1.0;
  risk.on_reference_path =
      std::abs(risk.lateral_offset) <= config_.reference_block_lateral_threshold;
  risk.blocks_reference =
      risk.in_front &&
      risk.on_reference_path &&
      risk.longitudinal_distance <= config_.medium_risk_distance;

  if (risk.relative_velocity > 0.1 && risk.longitudinal_distance > 0.0) {
    risk.time_to_collision = risk.longitudinal_distance / risk.relative_velocity;
  }

  risk.predicted_min_distance =
      ComputePredictionMinDistance(input.vehicle_state, obstacle);
  risk.risk_level = ClassifyRisk(risk);
  risk.risk_score = ScoreRisk(risk);
  return risk;
}

void RuleBasedObstacleAnalyzer::ProjectPointToReference(
    const DecisionInput& input,
    const LocalRouteContext& route_context,
    double x,
    double y,
    double* s_on_reference,
    double* longitudinal_distance,
    double* lateral_offset) const {
  double nearest_distance = std::numeric_limits<double>::max();
  PathPoint nearest_point;
  bool has_nearest = false;

  for (const auto& point : route_context.local_reference_points) {
    const double path_dx = x - point.x;
    const double path_dy = y - point.y;
    const double distance = path_dx * path_dx + path_dy * path_dy;
    if (distance < nearest_distance) {
      nearest_distance = distance;
      nearest_point = point;
      has_nearest = true;
    }
  }

  if (has_nearest) {
    const double path_dx = x - nearest_point.x;
    const double path_dy = y - nearest_point.y;

    if (s_on_reference) {
      *s_on_reference = nearest_point.s;
    }
    if (longitudinal_distance) {
      *longitudinal_distance = nearest_point.s - route_context.matched_s;
    }
    if (lateral_offset) {
      *lateral_offset =
          -std::sin(nearest_point.yaw) * path_dx +
          std::cos(nearest_point.yaw) * path_dy;
    }
    return;
  }

  const double dx = x - input.vehicle_state.x;
  const double dy = y - input.vehicle_state.y;
  if (s_on_reference) {
    *s_on_reference = route_context.matched_s;
  }
  if (longitudinal_distance) {
    *longitudinal_distance =
        std::cos(input.vehicle_state.yaw) * dx +
        std::sin(input.vehicle_state.yaw) * dy;
  }
  if (lateral_offset) {
    *lateral_offset =
        -std::sin(input.vehicle_state.yaw) * dx +
        std::cos(input.vehicle_state.yaw) * dy;
  }
}

double RuleBasedObstacleAnalyzer::ComputePredictionMinDistance(
    const VehicleState& vehicle_state,
    const ObstacleInfo& obstacle) const {
  double min_distance = std::numeric_limits<double>::max();

  for (const auto& trajectory : obstacle.predicted_trajectories) {
    for (const auto& point : trajectory.points) {
      const double dx = point.x - vehicle_state.x;
      const double dy = point.y - vehicle_state.y;
      min_distance = std::min(min_distance, std::hypot(dx, dy));
    }
  }

  if (min_distance == std::numeric_limits<double>::max()) {
    return 1000.0;
  }
  return min_distance;
}

ObstacleRiskLevel RuleBasedObstacleAnalyzer::ClassifyRisk(
    const ObstacleRiskInfo& risk) const {
  if (risk.blocks_reference &&
      (risk.longitudinal_distance <= config_.high_risk_distance ||
       risk.time_to_collision <= config_.high_risk_ttc ||
       risk.predicted_min_distance <= config_.high_risk_distance)) {
    return ObstacleRiskLevel::RISK_CRITICAL;
  }

  if (risk.blocks_reference ||
      risk.time_to_collision <= config_.high_risk_ttc ||
      risk.predicted_min_distance <= config_.high_risk_distance) {
    return ObstacleRiskLevel::RISK_HIGH;
  }

  if ((risk.in_front &&
       risk.longitudinal_distance <= config_.medium_risk_distance) ||
      risk.time_to_collision <= config_.medium_risk_ttc ||
      risk.predicted_min_distance <= config_.medium_risk_distance) {
    return ObstacleRiskLevel::RISK_MEDIUM;
  }

  if (risk.distance_to_vehicle <= config_.analysis_distance) {
    return ObstacleRiskLevel::RISK_LOW;
  }

  return ObstacleRiskLevel::RISK_NONE;
}

double RuleBasedObstacleAnalyzer::ScoreRisk(
    const ObstacleRiskInfo& risk) const {
  double score = static_cast<double>(RiskRank(risk.risk_level)) * 100.0;
  score += std::max(0.0, config_.analysis_distance - risk.distance_to_vehicle);
  if (risk.time_to_collision < 1000.0) {
    score += std::max(0.0, config_.medium_risk_ttc - risk.time_to_collision) * 10.0;
  }
  if (risk.blocks_reference) {
    score += 50.0;
  }
  return score;
}

}  // namespace local_decision
