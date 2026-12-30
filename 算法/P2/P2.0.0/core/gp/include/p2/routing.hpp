#pragma once

#include <p2/road.hpp>

#include <functional>

namespace p2::product {

enum class TargetAction { Pass, Stop, Wait, Operation, Finish };
enum class RoutePolicy { Distance, Time, Passage, Combined, Custom };
enum class SearchMethod { Dijkstra, AStar };
enum class RouteInput { Network, Structured, FreePath, Rejoin, Replan };
struct RouteTarget {
    std::string id, node; // optional node hint, never inferred from a business ID
    Pose pose;
    bool mandatory{true}, reorderable{}, require_yaw{};
    TargetAction action{TargetAction::Pass};
    std::vector<std::string> prerequisites;
    double position_tolerance{.15}, yaw_tolerance{.14};
};
struct RouteCost {
    double distance{}, time{}, passage{}, road{}, scene{};
};
struct PolicyScore {
    Check status;
    double total{};
    RouteCost weights;
};
PolicyScore score(RoutePolicy policy, const RouteCost& cost, const RouteCost& custom = {});

struct SegmentSummary {
    Revision id{};
    std::string target;
    Pose goal;
    double begin_s{}, end_s{};
    bool reverse{};
    int control{};
    TargetAction action{TargetAction::Pass};
    std::size_t event_count{};
};
struct RouteSummary {
    Context context;
    std::string request_id, digest;
    double distance_m{};
    std::optional<double> duration_s;
    std::vector<SegmentSummary> segments;
    std::int64_t stamp_ns{}, expires_ns{};
};
struct EdgeSpan {
    std::string source, traversal;
    std::size_t occurrence{}; // one-based occurrence of source on this route
    Revision segment{};
    std::size_t first{}, last{}; // inclusive, relative to segment
    double begin_s{}, end_s{};
    double begin_fraction{}, end_fraction{}; // original edge
};
struct EventAnchor {
    RoadRule rule;
    Revision segment{};
    std::size_t point{}, visit{};
    double s{};
};
struct RoutePoint {
    Pose pose;
    double s{}, curvature{}, speed_limit{}, left{}, right{};
    bool reverse{};
    int control{};
    std::size_t span{};
    std::string limit_source;
};
struct RejectedEdge { std::string edge, reason; };
struct SkippedPoint { RouteTarget target; std::string reason; };
struct TargetVisit {
    std::string id;
    Revision segment{};
    std::size_t point{};
    double s{};
};
struct RouteDelivery {
    RouteSummary summary;
    std::vector<RoutePlan> segments;    // local s, legacy view for forward consumers
    std::vector<std::vector<RoutePoint>> points; // global s, all directions
    std::vector<EdgeSpan> spans;
    std::vector<EventAnchor> events;
    std::vector<RouteTarget> targets;
    std::vector<SkippedPoint> skipped;
    std::vector<TargetVisit> visits;
    RoutePolicy policy{};
    SearchMethod method{};
    RouteCost cost, weights;
    double total{};
    std::vector<RejectedEdge> excluded;
};
struct StructuredPath {
    std::vector<Pose> poses;
    std::vector<double> speeds, curvatures;
    std::vector<std::string> traversals; // exactly one per consecutive pair
};
struct CommittedRoute {
    RouteSummary summary;
    Revision commit{}, segment{};
    double progress_s{};
};
struct BlockageObservation {
    Revision map{};
    std::int64_t stamp_ns{}, transform_ns{}, expires_ns{};
    bool transform_valid{};
    std::vector<std::string> affected;  // original IDs from measurement-time projection
};
struct RoutingRequest {
    Context context;
    std::string request_id, start;
    Pose measured_start;
    std::vector<RouteTarget> targets;
    std::int64_t stamp_ns{}, expires_ns{};
    RouteInput input{RouteInput::Network};
    SearchMethod method{SearchMethod::Dijkstra};
    RoutePolicy policy{RoutePolicy::Distance};
    RouteCost custom_weights;
    bool optimize_order{};
    int chassis{20};
    bool can_reverse{};
    std::optional<double> reverse_cap;
    std::set<int> controls{0};
    std::set<std::string> forbidden;
    std::optional<BlockageObservation> observation;
    std::optional<CommittedRoute> history;
    std::shared_ptr<const RouteDelivery> committed_delivery; // required for safe rejoin
    StructuredPath path;
    std::function<Check(StructuredPath&)> free_path;
    std::function<bool()> cancelled;
    std::function<Check(const Edge&, const RoadTraits&)> vehicle_filter;
    bool requires_vehicle_filter{};    // e.g. articulated or variable geometry
    double snap_m{.1}, start_turn_rad{1.}, turn_rad{1.57}, split_rad{.3};
    double spacing_m{.2};
    std::size_t search_budget{1000000};
};
struct RoutingResult {
    Check status;
    RouteSummary summary;
    std::shared_ptr<const RouteDelivery> delivery;
    double residual_m{}, residual_rad{};
    std::vector<RejectedEdge> excluded;
};
RoutingResult plan(const RoadNetwork& network, const RoutingRequest& request, const Vehicle& vehicle,
                   const std::vector<RoadBlockage>& closures, std::int64_t now_ns);

Check verify_delivery(const RouteDelivery& route, const RouteSummary& expected);
std::vector<EdgeSpan> lookup(const RouteDelivery&, const std::string& source, std::size_t occurrence);
std::vector<EdgeSpan> lookup(const RouteDelivery&, Revision segment, std::size_t point);

// A candidate is addressable for redelivery. Insertion cannot activate or advance it.
class CandidateStore {
public:
    explicit CandidateStore(std::size_t capacity = 8) : capacity_(capacity) {}
    Check put(const RoutingResult& candidate, std::int64_t now_ns);
    std::shared_ptr<const RouteDelivery> fetch(const RouteSummary&, std::int64_t now_ns) const;
    void expire(std::int64_t now_ns);
private:
    std::size_t capacity_;
    std::vector<std::shared_ptr<const RouteDelivery>> records_;
};

} // namespace p2::product
