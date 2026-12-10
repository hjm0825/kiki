#pragma once

#include "local_decision/local_decision_types.hpp"

namespace local_decision {

struct ObstacleAnalyzerConfig {
  double analysis_distance = 30.0;
  double reference_block_lateral_threshold = 1.0;
  double side_occupancy_lateral_threshold = 0.8;
  double high_risk_distance = 5.0;
  double medium_risk_distance = 10.0;
  double high_risk_ttc = 3.0;
  double medium_risk_ttc = 6.0;
};

class IObstacleAnalyzer {
 public:
  virtual ~IObstacleAnalyzer() = default;

  virtual ObstacleAnalysis Analyze(
      const DecisionInput& input,
      const LocalRouteContext& route_context) = 0;
};

class RuleBasedObstacleAnalyzer final : public IObstacleAnalyzer {
 public:
  explicit RuleBasedObstacleAnalyzer(const ObstacleAnalyzerConfig& config);

  ObstacleAnalysis Analyze(
      const DecisionInput& input,
      const LocalRouteContext& route_context) override;

 private:
  ObstacleRiskInfo AnalyzeObstacle(
      const DecisionInput& input,
      const LocalRouteContext& route_context,
      const ObstacleInfo& obstacle) const;

  void ProjectPointToReference(
      const DecisionInput& input,
      const LocalRouteContext& route_context,
      double x,
      double y,
      double* s_on_reference,
      double* longitudinal_distance,
      double* lateral_offset) const;

  double ComputePredictionMinDistance(
      const VehicleState& vehicle_state,
      const ObstacleInfo& obstacle) const;

  ObstacleRiskLevel ClassifyRisk(
      const ObstacleRiskInfo& risk) const;

  double ScoreRisk(
      const ObstacleRiskInfo& risk) const;

 private:
  ObstacleAnalyzerConfig config_;
};

}  // namespace local_decision
