#include <p2/vehicle.hpp>
#include <algorithm>
#include <cmath>
#include <set>
#include <tuple>

namespace p2::product {
namespace {
Check fail(const char* reason) { return {false,reason}; }
constexpr double pi = 3.14159265358979323846;
constexpr double epsilon = 1.e-7;
bool nonnegative(double x) { return std::isfinite(x) && x >= 0; }
auto geometry(const Vehicle& x) {
    return std::tie(x.front,x.rear,x.left,x.right,x.wheelbase,x.steer_limit_rad,x.max_speed,x.brake_mps2);
}
Pose shift(const Pose& p, double x, double y = 0) {
    return {p.x + x*std::cos(p.yaw) - y*std::sin(p.yaw),
            p.y + x*std::sin(p.yaw) + y*std::cos(p.yaw),p.yaw};
}
Check aligned(const VehicleProfile& profile,const std::vector<BodySection>& sections) {
    if (sections.size() != profile.parts.size()) return fail("section_count");
    for (std::size_t i=0;i<sections.size();++i) {
        const auto& s=sections[i];
        const auto& part=profile.parts[i];
        if (s.id!=part.id || !valid(s.pose) || !std::isfinite(s.articulation_rad) ||
            geometry(s.footprint)!=geometry(part.shape)) return fail("section_mismatch");
        if (i==0) {
            if (std::abs(s.articulation_rad)>epsilon) return fail("tractor_angle");
            continue;
        }
        const auto& parent=sections[i-1].pose;
        const auto& h=part.hitch;
        if (std::abs(s.articulation_rad)>h.angle_limit_rad ||
            std::abs(wrap(parent.yaw - s.pose.yaw) - s.articulation_rad)>epsilon)
            return fail("hitch_angle");
        const auto pin=shift(parent,-h.parent_to_pin);
        const auto follower=shift(s.pose,h.pin_to_axle);
        if (!valid(pin) || !valid(follower) || distance(pin,follower)>profile.pin_tolerance_m)
            return fail("hitch_position");
    }
    return {true,{}};
}
} // namespace

Check profile_check(const VehicleProfile& v) {
    if (v.model.empty() || !v.revision || v.parts.empty() ||
        !nonnegative(v.pin_tolerance_m) || v.pin_tolerance_m>0.05) return fail("missing_geometry");
    switch (v.chassis) {
    case Chassis::Train:
        if (v.parts.size()<2) return fail("trailer_missing");
        break;
    case Chassis::Tractor: case Chassis::Forklift: case Chassis::Flatbed:
        if (v.parts.size()!=1) return fail("unexpected_section");
        break;
    default: return fail("unknown_chassis");
    }
    switch (v.drive) {
    case Drive::Ackermann: case Drive::Differential: case Drive::Omni: break;
    default: return fail("unknown_kinematics");
    }
    std::set<std::string> ids;
    for (std::size_t i=0;i<v.parts.size();++i) {
        const auto& part=v.parts[i];
        if (part.id.empty() || !ids.insert(part.id).second || !valid(part.shape) ||
            !nonnegative(part.payload_kg) || !nonnegative(part.rated_kg) || part.payload_kg>part.rated_kg)
            return fail("part_geometry_or_load");
        if (!i) continue;
        const auto& h=part.hitch;
        if (!nonnegative(h.parent_to_pin) || !(h.pin_to_axle>0) || !std::isfinite(h.pin_to_axle) ||
            !(h.angle_limit_rad>0 && h.angle_limit_rad<pi) ||
            !(h.angle_rate_limit>0) || !std::isfinite(h.angle_rate_limit)) return fail("hitch_limits");
    }
    return {true,{}};
}

Check body_check(const VehicleProfile& v,const BodyState& state,const Context& ctx,TimeNs now) {
    if (const auto check=profile_check(v); !check.ok) return check;
    if (!valid(ctx) || state.context!=ctx || ctx.vehicle!=v.revision || !state.measured ||
        state.source_ns<0 || now<state.source_ns || now>=state.expires_ns) return fail("body_missing_or_stale");
    if (state.locked.size()+1!=v.parts.size() ||
        !std::all_of(state.locked.begin(),state.locked.end(),[](bool lock){return lock;}))
        return fail("coupling_unknown_or_unlocked");
    if (state.payload_kg.size()!=v.parts.size()) return fail("load_unobserved");
    for (std::size_t i=0;i<v.parts.size();++i)
        if (v.parts[i].payload_kg!=state.payload_kg[i]) return fail("payload_changed");
    return aligned(v,state.observed);
}

Check c1_capability(const VehicleProfile& v,bool reverse,bool operation,bool spin) {
    if (const auto check=profile_check(v); !check.ok) return check;
    if (v.chassis!=Chassis::Tractor || v.drive!=Drive::Ackermann || v.model!="T100")
        return fail("c1_unverified_combination");
    if (reverse || operation || spin) return fail("c1_forward_navigation_only");
    return {true,{}};
}

std::array<Pose,4> outline(const BodySection& s) {
    const auto& b=s.footprint;
    return {shift(s.pose,b.front,b.left),shift(s.pose,b.front,-b.right),
            shift(s.pose,-b.rear,-b.right),shift(s.pose,-b.rear,b.left)};
}

Projection project_parts(const VehicleProfile& v,const std::vector<BodySection>& parts,
                         const Pose& next,double dt) {
    if (auto check=profile_check(v); !check.ok) return {check,{}};
    if (auto check=aligned(v,parts); !check.ok) return {check,{}};
    if (!valid(next) || !std::isfinite(dt) || dt<=0) return {fail("invalid_prediction_step"),{}};
    if (v.drive!=Drive::Ackermann) return {fail("unsupported_projection_model"),{}};
    auto out=parts;
    out[0].pose=next;
    for (std::size_t i=1;i<out.size();++i) {
        const auto& h=v.parts[i].hitch;
        const auto a=shift(parts[i-1].pose,-h.parent_to_pin);
        const auto b=shift(out[i-1].pose,-h.parent_to_pin);
        const double yaw=parts[i].pose.yaw;
        const double forward=(b.x-a.x)*std::cos(yaw)+(b.y-a.y)*std::sin(yaw);
        const double lateral=-(b.x-a.x)*std::sin(yaw)+(b.y-a.y)*std::cos(yaw);
        // No lateral slip at the trailer axle in the midpoint orientation.
        // For a long step the articulated branch is ambiguous. Require subdivision.
        if (distance(a,b)>=h.pin_to_axle) return {fail("subdivide_hitch_step"),{}};
        const double delta=2*std::atan2(lateral,2*h.pin_to_axle+forward);
        out[i].pose=shift(Pose{b.x,b.y,wrap(yaw+delta)},-h.pin_to_axle);
        out[i].articulation_rad=wrap(out[i-1].pose.yaw-out[i].pose.yaw);
        if (std::abs(out[i].articulation_rad-parts[i].articulation_rad)/dt > h.angle_rate_limit+epsilon)
            return {fail("articulation_rate"),{}};
    }
    for (std::size_t i=0;i<parts.size();++i) {
        const auto& a=parts[i].pose;
        const auto& b=out[i].pose;
        const double travel=distance(a,b);
        const double direction=(b.x-a.x)*std::cos(a.yaw)+(b.y-a.y)*std::sin(a.yaw);
        if (!v.reverse && direction < -epsilon) return {fail("reverse_not_authorized"),{}};
        if (travel/dt>parts[i].footprint.max_speed+epsilon) return {fail("section_speed"),{}};
        if (i==0) {
            const auto& f=parts.front().footprint;
            const double yaw_delta=wrap(b.yaw-a.yaw);
            const double k=std::tan(f.steer_limit_rad)/f.wheelbase;
            const double mid=a.yaw+yaw_delta/2;
            if (2*std::abs(std::sin(yaw_delta/2))>k*travel+epsilon ||
                std::abs((b.y-a.y)*std::cos(mid)-(b.x-a.x)*std::sin(mid))>v.pin_tolerance_m+epsilon)
                return {fail("head_kinematics"),{}};
        }
    }
    if (auto check=aligned(v,out); !check.ok) return {check,{}};
    return {{true,{}},std::move(out)};
}
} // namespace p2::product
