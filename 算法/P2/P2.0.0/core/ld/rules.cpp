#include <p2/rules.hpp>
#include "space.hpp"
#include <algorithm>
#include <tuple>
#include <utility>

namespace p2::product {
const char* rule_name(RuleKind k) noexcept {
    switch (k) {
    case RuleKind::Traffic: return "traffic";
    case RuleKind::MapWait: return "map_wait";
    case RuleKind::Junction: return "junction";
    case RuleKind::Localization: return "localization";
    case RuleKind::Dock: return "dock";
    case RuleKind::ObsCheck: return "obs_check";
    case RuleKind::ExternalStop: return "external_stop";
    case RuleKind::Limit: return "limit";
    case RuleKind::UnknownLegacy: return "legacy_unmapped";
    case RuleKind::Meeting: return "meeting";
    case RuleKind::Weather: return "weather";
    case RuleKind::Corridor: return "corridor";
    case RuleKind::Protection: return "protection";
    }
    return "unknown";
}

std::optional<double> dock_limit(double gap) {
    if (!space::nonnegative(gap)) return {};
    if (gap <= 0.05) return 0.;
    if (gap <= 0.35) return 0.1;
    if (gap <= 0.50) return 0.3;
    if (gap <= 1.00) return 0.5;
    return {};
}

double cap_at(const World& w, const Constraints& c, double s) {
    if (!c.valid || c.stop || !std::isfinite(s) || s < 0. || w.route.samples.size() < 2 ||
        s > w.route.samples.back().s + space::eps ||
        (c.stop_before_s && s + space::eps >= *c.stop_before_s)) return 0.;
    // A speed lookup needs exactly the two adjacent limits, without
    // interpolating pose or copying the owning road identifier.
    const auto index = space::upstream(w.route,s);
    double cap = std::min({w.vehicle.max_speed,w.route.samples[index].speed_limit,
                           w.route.samples[index+1].speed_limit});
    if (w.task_speed_cap) cap = std::min(cap, *w.task_speed_cap);
    if (w.load_speed_cap) cap = std::min(cap, *w.load_speed_cap);
    for (const auto& r : c.restrictions) {
        if (s < r.first_s || s > r.last_s || !r.speed_limit) continue;
        cap = std::min(cap, *r.speed_limit);
    }
    return cap;
}

namespace {
// Validate every centre as a consistency condition on the current static
// observations. A hidden wall is absent, never reconstructed from memory.
// Reject the entire sample before any partial receipt can escape.
bool consume_centres(const World& w, Constraints& c) {
    if (!w.static_centres) return true;
    const auto& input = *w.static_centres;
    const auto& h = input.header;
    const auto& current = w.observations.header;
    const auto& objects = w.observations.objects;
    const auto now = w.now_ns / scene_ms;
    if (input.frame != "map" || !fresh(h, w.permission.context, now) ||
        h.source != "static_centres" || h.instance != current.instance ||
        h.instance != w.permission.context.task || h.sequence != current.sequence ||
        h.stamp_ms != now || current.stamp_ms != now || w.now_ns % scene_ms ||
        h.expires_ms != current.expires_ms || h.expires_ms-now != 100 ||
        !w.observations.complete || objects.size() > 2 || input.tracks.size() != objects.size() ||
        w.tracks.size() != objects.size()) return false;
    ConsumedCentres measured;
    measured.header = h;
    for (std::size_t i = 0; i < objects.size(); ++i) {
        const auto& obj = objects[i];
        const auto& track = w.tracks[i];
        const auto& source = input.tracks[i];
        if (source.id != obj.id || track.id != obj.id || obj.dynamic || obj.vx || obj.vy ||
            !track.visible_fragment || track.occluded || !track.forecast.empty() ||
            !std::isfinite(source.height) || source.height <= 0. || source.points.size() != 101)
            return false;
        Millis expected = now;
        for (const auto& point : source.points) {
            if (point.stamp_ms != expected || point.x != obj.pose.x ||
                point.y != obj.pose.y || point.z != source.height / 2.) return false;
            expected += 100;
        }
        measured.tracks.push_back({source.id, source.points.size(), source.points.front(),
                                   source.points.back().stamp_ms});
    }
    c.static_centres = std::move(measured);
    return true;
}

bool matches(const World& w, const RuleZone& z) {
    return (!z.direction || z.direction == w.direction) &&
        (z.vehicle_type.empty() || z.vehicle_type == w.vehicle_type) &&
        (z.task_type.empty() || z.task_type == w.task_type);
}

Check distance_for(const World& w, const RuleZone& z, DockStatus& best, SceneTime& expires) {
    best.clearance_m = space::inf;
    for (const auto& body : space::sections(w)) {
        bool measured = false;
        auto collect = [&](const Header& h, SectionSide side, double d) {
            measured = true;
            expires = std::min(expires, space::nanos(h.expires_ms));
            if (d < best.clearance_m) {
                best = {z.id, body.id, h.source, side, d, dock_limit(d), space::nanos(h.stamp_ms)};
            }
        };
        for (const auto& sensor : w.dock) {
            if (sensor.zone != z.id || sensor.section != body.id ||
                (z.dock_side != SectionSide::Any && sensor.side != z.dock_side)) continue;
            if (!space::recent(w, sensor.header) || !space::nonnegative(sensor.clearance_m))
                return {false, "dock_source_invalid:" + body.id};
            collect(sensor.header, sensor.side, sensor.clearance_m);
        }
        for (const auto& edge : w.dock_edges) {
            if (edge.zone != z.id) continue;
            if (!space::recent(w, edge.header) || !valid(edge.a) || !valid(edge.b) ||
                distance(edge.a, edge.b) < space::eps) return {false, "dock_edge_invalid"};
            const auto gap = space::segment_clearance(body, edge.a, edge.b, z.dock_side);
            if (gap) collect(edge.header, z.dock_side, *gap);
        }
        if (!measured) return {false, "dock_source_missing:" + body.id};
    }
    return {true, "dock_measured"};
}

bool valid_polygon(const std::vector<Pose>& p) {
    if (p.size()<3 || p.size()>64) return false;
    int sign=0;
    for (std::size_t i=0;i<p.size();++i) {
        const auto& a=p[i]; const auto& b=p[(i+1)%p.size()];
        if (!valid(a) || distance(a,b)<space::eps) return false;
        for (const auto& q:p) {
            const auto cross=(b.x-a.x)*(q.y-a.y)-(b.y-a.y)*(q.x-a.x);
            if (std::abs(cross)<space::eps) continue;
            const int turn=cross>0. ? 1 : -1;
            if (sign && sign!=turn) return false;
            sign=turn;
        }
    }
    return sign!=0;
}
bool detect(const World& w, const RuleZone& z, const Object& obj) {
    const auto* t = space::track(w, obj.id);
    if (z.detect_kind != TrackKind::Unknown && t && t->kind != TrackKind::Unknown &&
        z.detect_kind != t->kind) return false;
    const auto at = space::relative(w.ego.pose, obj.pose);
    if (!z.detect_polygon.empty()) {
        auto local=obj;
        local.pose=at;
        const auto apart=[&](double yaw) {
            const double x=std::cos(yaw),y=std::sin(yaw);
            double low=space::inf,high=-space::inf;
            for (const auto& p:z.detect_polygon) {
                low=std::min(low,x*p.x+y*p.y); high=std::max(high,x*p.x+y*p.y);
            }
            const double support=space::projection_half(local,yaw);
            const double mid=at.x*x+at.y*y;
            return mid-support>high+1e-9 || mid+support<low-1e-9;
        };
        if (apart(at.yaw) || apart(at.yaw+1.5707963267948966)) return false;
        for (std::size_t i=0;i<z.detect_polygon.size();++i) {
            const auto& a=z.detect_polygon[i];
            const auto& b=z.detect_polygon[(i+1)%z.detect_polygon.size()];
            if (apart(std::atan2(b.y-a.y,b.x-a.x)+1.5707963267948966)) return false;
        }
        return true;
    }
    const double along = space::projection_half(obj, w.ego.pose.yaw);
    const double across = space::projection_half(obj, w.ego.pose.yaw + 1.5707963267948966);
    return at.x - along <= z.detect_front && at.x + along >= -z.detect_rear &&
           at.y - across <= z.detect_left && at.y + across >= -z.detect_right;
}
} // namespace

Constraints Rules::evaluate(const World& w) {
    const auto& id = w.permission.context;
    const auto now = w.now_ns;
    Constraints c;
    c.header = {id, "ld", id.task, w.ego.header.sequence, now/scene_ms, now/scene_ms};
    c.stamp_ns = now;
    c.observation_sequence = w.observations.header.sequence;
    auto invalid = [&](const std::string& reason) {
        c.valid = false;
        c.static_centres.reset();
        c.state = SceneState::Invalid;
        c.stop = true;
        c.speed_limit = 0.;
        c.reason = reason;
        c.events.push_back(reason);
        c.expires_ns = now;
        c.header.expires_ms = c.header.stamp_ms;
        // Never accumulate time across missing observations or count old
        // receipts as proof that a later visit remained clear or stopped.
        for (auto& item : visits_) {
            item.second.clear_since.reset();
            item.second.stopped_since.reset();
            item.second.grant.reset();
        }
        return c;
    };
    corridor::Match m;
    const auto input = space::inputs(w, m);
    if (!input.ok) return invalid(input.reason);
    const bool changed = last_ego_.sequence && last_ego_.context != id;
    if (last_ego_.sequence && last_ego_.context.ego != id.ego)
        return invalid("different_ego_instance");
    if (last_ego_.sequence && (last_ego_.context.epoch > id.epoch ||
        (last_ego_.context.epoch == id.epoch && now < last_ns_)))
        return invalid("clock_rewind");
    if (!changed && (!space::advanced(w.ego.header, last_ego_) ||
                     !space::advanced(w.observations.header, last_obs_)))
        return invalid("duplicate_or_reordered_frame");
    if (!consume_centres(w,c)) return invalid("invalid_static_prediction");
    auto next = changed ? decltype(visits_){} : visits_;
    if (changed) c.events.push_back("context_changed");
    c.expires_ns = std::min({space::nanos(w.ego.header.expires_ms),
        space::nanos(w.observations.header.expires_ms), space::nanos(w.route.header.expires_ms)});
    c.station = m.s;
    c.lateral = m.lateral;
    c.route_index = m.index;
    c.heading = m.heading;
    c.margin_m = w.reserve_m;
    c.headway_s = w.headway_s;
    c.objects = w.observations.objects;
    if (w.grid) {
        auto q = normalize_grid(*w.grid, id, now, c.objects);
        if (!q.ok || !corridor::objects_valid(c.objects))
            return invalid(q.ok ? "grid_duplicate_object" : q.reason);
        c.expires_ns = std::min(c.expires_ns, space::nanos(w.grid->header.expires_ms));
        if (std::find(w.grid->cells.begin(), w.grid->cells.end(), -1) != w.grid->cells.end())
            c.events.push_back("unknown_grid_cells_blocked");
    }
    std::sort(c.objects.begin(), c.objects.end(),
        [](const Object& a, const Object& b) { return a.id < b.id; });
    const auto match = space::sample(w.route, m.s);
    const bool yard = w.road == RoadUse::OpenYard && w.yard_full_width;
    c.avoid = !w.forbid_avoid;
    c.borrow_left = (yard || match.borrow_left) && (!w.left_opposing || w.allow_opposing);
    c.borrow_right = (yard || match.borrow_right) && (!w.right_opposing || w.allow_opposing);
    c.overtake = w.allow_overtake;
    c.reverse = w.allow_reverse;
    const double last = w.route.samples.back().s;
    std::set<std::string> active;
    auto apply = [&](Restriction r) {
        r.revision = id.scene;
        r.since_ns = now;
        r.expires_ns = c.expires_ns;
        if (r.stop_s && (!c.stop_before_s || *r.stop_s < *c.stop_before_s))
            c.stop_before_s = r.stop_s;
        if (r.stop || (r.stop_s && *r.stop_s <= m.s + 0.02)) c.stop = true;
        if (r.no_borrow) c.borrow_left = c.borrow_right = false;
        if (r.no_avoid) c.avoid = false;
        if (r.no_overtake) c.overtake = false;
        if (r.no_reverse) c.reverse = false;
        active.insert(r.id + ":" + r.reason);
        c.restrictions.push_back(std::move(r));
    };
    if (w.stop_requested) {
        Restriction r;
        r.id = "upstream"; r.kind = RuleKind::ExternalStop; r.source = "authority";
        r.stop = true; r.last_s = last; r.reason = "stop_requested";
        r.release = "all_sources_cleared";
        apply(r);
    }
    if (w.weather_required || !w.weather_bands.empty()) {
        if (!w.weather || !space::recent(w, w.weather->header) || w.weather->origin.empty())
            return invalid("weather_unknown");
        const auto& weather = *w.weather;
        if ((!weather.rain_mm_h && !weather.visibility_m) ||
            (weather.rain_mm_h && !space::nonnegative(*weather.rain_mm_h)) ||
            (weather.visibility_m && !space::nonnegative(*weather.visibility_m)))
            return invalid("weather_quality");
        c.expires_ns = std::min(c.expires_ns, space::nanos(weather.header.expires_ms));
        c.events.push_back(std::string(weather.modeled ? "modeled:" : "observed:") + weather.origin);
        std::size_t index = 0;
        for (const auto& band : w.weather_bands) {
            ++index;
            if ((!band.rain_at_least && !band.visibility_at_most) ||
                (band.rain_at_least && (!weather.rain_mm_h || !space::nonnegative(*band.rain_at_least))) ||
                (band.visibility_at_most && (!weather.visibility_m || !space::nonnegative(*band.visibility_at_most))) ||
                !space::nonnegative(band.speed_limit) || !space::nonnegative(band.clearance_m) ||
                !space::nonnegative(band.headway_s))
                return invalid("weather_rule_or_measurement");
            if ((band.rain_at_least && *weather.rain_mm_h < *band.rain_at_least) ||
                (band.visibility_at_most && *weather.visibility_m > *band.visibility_at_most)) continue;
            c.margin_m = std::max(c.margin_m, band.clearance_m);
            c.headway_s = std::max(c.headway_s, band.headway_s);
            Restriction r;
            r.id = "weather_" + std::to_string(index);
            r.kind = RuleKind::Weather; r.source = weather.origin;
            r.last_s = last; r.speed_limit = band.speed_limit;
            r.no_borrow = band.no_borrow; r.stop = !band.speed_limit;
            r.reason = "weather_limit"; r.release = "valid_weather_outside_band";
            apply(r);
        }
    }
    std::set<std::string> seen;
    if (w.body) c.expires_ns = std::min(c.expires_ns, w.body->expires_ns);
    for (const auto& z : w.zones) {
        if (z.id.empty() || !seen.insert(z.id).second || !space::nonnegative(z.first_s) ||
            !space::nonnegative(z.last_s) || z.first_s > z.last_s || z.wait_ns < 0 ||
            z.release_ns < 0 || !space::nonnegative(z.advance_m) ||
            !space::positive(z.stop_tolerance) || (z.speed_limit && !space::nonnegative(*z.speed_limit)) ||
            z.direction < -1 || z.direction > 1) return invalid("invalid_zone:" + z.id);
        if (!matches(w, z)) continue;
        const bool inside = m.s >= z.first_s && m.s <= z.last_s;
        const double preview = std::max(z.advance_m, w.ego.speed * 0.5 +
                                        w.ego.speed*w.ego.speed / (2.*w.vehicle.brake_mps2) + 1.);
        if (!inside && (m.s > z.last_s || m.s + preview < z.first_s)) {
            next.erase(z.id);
            continue;
        }
        if (!z.enabled) {
            if (z.required) return invalid("required_rule_unavailable:" + z.id);
            next.erase(z.id);
            continue;
        }
        Restriction r;
        r.id = z.id; r.kind = z.kind; r.source = rule_name(z.kind);
        r.first_s = z.first_s; r.last_s = z.last_s;
        r.speed_limit = z.speed_limit;
        r.no_borrow = z.no_borrow; r.no_overtake = z.no_overtake;
        r.no_reverse = z.no_reverse; r.no_avoid = z.no_avoid;
        r.reason = r.source;
        r.release = "leave_region";
        auto& v = next[z.id];
        auto& st = v.status;
        const bool entering = inside && !st.inside;
        if (entering) {
            v = Visit{};
            st.visit = ++visit_counter_;
            st.arrived_ns = now;
            st.request = z.id + "/" + std::to_string(st.visit) + "/" + std::to_string(w.ego.header.sequence);
            c.events.push_back("entered:" + st.request);
        } else if (!inside && st.inside) {
            v = Visit{};
        }
        st.inside = inside;
        st.zone = z.id;
        st.decision.clear();
        st.granted = false;
        st.accepted_sequence=0;
        st.accepted_instance.clear();
        st.timing = false;
        switch (z.kind) {
        case RuleKind::UnknownLegacy:
            return invalid("legacy_region_requires_mapping:" + z.id);
        case RuleKind::ExternalStop:
            r.stop = inside;
            r.stop_s = z.first_s;
            r.release = "external_source_clear";
            break;
        case RuleKind::Limit:
            if (!z.speed_limit && !z.no_borrow && !z.no_avoid && !z.no_overtake && !z.no_reverse)
                return invalid("empty_rule:" + z.id);
            break;
        case RuleKind::Dock: {
            if (!inside) continue;
            DockStatus nearest;
            auto quality = distance_for(w, z, nearest, c.expires_ns);
            if (!quality.ok) return invalid(quality.reason);
            c.distances.push_back(nearest);
            r.source = nearest.source;
            if (nearest.cap) r.speed_limit = std::min(r.speed_limit.value_or(space::inf), *nearest.cap);
            r.stop = r.speed_limit && !*r.speed_limit;
            r.release = "fresh_whole_body_clearance";
            break;
        }
        case RuleKind::ObsCheck: {
            if (!inside) continue;
            if (!space::nonnegative(z.detect_front) || !space::nonnegative(z.detect_rear) ||
                !space::nonnegative(z.detect_left) || !space::nonnegative(z.detect_right) ||
                (z.detect_polygon.empty() ?
                   z.detect_front+z.detect_rear<=0. || z.detect_left+z.detect_right<=0. :
                   !valid_polygon(z.detect_polygon)) ||
                !(z.detect_stop || z.no_avoid || z.no_borrow || z.speed_limit))
                return invalid("obs_check_configuration:" + z.id);
            bool hit = false;
            std::set<std::string> current_ids;
            for (const auto& obj : c.objects) {
                if (!detect(w, z, obj)) continue;
                hit = true;
                current_ids.insert(obj.id);
                c.events.push_back("obs_check:" + z.id + ":" + obj.id);
            }
            if (hit) {
                v.detected = true;
                v.clear_since.reset();
                v.detected_ids=std::move(current_ids);
            } else if (v.detected) {
                const bool released=std::all_of(v.detected_ids.begin(),v.detected_ids.end(),
                    [&](const auto& key) {
                        const auto* track=space::track(w,key);
                        return w.confirmed_departures.count(key) ||
                            ((!track || !track->occluded) &&
                             std::any_of(c.objects.begin(),c.objects.end(),
                                         [&](const auto& obj){return obj.id==key;}));
                    });
                if (!released) {
                    v.clear_since.reset();
                    c.events.push_back("obs_check_unobserved:" + z.id);
                } else {
                    if (!v.clear_since) v.clear_since = now;
                    if (now - *v.clear_since >= z.release_ns) {
                        v.detected=false;
                        v.detected_ids.clear();
                    }
                }
            }
            if (!v.detected) {
                c.events.push_back("obs_check_clear:" + z.id);
                continue;
            }
            r.stop = z.detect_stop;
            r.release = "observed_clear_for_duration";
            break;
        }
        case RuleKind::Meeting: {
            bool occupy = false;
            for (const auto& obj : c.objects) {
                if (!obj.dynamic) continue;
                const auto m0 = corridor::project(w.route, obj.pose);
                const auto b = corridor::box(obj, m0);
                if (b.s+b.along >= z.first_s && b.s-b.along <= z.last_s &&
                    std::abs(b.lateral) <= b.across + std::max(w.vehicle.left, w.vehicle.right) +
                                             c.margin_m) occupy = true;
            }
            bool yield = false;
            if (w.negotiation && w.negotiation->zone == z.id) {
                const auto& q = *w.negotiation;
                if (space::live(w, q.header) && q.link_ok && !q.peer.empty() &&
                    q.peer == z.target_mode && q.round && q.round >= v.meeting_round) {
                    v.meeting_round = q.round;
                    c.expires_ns = std::min(c.expires_ns, space::nanos(q.header.expires_ms));
                    yield = !q.own_priority || !q.peer_yields;
                    st.decision = yield ? "coordinated_yield" : "coordinated_priority";
                }
            }
            if (st.decision.empty()) st.decision = "local_observations";
            if (occupy || yield) {
                r.reason = occupy ? "meeting_occupied" : "meeting_yield";
                r.stop_s = std::max(0., z.first_s-w.vehicle.front-w.stop_gap_m);
                r.stop = inside; r.release = "verified_clear_and_priority";
            }
            break;
        }
        case RuleKind::MapWait:
        case RuleKind::Traffic:
        case RuleKind::Localization:
        case RuleKind::Junction: {
            const bool is_junction = z.kind == RuleKind::Junction;
            const bool switch_mode = z.kind == RuleKind::Localization;
            const bool dwell = z.kind == RuleKind::MapWait ||
                (is_junction && (z.mandatory_stop || z.junction == Intersection::StopYield));
            const bool permit = z.kind == RuleKind::Traffic || switch_mode ||
                (is_junction && (z.signal_required || z.junction == Intersection::Controlled));
            if (switch_mode && z.target_mode.empty()) return invalid("missing_mode:" + z.id);
            const bool must_stop = dwell || (switch_mode && !z.moving_switch);
            const bool need_point = must_stop || (permit && !switch_mode) || z.yield_conflict;
            std::optional<StopLocation> point;
            if (need_point) {
                for (const auto& p : z.stops) {
                    if (p.id.empty() || !space::nonnegative(p.s) || p.s < z.first_s ||
                        p.s > z.last_s || p.s > last) return invalid("invalid_stop_point:" + z.id);
                    if (!p.edge.empty() && p.edge != space::sample(w.route, p.s).edge) continue;
                    if (point) return invalid("ambiguous_stop_point:" + z.id);
                    point = p;
                }
                if (!point) return invalid("no_stop_point:" + z.id);
                st.stop_id = point->id;
            }
            const double stop = point ? point->s : z.first_s;
            const bool at_point = inside && std::abs(m.s-stop) <= z.stop_tolerance;
            if (must_stop && !st.complete) {
                if (at_point && space::measured_stop(w) &&
                    space::nanos(w.control->header.stamp_ms) >= st.arrived_ns) {
                    if (!v.stopped_since) v.stopped_since = now;
                    const auto elapsed = now - *v.stopped_since;
                    st.remaining_ns = elapsed >= z.wait_ns ? 0 : z.wait_ns - elapsed;
                    st.complete = !st.remaining_ns;
                    st.timing = !st.complete;
                } else {
                    v.stopped_since.reset();
                    st.remaining_ns = z.wait_ns;
                }
            }
            // The trusted positioning coordinator verifies the active fix
            // before LD, then binds a new request to the visit created here.
            // A live original fix permits only this rolling handover. It is
            // not a target-mode ACK and cannot be cached as a grant.
            const bool rolling = switch_mode && z.moving_switch;
            bool handover = false;
            if (rolling && inside) {
                v.grant.reset(); // active target fixes must also be renewed
                const VisitSignal* proof = nullptr;
                for (const auto& e : w.signals) {
                    if (e.zone != z.id || (e.header.source != "localization_current" &&
                                          e.header.source != "localization")) continue;
                    if (proof) return invalid("ambiguous_localization:" + z.id);
                    proof = &e;
                }
                // An old target ACK on a new visit is rejected by the
                // permission matcher below, leaving the stop in force.
                if (proof && !(entering && proof->header.source == "localization")) {
                    const auto& h = proof->header;
                    if (!space::recent(w, h) || h.instance != id.task ||
                        h.sequence != w.ego.header.sequence || h.stamp_ms != w.ego.header.stamp_ms ||
                        space::nanos(h.stamp_ms) != now || !proof->quality_ok || !proof->continuous)
                        return invalid("unverified_rolling_fix:" + z.id);
                    if (h.source == "localization_current") {
                        const bool bound = entering ?
                            proof->visit == 0 && proof->request.empty() :
                            proof->visit == st.visit && proof->request == st.request &&
                            v.last_signal.source == h.source &&
                            h.sequence == v.last_signal.sequence + 1 &&
                            h.stamp_ms > v.last_signal.stamp_ms;
                        if (!bound || proof->granted || proof->mode.empty() ||
                            proof->mode == z.target_mode)
                            return invalid("unbound_rolling_fix:" + z.id);
                        v.last_signal = h;
                        handover = true;
                        c.expires_ns = std::min(c.expires_ns, space::nanos(h.expires_ms));
                        c.events.push_back("rolling_handover:" + st.request + ":" + proof->mode);
                    }
                }
            }
            if (permit) {
                if (v.grant && !space::live(w, v.grant->header)) v.grant.reset();
                const std::string source = switch_mode ? "localization" : is_junction ? "signal" : "traffic";
                for (const auto& e : w.signals) {
                    const auto& h = e.header;
                    if (h.source != source) {
                        if (h.source == "crosscheck_control" || h.source == "nocheck")
                            c.events.push_back("obsolete_permission_rejected");
                        continue;
                    }
                    if (!inside || (rolling && entering) || e.zone != z.id ||
                        e.visit != st.visit || e.request != st.request ||
                        !space::live(w, h) || space::nanos(h.stamp_ms) < st.arrived_ns ||
                        (!z.moving_switch && switch_mode && !st.complete) ||
                        (v.last_signal.instance == h.instance && h.sequence <= v.last_signal.sequence)) {
                        c.events.push_back("rejected_" + source + ":" + e.zone);
                        continue;
                    }
                    if (v.last_signal.sequence && h.stamp_ms < v.last_signal.stamp_ms) {
                        c.events.push_back("outdated_" + source + ":" + e.zone);
                        continue;
                    }
                    v.last_signal = h;
                    if (e.granted && (!switch_mode || (e.mode == z.target_mode &&
                        e.quality_ok && e.continuous))) v.grant = e;
                    else {
                        v.grant.reset();
                        c.events.push_back("denied_" + source + ":" + z.id + ":" +
                                           std::to_string(h.sequence));
                    }
                }
                if (v.grant) {
                    st.granted = true;
                    st.accepted_sequence=v.grant->header.sequence;
                    st.accepted_instance=v.grant->header.instance;
                    c.expires_ns = std::min(c.expires_ns, space::nanos(v.grant->header.expires_ms));
                }
            }
            if ((must_stop && !st.complete) || (permit && !st.granted && !handover) || z.yield_conflict) {
                r.stop_s = stop;
                if (switch_mode && !point && !inside) r.stop_s.reset();
                if (switch_mode && !point && inside) r.stop = true;
                r.release = (must_stop && !st.complete) ? "measured_stop_and_dwell" :
                             z.yield_conflict ? "conflict_clear" : "matching_current_authorization";
                st.decision = r.release;
            } else st.decision = handover ? "rolling_handover" : "rule_satisfied";
            break;
        }
        default:
            return invalid("unsupported_rule:" + z.id);
        }
        c.visits.push_back(st);
        if (r.stop || r.stop_s || r.speed_limit || r.no_borrow || r.no_avoid ||
            r.no_overtake || r.no_reverse) apply(r);
    }
    for (const auto& v : next) {
        if (!seen.count(v.first) && v.second.status.inside)
            return invalid("active_rule_disappeared:" + v.first);
    }
    c.passages = space::passages(w, c);
    for (const auto& p : c.passages) {
        Restriction r;
        r.id = "corridor_" + std::to_string(p.entry_s);
        r.kind = RuleKind::Corridor; r.source = "measured_geometry";
        r.reason = p.geometric ? "kinematics_unassessed" : "corridor_blocked";
        r.first_s = p.entry_s; r.last_s = p.exit_s;
        if (!p.geometric) {
            r.stop_s = std::max(0., p.entry_s - w.vehicle.front - w.stop_gap_m);
            r.release = "whole_body_clearance";
        } else r.release = "exit_corridor";
        apply(r);
    }
    c.valid = true;
    c.speed_limit = cap_at(w, c, m.s);
    if (!c.speed_limit) c.stop = true;
    c.state = c.stop || c.stop_before_s ? SceneState::Waiting :
              c.restrictions.empty() ? SceneState::Normal : SceneState::Restricted;
    for (const auto& p : c.passages) if (!p.geometric) c.state = SceneState::Blocked;
    for (auto& r : c.restrictions) {
        r.expires_ns = c.expires_ns;
        if (!c.reason.empty()) c.reason += ",";
        c.reason += r.id + ":" + r.reason;
    }
    if (c.reason.empty()) c.reason = c.stop ? "zero_speed_limit" : "clear";
    for (const auto& r : active_) if (!active.count(r)) c.events.push_back("ended:" + r);
    for (const auto& r : active) if (!active_.count(r)) c.events.push_back("began:" + r);
    c.header.expires_ms = c.expires_ns / scene_ms;
    if (c.header.expires_ms <= c.header.stamp_ms) return invalid("no_validity_remaining");
    last_ns_ = now;
    last_ego_ = w.ego.header;
    last_obs_ = w.observations.header;
    active_ = std::move(active);
    visits_ = std::move(next);
    return c;
}
} // namespace p2::product
