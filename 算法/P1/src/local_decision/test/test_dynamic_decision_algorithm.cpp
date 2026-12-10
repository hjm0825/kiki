#include <gtest/gtest.h>
#include <iostream>
#include "local_decision/dynamic_decision_interface.hpp"

namespace local_decision {
namespace {
class DynamicAlgorithmTest : public ::testing::Test {
 protected:
  void SetUp() override {
    raw.vehicle_state.vehicle_length = 2.0;
    raw.vehicle_state.vehicle_width = 1.2;
    raw.vehicle_state.velocity = 1.0;
    raw.vehicle_state.gear = GearType::DRIVE;
    raw.vehicle_state_fresh = true;
    raw.trajectory.fresh = raw.perception.fresh = true;
    raw.trajectory.stamp_ns = raw.perception.stamp_ns = 1000000000;
    raw.trajectory.run_direction = dynamic_decision::RunDirection::FORWARD;
    for (int i = 0; i <= 30; ++i)
      raw.trajectory.points.push_back({double(i), 0.0, 1.0});
  }
  void AddTarget(double x, double y, double vx = 0.0, double vy = 0.0) {
    DynamicDecisionObjectInput object;
    object.id = "target_test";
    object.x = x; object.y = y;
    object.length = 2.0; object.width = 1.0;
    // Empty prediction is the input contract for a static target.
    if (vx != 0.0 || vy != 0.0)
      for (int i = 0; i <= 60; ++i)
        object.predicted_trajectory.push_back({x + vx * i * 0.1, y + vy * i * 0.1});
    raw.perception.objects.push_back(object);
  }
  void Expect(dynamic_decision::Action action, const std::string& reason) {
    DynamicDecisionInterfaceConfig config;
    config.enabled = true;
    config.algorithm.prediction_dt = 0.1;
    config.algorithm.static_overtake_min_gap = 3.0;
    DynamicDecisionInterface interface{config};
    BehaviorDecision behavior;
    dynamic_decision::DynamicDecisionOutput output;
    std::string error;
    const auto log = [](const std::string& line) { std::cout << line << '\n'; };
    ASSERT_TRUE(interface.Run(raw, 1, &behavior, &output, &error, nullptr, log)) << error;
    EXPECT_TRUE(output.valid);
    EXPECT_EQ(output.action, action) << output.reason;
    EXPECT_EQ(output.reason, reason);
    EXPECT_EQ(output.source_trajectory_stamp_ns, raw.trajectory.stamp_ns);
    if (action != dynamic_decision::Action::KEEP) {
      EXPECT_EQ(output.target_id, "target_test");
    }
  }
  DynamicDecisionRawInput raw;
};
TEST_F(DynamicAlgorithmTest, NoTargetKeeps) {
  Expect(dynamic_decision::Action::KEEP, "no_target");
}
TEST_F(DynamicAlgorithmTest, CloseStaticTargetStops) {
  AddTarget(3.0, 0.0); // gap = 3 - (2 + 2)/2 = 1 m < 3 m
  Expect(dynamic_decision::Action::STOP, "static_obstacle_stop");
}
TEST_F(DynamicAlgorithmTest, DistantStaticTargetRequestsOvertake) {
  AddTarget(8.0, 0.0); // gap = 6 m >= 3 m
  Expect(dynamic_decision::Action::OVERTAKE, "static_obstacle_overtake");
}
TEST_F(DynamicAlgorithmTest, CloseSameDirectionTargetFollows) {
  AddTarget(3.0, 0.0, 0.5, 0.0); // current gap 1 m, same direction
  Expect(dynamic_decision::Action::FOLLOW, "same_dir_close_follow");
}
TEST_F(DynamicAlgorithmTest, CrossingTargetStops) {
  AddTarget(4.0, -3.0, 0.0, 1.0);
  Expect(dynamic_decision::Action::STOP, "intrusion_stop");
}
TEST_F(DynamicAlgorithmTest, StoppedEgoDetectsLaunchConflictBeforeCreeping) {
  raw.vehicle_state.velocity = 0.0;
  for (auto& point : raw.trajectory.points) {
    point.longitudinal_velocity_mps = 0.0;
  }
  AddTarget(6.0, -3.0, 0.0, 1.0);

  DynamicDecisionInterfaceConfig config;
  config.enabled = true;
  config.algorithm.prediction_dt = 0.1;
  config.algorithm.decision.stoppedLaunchSpeed = 2.0;
  config.algorithm.decision.stoppedLaunchAcceleration = 1.0;
  DynamicDecisionInterface interface{config};
  BehaviorDecision behavior;
  dynamic_decision::DynamicDecisionOutput output;
  std::string error;
  ASSERT_TRUE(interface.Run(raw, 1, &behavior, &output, &error)) << error;
  EXPECT_TRUE(output.valid);
  EXPECT_EQ(output.action, dynamic_decision::Action::STOP) << output.reason;
  EXPECT_EQ(output.reason, "intrusion_stop_ego_stopped");
  EXPECT_EQ(output.target_id, "target_test");
  EXPECT_GT(output.tau, 0.0);
}
TEST_F(DynamicAlgorithmTest, ZeroDimensionsUseFallbackWithoutRejectingFrame) {
  AddTarget(3.0, 0.0);
  raw.perception.objects.front().length = 0.0;
  raw.perception.objects.front().width = 0.0;
  Expect(dynamic_decision::Action::STOP, "static_obstacle_stop");
}
TEST_F(DynamicAlgorithmTest, IllegalFrameDoesNotReachValidDecision) {
  raw.trajectory.frame_id = "base_link";
  DynamicDecisionInterfaceConfig config;
  config.enabled = true;
  DynamicDecisionInterface interface{config};
  BehaviorDecision behavior;
  dynamic_decision::DynamicDecisionOutput output;
  std::string error;
  EXPECT_FALSE(interface.Run(raw, 1, &behavior, &output, &error));
  EXPECT_FALSE(output.valid);
  EXPECT_EQ(error, "trajectory_frame_not_map");
}
TEST_F(DynamicAlgorithmTest, StalePerceptionHasNoExecutableDecision) {
  AddTarget(3.0, 0.0);
  raw.perception.fresh = false;
  DynamicDecisionInterfaceConfig config;
  config.enabled = true;
  DynamicDecisionInterface interface{config};
  BehaviorDecision behavior;
  dynamic_decision::DynamicDecisionOutput output;
  std::string error;
  EXPECT_FALSE(interface.Run(raw, 1, &behavior, &output, &error));
  EXPECT_FALSE(output.valid);
  EXPECT_FALSE(behavior.decision_valid);
  EXPECT_EQ(error, "perception_stale");
}
} // namespace
} // namespace local_decision
