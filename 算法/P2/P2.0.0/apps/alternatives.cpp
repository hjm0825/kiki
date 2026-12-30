#include <p2/alternatives.hpp>
#include <algorithm>
#include <cmath>
#include <limits>

namespace p2::product {
namespace {
constexpr TimeNs second=1000000000;
bool same_ticket(const RouteTicket& a,const RouteTicket& b) {
    return a.context==b.context && a.request==b.request && a.digest==b.digest &&
           a.from_route==b.from_route && a.expires_ns==b.expires_ns;
}
}
void Alternatives::reset_clock() { timer_=BlockTimer{}; }
bool Alternatives::blocks(const RouteDelivery& route) const {
    for (const auto& x:book_->active())
        for (const auto& span:route.spans) {
            if (x.edge!=span.source || x.map!=route.summary.context.map) continue;
            auto ends=std::minmax(span.begin_fraction,span.end_fraction);
            if (x.end>ends.first && x.begin<ends.second) return true;
        }
    return false;
}
Check Alternatives::sample(const RoadNetwork& net,const RouteDelivery& route,
                           const Observations& obs,BlockSample b,TimeNs now) {
    if (b.locally_blocked && b.stopped && !b.business_wait && !timer_.confirmation()) {
        const auto hit=book_->project(net,route,obs,b.observation,now);
        b.observed=hit.status.ok;
        if (hit.status.ok) {
            b.edge=hit.edge; b.observation=hit.object; b.begin=hit.begin; b.end=hit.end;
        } else {
            // Ambiguous or stale evidence must never close the current ego edge.
            reason_=hit.status.reason;
        }
    }
    const auto confirmed=timer_.confirmation().has_value();
    if (auto result=timer_.update(b,now); !result.ok) return result;
    if (!confirmed && timer_.confirmation()) {
        const auto status=book_->confirm(net,*timer_.confirmation(),now);
        reason_=status.reason.empty()?"confirmed":status.reason;
        return status;
    }
    return {true,{}};
}
void Alternatives::begin(Navigator& nav,TimeNs now) {
    approved_=changed_=false; ack_.reset();
    nav.expire(now);
    if (!nav.pending()) candidate_.reset();
}
RouteReview Alternatives::review(const Navigator& nav,const RouteDelivery& route) const {
    return {book_->active(),nav.pending(),route.summary,candidate_,ack_,nav.commit_id(),
            route.summary.context.route,nav.status(),reason_,locked_,changed_,start_,resume_,wall_};
}
Check Alternatives::record_commit(const RouteTicket& ticket,bool ld,bool lp,
                                  const std::string& blocked,const Check& result) {
    if (!approved_ || !ack_ || ack_->op!="authorize" || ack_->status!="applied" ||
            ack_->commit_review || !candidate_ || ticket.digest!=candidate_->summary.digest ||
            ticket.request!=candidate_->summary.request_id)
        return {false,"commit_evidence_identity"};
    ack_->commit_review=CommitReview{ticket.request,ticket.digest,blocked,
                                    result.ok?"committed":result.reason,approved_,ld,lp,true};
    return {true,{}};
}
void Alternatives::committed() {
    reset_clock();
    approved_=false; changed_=true;
    candidate_.reset();
    reason_="new_route_waiting_for_control";
    if (ack_) ack_->reason=reason_;
}
void Alternatives::reject(const std::string& why) {
    approved_=false; candidate_.reset();
    reason_=why;
    if (ack_) {ack_->status="rejected"; ack_->reason=why;}
}

Check Alternatives::handle(const RerouteCommand& incoming,const RoadNetwork& net,
        const RouteDelivery& route,Navigator& nav,const RoutingRequest& initial,
        const Vehicle& vehicle,const Ego& measured,bool still,double progress,TimeNs now,
        std::shared_ptr<const RouteDelivery> delivery) {
    const auto& old=route.summary.context;
    auto cmd=incoming;
    const bool continuing=cmd.id.empty() && retry_.has_value();
    if (continuing) {
        if (now-last_attempt_<second) return {true,"cooldown"};
        cmd=*retry_;
    }
    if (cmd.id.empty()) return {true,{}};
    const auto result=[&](bool ok,std::string message) {
        reason_=message;
        ack_=RouteReply{cmd.id,cmd.op,ok?"applied":"rejected",message,now,attempts_,{}};
        return Check{true,message};
    };
    const bool clock_signal=wait_ && cmd.id==wait_->id && cmd.op=="wait" && cmd.wall_duration_ns;
    if (!continuing && (cmd.actor.empty() || cmd.source_ns!=now ||
        (!clock_signal && !seen_.insert(cmd.id).second))) return result(false,"stale_or_duplicate");
    if (old!=measured.header.context || now<0 || now>std::numeric_limits<TimeNs>::max()-15*second ||
        !measured.measured || !valid(measured.pose) || old.map!=net.graph.map || old.scene!=net.graph.scene ||
        !delivery || delivery.get()!=&route || !nav.active() || nav.active()->context!=old)
        return result(false,"context_changed");
    if (cmd.op=="wait") {
        if (clock_signal) {
            if (cmd.actor!=wait_->actor || !cmd.frozen_at_ns || !cmd.resumed_at_ns ||
                *cmd.frozen_at_ns<wait_->source_ns || *cmd.resumed_at_ns!=*cmd.frozen_at_ns ||
                *cmd.wall_duration_ns<=0 || *cmd.resumed_at_ns>now ||
                !timer_.since() || *timer_.since()>wait_->source_ns)
                return result(false,"clock_not_frozen");
            start_=cmd.frozen_at_ns; resume_=cmd.resumed_at_ns; wall_=cmd.wall_duration_ns;
            wait_.reset();
            return result(true,"simulation_clock_freeze_verified");
        }
        if (cmd.value=="仿真暂停") {
            wait_=cmd;
            return {true,"await_scheduler"};
        }
        return result(false,"no_business_wait_evidence");
    }
    const auto closures=book_->active();
    auto found=std::find_if(closures.begin(),closures.end(),[&](const auto& x){return x.id==cmd.closure_id;});
    if (found==closures.end()) return result(false,"unknown_or_cleared_blockage");
    if (cmd.op=="clear") {
        const auto cleared=book_->clear(cmd.closure_id,cmd.actor,now);
        if (!cleared.ok) return result(false,cleared.reason);
        if (nav.pending()) {
            const auto t=*nav.pending();
            const auto a=nav.decide({{t.context,"operator",cmd.actor,1,now,now+second},t,cmd.actor,false},now);
            if (!a.ok) { nav.invalidate(); locked_=true; }
        }
        candidate_.reset(); retry_.reset(); reset_clock();
        return result(true,"cleared_by_operator_recheck_path");
    }
    // Validate identity independently of stationary state. A replay of a
    // consumed proposal must never be confused with a temporary motion hold.
    if ((cmd.op=="authorize" || cmd.op=="reject" || cmd.op=="defer") &&
        (!cmd.ticket || !nav.pending() || !candidate_ || !same_ticket(*cmd.ticket,*nav.pending())))
        return result(false,"stale_or_different_ticket");
    if (locked_ || !still || measured.speed>.005 || !blocks(route) || !nav.executable())
        return result(false,"unavailable_or_not_stationary");
    if (cmd.op=="request" || cmd.op=="fault") {
        if (nav.pending()) return result(false,"request_already_active");
        if (!continuing) attempts_.clear();
        RoutingRequest r=initial;
        if (old.route==std::numeric_limits<Revision>::max()) return result(false,"route_counter_exhausted");
        r.context=old; ++r.context.route;
        r.request_id=cmd.id+"/"+std::to_string(attempts_.size()+1);
        r.measured_start=measured.pose; r.stamp_ns=now;
        r.history=CommittedRoute{route.summary,nav.commit_id(),old.segment,progress};
        r.committed_delivery=std::move(delivery);
        r.forbidden.insert(cmd.forbidden.begin(),cmd.forbidden.end());
        const bool budget=cmd.value=="恢复预算耗尽";
        const bool search=cmd.value=="备选搜索失败" || cmd.value=="搜索失败";
        const bool commit_failure=cmd.value=="候选提交失败" || cmd.value=="提交失败";
        if (cmd.op=="fault" && !budget && !search && !commit_failure && cmd.value!="多模块重复上报")
            return result(false,"unsupported_fault");
        if (cmd.op=="fault" && (budget || search)) {
            // A real bounded search under an injected exhaustion condition.
            // Never fabricate the search response or rewrite the map.
            r.search_budget=1;
        }
        auto candidate=book_->alternate(net,r,vehicle,now);
        if (cmd.op=="fault") {
            if (commit_failure) {
                if (!candidate.status.ok || !candidate.delivery) {
                    attempts_.push_back(r.request_id+"/"+candidate.status.reason);
                    return result(false,"no_candidate_for_commit");
                }
                auto isolated=nav;
                const bool ready=isolated.start(r.context,r.request_id,now,now+10*second).ok &&
                    isolated.propose(candidate.summary,now).ok;
                if (!ready) return result(false,"candidate_not_proposed");
                const auto attempted=isolated.commit(old,{},now);
                attempts_.push_back(r.request_id+"/"+attempted.reason);
                const bool refused=!attempted.ok && attempted.reason=="not_prepared_or_approved";
                return result(refused,refused?"unapproved_commit_refused":"unexpected_commit_result");
            }
            if (cmd.value=="多模块重复上报") {
                const auto before=book_->log().size();
                const auto op=book_->confirm(net,*found,now);
                const bool same=op.ok && op.reason=="already_confirmed" && before==book_->log().size();
                attempts_.push_back(r.request_id+"/"+op.reason);
                return result(same,same?"duplicate_merged":"unexpected_confirmation");
            }
            if (candidate.status.ok) return result(false,"injection_not_effective");
            attempts_.push_back(r.request_id+"/"+candidate.status.reason);
            if (candidate.status.reason!="search_budget_exhausted") {
                retry_.reset();
                return result(false,"search_fault_not_reached");
            }
            if (budget && attempts_.size()<3) {
                retry_=cmd; last_attempt_=now; reason_="retrying_after_search_failure";
                return {true,reason_};
            }
            retry_.reset();
            if (budget) locked_=true;
            return result(true,budget?"search_budget_exhausted_locked":"search_failed_no_change");
        }
        if (!candidate.status.ok || !candidate.delivery)
            return result(false,candidate.status.reason.empty()?"no_alternative":candidate.status.reason);
        if (candidate.delivery->segments.size()!=1 || candidate.summary.segments.front().reverse ||
            blocks(*candidate.delivery) || !verify_delivery(*candidate.delivery,candidate.summary).ok)
            return result(false,"unsafe_or_incompatible_alternative");
        Navigator next=nav;
        if (auto ok=next.start(r.context,r.request_id,now,now+10*second); !ok.ok) return result(false,ok.reason);
        if (auto ok=next.propose(candidate.summary,now); !ok.ok) return result(false,ok.reason);
        candidate_=candidate.delivery;
        nav=std::move(next);
        return result(true,"awaiting_user_approval");
    }
    if (cmd.op!="authorize" && cmd.op!="reject" && cmd.op!="defer")
        return result(false,"unsupported_operation");
    if (cmd.op=="defer") return result(true,"still_waiting_for_user");
    const auto& ticket=*cmd.ticket;
    ChangeDecision d{{ticket.context,"operator",cmd.actor,1,now,now+second},ticket,cmd.actor,cmd.op=="authorize"};
    if (d.authorize && !cmd.recheck) {
        d.authorize=false;
        const auto rejected=nav.decide(d,now);
        if (rejected.ok) candidate_.reset();
        return result(false,"authorization_recheck_failed");
    }
    if (auto ok=nav.decide(d,now); !ok.ok) return result(false,ok.reason);
    if (!d.authorize) {
        candidate_.reset();
        return result(true,"operator_rejected_route");
    }
    approved_=true;
    return result(true,"approved_pending_revalidation");
}
} // namespace p2::product
