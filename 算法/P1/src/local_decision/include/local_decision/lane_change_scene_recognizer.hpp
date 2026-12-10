#pragma once

#include "local_decision/local_decision_types.hpp"

namespace local_decision {

struct LaneChangeSceneRecognizerConfig {
  double min_lateral_space = 1.2;
  double min_front_gap = 8.0;
  double min_rear_gap = 5.0;
  double lane_change_trigger_distance = 12.0;
};

class ILaneChangeSceneRecognizer {
 public:
  virtual ~ILaneChangeSceneRecognizer() = default;

  virtual bool Recognize(
      const LocalRouteContext& route_context,
      const RoadWidthContext& road_width_context,
      const MapElementContext& map_element_context,
      const EnvironmentContext& environment_context,
      const ObstacleAnalysis& obstacle_analysis,
      LaneChangeSceneInfo* info) const = 0;
};

class RuleBasedLaneChangeSceneRecognizer final
    : public ILaneChangeSceneRecognizer {
 public:
  explicit RuleBasedLaneChangeSceneRecognizer(
      const LaneChangeSceneRecognizerConfig& config);

  bool Recognize(
      const LocalRouteContext& route_context,
      const RoadWidthContext& road_width_context,
      const MapElementContext& map_element_context,
      const EnvironmentContext& environment_context,
      const ObstacleAnalysis& obstacle_analysis,
      LaneChangeSceneInfo* info) const override;

 private:
  bool LaneChangeAllowed(
      const MapElementContext& map_element_context,
      PassSide side) const;

  void EstimateTargetLaneGaps(
      const ObstacleAnalysis& obstacle_analysis,
      PassSide side,
      double* front_gap,
      double* rear_gap) const;

 private:
  LaneChangeSceneRecognizerConfig config_;
};

}  // namespace local_decision
