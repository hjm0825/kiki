#pragma once
#include <p2/contracts.hpp>

namespace p2 {
// Forward only. RoutePlan is consumed directly by LD/LP, only header by NAV.
std::optional<RoutePlan> plan_route(const MapSnapshot& map, const RouteRequest& request,
                                    const Vehicle& vehicle, Millis now, std::string& reason);
} // namespace p2
