#include <module_diagnostics/diagnostic_source.hpp>
#include <module_diagnostics/msg/module_health.hpp>
#include <gtest/gtest.h>
#include <chrono>
#include <atomic>
#include <algorithm>
#include <stdexcept>
#include <thread>

using Health = module_diagnostics::msg::ModuleHealth;
using namespace std::chrono_literals;

class SourceTest : public ::testing::Test {
protected:
  rclcpp::Node::SharedPtr node;
  rclcpp::Subscription<Health>::SharedPtr subscription;
  rclcpp::executors::SingleThreadedExecutor executor;
  std::shared_ptr<et7_diagnostics::Source> source;
  Health latest;
  void SetUp() override {
    node = std::make_shared<rclcpp::Node>("et7_source_test");
    subscription = node->create_subscription<Health>("/diagnostics/module_health", 100,
      [this](Health::ConstSharedPtr value) { latest = *value; });
    executor.add_node(node);
    source = et7_diagnostics::Source::create(*node, "gp", {{"gp", 0.0}});
    ASSERT_TRUE(source);
  }
  void TearDown() override { source.reset(); executor.remove_node(node); }
  bool await(const std::function<bool()> & predicate, double seconds = 5) {
    const auto end = std::chrono::steady_clock::now() + std::chrono::duration<double>(seconds);
    while (std::chrono::steady_clock::now() < end) {
      executor.spin_some();
      if (predicate()) return true;
      std::this_thread::sleep_for(5ms);
    }
    return false;
  }
  size_t active(const std::string & code) {
    size_t count = 0;
    for (const auto & issue : latest.issues) if (issue.active && issue.code == code) ++count;
    return count;
  }
  std::string evidence(const std::string & key) {
    const auto it = std::find(latest.evidence_keys.begin(), latest.evidence_keys.end(), key);
    if (it == latest.evidence_keys.end()) return "";
    return latest.evidence_values[std::distance(latest.evidence_keys.begin(), it)];
  }
};

TEST_F(SourceTest, CompletedPhasesRemainDistinctAndSamePhaseReplacesOnlyItself) {
  const auto first = source->begin("gp", "PLANNING", 1.0);
  source->finish("gp", first, "OK", "PLANNED", "", "", "",
    {{"input_log_section_ns", "123"}, {"request_result", "source-value"}}, true);
  const auto control = source->begin("gp", "CONTROL", 1.0);
  source->finish("gp", control, "OK", "CONTROLLED", "", "", "", {{"value", "456"}}, true);
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence == 2;}));
  EXPECT_EQ(latest.request_result, "CONTROLLED");
  EXPECT_EQ(evidence("completed_phase/PLANNING/call_token"), std::to_string(first));
  EXPECT_EQ(evidence("completed_phase/PLANNING/source/input_log_section_ns"), "123");
  EXPECT_EQ(evidence("completed_phase/PLANNING/request_result"), "PLANNED");
  EXPECT_EQ(evidence("completed_phase/PLANNING/source/request_result"), "source-value");
  const auto first_stamp = evidence("completed_phase/PLANNING/completed_monotonic_ns");
  ASSERT_FALSE(first_stamp.empty());
  EXPECT_LE(std::stoull(first_stamp), latest.published_monotonic_ns);
  const auto next = source->begin("gp", "PLANNING", 1.0);
  source->finish("gp", next, "OK", "PLANNED_AGAIN", "", "", "", {{"new", "789"}}, true);
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence == 3;}));
  EXPECT_EQ(latest.work_started_sequence, 3u);
  EXPECT_EQ(latest.output_sequence, 3u);
  EXPECT_EQ(evidence("completed_phase/CONTROL/call_token"), std::to_string(control));
  EXPECT_EQ(evidence("completed_phase/CONTROL/source/value"), "456");
  EXPECT_EQ(evidence("completed_phase/PLANNING/call_token"), std::to_string(next));
  EXPECT_TRUE(evidence("completed_phase/PLANNING/source/input_log_section_ns").empty());
  EXPECT_EQ(evidence("completed_phase/PLANNING/source/new"), "789");
  EXPECT_GT(std::stoull(evidence("completed_phase/PLANNING/completed_monotonic_ns")), std::stoull(first_stamp));
  EXPECT_TRUE(latest.issues.empty());
}

TEST_F(SourceTest, CompletedPhaseCapacityLossIsExplicitWithoutChangingWorkResults) {
  for (unsigned i = 0; i < 17; ++i) {
    const auto token = source->begin("gp", "PHASE_" + std::to_string(i), 1.0);
    source->finish("gp", token, "OK", "ORIGINAL_RESULT", "", "", "", {}, true);
  }
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence == 17;}));
  EXPECT_EQ(latest.health, "UNKNOWN");
  EXPECT_EQ(latest.output_sequence, 17u);
  EXPECT_EQ(latest.request_result, "ORIGINAL_RESULT");
  EXPECT_EQ(evidence("completed_phase_evidence_dropped"), "1");
  EXPECT_FALSE(evidence("completed_phase/PHASE_15/call_token").empty());
  EXPECT_TRUE(evidence("completed_phase/PHASE_16/call_token").empty());
  EXPECT_FALSE(latest.limitations.empty());
  const auto token = source->begin("gp", "PHASE_0", 1.0);
  source->finish("gp", token, "OK", "NEW_RESULT");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence == 18;}));
  EXPECT_EQ(evidence("completed_phase/PHASE_0/request_result"), "NEW_RESULT");
  EXPECT_EQ(evidence("completed_phase_evidence_dropped"), "1");
  EXPECT_EQ(latest.health, "UNKNOWN");
}

TEST_F(SourceTest, CompletedEvidenceByteBoundaryRetainsIdentifiedOldRecordOnOverflow) {
  const auto first = source->begin("gp", "SAME", 1.0);
  source->finish("gp", first, "OK", "EXACT_LIMIT", "", "", "", {{"blob", std::string(8188, 'a')}});
  const auto second = source->begin("gp", "SAME", 1.0);
  source->finish("gp", second, "OK", "TOO_LARGE", "", "", "", {{"blob", std::string(8189, 'b')}});
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence == 2;}));
  EXPECT_EQ(evidence("completed_phase/SAME/call_token"), std::to_string(first));
  EXPECT_EQ(evidence("completed_phase/SAME/source/blob"), std::string(8188, 'a'));
  EXPECT_EQ(evidence("completed_phase_evidence_dropped"), "1");
  EXPECT_EQ(latest.request_result, "TOO_LARGE");
  EXPECT_EQ(latest.health, "UNKNOWN");
}

TEST_F(SourceTest, CompletedEvidencePairAndMetadataBoundariesAreExplicit) {
  et7_diagnostics::Evidence pairs;
  for (unsigned i = 0; i < 32; ++i) pairs.emplace_back(std::to_string(i), "v");
  const std::string phase(128, 'p'), result(128, 'r');
  auto token = source->begin("gp", phase, 1.0);
  source->finish("gp", token, "OK", result, "", "", "", pairs);
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence == 1;}));
  const auto saved = latest;
  EXPECT_EQ(evidence("completed_phase/" + phase + "/source/31"), "v");
  EXPECT_EQ(evidence("completed_phase_evidence_dropped"), "0");
  pairs.emplace_back("32", "overflow");
  token = source->begin("gp", phase, 1.0);
  source->finish("gp", token, "OK", result, "", "", "", pairs);
  token = source->begin("gp", phase + "p", 1.0);
  source->finish("gp", token, "OK", result);
  token = source->begin("gp", phase, 1.0);
  source->finish("gp", token, "OK", result + "r");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence == 4;}));
  EXPECT_EQ(evidence("completed_phase_evidence_dropped"), "3");
  EXPECT_EQ(evidence("completed_phase/" + phase + "/request_result"), result);
  EXPECT_EQ(evidence("completed_phase/" + phase + "/source/31"), "v");
  EXPECT_EQ(saved.work_completed_sequence, 1u);
  EXPECT_EQ(saved.evidence_keys.size(), saved.evidence_values.size());
  EXPECT_EQ(latest.health, "UNKNOWN");
}

TEST_F(SourceTest, ConcurrentCallsRecoverOnlyTheirOwnTimeout) {
  const auto first = source->begin("gp", "FIRST", .05);
  const auto second = source->begin("gp", "SECOND", .05);
  ASSERT_TRUE(await([&] { return active("WORK_PROGRESS_STALE") == 2; }));
  source->finish("gp", first, "OK", "DONE");
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 1 && active("WORK_PROGRESS_STALE") == 1; }));
  EXPECT_EQ(latest.health, "FAULT");
  source->finish("gp", second, "OK", "DONE");
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 2 && active("WORK_PROGRESS_STALE") == 0; }));
  EXPECT_EQ(latest.health, "UNKNOWN");
  ASSERT_TRUE(await([&] { return latest.health == "OK"; }));
}

TEST_F(SourceTest, ReadOnlyObservationExceptionDoesNotFabricateWorkOrUnwind) {
  const auto token = source->begin("gp", "INITIALIZATION", 0., false);
  source->finish("gp", token, "OK", "INITIALIZED");
  ASSERT_TRUE(await([&] { return latest.health == "OK"; }));
  const auto completed = latest.work_completed_sequence;
  const auto started = latest.work_started_sequence;
  const auto output = latest.output_sequence;
  source->observe([] { throw std::runtime_error("argument construction failed"); });
  ASSERT_TRUE(await([&] { return latest.health == "UNKNOWN"; }));
  EXPECT_EQ(latest.work_completed_sequence, completed);
  EXPECT_EQ(latest.work_started_sequence, started);
  EXPECT_EQ(latest.output_sequence, output);
  EXPECT_TRUE(std::any_of(latest.limitations.begin(), latest.limitations.end(),
    [](const std::string & value) { return value.find("诊断内部异常") != std::string::npos; }));
}

TEST_F(SourceTest, ConcurrentWorkNeverAppearsNewerThanItsSnapshot) {
  std::atomic<bool> stop{false};
  std::vector<std::thread> workers;
  for (int index = 0; index < 8; ++index) {
    workers.emplace_back([&] {
      while (!stop.load()) {
        const auto token = source->begin("gp", "CONCURRENT", 5.0);
        source->finish("gp", token, "OK", "DONE");
        std::this_thread::sleep_for(50us);
      }
    });
  }
  unsigned seen = 0;
  uint64_t previous = 0;
  await([&] {
    if (latest.snapshot_sequence > previous) {
      previous = latest.snapshot_sequence;
      ++seen;
      EXPECT_LE(latest.work_started_monotonic_ns, latest.published_monotonic_ns);
      EXPECT_LE(latest.work_completed_monotonic_ns, latest.published_monotonic_ns);
      EXPECT_EQ(active("WORK_PROGRESS_STALE"), 0u);
    }
    return seen >= 6;
  });
  stop = true;
  for (auto & worker : workers) worker.join();
  EXPECT_GE(seen, 6u);
}

TEST_F(SourceTest, ShortFailureAndOverrunRemainHistorical) {
  auto token = source->begin("gp", "SHORT", .001);
  std::this_thread::sleep_for(5ms);
  source->finish("gp", token, "OK", "REQUEST_FAILED", "GP", "4001", "unreachable");
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 1; }));
  bool request = false, overrun = false;
  for (const auto & issue : latest.issues) {
    EXPECT_FALSE(issue.active);
    request |= issue.code == "4001";
    overrun |= issue.code == "WORK_BUDGET_EXCEEDED";
  }
  EXPECT_TRUE(request); EXPECT_TRUE(overrun);
  EXPECT_NE(latest.health, "FAULT");
}

TEST_F(SourceTest, CompletedFailureAndOverrunKeepOriginalEvidenceAfterLaterSuccess) {
  const auto failed = source->begin("gp", "FIRST", .001);
  std::this_thread::sleep_for(5ms);
  source->finish("gp", failed, "OK", "REQUEST_FAILED", "GP", "4001", "unreachable",
    {{"input_log_section_ns", "4000000"}, {"request_result", "original-input-value"}});
  const auto next = source->begin("gp", "SECOND", 1.0);
  source->finish("gp", next, "OK", "REQUEST_SUCCEEDED", "", "", "",
    {{"input_log_section_ns", "7"}});
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 2; }));
  unsigned found = 0;
  for (const auto & issue : latest.issues) {
    if (issue.code != "4001" && issue.code != "WORK_BUDGET_EXCEEDED") continue;
    ++found;
    EXPECT_FALSE(issue.active);
    for (const auto & pair : et7_diagnostics::Evidence{
        {"source/input_log_section_ns", "4000000"},
        {"source/request_result", "original-input-value"},
        {"request_result", "REQUEST_FAILED"}, {"call_token", std::to_string(failed)}}) {
      const auto it = std::find(issue.evidence_keys.begin(), issue.evidence_keys.end(), pair.first);
      ASSERT_NE(it, issue.evidence_keys.end());
      EXPECT_EQ(issue.evidence_values[std::distance(issue.evidence_keys.begin(), it)], pair.second);
    }
  }
  EXPECT_EQ(found, 2u);
}

TEST_F(SourceTest, UnmeasuredActivePhaseIsUnknownNotAnInventedTimeout) {
  const auto initialized = source->begin("gp", "IDLE", 0, false);
  source->finish("gp", initialized, "OK", "IDLE");
  ASSERT_TRUE(await([&] { return latest.health == "OK"; }));
  const auto task = source->begin("gp", "UNMEASURED_PHASE", 0);
  ASSERT_TRUE(await([&] { return latest.work_started_sequence == 2; }));
  EXPECT_EQ(latest.health, "UNKNOWN");
  EXPECT_EQ(active("WORK_PROGRESS_STALE"), 0u);
  source->finish("gp", task, "OK", "RETURNED");
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 2; }));
}

TEST_F(SourceTest, RealStageProgressKeepsLongLegalWaitAliveButHeartbeatCannot) {
  auto initialized = source->begin("gp", "IDLE", 0, false);
  source->finish("gp", initialized, "OK", "IDLE");
  auto task = source->begin("gp", "LEGAL_WAIT_LOOP", .5);
  std::atomic<bool> stop{false};
  std::thread worker([&] {
    while (!stop.load()) {
      source->phase("gp", task, "LEGAL_WAIT_LOOP", .5);
      std::this_thread::sleep_for(30ms);
    }
  });
  unsigned seen = 0;
  uint64_t previous = 0, task_start = 0;
  await([&] {
    if (latest.snapshot_sequence > previous) {
      previous = latest.snapshot_sequence;
      if (!task_start) task_start = latest.work_started_monotonic_ns;
      EXPECT_EQ(latest.work_started_monotonic_ns, task_start);
      EXPECT_EQ(active("WORK_PROGRESS_STALE"), 0u);
      for (const auto & issue : latest.issues) EXPECT_NE(issue.code, "WORK_BUDGET_EXCEEDED");
      ++seen;
    }
    return seen >= 4;
  });
  stop = true;
  worker.join();
  ASSERT_GE(seen, 4u);  // Total legal wait exceeds its per-progress budget.
  ASSERT_TRUE(await([&] { return active("WORK_PROGRESS_STALE") == 1; }));
  EXPECT_EQ(latest.health, "FAULT");
  source->phase("gp", task, "UNMEASURED_COMPUTATION", 0);
  ASSERT_TRUE(await([&] { return latest.work_phase == "UNMEASURED_COMPUTATION"; }));
  EXPECT_EQ(latest.health, "UNKNOWN");
  EXPECT_EQ(active("WORK_PROGRESS_STALE"), 0u);
  source->finish("gp", task, "OK", "TASK_RETURNED");
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 2; }));
  EXPECT_EQ(latest.health, "UNKNOWN");
  bool retained = false;
  for (const auto & issue : latest.issues) retained |= issue.code == "WORK_PROGRESS_STALE" && !issue.active;
  EXPECT_TRUE(retained);
}

TEST_F(SourceTest, OriginalExceptionPropagatesAndIsRecorded) {
  EXPECT_THROW({
    et7_diagnostics::Work work(source, "gp", "THROW", 1.0);
    throw std::runtime_error("original business failure");
  }, std::runtime_error);
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 1; }));
  ASSERT_FALSE(latest.issues.empty());
  EXPECT_EQ(latest.issues.back().code, "SOURCE_EXCEPTION");
}

TEST_F(SourceTest, ObservationExceptionNeverEscapes) {
  et7_diagnostics::Work work(source, "gp", "OBSERVATION", 1.0);
  EXPECT_NO_THROW(work.observe([] { throw std::runtime_error("observer failure"); }));
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 1; }));
  EXPECT_EQ(latest.health, "UNKNOWN");
  EXPECT_EQ(latest.request_result, "DIAGNOSTIC_OBSERVATION_FAILED");
}

TEST_F(SourceTest, HistoryOverflowCannotClaimCompleteHealth) {
  for (int index = 0; index < 260; ++index) {
    auto token = source->begin("gp", "FAILURE", 0);
    source->finish("gp", token, "OK", "REQUEST_FAILED", "GP", "4001", "off graph");
  }
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 260; }));
  EXPECT_EQ(latest.health, "UNKNOWN");
  EXPECT_EQ(latest.issues.size(), 256u);
}

TEST_F(SourceTest, HealthyRecheckedConditionClearsFaultAndKeepsRequestHistory) {
  auto token = source->begin("gp", "COMPUTE", 1);
  source->finish("gp", token, "FAULT", "FAILED", "LP", "100", "compute failure", {}, false, "compute");
  ASSERT_TRUE(await([&] { return active("100") == 1; }));
  token = source->begin("gp", "COMPUTE", 1);
  source->finish("gp", token, "UNKNOWN", "UNMAPPED", "LP", "", "", {}, false, "compute");
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 2; }));
  EXPECT_EQ(active("100"), 1u);
  token = source->begin("gp", "COMPUTE", 1);
  source->finish("gp", token, "OK", "CONTROLLED_STOP", "LP", "4", "obstacle stop", {}, false, "compute");
  ASSERT_TRUE(await([&] { return latest.work_completed_sequence == 3; }));
  EXPECT_EQ(active("100"), 0u);
  EXPECT_EQ(active("4"), 0u);
  ASSERT_TRUE(await([&] { return latest.health == "OK"; }));
}

TEST_F(SourceTest, InputConditionsDoNotInventProgressOrClearOtherInputs) {
  const auto token = source->begin("gp", "CALL", 1);
  source->finish("gp", token, "OK", "RETURNED");
  ASSERT_TRUE(await([&] { return latest.health == "OK"; }));
  const auto completed = latest.work_completed_sequence;
  const auto output = latest.output_sequence;
  source->condition("gp", "planning", false, "LP", "NON_FINITE_PLANNING_INPUT", "bad input",
                    {{"source_stamp_sec", "17"}});
  source->condition("gp", "control", false, "LP", "NON_FINITE_DECIDER_INPUT", "bad input");
  ASSERT_TRUE(await([&] { return active("NON_FINITE_PLANNING_INPUT") == 1 && active("NON_FINITE_DECIDER_INPUT") == 1; }));
  EXPECT_EQ(latest.health, "DEGRADED");
  EXPECT_EQ(latest.work_completed_sequence, completed);
  EXPECT_EQ(latest.output_sequence, output);
  source->condition("gp", "planning", true, "LP", "NON_FINITE_PLANNING_INPUT", "");
  ASSERT_TRUE(await([&] { return active("NON_FINITE_PLANNING_INPUT") == 0; }));
  EXPECT_EQ(active("NON_FINITE_DECIDER_INPUT"), 1u);
  EXPECT_EQ(latest.health, "DEGRADED");
  source->condition("gp", "control", true, "LP", "NON_FINITE_DECIDER_INPUT", "");
  ASSERT_TRUE(await([&] { return active("NON_FINITE_DECIDER_INPUT") == 0; }));
  EXPECT_EQ(latest.health, "UNKNOWN");
  ASSERT_TRUE(await([&] { return latest.health == "OK"; }));
  EXPECT_EQ(latest.work_completed_sequence, completed);
  EXPECT_EQ(latest.issues.size(), 2u);
  for (const auto & issue : latest.issues) {
    EXPECT_NE(std::find(issue.evidence_keys.begin(), issue.evidence_keys.end(), "last_rechecked_monotonic_ns"), issue.evidence_keys.end());
    EXPECT_NE(std::find(issue.evidence_keys.begin(), issue.evidence_keys.end(), "recovered_monotonic_ns"), issue.evidence_keys.end());
    if (issue.code == "NON_FINITE_PLANNING_INPUT") {
      auto found = std::find(issue.evidence_keys.begin(), issue.evidence_keys.end(), "source_stamp_sec");
      ASSERT_NE(found, issue.evidence_keys.end());
      EXPECT_EQ(issue.evidence_values[std::distance(issue.evidence_keys.begin(), found)], "17");
    }
  }
}

TEST_F(SourceTest, BetweenSnapshotConditionReplacementsKeepInputEvidence) {
  source->condition("gp", "input", false, "LP", "FIRST", "first bad input", {{"sample", "1"}});
  source->condition("gp", "input", false, "LP", "SECOND", "second bad input", {{"sample", "2"}});
  source->condition("gp", "input", true, "LP", "SECOND", "");
  ASSERT_TRUE(await([&] { return latest.issues.size() == 2; }));
  for (const auto & issue : latest.issues) {
    EXPECT_FALSE(issue.active);
    auto found = std::find(issue.evidence_keys.begin(), issue.evidence_keys.end(), "sample");
    ASSERT_NE(found, issue.evidence_keys.end());
    EXPECT_EQ(issue.evidence_values[std::distance(issue.evidence_keys.begin(), found)], issue.code == "FIRST" ? "1" : "2");
    const auto event = issue.code == "FIRST" ? "superseded_monotonic_ns" : "recovered_monotonic_ns";
    EXPECT_NE(std::find(issue.evidence_keys.begin(), issue.evidence_keys.end(), event), issue.evidence_keys.end());
  }
  EXPECT_EQ(latest.work_started_sequence, 0u);
  EXPECT_EQ(latest.work_completed_sequence, 0u);
  EXPECT_EQ(latest.health, "UNKNOWN");
}

TEST_F(SourceTest, WholeBudgetMakesZeroBudgetStagesAssessableWithoutResettingDeadline) {
  const auto seed=source->begin("gp","INITIALIZATION",1.0);
  source->finish("gp",seed,"OK","READY");
  ASSERT_TRUE(await([&] {return latest.health=="OK";}));
  const auto whole=source->begin("gp","CONTROL_CYCLE",0.0,true,10.0);
  source->phase("gp",whole,"WAIT_RESULT",0.0);
  ASSERT_TRUE(await([&] {return latest.work_started_sequence==2;}));
  EXPECT_EQ(latest.health,"OK");
  EXPECT_EQ(evidence("call/2/whole_budget_ns"),"10000000000");
  EXPECT_EQ(evidence("call/2/stage_budget_ns"),"0");
  source->finish("gp",whole,"OK","RETURNED");
  const auto unmeasured=source->begin("gp","UNMEASURED",0.0);
  ASSERT_TRUE(await([&] {return latest.work_started_sequence==3;}));
  EXPECT_EQ(latest.health,"UNKNOWN");
  EXPECT_EQ(active("WORK_PROGRESS_STALE"),0u);
  source->finish("gp",unmeasured,"UNKNOWN","RETURNED");
}

TEST_F(SourceTest, WholeTimeoutSurvivesStageProgressAndOtherTokenCompletion) {
  const auto parent=source->begin("gp","SERVICE_RESPONSE",10.5);
  const auto child=source->begin("gp","CONTROL_CYCLE",0.0,true,.1);
  ASSERT_TRUE(await([&] {return active("WORK_PROGRESS_STALE")==1;}));
  auto expired=[&] {
    return std::any_of(latest.issues.begin(),latest.issues.end(),[](const auto & i) {
      return i.active && i.scope=="gp/whole_call/2";
    });
  };
  ASSERT_TRUE(expired());
  source->phase("gp",child,"NEXT_FAST_STAGE",0.0);
  source->finish("gp",parent,"OK","DEPENDENCY_RETURNED");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==1 && latest.work_phase=="NEXT_FAST_STAGE";}));
  EXPECT_TRUE(expired());
  EXPECT_EQ(latest.health,"FAULT");
  source->finish("gp",child,"OK","ORIGINAL_RESULT");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==2;}));
  EXPECT_EQ(active("WORK_PROGRESS_STALE"),0u);
  EXPECT_TRUE(std::any_of(latest.issues.begin(),latest.issues.end(),[](const auto & i) {
    return !i.active && i.code=="WORK_BUDGET_EXCEEDED" && i.scope.find("WHOLE_WORK/")!=std::string::npos;
  }));
}

TEST_F(SourceTest, WholeCompletionDetectsOverrunEvenAfterShortFinalStage) {
  et7_diagnostics::Work work(source,"gp","CONTROL_CYCLE",0.0,true,.001);
  std::this_thread::sleep_for(5ms);
  work.phase("OTHER_STAGE",0.0);
  work.phase("CONTROL_CYCLE",0.0);
  work.complete("OK","ORIGINAL_RETURN");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==1;}));
  EXPECT_EQ(evidence("completed_phase/CONTROL_CYCLE/whole_budget_ns"),"1000000");
  EXPECT_EQ(latest.request_result,"ORIGINAL_RETURN");
  EXPECT_TRUE(std::any_of(latest.issues.begin(),latest.issues.end(),[](const auto & i) {
    return !i.active && i.code=="WORK_BUDGET_EXCEEDED" && i.scope=="gp/WHOLE_WORK/CONTROL_CYCLE/1";
  }));
}

TEST_F(SourceTest, ParentStageSwitchUsesActualWaitBudgetNotTaskAgeOrChildCycleBudget) {
  const auto parent=source->begin("gp","LOCAL_PROCESSING",2.0);
  source->phase("gp",parent,"TF_WAIT",2.5);
  std::this_thread::sleep_for(2100ms);
  executor.spin_some();
  EXPECT_EQ(active("WORK_PROGRESS_STALE"),0u);
  source->phase("gp",parent,"SERVICE_RESPONSE",10.5);
  std::this_thread::sleep_for(1600ms);
  ASSERT_TRUE(await([&] {return latest.work_phase=="SERVICE_RESPONSE";}));
  EXPECT_EQ(active("WORK_PROGRESS_STALE"),0u);
  EXPECT_EQ(evidence("call/1/stage_budget_ns"),"10500000000");
  source->phase("gp",parent,"LEGAL_WAIT_LOOP",.5);
  ASSERT_TRUE(await([&] {return active("WORK_PROGRESS_STALE")==1;}));
  source->phase("gp",parent,"LOCAL_PROCESSING",2.0);
  ASSERT_TRUE(await([&] {return latest.work_phase=="LOCAL_PROCESSING";}));
  EXPECT_EQ(active("WORK_PROGRESS_STALE"),0u);
  source->finish("gp",parent,"OK","TASK_EXECUTION_RETURNED");
}

TEST_F(SourceTest, InvalidWholeBudgetDoesNotCreateAHealthyCall) {
  EXPECT_EQ(source->begin("gp","INVALID",1.0,true,-1.0),0u);
  ASSERT_TRUE(await([&] {return !latest.limitations.empty();}));
  EXPECT_EQ(latest.health,"UNKNOWN");
  EXPECT_EQ(latest.work_started_sequence,0u);
}

TEST_F(SourceTest, CallScopedTfConditionCannotBeRecoveredByOtherCallOrPhase) {
  et7_diagnostics::Work seed(source,"gp","INITIALIZATION",2.0);
  seed.complete("OK","READY");
  et7_diagnostics::Work first(source,"gp","TF_WAIT",2.5);
  et7_diagnostics::Work second(source,"gp","TF_WAIT",2.5);
  first.call_condition("tf_input",false,"MB","TF_UNAVAILABLE","original failure");
  second.call_condition("tf_input",false,"MB","TF_UNAVAILABLE","other original failure");
  ASSERT_TRUE(await([&] {return active("TF_UNAVAILABLE")==2;}));
  EXPECT_EQ(latest.health,"DEGRADED");
  first.phase("LEGAL_TF_UNAVAILABLE_LOOP",.5);
  second.phase("LEGAL_TF_UNAVAILABLE_LOOP",.5);
  const auto previous=latest.snapshot_sequence;
  ASSERT_TRUE(await([&] {
    first.phase("LEGAL_TF_UNAVAILABLE_LOOP",.5);
    second.phase("LEGAL_TF_UNAVAILABLE_LOOP",.5);
    return latest.snapshot_sequence>previous;
  }));
  EXPECT_EQ(latest.health,"DEGRADED");
  EXPECT_EQ(active("TF_UNAVAILABLE"),2u);
  first.call_condition("tf_input",true,"MB","TF_UNAVAILABLE","original transform succeeded");
  first.complete("OK","FIRST_RETURNED");
  second.phase("LOCAL_PROCESSING",2.0);
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==2;}));
  EXPECT_EQ(active("TF_UNAVAILABLE"),1u);
  second.complete("OK","SECOND_CANCELED");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==3;}));
  EXPECT_EQ(active("TF_UNAVAILABLE"),0u);
  unsigned recovered=0,ended=0;
  for (const auto & issue:latest.issues) if (issue.code=="TF_UNAVAILABLE") {
    EXPECT_FALSE(issue.active);
    recovered+=std::find(issue.evidence_keys.begin(),issue.evidence_keys.end(),"recovered_monotonic_ns")!=issue.evidence_keys.end();
    ended+=std::find(issue.evidence_keys.begin(),issue.evidence_keys.end(),"work_ended_monotonic_ns")!=issue.evidence_keys.end();
  }
  EXPECT_EQ(recovered,1u); EXPECT_EQ(ended,1u);
}

TEST_F(SourceTest, ExceptionEndsOnlyItsCallDependencyWithoutClaimingRecovery) {
  try {
    et7_diagnostics::Work call(source,"gp","TF_WAIT",2.5);
    call.call_condition("tf_input",false,"MB","TF_UNAVAILABLE","original failure");
    throw std::runtime_error("original");
  } catch (const std::runtime_error & e) {EXPECT_EQ(std::string(e.what()),"original");}
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==1;}));
  EXPECT_EQ(active("TF_UNAVAILABLE"),0u);
  bool observed=false;
  for (const auto & issue:latest.issues) if (issue.code=="TF_UNAVAILABLE") {
    observed=true;
    EXPECT_NE(std::find(issue.evidence_keys.begin(),issue.evidence_keys.end(),"work_ended_monotonic_ns"),issue.evidence_keys.end());
    EXPECT_EQ(std::find(issue.evidence_keys.begin(),issue.evidence_keys.end(),"recovered_monotonic_ns"),issue.evidence_keys.end());
  }
  EXPECT_TRUE(observed);
}

TEST_F(SourceTest, CallScopedConditionDoesNotOwnLegacyConditionNamespace) {
  source->condition("gp","work/1/tf_input",false,"MB","TF_UNAVAILABLE","persistent legacy condition");
  et7_diagnostics::Work call(source,"gp","TF_WAIT",2.5);
  call.call_condition("tf_input",false,"MB","TF_UNAVAILABLE","call condition");
  ASSERT_TRUE(await([&] {return active("TF_UNAVAILABLE")==2;}));
  call.complete("OK","CALL_ENDED");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==1;}));
  EXPECT_EQ(active("TF_UNAVAILABLE"),1u);
  source->condition("gp","work/1/tf_input",true,"MB","TF_UNAVAILABLE","actual legacy recovery");
  ASSERT_TRUE(await([&] {return active("TF_UNAVAILABLE")==0;}));
}

TEST_F(SourceTest, InputCoverageCannotHideFaultOrPreventActualOutputRecovery) {
  et7_diagnostics::Work first(source,"gp","PLANNING",1.);
  first.condition("planning_age",false,"HEALTH","INPUT_OBSERVATION_UNAVAILABLE","no comparable clock");
  first.complete("FAULT","RETURNED","LP","NON_FINITE_OUTPUT","actual bad output",{},true,"finite_output");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==1;}));
  EXPECT_EQ(latest.health,"FAULT");
  et7_diagnostics::Work second(source,"gp","PLANNING",1.);
  second.complete("OK","RETURNED","LP","","",{},true,"finite_output");
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==2;}));
  EXPECT_EQ(active("NON_FINITE_OUTPUT"),0u);
  EXPECT_EQ(active("INPUT_OBSERVATION_UNAVAILABLE"),1u);
  EXPECT_EQ(latest.health,"UNKNOWN");
  et7_diagnostics::Work missing(source,"gp","PLANNING",1.);
  missing.observation_failed();
  // Failure recording itself must not end or shorten original work.
  EXPECT_EQ(latest.work_completed_sequence,2u);
  missing.complete("OK","ACTUAL_END", "", "", "", {}, true);
  ASSERT_TRUE(await([&] {return latest.work_completed_sequence==3;}));
  EXPECT_EQ(latest.output_sequence,3u);
  source->condition("gp","planning_age",true,"HEALTH","INPUT_OBSERVATION_UNAVAILABLE","clock restored");
  const auto stamp=latest.published_monotonic_ns;
  ASSERT_TRUE(await([&] {return latest.published_monotonic_ns-stamp>=2200000000ULL;}));
  EXPECT_EQ(latest.health,"UNKNOWN");
  EXPECT_NE(std::find(latest.limitations.begin(),latest.limitations.end(),
    "诊断内部异常；重启前UNKNOWN"),latest.limitations.end());
}

int main(int argc, char ** argv) {
  ::testing::InitGoogleTest(&argc, argv);
  rclcpp::init(argc, argv);
  const auto result = RUN_ALL_TESTS();
  rclcpp::shutdown();
  return result;
}
