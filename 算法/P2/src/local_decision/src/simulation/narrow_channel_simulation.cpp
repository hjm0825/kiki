#include "local_decision/simulation/narrow_channel_simulation.hpp"

#include <algorithm>
#include <cmath>
#include <utility>

namespace local_decision {
namespace simulation {
namespace {

constexpr double kPi = 3.14159265358979323846;

PathPoint Interpolate(const GlobalPath& path, double query_s) {
  if (path.global_path_points.empty()) return PathPoint();
  const auto& points = path.global_path_points;
  if (query_s <= points.front().s) return points.front();
  if (query_s >= points.back().s) return points.back();
  for (size_t i = 1; i < points.size(); ++i) {
    if (points[i].s < query_s) continue;
    const PathPoint& a = points[i - 1];
    const PathPoint& b = points[i];
    const double ds = std::max(1.0e-9, b.s - a.s);
    const double ratio = (query_s - a.s) / ds;
    PathPoint result;
    result.x = a.x + ratio * (b.x - a.x);
    result.y = a.y + ratio * (b.y - a.y);
    result.yaw = std::atan2(b.y - a.y, b.x - a.x);
    result.s = query_s;
    result.velocity = a.velocity + ratio * (b.velocity - a.velocity);
    return result;
  }
  return points.back();
}

GlobalPath MakePath(const std::string& id, const std::string& task,
                    bool s_curve, double length, double speed) {
  GlobalPath path;
  path.global_path_id = id;
  path.task_id = task;
  path.mission_id = "narrow_channel_closed_loop";
  path.header.frame_id = "map";
  path.header.source = "narrow_channel_closed_loop_test";
  double accumulated_s = 0.0;
  double previous_x = 0.0;
  double previous_y = 0.0;
  bool first = true;
  for (double x = 0.0; x <= length + 1.0e-6; x += 0.5) {
    const double phase = 2.0 * kPi * x / length;
    const double y = s_curve ? 1.8 * std::sin(phase) : 0.0;
    const double derivative =
        s_curve ? 1.8 * (2.0 * kPi / length) * std::cos(phase) : 0.0;
    if (!first) accumulated_s += std::hypot(x - previous_x, y - previous_y);
    PathPoint point;
    point.x = x;
    point.y = y;
    point.yaw = std::atan2(derivative, 1.0);
    point.s = accumulated_s;
    point.velocity = speed;
    path.global_path_points.push_back(point);
    previous_x = x;
    previous_y = y;
    first = false;
  }
  const PathPoint& start = path.global_path_points.front();
  const PathPoint& goal = path.global_path_points.back();
  path.start_pose.x = start.x;
  path.start_pose.y = start.y;
  path.start_pose.yaw = start.yaw;
  path.goal_pose.x = goal.x;
  path.goal_pose.y = goal.y;
  path.goal_pose.yaw = goal.yaw;
  path.total_length = goal.s;
  path.remaining_length = goal.s;
  path.path_valid = true;
  return path;
}

void AddCell(ObstacleMapContext* map, const GlobalPath& path, double s,
             double lateral) {
  const PathPoint point = Interpolate(path, s);
  ObstacleMapCell cell;
  cell.x = point.x - std::sin(point.yaw) * lateral;
  cell.y = point.y + std::cos(point.yaw) * lateral;
  cell.has_world_position = true;
  cell.occupied = true;
  cell.dynamic = false;
  cell.occupancy_probability = 1.0;
  map->occupied_cells.push_back(cell);
}

void AddWaterBarrier(ObstacleMapContext* map, const GlobalPath& path, double s,
                     double lateral) {
  constexpr double kLength = 1.2;
  constexpr double kWidth = 0.45;
  const PathPoint point = Interpolate(path, s);
  ObstacleMapRegion region;
  region.region_id = "water_barrier_" + std::to_string(map->occupied_regions.size());
  region.center.x = point.x - std::sin(point.yaw) * lateral;
  region.center.y = point.y + std::cos(point.yaw) * lateral;
  region.center.yaw = point.yaw;
  region.length = kLength;
  region.width = kWidth;
  region.occupied = true;
  region.occupancy_probability = 1.0;
  map->occupied_regions.push_back(region);
}

void AddWaterBarrierCorridor(ObstacleMapContext* map, const GlobalPath& path,
                             double start_s, double end_s, double center_l,
                             double width) {
  for (double s = start_s; s <= end_s + 1.0e-6; s += 1.6) {
    AddWaterBarrier(map, path, s, center_l + width * 0.5);
    AddWaterBarrier(map, path, s, center_l - width * 0.5);
  }
}

void AddWaterBarrierRow(ObstacleMapContext* map, const GlobalPath& path,
                        double start_s, double end_s, double lateral) {
  for (double s = start_s; s <= end_s + 1.0e-6; s += 1.6)
    AddWaterBarrier(map, path, s, lateral);
}

void SetRoadWidth(Scenario* scenario, double width) {
  const double half_width = width * 0.5;
  scenario->road_width.matched_road_width = width;
  scenario->road_width.available_drivable_width = width;
  scenario->road_width.left_available_width = half_width;
  scenario->road_width.right_available_width = half_width;
  scenario->road_width.left_boundary_offset = half_width;
  scenario->road_width.right_boundary_offset = -half_width;
}

Scenario MakeScenario(const std::string& id, const std::string& name,
                      bool s_curve = false) {
  Scenario scenario;
  scenario.name = name;
  scenario.scenario_id = id;
  scenario.task_id = "task_" + id;
  scenario.global_path_id = "path_" + id;
  scenario.global_path = MakePath(scenario.global_path_id, scenario.task_id,
                                  s_curve, 30.0, 0.35);
  const PathPoint& start = scenario.global_path.global_path_points.front();
  scenario.initial_vehicle.x = start.x;
  scenario.initial_vehicle.y = start.y;
  scenario.initial_vehicle.yaw = start.yaw;
  scenario.initial_vehicle.velocity = 0.0;
  scenario.initial_vehicle.steering_angle = 0.0;
  scenario.initial_vehicle.gear = GearType::DRIVE;
  scenario.initial_vehicle.vehicle_length = 4.5;
  scenario.initial_vehicle.vehicle_width = 1.6;
  scenario.initial_vehicle.vehicle_rear_overhang = 1.0;
  scenario.initial_vehicle.vehicle_front_overhang = 1.0;
  scenario.road_width.query_id = "road_" + id;
  scenario.road_width.global_path_id = scenario.global_path_id;
  scenario.road_width.matched_road_width = 6.0;
  scenario.road_width.available_drivable_width = 6.0;
  scenario.road_width.left_available_width = 3.0;
  scenario.road_width.right_available_width = 3.0;
  scenario.road_width.left_boundary_offset = 3.0;
  scenario.road_width.right_boundary_offset = -3.0;
  scenario.road_width.road_width_valid = true;
  scenario.obstacle_map.map_id = "map_" + id;
  scenario.obstacle_map.header.frame_id = "map";
  scenario.obstacle_map.header.source = "narrow_channel_closed_loop_test";
  scenario.obstacle_map.look_forward_distance = 35.0;
  scenario.obstacle_map.look_backward_distance = 3.0;
  scenario.obstacle_map.obstacle_map_valid = true;
  return scenario;
}

}  // namespace

ScenarioRunner::ScenarioRunner(std::vector<Scenario> scenarios,
                               ScenarioRunnerConfig config)
    : scenarios_(std::move(scenarios)), config_(config) {}

const Scenario* ScenarioRunner::current() const {
  return index_ < scenarios_.size() ? &scenarios_[index_] : nullptr;
}

void ScenarioRunner::BeginCurrent(double now) {
  if (!current()) {
    state_ = RunnerState::FINISHED;
    return;
  }
  scene_start_time_ = now;
  terminal_confirm_count_ = 0;
  saw_current_non_completed_status_ = false;
  scene_changed_ = true;
  state_ = RunnerState::WAIT_FIRST_PLAN;
}

void ScenarioRunner::Tick(double now) {
  if (state_ == RunnerState::LOAD_SCENE) BeginCurrent(now);
  if ((state_ == RunnerState::WAIT_FIRST_PLAN ||
       state_ == RunnerState::RUNNING) &&
      current() && now - scene_start_time_ > current()->timeout_sec) {
    CompleteCurrent(false, "scenario timeout", now);
  }
  if (state_ == RunnerState::SETTLING &&
      now - settling_start_time_ >= config_.settling_sec) {
    Advance(now);
  }
}

bool ScenarioRunner::StatusMatchesCurrent(
    const LocalPlannerStatus& status) const {
  return current() && status.task_id == current()->task_id &&
         status.global_path_id == current()->global_path_id;
}

void ScenarioRunner::OnPlannerStatus(const LocalPlannerStatus& status,
                                     double goal_distance,
                                     double vehicle_speed, double now) {
  if (!StatusMatchesCurrent(status) ||
      (state_ != RunnerState::WAIT_FIRST_PLAN &&
       state_ != RunnerState::RUNNING)) {
    return;
  }

  if (!status.planning_completed) {
    saw_current_non_completed_status_ = true;
    if (state_ == RunnerState::WAIT_FIRST_PLAN)
      state_ = RunnerState::RUNNING;
  }
  if (!saw_current_non_completed_status_) return;

  bool terminal = false;
  if (current()->terminal_type == TerminalType::GOAL_REACHED) {
    terminal = status.planning_completed &&
               goal_distance <= current()->goal_tolerance;
  } else {
    terminal = (status.planner_status == PlannerStatus::PLANNER_BLOCKED ||
                status.reference_line_blocked) &&
               std::abs(vehicle_speed) <= current()->stop_speed_tolerance;
  }
  terminal_confirm_count_ = terminal ? terminal_confirm_count_ + 1 : 0;
  const int required = current()->terminal_type == TerminalType::GOAL_REACHED
                           ? config_.completion_confirm_frames
                           : config_.stopped_confirm_frames;
  if (terminal_confirm_count_ >= std::max(1, required))
    CompleteCurrent(true, current()->terminal_type == TerminalType::GOAL_REACHED
                              ? "goal reached"
                              : "expected stop confirmed",
                    now);
}

void ScenarioRunner::CompleteCurrent(bool passed, const std::string& result,
                                     double now) {
  last_scene_passed_ = passed;
  last_result_ = result;
  settling_start_time_ = now;
  state_ = RunnerState::SETTLING;
  terminal_confirm_count_ = 0;
}

void ScenarioRunner::Advance(double now) {
  ++index_;
  if (index_ >= scenarios_.size()) {
    if (!config_.loop) {
      state_ = RunnerState::FINISHED;
      return;
    }
    index_ = 0;
  }
  state_ = RunnerState::LOAD_SCENE;
  BeginCurrent(now);
}

std::vector<Scenario> BuildNarrowChannelScenarios() {
  std::vector<Scenario> scenarios;
  // S01: the physical road boundary alone forms a passable narrow channel.
  Scenario s01 = MakeScenario(
      "s01_straight_narrow_road", "S01 Straight Narrow Road, No Obstacles");
  SetRoadWidth(&s01, 2.5);
  s01.expected_narrow_reason = NarrowReason::ROAD_BOUNDARY_NARROW;
  scenarios.push_back(s01);

  // S02: two orderly rows of water barriers are placed on straight-road edges.
  Scenario s02 = MakeScenario(
      "s02_straight_edge_barriers", "S02 Straight Road, Edge Water Barriers");
  // Keep the physical road wide so S02 isolates obstacle-defined corridor
  // recognition. S01 already covers a road-boundary-defined narrow channel.
  AddWaterBarrierCorridor(&s02.obstacle_map, s02.global_path,
                          4.0, 26.0, 0.0, 2.8);
  s02.expected_narrow_reason = NarrowReason::CONTINUOUS_OBSTACLE_NARROW;
  scenarios.push_back(s02);

  // S03: water barriers follow the S-shaped path instead of being placed in a
  // straight Cartesian row.
  Scenario s03 = MakeScenario(
      "s03_s_curve_narrow_road", "S03 S-Curve With Edge Water Barriers", true);
  // Use a 3.0 m corridor as the regular S-curve case.  This leaves enough
  // swept-envelope margin to distinguish basic tracking failures from the
  // limit-width behavior covered by S04.
  SetRoadWidth(&s03, 3.0);
  // Staggered barriers make S03 visually and geometrically different from
  // S04's continuous two-row corridor while still following the S curve.
  const double s03_barrier_s[] = {6.0, 10.0, 14.0, 18.0, 22.0, 25.0};
  for (size_t i = 0; i < 6; ++i)
    AddWaterBarrier(&s03.obstacle_map, s03.global_path, s03_barrier_s[i],
                    i % 2 == 0 ? 1.725 : -1.725);
  // 3.0 / 1.6 = 1.875: classified as NARROW by the width-ratio model.
  s03.expected_is_narrow = true;
  s03.expected_narrow_reason =
      NarrowReason::ROAD_BOUNDARY_AND_OBSTACLE_NARROW;
  // The 30 m S-curve is intentionally limited to about 0.15 m/s.  The
  // default 120 s guard expires near s=18 m, long before the vehicle can
  // reach the goal.  Keep a generous fault timeout while allowing normal
  // completion to be driven by planning_completed and goal tolerance.
  s03.timeout_sec = 300.0;
  scenarios.push_back(s03);

  // S04: the 2.6 m limit-width S-curve. Orderly water barriers follow both
  // road boundaries so this case intentionally exercises the swept-envelope
  // and low-speed safety limits rather than normal S-curve tracking.
  Scenario s04 = MakeScenario(
      "s04_s_curve_edge_barriers",
      "S04 Limit S-Curve, 2.6m Edge Water Barriers", true);
  SetRoadWidth(&s04, 2.6);
  // Each barrier is 0.45 m wide. A 3.04 m center spacing leaves 2.59 m
  // between the inner faces: effectively the requested 2.6 m corridor, while
  // remaining just inside the detector's 2.6 m narrow-width threshold.
  AddWaterBarrierCorridor(&s04.obstacle_map, s04.global_path,
                          4.0, 26.0, 0.0, 3.04);
  s04.expected_narrow_reason =
      // Both obstacle faces, including the uniform safety inflation, now
      // constrain the corridor more tightly than the scalar road width.
      NarrowReason::CONTINUOUS_OBSTACLE_NARROW;
  // This limit-width S-curve runs close to the 0.10 m/s minimum speed.  A
  // 30 m traversal needs about 300 s even without solver retries or entry and
  // exit settling, so the generic 120 s guard is not applicable.
  s04.timeout_sec = 420.0;
  scenarios.push_back(s04);

  // S05: deterministic irregular, separated obstacles (not an adjacent row).
  Scenario s05 = MakeScenario(
      "s05_straight_scattered", "S05 Straight Road, Scattered Obstacles");
  // Each barrier is 1.2 m long. Leave more than the configured 1.0 m merge
  // gap between their physical ends so this remains a scattered-obstacle
  // case rather than an overlapping continuous row.
  const double scattered_s[] = {7.4, 10.1, 13.0};
  // Keep S05 as a regular scattered-obstacle case instead of another
  // centimetre-level limit case. Moving both sides out by 0.15 m increases
  // the detected bottleneck from about 2.28 m to about 2.58 m.
  const double left_l[] = {1.47, 1.63, 1.52};
  const double right_l[] = {-1.61, -1.46, -1.57};
  for (size_t i = 0; i < 3; ++i) {
    // Use real rectangular regions. The detector intersects their contours,
    // and MPC receives one shape per obstacle instead of spending all fixed
    // obstacle slots on samples from the same point cloud.
    AddWaterBarrier(&s05.obstacle_map, s05.global_path,
                    scattered_s[i], left_l[i]);
    AddWaterBarrier(&s05.obstacle_map, s05.global_path,
                    scattered_s[i] + 0.15, right_l[i]);
  }
  s05.expected_narrow_reason = NarrowReason::SCATTERED_OBSTACLE_NARROW;
  scenarios.push_back(s05);

  // S06/S07: the complete two-row water-barrier corridor is shifted left or
  // right relative to the reference line.
  Scenario s06 = MakeScenario(
      "s06_barriers_shifted_left", "S06 Straight Road, Barriers Shifted Left");
  AddWaterBarrierCorridor(&s06.obstacle_map, s06.global_path,
                          8.0, 26.0, 0.35, 2.8);
  s06.expected_narrow_reason = NarrowReason::CONTINUOUS_OBSTACLE_NARROW;
  scenarios.push_back(s06);

  Scenario s07 = MakeScenario(
      "s07_barriers_shifted_right", "S07 Straight Road, Barriers Shifted Right");
  AddWaterBarrierCorridor(&s07.obstacle_map, s07.global_path,
                          8.0, 26.0, -0.35, 2.8);
  s07.expected_narrow_reason = NarrowReason::CONTINUOUS_OBSTACLE_NARROW;
  scenarios.push_back(s07);

  // S08: the opening moves from the left side to the right side halfway along
  // the straight road.
  Scenario s08 = MakeScenario(
      "s08_barriers_left_then_right", "S08 Straight Road, Left Then Right");
  // Use a physically drivable transition instead of moving the opening by
  // 0.7 m in a single 0.5 m step. This also keeps the MPC forward solution
  // from collapsing to zero speed at the connection.
  for (double s = 8.0; s <= 26.0 + 1.0e-6; s += 1.6) {
    double center_l = 0.35;
    if (s >= 21.0) {
      center_l = -0.35;
    } else if (s > 13.0) {
      const double t = (s - 13.0) / 8.0;
      const double smooth = t * t * (3.0 - 2.0 * t);
      center_l = 0.35 * (1.0 - 2.0 * smooth);
    }
    AddWaterBarrier(&s08.obstacle_map, s08.global_path, s,
                    center_l + 1.5);
    AddWaterBarrier(&s08.obstacle_map, s08.global_path, s,
                    center_l - 1.5);
  }
  s08.expected_narrow_reason = NarrowReason::CONTINUOUS_OBSTACLE_NARROW;
  scenarios.push_back(s08);

  // S09/S10: one barrier row and the opposite physical road boundary jointly
  // form the narrow channel.
  Scenario s09 = MakeScenario(
      "s09_left_side_barriers", "S09 Straight Road, Left-Side Barriers");
  SetRoadWidth(&s09, 2.9);
  AddWaterBarrierRow(&s09.obstacle_map, s09.global_path, 4.0, 26.0, 1.35);
  s09.expected_narrow_reason =
      NarrowReason::ROAD_BOUNDARY_AND_OBSTACLE_NARROW;
  scenarios.push_back(s09);

  Scenario s10 = MakeScenario(
      "s10_internal_obstacle", "S10 Narrow Corridor, Static Obstacle Ahead");
  AddWaterBarrierCorridor(&s10.obstacle_map, s10.global_path,
                          4.0, 24.0, 0.0, 2.8);
  AddWaterBarrier(&s10.obstacle_map, s10.global_path, 14.0, 0.0);
  const PathPoint s10_blocker_point = Interpolate(s10.global_path, 14.0);
  ObstacleInfo s10_blocker;
  s10_blocker.obstacle_id = "s10_internal_blocker";
  s10_blocker.obstacle_pose.x = s10_blocker_point.x;
  s10_blocker.obstacle_pose.y = s10_blocker_point.y;
  s10_blocker.obstacle_pose.yaw = s10_blocker_point.yaw;
  s10_blocker.is_static = true;
  s10.obstacles.push_back(s10_blocker);
  s10.expected_narrow_reason = NarrowReason::CONTINUOUS_OBSTACLE_NARROW;
  s10.expected_passable = false;
  s10.terminal_type = TerminalType::EXPECTED_STOP;
  s10.timeout_sec = 40.0;
  scenarios.push_back(s10);

  // S11: a passable straight narrow corridor contains one internal blocker.
  Scenario blocked = MakeScenario(
      "s11_blocked", "S11 Straight Narrow Corridor With Internal Obstacle");
  AddWaterBarrierCorridor(&blocked.obstacle_map, blocked.global_path,
                          4.0, 24.0, 0.0, 2.8);
  AddWaterBarrier(&blocked.obstacle_map, blocked.global_path, 15.0, 0.0);
  const PathPoint blocker_point = Interpolate(blocked.global_path, 15.0);
  ObstacleInfo blocker;
  blocker.obstacle_id = "s11_internal_blocker";
  blocker.obstacle_pose.x = blocker_point.x;
  blocker.obstacle_pose.y = blocker_point.y;
  blocker.obstacle_pose.yaw = blocker_point.yaw;
  blocker.is_static = true;
  blocker.is_dynamic = false;
  blocked.obstacles.push_back(blocker);
  blocked.expected_narrow_reason = NarrowReason::CONTINUOUS_OBSTACLE_NARROW;
  blocked.expected_passable = false;
  blocked.terminal_type = TerminalType::EXPECTED_STOP;
  blocked.timeout_sec = 40.0;
  scenarios.push_back(blocked);
  return scenarios;
}

const char* ToString(RunnerState state) {
  switch (state) {
    case RunnerState::LOAD_SCENE: return "LOAD_SCENE";
    case RunnerState::WAIT_FIRST_PLAN: return "WAIT_FIRST_PLAN";
    case RunnerState::RUNNING: return "RUNNING";
    case RunnerState::SETTLING: return "SETTLING";
    case RunnerState::FINISHED: return "FINISHED";
  }
  return "UNKNOWN";
}

}  // namespace simulation
}  // namespace local_decision
