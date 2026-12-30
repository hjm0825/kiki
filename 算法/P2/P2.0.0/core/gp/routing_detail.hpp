#pragma once

#include <p2/routing.hpp>

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <tuple>

namespace p2::product::route_detail {
constexpr double eps = 1e-7;
constexpr double pi = 3.14159265358979323846;
constexpr std::size_t max_points = 1000000;
inline bool finite_nonnegative(double n) { return std::isfinite(n) && n >= 0.; }
inline bool positive(double n) { return std::isfinite(n) && n > 0.; }
inline bool named(const std::string& id) { return id.find_first_not_of(" \t\n\r") != std::string::npos; }
inline void require(bool ok, const std::string& reason) {
    if (!ok) throw std::invalid_argument(reason);
}
inline RouteCost operator+(const RouteCost& a, const RouteCost& b) {
    return {a.distance+b.distance,a.time+b.time,a.passage+b.passage,a.road+b.road,a.scene+b.scene};
}
inline double bearing(const Pose& a, const Pose& b, bool reverse) {
    return wrap(std::atan2(b.y-a.y,b.x-a.x)+(reverse ? pi : 0.));
}

struct Projection {
    double offset{}, station{}, error{std::numeric_limits<double>::infinity()};
    bool beyond{};
};
struct Arc {
    const Edge* edge{};
    RoadTraits traits;
    std::vector<double> stations, headings;
    double length{}, cap{}, clearance{}, risk{};
    std::string blocked, limit_source;
    std::vector<std::pair<double,double>> closures;
    std::map<double,std::string> splits;
    Pose at(double s) const;
    Projection project(const Pose&) const;
    double fraction(double s) const {
        const double f=std::clamp(s/length,0.,1.);
        return traits.against ? 1.-f : f;
    }
    WidthStation width(double s) const {
        return road_width(*edge,traits,std::clamp(s/length,0.,1.));
    }
    std::string restriction(double a, double b) const;
};

struct Piece {
    const Arc* arc{};
    double begin{}, end{};
    std::string from, to;
    std::optional<std::size_t> external;  // index of first structured input point
    std::vector<std::size_t> reached;     // indexes into request.targets at piece end
    double span() const { return end - begin; }
};
struct Path {
    std::vector<Piece> pieces;
    RouteCost cost;
    double total{};
    std::vector<SkippedPoint> skipped;
};
struct Location {
    std::string node, error;
};
struct MapGraph {
    const RoadNetwork& net;
    const RoutingRequest& req;
    const Vehicle& vehicle;
    const std::vector<RoadBlockage>& closures;
    std::map<std::string, Arc> arcs;
    std::map<std::string, Pose> nodes;
    std::vector<Piece> pieces;
    std::map<std::string,std::vector<std::size_t>> next;
    std::vector<RejectedEdge> excluded;
    std::string start;
    std::vector<Location> goals;
    double curvature_limit{};
    std::size_t budget{};

    MapGraph(const RoadNetwork&, const RoutingRequest&, const Vehicle&,
             const std::vector<RoadBlockage>&);
    void consume();
    void build();
    Location locate(const Pose&, const std::string& hint, double tolerance, bool committed_start=false);
    RouteCost cost(const Piece&, const Piece* previous) const;
    std::string transition(const Piece* previous, const Piece& current) const;
    std::optional<Path> search(const std::string& from, const Piece* incoming, std::size_t target);
    Path ordered();
    Path structured(const StructuredPath& path);
};

RouteDelivery deliver(const MapGraph& graph, const Path&, const StructuredPath* external);
std::string digest(const RouteDelivery&);
bool same_summary(const RouteSummary&, const RouteSummary&);

} // namespace p2::product::route_detail
