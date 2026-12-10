#include <local_path_planner/diagnostic_input.hpp>
#include <module_diagnostics/msg/module_health.hpp>
#include <gtest/gtest.h>
#include <rcl/time.h>
#include <algorithm>
#include <thread>
#include <limits>

using namespace std::chrono_literals;
using Health = module_diagnostics::msg::ModuleHealth;
using local_path_planner_diagnostics::InputObservation;

TEST(InputObservation, IndependentStreamChecksRecoveryAndMeasuredClockScope) {
  if (!rclcpp::ok()) rclcpp::init(0, nullptr);
  // Each fixture observes its own real Source, even under parallel CTest.
  rclcpp::NodeOptions options;
  options.arguments({"--ros-args", "-r", "/diagnostics/module_health:=/test/lp_input/module_health"});
  auto node = std::make_shared<rclcpp::Node>("et7_lp_input_observation_test", options);
  auto clock = std::make_shared<rclcpp::Clock>(RCL_ROS_TIME);
  ASSERT_EQ(rcl_enable_ros_time_override(clock->get_clock_handle()), RCL_RET_OK);
  ASSERT_EQ(rcl_set_ros_time_override(clock->get_clock_handle(), 12000000000LL), RCL_RET_OK);
  Health latest;
  auto sub = node->create_subscription<Health>("/diagnostics/module_health", 100,
    [&](Health::ConstSharedPtr msg) {latest = *msg;});
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node);
  auto source = et7_diagnostics::Source::create(*node, "local_planner", {{"local_planner", 0.}});
  ASSERT_TRUE(source);
  auto await = [&](auto predicate) {
    const auto end = std::chrono::steady_clock::now() + 6s;
    while (std::chrono::steady_clock::now() < end) {
      executor.spin_some();
      if (predicate()) return true;
      std::this_thread::sleep_for(5ms);
    }
    return false;
  };
  auto evidence = [&](const std::string & key) {
    auto it = std::find(latest.evidence_keys.begin(), latest.evidence_keys.end(), key);
    return it == latest.evidence_keys.end() ? std::string() :
      latest.evidence_values[it - latest.evidence_keys.begin()];
  };
  auto active = [&](const std::string & code) {
    return std::count_if(latest.issues.begin(), latest.issues.end(),
      [&](const auto & i) {return i.active && i.code == code;});
  };
  uint64_t calls = 0;
  auto observe = [&](const std::string & stream, const std_msgs::msg::Header & header) {
    const auto original = header;
    et7_diagnostics::Work work(source, "local_planner", "INPUT", .5);
    InputObservation input;
    input.capture(work, stream, header, clock);
    work.observe([&] {work.complete("OK", "EMPTY_PATH_WAITING", "", "", "", input.with());});
    EXPECT_EQ(header, original);
    ++calls;
    EXPECT_TRUE(await([&] {return latest.work_completed_sequence == calls;}));
    EXPECT_EQ(evidence("completed_phase_evidence_dropped"), "0");
  };
  std_msgs::msg::Header header;
  header.stamp.sec = 12;
  observe("planning_input", header);
  EXPECT_EQ(evidence("input_ros_age_seconds"), "0.000000");
  EXPECT_EQ(evidence("input_freshness_assessment"), "ASSESSED_ROS_HEADER_AGE");
  EXPECT_EQ(active("INPUT_FRAME_MISMATCH"), 0);
  EXPECT_EQ(active("INPUT_STAMP_INVALID"), 0);
  header.frame_id = "base_link";
  header.stamp.nanosec = 1000000000u;
  observe("planning_input", header);
  EXPECT_EQ(active("INPUT_FRAME_MISMATCH"), 1);
  EXPECT_EQ(active("INPUT_STAMP_INVALID"), 1);
  EXPECT_EQ(evidence("input_ros_age_seconds"), "UNASSESSED");
  // A valid independent stream cannot recover a different stream's issue.
  header.frame_id = "map"; header.stamp.nanosec = 0;
  observe("decider_output", header);
  EXPECT_EQ(active("INPUT_FRAME_MISMATCH"), 1);
  EXPECT_EQ(active("INPUT_STAMP_INVALID"), 1);
  EXPECT_EQ(latest.health, "UNKNOWN");
  observe("planning_input", header);
  EXPECT_EQ(active("INPUT_FRAME_MISMATCH"), 0);
  EXPECT_EQ(active("INPUT_STAMP_INVALID"), 0);
  EXPECT_EQ(latest.health, "UNKNOWN");
  ASSERT_TRUE(await([&] {return latest.health == "OK";}));
  EXPECT_GE(std::count_if(latest.issues.begin(), latest.issues.end(), [](const auto & i) {
    return !i.active && (i.code == "INPUT_FRAME_MISMATCH" || i.code == "INPUT_STAMP_INVALID");
  }), 2);
  // Approved future threshold; repeated equal stamp is not a replay gate.
  header.stamp.sec = 13;
  observe("decider_output", header);
  EXPECT_EQ(evidence("input_ros_age_seconds"), "-1.000000");
  observe("decider_output", header);
  EXPECT_EQ(active("INPUT_FUTURE_STAMP"), 1);
  EXPECT_EQ(active("INPUT_STAMP_INVALID"), 0);
  ASSERT_EQ(rcl_disable_ros_time_override(clock->get_clock_handle()), RCL_RET_OK);
  observe("planning_input", header);
  EXPECT_EQ(evidence("input_receiver_sim_clock_active"), "false");
  EXPECT_EQ(evidence("input_ros_age_seconds"), "UNASSESSED");
  EXPECT_EQ(active("INPUT_FUTURE_STAMP"), 1);
  EXPECT_EQ(active("INPUT_OBSERVATION_UNAVAILABLE"), 1);
  ASSERT_EQ(rcl_enable_ros_time_override(clock->get_clock_handle()), RCL_RET_OK);
  ASSERT_EQ(rcl_set_ros_time_override(clock->get_clock_handle(), 12000000000LL), RCL_RET_OK);
  header.stamp.sec = 12;
  observe("decider_output", header);
  EXPECT_EQ(active("INPUT_FUTURE_STAMP"), 0);
  // Successful other-stream work cannot hide planning_input's unavailable age.
  const auto unknown_since = latest.published_monotonic_ns;
  ASSERT_TRUE(await([&] {return latest.published_monotonic_ns - unknown_since >= 2200000000ULL;}));
  EXPECT_EQ(latest.health, "UNKNOWN");
  EXPECT_EQ(active("INPUT_OBSERVATION_UNAVAILABLE"), 1);
  observe("planning_input", header);
  EXPECT_EQ(active("INPUT_OBSERVATION_UNAVAILABLE"), 0);
  EXPECT_EQ(latest.health, "UNKNOWN");
  ASSERT_TRUE(await([&] {return latest.health == "OK";}));
  // A stopped clock at zero is unavailable. Reset does not clear old anomalies.
  header.frame_id = "odom";
  observe("planning_input", header);
  ASSERT_EQ(rcl_set_ros_time_override(clock->get_clock_handle(), 0), RCL_RET_OK);
  header.frame_id = "map";
  observe("planning_input", header);
  EXPECT_EQ(active("INPUT_FRAME_MISMATCH"), 1);
  EXPECT_EQ(latest.health, "UNKNOWN");
  ASSERT_EQ(rcl_set_ros_time_override(clock->get_clock_handle(), 1000000000LL), RCL_RET_OK);
  observe("planning_input", header);
  EXPECT_EQ(active("INPUT_FUTURE_STAMP"), 1);
  header.stamp.sec = 1;
  observe("planning_input", header);
  EXPECT_EQ(active("INPUT_FRAME_MISMATCH"), 0);
  EXPECT_EQ(active("INPUT_FUTURE_STAMP"), 0);
  source.reset();
  executor.remove_node(node);
}

TEST(InputAge, ApprovedNanosecondEdgesAndClockPrerequisites) {
  using et7_diagnostics::assessInputAge;
  struct Case {int64_t receiver; bool stale; bool future;};
  for (const auto & c : {Case{10249999999LL,false,false}, Case{10250000000LL,false,false},
      Case{10250000001LL,true,false}, Case{9900000001LL,false,false},
      Case{9900000000LL,false,false}, Case{9899999999LL,false,true},
      Case{10000000000LL,false,false}}) {
    const auto age = assessInputAge(10,0,c.receiver,true);
    EXPECT_TRUE(age.assessed); EXPECT_EQ(age.stale,c.stale); EXPECT_EQ(age.future,c.future);
  }
  EXPECT_FALSE(assessInputAge(10,0,10000000000LL,false).assessed);
  EXPECT_FALSE(assessInputAge(10,0,10000000000LL,true,false).assessed);
  EXPECT_FALSE(assessInputAge(10,1000000000u,10000000000LL,true).assessed);
  EXPECT_FALSE(assessInputAge(0,0,0,true).assessed);
  EXPECT_FALSE(assessInputAge(0,0,-1,true).assessed);
  // Field extremes exercise overflow-safe comparisons, not rounded seconds.
  EXPECT_TRUE(assessInputAge(std::numeric_limits<int32_t>::min(),0,
    std::numeric_limits<int64_t>::max(),true).stale);
  EXPECT_TRUE(assessInputAge(std::numeric_limits<int32_t>::max(),999999999u,1,true).future);
}
