#ifndef ROUTE_PLANNER_PLAN_VALIDATION_H_
#define ROUTE_PLANNER_PLAN_VALIDATION_H_

#include <cstddef>
#include <string>

#include <geometry_msgs/msg/pose.hpp>
#include <sta_nav_msgs/msg/edge.hpp>
#include <sta_nav_msgs/msg/geometry_graph.hpp>

#include <planning_fault/plan_fault.h>

namespace route_planner {

bool isFiniteRoutePose(const geometry_msgs::msg::Pose& pose);

// Removes non-routable boundary geometry while preserving the node indices used
// by the remaining planning edges. Returns the number of removed edges.
std::size_t filterBoundaryEdges(sta_nav_msgs::msg::GeometryGraph& route_map);

planning_fault::PlanFault validateRouteMap(
    const sta_nav_msgs::msg::GeometryGraph& route_map,
    const std::string& stage);

}  // namespace route_planner

#endif  // ROUTE_PLANNER_PLAN_VALIDATION_H_
