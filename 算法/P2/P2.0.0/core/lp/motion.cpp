#include "path_detail.hpp"
#include <algorithm>
#include <cmath>
#include <tuple>

namespace p2::product {
const char* intent_name(Intent i) noexcept {
    switch (i) {
    case Intent::Keep:return "KEEP";
    case Intent::Follow:return "FOLLOW";
    case Intent::Avoid:return "AVOID";
    case Intent::Overtake:return "OVERTAKE";
    case Intent::Creep:return "CREEP";
    case Intent::Stop:return "STOP";
    case Intent::Recovery:return "RECOVERY";
    }
    return "UNKNOWN";
}
const char* safety_name(MotionSafety i) noexcept {
    switch (i) {
    case MotionSafety::Normal:return "NORMAL";
    case MotionSafety::Limited:return "LIMITED";
    case MotionSafety::MinimalRiskStop:return "MINIMAL_RISK_STOP";
    case MotionSafety::EmergencyStop:return "EMERGENCY_STOP";
    }
    return "UNKNOWN";
}
const char* stage_name(PassStage i) noexcept {
    switch (i) {
    case PassStage::None:return "NONE";
    case PassStage::Evaluate:return "EVALUATE";
    case PassStage::Leaving:return "LEAVING";
    case PassStage::Alongside:return "ALONGSIDE";
    case PassStage::ReturningAhead:return "RETURNING_AHEAD";
    case PassStage::ReturningBehind:return "RETURNING_BEHIND";
    case PassStage::Abandoned:return "ABANDONED";
    case PassStage::Completed:return "COMPLETED";
    case PassStage::NoReturn:return "NO_RETURN";
    }
    return "UNKNOWN";
}

namespace {
using namespace motion_detail;
// Each S sensor rectangle is inscribed in a visible fragment, even when
// the source reports an unchanged static ID. Coalesce neighbouring pieces in
// fixed local axes. This only adds occupied space, never deletes earlier cells
// or estimates an unobserved far face from the size of an object in the map.
bool enclose(Object& old,const Object& seen) {
    const auto p=space::relative(old.pose,seen.pose);
    const auto c=std::abs(std::cos(p.yaw)),s=std::abs(std::sin(p.yaw));
    if (s>0.08) return false;
    const double a=old.length*0.5,b=old.width*0.5;
    const double u=(seen.length*c+seen.width*s)*0.5;
    const double v=(seen.width*c+seen.length*s)*0.5;
    if (std::abs(p.x)>a+u+0.05 || std::abs(p.y)>b+v+0.05) return false;
    const double l=std::min(-a,p.x-u), r=std::max(a,p.x+u);
    const double d=std::min(-b,p.y-v), t=std::max(b,p.y+v);
    // Avoid numerical drift if the previous envelope already contains it.
    if (l < -a || r > a || d < -b || t > b) {
        old.pose=space::global(old.pose,{(l+r)*0.5,(d+t)*0.5,0.});
        old.length=r-l; old.width=t-d;
    }
    return valid(old);
}
struct Leader {
    std::string id;
    corridor::Box box;
    double speed{}, stop{};
    HaltReason halt{HaltReason::Unknown};
    bool stationary{};
};
struct Choice {
    double end{}, cap{};
    std::string why;
    Intent intent{Intent::Keep};
    bool hard{};
    std::optional<HeadwayLimit> following{};
};
void stop_by(Choice& q,double station,const std::string& why,Intent intent=Intent::Stop) {
    if (station<=q.end) {
        q.end=std::max(0.,station);
        q.why=why;
        q.intent=intent;
        q.hard=true;
    }
}
constexpr double gap_gain=0.45;
HeadwayLimit headway_limit(const std::string& id,double speed,double room,double buffer,
                           double headway,double join,const std::map<std::string,HeadwayLimit>& history) {
    // Keep the original cap, including its zero and its behaviour at
    // standstill. For long headways it decreases with increasing lead speed.
    const double desired=speed*headway+buffer;
    const double original=std::max(0.,speed+gap_gain*(room-desired));
    HeadwayLimit q{id,buffer>0.,speed,room-buffer,original,original,{}};
    if (headway>1./gap_gain) {
        // A different gain alone would relax the old cap at short range.
        // Bound both the speed supported by this gap and any increase since
        // the last accepted observation by the additional space actually seen.
        // Cover opening and closing speeds up to the same magnitude as
        // our proposed speed u. Over 0 <= lead <= 2u the old cap takes
        // its minimum at 2u. Solving u <= 2u + gain*(gap - 2u*headway)
        // keeps the first sample conservative even without prior history.
        const double horizon=headway+(headway-1./gap_gain);
        // Only the new preference is limited by the achievable brake
        // response. A stricter existing cap or zero always wins.
        q.limited_mps=std::min({original,std::max(0.,q.available_m/headway),
                                std::max(join,q.available_m/horizon)});
        const auto it=history.find(id);
        if (it!=history.end() && it->second.merging==q.merging) {
            const auto& before=it->second;
            const double opened=std::max(0.,q.available_m-before.available_m);
            q.continuity_mps=before.limited_mps+opened/headway;
            q.limited_mps=std::min(q.limited_mps,*q.continuity_mps);
        }
    }
    return q;
}
void follow(Choice& choice,const Constraints& c,const Leader& lead,double join,
            const std::map<std::string,HeadwayLimit>& history) {
    stop_by(choice,lead.stop,"follow:"+lead.id,Intent::Follow);
    choice.following=headway_limit(lead.id,lead.speed,lead.stop-c.station,0.,c.headway_s,join,history);
    choice.cap=std::min(choice.cap,choice.following->limited_mps);
}
Barrier barrier(const World& w,const Constraints& c,const Object& obj,double side_stop) {
    const auto match=corridor::project(w.route,obj.pose);
    auto b=corridor::box(obj,match);
    // Progress is bounded by the route. A static footprint is not. At
    // the actual downstream endpoint retain the positive tangent residual
    // before subtracting its oriented extent, the nose and the stop gap.
    // This does not extend the route or change observations or inspection.
    const auto& end=w.route.samples.back();
    if (!obj.dynamic && match.index+2==w.route.samples.size() && match.s>=end.s-space::eps)
        b.s+=std::max(0.,space::relative(end.pose,obj.pose).x);
    return {obj.id,b.s-b.along-w.vehicle.front-w.stop_gap_m,
            b.s+b.along+w.vehicle.rear+w.stop_gap_m,
            b.lateral-b.across-w.vehicle.left-std::max(side_stop,c.margin_m)-0.05,
            b.lateral+b.across+w.vehicle.right+std::max(side_stop,c.margin_m)+0.05};
}
std::optional<CollisionWindow> conflict(const World& w,const Constraints& c,const Object& obj,
                                         double pace,bool pedestrian) {
    CollisionWindow result;
    result.id=obj.id;
    result.pedestrian=pedestrian;
    const double extra=pedestrian ? 0.4 : 0.15;
    bool found=false;
    double hint=corridor::project(w.route,obj.pose).s;
    for (int i=0;i<=100;++i) {
        const double seconds=i*0.1;
        const auto target=forecast(w,obj,seconds);
        auto where=near(w.route,target.pose,hint,5.);
        if (where.distance>5.) where=corridor::project(w.route,target.pose);
        hint=where.s;
        const auto b=corridor::box(target,where);
        if (b.s+b.along<c.station-w.vehicle.rear ||
            b.lateral-b.across>w.vehicle.left+c.margin_m+extra ||
            b.lateral+b.across< -w.vehicle.right-c.margin_m-extra) continue;
        const double earliest=std::max(0.,b.s-b.along-w.vehicle.front-c.station)/pace;
        const double latest=std::max(0.,b.s+b.along+w.vehicle.rear-c.station)/pace;
        if (!found) {
            result.enter_s=seconds;
            result.station=b.s-b.along;
            result.ego_start_s=earliest;
            found=true;
        }
        result.ego_end_s=std::max(result.ego_end_s,latest);
        result.leave_s=seconds;
        result.station=std::min(result.station,b.s-b.along);
    }
    if (!found) return {};
    return result;
}
} // namespace

MotionResult Motion::plan(const World& w,const Constraints& c,const MotionSelection& selection) {
    using namespace motion_detail;
    const auto& cfg=config_;
    const auto& id=w.permission.context;
    const auto now=w.now_ns;
    MotionResult result;
    result.source_ns=now; result.expires_ns=c.expires_ns;
    result.observation_sequence=w.observations.header.sequence;
    result.trajectory.header={id,"lp",id.task,w.ego.header.sequence,now/scene_ms,c.header.expires_ms};
    result.trajectory.grant=w.permission.grant;
    result.solver=selection.route;
    result.protection=guard_.evaluate(w,cfg.protection);
    const auto timeout=[&](){
        return selection.monotonic_ns && selection.monotonic_ns()>=selection.deadline_ns;
    };
    auto fail=[&](const std::string& why,MotionSafety level=MotionSafety::EmergencyStop) {
        result.accepted=false;
        result.reason=result.block=result.trajectory.reason=why;
        result.trajectory.behavior=Behavior::Invalid;
        result.trajectory.points.clear(); result.timed.clear();
        result.request_stop=true;
        result.replan=true;
        result.safety=level;
        result.result=why=="solver_timeout" ? PlanStatus::Timeout : PlanStatus::Failed;
        result.state=MotionState::Stopping;
        result.previous_success=previous_success_;
        result.failures=++failures_;
        if (block_!=why || !blocked_since_) {block_=why; blocked_since_=now;}
        result.blocked_since_ns=*blocked_since_;
        history_.clear();
        headway_.clear();
        still_since_.reset();
        return result;
    };
    if (auto v=problem(w,c,cfg); !v.ok) return fail(v.reason);
    if (!result.protection.valid) return fail(result.protection.reason);
    if (prior_.sequence && (prior_.context.ego!=id.ego || prior_.context.epoch>id.epoch))
        return fail("wrong_instance");
    const bool same=prior_.sequence && prior_.context==id;
    if (same && (!space::advanced(w.ego.header,prior_) || grant_>w.permission.grant ||
        (grant_==w.permission.grant && !was_moving_ && w.permission.move)))
        return fail("stale_cycle_or_grant");
    if (!same || grant_!=w.permission.grant) {
        history_.clear(); prior_side_=0;
        slow_since_.reset(); still_since_.reset(); dock_launch_.reset(); leader_.clear();
        active_pass_.clear();
    }
    if (!same) {
        remembered_.clear(); fragments_.clear(); crossing_.clear(); clear_since_.clear();
        previous_success_=failures_=0;
        blocked_since_.reset(); block_.clear();
        if (prior_.context.epoch!=id.epoch) {
            sight_.reset(); travel_exhausted_=odometry_lost_=false;
        }
    }
    const auto& observation=w.observations.header;
    const auto sample_ns=w.perception_stamp_ns.value_or(space::nanos(observation.stamp_ms));
    if (!same || grant_!=w.permission.grant || !w.permission.move || now>=valid_until_ns_ ||
        observation.source!=last_observation_.source || observation.instance!=last_observation_.instance ||
        observation.sequence<=last_observation_.sequence || sample_ns<observed_ns_ ||
        sample_ns-observed_ns_>=w.max_sample_age_ns) {
        headway_.clear();
        still_since_.reset();
    }
    const auto history_age=double(w.ego.header.stamp_ms-prior_.stamp_ms)/1000.;
    prior_=w.ego.header; grant_=w.permission.grant; was_moving_=w.permission.move;
    result.station=c.station;
    result.remaining=w.route.samples.back().s-c.station;
    result.previous_success=previous_success_;
    if (bool(selection.monotonic_ns)!=(selection.deadline_ns>0)) return fail("invalid_deadline");
    if (timeout()) return fail("solver_timeout");
    if (selection.route==SolverRoute::Separate && selection.timed)
        return fail("joint_solver_requires_timed_route");
    if (selection.route!=SolverRoute::Separate &&
        (!selection.timed || selection.path || selection.speed)) return fail("solver_composition");
    if (selection.route==SolverRoute::Recovery &&
        (!selection.recovery_authorized || !selection.attempts_left ||
         !space::positive(selection.recovery_radius_m) || !space::measured_stop(w)))
        return fail("recovery_not_authorized");
    double heading=heading_error(w.ego.pose.yaw,c.heading);
    double offset=std::abs(c.lateral);
    if (!history_.empty() && prior_side_) {
        // Compare both errors to the last accepted manoeuvre. Comparing
        // yaw to the centreline during a planned rejoin rejects a correctly
        // tracked turn. Never match a remote crossing later on the path.
        const double reach=w.vehicle.max_speed*std::max(0.,history_age)+cfg.step_m;
        double arc=0., nearest=space::inf;
        Pose ref=history_.front().pose;
        for (std::size_t i=1;i<history_.size() && arc<=reach;++i) {
            const auto& a=history_[i-1].pose;
            const auto& b=history_[i].pose;
            const auto len=distance(a,b);
            if (!(len>space::eps)) continue;
            const double t=std::clamp(((w.ego.pose.x-a.x)*(b.x-a.x)+(w.ego.pose.y-a.y)*(b.y-a.y))/
                                      (len*len),0.,1.);
            const auto q=corridor::interpolate(a,b,t);
            if (distance(q,w.ego.pose)<nearest) {
                nearest=distance(q,w.ego.pose);
                ref=q;
            }
            arc+=len;
        }
        offset=distance(ref,w.ego.pose);
        heading=heading_error(w.ego.pose.yaw,ref.yaw);
    }
    if (offset>cfg.lateral_severe || heading>cfg.heading_severe)
        return fail("severe_deviation");
    result.unexpected_deviation=offset>cfg.lateral_moderate || heading>cfg.heading_moderate;
    result.safety=result.unexpected_deviation || result.protection.zone!=ProtectionZone::Green ?
                  MotionSafety::Limited : MotionSafety::Normal;
    Choice choice{w.route.samples.back().s,
                  std::min(cruise(cfg,w.vehicle),result.protection.cap),"route",Intent::Keep,false};
    if (result.unexpected_deviation) choice.cap=std::min(choice.cap,0.5);
    // A sustained dock edge and a fresh launch have different tracking
    // transients. Reserve more headroom immediately after measured rest,
    // then ramp back to the steady margin over four seconds. The hard cap
    // is never changed, even for a zero tier or another active restriction.
    if (c.distances.empty()) dock_launch_.reset();
    else if (!dock_launch_ || w.ego.speed<=0.01 || history_age>cfg.response_s)
        dock_launch_=now;
    if (dock_launch_ && c.speed_limit>0.10 && c.speed_limit<=0.30) {
        const double elapsed=double(now-*dock_launch_)/scene_second;
        const double ratio=0.80+0.16*std::clamp((elapsed-3.)/4.,0.,1.);
        choice.cap=std::min(choice.cap,ratio*c.speed_limit);
    }
    if (c.stop_before_s) stop_by(choice,*c.stop_before_s,c.reason);
    if (c.stop || !w.permission.move || w.permission.phase!=Phase::Running || w.stop_requested)
        stop_by(choice,c.station,w.permission.move ? c.reason : "authority_revoked");
    // A measurement describes this tick. C1 can only change the next
    // measured pose. For a surveyed dock, sweep every section through
    // its reaction and braking distance before permitting another step.
    // Keep the stopping tolerance at rest to prevent a stop/restart loop.
    // This does not manufacture a zero-distance receipt or alter the LD tier.
    if (!c.stop && w.permission.move && !w.dock_edges.empty()) {
        const auto travel=std::max(cfg.goal_tolerance_m,
            braking_distance(w.ego.speed,w.vehicle.brake_mps2,cfg.response_s));
        for (const auto& dock:c.distances) {
            for (const auto& edge:w.dock_edges) {
                if (edge.zone!=dock.zone || !space::recent(w,edge.header)) continue;
                for (auto section:space::sections(w)) {
                    if (w.direction>0) section.footprint.front+=travel;
                    else section.footprint.rear+=travel;
                    const auto gap=space::segment_clearance(section,edge.a,edge.b,dock.side);
                    if (!gap || dock_limit(*gap).value_or(1.)>0.) continue;
                    result.diagnostics.push_back("dock_stop_preview:"+dock.zone+":"+section.id);
                    stop_by(choice,c.station,"dock_stop_approach:"+dock.zone);
                }
            }
        }
    }
    if (result.protection.stop) {
        stop_by(choice,c.station,result.protection.reason);
        result.safety=result.protection.emergency ? MotionSafety::EmergencyStop : MotionSafety::MinimalRiskStop;
        result.request_stop=true;
    }
    if (result.remaining<cfg.goal_tolerance_m &&
        (distance(w.ego.pose,w.route.goal)>0.15 || heading_error(w.ego.pose.yaw,w.route.goal.yaw)>0.15))
        return fail("goal_overshoot_or_alignment");

    // Account for real measured arc length even while paused, blocked, or
    // re-planning. A different target ID does not reset this event.
    if (w.occlusion) {
        const auto& x=*w.occlusion;
        if (x.event.empty() || !space::positive(x.max_travel_m) || !space::positive(x.max_speed_mps) ||
            !space::nonnegative(x.verified_space_m) || !space::nonnegative(x.reserve_m) ||
            !space::nonnegative(x.travelled_m)) return fail("invalid_sight_limit");
        if (!sight_ || sight_->event!=x.event) {
            sight_start_=x.travelled_m;
            used_=0.; travel_exhausted_=false; odometry_lost_=!x.odometry_valid;
        } else if (!x.odometry_valid || x.travelled_m<sight_->travelled_m ||
                   x.max_travel_m>sight_->max_travel_m) odometry_lost_=true;
        sight_=x;
        if (odometry_lost_) return fail("unknown_creep_distance");
        used_=x.travelled_m-sight_start_;
        result.travel_used=used_;
        result.travel_remaining=std::max(0.,x.max_travel_m-used_);
        if (used_>x.max_travel_m+space::eps) return fail("creep_overrun");
        const double budget=std::min(result.travel_remaining,x.verified_space_m-x.reserve_m);
        const double min_step=cfg.goal_tolerance_m+
            braking_distance(std::min(0.1,x.max_speed_mps),w.vehicle.brake_mps2,cfg.response_s);
        if (result.travel_remaining<=min_step) travel_exhausted_=true;
        result.at_travel_limit=travel_exhausted_;
        if (travel_exhausted_ || !x.permitted || budget<=min_step || !w.permission.move) {
            stop_by(choice,c.station,travel_exhausted_ ? "creep_limit" : "creep_not_permitted");
        } else if (choice.end>c.station) {
            // Reserve tracking headroom when starting from a verified stop.
            // The authority limit and remaining stopping space are independent.
            choice.cap=std::min({choice.cap,0.80*x.max_speed_mps,
                                 stop_speed(budget,w.vehicle.brake_mps2,cfg.response_s)});
            choice.end=std::min(choice.end,c.station+budget);
            choice.intent=Intent::Creep; choice.why="verified_creep";
        }
    }

    std::vector<Barrier> blocks;
    const double join=std::max(0.,w.ego.speed-w.vehicle.brake_mps2*cfg.response_s);
    double merge_cap=space::inf;
    std::optional<Leader> lead;
    std::set<std::string> observed;
    auto static_seen=[&](const Object& o) {
        const auto b=barrier(w,c,o,cfg.protection.side[1]);
        if (b.entry>w.route.samples.back().s) return;
        blocks.push_back(b);
    };
    auto clear_for=[&](const std::string& key) {
        auto stamp=clear_since_.emplace(key,now);
        return now-stamp.first->second>=w.clear_ns;
    };
    for (const auto& obj:c.objects) {
        observed.insert(obj.id);
        if (auto prior=crossing_.find(obj.id);prior!=crossing_.end())
            prior->second.stationary_crossing=false;
        auto tracked=remembered_.find(obj.id);
        const auto* t=space::track(w,obj.id);
        const bool fragment=t && t->visible_fragment;
        if (fragments_.count(obj.id) && !fragment) return fail("static_fragment_source_changed:"+obj.id);
        if (!obj.dynamic) {
            clear_since_.erase(obj.id);
            if (fragment) {
                if (tracked!=remembered_.end()) return fail("static_fragment_source_changed:"+obj.id);
                auto& cells=fragments_[obj.id];
                auto merged=std::find_if(cells.begin(),cells.end(),
                    [&](auto& prior){return enclose(prior,obj);});
                if (merged==cells.end()) {
                    if (cells.size()>=64) return fail("fragment_geometry_budget:"+obj.id);
                    cells.push_back(obj);
                }
                result.diagnostics.push_back("observed_fragments:"+obj.id+":"+std::to_string(cells.size()));
                continue;
            }
            if (tracked==remembered_.end()) {
                remembered_[obj.id]=obj;
                static_seen(obj);
            } else {
                std::vector<Object> seen{obj};
                const auto quality=corridor::retain_static(tracked->second,seen);
                if (quality==corridor::Extent::Changed) return fail("changed_static_geometry:"+obj.id);
                if (quality==corridor::Extent::Retained) result.retained.push_back(tracked->second);
                static_seen(tracked->second);
            }
            continue;
        }
        if (tracked!=remembered_.end()) return fail("static_target_started:"+obj.id);
        if (!t || t->forecast.empty()) result.diagnostics.push_back("observed_velocity_model:"+obj.id);
        const auto m=corridor::project(w.route,obj.pose);
        const auto b=corridor::box(obj,m);
        const double vx=obj.vx*std::cos(m.heading)+obj.vy*std::sin(m.heading);
        const double vy=obj.vy*std::cos(m.heading)-obj.vx*std::sin(m.heading);
        const bool pedestrian=t && t->kind==TrackKind::Pedestrian;
        // A vehicle stopped broadside can still occupy a crossing.
        // Do not convert it to a same-lane leader when lateral velocity
        // reaches zero, or release its footprint on the first missed frame.
        const auto relative_yaw=wrap(obj.pose.yaw-m.heading);
        const bool transverse=t && (t->kind==TrackKind::Vehicle || t->kind==TrackKind::Forklift) &&
            t->halt==HaltReason::Unknown && obj.vx==0. && obj.vy==0. &&
            std::abs(std::sin(relative_yaw))>std::abs(std::cos(relative_yaw));
        const bool across=pedestrian || transverse || std::abs(vy)>0.10 || vx< -0.05 ||
                          (t && t->occluded) || (t && !t->forecast.empty() &&
                          std::abs(space::relative(obj.pose,t->forecast.back().pose).y)>0.25);
        const bool in_lane=b.lateral-b.across<w.vehicle.left+c.margin_m &&
                           b.lateral+b.across> -w.vehicle.right-c.margin_m;
        const bool vehicle=t && (t->kind==TrackKind::Vehicle || t->kind==TrackKind::Forklift);
        const bool forward=vehicle && !t->occluded && t->forecast.empty() && vx>0.05 &&
            vx>std::abs(vy) && std::cos(relative_yaw)>std::abs(std::sin(relative_yaw));
        // A forward merge remains a longitudinal hazard while it crosses the
        // lane edge. Use the measured closure from the first inward drift.
        // The entire candidate still goes through timed footprint inspection.
        const bool closing=forward && b.lateral*vy< -space::eps && b.s>c.station;
        if (closing && !in_lane) {
            // Before a lane intrusion the neighbouring rear bumper is not a
            // same-lane stop line. Match pace progressively while the vehicle
            // is still laterally separated. Reject any timed swept conflict.
            // Build time headway before the measured footprint crosses the
            // line. Otherwise the first in-lane observation can abruptly
            // shorten the longitudinal stop profile by several metres.
            const double available=b.s-b.along-w.vehicle.front-w.stop_gap_m-c.station;
            result.headway.push_back(headway_limit(obj.id,vx,available,w.vehicle.front*.25,
                                                   c.headway_s,join,headway_));
            const double match=std::min(vx,result.headway.back().limited_mps);
            const double prepare=std::max(match,w.ego.speed-0.5*cfg.max_accel*cfg.response_s);
            choice.cap=std::min(choice.cap,prepare);
            merge_cap=std::min(merge_cap,vx);
            result.diagnostics.push_back("merging_vehicle:"+obj.id);
            if (!crossing_.count(obj.id)) {
                if (choice.intent==Intent::Keep) {
                    choice.intent=Intent::Follow; choice.why="merge_approach:"+obj.id;
                    result.target=obj.id;
                }
                continue;
            }
        }
        // An oncoming vehicle is not an expiring crossing window. In a
        // measured passage reserve a stop before entry or, if already inside,
        // an upstream stop fixed on first sight. Never chase the moving gap.
        const bool oncoming=vehicle && !t->occluded && std::cos(relative_yaw)<-0.7 &&
            vx< -0.05 && b.s>c.station && in_lane;
        if (oncoming) {
            auto boundary=std::min(b.s-b.along-w.vehicle.front-w.stop_gap_m,
                                   c.station+2.*w.ego.speed+cfg.goal_tolerance_m);
            for (const auto& passage:c.passages) {
                const double before=passage.entry_s-w.vehicle.front-w.stop_gap_m;
                if (before>c.station && before<boundary) boundary=before;
            }
            if (const auto old=crossing_.find(obj.id);old!=crossing_.end())
                boundary=std::min(boundary,old->second.stop_s);
            clear_since_.erase(obj.id);
            crossing_[obj.id]={w.perception_stamp_ns.value_or(space::nanos(w.observations.header.stamp_ms)),
                               obj,boundary,false};
            result.diagnostics.push_back("oncoming_passage:"+obj.id);
            stop_by(choice,boundary,"crossing:"+obj.id);
            continue;
        }
        // If the opposing driver stops, do not drive up to the newly
        // stationary bumper. Their measured retreat must first persist for
        // the clearance interval. Only then does this become an ordinary
        // receding leader, still subject to the timed sweep and headway.
        // A missing, stationary or stale observation never grants release.
        if (auto prior=crossing_.find(obj.id); prior!=crossing_.end() && vehicle &&
            std::cos(relative_yaw)<-0.7 && in_lane && b.s>c.station &&
            std::cos(prior->second.last.pose.yaw-m.heading)<-0.7) {
            const auto stamp=w.perception_stamp_ns.value_or(space::nanos(w.observations.header.stamp_ms));
            const auto age=stamp-prior->second.observed_ns;
            const auto& last=prior->second.last;
            const auto earlier=corridor::box(last,corridor::project(w.route,last.pose));
            const double near_face=b.s-b.along;
            const double safe_distance=braking_distance(w.ego.speed,w.vehicle.brake_mps2,cfg.response_s);
            const bool retreat=!t->occluded && t->forecast.empty() &&
                age>0 && age<=w.max_sample_age_ns && stamp==now &&
                double(age)/scene_second<=cfg.response_s && std::abs(vy)<=0.10 &&
                vx>w.ego.speed+0.05 && near_face>earlier.s-earlier.along+space::eps &&
                near_face>c.station+w.vehicle.front+w.stop_gap_m+safe_distance+velocity_spread_max;
            if (!retreat) clear_since_.erase(obj.id);
            if (retreat && clear_for(obj.id)) {
                result.diagnostics.push_back("opposing_retreat_confirmed:"+obj.id);
                crossing_.erase(prior);
                clear_since_.erase(obj.id);
            } else {
                const auto boundary=std::min(prior->second.stop_s,
                    near_face-w.vehicle.front-w.stop_gap_m);
                prior->second={stamp,obj,boundary,false};
                result.diagnostics.push_back("opposing_wait:"+obj.id);
                stop_by(choice,boundary,"crossing:"+obj.id);
                continue;
            }
        }
        // At the visibility boundary even an opposing stationary vehicle can
        // be a clipped sliver. Include the same forecast spread as inspection
        // until the measured return is wide enough to prove lateral clearance.
        const bool opposing_edge=vehicle && !t->occluded && std::cos(relative_yaw)<-0.7 &&
            std::abs(vx)<=0.05 && !c.passages.empty() && b.s>c.station &&
            std::abs(b.lateral)-b.across<=std::max(w.vehicle.left,w.vehicle.right)+
                c.margin_m+velocity_spread_max+0.04;
        if ((((!across || forward) && in_lane) || closing || opposing_edge) &&
            b.s+b.along>=c.station-w.vehicle.rear) {
            // The nearest route station is clamped to the last sample.
            // A fully separated, stationary return beyond that end must not
            // create a fictitious stop inside a straight goal approach. Use
            // the measured near face in the actual goal frame. Keep the
            // object in protection, prediction and every independent sweep.
            const auto& goal=w.route.goal;
            if (vehicle && !t->occluded && t->forecast.empty() &&
                obj.vx==0. && obj.vy==0. && !crossing_.count(obj.id) &&
                w.sections.empty() && b.s==w.route.samples.back().s &&
                same_pose(w.route.samples.back().pose,goal) &&
                space::relative(goal,obj.pose).x-space::projection_half(obj,goal.yaw)>
                    w.vehicle.front+std::max({w.stop_gap_m,c.margin_m,cfg.protection.front.back()})+
                    velocity_spread_max &&
                std::all_of(w.route.samples.begin()+c.route_index,w.route.samples.end(),
                    [&](const auto& sample) {
                        const auto delta=space::relative(goal,sample.pose);
                        return std::abs(delta.yaw)<=space::eps && std::abs(delta.y)<=space::eps &&
                               delta.x<=space::eps;
                    })) {
                result.diagnostics.push_back("beyond_goal_face:"+obj.id);
                continue;
            }
            const auto stop=b.s-b.along-w.vehicle.front-w.stop_gap_m;
            if (!lead || std::tie(stop,obj.id)<std::tie(lead->stop,lead->id))
                lead=Leader{obj.id,b,std::max(0.,vx),stop,t ? t->halt : HaltReason::Unknown,
                            obj.vx==0. && obj.vy==0.};
            continue;
        }
        if (!across && !crossing_.count(obj.id)) continue;
        auto window=conflict(w,c,obj,std::max(0.1,std::min(choice.cap,c.speed_limit)),pedestrian);
        const double buffer=pedestrian ? 1.2 : 0.6;
        if (window) result.conflicts.push_back(*window);
        const bool occupied=window && (pedestrian || transverse) && obj.vx==0. && obj.vy==0. &&
            window->enter_s==0. && window->leave_s>=10. && (!t || t->forecast.empty());
        if (window && (occupied || (window->enter_s<=window->ego_end_s+buffer &&
            window->leave_s+buffer>=window->ego_start_s))) {
            clear_since_.erase(obj.id);
            const double boundary=window->station-w.vehicle.front-w.stop_gap_m;
            const auto stamp=w.perception_stamp_ns.value_or(space::nanos(w.observations.header.stamp_ms));
            crossing_[obj.id]={stamp,obj,boundary,
                (pedestrian || transverse) && !t->occluded && t->forecast.empty() &&
                obj.vx==0. && obj.vy==0.};
            const double pace=(boundary-c.station)/(window->leave_s+buffer+cfg.response_s);
            if (!pedestrian && window->leave_s<10. && pace>=0.25 &&
                pace+0.5>=w.ego.speed && choice.intent!=Intent::Creep) {
                choice.cap=std::min(choice.cap,pace);
                choice.why="yield:"+obj.id;
            } else stop_by(choice,boundary,"crossing:"+obj.id);
        } else if (crossing_.count(obj.id)) {
            if (t && t->occluded) clear_since_.erase(obj.id);
            if (!(t && t->occluded) && clear_for(obj.id)) {
                crossing_.erase(obj.id); clear_since_.erase(obj.id);
            } else {
                const auto pending="crossing_clear_pending:"+obj.id;
                // An observed exit starts the confirmation interval. While
                // still braking under the same grant we may finish that
                // brake, never extend its stopping line or accelerate. Loss
                // of the target, occlusion or stale history forces a hold.
                double boundary=c.station;
                if (!(t && t->occluded) && w.ego.speed>0.015 &&
                    !history_.empty() && history_age>0. && history_age<=cfg.response_s &&
                    (block_=="crossing:"+obj.id || block_==pending)) {
                    const auto prior=near(w.route,history_.back().pose,c.station,1.);
                    if (prior.distance<=0.2 && prior.s>=c.station &&
                        prior.s<=c.station+0.5) {
                        boundary=prior.s;
                        choice.cap=std::min(choice.cap,w.ego.speed*0.25);
                    }
                }
                stop_by(choice,boundary,pending);
            }
        }
    }
    for (auto it=fragments_.begin();it!=fragments_.end();) {
        const auto& key=it->first;
        if (!observed.count(key) && w.confirmed_departures.count(key)) {
            if (clear_for(key)) {
                result.diagnostics.push_back("observed_free:"+key);
                clear_since_.erase(key);
                it=fragments_.erase(it);
                continue;
            }
        } else clear_since_.erase(key);
        const auto current=std::find_if(c.objects.begin(),c.objects.end(),
            [&](const Object& o){return o.id==key;});
        for (const auto& o:it->second) {
            if (current==c.objects.end() || !same_object(o,*current)) result.retained.push_back(o);
            static_seen(o);
        }
        ++it;
    }
    for (auto it=remembered_.begin();it!=remembered_.end();) {
        if (observed.count(it->first)) { ++it; continue; }
        const auto b=barrier(w,c,it->second,cfg.protection.side[1]);
        if (b.exit+cfg.lane_change_m<c.station ||
            (w.confirmed_departures.count(it->first) && clear_for(it->first))) {
            clear_since_.erase(it->first);
            it=remembered_.erase(it); continue;
        }
        if (!w.confirmed_departures.count(it->first)) clear_since_.erase(it->first);
        result.retained.push_back(it->second);
        static_seen(it->second);
        ++it;
    }
    bool brake_only=false;
    for (auto it=crossing_.begin();it!=crossing_.end();) {
        const auto& key=it->first;
        const auto& risk=it->second;
        if (observed.count(key)) {++it; continue;}
        if (w.confirmed_departures.count(key) && clear_for(key)) {
            clear_since_.erase(key);
            it=crossing_.erase(it); continue;
        }
        if (!w.confirmed_departures.count(key)) clear_since_.erase(key);
        const auto lost="crossing_unobserved:"+key;
        const auto age=now-risk.observed_ns;
        double boundary=c.station;
        // A target dropout is not a departure. Only continue a brake that
        // was already being executed for this exact stationary crossing target,
        // with uninterrupted observations, grant and temporal continuity.
        // Occupy the entire uncertainty envelope of the previous prediction.
        // A moving target, stale stream or absent brake plan fails closed.
        if (risk.stationary_crossing && age>0 && age<=w.max_sample_age_ns &&
            !w.occlusion && w.ego.speed>0.015 && !history_.empty() &&
            history_age>0. && history_age<=cfg.response_s &&
            (block_=="crossing:"+key || block_==lost) &&
            history_.front().speed<w.ego.speed && history_.back().speed==0. &&
            risk.stop_s>c.station) {
            auto occupied=risk.last;
            occupied.dynamic=false;
            occupied.length+=2.*(velocity_spread_max+pedestrian_spread);
            occupied.width+=2.*(velocity_spread_max+pedestrian_spread);
            result.retained.push_back(occupied);
            result.diagnostics.push_back("retained_crossing_brake:"+key+":"+
                                         std::to_string(age/scene_ms)+"ms");
            boundary=risk.stop_s;
            choice.cap=std::min(choice.cap,history_.front().speed);
            if (result.safety==MotionSafety::Normal) result.safety=MotionSafety::Limited;
            brake_only=true;
        }
        stop_by(choice,boundary,lost);
        ++it;
    }

    std::optional<Choice> alternative;
    const bool disabled=lead && lead->stationary && lead->halt==HaltReason::Disabled;
    bool pass_requested=false;
    if (!lead || leader_!=lead->id) {
        slow_since_.reset(); still_since_.reset();
        leader_=lead ? lead->id : "";
    }
    if (lead) {
        const auto& l=*lead;
        result.target=l.id;
        // Low speed suppresses passing, but is not evidence of a halt.
        // Count only stationary source samples, never wall time or repeated
        // calculations on a frozen observation. Any movement ends the wait.
        const bool stopped=l.stationary;
        const bool slow=l.speed>=0.1 && l.speed<=cfg.slow_mps &&
            std::min(c.speed_limit,choice.cap)-l.speed>=cfg.speed_advantage_mps;
        if (!slow) slow_since_.reset();
        else if (!slow_since_) slow_since_=now;
        if (!stopped) still_since_.reset();
        else if (!still_since_) still_since_=sample_ns;
        if (stopped) {
            const auto age=sample_ns-*still_since_;
            const char* cause=l.halt==HaltReason::Queue ? "queue" :
                              l.halt==HaltReason::Traffic ? "traffic" :
                              l.halt==HaltReason::Parked ? "parked" :
                              l.halt==HaltReason::Disabled ? "disabled" :
                              l.halt==HaltReason::WaitingExcluded ? "waiting_excluded" : "unknown";
            result.diagnostics.push_back("lead_stop:"+l.id+":"+cause);
            result.diagnostics.push_back("standstill_ms:"+std::to_string(age/scene_ms)+"/"+
                                         std::to_string(cfg.standstill_ns/scene_ms));
            if (age>=cfg.standstill_ns && l.halt==HaltReason::Unknown)
                result.diagnostics.push_back("wait_reason_unverified:"+l.id);
        }
        const bool parked=stopped && (l.halt==HaltReason::Disabled || l.halt==HaltReason::Parked ||
            (l.halt==HaltReason::WaitingExcluded && still_since_ && sample_ns-*still_since_>=cfg.standstill_ns));
        const auto wait=cfg.pass==PassPolicy::Efficient ? cfg.efficient_slow_ns : cfg.slow_ns;
        const bool evaluate=slow_since_ && now-*slow_since_>=wait && cfg.pass!=PassPolicy::Conservative;
        const bool in_pass=active_pass_==l.id && std::abs(c.lateral)>0.15;
        if (evaluate || in_pass) result.pass=PassStage::Evaluate;
        const bool attempt=!w.occlusion && c.avoid && (parked ||
            (c.overtake && (evaluate || in_pass) && l.speed<choice.cap &&
             l.halt!=HaltReason::Traffic && l.halt!=HaltReason::Queue));
        if (disabled) {
            // Permission alone cannot establish that a detour is safe.
            result.diagnostics.push_back("disabled_access:"+l.id+":avoid="+std::to_string(c.avoid)+
                ":left="+std::to_string(c.borrow_left)+":right="+std::to_string(c.borrow_right));
            if (!attempt)
                result.diagnostics.push_back("disabled_blocked:"+l.id+
                    (c.avoid ? ":occlusion" : ":avoid_forbidden"));
        }
        if (attempt) {
            Choice fallback=choice;
            follow(fallback,c,l,join,headway_);
            alternative=fallback;
            auto needed=l.box.s+l.box.along+w.vehicle.rear+w.stop_gap_m;
            for (const auto& section:w.sections)
                needed=std::max(needed,l.box.s+l.box.along+distance(section.pose,w.ego.pose)+
                                         section.footprint.rear+w.stop_gap_m);
            const double pass_end=needed+l.speed*std::max(0.,needed-c.station)/
                std::max(0.01,choice.cap-l.speed);
            blocks.push_back({l.id,l.stop,pass_end,
                l.box.lateral-l.box.across-w.vehicle.left-c.margin_m-0.20,
                l.box.lateral+l.box.across+w.vehicle.right+c.margin_m+0.20});
            choice.intent=parked ? Intent::Avoid : Intent::Overtake;
            choice.why=std::string(parked ? "parked:" : "overtake:")+l.id;
            pass_requested=!parked;
            if (!parked) {
                const double nose=c.station+w.vehicle.front;
                result.pass=nose<l.box.s-l.box.along ? PassStage::Leaving :
                    c.station<needed ? PassStage::Alongside : PassStage::ReturningAhead;
            }
        } else {
            if (in_pass) result.pass=PassStage::ReturningBehind;
            else if (evaluate) result.pass=PassStage::Abandoned;
            follow(choice,c,l,join,headway_);
        }
    } else if (!active_pass_.empty()) {
        if (std::abs(c.lateral)>0.15) {
            result.pass=PassStage::ReturningAhead;
            choice.intent=Intent::Overtake;
            choice.why="return_after_pass";
            pass_requested=true;
            result.target=active_pass_;
        } else {
            result.pass=PassStage::Completed;
            active_pass_.clear();
        }
    }

    auto accepted=[&](MotionResult& m) {
        if (timeout()) return false;
        m.accepted=true;
        m.result=PlanStatus::Success;
        m.failures=0;
        failures_=0;
        previous_success_=m.trajectory.header.sequence;
        if (!m.block.empty()) {
            if (!blocked_since_ || block_!=m.block) { blocked_since_=now; block_=m.block; }
            m.blocked_since_ns=*blocked_since_;
        } else { blocked_since_.reset(); block_.clear(); }
        history_=m.timed;
        last_observation_=observation;
        observed_ns_=sample_ns;
        valid_until_ns_=c.expires_ns;
        headway_.clear();
        if (w.permission.move && c.headway_s>1./gap_gain)
            for (const auto& q:m.headway) headway_.emplace(q.object,q);
        const bool completing=prior_side_!=0;
        prior_side_=0;
        for (const auto& candidate:m.scores) if (candidate.selected) prior_side_=candidate.side;
        // A planned rejoin does not end when only the axle centre crosses
        // the lateral threshold. Keep checking the accepted local history
        // until its heading is also aligned. Never relax the deviation guard.
        const double settled=completing ? 0.5 : 1.;
        if (!prior_side_ && (std::abs(c.lateral)>settled*cfg.lateral_moderate ||
             heading_error(w.ego.pose.yaw,c.heading)>settled*cfg.heading_moderate))
            prior_side_=c.lateral>0. ? 1 : -1;
        if (m.intent==Intent::Overtake && m.pass!=PassStage::Completed)
            active_pass_=m.target;
        return true;
    };
    auto hold=[&](const Choice& q) {
        if (w.ego.speed>0.05) return fail("independent_stop_required:"+q.why);
        result.intent=q.intent==Intent::Follow ? Intent::Follow : Intent::Stop;
        result.state=MotionState::Holding;
        result.terminal_s=c.station;
        result.behavior_cap=q.cap;
        if (q.following) result.headway.push_back(*q.following);
        result.trajectory.behavior=Behavior::Stop;
        result.reason=result.trajectory.reason=q.hard ? q.why : "goal_hold";
        if (q.hard) result.block=q.why;
        result.timed={{w.ego.pose,0.,0.,0.,0.,1},{w.ego.pose,0.10,0.,0.,0.,1}};
        project_execution(result,true);
        if (auto ok=inspect(w,c,result,cfg); !ok.ok) return fail(ok.reason);
        if (!accepted(result)) return fail("solver_timeout");
        return result;
    };
    if (choice.end<=c.station+cfg.goal_tolerance_m || choice.cap<=0.) return hold(choice);

    // Reuse only previously measured static fragments for early speed
    // preparation. A dynamic crossing's braking-only uncertainty envelope
    // is handled separately and must not be recast as a measured wall.
    std::vector<const Object*> prior_walls;
    for (const auto& hit:result.retained)
        if (fragments_.count(hit.id)) prior_walls.push_back(&hit);
    std::vector<CandidateScore> scored;
    auto solve=[&](const Choice& q,const std::vector<Barrier>& obstacles)->std::optional<MotionResult> {
        MotionProblem problem{w,c,cfg,q.end,q.cap,q.intent};
        // A newly visible downstream blockage can change the binding
        // obstacle while already braking. Do not restart the launch ramp
        // from a higher measured speed. Restrict only positive target jumps.
        if (q.intent==Intent::Stop && !history_.empty() && history_age>0. &&
            history_age<=cfg.response_s && q.why.rfind("blocked:",0)==0 &&
            block_.rfind("blocked:",0)==0 && history_.front().speed>0.)
            problem.cap=std::min(problem.cap,history_.front().speed+cfg.max_accel*history_age);
        std::optional<MotionResult> winner;
        double best=space::inf;
        std::size_t chosen=0;
        auto alternatives=selection.path || selection.timed ?
            std::vector<Curve>{{"external",{},0,{}}} : curves(problem,obstacles);
        for (const auto& path:alternatives) {
            if (timeout()) return {};
            CandidateScore metric;
            metric.id=q.why+"/"+path.id;
            metric.side=path.side;
            MotionResult candidate=result;
            candidate.terminal_s=q.end;
            candidate.behavior_cap=problem.cap;
            if (q.following) candidate.headway.push_back(*q.following);
            candidate.reason=candidate.trajectory.reason=q.why;
            candidate.intent=q.intent;
            if (path.side && (q.intent==Intent::Keep || q.intent==Intent::Avoid)) {
                candidate.intent=Intent::Avoid;
                candidate.reason=candidate.trajectory.reason=path.side>0 ? "avoid_left" : "avoid_right";
            }
            if (q.hard) candidate.block=q.why;
            candidate.state=q.hard ? MotionState::Stopping : path.side ?
                MotionState::Avoidance : MotionState::Cruise;
            candidate.trajectory.behavior=path.side>0 ? Behavior::AvoidLeft :
                path.side<0 ? Behavior::AvoidRight : Behavior::Follow;
            Check status;
            try {
                if (selection.timed) {
                    candidate.solver_algorithm=selection.timed->identity();
                    if (candidate.solver_algorithm.empty()) return {};
                    status=selection.timed->solve(problem,candidate.timed);
                    if (selection.route==SolverRoute::Recovery) {
                        candidate.intent=Intent::Recovery;
                        candidate.state=MotionState::Recovery;
                        for (const auto& point:candidate.timed)
                            if (distance(point.pose,w.ego.pose)>selection.recovery_radius_m)
                                status={false,"recovery_bounds"};
                    }
                } else {
                    std::vector<Pose> geometry;
                    candidate.path_algorithm=selection.path ? selection.path->identity() : "offset.v1";
                    candidate.speed_algorithm=selection.speed ? selection.speed->identity() : "envelope.v1";
                    if (candidate.path_algorithm.empty() || candidate.speed_algorithm.empty()) return {};
                    status=selection.path ? selection.path->solve(problem,geometry) :
                                            sample_path(problem,path,geometry);
                    if (status.ok && !timeout())
                        status=selection.speed ? selection.speed->solve(problem,geometry,candidate.timed) :
                                                speed_profile(problem,path,geometry,candidate.timed,merge_cap,
                                                              prior_walls);
                }
            } catch (...) { status={false,"plugin_exception"}; }
            if (timeout()) return {};
            if (status.ok) {
                project_execution(candidate,false);
                status=inspect(w,c,candidate,cfg);
                if (status.ok && std::any_of(candidate.timed.begin(),candidate.timed.end(),
                    [&](const auto& point){return point.speed>q.cap+space::eps;}))
                    status={false,"behavior_cap"};
                if (status.ok && brake_only &&
                    std::adjacent_find(candidate.timed.begin(),candidate.timed.end(),
                        [](const auto& a,const auto& b){return b.speed>a.speed+space::eps;})
                        !=candidate.timed.end()) status={false,"crossing_brake_acceleration"};
            }
            if (!status.ok) metric.rejection=status.reason.empty() ? "solver_failed" : status.reason;
            else {
                score(metric,problem,candidate,history_,prior_side_);
                if (metric.total<best || (metric.total==best && winner &&
                    std::tie(metric.switch_cost,metric.id)<
                    std::tie(scored[chosen].switch_cost,scored[chosen].id))) {
                    winner=std::move(candidate); best=metric.total; chosen=scored.size();
                }
            }
            scored.push_back(metric);
        }
        if (winner) {
            scored[chosen].selected=true;
            winner->scores=scored;
        }
        return winner;
    };
    auto winner=solve(choice,blocks);
    if (timeout()) return fail("solver_timeout");
    if (!winner && disabled && alternative) {
        // Record the first rejection before a checked follow/hold fallback.
        // The complete set remains in scores. This is not a proof of infeasibility.
        result.diagnostics.push_back("disabled_blocked:"+lead->id+":"+
            (scored.empty() || scored.front().rejection.empty() ?
                "no_feasible_candidate" : scored.front().rejection));
    }
    if (!winner && alternative && !selection.timed && !selection.path && !selection.speed) {
        if (pass_requested) result.pass=std::abs(c.lateral)>0.15 ?
            PassStage::ReturningBehind : PassStage::Abandoned;
        if (alternative->end<=c.station+cfg.goal_tolerance_m && std::abs(c.lateral)<=0.15) {
            result.scores=scored;
            return hold(*alternative);
        }
        if (alternative->end>c.station+cfg.goal_tolerance_m)
            winner=solve(*alternative,{});
    }
    if (!winner && !blocks.empty() && !selection.timed && !selection.path && !selection.speed) {
        Choice blocked=choice;
        for (const auto& b:blocks)
            if (b.exit>=c.station && ((b.low<=c.lateral && b.high>=c.lateral) ||
                std::any_of(scored.begin(),scored.end(),[&](const auto& score) {
                    // A turning nose or trailer may intersect a surface
                    // outside the centre strip. Preserve that rejection and
                    // try a verified stop upstream of the observed surface.
                    const auto& why=score.rejection;
                    const auto tail=":"+b.id;
                    return why.rfind("swept_conflict:",0)==0 && why.size()>tail.size() &&
                           why.compare(why.size()-tail.size(),tail.size(),tail)==0;
                })))
                stop_by(blocked,b.entry,"blocked:"+b.id);
        if (blocked.end<choice.end) {
            result.scores=scored;
            result.replan=true;
            result.safety=MotionSafety::MinimalRiskStop;
            if (blocked.end<=c.station+cfg.goal_tolerance_m) return hold(blocked);
            winner=solve(blocked,{});
        }
    }
    if (timeout()) return fail("solver_timeout");
    if (!winner) {
        result.scores=scored;
        if (!active_pass_.empty()) result.pass=PassStage::NoReturn;
        return fail(scored.empty() ? "no_candidate" : "no_feasible_candidate:"+scored.front().rejection);
    }
    if (!accepted(*winner)) return fail("solver_timeout");
    return *winner;
}
} // namespace p2::product
