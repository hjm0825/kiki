#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace local_decision {

struct Header {
  uint64_t seq = 0;
  double timestamp = 0.0;
  std::string frame_id = "map";
  std::string source = "local_decision";
};

struct Pose {
  double x = 0.0;
  double y = 0.0;
  double yaw = 0.0;
};

struct PathPoint {
  double x = 0.0;
  double y = 0.0;
  double yaw = 0.0;

  double s = 0.0;
  double l = 0.0;

  double velocity = 0.0;
  double curvature = 0.0;
};

struct Polygon {
  std::vector<Pose> points;
};

struct LineString {
  std::vector<Pose> points;
};

enum class GearType {
  UNKNOWN = 0,
  PARK,
  NEUTRAL,
  DRIVE,
  REVERSE
};

enum class ObstacleType {
  UNKNOWN = 0,
  STATIC_OBSTACLE,
  DYNAMIC_OBSTACLE,
  VEHICLE,
  PEDESTRIAN
};

enum class SceneType {
  SCENE_UNKNOWN = 0,
  SCENE_NORMAL_CRUISE,
  SCENE_NARROW_PASSAGE,
  SCENE_FOLLOWING,
  SCENE_OBSTACLE_AVOIDANCE,
  SCENE_LANE_CHANGE,
  SCENE_FIXED_INTERSECTION,
  SCENE_BLOCKED
};

enum class BehaviorType {
  BEHAVIOR_UNKNOWN = 0,
  BEHAVIOR_KEEP_LANE,
  BEHAVIOR_FOLLOW,
  BEHAVIOR_STOP_WAIT,
  BEHAVIOR_OBSTACLE_AVOIDANCE,
  BEHAVIOR_LANE_CHANGE_LEFT,
  BEHAVIOR_LANE_CHANGE_RIGHT,
  BEHAVIOR_NARROW_PASSAGE_PASS,
  BEHAVIOR_INTERSECTION_PASS,
  BEHAVIOR_REPLAN_REQUEST
};

enum class PlannerMode {
  PLANNER_MODE_UNKNOWN = 0,
  PLANNER_MODE_CRUISE,
  PLANNER_MODE_FOLLOW,
  PLANNER_MODE_AVOIDANCE,
  PLANNER_MODE_LANE_CHANGE,
  PLANNER_MODE_NARROW_PASSAGE,
  PLANNER_MODE_INTERSECTION,
  PLANNER_MODE_STOP
};

enum class PlannerStatus {
  PLANNER_UNKNOWN = 0,
  PLANNER_SUCCESS,
  PLANNER_RUNNING,
  PLANNER_FAILED,
  PLANNER_BLOCKED,
  PLANNER_NO_VALID_TRAJECTORY,
  PLANNER_WAITING,
  PLANNER_REDECISION_REQUIRED,
  PLANNER_REPLAN_REQUIRED
};

enum class FailureCode {
  FAIL_NONE = 0,
  FAIL_REFERENCE_BLOCKED,
  FAIL_NARROW_PASSAGE_BLOCKED,
  FAIL_FOLLOW_TARGET_LOST,
  FAIL_LANE_CHANGE_UNSAFE,
  FAIL_OBSTACLE_AVOIDANCE_FAILED,
  FAIL_INTERSECTION_BLOCKED,
  FAIL_MAP_MATCH_LOST,
  FAIL_NO_VALID_TRAJECTORY,
  FAIL_TIMEOUT
};

enum class PassSide {
  PASS_NONE = 0,
  PASS_LEFT,
  PASS_RIGHT,
  PASS_WAIT,
  PASS_REPLAN
};

enum class ObstacleRiskLevel {
  RISK_NONE = 0,
  RISK_LOW,
  RISK_MEDIUM,
  RISK_HIGH,
  RISK_CRITICAL
};

enum class WeatherType {
  WEATHER_UNKNOWN = 0,
  WEATHER_CLEAR,
  WEATHER_RAIN,
  WEATHER_SNOW,
  WEATHER_FOG,
  WEATHER_WIND,
  WEATHER_ICE
};

// 窄通道形成原因分类。
// 对应《基于障碍物地图的窄通道识别算法方案》文档第十四节，
// 供局部决策/调试区分窄通道是由道路边界、连续/零散障碍物还是二者共同造成。
enum class NarrowReason {
  UNKNOWN_NARROW = 0,
  ROAD_BOUNDARY_NARROW,               // 道路边界本身较窄
  CONTINUOUS_OBSTACLE_NARROW,         // 连续障碍物形成窄通道
  SCATTERED_OBSTACLE_NARROW,          // 零散障碍物组合形成窄通道
  ROAD_BOUNDARY_AND_OBSTACLE_NARROW   // 道路边界与障碍物共同压缩通行空间
};

}  // namespace local_decision
