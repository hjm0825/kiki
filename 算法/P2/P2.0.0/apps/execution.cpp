#include <p2/execution.hpp>
#include <algorithm>
#include <cmath>
#include <limits>
namespace p2::product {
namespace {
struct Span {
    Trace* trace;
    Stage stage;
    Span(Trace* t,Stage s):trace(t),stage(s) { if(trace) trace->begin(s); }
    ~Span() { if(trace) trace->end(stage); }
};
constexpr TimeNs ms=1000000;
constexpr TimeNs second=1000*ms;
constexpr double position=.12, angle=8.*3.141592653589793/180., stop_speed=.005;
bool clock_range(Millis t) {return t>=0 && t<=(std::numeric_limits<TimeNs>::max()-20*second)/ms;}
Origin source(const Header& h) {
    if (!clock_range(h.stamp_ms) || !clock_range(h.expires_ms)) return {};
    return {h.context,h.source,h.instance,h.sequence,h.stamp_ms*ms,h.expires_ms*ms};
}
bool match(const Header& h,const Context& c,const char* who,Millis now) {
    return fresh(h,c,now) && h.source==who && h.instance==c.task && clock_range(h.expires_ms);
}
// Use only the committed GP delivery and the measured pose. A crossing
// several metres ahead must not become the current segment on a nearest-point
// tie. Also reject a position jump instead of pinning it to a remote endpoint.
std::optional<std::size_t> locate(const RoutePlan& path,const Pose& p,double station,double window) {
    const auto& v=path.samples;
    const auto first=std::lower_bound(v.begin(),v.end(),station-window,
        [](const auto& q,double low) {return q.s<low;});
    std::size_t begin=std::size_t(first-v.begin());
    if (begin) --begin;
    std::optional<std::size_t> index;
    double best=std::numeric_limits<double>::infinity();
    for (std::size_t i=begin;i+1<v.size() && v[i].s<=station+window;++i) {
        const auto& a=v[i];
        const auto& b=v[i+1];
        const double x=b.pose.x-a.pose.x,y=b.pose.y-a.pose.y,length=x*x+y*y;
        if (!(length>0.)) return {};
        const double projection=((p.x-a.pose.x)*x+(p.y-a.pose.y)*y)/length;
        const double t=std::clamp(projection,0.,1.);
        const double s=a.s+t*(b.s-a.s);
        const double d=std::hypot(p.x-a.pose.x-x*t,p.y-a.pose.y-y*t);
        if (d<best) {
            best=d;
            if (std::abs(s-station)>window || (projection>1. && b.s>=station+window) ||
                (projection<0. && a.s<=station-window)) index.reset();
            else index=i;
        }
    }
    return index;
}
bool terminal(Phase p) {
    return p==Phase::Arrived || p==Phase::Cancelled || p==Phase::Rejected || p==Phase::Fault;
}
}
Check Execution::prepare(const MapSnapshot& map,const RouteRequest& req,const Vehicle& v,
                         Millis start,RoutePolicy policy,const RouteCost& weights,SearchMethod method) {
    if (attempted_) return {false,"instance_already_bound"};
    attempted_=true;
    const auto& c=req.header.context;
    authority_={c,1,Phase::Preparing,false,"waiting_for_control"};
    auto reject=[&](std::string why) {
        authority_.phase=Phase::Rejected; authority_.reason=why;
        return Check{false,std::move(why)};
    };
    if (!clock_range(start) || !match(req.header,c,"nav",start) || !valid(req.measured_start) ||
        !valid(req.destination) || req.start.empty() || req.goal.empty() ||
        map.map!=c.map || map.scene!=c.scene) return reject("identity_or_geometry");
    const auto now=start*ms;
    vehicle_.model="T100"; vehicle_.chassis=Chassis::Tractor; vehicle_.drive=Drive::Ackermann;
    vehicle_.revision=c.vehicle; vehicle_.parts={{c.ego,v,{},0,0}};
    if (const auto ok=c1_capability(vehicle_,false,false,false); !ok.ok) return reject(ok.reason);
    {
        Span timer(trace_,Stage::Map);
        RoadNetwork network; network.graph=map;
        if (const auto ok=store_.install(network); !ok.ok) return reject(ok.reason);
    }
    orders_.emplace(c.ego);
    WorkStep arrival; arrival.id=req.goal; arrival.target=req.destination;
    arrival.heading=true; arrival.position_m=position; arrival.yaw_rad=angle;
    const auto expires=req.header.expires_ms*ms;
    if (const auto ok=orders_->submit({c.task,{arrival},{},expires},Submit::Queue,now); !ok.ok)
        return reject(ok.reason);
    RoutingRequest r;
    r.context=c; r.request_id="gp/"+std::to_string(c.route); r.start=req.start;
    r.measured_start=req.measured_start; r.stamp_ns=now; r.expires_ns=expires;
    r.policy=policy; r.custom_weights=weights; r.method=method;
    RouteTarget target;
    target.id=target.node=req.goal; target.pose=req.destination; target.action=TargetAction::Finish;
    target.require_yaw=true; target.position_tolerance=position; target.yaw_tolerance=angle;
    r.targets.push_back(target);
    if (const auto ok=nav_.start(c,r.request_id,now,expires); !ok.ok) return reject(ok.reason);
    RoutingResult result;
    {
        Span timer(trace_,Stage::GP);
        initial_=r;
        result=plan(*store_.snapshot(),r,v,alternatives_.active(),now);
    }
    Span timer(trace_,Stage::Navigation);
    if (!result.status.ok) return reject(result.status.reason);
    if (!result.delivery) return reject("no_topology_or_delivery");
    if (const auto ok=nav_.propose(result.summary,now); !ok.ok) return reject(ok.reason);
    if (result.delivery->segments.size()!=1 || result.summary.segments.front().reverse)
        return reject("c1_single_forward_segment_required");
    if (const auto ok=verify_delivery(*result.delivery,result.summary); !ok.ok) return reject(ok.reason);
    const auto& path=result.delivery->segments.front();
    const auto ld=LD{}.ready(path,c,start);
    const auto lp=LP{}.ready(path,c,start);
    for(const auto& p: {std::make_pair("ld",ld),std::make_pair("lp",lp)}) {
        if (!p.second.ready || p.second.context!=c) return reject(p.first+std::string(":")+p.second.reason);
        Preparation ready{{c,p.first,c.task,1,now,expires},*nav_.pending(),p.second.ready};
        if (const auto ok=nav_.prepared(ready,now); !ok.ok) return reject(ok.reason);
    }
    const auto checked=store_.check_active(c.map,c.scene);
    const CommitEvidence proof{checked.ok,distance(path.samples.front().pose,req.measured_start)<=position,
        profile_check(vehicle_).ok,ld.ready && lp.ready,c1_capability(vehicle_,false,false,false).ok,0,1};
    if (const auto ok=nav_.commit(c,proof,now); !ok.ok) return reject(ok.reason);
    delivery_=result.delivery;
    return {true,{}};
}

Check Execution::apply(const Event& e,TimeNs now,const Cycle& cycle) {
    const auto& h=e.header; const auto& c=authority_.context;
    if (!fresh(h,c,cycle.input.now_ms) || h.instance!=c.task ||
        (h.source!="operator" && h.source!="supervisor") || e.cause.empty() ||
        h.sequence<=commands_[h.source] || terminal(authority_.phase)) return {false,"stale_or_wrong_command"};
    auto cause=h.source+":"+e.cause;
    commands_[h.source]=h.sequence;
    if (e.command==Command::Resume) {
        if (orders_->locks().inhibited() || orders_->manual()) return {false,"independent_lock"};
        if (authority_.phase!=Phase::Held || !paused_.count(cause)) return {false,"no_matching_hold"};
        if (!cycle.input.receipt || !cycle.input.receipt->stopped || !cycle.measured_stationary_ns ||
            *cycle.measured_stationary_ns<second || cycle.input.ego.speed>stop_speed)
            return {false,"stationary_evidence_lost"};
        if (auto ok=orders_->clear_pause(cause); !ok.ok) return ok;
        paused_.erase(cause);
        if (!paused_.empty()) return {true,"other_causes_pending"};
        Gate g{c,authority_.grant+1,valid(cycle.input.ego.pose),store_.check_active(c.map,c.scene).ok,
            profile_check(vehicle_).ok,cycle.input.receipt->accepted,
            cycle.input.observations.complete,!orders_->locks().inhibited()};
        if (auto ok=orders_->recover(g,now); !ok.ok) return ok;
        if (auto ok=nav_.from_hold(source(cycle.input.receipt->header),authority_.grant,g.grant,now);
            !ok.ok) return ok;
        authority_={c,g.grant,Phase::Running,true,"resumed"};
        return {true,"resumed"};
    }
    if (e.command!=Command::Pause && e.command!=Command::Cancel) return {false,"unsupported_command"};
    const bool pause=e.command==Command::Pause;
    BreakRequest b{c,cause,authority_.grant+1,now,now+10*second,second,stop_speed,false};
    if (auto ok=orders_->interrupt(b,pause,cause,true); !ok.ok) return ok;
    if (pause) {
        paused_.insert(cause);
        if (authority_.phase==Phase::Held || authority_.phase==Phase::Stopping) return {true,"added_pause"};
    }
    if (auto ok=nav_.revoke(authority_.grant,b.grant); !ok.ok) return ok;
    stopping_=b;
    authority_={c,b.grant,pause?Phase::Stopping:Phase::Cancelling,false,
                pause?"stopping_for_pause":"cancellation_pending:"+e.cause};
    return {true,"revoked"};
}

Check Execution::change_route(const Cycle& cycle,TimeNs now) {
    const auto& in=cycle.input;
    const auto& c=authority_.context;
    auto next=alternatives_.next();
    if (!next || !nav_.pending() || next->segments.size()!=1 || next->summary.segments.front().reverse ||
        !orders_->ready_for_motion() || !nav_.executable() || !in.receipt || !in.receipt->stopped ||
        in.ego.speed!=0. || !cycle.measured_stationary_ns || *cycle.measured_stationary_ns<second ||
        alternatives_.blocks(*next) || !verify_delivery(*next,next->summary).ok)
        return {false,"new_route_evidence_incomplete"};
    const auto& t=*nav_.pending();
    const auto& path=next->segments.front();
    const auto ld=LD{}.ready(path,t.context,in.now_ms);
    const auto lp=LP{}.ready(path,t.context,in.now_ms);
    Navigator proposed=nav_;
    for (const auto& p:{std::make_pair("ld",ld),std::make_pair("lp",lp)}) {
        if (!p.second.ready || p.second.context!=t.context) return {false,"new_consumer_not_ready"};
        Preparation ready{{t.context,p.first,c.task,in.ego.header.sequence,now,now+100*ms},t,true};
        if (auto ok=proposed.prepared(ready,now); !ok.ok) return ok;
    }
    const auto first=path.samples.front().pose;
    const bool aligned=distance(first,in.ego.pose)<=position &&
                       std::abs(wrap(first.yaw-in.ego.pose.yaw))<=angle;
    // Re-read the operator's current exclusions after preparation. The
    // proposal may have been computed before one of its edges was closed.
    const auto blocked=std::find_if(path.edges.begin(),path.edges.end(),
        [&](const auto& edge) {return cycle.reroute.forbidden.count(edge)!=0;});
    const bool clear=blocked==path.edges.end();
    const bool inputs=in.observations.complete && !cycle.scene.stop_requested &&
                      !cycle.scene.localization_invalid;
    const CommitEvidence evidence{store_.check_active(c.map,c.scene).ok,aligned,profile_check(vehicle_).ok,
        inputs && clear,c1_capability(vehicle_,false,false,false).ok,authority_.grant,authority_.grant+1};
    const auto commit=proposed.commit(c,evidence,now);
    if (auto ok=alternatives_.record_commit(t,ld.ready,lp.ready,clear?std::string{}:*blocked,commit);
            !ok.ok) return ok;
    if (!commit.ok) {
        if (clear || !inputs || !evidence.map_current || !evidence.pose_valid ||
                !evidence.vehicle_valid || !evidence.can_execute || commit.reason!="revalidation_failed")
            return commit;
        // A new exclusion vetoed a real, authorized commit. Keep the old
        // route and closures for inspection, consume the ticket and revoke
        // motion. C1 must acknowledge the new, stationary authority.
        alternatives_.reject(commit.reason);
        Event revoke{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                     Command::Pause,"route_revalidation"};
        if (auto ok=apply(revoke,now,cycle); !ok.ok) return ok;
        if (nav_.pending() || authority_.move || nav_.executable())
            return {false,"denied_route_not_revoked"};
        return {true,"revalidation_held"};
    }
    const auto target=t.context;
    nav_=std::move(proposed);
    delivery_=std::move(next);
    station_=0.; hold_sent_=false; blocked_.reset(); stopped_.reset();
    ld_=Rules{}; lp_=Motion(config_); protection_=Protection{};
    alternatives_.committed();
    authority_={target,evidence.new_authority,Phase::Preparing,false,"route_rebind"};
    return {true,{}};
}
Check Execution::acknowledge(const Cycle& cycle,const Origin& o,TimeNs now) {
    const auto& in=cycle.input;
    const auto& receipt=*in.receipt;
    const auto c=authority_.context;
    if (authority_.phase==Phase::Preparing) {
        if (auto ok=nav_.control_seen(o,nav_.commit_id(),authority_.grant,now); !ok.ok) return ok;
        Gate g{c,authority_.grant+1,in.ego.measured,store_.check_active(c.map,c.scene).ok,
            profile_check(vehicle_).ok,receipt.accepted,in.observations.complete,
            distance(in.ego.pose,route()->samples.front().pose)<=position};
        if (authority_.reason=="route_rebind") {
            if (!receipt.stopped || !cycle.measured_stationary_ns || !slow_since_ ||
                *cycle.measured_stationary_ns<second ||
                *cycle.measured_stationary_ns!=o.source_ns-*slow_since_)
                return {false,"new_route_unconfirmed_stop"};
            if (auto ok=orders_->change_route(g,o,now); !ok.ok) return ok;
        } else if (auto ok=orders_->dispatch(g,now); !ok.ok) return ok;
        if (auto ok=nav_.from_hold(o,authority_.grant,g.grant,now); !ok.ok) return ok;
        authority_={c,g.grant,Phase::Running,true,"route_activated"};
        return {true,{}};
    }
    const auto duration=cycle.measured_stationary_ns.value_or(-1);
    // The C1 receipt describes the preceding measurement. A positive trajectory
    // issued at that instant may already have set the vehicle in motion.
    const bool departing=motion_sent_ && authority_.move && authority_.phase==Phase::Running &&
                         !stopping_ && !receipt.at_goal;
    if (receipt.stopped && (!slow_since_ || duration<second || duration!=o.source_ns-*slow_since_ ||
                            (in.ego.speed>stop_speed && !departing)))
        return {false,"inconsistent_stop_evidence"};
    if (stopping_) {
        if (now>=stopping_->deadline_ns) return {false,"stop_unconfirmed"};
        if (receipt.stopped) {
            StopProof proof{o,authority_.grant,stopping_->id,true,true,receipt.accepted,in.ego.speed,duration};
            if (const auto ok=orders_->stopped(proof,now); !ok.ok) return ok;
            const bool cancel=authority_.phase==Phase::Cancelling;
            authority_.phase=cancel?Phase::Cancelled:Phase::Held;
            authority_.reason=cancel?"cancel_confirmed":"pause_confirmed"; stopping_.reset();
        }
        return {true,{}};
    }
    if (!receipt.at_goal) return {true,{}};
    if (!hold_sent_ || authority_.phase!=Phase::Running || !receipt.stopped) return {false,"arrival_not_correlated"};
    // Correlate the preceding grant here. Defer completion until this tick's
    // operator commands, protection inputs and independent locks are known.
    return {true,{}};
}
Check Execution::intervene(const OperatorMessage& msg,Cycle& cycle,Outcome& out,TimeNs now) {
    auto& in=cycle.input;
    auto& header=msg.header;
    const auto& c=authority_.context;
    auto& receipt=out.intervention.emplace();
    receipt={msg.id,msg.action,msg.session,{},false,orders_->manual(),false,in.now_ms};
    const auto respond=[&](bool ok,std::string why) {
        receipt.accepted=ok;
        receipt.reason=std::move(why);
        return Check{true,receipt.reason};
    };
    const bool direct=msg.action=="takeover" || msg.action=="automatic" || msg.action=="emergency" || msg.action=="link_loss";
    const auto* sender=direct?"execution_monitor":"operator";
    if (!match(header,c,sender,in.now_ms) || header.stamp_ms!=in.now_ms ||
        header.sequence!=in.ego.header.sequence || msg.id.empty() || msg.session.empty() ||
        !actions_.insert(msg.id).second)
        return respond(false,"unbound_or_duplicate");
    const bool still=in.receipt && in.receipt->stopped && in.receipt->accepted &&
        in.ego.speed<=stop_speed && in.receipt->grant==authority_.grant &&
        cycle.measured_stationary_ns && *cycle.measured_stationary_ns>=second;
    const auto next=authority_.grant+1;
    BreakRequest b{c,msg.id,next,now,now+10*second,second,stop_speed,false};
    if (msg.action=="emergency" || msg.action=="link_loss") {
        const bool emergency=msg.action=="emergency";
        const std::string cause=emergency?"execution_monitor:emergency":"execution_monitor:link_loss";
        Incident alarm{{"execution_monitor",c.ego,msg.session},emergency?Risk::Emergency:Risk::Serious,
                       msg.choice,"motion_inhibited","manual_reset_and_reassess","confirmed_clear",now,false};
        if (auto ok=orders_->locks().raise(alarm); !ok.ok) return ok;
        if (!paused_.count(cause)) {
            if (auto ok=orders_->interrupt(b,true,cause,true); !ok.ok) return ok;
            paused_.insert(cause);
            if (authority_.move) {
                if (auto ok=nav_.revoke(authority_.grant,b.grant); !ok.ok) return ok;
                stopping_=b;
                authority_={c,next,Phase::Stopping,false,emergency?"emergency_lock":"control_loss_lock"};
            }
        }
        return respond(true,emergency?"emergency_locked":"link_loss_locked");
    }
    if (msg.action=="reset" || msg.action=="resume") {
        if (!orders_->locks().inhibited()) return respond(false,"no_matching_safety_lock");
        // A one-way request cannot certify release of a physical button.
        if (msg.action=="resume") return respond(false,"emergency_reset_required");
        const auto& locks=orders_->locks().open();
        auto it=locks.find({"execution_monitor",c.ego,msg.session});
        if (it==locks.end() || !it->second.cleared) return respond(false,"cause_active_or_unknown");
    }
    if (msg.action=="reset" || msg.action=="confirm") {
        if (!still || authority_.phase!=Phase::Held || authority_.move || !msg.choice.empty())
            return respond(false,"stationary_evidence_lost");
        return respond(false,"reassessment_pending");
    }
    if (msg.action=="takeover" && authority_.move) {
        if (auto ok=orders_->takeover(msg.session,in.ego.pose,b); !ok.ok) return respond(false,ok.reason);
        if (auto ok=nav_.revoke(authority_.grant,next); !ok.ok) return ok;
        stopping_=b;
        paused_.insert("control:manual");
        authority_={c,next,Phase::Stopping,false,"takeover_suspension"};
        receipt.transfer=orders_->manual();
        return respond(true,"automatic_authority_revoked");
    }
    const bool customer_hold=paused_.count("customer")!=0;
    if (authority_.phase!=Phase::Held || !still || !orders_->manual() ||
        orders_->manual()->id!=msg.session || (!customer_hold && !paused_.count("control:manual")))
        return respond(false,"manual_stop_or_session_missing");
    if (msg.action=="automatic") {
        auto ok=orders_->automatic(msg.session,in.ego.pose);
        receipt.transfer=orders_->manual();
        return respond(ok.ok,ok.reason);
    }
    if (msg.action!="choice" || !orders_->manual()->returned) return respond(false,"customer_decision_required");
    if (msg.choice!="continue" && msg.choice!="cancel" && msg.choice!="hold")
        return respond(false,"invalid_choice");
    const bool cancel=msg.choice=="cancel", go=msg.choice=="continue";
    Gate g{c,next,cycle.fix && cycle.fix->quality && !positioning_.state().pending && valid(in.ego.pose),
           store_.check_active(c.map,c.scene).ok,profile_check(vehicle_).ok,in.receipt->accepted,
           in.observations.complete && out.rules && out.rules->valid && !out.rules->stop &&
           out.guard && out.guard->valid && !out.guard->stop && !orders_->locks().inhibited(),
           cycle.scene.active_route_index.has_value()};
    receipt.relocalized=cycle.fix && cycle.fix->quality && !positioning_.state().pending && cycle.scene.active_route_index.has_value();
    Orders proposed=*orders_;
    if (go && paused_.size()!=1) return respond(false,"other_causes_pending");
    if (!customer_hold) {
        if (auto ok=proposed.clear_pause("control:manual"); !ok.ok) return ok;
    }
    auto choice=cancel?ReturnDecision::Cancel:go?ReturnDecision::Continue:ReturnDecision::Hold;
    if (auto ok=proposed.decide(msg.session,choice,g,now,cancel?std::make_optional(b):std::nullopt); !ok.ok)
        return respond(false,ok.reason);
    if (cancel) {
        if (auto ok=nav_.revoke(authority_.grant,next); !ok.ok) return ok;
        stopping_=b;
        authority_={c,next,Phase::Cancelling,false,"cancellation_pending:cancel"};
    } else if (go && proposed.ready_for_motion()) {
        if (auto ok=nav_.from_hold(source(in.receipt->header),authority_.grant,next,now); !ok.ok) return ok;
        authority_={c,next,Phase::Running,true,"customer_resumed"};
    } else if (!go) paused_.insert("customer");
    if (cancel || go) paused_.erase("customer");
    paused_.erase("control:manual");
    *orders_=std::move(proposed);
    return respond(true,authority_.move?"customer_resumed":cancel?"cancel_accepted":"customer_held");
}
// A withdrawal of an input and a human decision are independent. Rebuild
// the proposed permission on private copies. Only a current, inspected plan
// may commit it. No speculative trajectory or grant reaches control.
Check Execution::reassess(Cycle& cycle,Outcome& out,TimeNs now) {
    auto& in=cycle.input;
    const auto& msg=*cycle.action;
    const auto& c=authority_.context;
    const auto& w=cycle.scene;
    const auto& limits=*out.rules;
    const bool reset=msg.action=="reset";
    const std::string cause=reset?"execution_monitor:emergency":"supervisor:input_loss";
    const bool stationary=in.receipt && in.receipt->stopped && in.ego.measured &&
        in.ego.speed<=stop_speed && cycle.measured_stationary_ns && *cycle.measured_stationary_ns>=second;
    const bool control=in.receipt && in.receipt->accepted && in.receipt->grant==authority_.grant &&
        !in.receipt->at_goal && w.control && w.control->stopped;
    if (!stationary || !control || authority_.phase!=Phase::Held || authority_.move ||
        paused_.size()!=1 || !paused_.count(cause) || orders_->manual() || lp_lost_ || lp_timeout_ ||
        !in.events.empty() || cycle.probe || probe_ || !cycle.reroute.id.empty() ||
        alternatives_.locked() || !alternatives_.active().empty() || w.stop_requested)
        return {false,"other_causes_or_controls_pending"};
    const StopKey key{"execution_monitor",c.ego,msg.session};
    const auto& locks=orders_->locks().open();
    if (reset) {
        auto it=locks.find(key);
        if (!cycle.button || cycle.button->pressed || !button_ || *button_!=msg.session ||
            button_cleared_>=in.now_ms ||
            outage_ || locks.size()!=1 || it==locks.end() || !it->second.cleared ||
            it->second.risk!=Risk::Emergency) return {false,"cause_active_or_unknown"};
    } else {
        if (!locks.empty() || !outage_ || !outage_->locked || outage_->released ||
            !outage_->restored || in.now_ms-*outage_->restored<500 ||
            msg.session!=c.task+"/input/"+outage_->channel+"/"+std::to_string(outage_->since))
            return {false,"input_not_recovered_or_wrong_session"};
    }
    const bool input_ok=cycle.fix && cycle.fix->quality && cycle.fix->header.stamp_ms==in.now_ms &&
        !positioning_.state().pending && valid(in.ego.pose) && in.observations.complete &&
        in.observations.header.stamp_ms==in.now_ms;
    Gate gate{c,authority_.grant+1,input_ok,store_.check_active(c.map,c.scene).ok,
        profile_check(vehicle_).ok,control,out.guard && out.guard->valid && !out.guard->stop &&
        limits.valid && !limits.stop,w.active_route_index.has_value()};
    if (!gate.localization || !gate.current_route || !gate.body || !gate.control || !gate.safe ||
        !gate.progress || !orders_->current() || !nav_.active() || !delivery_)
        return {false,"task_reassessment_failed"};
    auto next=nav_;
    if (auto ok=next.from_hold(source(in.receipt->header),authority_.grant,gate.grant,now); !ok.ok)
        return ok;
    if (!next.executable()) return {false,"route_not_executable"};
    World trial=w;
    trial.permission={c,gate.grant,Phase::Running,true,reset?"emergency_reassessed":"input_confirmed"};
    trial.control.reset();
    MotionResult plan;
    {
        Span timer(trace_,Stage::LP);
        if (binding_) {
            if (auto ok=preview(cycle,out,trial,plan); !ok.ok) return ok;
        } else if (cycle.motion_port) {
            if (!cycle.motion_port->available() || cycle.motion_port->generation()!=lp_generation_ ||
                cycle.selection.route!=SolverRoute::Separate || cycle.selection.path ||
                cycle.selection.speed || cycle.selection.timed || cycle.selection.monotonic_ns)
                return {false,"unsupported_lp_transport_selection"};
            plan=cycle.motion_port->evaluate(trial,limits);
        } else plan=lp_.plan(trial,limits,cycle.selection);
    }
    {
        Span timer(trace_,Stage::Validation);
        if (!plan.accepted || plan.source_ns!=now || plan.trajectory.grant!=gate.grant ||
            plan.trajectory.behavior==Behavior::Stop || plan.request_stop ||
            !inspect(trial,limits,plan,config_).ok)
            return {false,"fresh_motion_not_validated"};
    }
    Orders proposed=*orders_;
    if (reset) {
        const Recovery proof{stationary,input_ok,plan.accepted,control,next.executable(),
                             msg.header.source=="operator",reset,gate.safe && gate.progress};
        if (auto ok=proposed.locks().release(key,proof); !ok.ok) return ok;
    }
    if (auto ok=proposed.clear_pause(cause); !ok.ok) return ok;
    if (auto ok=proposed.recover(gate,now); !ok.ok) return ok;
    if (!proposed.ready_for_motion()) return {false,"mission_not_ready"};
    *orders_=std::move(proposed);
    nav_=std::move(next);
    paused_.erase(cause);
    if (outage_) outage_->released=true;
    if (reset) button_.reset();
    authority_=trial.permission;
    cycle.scene.permission=authority_;
    cycle.scene.control.reset();
    // Deployment trials never reach the publication path. Once reassessed,
    // run the real instance again using the committed Orders and authority.
    if (!binding_) out.motion=std::move(plan);
    out.intervention->relocalized=true;
    return {true,authority_.reason};
}
Outcome Execution::step(Cycle cycle) {
    Outcome out;
    auto& in=cycle.input;
    const auto& c=authority_.context;
    auto finish=[&]() {
        if (in.ego.measured && in.ego.speed<=stop_speed && clock_range(in.now_ms)) {
            if (!slow_since_) slow_since_=in.now_ms*ms;
        } else slow_since_.reset();
        motion_sent_=out.trajectory && out.validation.ok && authority_.move &&
                     out.trajectory->behavior!=Behavior::Stop &&
                     std::any_of(out.trajectory->points.begin(),out.trajectory->points.end(),
                                 [](const auto& pt) { return pt.speed>0.; });
        if (binding_) {
            if (!out.feedback && delivery_ && nav_.active() && clock_range(in.now_ms) &&
                    in.ego.header.context==authority_.context && in.now_ms==last_ms_)
                (void)observe(out,cycle,false);
            prior_=PriorExecution{authority_,in.ego,motion_sent_,-1,nav_.commit_id()};
        }
        out.permission=authority_;
        out.outage=outage_;
        out.visibility=probe_;
        out.nav_state=nav_.status();
        out.commit=nav_.commit_id();
        if (cycle.fix || cycle.position_ack || positioning_.state().pending)
            out.positioning=positioning_.state();
        if (delivery_) {
            out.review=alternatives_.review(nav_,*delivery_);
            out.blockage=alternatives_.timer().confirmation();
            out.blocked_since_ns=alternatives_.timer().since();
        }
        out.pauses.assign(paused_.begin(),paused_.end());
        out.settled=authority_.phase==Phase::Arrived || authority_.phase==Phase::Cancelled;
        out.operation="not_requested";
        if (orders_) {
            out.manual=orders_->manual();
            for (const auto& entry:orders_->locks().open()) out.holds.push_back(entry.second);
            out.mission={orders_->current()!=nullptr,orders_->pending().size(),
                         orders_->history().size(),authority_.reason};
        }
        return out;
    };
    auto fail=[&](std::string why) {
        out.validation={false,why}; out.trajectory.reset();
        authority_={c,authority_.grant+1,Phase::Fault,false,std::move(why)};
        nav_.invalidate();
        return finish();
    };
    if (terminal(authority_.phase)) return finish();
    if (!route() || !orders_) return fail("not_prepared");
    if (binding_ && binding_->assigned_!=this) return fail("installation_owner_changed");
    if (!clock_range(in.now_ms) || in.now_ms<=last_ms_ || !match(in.ego.header,c,"vehicle",in.now_ms) ||
        !in.ego.measured || !valid(in.ego.pose) || in.ego.header.sequence<=last_sequence_ ||
        in.ego.header.stamp_ms!=in.now_ms || !std::isfinite(in.ego.speed) || in.ego.speed<0 ||
        in.ego.speed>vehicle_.parts.front().shape.max_speed) return fail("invalid_ego_or_clock");
    if (authority_.phase==Phase::Preparing && (in.ego.speed!=0. ||
        distance(in.ego.pose,route()->samples.front().pose)>position))
        return fail("initial_motion_not_authorized");
    const auto now=in.now_ms*ms;
    if (!clock_range(route()->header.expires_ms) || now>=route()->header.expires_ms*ms) return fail("route_expired");
    if (cycle.fix && cycle.position_unavailable) return fail("conflicting_position");
    position_required_|=cycle.position_unavailable || bool(cycle.fix);
    const bool missing_position=position_required_ && !cycle.fix;
    const bool missing_view=!in.observations.complete;
    if (!match(in.observations.header,c,"perception",in.now_ms) ||
        (missing_view && (!in.observations.objects.empty() || in.observations.header.stamp_ms!=in.now_ms)) ||
        (authority_.phase==Phase::Preparing && (missing_view || missing_position)))
        return fail("perception_invalid_or_expired");
    if ((last_ms_==-1 && (in.receipt || !in.events.empty())) ||
        (last_ms_>=0 && (!in.receipt || !in.receipt->accepted || !match(in.receipt->header,c,"c1",in.now_ms) ||
          in.receipt->header.stamp_ms!=last_ms_ || in.receipt->header.sequence<=last_receipt_ ||
          in.receipt->grant!=authority_.grant))) return fail("control_feedback_invalid");
    const bool clock_return=paused_.size()==1 && paused_.count("supervisor:coordinator_clock") &&
        in.events.size()==1 && in.events.front().cause=="coordinator_clock" &&
        in.events.front().command==Command::Resume && in.events.front().header.source=="supervisor";
    const auto elapsed=in.now_ms-last_ms_;
    alternatives_.begin(nav_,now);
    last_ms_=in.now_ms; last_sequence_=in.ego.header.sequence;
    if (!in.receipt) return finish(); // First grant is stationary until C1 has acknowledged the context.
    last_receipt_=in.receipt->header.sequence;
    if (binding_) {
        if (!prior_ || cycle.controller_instance.empty() ||
            (!binding_->live_.controller_instance.empty() &&
             binding_->live_.controller_instance!=cycle.controller_instance))
            return fail("controller_instance_changed");
        binding_->live_.controller_instance=cycle.controller_instance;
        prior_->stationary_ns=cycle.measured_stationary_ns.value_or(-1);
        if (!cycle.budget.monotonic_ns || cycle.budget.monotonic_ns()>=cycle.budget.deadline_ns ||
            cycle.selection.route!=SolverRoute::Separate || cycle.selection.path ||
            cycle.selection.speed || cycle.selection.timed || cycle.selection.monotonic_ns ||
            cycle.selection.deadline_ns)
            return fail("invalid_deployed_solver");
    }
    if (lp_generation_ && !cycle.motion_port) return fail("lp_instance_missing");
    if (cycle.motion_port && !lp_generation_) {
        if (!cycle.motion_port->available() || cycle.motion_port->generation()!=1)
            return fail("lp_not_ready");
        lp_generation_=cycle.motion_port->generation();
    }
    if (cycle.dispatch_inhibited) {
        if (authority_.phase!=Phase::Preparing || authority_.move || !in.events.empty() || cycle.action ||
            authority_.reason!="waiting_for_control" || in.now_ms>=1000)
            return fail("invalid_dispatch_hold");
        return finish();
    }
    {
        Span timer(trace_,Stage::Navigation);
        orders_->advance(now);
        if (auto ok=acknowledge(cycle,source(in.receipt->header),now); !ok.ok) return fail(ok.reason);
        if (cycle.motion_port) {
            const auto& port=*cycle.motion_port;
            if (!port.available() && !lp_lost_) {
                if (!authority_.move || port.generation()!=lp_generation_)
                    return fail("lp_exit_identity");
                Incident failure{{"lp",c.ego,c.task+"/lp/"+std::to_string(lp_generation_)},
                    Risk::Serious,"lp_process_exit","motion_inhibited","rebuild_and_confirm",
                    "new_instance_and_revalidation",now,false};
                if (auto ok=orders_->locks().raise(failure); !ok.ok) return fail(ok.reason);
                Event revoke{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                             Command::Pause,"lp_process_exit"};
                if (auto ok=apply(revoke,now,cycle); !ok.ok) return fail(ok.reason);
                lp_lost_=true;
            }
            if (port.available() && port.generation()!=lp_generation_) {
                if (!lp_lost_ || authority_.move || port.generation()!=lp_generation_+1)
                    return fail("unacknowledged_lp_replacement");
                lp_generation_=port.generation();
            }
        }
        if (cycle.button || button_) {
            // Every sample from press through manual reset must be live and
            // bound to one event. Silence can never stand for a released input.
            if (!cycle.button) return fail("button_feedback_missing");
            const auto& s=*cycle.button;
            if (!match(s.header,c,"simulated_button",in.now_ms) || s.header.stamp_ms!=in.now_ms ||
                s.header.sequence!=in.ego.header.sequence || s.event.empty())
                return fail("button_feedback_invalid");
            if (!button_) {
                if (!s.pressed || !cycle.action || cycle.action->action!="emergency" ||
                    cycle.action->choice!="实体急停" || cycle.action->id!=s.event ||
                    cycle.action->session!=s.event) return fail("button_press_unbound");
            } else {
                const StopKey key{"execution_monitor",c.ego,s.event};
                const auto& locks=orders_->locks().open();
                const auto it=locks.find(key);
                if (*button_!=s.event || it==locks.end() || it->second.risk!=Risk::Emergency ||
                    it->second.why!="实体急停" || (it->second.cleared && s.pressed))
                    return fail("button_event_changed");
                if (!s.pressed && !it->second.cleared) {
                    if (auto ok=orders_->locks().clear_cause(key,now); !ok.ok) return fail(ok.reason);
                    button_cleared_=in.now_ms;
                }
            }
        }
        if (cycle.action && cycle.action->action!="choice" && cycle.action->action!="automatic") {
            if (auto ok=intervene(*cycle.action,cycle,out,now); !ok.ok) return fail(ok.reason);
            if (cycle.button && !button_) {
                if (!out.intervention || !out.intervention->accepted) return fail("button_press_rejected");
                button_=cycle.button->event;
            }
        }
        for (const auto& e:in.events) {
            if (e.command==Command::Resume && (missing_view || missing_position ||
                    e.cause=="route_revalidation" || e.cause=="input_loss" || e.cause=="position_handover" ||
                    e.cause=="independent_protection"))
                out.event_results.push_back({false,"internal_interlock"});
            else out.event_results.push_back(apply(e,now,cycle));
        }
        if (terminal(authority_.phase)) return finish();
    }
    const bool still=in.receipt->stopped && in.ego.speed<=stop_speed && in.receipt->grant==authority_.grant;
    if (probe_) {
        probe_->action_id.clear(); probe_->accepted=false;
        probe_->reason=probe_->manual?"manual_required":probe_->waiting?"waiting":"approach";
    }
    if (cycle.probe) {
        const auto& v=*cycle.probe;
        if (!match(v.header,c,v.action=="confirm"?"operator":"navigation",in.now_ms) ||
            v.header.stamp_ms!=in.now_ms || v.header.sequence!=in.ego.header.sequence ||
            v.wait_ns<=0 || v.wait_ns>3600*second || v.event.empty() ||
            (probe_ && v.event!=probe_->event) || (v.cleared && cycle.scene.occlusion) ||
            (!v.cleared && (!cycle.scene.occlusion || cycle.scene.occlusion->event!=v.event)) ||
            v.action.empty()!=v.id.empty() || (!v.id.empty() && !actions_.insert(v.id).second) ||
            (!v.action.empty() && v.action!="reenter" && v.action!="replan" &&
             v.action!="pause" && v.action!="confirm")) return fail("invalid_visibility_input");
    } else if (probe_) return fail("visibility_observation_missing");
    if (outage_ && outage_->released) outage_.reset();
    if (authority_.phase==Phase::Cancelling) return finish();
    if (missing_view || missing_position) {
        const std::string kind=missing_view?"perception":"localization";
        if (!outage_) {
            outage_=Outage{kind,in.now_ms,{},false,false,0};
            Event event{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                        Command::Pause,"input_loss"};
            if (auto ok=apply(event,now,cycle); !ok.ok) return fail("input_loss_veto");
        }
        auto& hold=*outage_;
        ++hold.frames;
        hold.restored.reset();
        hold.locked|=hold.channel!=kind || (missing_view && missing_position) || in.now_ms-hold.since>2000;
        if (authority_.move) return fail("unsafe_revocation");
        // Continue observing actual wheel odometry for the next progress
        // gate. A missing fix never provides a planning pose.
        auto index=locate(*route(),in.ego.pose,station_,position*2.+vehicle_.parts.front().shape.max_speed*double(elapsed)*.002);
        if (!index) return fail("route_progress_jump");
        station_=route()->samples.at(*index).s;
        return finish();
    }
    if (outage_ && !outage_->restored) {
        outage_->restored=in.now_ms;
        outage_->locked|=in.now_ms-outage_->since>2000;
    }
    if (!cycle.reroute.id.empty() || !alternatives_.active().empty()) {
        Span timer(trace_,Stage::Navigation);
        if (auto ok=alternatives_.handle(cycle.reroute,*store_.snapshot(),*delivery_,nav_,initial_,
            vehicle_.parts.front().shape,in.ego,still,station_,now,delivery_); !ok.ok) return fail(ok.reason);
        if (alternatives_.commit_requested()) {
            if (auto ok=change_route(cycle,now); !ok.ok) {
                alternatives_.reject(ok.reason);
                return fail(ok.reason);
            }
            return finish();
        }
    }
    auto& w=cycle.scene;
    if (alternatives_.blocks(*delivery_) || alternatives_.locked()) w.stop_requested=true;
    w.ego=in.ego; w.vehicle=vehicle_.parts.front().shape;
    w.route=*route(); w.observations=in.observations;
    w.permission=authority_; w.now_ns=now;
    if (binding_) {
        // S's supported T100 is one unloaded powered section. Its measured
        // pose and validity are exactly the vehicle sample, not a cached pose.
        if (w.profile || w.body || !w.sections.empty()) return fail("unexpected_body_input");
        w.profile=vehicle_;
        w.body=BodyState{c,in.ego.header.stamp_ms*ms,in.ego.header.expires_ms*ms,
            {{c.ego,in.ego.pose,w.vehicle,0.}},in.ego.measured,{}, {0.}};
        if (auto ok=body_check(vehicle_,*w.body,c,now); !ok.ok) return fail(ok.reason);
    }
    const auto window=position*2.+w.vehicle.max_speed*double(elapsed)*.002;
    w.active_route_index=locate(w.route,w.ego.pose,station_,window);
    if (!w.active_route_index) return fail("route_progress_jump");
    w.ego_stamp_ns=w.ego.header.stamp_ms*ms; w.perception_stamp_ns=in.observations.header.stamp_ms*ms;
    if (in.receipt->grant==authority_.grant)
        w.control=StopEvidence{in.receipt->header,in.receipt->grant,true,
                               in.receipt->stopped && in.ego.speed<=stop_speed};
    else w.control.reset();
    if (auto ok=positioning_.before(w,cycle.fix,cycle.position_ack); !ok.ok) return fail(ok.reason);
    {
        Span timer(trace_,Stage::LD);
        out.guard=protection_.evaluate(w,config_.protection);
        if (!out.guard->valid) return fail(out.guard->reason);
        // Keep the independent guard live after a private solver deadline.
        // Only the common revoked permission reaches C1. An emergency brake
        // does not itself make a transient intrusion a manual reset fault.
        if (lp_timeout_) {
            if (authority_.move || !cycle.motion_port || !orders_->locks().inhibited())
                return fail("lp_timeout_revocation_lost");
            authority_.reason=out.guard->emergency?"red_intrusion":"lp_worker_timeout";
        }
        out.rules=ld_.evaluate(w);
    }
    auto& limits=*out.rules;
    out.constraints=SceneConstraints{limits.header,limits.speed_limit,limits.stop,
                                     limits.reason,limits.objects,limits.stop_before_s};
    if (!limits.valid) return fail(limits.reason);
    if (auto ok=positioning_.after(w,limits); !ok.ok) return fail(ok.reason);
    station_=limits.station;
    if (lp_timeout_) {
        // Never call the poisoned endpoint again, even if the previous
        // solve eventually reports success. A late reply proves that this
        // generation cannot resume. Preserve the original timeout separately.
        if (cycle.motion_port->quarantined() && !lp_quarantined_) {
            Incident lost{{"lp",c.ego,c.task+"/quarantine/"+std::to_string(lp_generation_)},
                Risk::Serious,"lp_generation_quarantined","motion_inhibited","rebuild_and_confirm",
                "new_instance_and_revalidation",now,false};
            if (auto ok=orders_->locks().raise(lost); !ok.ok) return fail(ok.reason);
            lp_quarantined_=true;
        }
        return finish();
    }
    // A withheld reply suspends motion authority on the next tick, even
    // if the vehicle was already stationary. Keep checking this request
    // until expiry. A valid response never overrides another hold.
    if (cycle.fix && !outage_) {
        const auto position_state=positioning_.state();
        if (position_state.pending &&
            position_state.pending->begin_ns<now && !paused_.count("supervisor:position_handover")) {
            Event pause{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                        Command::Pause,"position_handover"};
            if (auto ok=apply(pause,now,cycle); !ok.ok) return fail(ok.reason);
            return finish();
        }
        if (paused_.count("supervisor:position_handover")) {
            if (!position_state.authorized || position_state.pending || !position_state.confirmed ||
                !still || authority_.phase!=Phase::Held || out.guard->stop || limits.stop ||
                orders_->locks().inhibited()) return finish();
            Event resume{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                         Command::Resume,"position_handover"};
            if (auto ok=apply(resume,now,cycle); !ok.ok) return fail(ok.reason);
            w.permission=authority_; w.control.reset();
            if (!authority_.move) return finish();
        }
    }
    if (out.intervention && out.intervention->reason=="reassessment_pending") {
        const auto result=reassess(cycle,out,now);
        out.intervention->accepted=result.ok;
        out.intervention->reason=result.reason;
        if (!result.ok) return finish();
    }
    if (outage_ && !outage_->released) {
        auto& hold=*outage_;
        if (hold.locked || !hold.restored || in.now_ms-*hold.restored<500 || out.guard->stop ||
            limits.stop || !still || authority_.phase!=Phase::Held) return finish();
        Event event{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                    Command::Resume,"input_loss"};
        if (auto ok=apply(event,now,cycle); !ok.ok) return fail(ok.reason);
        hold.released=true;
        w.permission=authority_; w.control.reset();
        if (!authority_.move) return finish();
    }
    if (cycle.action && (cycle.action->action=="choice" || cycle.action->action=="automatic")) {
        if (auto ok=intervene(*cycle.action,cycle,out,now); !ok.ok) return fail(ok.reason);
        w.permission=authority_; w.control.reset();
    }
    // A physical T100 watchdog renewal is distinct from a user pause.
    // While revoked, verify the *same stationary obstacle* from fresh
    // perception. No previous trajectory or LP header is re-published.
    if (paused_.size()==1 && paused_.count("supervisor:coordinator_clock") &&
            alternatives_.timer().since() && !alternatives_.timer().confirmation()) {
        const auto& list=in.observations.objects;
        const auto same_pose=[](const Pose& a,const Pose& b) {
            return a.x==b.x && a.y==b.y && a.yaw==b.yaw;
        };
        const bool unchanged=barrier_ && list.size()==1 && !authority_.move &&
            in.ego.speed==0. && in.receipt->stopped && in.receipt->accepted &&
            in.observations.complete && !limits.stop && !out.guard->stop &&
            !orders_->locks().inhibited() && same_pose(barrier_->ego,in.ego.pose) &&
            barrier_->wall.id==list[0].id && same_pose(barrier_->wall.pose,list[0].pose) &&
            barrier_->wall.width==list[0].width && barrier_->wall.length==list[0].length &&
            list[0].vx==0. && list[0].vy==0. && !list[0].dynamic;
        const auto valid=alternatives_.static_hold(source(in.observations.header),
            barrier_?barrier_->wall.id:std::string{},unchanged,now);
        if (!valid.ok) {barrier_.reset(); blocked_.reset(); stopped_.reset();}
    }
    if (probe_ && probe_->manual && cycle.probe && cycle.probe->action=="confirm") {
        auto ok=visibility_resume(cycle,out,now);
        if (!ok.ok) {probe_->action_id=cycle.probe->id; probe_->reason=ok.reason; return finish();}
        w.permission=authority_; w.control.reset();
    }
    if (lp_lost_) {
        if (authority_.move || !cycle.motion_port || !orders_->locks().inhibited())
            return fail("lp_authority_not_revoked");
        // A restarted process receives the currently committed route, stage,
        // odometry and C1 receipt. Rebuilding its stationary plan is health
        // evidence only. It cannot release an independent serious lock.
        if (cycle.motion_port->available() && lp_generation_>1 && authority_.phase==Phase::Held && still) {
            MotionResult hold;
            {
                Span timer(trace_,Stage::LP);
                hold=cycle.motion_port->evaluate(w,limits);
            }
            Span timer(trace_,Stage::Validation);
            out.validation=inspect(w,limits,hold,config_);
            if (!out.validation.ok || !hold.accepted || hold.trajectory.behavior!=Behavior::Stop ||
                hold.source_ns!=now || hold.trajectory.grant!=authority_.grant)
                return fail("lp_rebuild_not_stationary");
            out.motion=std::move(hold);
            out.restarted_hold_valid=true;
        }
        return finish();
    }
    if (orders_->locks().inhibited() || orders_->manual()) {
        if (authority_.move) return fail("unsafe_interlock");
        return finish();
    }
    if (out.guard->stop && authority_.move) {
        Event event{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                    Command::Pause,"independent_protection"};
        if (auto ok=apply(event,now,cycle); !ok.ok) return fail("protection_veto");
        return finish();
    }
    if (!authority_.move) {
        if (authority_.phase!=Phase::Held || !paused_.count("supervisor:independent_protection") ||
            out.guard->stop || limits.stop || !in.receipt->stopped) return finish();
        Event event{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                    Command::Resume,"independent_protection"};
        if (auto ok=apply(event,now,cycle); !ok.ok) return fail(ok.reason);
        w.permission=authority_; w.control.reset();
        if (!authority_.move) return finish();
    }
    if (!orders_->ready_for_motion() || !nav_.executable()) return fail("authority_not_ready");
    const bool arriving=in.receipt->at_goal && still && !limits.stop && !w.stop_requested &&
            !positioning_.state().pending && authority_.phase==Phase::Running;
    const auto complete=[&]() {
        const auto origin=source(in.receipt->header);
        const auto& summary=*nav_.active(); const auto target=summary.segments.back().target;
        StopProof stop{origin,authority_.grant,target,true,true,in.receipt->accepted,in.ego.speed,*cycle.measured_stationary_ns};
        TargetEvidence e{origin,target,authority_.grant,nav_.commit_id(),in.ego.pose,summary.distance_m,true,true,stop};
        const auto end=route()->samples.back().pose;
        e.progress_m+=(in.ego.pose.x-end.x)*std::cos(end.yaw)+(in.ego.pose.y-end.y)*std::sin(end.yaw);
        if (auto ok=nav_.advance_target(e,{position,angle,stop_speed,second,true},now); !ok.ok) return fail(ok.reason);
        StageEvidence evidence{{c,"nav",c.task,in.ego.header.sequence,now,now+100*ms},authority_.grant,target,
            nav_.done(),in.receipt->stopped,in.ego.measured,false,false,in.ego.pose,target,now};
        if (auto ok=orders_->finish(evidence,now); !ok.ok) return fail(ok.reason);
        authority_={c,authority_.grant+1,Phase::Arrived,false,"pose_and_stop_confirmed"};
        return finish();
    };
    if (arriving && !binding_) return complete();
    if (!out.motion) {
        Span timer(trace_,Stage::LP);
        if (binding_) {
            if (auto ok=solve(cycle,out); !ok.ok) return fail(ok.reason);
        } else if (cycle.motion_port) {
            if (cycle.selection.route!=SolverRoute::Separate || cycle.selection.path ||
                    cycle.selection.speed || cycle.selection.timed || cycle.selection.monotonic_ns)
                return fail("unsupported_lp_transport_selection");
            out.motion=cycle.motion_port->evaluate(w,limits);
        } else out.motion=lp_.plan(w,limits,cycle.selection);
    }
    auto& motion=*out.motion;
    if (cycle.motion_port && !motion.accepted && motion.result==PlanStatus::Timeout &&
            motion.reason=="lp_worker_timeout") {
        if (!motion.request_stop || motion.safety!=MotionSafety::EmergencyStop ||
                motion.state!=MotionState::Stopping || motion.trajectory.behavior!=Behavior::Invalid ||
                !motion.trajectory.points.empty() || !motion.timed.empty() ||
                motion.expires_ns!=now || motion.source_ns!=now ||
                motion.observation_sequence!=in.observations.header.sequence ||
                !motion.previous_success || motion.previous_success+1!=in.ego.header.sequence ||
                !cycle.motion_port->available() || cycle.motion_port->generation()!=lp_generation_)
            return fail("invalid_lp_timeout");
        Incident lost{{"lp",c.ego,c.task+"/timeout/"+std::to_string(lp_generation_)},
            Risk::Recoverable,"lp_worker_timeout","motion_inhibited","verify_endpoint",
            "fresh_solve_and_revalidation",now,false};
        if (auto ok=orders_->locks().raise(lost); !ok.ok) return fail(ok.reason);
        Event revoke{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                     Command::Pause,"lp_worker_timeout"};
        if (auto ok=apply(revoke,now,cycle); !ok.ok) return fail(ok.reason);
        lp_timeout_=true;
        authority_.reason="lp_worker_timeout";
        out.validation={false,"lp_worker_timeout"};
        return finish();
    }
    if (!motion.accepted) return fail(motion.reason.empty()?"planner_failed":motion.reason);
    {
        Span timer(trace_,Stage::Validation);
        out.validation=inspect(w,limits,motion,config_);
        if (!out.validation.ok) return fail(out.validation.reason);
    }
    if (binding_) {
        if (auto ok=observe(out,cycle,true); !ok.ok) return fail(ok.reason);
        if (cycle.budget.monotonic_ns()>=cycle.budget.deadline_ns)
            return fail("publication_budget_expired");
        if (arriving) {
            if (out.feedback->status.progress!=Progress::VerifyGoal)
                return fail("arrival_feedback_unconfirmed");
            return complete();
        }
    }
    if (cycle.probe) {
        if (auto ok=visibility_update(cycle,motion,now); !ok.ok) return fail(ok.reason);
        if (!authority_.move) return finish();
    }
    out.trajectory=motion.trajectory;
    hold_sent_=motion.trajectory.behavior==Behavior::Stop && motion.trajectory.reason=="goal_hold";
    const bool block_stop=still || (clock_return && authority_.move && in.ego.speed==0. &&
                                  in.receipt->stopped && in.receipt->accepted && barrier_);
    if (!block_stop) stopped_.reset();
    else if (!stopped_) stopped_=in.receipt->header.stamp_ms*ms;
    const bool blocked=motion.replan && !motion.block.empty() && !limits.stop;
    barrier_.reset();
    if (blocked && block_stop && in.ego.speed==0. && in.observations.objects.size()==1) {
        const auto& obj=in.observations.objects.front();
        if ("blocked:"+obj.id==motion.block && !obj.dynamic && obj.vx==0. && obj.vy==0.)
            barrier_=Barrier{in.ego.pose,obj};
    }
    if (!blocked) blocked_.reset();
    else if (!blocked_) blocked_=now;
    const auto& sample=w.route.samples.at(std::min(limits.route_index,w.route.samples.size()-1));
    BlockSample obs{source(motion.trajectory.header),sample.edge,motion.block,blocked,limits.stop,block_stop,
                    !w.observations.objects.empty(),false,stopped_.value_or(-1),blocked_.value_or(-1),0,1};
    if (auto ok=alternatives_.sample(*store_.snapshot(),*delivery_,in.observations,obs,now);
        !ok.ok) return fail(ok.reason);
    return finish();
}
} // namespace p2::product
