#pragma once

#include "local_decision/local_decision_types.hpp"

namespace local_decision {

struct ConstraintBuilderConfig {
  double default_max_speed = 1.0;
  double default_max_acc = 0.5;
  double default_max_dec = 0.8;
  double default_max_jerk = 0.5;
  double default_max_curvature = 0.5;

  double static_safety_buffer = 0.4;
  double dynamic_safety_buffer = 0.8;

  double low_visibility_speed_ratio = 0.6;
  double slippery_speed_ratio = 0.5;
  double severe_weather_speed_ratio = 0.3;
  double environment_safety_buffer_scale = 1.5;
};

class IConstraintBuilder {
 public:
  virtual ~IConstraintBuilder() = default;

  virtual PlannerConstraint BuildConstraint(
      const SceneRecognition& scene,
      const BehaviorDecision& behavior,
      const RoadWidthContext& road_width_context,
      const MapElementContext& map_element_context,
      const EnvironmentContext& environment_context) = 0;
};

class DefaultConstraintBuilder final : public IConstraintBuilder {
 public:
  explicit DefaultConstraintBuilder(const ConstraintBuilderConfig& config);

  PlannerConstraint BuildConstraint(
      const SceneRecognition& scene,
      const BehaviorDecision& behavior,
      const RoadWidthContext& road_width_context,
      const MapElementContext& map_element_context,
      const EnvironmentContext& environment_context) override;

 private:
  ConstraintBuilderConfig config_;
};

}  // namespace local_decision
