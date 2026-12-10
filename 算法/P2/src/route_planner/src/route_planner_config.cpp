#include <route_planner/route_planner_config.h>

#include <algorithm>
#include <cmath>
#include <exception>
#include <sstream>

namespace route_planner {
using planning_fault::PlanErrorCode;
using planning_fault::PlanFault;


RoutePlannerConfig::RoutePlannerConfig()
    : back_speed_limit(false),
      chassis_type(20),
      dynamic_line_keep_distance(3.0),
      update_edge_distance(0.1),
      start_yaw_threshold(1.0),
      turn_angle_threshold(1.57),
      curve_factor(0.3),
      dynamic_plan_speed(0.5) {}

namespace {

void setFailure(PlanFault& failure,
                PlanErrorCode code,
                const std::string& parameter,
                const std::string& value,
                const std::string& allowed) {
  failure.clear();
  failure.trySet(code, "planner_config_load");
  failure.put("parameter", parameter);
  failure.put("value", value);
  failure.put("allowed", allowed);
}

}  // namespace

PlanFault RoutePlannerConfig::load(rclcpp::Node& node) {
  PlanFault failure;
  replan_rule_texts.clear();

  try {
    back_speed_limit =
        node.declare_parameter<bool>("move_base.back_speed_limite", false);
    chassis_type =
        node.declare_parameter<int>("move_base.vehicle.chassis_type", 20);
    dynamic_line_keep_distance =
        node.declare_parameter<double>("route_planner.d_line", 3.0);
    update_edge_distance =
        node.declare_parameter<double>("route_planner.update_edge_dis", 0.1);
    start_yaw_threshold =
        node.declare_parameter<double>("route_planner.angle", 1.0);
    turn_angle_threshold =
        node.declare_parameter<double>("route_planner.turn_angle_threshold", 1.57);
    curve_factor =
        node.declare_parameter<double>("route_planner.curve_factor", 0.3);
    dynamic_plan_speed =
        node.declare_parameter<double>("route_planner_node.d_plan_speed", 0.5);

    for (int i = 1; i <= 5; ++i) {
      const std::string name = "route_planner_node.ruler" + std::to_string(i);
      const std::string text = node.declare_parameter<std::string>(name, "");
      if (!text.empty()) replan_rule_texts.push_back(text);
    }
    path_rule_file =
        node.declare_parameter<std::string>("route_planner_node.file_path", "");
  } catch (const std::exception& error) {
    setFailure(failure,
               PlanErrorCode::GP2011_INVALID_PLANNER_PARAMETER,
               "ROS2_parameter_declaration",
               error.what(),
               "parameter value must match its declared type");
    return failure;
  }


  if (chassis_type != 10 && chassis_type != 20) {
    setFailure(failure,
               PlanErrorCode::GP2005_UNSUPPORTED_CHASSIS_TYPE,
               "move_base.vehicle.chassis_type",
               std::to_string(chassis_type),
               "10 or 20");
    return failure;
  }
  if (!std::isfinite(turn_angle_threshold) || turn_angle_threshold < 0.0 ||
      turn_angle_threshold > M_PI) {
    setFailure(failure,
               PlanErrorCode::GP2006_INVALID_TURN_THRESHOLD,
               "route_planner.turn_angle_threshold",
               std::to_string(turn_angle_threshold),
               "[0, pi] rad");
    return failure;
  }
  if (!std::isfinite(start_yaw_threshold) || start_yaw_threshold < 0.0 ||
      start_yaw_threshold > M_PI) {
    setFailure(failure,
               PlanErrorCode::GP2007_INVALID_START_YAW_THRESHOLD,
               "route_planner.angle",
               std::to_string(start_yaw_threshold),
               "[0, pi] rad");
    return failure;
  }

  struct NumericParameter {
    const char* name;
    double value;
    bool allow_zero;
  };
  const NumericParameter numeric_parameters[] = {
      {"route_planner.d_line", dynamic_line_keep_distance, true},
      {"route_planner.update_edge_dis", update_edge_distance, false},
      {"route_planner.curve_factor", curve_factor, true},
      {"route_planner_node.d_plan_speed", dynamic_plan_speed, false}};

  for (const NumericParameter& parameter : numeric_parameters) {
    const bool range_ok = parameter.allow_zero ? parameter.value >= 0.0
                                                : parameter.value > 0.0;
    if (!std::isfinite(parameter.value) || !range_ok) {
      setFailure(failure,
                 PlanErrorCode::GP2011_INVALID_PLANNER_PARAMETER,
                 parameter.name,
                 std::to_string(parameter.value),
                 parameter.allow_zero ? "finite and >= 0" : "finite and > 0");
      return failure;
    }
  }
  return failure;
}

std::string RoutePlannerConfig::summary() const {
  std::ostringstream out;
  out << "back_speed_limit=" << back_speed_limit
      << ", chassis_type=" << chassis_type
      << ", d_line=" << dynamic_line_keep_distance
      << ", update_edge_dis=" << update_edge_distance
      << ", start_yaw_threshold_rad=" << start_yaw_threshold
      << ", turn_angle_threshold_rad=" << turn_angle_threshold
      << ", curve_factor=" << curve_factor
      << ", d_plan_speed=" << dynamic_plan_speed
      << ", replan_rule_count=" << replan_rule_texts.size()
      << ", path_rule_file=" << path_rule_file;
  return out.str();
}

}  // namespace route_planner
