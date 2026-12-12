// 按 P1 的门控组合同时运行真实动态判断、窄道检测与行为融合。
#include <gtest/gtest.h>
#include "baseline.hpp"
#include "local_decision/local_decision_engine.hpp"
#include "local_decision/dynamic_decision_interface.hpp"
#include "local_decision/simulation/narrow_channel_simulation.hpp"

namespace local_decision {
namespace {
class P1Baseline : public testing::Test {
 protected:
  DecisionInput input;
  DynamicDecisionRawInput raw;
  DecisionContext context;
  std::unique_ptr<LocalDecisionEngine> engine;
  int tick = 0;

  void SetUp() override {
    ASSERT_TRUE(baseline::enabled);
    ASSERT_TRUE(baseline::authoritative_obstacle_behavior);
    ASSERT_FALSE(baseline::force_all_scenes);
    LocalDecisionEngineConfig config;
    config.authoritative_obstacle_behavior = baseline::authoritative_obstacle_behavior;
    config.force_all_scenes = baseline::force_all_scenes;
    config.dynamic_stop_release_confirm_cycles = baseline::release_cycles;
    config.authoritative_default_motion_speed = baseline::motion_speed;
    engine = std::make_unique<LocalDecisionEngine>(
        config, std::make_unique<NearestPointRouteMatcher>(),
        std::make_unique<RuleBasedObstacleAnalyzer>(ObstacleAnalyzerConfig{}),
        std::make_unique<SliceBasedNarrowPassageDetector>(NarrowPassageDetectorConfig{}),
        std::make_unique<RuleBasedSceneRecognizer>(SceneRecognizerConfig{}),
        std::make_unique<RuleBasedBehaviorSelector>(BehaviorSelectorConfig{}),
        std::make_unique<RuleBasedObstacleDecider>(ObstacleDeciderConfig{}),
        std::make_unique<RuleBasedSceneFusionPolicy>(SceneFusionPolicyConfig{}),
        std::make_unique<DefaultConstraintBuilder>(ConstraintBuilderConfig{}),
        std::make_unique<FailureMonitor>(FailureMonitorConfig{}));
    DynamicDecisionInterfaceConfig alg;
    alg.enabled = baseline::enabled;
    alg.algorithm.decision.horizon = baseline::horizon;
    alg.algorithm.decision.timeStep = baseline::step;
    alg.algorithm.prediction_dt = baseline::dt;
    alg.algorithm.static_overtake_min_gap = baseline::static_gap;
    engine->SetDynamicEvaluator([this, adapter = DynamicDecisionInterface(alg)](
        std::uint64_t seq, dynamic_decision::DynamicDecisionOutput *out, std::string *err) {
      BehaviorDecision candidate;
      return adapter.Run(raw, seq, &candidate, out, err);
    });

    input.map_scene_valid = true;
    input.vehicle_state.vehicle_width = 1.2;
    input.vehicle_state.vehicle_length = 2;
    input.vehicle_state.velocity = 1;
    input.vehicle_state.gear = GearType::DRIVE;
    input.global_path.global_path_id = "baseline";
    input.global_path.path_valid = true;
    input.obstacle_map_context.obstacle_map_valid = true;
    input.road_width_context.road_width_valid = true;
    input.road_width_context.available_drivable_width = 8;
    input.road_width_context.left_available_width = input.road_width_context.right_available_width = 4;
    raw.vehicle_state_fresh = raw.trajectory.fresh = raw.perception.fresh = true;
    raw.trajectory.run_direction = dynamic_decision::RunDirection::FORWARD;
    for (int i = 0; i <= 30; ++i) {
      PathPoint p;
      p.x = p.s = i;
      input.global_path.global_path_points.push_back(p);
      raw.trajectory.points.push_back({p.x, 0, 1});
    }
  }

  void target(const char *id, double x, double y, double vx, double vy) {
    DynamicDecisionObjectInput obj;
    obj.id = id;
    obj.x = x;
    obj.y = y;
    obj.width = 1;
    obj.length = 2;
    if (vx || vy)
      for (int i = 0; i <= 100; ++i)
        obj.predicted_trajectory.push_back({x + vx * i * baseline::dt, y + vy * i * baseline::dt});
    raw.perception.objects.push_back(obj);
  }

  void step() {
    ++tick;
    raw.trajectory.stamp_ns = raw.perception.stamp_ns = 1000000000ULL + tick * 100000000ULL;
    raw.vehicle_state = input.vehicle_state;
    ASSERT_TRUE(engine->ProcessToContext(input, tick * 0.1, &context));
    if (context.dynamic_decision_called)
      EXPECT_EQ(context.behavior_decision.source_trajectory_stamp_ns, raw.trajectory.stamp_ns);
  }
};

TEST_F(P1Baseline, CrossingWinsOverFollowAndOvertakeThenReleases) {
  target("pass", 8, 0, 0, 0);
  target("lead", 3, 0, 0.5, 0);
  target("cross", 4, -3, 0, 1);
  step();
  ASSERT_TRUE(context.behavior_decision.decision_valid);
  EXPECT_EQ(context.behavior_decision.target_obstacle_id, "cross");
  EXPECT_TRUE(context.behavior_decision.need_stop);
  raw.perception.objects.clear();
  for (int i = 1; i <= 3; ++i) {
    step();
    EXPECT_EQ(context.behavior_decision.need_stop, i < 3);
    EXPECT_EQ(context.behavior_decision.decision_sequence, i + 1);
  }
}

TEST_F(P1Baseline, FollowUsesBridgeSpeedWhenTargetIdMatches) {
  target("lead", 3, 0, 0.5, 0);
  ObstacleInfo lead;
  lead.obstacle_id = "lead";
  lead.obstacle_velocity = 0.25;
  lead.obstacle_pose.x = 3;
  lead.is_dynamic = true;
  input.obstacles.push_back(lead);
  step();
  ASSERT_EQ(context.behavior_decision.behavior_type, BehaviorType::BEHAVIOR_FOLLOW);
  EXPECT_DOUBLE_EQ(context.behavior_decision.target_speed, 0.25);
}

TEST_F(P1Baseline, MapGatingSkipsButStalePerceptionExecutesFallback) {
  input.map_scene_valid = false;
  step();
  EXPECT_FALSE(context.dynamic_decision_called);
  EXPECT_FALSE(context.behavior_decision.decision_valid);
  input.map_scene_valid = input.map_scene_narrow = true;
  step();
  EXPECT_FALSE(context.dynamic_decision_called);
  EXPECT_FALSE(context.behavior_decision.decision_valid);
  input.map_scene_narrow = false;
  raw.perception.fresh = false;
  step();
  EXPECT_TRUE(context.dynamic_decision_called);
  EXPECT_FALSE(context.dynamic_output.valid);
  EXPECT_TRUE(context.behavior_decision.decision_valid);
  EXPECT_TRUE(context.behavior_decision.need_stop);
  EXPECT_EQ(context.behavior_decision.decision_sequence, 1U);
}

TEST_F(P1Baseline, RealBlockedNarrowSceneSkipsDynamic) {
  const auto scenes = simulation::BuildNarrowChannelScenarios();
  const auto &blocked = scenes.back();
  ASSERT_EQ(blocked.scenario_id, "s11_blocked");
  input.vehicle_state = blocked.initial_vehicle;
  input.global_path = blocked.global_path;
  input.obstacles = blocked.obstacles;
  input.obstacle_map_context = blocked.obstacle_map;
  input.road_width_context = blocked.road_width;
  step();
  EXPECT_TRUE(context.narrow_passage_info.is_narrow_passage);
  EXPECT_FALSE(context.narrow_passage_info.passable);
  EXPECT_FALSE(context.dynamic_decision_called);
  EXPECT_TRUE(context.scene_status.recovery_required);
}

TEST_F(P1Baseline, TenSecondHorizonSeesLateCrossing) {
  target("late", 9, -9, 0, 1);
  step();
  EXPECT_TRUE(context.behavior_decision.need_stop);
  EXPECT_GT(context.dynamic_output.tau, 6);
  EXPECT_LE(context.dynamic_output.tau, 10);
  DynamicDecisionInterfaceConfig shorter;
  shorter.enabled = true;
  shorter.algorithm.decision.horizon = 6;
  shorter.algorithm.decision.timeStep = baseline::step;
  shorter.algorithm.prediction_dt = baseline::dt;
  BehaviorDecision behavior;
  dynamic_decision::DynamicDecisionOutput out;
  std::string error;
  ASSERT_TRUE(DynamicDecisionInterface(shorter).Run(raw, 1, &behavior, &out, &error)) << error;
  EXPECT_EQ(out.action, dynamic_decision::Action::KEEP);
}

TEST_F(P1Baseline, StaticThreeMeterGapIsOvertake) {
  target("static", 5, 0, 0, 0);
  step();
  ASSERT_TRUE(context.dynamic_output.valid);
  EXPECT_EQ(context.dynamic_output.action, dynamic_decision::Action::OVERTAKE);
  raw.perception.objects.front().x = 4.99;
  step();
  EXPECT_EQ(context.dynamic_output.action, dynamic_decision::Action::STOP);
}

TEST_F(P1Baseline, SkippedCyclePausesClearCounter) {
  target("static", 3, 0, 0, 0);
  step();
  ASSERT_TRUE(context.behavior_decision.need_stop);
  raw.perception.objects.clear();
  step();
  EXPECT_TRUE(context.behavior_decision.need_stop);
  input.map_scene_valid = false;
  step();
  EXPECT_FALSE(context.dynamic_decision_called);
  input.map_scene_valid = true;
  step();
  EXPECT_TRUE(context.behavior_decision.need_stop);
  step();
  EXPECT_FALSE(context.behavior_decision.need_stop);
  EXPECT_EQ(context.behavior_decision.decision_sequence, 4U);
}

TEST_F(P1Baseline, SevereWeatherOverridesDynamicKeep) {
  input.environment_context.severe_weather = true;
  step();
  EXPECT_EQ(context.dynamic_output.action, dynamic_decision::Action::KEEP);
  EXPECT_TRUE(context.behavior_decision.decision_valid);
  EXPECT_TRUE(context.behavior_decision.need_stop);
  EXPECT_DOUBLE_EQ(context.behavior_decision.target_speed, 0);
}

TEST_F(P1Baseline, PlannerFailureCountAndDynamicKeepCoexist) {
  input.planner_status.planner_status = PlannerStatus::PLANNER_FAILED;
  for (int frame = 1; frame <= 5; ++frame) {
    step();
    EXPECT_EQ(context.scene_status.failure_count, frame);
    EXPECT_EQ(context.scene_status.continuous_planner_failed, frame == 5);
  }
  EXPECT_TRUE(context.scene_status.recovery_required);
  EXPECT_TRUE(context.behavior_decision.decision_valid);
  EXPECT_FALSE(context.behavior_decision.need_stop);
  input.planner_status = LocalPlannerStatus{};
  step();
  EXPECT_EQ(context.scene_status.failure_count, 0);
}

TEST_F(P1Baseline, InvalidPathCanReportRecoveryWithDynamicKeep) {
  input.global_path.path_valid = false;
  step();
  EXPECT_EQ(context.scene_recognition.primary_scene, SceneType::SCENE_BLOCKED);
  EXPECT_TRUE(context.scene_status.recovery_required);
  EXPECT_TRUE(context.behavior_decision.decision_valid);
  EXPECT_FALSE(context.behavior_decision.need_stop);
}

TEST_F(P1Baseline, CurvatureReplacesZeroSpeedWhenPredictionsStillMove) {
  // 有意构造分歧：预测轨迹显示前车仍在移动，桥接速度为零。
  target("lead", 3, 0, 0.5, 0);
  ObstacleInfo lead;
  lead.obstacle_id = "lead";
  lead.obstacle_velocity = 0;
  lead.obstacle_pose.x = 3;
  lead.is_dynamic = true;
  input.obstacles.push_back(lead);
  step();
  ASSERT_EQ(context.behavior_decision.behavior_type, BehaviorType::BEHAVIOR_FOLLOW);
  EXPECT_DOUBLE_EQ(context.behavior_decision.target_speed, 0);
  input.global_path.global_path_points[2].yaw = 0.1;
  step();
  ASSERT_EQ(context.behavior_decision.behavior_type, BehaviorType::BEHAVIOR_FOLLOW);
  EXPECT_NEAR(context.behavior_decision.target_speed, 0.1 + 0.2 / 1.8, 1e-8);
}
}  // namespace
}  // namespace local_decision
