#include <route_planner/diagnostics_config.hpp>
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
#include <module_diagnostics/diagnostic_source.hpp>
#endif
/*********************************************************************
*
* Software License Agreement (BSD License)
*
*  Copyright (c) 2008, Willow Garage, Inc.
*  All rights reserved.
*
* Author: Eitan Marder-Eppstein
*********************************************************************/
#ifndef ROUTE_PLANNER_ROS_H_
#define ROUTE_PLANNER_ROS_H_

// =========================
// ROS2 core
// =========================
#include <rclcpp/rclcpp.hpp>
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
#include <communication_msgs/global_planner_fault_tools.hpp>
#endif

// =========================
// TF2 (ROS2 replacement for tf)
// =========================
#include <tf2/utils.h>
#include <tf2/LinearMath/Quaternion.h>
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>
#include <tf2_ros/buffer.h>
#include <tf2_ros/transform_listener.h>

// =========================
// Standard / STL
// =========================
#include <vector>
#include <string>
#include <chrono>
#include <cstdint>
#include <mutex>

// 如果你原来 cpp 里用 boost::thread，不丢东西：先保留
#include <boost/thread.hpp>

// =========================
// ROS2 msgs/srvs
// =========================
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <geometry_msgs/msg/pose.hpp>
#include <geometry_msgs/msg/point.hpp>

#include <nav_msgs/msg/path.hpp>
#include <nav_msgs/srv/get_plan.hpp>

#include <sensor_msgs/msg/point_cloud2.hpp>

// =========================
// Your packages (ROS2 msg/srv namespaces)
// =========================
#include <route_planner/dji.h>
#include <route_planner_core/planner.hpp>
#include <planning_fault/plan_fault.h>
#include <route_planner/plan_validation.h>
#include <route_planner/tsp.h>

#include <sta_nav_msgs/msg/geometry_graph.hpp>
#include <sta_nav_msgs/msg/edge.hpp>
#include <sta_nav_msgs/msg/node.hpp>
#include <sta_nav_msgs/msg/route_path.hpp>

#include <sta_nav_srvs/srv/get_route_path.hpp>
#include <sta_nav_srvs/srv/get_tsp_path.hpp>
// #include <route_map_server/srv/get_route_map.hpp>
#include <route_map_srvs/srv/get_route_map.hpp>

// geo lib
#include <geo_lib/geo_ulti.h>

// 统一心跳发布器（communication_msgs deb 包提供）
#include "heart_beat_publisher.h"

#include <atomic>
#include <ld_logger_msgs/msg/mqtt_logger.hpp>

namespace route_planner {

using gp_core::replanRuler;
using gp_core::PathRuler;

/**
 * @class RoutePlanner
 * @brief Provides a ROS wrapper for the navfn planner which runs a fast, interpolated navigation function on a costmap.
 *
 * 迁移原则：不丢任何东西，只把 ROS1 API/类型替换为 ROS2 等价 API/类型。
 */
class RoutePlanner : public rclcpp::Node, public gp_core::Planner
{
public:
  /**************************************************************************
   * 函数名: RoutePlanner
   * 功能: 构造函数
   * 时间: 2024/02/21
   * 作者: zqy
   */
  RoutePlanner();

  // Two-phase construction used by the single-node executable.
  explicit RoutePlanner(const std::string& node_name);

  /**************************************************************************
   * 函数名: RoutePlanner
   * 功能: 构造函数
   * 参数:
   *    @[in ] name: 节点名
   *    @[in ] tf: 坐标变换（ROS2：tf2_ros::Buffer）
   * 时间: 2024/02/21
   * 作者: zqy
   */
  RoutePlanner(std::string name, tf2_ros::Buffer* tf);

  // =========================
  // 参数统一封装
  // =========================
  struct Params
  {
    // glog
    std::string glog_dir = "/opt/leador/logs/route_planner_";

    // move_base / vehicle
    bool back_speed_limite = false;
    int chassis_type = 20;

    // planner parameters
    double d_line = 3.0;
    double update_edge_dis = 0.1;
    double angle = 1.0;
    double curve_factor = 0.3;

    // d_plan
    double d_plan_speed = 0.5;

    // replan rulers
    std::string ruler1;
    std::string ruler2;
    std::string ruler3;
    std::string ruler4;
    std::string ruler5;

    std::string file_path;
  };


  /**************************************************************************
   * 函数名: initialize
   * 功能: 初始化函数
   * 参数:
   *    @[in ] name: 节点名
   *    @[in ] tf: 坐标变换（ROS2：tf2_ros::Buffer）
   * 返回值: void
   * 时间: 2024/02/21
   * 作者: zqy
   */
  void initialize(std::string name, tf2_ros::Buffer* tf);

  /**************************************************************************
   * 函数名: reconfigurePlan
   * 功能: 根据规划结果配置输出路线
   * 参数:
   *    @[in ] route_map: 路网数据
   *    @[in ] pathpoint: 规划下标
   *    @[out ] plan: 输出的规划路线
   * 返回值: bool： true配置路网完成，false配置路网失败
   * 时间: 2024/02/21
   * 作者: zqy
   */
  bool reconfigurePlan(const sta_nav_msgs::msg::GeometryGraph& route_map,
                       std::vector<int> pathpoint,
                       sta_nav_msgs::msg::RoutePath& plan);

  /**************************************************************************
   * 函数名: updateGraph
   * 功能: 更新路网
   * 参数:
   *    @[out ] route_map: 路网数据
   *    @[in ] posepoint: 更新点
   *    @[out ] node_index: 更新后点的数组下标
   *    @[in ] isStart: 是否是起点标识
   * 返回值: bool： true更新路网完成，false更新路网失败
   * 时间: 2024/02/21
   * 作者: zqy
   */
  bool updateGraph(sta_nav_msgs::msg::GeometryGraph& route_map,
                   const geometry_msgs::msg::Pose& posepoint,
                   int& node_index,
                   bool isStart = false,
                   planning_fault::PlanErrorCode off_graph_code =
                       planning_fault::PlanErrorCode::GP4002_GOAL_OFF_GRAPH);

  /**************************************************************************
   * 函数名: updateobstacle
   * 功能: 障碍物更新路网（已不使用）
   * 时间: 2024/02/21
   * 作者: zqy
   */
  bool updateobstacle(sta_nav_msgs::msg::GeometryGraph& route_map,
                      std::vector<int> route_path,
                      const geometry_msgs::msg::Pose& posepoint);

  /**************************************************************************
   * 函数名: updatepointcloudobstacle
   * 功能: 障碍物点云更新路网
   * 参数:
   *    @[out ] route_map: 路网数据
   *    @[in ] route_path: 原来规划路线
   *    @[in ] posepoint: 检测点坐标
   * 返回值: bool： true更新路网完成，false更新路网失败
   * 时间: 2024/02/21
   * 作者: zqy
   */
  bool updatepointcloudobstacle(sta_nav_msgs::msg::GeometryGraph& route_map,
                                std::vector<int> route_path,
                                const geometry_msgs::msg::Pose& posepoint);

  /**************************************************************************
   * 函数名: getEdge
   * 功能: 获取路网边
   * 参数:
   *    @[in ] route_map: 路网数据
   *    @[out ] edge: 获取路网边
   *    @[in ] start: 起点id
   *    @[in ] end: 终点id
   * 返回值: bool： true获取路网边成功，false获取路网边失败
   * 时间: 2024/02/21
   * 作者: zqy
   */
  bool getEdge(const sta_nav_msgs::msg::GeometryGraph& route_map,
               sta_nav_msgs::msg::Edge& edge,
               int start,
               int end,
               int preferred_edge_index = -1);

  /**************************************************************************
   * 函数名: route_path_callback
   * 功能: 路网规划服务回调
   * 参数:
   *    @[in ] req: 服务申请
   *    @[out ] res: 服务回应
   * 返回值: bool： true服务调用成功，false服务调用失败
   * 时间: 2024/02/21
   * 作者: zqy
   *
   * ROS2 迁移：回调签名改为 shared_ptr（这是 ROS2 service API 的等价写法）
   */
  void route_path_callback(
      const std::shared_ptr<sta_nav_srvs::srv::GetRoutePath::Request> req,
      std::shared_ptr<sta_nav_srvs::srv::GetRoutePath::Response> res);

  bool route_path_callback_impl(
      sta_nav_srvs::srv::GetRoutePath::Request & req,
      sta_nav_srvs::srv::GetRoutePath::Response & res);

  /**************************************************************************
   * 函数名: tsp_path_callback
   * 功能: tsp规划服务回调
   * 参数:
   *    @[in ] req: 服务申请
   *    @[out ] res: 服务回应
   * 返回值: bool： true服务调用成功，false服务调用失败
   * 时间: 2024/02/21
   * 作者: zqy
   *
   * ROS2 迁移：回调签名改为 shared_ptr
   */
  void tsp_path_callback(
      const std::shared_ptr<sta_nav_srvs::srv::GetTspPath::Request> req,
      std::shared_ptr<sta_nav_srvs::srv::GetTspPath::Response> res);

  bool tsp_path_callback_impl(
      sta_nav_srvs::srv::GetTspPath::Request & req,
      sta_nav_srvs::srv::GetTspPath::Response & res);
  /**************************************************************************
   * 函数名: getmindis2edge
   * 功能: 获取距离路网边最近的点
   * 参数:
   *    @[in ] route_map: 路网数据
   *    @[in ] edge: 路网边
   *    @[in ] pt: 检测点
   *    @[out ] closepoint: 最近点
   *    @[out ] v_direct: 最近点方向序列
   * 返回值: void
   * 时间: 2024/02/21
   * 作者: zqy
   */
  double getmindis2edge(const sta_nav_msgs::msg::GeometryGraph& route_map,
                        const sta_nav_msgs::msg::Edge& edge,
                        geometry_msgs::msg::Point pt,
                        geometry_msgs::msg::Point& closepoint,
                        std::vector<double>& v_direct);

  /**************************************************************************
   * 函数名: getmindis2node
   * 功能: 获取距离路网点最近的点
   * 参数:
   *    @[in ] route_map: 路网数据
   *    @[in ] pt: 检测点
   *    @[out ] nearpoint: 最近点
   *    @[out ] mindis: 最小距离
   *    @[out ] index: 最近点序号
   * 返回值: void
   * 时间: 2024/02/21
   * 作者: zqy
   */
  void getmindis2node(sta_nav_msgs::msg::GeometryGraph& route_map,
                      const geometry_msgs::msg::Point& pt,
                      geometry_msgs::msg::Point& nearpoint,
                      double& mindis,
                      int& index);

  /**************************************************************************
   * 函数名: start_heartbeat
   * 功能: 启动统一心跳（注册 1Hz 定时器，驱动 HeartBeatPublisher 发送）
   * 说明: 由 main() 在节点构造完成、HeartBeatPublisher::init() 之后调用，
   *       避免在构造期触发 shared_from_this 陷阱。
   * 返回值: void
   */
  void start_heartbeat();

  /**************************************************************************
   * 函数名: set_node_status
   * 功能: 设置节点心跳状态（供内部自检在异常/恢复时调用，线程安全）
   * 参数:
   *    @[in ] status: 目标状态枚举
   * 返回值: void
   */
  void set_node_status(communication_msgs::NodeStatus status);

  /**************************************************************************
   * 函数名: obsCB
   * 功能: 障碍物点云回调
   * 参数:
   *    @[in ] input: 障碍物消息
   * 返回值: void
   * 时间: 2024/02/21
   * 作者: zqy
   *
   * ROS2 迁移：PointCloud2::ConstPtr -> SharedPtr（等价）
   */
  void obsCB(const sensor_msgs::msg::PointCloud2::ConstSharedPtr input);

  /**************************************************************************
   * 函数名: checkedgebypointcloud
   * 功能: 检测路网边是否有障碍物
   * 参数:
   *    @[in ] route_map: 路网数据
   *    @[in ] edge: 路网边
   * 返回值: bool: true路网边有障碍物, false路网边无障碍物
   * 时间: 2024/02/21
   * 作者: zqy
   */
  bool checkedgebypointcloud(const sta_nav_msgs::msg::GeometryGraph& route_map,
                             sta_nav_msgs::msg::Edge edge);

  /**************************************************************************
   * 函数名: processPointcloud
   * 功能: 处理障碍物点云
   * 参数:
   *    @[in ] input: 障碍物点云
   * 返回值: void
   * 时间: 2024/02/21
   * 作者: zqy
   */
  bool processPointcloud(const sensor_msgs::msg::PointCloud2& input);

  /**************************************************************************
   * 函数名: unStopPlan
   * 功能: 处理障碍物点云
   * 参数:
   *    @[out ] route_map: 路网数据
   *    @[in ] unstop_points: 规划点
   *    @[out ] routepath_index: 规划结果
   *    @[in ] robot_yaw: 起始点朝向
   * 返回值: void
   * 时间: 2024/02/21
   * 作者: zqy
   */
  bool unStopPlan(sta_nav_msgs::msg::GeometryGraph& route_map,
                  const std::vector<geometry_msgs::msg::Pose>& unstop_points,
                  std::vector<int>& routepath_index,
                  double robot_yaw);

  void logCurrentFault() const override;
  const planning_fault::PlanFault& currentPlanFault() const {
    return current_fault_;
  }

  bool getRoutePlan(geometry_msgs::msg::Pose start,
                    geometry_msgs::msg::Pose goal,
                    sta_nav_msgs::msg::GeometryGraph& route_map,
                    std::vector<int>& routepath_index,
                    const std::vector<geometry_msgs::msg::Pose>& unstop_points,
                    int plan_type);

  bool dynamic_changemap(geometry_msgs::msg::Pose p_start,
                         geometry_msgs::msg::Pose p_goal,
                         sta_nav_msgs::msg::GeometryGraph& route_map);

  ~RoutePlanner() override;

private:
  bool prepareObstaclePoints() override;
  gp_core::Time routeStamp() const override;
  void clearObstacleMarker() override;
  HistorySize historySize() const override;
  void remember(const gp_core::GeometryGraph&, const std::vector<int>&) override;
  bool assembleResult(const gp_core::GeometryGraph&, const std::vector<int>&,
                      gp_core::RoutePath&) override;
  void writeMessage(gp_core::SourceLocation, MessageLevel, const char*, std::va_list) const override;
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
  std::shared_ptr<et7_diagnostics::Source> module_diagnostics_;
#endif
  void initializeDiagnostics();
  void recordDiagnosticFailure(const planning_fault::PlanFault & fault);
  void recordDiagnosticSuccess();
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
  void publishDiagnostics();
  std::unique_ptr<communication_msgs::GlobalPlannerFaultStore> diagnostic_store_;
  rclcpp::Publisher<communication_msgs::msg::GlobalPlannerFault>::SharedPtr diagnostic_pub_;
  rclcpp::CallbackGroup::SharedPtr diagnostic_group_;
  rclcpp::TimerBase::SharedPtr diagnostic_timer_;
  std::mutex diagnostic_publish_mutex_;
#endif
  rclcpp::Publisher<ld_logger_msgs::msg::MqttLogger>::SharedPtr logger_pub_;
  // 统一参数读取接口
  void load_parameters_();

  // glog 初始化（依赖参数）
  void init_glog_();

  Params params_;

public:
  // ======= 原成员全部保留（只换 ROS2 类型）=======

  // ROS2: TF2 buffer 指针（等价替代 tf::TransformListener*）
  tf2_ros::Buffer* tf_;  // tf树监听（迁移后实际是 buffer）

  // ROS2 publishers/subscribers
  rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pubPlannerCloud_;
  rclcpp::Subscription<sensor_msgs::msg::PointCloud2>::SharedPtr obs_sub_;  // 障碍物点云订阅

  bool is_get_route_;      // 路网获取标识
  bool initialized_;       // 初始化标识

  // 心跳 1Hz 定时器（驱动统一 HeartBeatPublisher 发送）
  rclcpp::TimerBase::SharedPtr heartbeat_timer_;

  // 当前心跳状态（timer 回调与 service 回调可能并发读写，用 atomic 保证安全）
  std::atomic<communication_msgs::NodeStatus> node_status_{communication_msgs::NodeStatus::RUNNING};

  // Heartbeat diagnostics: distinguish executor starvation from failures
  // inside the heartbeat publisher.
  std::atomic<std::uint64_t> heartbeat_sequence_{0};
  std::chrono::steady_clock::time_point heartbeat_last_fire_time_{};

  // Correlate heartbeat gaps with the continuously running point-cloud callback.
  std::atomic<std::uint64_t> obstacle_callback_sequence_{0};

  // ROS2 service servers / clients
  rclcpp::Service<sta_nav_srvs::srv::GetRoutePath>::SharedPtr route_path_server_;  // 路网规划服务端
  rclcpp::Service<sta_nav_srvs::srv::GetTspPath>::SharedPtr tsp_path_server_;      // TSP规划服务端

  // rclcpp::Client<route_map_server::srv::GetRouteMap>::SharedPtr route_map_client_;          // 路网地图客户端
  rclcpp::Client<route_map_srvs::srv::GetRouteMap>::SharedPtr route_map_client_;          // 路网地图客户端
  rclcpp::Client<sta_nav_srvs::srv::GetRoutePath>::SharedPtr free_path_client_;             // 自由路径规划客户端

  rclcpp::CallbackGroup::SharedPtr planner_cb_group_; // 串行化规划服务和共享规划状态回调
  rclcpp::CallbackGroup::SharedPtr client_cb_group_;  // 独立处理 service client 响应，避免同步等待死锁

  sensor_msgs::msg::PointCloud2 obs_pointcloud_;  // 障碍物点云

  std::vector<std::string> dplan_name_;

};

}  // namespace route_planner

#endif  // ROUTE_PLANNER_ROS_H_
