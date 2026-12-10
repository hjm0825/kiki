#include <local_path_planner/diagnostic_trajectory.hpp>
#include <module_diagnostics/msg/module_health.hpp>
#include <gtest/gtest.h>
#include <limits>
#include <chrono>
#include <thread>

using ld_planning_msgs::msg::TrajectoryInfos;
using local_path_planner_diagnostics::finiteTrajectory;
using local_path_planner_diagnostics::observePublishedTrajectory;

TEST(TrajectoryFinite, EveryPoseFieldAndTrajectoryScalarIsChecked) {
  TrajectoryInfos message;
  message.trajectory.points.resize(2);
  message.rotate.rotate_points.resize(2);
  ASSERT_TRUE(finiteTrajectory(message));
  for (auto * pose : {&message.trajectory.points.back().pose,
       &message.destination_info.position, &message.rotate.rotate_center}) {
    for (double * field : {&pose->position.x, &pose->position.y, &pose->position.z,
         &pose->orientation.x, &pose->orientation.y, &pose->orientation.z, &pose->orientation.w}) {
      for (double invalid : {std::numeric_limits<double>::quiet_NaN(),
           std::numeric_limits<double>::infinity(), -std::numeric_limits<double>::infinity()}) {
        *field = invalid;
        EXPECT_FALSE(finiteTrajectory(message));
      }
      *field = 0.;
      EXPECT_TRUE(finiteTrajectory(message));
    }
  }
  auto & point = message.trajectory.points.back();
  auto & rotation = message.rotate.rotate_points.back();
  for (float * field : {&point.kappa, &point.front_wheel_angle_rad, &point.rear_wheel_angle_rad,
       &point.heading_rate_rps, &point.longitudinal_velocity_mps, &point.lateral_velocity_mps,
       &point.longitudinal_acceleration_mps2, &point.lateral_acceleration_mps2,
       &point.longitudinal_jerk_mps3, &point.lateral_jerk_mps3,
       &rotation.rotate_angle_rad, &rotation.rotate_angle_rate_rps}) {
    for (float invalid : {std::numeric_limits<float>::quiet_NaN(),
         std::numeric_limits<float>::infinity(), -std::numeric_limits<float>::infinity()}) {
      *field = invalid;
      EXPECT_FALSE(finiteTrajectory(message));
    }
    *field = 0.;
    EXPECT_TRUE(finiteTrajectory(message));
  }
}

// This is the real observer/helper with a controlled message, not a claim that
// the installed planner produced an invalid trajectory in a physical scenario.
TEST(TrajectoryFinite, OutputFaultSurvivesOtherWorkAndRecoversOnlyOnValidOutput) {
  if (!rclcpp::ok()) rclcpp::init(0, nullptr);
  // Each fixture observes its own real Source, even under parallel CTest.
  rclcpp::NodeOptions options;
  options.arguments({"--ros-args", "-r", "/diagnostics/module_health:=/test/lp_trajectory/module_health"});
  auto node = std::make_shared<rclcpp::Node>("et7_trajectory_observer_test", options);
  module_diagnostics::msg::ModuleHealth latest;
  auto subscription = node->create_subscription<module_diagnostics::msg::ModuleHealth>(
    "/diagnostics/module_health", 100, [&](module_diagnostics::msg::ModuleHealth::ConstSharedPtr message) {latest = *message;});
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node);
  auto source = et7_diagnostics::Source::create(*node, "local_planner", {{"local_planner", 0.}});
  ASSERT_TRUE(source);
  const auto await = [&](const std::function<bool()> & predicate) {
    const auto end = std::chrono::steady_clock::now() + std::chrono::seconds(6);
    while (std::chrono::steady_clock::now() < end) {
      executor.spin_some();
      if (predicate()) return true;
      std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    return false;
  };
  const auto active = [&] {
    for (const auto & issue : latest.issues)
      if (issue.active && issue.code == "NON_FINITE_TRAJECTORY_OUTPUT") return true;
    return false;
  };
  auto token = source->begin("local_planner", "INITIALIZATION", 0., false);
  source->finish("local_planner", token, "OK", "INITIALIZED");
  ASSERT_TRUE(await([&] {return latest.health == "OK";}));
  TrajectoryInfos message;
  message.trajectory.points.resize(1);
  message.trajectory.points[0].longitudinal_velocity_mps = std::numeric_limits<float>::quiet_NaN();
  observePublishedTrajectory(source, message);
  ASSERT_TRUE(await([&] {return active() && latest.health == "FAULT";}));
  EXPECT_EQ(latest.work_started_sequence, 1u);
  EXPECT_EQ(latest.work_completed_sequence, 1u);
  EXPECT_EQ(latest.output_sequence, 0u);
  token = source->begin("local_planner", "CONTROL_REQUEST", .5);
  source->finish("local_planner", token, "OK", "NORMAL_RETURN");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence == 2;}));
  EXPECT_TRUE(active());
  EXPECT_EQ(latest.health, "FAULT");
  message.trajectory.points[0].longitudinal_velocity_mps = 0.;
  observePublishedTrajectory(source, message);
  ASSERT_TRUE(await([&] {return !active();}));
  EXPECT_EQ(latest.health, "UNKNOWN");
  ASSERT_TRUE(await([&] {return latest.health == "OK";}));
  EXPECT_EQ(latest.work_completed_sequence, 2u);
  bool history = false;
  for (const auto & issue : latest.issues)
    if (!issue.active && issue.code == "NON_FINITE_TRAJECTORY_OUTPUT") history = true;
  EXPECT_TRUE(history);
  source.reset();
  executor.remove_node(node);
}
