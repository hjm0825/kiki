#include <p2/ld.hpp>

#include "route_detail.hpp"

namespace p2 {
namespace {
// Use only the present measured velocity. The swept lateral interval captures
// even a crossing which passes entirely between two observations.
bool crossing(const Object& o, const Vehicle& v, const corridor::Match& m, double ego_s) {
    const auto box = corridor::box(o, m);
    const double c = std::cos(m.heading), s = std::sin(m.heading);
    const double along = (o.vx * c + o.vy * s) * 5.;
    const double lateral = (o.vy * c - o.vx * s) * 5.;
    return box.s + box.along + std::max(0., along) >= ego_s - v.rear - 0.5 &&
           box.lateral - box.across + std::min(0., lateral) <= v.left + 0.6 &&
           box.lateral + box.across + std::max(0., lateral) >= -v.right - 0.6;
}

void add_stop(SceneConstraints& scene, const std::string& reason) {
    if (!scene.reason.empty()) scene.reason += ",";
    scene.reason += reason;
    scene.stop = true;
    scene.speed_limit = 0;
}
} // namespace

Readiness LD::ready(const RoutePlan& r, const Context& id, Millis now) const {
    if (clear_ms_ <= 0) return {id, false, "invalid_clear_duration"};
    return corridor::inspect(r, id, now);
}

SceneConstraints LD::evaluate(const Ego& e, const Observations& obs, const RoutePlan& r,
                              const Vehicle& v, Millis now) {
    const auto& id = r.header.context;
    SceneConstraints result;
    result.header = {id, "ld", id.task, e.header.sequence, now, now};
    // Invalid observations carry an already-expired header. A stop command
    // cannot silently turn an invalid frame into positive execution evidence.
    auto reject = [&](const std::string& why) {
        result.header.expires_ms = now;
        clear_since_.reset();
        static_clear_since_.reset();
        add_stop(result, why);
        return result;
    };
    const auto ack = ready(r, id, now);
    if (!ack.ready) return reject(ack.reason);
    if (!corridor::measured(e, v, id, now)) return reject("vehicle_invalid");
    if (!corridor::source(obs.header, id, "perception", now))
        return reject("perception_identity_or_time");
    if (!obs.complete || !corridor::objects_valid(obs.objects))
        return reject("perception_incomplete");
    if (!corridor::advanced(e.header, last_ego_) || !corridor::advanced(obs.header, last_perception_))
        return reject("input_replayed_or_wrong_run");
    if (obs.header.stamp_ms >= last_perception_.expires_ms ||
        obs.header.sequence - last_perception_.sequence != 1 ||
        e.header.stamp_ms >= last_ego_.expires_ms || e.header.sequence - last_ego_.sequence != 1) {
        clear_since_.reset();
        static_clear_since_.reset();
    }
    last_ego_ = e.header;
    last_perception_ = obs.header;

    result.header.expires_ms = std::min({e.header.expires_ms, obs.header.expires_ms, r.header.expires_ms});
    result.objects = obs.objects;
    const auto ego = corridor::project(r, e.pose);
    const double pos = ego.s;
    if (bypass_) {
        const auto box = corridor::box(*bypass_, corridor::project(r, bypass_->pose));
        if (pos - v.rear > box.s + box.along + corridor::separation &&
            std::abs(ego.lateral) <= corridor::clearance)
            bypass_.reset();
    }
    bool retained = false;
    if (bypass_) {
        const auto extent = corridor::retain_static(*bypass_, result.objects);
        if (extent == corridor::Extent::Changed) return reject("bypass_object_changed");
        retained = extent == corridor::Extent::Retained;
    }
    result.speed_limit = v.max_speed;
    for (const auto& p : r.samples)
        result.speed_limit = std::min(result.speed_limit, p.speed_limit);
    if (!result.speed_limit) add_stop(result, "zero_route_limit");

    // Confirmed future stop line, rear-axle station in route metres. Reserve
    // response travel and a conservative low-speed deceleration envelope.
    // Lack of room, a lost track or an already stationary car means hard hold.
    auto stop_before = [&](double boundary, const std::string& why) {
        const double reserve = 0.5 + e.speed * 0.25 +
            e.speed * e.speed / (2. * std::min(0.35, v.brake_mps2));
        if (boundary > 0. && boundary <= r.samples.back().s)
            result.stop_before_s = std::min(result.stop_before_s.value_or(boundary), boundary);
        if (e.speed <= 0.01 || boundary - pos < reserve || boundary > r.samples.back().s) {
            add_stop(result, why);
        } else {
            if (!result.reason.empty()) result.reason += ",";
            result.reason += why;
        }
    };
    bool blocked = false;
    for (const auto& o : result.objects) {
        const auto m = corridor::project(r, o.pose);
        if (o.dynamic) {
            const auto found = std::find(crossing_ids_.begin(), crossing_ids_.end(), o.id);
            if (crossing(o, v, m, pos)) {
                clear_required_ = true;
                const auto b = corridor::box(o, m);
                const double velocity = o.vx * std::cos(m.heading) + o.vy * std::sin(m.heading);
                stop_before(b.s - b.along - v.front - corridor::separation + std::min(0., 5. * velocity),
                            "crossing:" + o.id);
                if (found == crossing_ids_.end()) crossing_ids_.push_back(o.id);
            } else if (found != crossing_ids_.end()) {
                // A lost track alone never counts as evidence of having exited.
                crossing_ids_.erase(found);
                clear_since_ = obs.header.stamp_ms;
            }
            continue;
        }

        const auto b = corridor::box(o, m);
        if (!corridor::blocks(b, v, pos)) continue;
        const auto& road = r.samples[m.index];
        // MVP supports only a permitted left bypass. LP still has to prove
        // the entire excursion and return before it can request movement.
        const double boundary = b.s - b.along - v.front - corridor::separation;
        if (!road.borrow_left) {
            blocked = true;
            stop_before(boundary, "left_not_permitted:" + o.id);
        } else if (b.lateral + b.across + v.right + corridor::separation + v.left +
                   corridor::lane_margin > road.left) {
            blocked = true;
            stop_before(boundary, "road_blocked:" + o.id);
        } else if (!bypass_) {
            // Preserve the effective constraint for both LP and the separate
            // validator. The original perception message remains untouched.
            bypass_ = o;
        }
    }
    // A lost static track is not permission to accelerate. Require measured
    // standstill and uninterrupted complete clear observations before release.
    if (blocked) {
        blocked_ = true;
        static_clear_since_.reset();
    } else if (blocked_) {
        if (e.speed > 0.005) static_clear_since_.reset();
        else if (!static_clear_since_) static_clear_since_ = obs.header.stamp_ms;
        if (!static_clear_since_ || obs.header.stamp_ms - *static_clear_since_ < clear_ms_)
            add_stop(result, "static_clear_pending");
        else {
            blocked_ = false;
            static_clear_since_.reset();
        }
    }

    if (!crossing_ids_.empty()) {
        clear_since_.reset();
        for (const auto& key : crossing_ids_) {
            const auto seen = [&](const Object& o) { return o.dynamic && o.id == key; };
            if (std::none_of(obs.objects.begin(), obs.objects.end(), seen))
                add_stop(result, "crossing_unobserved:" + key);
        }
    } else if (clear_required_) {
        if (!clear_since_) clear_since_ = obs.header.stamp_ms;
        if (obs.header.stamp_ms - *clear_since_ < clear_ms_)
            add_stop(result, "crossing_clear_pending");
        else {
            clear_required_ = false;
            clear_since_.reset();
        }
    }
    if (result.reason.empty() && retained) result.reason = "retained_footprint:" + bypass_->id;
    if (result.reason.empty()) result.reason = obs.objects.empty() ? "clear" : "constraints_checked";
    return result;
}
} // namespace p2
