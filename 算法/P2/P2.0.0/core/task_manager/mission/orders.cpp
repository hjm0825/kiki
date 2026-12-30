#include <p2/orders.hpp>
#include <algorithm>
#include <cmath>
#include <limits>

namespace p2::product {
namespace {
Check no(const char* reason) { return {false,reason}; }
Check valid_order(const Order& order) {
    if (order.id.empty() || order.steps.empty() || order.steps.size()>1024 || order.deadline_ns<=0)
        return no("invalid_order");
    std::set<std::string> names,actions;
    for (const auto& step:order.steps) {
        if (step.id.empty() || !names.insert(step.id).second || !valid(step.target) ||
            !std::isfinite(step.position_m) || !std::isfinite(step.yaw_rad) ||
            step.position_m<0 || step.yaw_rad<0 || step.yaw_rad>3.141592653589793 ||
            step.wait_ns<0 || step.kind<StepType::Navigate || step.kind>StepType::Rotate)
            return no("invalid_step");
        if (step.kind==StepType::Device &&
           (step.action_id.empty() || !actions.insert(step.action_id).second || !step.required))
            return no("device_action_id");
        if (step.kind==StepType::Wait && !step.permit && !step.wait_ns) return no("wait_condition_missing");
    }
    return {true,{}};
}
bool usable(const Gate& g) {
    return valid(g.context) && g.grant && g.localization && g.current_route && g.body &&
        g.control && g.safe && g.progress;
}
}
const WorkStep* Orders::step() const { return current_?&current_->steps.at(index_):nullptr; }
Check Orders::store(std::vector<Order> candidate) {
    if (candidate.size()>512 || replacement_) return no("capacity_or_replacement_pending");
    auto ids=accomplished_;
    if (current_) ids.insert(current_->id);
    for (const auto& q:candidate) {
        if (auto v=valid_order(q); !v.ok) return v;
        for (const auto& d:q.requires_orders) if (!ids.count(d)) return no("dependency_order");
        if (!ids.insert(q.id).second) return no("duplicate_task");
        for (auto& h:history_) if (h.id==q.id) return no("completed_id");
    }
    queue_.swap(candidate);
    audit_.push_back("queue_updated");
    return {true,{}};
}
Check Orders::insert(std::size_t at,Order o) {
    if (at>queue_.size()) return no("queue_index");
    auto q=queue_; q.insert(q.begin()+at,std::move(o)); return store(std::move(q));
}
Check Orders::edit(std::size_t at,Order o) {
    if (at>=queue_.size()) return no("queue_index");
    auto q=queue_; q[at]=std::move(o); return store(std::move(q));
}
Check Orders::erase(std::size_t at) {
    if (at>=queue_.size()) return no("queue_index");
    auto q=queue_; q.erase(q.begin()+at); return store(std::move(q));
}
Check Orders::move(std::size_t from,std::size_t to) {
    if (from>=queue_.size() || to>=queue_.size()) return no("queue_index");
    auto q=queue_;
    auto v=q[from]; q.erase(q.begin()+from); q.insert(q.begin()+to,std::move(v)); return store(std::move(q));
}
Check Orders::submit(Order o,Submit policy,TimeNs now,const std::optional<BreakRequest>& b,bool interruptible) {
    if (policy==Submit::Discard) return {true,"discarded"};
    if (now<0 || now<last_ns_ || now>=o.deadline_ns) return no("expired_order");
    if (policy==Submit::Queue) return insert(queue_.size(),std::move(o));
    if (policy!=Submit::Replace) return no("unsupported_submission");
    if (!current_) return insert(0,std::move(o));
    if (!b || b->start_ns!=now || replacement_ || queue_.size()>=512 || locks_.inhibited() || takeover_)
        return no("replacement_not_ready");
    if (auto v=valid_order(o); !v.ok) return v;
    for (auto& dep:o.requires_orders) if (!accomplished_.count(dep)) return no("dependency_incomplete");
    if (o.id==current_->id || std::any_of(queue_.begin(),queue_.end(),[&](auto& x){return x.id==o.id;}) ||
        std::any_of(history_.begin(),history_.end(),[&](auto& x){return x.id==o.id;})) return no("duplicate_task");
    auto v=interrupt(*b,false,"replace",interruptible);
    if (v.ok) replacement_=std::move(o);
    return v;
}
Check Orders::check_gate(const Gate& g,TimeNs now) const {
    const auto& c=g.context;
    if (now<0 || now<last_ns_ || !usable(g) || c.ego!=ego_ || g.grant<=grant_ ||
        (context_.epoch && c.epoch<context_.epoch) || c.stage!=expected_stage_ ||
        (expected_vehicle_ && c.vehicle!=expected_vehicle_)) return no("gate_or_generation");
    auto* item=current_?&*current_:(queue_.empty()?nullptr:&queue_.front());
    if (!item || item->id!=c.task || item->deadline_ns<=now) return no("order_or_deadline");
    for (const auto& d:item->requires_orders)
        if (!accomplished_.count(d)) return no("dependency_incomplete");
    return {true,{}};
}
Check Orders::dispatch(const Gate& gate,TimeNs now) {
    if (paused() || break_ || (state_!=OrderState::Idle && state_!=OrderState::Pending))
        return no("queue_not_ready");
    if (auto v=check_gate(gate,now); !v.ok) return v;
    if (!current_) {
        current_=std::move(queue_.front()); queue_.erase(queue_.begin()); index_=0;
    }
    last_ns_=start_ns_=now; context_=gate.context; grant_=gate.grant; expected_vehicle_=context_.vehicle;
    state_=OrderState::Executing;
    audit_.push_back("started/"+current_->id+"/"+step()->id);
    return {true,{}};
}
void Orders::end(bool ok,const std::string& why,TimeNs now) {
    history_.push_back({current_->id,why,ok,now});
    if (ok) accomplished_.insert(current_->id);
    current_.reset(); state_=OrderState::Idle; index_=0; expected_stage_=1; expected_vehicle_=0;
    last_ns_=now;
}
void Orders::next(TimeNs now) {
    audit_.push_back("completed/"+current_->id+"/"+step()->id);
    last_ns_=now;
    if (++index_==current_->steps.size()) end(true,"completed",now);
    else { ++expected_stage_; state_=OrderState::Pending; }
}
Check Orders::finish(const StageEvidence& e,TimeNs now) {
    if (state_!=OrderState::Executing || paused() || now<last_ns_ || now>=current_->deadline_ns ||
        !authentic(e.origin,context_,now,"nav").ok || e.origin.source_ns<start_ns_ ||
        e.step_id!=step()->id || e.target_id!=step()->id || e.grant!=grant_ || !e.satisfied)
        return no("stale_or_incomplete_result");
    auto& s=*step();
    if (s.kind==StepType::Device) return no("device_proof_required");
    if (s.kind!=StepType::PlanOnly) {
        if (!e.measured || !e.stopped || !valid(e.pose) || e.stopped_at_ns<start_ns_ ||
            e.stopped_at_ns>e.origin.source_ns || distance(s.target,e.pose)>s.position_m ||
            (s.heading && std::abs(wrap(e.pose.yaw-s.target.yaw))>s.yaw_rad)) return no("pose_or_stop");
        if (s.kind==StepType::Manual && !e.manual) return no("manual_confirmation_required");
        if ((s.permit && !e.permit) || e.origin.source_ns-e.stopped_at_ns<s.wait_ns)
            return no("awaiting_release");
    }
    next(now); return {true,{}};
}
Check Orders::device_done(const Actions& a,const VehicleProfile& p,const BodyState& state,bool route,
                          bool capability,TimeNs now) {
    if (state_!=OrderState::Executing || paused() || now<last_ns_ || now>=current_->deadline_ns ||
        step()->kind!=StepType::Device) return no("device_stage_required");
    auto item=a.get(step()->action_id);
    if (!item || item->request.context!=context_ || item->request.operation!=step()->operation ||
        item->request.start_ns<start_ns_) return no("wrong_action");
    if (auto v=a.handoff(state.context,step()->action_id,p,state,route,capability,now); !v.ok) return v;
    expected_vehicle_=p.revision; next(now); return {true,{}};
}
Check Orders::interrupt(const BreakRequest& b,bool pause,const std::string& reason,bool interruptible) {
    if (!current_ || reason.empty() || b.context!=context_ || b.id.empty() || b.grant<=grant_ ||
        b.start_ns<last_ns_ || b.start_ns<0 || b.deadline_ns<=b.start_ns || b.stable_ns<=0 ||
        !std::isfinite(b.speed_limit) || b.speed_limit<0 || !interruptible ||
        (step()->kind==StepType::Device && !b.mechanism)) return no("unsafe_interruption");
    if (cancelling_ || state_==OrderState::Unconfirmed || state_==OrderState::Failed)
        return no("interruption_pending_or_locked");
    if (pause) {
        pauses_.insert(reason);
        if (break_ || state_==OrderState::Held) return {true,"additional_cause"};
    }
    break_=b; grant_=b.grant; last_ns_=b.start_ns; cancelling_=!pause;
    state_=pause?OrderState::Pausing:OrderState::Cancelling;
    audit_.push_back((pause?"pause/":"cancel/")+reason);
    return {true,"motion_revoked"};
}
Check Orders::stopped(const StopProof& p,TimeNs now,const Actions* actions) {
    if ((state_!=OrderState::Pausing && state_!=OrderState::Cancelling) ||
        !break_ || now<last_ns_ || now>=break_->deadline_ns || p.origin.source_ns<break_->start_ns)
        return no("stop_not_expected_or_late");
    const auto& b=*break_;
    if (auto v=stop_verified(p,b.context,now,b.grant,b.id,b.stable_ns,b.speed_limit); !v.ok) return v;
    if (b.mechanism) {
        const auto* rec=actions?actions->get(step()->action_id):nullptr;
        if (!rec || rec->request.context!=b.context || !rec->evidence || !rec->evidence->controlled ||
            rec->evidence->origin.source_ns<b.start_ns ||
            (rec->state!=ActionState::Applied && rec->state!=ActionState::Interrupted &&
             rec->state!=ActionState::Rejected)) return no("device_control_unknown");
    }
    last_ns_=now; break_.reset();
    if (!cancelling_) {state_=OrderState::Held; return {true,"paused"};}
    end(false,replacement_?"replaced":"cancelled",now); cancelling_=false;
    if (replacement_) {queue_.insert(queue_.begin(),std::move(*replacement_)); replacement_.reset();}
    else queue_paused_=true;
    return {true,"cancelled"};
}
Check Orders::resume_queue(bool allow) {
    if (locks_.inhibited() || takeover_ || state_==OrderState::Unconfirmed || state_==OrderState::Failed)
        return no("queue_locked");
    queue_paused_=!allow; return {true,{}};
}
Check Orders::clear_pause(const std::string& reason) {
    if ((state_!=OrderState::Held && state_!=OrderState::Idle) || !pauses_.erase(reason)) return no("not_paused_by_source");
    return {true,{}};
}
Check Orders::change_route(const Gate& g,const Origin& receipt,TimeNs now) {
    auto next=context_; ++next.route; next.segment=1;
    if (!ready_for_motion() || g.context!=next || g.grant!=grant_+2 ||
        !authentic(receipt,next,now,"c1").ok || receipt.source_ns<start_ns_)
        return no("route_gate_or_identity");
    if (auto v=check_gate(g,now); !v.ok) return v;
    context_=g.context; grant_=g.grant; last_ns_=start_ns_=now;
    audit_.push_back("rebound/"+current_->id+"/"+std::to_string(context_.route));
    return {true,{}};
}
Check Orders::recover(const Gate& g,TimeNs now) {
    if (paused() || state_!=OrderState::Held || break_) return no("still_held");
    if (auto v=check_gate(g,now); !v.ok) return v;
    context_=g.context; grant_=g.grant; last_ns_=start_ns_=now; state_=OrderState::Executing;
    return {true,{}};
}
Check Orders::takeover(const std::string& id,const Pose& p) {
    if (id.empty() || takeover_ || !valid(p) || !current_ || break_ || state_!=OrderState::Executing ||
        !takeover_ids_.insert(id).second) return no("invalid_takeover");
    takeover_=Takeover{id,p,p,false,false,0,0}; state_=OrderState::Held;
    return {true,"automatic_authority_revoked"};
}
Check Orders::takeover(const std::string& id,const Pose& p,const BreakRequest& b) {
    if (id.empty() || takeover_ || !valid(p) || !current_ || break_ ||
        state_!=OrderState::Executing || takeover_ids_.count(id))
        return no("invalid_takeover");
    if (auto ok=interrupt(b,true,"control:manual",true); !ok.ok) return ok;
    takeover_ids_.insert(id);
    takeover_=Takeover{id,p,p,false,false,0,0};
    return {true,"automatic_authority_revoked"};
}
Check Orders::automatic(const std::string& id,const Pose& p) {
    if (!takeover_ || takeover_->returned || takeover_->id!=id || !valid(p)) return no("takeover_mismatch");
    auto& t=*takeover_; t.after=p; t.returned=true;
    t.offset_m=distance(t.before,p); t.turn_rad=wrap(p.yaw-t.before.yaw);
    t.moved=t.offset_m>0 || t.turn_rad!=0;
    return {true,"customer_decision_required"};
}
Check Orders::decide(const std::string& id,ReturnDecision choice,const Gate& g,TimeNs now,
                     const std::optional<BreakRequest>& b) {
    if (!takeover_ || takeover_->id!=id || !takeover_->returned || now<last_ns_) return no("old_takeover");
    if (choice==ReturnDecision::Cancel) {
        if (!b || b->start_ns!=now) return no("stop_request_required");
        auto v=interrupt(*b,false,"customer_cancel",true); if (!v.ok) return v;
    } else if (choice==ReturnDecision::Hold) {
        // Keep the returned takeover ticket. A fresh, session-bound customer
        // decision is required even after an explicit request to stay paused.
        pauses_.insert("customer");
        last_ns_=now;
        return {true,"customer_held"};
    } else if (choice==ReturnDecision::Continue) {
        if (auto v=check_gate(g,now); !v.ok) return v;
        if (g.context.route!=context_.route) return no("reroute_approval_required");
        if (g.context!=context_ || locks_.inhibited() ||
                pauses_.size()!=pauses_.count("customer")) return no("other_causes_pending");
    } else return no("decision_invalid");
    pauses_.erase("customer");
    takeover_.reset();
    if (choice==ReturnDecision::Continue && !paused()) return recover(g,now);
    return {true,"held_or_cancelling"};
}
void Orders::advance(TimeNs now) {
    if (!current_) return;
    if (now<last_ns_ || (break_ && now>=break_->deadline_ns) || now>=current_->deadline_ns) {
        state_=OrderState::Unconfirmed;
        queue_paused_=true;
    }
    last_ns_=std::max(last_ns_,now);
}
Check Orders::failed(const Origin& o,TimeNs now,const std::string& reason,bool safe_exit) {
    if (state_!=OrderState::Executing || reason.empty() || now<last_ns_ || o.source_ns<start_ns_ ||
        !authentic(o,context_,now,step()->kind==StepType::Device?"device":"nav").ok)
        return no("unbound_failure");
    state_=safe_exit?OrderState::Failed:OrderState::Unconfirmed;
    queue_paused_=true; last_ns_=now; audit_.push_back("failure/"+reason);
    return {true,{}};
}
Check Orders::revise_failed(Order replacement) {
    if (locks_.inhibited() || takeover_ || state_!=OrderState::Failed ||
        !current_ || replacement.id!=current_->id || replacement.deadline_ns<=last_ns_ ||
        replacement.steps.size()<=index_ || !valid_order(replacement).ok) return no("revision_locked");
    for (const auto& d:replacement.requires_orders) if (!accomplished_.count(d)) return no("dependency_incomplete");
    for (std::size_t i=0;i<index_;++i) replacement.steps[i]=current_->steps[i];
    if (!valid_order(replacement).ok) return no("revision_conflict");
    current_=std::move(replacement);
    audit_.push_back("edited_failed/"+current_->id);
    return failure_decision(AfterFailure::Retry);
}
Check Orders::failure_decision(AfterFailure choice) {
    if (locks_.inhibited() || takeover_ || state_!=OrderState::Failed) return no("failure_disposition_locked");
    if (choice==AfterFailure::Retry) {state_=OrderState::Pending; ++expected_stage_;}
    else if (choice==AfterFailure::Skip || choice==AfterFailure::AbortAll) {
        end(false,"skipped_after_failure",last_ns_);
        if (choice==AfterFailure::AbortAll) {
            for (auto& q:queue_) history_.push_back({q.id,"aborted",false,last_ns_});
            queue_.clear();
        }
    } else return no("unknown_decision");
    queue_paused_=false; return {true,{}};
}
bool Orders::ready_for_motion() const {
    if (state_!=OrderState::Executing || paused() || !current_) return false;
    return step()->kind==StepType::Navigate || step()->kind==StepType::Rotate;
}
Check Fleet::enroll(const std::string& ego,Revision epoch) {
    if (started_ || ego.empty() || !epoch || (epoch_ && epoch!=epoch_) ||
        !results_.emplace(ego,Result{}).second) return no("fleet_identity");
    epoch_=epoch; return {true,{}};
}
Check Fleet::update(const std::string& ego,Revision epoch,double progress,bool terminal,bool success) {
    auto it=results_.find(ego);
    if (it==results_.end() || epoch!=epoch_ || it->second.terminal || !std::isfinite(progress) ||
        progress<it->second.progress || progress>1 || (success && (!terminal || progress!=1)))
        return no("fleet_result_invalid");
    started_=true; it->second={progress,terminal,success,terminal?(success?"completed":"failed"):"running"};
    return {true,{}};
}
Check Fleet::stop_all(std::string why) {
    if (why.empty() || results_.empty()) return no("scene_reason");
    started_=true;
    for (auto& item:results_) if (!item.second.terminal) {
        item.second.terminal=true; item.second.reason=why;
    }
    return {true,{}};
}
bool Fleet::ended() const {
    return !results_.empty() && std::all_of(results_.begin(),results_.end(),[](auto& x){return x.second.terminal;});
}
} // namespace p2::product
