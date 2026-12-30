#pragma once
#include <p2/inspector.hpp>
#include "../ld/space.hpp"

namespace p2::product::motion_detail {
Check problem(const World&, const Constraints&, const MotionConfig&);
double preview_protection(const World&, const BodySection&, const Object&, const ProtectionConfig&);
inline constexpr double velocity_spread_max=0.5, pedestrian_spread=0.15;
Object forecast(const World&, const Object&, double seconds);
bool same_object(const Object&, const Object&);
inline double cruise(const MotionConfig& cfg, const Vehicle& v) {
    return std::min(v.max_speed, cfg.cruise_mps);
}
inline double acceleration(const MotionConfig& cfg) {
    switch (cfg.style) {
    case DrivingStyle::Smooth: return 0.55*cfg.max_accel;
    case DrivingStyle::Standard: return 0.8*cfg.max_accel;
    case DrivingStyle::Efficient: return cfg.max_accel;
    }
    return 0.;
}
inline double curvature_limit(const Vehicle& v) {
    return std::tan(v.steer_limit_rad) / v.wheelbase;
}
inline double braking_distance(double v, double b, double response) {
    return v*response + v*v/(2.*b);
}
inline double stop_speed(double d, double b, double response) {
    return d <= 0 ? 0. : std::sqrt((response*b)*(response*b) + 2.*b*d) - response*b;
}
inline double heading_error(double a, double b) {
    return std::abs(wrap(a-b));
}
inline corridor::Match near(const RoutePlan& r, const Pose& p, double hint, double metres) {
    const auto first = space::upstream(r, std::max(0.,hint-metres));
    const auto last = space::upstream(r, std::min(r.samples.back().s,hint+metres))+1;
    return corridor::project(r,p,first,last);
}
inline bool same_pose(const Pose& a, const Pose& b, double tolerance = space::eps) {
    return distance(a,b) <= tolerance && heading_error(a.yaw,b.yaw) <= tolerance;
}
} // namespace p2::product::motion_detail
