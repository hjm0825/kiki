#pragma once

#include <p2/contracts.hpp>

namespace p2 {
// One instance per active route. Never transfer clear-time evidence between runs.
class LD {
public:
    explicit LD(Millis clear_ms = 500) : clear_ms_(clear_ms) {}
    Readiness ready(const RoutePlan&, const Context&, Millis now) const;
    SceneConstraints evaluate(const Ego&, const Observations&, const RoutePlan&,
                              const Vehicle&, Millis now);

private:
    Millis clear_ms_;
    Header last_ego_, last_perception_;
    std::optional<Object> bypass_;
    bool blocked_{};
    std::optional<Millis> static_clear_since_;
    bool clear_required_{};
    std::optional<Millis> clear_since_;
    std::vector<std::string> crossing_ids_;
};
} // namespace p2
