#include <p2/map.hpp>
#include <cmath>
#include <map>
#include <set>

namespace p2 {
namespace {
// A node is a geometric join, not a licence to bridge a gap in the road.
constexpr double join_epsilon_m = 1e-6;
bool positive(double value) { return std::isfinite(value) && value > 0.; }
}

Check validate_map(const MapSnapshot& map) {
    if (!map.map || !map.scene) return {false, "map_or_scene_version_missing"};
    if (map.nodes.empty()) return {false, "map_nodes_missing"};
    std::map<std::string, Pose> nodes;
    for (const auto& node : map.nodes) {
        if (node.id.empty() || !valid(node.pose)) return {false, "invalid_node:" + node.id};
        if (!nodes.emplace(node.id, node.pose).second) return {false, "duplicate_node:" + node.id};
    }
    std::set<std::string> edges;
    for (const auto& edge : map.edges) {
        if (edge.id.empty() || !edges.insert(edge.id).second)
            return {false, "missing_or_duplicate_edge:" + edge.id};
        const auto from = nodes.find(edge.from);
        const auto to = nodes.find(edge.to);
        if (from == nodes.end() || to == nodes.end()) return {false, "unknown_endpoint:" + edge.id};
        if (!positive(edge.left) || !positive(edge.right) || !positive(edge.speed_limit))
            return {false, "invalid_edge_limits:" + edge.id};
        if (edge.center.size() < 2) return {false, "missing_polyline:" + edge.id};
        double length = 0.;
        for (std::size_t i = 0; i < edge.center.size(); ++i) {
            if (!valid(edge.center[i])) return {false, "invalid_geometry:" + edge.id};
            if (!i) continue;
            const double step = distance(edge.center[i-1], edge.center[i]);
            length += step;
            if (!(step > join_epsilon_m) || !std::isfinite(length))
                return {false, "invalid_segment:" + edge.id};
        }
        if (distance(edge.center.front(), from->second) > join_epsilon_m ||
            distance(edge.center.back(), to->second) > join_epsilon_m)
            return {false, "disconnected_endpoint:" + edge.id};
    }
    return {true, "snapshot_valid"};
}
} // namespace p2
