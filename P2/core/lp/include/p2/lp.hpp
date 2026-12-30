#pragma once

#include <p2/contracts.hpp>

namespace p2 {
// Stateful only within one execution context. Never replay a previous trajectory.
class LP {
public:
    Readiness ready(const RoutePlan&, const Context&, Millis now) const;
    Trajectory plan(const Ego&, const Vehicle&, const RoutePlan&, const SceneConstraints&,
                    const Permission&, Millis now);

private:
    Header last_ego_;
    Revision last_grant_{};
    bool last_move_{};
    // Preserve the obstacle footprint until the complete return path has
    // cleared it, even if it leaves the sensor field during the manoeuvre.
    std::optional<Object> bypass_;
};
} // namespace p2
