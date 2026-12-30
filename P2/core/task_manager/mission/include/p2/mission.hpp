#pragma once
#include <p2/contracts.hpp>
#include <deque>

namespace p2 {
// Single-ego queue of one-stage A-to-B tasks. Only NAV determines the outcome.
class MissionQueue {
public:
    Check enqueue(const RouteRequest& request, Millis now);
    std::optional<RouteRequest> dispatch(Millis now);
    Check settle(const Permission& outcome);
    Check resume_after_cancel(const Context& cancelled);
    const std::optional<RouteRequest>& active() const noexcept { return active_; }
    const std::deque<RouteRequest>& pending() const noexcept { return pending_; }
    const std::vector<Permission>& history() const noexcept { return history_; }
    const std::string& reason() const noexcept { return reason_; }
private:
    std::deque<RouteRequest> pending_;
    std::optional<RouteRequest> active_;
    std::vector<Permission> history_;
    bool paused_{}, locked_{};
    std::string reason_;
};
} // namespace p2
