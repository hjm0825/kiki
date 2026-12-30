#include <p2/pipeline.hpp>
#include <p2/map.hpp>
#include <p2/validator.hpp>
#include <cmath>
#include <utility>

namespace p2 {
namespace {
struct Span {
    Trace* observer;
    Stage stage;
    Span(Trace* trace, Stage s) : observer(trace), stage(s) { if(observer) observer->begin(s); }
    ~Span() { if(observer) observer->end(stage); }
};
}
Check Pipeline::prepare(const MapSnapshot& map, const RouteRequest& request,
                        const Vehicle& vehicle, Millis now) {
    if (attempted_) return {false, "instance_already_bound"};
    attempted_ = true;
    if (!valid(vehicle)) return {false, "invalid_vehicle"};
    {
        Span time(trace_, Stage::Map);
        auto checked = validate_map(map);
        if (!checked.ok) return checked;
    }
    auto accepted = mission_.enqueue(request, now);
    if (!accepted.ok) return accepted;
    auto stage = mission_.dispatch(now);
    if (!stage) return {false, mission_.reason()};
    vehicle_ = vehicle;
    context_ = stage->header.context;
    std::string reason;
    {
        Span time(trace_, Stage::GP);
        route_ = plan_route(map,*stage,vehicle,now,reason);
    }
    Span time(trace_, Stage::Navigation);
    if (!route_) {
        auto rejected = nav_.reject(*stage, reason, now);
        if (!rejected.ok) return rejected;
        settled_ = mission_.settle(nav_.permission()).ok;
        return {false,reason};
    }
    const auto ld = ld_.ready(*route_,context_,now);
    const auto lp = lp_.ready(*route_,context_,now);
    const auto state = nav_.start(*stage,route_->header,ld,lp,now);
    if (!state.ok) nav_.fault(state.reason);
    return state;
}

Decision Pipeline::step(const Snapshot& in) {
    Decision out;
    const auto now = in.now_ms;
    const auto& h = in.ego.header;
    auto finish = [&]() {
        out.permission = nav_.permission();
        out.pauses = nav_.pause_reasons();
        const auto phase = out.permission.phase;
        if (!settled_ && (phase==Phase::Cancelled || phase==Phase::Arrived || phase==Phase::Rejected || phase==Phase::Fault))
            settled_ = mission_.settle(out.permission).ok;
        out.settled = settled_;
        out.mission = {mission_.active().has_value(), mission_.pending().size(),
                       mission_.history().size(), mission_.reason()};
        return out;
    };
    auto fail = [&](std::string reason) {
        out.validation = {false, reason};
        out.trajectory.reset();
        nav_.fault(std::move(reason));
        return finish();
    };
    if (!route_ || settled_) return finish();
    if (!fresh(h,context_,now) || h.source!="vehicle" || h.instance!=context_.task ||
        !in.ego.measured || !valid(in.ego.pose) || !std::isfinite(in.ego.speed) ||
        in.ego.speed<0 || in.ego.speed>vehicle_.max_speed || h.sequence<=last_seq_ || h.stamp_ms<=last_ms_ || now<=last_ms_)
        return fail("invalid_ego_or_clock");
    // A prior control receipt cannot by itself convert an unrelated measurement
    // into arrival. Require a prior validated goal hold and this tick's pose.
    if (in.receipt && in.receipt->at_goal &&
        (!goal_hold_ || !in.receipt->stopped || in.ego.speed>.005 ||
         distance(in.ego.pose,route_->goal)>.12 ||
         std::abs(wrap(in.ego.pose.yaw-route_->goal.yaw))>8.*std::acos(-1.)/180.))
        return fail("contradictory_arrival_receipt");
    last_seq_=h.sequence;
    last_ms_=now;
    {
        Span time(trace_,Stage::Navigation);
        for (const auto& event : in.events)
            out.event_results.push_back(nav_.event(event,now));
        if (started_) {
            nav_.step(now,ld_.ready(*route_,context_,now),lp_.ready(*route_,context_,now),in.receipt);
        } else if (in.receipt || !in.events.empty()) {
            return fail("unexpected_initial_feedback_or_event");
        }
        started_=true;
    }
    auto phase = nav_.permission().phase;
    if (phase == Phase::Cancelled || phase == Phase::Arrived || phase == Phase::Fault ||
        phase == Phase::Rejected) return finish();
    const auto& observation = in.observations;
    if (!observation.complete || !fresh(observation.header,context_,now) ||
        observation.header.instance != context_.task || observation.header.source != "perception")
        return fail("perception_invalid_or_expired");
    {
        Span time(trace_,Stage::LD);
        out.constraints = ld_.evaluate(in.ego,observation,*route_,vehicle_,now);
    }
    if (!fresh(out.constraints->header,context_,now))
        return fail(out.constraints->reason.empty() ? "invalid_constraints" : out.constraints->reason);
    if (!nav_.permission().move) return finish();
    {
        Span time(trace_,Stage::LP);
        out.trajectory = lp_.plan(in.ego,vehicle_,*route_,*out.constraints,nav_.permission(),now);
    }
    const auto& t = *out.trajectory;
    if (t.behavior == Behavior::Invalid)
        return fail(t.reason.empty() ? "no_feasible_trajectory" : t.reason);
    {
        Span time(trace_,Stage::Validation);
        out.validation = validate(t,in.ego,vehicle_,*route_,*out.constraints,nav_.permission(),now);
    }
    if (!out.validation.ok) return fail(out.validation.reason);
    goal_hold_ = t.behavior==Behavior::Stop && t.reason=="goal_hold";
    return finish();
}
} // namespace p2
