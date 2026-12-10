#pragma once

#include "local_decision/lane_change_scene_recognizer.hpp"
#include "local_decision/local_decision_types.hpp"

namespace local_decision {

struct SceneRecognizerConfig {
  double narrow_width_margin = 0.4;
  double following_distance_threshold = 8.0;
  double following_desired_distance = 5.0;
  double obstacle_block_distance = 10.0;
  double intersection_trigger_distance = 15.0;
  LaneChangeSceneRecognizerConfig lane_change;
};

class ISceneRecognizer {
 public:
  virtual ~ISceneRecognizer() = default;

  virtual SceneRecognition Recognize(
      const VehicleState& vehicle_state,
      const LocalRouteContext& route_context,
      const RoadWidthContext& road_width_context,
      const MapElementContext& map_element_context,
      const EnvironmentContext& environment_context,
      const ObstacleAnalysis& obstacle_analysis,
      const NarrowPassageInfo& narrow_passage_info,
      const std::vector<ObstacleInfo>& obstacles) = 0;
};

class RuleBasedSceneRecognizer final : public ISceneRecognizer {
 public:
  explicit RuleBasedSceneRecognizer(const SceneRecognizerConfig& config);

  SceneRecognition Recognize(
      const VehicleState& vehicle_state,
      const LocalRouteContext& route_context,
      const RoadWidthContext& road_width_context,
      const MapElementContext& map_element_context,
      const EnvironmentContext& environment_context,
      const ObstacleAnalysis& obstacle_analysis,
      const NarrowPassageInfo& narrow_passage_info,
      const std::vector<ObstacleInfo>& obstacles) override;

  bool IsIntersection(
      const LocalRouteContext& route_context,
      const MapElementContext& map_element_context,
      IntersectionSceneInfo* info) const;

  bool IsFollowing(
      const LocalRouteContext& route_context,
      const ObstacleAnalysis& obstacle_analysis,
      const std::vector<ObstacleInfo>& obstacles,
      FollowingSceneInfo* info) const;

  bool IsObstacleAvoidance(
      const LocalRouteContext& route_context,
      const RoadWidthContext& road_width_context,
      const ObstacleAnalysis& obstacle_analysis,
      const std::vector<ObstacleInfo>& obstacles,
      ObstacleSceneInfo* info) const;

  EnvironmentRiskInfo BuildEnvironmentRiskInfo(
      const EnvironmentContext& environment_context) const;

 private:
  SceneRecognizerConfig config_;
  RuleBasedLaneChangeSceneRecognizer lane_change_recognizer_;
};

}  // namespace local_decision
