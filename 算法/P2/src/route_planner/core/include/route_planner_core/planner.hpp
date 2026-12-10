#pragma once

#include <route_planner_core/types.hpp>
#include <route_planner_core/dji.hpp>
#include <route_planner_core/source_location.hpp>
#include <geo_lib/common.h>
#include <planning_fault/plan_fault.h>
#include <cstdarg>
#include <cstddef>

namespace gp_core {

struct replanRuler {
  std::string first_id, second_id, add_id;
};
struct PathRuler {
  std::string goal_id, check_id, add_id;
};

// 同一实例可连续处理请求。拆边和封边只发生在传入的工作副本上。
class Planner {
public:
  virtual ~Planner() = default;
  bool route(const RouteRequest& request, GeometryGraph graph, RouteResponse& result);
  bool sortWaypoints(const TspRequest& request, GeometryGraph graph, TspResponse& result);

  // 原 SDK 中可配置、可观察的业务状态由这一份实例持有。
  int chassistype_ = 20;
  int current_edge_index_ = -1, update_start_id_ = -1, update_end_id_ = -1;
  bool is_graph_change_ = false;
  double planner_yaw_ = 1.0, turn_angle_threshold_ = 1.57, robot_yaw_ = 0.0;
  bool back_speed_limite_ = false, replan_flag_ = false;
  double update_edge_dis_ = 0.1, dynamic_line_keep_dis_ = 3.0;
  double dynamic_bezier_factor_ = 0.3, d_plan_speed_ = 0.5;
  bool d_plan_update_start_ = false, d_plan_update_goal_ = false;
  std::vector<Geolib::Point> obs_points_;
  std::vector<replanRuler> replanRulers_;
  std::vector<PathRuler> pathRulers_;
  planning_fault::PlanFault current_fault_;
  std::vector<PathSegmentSelection> selected_segments_;

  bool dynamic_changemap(Pose start, Pose goal, GeometryGraph& graph);
  bool getRoutePlan(Pose start, Pose goal, GeometryGraph& graph, std::vector<int>& indices,
                    const std::vector<Pose>& points, int type);
  bool unStopPlan(GeometryGraph& graph, const std::vector<Pose>& points,
                  std::vector<int>& indices, double yaw);
  bool updateGraph(GeometryGraph& graph, const Pose& pose, int& index, bool start = false,
                   planning_fault::PlanErrorCode off_graph_code = planning_fault::PlanErrorCode::GP4002_GOAL_OFF_GRAPH);
  bool updatepointcloudobstacle(GeometryGraph& graph, std::vector<int>, const Pose&);
  bool checkedgebypointcloud(const GeometryGraph& graph, const Edge& edge);
  bool getEdge(const GeometryGraph& graph, Edge& edge, int start, int end, int preferred = -1);
  bool reconfigurePlan(const GeometryGraph& graph, std::vector<int> indices, RoutePath& path);
  double getmindis2edge(const GeometryGraph& graph, const Edge& edge, Point point,
                        Point& nearest, std::vector<double>& directions);
  void getmindis2node(GeometryGraph& graph, const Point& point, Point& nearest,
                      double& distance, int& index);

protected:
  // 平台按旧请求的检查次序插入取图、坐标转换和时钟。
  bool checkRouteRequest(const RouteRequest& request);
  bool routeOnMap(const RouteRequest& request, GeometryGraph graph, RouteResponse& result);
  bool sortOnMap(const TspRequest& request, GeometryGraph graph, TspResponse& result);
  virtual bool prepareObstaclePoints() { return true; }
  virtual Time routeStamp() const;
  virtual void clearObstacleMarker() {}
  virtual void logCurrentFault() const;
  enum class MessageLevel { info, warn, error };
  virtual void writeMessage(SourceLocation, MessageLevel, const char*, std::va_list) const {}
  AlgorithmLog search_log_ = nullptr;

  struct HistorySize { std::size_t nodes, edges, indices; };
  virtual HistorySize historySize() const { return history_size_; }
  virtual void remember(const GeometryGraph& graph, const std::vector<int>& indices);
  virtual bool assembleResult(const GeometryGraph& graph, const std::vector<int>& indices,
                              RoutePath& result);
private:
  HistorySize history_size_{0, 0, 0};
  void message(SourceLocation location, MessageLevel level, const char* format, ...) const
#if defined(__GNUC__)
      __attribute__((format(printf, 4, 5)))
#endif
      ;
};

double get_dyaw(double robot, double goal);
void check_route_direct(int direct, double yaw, std::vector<double>& directions);

}  // namespace gp_core
