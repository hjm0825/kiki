#pragma once
#include <p2/closures.hpp>
#include <p2/navigator.hpp>

namespace p2::product {
struct RerouteCommand {
    std::string id, op, actor, closure_id, value;
    TimeNs source_ns{};
    std::set<std::string> forbidden;
    std::optional<RouteTicket> ticket;
    bool recheck{true};
    // External timing witness for the S scheduler. Never derived from wall time here.
    std::optional<TimeNs> frozen_at_ns, resumed_at_ns, wall_duration_ns;
};
struct CommitReview {
    std::string request, digest, blocked_edge, result;
    bool approved{}, ld_ready{}, lp_ready{}, attempted{};
};
struct RouteReply {
    std::string id, op, status, reason;
    TimeNs source_ns{};
    std::vector<std::string> attempts;
    std::optional<CommitReview> commit_review;
};
struct RouteReview {
    std::vector<RoadBlockage> active;
    std::optional<RouteTicket> pending;
    RouteSummary original;
    std::shared_ptr<const RouteDelivery> candidate;
    std::optional<RouteReply> ack;
    Revision commit{},route{};
    std::string status, reason;
    bool locked{}, changed{};
    std::optional<TimeNs> frozen_at_ns, resumed_at_ns, wall_duration_ns;
};

// The session owns the closure records. An order, alternative proposal or
// rejected ticket has no right to delete a record or change an edge.
class Alternatives {
public:
    explicit Alternatives(std::shared_ptr<ClosureSession> book):book_(std::move(book)) {}
    bool blocks(const RouteDelivery&) const;
    Check sample(const RoadNetwork&,const RouteDelivery&,const Observations&,BlockSample,TimeNs);
    const BlockTimer& timer() const {return timer_;}
    Check static_hold(const Origin& sensor,const std::string& target,bool same,TimeNs now) {
        return timer_.confirm_stationary_observation(sensor,target,same,now);
    }
    void reset_clock();
    std::vector<RoadBlockage> active() const {return book_->active();}
    RouteReview review(const Navigator&,const RouteDelivery&) const;
    Check handle(const RerouteCommand&,const RoadNetwork&,const RouteDelivery&,Navigator&,
                 const RoutingRequest&,const Vehicle&,const Ego&,bool still,double station,TimeNs now,
                 std::shared_ptr<const RouteDelivery>);
    bool commit_requested() const {return approved_;}
    bool locked() const {return locked_;}
    const std::shared_ptr<const RouteDelivery>& next() const {return candidate_;}
    void committed();
    Check record_commit(const RouteTicket&,bool,bool,const std::string&,const Check&);
    void reject(const std::string&);
    void begin(Navigator&,TimeNs);
private:
    BlockTimer timer_;
    std::shared_ptr<ClosureSession> book_;
    std::optional<RouteReply> ack_;
    std::shared_ptr<const RouteDelivery> candidate_;
    std::string reason_;
    std::set<std::string> seen_;
    bool approved_{},changed_{},locked_{};
    std::optional<RerouteCommand> retry_,wait_;
    std::vector<std::string> attempts_;
    TimeNs last_attempt_{};
    std::optional<TimeNs> start_,resume_,wall_;
};
} // namespace p2::product
