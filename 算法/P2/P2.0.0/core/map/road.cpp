#include "road_detail.hpp"
#include <p2/map.hpp>

#include <cstring>
#include <type_traits>

namespace p2::product {
using road_detail::named;
using road_detail::positive;
using road_detail::require;

namespace road_detail {
namespace {
double cross(const Pose& a, const Pose& b, const Pose& c) {
    return (b.x-a.x)*(c.y-a.y)-(c.x-a.x)*(b.y-a.y);
}
bool on_line(const Pose& a, const Pose& b, const Pose& p) {
    return std::abs(cross(a,b,p)) <= 1e-9 && p.x >= std::min(a.x,b.x)-1e-9 &&
           p.x <= std::max(a.x,b.x)+1e-9 && p.y >= std::min(a.y,b.y)-1e-9 && p.y <= std::max(a.y,b.y)+1e-9;
}
bool intersects(const Pose& a, const Pose& b, const Pose& c, const Pose& d) {
    if (on_line(a,b,c) || on_line(a,b,d) || on_line(c,d,a) || on_line(c,d,b)) return true;
    return (cross(a,b,c)>0.) != (cross(a,b,d)>0.) && (cross(c,d,a)>0.) != (cross(c,d,b)>0.);
}
bool inside(const Pose& p, const std::vector<Pose>& ring) {
    bool in = false;
    for (std::size_t i=1; i<ring.size(); ++i) {
        const auto& a = ring[i-1];
        const auto& b = ring[i];
        if (on_line(a,b,p)) return true;
        if ((a.y>p.y)!=(b.y>p.y) && p.x < a.x + (p.y-a.y)*(b.x-a.x)/(b.y-a.y)) in = !in;
    }
    return in;
}
} // namespace

void validate_ring(const std::vector<Pose>& v, const std::string& id) {
    require(v.size() >= 4 && v.size() <= 4097 && distance(v.front(),v.back()) <= 1e-8,
            "invalid_or_unclosed_ring:" + id);
    double area = 0.;
    for (std::size_t i=1; i<v.size(); ++i) {
        require(valid(v[i-1]) && valid(v[i]) && distance(v[i-1],v[i]) > 1e-6, "bad_vertex:" + id);
        area += cross(v.front(),v[i-1],v[i]);
        for (std::size_t j=i+2; j<v.size(); ++j) {
            if (i == 1 && j == v.size()-1) continue;
            require(!intersects(v[i-1],v[i],v[j-1],v[j]), "self_intersection:" + id);
        }
    }
    require(std::isfinite(area) && std::abs(area)>1e-9, "degenerate_polygon:" + id);
}

std::vector<std::string> intersected(const RoadNetwork& net, const std::vector<Pose>& ring) {
    std::set<std::string> hit;
    for (const auto& e : net.graph.edges) {
        bool match = !e.center.empty() && inside(e.center.front(),ring);
        for (std::size_t i=1; !match && i<e.center.size(); ++i)
            for (std::size_t j=1; !match && j<ring.size(); ++j)
                match = intersects(e.center[i-1],e.center[i],ring[j-1],ring[j]);
        if (match) hit.insert(original_edge(net,e.id));
    }
    return {hit.begin(), hit.end()};
}
} // namespace road_detail

namespace {
// Architecture-independent content revision. Paths, clocks, process addresses and
// std::hash are deliberately excluded. This is a version key, not an authorization.
class RevisionBuilder {
public:
    void integer(Revision n) {
        for (int i=0; i<8; ++i) {
            byte(static_cast<unsigned char>(n & 255));
            n >>= 8;
        }
    }
    void real(double x) {
        static_assert(sizeof(double)==8 && std::numeric_limits<double>::is_iec559, "IEEE-754 required");
        Revision n{};
        std::memcpy(&n, &x, sizeof(n));
        integer(n);
    }
    void text(std::string_view value) {
        integer(value.size());
        for (unsigned char c : value) byte(c);
    }
    Revision value() const { return key ? key : 1; }
private:
    Revision key{14695981039346656037ULL};
    void byte(unsigned char x) { key = (key ^ x) * 1099511628211ULL; }
};

Revision scene_revision(const SceneConfig& scene) {
    RevisionBuilder sum;
    sum.text("p2-scene-v1");
    sum.text(scene.frame);
    sum.text(scene.revision_label);
    sum.integer(scene.rules.size());
    for (const auto& r : scene.rules) {
        sum.text(r.id); sum.text(r.edge); sum.integer(static_cast<Revision>(r.type));
        sum.real(r.fraction); sum.integer(r.wait_ns); sum.integer(r.direction);
        sum.text(r.vehicle); sum.text(r.task); sum.text(r.mode);
        sum.integer(bool(r.speed_limit)); if (r.speed_limit) sum.real(*r.speed_limit);
    }
    sum.integer(scene.areas.size());
    for (const auto& a : scene.areas) {
        sum.text(a.id); sum.text(a.kind); sum.integer(a.unresolved);
        sum.integer(a.ring.size());
        for (const auto& p : a.ring) { sum.real(p.x); sum.real(p.y); sum.real(p.yaw); }
        sum.integer(a.edges.size());
        for (const auto& e : a.edges) sum.text(e);
        sum.integer(a.properties.size());
        for (const auto& [k,v] : a.properties) { sum.text(k); sum.text(v); }
    }
    sum.integer(scene.verified_legacy.size());
    for (const auto& [id,type] : scene.verified_legacy) { sum.text(id); sum.integer(static_cast<Revision>(type)); }
    sum.integer(scene.permissions.size());
    for (const auto& [id,p] : scene.permissions) {
        sum.text(id); sum.integer(p.borrow_left); sum.integer(p.borrow_right);
        sum.integer(p.cross_left); sum.integer(p.cross_right);
    }
    sum.integer(scene.widths.size());
    for (const auto& [id,profile] : scene.widths) {
        sum.text(id); sum.integer(profile.size());
        for (const auto& w : profile) { sum.real(w.fraction); sum.real(w.left); sum.real(w.right); }
    }
    return sum.value();
}

void configure(RoadNetwork& net, const SceneConfig& scene) {
    require(scene.frame == net.frame, "scene_frame_mismatch");
    net.rules = scene.rules;
    net.verified_legacy = scene.verified_legacy;
    net.areas.insert(net.areas.end(), scene.areas.begin(), scene.areas.end());
    for (auto& area : net.areas) {
        road_detail::validate_ring(area.ring, area.id);
        const auto affected = road_detail::intersected(net,area.ring);
        if (area.edges.empty()) area.edges = affected;
        else for (const auto& edge : area.edges)
            require(std::find(affected.begin(),affected.end(),edge) != affected.end(), "area_edge_mismatch:" + edge);
        if (area.kind == "check" || area.kind == "nocheck")
            area.unresolved = !scene.verified_legacy.count(area.id);
    }
    for (const auto& [id, profile] : scene.widths) {
        require(profile.size() >= 2, "missing_width_stations:" + id);
        bool matched = false;
        for (auto& [key,t] : net.traits) {
            if (t.source_id != id) continue;
            matched = true;
            auto v = profile;
            if (t.against) {
                std::reverse(v.begin(),v.end());
                for (auto& row : v) {
                    row.fraction = 1.-row.fraction;
                    std::swap(row.left,row.right);
                }
            }
            if (!t.widths.empty()) {
                require(t.widths.size() == v.size(), "conflicting_width:" + key);
                for (std::size_t i=0; i<v.size(); ++i)
                    require(std::abs(t.widths[i].fraction-v[i].fraction) <= 1e-9 &&
                            std::abs(t.widths[i].left-v[i].left) <= 1e-9 &&
                            std::abs(t.widths[i].right-v[i].right) <= 1e-9, "conflicting_width:" + key);
            }
            t.widths = std::move(v);
        }
        require(matched, "unknown_width_edge:" + id);
    }
    for (const auto& [id, access] : scene.permissions) {
        const auto it = net.traits.find(id);
        require(it != net.traits.end(), "unknown_permission_edge:" + id);
        it->second.access = access;
    }
    for (auto& e : net.graph.edges) {
        const auto& t = net.traits.at(e.id);
        if (!t.widths.empty()) {
            e.left = t.widths.front().left;
            e.right = t.widths.front().right;
        }
        e.borrow_left = t.access.borrow_left && t.access.cross_left;
        e.borrow_right = t.access.borrow_right && t.access.cross_right;
    }
}

void validate_area_rules(const RoadNetwork& net, const std::set<std::string>& sources) {
    std::set<std::string> ids, legacy;
    for (const auto& area : net.areas) {
        require(named(area.id) && named(area.kind) && ids.insert(area.id).second, "invalid_area:" + area.id);
        road_detail::validate_ring(area.ring,area.id);
        for (const auto& edge : area.edges) require(sources.count(edge), "unknown_area_edge:" + edge);
        if (area.kind == "check" || area.kind == "nocheck") {
            require(area.unresolved != bool(net.verified_legacy.count(area.id)), "legacy_use_unverified:" + area.id);
            legacy.insert(area.id);
        }
    }
    for (const auto& [id, type] : net.verified_legacy) {
        require(legacy.count(id) && (type == RoadEventType::Traffic ||
                type == RoadEventType::Intersection || type == RoadEventType::ObstacleCheck),
                "unsupported_legacy_mapping:" + id);
    }
    for (const auto& r : net.rules) {
        require(named(r.id) && ids.insert(r.id).second && sources.count(r.edge), "bad_rule_identity:" + r.id);
        require(r.fraction >= 0. && r.fraction <= 1. && r.direction >= -1 && r.direction <= 1,
                "bad_event_station:" + r.id);
        require(r.type >= RoadEventType::Stop && r.type <= RoadEventType::Dock,
                "unsupported_event_kind:" + r.id);
        require(r.wait_ns >= 0 && (r.type == RoadEventType::Wait || !r.wait_ns), "invalid_wait:" + r.id);
        require(!r.speed_limit || (std::isfinite(*r.speed_limit) && *r.speed_limit >= 0.), "invalid_speed:" + r.id);
        require(r.type != RoadEventType::Localization || named(r.mode), "missing_localization_mode:" + r.id);
        if (r.type == RoadEventType::Localization) {
            for (const auto& other : net.rules) {
                if (other.type != r.type || other.id == r.id || other.edge != r.edge || other.mode == r.mode ||
                    std::abs(other.fraction-r.fraction) > 1e-9 || other.direction*r.direction < 0) continue;
                if (!r.vehicle.empty() && !other.vehicle.empty() && r.vehicle != other.vehicle) continue;
                if (!r.task.empty() && !other.task.empty() && r.task != other.task) continue;
                throw std::invalid_argument("conflicting_localization:" + r.id + ":" + other.id);
            }
        }
    }
}
} // namespace

Check validate_network(const RoadNetwork& net) {
    if (const auto status = validate_map(net.graph); !status.ok) return status;
    try {
        require(net.frame == "map" && !net.graph.edges.empty(), "missing_drivable_map");
        std::set<std::string> sources, traversals;
        for (const auto& e : net.graph.edges) {
            sources.insert(original_edge(net,e.id));
            traversals.insert(e.id);
        }
        for (const auto& [id,t] : net.traits) {
            require(traversals.count(id) && named(t.source_id) && t.weight >= 0. && t.weight <= 10000.,
                    "bad_road_traits:" + id);
            require(t.extra_left >= 0 && t.extra_right >= 0 && positive(t.base_width), "bad_base_width:" + id);
            if (t.widths.empty()) continue;
            require(t.widths.size() >= 2 && t.widths.front().fraction == 0. && t.widths.back().fraction == 1.,
                    "incomplete_width:" + id);
            double last = -1.;
            for (const auto& w : t.widths) {
                require(w.fraction > last && positive(w.left) && positive(w.right), "invalid_width:" + id);
                last = w.fraction;
            }
        }
        validate_area_rules(net, sources);
        return {true,"map_valid"};
    } catch (const std::invalid_argument& e) { return {false,e.what()}; }
}

WidthStation road_width(const Edge& e, const RoadTraits& t, double fraction) {
    if (!(fraction >= 0. && fraction <= 1.)) return {fraction,0.,0.};
    if (t.widths.empty()) return {fraction,e.left,e.right};
    for (std::size_t i=1; i<t.widths.size(); ++i) {
        const auto& a = t.widths[i-1];
        const auto& b = t.widths[i];
        if (fraction >= a.fraction && fraction <= b.fraction && b.fraction > a.fraction) {
            const double u = (fraction-a.fraction)/(b.fraction-a.fraction);
            return {fraction,a.left + u*(b.left-a.left),a.right + u*(b.right-a.right)};
        }
    }
    return {fraction,0.,0.};
}
std::string original_edge(const RoadNetwork& net, const std::string& id) {
    const auto it = net.traits.find(id);
    return it == net.traits.end() ? id : it->second.source_id;
}
Check MapStore::fail(std::string reason) {
    status_.state = active_ ? MapState::UpdateFailed : MapState::Unavailable;
    ++status_.notification;
    status_.reason = std::move(reason);
    return {false,status_.reason};
}
Check MapStore::install(const RoadNetwork& net) {
    status_.candidate_map = net.graph.map;
    status_.candidate_scene = net.graph.scene;
    const auto checked = validate_network(net);
    if (!checked.ok) return fail(checked.reason);
    active_ = std::make_shared<const RoadNetwork>(net);
    status_.map = net.graph.map;
    status_.scene = net.graph.scene;
    status_.state = MapState::Ready;
    ++status_.notification;
    status_.reason = "map_active";
    return {true,status_.reason};
}
Check MapStore::load(MapFormat format, std::string_view bytes, const SceneConfig& scene) {
    RevisionBuilder sum;
    sum.text("p2-map-v1");
    sum.integer(static_cast<Revision>(format));
    sum.text(bytes);
    status_.candidate_map = sum.value();
    status_.candidate_scene = scene_revision(scene);
    try {
        require(format == MapFormat::GeoJson || format == MapFormat::OpenDrive, "unsupported_format");
        auto next = format == MapFormat::GeoJson ? road_detail::geojson(bytes) : road_detail::opendrive(bytes);
        next.graph.map = status_.candidate_map;
        next.graph.scene = status_.candidate_scene;
        configure(next, scene);
        return install(next);
    } catch (const std::invalid_argument& e) { return fail(e.what()); }
}
bool MapStore::changed_since(Revision n) const noexcept { return n != status_.notification; }
Check MapStore::check_active(Revision map, Revision scene) const {
    if (!active_ || status_.state != MapState::Ready) return {false,"map_revalidation_required"};
    if (active_->graph.map != map || active_->graph.scene != scene) return {false,"map_or_scene_changed"};
    return {true,"map_match"};
}

Check BlockageBook::ordered(std::int64_t now) const {
    if (closed_) return {false, "host_stopped"};
    if (now < 0 || (!log_.empty() && now < log_.back().stamp_ns)) return {false, "clock_regression"};
    return {true,"ordered"};
}
Check BlockageBook::confirm(const RoadNetwork& net, const RoadBlockage& item, std::int64_t now) {
    const auto status = ordered(now);
    if (!status.ok) return status;
    if (!named(item.id) || !named(item.reason) || !named(item.evidence) || item.map != net.graph.map ||
        !item.map || item.detected_ns < 0 || item.detected_ns > now ||
        !(item.begin >= 0. && item.end <= 1. && item.begin < item.end))
        return {false,"bad_confirmation"};
    if (std::none_of(net.graph.edges.begin(),net.graph.edges.end(),
            [&](const Edge& e){ return original_edge(net,e.id) == item.edge; }))
        return {false,"unknown_blocked_edge"};
    if (!used_.insert(item.id).second) return {false,"duplicate_blockage"};
    active_.emplace(item.id,item);
    log_.push_back({BlockAction::Confirm,item,"NAV",now});
    return {true,"confirmed"};
}
Check BlockageBook::hint(const std::string& id, std::int64_t now) {
    const auto status = ordered(now);
    if (!status.ok) return status;
    if (!active_.count(id)) return {false,"unknown_blockage"};
    log_.push_back({BlockAction::Hint,active_.at(id),"observation",now});
    return {true,"manual_clear_required"};
}
Check BlockageBook::clear(const std::string& id, const std::string& actor, std::int64_t now) {
    const auto status = ordered(now);
    if (!status.ok) return status;
    if (!named(actor) || !active_.count(id)) return {false,"unknown_actor_or_blockage"};
    log_.push_back({BlockAction::Clear,active_.at(id),actor,now});
    active_.erase(id);
    return {true,"selected_closure_cleared"};
}
Check BlockageBook::shutdown(std::int64_t now) {
    const auto status = ordered(now);
    if (!status.ok) return status;
    log_.push_back({BlockAction::Shutdown,{},"host",now});
    closed_ = true;
    active_.clear();
    return {true,"boot_ended"};
}
std::vector<RoadBlockage> BlockageBook::active() const {
    std::vector<RoadBlockage> items;
    for (const auto& [id,b] : active_) { (void)id; items.push_back(b); }
    return items;
}
} // namespace p2::product
