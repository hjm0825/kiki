#include <p2/feedback.hpp>
#include <p2/inspector.hpp>
#include <algorithm>
#include <cmath>
#include <limits>

namespace p2::product {
namespace {
bool equal_pose(Pose a,Pose b) {
    return a.x==b.x && a.y==b.y && a.yaw==b.yaw;
}
bool equal_route(const RoutePlan& a,const RoutePlan& b) {
    const auto& h=a.header;
    const auto& k=b.header;
    return h.context==k.context && h.source==k.source && h.instance==k.instance &&
        h.sequence==k.sequence && h.stamp_ms==k.stamp_ms && h.expires_ms==k.expires_ms &&
        h.version==k.version && a.edges==b.edges && equal_pose(a.goal,b.goal) &&
        std::equal(a.samples.begin(),a.samples.end(),b.samples.begin(),b.samples.end(),
            [](const Sample& x,const Sample& y) {
                return equal_pose(x.pose,y.pose) && x.s==y.s && x.left==y.left &&
                    x.right==y.right && x.speed_limit==y.speed_limit &&
                    x.borrow_left==y.borrow_left && x.borrow_right==y.borrow_right && x.edge==y.edge;
            });
}
bool bound(const Inbox& bus,Port port,const World& w,const Header& h) {
    const auto& o=bus.last(port,TrackType::Business)->origin;
    return fresh(h,w.permission.context,w.now_ns/scene_ms) &&
        h.expires_ms<=std::numeric_limits<SceneTime>::max()/scene_ms &&
        h.context==o.context && h.source==o.source && h.instance==o.instance &&
        h.sequence==o.sequence && h.stamp_ms*scene_ms==o.source_ns &&
        o.deadline_ns<=h.expires_ms*scene_ms;
}
}

bool initial_dispatch(const World& w,const PriorExecution& p) {
    const auto& old=p.permission;
    return p.commit==1 && old.phase==Phase::Preparing && !old.move && old.grant==1 &&
        old.reason=="waiting_for_control" && w.permission.grant==2 &&
        w.permission.reason=="route_activated" && p.measured.speed==0. && w.ego.speed==0.;
}

Check control_link(const World& w,const Receipt& r,const PriorExecution& p) {
    const auto& old=p.permission;
    const auto& live=w.permission;
    const auto& c=live.context;
    const auto& h=r.header;
    const auto& a=p.measured.header;
    const auto& b=w.ego.header;
    const auto now=w.now_ns/scene_ms;
    // A route rebind switches only the control envelope. The physical
    // measurement is still from the tick at which NAV changed routes.
    auto rebound=a.context;
    ++rebound.route;
    rebound.segment=1;
    const bool changing=old.phase==Phase::Preparing && old.reason=="route_rebind" &&
        p.commit>1 && rebound==c && a.context.route<c.route;
    if (old.context!=c || (!changing && a.context!=c) || !p.commit ||
        !fresh(a,a.context,a.stamp_ms) || !fresh(h,c,now) || !fresh(b,c,now) ||
        a.source!="vehicle" || b.source!="vehicle" || a.instance!=c.task || b.instance!=c.task ||
        h.source!="c1" || h.instance!=c.task || h.stamp_ms!=a.stamp_ms ||
        h.stamp_ms<0 || h.stamp_ms>=now || b.stamp_ms!=now || b.sequence<=a.sequence ||
        h.sequence!=a.sequence || b.sequence!=a.sequence+1 ||
        !p.measured.measured || !w.ego.measured || !std::isfinite(p.measured.speed) ||
        p.measured.speed<0. || !std::isfinite(w.ego.speed) || w.ego.speed<0. ||
        !old.grant || !r.accepted || r.grant!=old.grant ||
        (r.stopped && (p.measured.speed>.005 || p.stationary_ns<scene_second ||
            p.stationary_ns>h.stamp_ms*scene_ms)) || (r.at_goal && !r.stopped))
        return {false,"unpaired_control_receipt"};
    if (live.grant!=old.grant) {
        // The only permitted change at the publication gate is an already
        // committed transition out of a verified nonmoving state.
        const bool resume=(old.phase==Phase::Held || changing) && r.stopped &&
            p.measured.speed<=.005 && w.ego.speed<=.005;
        if (old.move || p.sent_motion || r.at_goal || live.phase!=Phase::Running ||
            !live.move || live.grant!=old.grant+1 || w.control ||
            !(initial_dispatch(w,p) || resume))
            return {false,"unconfirmed_control_handover"};
    } else {
        const bool departing=r.stopped && !r.at_goal && p.sent_motion && live.move &&
            live.phase==Phase::Running && w.ego.speed>.005;
        if (live.move!=old.move || (r.stopped && w.ego.speed>.005 && !departing) ||
            !w.control || !w.control->measured || w.control->grant!=r.grant ||
            w.control->stopped!=(r.stopped && !departing))
            return {false,"contradictory_control"};
        const auto& seen=w.control->header;
        if (seen.context!=h.context || seen.instance!=h.instance || seen.source!=h.source ||
            seen.sequence!=h.sequence || seen.version!=h.version ||
            seen.stamp_ms!=h.stamp_ms || seen.expires_ms!=h.expires_ms)
            return {false,"contradictory_control"};
    }
    return {true,{}};
}

Feedback feedback(const Inbox& bus,const MapStore& maps,const RouteSummary& committed,
                  const RouteDelivery& delivery,const World& w,const Constraints& ld,
                  const MotionResult& lp,const Receipt& control,const MotionConfig& config,
                  const PriorExecution* prior) {
    Feedback f;
    f.map=maps.status();
    f.route=committed;
    f.scene=ld.state;
    f.result=lp.result;
    f.intent=lp.intent;
    f.motion=lp.state;
    f.safety=lp.safety;
    f.cause=lp.block.empty() ? lp.reason : lp.block;
    f.blocked_since_ns=lp.blocked_since_ns;
    f.replan=lp.replan;
    f.failures=lp.failures;
    f.station=lp.station;
    f.remaining=lp.remaining;
    f.grant=control.grant;
    f.stopped=control.stopped;
    f.at_goal=control.at_goal;
    f.speed=w.ego.speed;
    f.health=bus.ready(TrackType::Health,w.now_ns);
    f.business=bus.ready(TrackType::Business,w.now_ns);
    const auto reject=[&](std::string why) {
        f.evidence={false,std::move(why)};
        return f;
    };
    if (!f.health.ok) return reject(f.health.reason);
    if (!f.business.ok) return reject(f.business.reason);
    const auto& c=w.permission.context;
    const auto& map=bus.last(Port::Map,TrackType::Business)->origin;
    if (map.context!=c || map.sequence!=f.map.notification ||
        !maps.check_active(c.map,c.scene).ok) return reject("map_notification_mismatch");
    if (committed.context!=c || committed.stamp_ns>w.now_ns || committed.expires_ns<=w.now_ns ||
        !bound(bus,Port::GP,w,w.route.header) ||
        bus.last(Port::GP,TrackType::Business)->reference!=committed.digest ||
        !verify_delivery(delivery,committed).ok ||
        std::none_of(delivery.segments.begin(),delivery.segments.end(),
                     [&](const auto& s){return equal_route(w.route,s);}))
        return reject("wrong_committed_route");
    if (!bound(bus,Port::LD,w,ld.header) || !ld.valid || ld.stamp_ns!=w.now_ns ||
        ld.expires_ns<=w.now_ns || ld.state==SceneState::Invalid ||
        ld.header.sequence!=w.ego.header.sequence ||
        ld.observation_sequence!=w.observations.header.sequence)
        return reject("wrong_decision");
    if (!bound(bus,Port::LP,w,lp.trajectory.header) || lp.source_ns!=w.now_ns ||
        lp.trajectory.grant!=w.permission.grant || lp.trajectory.header.sequence!=w.ego.header.sequence ||
        lp.expires_ns<=w.now_ns || lp.expires_ns>ld.expires_ns ||
        lp.observation_sequence!=w.observations.header.sequence)
        return reject("wrong_plan");
    if (!bound(bus,Port::Control,w,control.header) || !control.accepted ||
        !control.grant || (!prior && control.grant!=w.permission.grant) || !w.ego.measured ||
        !fresh(w.ego.header,c,w.now_ns/scene_ms) || !std::isfinite(f.speed) || f.speed<0. ||
        (!prior && control.stopped && f.speed>.005)) return reject("wrong_execution_receipt");

    if (prior) {
        if (auto ok=control_link(w,control,*prior); !ok.ok) return reject(ok.reason);
        // This is a statement about current stationary evidence only.
        f.stopped=control.stopped && f.speed<=.005 && control.grant==w.permission.grant;
    } else if (w.control) {
        const auto& h=w.control->header;
        if (!w.control->measured || h.context!=control.header.context || h.source!=control.header.source ||
            h.instance!=control.header.instance || h.sequence!=control.header.sequence ||
            h.stamp_ms!=control.header.stamp_ms || h.expires_ms!=control.header.expires_ms ||
            h.version!=control.header.version || w.control->grant!=control.grant ||
            w.control->stopped!=control.stopped) return reject("contradictory_control");
    }
    if (!lp.accepted) {
        if (!lp.request_stop || !lp.timed.empty() || !lp.trajectory.points.empty() ||
            lp.trajectory.behavior!=Behavior::Invalid || lp.state!=MotionState::Stopping ||
            (lp.result!=PlanStatus::Timeout && lp.result!=PlanStatus::Failed))
            return reject("inconsistent_planner_failure");
        f.evidence={true,{}};
        if (lp.result==PlanStatus::Timeout) f.progress=Progress::Recover;
        else if (ld.state==SceneState::Blocked) f.progress=Progress::AssessBlock;
        return f;
    }
    if (lp.result!=PlanStatus::Success) return reject("inconsistent_planner_status");
    if (auto ok=inspect(w,ld,lp,config); !ok.ok) return reject(ok.reason);
    f.evidence={true,{}};
    if (lp.request_stop || lp.safety==MotionSafety::EmergencyStop ||
        lp.safety==MotionSafety::MinimalRiskStop || !w.permission.move) return f;
    if (ld.state==SceneState::Blocked) f.progress=Progress::AssessBlock;
    else if (ld.state==SceneState::Waiting && f.stopped && lp.state==MotionState::Holding)
        f.progress=Progress::RuleWait;
    else if (ld.state!=SceneState::Waiting && lp.intent==Intent::Follow &&
             lp.state==MotionState::Holding && f.stopped) f.progress=Progress::FollowingStop;
    else if (ld.state!=SceneState::Waiting && lp.replan && !lp.block.empty())
        f.progress=Progress::AssessBlock;
    else if (f.at_goal && f.stopped && lp.state==MotionState::Holding &&
             lp.trajectory.reason=="goal_hold") f.progress=Progress::VerifyGoal;
    else f.progress=Progress::Monitor;
    return f;
}
} // namespace p2::product
