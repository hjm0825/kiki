#ifndef ROUTE_PLANNER_ROUTE_PLANNER_CONFIG_H_
#define ROUTE_PLANNER_ROUTE_PLANNER_CONFIG_H_

#include <string>
#include <vector>

#include <rclcpp/rclcpp.hpp>

#include <planning_fault/plan_fault.h>

namespace route_planner {

struct RoutePlannerConfig {
  RoutePlannerConfig();

  planning_fault::PlanFault load(rclcpp::Node& node);
  std::string summary() const;

  bool back_speed_limit;
  int chassis_type;
  double dynamic_line_keep_distance;
  double update_edge_distance;
  double start_yaw_threshold;
  double turn_angle_threshold;
  double curve_factor;
  double dynamic_plan_speed;
  std::vector<std::string> replan_rule_texts;
  std::string path_rule_file;
};

}  // namespace route_planner

#endif  // ROUTE_PLANNER_ROUTE_PLANNER_CONFIG_H_
