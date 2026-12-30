#include <p2/validator.hpp>

#include "../ld/route_detail.hpp"

namespace p2 {
namespace {
constexpr double epsilon = 1e-7;

struct Vector {
    double x, y;
    double dot(Vector b) const { return x * b.x + y * b.y; }
    Vector normal() const { return {-y, x}; }
};

struct Rectangle {
    Vector center, axis;
    double half_length, half_width;
    double radius(Vector direction) const {
        return half_length * std::abs(axis.dot(direction)) +
               half_width * std::abs(axis.normal().dot(direction));
    }
};

Rectangle footprint(const Pose& p, const Vehicle& v) {
    const double a = (v.front - v.rear) / 2., b = (v.left - v.right) / 2.;
    const Vector u{std::cos(p.yaw), std::sin(p.yaw)};
    return {{p.x + a * u.x - b * u.y, p.y + a * u.y + b * u.x}, u,
            (v.front + v.rear) / 2., (v.left + v.right) / 2.};
}

// Separating axes for two oriented rectangles. Project the object's entire
// current-velocity sweep. This deliberately allows no timing-based dash
// through a crossing or extrapolation from hidden simulator truth.
bool separated(const Rectangle& car, const Object& o, double margin, double seconds) {
    const Vector motion{o.vx * seconds / 2., o.vy * seconds / 2.};
    const Rectangle obj{{o.pose.x + motion.x, o.pose.y + motion.y},
                         {std::cos(o.pose.yaw), std::sin(o.pose.yaw)}, o.length / 2., o.width / 2.};
    const Vector delta{obj.center.x - car.center.x, obj.center.y - car.center.y};
    for (const auto axis : {car.axis, car.axis.normal(), obj.axis, obj.axis.normal()}) {
        const double gap = std::abs(delta.dot(axis)) - car.radius(axis) - obj.radius(axis) -
                           std::abs(motion.dot(axis));
        if (gap >= margin) return true;
    }
    return false;
}

corridor::Match local_match(const RoutePlan& r, const Pose& p,
                            const corridor::Match& prior, double reach) {
    std::size_t start = prior.index, finish = start + 1;
    while (start > 0 && r.samples[start].s > prior.s - reach) --start;
    while (finish + 1 < r.samples.size() && r.samples[finish].s < prior.s + reach) ++finish;
    return corridor::project(r, p, start, finish);
}

// Cover each half of a segment by inflating its midpoint box by the maximum
// translation and rotation of any vehicle corner. Include every occupied
// station's bounds so a short restriction between samples cannot be skipped.
Check swept(const Pose& pose, const Vehicle& v, const RoutePlan& r, const SceneConstraints& scene,
            const corridor::Match& station, double inflation, double horizon) {
    const auto car = footprint(pose, v);
    for (const auto& obj : scene.objects) {
        if (!separated(car, obj, corridor::clearance + inflation, horizon))
            return {false, "object_conflict:" + obj.id};
    }
    const double reach = std::max(v.front, v.rear) + std::max(v.left, v.right) + 0.5;
    double low = station.s, high = station.s;
    double left = 0., right = 0.;
    std::size_t first = station.index;
    for (double x : {-car.half_length, car.half_length}) {
        for (double y : {-car.half_width, car.half_width}) {
            const Pose corner{car.center.x + car.axis.x * x - car.axis.y * y,
                              car.center.y + car.axis.y * x + car.axis.x * y, pose.yaw};
            const auto match = local_match(r, corner, station, reach);
            first = std::min(first, match.index);
            low = std::min(low, match.s);
            high = std::max(high, match.s);
            left = std::max(left, match.lateral);
            right = std::max(right, -match.lateral);
        }
    }
    // Include the two side midpoints on a curve as well as corner extrema.
    left = std::max(left, station.lateral + v.left);
    right = std::max(right, -station.lateral + v.right);
    while (first > 0 && r.samples[first].s > low - inflation) --first;
    for (std::size_t i = first; i < r.samples.size() && r.samples[i].s <= high + inflation; ++i) {
        const auto& p = r.samples[i];
        if (left + inflation > p.left || right + inflation > p.right)
            return {false, "road_boundary:" + p.edge};
        if (station.lateral > 0.16 && !p.borrow_left)
            return {false, "left_not_authorized:" + p.edge};
    }
    return {true, {}};
}

Check snapshot(const Trajectory& t, const Ego& e, const Vehicle& v, const RoutePlan& r,
               const SceneConstraints& scene, const Permission& permit, Millis now) {
    const auto& id = permit.context;
    const auto route = corridor::inspect(r, id, now);
    if (!route.ready) return {false, route.reason};
    if (!corridor::measured(e, v, id, now)) return {false, "vehicle_invalid"};
    if (!corridor::source(scene.header, id, "ld", now) ||
        !corridor::source(t.header, id, "lp", now)) return {false, "invalid_source_or_time"};
    if (e.header.sequence != t.header.sequence || e.header.sequence != scene.header.sequence ||
        e.header.stamp_ms > scene.header.stamp_ms || scene.header.stamp_ms > t.header.stamp_ms ||
        t.header.expires_ms > std::min({r.header.expires_ms, scene.header.expires_ms, e.header.expires_ms}))
        return {false, "snapshot_mismatch"};
    if (!permit.grant || t.grant != permit.grant || (permit.move && permit.phase != Phase::Running))
        return {false, "grant_mismatch"};
    if (!std::isfinite(scene.speed_limit) || scene.speed_limit < 0 ||
        !corridor::objects_valid(scene.objects)) return {false, "invalid_scene"};
    if (scene.stop_before_s && (!std::isfinite(*scene.stop_before_s) ||
        *scene.stop_before_s < 0. || *scene.stop_before_s > r.samples.back().s))
        return {false, "invalid_stop_station"};
    if (t.points.size() < 2 || t.reason.empty()) return {false, "empty_trajectory"};
    for (const auto& point : t.points) {
        if (!valid(point.pose) || !std::isfinite(point.speed) || point.speed < 0 ||
            point.speed > v.max_speed || point.speed > scene.speed_limit)
            return {false, "invalid_point_or_speed"};
    }
    if (t.behavior == Behavior::Stop) {
        for (const auto& p : t.points)
            if (p.speed != 0.) return {false, "nonzero_hold"};
        if (distance(t.points.front().pose, e.pose) > 0.01) return {false, "stop_pose_mismatch"};
        if (t.reason == "goal_hold" && (!permit.move || scene.stop || scene.stop_before_s || !scene.speed_limit ||
            distance(e.pose, r.goal) > 0.12 ||
            std::abs(wrap(e.pose.yaw - r.goal.yaw)) > corridor::goal_angle))
            return {false, "false_goal_hold"};
    } else {
        if (!permit.move || scene.stop || !scene.speed_limit) return {false, "motion_prohibited"};
        if (t.behavior != Behavior::Follow && t.behavior != Behavior::AvoidLeft)
            return {false, "unsupported_behavior"};
        if (t.points.front().speed == 0.) return {false, "empty_motion"};
    }
    return {true, {}};
}

Check extension(const Trajectory& t, const Pose& goal, std::size_t first) {
    double last = 0.;
    for (std::size_t i = first; i < t.points.size(); ++i) {
        const auto& p = t.points[i];
        const double dx = p.pose.x - goal.x, dy = p.pose.y - goal.y;
        const double along = dx * std::cos(goal.yaw) + dy * std::sin(goal.yaw);
        const double lateral = dy * std::cos(goal.yaw) - dx * std::sin(goal.yaw);
        if (p.speed != 0. || std::abs(wrap(p.pose.yaw - goal.yaw)) > epsilon ||
            std::abs(lateral) > epsilon || along <= last || along > 1. + epsilon)
            return {false, "unsafe_extension"};
        last = along;
    }
    return {true, "validated"};
}
} // namespace

Check validate(const Trajectory& t, const Ego& e, const Vehicle& v, const RoutePlan& r,
               const SceneConstraints& scene, const Permission& permit, Millis now) {
    auto check = snapshot(t, e, v, r, scene, permit, now);
    if (!check.ok) return check;
    auto station = corridor::project(r, e.pose);
    const auto& path = t.points;
    const double braking = e.speed * e.speed / (2. * v.brake_mps2);
    const auto boundary = scene.stop_before_s;
    if (boundary && station.s + braking > *boundary + epsilon)
        return {false, "insufficient_stopping_distance"};
    if (t.behavior == Behavior::Stop) {
        // A requested stop is not proof of standstill. Check the forward
        // braking distance separately, and let C1 report measured standstill.
        if (t.reason == "goal_hold") {
            const Pose end{e.pose.x + std::cos(e.pose.yaw) * braking,
                           e.pose.y + std::sin(e.pose.yaw) * braking, e.pose.yaw};
            const double past = (end.x - r.goal.x) * std::cos(r.goal.yaw) +
                                (end.y - r.goal.y) * std::sin(r.goal.yaw);
            if (distance(end, r.goal) > 0.12 || past > 0.08)
                return {false, "goal_braking_overshoot"};
        }
        Pose centre = e.pose;
        centre.x += std::cos(centre.yaw) * braking / 2.;
        centre.y += std::sin(centre.yaw) * braking / 2.;
        return swept(centre, v, r, scene, station, braking / 2., e.speed / v.brake_mps2);
    }
    if (boundary && (path.front().speed >= e.speed || e.speed <= 0.01 ||
        *boundary - station.s < 0.5 + e.speed * 0.25 +
            e.speed * e.speed / (2. * std::min(0.35, v.brake_mps2))))
        return {false, "controlled_stop_not_feasible"};
    const auto& first = path.front().pose;
    if (distance(e.pose, first) > 0.45 || std::abs(wrap(first.yaw - e.pose.yaw)) > 0.35)
        return {false, "tracking_discontinuity"};
    check = swept(e.pose, v, r, scene, station, 0., 5.);
    if (!check.ok) return check;
    const double radius = std::hypot(std::max(v.front, v.rear), std::max(v.left, v.right));
    const double curvature = std::tan(v.steer_limit_rad) / v.wheelbase;
    double length = 0.;
    for (std::size_t i = 1; i < path.size(); ++i) {
        const auto& a = path[i - 1];
        const auto& b = path[i];
        const double ds = distance(a.pose, b.pose);
        const double turn = std::abs(wrap(a.pose.yaw - b.pose.yaw));
        const double tangent = std::atan2(b.pose.y - a.pose.y, b.pose.x - a.pose.x);
        if (ds < 1e-5 || ds > 0.30 || std::abs(wrap(a.pose.yaw - tangent)) > 0.15 ||
            std::abs(wrap(b.pose.yaw - tangent)) > 0.15)
            return {false, "discontinuity_or_reverse"};
        if (turn > ds * curvature + epsilon ||
            turn * std::max(a.speed * a.speed, b.speed * b.speed) > ds + epsilon)
            return {false, "curvature_or_lateral_acceleration"};
        if (std::abs(a.speed * a.speed - b.speed * b.speed) > 2. * v.brake_mps2 * ds + epsilon)
            return {false, "longitudinal_acceleration"};

        length += ds;
        const auto mid = corridor::interpolate(a.pose, b.pose, 0.5);
        const auto match = local_match(r, mid, station, 1.);
        if (match.s + 0.01 < station.s || match.s - station.s > 0.5 ||
            std::abs(wrap(mid.yaw - match.heading)) > 0.65)
            return {false, "direction_or_progress"};
        if (match.lateral < -0.16 || (match.lateral > 0.16 && t.behavior != Behavior::AvoidLeft))
            return {false, "unauthorized_offset"};
        for (std::size_t j = station.index; j <= match.index; ++j)
            if (std::max(a.speed, b.speed) > r.samples[j].speed_limit)
                return {false, "route_speed_limit"};
        station = match;
        check = swept(mid, v, r, scene, station, 0.5 * (ds + radius * turn), 5.);
        if (!check.ok) return check;
        if (boundary) {
            if (b.speed > a.speed || match.s > *boundary + epsilon)
                return {false, "stop_constraint_violated"};
            if (i + 1 == path.size()) {
                const auto end = local_match(r, b.pose, station, 1.);
                if (b.speed != 0. || end.s > *boundary + epsilon || length + epsilon < braking)
                    return {false, "invalid_stop_endpoint"};
                return {true, "validated_stop_approach"};
            }
        } else if (distance(b.pose, r.goal) <= epsilon) {
            if (b.speed > 0. || std::abs(wrap(b.pose.yaw - r.goal.yaw)) > epsilon ||
                length + epsilon < braking) return {false, "cannot_stop_at_goal"};
            return extension(t, r.goal, i + 1);
        }
        if (b.speed == 0.) return {false, "interior_zero_speed"};
    }
    return {false, "incomplete_return_to_goal"};
}
} // namespace p2
