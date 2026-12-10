#pragma once

#include <cstddef>
#include <string>
#include <vector>

#include "local_decision/local_decision_types.hpp"

namespace local_decision {
namespace simulation {

enum class TerminalType { GOAL_REACHED, EXPECTED_STOP };

enum class RunnerState {
  LOAD_SCENE,
  WAIT_FIRST_PLAN,
  RUNNING,
  SETTLING,
  FINISHED
};

struct Scenario {
  std::string name;
  std::string scenario_id;
  std::string task_id;
  std::string global_path_id;
  VehicleState initial_vehicle;
  GlobalPath global_path;
  RoadWidthContext road_width;
  ObstacleMapContext obstacle_map;
  std::vector<ObstacleInfo> obstacles;
  bool expected_is_narrow = true;
  NarrowReason expected_narrow_reason = NarrowReason::UNKNOWN_NARROW;
  bool expected_passable = true;
  TerminalType terminal_type = TerminalType::GOAL_REACHED;
  double timeout_sec = 120.0;
  double goal_tolerance = 0.7;
  double stop_speed_tolerance = 0.05;
};

struct ScenarioRunnerConfig {
  int completion_confirm_frames = 3;
  int stopped_confirm_frames = 10;
  double settling_sec = 1.0;
  bool loop = false;
};

class ScenarioRunner {
 public:
  ScenarioRunner(std::vector<Scenario> scenarios,
                 ScenarioRunnerConfig config = ScenarioRunnerConfig());

  void Tick(double now);
  void OnPlannerStatus(const LocalPlannerStatus& status, double goal_distance,
                       double vehicle_speed, double now);

  const Scenario* current() const;
  RunnerState state() const { return state_; }
  size_t index() const { return index_; }
  bool scene_changed() const { return scene_changed_; }
  void acknowledge_scene_change() { scene_changed_ = false; }
  bool last_scene_passed() const { return last_scene_passed_; }
  const std::string& last_result() const { return last_result_; }

 private:
  bool StatusMatchesCurrent(const LocalPlannerStatus& status) const;
  void BeginCurrent(double now);
  void CompleteCurrent(bool passed, const std::string& result, double now);
  void Advance(double now);

  std::vector<Scenario> scenarios_;
  ScenarioRunnerConfig config_;
  RunnerState state_ = RunnerState::LOAD_SCENE;
  size_t index_ = 0;
  double scene_start_time_ = 0.0;
  double settling_start_time_ = 0.0;
  int terminal_confirm_count_ = 0;
  bool saw_current_non_completed_status_ = false;
  bool scene_changed_ = false;
  bool last_scene_passed_ = false;
  std::string last_result_;
};

std::vector<Scenario> BuildNarrowChannelScenarios();
const char* ToString(RunnerState state);

}  // namespace simulation
}  // namespace local_decision
