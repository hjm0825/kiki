#pragma once
#include <p2/diagnostics.hpp>
#include <p2/routing.hpp>
#include <memory>

namespace p2::product {
// NAV retains summaries, authorization and progress, never route geometry.
struct RouteTicket {
    Context context;
    std::string request, digest;
    Revision from_route{};
    TimeNs expires_ns{};
};
struct Preparation {
    Origin origin;
    RouteTicket ticket;
    bool verified{};
};
struct ChangeDecision {
    Origin origin;
    RouteTicket ticket;
    std::string operator_id;
    bool authorize{};
};
struct CommitEvidence {
    bool map_current{}, pose_valid{}, vehicle_valid{}, constraints_valid{}, can_execute{};
    Revision old_authority{}, new_authority{};
};
struct TargetEvidence {
    Origin origin;
    std::string target;
    Revision grant{}, commit{};
    Pose actual;
    double progress_m{};
    bool measured{}, crossed{};
    std::optional<StopProof> stop;
};
struct Tolerance {
    double position{}, yaw{}, stop_speed{};
    TimeNs stable_ns{};
    bool heading{};
};
struct SwitchRecord {
    std::string region, request, mode;
    Revision visit{};
    int direction{};
    bool rolling{};
    Context context;
    TimeNs begin_ns{}, deadline_ns{};
};
struct ModeResult {
    Origin origin;
    SwitchRecord request;
    bool acknowledged{}, confirmed{}, quality{}, jump{};
    std::string actual_mode;
};

class Navigator {
public:
    Check start(Context c,const std::string& request,TimeNs now,TimeNs expires);
    Check propose(const RouteSummary&,TimeNs now);
    Check prepared(const Preparation&,TimeNs now);
    Check decide(const ChangeDecision&,TimeNs now);
    Check commit(const Context& current,const CommitEvidence&,TimeNs now);
    Check control_seen(const Origin&,Revision commit,Revision grant,TimeNs now);
    Check advance_target(const TargetEvidence&,const Tolerance&,TimeNs now);
    Check from_hold(const Origin&,Revision prior,Revision next,TimeNs now);
    Check renew(Revision prior,Revision next);
    Check revoke(Revision prior,Revision next);
    void expire(TimeNs now);
    void invalidate();
    const std::optional<RouteTicket>& pending() const { return ticket_; }
    const std::optional<RouteSummary>& active() const { return committed_; }
    bool executable() const { return committed_.has_value() && authority_ && seen_ && !done_ && !revoked_; }
    Revision commit_id() const { return commit_; }
    Revision authority() const { return authority_; }
    bool done() const { return done_; }
    const std::string& status() const { return status_; }
private:
    Context requested_;
    std::set<std::string> requests_;
    std::string request_, status_{"idle"};
    std::optional<RouteSummary> proposed_, committed_;
    std::optional<RouteTicket> ticket_;
    TimeNs last_ns_{-1}, expires_ns_{}, opened_ns_{}, commit_ns_{};
    TimeNs ld_until_{},lp_until_{},approval_until_{};
    bool ld_{}, lp_{}, authorized_{}, seen_{}, done_{}, revoked_{};
    Revision commit_{}, authority_{}, last_target_{};
    void abandon(const char* reason);
};

struct BlockSample {
    Origin origin;
    std::string edge, observation;
    bool locally_blocked{}, business_wait{}, stopped{}, observed{}, navigation_paused{};
    TimeNs measured_stop_ns{-1}, confirmed_ns{-1};
    double begin{}, end{1.};
};
class BlockTimer {
public:
    explicit BlockTimer(TimeNs delay_ns=10000000000LL):delay_(delay_ns) {}
    Check update(const BlockSample&,TimeNs now);
    // Carry an already proven static obstruction through a coordinator hold.
    // This cannot create or confirm a blockage, only refresh its observation.
    Check confirm_stationary_observation(const Origin&,const std::string&,bool,TimeNs);
    std::optional<TimeNs> since() const { return since_; }
    const std::optional<RoadBlockage>& confirmation() const { return closure_; }
    void reset();
private:
    TimeNs delay_,last_{-1},previous_deadline_{};
    std::optional<TimeNs> since_;
    std::optional<RoadBlockage> closure_;
    Context context_;
    std::string edge_,observation_;
    Revision sequence_{};
    double begin_{},end_{};
};
class LocalizationSwitch {
public:
    Check request(SwitchRecord,bool stop_verified,TimeNs now);
    Check accept(const ModeResult&,TimeNs now);
    Check monitor(TimeNs now,bool quality,bool jump);
    bool usable() const {return available_ && !faulted_;}
    const std::optional<SwitchRecord>& pending() const {return item_;}
private:
    std::optional<SwitchRecord> item_;
    std::set<std::string> ids_;
    bool available_{},faulted_{};
    TimeNs last_{-1};
    Revision sequence_{};
};
class VisibilityWait {
public:
    Check observe(const Context&,const std::string& id,double remaining_m,bool at_limit,
                  bool stopped,TimeNs now,TimeNs limit);
    Check recover(const Recovery&,bool visibility_confirmed);
    bool waiting() const {return since_.has_value();}
    bool manual() const {return escalated_;}
    TimeNs remaining_ns() const;
    double unused_path_m() const {return distance_;}
private:
    std::optional<TimeNs> since_;
    std::string id_;
    Context context_;
    double distance_{};
    TimeNs now_{-1},limit_{};
    bool escalated_{};
};
} // namespace p2::product
