#pragma once

#include <p2/contracts.hpp>

#include <map>
#include <memory>
#include <optional>
#include <set>
#include <string_view>

namespace p2::product {

enum class MapFormat { GeoJson, OpenDrive };
enum class MapState { Empty, Ready, UpdateFailed, Unavailable };
enum class RoadEventType { Stop, Wait, Traffic, Localization, ObstacleCheck, Intersection, Dock };

struct WidthStation {
    double fraction{}, left{}, right{};
};
struct RoadRule {
    std::string id, edge;              // original business edge, independent of its traversal
    RoadEventType type{RoadEventType::Stop};
    double fraction{};                 // station in the ORIGINAL direction
    std::int64_t wait_ns{};
    int direction{};                   // +1 along, -1 against reference, 0 either
    std::string vehicle, task, mode;   // empty matcher means any
    std::optional<double> speed_limit;
};
struct Area {
    std::string id, kind;
    std::vector<Pose> ring;            // closed simple polygon in map metres
    std::vector<std::string> edges;    // original edges affected
    std::map<std::string, std::string> properties;
    bool unresolved{};                // legacy check/nocheck never grant permission
};
struct Access {
    bool borrow_left{}, borrow_right{}, cross_left{}, cross_right{};
};
struct SceneConfig {
    std::vector<RoadRule> rules;
    std::vector<Area> areas;
    std::map<std::string, RoadEventType> verified_legacy;
    std::map<std::string, Access> permissions;
    std::map<std::string, std::vector<WidthStation>> widths;
    std::string frame{"map"};
    std::string revision_label;
};
struct RoadTraits {
    std::string source_id;             // original GeoJSON feature / XODR road name
    std::string road_id, lane_id;      // file identity, before directed expansion
    bool against{}, reverse{};         // orientation of polyline and of chassis are independent
    double weight{1.};
    int chassis{}, control{}, planner{}, extra_left{}, extra_right{};
    double base_width{};
    std::vector<WidthStation> widths;  // along traversal
    std::map<std::string, std::string> properties;
    Access access;
};
struct RoadNetwork {
    MapSnapshot graph;                 // map and scene content revisions
    std::map<std::string, RoadTraits> traits; // indexed by directed edge ID
    std::vector<Area> areas;
    std::vector<RoadRule> rules;
    std::map<std::string, std::vector<Pose>> boundaries;
    std::map<std::string, std::map<std::string, std::string>> node_properties;
    std::string frame{"map"}, projection;
    std::map<std::string, RoadEventType> verified_legacy;
};
struct MapStatus {
    MapState state{MapState::Empty};
    Revision map{}, scene{}, candidate_map{}, candidate_scene{}, notification{};
    std::string reason;
};

// Single writer. Readers retain an immutable, independently owned snapshot.
// Content, parser revision and explicit scene data determine identity, never file name or clock.
class MapStore {
public:
    Check load(MapFormat format, std::string_view bytes, const SceneConfig& scene = {});
    Check install(const RoadNetwork& network); // already versioned input from the host
    std::shared_ptr<const RoadNetwork> snapshot() const { return active_; }
    const MapStatus& status() const noexcept { return status_; }
    bool changed_since(Revision notification) const noexcept;
    Check check_active(Revision map, Revision scene) const;
private:
    Check fail(std::string reason);
    std::shared_ptr<const RoadNetwork> active_;
    MapStatus status_;
};

Check validate_network(const RoadNetwork& network);
WidthStation road_width(const Edge& edge, const RoadTraits& traits, double fraction);
std::string original_edge(const RoadNetwork& network, const std::string& id);

struct RoadBlockage {
    std::string id, edge, reason;
    Revision map{};
    double begin{}, end{1.};   // fractions of original reference
    std::int64_t detected_ns{};
    std::string evidence;
};
enum class BlockAction { Confirm, Clear, Hint, Shutdown };
struct BlockRecord {
    BlockAction action{};
    RoadBlockage blockage;
    std::string actor;
    std::int64_t stamp_ns{};
};
// Lifetime is one host boot. Replaying the initial snapshot plus all recorded operations
// reproduces the active set. Only NAV confirmation creates closures, hints never remove one.
class BlockageBook {
public:
    Check confirm(const RoadNetwork&, const RoadBlockage&, std::int64_t now_ns);
    Check hint(const std::string& id, std::int64_t now_ns);
    Check clear(const std::string& id, const std::string& operator_id, std::int64_t now_ns);
    Check shutdown(std::int64_t now_ns);
    std::vector<RoadBlockage> active() const;
    const std::vector<BlockRecord>& log() const noexcept { return log_; }
private:
    std::map<std::string, RoadBlockage> active_;
    std::set<std::string> used_;
    std::vector<BlockRecord> log_;
    bool closed_{};
    Check ordered(std::int64_t now_ns) const;
};

} // namespace p2::product
