#include <p2/actions.hpp>
#include <tuple>

namespace p2::product {
namespace {
auto key(const ActionRequest& a) {
    return std::tie(a.context,a.action_id,a.device_instance,a.operation,a.start_ns,a.expires_ns,
                    a.interruptible,a.stop_grant,a.stop_id,a.stable_ns,a.speed_threshold);
}
bool closed(ActionState state) {
    return state==ActionState::Applied || state==ActionState::Rejected || state==ActionState::Interrupted;
}
bool physical(Mechanism op,const Equipment& e) {
    if (!e.controlled || !e.interlock || !e.complete) return false;
    switch(op) {
    case Mechanism::ParkBrake: return e.brake==true;
    case Mechanism::Fork: return e.fork_position==true && e.lifted==true && e.load==true;
    case Mechanism::Couple: return e.connected==true && e.latch==true;
    case Mechanism::Uncouple: return e.connected==false && e.latch==false;
    }
    return false;
}
}
const ActionRecord* Actions::get(const std::string& id) const {
    auto i=records_.find(id);
    return i==records_.end()?nullptr:&i->second;
}
Instruction Actions::start(const ActionRequest& r,const StopProof& stop,const VehicleProfile& profile,
                           bool ready,bool interlock,TimeNs now) {
    if (auto prior=get(r.action_id)) {
        if (key(r)!=key(prior->request)) return {{false,"id_collision"},false,false};
        return {{true,"query_prior_action"},false,true};
    }
    if (!active_.empty() || records_.size()>=4096 || (!ego_.empty() && r.context.ego!=ego_))
        return {{false,"busy_or_wrong_ego"},false,false};
    if (r.start_ns<0 || now<last_ns_ || now<r.start_ns || now>=r.expires_ns ||
        r.action_id.empty() || r.device_instance.empty() || !ready || !interlock ||
        r.context.vehicle!=profile.revision || !profile_check(profile).ok)
        return {{false,"request_or_device_invalid"},false,false};
    const auto hold=stop_verified(stop,r.context,now,r.stop_grant,r.stop_id,r.stable_ns,r.speed_threshold);
    if (!hold.ok) return {hold,false,false};
    const bool capable=r.operation==Mechanism::ParkBrake ||
        (r.operation==Mechanism::Fork && profile.lift && profile.chassis==Chassis::Forklift) ||
        (r.operation==Mechanism::Couple && profile.coupling &&
          (profile.chassis==Chassis::Tractor || profile.chassis==Chassis::Train)) ||
        (r.operation==Mechanism::Uncouple && profile.coupling && profile.chassis==Chassis::Train);
    if (!capable) return {{false,"mechanism_not_supported"},false,false};
    active_=r.action_id; ego_=r.context.ego; last_ns_=now;
    ActionRecord item{r,ActionState::Issued,{},"waiting_for_measurement",false,{}};
    for (auto& part:profile.parts) item.prior_parts.push_back(part.id);
    records_.emplace(active_,std::move(item));
    return {{true,{}},true,false};
}
void Actions::advance(TimeNs now) {
    if (active_.empty()) return;
    auto& a=records_.at(active_);
    if (now<last_ns_ || now>=a.request.expires_ns) {
        a.state=ActionState::Unknown;
        a.reason=now<last_ns_?"clock_reset":"physical_result_unknown";
    }
    if (now>last_ns_) last_ns_=now;
}
Check Actions::receive(const Equipment& e,TimeNs now) {
    auto it=records_.find(e.action_id);
    if (it==records_.end()) return {false,"unexpected_action"};
    auto& a=it->second;
    const auto& r=a.request;
    if (!authentic(e.origin,r.context,now,"device").ok || e.origin.instance!=r.device_instance ||
        now<last_ns_ || e.origin.source_ns<r.start_ns) return {false,"device_identity_or_time"};
    if (closed(a.state)) return {false,"action_terminal"};
    if (a.evidence && (e.origin.sequence<=a.evidence->origin.sequence ||
        e.origin.source_ns<a.evidence->origin.source_ns)) return {false,"old_measurement"};
    advance(now);
    if (a.state==ActionState::Unknown) return {false,"manual_reconciliation_required"};
    a.evidence=e;
    if (int(e.rejected)+int(e.interrupted)+int(e.complete)>1 ||
        ((e.rejected || e.interrupted) && !e.controlled)) {
        a.state=ActionState::Unknown; a.reason="contradictory_device_evidence";
        return {false,a.reason};
    }
    if (e.rejected || e.interrupted) {
        a.state=e.rejected?ActionState::Rejected:ActionState::Interrupted;
        a.reason=e.rejected?"device_rejected":"interruption_observed";
        active_.clear();
        return {true,a.reason};
    }
    if (!e.complete) {
        a.state=a.cancel_requested?ActionState::Stopping:ActionState::InProgress;
        a.reason="waiting_for_measurement";
        return {true,a.reason};
    }
    const bool change=r.operation!=Mechanism::ParkBrake;
    if (!physical(r.operation,e) || !e.resulting_profile ||
        (change ? e.resulting_profile<=r.context.vehicle : e.resulting_profile!=r.context.vehicle)) {
        a.state=ActionState::Unknown; a.reason="effect_not_verified";
        return {false,a.reason};
    }
    a.state=ActionState::Applied;
    a.reason=a.cancel_requested?"effect_during_stop":"device_effect_observed";
    active_.clear();
    return {true,a.reason};
}
Check Actions::reconcile(const Equipment& e,TimeNs now,bool manual_confirmation) {
    if (active_.empty() || active_!=e.action_id || !manual_confirmation || now<last_ns_)
        return {false,"reconciliation_forbidden"};
    auto& a=records_.at(active_);
    const auto& r=a.request;
    if (a.state!=ActionState::Unknown || !authentic(e.origin,r.context,now,"device").ok ||
        e.origin.instance!=r.device_instance || e.origin.source_ns<last_ns_ || !e.controlled ||
        (a.evidence && e.origin.sequence<=a.evidence->origin.sequence) ||
        int(e.complete)+int(e.interrupted)+int(e.rejected)!=1) return {false,"query_new_physical_state"};
    if (e.complete && (!physical(r.operation,e) ||
        (r.operation==Mechanism::ParkBrake?e.resulting_profile!=r.context.vehicle:
                                           e.resulting_profile<=r.context.vehicle)))
        return {false,"contradictory_reconciliation"};
    a.evidence=e;
    a.state=e.complete?ActionState::Applied:(e.interrupted?ActionState::Interrupted:ActionState::Rejected);
    a.reason="manual_reconciliation"; last_ns_=now; active_.clear();
    return {true,a.reason};
}
Check Actions::interrupt(const Context& ctx,const std::string& id,bool emergency) {
    if (id.empty() || active_!=id || records_.at(id).request.context!=ctx)
        return {false,"not_active"};
    auto& a=records_.at(id);
    if (a.state==ActionState::Unknown) return {false,"query_device"};
    if (!a.request.interruptible && !emergency) return {false,"wait_for_interruptible_state"};
    a.cancel_requested=true;
    a.state=ActionState::Stopping;
    a.reason="waiting_for_controlled";
    return {true,a.reason};
}
Check Actions::handoff(const Context& c,const std::string& id,const VehicleProfile& v,
                       const BodyState& state,bool route,bool capability,TimeNs now) const {
    const auto* action=get(id);
    if (!action || action->state!=ActionState::Applied || action->cancel_requested ||
        !action->evidence || !route || !capability) return {false,"stage_blocked"};
    const auto& e=*action->evidence;
    Context expected=action->request.context;
    expected.vehicle=e.resulting_profile;
    if (expected!=c || state.source_ns<e.origin.source_ns) return {false,"handoff_context"};
    if ((action->request.operation==Mechanism::Couple && v.chassis!=Chassis::Train) ||
        (action->request.operation==Mechanism::Uncouple && v.chassis!=Chassis::Train &&
         v.chassis!=Chassis::Tractor) ||
        (action->request.operation==Mechanism::Fork && (v.chassis!=Chassis::Forklift ||
         v.parts.empty() || !(v.parts[0].payload_kg>0)))) return {false,"effect_profile_mismatch"};
    auto n=action->prior_parts.size();
    if (action->request.operation==Mechanism::Couple) ++n;
    if (action->request.operation==Mechanism::Uncouple) --n;
    if (v.parts.size()!=n) return {false,"unexpected_train_length"};
    for (std::size_t i=0;i<n && i<action->prior_parts.size();++i)
        if (action->prior_parts[i]!=v.parts[i].id) return {false,"section_reordered"};
    return body_check(v,state,c,now);
}
} // namespace p2::product
