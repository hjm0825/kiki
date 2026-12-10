#include <gtest/gtest.h>

#include <planning_fault/plan_fault.h>

namespace {

using planning_fault::PlanErrorCode;
using planning_fault::PlanFault;

TEST(PlanFault, DefaultsToOkAndClearRestoresOk) {
  PlanFault fault;
  EXPECT_TRUE(fault.ok());
  EXPECT_EQ(fault.code(), PlanErrorCode::OK);

  ASSERT_TRUE(fault.trySet(
      PlanErrorCode::GP5003_TOPOLOGY_UNREACHABLE, "search"));
  fault.addEvidence("source", 3);
  fault.clear();

  EXPECT_TRUE(fault.ok());
  EXPECT_TRUE(fault.stage().empty());
  EXPECT_TRUE(fault.reason().empty());
  EXPECT_TRUE(fault.evidence().empty());
}

TEST(PlanFault, KeepsFirstFailureAndItsEvidence) {
  PlanFault fault;
  PlanFault::Evidence first_evidence{{"source", "2"}};
  ASSERT_TRUE(fault.trySet(
      PlanErrorCode::GP5003_TOPOLOGY_UNREACHABLE,
      "dijkstra_search", first_evidence));

  PlanFault::Evidence later_evidence{{"edge", "blocked"}};
  EXPECT_FALSE(fault.trySet(
      PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES,
      "later_stage", later_evidence));

  EXPECT_EQ(fault.code(), PlanErrorCode::GP5003_TOPOLOGY_UNREACHABLE);
  EXPECT_EQ(fault.stage(), "dijkstra_search");
  EXPECT_EQ(fault.evidence().at("source"), "2");
  EXPECT_EQ(fault.evidence().count("edge"), 0u);
}

TEST(PlanFault, AdoptPreservesRootCauseAndRecordsSourceStage) {
  PlanFault child;
  ASSERT_TRUE(child.trySet(
      PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES,
      "dijkstra_search"));
  child.addEvidence("blocked_edge_count", 4);

  PlanFault parent;
  ASSERT_TRUE(parent.adopt(child, "normal_route_search"));

  EXPECT_EQ(parent.code(),
            PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES);
  EXPECT_EQ(parent.stage(), "normal_route_search");
  EXPECT_EQ(parent.evidence().at("failure_source_stage"),
            "dijkstra_search");
  EXPECT_EQ(parent.evidence().at("blocked_edge_count"), "4");
}

TEST(PlanFault, AdoptDoesNotOverwriteExistingFailureOrAdoptOk) {
  PlanFault parent;
  ASSERT_TRUE(parent.trySet(
      PlanErrorCode::GP2001_INVALID_START_POSE, "request"));

  PlanFault child;
  ASSERT_TRUE(child.trySet(
      PlanErrorCode::GP5003_TOPOLOGY_UNREACHABLE, "search"));
  EXPECT_FALSE(parent.adopt(child, "caller"));
  EXPECT_EQ(parent.code(), PlanErrorCode::GP2001_INVALID_START_POSE);

  PlanFault empty_parent;
  PlanFault ok_child;
  EXPECT_FALSE(empty_parent.adopt(ok_child, "caller"));
  EXPECT_TRUE(empty_parent.ok());
}

TEST(PlanFault, FormatsCharacterEvidenceAsNumbers) {
  PlanFault fault;
  ASSERT_TRUE(fault.trySet(
      PlanErrorCode::GP3007_INVALID_EDGE_DIRECT, "map_validation"));
  fault.addEvidence("signed", static_cast<signed char>(-2));
  fault.addEvidence("unsigned", static_cast<unsigned char>(255));

  EXPECT_EQ(fault.evidence().at("signed"), "-2");
  EXPECT_EQ(fault.evidence().at("unsigned"), "255");
  EXPECT_NE(fault.format().find("[GP3007]"), std::string::npos);
  EXPECT_NE(fault.format().find("stage=map_validation"), std::string::npos);
}

TEST(PlanFault, UnknownCodeUsesFallbackReason) {
  PlanFault fault;
  ASSERT_TRUE(fault.trySet(static_cast<PlanErrorCode>(9998), "unknown"));
  EXPECT_EQ(fault.reason(), "未知规划错误");
  EXPECT_EQ(fault.label(), "GP9998");
}

}  // namespace
