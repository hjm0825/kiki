#include <route_planner/plan_validation.h>
#include <route_planner/core_conversion.hpp>
#include <route_planner_core/plan_validation.hpp>

namespace route_planner {

bool isFiniteRoutePose(const geometry_msgs::msg::Pose& pose) {
  return gp_core::isFiniteRoutePose(toCore(pose));
}

std::size_t filterBoundaryEdges(sta_nav_msgs::msg::GeometryGraph& graph) {
  auto work = toCore(graph);
  const auto removed = gp_core::filterBoundaryEdges(work);
  if (removed != 0) graph.edges = fromCore(work.edges);
  return removed;
}

planning_fault::PlanFault validateRouteMap(const sta_nav_msgs::msg::GeometryGraph& graph,
                                          const std::string& stage) {
  return gp_core::validateRouteMap(toCore(graph), stage);
}

}  // namespace route_planner
