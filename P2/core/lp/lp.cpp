#include <p2/lp.hpp>
#include <p2/validator.hpp>

#include "../ld/route_detail.hpp"

namespace p2 {
namespace {
constexpr double ramp = 12.;           // m, lateral transition
constexpr double hold_buffer = 1.6;    // m, both ends of the static obstacle
constexpr double spacing = 0.18;       // m, independent of GP point count
constexpr double max_cruise = 1.2;     // m/s, headroom for the external speed controller
constexpr double hold_radius = 0.08;   // m, inside C1's destination tolerance

struct Excursion {
    double start{}, finish{}, offset{};
};

Excursion bypass(const Object& o, const RoutePlan& r, const Vehicle& v) {
    const auto b = corridor::box(o, corridor::project(r, o.pose));
    return {b.s - b.along - v.front - hold_buffer - ramp,
            b.s + b.along + v.rear + hold_buffer + ramp,
            b.lateral + b.across + v.right + corridor::separation};
}

double blend(double t) {
    t = std::clamp(t, 0., 1.);
    return t * t * t * (10. + t * (-15. + t * 6.));
}

Pose sample(const RoutePlan& r, const Excursion& pass, double s, std::size_t& index) {
    const auto& path = r.samples;
    while (index + 2 < path.size() && path[index + 1].s <= s) ++index;
    const auto& a = path[index];
    const auto& b = path[index + 1];
    Pose p = corridor::interpolate(a.pose, b.pose, (s - a.s) / (b.s - a.s));
    if (pass.offset > 0 && s > pass.start && s < pass.finish) {
        const double u = (s - pass.start) / ramp;
        const double w = (pass.finish - s) / ramp;
        const double t = std::min({u, w, 1.});
        const double d = pass.offset * blend(t);
        // The MVP bypass is restricted to a straight corridor. A zero-slope
        // and zero-curvature join at each end keeps the manoeuvre continuous.
        const double slope = (u < w ? 1. : -1.) * pass.offset * 30. * t * t *
                             (1. - t) * (1. - t) / ramp;
        p.x -= std::sin(p.yaw) * d;
        p.y += std::cos(p.yaw) * d;
        p.yaw = wrap(p.yaw + std::atan(slope));
    }
    const double term = blend(1. - (path.back().s - s) / 4.);
    p.x += term * (r.goal.x - path.back().pose.x);
    p.y += term * (r.goal.y - path.back().pose.y);
    p.yaw = wrap(p.yaw + term * wrap(r.goal.yaw - path.back().pose.yaw));
    return p;
}

void assign_speeds(std::vector<Point>& path, const Vehicle& v, double limit) {
    // Arc length on the actual path matters on a bypass. A positive approach
    // target keeps the PI controller alive until the measured goal guard
    // requests a hold. The goal itself and every extension point are zero.
    double remaining = 0;
    for (std::size_t i = path.size() - 1; i > 0; --i) {
        remaining += distance(path[i].pose, path[i - 1].pose);
        const double approach = std::max(0.01, 0.6 * (remaining - 0.05));
        const double braking = std::sqrt(2. * v.brake_mps2 * remaining);
        path[i - 1].speed = std::min({max_cruise, 0.8 * limit, approach, 0.8 * braking});
    }
}

void hold(Trajectory& t, const Ego& e, const std::string& why) {
    t.behavior = Behavior::Stop;
    t.reason = why;
    Pose q = e.pose;
    q.x += 0.1 * std::cos(q.yaw);
    q.y += 0.1 * std::sin(q.yaw);
    t.points = {{e.pose, 0.}, {q, 0.}};
}
} // namespace

Readiness LP::ready(const RoutePlan& r, const Context& id, Millis now) const {
    return corridor::inspect(r, id, now);
}

Trajectory LP::plan(const Ego& e, const Vehicle& v, const RoutePlan& r,
                    const SceneConstraints& scene, const Permission& permit, Millis now) {
    const auto& id = permit.context;
    Trajectory t;
    t.header = {id, "lp", id.task, e.header.sequence, now,
                std::min({e.header.expires_ms, r.header.expires_ms, scene.header.expires_ms})};
    t.grant = permit.grant;
    auto invalid = [&](const std::string& why) {
        t.behavior = Behavior::Invalid;
        t.reason = why;
        t.points.clear();
        return t;
    };
    const auto ack = ready(r, id, now);
    if (!ack.ready) return invalid(ack.reason);
    if (!corridor::measured(e, v, id, now)) return invalid("vehicle_invalid");
    if (!corridor::source(scene.header, id, "ld", now))
        return invalid("constraints_identity_or_time:" + scene.reason);
    if (scene.header.sequence != e.header.sequence || !corridor::advanced(e.header, last_ego_))
        return invalid("snapshot_replayed_or_mixed");
    if (!permit.grant || permit.grant < last_grant_ || permit.move != (permit.phase == Phase::Running) ||
        (last_grant_ == permit.grant && last_move_ != permit.move))
        return invalid("permission_invalid");
    if (!std::isfinite(scene.speed_limit) || scene.speed_limit < 0 ||
        !corridor::objects_valid(scene.objects)) return invalid("constraints_invalid");
    if (scene.stop_before_s && (!std::isfinite(*scene.stop_before_s) ||
        *scene.stop_before_s < 0. || *scene.stop_before_s > r.samples.back().s))
        return invalid("invalid_stop_station");
    last_ego_ = e.header;
    last_grant_ = permit.grant;
    last_move_ = permit.move;

    double limit = std::min(scene.speed_limit, v.max_speed);
    for (const auto& p : r.samples) limit = std::min(limit, p.speed_limit);

    const auto m = corridor::project(r, e.pose);
    const auto stop_at = scene.stop_before_s;
    const double remaining = stop_at.value_or(r.samples.back().s) - m.s;
    const auto goal_error = distance(e.pose, r.goal);
    const double along = (r.goal.x - e.pose.x) * std::cos(r.goal.yaw) +
                         (r.goal.y - e.pose.y) * std::sin(r.goal.yaw);
    SceneConstraints checked_scene = scene;
    auto next = bypass_;
    if (next && m.s >= bypass(*next, r, v).finish) next.reset();
    bool retained = false;
    if (next) {
        const auto extent = corridor::retain_static(*next, checked_scene.objects);
        if (extent == corridor::Extent::Changed) return invalid("bypass_object_changed");
        retained = extent == corridor::Extent::Retained ||
                   scene.reason == "retained_footprint:" + next->id;
    }
    if (!permit.move) {
        hold(t, e, "permission_revoked:" + permit.reason);
    } else if (scene.stop || !limit) {
        hold(t, e, "scene_stop:" + scene.reason);
    } else if (stop_at && (e.speed <= 0.01 || bypass_ || remaining < 0.5 + e.speed * 0.25 +
               e.speed * e.speed / (2. * std::min(0.35, v.brake_mps2)))) {
        hold(t, e, "scene_stop:" + scene.reason);
    } else if (!stop_at && goal_error <= hold_radius && std::abs(wrap(e.pose.yaw - r.goal.yaw)) <= corridor::goal_angle) {
        hold(t, e, "goal_hold");
    } else {
        if (remaining <= 1e-4 || (goal_error < 1. && along <= 0.))
            return invalid("goal_not_reachable_forward");
        if (remaining / spacing > 1'000'000.) return invalid("trajectory_size_limit");
        for (const auto& obj : checked_scene.objects) {
            if (stop_at || obj.dynamic) continue;
            const auto b = corridor::box(obj, corridor::project(r, obj.pose));
            if (!corridor::blocks(b, v, m.s)) continue;
            if (next && next->id != obj.id) return invalid("multiple_obstacles_no_solution");
            if (!next) next = obj;
        }

        Excursion pass;
        t.behavior = Behavior::Follow;
        t.reason = "route_follow";
        if (next) {
            pass = bypass(*next, r, v);
            if (pass.start < 0. || pass.finish + 0.5 > r.samples.back().s ||
                (!bypass_ && pass.start < m.s)) return invalid("insufficient_bypass_distance");
            const auto match = corridor::project(r, next->pose);
            for (const auto& p : r.samples) {
                if (p.s < pass.start || p.s > pass.finish) continue;
                if (!p.borrow_left) return invalid("bypass_not_authorized");
                if (std::abs(wrap(p.pose.yaw - match.heading)) > 0.02)
                    return invalid("non_straight_bypass_unsupported");
            }
            t.behavior = Behavior::AvoidLeft;
            t.reason = (m.s < pass.start + ramp ? "left_entry:" :
                        m.s < pass.finish - ramp ? "left_pass:" : "left_return:") + next->id;
            if (retained) t.reason += ":retained_footprint";
        }

        const auto steps = static_cast<std::size_t>(std::ceil(remaining / spacing));
        std::size_t index = m.index;
        t.points.reserve(steps + 5);
        for (std::size_t i = 0; i < steps; ++i) {
            const double s = m.s + remaining * static_cast<double>(i) / static_cast<double>(steps);
            t.points.push_back({sample(r, pass, s, index), 0.});
        }
        if (stop_at) {
            t.reason = "approach_stop:" + scene.reason;
            t.points.push_back({sample(r, pass, *stop_at, index), 0.});
            // C1's positive speed target is interpolated at the measured
            // projection. Give it a decreasing command and a zero endpoint,
            // while retaining immediate hard brake for every urgent case.
            const double target = std::min({limit, max_cruise, std::max(0.003, e.speed - 0.12)});
            for (std::size_t i = 0; i < steps; ++i)
                t.points[i].speed = target * std::sqrt(1. - static_cast<double>(i) /
                                                       static_cast<double>(steps));
        } else {
            t.points.push_back({r.goal, 0.});
            assign_speeds(t.points, v, limit);
            // Pure Pursuit needs a forward tangent even on the final control tick.
            // These four samples have no authority to travel beyond the goal.
            for (int i = 1; i <= 4; ++i) {
                Pose ext = r.goal;
                ext.x += 0.16 * i * std::cos(ext.yaw);
                ext.y += 0.16 * i * std::sin(ext.yaw);
                t.points.push_back({ext, 0.});
            }
        }
    }
    const auto acceptance = validate(t, e, v, r, checked_scene, permit, now);
    if (!acceptance.ok) return invalid("validation:" + acceptance.reason);
    bypass_ = next;
    return t;
}
} // namespace p2
