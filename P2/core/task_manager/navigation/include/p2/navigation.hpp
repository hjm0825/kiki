#pragma once
#include <p2/contracts.hpp>
#include <map>
#include <set>
#include <tuple>

namespace p2 {
// One instance per stage. The first frame uses permission() after start.
// In later frames deliver events, then step with the last issued grant's receipt.
class Navigation {
public:
    Check start(const RouteRequest& request, const Header& gp, const Readiness& ld,
                const Readiness& lp, Millis now);
    Check reject(const RouteRequest& request, std::string reason, Millis now);
    Check event(const Event& event, Millis now);
    Permission step(Millis now, const Readiness& ld, const Readiness& lp,
                    const std::optional<Receipt>& last);
    Permission fault(std::string reason);
    const Permission& permission() const noexcept { return permission_; }
    std::size_t pause_count() const noexcept { return pauses_.size(); }
    std::vector<std::string> pause_reasons() const;
private:
    using EventKey = std::tuple<std::string, std::string, Revision>;
    using PauseKey = std::tuple<std::string, std::string, std::string>;
    struct Ack { Event event; Check result; };
    std::map<EventKey, Ack> acks_;
    std::set<PauseKey> pauses_;
    Permission permission_;
    Header route_;
    Revision issued_grant_{}, receipt_sequence_{};
    Millis activated_ms_{}, last_time_{}, issued_ms_{}, receipt_stamp_{};
    bool terminal() const noexcept;
    void transition(Phase phase, std::string reason);
};
} // namespace p2
