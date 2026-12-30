#pragma once

#include <p2/contracts.hpp>

namespace p2 {
// Re-check the entire candidate against current inputs, without solver state.
Check validate(const Trajectory&, const Ego&, const Vehicle&, const RoutePlan&,
               const SceneConstraints&, const Permission&, Millis now);
} // namespace p2
