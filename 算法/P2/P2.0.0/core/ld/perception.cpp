#include "space.hpp"
#include <map>
#include <set>

namespace p2::product {
Check normalize_grid(const GridObservation& g, const Context& id, SceneTime now,
                     std::vector<Object>& out) {
    if (now < 0 || !fresh(g.header, id, now/scene_ms) || !g.transform_valid ||
        !valid(g.origin) || !space::positive(g.resolution) || !g.threshold_version ||
        g.occupied_at < 1 || g.occupied_at > 100 || !g.width || !g.height ||
        g.width > 64'000'000 / g.height || g.width*g.height != g.cells.size())
        return {false, "grid_metadata"};
    // Merge equal runs in adjacent rows. This preserves every cell, including
    // unknown cells, through the map transform; failure leaves out untouched.
    struct Run { std::size_t left, right, bottom, top; };
    std::vector<Run> spans;
    std::map<std::pair<std::size_t, std::size_t>, std::size_t> prior;
    for (std::size_t row = 0; row < g.height; ++row) {
        decltype(prior) next;
        std::size_t col = 0;
        while (col < g.width) {
            const auto cell = g.cells[row*g.width + col];
            if (cell < -1 || cell > 100) return {false, "grid_cell"};
            if (cell != -1 && cell < g.occupied_at) { ++col; continue; }
            const auto start = col++;
            while (col < g.width) {
                const auto v = g.cells[row*g.width + col];
                if (v < -1 || v > 100) return {false, "grid_cell"};
                if (v >= 0 && v < g.occupied_at) break;
                ++col;
            }
            const auto key = std::make_pair(start, col);
            auto it = prior.find(key);
            if (it == prior.end()) {
                if (spans.size() >= 100'000) return {false, "grid_geometry_budget"};
                next[key] = spans.size();
                spans.push_back({start, col, row, row + 1});
            } else {
                next[key] = it->second;
                spans[it->second].top = row + 1;
            }
        }
        prior = std::move(next);
    }
    std::vector<Object> converted;
    for (const auto& r : spans) {
        const auto center = space::global(g.origin,
            {(r.left+r.right)*0.5*g.resolution, (r.bottom+r.top)*0.5*g.resolution, 0.});
        Object box{"grid_" + std::to_string(r.bottom) + "_" + std::to_string(r.left), center,
                   (r.right-r.left)*g.resolution, (r.top-r.bottom)*g.resolution, 0., 0., false};
        if (!valid(box)) return {false, "grid_transform"};
        converted.push_back(box);
    }
    out.insert(out.end(), converted.begin(), converted.end());
    return {true, "grid_transformed"};
}

namespace space {
Check inputs(const World& w, corridor::Match& match) {
    const auto& id = w.permission.context;
    if (w.now_ns < 0 || w.now_ns == std::numeric_limits<SceneTime>::max() ||
        w.max_sample_age_ns <= 0 || w.clear_ns <= 0) return {false, "business_clock"};
    if (!valid(id) || !w.permission.grant || w.localization_invalid ||
        w.ego.header.source != "vehicle" || !recent(w, w.ego.header, w.ego_stamp_ns) ||
        !w.ego.measured || !valid(w.ego.pose) || !valid(w.vehicle) ||
        !nonnegative(w.ego.speed) || w.ego.speed > w.vehicle.max_speed + eps)
        return {false, "vehicle_or_localization"};
    std::set<std::string> ids;
    for (const auto& part : sections(w)) {
        if (part.id.empty() || !ids.insert(part.id).second || !valid(part.pose) ||
            !valid(part.footprint) || !std::isfinite(part.articulation_rad))
            return {false, "invalid_section"};
    }
    if (w.profile) {
        if (!w.body) return {false, "missing_body_evidence"};
        auto verdict = body_check(*w.profile, *w.body, id, w.now_ns);
        if (!verdict.ok) return verdict;
        const auto parts = sections(w);
        if (parts.size() != w.body->observed.size()) return {false, "section_count"};
        for (std::size_t i = 0; i < parts.size(); ++i) {
            const auto& a = parts[i];
            const auto& b = w.body->observed[i];
            if (a.id != b.id || distance(a.pose,b.pose) > eps ||
                std::abs(wrap(a.pose.yaw-b.pose.yaw)) > eps ||
                std::abs(a.articulation_rad-b.articulation_rad) > eps)
                return {false, "section_mismatch"};
        }
        BodyState current = *w.body;
        current.observed = parts;
        verdict = body_check(*w.profile, current, id, w.now_ns);
        if (!verdict.ok) return verdict;
    } else if (w.body) return {false, "profile_required"};
    if (!w.observations.complete || w.observations.header.source != "perception" ||
        !recent(w, w.observations.header, w.perception_stamp_ns) ||
        !corridor::objects_valid(w.observations.objects))
        return {false, "observations_invalid"};
    if ((w.grid_required && !w.grid) || (w.grid && !recent(w, w.grid->header)))
        return {false, "grid_missing_or_expired"};
    if (!nonnegative(w.reserve_m) || w.reserve_m < corridor::clearance ||
        !positive(w.stop_gap_m) || !nonnegative(w.headway_s) ||
        !positive(w.lane_left) || !positive(w.lane_right) ||
        (w.load_speed_cap && !nonnegative(*w.load_speed_cap)) ||
        (w.task_speed_cap && !nonnegative(*w.task_speed_cap)) ||
        (w.direction != -1 && w.direction != 1))
        return {false, "invalid_motion_envelope"};
    if (w.road != RoadUse::Marked && !(w.road == RoadUse::OpenYard && w.yard_full_width))
        return {false, "unknown_drivable_area"};
    std::set<std::string> targets;
    for (const auto& x : w.observations.objects) targets.insert(x.id);
    for (const auto& track : w.tracks) {
        if (!targets.erase(track.id)) return {false, "track_without_unique_observation"};
        if (track.visible_fragment) {
            const auto& objects=w.observations.objects;
            const auto item=std::find_if(objects.begin(),objects.end(),
                [&](const Object& o){return o.id==track.id;});
            if (item==objects.end() || item->dynamic || item->vx || item->vy ||
                !track.forecast.empty() || (track.kind!=TrackKind::Wall && track.kind!=TrackKind::Unknown))
                return {false, "invalid_static_fragment"};
        }
        double last = -1.;
        for (const auto& p : track.forecast) {
            if (!nonnegative(p.t) || p.t <= last || !valid(p.pose) || !nonnegative(p.uncertainty_m))
                return {false, "prediction_time_or_shape"};
            last = p.t;
        }
    }
    const auto route = corridor::inspect(w.route, id, w.now_ns / scene_ms);
    if (!route.ready) return {false, route.reason};
    const auto& samples = w.route.samples;
    if (w.active_route_index && *w.active_route_index >= samples.size() - 1)
        return {false, "route_index"};
    match = w.active_route_index ?
        corridor::project(w.route, w.ego.pose, *w.active_route_index, *w.active_route_index+1) :
        corridor::project(w.route, w.ego.pose);
    if (!std::isfinite(match.s) || !std::isfinite(match.distance) ||
        match.distance > std::max(samples[match.index].left, samples[match.index].right) + 0.5)
        return {false, "route_unmatched"};
    if (!w.active_route_index) {
        // A nearest-point tie on a distant arm of a crossing is not an
        // authorization to silently skip route progress.
        for (std::size_t i = 0; i + 1 < samples.size(); ++i) {
            const auto candidate = corridor::project(w.route, w.ego.pose, i, i+1);
            if (std::abs(candidate.s-match.s) > 1. && candidate.distance <= match.distance+0.01 &&
                std::abs(wrap(candidate.heading-w.ego.pose.yaw)) < 0.55)
                return {false, "ambiguous_route_match"};
        }
    }
    return {true, "current"};
}

std::vector<Passage> passages(const World& w, const Constraints& c) {
    const auto& r = w.route;
    const double width = w.vehicle.left + w.vehicle.right;
    double needed = width;
    for (const auto& p : w.sections)
        needed = std::max(needed, p.footprint.left+p.footprint.right);
    std::vector<corridor::Box> static_boxes;
    for (const auto& o : c.objects) {
        if (!o.dynamic) static_boxes.push_back(corridor::box(o, corridor::project(r, o.pose)));
    }
    // The edge widths vary linearly. With no static faces, checking
    // every width vertex proves that all intervening spans are wide.
    if (static_boxes.empty() && std::all_of(r.samples.begin(),r.samples.end(),
        [&](const auto& q){return q.left+q.right>needed+1.2+eps;})) return {};
    // A partially observed central object can leave a narrow slit at the
    // route axis while a legal strip remains available beside it. Do not
    // declare the whole road closed on the basis of that slit. LP must
    // still prove a continuous swept path, including entry and return.
    const auto alternate=[&](const auto& base, double s) {
        if (!c.avoid) return false;
        const bool yard=w.road==RoadUse::OpenYard;
        double edge=c.borrow_left && (yard || base.borrow_left) ? base.left :
                    std::min(base.left,w.lane_left);
        double cursor=-(c.borrow_right && (yard || base.borrow_right) ? base.right :
                       std::min(base.right,w.lane_right));
        const double span=needed+2.*c.margin_m;
        std::vector<std::pair<double,double>> occupied;
        for (const auto& rect:static_boxes) {
            if (std::abs(rect.s-s)>rect.along+0.125) continue;
            occupied.emplace_back(rect.lateral-rect.across,rect.lateral+rect.across);
        }
        std::sort(occupied.begin(),occupied.end());
        for (const auto& interval:occupied) {
            if (std::min(edge,interval.first)-cursor+eps>=span) return true;
            cursor=std::max(cursor,interval.second);
            if (cursor>=edge) return false;
        }
        return edge-cursor+eps>=span;
    };
    std::vector<Passage> out;
    const double last = std::min(r.samples.back().s, c.station + 100.);
    bool inside = false;
    // Resolve short openings independently of the GP sample spacing.
    for (double s = std::max(0., c.station - w.vehicle.rear); s < last; s += 0.25) {
        const auto base = sample(r, s);
        double low = -base.right, high = base.left;
        for (const auto& rect : static_boxes) {
            if (std::abs(rect.s - s) > rect.along + 0.125) continue;
            if (rect.lateral > 0.) high = std::min(high, rect.lateral - rect.across);
            if (rect.lateral < 0.) low = std::max(low, rect.lateral + rect.across);
        }
        // A single central obstacle is evaluated by LP. A wall and a
        // sufficiently close road edge can also form a real channel.
        if (low >= 0 || high <= 0 || high - low > needed + 1.2 ||
            (high-low+eps<needed+2.*c.margin_m && alternate(base,s))) {
            inside = false;
            continue;
        }
        if (!inside) {
            out.emplace_back();
            auto& passage = out.back();
            passage.entry_s = s;
            passage.min_width = high - low;
            passage.geometric = true;
            const double mid = (low + high)/2.;
            passage.aligned = std::abs(c.lateral-mid) <= 0.15 &&
                              std::abs(wrap(w.ego.pose.yaw - base.pose.yaw)) <= 0.15;
            inside = true;
        }
        auto& passage = out.back();
        passage.exit_s = std::min(last, s+0.25);
        passage.min_width = std::min(passage.min_width, high-low);
        passage.geometric = passage.geometric && high - low + eps >= needed + 2.*c.margin_m;
        const auto reference = global(base.pose, {0., (low + high) / 2., 0.});
        passage.slices.push_back({s, low, high, reference});
    }
    return out;
}
} // namespace space
} // namespace p2::product
