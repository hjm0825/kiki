#include "road_detail.hpp"

namespace p2::product::road_detail {
namespace {
Pose point(const Json& coords) {
    const auto& a = coords.list();
    require(a.size() == 2 || (a.size() == 3 && a[2].real() == 0.), "unsupported_coordinate_or_elevation");
    Pose p{a[0].real(), a[1].real(), 0.};
    require(std::abs(p.x) <= 1e8 && std::abs(p.y) <= 1e8, "coordinate_range");
    return p;
}
std::vector<Pose> line(const Json& array) {
    std::vector<Pose> result;
    for (const auto& c : array.list()) {
        const auto p = point(c);
        if (!result.empty()) require(distance(result.back(), p) > 1e-6, "duplicate_vertex");
        result.push_back(p);
    }
    require(result.size() >= 2, "insufficient_geometry");
    return result;
}
std::map<std::string, std::string> properties(const Json& t) {
    std::map<std::string, std::string> result;
    for (const auto& [k, v] : t.fields) {
        require((v.type != Json::Array && v.type != Json::Object) || !v.text.empty(), "extension_size:" + k);
        result.emplace(k, v.text);
    }
    return result;
}
double weight(const Json& p) {
    const auto& extension = p.has("selfDefine") ? p.at("selfDefine") : p;
    require(extension.type == Json::Object, "bad_extension");
    double factor = 1.;
    if (extension.has("weight") || p.has("weight")) {
        const auto& v = extension.has("weight") ? extension.at("weight") : p.at("weight");
        factor = v.type == Json::String ? number(v.str()) : v.real();
    } else {
        const auto name = p.get("name");
        const auto i = name.find("weight");
        if (i != std::string::npos && name.size() > i + 6) {
            const auto first = name.data() + i + 6;
            int n{};
            const auto r = std::from_chars(first, name.data() + name.size(), n);
            require(r.ec == std::errc{} && n >= 0, "invalid_named_weight");
            factor = n / 10.;
        }
    }
    require(factor >= 0. && factor <= 10000., "weight_range");
    return factor;
}
std::vector<Pose> arc(const std::vector<Pose>& v, double radius) {
    require(v.size() == 2 && std::abs(radius) < 1e8, "invalid_radius");
    const auto& a = v.front();
    const auto& b = v.back();
    const double chord = distance(a, b), r = std::abs(radius);
    require(chord <= 2 * r, "impossible_radius");
    const double h = std::copysign(std::sqrt(r*r - chord*chord/4), radius);
    const double x = (a.x+b.x)/2 - (b.y-a.y)*h/chord;
    const double y = (a.y+b.y)/2 + (b.x-a.x)*h/chord;
    const double start = std::atan2(a.y-y, a.x-x), angle = 2*std::asin(chord/(2*radius));
    const auto n = integer(std::max(2., std::ceil(r*std::abs(angle)/.05)), 2, 1000000);
    std::vector<Pose> path{a};
    for (int i=1; i<n; ++i) {
        const double theta = start + angle*i/n;
        path.push_back({x+r*std::cos(theta), y+r*std::sin(theta), 0.});
    }
    path.push_back(b);
    return path;
}
void expand(RoadNetwork& out, const Edge& edge, const RoadTraits& traits, int direct) {
    bool first = true;
    for (bool against : {false, true}) {
        const int permissions = against ? (direct-100)%4 : (direct-100)/4;
        for (bool reverse : {false, true}) {
            if (!(permissions & (reverse ? 1 : 2))) continue;
            Edge e = edge;
            RoadTraits t = traits;
            t.reverse = reverse;
            t.against = against;
            if (!first) e.id += std::string(against ? "@back" : "@along") + (reverse ? ":R" : ":F");
            if (against) {
                std::reverse(e.center.begin(), e.center.end());
                std::swap(e.from, e.to);
                std::swap(e.left, e.right);
                std::swap(t.extra_left, t.extra_right);
                std::reverse(t.widths.begin(), t.widths.end());
                for (auto& w : t.widths) {
                    w.fraction = 1. - w.fraction;
                    std::swap(w.left, w.right);
                }
            }
            add_directed(out, std::move(e), std::move(t));
            first = false;
        }
    }
    if (first) {
        auto closed = edge;
        closed.closed = true;
        add_directed(out, std::move(closed), traits);
    }
}
void add_geometry(RoadNetwork& out, const Json& p, const Json& g, const std::string& id) {
    const auto kind = g.at("type").str();
    const auto& coords = g.at("coordinates");
    if (kind == "Point") {
        Pose v = point(coords);
        v.yaw = p.get_number("yaw", 0.);
        out.graph.nodes.push_back({id, v});
        out.node_properties.emplace(id, properties(p));
        return;
    }
    if (kind == "Polygon") {
        require(coords.list().size() == 1, "unsupported_polygon_holes:" + id);
        Area area;
        area.id = id;
        area.ring = line(coords.list()[0]);
        area.properties = properties(p);
        const auto type = integer(p.get_number("type", 0), 0, 4);
        area.kind = p.get("category", p.get("name"));
        if (type == 2) area.kind = "forbidden";
        else if (area.kind.empty() && type == 3) area.kind = "intersection";
        else if (area.kind.empty() && type == 4) area.kind = "speed";
        require(named(area.kind), "area_use_missing:" + id);
        if (area.kind == "platform") {
            require(p.at("height").real() >= 0. && p.at("safety_distance").real() >= 0.,
                    "invalid_dock:" + id);
            integer(p.at("stage").real(), 0, 2);
        }
        out.areas.push_back(std::move(area));
        return;
    }
    require(kind == "LineString" || kind == "MultiPoint", "unsupported_geometry:" + id);
    auto center = line(coords);
    if (kind == "MultiPoint") center = sample_curve(center);
    const double radius = p.get_number("radius", 0.);
    if (radius != 0.) center = arc(center, radius);
    const auto linetype = p.get("linetype", "normal");
    if (linetype == "boundary" || linetype == "zone") {
        out.boundaries.emplace(id, std::move(center));
        return;
    }
    require(linetype == "normal", "unsupported_line:" + id);
    RoadTraits t;
    t.source_id = t.road_id = id;
    t.weight = weight(p);
    t.chassis = integer(p.get_number("chassistype", 0), 0, 65535);
    t.control = integer(p.get_number("controltype", 0), 0, 65535);
    t.planner = integer(p.get_number("plantype", 0), 0, 65535);
    t.base_width = p.at("lanewidth").real();
    require(positive(t.base_width), "invalid_base_width:" + id);
    t.extra_left = integer(p.at("leftlanenum").real(), 0, 1024);
    t.extra_right = integer(p.at("rightlanenum").real(), 0, 1024);
    t.properties = properties(p);
    if (p.has("boundary")) {
        for (const auto& q : p.at("boundary").list()) {
            const auto& a = q.list();
            require(a.size() == 3, "invalid_width_station:" + id);
            t.widths.push_back({a[0].real(), a[1].real(), a[2].real()});
        }
        require(t.widths.size() >= 2, "invalid_width_count:" + id);
    }
    Edge e;
    e.id = id;
    e.from = p.at("startid").str();
    e.to = p.at("endid").str();
    e.speed_limit = p.at("maxspeed").real();
    e.left = (.5 + t.extra_left) * t.base_width;
    e.right = (.5 + t.extra_right) * t.base_width;
    e.center = std::move(center);
    const auto direct = integer(p.at("direct").real(), 100, 115);
    expand(out, e, t, direct);
}
} // namespace

void add_directed(RoadNetwork& out, Edge e, RoadTraits t) {
    require(out.traits.emplace(e.id, std::move(t)).second, "duplicate_traversal:" + e.id);
    out.graph.edges.push_back(std::move(e));
}

std::vector<Pose> sample_curve(const std::vector<Pose>& controls) {
    require(controls.size() >= 2 && controls.size() <= 16, "unsupported_curve_degree");
    double poly = 0.;
    for (std::size_t i = 1; i < controls.size(); ++i) poly += distance(controls[i-1], controls[i]);
    const int n = integer(std::max(4., std::ceil(poly/.05)), 4, 1000000);
    std::vector<Pose> points;
    points.reserve(static_cast<std::size_t>(n)+1);
    for (int i = 0; i <= n; ++i) {
        const double t = static_cast<double>(i)/n;
        auto tmp = controls;
        for (std::size_t k = tmp.size()-1; k; --k) {
            for (std::size_t j=0; j<k; ++j) {
                tmp[j].x = (1.-t)*tmp[j].x + t*tmp[j+1].x;
                tmp[j].y = (1.-t)*tmp[j].y + t*tmp[j+1].y;
            }
        }
        points.push_back(tmp.front());
    }
    return points;
}

RoadNetwork geojson(std::string_view bytes) {
    const auto doc = parse_json(bytes);
    require(doc.get("type") == "FeatureCollection", "bad_geojson");
    require(!doc.has("crs"), "explicit_coordinate_transform_required");
    RoadNetwork out;
    std::set<std::string> ids;
    for (const auto& feature : doc.at("features").list()) {
        require(feature.get("type") == "Feature", "invalid_feature");
        const auto& p = feature.at("properties");
        const auto id = p.at("id").str();
        require(named(id) && ids.insert(id).second, "duplicate_or_empty_feature:" + id);
        add_geometry(out, p, feature.at("geometry"), id);
    }
    return out;
}

} // namespace p2::product::road_detail
