#include <p2/navigator.hpp>
#include <algorithm>
#include <cmath>
#include <limits>
namespace p2::product {
namespace {
Check reject(const char* why) { return {false,why}; }
bool ticket_match(const RouteTicket& a,const RouteTicket& b) {
    return a.context==b.context && a.request==b.request && a.digest==b.digest &&
           a.from_route==b.from_route && a.expires_ns==b.expires_ns;
}
bool bound(const Context& c,const Context& old) {
    return c.task==old.task && c.ego==old.ego && c.epoch==old.epoch &&
           c.stage==old.stage && c.map==old.map && c.scene==old.scene &&
           c.vehicle==old.vehicle && c.composition==old.composition;
}
bool valid_summary(const RouteSummary& s) {
    if (!valid(s.context) || s.context.segment!=1 || s.digest.empty() || s.request_id.empty() ||
        s.segments.empty() || !std::isfinite(s.distance_m) || s.distance_m<0 ||
        (s.duration_s && (!std::isfinite(*s.duration_s) || *s.duration_s<0))) return false;
    double last=0;
    Revision id=0;
    for (const auto& x:s.segments) {
        if (x.id!=++id || !valid(x.goal) || !std::isfinite(x.begin_s) || !std::isfinite(x.end_s) ||
            x.end_s<x.begin_s || std::abs(x.begin_s-last)>1.e-6) return false;
        last=x.end_s;
    }
    return std::abs(last-s.distance_m)<=1.e-6 && !s.segments.back().target.empty();
}
}
void Navigator::abandon(const char* reason) {
    request_.clear(); proposed_.reset(); ticket_.reset();
    ld_=lp_=authorized_=false; status_=reason;
}
void Navigator::invalidate() {
    abandon("invalidated");
    seen_=false; revoked_=true;
}
void Navigator::expire(TimeNs now) {
    if (now<last_ns_ || now<0) { invalidate(); return; }
    last_ns_=now;
    if (!request_.empty() && now>=expires_ns_) abandon("request_expired");
}
Check Navigator::start(Context c,const std::string& request,TimeNs now,TimeNs expires) {
    expire(now);
    if (!valid(c) || c.segment!=1 || request.empty() || expires<=now || now<last_ns_ || now<0 ||
        done_ || requests_.size()>=4096 || requests_.count(request)) return reject("request_replay_or_invalid");
    if (committed_ && (!bound(c,committed_->context) || c.route<=committed_->context.route))
        return reject("stale_route");
    if (!request_.empty()) return reject("merge_inflight_request");
    requested_=c; request_=request; requests_.insert(request); opened_ns_=now;
    expires_ns_=expires; status_="planning"; return {true,{}};
}
Check Navigator::propose(const RouteSummary& s,TimeNs now) {
    expire(now);
    if (now<last_ns_ || request_.empty() || requested_!=s.context || request_!=s.request_id ||
        proposed_ || s.stamp_ns<opened_ns_ || s.stamp_ns>now || now>=s.expires_ns || !valid_summary(s))
        return reject("candidate_mismatch");
    expires_ns_=std::min(expires_ns_,s.expires_ns);
    ticket_=RouteTicket{s.context,request_,s.digest,committed_?committed_->context.route:0,expires_ns_};
    proposed_=s; authorized_=!committed_;
    status_=authorized_?"awaiting_consumers":"awaiting_approval";
    return {true,{}};
}
Check Navigator::prepared(const Preparation& p,TimeNs now) {
    expire(now);
    auto& o=p.origin;
    if (!ticket_ || !ticket_match(*ticket_,p.ticket) || now<last_ns_ ||
        (o.source!="ld" && o.source!="lp") || !authentic(o,requested_,now,o.source).ok ||
        o.source_ns<proposed_->stamp_ns) return reject("wrong_preparation");
    if (!p.verified) { abandon("consumer_rejected"); return reject("consumer_rejected"); }
    if (o.source=="ld") { ld_=true; ld_until_=o.deadline_ns; }
    else { lp_=true; lp_until_=o.deadline_ns; }
    return {true,{}};
}
Check Navigator::decide(const ChangeDecision& e,TimeNs now) {
    expire(now);
    if (!ticket_ || !committed_ || now<last_ns_ || !ticket_match(e.ticket,*ticket_) ||
        !authentic(e.origin,requested_,now,"operator").ok || e.operator_id.empty() ||
        e.origin.source_ns<proposed_->stamp_ns || authorized_) return reject("approval_mismatch");
    if (!e.authorize) { abandon("operator_rejected"); return {true,"no_route_change"}; }
    approval_until_=e.origin.deadline_ns; authorized_=true; status_="approved_pending_commit"; return {true,{}};
}
Check Navigator::commit(const Context& current,const CommitEvidence& proof,TimeNs now) {
    expire(now);
    if (now<last_ns_ || !ticket_) return reject("no_candidate");
    if (current!=(committed_?committed_->context:requested_) || current.route!=(committed_?
            ticket_->from_route:requested_.route)) {
        invalidate(); return reject("active_context_changed");
    }
    if (!ld_ || !lp_ || !authorized_ || now>=ld_until_ || now>=lp_until_ || (committed_ && now>=approval_until_)) return reject("not_prepared_or_approved");
    if (!proof.map_current || !proof.pose_valid || !proof.vehicle_valid || !proof.constraints_valid ||
        !proof.can_execute || proof.old_authority!=authority_ || proof.new_authority<=authority_) {
        invalidate(); return reject("revalidation_failed");
    }
    committed_=proposed_; ++commit_; authority_=proof.new_authority;
    last_target_=0; commit_ns_=now; done_=seen_=revoked_=false;
    abandon("committed_waiting_for_control"); return {true,{}};
}
Check Navigator::control_seen(const Origin& o,Revision id,Revision grant,TimeNs now) {
    expire(now);
    if (!committed_ || done_ || revoked_ || now<last_ns_ || commit_!=id || authority_!=grant ||
        !authentic(o,committed_->context,now,"c1").ok || o.source_ns<commit_ns_) return reject("commit_unconfirmed");
    seen_=true; status_="navigating"; return {true,{}};
}
Check Navigator::revoke(Revision prior,Revision next) {
    if (!committed_ || prior!=authority_ || next<=prior) return reject("authority_mismatch");
    authority_=next; invalidate(); return {true,{}};
}
Check Navigator::from_hold(const Origin& o,Revision prior,Revision next,TimeNs now) {
    expire(now);
    if (!committed_ || done_ || (!seen_ && !revoked_) || prior!=authority_ || next<=prior ||
        o.source_ns<commit_ns_ || !authentic(o,committed_->context,now,"c1").ok || now<last_ns_)
        return reject("hold_not_acknowledged");
    authority_=next; revoked_=false; seen_=true; commit_ns_=now;
    status_="navigating";
    return {true,{}};
}
Check Navigator::renew(Revision prior,Revision next) {
    if (!committed_ || !revoked_ || done_ || prior!=authority_ || next<=prior) return reject("authority_mismatch");
    authority_=next; seen_=revoked_=false; commit_ns_=last_ns_;
    status_="revalidation_pending"; return {true,{}};
}
Check Navigator::advance_target(const TargetEvidence& e,const Tolerance& t,TimeNs now) {
    expire(now);
    if (!executable() || now<last_ns_ || e.commit!=commit_ || e.grant!=authority_ ||
        !authentic(e.origin,committed_->context,now,"c1").ok || e.origin.source_ns<commit_ns_ ||
        e.origin.sequence<=last_target_ || !valid(e.actual) || !e.measured ||
        !std::isfinite(t.position) || !std::isfinite(t.yaw) || t.position<0 || t.yaw<0 ||
        !std::isfinite(e.progress_m)) return reject("arrival_identity");
    auto& c=committed_->context;
    const auto& s=committed_->segments.at(c.segment-1);
    const bool final=c.segment==committed_->segments.size();
    const bool reversal=!final && s.reverse!=committed_->segments[c.segment].reverse;
    if (e.target!=s.target || distance(e.actual,s.goal)>t.position ||
        (t.heading && std::abs(wrap(e.actual.yaw-s.goal.yaw))>t.yaw) ||
        e.progress_m<s.end_s-t.position || e.progress_m>s.end_s+t.position)
        return reject("goal_tolerance");
    if (final || reversal || s.action!=TargetAction::Pass) {
        if (!e.stop || e.stop->origin.instance!=e.origin.instance ||
            e.stop->origin.source_ns<commit_ns_ || e.stop->origin.source_ns>e.origin.source_ns ||
            !stop_verified(*e.stop,c,now,authority_,s.target,t.stable_ns,t.stop_speed).ok)
            return reject("arrival_stop_unconfirmed");
    } else if (!e.crossed) return reject("target_not_crossed");
    last_target_=e.origin.sequence; seen_=false;
    if (final) { done_=true; abandon("completed"); }
    else { ++c.segment; commit_ns_=now; abandon("segment_changed"); }
    return {true,status_};
}
void BlockTimer::reset() {
    since_.reset(); closure_.reset(); edge_.clear(); observation_.clear();
}
Check BlockTimer::confirm_stationary_observation(const Origin& sensor,const std::string& id,
                                                bool unchanged,TimeNs now) {
    if (closure_ || !since_ || !unchanged || id.empty() || observation_!=id ||
        now<=last_ || now>previous_deadline_ || sensor.source_ns!=now ||
        !authentic(sensor,context_,now,"perception").ok) {
        if (!closure_) reset();
        return reject("static_observation_not_continuous");
    }
    last_=now;
    previous_deadline_=sensor.deadline_ns;
    return {true,"unchanged_obstacle_at_rest"};
}
Check BlockTimer::update(const BlockSample& b,TimeNs now) {
    auto& o=b.origin;
    if (delay_<=0 || now<last_ || !authentic(o,o.context,now,"lp").ok ||
        (sequence_ && (o.context!=context_ || o.sequence<=sequence_))) {
        if (now<last_ || now>=o.deadline_ns) reset();
        return reject("invalid_block_evidence");
    }
    if (since_ && o.source_ns>previous_deadline_) reset();
    previous_deadline_=o.deadline_ns;
    last_=now; context_=o.context; sequence_=o.sequence;
    if (closure_) return {true,"already_confirmed"};
    if (!b.locally_blocked || b.business_wait || !b.stopped || !b.observed || b.navigation_paused) {
        reset(); return {true,"not_a_blockage"};
    }
    if (b.edge.empty() || b.observation.empty() || b.measured_stop_ns<0 || b.confirmed_ns<0 ||
        b.measured_stop_ns>o.source_ns || b.confirmed_ns>o.source_ns ||
        !std::isfinite(b.begin) || !std::isfinite(b.end) || b.begin<0 || b.end>1 || b.begin>=b.end) {
        reset(); return reject("missing_block_times_or_scope");
    }
    if (!since_ || edge_!=b.edge || observation_!=b.observation || b.begin!=begin_ || b.end!=end_) {
        since_=now; edge_=b.edge; observation_=b.observation; begin_=b.begin; end_=b.end;
    }
    *since_=std::max(*since_,std::max(b.measured_stop_ns,b.confirmed_ns));
    if (now-*since_<delay_) return {true,"observing"};
    closure_=RoadBlockage{context_.task+"/"+std::to_string(context_.epoch)+"/"+observation_+
        "/"+std::to_string(now),edge_,
        "confirmed_local_blockage",context_.map,begin_,end_,now,observation_};
    return {true,"confirm_blockage"};
}
Check LocalizationSwitch::request(SwitchRecord x,bool stop,TimeNs now) {
    if (!valid(x.context) || x.request.empty() || x.region.empty() || x.mode.empty() || !x.visit ||
        std::abs(static_cast<long long>(x.direction))!=1 || x.begin_ns<0 || x.begin_ns>now ||
        x.deadline_ns<=now || (!x.rolling && !stop) || now<last_ || item_ || !ids_.insert(x.request).second)
        return reject("invalid_localization_request");
    item_=std::move(x); available_=item_->rolling; faulted_=false; last_=now; sequence_=0;
    return {true,{}};
}
Check LocalizationSwitch::accept(const ModeResult& r,TimeNs now) {
    if (!item_ || now<last_ || !authentic(r.origin,item_->context,now,"localization").ok ||
        r.origin.sequence<=sequence_ || r.origin.source_ns<item_->begin_ns ||
        r.request.context!=item_->context || r.request.request!=item_->request || r.request.visit!=item_->visit ||
        r.request.region!=item_->region || r.request.mode!=item_->mode || r.request.direction!=item_->direction ||
        r.request.rolling!=item_->rolling || r.request.begin_ns!=item_->begin_ns ||
        r.request.deadline_ns!=item_->deadline_ns) return reject("localization_identity");
    if (!monitor(now,r.quality,r.jump).ok) return reject("localization_fault");
    sequence_=r.origin.sequence;
    if (!r.acknowledged || !r.confirmed) return {true,"awaiting_new_mode"};
    if (r.actual_mode!=item_->mode) return reject("wrong_mode");
    available_=true; item_.reset(); return {true,{}};
}
Check LocalizationSwitch::monitor(TimeNs now,bool quality,bool jump) {
    if (now<last_ || (item_ && now>=item_->deadline_ns) || !quality || jump) {
        faulted_=true; available_=false; item_.reset(); return reject("localization_fault");
    }
    last_=now; return {true,{}};
}
Check VisibilityWait::observe(const Context& c,const std::string& id,double m,bool limit,
                              bool stopped,TimeNs now,TimeNs interval) {
    if (!valid(c) || id.empty() || !std::isfinite(m) || m<0 || now<now_ || now<0 || interval<=0 ||
        (!id_.empty() && (id!=id_ || context_!=c || m>distance_ || limit_!=interval)))
        return reject("visibility_scope");
    id_=id; context_=c; distance_=m; limit_=interval; now_=now;
    if (limit && stopped && !since_) since_=now;
    if (since_ && now-*since_>=interval) escalated_=true;
    return {true,escalated_?"manual_required":since_?"waiting":"approach"};
}
TimeNs VisibilityWait::remaining_ns() const {
    return since_?std::max<TimeNs>(0,limit_-(now_-*since_)):limit_;
}
Check VisibilityWait::recover(const Recovery& r,bool visible) {
    if (!since_ || !visible || !r.real_stop || !r.input_valid || !r.new_plan || !r.control_valid ||
        (escalated_ && (!r.confirmed || !r.rebuilt))) return reject("visibility_not_revalidated");
    *this={}; return {true,{}};
}
} // namespace p2::product
