#include <p2/execution.hpp>
#include <cmath>

namespace p2::product {
// This state belongs to the continuous occlusion, never the visible actor ID.
// Use the inspected LP odometer and independent C1 standstill observation.
Check Execution::visibility_update(Cycle& cycle,const MotionResult& plan,TimeNs now) {
    const auto& input=*cycle.probe;
    const auto& in=cycle.input;
    const auto& c=authority_.context;
    const bool still=in.receipt && in.receipt->accepted && in.receipt->stopped &&
        in.ego.speed<=.005 && cycle.measured_stationary_ns && *cycle.measured_stationary_ns>=1000000000;
    if (input.cleared) {
        if (!probe_) return {true,{}};
        if (visibility_.waiting()) {
            Recovery proof{still,in.observations.complete,plan.accepted,
                           in.receipt->accepted && in.receipt->grant==authority_.grant};
            if (auto ok=visibility_.recover(proof,true); !ok.ok) return ok;
        } else visibility_=VisibilityWait{};
        probe_.reset();
        return {true,"clear_and_revalidated"};
    }
    const auto& sight=*cycle.scene.occlusion;
    if (!sight.odometry_valid || !std::isfinite(plan.travel_remaining) ||
            std::abs(plan.travel_remaining+plan.travel_used-sight.max_travel_m)>1e-7 ||
            std::abs(plan.travel_used-sight.travelled_m)>1e-7)
        return {false,"unverified_probe_odometry"};
    if (!probe_ && !input.action.empty()) return {false,"probe_event_not_active"};
    if (!probe_) {
        probe_.emplace();
        probe_->event=input.event;
    }
    auto& proof=*probe_;
    const bool limit=plan.at_travel_limit && plan.reason=="creep_limit";
    const bool measured=still && in.receipt->grant==authority_.grant;
    const auto update=visibility_.observe(c,input.event,plan.travel_remaining,
                                         limit,measured,now,input.wait_ns);
    if (!update.ok) return update;
    proof.reason=update.reason;
    proof.remaining_m=visibility_.unused_path_m();
    proof.remaining_ns=visibility_.remaining_ns();
    proof.waiting=visibility_.waiting();
    if (proof.waiting && !proof.since) proof.since=now;
    if (!input.action.empty()) {
        proof.action_id=input.id;
        if (input.action=="reenter" || input.action=="replan") {
            // Re-enter the existing event. The current inspected trajectory
            // and NAV record must agree on its original monotone budget.
            proof.accepted=plan.source_ns==now && plan.accepted &&
                plan.observation_sequence==in.observations.header.sequence;
            proof.reason=proof.accepted?(input.action=="reenter"?"existing_event_reentered":
                         "fresh_solution_same_budget"):"missing_current_plan";
        } else proof.reason="not_waiting_for_manual_recovery";
    }
    if (!proof.waiting) return {true,{}};
    if (!measured || !limit || plan.trajectory.behavior!=Behavior::Stop)
        return {false,"creep_after_limit"};
    if (!visibility_.manual()) return {true,"visibility_wait"};
    Incident timeout{{"navigation",c.ego,input.event},Risk::Serious,"visibility_timeout",
                     "motion_inhibited","manual_assistance","clear_and_confirm",now,false};
    if (auto ok=orders_->locks().raise(timeout); !ok.ok) return ok;
    Event revoke{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                 Command::Pause,"visibility_timeout"};
    if (auto ok=apply(revoke,now,cycle); !ok.ok) return ok;
    proof.manual=true;
    proof.reason="manual_required";
    return {true,proof.reason};
}

Check Execution::visibility_resume(Cycle& cycle,Outcome& out,TimeNs now) {
    const auto& in=cycle.input;
    const auto& c=authority_.context;
    if (!cycle.probe->cleared || cycle.scene.occlusion || in.ego.speed!=0. ||
        !in.receipt || !in.receipt->accepted || !in.receipt->stopped ||
        authority_.phase!=Phase::Held || !in.observations.complete ||
        in.receipt->grant!=authority_.grant || !cycle.measured_stationary_ns ||
        *cycle.measured_stationary_ns<1000000000 || !out.rules || !out.rules->valid ||
        out.rules->stop || !out.guard || !out.guard->valid || out.guard->stop ||
        !cycle.scene.active_route_index || orders_->manual() || orders_->locks().open().size()!=1 ||
        paused_!=std::set<std::string>{"supervisor:visibility_timeout"} ||
        !store_.check_active(c.map,c.scene).ok || !profile_check(vehicle_).ok)
        return {false,"visibility_not_revalidated"};
    // Stage one new plan, without publishing a permission or touching the
    // running solver. Commit only after the independent validator accepts.
    auto problem=cycle.scene;
    problem.permission={c,authority_.grant+1,Phase::Running,true,"revalidation_only"};
    problem.control.reset();
    MotionResult plan;
    if (binding_) {
        if (auto ok=preview(cycle,out,problem,plan); !ok.ok) return ok;
    } else {
        auto trial=lp_;
        plan=trial.plan(problem,*out.rules,cycle.selection);
    }
    if (!plan.accepted || plan.source_ns!=now ||
        !inspect(problem,*out.rules,plan,config_).ok || plan.trajectory.behavior==Behavior::Stop)
        return {false,"no_verified_visibility_plan"};
    const StopKey key{"navigation",c.ego,probe_->event};
    Recovery evidence{true,true,true,true,true,true,false,true};
    auto proposed=*orders_;
    auto cleared=visibility_;
    if (auto ok=cleared.recover(evidence,true); !ok.ok) return ok;
    if (auto ok=proposed.locks().clear_cause(key,now); !ok.ok) return ok;
    if (auto ok=proposed.locks().release(key,evidence); !ok.ok) return ok;
    // The next ordinary LP transaction is still required to produce and
    // validate the actual fresh trajectory under the new grant.
    Event resume{Header{c,"supervisor",c.task,in.ego.header.sequence,in.now_ms,in.now_ms+100},
                 Command::Resume,"visibility_timeout"};
    auto old=*orders_;
    *orders_=std::move(proposed);
    if (auto ok=apply(resume,now,cycle); !ok.ok) {
        *orders_=std::move(old);
        paused_.insert("supervisor:visibility_timeout");
        return ok;
    }
    visibility_=cleared;
    probe_.reset();
    return {true,"visibility_revalidated"};
}
} // namespace p2::product
