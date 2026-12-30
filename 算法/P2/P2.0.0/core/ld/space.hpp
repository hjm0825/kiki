#pragma once

#include <p2/rules.hpp>
#include "route_detail.hpp"
#include <array>
#include <cmath>
#include <limits>

namespace p2::product::space {
inline constexpr double inf = std::numeric_limits<double>::infinity();
inline constexpr double eps = 1e-8;

inline SceneTime nanos(Millis ms) {
    if (ms < 0) return -1;
    return ms > std::numeric_limits<SceneTime>::max() / scene_ms ?
        std::numeric_limits<SceneTime>::max() : ms * scene_ms;
}
inline bool nonnegative(double x) { return std::isfinite(x) && x >= 0.; }
inline bool positive(double x) { return std::isfinite(x) && x > 0.; }
inline bool live(const World& w, const Header& h) {
    return w.now_ns >= 0 && fresh(h, w.permission.context, w.now_ns / scene_ms)
        && nanos(h.stamp_ms) <= w.now_ns && w.now_ns < nanos(h.expires_ms);
}
inline bool measured_stop(const World& w) {
    return w.control && w.control->measured && w.control->stopped &&
           w.control->grant == w.permission.grant && w.permission.grant &&
           live(w, w.control->header) && w.control->header.instance == w.permission.context.task &&
           (w.control->header.source == "control" || w.control->header.source == "c1") &&
           w.ego.measured && std::abs(w.ego.speed) <= 0.05;
}
inline bool recent(const World& w, const Header& h, std::optional<SceneTime> precise = {}) {
    const auto stamp = precise.value_or(nanos(h.stamp_ms));
    return live(w, h) && stamp >= 0 && stamp / scene_ms == h.stamp_ms &&
           stamp <= w.now_ns && w.now_ns - stamp < w.max_sample_age_ns;
}
inline bool advanced(const Header& h, const Header& prev) {
    return !prev.sequence || (h.context == prev.context && h.instance == prev.instance &&
           h.sequence > prev.sequence && h.stamp_ms >= prev.stamp_ms);
}
inline std::vector<BodySection> sections(const World& w) {
    const auto head = w.profile && !w.profile->parts.empty() ?
        w.profile->parts.front().id : w.permission.context.ego;
    std::vector<BodySection> result{{head, w.ego.pose, w.vehicle, 0.}};
    result.insert(result.end(), w.sections.begin(), w.sections.end());
    return result;
}
inline const Track* track(const World& w, const std::string& id) {
    for (const auto& t : w.tracks) if (t.id == id) return &t;
    return nullptr;
}
inline std::size_t upstream(const RoutePlan& r, double s) {
    auto it = std::upper_bound(r.samples.begin(), r.samples.end(), s,
        [](double a, const Sample& b) { return a < b.s; });
    if (it == r.samples.begin()) return 0;
    return std::min<std::size_t>(r.samples.size() - 2,
                                 static_cast<std::size_t>(it - r.samples.begin() - 1));
}
inline Sample sample(const RoutePlan& r, double s) {
    const auto i = upstream(r, s);
    const auto& a = r.samples[i];
    const auto& b = r.samples[i + 1];
    const double t = std::clamp((s - a.s) / (b.s - a.s), 0., 1.);
    Sample q = a;
    q.s = s;
    q.pose = corridor::interpolate(a.pose, b.pose, t);
    q.left = a.left + (b.left - a.left) * t;
    q.right = a.right + (b.right - a.right) * t;
    q.speed_limit = std::min(a.speed_limit, b.speed_limit);
    q.borrow_left = a.borrow_left && b.borrow_left;
    q.borrow_right = a.borrow_right && b.borrow_right;
    return q;
}
inline Pose relative(const Pose& a, const Pose& point) {
    const double dx = point.x - a.x, dy = point.y - a.y;
    return {dx * std::cos(a.yaw) + dy * std::sin(a.yaw),
            dy * std::cos(a.yaw) - dx * std::sin(a.yaw), wrap(point.yaw - a.yaw)};
}
inline Pose global(const Pose& a, const Pose& point) {
    return {a.x + point.x * std::cos(a.yaw) - point.y * std::sin(a.yaw),
            a.y + point.x * std::sin(a.yaw) + point.y * std::cos(a.yaw),
            wrap(a.yaw + point.yaw)};
}
inline Object box(const BodySection& part) {
    const auto& v = part.footprint;
    auto center = global(part.pose, {(v.front - v.rear)/2., (v.left - v.right)/2., 0.});
    return {part.id, center, v.front + v.rear, v.left + v.right, 0., 0., false};
}
inline double projection_half(const Object& obj, double yaw) {
    return (obj.length * std::abs(std::cos(obj.pose.yaw - yaw)) +
            obj.width * std::abs(std::sin(obj.pose.yaw - yaw))) * 0.5;
}
// Signed separating-axis gap. A positive value lower-bounds Euclidean
// clearance. Negative means penetration along every separating axis.
inline double separation(const Object& a, const Object& b) {
    double best = -inf;
    for (double yaw : {a.pose.yaw, b.pose.yaw}) {
        for (double axis : {yaw, yaw + 1.5707963267948966}) {
            const double d = std::abs((a.pose.x-b.pose.x) * std::cos(axis) +
                                      (a.pose.y-b.pose.y) * std::sin(axis));
            best = std::max(best, d - projection_half(a, axis) - projection_half(b, axis));
        }
    }
    return best;
}
inline std::optional<double> segment_clearance(const BodySection& p, const Pose& a, const Pose& b,
                                                SectionSide side) {
    if (!valid(a) || !valid(b) || distance(a,b) < eps) return {};
    const auto x = relative(p.pose, a), y = relative(p.pose, b);
    const auto& v = p.footprint;
    const double dx = y.x-x.x, dy = y.y-x.y;
    double start = 0., end = 1.;
    auto clip = [&](double v0, double slope, double border) {
        if (std::abs(slope) < 1e-14) return v0 >= border;
        const double t = (border-v0)/slope;
        if (slope > 0) start = std::max(start, t);
        else end = std::min(end, t);
        return start <= end;
    };
    if (side == SectionSide::Left && !clip(x.y, dy, 0.)) return {};
    if (side == SectionSide::Right && !clip(-x.y, -dy, 0.)) return {};
    if (side == SectionSide::Nose && !clip(x.x, dx, 0.)) return {};
    if (side == SectionSide::Tail && !clip(-x.x, -dx, 0.)) return {};
    auto gap = [&](double t) {
        const double u = x.x+t*dx, w = x.y+t*dy;
        return std::hypot(std::max({0., u-v.front, -v.rear-u}),
                          std::max({0., w-v.left, -v.right-w}));
    };
    double answer = std::min(gap(start), gap(end));
    for (double u : {v.front, -v.rear}) {
        for (double w : {v.left, -v.right}) {
            const double t = ((u - x.x)*dx + (w-x.y)*dy)/(dx*dx+dy*dy);
            answer = std::min(answer, gap(std::clamp(t, start, end)));
        }
    }
    if (clip(x.x, dx, -v.rear) && clip(-x.x, -dx, -v.front) &&
        clip(x.y, dy, -v.right) && clip(-x.y, -dy, -v.left)) return 0.;
    return answer;
}
Check inputs(const World&, corridor::Match&);
std::vector<Passage> passages(const World&, const Constraints&);
} // namespace p2::product::space
