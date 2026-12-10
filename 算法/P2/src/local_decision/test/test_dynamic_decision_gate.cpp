#include <gtest/gtest.h>
#include "local_decision/local_decision_engine.hpp"
#include "local_decision/dynamic_decision_interface.hpp"

namespace local_decision {
namespace {
class ControlledDetector : public INarrowPassageDetector {
 public:
  bool narrow = false;
  int calls = 0;
  NarrowPassageInfo Detect(const VehicleState&, const LocalRouteContext&,
      const RoadWidthContext&, const MapElementContext&, const ObstacleMapContext&,
      const std::vector<ObstacleInfo>&) override {
    ++calls;
    NarrowPassageInfo info;
    info.is_narrow_passage = narrow;
    info.passable = !narrow;
    info.need_stop = narrow;
    return info;
  }
};
class DynamicGateTest : public ::testing::Test {
 protected:
  virtual bool ForceMode() const { return false; }
  void SetUp() override {
    auto detector = std::make_unique<ControlledDetector>();
    detector_ = detector.get();
    LocalDecisionEngineConfig config;
    config.force_all_scenes = ForceMode();
    engine = std::make_unique<LocalDecisionEngine>(config,
        std::make_unique<NearestPointRouteMatcher>(),
        std::make_unique<RuleBasedObstacleAnalyzer>(ObstacleAnalyzerConfig{}),
        std::move(detector),
        std::make_unique<RuleBasedSceneRecognizer>(SceneRecognizerConfig{}),
        std::make_unique<RuleBasedBehaviorSelector>(BehaviorSelectorConfig{}),
        std::make_unique<RuleBasedObstacleDecider>(ObstacleDeciderConfig{}),
        std::make_unique<RuleBasedSceneFusionPolicy>(SceneFusionPolicyConfig{}),
        std::make_unique<DefaultConstraintBuilder>(ConstraintBuilderConfig{}),
        std::make_unique<FailureMonitor>(FailureMonitorConfig{}));
    input.map_scene_valid = true;
    input.vehicle_state.vehicle_width = 1.2;
    input.global_path.path_valid = true;
    input.global_path.global_path_id = "gate_test";
    for (int i = 0; i < 50; ++i) {
      PathPoint point;
      point.x = point.s = i;
      input.global_path.global_path_points.push_back(point);
    }
    input.road_width_context.road_width_valid = true;
    input.road_width_context.available_drivable_width = 4;
    input.road_width_context.left_available_width = 2;
    input.road_width_context.right_available_width = 2;
    engine->SetDynamicEvaluator([this](std::uint64_t sequence,
        dynamic_decision::DynamicDecisionOutput* result, std::string* error) {
      if (ForceMode()) EXPECT_EQ(detector_->calls, 0);
      else EXPECT_GT(detector_->calls, calls); // Legacy mode runs Detect first.
      EXPECT_EQ(sequence, static_cast<std::uint64_t>(++calls));
      result->valid = valid;
      result->action = action;
      result->reason = valid ? "test_candidate" : "stale_input";
      *error = valid ? "" : "stale_input";
      return valid;
    });
  }
  void Step() { ASSERT_TRUE(engine->ProcessToContext(input, ++time, &context)); }
  ControlledDetector* detector_ = nullptr;
  std::unique_ptr<LocalDecisionEngine> engine;
  DecisionInput input;
  DecisionContext context; // deliberately reused across transitions
  int calls = 0;
  double time = 0;
  bool valid = true;
  dynamic_decision::Action action = dynamic_decision::Action::FOLLOW;
};
TEST_F(DynamicGateTest, BothNarrowSourcesGateAndTransitionsClearResults) {
  Step();
  EXPECT_EQ(calls, 1);
  EXPECT_EQ(context.behavior_decision.behavior_type, BehaviorType::BEHAVIOR_FOLLOW);
  for (const auto& flags : {std::pair<bool,bool>{true,false}, {false,true}, {true,true}}) {
    detector_->narrow = flags.first;
    input.map_scene_narrow = flags.second;
    Step();
    EXPECT_EQ(calls, 1);
    EXPECT_FALSE(context.dynamic_decision_called);
    EXPECT_FALSE(context.dynamic_output.valid);
    EXPECT_FALSE(context.behavior_decision.decision_valid);
    EXPECT_EQ(context.dynamic_decision_sequence, 0u);
  }
  detector_->narrow = input.map_scene_narrow = false;
  Step();
  EXPECT_EQ(calls, 2);
  EXPECT_TRUE(context.behavior_decision.decision_valid);
}
TEST_F(DynamicGateTest, UnknownMapAndDisabledDoNotEvaluate) {
  input.map_scene_valid = false;
  Step();
  EXPECT_EQ(calls, 0);
  EXPECT_EQ(context.dynamic_decision_status, "dynamic_skipped_map_scene_unavailable");
  input.map_scene_valid = true;
  engine->SetDynamicEvaluator({});
  Step();
  EXPECT_EQ(calls, 0);
  EXPECT_EQ(context.dynamic_decision_status, "dynamic_disabled");
}
TEST_F(DynamicGateTest, InvalidDynamicInputRetainsBaseline) {
  Step();
  valid = false;
  Step();
  EXPECT_EQ(calls, 2);
  EXPECT_FALSE(context.behavior_decision.decision_valid);
  EXPECT_EQ(context.behavior_decision.behavior_type, BehaviorType::BEHAVIOR_KEEP_LANE);
  EXPECT_EQ(context.behavior_decision.decision_reason, "dynamic_failed:stale_input");
}
TEST_F(DynamicGateTest, StopParticipatesWithoutWritingSpeedAndOutputMatchesDebug) {
  action = dynamic_decision::Action::KEEP;
  Step();
  const auto baseline = context.behavior_decision;
  action = dynamic_decision::Action::STOP;
  Step();
  EXPECT_TRUE(context.behavior_decision.need_stop);
  EXPECT_FALSE(context.behavior_decision.allow_lane_change);
  EXPECT_DOUBLE_EQ(context.behavior_decision.target_speed, baseline.target_speed);
  EXPECT_DOUBLE_EQ(context.behavior_decision.target_acceleration, baseline.target_acceleration);
  EXPECT_DOUBLE_EQ(context.behavior_decision.target_lookahead_distance, baseline.target_lookahead_distance);
  EXPECT_DOUBLE_EQ(context.behavior_decision.stop_distance, baseline.stop_distance);
  EXPECT_EQ(engine->BuildOutput(context).decision_frame.behavior_decision.behavior_type,
            engine->BuildDebugOutput(context).behavior_decision.behavior_type);
}
TEST_F(DynamicGateTest, ExistingSafetyStopWinsEveryAction) {
  input.environment_context.severe_weather = true;
  for (auto candidate : {dynamic_decision::Action::KEEP, dynamic_decision::Action::FOLLOW,
                        dynamic_decision::Action::OVERTAKE, dynamic_decision::Action::STOP}) {
    action = candidate;
    Step();
    EXPECT_TRUE(context.behavior_decision.need_stop);
    EXPECT_EQ(context.behavior_decision.planner_mode, PlannerMode::PLANNER_MODE_STOP);
    EXPECT_DOUBLE_EQ(context.behavior_decision.target_speed, 0);
    EXPECT_FALSE(context.behavior_decision.allow_obstacle_avoidance);
  }
}
TEST_F(DynamicGateTest, RealInterfaceEvaluatesAndRejectsStalePerception) {
  DynamicDecisionInterfaceConfig config;
  config.enabled = true;
  DynamicDecisionInterface interface{config};
  DynamicDecisionRawInput raw;
  raw.vehicle_state = input.vehicle_state;
  raw.vehicle_state.vehicle_length = 2.0;
  raw.vehicle_state_fresh = raw.trajectory.fresh = raw.perception.fresh = true;
  raw.trajectory.stamp_ns = raw.perception.stamp_ns = 1000000000;
  raw.trajectory.run_direction = dynamic_decision::RunDirection::FORWARD;
  for (int i = 0; i < 20; ++i) raw.trajectory.points.push_back({double(i), 0.0, 0.5});
  engine->SetDynamicEvaluator([&](std::uint64_t sequence,
      dynamic_decision::DynamicDecisionOutput* result, std::string* error) {
    BehaviorDecision candidate;
    return interface.Run(raw, sequence, &candidate, result, error);
  });
  Step();
  EXPECT_TRUE(context.dynamic_output.valid) << context.dynamic_decision_status;
  EXPECT_EQ(context.dynamic_output.action, dynamic_decision::Action::KEEP);
  EXPECT_EQ(context.behavior_decision.source_trajectory_stamp_ns, 1000000000u);
  raw.perception.fresh = false;
  Step();
  EXPECT_FALSE(context.dynamic_output.valid);
  EXPECT_EQ(context.dynamic_decision_status, "dynamic_failed:perception_stale");
  EXPECT_FALSE(context.behavior_decision.decision_valid);
}
class DynamicForcedTest : public DynamicGateTest {
 protected:
  bool ForceMode() const override { return true; }
};
TEST_F(DynamicForcedTest, DetectorAndAllMapGatesAreBypassed) {
  detector_->narrow = true;
  for (bool map_valid : {false, true}) {
    for (bool map_narrow : {false, true}) {
      input.map_scene_valid = map_valid;
      input.map_scene_narrow = map_narrow;
      context.narrow_passage_info.is_narrow_passage = true;
      Step();
      EXPECT_TRUE(context.dynamic_decision_called);
      EXPECT_TRUE(context.dynamic_output.valid);
      EXPECT_FALSE(context.narrow_passage_info.is_narrow_passage);
      EXPECT_EQ(context.dynamic_decision_status, "dynamic_evaluated");
    }
  }
  EXPECT_EQ(calls, 4);
  EXPECT_EQ(detector_->calls, 0);
}
TEST_F(DynamicForcedTest, PreparedResultRunsOnceAndNextFailureDoesNotReuseIt) {
  const auto prepared = engine->EvaluateDynamicForCycle();
  EXPECT_EQ(calls, 1);
  ASSERT_TRUE(engine->ProcessToContext(input, ++time, &context, &prepared));
  EXPECT_EQ(calls, 1);
  EXPECT_EQ(context.dynamic_decision_sequence, 1u);
  valid = false;
  Step();
  EXPECT_EQ(calls, 2);
  EXPECT_FALSE(context.dynamic_output.valid);
  EXPECT_EQ(context.dynamic_decision_sequence, 2u);
  EXPECT_EQ(context.behavior_decision.decision_reason, "dynamic_failed:stale_input");
}
TEST_F(DynamicForcedTest, DynamicRunsBeforeBaselinePathSafetyAndCannotReleaseStop) {
  action = dynamic_decision::Action::OVERTAKE;
  input.global_path.path_valid = false;
  input.global_path.global_path_points.clear();
  Step();
  EXPECT_EQ(calls, 1);
  EXPECT_TRUE(context.dynamic_output.valid);
  EXPECT_TRUE(context.behavior_decision.need_stop);
  EXPECT_EQ(context.behavior_decision.decision_reason, "local_stop_preserved:test_candidate");
}
TEST_F(DynamicForcedTest, RealMissingInputsEnterInterfaceAndAreRejectedBeforeCore) {
  DynamicDecisionInterfaceConfig config;
  config.enabled = true;
  DynamicDecisionInterface interface{config};
  DynamicDecisionRawInput raw;
  engine->SetDynamicEvaluator([&](std::uint64_t sequence,
      dynamic_decision::DynamicDecisionOutput* result, std::string* error) {
    ++calls;
    BehaviorDecision behavior;
    return interface.Run(raw, sequence, &behavior, result, error);
  });
  Step();
  EXPECT_EQ(context.dynamic_decision_status, "dynamic_failed:vehicle_state_stale");
  raw.vehicle_state_fresh = true;
  Step();
  EXPECT_EQ(context.dynamic_decision_status, "dynamic_failed:trajectory_stale");
  EXPECT_EQ(calls, 2);
  EXPECT_FALSE(context.dynamic_output.valid);
}
TEST_F(DynamicGateTest, LegacyModeDoesNotAcceptPreparedBypass) {
  DynamicDecisionCycleResult prepared;
  prepared.called = prepared.output.valid = true;
  prepared.sequence = 999;
  detector_->narrow = true;
  ASSERT_TRUE(engine->ProcessToContext(input, ++time, &context, &prepared));
  EXPECT_EQ(calls, 0);
  EXPECT_EQ(context.dynamic_decision_sequence, 0u);
  EXPECT_EQ(context.dynamic_decision_status, "dynamic_skipped_detected_narrow");
}
TEST(DynamicFusionTest, KeepAndOvertakeRespectExistingBehaviorAndPermission) {
  DynamicDecisionInterface mapper{DynamicDecisionInterfaceConfig{}};
  BehaviorDecision baseline;
  baseline.behavior_type = BehaviorType::BEHAVIOR_FOLLOW;
  baseline.planner_mode = PlannerMode::PLANNER_MODE_FOLLOW;
  baseline.target_speed = 0.7;
  dynamic_decision::DynamicDecisionOutput result;
  result.valid = true;
  for (auto action : {dynamic_decision::Action::KEEP, dynamic_decision::Action::OVERTAKE}) {
    auto behavior = baseline;
    result.action = action;
    std::string error;
    ASSERT_TRUE(mapper.ApplyOutput(result, 1, &behavior, &error, &baseline));
    EXPECT_EQ(behavior.behavior_type, baseline.behavior_type);
    EXPECT_FALSE(behavior.allow_obstacle_avoidance);
    EXPECT_DOUBLE_EQ(behavior.target_speed, baseline.target_speed);
  }
}
TEST(DynamicFusionTest, LaneChangeCannotReleaseExistingStop) {
  RuleBasedSceneFusionPolicy policy{SceneFusionPolicyConfig{}};
  SceneRecognition scene;
  scene.lane_change_info.is_lane_change_scene = true;
  scene.lane_change_info.target_lane_safe = true;
  BehaviorDecision raw;
  raw.need_stop = true;
  raw.allow_lane_change = true;
  auto behavior = policy.Fuse(scene, {}, {}, raw, {}, {});
  EXPECT_TRUE(behavior.need_stop);
  EXPECT_EQ(behavior.planner_mode, PlannerMode::PLANNER_MODE_STOP);
}
} // namespace
} // namespace local_decision
