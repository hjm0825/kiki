#include "checks.hpp"
#include <algorithm>
#include <cmath>

namespace p2::product {
namespace motion_detail {
bool same_object(const Object& a, const Object& b) {
    return a.id==b.id && same_pose(a.pose,b.pose) && a.length==b.length &&
           a.width==b.width && a.vx==b.vx && a.vy==b.vy && a.dynamic==b.dynamic;
}
Check problem(const World& w,const Constraints& c,const MotionConfig& cfg) {
    corridor::Match match;
    if (auto q=space::inputs(w,match); !q.ok) return q;
    const auto& id=w.permission.context;
    if (w.direction!=1) return {false,"reverse_control_unverified"};
    if ((!w.sections.empty() && !w.profile) ||
        (w.profile && w.profile->drive!=Drive::Ackermann))
        return {false,"unsupported_kinematics"};
    if (!c.valid || c.state==SceneState::Invalid || !space::live(w,c.header) ||
        c.header.source!="ld" || c.header.instance!=id.task ||
        c.header.sequence!=w.ego.header.sequence || c.stamp_ns!=w.now_ns ||
        c.expires_ns<=w.now_ns || c.expires_ns>space::nanos(w.ego.header.expires_ms) ||
        c.expires_ns>space::nanos(w.observations.header.expires_ms) ||
        c.expires_ns>space::nanos(w.route.header.expires_ms) ||
        c.observation_sequence!=w.observations.header.sequence)
        return {false,"stale_or_mixed_constraints"};
    if (!space::nonnegative(c.speed_limit) || !space::nonnegative(c.margin_m) ||
        c.margin_m<w.reserve_m || !space::nonnegative(c.headway_s) || c.headway_s<w.headway_s ||
        !space::nonnegative(c.station) || std::abs(c.station-match.s)>space::eps ||
        !std::isfinite(c.lateral) || std::abs(c.lateral-match.lateral)>space::eps ||
        !std::isfinite(c.heading) || heading_error(c.heading,match.heading)>space::eps ||
        c.route_index!=match.index || (c.stop_before_s && !space::nonnegative(*c.stop_before_s)) ||
        c.speed_limit>cap_at(w,c,c.station)+space::eps ||
        (c.overtake && !w.allow_overtake) || (c.avoid && w.forbid_avoid))
        return {false,"inconsistent_constraints"};
    for (const auto& r:c.restrictions) {
        if (r.id.empty() || r.source.empty() || r.reason.empty() || r.release.empty() ||
            r.revision!=id.scene || r.since_ns>w.now_ns || r.expires_ns<=w.now_ns ||
            !space::nonnegative(r.first_s) || !space::nonnegative(r.last_s) ||
            r.first_s>r.last_s || (r.speed_limit && !space::nonnegative(*r.speed_limit)) ||
            (r.stop_s && (!space::nonnegative(*r.stop_s) || !c.stop_before_s ||
                          *r.stop_s<*c.stop_before_s)) ||
            (r.stop && !c.stop) || (r.no_borrow && (c.borrow_left || c.borrow_right)) ||
            (r.no_avoid && c.avoid) || (r.no_overtake && c.overtake) || (r.no_reverse && c.reverse))
            return {false,"inconsistent_rule:"+r.id};
    }
    auto expected=w.observations.objects;
    if (w.grid && !normalize_grid(*w.grid,id,w.now_ns,expected).ok) return {false,"grid_invalid"};
    std::sort(expected.begin(),expected.end(),[](const Object& a,const Object& b){return a.id<b.id;});
    if (expected.size()!=c.objects.size() ||
        !std::equal(expected.begin(),expected.end(),c.objects.begin(),same_object))
        return {false,"observation_substitution"};
    if (!space::positive(cfg.step_m) || cfg.step_m<0.02 || cfg.step_m>0.35 ||
        !space::positive(cfg.cruise_mps) || !space::positive(cfg.max_accel) ||
        !space::positive(cfg.max_jerk) || cfg.max_jerk>10. ||
        !space::positive(cfg.lateral_accel) || !space::positive(cfg.response_s) ||
        !space::positive(cfg.goal_tolerance_m) || cfg.goal_tolerance_m>0.15 ||
        !space::positive(cfg.lateral_moderate) || !space::positive(cfg.lateral_severe) ||
        cfg.lateral_moderate>=cfg.lateral_severe || !space::positive(cfg.heading_moderate) ||
        !space::positive(cfg.heading_severe) || cfg.heading_moderate>=cfg.heading_severe ||
        cfg.slow_ns<0 || cfg.efficient_slow_ns<0 || cfg.standstill_ns<0 ||
        !space::positive(cfg.speed_advantage_mps) || !space::positive(cfg.slow_mps) ||
        !space::positive(cfg.lane_change_m) || cfg.max_points<2 || cfg.max_points>1'000'000 ||
        !cfg.max_candidates || cfg.max_candidates>128 ||
        !std::all_of(cfg.weights.begin(),cfg.weights.end(),space::nonnegative))
        return {false,"invalid_motion_configuration"};
    return {true,"checked_problem"};
}

Object forecast(const World& w,const Object& obj,double seconds) {
    if (!obj.dynamic) return obj;
    Object x=obj;
    const auto* info=space::track(w,obj.id);
    const double t=seconds+double(w.now_ns-
        w.perception_stamp_ns.value_or(space::nanos(w.observations.header.stamp_ms)))/scene_second;
    double spread=0.;
    if (info && !info->forecast.empty()) {
        ForecastPoint prior{0.,obj.pose,0.};
        bool found=false;
        for (const auto& point:info->forecast) {
            if (point.t>=t && point.t>prior.t) {
                x.pose=corridor::interpolate(prior.pose,point.pose,(t-prior.t)/(point.t-prior.t));
                spread=std::max(prior.uncertainty_m,point.uncertainty_m);
                found=true;
                break;
            }
            prior=point;
        }
        if (!found) {
            // The observation begins at t=0. Beyond the supplied horizon
            // never consume simulator ground truth or assume the track left.
            x.pose=prior.pose;
            spread=prior.uncertainty_m+std::min(1.,std::max(0.,t-prior.t)*0.1);
        }
    } else {
        x.pose.x+=obj.vx*t;
        x.pose.y+=obj.vy*t;
        spread=std::min(velocity_spread_max,t*0.02);
    }
    if (info && info->kind==TrackKind::Pedestrian) spread+=pedestrian_spread;
    x.length+=2.*spread;
    x.width+=2.*spread;
    return x;
}
} // namespace motion_detail

namespace {
using namespace motion_detail;
// Sufficient certificate for all stations on a common-heading route.
// The sampled centre is a convex combination of neighbouring centres.
// Intersect their lateral bounds using the least width and most restrictive
// direction on the entire route. Uncertain or marginal points fall back to
// the full station projection, including on a single changed segment.
struct CommonStrip {
    double nx{},ny{},low{},high{},tol{};
    bool ready{};

    CommonStrip(const World& w,const Constraints& c,bool moving) {
        const auto& route=w.route.samples;
        const double yaw=route.front().pose.yaw;
        nx=-std::sin(wrap(yaw));
        ny= std::cos(wrap(yaw));
        const bool yard=w.road==RoadUse::OpenYard && w.yard_full_width;
        bool borrow_l=c.borrow_left && (!w.left_opposing || w.allow_opposing);
        bool borrow_r=c.borrow_right && (!w.right_opposing || w.allow_opposing);
        double left=space::inf,right=space::inf;
        double base_min=space::inf,base_max=-space::inf,scale=1.;
        for (const auto& q:route) {
            if (q.pose.yaw!=yaw) return;
            const double v=q.pose.x*nx+q.pose.y*ny;
            if (!std::isfinite(v)) return;
            base_min=std::min(base_min,v);
            base_max=std::max(base_max,v);
            left=std::min(left,q.left);
            right=std::min(right,q.right);
            borrow_l=borrow_l && (q.borrow_left || yard);
            borrow_r=borrow_r && (q.borrow_right || yard);
            scale=std::max({scale,std::abs(q.pose.x),std::abs(q.pose.y),q.left,q.right});
        }
        left-=c.margin_m;
        right-=c.margin_m;
        if (moving && !borrow_l) left=std::min(left,w.lane_left);
        if (moving && !borrow_r) right=std::min(right,w.lane_right);
        low=base_max-right;
        high=base_min+left;
        tol=128.*std::numeric_limits<double>::epsilon()*scale;
        ready=low<high && std::isfinite(low) && std::isfinite(high);
    }
    bool contains(const Pose& p) const {
        const double v=nx*p.x+ny*p.y;
        const double buffer=tol+128.*std::numeric_limits<double>::epsilon()*
                            (std::abs(p.x)+std::abs(p.y));
        return ready && v>low+buffer && v<high-buffer;
    }
};

Check body_at(const World& w,const Constraints& c,const BodySection& section,double s,
              const CommonStrip& strip,
              const std::vector<Object>& objects,double seconds,double pad,bool moving,double orange) {
    const auto& r=w.route;
    const bool yard=w.road==RoadUse::OpenYard && w.yard_full_width;
    const auto corners=outline(section);
    if (!strip.ready || !std::all_of(corners.begin(),corners.end(),
            [&](const auto& corner) { return strip.contains(corner); })) {
        const double offset=distance(section.pose,space::sample(r,s).pose);
        const auto base=near(r,section.pose,s,offset+0.5);
        for (const auto& corner:corners) {
            auto local=space::relative(section.pose,corner);
            const auto at=near(r,corner,base.s+local.x,std::abs(local.y)+0.8);
            const auto road=space::sample(r,at.s);
            if (at.lateral+c.margin_m>road.left+space::eps ||
                -at.lateral+c.margin_m>road.right+space::eps)
                return {false,"section_outside_road:"+section.id};
            if (!moving) continue;
            if (at.lateral>w.lane_left+space::eps &&
                (!c.borrow_left || (!road.borrow_left && !yard) ||
                 (w.left_opposing && !w.allow_opposing))) return {false,"left_not_permitted"};
            if (-at.lateral>w.lane_right+space::eps &&
                (!c.borrow_right || (!road.borrow_right && !yard) ||
                 (w.right_opposing && !w.allow_opposing))) return {false,"right_not_permitted"};
        }
    }
    if (objects.empty()) return {true,{}};
    const auto shape=space::box(section);
    for (const auto& o:objects) {
        // Static silhouettes have already been validated. A centre gap
        // larger than twice both bounding radii plus padding separates
        // them on at least one of the two orthogonal body axes.
        if (!o.dynamic) {
            const double bound=shape.length+shape.width+o.length+o.width+
                               2.*(std::max(c.margin_m,orange)+pad);
            if (std::abs(shape.pose.x-o.pose.x)>bound ||
                std::abs(shape.pose.y-o.pose.y)>bound) continue;
        }
        const auto projected=o.dynamic ? forecast(w,o,seconds) : Object{};
        const auto& target=o.dynamic ? projected : o;
        if (o.dynamic && !valid(target)) return {false,"invalid_target_projection:"+o.id};
        // An autonomous move against a measured static surface must
        // avoid the stop contour, including the nose swept through a bend.
        const double clearance=moving && !o.dynamic ? std::max(c.margin_m,orange) : c.margin_m;
        if (space::separation(shape,target)+space::eps<clearance+pad)
            return {false,"swept_conflict:"+section.id+":"+o.id};
    }
    return {true,{}};
}
Check sweep(const World& w,const Constraints& c,const MotionResult& m,
            const std::vector<Object>& objects,double orange) {
    auto sections=space::sections(w);
    double max_target_speed=0.;
    for (const auto& o:objects) {
        max_target_speed=std::max(max_target_speed,std::hypot(o.vx,o.vy));
        const auto* t=space::track(w,o.id);
        if (!t) continue;
        ForecastPoint last{0.,o.pose,0.};
        for (const auto& pt:t->forecast) {
            if (pt.t>last.t) max_target_speed=std::max(max_target_speed,
                distance(pt.pose,last.pose)/(pt.t-last.t));
            last=pt;
        }
    }
    if (!std::isfinite(max_target_speed) || max_target_speed>250.) return {false,"prediction_rate"};
    const CommonStrip strip(w,c,m.trajectory.behavior!=Behavior::Stop);
    double station=c.station;
    for (std::size_t i=0;i<m.timed.size();++i) {
        const auto& b=m.timed[i];
        const auto& a=i ? m.timed[i-1] : b;
        const auto delta=distance(a.pose,b.pose);
        const auto turn=heading_error(a.pose.yaw,b.pose.yaw);
        const auto dt=b.seconds-a.seconds;
        const double span=delta+turn*std::hypot(w.vehicle.front,w.vehicle.left)+dt*max_target_speed;
        if (!std::isfinite(span) || span>128.) return {false,"sweep_resolution"};
        const int steps=std::max(1,static_cast<int>(std::ceil(span/0.08)));
        for (int k=1;k<=steps;++k) {
            const double u=double(k)/steps;
            const auto pose=corridor::interpolate(a.pose,b.pose,u);
            const double seconds=a.seconds+u*dt;
            const auto at=near(w.route,pose,station,0.8);
            if (at.s+1e-4<station || (c.stop_before_s && at.s>*c.stop_before_s+space::eps))
                return {false,"stop_line_or_reverse"};
            station=at.s;
            if (w.profile && sections.size()>1 && delta>0.) {
                auto projected=project_parts(*w.profile,sections,pose,dt/steps);
                if (!projected.status.ok) return projected.status;
                sections=std::move(projected.parts);
            } else sections[0].pose=pose;
            for (const auto& part:sections) {
                // A half-step separation allowance covers the unsampled
                // relative translation and rotation between adjacent checks.
                auto ok=body_at(w,c,part,station,strip,objects,seconds,span/(2.*steps),
                                m.trajectory.behavior!=Behavior::Stop,orange);
                if (!ok.ok) return ok;
            }
        }
    }
    if (m.terminal_s && std::abs(station-*m.terminal_s)>0.15) return {false,"station_endpoint"};
    return {true,"sweep_checked"};
}
} // namespace

Check inspect(const World& w,const Constraints& c,const MotionResult& m,const MotionConfig& cfg) {
    using namespace motion_detail;
    if (auto v=problem(w,c,cfg); !v.ok) return v;
    const auto& out=m.trajectory;
    const auto& h=out.header;
    if (!space::live(w,h) || h.source!="lp" || h.instance!=w.permission.context.task ||
        h.sequence!=w.ego.header.sequence || h.stamp_ms!=w.now_ns/scene_ms ||
        h.expires_ms>c.header.expires_ms || !out.grant || out.grant!=w.permission.grant ||
        m.source_ns!=w.now_ns || m.expires_ns<=w.now_ns || m.expires_ns>c.expires_ns ||
        m.observation_sequence!=w.observations.header.sequence)
        return {false,"wrong_source_or_authority"};
    if (out.points.size()!=m.timed.size() || m.timed.size()<2 ||
        m.timed.size()>cfg.max_points || out.reason.empty() || !m.terminal_s ||
        !space::nonnegative(*m.terminal_s) || *m.terminal_s>w.route.samples.back().s+space::eps)
        return {false,"trajectory_shape"};
    const auto& first=m.timed.front();
    if (!same_pose(first.pose,w.ego.pose,0.01) || first.seconds!=0.)
        return {false,"trajectory_join"};
    const bool hold=out.behavior==Behavior::Stop;
    if (hold && (w.ego.speed>0.05 || m.timed.size()!=2))
        return {false,"premature_stationary_hold"};
    if (!hold && (!w.permission.move || w.permission.phase!=Phase::Running || w.stop_requested ||
        c.stop || out.behavior==Behavior::Invalid || first.speed<=0.))
        return {false,"no_motion_authority"};
    if (!hold && ((m.intent==Intent::Avoid && !c.avoid) ||
                  (m.intent==Intent::Overtake && !c.overtake)))
        return {false,"maneuver_prohibited"};
    const auto current=Protection{}.evaluate(w,cfg.protection);
    const auto& guard=m.protection;
    if (!current.valid || !guard.valid || !space::live(w,guard.header) ||
        guard.header.source!="protection" || guard.header.sequence!=h.sequence ||
        !space::nonnegative(guard.cap) || ((!hold) && (current.stop || guard.stop)))
        return {false,"safety_interlock"};
    if (!hold && w.occlusion && m.intent!=Intent::Creep) return {false,"sight_limit_ignored"};
    double length=0.;
    double s=c.station;
    const double max_k=curvature_limit(w.vehicle);
    for (std::size_t i=0;i<m.timed.size();++i) {
        const auto& p=m.timed[i];
        const auto& legacy=out.points[i];
        if (!valid(p.pose) || !space::nonnegative(p.seconds) || !space::nonnegative(p.speed) ||
            !std::isfinite(p.acceleration) || !std::isfinite(p.curvature) ||
            p.direction!=1 || !valid(legacy.pose) || legacy.speed!=p.speed)
            return {false,"nonfinite_or_wrong_direction"};
        Pose anchor=p.pose;
        if (hold && i==1) anchor=space::global(first.pose,{0.1,0.,0.});
        if (!same_pose(anchor,legacy.pose)) return {false,"execution_projection_mismatch"};
        if (hold && (!same_pose(first.pose,p.pose) || p.speed!=0. ||
                     p.acceleration!=0. || p.curvature!=0.)) return {false,"nonzero_hold"};
        const auto at=near(w.route,p.pose,s,1.);
        s=at.s;
        const double cap=std::min({cap_at(w,c,s),guard.cap,current.cap,cruise(cfg,w.vehicle)});
        if (p.speed>cap+space::eps || std::abs(p.curvature)>max_k+space::eps ||
            p.speed*p.speed*std::abs(p.curvature)>cfg.lateral_accel+space::eps)
            return {false,"speed_or_curvature_limit"};
        if (!i) {
            if (!hold && (p.speed>w.ego.speed+cfg.max_accel*cfg.response_s+space::eps ||
                p.speed<w.ego.speed-w.vehicle.brake_mps2*cfg.response_s-space::eps))
                return {false,"speed_join"};
            continue;
        }
        const auto& a=m.timed[i-1];
        const double dt=p.seconds-a.seconds;
        if (dt<=0.) return {false,"non_monotonic_time"};
        if (hold) continue;
        const auto d=distance(a.pose,p.pose);
        if (!(d>1e-7) || d>0.4 || std::abs(0.5*(a.speed+p.speed)*dt-d)>1e-5)
            return {false,"distance_time_mismatch"};
        const double k=wrap(p.pose.yaw-a.pose.yaw)/d;
        const double course=std::atan2(p.pose.y-a.pose.y,p.pose.x-a.pose.x);
        if (std::abs(k-p.curvature)>1e-5 ||
            heading_error(course,a.pose.yaw)>0.15 || heading_error(course,p.pose.yaw)>0.15)
            return {false,"direction_or_heading_jump"};
        const double accel=(p.speed-a.speed)/dt;
        if (std::abs(p.acceleration-accel)>1e-5 || accel>cfg.max_accel+space::eps ||
            accel< -w.vehicle.brake_mps2-space::eps) return {false,"acceleration_limit"};
        if (i>1 && std::abs(p.acceleration-a.acceleration)/dt>cfg.max_jerk+space::eps)
            return {false,"jerk_limit"};
        length+=d;
    }
    if (m.timed.back().speed!=0.) return {false,"no_stop_endpoint"};
    if (!hold && length+space::eps<braking_distance(w.ego.speed,w.vehicle.brake_mps2,0.))
        return {false,"insufficient_stop_distance"};
    if (!hold && *m.terminal_s>=w.route.samples.back().s-space::eps &&
        !same_pose(m.timed.back().pose,w.route.goal,0.15)) return {false,"goal_not_rejoined"};
    if (!hold && m.intent==Intent::Creep) {
        if (!w.occlusion || !w.occlusion->permitted || !w.occlusion->odometry_valid ||
            !space::nonnegative(m.travel_remaining) || !space::nonnegative(m.travel_used) ||
            m.travel_remaining+m.travel_used>w.occlusion->max_travel_m+space::eps ||
            length+space::eps<w.ego.speed*cfg.response_s ||
            length>m.travel_remaining+space::eps ||
            length+w.occlusion->reserve_m>w.occlusion->verified_space_m+space::eps)
            return {false,"creep_budget"};
        for (const auto& p:m.timed) if (p.speed>w.occlusion->max_speed_mps+space::eps)
            return {false,"creep_speed"};
    }
    if (m.retained.empty()) return sweep(w,c,m,c.objects,cfg.protection.side[1]);
    auto objects=c.objects;
    objects.reserve(objects.size()+m.retained.size());
    for (const auto& o:m.retained) {
        if (!valid(o) || o.dynamic) return {false,"invalid_retained_geometry"};
        objects.push_back(o);
    }
    return sweep(w,c,m,objects,cfg.protection.side[1]);
}
} // namespace p2::product
