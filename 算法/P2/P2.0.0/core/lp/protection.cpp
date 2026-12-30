#include "checks.hpp"

namespace p2::product {
namespace {
using Limits = std::array<double,3>;
bool valid_layers(const Limits& bands) {
    return space::positive(bands[0]) && bands[0] >= corridor::clearance &&
           space::positive(bands[1]) && space::positive(bands[2]) &&
           bands[1] > bands[0] && bands[2] > bands[1];
}
double wedge(const Pose& a, const Pose& b, const Pose& p) {
    return (b.x-a.x)*(p.y-a.y)-(b.y-a.y)*(p.x-a.x);
}
bool convex(const ProtectionShape& shape) {
    const auto& points=shape.polygon;
    if (points.size()<3 || points.size()>128 || !space::nonnegative(shape.cap) ||
        shape.zone==ProtectionZone::Green) return false;
    int sign=0;
    for (std::size_t i=0; i<points.size(); ++i) {
        const auto& a=points[i];
        const auto& b=points[(i+1)%points.size()];
        if (!valid(a) || distance(a,b)<space::eps) return false;
        for (const auto& p:points) {
            const double cross=wedge(a,b,p);
            if (std::abs(cross)<space::eps) continue;
            const int turn=cross>0 ? 1 : -1;
            if (sign && sign!=turn) return false;
            sign=turn;
        }
    }
    return sign!=0;
}
bool overlaps(const std::vector<Pose>& polygon,const Object& local) {
    auto apart=[&](double yaw) {
        const double x=std::cos(yaw),y=std::sin(yaw);
        double lo=space::inf,hi=-space::inf;
        for (const auto& p:polygon) {
            const double v=p.x*x+p.y*y;
            lo=std::min(lo,v); hi=std::max(hi,v);
        }
        const double center=local.pose.x*x+local.pose.y*y;
        const double half=space::projection_half(local,yaw);
        return center-half>hi || center+half<lo;
    };
    if (apart(local.pose.yaw) || apart(local.pose.yaw+1.5707963267948966)) return false;
    for (std::size_t i=0; i<polygon.size(); ++i) {
        const auto& a=polygon[i];
        const auto& b=polygon[(i+1)%polygon.size()];
        if (apart(std::atan2(b.y-a.y,b.x-a.x)+1.5707963267948966)) return false;
    }
    return true;
}
ProtectionEvent assess(const World& w, const BodySection& section,
                       const Object& obj, const ProtectionConfig& cfg) {
    const auto& v=section.footprint;
    const auto local=space::relative(section.pose,obj.pose);
    const auto hx=space::projection_half(obj,section.pose.yaw);
    const auto hy=space::projection_half(obj,section.pose.yaw+1.5707963267948966);
    const bool ahead=local.x>=0.;
    const double gap_x=(ahead ? local.x-v.front : -local.x-v.rear)-hx;
    const double gap_y=(local.y>=0 ? local.y-v.left : -local.y-v.right)-hy;
    const auto& longitudinal=ahead ? cfg.front : cfg.rear;
    const double vx=obj.vx*std::cos(section.pose.yaw)+obj.vy*std::sin(section.pose.yaw);
    const double closing=std::max(0.,(w.direction*w.ego.speed-vx)*(ahead?1.:-1.));
    const double reserve=motion_detail::braking_distance(closing,w.vehicle.brake_mps2,0.20);
    const double extra=std::max(0.,w.reserve_m-corridor::clearance);
    const double x=std::max(0.,gap_x)-extra;
    const double y=std::max(0.,gap_y)-extra;
    ProtectionEvent hit{section.id,obj.id,std::max(gap_x,gap_y),w.vehicle.max_speed,
                        ProtectionZone::Green,false};
    auto inside=[&](std::size_t i) {
        return x<=longitudinal[i]+reserve && y<=cfg.side[i];
    };
    if (inside(0)) hit.zone=ProtectionZone::Red;
    else if (inside(1)) hit.zone=ProtectionZone::Orange;
    else if (inside(2)) {
        hit.zone=ProtectionZone::Yellow;
        const double fx=(x-reserve-longitudinal[1])/(longitudinal[2]-longitudinal[1]);
        const double fy=(y-cfg.side[1])/(cfg.side[2]-cfg.side[1]);
        hit.cap=w.vehicle.max_speed*std::clamp(std::max(fx,fy),0.,1.);
    }
    const auto* track=space::track(w,obj.id);
    for (const auto& shape:cfg.additional) {
        if ((!shape.section.empty() && shape.section!=section.id) ||
            (shape.kind!=TrackKind::Unknown && track && track->kind!=TrackKind::Unknown &&
             track->kind!=shape.kind)) continue;
        Object local_box=obj; local_box.pose=local;
        if (!overlaps(shape.polygon,local_box)) continue;
        hit.zone=std::max(hit.zone,shape.zone);
        hit.cap=std::min(hit.cap,shape.cap);
    }
    if (hit.zone>=ProtectionZone::Orange) hit.cap=0.;
    return hit;
}
} // namespace

double motion_detail::preview_protection(const World& w,const BodySection& at,
                                         const Object& obj,const ProtectionConfig& cfg) {
    return assess(w,at,obj,cfg).cap;
}

ProtectionState Protection::evaluate(const World& w, const ProtectionConfig& config) {
    ProtectionState result;
    result.header=w.ego.header;
    result.header.source="protection";
    result.header.expires_ms=std::min(w.ego.header.expires_ms,w.observations.header.expires_ms);
    auto unknown=[&](const std::string& reason) {
        result.reason=reason;
        result.stop=result.emergency=true;
        result.cap=0.;
        for (auto& entry:latches_) entry.second.clear_since.reset();
        return result;
    };
    if (!valid_layers(config.front) || !valid_layers(config.rear) || !valid_layers(config.side) ||
        config.exit_ns<=0 ||
        !std::all_of(config.additional.begin(),config.additional.end(),convex))
        return unknown("invalid_protection_envelope");
    if (w.localization_invalid || !valid(w.vehicle) || !w.ego.measured || !valid(w.ego.pose) ||
        !space::recent(w,w.ego.header,w.ego_stamp_ns) || !space::nonnegative(w.ego.speed) ||
        !space::recent(w,w.observations.header,w.perception_stamp_ns) || !w.observations.complete ||
        !corridor::objects_valid(w.observations.objects) || !space::nonnegative(w.reserve_m) ||
        w.reserve_m<corridor::clearance || (w.direction!=1 && w.direction!=-1))
        return unknown("protection_input_invalid");
    const auto& current=w.observations.header;
    if (previous_.sequence && (previous_.context.ego!=current.context.ego ||
        previous_.context.epoch>current.context.epoch ||
        (previous_.context==current.context && !space::advanced(current,previous_))))
        return unknown("protection_sequence");
    if (previous_.context.epoch!=current.context.epoch) latches_.clear();
    if (w.profile) {
        if (!w.body) return unknown("protection_body_missing");
        auto body=*w.body;
        body.observed=space::sections(w);
        if (!body_check(*w.profile,body,w.permission.context,w.now_ns).ok)
            return unknown("protection_body_invalid");
    } else if (!w.sections.empty() || w.body) return unknown("protection_profile_missing");
    const auto parts=space::sections(w);
    std::vector<Object> objects=w.observations.objects;
    if (w.grid || w.grid_required) {
        if (!w.grid || !space::recent(w,w.grid->header) ||
            !normalize_grid(*w.grid,w.permission.context,w.now_ns,objects).ok)
            return unknown("protection_grid_missing");
        result.header.expires_ms=std::min(result.header.expires_ms,w.grid->header.expires_ms);
    }
    std::map<std::pair<std::string,std::string>,ProtectionEvent> hits;
    for (const auto& part:parts) {
        for (const auto& obj:objects) {
            const auto hit=assess(w,part,obj,config);
            const auto key=std::make_pair(part.id,obj.id);
            hits[key]=hit;
            if (hit.zone<ProtectionZone::Orange) continue;
            auto& latch=latches_[key];
            latch.clear_since.reset();
            if (hit.zone>=latch.hit.zone) latch.hit=hit;
            latch.stopped=space::measured_stop(w);
        }
    }
    // A vanishing, renamed or occluded target cannot prove exit. The
    // physical stop receipt and the full exit interval are both required.
    for (auto it=latches_.begin(); it!=latches_.end();) {
        auto& latch=it->second;
        const auto seen=hits.find(it->first);
        const bool measured=space::measured_stop(w);
        if (measured) latch.stopped=true;
        const auto* t=space::track(w,it->first.second);
        const bool exited=(seen!=hits.end() && seen->second.zone<ProtectionZone::Orange &&
            seen->second.gap>latch.hit.gap+space::eps && !(t && t->occluded)) || (seen==hits.end() && w.confirmed_departures.count(it->first.second));
        if (!exited || !measured) latch.clear_since.reset();
        else if (!latch.clear_since) latch.clear_since=w.now_ns;
        if (latch.stopped && latch.clear_since && w.now_ns-*latch.clear_since>=config.exit_ns) {
            it=latches_.erase(it);
            continue;
        }
        latch.hit.clearing=exited;
        hits[it->first]=latch.hit;
        ++it;
    }
    result.cap=w.vehicle.max_speed;
    for (const auto& entry:hits) {
        const auto& hit=entry.second;
        result.zone=std::max(result.zone,hit.zone);
        result.cap=std::min(result.cap,hit.cap);
        if (hit.zone!=ProtectionZone::Green) result.events.push_back(hit);
    }
    result.valid=true;
    result.emergency=result.zone==ProtectionZone::Red;
    result.stop=result.zone>=ProtectionZone::Orange || result.cap==0.;
    result.reason=result.emergency ? "red_intrusion" : result.stop ? "orange_intrusion" :
        result.zone==ProtectionZone::Yellow ? "yellow_clearance" : "clear";
    previous_=current;
    return result;
}
} // namespace p2::product
