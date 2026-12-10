/*********************************************************************
*
* Software License Agreement (BSD License)
*
*  Copyright (c) 2008, Willow Garage, Inc.
*  All rights reserved.
*
*  Redistribution and use in source and binary forms, with or without
*  modification, are permitted provided that the following conditions
*  are met:
*
*   * Redistributions of source code must retain the above copyright
*     notice, this list of conditions and the following disclaimer.
*   * Redistributions in binary form must reproduce the above
*     copyright notice, this list of conditions and the following
*     disclaimer in the documentation and/or other materials provided
*     with the distribution.
*   * Neither the name of the Willow Garage nor the names of its
*     contributors may be used to endorse or promote products derived
*     from this software without specific prior written permission.
*
*  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
*  "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
*  LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS
*  FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
*  COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
*  INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
*  BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
*  LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
*  CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
*  LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN
*  ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
*  POSSIBILITY OF SUCH DAMAGE.
*
* Author: Eitan Marder-Eppstein
*********************************************************************/
#ifndef MOVE_BASE_H_
#define MOVE_BASE_H_

#include <vector>
#include <string>
#include <memory>
#include <atomic>
#include <thread>
#include <mutex>
#include <condition_variable>

#include "rclcpp/rclcpp.hpp"
#include "rclcpp_action/rclcpp_action.hpp"

#include "tf2_ros/buffer.h"
#include "tf2_ros/transform_listener.h"
#include "tf2_geometry_msgs/tf2_geometry_msgs.hpp"

// LocalPlannerNode 通信接口
#include "ld_decider_msgs/msg/planning_input.hpp"
#include "ld_decider_msgs/msg/planning_result.hpp"
#include "ld_decider_msgs/msg/decider_output.hpp"
// #include "ld_decider_msgs/srv/set_plan.hpp"
// #include "ld_decider_msgs/srv/get_decider_scene_service.hpp"

#include "geometry_msgs/msg/pose_stamped.hpp"
#include "geometry_msgs/msg/twist.hpp"
#include "geometry_msgs/msg/point_stamped.hpp"
#include "nav_msgs/msg/odometry.hpp"
#include "nav_msgs/msg/path.hpp"
#include "nav_msgs/msg/occupancy_grid.hpp"
#include "std_msgs/msg/bool.hpp"
#include "std_msgs/msg/string.hpp"
#include "std_msgs/msg/int16.hpp"
#include "std_msgs/msg/u_int32.hpp"
#include "std_msgs/msg/u_int8_multi_array.hpp"
#include "std_msgs/msg/float64.hpp"
#include "std_msgs/msg/float64_multi_array.hpp"

#include "move_base_msgs/action/move_base.hpp"
#include "sta_control_msgs/msg/vehicle_control.hpp"
#include "sta_nav_msgs/msg/route_path.hpp"
#include "sta_nav_msgs/msg/control_path.hpp"
#include "sta_nav_msgs/msg/geometry_graph.hpp"
#include "sta_common_msgs/msg/nav_limit.hpp"
#include "sta_ui_msgs/msg/vehicle_state.hpp"
#include "ld_decider_msgs/msg/decider_scene.hpp"

#include "sta_nav_srvs/srv/get_route_path.hpp"

#include "geo_lib/geo_ulti.h"
#include "decider.h"
//#include "coordinate_trans/coordinate_trans.h"

#include "heart_beat_publisher.h"
#include <rclcpp/rclcpp.hpp>
#include <carla_sim_msgs/diagnostic_source.hpp>

// local_decision 独立节点通信接口
#include "ld_local_decision_output_msgs/msg/vehicle_state_msg.hpp"
#include "ld_local_decision_output_msgs/msg/global_path_msg.hpp"
#include "ld_local_decision_output_msgs/msg/road_width_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/map_element_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/environment_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/obstacle_map_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/obstacle_info_array_msg.hpp"
#include "ld_local_decision_output_msgs/msg/local_planner_status_msg.hpp"
#include "ld_local_decision_output_msgs/msg/local_decision_frame_msg.hpp"
#include "ld_local_decision_output_msgs/msg/local_scene_status_msg.hpp"
#include "perception_fuse_msgs/msg/detected_object_array.hpp"

namespace move_base_ros2
{

using MoveBaseAction = move_base_msgs::action::MoveBase;
using GoalHandleMoveBase = rclcpp_action::ServerGoalHandle<MoveBaseAction>;

// ---- Action types ----
constexpr int ACTION_TYPE_ROUTE_PLAN     = 10;
constexpr int ACTION_TYPE_ROUTE_REPLAN   = 11;
constexpr int ACTION_TYPE_RESPAWN        = 12;
constexpr int ACTION_TYPE_FREE_PLAN      = 20;
constexpr int ACTION_TYPE_FREE_REPLAN    = 21;
constexpr int ACTION_TYPE_FOLLOW_PATH    = 30;
constexpr int ACTION_TYPE_EXTERNAL_PATH  = 40;

// ---- Error codes for navigation planning and control ----
enum class ErrorCode : int {
  ERROR_ACTION_OVER         = -1,   // 任务已结束（内部流程控制哨兵值）
  ERROR_NONE                = 0,    // 正常规划与控制
  ERROR_PATH_OR_LOCALIZATION = 3,   // 定位异常
  ERROR_OBSTACLE_STOP       = 4,    // 障碍物停车
  ERROR_TOO_FAR_FROM_GOAL   = 5,    // 距离目标太远
  ERROR_DEVIATE_FROM_PATH   = 6,    // 偏离路径过远
  ERROR_INITIAL_YAW_LARGE   = 7,    // 初始航向角偏差过大
  ERROR_EXCEED_TARGET       = 8,    // 超过目标点
  ERROR_PLANNING_TIMEOUT    = 9,    // 规划超时
  ERROR_LOCALIZATION_JUMP   = 12,   // 定位回跳
  ERROR_GRIDMAP_TIMEOUT     = 14,   // 栅格地图超时
  ERROR_EMERGENCY_STOP      = 18,   // 外部紧急停止
  ERROR_INTERNAL_COMPUTE    = 100,  // 内部计算失败
};

// ---- Control types ----
constexpr int CONTROL_TYPE_AUTO_PURSUIT  = 0;
constexpr int CONTROL_TYPE_PURE_PURSUIT  = 1;
constexpr int CONTROL_TYPE_TRAJECTORY    = 3;
constexpr int CONTROL_TYPE_MPC           = 4;

// ---- Plan types ----
constexpr int PLAN_TYPE_ROUTE      = 0;
constexpr int PLAN_TYPE_FREE       = 1;
constexpr int PLAN_TYPE_ROUTE_ALT  = 2;
constexpr int PLAN_TYPE_FILE       = 3;

// ---- Curve types ----
constexpr int CURVE_TYPE_PRESET    = 1;
constexpr int CURVE_TYPE_LINE      = 2;
constexpr int CURVE_TYPE_ARC       = 3;

// ---- Direction types ----
constexpr int DIRECTION_FORWARD    = 1;
constexpr int DIRECTION_REVERSE    = 2;

// ---- Path resolution ----
constexpr double PATH_RESOLUTION   = 0.05;

// ---- Timeout durations ----
constexpr int SERVICE_WAIT_TIMEOUT_S       = 2;
constexpr int PLANNING_RESPONSE_TIMEOUT_S  = 10;
constexpr int SET_PLAN_WAIT_TIMEOUT_S      = 3;
constexpr int SET_PLAN_RESPONSE_TIMEOUT_S  = 5;

// ---- Distance thresholds ----
constexpr double EPSILON                        = 1e-6;
constexpr double WAYPOINT_MATCH_DIST_SQ         = 0.01;
constexpr double GOAL_PROXIMITY_THRESHOLD       = 0.5;
constexpr double YAW_CONTINUITY_TOLERANCE       = 0.3;
constexpr double NEAREST_NODE_THRESHOLD         = 2.5;
constexpr double MANUAL_MODE_GOAL_DISTANCE      = 2.0;

// ---- Frequency / count limits ----
constexpr int DEFAULT_PUBLISH_RATE_HZ           = 10;
constexpr int PATH_DEBUG_PREVIEW_COUNT          = 10;
constexpr int NAV_INFO_PUBLISH_INTERVAL         = 10;
constexpr int GLOBAL_PATH_LOOKAHEAD_POINTS      = 100;
constexpr int MIN_CURVE_POINTS                  = 5;
constexpr int MIN_FILE_PATH_POINTS              = 10;
constexpr int RESPAWN_PATH_POINT_COUNT          = 10;
constexpr int MAX_ERROR3_RETRIES                = 2;

enum MoveBaseState
{
  PLANNING,
  CONTROLLING,
  CLEARING
};

// execute_cb 内部子函数的流程控制返回值
enum class ExecAction {
  PROCEED,     // 正常继续执行后续步骤
  SKIP_CYCLE,  // 跳过本轮循环，等待下一轮重试（对应 continue）
  EXIT_FUNC    // 任务已结束，退出 execute_cb（对应 return）
};

struct InfoT
{
  uint32_t time_total;
  uint32_t time_duration;
  uint32_t time_remain;
  double odom_total;
  double odom_remain;
};

class MoveBase : public rclcpp::Node
{
public:
  explicit MoveBase(const rclcpp::NodeOptions & options = rclcpp::NodeOptions());
  virtual ~MoveBase();
  void start_heartbeat();
  void set_node_status(communication_msgs::NodeStatus status);

private:
  std::shared_ptr<et7_diagnostics::Source> module_diagnostics_;
  // Action 服务器相关
  rclcpp_action::Server<MoveBaseAction>::SharedPtr action_server_;
  rclcpp_action::GoalResponse handle_goal(
    const rclcpp_action::GoalUUID & uuid,
    std::shared_ptr<const MoveBaseAction::Goal> goal);
  rclcpp_action::CancelResponse handle_cancel(
    const std::shared_ptr<GoalHandleMoveBase> goal_handle);
  void handle_accepted(const std::shared_ptr<GoalHandleMoveBase> goal_handle);
  void execute_cb(const std::shared_ptr<GoalHandleMoveBase> goal_handle);

  // execute_cb 循环内共享的上下文
  struct ExecuteContext {
    std::shared_ptr<GoalHandleMoveBase> goal_handle;
    MoveBaseAction::Feedback feedback;
    MoveBaseAction::Goal new_goal;
    geometry_msgs::msg::Pose local_goal;
    geometry_msgs::msg::PoseStamped robot_pose;
    sta_nav_msgs::msg::RoutePath global_path;
    sta_common_msgs::msg::NavLimit c_limit;

    bool updateglobalplan = true;
    bool updatelocalplan = false;
    bool setcontrolplan = true;
    bool need_delay_time = false;
    double delay_time = 0.0;
    rclcpp::Time delay_start_time;

    int curvenum = 0;
    int control_type = -1;
    bool compute_velocity_command = false;
    bool setlimitok = false;
    ErrorCode error_code = ErrorCode::ERROR_NONE;
  };

  // execute_cb 拆分出的子函数
  ExecAction check_interrupts(ExecuteContext & ctx, et7_diagnostics::Work & diagnostic);
  bool plan_global_path(ExecuteContext & ctx, et7_diagnostics::Work & diagnostic);
  bool update_local_plan(ExecuteContext & ctx, et7_diagnostics::Work & diagnostic);
  ExecAction setup_control_plan(ExecuteContext & ctx);
  void run_control_cycle(ExecuteContext & ctx);
  void handle_control_error(ExecuteContext & ctx);
  void finish_canceled_goal(ExecuteContext & ctx, const char * reason, et7_diagnostics::Work * diagnostic = nullptr);

  // 回调函数
  void odom_callback(const nav_msgs::msg::Odometry::SharedPtr msg);
  void controlmode_cb(const std_msgs::msg::UInt8MultiArray::SharedPtr controlmode);
  void navrunstate_cb(const geometry_msgs::msg::PointStamped::SharedPtr navsignal);
  void gps_info_cb(const std_msgs::msg::Float64MultiArray::SharedPtr gps_info);
  void navpause_cb(const geometry_msgs::msg::PointStamped::SharedPtr navsignal);
  void trafficstate_cb(const geometry_msgs::msg::PointStamped::SharedPtr navsignal);
  void replantimeset_cb(const std_msgs::msg::UInt32::SharedPtr time);
  void pause_cb(const geometry_msgs::msg::PointStamped::SharedPtr msg);
  void handle_goal_cb(const geometry_msgs::msg::PointStamped::SharedPtr msg);
  void uipause_cb(const geometry_msgs::msg::PointStamped::SharedPtr msg);
  void uicontinue_cb(const geometry_msgs::msg::PointStamped::SharedPtr msg);
  void reset_cb(const geometry_msgs::msg::PointStamped::SharedPtr msg);
  void upcontrol_cb(const geometry_msgs::msg::PointStamped::SharedPtr signal);
  void locatecontrol_cb(const geometry_msgs::msg::PointStamped::SharedPtr signal);
  void crosscheckcontrol_cb(const geometry_msgs::msg::PointStamped::SharedPtr signal);
  void up_obs_cb(const geometry_msgs::msg::PointStamped::SharedPtr signal);
  void respawn_path_cb(const sta_nav_msgs::msg::RoutePath::SharedPtr path);
  void routemap_cb(const sta_nav_msgs::msg::GeometryGraph::SharedPtr route_map);
  void update_static_obs_distance_cb(const std_msgs::msg::Float64::SharedPtr distance);

  // 工具函数
  bool get_robot_pose(geometry_msgs::msg::PoseStamped & robot_pose, et7_diagnostics::Work * diagnostic = nullptr);
  void publish_zero_velocity(const std::string & msg_name);
  void reset_state();
  bool request_path(
    const geometry_msgs::msg::Pose & start,
    const MoveBaseAction::Goal & move_base_goal,
    sta_nav_msgs::msg::RoutePath & routepath,
    const std::shared_ptr<GoalHandleMoveBase> & goal_handle, et7_diagnostics::Work * diagnostic = nullptr);
  bool request_unstop_path(
    const geometry_msgs::msg::Pose & start,
    const std::vector<geometry_msgs::msg::Pose> & stop_points,
    sta_nav_msgs::msg::RoutePath & routepath, et7_diagnostics::Work * diagnostic = nullptr);
  bool controlpath2routepath(
    const sta_nav_msgs::msg::ControlPath & controlpath,
    sta_nav_msgs::msg::RoutePath & routepath);
  bool reconfigure_path(sta_nav_msgs::msg::RoutePath & plan, et7_diagnostics::Work * diagnostic = nullptr);
  bool create_curve_path(sta_nav_msgs::msg::Curve & curve, et7_diagnostics::Work * diagnostic = nullptr);
  bool reconfigure_traffic(sta_nav_msgs::msg::RoutePath & plan);
  bool reconfigure_wait(sta_nav_msgs::msg::RoutePath & plan);
  bool reconfigure_change_locate(sta_nav_msgs::msg::RoutePath & plan);
  bool reconfigure_cross_check(sta_nav_msgs::msg::RoutePath & plan);
  bool reconfigure_vel(sta_nav_msgs::msg::Curve & curve);
  bool get_default_limit(sta_nav_msgs::msg::Curve & curve);
  bool get_limit(double x, double y, sta_common_msgs::msg::NavLimit & limit);
  bool check_wait(double x, double y);
  bool check_locate_wait(double x, double y);
  bool check_time_wait(double x, double y);
  bool check_cross_wait(double x, double y);
  void publish_control_path(const sta_nav_msgs::msg::Curve & local_curve);
  void publish_global_path(const sta_nav_msgs::msg::RoutePath & global_plan);
  void publish_empty_path();
  void send_action_result(bool result);

  // 决策器相关
  void set_decider_input(const geometry_msgs::msg::Pose & vehicle_pose);
  void decider_scene_pub();

  // local_decision 数据发布（将 move_base 内部数据转换为 local_decision 消息格式）
  void publish_local_decision_input(const ExecuteContext & ctx);

  // local_decision 数据转换函数
  ld_local_decision_output_msgs::msg::VehicleStateMsg convert_to_vehicle_state_msg(
    const geometry_msgs::msg::Pose & vehicle_pose);
  ld_local_decision_output_msgs::msg::GlobalPathMsg convert_to_global_path_msg(
    const sta_nav_msgs::msg::RoutePath & route);
  ld_local_decision_output_msgs::msg::LocalPlannerStatusMsg convert_to_planner_status_msg();
  ld_local_decision_output_msgs::msg::RoadWidthContextMsg convert_to_road_width_msg(
    const sta_nav_msgs::msg::RoutePath & route, int current_curve_idx,
    const geometry_msgs::msg::Pose & vehicle_pose);
  ld_local_decision_output_msgs::msg::MapElementContextMsg convert_to_map_element_msg(
    const sta_nav_msgs::msg::RoutePath & route, int current_curve_idx);

  // local_decision 输出回调
  void ld_decision_frame_cb(
    const ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg::SharedPtr msg);
  void ld_scene_status_cb(
    const ld_local_decision_output_msgs::msg::LocalSceneStatusMsg::SharedPtr msg);

  // local_decision 外部话题转发回调（输入7-8）
  void ld_obstacle_map_cb(
    const nav_msgs::msg::OccupancyGrid::SharedPtr msg);
  void ld_obstacles_cb(
    const perception_fuse_msgs::msg::DetectedObjectArray::SharedPtr msg);

  // void decider_scene_callback(
  //   const std::shared_ptr<ld_decider_msgs::srv::GetDeciderSceneService::Request> req,
  //   std::shared_ptr<ld_decider_msgs::srv::GetDeciderSceneService::Response> res);
  bool update_intersection_scene_status(
    const geometry_msgs::msg::Pose & vehicle_pose,
    const std::vector<std::vector<Geolib::Point>> & junction_check_area);

  // 线程函数
  void pub_state_thread();

  // TF
  std::shared_ptr<tf2_ros::Buffer> tf_buffer_;
  std::shared_ptr<tf2_ros::TransformListener> tf_listener_;

  // LocalPlannerNode 通信接口
  // rclcpp::Client<ld_decider_msgs::srv::SetPlan>::SharedPtr set_plan_client_;
  rclcpp::Publisher<ld_decider_msgs::msg::PlanningInput>::SharedPtr planning_input_pub_;
  rclcpp::Publisher<ld_decider_msgs::msg::DeciderOutput>::SharedPtr decider_output_pub_;
  rclcpp::Subscription<ld_decider_msgs::msg::PlanningResult>::SharedPtr planning_result_sub_;
  void planning_result_callback(const ld_decider_msgs::msg::PlanningResult::SharedPtr msg);

  // 同步等待 PlanningResult
  std::mutex planning_mutex_;
  std::condition_variable planning_cv_;
  bool planning_result_ready_{false};
  ld_decider_msgs::msg::PlanningResult latest_planning_result_;

  // 决策器互斥锁（多线程访问保护）
  std::mutex decider_mutex_;

  // Startup-only gate: disabled deployments create no new decision endpoints.
  bool local_decision_bridge_enabled_{true};

  // local_decision 输入话题发布者（8个）
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::VehicleStateMsg>::SharedPtr ld_vehicle_state_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::GlobalPathMsg>::SharedPtr ld_global_path_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::RoadWidthContextMsg>::SharedPtr ld_road_width_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::MapElementContextMsg>::SharedPtr ld_map_element_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::EnvironmentContextMsg>::SharedPtr ld_environment_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::ObstacleMapContextMsg>::SharedPtr ld_obstacle_map_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::ObstacleInfoArrayMsg>::SharedPtr ld_obstacles_pub_;
  rclcpp::Publisher<ld_local_decision_output_msgs::msg::LocalPlannerStatusMsg>::SharedPtr ld_planner_status_pub_;

  // local_decision 外部话题订阅者（输入7-8，订阅外部模块并转发）
  rclcpp::Subscription<nav_msgs::msg::OccupancyGrid>::SharedPtr ld_obstacle_map_sub_;
  rclcpp::Subscription<perception_fuse_msgs::msg::DetectedObjectArray>::SharedPtr ld_obstacles_sub_;

  // local_decision 输出订阅者
  rclcpp::Subscription<ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>::SharedPtr ld_decision_frame_sub_;
  rclcpp::Subscription<ld_local_decision_output_msgs::msg::LocalSceneStatusMsg>::SharedPtr ld_scene_status_sub_;

  // local_decision 输出缓存
  std::mutex ld_mutex_;
  std::atomic<bool> ld_result_ready_{false};
  ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg latest_ld_frame_;
  ld_local_decision_output_msgs::msg::LocalSceneStatusMsg latest_ld_scene_;

  // local_decision planner_status 递增序号
  std::atomic<uint64_t> ld_decision_sequence_{0};

  // 车辆尺寸参数
  double vehicle_length_{0.0};
  double vehicle_width_{0.0};
  double vehicle_rear_overhang_{0.0};
  double vehicle_front_overhang_{0.0};
  double max_steering_angle_{0.0};  // 最大转向角（弧度），用于 steer 比例值转换

  // 路径互斥锁（保护 global_route_ 和 global_path_ 的多线程访问）
  std::mutex route_mutex_;

  // GPS 数据互斥锁（保护 gps_info_ 的多线程访问）
  std::mutex gps_mutex_;

  // 控制指令互斥锁（保护 publish_control_ 的多线程访问）
  std::mutex control_mutex_;

  // 交通区域互斥锁（保护 traffic_area_ / stop_points_ 等的多线程访问）
  std::mutex traffic_mutex_;

  // 服务客户端
  rclcpp::Client<sta_nav_srvs::srv::GetRoutePath>::SharedPtr route_path_client_;
  rclcpp::Client<sta_nav_srvs::srv::GetRoutePath>::SharedPtr free_path_client_;

  // 服务服务器
  // rclcpp::Service<ld_decider_msgs::srv::GetDeciderSceneService>::SharedPtr decider_scene_service_;

  // 发布者
  // rclcpp::Publisher<geometry_msgs::msg::Twist>::SharedPtr vel_pub_;   ROS2由控制下发
  // rclcpp::Publisher<sta_control_msgs::msg::VehicleControl>::SharedPtr vehicle_control_pub_;
  rclcpp::Publisher<sta_ui_msgs::msg::VehicleState>::SharedPtr robot_state_pub_;
  rclcpp::Publisher<std_msgs::msg::UInt8MultiArray>::SharedPtr nav_info_pub_;
  rclcpp::Publisher<geometry_msgs::msg::PointStamped>::SharedPtr compute_time_pub_;
  rclcpp::Publisher<sta_nav_msgs::msg::RoutePath>::SharedPtr global_route_path_pub_;
  rclcpp::Publisher<geometry_msgs::msg::PointStamped>::SharedPtr action_result_pub_;
  rclcpp::Publisher<geometry_msgs::msg::PointStamped>::SharedPtr amr_traffic_info_pub_;
  rclcpp::Publisher<ld_decider_msgs::msg::DeciderScene>::SharedPtr decider_scene_pub_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr global_path_pub_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr control_path_pub_;
  rclcpp::Publisher<geometry_msgs::msg::PointStamped>::SharedPtr obstime_count_pub_;
  rclcpp::Publisher<sta_common_msgs::msg::NavLimit>::SharedPtr nav_limit_pub_;
  rclcpp::Publisher<std_msgs::msg::String>::SharedPtr locate_change_pub_;
  rclcpp::Publisher<std_msgs::msg::Int16>::SharedPtr error_code_pub_;

  // 订阅者
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr up_control_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr pause_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr ui_pause_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr ui_continue_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr reset_sub_;
  rclcpp::Subscription<std_msgs::msg::UInt32>::SharedPtr set_replan_time_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr handle_goal_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr up_obs_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr locate_change_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr crosscheck_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr nav_pause_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr up_run_state_sub_;
  rclcpp::Subscription<std_msgs::msg::UInt8MultiArray>::SharedPtr control_mode_sub_;
  rclcpp::Subscription<sta_nav_msgs::msg::RoutePath>::SharedPtr respawn_path_sub_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr odom_sub_;
  rclcpp::Subscription<sta_nav_msgs::msg::GeometryGraph>::SharedPtr route_map_sub_;
  rclcpp::Subscription<std_msgs::msg::Float64MultiArray>::SharedPtr gps_info_sub_;
  rclcpp::Subscription<std_msgs::msg::Float64>::SharedPtr static_obs_distance_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr amr_traffic_info_sub_;

  // 状态变量
  std::atomic<bool> ispause_{false};
  std::atomic<bool> isreset_{true};
  std::atomic<bool> isstop_{false};
  std::atomic<bool> isobs_{false};
  std::atomic<bool> bs_pause_{false};
  std::atomic<bool> locate_pause_{false};
  std::atomic<bool> traffic_run_{false};
  std::atomic<bool> traffic_wait_{false};
  std::atomic<bool> locate_run_{false};
  std::atomic<bool> locate_wait_{false};
  std::atomic<bool> locate_reached_{false};
  std::atomic<bool> cross_run_{false};
  std::atomic<bool> cross_wait_{false};
  std::atomic<bool> up_obs_control_{false};
  std::atomic<bool> nav_pause_signal_{false};
  std::atomic<bool> is_nav_{false};
  std::atomic<bool> is_avoid_obs_{false};
  std::atomic<bool> haldle_goal_reached_{false};
  std::atomic<bool> route_map_load_flag_{false};
  std::atomic<bool> just_rotate_{false};
  std::atomic<int> up_run_state_{-1};
  std::atomic<int> control_mode_{1};
  std::atomic<int> current_index_{0};
  std::atomic<int> wait_count_{-1};
  std::atomic<int> error_code_3_count_{0};
  std::atomic<int> currentcurve_{0};
  std::atomic<int> lastcurve_{-1};
  std::atomic<int> action_mode_{0};
  std::atomic<int> ori_curve_index_{0};
  std::atomic<int> ori_route_index_{0};
  std::atomic<int> cross_point_index_{-1};

  // 参数
  double wait_obs_time_{5000.0};
  double static_wait_obs_time_{5000.0};
  double goal_dis_check_{0.1};
  double wait_point_time_{3.0};
  double pause_check_stop_speed_{1.0};
  double point_check_dis_{1.0};
  double path_ignore_dis_{0.04};
  std::atomic<double> robot_raw_speed_{0.0};
  std::atomic<double> global_pose_x_{0.0};
  std::atomic<double> global_pose_y_{0.0};
  std::atomic<double> static_obs_distance_{5.0};
  int plan_retry_time_{0};
  std::string robot_base_frame_{"base_link"};
  std::string global_frame_{"map"};
  bool need_locate_stop_{false};
  bool just_for_plan_{false};

  // 决策器参数
  DeciderParam decider_param_;
  decider::SceneDecider g_scene_decider;

  // 数据容器
  sta_ui_msgs::msg::VehicleState vehicle_state_;
  geometry_msgs::msg::PointStamped compute_time_;
  sta_control_msgs::msg::VehicleControl publish_control_;
  std_msgs::msg::Float64MultiArray gps_info_;
  std::vector<geometry_msgs::msg::Point> global_path_;
  sta_nav_msgs::msg::RoutePath ori_route_;
  sta_nav_msgs::msg::RoutePath global_route_;
  sta_nav_msgs::msg::RoutePath respawn_route_;
  sta_nav_msgs::msg::Curve current_respawn_curve_;
  sta_nav_msgs::msg::GeometryGraph nav_graph_;
  std::vector<geometry_msgs::msg::Point> stop_points_;
  std::vector<std::vector<Geolib::Point>> traffic_area_;
  std::vector<std::string> traffic_area_name_;
  std::vector<geometry_msgs::msg::Point> wait_points_;
  std::vector<std::vector<Geolib::Point>> cross_check_area_;
  std::vector<std::vector<Geolib::Point>> no_cross_check_area_;
  std::vector<std::vector<Geolib::Point>> locate_area_;
  std::vector<geometry_msgs::msg::PointStamped> locate_points_;
  std::vector<geometry_msgs::msg::PointStamped> cross_check_points_;
  std::vector<bool> cross_check_visit_;
  std::vector<std::vector<Geolib::Point>> junction_check_area_;
  std::vector<std::vector<Geolib::Point>> platform_check_area_;

  geometry_msgs::msg::PointStamped action_result_point_;
  geometry_msgs::msg::Quaternion just_rotate_orientation_;

  // 状态
  MoveBaseState state_{PLANNING};

  // 当前心跳状态（timer 回调与 service 回调可能并发读写，用 atomic 保证安全）
  std::atomic<communication_msgs::NodeStatus> node_status_{communication_msgs::NodeStatus::RUNNING};

  // 线程
  std::thread pub_state_thread_;
  std::thread execute_thread_;
  std::thread heartbeat_thread_;
  std::atomic<bool> running_{true};
};

}  // namespace move_base_ros2

#endif  // MOVE_BASE__MOVE_BASE_H_
