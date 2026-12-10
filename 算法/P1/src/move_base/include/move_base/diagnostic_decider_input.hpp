#ifndef MOVE_BASE_DIAGNOSTIC_DECIDER_INPUT_HPP
#define MOVE_BASE_DIAGNOSTIC_DECIDER_INPUT_HPP

#include <carla_sim_msgs/diagnostic_input_age.hpp>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <sta_nav_msgs/msg/route_path.hpp>
#include <std_msgs/msg/header.hpp>
#include <cmath>

namespace move_base_diagnostics {

// Captured under the existing PlanningResult mutex, never used by business code.
struct PlanningInputEvidence {
  std_msgs::msg::Header header;
  std_msgs::msg::Header path_header;
  uint64_t compute_sequence = 0;
  uint8_t result_stage = 0;
  bool captured = false;
};

// References to the values supplied to the existing setters. No copy of the
// planner/decider state, request matching, control decision, or input repair.
struct DeciderInputs {
  const geometry_msgs::msg::Pose & robot;
  const sta_nav_msgs::msg::RoutePath & route;
  int curve;
  const std::vector<geometry_msgs::msg::PoseStamped> & local_path;
  int plan_status;
  int vehicle_index;
  int obstacle_index;
  double obstacle_distance;
  double static_distance;
  bool bypass;
  bool intersection;
  bool narrow;
  bool platform;
  const std::string & coordinate_frame;
};

struct DeciderInputAssessment {
  const char * branch = "ROUTE";
  bool finite = true;
  bool available = true;
  bool frame = true;
  bool route_required = false;
  bool local_required = false;
  bool static_required = false;
};

inline DeciderInputAssessment assessDeciderInputs(const DeciderInputs & in,
    const PlanningInputEvidence & metadata) {
  DeciderInputAssessment result;
  // Same match priority as DecisionManager. This selects diagnostic applicability
  // only; the original handlers still select and execute the business behavior.
  if (in.bypass) {
    result.branch = "BYPASS";
    result.local_required = true;
  } else if (in.intersection || (!in.narrow && !in.platform)) {
    result.branch = in.intersection ? "INTERSECTION_ROUTE" : "GENERAL_ROUTE";
    result.route_required = true;
  } else {
    result.branch = in.narrow ? "NARROW" : "PLATFORM";
    result.static_required = true;
    result.finite = std::isfinite(in.static_distance);
    // Negative finite distances follow the existing first comparison; NaN
    // follows its existing final else. No new range or default is introduced.
    const bool original_static_branch = in.static_distance <= 0.05 ||
      (in.static_distance > 0.05 && in.static_distance < 0.35) ||
      (in.static_distance > 0.35 && in.static_distance <= 0.5) ||
      (in.static_distance > 0.5 && in.static_distance <= 1.0);
    result.route_required = !original_static_branch;
  }
  if (result.route_required || result.local_required) {
    result.finite = result.finite && std::isfinite(in.robot.position.x) &&
      std::isfinite(in.robot.position.y);
  }
  if (result.local_required) {
    // These are the original handler's early-return guards, not a new solver
    // for its later index arithmetic or physical feasibility.
    result.available = !in.local_path.empty() && in.plan_status != -1 && in.vehicle_index != -1;
    if (result.available) {
      result.finite = result.finite && std::isfinite(in.obstacle_distance);
      const auto matching = [&](const std::string & frame) {
        return frame.empty() || frame == in.coordinate_frame;
      };
      if (metadata.captured) {
        result.frame = matching(metadata.header.frame_id) && matching(metadata.path_header.frame_id);
      }
      for (const auto & point : in.local_path) {
        result.finite = result.finite && std::isfinite(point.pose.position.x) &&
          std::isfinite(point.pose.position.y);
        result.frame = result.frame && matching(point.header.frame_id);
      }
    }
  }
  if (result.route_required) {
    result.available = in.curve >= 0 && static_cast<size_t>(in.curve) < in.route.curves.size();
    if (result.available) {
      const auto & curve = in.route.curves[in.curve];
      result.available = !curve.points.empty();
      if (result.available) {
        result.finite = result.finite && std::isfinite(in.obstacle_distance) && std::isfinite(curve.resolution);
        for (const auto & point : curve.points) {
          result.finite = result.finite && std::isfinite(point.x) && std::isfinite(point.y);
        }
        for (double velocity : curve.vels) result.finite = result.finite && std::isfinite(velocity);
      }
    }
    // RoutePath.header.frame_id also carries the original same_mode sentinel;
    // it is not repurposed here as a mandatory coordinate declaration.
  }
  return result;
}

inline et7_diagnostics::Evidence observeDeciderInputs(et7_diagnostics::Work & work,
    const DeciderInputs & in, const PlanningInputEvidence & metadata,
    const rclcpp::Clock::SharedPtr & clock) noexcept {
  try {
  if (!metadata.captured) {
    // Do not end the Work before the original decision actually completes.
    // Coverage stays in Source; known inputs are not cleared by missing data.
    const et7_diagnostics::InputAge age;
    et7_diagnostics::Evidence evidence{{"input_metadata_captured", "false"}};
    et7_diagnostics::appendInputAgeEvidence(evidence, age);
    et7_diagnostics::observeInputAge(work, "planning_result", "DECIDER", age, evidence);
    return evidence;
  }
  const auto assessment = assessDeciderInputs(in, metadata);
  const auto now_ns = clock ? clock->now().nanoseconds() : 0;
  const bool simulated = clock && clock->get_clock_type() == RCL_ROS_TIME && clock->ros_time_is_active();
  const auto age = et7_diagnostics::assessInputAge(metadata.header.stamp.sec,
    metadata.header.stamp.nanosec, now_ns, simulated);
  et7_diagnostics::Evidence evidence{
    {"input_branch", assessment.branch},
    {"input_route_required", assessment.route_required ? "true" : "false"},
    {"input_local_path_required", assessment.local_required ? "true" : "false"},
    {"input_static_distance_required", assessment.static_required ? "true" : "false"},
    {"input_curve_index", std::to_string(in.curve)},
    {"input_route_curve_count", std::to_string(in.route.curves.size())},
    {"input_local_path_count", std::to_string(in.local_path.size())},
    {"input_vehicle_index", std::to_string(in.vehicle_index)},
    {"input_obstacle_index", std::to_string(in.obstacle_index)},
    {"input_coordinate_frame", in.coordinate_frame},
    {"input_units_contract", "xy_and_distances_m; curve_vels_m_per_s; current_handlers_do_not_consume_pose_quaternions"},
    {"input_metadata_captured", metadata.captured ? "true" : "false"},
    {"input_planning_stamp_sec", std::to_string(metadata.header.stamp.sec)},
    {"input_planning_stamp_nanosec", std::to_string(metadata.header.stamp.nanosec)},
    {"input_planning_result_stage", std::to_string(metadata.result_stage)},
    {"input_original_compute_sequence", std::to_string(metadata.compute_sequence)},
    {"input_receiver_ros_ns", std::to_string(now_ns)},
    {"input_receiver_sim_clock_active", simulated ? "true" : "false"},
    {"input_scope", "supplied_values_for_current_handler; static_distance_has_no_header; no_index_solver_or_physical_feasibility_or_exact_request_pairing; units_are_conventions"}
  };
  et7_diagnostics::appendInputAgeEvidence(evidence, age);
  et7_diagnostics::observeInputAge(work, "planning_result", "DECIDER", age, evidence);
  if (age.assessed || !age.stamp_valid) work.condition("input_stamp", age.stamp_valid,
    "DECIDER", "INPUT_STAMP_INVALID", "实际消费PlanningResult时间戳nanosec不在ROS字段范围；不修复输入", evidence);
  if (age.assessed || !assessment.finite) work.condition("input_finite", assessment.finite, "DECIDER", "NON_FINITE_INPUT",
    "当前决策分支的输入数值含非有限数；原输入和调用保持", evidence);
  if (age.assessed || !assessment.available) work.condition("input_available", assessment.available, "DECIDER", "INPUT_UNAVAILABLE",
    "当前决策分支命中原输入缺失/无效索引前置条件；原停车/返回保持", evidence);
  if (age.assessed || !assessment.frame) work.condition("input_frame", assessment.frame, "DECIDER", "INPUT_FRAME_MISMATCH",
    "当前绕障输入声明坐标系与当前机器人坐标系不一致；不变换或拒绝输入", evidence);
  return evidence;
  } catch (...) {
    work.observation_failed();
    return {};
  }
}
}  // namespace move_base_diagnostics
#endif
