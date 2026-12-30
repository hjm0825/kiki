#include <p2/mission.hpp>
#include <utility>

namespace p2 {
namespace {
constexpr std::size_t max_outstanding = 64;
constexpr std::size_t max_tasks_per_run = 1024; // keep every completed identity for replay rejection
}

Check MissionQueue::enqueue(const RouteRequest& request, Millis now) {
    const auto& h = request.header;
    const auto& c = h.context;
    if (locked_) return {false, "queue_locked"};
    if (!fresh(h, c, now) || h.source != "nav" || h.instance != c.task)
        return {false, "invalid_navigation_request"};
    if (request.start.empty() || request.goal.empty() ||
        !valid(request.measured_start) || !valid(request.destination))
        return {false, "invalid_mission_goal"};
    const auto outstanding = pending_.size() + (active_ ? 1U : 0U);
    if (outstanding >= max_outstanding || outstanding + history_.size() >= max_tasks_per_run)
        return {false, "queue_capacity"};
    const auto conflicts = [&c](const Context& other) {
        return c.ego != other.ego || c.epoch != other.epoch || c.task == other.task;
    };
    if (active_ && conflicts(active_->header.context)) return {false, "active_task_conflict"};
    for (const auto& next : pending_)
        if (conflicts(next.header.context)) return {false, "queued_task_conflict"};
    for (const auto& previous : history_)
        if (conflicts(previous.context)) return {false, "past_task_conflict"};
    pending_.push_back(request);
    return {true, "queued"};
}

std::optional<RouteRequest> MissionQueue::dispatch(Millis now) {
    if (locked_ || paused_) return std::nullopt;
    if (active_) {
        reason_ = "stage_in_progress";
        return std::nullopt;
    }
    if (pending_.empty()) {
        reason_ = "empty_queue";
        return std::nullopt;
    }
    const Header& h = pending_.front().header;
    if (!fresh(h, h.context, now)) {
        reason_ = "invalid_dispatch_time";
        return std::nullopt;
    }
    active_ = std::move(pending_.front());
    pending_.pop_front();
    reason_ = "dispatched";
    return active_;
}

Check MissionQueue::settle(const Permission& outcome) {
    if (outcome.move || !outcome.grant || outcome.reason.empty())
        return {false, "invalid_navigation_outcome"};
    for (const auto& previous : history_) {
        if (previous.context != outcome.context) continue;
        if (previous.grant != outcome.grant || previous.phase != outcome.phase ||
            previous.reason != outcome.reason) return {false, "conflicting_outcome"};
        return {true, "outcome_recorded"};
    }
    if (locked_ || !active_ || active_->header.context != outcome.context)
        return {false, "no_matching_stage"};
    switch (outcome.phase) {
    case Phase::Arrived: break;
    case Phase::Cancelled:
        paused_ = true; // only explicit user continuation can release the next task
        break;
    case Phase::Rejected:
    case Phase::Fault:
        locked_ = true; // no in-band recovery or new grant while safety is unknown
        break;
    default: return {false, "not_terminal"};
    }
    history_.push_back(outcome);
    reason_ = outcome.reason;
    active_.reset();
    return {true, "outcome_recorded"};
}

Check MissionQueue::resume_after_cancel(const Context& cancelled) {
    if (locked_ || !paused_ || history_.empty() || history_.back().phase != Phase::Cancelled ||
        history_.back().context != cancelled) return {false, "no_matching_cancellation"};
    paused_ = false;
    reason_ = "continuation_confirmed";
    return {true, reason_};
}
} // namespace p2
