#include <route_planner_core/dji.hpp>
#include <route_planner_core/direct_decoder.hpp>
#include <glog/logging.h>
#include <geo_lib/Arc.h>
#include <algorithm>
#include <cmath>
#include <limits>
#include <map>
#include <queue>
#include <tuple>
#include <utility>

namespace gp_core {

static const double INT_MAX_ = 2147483647.0;
static const double BLOCKED_EDGE_WEIGHT = 10000000.0;

void emitAlgorithmLog(AlgorithmLog sink, LogLevel level, const SourceLocation& location,
                      const char* format, ...) {
    if (!sink) return;
    std::va_list args;
    va_start(args, format);
    sink(level, location, format, args);
    va_end(args);
}

GraphSearch::GraphSearch(AlgorithmLog log)
  : nodeindex_(0), chassistype_(10), nodesize_(0), isinit_(false), length_(0.0),
    turn_angle_threshold_(1.0), log_(log) {}

Dijkstra::Dijkstra(AlgorithmLog log) : GraphSearch(log) {}

Dijkstra::Dijkstra(GeometryGraph map, AlgorithmLog log) : GraphSearch(log) {
    setMap(std::move(map));
}

void Dijkstra::setMap(GeometryGraph map) {
    route_map_ = std::move(map);
    build(route_map_);
}

void GraphSearch::build(const GeometryGraph& route_map)
{
    isinit_ = true;
    nodeindex_ = 0;
    //graph_.clear();
    nodesize_ = route_map.nodes.size();
    int nodesize = route_map.nodes.size();
    //graph_.resize(nodesize);
    head_.clear();
    edges_.clear();
    for(int i=0;i<nodesize;i++)
    {
        //graph_[i].resize(nodesize);
        for(int j=0;j<nodesize;j++)
        {
            //graph_[i][j] = INT_MAX_;
        }
        //graph_[i][i] = 0.0;
        head_.push_back(-1);
    }
    for(int i=0;i<route_map.edges.size();i++)
    {
        int direct = route_map.edges[i].limit.direct;//ROS_INFO("######:%d     %d",i,direct);
        if(direct > 99)//全向表示的方向值
        {
            DecodedDirect decoded;
            if(!decodeDirect(direct, decoded)) {
                emitAlgorithmLog(log_, LogLevel::Warn, GP_SOURCE_LOCATION, "route_planner: dji: invalid direct value %d", direct);
                continue;
            }
            if(decoded.a_to_b != 0) {
                addedge(route_map, route_map.edges[i], i, true, decoded.a_to_b);
            }
            if(decoded.b_to_a != 0) {
                addedge(route_map, route_map.edges[i], i, false, decoded.b_to_a);
            }
        }
        else//老方向值
        {
            if(route_map.edges[i].limit.direct == 1 || route_map.edges[i].limit.direct == 2)
            {
                addedge(route_map, route_map.edges[i], i, true, SEARCH_DIRECT_FORWARD);
                addedge(route_map, route_map.edges[i], i, false, SEARCH_DIRECT_FORWARD);
                // addedge(route_map.edges[i].start_node_id,route_map.edges[i].end_node_id,route_map.edges[i].weight);
                // addedge(route_map.edges[i].end_node_id,route_map.edges[i].start_node_id,route_map.edges[i].weight);
            }
            else if(route_map.edges[i].limit.direct == 3)//正向
            {
                addedge(route_map, route_map.edges[i], i, true, SEARCH_DIRECT_FORWARD);
                // addedge(route_map.edges[i].start_node_id,route_map.edges[i].end_node_id,route_map.edges[i].weight);
            }
            else if(route_map.edges[i].limit.direct == 4)//逆向
            {
                addedge(route_map, route_map.edges[i], i, false, SEARCH_DIRECT_FORWARD);
                // addedge(route_map.edges[i].end_node_id,route_map.edges[i].start_node_id,route_map.edges[i].weight);
            }
        }
    }
}////
double GraphSearch::edgeDis(dji_edge edge)
{
   return 0;
}
void GraphSearch::addedge(int from, int to, double weight)
{
    dji_edge ep;
    ep.f = from;
    ep.v = to;
    ep.w = weight;
    ep.s_yaw = 0.0;
    ep.e_yaw = 0.0;
    ep.route_edge_index = -1;
    ep.direct = SEARCH_DIRECT_FORWARD;
    ep.next = head_[from];
    head_[from] = nodeindex_++;

    edges_.push_back(ep);
}

double getYawFromQuaternion(const Quaternion& q) {
    // 标准四元数转yaw公式
    return atan2(2.0 * (q.w * q.z + q.x * q.y),
                 1.0 - 2.0 * (q.y * q.y + q.z * q.z));
}

// 角度归一化函数
double normalizeAngle(double angle) {
    while(angle > M_PI) angle -= 2.0 * M_PI;
    while(angle < -M_PI) angle += 2.0 * M_PI;
    return angle;
}

void GraphSearch::addedge(const GeometryGraph& route_map, const Edge& edge, int route_edge_index,
                       bool bydirect, int search_direct)
{
    double start_yaw, end_yaw;
    if(search_direct != SEARCH_DIRECT_REVERSE &&
       search_direct != SEARCH_DIRECT_FORWARD &&
       search_direct != SEARCH_DIRECT_BOTH) {
        emitAlgorithmLog(log_, LogLevel::Warn, GP_SOURCE_LOCATION, "route_planner: dji: invalid search direct %d", search_direct);
        return;
    }
    if(edge.type != 1 && edge.type != 2 && edge.type != 3) {
        emitAlgorithmLog(log_, LogLevel::Warn, GP_SOURCE_LOCATION, "route_planner: dji: unsupported edge type %d", edge.type);
        return;
    }
    if(edge.type == 3 && edge.params.size() < 3) {
        emitAlgorithmLog(log_, LogLevel::Warn, GP_SOURCE_LOCATION, "route_planner: dji: arc edge %s has invalid params", edge.id.c_str());
        return;
    }
    if(edge.type == 3) {
        const Point& start = route_map.nodes[edge.start_node_id].point;
        const Point& end = route_map.nodes[edge.end_node_id].point;
        Geolib::Arc arc(Geolib::Point(edge.params[0], edge.params[1]), edge.params[2],
                        Geolib::Point(start.x, start.y), Geolib::Point(end.x, end.y));
        if(bydirect) {
            start_yaw = arc.getYawAt(0.0);
            end_yaw = arc.getYawAt(1.0);
        } else {
            start_yaw = arc.getYawAt(1.0) + M_PI;
            end_yaw = arc.getYawAt(0.0) + M_PI;
        }
    } else if(edge.type == 1) {
        int ori_size = edge.orientations.size();
        if(!ori_size) {
            emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: dji: edge %s add failed", edge.id.c_str());
            return;
        }
        
        if(bydirect) {
            start_yaw = getYawFromQuaternion(edge.orientations[0]);
            end_yaw = getYawFromQuaternion(edge.orientations[ori_size-1]);
        } else {
            start_yaw = getYawFromQuaternion(edge.orientations[ori_size-1]) + M_PI;
            end_yaw = getYawFromQuaternion(edge.orientations[0]) + M_PI;
        }
    }
    else if(edge.type == 2)
    {
        double sx = route_map.nodes[edge.start_node_id].point.x;
        double sy = route_map.nodes[edge.start_node_id].point.y;
        double ex = route_map.nodes[edge.end_node_id].point.x;
        double ey = route_map.nodes[edge.end_node_id].point.y;
        start_yaw = atan2(ey - sy, ex - sx);
        end_yaw = start_yaw;
        if(!bydirect)
        {
            start_yaw += M_PI;
            end_yaw += M_PI;
        }
    }
    
    // 角度归一化到 [-π, π]
    start_yaw = normalizeAngle(start_yaw);
    end_yaw = normalizeAngle(end_yaw);

    //ROS_INFO("********** edge: %s  s: %.2f  e: %.2f  weight: %.2f  d: %d",edge.id.c_str(),start_yaw, end_yaw,edge.weight,edge.limit.direct);
    dji_edge ep;
    ep.s_yaw = start_yaw;
    ep.e_yaw = end_yaw;
    int from ,to;
    from = edge.start_node_id;
    to = edge.end_node_id;
    if(!bydirect)
    {
        from = edge.end_node_id;
        to = edge.start_node_id;
    }
    ep.f = from;
    ep.v = to;
    ep.w = edge.weight;
    ep.route_edge_index = route_edge_index;
    ep.direct = search_direct;
    ep.next = head_[from];
    head_[from] = nodeindex_++;

    edges_.push_back(ep);
}

double GraphSearch::vehicleStartYaw(const dji_edge& edge, int drive_direct) const
{
    const double yaw = edge.s_yaw +
        (drive_direct == SEARCH_DIRECT_REVERSE ? M_PI : 0.0);
    return normalizeAngle(yaw);
}

double GraphSearch::vehicleEndYaw(const dji_edge& edge, int drive_direct) const
{
    const double yaw = edge.e_yaw +
        (drive_direct == SEARCH_DIRECT_REVERSE ? M_PI : 0.0);
    return normalizeAngle(yaw);
}



std::vector<int> GraphSearch::findShortestPath(int source, int target) 
{
    std::vector<int> emptypath;
    int nodesize = nodesize_;//graph_.size();
    if(!isinit_)
    {
        emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: dji: not init!");
        return emptypath;
    }
    //setMap(route_map_);
    if(!nodesize)
    {
        emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: dji: empty graph!");
        return emptypath;
    }
    if(source < 0 || source >=nodesize)
    {
        emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: dji: wrong start! (%d,%d)",source,nodesize);
        return emptypath;
    }
    if(target < 0 || target >=nodesize)
    {
        emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: dji: wrong end! (%d,%d)",target,nodesize);
        return emptypath;
    }
    if(source == target)
    {
        //emptypath.push_back(source);
        //emptypath.push_back(target);
        length_ = 0.0;
        return emptypath;
    }
    std::vector<int> parent(nodesize);     // Parent array to store shortest path tree
    std::vector<double> dist(nodesize);    // The output array. dist[i] will hold

    // sptSet[i] will true if vertex i is included / in shortest
    // path tree or shortest distance from source to i is finalized
    bool sptSet[nodesize];

    // Initialize all distances as INFINITE and stpSet[] as false
    for (int i = 0; i < nodesize; i++) {
        //parent[0] = -1;
        parent[i] = -1;
        dist[i] = INT_MAX_; //INT_MAX
        sptSet[i] = false;
    }

    // Distance of source vertex from itself is always 0
    dist[source] = 0;
    std::priority_queue<dji_node> pq;
    pq.push(dji_node(source, 0));
    while(!pq.empty()) {
        dji_node num = pq.top();
        pq.pop();
        int u = num.num;
        if(sptSet[u]) continue;
        // Mark the picked vertex as processed
        sptSet[u] = true;

        // Update dist value of the adjacent vertices of the
        // picked vertex.
        for(int i = head_[u]; i != -1; i = edges_[i].next) {  //在es中，相同from出发指向的顶点为从head[from]开始的一项，逐项使用next寻找下去，直到找到第一个被输
            if(edges_[i].w >= BLOCKED_EDGE_WEIGHT) continue;
                                                        //入的项，其next值为-1
            int v = edges_[i].v;
            if(!sptSet[v] && dist[v] > dist[u] + edges_[i].w) 
            { 
                dist[v] = dist[u] + edges_[i].w;
                parent[v] = u;
                pq.push(dji_node(v, dist[v]));
            }
        }
        if (u == target) return getSolution(parent, dist, source, target);
    }

    // print the constructed distance array
    return getSolution(parent, dist, source, target);
}

int GraphSearch::outDegree(int node, bool traversable_only) const
{
    if(node < 0 || node >= nodesize_) return 0;
    int degree = 0;
    for(int edge_index = head_[node]; edge_index != -1;
        edge_index = edges_[edge_index].next) {
        if(!traversable_only || edges_[edge_index].w < BLOCKED_EDGE_WEIGHT) {
            ++degree;
        }
    }
    return degree;
}

int GraphSearch::inDegree(int node, bool traversable_only) const
{
    if(node < 0 || node >= nodesize_) return 0;
    int degree = 0;
    for(size_t i = 0; i < edges_.size(); ++i) {
        if(edges_[i].v == node &&
           (!traversable_only || edges_[i].w < BLOCKED_EDGE_WEIGHT)) {
            ++degree;
        }
    }
    return degree;
}


bool GraphSearch::isTopologicallyReachable(int source, int target,
                                        bool traversable_only,
                                        int& expanded) const
{
    expanded = 0;
    if(source < 0 || target < 0 || source >= nodesize_ || target >= nodesize_) {
        return false;
    }
    std::vector<bool> visited(nodesize_, false);
    std::queue<int> pending;
    visited[source] = true;
    pending.push(source);
    while(!pending.empty()) {
        const int node = pending.front();
        pending.pop();
        ++expanded;
        if(node == target) return true;
        for(int edge_index = head_[node]; edge_index != -1;
            edge_index = edges_[edge_index].next) {
            const dji_edge& edge = edges_[edge_index];
            if(traversable_only && edge.w >= BLOCKED_EDGE_WEIGHT) continue;
            if(edge.v >= 0 && edge.v < nodesize_ && !visited[edge.v]) {
                visited[edge.v] = true;
                pending.push(edge.v);
            }
        }
    }
    return false;
}

RouteSearchResult GraphSearch::findShortestPathResult(int source, int target)
{
    RouteSearchResult result;
    result.diagnostics.source = source;
    result.diagnostics.target = target;

    if(!isinit_ || nodesize_ <= 0) {
        result.failure.trySet(planning_fault::PlanErrorCode::GP5004_SEARCH_NOT_INITIALIZED,
                              "dijkstra_search");
    } else if(source < 0 || target < 0 || source >= nodesize_ || target >= nodesize_) {
        result.failure.trySet(planning_fault::PlanErrorCode::GP5005_SEARCH_NODE_OUT_OF_RANGE,
                              "dijkstra_search");
    } else if(source == target) {
        result.path.push_back(source);
        result.path.push_back(target);
        return result;
    } else {
        result.diagnostics.raw_source_out_degree = outDegree(source, false);
        result.diagnostics.raw_target_in_degree = inDegree(target, false);
        result.diagnostics.source_out_degree = outDegree(source, true);
        result.diagnostics.target_in_degree = inDegree(target, true);
        result.diagnostics.blocked_edge_count = blockedEdgeCount();

        int raw_expanded = 0;
        int usable_expanded = 0;
        result.diagnostics.topology_reachable =
            isTopologicallyReachable(source, target, false, raw_expanded);
        result.diagnostics.traversable_reachable =
            isTopologicallyReachable(source, target, true, usable_expanded);
        result.diagnostics.expanded_states = usable_expanded;

        if(result.diagnostics.source_out_degree == 0) {
            if(result.diagnostics.topology_reachable &&
               !result.diagnostics.traversable_reachable) {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES,
                    "dijkstra_search");
            } else if(result.diagnostics.raw_source_out_degree == 0) {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP5001_SOURCE_HAS_NO_OUT_EDGE,
                    "dijkstra_search");
            } else {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP5003_TOPOLOGY_UNREACHABLE,
                    "dijkstra_search");
            }
        } else if(result.diagnostics.target_in_degree == 0) {
            if(result.diagnostics.topology_reachable &&
               !result.diagnostics.traversable_reachable) {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES,
                    "dijkstra_search");
            } else if(result.diagnostics.raw_target_in_degree == 0) {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP5002_TARGET_HAS_NO_IN_EDGE,
                    "dijkstra_search");
            } else {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP5003_TOPOLOGY_UNREACHABLE,
                    "dijkstra_search");
            }
        } else {
            result.path = findShortestPath(source, target);
            result.length = length_;
            if(!result.path.empty()) return result;
            if(result.diagnostics.topology_reachable &&
               !result.diagnostics.traversable_reachable) {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES,
                    "dijkstra_search");
            } else if(!result.diagnostics.topology_reachable) {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP5003_TOPOLOGY_UNREACHABLE,
                    "dijkstra_search");
            } else {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP8005_PATH_RECONSTRUCTION_FAILED,
                    "dijkstra_search");
            }
        }
    }

    result.failure.put("source_index", source);
    result.failure.put("target_index", target);
    result.failure.put("node_count", nodesize_);
    result.failure.put("search_edge_count", edges_.size());
    result.failure.put("source_out_degree", result.diagnostics.source_out_degree);
    result.failure.put("target_in_degree", result.diagnostics.target_in_degree);
    result.failure.put("raw_source_out_degree", result.diagnostics.raw_source_out_degree);
    result.failure.put("raw_target_in_degree", result.diagnostics.raw_target_in_degree);
    result.failure.put("blocked_edge_count", result.diagnostics.blocked_edge_count);
    result.failure.put("topology_reachable", result.diagnostics.topology_reachable);
    result.failure.put("traversable_reachable", result.diagnostics.traversable_reachable);
    return result;
}

namespace {

typedef std::tuple<int, int, int> AckermannStateKey;

struct AckermannQueueState
{
    AckermannStateKey key;
    double cost;

    AckermannQueueState(const AckermannStateKey& state_key, double state_cost)
        : key(state_key), cost(state_cost) {}

    bool operator<(const AckermannQueueState& other) const
    {
        return cost > other.cost;
    }
};

void recordBlockedAngle(SearchDiagnostics& diagnostics,
                        double angle, bool start_block)
{
    const int total_blocks = diagnostics.start_yaw_block_count +
                             diagnostics.turn_block_count;
    if(total_blocks == 0) {
        diagnostics.min_block_angle = angle;
        diagnostics.max_block_angle = angle;
    } else {
        diagnostics.min_block_angle = std::min(diagnostics.min_block_angle, angle);
        diagnostics.max_block_angle = std::max(diagnostics.max_block_angle, angle);
    }
    if(start_block) {
        ++diagnostics.start_yaw_block_count;
    } else {
        ++diagnostics.turn_block_count;
    }
}

}  // namespace

AckermannSearchResult GraphSearch::findAckermannPathResult(
    int source, int target, double robot_yaw, double start_yaw_threshold)
{
    AckermannSearchResult result;
    result.diagnostics.source = source;
    result.diagnostics.target = target;

    const char* stage = "ackermann_search";
    if(!isinit_ || nodesize_ <= 0) {
        result.failure.trySet(planning_fault::PlanErrorCode::GP5004_SEARCH_NOT_INITIALIZED,
                              stage);
    } else if(source < 0 || target < 0 || source >= nodesize_ || target >= nodesize_) {
        result.failure.trySet(planning_fault::PlanErrorCode::GP5005_SEARCH_NODE_OUT_OF_RANGE,
                              stage);
    } else if(source == target) {
        result.path.push_back(source);
        return result;
    } else {
        result.diagnostics.raw_source_out_degree = outDegree(source, false);
        result.diagnostics.raw_target_in_degree = inDegree(target, false);
        result.diagnostics.source_out_degree = outDegree(source, true);
        result.diagnostics.target_in_degree = inDegree(target, true);
        result.diagnostics.blocked_edge_count = blockedEdgeCount();

        int raw_expanded = 0;
        int traversable_expanded = 0;
        result.diagnostics.topology_reachable =
            isTopologicallyReachable(source, target, false, raw_expanded);
        result.diagnostics.traversable_reachable =
            isTopologicallyReachable(source, target, true, traversable_expanded);

        if(result.diagnostics.source_out_degree == 0) {
            if(result.diagnostics.topology_reachable &&
               !result.diagnostics.traversable_reachable) {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES,
                    stage);
            } else {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP6001_ACKERMANN_SOURCE_HAS_NO_FIRST_EDGE,
                    stage);
            }
        } else if(result.diagnostics.target_in_degree == 0) {
            result.failure.trySet(
                result.diagnostics.topology_reachable &&
                !result.diagnostics.traversable_reachable
                    ? planning_fault::PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES
                    : planning_fault::PlanErrorCode::GP6002_ACKERMANN_TOPOLOGY_UNREACHABLE,
                stage);
        } else if(!result.diagnostics.topology_reachable) {
            result.failure.trySet(
                planning_fault::PlanErrorCode::GP6002_ACKERMANN_TOPOLOGY_UNREACHABLE,
                stage);
        } else if(!result.diagnostics.traversable_reachable) {
            result.failure.trySet(
                planning_fault::PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES,
                stage);
        } else {
            typedef std::map<AckermannStateKey, double> DistanceMap;
            typedef std::map<AckermannStateKey, AckermannStateKey> ParentMap;
            DistanceMap dist;
            ParentMap parent;
            std::priority_queue<AckermannQueueState> open_list;

            const AckermannStateKey start_state(source, -1, 0);
            dist[start_state] = 0.0;
            open_list.push(AckermannQueueState(start_state, 0.0));

            AckermannStateKey best_target(-1, -1, 0);
            bool reached_target = false;

            while(!open_list.empty()) {
                const AckermannQueueState queued = open_list.top();
                open_list.pop();

                const DistanceMap::const_iterator current_dist = dist.find(queued.key);
                if(current_dist == dist.end() || queued.cost > current_dist->second) {
                    continue;
                }

                ++result.diagnostics.expanded_states;
                const int current_node = std::get<0>(queued.key);
                const int incoming_edge_index = std::get<1>(queued.key);
                const int incoming_drive_direct = std::get<2>(queued.key);

                if(current_node == target && incoming_edge_index >= 0) {
                    best_target = queued.key;
                    result.length = queued.cost;
                    reached_target = true;
                    break;
                }

                double incoming_yaw = normalizeAngle(robot_yaw);
                const bool initial_state = incoming_edge_index < 0;
                if(!initial_state) {
                    incoming_yaw = vehicleEndYaw(edges_[incoming_edge_index],
                                                 incoming_drive_direct);
                }

                for(int edge_index = head_[current_node]; edge_index != -1;
                    edge_index = edges_[edge_index].next) {
                    const dji_edge& outgoing_edge = edges_[edge_index];
                    if(outgoing_edge.w < 0.0 ||
                       outgoing_edge.w >= BLOCKED_EDGE_WEIGHT) {
                        continue;
                    }

                    int drive_options[2] = {0, 0};
                    const int option_count = driveDirectOptions(
                        outgoing_edge.direct, drive_options);
                    if(initial_state) {
                        result.diagnostics.start_option_count += option_count;
                    }

                    for(int option_index = 0; option_index < option_count; ++option_index) {
                        const int candidate_drive_direct = drive_options[option_index];
                        const double outgoing_yaw = vehicleStartYaw(
                            outgoing_edge, candidate_drive_direct);
                        const double angle_diff = std::fabs(
                            normalizeAngle(outgoing_yaw - incoming_yaw));
                        const double threshold = initial_state
                            ? start_yaw_threshold : turn_angle_threshold_;
                        if(angle_diff > threshold) {
                            recordBlockedAngle(result.diagnostics, angle_diff,
                                               initial_state);
                            continue;
                        }

                        const double new_cost = queued.cost + outgoing_edge.w;
                        const AckermannStateKey next_state(
                            outgoing_edge.v, edge_index, candidate_drive_direct);
                        DistanceMap::iterator old_dist = dist.find(next_state);
                        if(old_dist == dist.end() || new_cost < old_dist->second) {
                            dist[next_state] = new_cost;
                            parent[next_state] = queued.key;
                            open_list.push(AckermannQueueState(next_state, new_cost));
                        }
                    }
                }
            }

            if(reached_target) {
                std::vector<int> reverse_nodes;
                std::vector<PathSegmentSelection> reverse_segments;
                AckermannStateKey state = best_target;
                bool reconstruction_ok = true;
                while(state != start_state) {
                    const int node = std::get<0>(state);
                    const int edge_index = std::get<1>(state);
                    const int drive_direct = std::get<2>(state);
                    if(edge_index < 0 || edge_index >= static_cast<int>(edges_.size())) {
                        reconstruction_ok = false;
                        break;
                    }
                    const dji_edge& edge = edges_[edge_index];
                    PathSegmentSelection segment;
                    segment.route_edge_index = edge.route_edge_index;
                    segment.from = edge.f;
                    segment.to = edge.v;
                    segment.drive_direct = drive_direct;
                    reverse_nodes.push_back(node);
                    reverse_segments.push_back(segment);

                    const ParentMap::const_iterator previous = parent.find(state);
                    if(previous == parent.end() ||
                       reverse_segments.size() > edges_.size() * 2 + 1) {
                        reconstruction_ok = false;
                        break;
                    }
                    state = previous->second;
                }

                if(reconstruction_ok) {
                    reverse_nodes.push_back(source);
                    std::reverse(reverse_nodes.begin(), reverse_nodes.end());
                    std::reverse(reverse_segments.begin(), reverse_segments.end());
                    result.path.swap(reverse_nodes);
                    result.segments.swap(reverse_segments);
                    result.diagnostics.candidate_count = 1;
                    result.diagnostics.constrained_reachable = true;
                    return result;
                }
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP6005_ACKERMANN_RECONSTRUCTION_FAILED,
                    stage);
            } else if(result.diagnostics.start_option_count > 0 &&
                      result.diagnostics.start_yaw_block_count ==
                          result.diagnostics.start_option_count) {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP6004_ACKERMANN_START_YAW_MISMATCH,
                    stage);
            } else {
                result.failure.trySet(
                    planning_fault::PlanErrorCode::GP6003_ACKERMANN_TURN_CONSTRAINT_BLOCKED,
                    stage);
            }
        }
    }

    result.failure.put("source_index", source);
    result.failure.put("target_index", target);
    result.failure.put("source_out_degree", result.diagnostics.source_out_degree);
    result.failure.put("target_in_degree", result.diagnostics.target_in_degree);
    result.failure.put("start_option_count", result.diagnostics.start_option_count);
    result.failure.put("start_yaw_block_count", result.diagnostics.start_yaw_block_count);
    result.failure.put("turn_block_count", result.diagnostics.turn_block_count);
    result.failure.put("expanded_states", result.diagnostics.expanded_states);
    result.failure.put("min_block_angle_rad", result.diagnostics.min_block_angle);
    result.failure.put("max_block_angle_rad", result.diagnostics.max_block_angle);
    result.failure.put("topology_reachable", result.diagnostics.topology_reachable);
    result.failure.put("traversable_reachable", result.diagnostics.traversable_reachable);
    return result;
}

int GraphSearch::minDistance(const std::vector<double> &dist, bool sptSet[]) {

    // Initialize min value
    int min = 1000.0, min_index; //INT_MAX
    for (int v = 0; v < dist.size(); v++)
        if (sptSet[v] == false && dist[v] <= min)
            min = dist[v], min_index = v;
    return min_index;
}

void GraphSearch::setPath(std::vector<int> &path, const std::vector<int> &parent, int j) {

    // Base Case : If j is source
    if (parent[j] == -1)
        return;

    setPath(path, parent, parent[j]);
    path.push_back(j);
}

/*
std::vector<int> GraphSearch::getSolution(const std::vector<int> &parent, const std::vector<double> &dist, int source, int target) {

    std::vector<int> path;
    path.clear();
    length_ = dist[target];
    if (length_ >= INT_MAX_) {
        return path;
    }

    path.push_back(source);
    setPath(path, parent, target);
    return path;
}
*/

std::vector<int> GraphSearch::getSolution(const std::vector<int> &parent, 
                                      const std::vector<double> &dist, 
                                      int source, int target) {
    std::vector<int> path;
    length_ = dist[target];
    
    // 检查目标是否可达
    if (length_ >= INT_MAX_) {
        emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "Target %d is unreachable from source %d", target, source);
        LOG(INFO) << "Target " << target << " is unreachable from source " << source;
        return path;
    }
    
    // 从目标节点回溯构建路径
    std::vector<int> temp_path;
    int current = target;
    
    while (current != -1) {
	LOG(INFO) << "from target, current: " << current;
        temp_path.push_back(current);
        current = parent[current];
        
        // 安全检查
        if (temp_path.size() > nodesize_) {
            emitAlgorithmLog(log_, LogLevel::Error, GP_SOURCE_LOCATION, "Path reconstruction: infinite loop!");
            LOG(INFO) << "Path reconstruction: infinite loop!";
            return std::vector<int>();
        }
    }
    
    // 反转路径
    std::reverse(temp_path.begin(), temp_path.end());
    
    // 验证路径
    if (temp_path.empty() || temp_path[0] != source) {
        emitAlgorithmLog(log_, LogLevel::Error, GP_SOURCE_LOCATION, "Path error: expected start %d, got %d", 
                 source, temp_path.empty() ? -1 : temp_path[0]);
        LOG(INFO) << "Path error: expected start " << source << ", got " << temp_path.empty() ? -1 : temp_path[0];
        return std::vector<int>();
    }
    
    emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "Successfully reconstructed path: %zu nodes", temp_path.size());
    LOG(INFO) << "Successfully reconstructed path: " << temp_path.size() << " nodes";
    return temp_path;
}

std::vector<int> GraphSearch::findShortestPath(int source, int target, double& length) 
{
    std::vector<int> emptypath;
    int nodesize = nodesize_;//graph_.size();
    LOG(INFO) << "route_map.nodes.size, nodesize = " << nodesize;
    if(!isinit_)
    {
        emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: dji: not init!");
        LOG(INFO) << "route_planner: dji: not init!";
        return emptypath;
    }
    //setMap(route_map_);
    if(!nodesize)
    {
        emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: dji: empty graph!");
        LOG(INFO) << "route_planner: dji: empty graph!";
        return emptypath;
    }
    if(source < 0 || source >=nodesize)
    {
        emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: dji: wrong start! (%d,%d)",source,nodesize);
        LOG(INFO) << "source err, source: " << source << ", nodesize: " << nodesize;
        return emptypath;
    }
    if(target < 0 || target >=nodesize)
    {
        emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: dji: wrong end! (%d,%d)",target,nodesize);
        LOG(INFO) << "target err, target: " << target << ", nodesize: " << nodesize;
        return emptypath;
    }
    if(source == target)
    {
        //emptypath.push_back(source);
        //emptypath.push_back(target);
        length_ = 0.0;
        LOG(INFO) << "retrun (source == target), source: " << source << ", target: " << target;
        return emptypath;
    }
    std::vector<int> parent(nodesize);     // Parent array to store shortest path tree
    std::vector<double> dist(nodesize);    // The output array. dist[i] will hold
    std::vector<double> endyaw(nodesize);

    // sptSet[i] will true if vertex i is included / in shortest
    // path tree or shortest distance from source to i is finalized
    bool sptSet[nodesize];

    // Initialize all distances as INFINITE and stpSet[] as false
    for (int i = 0; i < nodesize; i++) {
        //parent[0] = -1;
        parent[i] = -1;
        dist[i] = INT_MAX_; //INT_MAX
        sptSet[i] = false;
        endyaw[i] = 0;
    }

    // Distance of source vertex from itself is always 0
    dist[source] = 0;
    std::priority_queue<dji_node> pq;
    pq.push(dji_node(source, 0));
    emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "Starting Dijkstra from %d to %d", source, target);
    LOG(INFO) << "Starting Dijkstra from " << source << " to " << target;
    while(!pq.empty()) {
        dji_node num = pq.top();
        pq.pop();
        int u = num.num;
        if(sptSet[u]) continue;
        sptSet[u] = true;
 
        // Update dist value of the adjacent vertices of the
        // picked vertex.
        for(int i = head_[u]; i != -1; i = edges_[i].next) {  //在es中，相同from出发指向的顶点为从head[from]开始的一项，逐项使用next寻找下去，直到找到第一个被输
                                                        //入的项，其next值为-1
            int v = edges_[i].v;
            double edge_weight = edges_[i].w;
            if(edge_weight >= BLOCKED_EDGE_WEIGHT) continue;

            // 检查权重是否有效
            if (edge_weight < 0) {
                emitAlgorithmLog(log_, LogLevel::Warn, GP_SOURCE_LOCATION, "Negative edge weight %f from %d to %d", edge_weight, u, v);
                LOG(INFO) << "Negative edge weight " << edge_weight << " from " << u << " to " << v;
                // continue;
            }
            if(chassistype_ == 20)
            {
                // Keep the existing relaxation behavior for Ackermann search.
                LOG(INFO) << "edge u: " << u << ", f: " << edges_[i].f;
                if(!sptSet[v] && (u == edges_[i].f))
		{ 
		    LOG(INFO) << "checkyaw is true";
                    if(dist[v] > dist[u] + edges_[i].w)
                    {
                        endyaw[v] = edges_[i].e_yaw;
                        dist[v] = dist[u] + edges_[i].w;
                        parent[v] = u;
                        pq.push(dji_node(v, dist[v]));
			LOG(INFO) << "Update node 1: " << v << " distance to " << dist[v] << ", parent " << u << ", edges_[i].w: " <<  edges_[i].w;
                    }
                }
            }
            else
            {
                if(!sptSet[v] && dist[v] > dist[u] + edges_[i].w) 
                {
                    dist[v] = dist[u] + edges_[i].w;
                    parent[v] = u;
                    pq.push(dji_node(v, dist[v]));
                    // 打印更新信息
                    emitAlgorithmLog(log_, LogLevel::Debug, GP_SOURCE_LOCATION, "Update node %d distance to %f, parent %d", v, dist[v], u);
                    LOG(INFO) << "Update node 2: " << v << " distance to " << dist[v] << ", parent " << u << ", edges_[i].w: " <<  edges_[i].w;
                }
            }
        }           

        if (u == target) 
        {
            length = dist[target];
	    LOG(INFO) << "u == target";
            return getSolution(parent, dist, source, target);
        }
    }
    length = dist[target];
    // print the constructed distance array
    return getSolution(parent, dist, source, target);
}

}  // namespace gp_core
