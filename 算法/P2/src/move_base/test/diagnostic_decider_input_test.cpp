// Real SceneDeciderProcess comparisons and Source/DDS diagnostics. Synthetic
// inputs; no MoveBase action, CARLA, physical maneuver, or dangerous UB injection.
#include "move_base/diagnostic_decider_input.hpp"
#include "decider.h"
#include <module_diagnostics/msg/module_health.hpp>
#include <rcl/time.h>
#include <algorithm>
#include <chrono>
#include <iostream>
#include <limits>
#include <set>
#include <stdexcept>
#include <thread>

using namespace std::chrono_literals;
namespace diag = move_base_diagnostics;
using Health = module_diagnostics::msg::ModuleHealth;

struct Fixture {
  geometry_msgs::msg::Pose robot;
  sta_nav_msgs::msg::RoutePath route;
  std::vector<geometry_msgs::msg::PoseStamped> local;
  diag::PlanningInputEvidence metadata;
  std::string frame = "map";
  int curve = 0, status = 0, vehicle = 0, obstacle = -1;
  double distance = -1., static_distance = 5.;
  bool bypass = false, intersection = false, narrow = false, platform = false;
  Fixture() {
    route.curves.resize(1);
    auto & path = route.curves.front(); path.resolution = .05;
    for (int i = 0; i < 401; ++i) {
      geometry_msgs::msg::Point p; p.x = i * .05; path.points.push_back(p);
      path.vels.push_back(1.);
      geometry_msgs::msg::PoseStamped pose; pose.pose.position = p;
      pose.header.frame_id = "map"; local.push_back(pose);
    }
    metadata.header.frame_id = "map"; metadata.path_header.frame_id = "map";
    metadata.header.stamp.sec = 12; metadata.captured = true;
  }
  diag::DeciderInputs input() const {
    return {robot, route, curve, local, status, vehicle, obstacle, distance,
      static_distance, bypass, intersection, narrow, platform, frame};
  }
  void apply(decider::SceneDecider & decider) const {
    decider.SetCurrentPose(robot); decider.SetGlobalPath(route); decider.SetCurrentCurveId(curve);
    decider.SetLocalPlanObstacleInfo(bypass, vehicle, obstacle, distance);
    decider.SetLocalPlanPath(local); decider.SetLocalPlanStatus(status, .8);
    decider.SetStaticObsDistance(static_distance);
    decider.SetIntersectionStatus(intersection); decider.SetNarrowStatus(narrow);
    decider.SetPlatformStatus(platform);
  }
};

static void require(bool value, const char * message) {
  if (!value) throw std::runtime_error(message);
}
static bool same(double a, double b) {return a == b || (std::isnan(a) && std::isnan(b));}

int main(int argc, char ** argv) {
  rclcpp::init(argc, argv);
  try {
    auto node = std::make_shared<rclcpp::Node>("et7_decider_input_test");
    auto clock = std::make_shared<rclcpp::Clock>(RCL_ROS_TIME);
    require(rcl_enable_ros_time_override(clock->get_clock_handle()) == RCL_RET_OK, "clock activate");
    require(rcl_set_ros_time_override(clock->get_clock_handle(), 12000000000LL) == RCL_RET_OK, "clock set");
    Health latest;
    auto sub = node->create_subscription<Health>("/diagnostics/module_health", 100,
      [&](Health::ConstSharedPtr msg) {if (msg->module_id == "decider") latest = *msg;});
    rclcpp::executors::SingleThreadedExecutor executor; executor.add_node(node);
    auto source = et7_diagnostics::Source::create(*node, "move_base", {{"decider", 0.}});
    require(bool(source), "source unavailable");
    auto await = [&](auto predicate) {
      const auto deadline = std::chrono::steady_clock::now() + 6s;
      while (std::chrono::steady_clock::now() < deadline) {
        executor.spin_some(); if (predicate()) return true; std::this_thread::sleep_for(5ms);
      }
      return false;
    };
    auto evidence = [&](const std::string & key) {
      auto it = std::find(latest.evidence_keys.begin(), latest.evidence_keys.end(), key);
      return it == latest.evidence_keys.end() ? std::string() : latest.evidence_values[it - latest.evidence_keys.begin()];
    };
    uint64_t calls = 0, observed_outputs = 0;
    auto run = [&](const char * name, const Fixture & fixture, std::set<std::string> expected) {
      decider::SceneDecider baseline, observed;
      fixture.apply(baseline); fixture.apply(observed);
      const auto plain = baseline.SceneDeciderProcess();
      et7_diagnostics::Work work(source, "decider", "SCENE_DECIDER", .5);
      et7_diagnostics::Evidence fields;
      work.observe([&] {fields = diag::observeDeciderInputs(work, fixture.input(), fixture.metadata, clock);});
      const auto actual = observed.SceneDeciderProcess();
      require(same(plain.target_point_x, actual.target_point_x) && same(plain.target_point_y, actual.target_point_y) &&
        same(plain.target_speed, actual.target_speed) && plain.emergency_brake == actual.emergency_brake &&
        plain.current_scene_type == actual.current_scene_type, "observation changed actual decision");
      work.observe([&] {
        const bool finite = std::isfinite(actual.target_point_x) && std::isfinite(actual.target_point_y) && std::isfinite(actual.target_speed);
        fields.emplace_back("target_speed", std::to_string(actual.target_speed));
        fields.emplace_back("emergency_brake", actual.emergency_brake ? "true" : "false");
        work.complete(finite ? "OK" : "FAULT", "RETURNED", "DECIDER", finite ? "" : "NON_FINITE_OUTPUT",
          "original decision result", fields, true, "finite_output");
      });
      ++calls;
      ++observed_outputs;
      require(await([&] {return latest.work_completed_sequence == calls;}), "callback snapshot timeout");
      std::set<std::string> active;
      for (const auto & issue : latest.issues) if (issue.active) active.insert(issue.code);
      require(active == expected, "actual input issue set mismatch");
      require(evidence("completed_phase_evidence_dropped") == "0", "completed evidence lost");
      require(evidence("diagnostic_history_dropped") == "0", "history lost");
      if (!fixture.metadata.captured) {
        require(evidence("input_freshness_assessment") == "UNASSESSED_METADATA" &&
          latest.request_result == "RETURNED" && latest.health == "UNKNOWN",
          "missing observation became assessed or completed work early");
      }
      require(fields.size() <= 32, "completion evidence capacity exceeded");
      require(latest.output_sequence == observed_outputs, "extra output or call");
      if (!expected.empty()) require(latest.health != "OK", "invalid inputs falsely green");
      std::cout << "CASE " << name << " branch=" << evidence("input_branch") << " health=" << latest.health << std::endl;
    };
    const double nan = std::numeric_limits<double>::quiet_NaN();
    Fixture f; run("general", f, {});
    f.route.curves.clear(); run("missing_route_original_fallback", f, {"INPUT_UNAVAILABLE"});
    f = Fixture(); f.curve = -1; run("negative_curve_original_fallback", f, {"INPUT_UNAVAILABLE"});
    f = Fixture(); f.route.curves[0].points.clear(); run("empty_curve_original_fallback", f, {"INPUT_UNAVAILABLE"});
    f = Fixture(); f.distance = .5; f.route.curves[0].vels[20] = nan;
    run("selected_path_nonfinite_original_emergency_still_same", f, {"NON_FINITE_INPUT"});
    f = Fixture(); f.bypass = true; f.metadata.path_header.frame_id = "odom";
    run("bypass_frame_mismatch_no_transform", f, {"INPUT_FRAME_MISMATCH"});
    f.local.clear(); run("bypass_missing_path_original_fallback", f, {"INPUT_UNAVAILABLE"});
    f = Fixture(); f.bypass = true; f.status = -1;
    run("bypass_status_unavailable_original_fallback", f, {"INPUT_UNAVAILABLE"});
    f = Fixture(); f.bypass = true; f.vehicle = -1;
    run("bypass_index_sentinel_original_fallback", f, {"INPUT_UNAVAILABLE"});
    f = Fixture(); f.narrow = true; f.static_distance = .2; f.route.curves.clear(); f.robot.position.x = nan;
    run("narrow_static_branch_unused_route_and_pose", f, {});
    f = Fixture(); f.platform = true; f.static_distance = -1.; f.curve = -1;
    run("platform_original_negative_distance_branch", f, {});
    for (bool platform : {false, true}) {
      f = Fixture(); f.narrow = !platform; f.platform = platform; f.route.curves.clear();
      f.static_distance = .35;
      run(platform ? "platform_point35_original_route_hole" : "narrow_point35_original_route_hole", f, {"INPUT_UNAVAILABLE"});
      f.static_distance = std::nextafter(.35, 0.);
      run(platform ? "platform_below_point35" : "narrow_below_point35", f, {});
      f.static_distance = std::nextafter(.35, 1.);
      run(platform ? "platform_above_point35" : "narrow_above_point35", f, {});
    }
    f = Fixture(); f.narrow = true; f.static_distance = nan;
    run("narrow_nonfinite_static_original_else_unchanged", f, {"NON_FINITE_INPUT"});
    f = Fixture(); f.intersection = true; f.narrow = true; f.static_distance = nan;
    run("intersection_priority_unused_static", f, {});
    f = Fixture(); f.bypass = true; f.intersection = true; f.narrow = true;
    f.static_distance = nan; f.route.curves.clear(); f.local[5].pose.orientation.x = nan;
    run("bypass_priority_unused_route_static_quaternion", f, {});
    f = Fixture(); f.bypass = true; f.local[4].pose.position.x = nan; f.distance = .5;
    run("selected_local_path_nonfinite_emergency_output_unchanged", f, {"NON_FINITE_INPUT"});
    f = Fixture(); f.bypass = true; f.metadata.path_header.frame_id = "odom";
    run("frame_fault_before_observation_loss", f, {"INPUT_FRAME_MISMATCH"});
    f.metadata.captured = false;
    run("uncaptured_metadata_does_not_recover_old_frame", f, {"INPUT_FRAME_MISMATCH", "INPUT_OBSERVATION_UNAVAILABLE"});
    f = Fixture(); f.bypass = true; run("valid_same_input_recovers", f, {});
    require(latest.health == "UNKNOWN", "recovery bypassed stable window");
    const auto recovery_started = latest.published_monotonic_ns;
    const auto recovery_sequence = latest.snapshot_sequence;
    require(await([&] {return latest.health == "OK";}), "stable recovery failed");
    require(latest.published_monotonic_ns - recovery_started >= 2000000000ULL &&
      latest.snapshot_sequence - recovery_sequence >= 3, "recovery did not satisfy 2s/4 snapshots");
    std::set<std::string> history;
    for (const auto & issue : latest.issues) if (!issue.active) history.insert(issue.code);
    for (const auto & code : {"NON_FINITE_INPUT", "INPUT_UNAVAILABLE", "INPUT_FRAME_MISMATCH"})
      require(history.count(code), "diagnostic history missing");
    // Header-age boundaries at the actual decision call, baseline output held.
    f = Fixture(); f.metadata.header.stamp.sec = 11; f.metadata.header.stamp.nanosec = 750000000u;
    run("age_exact_250ms", f, {});
    --f.metadata.header.stamp.nanosec;
    run("age_250ms_plus_1ns", f, {"INPUT_STALE"});
    f.metadata.captured = false;
    run("metadata_loss_preserves_stale", f, {"INPUT_STALE", "INPUT_OBSERVATION_UNAVAILABLE"});
    f = Fixture(); f.metadata.header.stamp.nanosec = 100000000u;
    run("future_exact_100ms", f, {});
    ++f.metadata.header.stamp.nanosec;
    run("future_100ms_plus_1ns", f, {"INPUT_FUTURE_STAMP"});
    run("equal_stamp_no_sequence_rule", f, {"INPUT_FUTURE_STAMP"});
    f.metadata.header.stamp.nanosec = 1000000000u;
    run("malformed_stamp_preserves_future", f,
      {"INPUT_FUTURE_STAMP", "INPUT_STAMP_INVALID", "INPUT_OBSERVATION_UNAVAILABLE"});
    f = Fixture();
    require(rcl_set_ros_time_override(clock->get_clock_handle(),0)==RCL_RET_OK,"zero clock");
    run("zero_clock_cannot_clear_anomalies", f,
      {"INPUT_FUTURE_STAMP", "INPUT_STAMP_INVALID", "INPUT_OBSERVATION_UNAVAILABLE"});
    require(rcl_set_ros_time_override(clock->get_clock_handle(),1000000000LL)==RCL_RET_OK,"reset clock");
    run("reset_compares_current_input_only", f, {"INPUT_FUTURE_STAMP"});
    f.metadata.header.stamp.sec=1;
    run("reset_new_input_recovers", f, {});
    require(rcl_disable_ros_time_override(clock->get_clock_handle())==RCL_RET_OK,"deactivate clock");
    run("inactive_clock_unassessed", f, {"INPUT_OBSERVATION_UNAVAILABLE"});
    require(rcl_enable_ros_time_override(clock->get_clock_handle())==RCL_RET_OK,"reactivate clock");
    require(rcl_set_ros_time_override(clock->get_clock_handle(),1000000000LL)==RCL_RET_OK,"reactivate time");
    run("reactivated_new_consumption", f, {});
    require(latest.health=="UNKNOWN","input age recovery skipped stable window");
    require(await([&] {return latest.health=="OK";}),"input age stable recovery failed");
    std::cout << "PASS_ACTUAL_DECIDER_INPUT_BOUNDARIES cases=" << calls << " baseline_equal=" << calls << std::endl;
    source.reset(); executor.remove_node(node); rclcpp::shutdown(); return 0;
  } catch (const std::exception & e) {
    std::cerr << e.what() << std::endl; rclcpp::shutdown(); return 1;
  }
}
