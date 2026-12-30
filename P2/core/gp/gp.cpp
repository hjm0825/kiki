#include <p2/gp.hpp>
#include <p2/map.hpp>
#include <algorithm>
#include <cmath>
#include <functional>
#include <map>
#include <queue>
#include <utility>

namespace p2 {
namespace {
constexpr double endpoint_tolerance_m = 0.15;
constexpr double heading_tolerance_rad = 8. * 3.14159265358979323846 / 180.;
constexpr double nominal_spacing_m = 0.20;
constexpr double maximum_spacing_m = 0.25;
constexpr std::size_t max_samples = 1'000'000;

struct Chord {
    const Edge* edge;
    Pose from, to;
    double length, heading;
};
struct Arc {
    std::vector<Chord> chords;
    double length{};
    std::string excluded;
};

double heading_delta(const Chord& a, const Chord& b) {
    return wrap(b.heading - a.heading);
}

bool forward_turn(const Chord& a, const Chord& b, double curvature_limit) {
    const double angle = std::abs(heading_delta(a, b));
    // No in-place turns, direction changes or unverified corner cutting.
    return angle < 1.5707963267948966 && 2. * angle <= curvature_limit * (a.length + b.length);
}

Arc describe(const Edge& edge, const Vehicle& vehicle, double curvature_limit) {
    Arc arc;
    if (edge.closed) arc.excluded = "closed:" + edge.id;
    else if (edge.left < vehicle.left || edge.right < vehicle.right)
        arc.excluded = "insufficient_width:" + edge.id;
    if (!arc.excluded.empty()) return arc;
    for (std::size_t i = 1; i < edge.center.size(); ++i) {
        const auto& a = edge.center[i-1];
        const auto& b = edge.center[i];
        const Chord chord{&edge, a, b, distance(a,b), std::atan2(b.y-a.y, b.x-a.x)};
        if (!arc.chords.empty() && !forward_turn(arc.chords.back(), chord, curvature_limit)) {
            arc.excluded = "infeasible_turn:" + edge.id;
            return arc;
        }
        arc.chords.push_back(chord);
        arc.length += chord.length;
    }
    return arc;
}

// Each chord's bearing approximates the tangent at its midpoint. Interpolate
// across adjoining midpoints (including the -pi/pi seam), not across the road.
double tangent(const std::vector<Chord>& path, std::size_t vertex) {
    if (path.size() == 1) return path.front().heading;
    if (vertex == 0) {
        const auto& a = path[0];
        const auto& b = path[1];
        return wrap(a.heading - heading_delta(a,b) * a.length / (a.length + b.length));
    }
    if (vertex == path.size()) {
        const auto& a = path[vertex-2];
        const auto& b = path[vertex-1];
        return wrap(b.heading + heading_delta(a,b) * b.length / (a.length + b.length));
    }
    const auto& a = path[vertex-1];
    const auto& b = path[vertex];
    return wrap(a.heading + heading_delta(a,b) * a.length / (a.length + b.length));
}

// Reach an edge, not just a node. Different approaches to the same junction
// can have different feasible outgoing turns. Ties use stable business IDs.
std::vector<Chord> search(const MapSnapshot& map, const RouteRequest& request,
                          const Vehicle& vehicle, std::string& reason) {
    const double curvature_limit = std::tan(vehicle.steer_limit_rad) / vehicle.wheelbase;
    std::map<std::string, Arc> arcs;
    std::map<std::string, std::vector<std::string>> outgoing;
    for (const auto& edge : map.edges) {
        arcs.emplace(edge.id, describe(edge, vehicle, curvature_limit));
        outgoing[edge.from].push_back(edge.id);
    }
    for (auto& item : outgoing) std::sort(item.second.begin(), item.second.end());

    using State = std::pair<double, std::string>;
    std::priority_queue<State, std::vector<State>, std::greater<State>> frontier;
    std::map<std::string, double> best;
    std::map<std::string, std::string> parent;
    frontier.emplace(0., ""); // virtual start, edge IDs are nonempty
    best.emplace("", 0.);
    std::string excluded;
    while (!frontier.empty()) {
        const auto [cost, id] = frontier.top();
        frontier.pop();
        if (cost > best.at(id)) continue;
        const auto* incoming = id.empty() ? nullptr : &arcs.at(id).chords.back();
        const auto& node = incoming ? incoming->edge->to : request.start;
        if (node == request.goal) {
            std::vector<std::string> ids;
            for (auto current = id; !current.empty(); current = parent.at(current))
                ids.push_back(current);
            std::vector<Chord> path;
            for (auto it = ids.rbegin(); it != ids.rend(); ++it) {
                const auto& chords = arcs.at(*it).chords;
                path.insert(path.end(), chords.begin(), chords.end());
            }
            if (path.empty()) {
                reason = "empty_reconstructed_path";
                return {};
            }
            if (std::abs(wrap(tangent(path,0) - request.measured_start.yaw)) > heading_tolerance_rad ||
                std::abs(wrap(tangent(path,path.size()) - request.destination.yaw)) > heading_tolerance_rad) {
                excluded = "route_heading_mismatch:" + id;
                continue;
            }
            return path;
        }
        for (const auto& next : outgoing[node]) {
            const auto& arc = arcs.at(next);
            if (!arc.excluded.empty()) {
                excluded = arc.excluded;
                continue;
            }
            if (incoming && !forward_turn(*incoming, arc.chords.front(), curvature_limit)) {
                excluded = "infeasible_join:" + id + "/" + next;
                continue;
            }
            if (!incoming && std::abs(wrap(tangent(arc.chords,0) - request.measured_start.yaw))
                                  > heading_tolerance_rad) {
                excluded = "not_forward:" + next;
                continue;
            }
            const double total = cost + arc.length;
            if (!std::isfinite(total) || (best.count(next) && best.at(next) <= total)) continue;
            parent[next] = id;
            best[next] = total;
            frontier.emplace(total, next);
        }
    }
    reason = "unreachable:" + request.goal;
    if (!excluded.empty()) reason += ":" + excluded;
    return {};
}

bool sample(const std::vector<Chord>& path, const Vehicle& vehicle, RoutePlan& result) {
    for (std::size_t i = 0; i < path.size(); ++i) {
        const auto& chord = path[i];
        const auto& edge = *chord.edge;
        if (result.edges.empty() || result.edges.back() != edge.id) result.edges.push_back(edge.id);
        const double count = std::max(std::round(chord.length / nominal_spacing_m),
                                      std::ceil(chord.length / maximum_spacing_m));
        if (count >= static_cast<double>(max_samples - result.samples.size())) return false;
        const auto steps = static_cast<std::size_t>(count);
        const double yaw = tangent(path, i);
        const double turn = wrap(tangent(path, i+1) - yaw);
        // Emit the shared vertex once, with the next edge's limits already active.
        const auto end = steps + (i+1 == path.size() ? 1U : 0U);
        for (std::size_t j = 0; j < end; ++j) {
            const double t = static_cast<double>(j) / static_cast<double>(steps);
            Pose p = j == steps ? chord.to : Pose{chord.from.x + t*(chord.to.x - chord.from.x),
                                                  chord.from.y + t*(chord.to.y - chord.from.y), 0.};
            p.yaw = wrap(yaw + t * turn);
            double s = 0.;
            if (!result.samples.empty()) {
                const auto& previous = result.samples.back();
                s = previous.s + distance(p, previous.pose);
                if (!(s > previous.s) || !std::isfinite(s)) return false;
            }
            result.samples.push_back({p,s,edge.left,edge.right,std::min(edge.speed_limit, vehicle.max_speed),
                                      edge.borrow_left,edge.borrow_right,edge.id});
        }
    }
    return true;
}

bool matches(const Pose& a, const Pose& b) {
    return distance(a,b) <= endpoint_tolerance_m && std::abs(wrap(a.yaw - b.yaw)) <= heading_tolerance_rad;
}
} // namespace

std::optional<RoutePlan> plan_route(const MapSnapshot& map, const RouteRequest& request,
                                    const Vehicle& vehicle, Millis now, std::string& reason) {
    const auto fail = [&reason](std::string message) {
        reason = std::move(message);
        return std::nullopt;
    };
    reason.clear();
    const auto& h = request.header;
    const auto& c = h.context;
    if (!fresh(h,c,now) || h.source != "nav" || h.instance != c.task)
        return fail("invalid_navigation_request");
    if (c.map != map.map || c.scene != map.scene) return fail("map_or_scene_mismatch");
    if (!valid(vehicle)) return fail("invalid_vehicle");
    const auto checked = validate_map(map);
    if (!checked.ok) return fail(checked.reason);
    if (!valid(request.measured_start) || !valid(request.destination))
        return fail("invalid_endpoint_pose");
    const auto lookup = [&map](const std::string& id) {
        return std::find_if(map.nodes.begin(), map.nodes.end(), [&id](const Node& n) { return n.id == id; });
    };
    const auto start = lookup(request.start);
    const auto goal = lookup(request.goal);
    if (start == map.nodes.end()) return fail("unknown_start:" + request.start);
    if (goal == map.nodes.end()) return fail("unknown_goal:" + request.goal);
    if (start == goal) return fail("no_topological_segment:" + request.start);
    if (!matches(request.measured_start, start->pose)) return fail("start_pose_mismatch");
    if (!matches(request.destination, goal->pose)) return fail("goal_pose_mismatch");
    const auto path = search(map,request,vehicle,reason);
    if (path.empty()) return std::nullopt;
    RoutePlan result;
    result.header = h;
    result.header.source = "gp";
    result.header.stamp_ms = now;
    result.goal = request.destination;
    if (!sample(path, vehicle, result)) return fail("unrepresentable_route_samples");
    return result;
}
} // namespace p2
