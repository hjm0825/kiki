#include "road_detail.hpp"

namespace p2::product::road_detail {
namespace {
constexpr double join_eps = 1e-6;
using Roads = std::map<std::string, const Tag*>;

double speed(const Tag& tag) {
    const auto unit = tag.attrs.count("unit") ? tag.get("unit") : "m/s";
    require(unit == "m/s" || unit == "km/h" || unit == "mph", "unsupported_speed_unit");
    const double v = tag.real("max");
    require(positive(v), "invalid_speed");
    return unit == "m/s" ? v : unit == "km/h" ? v / 3.6 : v * .44704;
}

std::vector<Pose> geometry(const Tag& road, double length) {
    std::vector<Pose> path;
    double done = 0.;
    for (const auto& g : road.one("planView").children) {
        require(g.name == "geometry" && g.children.size() == 1 &&
                std::abs(g.real("s") - done) <= join_eps, "invalid_plan_view");
        const auto& shape = g.children[0];
        const double x = g.real("x"), y = g.real("y"), theta = g.real("hdg"), len = g.real("length");
        require(positive(len) && len <= 1e6, "geometry_length");
        const auto n = shape.name == "line" ? 1 : integer(std::max(4., std::ceil(len/.05)), 4, 1000000);
        const double c = std::cos(theta), s = std::sin(theta);
        const auto world = [&](double u, double v) {
            return Pose{x + c*u - s*v, y + s*u + c*v, 0.};
        };
        double measured = 0.;
        for (int i=0; i<=n; ++i) {
            const double t = static_cast<double>(i)/n;
            Pose p;
            if (shape.name == "line") p = world(t*len, 0.);
            else if (shape.name == "arc") {
                const double k = shape.real("curvature");
                require(k != 0. && std::abs(k) <= 10., "invalid_curvature");
                const auto a = t*len*k;
                p = world(std::sin(a)/k, (1.-std::cos(a))/k);
            } else if (shape.name == "paramPoly3" && shape.get("pRange") == "normalized") {
                auto polynomial = [&](const std::string& axis) {
                    return shape.real("a"+axis) + t*(shape.real("b"+axis) +
                        t*(shape.real("c"+axis) + t*shape.real("d"+axis)));
                };
                p = world(polynomial("U"), polynomial("V"));
            } else throw std::invalid_argument("unsupported_xodr_geometry:" + shape.name);
            require(valid(p) && std::abs(p.x) <= 1e8 && std::abs(p.y) <= 1e8, "invalid_coordinate");
            if (!i && !path.empty()) {
                require(distance(path.back(), p) <= join_eps, "discontinuous_plan_view");
                continue;
            }
            if (i) measured += distance(path.back(), p);
            path.push_back(p);
        }
        require(std::abs(measured-len) <= std::max(.001, len*.0001), "xodr_geometric_length_mismatch");
        done += len;
    }
    require(path.size() >= 2 && std::abs(done - length) <= join_eps, "xodr_length_mismatch");
    return path;
}

struct Profile {
    std::vector<double> station, value;
    void load(const Tag& parent, const std::string& name, double length) {
        double previous_s{}, slope{}, a{};
        for (const auto& tag : parent.children) {
            if (tag.name != name) continue;
            const double current = tag.real(name == "width" ? "sOffset" : "s");
            require(current < length && (station.empty() ? current == 0. : current > previous_s),
                    "bad_width_station");
            require(tag.real("c") == 0. && tag.real("d") == 0., "nonlinear_width_unsupported");
            if (!station.empty())
                require(std::abs(a + slope*(current - previous_s) - tag.real("a")) < join_eps,
                        "width_discontinuity");
            a = tag.real("a");
            slope = tag.real("b");
            previous_s = current;
            station.push_back(current / length);
            value.push_back(a);
        }
        if (!station.empty()) {
            station.push_back(1.);
            value.push_back(a+slope*(length-previous_s));
        }
    }
};

void lanes(const Tag& road, double length, Edge& edge, RoadTraits& t) {
    const auto& list = road.one("lanes");
    const auto& section = list.one("laneSection");
    require(section.real("s") == 0. && !section.find("left"), "unsupported_lane_layout");
    const auto& group = section.one("right");
    const auto& center = section.one("center").one("lane");
    require(center.get("id") == "0" && center.get("type") == "none", "invalid_lane_center");
    Profile offset, width;
    offset.load(list, "laneOffset", length);
    const auto count = group.children.size();
    require(count && count <= 64, "invalid_lane_count");
    double base_limit = std::numeric_limits<double>::infinity();
    if (const auto* type = road.find("type")) {
        require(type->real("s") == 0., "speed_station");
        if (const auto* sign = type->find("speed")) base_limit = speed(*sign);
    }
    for (std::size_t i=0; i<count; ++i) {
        const auto& lane = group.children[i];
        require(lane.name == "lane" && lane.get("type") == "driving" &&
                lane.get("id") == std::to_string(-static_cast<int>(i+1)), "unsupported_right_lane");
        require(!lane.find("access") && !lane.find("height") && !lane.find("border") &&
                (!lane.attrs.count("direction") || lane.get("direction") == "standard"),
                "unsupported_lane_restriction");
        Profile current;
        current.load(lane, "width", length);
        require(!current.station.empty(), "missing_base_width");
        for (double w : current.value) require(positive(w), "invalid_lane_width");
        if (i) require(width.station == current.station && width.value == current.value, "unequal_lanes");
        else width = std::move(current);
        double limit = base_limit;
        if (const auto* sign = lane.find("speed")) {
            require(sign->real("sOffset") == 0., "unsupported_lane_speed_change");
            limit = std::min(limit, speed(*sign));
        }
        require(positive(limit) && (!i || limit == edge.speed_limit), "invalid_or_unequal_lane_speed");
        edge.speed_limit = limit;
    }
    if (offset.station.empty()) {
        // A plain RHT single straight lane is centred half its width right of
        // the reference. Never guess the selected lane in a multi-lane file.
        require(count == 1 && edge.center.size() == 2 && width.station.size() == 2 &&
                width.value.front() == width.value.back(), "explicit_lane_offset_required");
        const auto a = edge.center.front(), b = edge.center.back();
        const double scale = width.value.front() / (2*length);
        for (auto& p : edge.center) {
            p.x += (b.y-a.y)*scale;
            p.y -= (b.x-a.x)*scale;
        }
        offset.station = width.station;
        offset.value.assign(2, width.value.front() / 2);
    }
    require(width.station == offset.station, "offset_station_mismatch");
    t.base_width = width.value.front();
    t.extra_left = integer(std::round(offset.value.front()/t.base_width-.5), 0, static_cast<int>(count)-1);
    t.extra_right = static_cast<int>(count)-1-t.extra_left;
    t.lane_id = std::to_string(-1-t.extra_left);
    for (std::size_t i=0; i<width.station.size(); ++i) {
        const double l = offset.value[i], r = count*width.value[i] - l;
        require(positive(l) && positive(r) &&
                std::abs(l - (t.extra_left+.5)*width.value[i]) < join_eps,
                "reference_not_lane_center");
        t.widths.push_back({width.station[i],l,r});
    }
    edge.left = t.widths.front().left;
    edge.right = t.widths.front().right;
    const auto& control = group.children[static_cast<std::size_t>(t.extra_left)];
    if (const auto* links = control.find("link")) {
        for (const auto& link : links->children) {
            require(link.name == "predecessor" || link.name == "successor", "invalid_lane_link");
            require(t.properties.emplace(link.name, link.get("id")).second, "ambiguous_lane_link");
        }
    }
}

// Join only endpoints explicitly connected by road or junction/lane links.
// Coincident but unlinked roads remain distinct.
struct Endpoints {
    std::map<std::string,std::string> root;
    std::string find(const std::string& id) {
        auto p = id;
        while (root.count(p)) p = root.at(p);
        if (id != p) root[id] = p;
        return p;
    }
    void connect(const std::string& incoming, const std::string& outgoing) {
        const auto a = find(incoming + ":end"), b = find(outgoing + ":start");
        if (a != b) root[std::max(a,b)] = std::min(a,b);
    }
};

void topology(RoadNetwork& net, const Roads& roads, const Roads& junctions,
              const std::map<std::string, std::size_t>& indexes) {
    Endpoints endpoints;
    auto traits = [&](const std::string& id) -> const RoadTraits& {
        require(indexes.count(id), "unknown_road:" + id);
        return net.traits.at(net.graph.edges.at(indexes.at(id)).id);
    };
    std::set<std::pair<std::string, std::string>> junction_links;
    for (const auto& [id, junction] : junctions) {
        for (const auto& c : junction->children) {
            require(c.name == "connection" && c.get("contactPoint") == "start", "unsupported_junction");
            const auto in = c.get("incomingRoad"), out = c.get("connectingRoad");
            const auto& lane_link = c.one("laneLink");
            require(traits(in).lane_id == lane_link.get("from") && traits(out).lane_id == lane_link.get("to"),
                    "junction_lane_mismatch");
            require(roads.at(out)->get("junction") == id, "junction_identity_mismatch");
            require(junction_links.emplace(in,out).second, "duplicate_connection");
            endpoints.connect(in, out);
        }
    }
    for (const auto& [id, road] : roads) {
        const auto* links = road->find("link");
        const auto& lane = traits(id);
        const auto junction = road->attrs.count("junction") ? road->get("junction") : "-1";
        if (junction != "-1") require(junctions.count(junction), "unknown_junction");
        for (const std::string side : {"predecessor","successor"}) {
            const bool prev = side == "predecessor";
            const auto* relation = links ? links->find(side) : nullptr;
            if (!relation) {
                require(!lane.properties.count(side), "lane_link_without_road");
                continue;
            }
            const std::string other = relation->get("elementId"), kind = relation->get("elementType");
            if (kind == "junction") {
                require(junctions.count(other) && !lane.properties.count(side), "unknown_junction_link");
                continue;
            }
            require(kind == "road" && relation->get("contactPoint") == (prev ? "end" : "start"),
                    "road_direction_conflict");
            const auto& target = traits(other);
            require(lane.properties.count(side) && lane.properties.at(side) == target.lane_id,
                    "road_lane_link_mismatch");
            if (prev && junction != "-1")
                require(junction_links.count({other,id}), "missing_junction_lane_link");
            if (prev) endpoints.connect(other,id);
            else endpoints.connect(id,other);
        }
    }
    std::map<std::string, Pose> nodes;
    for (auto& edge : net.graph.edges) {
        const auto id = net.traits.at(edge.id).road_id;
        edge.from = endpoints.find(id + ":start");
        edge.to = endpoints.find(id + ":end");
        nodes.emplace(edge.from, edge.center.front());
        nodes.emplace(edge.to, edge.center.back());
    }
    for (const auto& [id, pose] : nodes) net.graph.nodes.push_back({id, pose});
}
} // namespace

RoadNetwork opendrive(std::string_view bytes) {
    const auto doc = parse_xml(bytes);
    require(doc.name == "OpenDRIVE", "invalid_xodr");
    RoadNetwork net;
    Roads roads, junctions;
    std::map<std::string, std::size_t> indexes;
    if (const auto* head = doc.find("header")) {
        if (const auto* projection = head->find("geoReference")) net.projection = projection->text;
        require(!head->find("offset"), "explicit_coordinate_transform_required");
    }
    for (const auto& tag : doc.children) {
        if (tag.name == "header") continue;
        const auto id = tag.get("id");
        require(named(id), "missing_road_id");
        if (tag.name == "junction") {
            require(junctions.emplace(id,&tag).second, "duplicate_junction");
            continue;
        }
        require(tag.name == "road" && roads.emplace(id, &tag).second, "unsupported_or_duplicate_road:" + id);
        require(!tag.attrs.count("rule") || tag.get("rule") == "RHT", "unsupported_drive_side");
        for (const auto& child : tag.children) {
            require(child.name == "link" || child.name == "type" || child.name == "planView" ||
                    child.name == "lanes" || child.name == "elevationProfile" || child.name == "lateralProfile",
                    "unsupported_road_feature:" + child.name);
        }
        if (const auto* lateral = tag.find("lateralProfile"))
            require(lateral->children.empty(), "unsupported_bank");
        if (const auto* levels = tag.find("elevationProfile"))
            for (const auto& v : levels->children)
                require(v.name == "elevation" && v.real("a") == 0. && v.real("b") == 0. &&
                        v.real("c") == 0. && v.real("d") == 0., "unsupported_elevation");
        const auto length = tag.real("length");
        require(positive(length), "invalid_road_length");
        Edge e;
        e.id = tag.attrs.count("name") && named(tag.get("name")) ? tag.get("name") : id;
        e.center = geometry(tag,length);
        RoadTraits t;
        t.road_id = id;
        t.source_id = e.id;
        lanes(tag, length, e, t);
        indexes.emplace(id, net.graph.edges.size());
        add_directed(net, std::move(e), std::move(t));
    }
    topology(net, roads, junctions, indexes);
    return net;
}

} // namespace p2::product::road_detail
