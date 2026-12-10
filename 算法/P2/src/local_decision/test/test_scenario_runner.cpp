#include <gtest/gtest.h>

#include "local_decision/narrow_passage_detector.hpp"
#include "local_decision/simulation/narrow_channel_simulation.hpp"

namespace local_decision {
namespace simulation {
namespace {

Scenario MakeTestScenario(const std::string& suffix,
                          TerminalType terminal = TerminalType::GOAL_REACHED) {
  Scenario scenario;
  scenario.name = suffix;
  scenario.scenario_id = suffix;
  scenario.task_id = "task_" + suffix;
  scenario.global_path_id = "path_" + suffix;
  scenario.terminal_type = terminal;
  scenario.timeout_sec = 10.0;
  scenario.goal_tolerance = 0.5;
  return scenario;
}

LocalPlannerStatus StatusFor(const Scenario& scenario, bool completed) {
  LocalPlannerStatus status;
  status.task_id = scenario.task_id;
  status.global_path_id = scenario.global_path_id;
  status.planner_status = completed ? PlannerStatus::PLANNER_SUCCESS
                                    : PlannerStatus::PLANNER_RUNNING;
  status.planning_completed = completed;
  return status;
}

TEST(ScenarioRunnerTest, RequiresCurrentNonCompletedStatusBeforeCompletion) {
  Scenario first = MakeTestScenario("first");
  Scenario second = MakeTestScenario("second");
  ScenarioRunnerConfig config;
  config.completion_confirm_frames = 2;
  config.settling_sec = 0.5;
  ScenarioRunner runner({first, second}, config);
  runner.Tick(0.0);
  EXPECT_EQ(RunnerState::WAIT_FIRST_PLAN, runner.state());

  LocalPlannerStatus completed = StatusFor(first, true);
  runner.OnPlannerStatus(completed, 0.1, 0.0, 0.1);
  runner.OnPlannerStatus(completed, 0.1, 0.0, 0.2);
  EXPECT_EQ(RunnerState::WAIT_FIRST_PLAN, runner.state());

  runner.OnPlannerStatus(StatusFor(first, false), 2.0, 0.2, 0.3);
  EXPECT_EQ(RunnerState::RUNNING, runner.state());
  runner.OnPlannerStatus(completed, 0.1, 0.0, 0.4);
  runner.OnPlannerStatus(completed, 0.1, 0.0, 0.5);
  EXPECT_EQ(RunnerState::SETTLING, runner.state());
  EXPECT_TRUE(runner.last_scene_passed());

  runner.Tick(1.1);
  EXPECT_EQ(1u, runner.index());
  EXPECT_EQ(RunnerState::WAIT_FIRST_PLAN, runner.state());
}

TEST(ScenarioRunnerTest, IgnoresStatusFromPreviousTask) {
  Scenario current = MakeTestScenario("current");
  ScenarioRunner runner({current});
  runner.Tick(0.0);
  LocalPlannerStatus stale = StatusFor(MakeTestScenario("old"), false);
  runner.OnPlannerStatus(stale, 0.0, 0.0, 0.1);
  EXPECT_EQ(RunnerState::WAIT_FIRST_PLAN, runner.state());
}

TEST(ScenarioRunnerTest, ExpectedStopUsesBlockedAndLowSpeed) {
  Scenario blocked = MakeTestScenario("blocked", TerminalType::EXPECTED_STOP);
  ScenarioRunnerConfig config;
  config.stopped_confirm_frames = 2;
  ScenarioRunner runner({blocked}, config);
  runner.Tick(0.0);
  LocalPlannerStatus status = StatusFor(blocked, false);
  runner.OnPlannerStatus(status, 5.0, 0.2, 0.1);
  status.planner_status = PlannerStatus::PLANNER_BLOCKED;
  status.reference_line_blocked = true;
  runner.OnPlannerStatus(status, 5.0, 0.0, 0.2);
  runner.OnPlannerStatus(status, 5.0, 0.0, 0.3);
  EXPECT_EQ(RunnerState::SETTLING, runner.state());
  EXPECT_TRUE(runner.last_scene_passed());
}

TEST(NarrowChannelScenarioTest, AllStaticScenariosMatchExpectedDetection) {
  const std::vector<Scenario> scenarios = BuildNarrowChannelScenarios();
  ASSERT_EQ(11u, scenarios.size());

  NarrowPassageDetectorConfig config;
  config.lookahead_distance = 35.0;
  config.enter_confirm_frames = 1;
  config.exit_confirm_frames = 1;

  for (const auto& scenario : scenarios) {
    SCOPED_TRACE(scenario.scenario_id);
    for (const auto& cell : scenario.obstacle_map.occupied_cells)
      EXPECT_FALSE(cell.dynamic);
    for (const auto& obstacle : scenario.obstacles)
      EXPECT_FALSE(obstacle.is_dynamic);

    LocalRouteContext route;
    route.global_path_id = scenario.global_path_id;
    route.matched_s = 0.0;
    route.local_reference_points = scenario.global_path.global_path_points;
    route.look_forward_distance = 35.0;
    route.on_global_path = true;
    route.path_match_valid = true;

    SliceBasedNarrowPassageDetector detector(config);
    const NarrowPassageInfo result = detector.Detect(
        scenario.initial_vehicle, route, scenario.road_width,
        MapElementContext(), scenario.obstacle_map);
    EXPECT_EQ(scenario.expected_is_narrow, result.is_narrow_passage);
    EXPECT_EQ(scenario.expected_narrow_reason, result.narrow_reason);
    EXPECT_EQ(scenario.expected_passable, result.passable);
  }
}

TEST(NarrowChannelScenarioTest, ScenarioOrderAndBlockedTerminalAreStable) {
  const std::vector<Scenario> scenarios = BuildNarrowChannelScenarios();
  ASSERT_EQ(11u, scenarios.size());
  EXPECT_EQ("s01_straight_narrow_road", scenarios[0].scenario_id);
  EXPECT_EQ("s02_straight_edge_barriers", scenarios[1].scenario_id);
  EXPECT_EQ("s03_s_curve_narrow_road", scenarios[2].scenario_id);
  EXPECT_EQ("s04_s_curve_edge_barriers", scenarios[3].scenario_id);
  EXPECT_TRUE(scenarios[2].expected_is_narrow);
  EXPECT_DOUBLE_EQ(3.0, scenarios[2].road_width.available_drivable_width);
  EXPECT_TRUE(scenarios[3].expected_is_narrow);
  EXPECT_DOUBLE_EQ(2.6, scenarios[3].road_width.available_drivable_width);
  EXPECT_EQ("s05_straight_scattered", scenarios[4].scenario_id);
  EXPECT_EQ("s06_barriers_shifted_left", scenarios[5].scenario_id);
  EXPECT_EQ("s07_barriers_shifted_right", scenarios[6].scenario_id);
  EXPECT_EQ("s08_barriers_left_then_right", scenarios[7].scenario_id);
  EXPECT_EQ("s09_left_side_barriers", scenarios[8].scenario_id);
  EXPECT_EQ("s10_internal_obstacle", scenarios[9].scenario_id);
  EXPECT_EQ("s11_blocked", scenarios[10].scenario_id);
  EXPECT_EQ(TerminalType::EXPECTED_STOP, scenarios[10].terminal_type);
  EXPECT_FALSE(scenarios[10].expected_passable);
}

TEST(NarrowChannelScenarioTest,
     ScatteredObstacleGroupsRemainOneLogicalPassageAcrossFrames) {
  const std::vector<Scenario> scenarios = BuildNarrowChannelScenarios();
  ASSERT_GE(scenarios.size(), 5u);
  const Scenario& scenario = scenarios[4];
  ASSERT_EQ("s05_straight_scattered", scenario.scenario_id);

  NarrowPassageDetectorConfig config;
  config.lookahead_distance = 20.0;
  config.enter_confirm_frames = 1;
  config.exit_confirm_frames = 1;

  // These matches represent approaching the first pair, driving inside the
  // second pair, and reaching the third pair. Every frame must retain the
  // third pair in the same physical scattered passage instead of selecting
  // and discarding one short segment at a time.
  const double matched_positions[] = {3.0, 4.5, 8.0, 11.5};
  for (const double matched_s : matched_positions) {
    SCOPED_TRACE(matched_s);
    LocalRouteContext route;
    route.global_path_id = scenario.global_path_id;
    route.matched_s = matched_s;
    route.local_reference_points = scenario.global_path.global_path_points;
    route.look_forward_distance = 20.0;
    route.on_global_path = true;
    route.path_match_valid = true;

    SliceBasedNarrowPassageDetector detector(config);
    const NarrowPassageInfo result = detector.Detect(
        scenario.initial_vehicle, route, scenario.road_width,
        MapElementContext(), scenario.obstacle_map);
    EXPECT_TRUE(result.is_narrow_passage);
    EXPECT_EQ(NarrowReason::SCATTERED_OBSTACLE_NARROW,
              result.narrow_reason);
    // The first normal/polygon intersection depends on the 0.2 m slice phase.
    EXPECT_LE(result.narrow_start_s, 7.0 + config.slice_resolution + 1e-6);
    EXPECT_GE(result.narrow_end_s, 13.4);
    ASSERT_FALSE(result.channel_profile_s.empty());
    EXPECT_GE(result.channel_profile_s.back(), 13.4);
  }

  // At the third pair the second pair is behind matched_s but still beneath
  // the vehicle body. Its profile must remain until the rear has cleared it.
  LocalRouteContext at_third;
  at_third.global_path_id = scenario.global_path_id;
  at_third.matched_s = 13.0;
  at_third.local_reference_points = scenario.global_path.global_path_points;
  at_third.look_forward_distance = 20.0;
  at_third.on_global_path = true;
  at_third.path_match_valid = true;
  SliceBasedNarrowPassageDetector detector(config);
  const NarrowPassageInfo at_third_result = detector.Detect(
      scenario.initial_vehicle, at_third, scenario.road_width,
      MapElementContext(), scenario.obstacle_map);
  ASSERT_FALSE(at_third_result.channel_profile_s.empty());
  EXPECT_LE(at_third_result.channel_profile_s.front(), 10.8);
  EXPECT_GE(at_third_result.channel_profile_s.back(), 13.4);

  // The logical passage must also expose one connected planning boundary.
  // Samples in the real spaces between obstacle pairs must retain the
  // interpolated inner corridor instead of reopening to the 6 m road width.
  LocalRouteContext connected_route = at_third;
  connected_route.matched_s = 3.0;
  SliceBasedNarrowPassageDetector connected_detector(config);
  const NarrowPassageInfo connected = connected_detector.Detect(
      scenario.initial_vehicle, connected_route, scenario.road_width,
      MapElementContext(), scenario.obstacle_map);
  const auto expect_connected_at = [&](double query_s) {
    ASSERT_FALSE(connected.channel_profile_s.empty());
    size_t closest = 0;
    for (size_t i = 1; i < connected.channel_profile_s.size(); ++i) {
      if (std::abs(connected.channel_profile_s[i] - query_s) <
          std::abs(connected.channel_profile_s[closest] - query_s)) {
        closest = i;
      }
    }
    EXPECT_LT(connected.channel_profile_left_width[closest], 2.0);
    EXPECT_LT(connected.channel_profile_right_width[closest], 2.0);
    EXPECT_LT(connected.channel_profile_available_width[closest], 4.0);
  };
  expect_connected_at(8.8);
  expect_connected_at(11.5);

  // Rectangle end slices may constrain only one side. They must not produce
  // a saw-tooth planning boundary between adjacent profile samples.
  for (size_t i = 1; i < connected.channel_profile_s.size(); ++i) {
    if (connected.channel_profile_s[i] < connected.narrow_start_s + 0.2 ||
        connected.channel_profile_s[i] > connected.narrow_end_s - 0.2) {
      continue;
    }
    EXPECT_LT(std::abs(connected.channel_profile_left_width[i] -
                       connected.channel_profile_left_width[i - 1]),
              0.20);
    EXPECT_LT(std::abs(connected.channel_profile_right_width[i] -
                       connected.channel_profile_right_width[i - 1]),
              0.20);
  }
}

TEST(NarrowChannelScenarioTest,
     ShiftedCorridorsExposeCandidateBeforePublishingEntryConnection) {
  const auto scenarios = BuildNarrowChannelScenarios();
  ASSERT_GE(scenarios.size(), 7u);
  for (size_t i : {5u, 6u}) {
    NarrowPassageDetectorConfig config;
    config.lookahead_distance = 35.0;
    config.enter_confirm_frames = 1;
    LocalRouteContext route;
    route.global_path_id = scenarios[i].global_path_id;
    route.path_match_valid = true;
    route.local_reference_points = scenarios[i].global_path.global_path_points;
    SliceBasedNarrowPassageDetector detector(config);
    const auto result = detector.Detect(scenarios[i].initial_vehicle,
        route, scenarios[i].road_width, MapElementContext(),
        scenarios[i].obstacle_map);
    EXPECT_TRUE(result.is_narrow_passage);
    EXPECT_TRUE(result.entry_center_valid);
    EXPECT_FALSE(result.entry_path_ready);
    EXPECT_TRUE(result.generated_centerline.empty());
    EXPECT_GT(result.available_width, 0.0);
  }
}

TEST(NarrowChannelScenarioTest,
     SymmetricCorridorKeepsWideRoadBoundaryBeforePhysicalEntry) {
  const std::vector<Scenario> scenarios = BuildNarrowChannelScenarios();
  ASSERT_GE(scenarios.size(), 2u);
  const Scenario& scenario = scenarios[1];
  ASSERT_EQ("s02_straight_edge_barriers", scenario.scenario_id);

  NarrowPassageDetectorConfig config;
  config.lookahead_distance = 35.0;
  config.enter_confirm_frames = 1;
  config.exit_confirm_frames = 1;
  LocalRouteContext route;
  route.global_path_id = scenario.global_path_id;
  route.matched_s = 0.0;
  route.local_reference_points = scenario.global_path.global_path_points;
  route.look_forward_distance = 35.0;
  route.on_global_path = true;
  route.path_match_valid = true;

  SliceBasedNarrowPassageDetector detector(config);
  const NarrowPassageInfo result = detector.Detect(
      scenario.initial_vehicle, route, scenario.road_width,
      MapElementContext(), scenario.obstacle_map);
  ASSERT_TRUE(result.is_narrow_passage);
  ASSERT_EQ(result.channel_profile_s.size(),
            result.channel_profile_left_width.size());
  ASSERT_EQ(result.channel_profile_s.size(),
            result.channel_profile_right_width.size());

  bool checked_wide_approach = false;
  bool checked_physical_corridor = false;
  for (size_t i = 0; i < result.channel_profile_s.size(); ++i) {
    if (result.channel_profile_s[i] < result.narrow_start_s - 0.2) {
      EXPECT_NEAR(scenario.road_width.left_available_width,
                  result.channel_profile_left_width[i], 1.0e-6);
      EXPECT_NEAR(scenario.road_width.right_available_width,
                  result.channel_profile_right_width[i], 1.0e-6);
      checked_wide_approach = true;
    } else if (result.channel_profile_s[i] >= result.narrow_start_s &&
               result.channel_profile_s[i] <= result.narrow_end_s) {
      EXPECT_LT(result.channel_profile_left_width[i],
                scenario.road_width.left_available_width);
      EXPECT_LT(result.channel_profile_right_width[i],
                scenario.road_width.right_available_width);
      checked_physical_corridor = true;
      break;
    }
  }
  EXPECT_TRUE(checked_wide_approach);
  EXPECT_TRUE(checked_physical_corridor);
  EXPECT_FALSE(result.entry_path_ready);
  EXPECT_TRUE(result.generated_centerline.empty());
}

}  // namespace
}  // namespace simulation
}  // namespace local_decision
