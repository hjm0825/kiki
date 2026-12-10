#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <memory>
#include <limits>
#include <iomanip>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>

#include <rclcpp/rclcpp.hpp>
#include <geometry_msgs/msg/twist.hpp>
#include <nav_msgs/msg/path.hpp>
#include <visualization_msgs/msg/marker.hpp>
#include <visualization_msgs/msg/marker_array.hpp>

#include "local_decision/behavior_selector.hpp"
#include "local_decision/constraint_builder.hpp"
#include "local_decision/failure_monitor.hpp"
#include "local_decision/local_decision_engine.hpp"
#include "local_decision/narrow_passage_detector.hpp"
#include "local_decision/obstacle_analyzer.hpp"
#include "local_decision/obstacle_decider.hpp"
#include "local_decision/ros_msg_converter.hpp"
#include "local_decision/route_matcher.hpp"
#include "local_decision/scene_fusion_policy.hpp"
#include "local_decision/scene_recognizer.hpp"
#include "local_decision/simulation/narrow_channel_simulation.hpp"

namespace local_decision {
namespace simulation {
namespace {

double QuaternionYaw(const geometry_msgs::msg::Quaternion& q) {
  return std::atan2(2.0 * (q.w * q.z + q.x * q.y),
                    1.0 - 2.0 * (q.y * q.y + q.z * q.z));
}

int64_t StampToNanos(const builtin_interfaces::msg::Time& stamp) {
  return static_cast<int64_t>(stamp.sec) * 1000000000LL + stamp.nanosec;
}

std::unique_ptr<LocalDecisionEngine> MakeEngine() {
  LocalDecisionEngineConfig engine_config;
  engine_config.look_forward_distance = 35.0;
  engine_config.look_backward_distance = 6.0;
  NarrowPassageDetectorConfig narrow_config;
  narrow_config.lookahead_distance = 35.0;
  narrow_config.enter_confirm_frames = 1;
  narrow_config.exit_confirm_frames = 1;
  BehaviorSelectorConfig behavior_config;
  behavior_config.enable_behavior_debounce = false;
  return std::unique_ptr<LocalDecisionEngine>(new LocalDecisionEngine(
      engine_config, std::unique_ptr<IRouteMatcher>(new NearestPointRouteMatcher()),
      std::unique_ptr<IObstacleAnalyzer>(
          new RuleBasedObstacleAnalyzer(ObstacleAnalyzerConfig())),
      std::unique_ptr<INarrowPassageDetector>(
          new SliceBasedNarrowPassageDetector(narrow_config)),
      std::unique_ptr<ISceneRecognizer>(
          new RuleBasedSceneRecognizer(SceneRecognizerConfig())),
      std::unique_ptr<IBehaviorSelector>(
          new RuleBasedBehaviorSelector(behavior_config)),
      std::unique_ptr<IObstacleDecider>(
          new RuleBasedObstacleDecider(ObstacleDeciderConfig())),
      std::unique_ptr<ISceneFusionPolicy>(
          new RuleBasedSceneFusionPolicy(SceneFusionPolicyConfig())),
      std::unique_ptr<IConstraintBuilder>(
          new DefaultConstraintBuilder(ConstraintBuilderConfig())),
      std::unique_ptr<FailureMonitor>(new FailureMonitor(FailureMonitorConfig()))));
}

size_t NearestPathIndex(const GlobalPath& path, const VehicleState& vehicle) {
  size_t best = 0;
  double best_distance = std::numeric_limits<double>::infinity();
  for (size_t i = 0; i < path.global_path_points.size(); ++i) {
    const double dx = vehicle.x - path.global_path_points[i].x;
    const double dy = vehicle.y - path.global_path_points[i].y;
    const double distance = dx * dx + dy * dy;
    if (distance < best_distance) {
      best_distance = distance;
      best = i;
    }
  }
  return best;
}

visualization_msgs::msg::Marker BaseMarker(const std::string& ns, int id, int type,
                                            const builtin_interfaces::msg::Time& stamp) {
  visualization_msgs::msg::Marker marker;
  marker.header.frame_id = "map";
  marker.header.stamp = stamp;
  marker.ns = ns;
  marker.id = id;
  marker.type = type;
  marker.action = visualization_msgs::msg::Marker::ADD;
  marker.pose.orientation.w = 1.0;
  return marker;
}

void AddRectangleOutline(double x, double y, double yaw, double length,
                         double width, double z,
                         visualization_msgs::msg::Marker* marker) {
  const double c = std::cos(yaw);
  const double s = std::sin(yaw);
  const double hl = length * 0.5;
  const double hw = width * 0.5;
  const double longitudinal[] = {hl, hl, -hl, -hl, hl};
  const double lateral[] = {hw, -hw, -hw, hw, hw};
  for (int i = 0; i < 5; ++i) {
    geometry_msgs::msg::Point point;
    point.x = x + longitudinal[i] * c - lateral[i] * s;
    point.y = y + longitudinal[i] * s + lateral[i] * c;
    point.z = z;
    marker->points.push_back(point);
  }
}

const char* SceneName(SceneType value) {
  switch (value) {
    case SceneType::SCENE_NORMAL_CRUISE: return "SCENE_NORMAL_CRUISE";
    case SceneType::SCENE_NARROW_PASSAGE: return "SCENE_NARROW_PASSAGE";
    case SceneType::SCENE_FOLLOWING: return "SCENE_FOLLOWING";
    case SceneType::SCENE_OBSTACLE_AVOIDANCE: return "SCENE_OBSTACLE_AVOIDANCE";
    case SceneType::SCENE_LANE_CHANGE: return "SCENE_LANE_CHANGE";
    case SceneType::SCENE_FIXED_INTERSECTION: return "SCENE_FIXED_INTERSECTION";
    case SceneType::SCENE_BLOCKED: return "SCENE_BLOCKED";
    case SceneType::SCENE_UNKNOWN: return "SCENE_UNKNOWN";
  }
  return "INVALID_SCENE";
}

const char* BehaviorName(BehaviorType value) {
  switch (value) {
    case BehaviorType::BEHAVIOR_KEEP_LANE: return "BEHAVIOR_KEEP_LANE";
    case BehaviorType::BEHAVIOR_FOLLOW: return "BEHAVIOR_FOLLOW";
    case BehaviorType::BEHAVIOR_STOP_WAIT: return "BEHAVIOR_STOP_WAIT";
    case BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE: return "BEHAVIOR_OBSTACLE_AVOIDANCE";
    case BehaviorType::BEHAVIOR_LANE_CHANGE_LEFT: return "BEHAVIOR_LANE_CHANGE_LEFT";
    case BehaviorType::BEHAVIOR_LANE_CHANGE_RIGHT: return "BEHAVIOR_LANE_CHANGE_RIGHT";
    case BehaviorType::BEHAVIOR_NARROW_PASSAGE_PASS: return "BEHAVIOR_NARROW_PASSAGE_PASS";
    case BehaviorType::BEHAVIOR_INTERSECTION_PASS: return "BEHAVIOR_INTERSECTION_PASS";
    case BehaviorType::BEHAVIOR_REPLAN_REQUEST: return "BEHAVIOR_REPLAN_REQUEST";
    case BehaviorType::BEHAVIOR_UNKNOWN: return "BEHAVIOR_UNKNOWN";
  }
  return "INVALID_BEHAVIOR";
}

const char* PlannerModeName(PlannerMode value) {
  switch (value) {
    case PlannerMode::PLANNER_MODE_CRUISE: return "PLANNER_MODE_CRUISE";
    case PlannerMode::PLANNER_MODE_FOLLOW: return "PLANNER_MODE_FOLLOW";
    case PlannerMode::PLANNER_MODE_AVOIDANCE: return "PLANNER_MODE_AVOIDANCE";
    case PlannerMode::PLANNER_MODE_LANE_CHANGE: return "PLANNER_MODE_LANE_CHANGE";
    case PlannerMode::PLANNER_MODE_NARROW_PASSAGE: return "PLANNER_MODE_NARROW_PASSAGE";
    case PlannerMode::PLANNER_MODE_INTERSECTION: return "PLANNER_MODE_INTERSECTION";
    case PlannerMode::PLANNER_MODE_STOP: return "PLANNER_MODE_STOP";
    case PlannerMode::PLANNER_MODE_UNKNOWN: return "PLANNER_MODE_UNKNOWN";
  }
  return "INVALID_PLANNER_MODE";
}

const char* PlannerStatusName(PlannerStatus value) {
  switch (value) {
    case PlannerStatus::PLANNER_SUCCESS: return "PLANNER_SUCCESS";
    case PlannerStatus::PLANNER_RUNNING: return "PLANNER_RUNNING";
    case PlannerStatus::PLANNER_FAILED: return "PLANNER_FAILED";
    case PlannerStatus::PLANNER_BLOCKED: return "PLANNER_BLOCKED";
    case PlannerStatus::PLANNER_NO_VALID_TRAJECTORY: return "PLANNER_NO_VALID_TRAJECTORY";
    case PlannerStatus::PLANNER_WAITING: return "PLANNER_WAITING";
    case PlannerStatus::PLANNER_REDECISION_REQUIRED: return "PLANNER_REDECISION_REQUIRED";
    case PlannerStatus::PLANNER_REPLAN_REQUIRED: return "PLANNER_REPLAN_REQUIRED";
    case PlannerStatus::PLANNER_UNKNOWN: return "PLANNER_UNKNOWN";
  }
  return "INVALID_PLANNER_STATUS";
}

const char* NarrowReasonName(NarrowReason value) {
  switch (value) {
    case NarrowReason::ROAD_BOUNDARY_NARROW:
      return "ROAD_BOUNDARY_NARROW";
    case NarrowReason::CONTINUOUS_OBSTACLE_NARROW:
      return "CONTINUOUS_OBSTACLE_NARROW";
    case NarrowReason::SCATTERED_OBSTACLE_NARROW:
      return "SCATTERED_OBSTACLE_NARROW";
    case NarrowReason::ROAD_BOUNDARY_AND_OBSTACLE_NARROW:
      return "ROAD_BOUNDARY_AND_OBSTACLE_NARROW";
    case NarrowReason::UNKNOWN_NARROW:
      return "UNKNOWN_NARROW";
  }
  return "INVALID_NARROW_REASON";
}

const char* ChannelWidthClassName(ChannelWidthClass value) {
  switch (value) {
    case ChannelWidthClass::WIDE: return "WIDE";
    case ChannelWidthClass::MEDIUM: return "MEDIUM";
    case ChannelWidthClass::NARROW: return "NARROW";
    case ChannelWidthClass::EXTREME_NARROW: return "EXTREME_NARROW";
    case ChannelWidthClass::UNKNOWN: return "UNKNOWN";
  }
  return "INVALID_CHANNEL_CLASS";
}

}  // namespace

class NarrowChannelClosedLoopNode : public rclcpp::Node {
 public:
  NarrowChannelClosedLoopNode()
      : Node("narrow_channel_closed_loop_test") {
    rate_ = this->declare_parameter("rate", 5.0);
    trajectory_feedback_ = this->declare_parameter("trajectory_feedback", true);
    int scenario_number = this->declare_parameter("scenario_number", 1);
    scenario_number_ = scenario_number;
    runner_config_.completion_confirm_frames =
        this->declare_parameter("completion_confirm_frames", 3);
    runner_config_.stopped_confirm_frames =
        this->declare_parameter("stopped_confirm_frames", 10);
    runner_config_.settling_sec =
        this->declare_parameter("settling_sec", 1.0);
    wheel_base_ = this->declare_parameter("wheel_base", 2.7);
    max_steering_angle_ = this->declare_parameter("max_steering_angle", 0.55);
    status_panel_x_ = this->declare_parameter("status_panel_x", 23.0);
    status_panel_y_ = this->declare_parameter("status_panel_y", 8.5);
    water_barrier_length_ = this->declare_parameter("water_barrier_length", 1.2);
    water_barrier_width_ = this->declare_parameter("water_barrier_width", 0.45);

    std::vector<Scenario> scenarios = BuildNarrowChannelScenarios();
    if (scenario_number < 1 ||
        scenario_number > static_cast<int>(scenarios.size())) {
      std::ostringstream error;
      error << "scenario_number must be in [1, " << scenarios.size()
            << "], got " << scenario_number;
      RCLCPP_FATAL_STREAM(this->get_logger(), "[narrow_channel_sim] " << error.str());
      throw std::invalid_argument(error.str());
    }
    Scenario selected = std::move(scenarios[scenario_number - 1]);
    RCLCPP_INFO_STREAM(this->get_logger(), "[narrow_channel_sim] selected scenario "
                       << scenario_number << ": '" << selected.name << "'");
    std::vector<Scenario> selected_scenarios;
    selected_scenarios.push_back(std::move(selected));
    runner_config_.loop = false;
    runner_.reset(new ScenarioRunner(std::move(selected_scenarios),
                                     runner_config_));
    engine_ = MakeEngine();

    const auto qos1 = rclcpp::QoS(1);
    const auto qos10 = rclcpp::QoS(10);

    decision_pub_ = this->create_publisher<
        ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>(
        "/local_decision/local_decision_frame", qos1);
    scene_pub_ = this->create_publisher<
        ld_local_decision_output_msgs::msg::LocalSceneStatusMsg>(
        "/local_decision/local_scene_status", qos1);
    debug_pub_ = this->create_publisher<
        ld_local_decision_output_msgs::msg::LocalDecisionDebugOutputMsg>(
        "/local_decision/debug_output", qos1);
    marker_pub_ = this->create_publisher<visualization_msgs::msg::MarkerArray>(
        "/narrow_channel_sim/markers", rclcpp::QoS(1).transient_local());
    trajectory_sub_ = this->create_subscription<nav_msgs::msg::Path>(
        "/mpc/trajectory", qos1,
        std::bind(&NarrowChannelClosedLoopNode::OnTrajectory, this, std::placeholders::_1));
    control_sub_ = this->create_subscription<geometry_msgs::msg::Twist>(
        "/mpc/control_cmd", qos1,
        std::bind(&NarrowChannelClosedLoopNode::OnControl, this, std::placeholders::_1));
    status_sub_ = this->create_subscription<
        ld_local_decision_output_msgs::msg::LocalPlannerStatusMsg>(
        "/planning/local_planner_status", qos10,
        std::bind(&NarrowChannelClosedLoopNode::OnPlannerStatus, this, std::placeholders::_1));

    const auto period = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / std::max(1.0, rate_)));
    timer_ = this->create_wall_timer(
        period,
        std::bind(&NarrowChannelClosedLoopNode::OnTimer, this));
  }

 private:
  void OnTrajectory(const nav_msgs::msg::Path::ConstSharedPtr message) {
    if (!message) return;
    latest_trajectory_ = *message;
    has_trajectory_ = true;
  }

  void OnControl(const geometry_msgs::msg::Twist::ConstSharedPtr message) {
    if (!message) return;
    latest_control_ = *message;
    has_control_ = true;
  }

  void OnPlannerStatus(
      const ld_local_decision_output_msgs::msg::LocalPlannerStatusMsg::ConstSharedPtr msg) {
    if (!msg || !runner_->current()) return;
    latest_status_ = ConvertFromRos(*msg);
    has_status_ = true;
    const Scenario* scenario = runner_->current();
    const double goal_distance =
        std::hypot(vehicle_.x - scenario->global_path.goal_pose.x,
                   vehicle_.y - scenario->global_path.goal_pose.y);
    const RunnerState before = runner_->state();
    runner_->OnPlannerStatus(latest_status_, goal_distance, vehicle_.velocity,
                             this->now().seconds());
    if (before != runner_->state() &&
        runner_->state() == RunnerState::SETTLING) {
      RCLCPP_INFO_STREAM(this->get_logger(),
                         "[narrow_channel_sim] scenario '" << scenario->name
                         << "' completed: " << runner_->last_result());
    }
  }

  void ResetScene() {
    const Scenario* scenario = runner_->current();
    if (!scenario) return;
    visualization_msgs::msg::MarkerArray cleanup;
    visualization_msgs::msg::Marker delete_all;
    delete_all.header.frame_id = "map";
    delete_all.header.stamp = this->now();
    delete_all.action = visualization_msgs::msg::Marker::DELETEALL;
    cleanup.markers.push_back(delete_all);
    marker_pub_->publish(cleanup);
    vehicle_ = scenario->initial_vehicle;
    history_.clear();
    history_.push_back(vehicle_);
    has_trajectory_ = false;
    has_control_ = false;
    has_status_ = false;
    last_applied_trajectory_stamp_ = builtin_interfaces::msg::Time();
    engine_ = MakeEngine();
    runner_->acknowledge_scene_change();
    RCLCPP_INFO_STREAM(this->get_logger(),
                       "[narrow_channel_sim] loading scenario " << scenario_number_
                       << ": '" << scenario->name << "', task="
                       << scenario->task_id);
  }

  void ApplyFeedback(double dt) {
    if (runner_->state() != RunnerState::RUNNING &&
        runner_->state() != RunnerState::WAIT_FIRST_PLAN) return;
    bool updated = false;
    if (trajectory_feedback_ && has_trajectory_ &&
        StampToNanos(latest_trajectory_.header.stamp) > StampToNanos(last_applied_trajectory_stamp_) &&
        latest_trajectory_.poses.size() > 1) {
      const geometry_msgs::msg::Pose& pose = latest_trajectory_.poses[1].pose;
      const double dx = pose.position.x - vehicle_.x;
      const double dy = pose.position.y - vehicle_.y;
      const double forward_step =
          std::cos(vehicle_.yaw) * dx + std::sin(vehicle_.yaw) * dy;
      if (forward_step >= -1.0e-4) {
        vehicle_.x = pose.position.x;
        vehicle_.y = pose.position.y;
        vehicle_.yaw = QuaternionYaw(pose.orientation);
        updated = true;
      } else {
        RCLCPP_WARN_THROTTLE(
            this->get_logger(), *this->get_clock(), 1000,
            "[narrow_channel_sim] rejected reverse trajectory feedback "
            "(forward step %.4f m)", forward_step);
      }
      last_applied_trajectory_stamp_ = latest_trajectory_.header.stamp;
    }
    if (has_control_) {
      const double velocity = std::max(0.0, latest_control_.linear.x);
      vehicle_.steering_angle = std::max(
          -max_steering_angle_,
          std::min(max_steering_angle_, vehicle_.steering_angle +
                                            latest_control_.angular.z * dt));
      if (!updated) {
        vehicle_.x += velocity * std::cos(vehicle_.yaw) * dt;
        vehicle_.y += velocity * std::sin(vehicle_.yaw) * dt;
        vehicle_.yaw += velocity / std::max(0.1, wheel_base_) *
                        std::tan(vehicle_.steering_angle) * dt;
      }
      vehicle_.acceleration = (velocity - vehicle_.velocity) / std::max(dt, 1e-3);
      vehicle_.velocity = velocity;
    }

    const Scenario* scenario = runner_->current();
    if (scenario && scenario->terminal_type == TerminalType::GOAL_REACHED) {
      const double distance =
          std::hypot(vehicle_.x - scenario->global_path.goal_pose.x,
                     vehicle_.y - scenario->global_path.goal_pose.y);
      if (distance <= scenario->goal_tolerance * 0.5) {
        vehicle_.x = scenario->global_path.goal_pose.x;
        vehicle_.y = scenario->global_path.goal_pose.y;
        vehicle_.yaw = scenario->global_path.goal_pose.yaw;
        vehicle_.velocity = 0.0;
      }
    }
    if (updated || has_control_) history_.push_back(vehicle_);
  }

  DecisionInput BuildInput(const Scenario& scenario, double now) {
    DecisionInput input;
    input.vehicle_state = vehicle_;
    input.global_path = scenario.global_path;
    input.global_path.header.seq = sequence_++;
    input.global_path.header.timestamp = now;
    const size_t nearest = NearestPathIndex(input.global_path, vehicle_);
    const double matched_s = input.global_path.global_path_points[nearest].s;
    input.global_path.remaining_length =
        std::max(0.0, input.global_path.total_length - matched_s);
    input.road_width_context = scenario.road_width;
    input.road_width_context.matched_s = matched_s;
    input.map_element_context.map_element_valid = true;
    input.obstacle_map_context = scenario.obstacle_map;
    input.obstacle_map_context.header.seq = input.global_path.header.seq;
    input.obstacle_map_context.header.timestamp = now;
    input.obstacles = scenario.obstacles;
    input.environment_context.query_id = "sim_environment";
    input.environment_context.environment_valid = true;
    input.environment_context.weather_type = WeatherType::WEATHER_CLEAR;
    input.environment_context.visibility_distance = 100.0;
    input.environment_context.road_friction = 1.0;
    if (has_status_ && latest_status_.task_id == scenario.task_id &&
        latest_status_.global_path_id == scenario.global_path_id) {
      input.planner_status = latest_status_;
    }
    return input;
  }

  visualization_msgs::msg::MarkerArray BuildMarkers(
      const Scenario& scenario,
      const DecisionContext& context,
      const builtin_interfaces::msg::Time& stamp) const {
    visualization_msgs::msg::MarkerArray array;
    visualization_msgs::msg::Marker delete_all;
    delete_all.header.frame_id = "map";
    delete_all.header.stamp = stamp;
    delete_all.action = visualization_msgs::msg::Marker::DELETEALL;
    array.markers.push_back(delete_all);

    auto path = BaseMarker("reference", 0,
                           visualization_msgs::msg::Marker::LINE_STRIP, stamp);
    path.scale.x = 0.08;
    path.color.g = 0.8;
    path.color.b = 1.0;
    path.color.a = 1.0;
    for (const auto& p : scenario.global_path.global_path_points) {
      geometry_msgs::msg::Point point;
      point.x = p.x;
      point.y = p.y;
      path.points.push_back(point);
    }
    array.markers.push_back(path);

    auto left_boundary = BaseMarker(
        "road_boundary", 0, visualization_msgs::msg::Marker::LINE_STRIP, stamp);
    auto right_boundary = BaseMarker(
        "road_boundary", 1, visualization_msgs::msg::Marker::LINE_STRIP, stamp);
    left_boundary.scale.x = right_boundary.scale.x = 0.12;
    left_boundary.color.r = right_boundary.color.r = 1.0;
    left_boundary.color.g = right_boundary.color.g = 0.85;
    left_boundary.color.a = right_boundary.color.a = 1.0;
    const auto& road = context.input.road_width_context;
    for (const auto& p : scenario.global_path.global_path_points) {
      geometry_msgs::msg::Point left;
      left.x = p.x - std::sin(p.yaw) * road.left_boundary_offset;
      left.y = p.y + std::cos(p.yaw) * road.left_boundary_offset;
      left.z = 0.03;
      left_boundary.points.push_back(left);
      geometry_msgs::msg::Point right;
      right.x = p.x - std::sin(p.yaw) * road.right_boundary_offset;
      right.y = p.y + std::cos(p.yaw) * road.right_boundary_offset;
      right.z = 0.03;
      right_boundary.points.push_back(right);
    }
    array.markers.push_back(left_boundary);
    array.markers.push_back(right_boundary);

    const auto& detected_narrow = context.narrow_passage_info;
    const bool has_detected_profile =
        detected_narrow.is_narrow_passage &&
        detected_narrow.channel_profile_s.size() >= 2 &&
        detected_narrow.channel_profile_left_width.size() ==
            detected_narrow.channel_profile_s.size() &&
        detected_narrow.channel_profile_right_width.size() ==
            detected_narrow.channel_profile_s.size();
    if (has_detected_profile) {
      auto detected_left = BaseMarker(
          "detected_narrow_boundary", 0,
          visualization_msgs::msg::Marker::LINE_LIST, stamp);
      auto detected_right = BaseMarker(
          "detected_narrow_boundary", 1,
          visualization_msgs::msg::Marker::LINE_LIST, stamp);
      detected_left.scale.x = detected_right.scale.x = 0.025;
      detected_left.color.r = 1.0;
      detected_left.color.b = 0.75;
      detected_left.color.a = 1.0;
      detected_right.color.r = detected_left.color.r;
      detected_right.color.g = detected_left.color.g;
      detected_right.color.b = detected_left.color.b;
      detected_right.color.a = 1.0;

      const auto interpolate_path_point = [&](double query_s) {
        const auto& points = scenario.global_path.global_path_points;
        if (query_s <= points.front().s) return points.front();
        if (query_s >= points.back().s) return points.back();
        const auto upper = std::lower_bound(
            points.begin(), points.end(), query_s,
            [](const PathPoint& point, double s) { return point.s < s; });
        const auto& b = *upper;
        const auto& a = *(upper - 1);
        const double ds = std::max(1.0e-6, b.s - a.s);
        const double ratio = std::max(
            0.0, std::min(1.0, (query_s - a.s) / ds));
        PathPoint result = a;
        result.x = a.x + ratio * (b.x - a.x);
        result.y = a.y + ratio * (b.y - a.y);
        const double delta_yaw = std::atan2(
            std::sin(b.yaw - a.yaw), std::cos(b.yaw - a.yaw));
        result.yaw = a.yaw + ratio * delta_yaw;
        result.s = query_s;
        return result;
      };

      std::vector<geometry_msgs::msg::Point> detected_left_points;
      std::vector<geometry_msgs::msg::Point> detected_right_points;
      detected_left_points.reserve(detected_narrow.channel_profile_s.size());
      detected_right_points.reserve(detected_narrow.channel_profile_s.size());
      for (size_t i = 0; i < detected_narrow.channel_profile_s.size(); ++i) {
        const auto center = interpolate_path_point(
            detected_narrow.channel_profile_s[i]);
        geometry_msgs::msg::Point left;
        left.x = center.x - std::sin(center.yaw) *
                              detected_narrow.channel_profile_left_width[i];
        left.y = center.y + std::cos(center.yaw) *
                              detected_narrow.channel_profile_left_width[i];
        left.z = 0.08;
        detected_left_points.push_back(left);

        geometry_msgs::msg::Point right;
        right.x = center.x + std::sin(center.yaw) *
                               detected_narrow.channel_profile_right_width[i];
        right.y = center.y - std::cos(center.yaw) *
                               detected_narrow.channel_profile_right_width[i];
        right.z = 0.08;
        detected_right_points.push_back(right);
      }
      constexpr double kBoundaryDisplayJump = 0.60;
      for (size_t i = 1; i < detected_left_points.size(); ++i) {
        const bool physical_narrow_segment =
            detected_narrow.channel_profile_s[i - 1] >=
                detected_narrow.narrow_start_s - 1.0e-6 &&
            detected_narrow.channel_profile_s[i] <=
                detected_narrow.narrow_end_s + 1.0e-6;
        if (!physical_narrow_segment) {
          continue;
        }
        if (std::abs(detected_narrow.channel_profile_left_width[i] -
                     detected_narrow.channel_profile_left_width[i - 1]) <=
            kBoundaryDisplayJump) {
          detected_left.points.push_back(detected_left_points[i - 1]);
          detected_left.points.push_back(detected_left_points[i]);
        }
        if (std::abs(detected_narrow.channel_profile_right_width[i] -
                     detected_narrow.channel_profile_right_width[i - 1]) <=
            kBoundaryDisplayJump) {
          detected_right.points.push_back(detected_right_points[i - 1]);
          detected_right.points.push_back(detected_right_points[i]);
        }
      }
      array.markers.push_back(detected_left);
      array.markers.push_back(detected_right);
    }

    const auto& regions = context.input.obstacle_map_context.occupied_regions;
    if (!regions.empty()) {
      int marker_id = 0;
      for (const auto& region : regions) {
        auto obstacle = BaseMarker("obstacles", marker_id++,
            visualization_msgs::msg::Marker::CUBE, stamp);
        obstacle.pose.position.x = region.center.x;
        obstacle.pose.position.y = region.center.y;
        obstacle.pose.position.z = 0.025;
        obstacle.pose.orientation.z = std::sin(region.center.yaw * 0.5);
        obstacle.pose.orientation.w = std::cos(region.center.yaw * 0.5);
        obstacle.scale.x = std::max(region.length, 0.01);
        obstacle.scale.y = std::max(region.width, 0.01);
        obstacle.scale.z = 0.05;
        obstacle.color.r = 1.0;
        obstacle.color.g = 0.35;
        obstacle.color.a = 1.0;
        array.markers.push_back(obstacle);
      }
    } else {
      auto obstacles = BaseMarker("obstacles", 0,
          visualization_msgs::msg::Marker::POINTS, stamp);
      obstacles.scale.x = 0.12;
      obstacles.scale.y = 0.12;
      obstacles.color.r = 1.0;
      obstacles.color.g = 0.35;
      obstacles.color.a = 1.0;
      for (const auto& cell : context.input.obstacle_map_context.occupied_cells) {
        geometry_msgs::msg::Point point;
        point.x = cell.x;
        point.y = cell.y;
        point.z = 0.03;
        obstacles.points.push_back(point);
      }
      array.markers.push_back(obstacles);
    }

    auto ego = BaseMarker("ego", 0,
                          visualization_msgs::msg::Marker::LINE_STRIP, stamp);
    ego.scale.x = 0.12;
    ego.color.g = 1.0;
    ego.color.a = 1.0;
    AddRectangleOutline(vehicle_.x, vehicle_.y, vehicle_.yaw,
                        vehicle_.vehicle_length, vehicle_.vehicle_width,
                        0.05, &ego);
    array.markers.push_back(ego);

    auto history = BaseMarker("history", 0,
        visualization_msgs::msg::Marker::LINE_STRIP, stamp);
    history.scale.x = 0.06;
    history.color.g = 1.0;
    history.color.a = 1.0;
    for (const auto& state : history_) {
      geometry_msgs::msg::Point point;
      point.x = state.x;
      point.y = state.y;
      point.z = 0.05;
      history.points.push_back(point);
    }
    array.markers.push_back(history);

    auto text = BaseMarker("decision_output", 0,
        visualization_msgs::msg::Marker::TEXT_VIEW_FACING, stamp);
    text.pose.position.x = status_panel_x_;
    text.pose.position.y = status_panel_y_;
    text.pose.position.z = 1.0;
    text.scale.z = 0.28;
    const auto& scene = context.scene_recognition;
    const auto& behavior = context.behavior_decision;
    const auto& narrow = context.narrow_passage_info;
    const auto& obstacle = context.obstacle_analysis;
    const auto& constraint = context.planner_constraint;
    const bool decision_abnormal =
        scene.primary_scene == SceneType::SCENE_UNKNOWN ||
        behavior.behavior_type == BehaviorType::BEHAVIOR_UNKNOWN ||
        behavior.planner_mode == PlannerMode::PLANNER_MODE_UNKNOWN ||
        context.scene_status.local_planner_failed ||
        context.scene_status.continuous_planner_failed ||
        context.scene_status.no_valid_trajectory ||
        context.scene_status.recovery_required ||
        context.scene_status.failure_code != FailureCode::FAIL_NONE ||
        narrow.is_narrow_passage != scenario.expected_is_narrow ||
        (narrow.is_narrow_passage &&
         (narrow.narrow_reason != scenario.expected_narrow_reason ||
          narrow.passable != scenario.expected_passable));
    const bool planner_abnormal = has_status_ &&
        (latest_status_.failure_code != FailureCode::FAIL_NONE ||
         latest_status_.planner_status == PlannerStatus::PLANNER_FAILED ||
         latest_status_.planner_status == PlannerStatus::PLANNER_BLOCKED ||
         latest_status_.planner_status ==
             PlannerStatus::PLANNER_NO_VALID_TRAJECTORY ||
         latest_status_.planner_status ==
             PlannerStatus::PLANNER_REDECISION_REQUIRED ||
         latest_status_.planner_status ==
             PlannerStatus::PLANNER_REPLAN_REQUIRED ||
         latest_status_.planner_status == PlannerStatus::PLANNER_UNKNOWN ||
         (latest_status_.solver_called &&
          !latest_status_.trajectory_safe));
    const bool abnormal = decision_abnormal || planner_abnormal;
    text.color.r = abnormal ? 1.0 : 0.85;
    text.color.g = abnormal ? 0.05 : 1.0;
    text.color.b = abnormal ? 0.05 : 0.85;
    text.color.a = 1.0;
    std::ostringstream output;
    output << std::fixed << std::setprecision(2)
           << (abnormal ? "*** ABNORMAL OUTPUT ***\nreason: " : "");
    if (abnormal) {
      bool has_reason = false;
      const auto append_reason = [&](const std::string& reason) {
        if (has_reason) output << "; ";
        output << reason;
        has_reason = true;
      };
      if (scene.primary_scene == SceneType::SCENE_UNKNOWN)
        append_reason("scene unknown");
      if (behavior.behavior_type == BehaviorType::BEHAVIOR_UNKNOWN ||
          behavior.planner_mode == PlannerMode::PLANNER_MODE_UNKNOWN)
        append_reason("behavior/planner mode unknown");
      if (narrow.is_narrow_passage != scenario.expected_is_narrow)
        append_reason("narrow recognition mismatch");
      if (narrow.is_narrow_passage &&
          narrow.narrow_reason != scenario.expected_narrow_reason)
        append_reason(std::string("narrow reason mismatch: ") +
                      NarrowReasonName(narrow.narrow_reason));
      if (narrow.is_narrow_passage &&
          narrow.passable != scenario.expected_passable)
        append_reason("narrow passability mismatch");
      if (context.scene_status.failure_code != FailureCode::FAIL_NONE)
        append_reason("local decision failure_code=" +
                      std::to_string(static_cast<int>(
                          context.scene_status.failure_code)));
      if (context.scene_status.no_valid_trajectory)
        append_reason("local decision: no valid trajectory");
      if (has_status_ && latest_status_.failure_code != FailureCode::FAIL_NONE)
        append_reason("MPC failure_code=" +
                      std::to_string(static_cast<int>(
                          latest_status_.failure_code)));
      if (has_status_ && latest_status_.planner_status !=
                             PlannerStatus::PLANNER_RUNNING &&
          latest_status_.planner_status != PlannerStatus::PLANNER_SUCCESS)
        append_reason(std::string("MPC status=") +
                      PlannerStatusName(latest_status_.planner_status));
      if (has_status_ && latest_status_.solver_called &&
          !latest_status_.trajectory_safe)
        append_reason(std::string("MPC post-solve safety failed: ") +
                      latest_status_.safety_result);
      if (!has_reason) append_reason("decision status abnormal");
      output << "\n";
    }
    output
           << "LocalDecisionFrameMsg\n"
           << "task_id: " << context.global_path_summary.task_id
           << "  runner_state: " << ToString(runner_->state()) << "\n"
           << "primary_scene: " << SceneName(scene.primary_scene) << "\n"
           << "behavior_type: " << BehaviorName(behavior.behavior_type) << "\n"
           << "planner_mode: " << PlannerModeName(behavior.planner_mode) << "\n"
           << "target_speed: " << behavior.target_speed
           << "  target_lookahead: "
           << behavior.target_lookahead_distance
           << "  need_stop: " << std::boolalpha << behavior.need_stop << "\n"
           << "remaining_length: " << context.global_path_summary.remaining_length
           << "  vehicle_velocity: " << vehicle_.velocity << "\n"
           << "is_narrow_passage: " << narrow.is_narrow_passage
           << "  expected: " << scenario.expected_is_narrow
           << "  passable: " << narrow.passable
           << "  available_width: " << narrow.available_width << "\n"
           << "matched_s: " << context.route_context.matched_s
           << "  physical_narrow_s: " << narrow.narrow_start_s
           << "~" << narrow.narrow_end_s
           << "  physical_length: " << narrow.narrow_length
           << "  entry_distance: "
           << std::max(0.0, narrow.narrow_start_s -
                                context.route_context.matched_s)
           << "  profile_points: " << narrow.channel_profile_s.size() << "\n"
           << "channel_class: "
           << ChannelWidthClassName(narrow.channel_width_class)
           << "  width_ratio: " << narrow.width_ratio
           << "  recommended_v: " << narrow.recommended_speed << "\n"
           << "geometry_check: "
           << (narrow.geometry_passable ? "PASS" : "FAIL")
           << "  kinematic_check: "
           << (!narrow.geometry_passable
                   ? "SKIPPED"
                   : (narrow.kinematic_passable ? "PASS" : "FAIL"))
           << "  max_curvature: " << narrow.maximum_centerline_curvature
           << "\n";
    if (!narrow.geometry_passable) {
      output << "geometry_failure(s/x/y): " << narrow.geometry_failure_s
             << "/" << narrow.geometry_failure_x
             << "/" << narrow.geometry_failure_y << "\n";
    }
    if (narrow.geometry_passable && !narrow.kinematic_passable) {
      output << "kinematic_failure(s/kappa): " << narrow.kinematic_failure_s
             << "/" << narrow.kinematic_failure_curvature << "\n";
    }
    output << "narrow_reason: " << NarrowReasonName(narrow.narrow_reason)
           << "  expected: "
           << NarrowReasonName(scenario.expected_narrow_reason) << "\n"
           << "obstacle_risks.size: " << obstacle.obstacle_risks.size()
           << "  reference_line_blocked: " << obstacle.reference_line_blocked << "\n"
           << "max_speed: " << constraint.max_speed
           << "  lateral_bound_left/right: " << constraint.lateral_bound_left
           << "/" << constraint.lateral_bound_right;
    if (has_status_) {
      output << "\nLocalPlannerStatusMsg\n"
             << "planner_status: " << PlannerStatusName(latest_status_.planner_status)
             << "  failure_code: "
             << static_cast<int>(latest_status_.failure_code)
             << "\nsolver_called: " << latest_status_.solver_called
             << "  solver_success: " << latest_status_.solver_success
             << "  command_accepted: " << latest_status_.command_accepted
             << "\nreference_v/planned_v/published_v: "
             << latest_status_.reference_velocity << "/"
             << latest_status_.planned_velocity << "/"
             << latest_status_.published_velocity
             << "\npost_solve_safety: "
             << (latest_status_.trajectory_safe ? "PASS" : "FAIL")
             << "  result: " << latest_status_.safety_result
             << "\nplanning_completed: " << latest_status_.planning_completed
             << "  local_path_available: "
             << latest_status_.local_path_available
             << "  trajectory_safe: " << latest_status_.trajectory_safe
             << "  planner_latency_ms: " << latest_status_.planner_latency_ms;
    }
    text.text = output.str();
    array.markers.push_back(text);
    return array;
  }

  void OnTimer() {
    const auto now_time = this->now();
    const builtin_interfaces::msg::Time stamp = now_time;
    const double now = now_time.seconds();

    // Compute dt from wall-clock since last invocation.
    const auto wall_now = std::chrono::steady_clock::now();
    double dt = 1.0 / std::max(1.0, rate_);
    if (last_wall_time_.time_since_epoch().count() > 0) {
      dt = std::chrono::duration<double>(wall_now - last_wall_time_).count();
    }
    last_wall_time_ = wall_now;
    dt = std::max(1.0e-3, dt);

    runner_->Tick(now);
    if (runner_->scene_changed()) {
      ResetScene();
    }
    if (runner_->state() == RunnerState::FINISHED) {
      RCLCPP_INFO_STREAM(this->get_logger(),
                         "[narrow_channel_sim] selected scenario finished: passed="
                         << runner_->last_scene_passed()
                         << ", result=" << runner_->last_result()
                         << "; shutting down");
      timer_->cancel();
      rclcpp::shutdown();
      return;
    }
    const Scenario* scenario = runner_->current();
    if (!scenario || runner_->state() == RunnerState::SETTLING) return;
    ApplyFeedback(dt);
    DecisionInput input = BuildInput(*scenario, now);
    DecisionContext context;
    const auto start = std::chrono::steady_clock::now();
    if (!engine_->ProcessToContext(input, now, &context)) {
      RCLCPP_ERROR_THROTTLE(this->get_logger(), *this->get_clock(), 1000,
                            "[narrow_channel_sim] local decision processing failed");
      return;
    }
    context.decision_latency_ms = std::chrono::duration<double, std::milli>(
        std::chrono::steady_clock::now() - start).count();
    const DecisionOutput output = engine_->BuildOutput(context);
    decision_pub_->publish(ConvertToRos(output.decision_frame));
    scene_pub_->publish(ConvertToRos(output.scene_status));
    debug_pub_->publish(ConvertToRos(engine_->BuildDebugOutput(context)));
    marker_pub_->publish(BuildMarkers(*scenario, context, stamp));
  }

  rclcpp::TimerBase::SharedPtr timer_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>::SharedPtr decision_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::LocalSceneStatusMsg>::SharedPtr scene_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::LocalDecisionDebugOutputMsg>::SharedPtr debug_pub_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr marker_pub_;
  rclcpp::Subscription<nav_msgs::msg::Path>::SharedPtr trajectory_sub_;
  rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr control_sub_;
  rclcpp::Subscription<ld_local_decision_output_msgs::msg::LocalPlannerStatusMsg>::SharedPtr status_sub_;
  std::unique_ptr<ScenarioRunner> runner_;
  std::unique_ptr<LocalDecisionEngine> engine_;
  ScenarioRunnerConfig runner_config_;
  VehicleState vehicle_;
  std::vector<VehicleState> history_;
  nav_msgs::msg::Path latest_trajectory_;
  geometry_msgs::msg::Twist latest_control_;
  LocalPlannerStatus latest_status_;
  builtin_interfaces::msg::Time last_applied_trajectory_stamp_;
  std::chrono::steady_clock::time_point last_wall_time_;
  bool has_trajectory_ = false;
  bool has_control_ = false;
  bool has_status_ = false;
  bool trajectory_feedback_ = true;
  double rate_ = 5.0;
  double wheel_base_ = 2.7;
  double max_steering_angle_ = 0.55;
  double status_panel_x_ = 23.0;
  double status_panel_y_ = 8.5;
  double water_barrier_length_ = 1.2;
  double water_barrier_width_ = 0.45;
  int scenario_number_ = 1;
  uint64_t sequence_ = 0;
};

}  // namespace simulation
}  // namespace local_decision

int main(int argc, char** argv) {
  rclcpp::init(argc, argv);
  auto node = std::make_shared<local_decision::simulation::NarrowChannelClosedLoopNode>();
  rclcpp::spin(node);
  rclcpp::shutdown();
  return 0;
}
