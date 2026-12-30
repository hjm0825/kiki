#include <p2/navigation.hpp>
#include <iterator>
#include <utility>

namespace p2 {
namespace {
// The ledger lives for one stage. Never evict a processed ID and execute it again.
constexpr std::size_t max_stage_events = 512;

std::string readiness_error(const Context& active, const Readiness& ld, const Readiness& lp) {
    if (ld.context != active) return "ld_context_mismatch";
    if (lp.context != active) return "lp_context_mismatch";
    if (!ld.ready) return "ld_unready:" + ld.reason;
    if (!lp.ready) return "lp_unready:" + lp.reason;
    return {};
}

bool same_event(const Event& a, const Event& b) {
    // Source, instance and sequence are already part of the lookup key.
    return a.header.context == b.header.context && a.header.version == b.header.version &&
           a.header.stamp_ms == b.header.stamp_ms && a.header.expires_ms == b.header.expires_ms &&
           a.command == b.command && a.cause == b.cause;
}
} // namespace

bool Navigation::terminal() const noexcept {
    const auto phase = permission_.phase;
    return phase == Phase::Arrived || phase == Phase::Cancelled ||
           phase == Phase::Rejected || phase == Phase::Fault;
}

void Navigation::transition(Phase phase, std::string reason) {
    // Held/Cancelled consume the same stop request that C1 has just confirmed.
    if (phase != Phase::Held && phase != Phase::Cancelled) ++permission_.grant;
    permission_.phase = phase;
    permission_.move = phase == Phase::Running;
    permission_.reason = std::move(reason);
}

Check Navigation::reject(const RouteRequest& request, std::string reason, Millis now) {
    if (permission_.phase != Phase::Idle) return {false, "stage_already_bound"};
    permission_.context = request.header.context;
    last_time_ = now;
    transition(Phase::Rejected, reason.empty() ? "route_rejected" : std::move(reason));
    return {true, permission_.reason};
}

Check Navigation::start(const RouteRequest& request, const Header& gp, const Readiness& ld,
                        const Readiness& lp, Millis now) {
    if (permission_.phase != Phase::Idle) return {false, "stage_already_bound"};
    const auto& h = request.header;
    const auto& c = h.context;
    std::string reason;
    if (!fresh(h, c, now) || h.source != "nav" || h.instance != c.task ||
        request.start.empty() || request.goal.empty() || request.start == request.goal ||
        !valid(request.measured_start) || !valid(request.destination)) {
        reason = "invalid_navigation_request";
    } else if (!fresh(gp, c, now) || gp.source != "gp" || gp.instance != c.task ||
               gp.sequence != h.sequence || gp.stamp_ms < h.stamp_ms ||
               gp.expires_ms != h.expires_ms) {
        reason = "invalid_gp_commit";
    } else {
        reason = readiness_error(c, ld, lp);
    }
    if (!reason.empty()) {
        reject(request, reason, now);
        return {false, reason};
    }
    permission_.context = c;
    activated_ms_ = last_time_ = issued_ms_ = now;
    route_ = gp;
    transition(Phase::Running, "route_activated");
    issued_grant_ = permission_.grant;
    return {true, permission_.reason};
}

Permission Navigation::fault(std::string reason) {
    if (!terminal()) transition(Phase::Fault, reason.empty() ? "unconfirmed_fault" : std::move(reason));
    return permission_;
}

std::vector<std::string> Navigation::pause_reasons() const {
    std::vector<std::string> result;
    for (const auto& item : pauses_)
        result.push_back(std::get<0>(item) + ":" + std::get<2>(item));
    return result;
}

Check Navigation::event(const Event& input, Millis now) {
    const auto& h = input.header;
    if (!terminal() && permission_.phase != Phase::Idle && now < last_time_) {
        fault("clock_regressed");
        return {false, permission_.reason};
    }
    const EventKey id{h.source, h.instance, h.sequence};
    const auto found = acks_.find(id);
    if (found != acks_.end()) {
        if (!same_event(found->second.event, input)) return {false, "event_id_conflict"};
        return found->second.result;
    }
    if (permission_.phase == Phase::Idle || terminal()) return {false, "inactive_stage"};
    if (!fresh(route_, permission_.context, now)) {
        fault("stage_expired");
        return {false, permission_.reason};
    }
    if (!fresh(h, permission_.context, now) || h.instance != permission_.context.task ||
        h.stamp_ms < activated_ms_ || input.cause.empty())
        return {false, "invalid_event"};
    if (acks_.size() >= max_stage_events) {
        fault("event_capacity_exceeded");
        return {false, permission_.reason};
    }
    const auto next = acks_.lower_bound(id);
    if (next != acks_.end() && std::get<0>(next->first) == h.source &&
        std::get<1>(next->first) == h.instance) return {false, "event_out_of_order"};
    if (next != acks_.begin()) {
        const auto& previous = std::prev(next)->second.event.header;
        if (h.source == previous.source && h.instance == previous.instance && h.stamp_ms < previous.stamp_ms)
            return {false, "event_stamp_regressed"};
    }
    last_time_ = now;
    const auto acknowledge = [&](bool ok, const std::string& reason) {
        Check result{ok, reason};
        acks_.emplace(id, Ack{input, result});
        return result;
    };
    if (permission_.phase == Phase::Cancelling)
        return acknowledge(false, "cancellation_pending");
    const PauseKey cause{h.source, h.instance, input.cause};
    switch (input.command) {
    case Command::Cancel:
        transition(Phase::Cancelling, "cancellation_pending:" + input.cause);
        return acknowledge(true, "cancel_received");
    case Command::Pause:
        pauses_.insert(cause);
        if (permission_.phase == Phase::Running)
            transition(Phase::Stopping, "stopping_for_pause");
        return acknowledge(true, "pause_received");
    case Command::Resume:
        if (permission_.phase != Phase::Held)
            return acknowledge(false, "pause_not_confirmed");
        if (!pauses_.erase(cause)) return acknowledge(false, "pause_source_mismatch");
        // A receipt and both readiness gates are rechecked in step before regrant.
        return acknowledge(true, "release_received");
    default: return acknowledge(false, "unknown_command");
    }
}

Permission Navigation::step(Millis now, const Readiness& ld, const Readiness& lp,
                            const std::optional<Receipt>& last) {
    if (permission_.phase == Phase::Idle || terminal()) return permission_;
    if (now < last_time_) return fault("clock_regressed");
    last_time_ = now;
    const auto& c = permission_.context;
    if (!fresh(route_, c, now)) return fault("stage_expired");
    const auto error = readiness_error(c, ld, lp);
    if (!error.empty()) return fault(error);

    if (!last) {
        // No prior control cycle exists on the activation frame.
        if (receipt_sequence_ || now != activated_ms_)
            return fault("c1_receipt_missing_stop_unconfirmed");
    } else {
        const auto& h = last->header;
        if (!fresh(h, c, now) || h.source != "c1" || h.instance != c.task ||
            h.stamp_ms < issued_ms_ || h.stamp_ms >= now || h.sequence <= receipt_sequence_ ||
            (receipt_sequence_ && h.stamp_ms <= receipt_stamp_) || last->grant != issued_grant_)
            return fault("invalid_c1_receipt_stop_unconfirmed");
        if (!last->accepted) return fault("c1_rejected_stop_unconfirmed");
        receipt_sequence_ = h.sequence;
        receipt_stamp_ = h.stamp_ms;

        // Events can revoke a grant immediately before this step. A late stop or
        // arrival on the old grant is not evidence for the new request.
        if (last->grant == permission_.grant) {
            switch (permission_.phase) {
            case Phase::Running:
                if (last->at_goal && last->stopped) transition(Phase::Arrived, "goal_stopped");
                break;
            case Phase::Stopping:
                if (last->stopped) transition(Phase::Held, "pause_stopped");
                break;
            case Phase::Held:
                if (!last->stopped) return fault("hold_lost");
                if (pauses_.empty()) transition(Phase::Running, "resume_revalidated");
                break;
            case Phase::Cancelling:
                if (last->stopped) transition(Phase::Cancelled, "cancel_stopped");
                break;
            default: break;
            }
        }
    }
    issued_grant_ = permission_.grant;
    issued_ms_ = now;
    return permission_;
}
} // namespace p2
