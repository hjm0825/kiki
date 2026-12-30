#include <p2/execution.hpp>
#include <algorithm>
#include <limits>

namespace p2::product {
namespace {
Check no(std::string reason) {return {false,std::move(reason)};}
Origin from_header(const Header& h) {
    if (h.stamp_ms<0 || h.expires_ms<=h.stamp_ms ||
        h.expires_ms>std::numeric_limits<TimeNs>::max()/scene_ms) return {};
    return {h.context,h.source,h.instance,h.sequence,h.stamp_ms*scene_ms,h.expires_ms*scene_ms};
}
}
ExecutionBinding::ExecutionBinding(Composition installed,PluginIdentity speed,
                                   std::string planner,MotionConfig motion,
                                   std::optional<PluginIdentity> resume)
    :request_(installed),resume_speed_(std::move(resume)) {
    request_.speed=std::move(speed);
    live_.installed=std::move(installed);
    live_.motion=std::move(motion);
    live_.planner_instance=std::move(planner);
}
Check Execution::bind(ExecutionBinding& binding) {
    if (attempted_ || binding_ || binding.assigned_ || binding.owner_ ||
        binding.live_.planner_instance.empty())
        return no("installation_already_bound_or_missing");
    binding.assigned_=this;
    binding_=&binding;
    return {true,{}};
}

Check Execution::preview(const Cycle& cycle,Outcome& out,const World& trial,MotionResult& result) {
    auto& b=*binding_;
    if (!b.host_ || b.owner_!=&*orders_ || !prior_ || !cycle.input.receipt ||
        b.endpoint_!=(cycle.motion_port ? cycle.motion_port->endpoint() : nullptr))
        return no("missing_active_installation");
    // Do not mutate the actual Orders, grant, or automatic flag for a trial.
    b.live_.prior=prior_;
    b.live_.control=*cycle.input.receipt;
    b.live_.automatic=false;
    b.live_.grant=authority_.grant;
    out.trial=b.host_->reassess(trial,*out.rules,cycle.budget,result);
    return out.trial->status;
}

Check Execution::solve(Cycle& cycle,Outcome& out) {
    auto& b=*binding_;
    auto& live=b.live_;
    auto& w=cycle.scene;
    const auto& c=authority_.context;
    const auto& ld=*out.rules;
    auto* endpoint=cycle.motion_port ? cycle.motion_port->endpoint() : nullptr;
    if (!prior_ || !cycle.input.receipt || !nav_.active() || nav_.active()->context!=c ||
        prior_->commit!=nav_.commit_id() || (cycle.motion_port && !endpoint) ||
        (b.owner_ && (b.owner_!=&*orders_ || b.endpoint_!=endpoint)))
        return no("deployment_context_changed");
    b.owner_=&*orders_; b.endpoint_=endpoint;
    live.prior=prior_; live.control=*cycle.input.receipt;
    live.authority={c,"nav",c.task,w.ego.header.sequence,w.now_ns,ld.expires_ns};
    live.grant=authority_.grant;
    live.automatic=nav_.executable() && orders_->ready_for_motion() && !orders_->manual() &&
                   !orders_->locks().inhibited() && authority_.move && authority_.phase==Phase::Running;
    if (!b.host_ || b.scope_!=c) {
        if (b.host_) {
            auto next=b.scope_; ++next.route; next.segment=1;
            if (next!=c || prior_->permission.reason!="route_rebind" || !live.control.stopped)
                return no("unconfirmed_route_binding");
        }
        b.scope_=c;
        b.host_.emplace(b,*orders_,config_,endpoint,b.instance_);
        SwitchRequest req{live.authority,c,b.request_,b.instance_?"route_rebind":"dispatch",{}};
        out.trial=b.host_->prepare(w,ld,req,cycle.budget);
        if (!out.trial->status.ok) return out.trial->status;
    }
    // Only an explicit, successful supervisor resume can select a new
    // speed instance. An input-loss recovery, stale operator event or a
    // mere stopped heartbeat cannot act as a switch request.
    if (b.resume_speed_ && authority_.reason=="resumed" &&
        prior_->permission.phase==Phase::Held) {
        const auto& events=cycle.input.events;
        if (b.resume_consumed_ || events.size()!=1 || out.event_results.size()!=1 ||
            !out.event_results.front().ok || out.event_results.front().reason!="resumed" ||
            events.front().command!=Command::Resume || events.front().cause!="lp_speed_handover" ||
            events.front().header.source!="supervisor" ||
            events.front().header.stamp_ms!=cycle.input.now_ms || out.trial ||
            cycle.action || cycle.probe || !cycle.reroute.id.empty())
            return no("unauthorized_speed_handover");
        b.resume_consumed_=true;
        auto requested=b.request_;
        requested.speed=*b.resume_speed_;
        SwitchRequest request{live.authority,c,requested,"speed_on_resume","supervisor:lp_speed_handover"};
        out.handover=b.host_->prepare_resume(w,ld,request,cycle.budget);
        const auto& candidate=*out.handover;
        if (candidate.trial) out.trial=candidate;
        // An unavailable or late endpoint, a failed authority check or
        // a stale snapshot must stop. The single recoverable initialization
        // rejection follows a successful trial, without changing active state.
        if (!candidate.status.ok && (!candidate.previous || !candidate.candidate ||
            !candidate.trial || candidate.speed_used!=requested.speed.id ||
            candidate.path_used!=requested.path.id ||
            candidate.status.reason!="capped_initialization_distance"))
            return candidate.status;
    }
    auto run=b.host_->run(w,ld,cycle.budget);
    out.composition=std::move(run.trace);
    if (!run.output) {
        // Keep the original independent watchdog path, including validation
        // of corrupt timeout evidence, with no fallback or second request.
        if (run.failure) out.motion=std::move(run.failure);
        if (cycle.motion_port && out.motion && out.motion->result==PlanStatus::Timeout &&
            out.motion->reason=="lp_worker_timeout") return {true,{}};
        return out.composition->status;
    }
    const auto& t=*out.composition;
    if (t.trial || !t.status.ok || !t.active || t.context!=c || t.grant!=authority_.grant ||
        t.cycle!=w.ego.header.sequence || t.observation!=w.observations.header.sequence ||
        t.active->controller_instance!=cycle.controller_instance ||
        (cycle.motion_port && (!cycle.motion_port->available() ||
                              cycle.motion_port->generation()!=lp_generation_)))
        return no("solver_reply_not_current");
    if (out.handover) {
        const auto& change=*out.handover;
        const bool accepted=change.status.ok;
        const auto& expected=accepted ? change.candidate : change.previous;
        if (!expected || t.active->instance!=expected->instance ||
            t.active->actual.speed.id!=expected->actual.speed.id ||
            t.active->actual.speed.parameters_sha256!=expected->actual.speed.parameters_sha256 ||
            t.speed_used!=expected->actual.speed.id || t.path_used!=expected->actual.path.id ||
            t.state!=(accepted ? SwitchState::Activated : SwitchState::Continued))
            return no("speed_handover_result_mismatch");
        if (accepted) b.request_=expected->actual;
    }
    b.instance_=t.active->instance;
    out.motion=std::move(run.output);
    return {true,{}};
}

Check Execution::observe(Outcome& out,const Cycle& cycle,bool gate) {
    auto& report=out.feedback.emplace();
    auto& f=report.status;
    const auto now=cycle.input.now_ms*scene_ms;
    const auto& c=authority_.context;
    const auto& active=*nav_.active();
    const auto& map=store_.status();
    const auto& gp=route()->header;
    f.map=map; f.route=active;
    const auto fail=[&](Check why) {
        f.health=inbox_.ready(TrackType::Health,now);
        f.business=inbox_.ready(TrackType::Business,now);
        f.evidence=why;
        return why;
    };
    if (!feedback_scope_ || *feedback_scope_!=c) {
        if (auto ok=inbox_.bind(c,{c.task,c.task,c.task,c.task,c.task}); !ok.ok) return fail(ok);
        feedback_scope_=c;
        last_event_.clear();
    }
    const auto send=[&](Port p,Origin o,std::string code,std::string cause,
                        std::string reference,bool valid) -> Check {
        if (!authentic(o,c,now,port_name(p)).ok) return no(std::string(port_name(p))+"_expired");
        Message msg{p,TrackType::Business,o,std::move(code),{},std::move(cause),
                    std::move(reference),valid,now-o.source_ns};
        const auto* seen=inbox_.last(p,TrackType::Business);
        // The map notification and GP delivery remain immutable until a
        // new commit. Never re-stamp them to keep an expired record alive.
        if (p==Port::Map || p==Port::GP) {
            if (seen && (seen->origin.sequence!=o.sequence || seen->reference!=msg.reference ||
                         seen->origin.source_ns!=o.source_ns || seen->origin.deadline_ns!=o.deadline_ns ||
                         !valid)) return no("changed_static_feedback");
            if (seen) return {true,{}};
        }
        Message health=msg;
        health.track=TrackType::Health;
        health.code="response";
        health.usable=true;
        if (auto r=inbox_.receive(health,now); !r.status.ok) return r.status;
        if (auto r=inbox_.receive(msg,now); !r.status.ok) return r.status;
        const auto state=std::make_pair(msg.code,msg.cause);
        auto previous=last_event_.find(p);
        if (previous!=last_event_.end() && previous->second==state) return {true,{}};
        msg.track=TrackType::Event;
        msg.event=std::string(port_name(p))+"/"+std::to_string(c.route)+"/"+std::to_string(o.sequence);
        // This process-local inbox acknowledges receipt synchronously. Only
        // an observation is resolved here. Advancement remains NAV's job.
        Retry tx{msg,scene_ms,now,0,3};
        auto sent=tx.next(now);
        if (!sent.status.ok || sent.disposition!="send") return no("feedback_event_not_sent");
        auto received=inbox_.receive(msg,now);
        if (!received.status.ok) return received.status;
        if (!received.duplicate) {
            if (auto ok=inbox_.resolve(msg,"observed"); !ok.ok) return ok;
        }
        const Origin ack{c,"nav",c.task,cycle.input.ego.header.sequence,now,o.deadline_ns};
        if (auto ok=tx.acknowledge(ack,now,c.task,msg.event,o.instance); !ok.ok) return ok;
        report.events.push_back({msg,received.duplicate?received.disposition:"observed",
                                 tx.acknowledged,received.duplicate,tx.attempts});
        last_event_[p]=state;
        return {true,{}};
    };
    // Install happens at the original request. Re-authorizing a different
    // route cannot change that timestamp or extend the map validity window.
    const Origin map_origin{c,"map",c.task,map.notification,initial_.stamp_ns,initial_.expires_ns};
    if (auto ok=send(Port::Map,map_origin,"installed",map.reason,std::to_string(map.map)+"/"+
                     std::to_string(map.scene),store_.check_active(c.map,c.scene).ok); !ok.ok) return fail(ok);
    if (auto ok=send(Port::GP,from_header(gp),"committed",active.request_id,active.digest,
                     active.context==c && active.expires_ns>now); !ok.ok) return fail(ok);
    if (out.rules) {
        const auto& r=*out.rules;
        if (auto ok=send(Port::LD,from_header(r.header),std::to_string(int(r.state)),r.reason,
                std::to_string(r.observation_sequence),r.valid); !ok.ok) return fail(ok);
    }
    if (out.motion && out.motion->reason!="lp_worker_timeout") {
        const auto& m=*out.motion;
        if (auto ok=send(Port::LP,from_header(m.trajectory.header),std::to_string(int(m.result))+
                "/"+std::to_string(int(m.state)),m.reason,std::to_string(m.observation_sequence),
                m.accepted || (m.request_stop && m.trajectory.points.empty())); !ok.ok) return fail(ok);
    }
    if (cycle.input.receipt) {
        const auto& r=*cycle.input.receipt;
        f.grant=r.grant; f.stopped=r.stopped; f.at_goal=r.at_goal;
        if (auto ok=send(Port::Control,from_header(r.header),!r.accepted?"refused":r.at_goal?"at_goal":
                r.stopped?"stopped":"accepted",{},std::to_string(r.grant),r.accepted); !ok.ok) return fail(ok);
    }
    for (auto p:{Port::Map,Port::GP,Port::LD,Port::LP,Port::Control})
        for (auto track:{TrackType::Health,TrackType::Business})
            if (auto* m=inbox_.last(p,track)) report.tracks.push_back(*m);
    if (!gate) {
        f.health=inbox_.ready(TrackType::Health,now);
        f.business=inbox_.ready(TrackType::Business,now);
        // A hard deadline invalidates progress immediately, even if the
        // prior successful LP sample still has time left in scene time.
        // Preserve the old track unchanged so it cannot appear to be a
        // fresh LP response or a worker-generated timeout notification.
        if (lp_timeout_ || (out.motion && out.motion->reason=="lp_worker_timeout")) {
            f.progress=Progress::Recover;
            f.business=no("lp_worker_timeout");
            f.evidence=f.business;
        } else if (lp_lost_) {
            f.business=no("lp_process_exit");
            f.evidence=f.business;
        } else {
            f.evidence=no("no_publication");
        }
        return {true,{}};
    }
    if (!prior_ || !cycle.input.receipt || !out.rules || !out.motion)
        return fail(no("incomplete_publication_feedback"));
    report.evaluated=true;
    f=feedback(inbox_,store_,active,*delivery_,cycle.scene,*out.rules,*out.motion,
               *cycle.input.receipt,config_,&*prior_);
    if (!f.evidence.ok) return f.evidence;
    if (!f.health.ok || !f.business.ok || f.progress==Progress::Stop ||
        f.progress==Progress::Recover || !out.validation.ok)
        return fail(no("feedback_veto"));
    return {true,{}};
}
} // namespace p2::product
