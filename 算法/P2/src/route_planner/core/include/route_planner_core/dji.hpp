#pragma once

#include <cstdarg>
#include <vector>
#include <route_planner_core/types.hpp>
#include <route_planner_core/source_location.hpp>
#include <planning_fault/plan_fault.h>

namespace gp_core {

enum class LogLevel { Debug, Info, Warn, Error };
using AlgorithmLog = void (*)(LogLevel, const SourceLocation&, const char*, std::va_list);
void emitAlgorithmLog(AlgorithmLog sink, LogLevel level, const SourceLocation& location,
                      const char* format, ...);
double getYawFromQuaternion(const Quaternion& orientation);
double normalizeAngle(double angle);

struct dji_node {
    int num;
    double dis;
    dji_node (int a = 0, double b = 0) : num(a), dis(b) {}
    friend bool operator <(dji_node a, dji_node b) {
        return a.dis > b.dis;
    }
};

struct dji_edge {
    int f, v, next;
    double w;
    double s_yaw, e_yaw;
    int route_edge_index;
    int direct;
};



struct SearchDiagnostics {
    int source;
    int target;
    int source_out_degree;
    int target_in_degree;
    int raw_source_out_degree;
    int raw_target_in_degree;
    int expanded_states;
    int candidate_count;
    int start_option_count;
    int start_yaw_block_count;
    int turn_block_count;
    int blocked_edge_count;
    double min_block_angle;
    double max_block_angle;
    bool topology_reachable;
    bool traversable_reachable;
    bool constrained_reachable;

    SearchDiagnostics()
        : source(-1), target(-1), source_out_degree(0), target_in_degree(0),
          raw_source_out_degree(0), raw_target_in_degree(0), expanded_states(0),
          candidate_count(0), start_option_count(0), start_yaw_block_count(0),
          turn_block_count(0), blocked_edge_count(0), min_block_angle(0.0),
          max_block_angle(0.0), topology_reachable(false),
          traversable_reachable(false), constrained_reachable(false) {}
};

struct RouteSearchResult {
    std::vector<int> path;
    double length;
    planning_fault::PlanFault failure;
    SearchDiagnostics diagnostics;

    RouteSearchResult() : length(0.0) {}
    bool ok() const { return failure.ok() && !path.empty(); }
};

struct PathSegmentSelection {
    int route_edge_index;
    int from;
    int to;
    int drive_direct;

    PathSegmentSelection()
        : route_edge_index(-1), from(-1), to(-1), drive_direct(0) {}
};

struct AckermannSearchResult {
    std::vector<int> path;
    std::vector<PathSegmentSelection> segments;
    double length;
    planning_fault::PlanFault failure;
    SearchDiagnostics diagnostics;

    AckermannSearchResult() : length(0.0) {}
    bool ok() const {
        if(!failure.ok() || path.empty() ||
           (path.size() > 1 && segments.size() + 1 != path.size())) {
            return false;
        }
        for(const PathSegmentSelection& segment : segments) {
            if(segment.drive_direct != 2 && segment.drive_direct != 3) {
                return false;
            }
        }
        return true;
    }
};


// 搜索始终使用同一份邻接表；故障统计读取所属接口的公开地图。
class GraphSearch {
public:
    /**
     * @brief Implementation of method from PathFinderBase class
     */
    void settype(int chassistype){chassistype_ = chassistype;}

    void setTurnAngleThreshold(double threshold) { turn_angle_threshold_ = threshold; }

    double edgeDis(dji_edge edge);

    std::vector<int> findShortestPath(int source, int target);

    RouteSearchResult findShortestPathResult(int source, int target);

    std::vector<int> findShortestPath(int source, int target, double& length);//用作tsp多线程

    AckermannSearchResult findAckermannPathResult(
        int source, int target, double robot_yaw,
        double start_yaw_threshold);

    std::vector<std::vector<double> > graph_;

    std::vector<int> head_;

    std::vector<dji_edge> edges_;

    int nodeindex_;

    int chassistype_;

    int nodesize_;

    bool isinit_;

    double length_;

    double turn_angle_threshold_;

protected:
    explicit GraphSearch(AlgorithmLog log);
    ~GraphSearch() = default;
    void build(const GeometryGraph& map);
    void addedge(int from, int to, double weight);
    void addedge(const GeometryGraph& map, const Edge& edge, int route_edge_index,
                 bool bydirect, int search_direct);
    AlgorithmLog log_;
    template<class Edges>
    static int countBlockedEdges(const Edges& edges) {
        int count = 0;
        for (const auto& edge : edges) {
            if (edge.weight >= 10000000.0) ++count;
        }
        return count;
    }

private:

    /**
     * @brief Method for finding vertex with minimal distance
     * @param dist - reference to final path array
     * @param sptSet - shortest path tree
     * @return A index of vertex, when is minimal distance
     */
    int minDistance(const std::vector<double> &dist, bool sptSet[]);

    /**
     * @brief Method for parsing solution. From shortest path three
     * are selected data into array contained vertex id's
     * @param parent - reference to final path array
     * @param dist - shortest path tree
     * @param source - Start osm node
     * @param target - Goal osm node
     * @return A shortest path
     */
    std::vector<int> getSolution(const std::vector<int> &parent, const std::vector<double> &dist, int source, int target);

    /**
     * @brief Function to set shortest path from source to j
     * using parent array
     * Here is used recursive call of method
     * @param path - reference to final path array
     * @param parent - shortest path tree
     * @param j - If j is source then return from method
     */
    void setPath(std::vector<int> &path, const std::vector<int> &parent, int j);


    double vehicleStartYaw(const dji_edge& edge, int drive_direct) const;

    double vehicleEndYaw(const dji_edge& edge, int drive_direct) const;

    int outDegree(int node, bool traversable_only) const;

    int inDegree(int node, bool traversable_only) const;

    virtual int blockedEdgeCount() const = 0;

    bool isTopologicallyReachable(int source, int target, bool traversable_only,
                                  int& expanded) const;
};

class Dijkstra : public GraphSearch {
public:
    explicit Dijkstra(AlgorithmLog log = nullptr);
    explicit Dijkstra(GeometryGraph map, AlgorithmLog log = nullptr);
    void setMap(GeometryGraph map);
    GeometryGraph route_map_;
private:
    int blockedEdgeCount() const override { return countBlockedEdges(route_map_.edges); }
};

}  // namespace gp_core
