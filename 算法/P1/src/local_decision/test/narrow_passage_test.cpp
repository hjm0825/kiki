// 局部决策完整链路可视化测试节点。
//
// 该节点不接入真实感知/规划数据，而是内置若干典型窄通道场景，构造 DecisionInput，
// 完整运行 LocalDecisionEngine，并发布决策输出与 visualization_msgs::msg::MarkerArray，
// 便于在 RViz 和 topic 中查看不同场景下的完整局部决策结果。
//
// 发布话题：
//   /narrow_passage/markers (visualization_msgs/msg/MarkerArray)
//   /local_decision/local_decision_frame (ld_local_decision_output_msgs/msg/LocalDecisionFrameMsg)
//   /local_decision/local_scene_status (ld_local_decision_output_msgs/msg/LocalSceneStatusMsg)
//   /local_decision/debug_output (ld_local_decision_output_msgs/msg/LocalDecisionDebugOutputMsg)
// 坐标系：  map（RViz 中把 Fixed Frame 设为 map 即可，无需 TF）
//
// 场景每 scenario_hold_sec 秒切换一个，循环播放。

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

#include <rclcpp/rclcpp.hpp>
#include <geometry_msgs/msg/point.hpp>
#include <std_msgs/msg/color_rgba.hpp>
#include <visualization_msgs/msg/marker.hpp>
#include <visualization_msgs/msg/marker_array.hpp>

#include "local_decision/behavior_selector.hpp"
#include "local_decision/constraint_builder.hpp"
#include "local_decision/failure_monitor.hpp"
#include "local_decision/local_decision_engine.hpp"
#include "local_decision/narrow_passage_detector.hpp"
#include "local_decision/obstacle_analyzer.hpp"
#include "local_decision/obstacle_decider.hpp"
#include "local_decision/route_matcher.hpp"
#include "local_decision/ros_msg_converter.hpp"
#include "local_decision/scene_fusion_policy.hpp"
#include "local_decision/scene_recognizer.hpp"

namespace local_decision {

namespace {

constexpr double kPi = 3.14159265358979323846;

struct RouteObstacleSpec {
  double s;
  double lateral;
};

struct Scenario {
  std::string name;
  VehicleState vehicle;
  LocalRouteContext route;
  RoadWidthContext road;
  ObstacleMapContext map;
};

// 构造一条沿 +x 方向的直线参考线（yaw=0, s=x）。
LocalRouteContext MakeStraightRoute(double length) {
  LocalRouteContext route;
  route.path_match_valid = true;
  route.matched_s = 0.0;
  route.look_forward_distance = length;
  for (double s = 0.0; s <= length + 1e-6; s += 1.0) {
    PathPoint p;
    p.x = s;
    p.y = 0.0;
    p.yaw = 0.0;
    p.s = s;
    route.local_reference_points.push_back(p);
  }
  return route;
}

// 构造一条 S 型参考线，用于验证窄通道检测是否依赖 Frenet 投影而不是 x/y 直线假设。
LocalRouteContext MakeSRoute(double length) {
  LocalRouteContext route;
  route.path_match_valid = true;
  route.matched_s = 0.0;
  route.look_forward_distance = length;

  const double amplitude = 1.8;
  const double step = 0.5;
  double accumulated_s = 0.0;
  double last_x = 0.0;
  double last_y = 0.0;
  bool has_last = false;

  for (double x = 0.0; x <= length + 1e-6; x += step) {
    const double phase = 2.0 * kPi * x / length;
    const double y = amplitude * std::sin(phase);
    const double dy_dx = amplitude * (2.0 * kPi / length) * std::cos(phase);

    if (has_last) {
      accumulated_s += std::hypot(x - last_x, y - last_y);
    }

    PathPoint p;
    p.x = x;
    p.y = y;
    p.yaw = std::atan2(dy_dx, 1.0);
    p.s = accumulated_s;
    route.local_reference_points.push_back(p);

    last_x = x;
    last_y = y;
    has_last = true;
  }
  return route;
}

PathPoint InterpolateRoutePoint(const LocalRouteContext& route, double s) {
  if (route.local_reference_points.empty()) {
    return PathPoint();
  }
  const auto& points = route.local_reference_points;
  if (s <= points.front().s) {
    return points.front();
  }
  if (s >= points.back().s) {
    return points.back();
  }

  for (size_t i = 1; i < points.size(); ++i) {
    if (points[i].s < s) {
      continue;
    }
    const auto& a = points[i - 1];
    const auto& b = points[i];
    const double ds = b.s - a.s;
    const double t = ds > 1e-6 ? (s - a.s) / ds : 0.0;
    PathPoint p;
    p.x = a.x + t * (b.x - a.x);
    p.y = a.y + t * (b.y - a.y);
    p.yaw = std::atan2(b.y - a.y, b.x - a.x);
    p.s = s;
    return p;
  }

  return points.back();
}

geometry_msgs::msg::Point MakeOffsetPoint(const PathPoint& p, double lateral,
                                           double z = 0.0) {
  geometry_msgs::msg::Point pt;
  pt.x = p.x - std::sin(p.yaw) * lateral;
  pt.y = p.y + std::cos(p.yaw) * lateral;
  pt.z = z;
  return pt;
}

void AddRouteRelativeCell(ObstacleMapContext* map,
                          const LocalRouteContext& route, double s,
                          double lateral, bool dynamic = false) {
  const PathPoint p = InterpolateRoutePoint(route, s);
  const geometry_msgs::msg::Point pt = MakeOffsetPoint(p, lateral);
  ObstacleMapCell cell;
  cell.x = pt.x;
  cell.y = pt.y;
  cell.has_world_position = true;
  cell.occupied = true;
  cell.occupancy_probability = 1.0;
  cell.dynamic = dynamic;
  map->occupied_cells.push_back(cell);
}

// 在参考线两侧各铺一排占用栅格（左侧 l=+lateral，右侧 l=-lateral）。
void AddTwoSidedCells(ObstacleMapContext* map, const LocalRouteContext& route,
                      double start_s, double end_s, double step,
                      double lateral) {
  map->obstacle_map_valid = true;
  for (double s = start_s; s <= end_s + 1e-6; s += step) {
    AddRouteRelativeCell(map, route, s, lateral);
    AddRouteRelativeCell(map, route, s, -lateral);
  }
}

// 只在参考线单侧铺一排占用栅格。
void AddOneSideCells(ObstacleMapContext* map, const LocalRouteContext& route,
                     double start_s, double end_s, double step,
                     double lateral, bool dynamic = false) {
  map->obstacle_map_valid = true;
  for (double s = start_s; s <= end_s + 1e-6; s += step) {
    AddRouteRelativeCell(map, route, s, lateral, dynamic);
  }
}

// 连续障碍物形成的通道：center_l 控制通道中心相对参考线偏左/偏右。
void AddShiftedCorridorCells(ObstacleMapContext* map,
                             const LocalRouteContext& route, double start_s,
                             double end_s, double step, double center_l,
                             double raw_width) {
  map->obstacle_map_valid = true;
  const double half_width = 0.5 * raw_width;
  for (double s = start_s; s <= end_s + 1e-6; s += step) {
    AddRouteRelativeCell(map, route, s, center_l + half_width);
    AddRouteRelativeCell(map, route, s, center_l - half_width);
  }
}

// 固定随机感的散货点簇：用于模拟托盘、纸箱等货物临时随地摆放。
void AddScatteredCargoCells(ObstacleMapContext* map,
                            const LocalRouteContext& route) {
  map->obstacle_map_valid = true;
  const RouteObstacleSpec cargo[] = {
      {8.6, -2.35},  {9.4, 2.15},   {10.8, -1.95},
      {12.0, 1.26},  {12.0, -1.34}, {12.45, 1.41},
      {12.45, -1.22}, {12.9, 1.18}, {12.9, -1.39},
      {13.35, 1.33}, {13.35, -1.24}, {15.8, 2.45},
      {17.3, -2.1},  {18.4, 1.9},
  };
  for (const auto& cell : cargo) {
    AddRouteRelativeCell(map, route, cell.s, cell.lateral);
  }
}

int CountDynamicCells(const ObstacleMapContext& map) {
  int count = 0;
  for (const auto& cell : map.occupied_cells) {
    if (cell.dynamic) {
      ++count;
    }
  }
  return count;
}

Pose ToPose(const PathPoint& p) {
  Pose pose;
  pose.x = p.x;
  pose.y = p.y;
  pose.yaw = p.yaw;
  return pose;
}

DecisionInput BuildDecisionInput(const Scenario& sc, double current_time,
                                 uint64_t sequence) {
  DecisionInput input;
  input.vehicle_state = sc.vehicle;

  if (!sc.route.local_reference_points.empty()) {
    const PathPoint& start = sc.route.local_reference_points.front();
    input.vehicle_state.x = start.x;
    input.vehicle_state.y = start.y;
    input.vehicle_state.yaw = start.yaw;
  }
  if (input.vehicle_state.vehicle_width <= 1e-6) {
    input.vehicle_state.vehicle_width = 1.6;
  }
  if (input.vehicle_state.vehicle_length <= 1e-6) {
    input.vehicle_state.vehicle_length = 4.5;
  }
  if (input.vehicle_state.velocity <= 1e-6) {
    input.vehicle_state.velocity = 0.5;
  }
  input.vehicle_state.gear = GearType::DRIVE;

  input.global_path.header.seq = sequence;
  input.global_path.header.timestamp = current_time;
  input.global_path.header.frame_id = "map";
  input.global_path.header.source = "narrow_passage_test";
  input.global_path.global_path_id = "narrow_passage_test_path";
  input.global_path.task_id = "narrow_passage_test_task";
  input.global_path.mission_id = "narrow_passage_test_mission";
  input.global_path.global_path_points = sc.route.local_reference_points;
  input.global_path.path_valid = !input.global_path.global_path_points.empty();
  if (input.global_path.path_valid) {
    const auto& points = input.global_path.global_path_points;
    input.global_path.start_pose = ToPose(points.front());
    input.global_path.goal_pose = ToPose(points.back());
    input.global_path.total_length =
        std::max(0.0, points.back().s - points.front().s);
    input.global_path.remaining_length = input.global_path.total_length;
  }

  input.road_width_context = sc.road;
  input.road_width_context.query_id = "narrow_passage_test_road";
  input.road_width_context.global_path_id = input.global_path.global_path_id;
  input.road_width_context.matched_s = 0.0;
  if (input.road_width_context.available_drivable_width <= 1e-6) {
    input.road_width_context.available_drivable_width =
        input.road_width_context.left_available_width +
        input.road_width_context.right_available_width;
  }
  if (input.road_width_context.matched_road_width <= 1e-6) {
    input.road_width_context.matched_road_width =
        input.road_width_context.available_drivable_width;
  }
  input.road_width_context.left_boundary_offset =
      input.road_width_context.left_available_width;
  input.road_width_context.right_boundary_offset =
      -input.road_width_context.right_available_width;

  input.map_element_context.map_element_valid = true;

  input.obstacle_map_context = sc.map;
  input.obstacle_map_context.header.seq = sequence;
  input.obstacle_map_context.header.timestamp = current_time;
  input.obstacle_map_context.header.frame_id = "map";
  input.obstacle_map_context.header.source = "narrow_passage_test";
  input.obstacle_map_context.map_id = "narrow_passage_test_map";
  input.obstacle_map_context.look_forward_distance = 35.0;
  input.obstacle_map_context.look_backward_distance = 3.0;
  input.obstacle_map_context.obstacle_map_valid = true;

  input.environment_context.query_id = "narrow_passage_test_environment";
  input.environment_context.environment_valid = true;
  input.environment_context.weather_type = WeatherType::WEATHER_CLEAR;
  input.environment_context.visibility_distance = 100.0;
  input.environment_context.road_friction = 1.0;

  input.planner_status.planner_status = PlannerStatus::PLANNER_RUNNING;
  input.planner_status.local_path_available = true;
  input.planner_status.trajectory_safe = true;
  input.planner_status.reference_line_blocked = false;

  return input;
}

std::unique_ptr<LocalDecisionEngine> MakeDecisionEngine() {
  LocalDecisionEngineConfig engine_config;
  engine_config.look_forward_distance = 35.0;
  engine_config.look_backward_distance = 3.0;

  NarrowPassageDetectorConfig narrow_config;
  narrow_config.lookahead_distance = 35.0;
  narrow_config.enter_confirm_frames = 1;
  narrow_config.exit_confirm_frames = 1;

  SceneRecognizerConfig scene_config;
  BehaviorSelectorConfig behavior_config;
  behavior_config.enable_behavior_debounce = false;
  ObstacleAnalyzerConfig obstacle_analyzer_config;
  ObstacleDeciderConfig obstacle_config;
  SceneFusionPolicyConfig scene_fusion_config;
  ConstraintBuilderConfig constraint_config;
  FailureMonitorConfig failure_config;

  return std::make_unique<LocalDecisionEngine>(
      engine_config,
      std::make_unique<NearestPointRouteMatcher>(),
      std::make_unique<RuleBasedObstacleAnalyzer>(obstacle_analyzer_config),
      std::make_unique<SliceBasedNarrowPassageDetector>(narrow_config),
      std::make_unique<RuleBasedSceneRecognizer>(scene_config),
      std::make_unique<RuleBasedBehaviorSelector>(behavior_config),
      std::make_unique<RuleBasedObstacleDecider>(obstacle_config),
      std::make_unique<RuleBasedSceneFusionPolicy>(scene_fusion_config),
      std::make_unique<DefaultConstraintBuilder>(constraint_config),
      std::make_unique<FailureMonitor>(failure_config));
}

std::vector<Scenario> BuildScenarios() {
  const double kLen = 40.0;
  const double kWidth = 1.6;  // 车宽
  std::vector<Scenario> scenarios;

  // S0：宽道无障碍 -> 非窄通道
  {
    Scenario s;
    s.name = "S0: wide road (not narrow)";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 3.0;
    s.road.right_available_width = 3.0;
    scenarios.push_back(s);
  }
  // S1：道路边界本身窄 -> ROAD_BOUNDARY_NARROW
  {
    Scenario s;
    s.name = "S1: road-boundary narrow";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 1.1;
    s.road.right_available_width = 1.1;
    scenarios.push_back(s);
  }
  // S2：连续障碍物压缩 -> CONTINUOUS_OBSTACLE_NARROW
  {
    Scenario s;
    s.name = "S2: continuous obstacle";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 3.0;
    s.road.right_available_width = 3.0;
    AddTwoSidedCells(&s.map, s.route, 10.0, 20.0, 0.5, 1.45);
    scenarios.push_back(s);
  }
  // S3：随机散货点簇 -> SCATTERED_OBSTACLE_NARROW
  {
    Scenario s;
    s.name = "S3: scattered cargo piles";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 3.0;
    s.road.right_available_width = 3.0;
    AddScatteredCargoCells(&s.map, s.route);
    scenarios.push_back(s);
  }
  // S4：道路边界 + 单侧障碍物共同压缩
  {
    Scenario s;
    s.name = "S4: boundary + obstacle";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 1.6;
    s.road.right_available_width = 1.6;
    AddOneSideCells(&s.map, s.route, 10.0, 20.0, 0.5, 1.1);
    scenarios.push_back(s);
  }
  // S5：S 型参考线上的连续障碍物窄通道，验证曲线路径投影识别
  {
    Scenario s;
    s.name = "S5: S-shaped narrow passage";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeSRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 3.0;
    s.road.right_available_width = 3.0;
    AddTwoSidedCells(&s.map, s.route, 8.0, 28.0, 0.5, 1.45);
    scenarios.push_back(s);
  }
  // S6：连续障碍物形成的通道整体偏左
  {
    Scenario s;
    s.name = "S6: continuous corridor shifted left";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 3.0;
    s.road.right_available_width = 3.0;
    AddShiftedCorridorCells(&s.map, s.route, 8.0, 24.0, 0.5, 0.35, 2.9);
    scenarios.push_back(s);
  }
  // S7：连续障碍物形成的通道整体偏右
  {
    Scenario s;
    s.name = "S7: continuous corridor shifted right";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 3.0;
    s.road.right_available_width = 3.0;
    AddShiftedCorridorCells(&s.map, s.route, 8.0, 24.0, 0.5, -0.35, 2.9);
    scenarios.push_back(s);
  }
  // S8：连续障碍物形成的通道先偏左、后偏右
  {
    Scenario s;
    s.name = "S8: shifted left then right";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 3.0;
    s.road.right_available_width = 3.0;
    AddShiftedCorridorCells(&s.map, s.route, 8.0, 16.0, 0.5, 0.35, 2.9);
    AddShiftedCorridorCells(&s.map, s.route, 16.5, 24.0, 0.5, -0.35, 2.9);
    scenarios.push_back(s);
  }
  // S9：动态障碍物参与形成窄通道（橙色点为 dynamic cell）
  {
    Scenario s;
    s.name = "S9: dynamic obstacle narrow";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 3.0;
    s.road.right_available_width = 3.0;
    AddOneSideCells(&s.map, s.route, 10.0, 20.0, 0.5, 1.45);
    AddOneSideCells(&s.map, s.route, 12.0, 18.0, 0.5, -1.35, true);
    scenarios.push_back(s);
  }
  // S10：两侧障碍物压缩到车辆需求宽度以下 -> 不可通行
  {
    Scenario s;
    s.name = "S10: blocked by obstacles";
    s.vehicle.vehicle_width = kWidth;
    s.route = MakeStraightRoute(kLen);
    s.road.road_width_valid = true;
    s.road.left_available_width = 3.0;
    s.road.right_available_width = 3.0;
    AddTwoSidedCells(&s.map, s.route, 10.0, 22.0, 0.5, 1.0);
    scenarios.push_back(s);
  }

  return scenarios;
}

std::string ReasonToString(NarrowReason reason) {
  switch (reason) {
    case NarrowReason::ROAD_BOUNDARY_NARROW:
      return "ROAD_BOUNDARY_NARROW";
    case NarrowReason::CONTINUOUS_OBSTACLE_NARROW:
      return "CONTINUOUS_OBSTACLE_NARROW";
    case NarrowReason::SCATTERED_OBSTACLE_NARROW:
      return "SCATTERED_OBSTACLE_NARROW";
    case NarrowReason::ROAD_BOUNDARY_AND_OBSTACLE_NARROW:
      return "ROAD_BOUNDARY_AND_OBSTACLE_NARROW";
    case NarrowReason::UNKNOWN_NARROW:
    default:
      return "UNKNOWN_NARROW";
  }
}

std::string SceneTypeToString(SceneType scene) {
  switch (scene) {
    case SceneType::SCENE_NORMAL_CRUISE: return "SCENE_NORMAL_CRUISE";
    case SceneType::SCENE_NARROW_PASSAGE: return "SCENE_NARROW_PASSAGE";
    case SceneType::SCENE_FOLLOWING: return "SCENE_FOLLOWING";
    case SceneType::SCENE_OBSTACLE_AVOIDANCE: return "SCENE_OBSTACLE_AVOIDANCE";
    case SceneType::SCENE_LANE_CHANGE: return "SCENE_LANE_CHANGE";
    case SceneType::SCENE_FIXED_INTERSECTION: return "SCENE_FIXED_INTERSECTION";
    case SceneType::SCENE_BLOCKED: return "SCENE_BLOCKED";
    case SceneType::SCENE_UNKNOWN:
    default: return "SCENE_UNKNOWN";
  }
}

std::string BehaviorTypeToString(BehaviorType behavior) {
  switch (behavior) {
    case BehaviorType::BEHAVIOR_KEEP_LANE: return "BEHAVIOR_KEEP_LANE";
    case BehaviorType::BEHAVIOR_FOLLOW: return "BEHAVIOR_FOLLOW";
    case BehaviorType::BEHAVIOR_STOP_WAIT: return "BEHAVIOR_STOP_WAIT";
    case BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE: return "BEHAVIOR_OBSTACLE_AVOIDANCE";
    case BehaviorType::BEHAVIOR_LANE_CHANGE_LEFT: return "BEHAVIOR_LANE_CHANGE_LEFT";
    case BehaviorType::BEHAVIOR_LANE_CHANGE_RIGHT: return "BEHAVIOR_LANE_CHANGE_RIGHT";
    case BehaviorType::BEHAVIOR_NARROW_PASSAGE_PASS: return "BEHAVIOR_NARROW_PASSAGE_PASS";
    case BehaviorType::BEHAVIOR_INTERSECTION_PASS: return "BEHAVIOR_INTERSECTION_PASS";
    case BehaviorType::BEHAVIOR_REPLAN_REQUEST: return "BEHAVIOR_REPLAN_REQUEST";
    case BehaviorType::BEHAVIOR_UNKNOWN:
    default: return "BEHAVIOR_UNKNOWN";
  }
}

std::string PlannerModeToString(PlannerMode mode) {
  switch (mode) {
    case PlannerMode::PLANNER_MODE_CRUISE: return "PLANNER_MODE_CRUISE";
    case PlannerMode::PLANNER_MODE_FOLLOW: return "PLANNER_MODE_FOLLOW";
    case PlannerMode::PLANNER_MODE_AVOIDANCE: return "PLANNER_MODE_AVOIDANCE";
    case PlannerMode::PLANNER_MODE_LANE_CHANGE: return "PLANNER_MODE_LANE_CHANGE";
    case PlannerMode::PLANNER_MODE_NARROW_PASSAGE: return "PLANNER_MODE_NARROW_PASSAGE";
    case PlannerMode::PLANNER_MODE_INTERSECTION: return "PLANNER_MODE_INTERSECTION";
    case PlannerMode::PLANNER_MODE_STOP: return "PLANNER_MODE_STOP";
    case PlannerMode::PLANNER_MODE_UNKNOWN:
    default: return "PLANNER_MODE_UNKNOWN";
  }
}

std::string FailureCodeToString(FailureCode failure) {
  switch (failure) {
    case FailureCode::FAIL_NONE: return "FAIL_NONE";
    case FailureCode::FAIL_REFERENCE_BLOCKED: return "FAIL_REFERENCE_BLOCKED";
    case FailureCode::FAIL_NARROW_PASSAGE_BLOCKED: return "FAIL_NARROW_PASSAGE_BLOCKED";
    case FailureCode::FAIL_FOLLOW_TARGET_LOST: return "FAIL_FOLLOW_TARGET_LOST";
    case FailureCode::FAIL_LANE_CHANGE_UNSAFE: return "FAIL_LANE_CHANGE_UNSAFE";
    case FailureCode::FAIL_OBSTACLE_AVOIDANCE_FAILED: return "FAIL_OBSTACLE_AVOIDANCE_FAILED";
    case FailureCode::FAIL_INTERSECTION_BLOCKED: return "FAIL_INTERSECTION_BLOCKED";
    case FailureCode::FAIL_MAP_MATCH_LOST: return "FAIL_MAP_MATCH_LOST";
    case FailureCode::FAIL_NO_VALID_TRAJECTORY: return "FAIL_NO_VALID_TRAJECTORY";
    case FailureCode::FAIL_TIMEOUT: return "FAIL_TIMEOUT";
    default: return "FAIL_UNKNOWN";
  }
}

std_msgs::msg::ColorRGBA MakeColor(double r, double g, double b, double a) {
  std_msgs::msg::ColorRGBA c;
  c.r = static_cast<float>(r);
  c.g = static_cast<float>(g);
  c.b = static_cast<float>(b);
  c.a = static_cast<float>(a);
  return c;
}

visualization_msgs::msg::Marker BaseMarker(const builtin_interfaces::msg::Time& stamp,
                                            const std::string& ns, int id,
                                            int type) {
  visualization_msgs::msg::Marker m;
  m.header.frame_id = "map";
  m.header.stamp = stamp;
  m.ns = ns;
  m.id = id;
  m.type = type;
  m.action = visualization_msgs::msg::Marker::ADD;
  m.pose.orientation.w = 1.0;
  return m;
}

visualization_msgs::msg::MarkerArray BuildMarkers(const Scenario& sc,
                                                   const DecisionContext& context,
                                                   const builtin_interfaces::msg::Time& stamp) {
  visualization_msgs::msg::MarkerArray arr;
  const NarrowPassageInfo& info = context.narrow_passage_info;

  {
    visualization_msgs::msg::Marker del;
    del.header.frame_id = "map";
    del.header.stamp = stamp;
    del.action = visualization_msgs::msg::Marker::DELETEALL;
    arr.markers.push_back(del);
  }

  const double x_min = sc.route.local_reference_points.front().s;

  // 参考线（白色）。
  {
    auto m = BaseMarker(stamp, "reference", 0,
                        visualization_msgs::msg::Marker::LINE_STRIP);
    m.scale.x = 0.06;
    m.color = MakeColor(1.0, 1.0, 1.0, 1.0);
    for (const auto& p : sc.route.local_reference_points) {
      geometry_msgs::msg::Point pt;
      pt.x = p.x;
      pt.y = p.y;
      pt.z = 0.0;
      m.points.push_back(pt);
    }
    arr.markers.push_back(m);
  }

  // 道路左右边界（蓝色）。
  {
    auto m = BaseMarker(stamp, "road_boundary", 1,
                        visualization_msgs::msg::Marker::LINE_LIST);
    m.scale.x = 0.05;
    m.color = MakeColor(0.2, 0.4, 1.0, 0.9);
    const double left = sc.road.left_available_width;
    const double right = sc.road.right_available_width;
    for (size_t i = 1; i < sc.route.local_reference_points.size(); ++i) {
      const auto& a = sc.route.local_reference_points[i - 1];
      const auto& b = sc.route.local_reference_points[i];
      m.points.push_back(MakeOffsetPoint(a, left));
      m.points.push_back(MakeOffsetPoint(b, left));
      m.points.push_back(MakeOffsetPoint(a, -right));
      m.points.push_back(MakeOffsetPoint(b, -right));
    }
    arr.markers.push_back(m);
  }

  // 障碍物占用点：静态红色，动态橙色。
  {
    auto m = BaseMarker(stamp, "occupied", 2,
                        visualization_msgs::msg::Marker::CUBE_LIST);
    m.scale.x = 0.25;
    m.scale.y = 0.25;
    m.scale.z = 0.25;
    m.color = MakeColor(1.0, 1.0, 1.0, 1.0);
    for (const auto& cell : sc.map.occupied_cells) {
      geometry_msgs::msg::Point pt;
      pt.x = cell.x;
      pt.y = cell.y;
      pt.z = 0.0;
      m.points.push_back(pt);
      m.colors.push_back(cell.dynamic ? MakeColor(1.0, 0.55, 0.0, 1.0)
                                      : MakeColor(1.0, 0.1, 0.1, 1.0));
    }
    arr.markers.push_back(m);
  }

  // 识别到的窄通道走廊边界。
  if (info.is_narrow_passage) {
    auto m = BaseMarker(stamp, "narrow_corridor", 3,
                        visualization_msgs::msg::Marker::LINE_LIST);
    m.scale.x = 0.12;
    m.color = info.passable ? MakeColor(1.0, 0.85, 0.1, 0.45)
                            : MakeColor(1.0, 0.1, 0.1, 0.45);
    const double left = info.left_available_width;
    const double right = -info.right_available_width;
    for (size_t i = 1; i < sc.route.local_reference_points.size(); ++i) {
      const auto& prev = sc.route.local_reference_points[i - 1];
      const auto& next = sc.route.local_reference_points[i];
      if (next.s < info.narrow_start_s || prev.s > info.narrow_end_s) {
        continue;
      }
      const double start_s = std::max(prev.s, info.narrow_start_s);
      const double end_s = std::min(next.s, info.narrow_end_s);
      const PathPoint a = InterpolateRoutePoint(sc.route, start_s);
      const PathPoint b = InterpolateRoutePoint(sc.route, end_s);
      m.points.push_back(MakeOffsetPoint(a, left));
      m.points.push_back(MakeOffsetPoint(b, left));
      m.points.push_back(MakeOffsetPoint(a, right));
      m.points.push_back(MakeOffsetPoint(b, right));
    }
    arr.markers.push_back(m);
  }

  // Validated center reference (cyan).
  if (info.generated_centerline.size() >= 2) {
    auto m = BaseMarker(stamp, "generated_centerline", 5,
                        visualization_msgs::msg::Marker::LINE_STRIP);
    m.scale.x = 0.10;
    m.color = MakeColor(0.0, 0.9, 1.0, 0.95);
    for (const auto& point : info.generated_centerline) {
      geometry_msgs::msg::Point p;
      p.x = point.x;
      p.y = point.y;
      p.z = 0.02;
      m.points.push_back(p);
    }
    arr.markers.push_back(m);
  }

  // 文字说明。
  {
    auto m = BaseMarker(stamp, "text", 4,
                        visualization_msgs::msg::Marker::TEXT_VIEW_FACING);
    m.pose.position.x = x_min + 2.0;
    m.pose.position.y = 4.0;
    m.pose.position.z = 1.0;
    m.scale.z = 0.8;
    m.color = MakeColor(1.0, 1.0, 1.0, 1.0);
    char buf[768];
    const int dynamic_cells = CountDynamicCells(sc.map);
    if (info.is_narrow_passage) {
      std::snprintf(buf, sizeof(buf),
                    "%s\nscene=%s behavior=%s mode=%s\n"
                    "stop=%d target_v=%.2f max_v=%.2f fail=%s\n"
                    "narrow=1 class=%d ratio=%.2f passable=%d\n"
                    "geom=%d kine=%d rec_v=%.2f kappa=%.3f\n"
                    "avail=%.2f req=%.2f left=%.2f right=%.2f\n"
                    "dyn=%d reason=%s",
                    sc.name.c_str(),
                    SceneTypeToString(context.scene_recognition.primary_scene).c_str(),
                    BehaviorTypeToString(context.behavior_decision.behavior_type).c_str(),
                    PlannerModeToString(context.behavior_decision.planner_mode).c_str(),
                    context.behavior_decision.need_stop ? 1 : 0,
                    context.behavior_decision.target_speed,
                    context.planner_constraint.max_speed,
                    FailureCodeToString(context.scene_status.failure_code).c_str(),
                    static_cast<int>(info.channel_width_class),
                    info.width_ratio, info.passable ? 1 : 0,
                    info.geometry_passable ? 1 : 0,
                    info.kinematic_passable ? 1 : 0,
                    info.recommended_speed,
                    info.maximum_centerline_curvature, info.available_width,
                    info.vehicle_required_width,
                    info.left_available_width, info.right_available_width,
                    dynamic_cells,
                    ReasonToString(info.narrow_reason).c_str());
    } else {
      std::snprintf(buf, sizeof(buf),
                    "%s\nscene=%s behavior=%s mode=%s\n"
                    "stop=%d target_v=%.2f max_v=%.2f fail=%s\n"
                    "narrow=0 dyn=%d",
                    sc.name.c_str(),
                    SceneTypeToString(context.scene_recognition.primary_scene).c_str(),
                    BehaviorTypeToString(context.behavior_decision.behavior_type).c_str(),
                    PlannerModeToString(context.behavior_decision.planner_mode).c_str(),
                    context.behavior_decision.need_stop ? 1 : 0,
                    context.behavior_decision.target_speed,
                    context.planner_constraint.max_speed,
                    FailureCodeToString(context.scene_status.failure_code).c_str(),
                    dynamic_cells);
    }
    m.text = buf;
    arr.markers.push_back(m);
  }

  return arr;
}

}  // namespace
}  // namespace local_decision

class NarrowPassageTestNode : public rclcpp::Node {
 public:
  NarrowPassageTestNode()
      : Node("narrow_passage_test") {
    const double rate_hz = this->declare_parameter("rate_hz", 5.0);
    scenario_hold_sec_ = this->declare_parameter("scenario_hold_sec", 3.0);

    marker_pub_ = this->create_publisher<visualization_msgs::msg::MarkerArray>(
        "/narrow_passage/markers", rclcpp::QoS(1));
    decision_frame_pub_ = this->create_publisher<
        ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>(
        "/local_decision/local_decision_frame", rclcpp::QoS(1));
    scene_status_pub_ = this->create_publisher<
        ld_local_decision_output_msgs::msg::LocalSceneStatusMsg>(
        "/local_decision/local_scene_status", rclcpp::QoS(1));
    debug_output_pub_ = this->create_publisher<
        ld_local_decision_output_msgs::msg::LocalDecisionDebugOutputMsg>(
        "/local_decision/debug_output", rclcpp::QoS(1));

    scenarios_ = local_decision::BuildScenarios();
    engine_ = local_decision::MakeDecisionEngine();

    const auto period = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / std::max(1.0, rate_hz)));
    timer_ = this->create_wall_timer(
        period, std::bind(&NarrowPassageTestNode::OnTimer, this));
  }

 private:
  void OnTimer() {
    const auto now_time = this->now();
    const builtin_interfaces::msg::Time stamp = now_time;
    const double t = now_time.seconds();
    const int index =
        static_cast<int>(t / scenario_hold_sec_) % static_cast<int>(scenarios_.size());
    const local_decision::Scenario& sc = scenarios_[index];

    const local_decision::DecisionInput input =
        local_decision::BuildDecisionInput(sc, t, sequence_++);

    local_decision::DecisionContext context;
    const auto process_start = std::chrono::steady_clock::now();
    const bool ok = engine_->ProcessToContext(input, t, &context);
    const auto process_end = std::chrono::steady_clock::now();
    context.decision_latency_ms =
        std::chrono::duration<double, std::milli>(
            process_end - process_start).count();

    if (!ok) {
      RCLCPP_ERROR_THROTTLE(this->get_logger(), *this->get_clock(), 1000,
                            "LocalDecisionEngine process failed in test.");
      return;
    }

    const local_decision::DecisionOutput output = engine_->BuildOutput(context);
    const local_decision::LocalDecisionDebugOutput debug_output =
        engine_->BuildDebugOutput(context);

    decision_frame_pub_->publish(local_decision::ConvertToRos(output.decision_frame));
    scene_status_pub_->publish(local_decision::ConvertToRos(output.scene_status));
    debug_output_pub_->publish(local_decision::ConvertToRos(debug_output));

    if (index != last_index_) {
      const local_decision::NarrowPassageInfo& info = context.narrow_passage_info;
      RCLCPP_INFO_STREAM(this->get_logger(),
                         "[narrow_test] " << sc.name
                         << " scene=" << local_decision::SceneTypeToString(
                                            context.scene_recognition.primary_scene)
                         << " behavior=" << local_decision::BehaviorTypeToString(
                                               context.behavior_decision.behavior_type)
                         << " mode=" << local_decision::PlannerModeToString(
                                           context.behavior_decision.planner_mode)
                         << " narrow=" << info.is_narrow_passage
                         << " passable=" << info.passable
                         << " avail=" << info.available_width
                         << " left=" << info.left_available_width
                         << " right=" << info.right_available_width
                         << " target_v=" << context.behavior_decision.target_speed
                         << " max_v=" << context.planner_constraint.max_speed
                         << " fail=" << local_decision::FailureCodeToString(
                                           context.scene_status.failure_code)
                         << " dyn_cells=" << local_decision::CountDynamicCells(sc.map)
                         << " reason=" << local_decision::ReasonToString(
                                              info.narrow_reason)
                         << " decision_reason=" << context.decision_reason);
      last_index_ = index;
    }

    marker_pub_->publish(local_decision::BuildMarkers(sc, context, stamp));
  }

  rclcpp::TimerBase::SharedPtr timer_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr marker_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>::SharedPtr decision_frame_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::LocalSceneStatusMsg>::SharedPtr scene_status_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::LocalDecisionDebugOutputMsg>::SharedPtr debug_output_pub_;
  std::vector<local_decision::Scenario> scenarios_;
  std::unique_ptr<local_decision::LocalDecisionEngine> engine_;
  double scenario_hold_sec_ = 3.0;
  int last_index_ = -1;
  uint64_t sequence_ = 0;
};

int main(int argc, char** argv) {
  rclcpp::init(argc, argv);
  auto node = std::make_shared<NarrowPassageTestNode>();
  rclcpp::spin(node);
  rclcpp::shutdown();
  return 0;
}
