#pragma once

// Value-only route arithmetic shared by the three independent readers. No
// runtime dependency on LD, GP or LP, and no remembered activation/decision.
#include <p2/contracts.hpp>

#include <algorithm>
#include <cmath>
#include <limits>
#include <unordered_set>

namespace p2::corridor {
constexpr double goal_angle = 0.13962634015954636; // 8 degrees
constexpr double clearance = 0.10;                  // T100 acceptance minimum, m
constexpr double separation = 0.70;                 // extra offset above the box edge, m
constexpr double lane_margin = 0.20;                // planning allowance before road edge, m

inline bool source(const Header& h, const Context& id, const char* producer, Millis now) {
    return fresh(h, id, now) && h.source == producer && h.instance == id.task;
}

inline Readiness inspect(const RoutePlan& r, const Context& id, Millis now) {
    if (!source(r.header, id, "gp", now)) return {id, false, "route_identity_or_time"};
    if (r.samples.size() < 2 || r.edges.empty() || !valid(r.goal))
        return {id, false, "route_incomplete"};
    const auto& end = r.samples.back().pose;
    if (std::abs(r.samples.front().s) > 1e-6 || distance(end, r.goal) > 0.15 + 1e-8 ||
        std::abs(wrap(end.yaw - r.goal.yaw)) > goal_angle + 1e-8)
        return {id, false, "route_endpoint_mismatch"};

    std::size_t edge = 0;
    const Sample* prev = nullptr;
    for (const auto& p : r.samples) {
        if (prev && prev->edge != p.edge) ++edge;
        if (edge >= r.edges.size() || p.edge.empty() || p.edge != r.edges[edge])
            return {id, false, "route_edge_mismatch"};
        if (!valid(p.pose) || !std::isfinite(p.s) || !std::isfinite(p.left) ||
            !std::isfinite(p.right) || !std::isfinite(p.speed_limit) ||
            p.left <= 0 || p.right <= 0 || p.speed_limit < 0)
            return {id, false, "route_invalid_sample"};
        if (prev) {
            const double ds = p.s - prev->s;
            const double chord = distance(prev->pose, p.pose);
            const double tangent = std::atan2(p.pose.y - prev->pose.y, p.pose.x - prev->pose.x);
            if (ds <= 1e-7 || chord <= 1e-7 || !std::isfinite(chord) ||
                std::abs(chord - ds) > std::min(0.02, 0.02 * chord) ||
                std::abs(wrap(tangent - p.pose.yaw)) > 0.3 ||
                std::abs(wrap(tangent - prev->pose.yaw)) > 0.3)
                return {id, false, "route_discontinuous"};
        }
        prev = &p;
    }
    if (edge + 1 != r.edges.size()) return {id, false, "route_edge_mismatch"};
    return {id, true, "ready"};
}

inline bool measured(const Ego& e, const Vehicle& v, const Context& id, Millis now) {
    return source(e.header, id, "vehicle", now) && valid(v) && e.measured &&
           valid(e.pose) && std::isfinite(e.speed) && e.speed >= 0 && e.speed <= v.max_speed;
}
inline bool advanced(const Header& h, const Header& prev) {
    return !prev.sequence || (h.context == prev.context &&
           h.sequence > prev.sequence && h.stamp_ms > prev.stamp_ms);
}
inline bool objects_valid(const std::vector<Object>& observations) {
    std::unordered_set<std::string> ids;
    for (const auto& o : observations)
        if (!valid(o) || !ids.insert(o.id).second) return false;
    return true;
}

struct Match {
    double s{}, lateral{}, heading{}, distance{};
    std::size_t index{};  // upstream sample
};

inline Pose interpolate(const Pose& a, const Pose& b, double t) {
    return {a.x + t * (b.x - a.x), a.y + t * (b.y - a.y),
            wrap(a.yaw + t * wrap(b.yaw - a.yaw))};
}

// Project onto directed physical segments. Bounds allow an independent
// validator to search near its previous projection without O(n^2) rescans.
inline Match project(const RoutePlan& r, const Pose& p, std::size_t start = 0,
                     std::size_t finish = std::numeric_limits<std::size_t>::max()) {
    Match best;
    double cost = std::numeric_limits<double>::infinity();
    const auto& path = r.samples;
    finish = std::min(finish, path.size() - 1);
    for (std::size_t i = start; i < finish; ++i) {
        const auto& a = path[i];
        const auto& b = path[i + 1];
        const double dx = b.pose.x - a.pose.x, dy = b.pose.y - a.pose.y;
        const double x = p.x - a.pose.x, y = p.y - a.pose.y;
        const double t = std::clamp((x * dx + y * dy) / (dx * dx + dy * dy), 0., 1.);
        const double ex = x - t * dx, ey = y - t * dy;
        const double d2 = ex * ex + ey * ey;
        if (d2 >= cost) continue;
        cost = d2;
        best.s = a.s + t * (b.s - a.s);
        best.index = i;
    }
    const auto& a = path[best.index];
    const auto& b = path[best.index + 1];
    const auto on = interpolate(a.pose, b.pose, (best.s - a.s) / (b.s - a.s));
    best.heading = on.yaw;
    best.lateral = (p.y - on.y) * std::cos(on.yaw) - (p.x - on.x) * std::sin(on.yaw);
    best.distance = std::sqrt(cost);
    return best;
}

struct Box {
    double s{}, lateral{}, along{}, across{};
};
inline Box box(const Object& o, const Match& m) {
    const double c = std::abs(std::cos(o.pose.yaw - m.heading));
    const double s = std::abs(std::sin(o.pose.yaw - m.heading));
    return {m.s, m.lateral, (o.length * c + o.width * s) / 2.,
            (o.width * c + o.length * s) / 2.};
}
inline bool blocks(const Box& box, const Vehicle& v, double ego_s) {
    return box.s + box.along + clearance >= ego_s - v.rear &&
           box.lateral - box.across < v.left + lane_margin &&
           box.lateral + box.across > -v.right - lane_margin;
}

// Track only a single approved static bypass. A visible rectangle may grow as
// the sensor reveals its far side, or shrink while passing. Work in the
// original object's axes, never in the changing ego frame. The union may
// grow, but must not shrink or move to a disjoint piece on a later scan.
enum class Extent { Observed, Retained, Changed };

inline Extent retain_static(Object& prior, std::vector<Object>& objects) {
    auto it = std::find_if(objects.begin(), objects.end(),
                           [&](const Object& o) { return o.id == prior.id; });
    if (it == objects.end()) {
        objects.push_back(prior);
        return Extent::Retained;
    }
    const auto& seen = *it;
    const double yaw = wrap(seen.pose.yaw - prior.pose.yaw);
    constexpr double eps = 1e-6; // geometry rounding only, never a safety credit
    if (prior.dynamic || seen.dynamic || std::abs(yaw) > eps) return Extent::Changed;

    const double c = std::cos(prior.pose.yaw), s = std::sin(prior.pose.yaw);
    const double dx = seen.pose.x - prior.pose.x, dy = seen.pose.y - prior.pose.y;
    const double x = c * dx + s * dy, y = c * dy - s * dx;
    const double a = prior.length / 2., b = prior.width / 2.;
    const double u = std::abs(std::cos(yaw)), v = std::abs(std::sin(yaw));
    const double h = (u * seen.length + v * seen.width) / 2.;
    const double w = (u * seen.width + v * seen.length) / 2.;
    // Equal-size translation and partial overlap do not establish that the
    // two measurements are nested clips. Reject even with an unchanged ID.
    const bool inside = std::abs(x) + h <= a + eps && std::abs(y) + w <= b + eps;
    const bool covers = std::abs(x) + a <= h + eps && std::abs(y) + b <= w + eps;
    if (!inside && !covers) return Extent::Changed;
    if (covers && !inside) {
        // On reveal at least one supporting face or the centre on each
        // axis must be stable. A jump that merely encloses the old track
        // is not sufficient to identify a static object.
        const auto aligned = [](double delta, double old_half, double new_half) {
            return std::abs(delta) <= eps ||
                   std::abs(std::abs(delta) + old_half - new_half) <= eps;
        };
        if (!aligned(x, a, h) || !aligned(y, b, w)) return Extent::Changed;
    }
    const double lo = std::min(-a, x - h), hi = std::max(a, x + h);
    const double right = std::min(-b, y - w), left = std::max(b, y + w);
    const double along = (lo + hi) / 2., across = (right + left) / 2.;
    Object whole = prior;
    whole.pose.x += c * along - s * across;
    whole.pose.y += s * along + c * across;
    whole.length = hi - lo;
    whole.width = left - right;
    if (!valid(whole)) return Extent::Changed;
    prior = whole;
    *it = whole;
    return inside && !covers ? Extent::Retained : Extent::Observed;
}
} // namespace p2::corridor
