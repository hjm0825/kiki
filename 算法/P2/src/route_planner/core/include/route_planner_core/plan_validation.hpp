#pragma once

#include <cstddef>
#include <route_planner_core/types.hpp>
#include <planning_fault/plan_fault.h>

namespace gp_core {

bool isFiniteRoutePose(const Pose& pose);

// Removes non-routable boundary geometry while preserving the node indices used
// by the remaining planning edges. Returns the number of removed edges.
std::size_t filterBoundaryEdges(GeometryGraph& route_map);

planning_fault::PlanFault validateRouteMap(
    const GeometryGraph& route_map,
    const std::string& stage);

}  // namespace gp_core
