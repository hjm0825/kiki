#include "local_decision/ros_msg_converter.hpp"

#include <cstdint>

namespace local_decision {

using namespace ld_local_decision_output_msgs::msg;

namespace {

// 编译期校验内部行为枚举与ROS消息的数值映射。
static_assert(static_cast<int32_t>(BehaviorType::BEHAVIOR_UNKNOWN) == BehaviorDecisionMsg::BEHAVIOR_UNKNOWN);
static_assert(static_cast<int32_t>(BehaviorType::BEHAVIOR_KEEP_LANE) == BehaviorDecisionMsg::BEHAVIOR_KEEP);
static_assert(static_cast<int32_t>(BehaviorType::BEHAVIOR_FOLLOW) == BehaviorDecisionMsg::BEHAVIOR_FOLLOW);
static_assert(static_cast<int32_t>(BehaviorType::BEHAVIOR_STOP_WAIT) == BehaviorDecisionMsg::BEHAVIOR_STOP);
static_assert(static_cast<int32_t>(BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE) == BehaviorDecisionMsg::BEHAVIOR_OVERTAKE);

// The internal enum also contains scene-specific values (lane-change,
// narrow-passage, intersection and replan). The synchronized ROS interface
// intentionally exposes only UNKNOWN/KEEP/FOLLOW/STOP/OVERTAKE. Never publish
// an internal enum value directly: downstream planners must not receive the
// unsupported numeric actions 5, 6, ... .
int32_t ToBehaviorMessageType(BehaviorType type) {
  switch (type) {
    case BehaviorType::BEHAVIOR_KEEP_LANE:
    case BehaviorType::BEHAVIOR_NARROW_PASSAGE_PASS:
    case BehaviorType::BEHAVIOR_INTERSECTION_PASS:
      return BehaviorDecisionMsg::BEHAVIOR_KEEP;
    case BehaviorType::BEHAVIOR_FOLLOW:
      return BehaviorDecisionMsg::BEHAVIOR_FOLLOW;
    case BehaviorType::BEHAVIOR_STOP_WAIT:
    case BehaviorType::BEHAVIOR_REPLAN_REQUEST:
      return BehaviorDecisionMsg::BEHAVIOR_STOP;
    case BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE:
    case BehaviorType::BEHAVIOR_LANE_CHANGE_LEFT:
    case BehaviorType::BEHAVIOR_LANE_CHANGE_RIGHT:
      return BehaviorDecisionMsg::BEHAVIOR_OVERTAKE;
    case BehaviorType::BEHAVIOR_UNKNOWN:
    default:
      return BehaviorDecisionMsg::BEHAVIOR_UNKNOWN;
  }
}

HeaderMsg ToMsg(const Header& data);
PoseMsg ToMsg(const Pose& data);
PathPointMsg ToMsg(const PathPoint& data);
PolygonMsg ToMsg(const Polygon& data);
LineStringMsg ToMsg(const LineString& data);
VehicleStateMsg ToMsg(const VehicleState& data);
GlobalPathMsg ToMsg(const GlobalPath& data);
GlobalPathSummaryMsg ToMsg(const GlobalPathSummary& data);
LocalRouteContextMsg ToMsg(const LocalRouteContext& data);
RoadWidthContextMsg ToMsg(const RoadWidthContext& data);
NarrowPassageElementMsg ToMsg(const NarrowPassageElement& data);
IntersectionElementMsg ToMsg(const IntersectionElement& data);
LaneBoundaryElementMsg ToMsg(const LaneBoundaryElement& data);
RoadBoundaryElementMsg ToMsg(const RoadBoundaryElement& data);
StopLineElementMsg ToMsg(const StopLineElement& data);
ConflictZoneElementMsg ToMsg(const ConflictZoneElement& data);
SpeedLimitElementMsg ToMsg(const SpeedLimitElement& data);
ForbiddenAreaElementMsg ToMsg(const ForbiddenAreaElement& data);
MapElementContextMsg ToMsg(const MapElementContext& data);
ObstacleMapCellMsg ToMsg(const ObstacleMapCell& data);
ObstacleMapRegionMsg ToMsg(const ObstacleMapRegion& data);
ObstacleMapContextMsg ToMsg(const ObstacleMapContext& data);
PredictedTrajectoryMsg ToMsg(const PredictedTrajectory& data);
ObstacleInfoMsg ToMsg(const ObstacleInfo& data);
LocalPlannerStatusMsg ToMsg(const LocalPlannerStatus& data);
EnvironmentContextMsg ToMsg(const EnvironmentContext& data);
EnvironmentRiskInfoMsg ToMsg(const EnvironmentRiskInfo& data);
ObstacleRiskInfoMsg ToMsg(const ObstacleRiskInfo& data);
ObstacleAnalysisMsg ToMsg(const ObstacleAnalysis& data);
NarrowPassageInfoMsg ToMsg(const NarrowPassageInfo& data);
FollowingSceneInfoMsg ToMsg(const FollowingSceneInfo& data);
ObstacleSceneInfoMsg ToMsg(const ObstacleSceneInfo& data);
LaneChangeSceneInfoMsg ToMsg(const LaneChangeSceneInfo& data);
IntersectionSceneInfoMsg ToMsg(const IntersectionSceneInfo& data);
SceneRecognitionMsg ToMsg(const SceneRecognition& data);
BehaviorDecisionMsg ToMsg(const BehaviorDecision& data);
PlannerConstraintMsg ToMsg(const PlannerConstraint& data);
ObstacleDecisionMsg ToMsg(const ObstacleDecision& data);
ObstacleDecisionListMsg ToMsg(const ObstacleDecisionList& data);
LocalSceneStatusMsg ToMsg(const LocalSceneStatus& data);
LocalDecisionFrameMsg ToMsg(const LocalDecisionFrame& data);
LocalDecisionDebugOutputMsg ToMsg(const LocalDecisionDebugOutput& data);

template <typename OutMsg, typename InData>
std::vector<OutMsg> ToMsgVector(const std::vector<InData>& data) {
  std::vector<OutMsg> msg;
  msg.reserve(data.size());
  for (const auto& item : data) {
    msg.push_back(ToMsg(item));
  }
  return msg;
}

template <typename EnumType>
std::vector<int32_t> ToIntVector(const std::vector<EnumType>& data) {
  std::vector<int32_t> msg;
  msg.reserve(data.size());
  for (const auto& item : data) {
    msg.push_back(static_cast<int32_t>(item));
  }
  return msg;
}

HeaderMsg ToMsg(const Header& data) {
  HeaderMsg msg;
  msg.seq = data.seq;
  msg.timestamp = data.timestamp;
  msg.frame_id = data.frame_id;
  msg.source = data.source;
  return msg;
}

PoseMsg ToMsg(const Pose& data) {
  PoseMsg msg;
  msg.x = data.x;
  msg.y = data.y;
  msg.yaw = data.yaw;
  return msg;
}

PathPointMsg ToMsg(const PathPoint& data) {
  PathPointMsg msg;
  msg.x = data.x;
  msg.y = data.y;
  msg.yaw = data.yaw;
  msg.s = data.s;
  msg.l = data.l;
  msg.velocity = data.velocity;
  msg.curvature = data.curvature;
  return msg;
}

PolygonMsg ToMsg(const Polygon& data) {
  PolygonMsg msg;
  msg.points = ToMsgVector<PoseMsg>(data.points);
  return msg;
}

LineStringMsg ToMsg(const LineString& data) {
  LineStringMsg msg;
  msg.points = ToMsgVector<PoseMsg>(data.points);
  return msg;
}

VehicleStateMsg ToMsg(const VehicleState& data) {
  VehicleStateMsg msg;
  msg.x = data.x;
  msg.y = data.y;
  msg.yaw = data.yaw;
  msg.velocity = data.velocity;
  msg.acceleration = data.acceleration;
  msg.steering_angle = data.steering_angle;
  msg.gear = static_cast<int32_t>(data.gear);
  msg.vehicle_length = data.vehicle_length;
  msg.vehicle_width = data.vehicle_width;
  msg.vehicle_rear_overhang = data.vehicle_rear_overhang;
  msg.vehicle_front_overhang = data.vehicle_front_overhang;
  return msg;
}

GlobalPathMsg ToMsg(const GlobalPath& data) {
  GlobalPathMsg msg;
  msg.header = ToMsg(data.header);
  msg.global_path_id = data.global_path_id;
  msg.task_id = data.task_id;
  msg.mission_id = data.mission_id;
  msg.start_pose = ToMsg(data.start_pose);
  msg.goal_pose = ToMsg(data.goal_pose);
  msg.global_path_points = ToMsgVector<PathPointMsg>(data.global_path_points);
  msg.total_length = data.total_length;
  msg.remaining_length = data.remaining_length;
  msg.path_valid = data.path_valid;
  return msg;
}

GlobalPathSummaryMsg ToMsg(const GlobalPathSummary& data) {
  GlobalPathSummaryMsg msg;
  msg.global_path_id = data.global_path_id;
  msg.task_id = data.task_id;
  msg.mission_id = data.mission_id;
  msg.goal_pose = ToMsg(data.goal_pose);
  msg.total_length = data.total_length;
  msg.remaining_length = data.remaining_length;
  msg.path_valid = data.path_valid;
  return msg;
}

LocalRouteContextMsg ToMsg(const LocalRouteContext& data) {
  LocalRouteContextMsg msg;
  msg.global_path_id = data.global_path_id;
  msg.matched_s = data.matched_s;
  msg.lateral_offset_to_global_path = data.lateral_offset_to_global_path;
  msg.heading_error_to_global_path = data.heading_error_to_global_path;
  msg.local_reference_points =
      ToMsgVector<PathPointMsg>(data.local_reference_points);
  msg.look_forward_distance = data.look_forward_distance;
  msg.look_backward_distance = data.look_backward_distance;
  msg.on_global_path = data.on_global_path;
  msg.path_match_valid = data.path_match_valid;
  return msg;
}

RoadWidthContextMsg ToMsg(const RoadWidthContext& data) {
  RoadWidthContextMsg msg;
  msg.query_id = data.query_id;
  msg.global_path_id = data.global_path_id;
  msg.matched_s = data.matched_s;
  msg.matched_road_width = data.matched_road_width;
  msg.available_drivable_width = data.available_drivable_width;
  msg.left_available_width = data.left_available_width;
  msg.right_available_width = data.right_available_width;
  msg.left_boundary_offset = data.left_boundary_offset;
  msg.right_boundary_offset = data.right_boundary_offset;
  msg.road_width_valid = data.road_width_valid;
  msg.failure_reason = data.failure_reason;
  return msg;
}

NarrowPassageElementMsg ToMsg(const NarrowPassageElement& data) {
  NarrowPassageElementMsg msg;
  msg.narrow_passage_id = data.narrow_passage_id;
  msg.boundary = ToMsg(data.boundary);
  msg.centerline = ToMsg(data.centerline);
  msg.width = data.width;
  msg.length = data.length;
  msg.single_vehicle_passable = data.single_vehicle_passable;
  msg.bidirectional = data.bidirectional;
  msg.recommended_speed = data.recommended_speed;
  msg.start_s_on_global_path = data.start_s_on_global_path;
  msg.end_s_on_global_path = data.end_s_on_global_path;
  return msg;
}

IntersectionElementMsg ToMsg(const IntersectionElement& data) {
  IntersectionElementMsg msg;
  msg.junction_id = data.junction_id;
  msg.junction_boundary = ToMsg(data.junction_boundary);
  msg.start_s_on_global_path = data.start_s_on_global_path;
  msg.end_s_on_global_path = data.end_s_on_global_path;
  msg.has_stop_line = data.has_stop_line;
  msg.has_conflict_zone = data.has_conflict_zone;
  return msg;
}

LaneBoundaryElementMsg ToMsg(const LaneBoundaryElement& data) {
  LaneBoundaryElementMsg msg;
  msg.lane_id = data.lane_id;
  msg.left_boundary = ToMsg(data.left_boundary);
  msg.right_boundary = ToMsg(data.right_boundary);
  msg.centerline = ToMsg(data.centerline);
  msg.lane_width = data.lane_width;
  msg.lane_change_left_allowed = data.lane_change_left_allowed;
  msg.lane_change_right_allowed = data.lane_change_right_allowed;
  return msg;
}

RoadBoundaryElementMsg ToMsg(const RoadBoundaryElement& data) {
  RoadBoundaryElementMsg msg;
  msg.road_id = data.road_id;
  msg.left_road_boundary = ToMsg(data.left_road_boundary);
  msg.right_road_boundary = ToMsg(data.right_road_boundary);
  msg.road_width = data.road_width;
  msg.left_boundary_offset = data.left_boundary_offset;
  msg.right_boundary_offset = data.right_boundary_offset;
  return msg;
}

StopLineElementMsg ToMsg(const StopLineElement& data) {
  StopLineElementMsg msg;
  msg.stop_line_id = data.stop_line_id;
  msg.junction_id = data.junction_id;
  msg.geometry = ToMsg(data.geometry);
  msg.s_on_global_path = data.s_on_global_path;
  msg.distance_to_vehicle = data.distance_to_vehicle;
  return msg;
}

ConflictZoneElementMsg ToMsg(const ConflictZoneElement& data) {
  ConflictZoneElementMsg msg;
  msg.conflict_zone_id = data.conflict_zone_id;
  msg.junction_id = data.junction_id;
  msg.boundary = ToMsg(data.boundary);
  msg.start_s_on_global_path = data.start_s_on_global_path;
  msg.end_s_on_global_path = data.end_s_on_global_path;
  return msg;
}

SpeedLimitElementMsg ToMsg(const SpeedLimitElement& data) {
  SpeedLimitElementMsg msg;
  msg.speed_limit_id = data.speed_limit_id;
  msg.speed_limit = data.speed_limit;
  msg.start_s_on_global_path = data.start_s_on_global_path;
  msg.end_s_on_global_path = data.end_s_on_global_path;
  return msg;
}

ForbiddenAreaElementMsg ToMsg(const ForbiddenAreaElement& data) {
  ForbiddenAreaElementMsg msg;
  msg.forbidden_area_id = data.forbidden_area_id;
  msg.boundary = ToMsg(data.boundary);
  return msg;
}

MapElementContextMsg ToMsg(const MapElementContext& data) {
  MapElementContextMsg msg;
  msg.lane_boundaries =
      ToMsgVector<LaneBoundaryElementMsg>(data.lane_boundaries);
  msg.road_boundaries =
      ToMsgVector<RoadBoundaryElementMsg>(data.road_boundaries);
  msg.narrow_passages =
      ToMsgVector<NarrowPassageElementMsg>(data.narrow_passages);
  msg.intersections = ToMsgVector<IntersectionElementMsg>(data.intersections);
  msg.stop_lines = ToMsgVector<StopLineElementMsg>(data.stop_lines);
  msg.conflict_zones =
      ToMsgVector<ConflictZoneElementMsg>(data.conflict_zones);
  msg.speed_limits = ToMsgVector<SpeedLimitElementMsg>(data.speed_limits);
  msg.forbidden_areas =
      ToMsgVector<ForbiddenAreaElementMsg>(data.forbidden_areas);
  msg.map_element_valid = data.map_element_valid;
  msg.map_element_failure_reason = data.map_element_failure_reason;
  return msg;
}

ObstacleMapCellMsg ToMsg(const ObstacleMapCell& data) {
  ObstacleMapCellMsg msg;
  msg.row = data.row;
  msg.col = data.col;
  msg.x = data.x;
  msg.y = data.y;
  msg.has_world_position = data.has_world_position;
  msg.occupancy_probability = data.occupancy_probability;
  msg.occupied = data.occupied;
  msg.unknown = data.unknown;
  msg.dynamic = data.dynamic;
  return msg;
}

ObstacleMapRegionMsg ToMsg(const ObstacleMapRegion& data) {
  ObstacleMapRegionMsg msg;
  msg.region_id = data.region_id;
  msg.boundary = ToMsg(data.boundary);
  msg.center = ToMsg(data.center);
  msg.length = data.length;
  msg.width = data.width;
  msg.occupancy_probability = data.occupancy_probability;
  msg.occupied = data.occupied;
  msg.dynamic = data.dynamic;
  msg.virtual_boundary = data.virtual_boundary;
  return msg;
}

ObstacleMapContextMsg ToMsg(const ObstacleMapContext& data) {
  ObstacleMapContextMsg msg;
  msg.header = ToMsg(data.header);
  msg.map_id = data.map_id;
  msg.origin = ToMsg(data.origin);
  msg.resolution = data.resolution;
  msg.width = data.width;
  msg.height = data.height;
  // occupancy_grid 数据量较大，输出帧中不携带，仅保留稀疏 cells/regions。
  // msg.occupancy_grid = data.occupancy_grid;
  msg.occupied_cells = ToMsgVector<ObstacleMapCellMsg>(data.occupied_cells);
  msg.occupied_regions =
      ToMsgVector<ObstacleMapRegionMsg>(data.occupied_regions);
  msg.look_forward_distance = data.look_forward_distance;
  msg.look_backward_distance = data.look_backward_distance;
  msg.obstacle_map_valid = data.obstacle_map_valid;
  msg.failure_reason = data.failure_reason;
  return msg;
}

PredictedTrajectoryMsg ToMsg(const PredictedTrajectory& data) {
  PredictedTrajectoryMsg msg;
  msg.points = ToMsgVector<PathPointMsg>(data.points);
  return msg;
}

ObstacleInfoMsg ToMsg(const ObstacleInfo& data) {
  ObstacleInfoMsg msg;
  msg.obstacle_id = data.obstacle_id;
  msg.obstacle_type = static_cast<int32_t>(data.obstacle_type);
  msg.obstacle_polygon = ToMsg(data.obstacle_polygon);
  msg.obstacle_pose = ToMsg(data.obstacle_pose);
  msg.obstacle_velocity = data.obstacle_velocity;
  msg.obstacle_heading = data.obstacle_heading;
  msg.predicted_trajectories =
      ToMsgVector<PredictedTrajectoryMsg>(data.predicted_trajectories);
  msg.is_static = data.is_static;
  msg.is_dynamic = data.is_dynamic;
  return msg;
}

LocalPlannerStatusMsg ToMsg(const LocalPlannerStatus& data) {
  LocalPlannerStatusMsg msg;
  msg.task_id = data.task_id;
  msg.global_path_id = data.global_path_id;
  msg.decision_sequence = data.decision_sequence;
  msg.planner_status = static_cast<int32_t>(data.planner_status);
  msg.failure_code = static_cast<int32_t>(data.failure_code);
  msg.active_scene = static_cast<int32_t>(data.active_scene);
  msg.active_behavior = static_cast<int32_t>(data.active_behavior);
  msg.planning_completed = data.planning_completed;
  msg.local_path_available = data.local_path_available;
  msg.trajectory_safe = data.trajectory_safe;
  msg.reference_line_blocked = data.reference_line_blocked;
  msg.blocking_obstacle_id = data.blocking_obstacle_id;
  msg.failure_reason = data.failure_reason;
  msg.planner_latency_ms = data.planner_latency_ms;
  msg.solver_called = data.solver_called;
  msg.solver_success = data.solver_success;
  msg.command_accepted = data.command_accepted;
  msg.reference_velocity = data.reference_velocity;
  msg.planned_velocity = data.planned_velocity;
  msg.published_velocity = data.published_velocity;
  msg.safety_result = data.safety_result;
  return msg;
}

EnvironmentContextMsg ToMsg(const EnvironmentContext& data) {
  EnvironmentContextMsg msg;
  msg.query_id = data.query_id;
  msg.environment_valid = data.environment_valid;
  msg.weather_type = static_cast<int32_t>(data.weather_type);
  msg.rain_intensity = data.rain_intensity;
  msg.snow_intensity = data.snow_intensity;
  msg.visibility_distance = data.visibility_distance;
  msg.road_friction = data.road_friction;
  msg.wind_speed = data.wind_speed;
  msg.low_visibility = data.low_visibility;
  msg.slippery_road = data.slippery_road;
  msg.severe_weather = data.severe_weather;
  msg.failure_reason = data.failure_reason;
  return msg;
}

EnvironmentRiskInfoMsg ToMsg(const EnvironmentRiskInfo& data) {
  EnvironmentRiskInfoMsg msg;
  msg.has_environment_risk = data.has_environment_risk;
  msg.low_visibility = data.low_visibility;
  msg.slippery_road = data.slippery_road;
  msg.severe_weather = data.severe_weather;
  msg.speed_limit_ratio = data.speed_limit_ratio;
  msg.acceleration_limit_ratio = data.acceleration_limit_ratio;
  msg.deceleration_limit_ratio = data.deceleration_limit_ratio;
  msg.safety_buffer_scale = data.safety_buffer_scale;
  return msg;
}

ObstacleRiskInfoMsg ToMsg(const ObstacleRiskInfo& data) {
  ObstacleRiskInfoMsg msg;
  msg.obstacle_id = data.obstacle_id;
  msg.distance_to_vehicle = data.distance_to_vehicle;
  msg.s_on_reference = data.s_on_reference;
  msg.longitudinal_distance = data.longitudinal_distance;
  msg.lateral_offset = data.lateral_offset;
  msg.relative_velocity = data.relative_velocity;
  msg.time_to_collision = data.time_to_collision;
  msg.predicted_min_distance = data.predicted_min_distance;
  msg.in_front = data.in_front;
  msg.on_reference_path = data.on_reference_path;
  msg.blocks_reference = data.blocks_reference;
  msg.is_static = data.is_static;
  msg.is_dynamic = data.is_dynamic;
  msg.risk_level = static_cast<int32_t>(data.risk_level);
  msg.risk_score = data.risk_score;
  return msg;
}

ObstacleAnalysisMsg ToMsg(const ObstacleAnalysis& data) {
  ObstacleAnalysisMsg msg;
  msg.obstacle_risks = ToMsgVector<ObstacleRiskInfoMsg>(data.obstacle_risks);
  msg.highest_risk_obstacle_id = data.highest_risk_obstacle_id;
  msg.highest_risk_level = static_cast<int32_t>(data.highest_risk_level);
  msg.has_blocking_obstacle = data.has_blocking_obstacle;
  msg.has_dynamic_risk = data.has_dynamic_risk;
  msg.reference_line_blocked = data.reference_line_blocked;
  msg.left_side_clear = data.left_side_clear;
  msg.right_side_clear = data.right_side_clear;
  msg.nearest_static_distance = data.nearest_static_distance;
  msg.nearest_dynamic_distance = data.nearest_dynamic_distance;
  return msg;
}

NarrowPassageInfoMsg ToMsg(const NarrowPassageInfo& data) {
  NarrowPassageInfoMsg msg;
  msg.is_narrow_passage = data.is_narrow_passage;
  msg.narrow_passage_id = data.narrow_passage_id;
  msg.passage_width = data.passage_width;
  msg.vehicle_required_width = data.vehicle_required_width;
  msg.safety_margin = data.safety_margin;
  msg.single_vehicle_passable = data.single_vehicle_passable;
  msg.need_yield = data.need_yield;
  msg.opposite_vehicle_detected = data.opposite_vehicle_detected;
  msg.road_width = data.road_width;
  msg.available_width = data.available_width;
  msg.left_available_width = data.left_available_width;
  msg.right_available_width = data.right_available_width;
  msg.narrow_start_s = data.narrow_start_s;
  msg.narrow_end_s = data.narrow_end_s;
  msg.narrow_length = data.narrow_length;
  msg.passable = data.passable;
  msg.need_slow_down = data.need_slow_down;
  msg.need_stop = data.need_stop;
  msg.narrow_reason = static_cast<int32_t>(data.narrow_reason);
  msg.channel_width_class = static_cast<int32_t>(data.channel_width_class);
  msg.width_ratio = data.width_ratio;
  msg.geometry_passable = data.geometry_passable;
  msg.kinematic_passable = data.kinematic_passable;
  msg.geometry_required_width = data.geometry_required_width;
  msg.minimum_turning_radius = data.minimum_turning_radius;
  msg.maximum_centerline_curvature = data.maximum_centerline_curvature;
  msg.geometry_failure_s = data.geometry_failure_s;
  msg.geometry_failure_x = data.geometry_failure_x;
  msg.geometry_failure_y = data.geometry_failure_y;
  msg.kinematic_failure_s = data.kinematic_failure_s;
  msg.kinematic_failure_x = data.kinematic_failure_x;
  msg.kinematic_failure_y = data.kinematic_failure_y;
  msg.kinematic_failure_curvature = data.kinematic_failure_curvature;
  msg.recommended_speed = data.recommended_speed;
  msg.channel_profile_s = data.channel_profile_s;
  msg.channel_profile_left_width = data.channel_profile_left_width;
  msg.channel_profile_right_width = data.channel_profile_right_width;
  msg.channel_profile_available_width = data.channel_profile_available_width;
  msg.channel_profile_center_offset = data.channel_profile_center_offset;
  msg.generated_centerline = ToMsgVector<PathPointMsg>(data.generated_centerline);
  msg.entry_center_valid = data.entry_center_valid;
  msg.entry_path_ready = data.entry_path_ready;
  msg.entry_s = data.entry_s;
  msg.entry_distance = data.entry_distance;
  msg.entry_center_x = data.entry_center_x;
  msg.entry_center_y = data.entry_center_y;
  msg.entry_center_yaw = data.entry_center_yaw;
  msg.entry_path_start_s = data.entry_path_start_s;
  msg.entry_observation_frames = data.entry_observation_frames;
  return msg;
}

FollowingSceneInfoMsg ToMsg(const FollowingSceneInfo& data) {
  FollowingSceneInfoMsg msg;
  msg.is_following_scene = data.is_following_scene;
  msg.lead_object_id = data.lead_object_id;
  msg.lead_distance = data.lead_distance;
  msg.lead_velocity = data.lead_velocity;
  msg.relative_velocity = data.relative_velocity;
  msg.desired_follow_distance = data.desired_follow_distance;
  return msg;
}

ObstacleSceneInfoMsg ToMsg(const ObstacleSceneInfo& data) {
  ObstacleSceneInfoMsg msg;
  msg.is_obstacle_avoidance_scene = data.is_obstacle_avoidance_scene;
  msg.blocking_obstacle_id = data.blocking_obstacle_id;
  msg.reference_line_blocked = data.reference_line_blocked;
  msg.left_passable = data.left_passable;
  msg.right_passable = data.right_passable;
  msg.recommended_pass_side = static_cast<int32_t>(data.recommended_pass_side);
  return msg;
}

LaneChangeSceneInfoMsg ToMsg(const LaneChangeSceneInfo& data) {
  LaneChangeSceneInfoMsg msg;
  msg.is_lane_change_scene = data.is_lane_change_scene;
  msg.target_lane_available = data.target_lane_available;
  msg.target_lane_safe = data.target_lane_safe;
  msg.target_side = static_cast<int32_t>(data.target_side);
  msg.target_lane_gap_front = data.target_lane_gap_front;
  msg.target_lane_gap_rear = data.target_lane_gap_rear;
  return msg;
}

IntersectionSceneInfoMsg ToMsg(const IntersectionSceneInfo& data) {
  IntersectionSceneInfoMsg msg;
  msg.is_intersection_scene = data.is_intersection_scene;
  msg.junction_id = data.junction_id;
  msg.distance_to_junction = data.distance_to_junction;
  msg.distance_to_stop_line = data.distance_to_stop_line;
  msg.need_slow_down = data.need_slow_down;
  msg.need_stop = data.need_stop;
  return msg;
}

SceneRecognitionMsg ToMsg(const SceneRecognition& data) {
  SceneRecognitionMsg msg;
  msg.primary_scene = static_cast<int32_t>(data.primary_scene);
  msg.secondary_scenes = ToIntVector(data.secondary_scenes);
  msg.narrow_passage_info = ToMsg(data.narrow_passage_info);
  msg.following_info = ToMsg(data.following_info);
  msg.obstacle_info = ToMsg(data.obstacle_info);
  msg.lane_change_info = ToMsg(data.lane_change_info);
  msg.intersection_info = ToMsg(data.intersection_info);
  msg.environment_risk_info = ToMsg(data.environment_risk_info);
  msg.confidence = data.confidence;
  return msg;
}

BehaviorDecisionMsg ToMsg(const BehaviorDecision& data) {
  BehaviorDecisionMsg msg;
  msg.behavior_type = ToBehaviorMessageType(data.behavior_type);
  msg.planner_mode = static_cast<int32_t>(data.planner_mode);
  msg.target_speed = data.target_speed;
  msg.target_acceleration = data.target_acceleration;
  msg.target_lookahead_distance = data.target_lookahead_distance;
  msg.need_stop = data.need_stop;
  msg.stop_distance = data.stop_distance;
  msg.allow_reverse = data.allow_reverse;
  msg.allow_lane_change = data.allow_lane_change;
  msg.allow_obstacle_avoidance = data.allow_obstacle_avoidance;
  msg.target_reference_line_id = data.target_reference_line_id;
  msg.decision_valid = data.decision_valid;
  msg.decision_sequence = data.decision_sequence;
  msg.source_trajectory_stamp_ns = data.source_trajectory_stamp_ns;
  msg.target_obstacle_id = data.target_obstacle_id;
  msg.decision_reason = data.decision_reason;
  // 已同步的 ROS 消息没有 gap/tau；它们保留为内部诊断和动态绕障日志，不扩展消息。
  msg.priority = data.priority;
  return msg;
}

PlannerConstraintMsg ToMsg(const PlannerConstraint& data) {
  PlannerConstraintMsg msg;
  msg.max_speed = data.max_speed;
  msg.min_speed = data.min_speed;
  msg.max_acceleration = data.max_acceleration;
  msg.max_deceleration = data.max_deceleration;
  msg.max_jerk = data.max_jerk;
  msg.max_curvature = data.max_curvature;
  msg.lateral_bound_left = data.lateral_bound_left;
  msg.lateral_bound_right = data.lateral_bound_right;
  msg.safety_buffer_static = data.safety_buffer_static;
  msg.safety_buffer_dynamic = data.safety_buffer_dynamic;
  msg.strict_reference_tracking = data.strict_reference_tracking;
  msg.allow_cross_reference_line = data.allow_cross_reference_line;
  msg.allow_reverse = data.allow_reverse;
  return msg;
}

ObstacleDecisionMsg ToMsg(const ObstacleDecision& data) {
  ObstacleDecisionMsg msg;
  msg.obstacle_id = data.obstacle_id;
  msg.pass_side = static_cast<int32_t>(data.pass_side);
  msg.need_yield = data.need_yield;
  msg.ignore = data.ignore;
  msg.safe_distance = data.safe_distance;
  return msg;
}

ObstacleDecisionListMsg ToMsg(const ObstacleDecisionList& data) {
  ObstacleDecisionListMsg msg;
  msg.decisions = ToMsgVector<ObstacleDecisionMsg>(data.decisions);
  return msg;
}

LocalSceneStatusMsg ToMsg(const LocalSceneStatus& data) {
  LocalSceneStatusMsg msg;
  msg.header = ToMsg(data.header);
  msg.task_id = data.task_id;
  msg.mission_id = data.mission_id;
  msg.global_path_id = data.global_path_id;
  msg.current_scene = static_cast<int32_t>(data.current_scene);
  msg.current_behavior = static_cast<int32_t>(data.current_behavior);
  msg.path_match_valid = data.path_match_valid;
  msg.local_planner_failed = data.local_planner_failed;
  msg.continuous_planner_failed = data.continuous_planner_failed;
  msg.no_valid_trajectory = data.no_valid_trajectory;
  msg.reference_blocked = data.reference_blocked;
  msg.failure_code = static_cast<int32_t>(data.failure_code);
  msg.blocking_obstacle_id = data.blocking_obstacle_id;
  msg.failure_duration = data.failure_duration;
  msg.failure_count = data.failure_count;
  msg.recovery_required = data.recovery_required;
  return msg;
}

LocalDecisionFrameMsg ToMsg(const LocalDecisionFrame& data) {
  LocalDecisionFrameMsg msg;
  msg.header = ToMsg(data.header);
  msg.vehicle_state = ToMsg(data.vehicle_state);
  msg.global_path_summary = ToMsg(data.global_path_summary);
  msg.local_route_context = ToMsg(data.local_route_context);
  msg.road_width_context = ToMsg(data.road_width_context);
  msg.map_element_context = ToMsg(data.map_element_context);
  msg.obstacle_map_context = ToMsg(data.obstacle_map_context);
  msg.environment_context = ToMsg(data.environment_context);
  msg.scene_recognition = ToMsg(data.scene_recognition);
  msg.obstacle_analysis = ToMsg(data.obstacle_analysis);
  msg.behavior_decision = ToMsg(data.behavior_decision);
  msg.planner_constraint = ToMsg(data.planner_constraint);
  msg.obstacle_decision_list = ToMsg(data.obstacle_decision_list);
  return msg;
}

LocalDecisionDebugOutputMsg ToMsg(const LocalDecisionDebugOutput& data) {
  LocalDecisionDebugOutputMsg msg;
  msg.header = ToMsg(data.header);
  msg.input_global_path = ToMsg(data.input_global_path);
  msg.input_obstacles = ToMsgVector<ObstacleInfoMsg>(data.input_obstacles);
  msg.input_planner_status = ToMsg(data.input_planner_status);
  msg.vehicle_state = ToMsg(data.vehicle_state);
  msg.global_path_summary = ToMsg(data.global_path_summary);
  msg.local_route_context = ToMsg(data.local_route_context);
  msg.road_width_context = ToMsg(data.road_width_context);
  msg.map_element_context = ToMsg(data.map_element_context);
  msg.obstacle_map_context = ToMsg(data.obstacle_map_context);
  msg.environment_context = ToMsg(data.environment_context);
  msg.narrow_passage_info = ToMsg(data.narrow_passage_info);
  msg.scene_recognition = ToMsg(data.scene_recognition);
  msg.obstacle_analysis = ToMsg(data.obstacle_analysis);
  msg.raw_behavior_decision = ToMsg(data.raw_behavior_decision);
  msg.behavior_decision = ToMsg(data.behavior_decision);
  msg.planner_constraint = ToMsg(data.planner_constraint);
  msg.obstacle_decision_list = ToMsg(data.obstacle_decision_list);
  msg.scene_status = ToMsg(data.scene_status);
  msg.decision_reason = data.decision_reason;
  msg.decision_confidence = data.decision_confidence;
  msg.decision_latency_ms = data.decision_latency_ms;
  return msg;
}

}  // namespace

namespace {

Header FromMsg(const HeaderMsg& msg) {
  Header data;
  data.seq = msg.seq;
  data.timestamp = msg.timestamp;
  data.frame_id = msg.frame_id;
  data.source = msg.source;
  return data;
}

Pose FromMsg(const PoseMsg& msg) {
  Pose data;
  data.x = msg.x;
  data.y = msg.y;
  data.yaw = msg.yaw;
  return data;
}

PathPoint FromMsg(const PathPointMsg& msg) {
  PathPoint data;
  data.x = msg.x;
  data.y = msg.y;
  data.yaw = msg.yaw;
  data.s = msg.s;
  data.l = msg.l;
  data.velocity = msg.velocity;
  data.curvature = msg.curvature;
  return data;
}

Polygon FromMsg(const PolygonMsg& msg);
LineString FromMsg(const LineStringMsg& msg);
NarrowPassageElement FromMsg(const NarrowPassageElementMsg& msg);
IntersectionElement FromMsg(const IntersectionElementMsg& msg);
LaneBoundaryElement FromMsg(const LaneBoundaryElementMsg& msg);
RoadBoundaryElement FromMsg(const RoadBoundaryElementMsg& msg);
StopLineElement FromMsg(const StopLineElementMsg& msg);
ConflictZoneElement FromMsg(const ConflictZoneElementMsg& msg);
SpeedLimitElement FromMsg(const SpeedLimitElementMsg& msg);
ForbiddenAreaElement FromMsg(const ForbiddenAreaElementMsg& msg);
ObstacleMapCell FromMsg(const ObstacleMapCellMsg& msg);
ObstacleMapRegion FromMsg(const ObstacleMapRegionMsg& msg);
PredictedTrajectory FromMsg(const PredictedTrajectoryMsg& msg);
ObstacleInfo FromMsg(const ObstacleInfoMsg& msg);

template <typename OutData, typename InMsg>
std::vector<OutData> FromMsgVector(const std::vector<InMsg>& messages) {
  std::vector<OutData> data;
  data.reserve(messages.size());
  for (const auto& msg : messages) {
    data.push_back(FromMsg(msg));
  }
  return data;
}

Polygon FromMsg(const PolygonMsg& msg) {
  Polygon data;
  data.points = FromMsgVector<Pose>(msg.points);
  return data;
}

LineString FromMsg(const LineStringMsg& msg) {
  LineString data;
  data.points = FromMsgVector<Pose>(msg.points);
  return data;
}

NarrowPassageElement FromMsg(const NarrowPassageElementMsg& msg) {
  NarrowPassageElement data;
  data.narrow_passage_id = msg.narrow_passage_id;
  data.boundary = FromMsg(msg.boundary);
  data.centerline = FromMsg(msg.centerline);
  data.width = msg.width;
  data.length = msg.length;
  data.single_vehicle_passable = msg.single_vehicle_passable;
  data.bidirectional = msg.bidirectional;
  data.recommended_speed = msg.recommended_speed;
  data.start_s_on_global_path = msg.start_s_on_global_path;
  data.end_s_on_global_path = msg.end_s_on_global_path;
  return data;
}

IntersectionElement FromMsg(const IntersectionElementMsg& msg) {
  IntersectionElement data;
  data.junction_id = msg.junction_id;
  data.junction_boundary = FromMsg(msg.junction_boundary);
  data.start_s_on_global_path = msg.start_s_on_global_path;
  data.end_s_on_global_path = msg.end_s_on_global_path;
  data.has_stop_line = msg.has_stop_line;
  data.has_conflict_zone = msg.has_conflict_zone;
  return data;
}

LaneBoundaryElement FromMsg(const LaneBoundaryElementMsg& msg) {
  LaneBoundaryElement data;
  data.lane_id = msg.lane_id;
  data.left_boundary = FromMsg(msg.left_boundary);
  data.right_boundary = FromMsg(msg.right_boundary);
  data.centerline = FromMsg(msg.centerline);
  data.lane_width = msg.lane_width;
  data.lane_change_left_allowed = msg.lane_change_left_allowed;
  data.lane_change_right_allowed = msg.lane_change_right_allowed;
  return data;
}

RoadBoundaryElement FromMsg(const RoadBoundaryElementMsg& msg) {
  RoadBoundaryElement data;
  data.road_id = msg.road_id;
  data.left_road_boundary = FromMsg(msg.left_road_boundary);
  data.right_road_boundary = FromMsg(msg.right_road_boundary);
  data.road_width = msg.road_width;
  data.left_boundary_offset = msg.left_boundary_offset;
  data.right_boundary_offset = msg.right_boundary_offset;
  return data;
}

StopLineElement FromMsg(const StopLineElementMsg& msg) {
  StopLineElement data;
  data.stop_line_id = msg.stop_line_id;
  data.junction_id = msg.junction_id;
  data.geometry = FromMsg(msg.geometry);
  data.s_on_global_path = msg.s_on_global_path;
  data.distance_to_vehicle = msg.distance_to_vehicle;
  return data;
}

ConflictZoneElement FromMsg(const ConflictZoneElementMsg& msg) {
  ConflictZoneElement data;
  data.conflict_zone_id = msg.conflict_zone_id;
  data.junction_id = msg.junction_id;
  data.boundary = FromMsg(msg.boundary);
  data.start_s_on_global_path = msg.start_s_on_global_path;
  data.end_s_on_global_path = msg.end_s_on_global_path;
  return data;
}

SpeedLimitElement FromMsg(const SpeedLimitElementMsg& msg) {
  SpeedLimitElement data;
  data.speed_limit_id = msg.speed_limit_id;
  data.speed_limit = msg.speed_limit;
  data.start_s_on_global_path = msg.start_s_on_global_path;
  data.end_s_on_global_path = msg.end_s_on_global_path;
  return data;
}

ForbiddenAreaElement FromMsg(const ForbiddenAreaElementMsg& msg) {
  ForbiddenAreaElement data;
  data.forbidden_area_id = msg.forbidden_area_id;
  data.boundary = FromMsg(msg.boundary);
  return data;
}

ObstacleMapCell FromMsg(const ObstacleMapCellMsg& msg) {
  ObstacleMapCell data;
  data.row = msg.row;
  data.col = msg.col;
  data.x = msg.x;
  data.y = msg.y;
  data.has_world_position = msg.has_world_position;
  data.occupancy_probability = msg.occupancy_probability;
  data.occupied = msg.occupied;
  data.unknown = msg.unknown;
  data.dynamic = msg.dynamic;
  return data;
}

ObstacleMapRegion FromMsg(const ObstacleMapRegionMsg& msg) {
  ObstacleMapRegion data;
  data.region_id = msg.region_id;
  data.boundary = FromMsg(msg.boundary);
  data.center = FromMsg(msg.center);
  data.length = msg.length;
  data.width = msg.width;
  data.occupancy_probability = msg.occupancy_probability;
  data.occupied = msg.occupied;
  data.dynamic = msg.dynamic;
  data.virtual_boundary = msg.virtual_boundary;
  return data;
}

PredictedTrajectory FromMsg(const PredictedTrajectoryMsg& msg) {
  PredictedTrajectory data;
  data.points = FromMsgVector<PathPoint>(msg.points);
  return data;
}

ObstacleInfo FromMsg(const ObstacleInfoMsg& msg) {
  ObstacleInfo data;
  data.obstacle_id = msg.obstacle_id;
  data.obstacle_type = static_cast<ObstacleType>(msg.obstacle_type);
  data.obstacle_polygon = FromMsg(msg.obstacle_polygon);
  data.obstacle_pose = FromMsg(msg.obstacle_pose);
  data.obstacle_velocity = msg.obstacle_velocity;
  data.obstacle_heading = msg.obstacle_heading;
  data.predicted_trajectories =
      FromMsgVector<PredictedTrajectory>(msg.predicted_trajectories);
  data.is_static = msg.is_static;
  data.is_dynamic = msg.is_dynamic;
  return data;
}

}  // namespace

LocalDecisionFrameMsg ConvertToRos(const LocalDecisionFrame& data) {
  return ToMsg(data);
}

VehicleState ConvertFromRos(const VehicleStateMsg& msg) {
  VehicleState data;
  data.x = msg.x;
  data.y = msg.y;
  data.yaw = msg.yaw;
  data.velocity = msg.velocity;
  data.acceleration = msg.acceleration;
  data.steering_angle = msg.steering_angle;
  data.gear = static_cast<GearType>(msg.gear);
  data.vehicle_length = msg.vehicle_length;
  data.vehicle_width = msg.vehicle_width;
  data.vehicle_rear_overhang = msg.vehicle_rear_overhang;
  data.vehicle_front_overhang = msg.vehicle_front_overhang;
  return data;
}

GlobalPath ConvertFromRos(const GlobalPathMsg& msg) {
  GlobalPath data;
  data.header = FromMsg(msg.header);
  data.global_path_id = msg.global_path_id;
  data.task_id = msg.task_id;
  data.mission_id = msg.mission_id;
  data.start_pose = FromMsg(msg.start_pose);
  data.goal_pose = FromMsg(msg.goal_pose);
  data.global_path_points =
      FromMsgVector<PathPoint>(msg.global_path_points);
  data.total_length = msg.total_length;
  data.remaining_length = msg.remaining_length;
  data.path_valid = msg.path_valid;
  return data;
}

RoadWidthContext ConvertFromRos(const RoadWidthContextMsg& msg) {
  RoadWidthContext data;
  data.query_id = msg.query_id;
  data.global_path_id = msg.global_path_id;
  data.matched_s = msg.matched_s;
  data.matched_road_width = msg.matched_road_width;
  data.available_drivable_width = msg.available_drivable_width;
  data.left_available_width = msg.left_available_width;
  data.right_available_width = msg.right_available_width;
  data.left_boundary_offset = msg.left_boundary_offset;
  data.right_boundary_offset = msg.right_boundary_offset;
  data.road_width_valid = msg.road_width_valid;
  data.failure_reason = msg.failure_reason;
  return data;
}

MapElementContext ConvertFromRos(const MapElementContextMsg& msg) {
  MapElementContext data;
  data.lane_boundaries =
      FromMsgVector<LaneBoundaryElement>(msg.lane_boundaries);
  data.road_boundaries =
      FromMsgVector<RoadBoundaryElement>(msg.road_boundaries);
  data.narrow_passages =
      FromMsgVector<NarrowPassageElement>(msg.narrow_passages);
  data.intersections =
      FromMsgVector<IntersectionElement>(msg.intersections);
  data.stop_lines = FromMsgVector<StopLineElement>(msg.stop_lines);
  data.conflict_zones =
      FromMsgVector<ConflictZoneElement>(msg.conflict_zones);
  data.speed_limits =
      FromMsgVector<SpeedLimitElement>(msg.speed_limits);
  data.forbidden_areas =
      FromMsgVector<ForbiddenAreaElement>(msg.forbidden_areas);
  data.map_element_valid = msg.map_element_valid;
  data.map_element_failure_reason = msg.map_element_failure_reason;
  return data;
}

ObstacleMapContext ConvertFromRos(const ObstacleMapContextMsg& msg) {
  ObstacleMapContext data;
  data.header = FromMsg(msg.header);
  data.map_id = msg.map_id;
  data.origin = FromMsg(msg.origin);
  data.resolution = msg.resolution;
  data.width = msg.width;
  data.height = msg.height;
  data.occupancy_grid = msg.occupancy_grid;
  data.occupied_cells =
      FromMsgVector<ObstacleMapCell>(msg.occupied_cells);
  data.occupied_regions =
      FromMsgVector<ObstacleMapRegion>(msg.occupied_regions);
  data.look_forward_distance = msg.look_forward_distance;
  data.look_backward_distance = msg.look_backward_distance;
  data.obstacle_map_valid = msg.obstacle_map_valid;
  data.failure_reason = msg.failure_reason;
  return data;
}

EnvironmentContext ConvertFromRos(const EnvironmentContextMsg& msg) {
  EnvironmentContext data;
  data.query_id = msg.query_id;
  data.environment_valid = msg.environment_valid;
  data.weather_type = static_cast<WeatherType>(msg.weather_type);
  data.rain_intensity = msg.rain_intensity;
  data.snow_intensity = msg.snow_intensity;
  data.visibility_distance = msg.visibility_distance;
  data.road_friction = msg.road_friction;
  data.wind_speed = msg.wind_speed;
  data.low_visibility = msg.low_visibility;
  data.slippery_road = msg.slippery_road;
  data.severe_weather = msg.severe_weather;
  data.failure_reason = msg.failure_reason;
  return data;
}

std::vector<ObstacleInfo> ConvertFromRos(
    const ObstacleInfoArrayMsg& msg) {
  return FromMsgVector<ObstacleInfo>(msg.obstacles);
}

LocalPlannerStatus ConvertFromRos(const LocalPlannerStatusMsg& msg) {
  LocalPlannerStatus data;
  data.task_id = msg.task_id;
  data.global_path_id = msg.global_path_id;
  data.decision_sequence = msg.decision_sequence;
  data.planner_status = static_cast<PlannerStatus>(msg.planner_status);
  data.failure_code = static_cast<FailureCode>(msg.failure_code);
  data.active_scene = static_cast<SceneType>(msg.active_scene);
  data.active_behavior = static_cast<BehaviorType>(msg.active_behavior);
  data.planning_completed = msg.planning_completed;
  data.local_path_available = msg.local_path_available;
  data.trajectory_safe = msg.trajectory_safe;
  data.reference_line_blocked = msg.reference_line_blocked;
  data.blocking_obstacle_id = msg.blocking_obstacle_id;
  data.failure_reason = msg.failure_reason;
  data.planner_latency_ms = msg.planner_latency_ms;
  data.solver_called = msg.solver_called;
  data.solver_success = msg.solver_success;
  data.command_accepted = msg.command_accepted;
  data.reference_velocity = msg.reference_velocity;
  data.planned_velocity = msg.planned_velocity;
  data.published_velocity = msg.published_velocity;
  data.safety_result = msg.safety_result;
  return data;
}

LocalSceneStatusMsg ConvertToRos(const LocalSceneStatus& data) {
  return ToMsg(data);
}

LocalDecisionDebugOutputMsg ConvertToRos(
    const LocalDecisionDebugOutput& data) {
  return ToMsg(data);
}

}  // namespace local_decision
