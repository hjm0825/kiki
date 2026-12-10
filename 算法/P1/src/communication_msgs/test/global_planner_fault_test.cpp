#include <gtest/gtest.h>
#include "communication_msgs/global_planner_fault_tools.hpp"

using Message = communication_msgs::msg::GlobalPlannerFault;

TEST(GlobalPlannerFault, FirstSuccessIsExplicitWithoutPriorFault)
{
  Message identity;
  identity.schema_version = 1;
  identity.source_instance_id = "source";
  identity.source_started_monotonic_ns = 10;
  communication_msgs::GlobalPlannerFaultStore store(identity);
  EXPECT_EQ(store.snapshot(20).state_sequence, 0u);
  EXPECT_EQ(store.snapshot(30).state_sequence, 0u);  // Refresh is not success.
  EXPECT_TRUE(store.clearOnSuccess());
  const auto success = store.snapshot(40);
  EXPECT_FALSE(success.has_fault);
  EXPECT_EQ(success.state_sequence, 1u);
  EXPECT_TRUE(communication_msgs::validateGlobalPlannerFault(success).empty());
  EXPECT_FALSE(store.clearOnSuccess());
  EXPECT_EQ(store.snapshot(50).state_sequence, 1u);
  communication_msgs::GlobalPlannerFaultStore restarted(identity);
  EXPECT_EQ(restarted.snapshot(60).state_sequence, 0u);
}

TEST(GlobalPlannerFault, ClearHasNewStateAndNeverResetsSequence)
{
  Message identity;
  identity.schema_version = 1;
  identity.source_instance_id = "source";
  identity.boot_id = "boot";
  identity.source_started_monotonic_ns = 10;
  communication_msgs::GlobalPlannerFaultStore store(identity);
  auto initial = store.snapshot(20);
  EXPECT_FALSE(initial.has_fault);
  EXPECT_EQ(initial.state_sequence, 0u);
  EXPECT_TRUE(communication_msgs::validateGlobalPlannerFault(initial).empty());

  Message fault;
  fault.fault_code = 2001;
  fault.reason_cn = "非法起点";
  fault.stage = "request";
  fault.fault_unix_ns = 100;
  fault.fault_ros_ns = 0;  // Paused ROS time is valid.
  fault.evidence_keys = {"x"};
  fault.evidence_values = {"nan"};
  store.fail(fault);
  const auto failed = store.snapshot(30);
  fault.evidence_values[0] = "mutated";
  EXPECT_EQ(failed.state_sequence, 1u);
  EXPECT_EQ(store.current().evidence_values[0], "nan");
  const auto refreshed = store.snapshot(40);
  EXPECT_TRUE(communication_msgs::sameGlobalPlannerFaultState(failed, refreshed));
  EXPECT_GT(refreshed.snapshot_sequence, failed.snapshot_sequence);
  EXPECT_TRUE(store.clearOnSuccess());
  auto cleared = store.snapshot(50);
  EXPECT_FALSE(cleared.has_fault);
  EXPECT_EQ(cleared.state_sequence, 2u);
  EXPECT_EQ(cleared.fault_code, 0);
  EXPECT_EQ(cleared.fault_unix_ns, 0);
  EXPECT_TRUE(cleared.evidence_keys.empty());
  EXPECT_TRUE(cleared.evidence_values.empty());
  EXPECT_TRUE(communication_msgs::validateGlobalPlannerFault(cleared).empty());
  EXPECT_FALSE(store.clearOnSuccess());
  EXPECT_EQ(store.current().state_sequence, 2u);
  store.fail(fault);
  EXPECT_EQ(store.current().state_sequence, 3u);
  store.fail(fault);  // Two independent failures with the same code are two events.
  EXPECT_EQ(store.current().state_sequence, 4u);
}

TEST(GlobalPlannerFault, RejectsInvalidPayloadButPreservesUnknownRawCode)
{
  Message m;
  m.schema_version = 1; m.source_instance_id = "source";
  m.source_started_monotonic_ns = 10; m.published_monotonic_ns = 20;
  m.snapshot_sequence = 1;
  m.has_fault = true; m.state_sequence = 1;
  m.fault_code = 999123; m.reason_cn = "未知规划错误"; m.fault_unix_ns = 100;
  EXPECT_TRUE(communication_msgs::validateGlobalPlannerFault(m).empty());
  m.evidence_keys = {"key"};
  EXPECT_FALSE(communication_msgs::validateGlobalPlannerFault(m).empty());
  m.evidence_values = {"value"};
  m.has_fault = false;
  EXPECT_FALSE(communication_msgs::validateGlobalPlannerFault(m).empty());
}
