#pragma once

#include "local_decision/common_types.hpp"
#include "local_decision/dynamic_decision.hpp"

namespace local_decision {

struct VehicleState {
  double x = 0.0;
  double y = 0.0;
  double yaw = 0.0;

  double velocity = 0.0;
  double acceleration = 0.0;
  double steering_angle = 0.0;

  GearType gear = GearType::UNKNOWN;

  double vehicle_length = 0.0;
  double vehicle_width = 0.0;
  double vehicle_rear_overhang = 0.0;
  double vehicle_front_overhang = 0.0;
};

struct GlobalPath {
  Header header;

  std::string global_path_id;
  std::string task_id;
  std::string mission_id;

  Pose start_pose;
  Pose goal_pose;

  std::vector<PathPoint> global_path_points;

  double total_length = 0.0;
  double remaining_length = 0.0;

  bool path_valid = false;
};

struct GlobalPathSummary {
  std::string global_path_id;
  std::string task_id;
  std::string mission_id;

  Pose goal_pose;

  double total_length = 0.0;
  double remaining_length = 0.0;

  bool path_valid = false;
};

struct LocalRouteContext {
  std::string global_path_id;

  double matched_s = 0.0;
  double lateral_offset_to_global_path = 0.0;
  double heading_error_to_global_path = 0.0;

  std::vector<PathPoint> local_reference_points;

  double look_forward_distance = 20.0;
  double look_backward_distance = 3.0;

  bool on_global_path = false;
  bool path_match_valid = false;
};

struct RoadWidthContext {
  std::string query_id;
  std::string global_path_id;

  double matched_s = 0.0;

  double matched_road_width = 0.0;
  double available_drivable_width = 0.0;

  double left_available_width = 0.0;
  double right_available_width = 0.0;

  double left_boundary_offset = 0.0;
  double right_boundary_offset = 0.0;

  bool road_width_valid = false;
  std::string failure_reason;
};

struct NarrowPassageElement {
  std::string narrow_passage_id;

  Polygon boundary;
  LineString centerline;

  double width = 0.0;
  double length = 0.0;

  bool single_vehicle_passable = false;
  bool bidirectional = false;

  double recommended_speed = 0.0;
  double start_s_on_global_path = 0.0;
  double end_s_on_global_path = 0.0;
};

struct IntersectionElement {
  std::string junction_id;

  Polygon junction_boundary;

  double start_s_on_global_path = 0.0;
  double end_s_on_global_path = 0.0;

  bool has_stop_line = false;
  bool has_conflict_zone = false;
};

struct LaneBoundaryElement {
  std::string lane_id;

  LineString left_boundary;
  LineString right_boundary;
  LineString centerline;

  double lane_width = 0.0;

  bool lane_change_left_allowed = false;
  bool lane_change_right_allowed = false;
};

struct RoadBoundaryElement {
  std::string road_id;

  LineString left_road_boundary;
  LineString right_road_boundary;

  double road_width = 0.0;
  double left_boundary_offset = 0.0;
  double right_boundary_offset = 0.0;
};

struct StopLineElement {
  std::string stop_line_id;
  std::string junction_id;

  LineString geometry;

  double s_on_global_path = 0.0;
  double distance_to_vehicle = 0.0;
};

struct ConflictZoneElement {
  std::string conflict_zone_id;
  std::string junction_id;

  Polygon boundary;

  double start_s_on_global_path = 0.0;
  double end_s_on_global_path = 0.0;
};

struct SpeedLimitElement {
  std::string speed_limit_id;

  double speed_limit = 0.0;
  double start_s_on_global_path = 0.0;
  double end_s_on_global_path = 0.0;
};

struct ForbiddenAreaElement {
  std::string forbidden_area_id;
  Polygon boundary;
};

struct MapElementContext {
  std::vector<LaneBoundaryElement> lane_boundaries;
  std::vector<RoadBoundaryElement> road_boundaries;

  std::vector<NarrowPassageElement> narrow_passages;
  std::vector<IntersectionElement> intersections;
  std::vector<StopLineElement> stop_lines;
  std::vector<ConflictZoneElement> conflict_zones;

  std::vector<SpeedLimitElement> speed_limits;
  std::vector<ForbiddenAreaElement> forbidden_areas;

  bool map_element_valid = false;
  std::string map_element_failure_reason;
};

struct ObstacleMapCell {
  int row = 0;
  int col = 0;

  double x = 0.0;
  double y = 0.0;
  bool has_world_position = false;

  // Normalized occupancy probability in [0, 1].
  double occupancy_probability = 0.0;

  bool occupied = false;
  bool unknown = false;
  bool dynamic = false;
};

struct ObstacleMapRegion {
  std::string region_id;

  Polygon boundary;
  Pose center;

  double length = 0.0;
  double width = 0.0;
  double occupancy_probability = 1.0;

  bool occupied = true;
  bool dynamic = false;
  bool virtual_boundary = false;
};

struct ObstacleMapContext {
  Header header;

  std::string map_id;

  Pose origin;
  double resolution = 0.0;
  int width = 0;
  int height = 0;

  // Optional row-major dense grid, using OccupancyGrid semantics:
  // -1 unknown, 0 free, 100 occupied.
  std::vector<int8_t> occupancy_grid;

  // Optional sparse cells and extracted connected regions. A caller can fill
  // either dense grid, sparse cells, regions, or any combination of them.
  std::vector<ObstacleMapCell> occupied_cells;
  std::vector<ObstacleMapRegion> occupied_regions;

  double look_forward_distance = 30.0;
  double look_backward_distance = 5.0;

  bool obstacle_map_valid = false;
  std::string failure_reason;
};

struct PredictedTrajectory {
  std::vector<PathPoint> points;
};

struct ObstacleInfo {
  std::string obstacle_id;

  ObstacleType obstacle_type = ObstacleType::UNKNOWN;

  Polygon obstacle_polygon;
  Pose obstacle_pose;

  double obstacle_velocity = 0.0;
  double obstacle_heading = 0.0;

  std::vector<PredictedTrajectory> predicted_trajectories;

  bool is_static = false;
  bool is_dynamic = false;
};

struct LocalPlannerStatus {
  std::string task_id;
  std::string global_path_id;
  uint64_t decision_sequence = 0;

  PlannerStatus planner_status = PlannerStatus::PLANNER_UNKNOWN;
  FailureCode failure_code = FailureCode::FAIL_NONE;

  SceneType active_scene = SceneType::SCENE_UNKNOWN;
  BehaviorType active_behavior = BehaviorType::BEHAVIOR_UNKNOWN;

  bool planning_completed = false;
  bool local_path_available = false;
  bool trajectory_safe = false;
  bool reference_line_blocked = false;

  std::string blocking_obstacle_id;
  std::string failure_reason;

  double planner_latency_ms = 0.0;
  bool solver_called = false;
  bool solver_success = false;
  bool command_accepted = false;
  double reference_velocity = 0.0;
  double planned_velocity = 0.0;
  double published_velocity = 0.0;
  std::string safety_result;
};

struct EnvironmentContext {
  std::string query_id;

  bool environment_valid = false;
  WeatherType weather_type = WeatherType::WEATHER_UNKNOWN;

  double rain_intensity = 0.0;
  double snow_intensity = 0.0;
  double visibility_distance = 0.0;
  double road_friction = 1.0;
  double wind_speed = 0.0;

  bool low_visibility = false;
  bool slippery_road = false;
  bool severe_weather = false;

  std::string failure_reason;
};

struct EnvironmentRiskInfo {
  bool has_environment_risk = false;

  bool low_visibility = false;
  bool slippery_road = false;
  bool severe_weather = false;

  double speed_limit_ratio = 1.0;
  double acceleration_limit_ratio = 1.0;
  double deceleration_limit_ratio = 1.0;
  double safety_buffer_scale = 1.0;
};

struct ObstacleRiskInfo {
  std::string obstacle_id;

  double distance_to_vehicle = 0.0;
  double s_on_reference = 0.0;
  double longitudinal_distance = 0.0;
  double lateral_offset = 0.0;
  double relative_velocity = 0.0;
  double time_to_collision = 1000.0;
  double predicted_min_distance = 1000.0;

  bool in_front = false;
  bool on_reference_path = false;
  bool blocks_reference = false;
  bool is_static = false;
  bool is_dynamic = false;

  ObstacleRiskLevel risk_level = ObstacleRiskLevel::RISK_NONE;
  double risk_score = 0.0;
};

// 障碍物列表的风险分析结果。
// 注意：障碍物地图（ObstacleMapContext）的窄通道相关分析已迁移到
// INarrowPassageDetector，本结构不再包含 obstacle_map_* 摘要字段。
struct ObstacleAnalysis {
  std::vector<ObstacleRiskInfo> obstacle_risks;

  std::string highest_risk_obstacle_id;
  ObstacleRiskLevel highest_risk_level = ObstacleRiskLevel::RISK_NONE;

  bool has_blocking_obstacle = false;
  bool has_dynamic_risk = false;
  bool reference_line_blocked = false;

  bool left_side_clear = true;
  bool right_side_clear = true;

  double nearest_static_distance = 1000.0;
  double nearest_dynamic_distance = 1000.0;
};

// 窄通道识别结果。
// 字段对应《基于障碍物地图的窄通道识别算法方案》文档第十三节的 NarrowPassageInfo。
// 说明：为兼容既有代码保留了 passage_width / single_vehicle_passable 等旧字段，
// 新增字段由 INarrowPassageDetector 填充：
//   - passage_width      语义等价于 available_width（最小可通行宽度）
//   - single_vehicle_passable 语义等价于 passable
enum class ChannelWidthClass {
  UNKNOWN = 0,
  WIDE = 1,
  MEDIUM = 2,
  NARROW = 3,
  EXTREME_NARROW = 4,
};

struct NarrowPassageInfo {
  bool is_narrow_passage = false;
  std::string narrow_passage_id;

  double passage_width = 0.0;
  double vehicle_required_width = 0.0;
  double safety_margin = 0.0;

  bool single_vehicle_passable = false;
  bool need_yield = false;
  bool opposite_vehicle_detected = false;

  // ---- 新增：来自基于障碍物地图的切片识别算法（文档 §13） ----
  double road_width = 0.0;             // 路网道路边界宽度
  double available_width = 0.0;        // 考虑障碍物后的实际可通行宽度
  double left_available_width = 0.0;   // 左侧可用空间
  double right_available_width = 0.0;  // 右侧可用空间

  double narrow_start_s = 0.0;         // 窄通道起点（沿参考线 s）
  double narrow_end_s = 0.0;           // 窄通道终点（沿参考线 s）
  double narrow_length = 0.0;          // 窄通道长度

  bool passable = true;                // 是否可通行
  bool need_slow_down = false;         // 是否需要降速
  bool need_stop = false;              // 是否需要停车

  NarrowReason narrow_reason = NarrowReason::UNKNOWN_NARROW;  // 形成原因
  ChannelWidthClass channel_width_class = ChannelWidthClass::UNKNOWN;
  double width_ratio = 0.0;
  bool geometry_passable = true;
  bool kinematic_passable = true;
  double geometry_required_width = 0.0;
  double minimum_turning_radius = 0.0;
  double maximum_centerline_curvature = 0.0;
  double geometry_failure_s = -1.0;
  double geometry_failure_x = 0.0;
  double geometry_failure_y = 0.0;
  double kinematic_failure_s = -1.0;
  double kinematic_failure_x = 0.0;
  double kinematic_failure_y = 0.0;
  double kinematic_failure_curvature = 0.0;
  double recommended_speed = 0.0;
  std::vector<double> channel_profile_s;
  std::vector<double> channel_profile_left_width;
  std::vector<double> channel_profile_right_width;
  std::vector<double> channel_profile_available_width;
  std::vector<double> channel_profile_center_offset;
  std::vector<PathPoint> generated_centerline;
  // Attributes remain available when no entrance path is published.
  bool entry_center_valid = false;
  // Reference geometry is ready; this is not vehicle execution authorization.
  bool entry_path_ready = false;
  double entry_s = -1.0;
  double entry_distance = -1.0;
  double entry_center_x = 0.0;
  double entry_center_y = 0.0;
  double entry_center_yaw = 0.0;
  double entry_path_start_s = -1.0;
  int entry_observation_frames = 0;
};

struct FollowingSceneInfo {
  bool is_following_scene = false;

  std::string lead_object_id;

  double lead_distance = 0.0;
  double lead_velocity = 0.0;
  double relative_velocity = 0.0;

  double desired_follow_distance = 0.0;
};

struct ObstacleSceneInfo {
  bool is_obstacle_avoidance_scene = false;

  std::string blocking_obstacle_id;

  bool reference_line_blocked = false;
  bool left_passable = false;
  bool right_passable = false;

  PassSide recommended_pass_side = PassSide::PASS_NONE;
};

struct LaneChangeSceneInfo {
  bool is_lane_change_scene = false;

  bool target_lane_available = false;
  bool target_lane_safe = false;
  PassSide target_side = PassSide::PASS_NONE;

  double target_lane_gap_front = 0.0;
  double target_lane_gap_rear = 0.0;
};

struct IntersectionSceneInfo {
  bool is_intersection_scene = false;

  std::string junction_id;

  double distance_to_junction = 0.0;
  double distance_to_stop_line = 0.0;

  bool need_slow_down = false;
  bool need_stop = false;
};

struct SceneRecognition {
  SceneType primary_scene = SceneType::SCENE_UNKNOWN;
  std::vector<SceneType> secondary_scenes;

  NarrowPassageInfo narrow_passage_info;
  FollowingSceneInfo following_info;
  ObstacleSceneInfo obstacle_info;
  LaneChangeSceneInfo lane_change_info;
  IntersectionSceneInfo intersection_info;
  EnvironmentRiskInfo environment_risk_info;

  double confidence = 0.0;
};

struct BehaviorDecision {
  BehaviorType behavior_type = BehaviorType::BEHAVIOR_UNKNOWN;
  PlannerMode planner_mode = PlannerMode::PLANNER_MODE_UNKNOWN;

  double target_speed = 0.0;
  double target_acceleration = 0.0;
  // Curvature/width-aware preview recommended by local decision for MPC.
  double target_lookahead_distance = 0.0;

  bool need_stop = false;
  double stop_distance = 0.0;

  bool allow_reverse = false;
  bool allow_lane_change = false;
  bool allow_obstacle_avoidance = false;

  std::string target_reference_line_id;

  // 动态有效性、序号、源时间、目标和原因，映射至BehaviorDecisionMsg。
  bool decision_valid = false;
  std::uint64_t decision_sequence = 0;
  std::uint64_t source_trajectory_stamp_ns = 0;
  std::string target_obstacle_id;
  std::string decision_reason;
  // 仅用于C++诊断和日志的净距/冲突时刻，未映射至ROS消息。
  double decision_gap = 0.0;
  double decision_tau = 0.0;

  int priority = 0;
};

struct PlannerConstraint {
  double max_speed = 0.0;
  double min_speed = 0.0;

  double max_acceleration = 0.0;
  double max_deceleration = 0.0;
  double max_jerk = 0.0;

  double max_curvature = 0.0;

  double lateral_bound_left = 0.0;
  double lateral_bound_right = 0.0;

  double safety_buffer_static = 0.0;
  double safety_buffer_dynamic = 0.0;

  bool strict_reference_tracking = false;
  bool allow_cross_reference_line = false;
  bool allow_reverse = false;
};

struct ObstacleDecision {
  std::string obstacle_id;
  PassSide pass_side = PassSide::PASS_NONE;

  bool need_yield = false;
  bool ignore = false;

  double safe_distance = 0.0;
};

struct ObstacleDecisionList {
  std::vector<ObstacleDecision> decisions;
};

struct LocalDecisionFrame {
  Header header;

  VehicleState vehicle_state;

  GlobalPathSummary global_path_summary;
  LocalRouteContext local_route_context;

  RoadWidthContext road_width_context;
  MapElementContext map_element_context;
  ObstacleMapContext obstacle_map_context;
  EnvironmentContext environment_context;

  SceneRecognition scene_recognition;
  ObstacleAnalysis obstacle_analysis;
  BehaviorDecision behavior_decision;
  PlannerConstraint planner_constraint;
  ObstacleDecisionList obstacle_decision_list;
};

struct LocalSceneStatus {
  Header header;

  std::string task_id;
  std::string mission_id;
  std::string global_path_id;

  SceneType current_scene = SceneType::SCENE_UNKNOWN;
  BehaviorType current_behavior = BehaviorType::BEHAVIOR_UNKNOWN;

  bool path_match_valid = false;
  bool local_planner_failed = false;
  bool continuous_planner_failed = false;
  bool no_valid_trajectory = false;
  bool reference_blocked = false;

  FailureCode failure_code = FailureCode::FAIL_NONE;

  std::string blocking_obstacle_id;

  double failure_duration = 0.0;
  int failure_count = 0;

  bool recovery_required = false;
};

struct LocalDecisionDebugOutput {
  Header header;

  // Full input fields that are not present in LocalDecisionFrame summaries.
  GlobalPath input_global_path;
  std::vector<ObstacleInfo> input_obstacles;
  LocalPlannerStatus input_planner_status;

  VehicleState vehicle_state;
  GlobalPathSummary global_path_summary;
  LocalRouteContext local_route_context;
  RoadWidthContext road_width_context;
  MapElementContext map_element_context;
  ObstacleMapContext obstacle_map_context;
  EnvironmentContext environment_context;

  NarrowPassageInfo narrow_passage_info;
  SceneRecognition scene_recognition;
  ObstacleAnalysis obstacle_analysis;
  BehaviorDecision raw_behavior_decision;
  BehaviorDecision behavior_decision;
  PlannerConstraint planner_constraint;
  ObstacleDecisionList obstacle_decision_list;
  LocalSceneStatus scene_status;

  std::string decision_reason;
  double decision_confidence = 0.0;
  double decision_latency_ms = 0.0;
};

struct DecisionInput {
  VehicleState vehicle_state;
  GlobalPath global_path;
  RoadWidthContext road_width_context;
  MapElementContext map_element_context;
  ObstacleMapContext obstacle_map_context;
  EnvironmentContext environment_context;
  std::vector<ObstacleInfo> obstacles;
  LocalPlannerStatus planner_status;

  // Legacy gates only: force_all_scenes ignores map scene availability/narrow flags.
  bool map_scene_narrow = false;
  bool map_scene_valid = false;

  // Prepared by DynamicDecisionInterface for an eventual call site. The current
  // LocalDecisionEngine does not consume or mutate these fields.
  dynamic_decision::DynamicDecisionInput dynamic_decision_input;
  bool dynamic_decision_input_valid = false;
  std::string dynamic_decision_input_error;
};

// Internal snapshot for one decision cycle.
//
// DecisionInput is the external input and DecisionOutput is the external output.
// DecisionContext keeps the intermediate products together so future modules
// such as obstacle decision, scene fusion, behavior stabilization, debug, and
// replay can share the same frame-level data without growing long argument
// lists.
struct DecisionContext {
  DecisionInput input;

  double current_time = 0.0;

  GlobalPathSummary global_path_summary;
  LocalRouteContext route_context;

  ObstacleAnalysis obstacle_analysis;
  // 窄通道识别结果（基于障碍物地图的切片算法），在场景识别之前生成，
  // 供场景识别、约束生成、行为选择及调试回放共享。
  NarrowPassageInfo narrow_passage_info;
  bool dynamic_decision_called = false;
  std::uint64_t dynamic_decision_sequence = 0;
  dynamic_decision::DynamicDecisionOutput dynamic_output;
  std::string dynamic_decision_status;
  SceneRecognition scene_recognition;
  BehaviorDecision raw_behavior_decision;
  BehaviorDecision behavior_decision;
  PlannerConstraint planner_constraint;
  ObstacleDecisionList obstacle_decision_list;

  LocalSceneStatus scene_status;

  std::string decision_reason;
  double decision_confidence = 0.0;
  double decision_latency_ms = 0.0;
};

// Business output of the local decision engine.
// Debug data is intentionally generated separately by BuildDebugOutput()
// and should not be treated as a required planning output.
struct DecisionOutput {
  LocalDecisionFrame decision_frame;
  LocalSceneStatus scene_status;
};

}  // namespace local_decision
