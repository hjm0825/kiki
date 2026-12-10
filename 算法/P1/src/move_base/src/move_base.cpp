#include <rcl_interfaces/msg/parameter_descriptor.hpp>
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
*         Mike Phillips (put the planner in its own thread)
*********************************************************************/

#include "move_base/diagnostic_work_budget.hpp"
#include "move_base/diagnostic_decider_input.hpp"
namespace mb_diag = move_base_diagnostics;
#include "move_base/move_base.h"

#include <cmath>
#include <fstream>
#include <limits>
#include <memory>
#include <string>
#include <vector>
#include <chrono>
#include "move_base/diagnostic_cycle_timing.hpp"
#include <thread>

#include "tf2_geometry_msgs/tf2_geometry_msgs.hpp"
#include "geometry_msgs/msg/quaternion.hpp"
#include "builtin_interfaces/msg/time.hpp"

#include <glog/logging.h>
namespace move_base_ros2
{

// 辅助函数：从四元数获取偏航角
double getYawFromQuaternion(const geometry_msgs::msg::Quaternion & q)
{
  tf2::Quaternion tf_q;
  tf2::fromMsg(q, tf_q);
  //return tf2::getYaw(tf_q);
  // 1. 手动计算偏航角（替代 tf2::getYaw，核心修改点）
  tf2::Matrix3x3 rot_matrix(tf_q); // 从四元数构建旋转矩阵
  double roll, pitch, yaw;         // 定义滚转、俯仰、偏航角变量
  rot_matrix.getRPY(roll, pitch, yaw); // 提取欧拉角
  // 2. 返回偏航角（绕Z轴旋转角）
  return yaw;
}

// 辅助函数：从偏航角创建四元数
geometry_msgs::msg::Quaternion createQuaternionFromYaw(double yaw)
{
  tf2::Quaternion q;
  q.setRPY(0, 0, yaw);
  return tf2::toMsg(q);
}

// 辅助函数：角度规范化
double normalizeAngle(double angle)
{
  if (!std::isfinite(angle)) return 0.0;
  angle = std::fmod(angle, 2 * M_PI);
  if (angle < 0) angle += 2 * M_PI;
  return angle;
}

// 辅助函数：检查角度是否在容差内
bool checkYaw(double yaw_robot, double yaw_goal, double theta_tolerance)
{
  yaw_robot = normalizeAngle(yaw_robot);
  yaw_goal = normalizeAngle(yaw_goal);

  double diff_yaw = std::fabs(yaw_robot - yaw_goal);
  if (diff_yaw < theta_tolerance) return true;
  if (std::fabs(diff_yaw - 2 * M_PI) < theta_tolerance) return true;
  return false;
}

// 辅助函数：添加直线路径点
void addLine(
  const geometry_msgs::msg::Point & start,
  const geometry_msgs::msg::Point & end,
  std::vector<geometry_msgs::msg::PoseStamped> & path)
{
  path.clear();
  double start_yaw = std::atan2(end.y - start.y, end.x - start.x);
  double res = PATH_RESOLUTION;
  double line_length = std::hypot(end.x - start.x, end.y - start.y);
  if (line_length < EPSILON) return;

  geometry_msgs::msg::PoseStamped rpt;
  rpt.pose.orientation = createQuaternionFromYaw(start_yaw);

  for (double t = 0.0; t < line_length; t += res) {
    rpt.pose.position.x = start.x + t * std::cos(start_yaw);
    rpt.pose.position.y = start.y + t * std::sin(start_yaw);
    path.push_back(rpt);
  }
  rpt.pose.position.x = start.x + line_length * std::cos(start_yaw);
  rpt.pose.position.y = start.y + line_length * std::sin(start_yaw);
  path.push_back(rpt);
}

// 辅助函数：添加圆弧路径点
void addArc(
  const geometry_msgs::msg::Point & start,
  const geometry_msgs::msg::Point & end,
  const geometry_msgs::msg::Point & center,
  double radius,
  std::vector<geometry_msgs::msg::PoseStamped> & path)
{
  path.clear();
  Geolib::Arc arc(
    Geolib::Point(center.x, center.y),
    radius,
    Geolib::Point(start.x, start.y),
    Geolib::Point(end.x, end.y));
  
  double dt = arc.getdtfromdis(PATH_RESOLUTION);
  for (double t = 0; t < 1; t += dt) {
    Geolib::Point pt = arc.getPointAt(t);
    double yaw = arc.getYawAt(t);
    geometry_msgs::msg::PoseStamped rpt;
    rpt.pose.position.x = pt.x;
    rpt.pose.position.y = pt.y;
    rpt.pose.orientation = createQuaternionFromYaw(yaw);
    path.push_back(rpt);
  }
  Geolib::Point pt = arc.getPointAt(1.0);
  double yaw = arc.getYawAt(1.0);
  geometry_msgs::msg::PoseStamped rpt;
  rpt.pose.position.x = pt.x;
  rpt.pose.position.y = pt.y;
  rpt.pose.orientation = createQuaternionFromYaw(yaw);
  path.push_back(rpt);
}

// 辅助函数：添加曲线点（用于createCurvePath）
bool addPoints(sta_nav_msgs::msg::Curve & curve)
{
  curve.points.clear();
  curve.orientations.clear();
  curve.curs.clear();

  geometry_msgs::msg::Point start = curve.startnode.point;
  geometry_msgs::msg::Point end = curve.endnode.point;
  double res = PATH_RESOLUTION;

  if (curve.type == CURVE_TYPE_LINE) {  // line
    double start_yaw = std::atan2(end.y - start.y, end.x - start.x);
    double line_length = std::hypot(end.x - start.x, end.y - start.y);
    double d_z = end.z - start.z;
    if (line_length < EPSILON) return false;

    geometry_msgs::msg::Quaternion qua = createQuaternionFromYaw(start_yaw);
    if (curve.limit.direct == DIRECTION_REVERSE) {
      double end_yaw = std::atan2(start.y - end.y, start.x - end.x);
      qua = createQuaternionFromYaw(end_yaw);
    }

    for (double t = 0.0; t < line_length; t += res) {
      geometry_msgs::msg::Point rpt;
      rpt.x = start.x + t * std::cos(start_yaw);
      rpt.y = start.y + t * std::sin(start_yaw);
      rpt.z = start.z + t / line_length * d_z;
      curve.points.push_back(rpt);
      curve.orientations.push_back(qua);
      curve.curs.push_back(0.0);
    }
    geometry_msgs::msg::Point rpt;
    rpt.x = start.x + line_length * std::cos(start_yaw);
    rpt.y = start.y + line_length * std::sin(start_yaw);
    rpt.z = end.z;
    curve.points.push_back(rpt);
    curve.orientations.push_back(qua);
    curve.curs.push_back(0.0);
  } else if (curve.type == CURVE_TYPE_ARC) {  // arc
    Geolib::Arc arc(
      Geolib::Point(curve.params[0], curve.params[1]),
      curve.params[2],
      Geolib::Point(start.x, start.y),
      Geolib::Point(end.x, end.y));
    
    double dt = arc.getdtfromdis(res);
    for (double t = 0; t < 1 + dt; t += dt) {
      Geolib::Point pt = arc.getPointAt(t);
      double yaw = arc.getYawAt(t);
      if (curve.limit.direct == DIRECTION_REVERSE) yaw += M_PI;
      geometry_msgs::msg::Point rpt;
      rpt.x = pt.x;
      rpt.y = pt.y;
      curve.points.push_back(rpt);
      curve.orientations.push_back(createQuaternionFromYaw(yaw));
      curve.curs.push_back(1.0 / curve.params[2]);
    }
  }
  return true;
}

MoveBase::MoveBase(const rclcpp::NodeOptions & options)
: Node("move_base", options)
{
  try {module_diagnostics_ = et7_diagnostics::Source::create(*this, "move_base", {{"move_base", 0.0}, {"decider", 0.0}});} catch (...) {}
  ispause_ = false;
  isreset_ = true;
  isstop_ = false;
  isobs_ = false;

  RCLCPP_INFO(this->get_logger(), "start init");
  LOG(INFO) << "start init";

  // 创建 Action 服务器
  using namespace std::placeholders;
  action_server_ = rclcpp_action::create_server<MoveBaseAction>(
    this,
    "move_base_action",
    std::bind(&MoveBase::handle_goal, this, _1, _2),
    std::bind(&MoveBase::handle_cancel, this, _1),
    std::bind(&MoveBase::handle_accepted, this, _1));

  // 初始化 TF
  tf_buffer_ = std::make_shared<tf2_ros::Buffer>(this->get_clock());
  tf_listener_ = std::make_shared<tf2_ros::TransformListener>(*tf_buffer_);

  auto qos = rclcpp::QoS(rclcpp::KeepLast(1));

  // 订阅话题
  up_control_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/up_control", qos, std::bind(&MoveBase::upcontrol_cb, this, _1));
  
  pause_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/pause_point", qos, std::bind(&MoveBase::pause_cb, this, _1));
  
  ui_pause_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/ui/pause", qos, std::bind(&MoveBase::uipause_cb, this, _1));
  
  ui_continue_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/ui/continue", qos, std::bind(&MoveBase::uicontinue_cb, this, _1));
  
  reset_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/reset_local_point", qos, std::bind(&MoveBase::reset_cb, this, _1));
  
  set_replan_time_sub_ = this->create_subscription<std_msgs::msg::UInt32>(
    "/set_replan_time", qos, std::bind(&MoveBase::replantimeset_cb, this, _1));
  
  handle_goal_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/ui/goal_reached", qos, std::bind(&MoveBase::handle_goal_cb, this, _1));
  
  up_obs_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/up_obs", qos, std::bind(&MoveBase::up_obs_cb, this, _1));
  
  locate_change_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/locate_control", qos, std::bind(&MoveBase::locatecontrol_cb, this, _1));
  
  crosscheck_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/crosscheck_control", qos, std::bind(&MoveBase::crosscheckcontrol_cb, this, _1));
  
  nav_pause_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/nav/nav_pause", qos, std::bind(&MoveBase::navpause_cb, this, _1));
  
  up_run_state_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/nav/up_run_stste", qos, std::bind(&MoveBase::navrunstate_cb, this, _1));
  
  control_mode_sub_ = this->create_subscription<std_msgs::msg::UInt8MultiArray>(
    "/chassis/state", qos, std::bind(&MoveBase::controlmode_cb, this, _1));
  
  respawn_path_sub_ = this->create_subscription<sta_nav_msgs::msg::RoutePath>(
    "/respawn_path", qos, std::bind(&MoveBase::respawn_path_cb, this, _1));
  
  odom_sub_ = this->create_subscription<nav_msgs::msg::Odometry>(
    "/chassis/odom", qos, std::bind(&MoveBase::odom_callback, this, _1));
  
  amr_traffic_info_sub_ = this->create_subscription<geometry_msgs::msg::PointStamped>(
    "/ui/traffic_state", qos, std::bind(&MoveBase::trafficstate_cb, this, _1));
  
  route_map_sub_ = this->create_subscription<sta_nav_msgs::msg::GeometryGraph>(
    "/json_route_map", qos, std::bind(&MoveBase::routemap_cb, this, _1));
  
  gps_info_sub_ = this->create_subscription<std_msgs::msg::Float64MultiArray>(
    "/nav/gps_info", qos, std::bind(&MoveBase::gps_info_cb, this, _1));
  
  static_obs_distance_sub_ = this->create_subscription<std_msgs::msg::Float64>(
    "/environment/static_obs/distance", qos, std::bind(&MoveBase::update_static_obs_distance_cb, this, _1));

  // 发布话题
  robot_state_pub_ = this->create_publisher<sta_ui_msgs::msg::VehicleState>("/vehicle_state", 1);
  nav_info_pub_ = this->create_publisher<std_msgs::msg::UInt8MultiArray>("/task/realtime/info", 1);
  compute_time_pub_ = this->create_publisher<geometry_msgs::msg::PointStamped>("/compute_time", 1);
  global_route_path_pub_ = this->create_publisher<sta_nav_msgs::msg::RoutePath>("/global_route_path", 1);
  action_result_pub_ = this->create_publisher<geometry_msgs::msg::PointStamped>("/action_result", 1);
  amr_traffic_info_pub_ = this->create_publisher<geometry_msgs::msg::PointStamped>("/ui/traffic_state/reply", 1);
  decider_scene_pub_ = this->create_publisher<ld_decider_msgs::msg::DeciderScene>("/decider_scene", 1);
  // vel_pub_ = this->create_publisher<geometry_msgs::msg::Twist>("cmd_vel", 1);
  // vehicle_control_pub_ = this->create_publisher<sta_control_msgs::msg::VehicleControl>("/move_base/vehiclecontrol", 1);
  global_path_pub_ = this->create_publisher<nav_msgs::msg::Path>("/move_base/GlobalPlanner/plan", 1);
  control_path_pub_ = this->create_publisher<nav_msgs::msg::Path>("/control_path", 1);
  obstime_count_pub_ = this->create_publisher<geometry_msgs::msg::PointStamped>("/obstime_count", 1);
  nav_limit_pub_ = this->create_publisher<sta_common_msgs::msg::NavLimit>("/nav/current_limit", 1);
  locate_change_pub_ = this->create_publisher<std_msgs::msg::String>("/change_locate", 1);
  error_code_pub_ = this->create_publisher<std_msgs::msg::Int16>("/nav_error_code", 1);

  // 创建服务客户端
  free_path_client_ = this->create_client<sta_nav_srvs::srv::GetRoutePath>("/callfreepath");
  route_path_client_ = this->create_client<sta_nav_srvs::srv::GetRoutePath>("/callroutepath");

  // 创建服务服务器
  // decider_scene_service_ = this->create_service<ld_decider_msgs::srv::GetDeciderSceneService>(
  //   "/decider_scene_service",
  //   std::bind(&MoveBase::decider_scene_callback, this, std::placeholders::_1, std::placeholders::_2));

  // pub_state_thread 使用的参数（从线程中移到构造函数统一声明）
  this->declare_parameter<double>("local_lat", 30.440149999);
  this->declare_parameter<double>("local_lon", 114.39096000);
  this->declare_parameter<double>("local_yaw", 0.0);
  this->declare_parameter<double>("control.max_linear_drive", 1.0);

  // get_default_limit 使用的参数（从函数中移到构造函数统一声明，避免重复声明异常）
  this->declare_parameter<int>("route_map_server.edge.plan_type", 0);
  this->declare_parameter<int>("route_map_server.edge.control_type", 3);
  this->declare_parameter<int>("route_map_server.edge.direct", 1);
  this->declare_parameter<int>("route_map_server.edge.chassistype", 10);
  this->declare_parameter<int>("route_map_server.edge.obstype", 0);
  this->declare_parameter<double>("route_map_server.edge.maxspeed", 0.2);
  this->declare_parameter<double>("route_map_server.edge.minspeed", -0.2);
  this->declare_parameter<double>("route_map_server.edge.maxtheta", 0.2);
  this->declare_parameter<double>("route_map_server.edge.mintheta", -0.2);
  this->declare_parameter<double>("route_map_server.edge.rotatevel", 0.2);
  this->declare_parameter<double>("route_map_server.edge.xy_tolerance", 0.2);
  this->declare_parameter<double>("route_map_server.edge.theta_tolerance", 0.1);
  this->declare_parameter<double>("route_map_server.edge.slowdis", 1.0);
  this->declare_parameter<double>("route_map_server.edge.followdis", 1.0);
  this->declare_parameter<double>("route_map_server.edge.obstime", 2.0);
  this->declare_parameter<double>("route_map_server.edge.replantime", 3.0);
  this->declare_parameter<double>("route_map_server.edge.obscost", 200.0);
  this->declare_parameter<std::string>("route_map_server.edge.pathfile", "");
  this->declare_parameter<bool>("route_map_server.point.direct_fix", false);
  this->declare_parameter<double>("route_map_server.point.startdelay", 0.0);
  this->declare_parameter<double>("route_map_server.point.enddelay", 0.0);
  this->declare_parameter<int>("route_map_server.point.task_id", 0);

  // 读取参数
  this->declare_parameter<bool>("just_for_plan", false);
  this->declare_parameter<double>("obs_time", 5000.0);
  this->declare_parameter<int>("plan_retry_time", 0);
  this->declare_parameter<std::string>("robot_base_frame", "base_link");
  this->declare_parameter<std::string>("global_frame", "map");
  this->declare_parameter<double>("wait_point_time", 3.0);
  this->declare_parameter<double>("goal_dis_check", 0.1);
  this->declare_parameter<bool>("need_locate_stop", false);
  this->declare_parameter<double>("pause_check_stop_speed", 1.0);
  this->declare_parameter<double>("point_check_dis", 1.0);
  this->declare_parameter<double>("path_ignore_dis", 0.04);

  this->declare_parameter<double>("decider_param.pre_distance", 10.0);
  this->declare_parameter<double>("decider_param.intersection_speed", 0.5);
  this->declare_parameter<double>("decider_param.narrow_channel_speed", 0.2);
  this->declare_parameter<double>("decider_param.platform_speed", 0.2);
  this->declare_parameter<double>("decider_param.bypass_speed", 0.5);
  this->declare_parameter<double>("decider_param.min_safe_dis", 1.0);
  this->declare_parameter<double>("decider_param.dis_100_speed", 0.5);
  this->declare_parameter<double>("decider_param.dis_50_speed", 0.3);
  this->declare_parameter<double>("decider_param.dis_35_speed", 0.1);
  this->declare_parameter<double>("decider_param.dis_5_speed", 0.0);

  just_for_plan_ = this->get_parameter("just_for_plan").as_bool();
  wait_obs_time_ = this->get_parameter("obs_time").as_double();
  plan_retry_time_ = this->get_parameter("plan_retry_time").as_int();
  robot_base_frame_ = this->get_parameter("robot_base_frame").as_string();
  global_frame_ = this->get_parameter("global_frame").as_string();
  wait_point_time_ = this->get_parameter("wait_point_time").as_double();
  goal_dis_check_ = this->get_parameter("goal_dis_check").as_double();
  need_locate_stop_ = this->get_parameter("need_locate_stop").as_bool();
  pause_check_stop_speed_ = this->get_parameter("pause_check_stop_speed").as_double();
  point_check_dis_ = this->get_parameter("point_check_dis").as_double();
  path_ignore_dis_ = this->get_parameter("path_ignore_dis").as_double();

  decider_param_.pre_distacne = this->get_parameter("decider_param.pre_distance").as_double();
  decider_param_.intersection_speed = this->get_parameter("decider_param.intersection_speed").as_double();
  decider_param_.narrow_channel_speed = this->get_parameter("decider_param.narrow_channel_speed").as_double();
  decider_param_.platform_speed = this->get_parameter("decider_param.platform_speed").as_double();
  decider_param_.bypass_speed = this->get_parameter("decider_param.bypass_speed").as_double();
  decider_param_.min_safe_dis = this->get_parameter("decider_param.min_safe_dis").as_double();
  decider_param_.dis_100_speed = this->get_parameter("decider_param.dis_100_speed").as_double();
  decider_param_.dis_50_speed = this->get_parameter("decider_param.dis_50_speed").as_double();
  decider_param_.dis_35_speed = this->get_parameter("decider_param.dis_35_speed").as_double();
  decider_param_.dis_5_speed = this->get_parameter("decider_param.dis_5_speed").as_double();

  RCLCPP_INFO(this->get_logger(), "pre_distance: %f", decider_param_.pre_distacne);
  LOG(INFO) << "pre_distance: " << (decider_param_.pre_distacne);
  RCLCPP_INFO(this->get_logger(), "intersection_speed: %f", decider_param_.intersection_speed);
  LOG(INFO) << "intersection_speed: " << (decider_param_.intersection_speed);
  RCLCPP_INFO(this->get_logger(), "narrow_channel_speed: %f", decider_param_.narrow_channel_speed);
  LOG(INFO) << "narrow_channel_speed: " << (decider_param_.narrow_channel_speed);
  RCLCPP_INFO(this->get_logger(), "platform_speed: %f", decider_param_.platform_speed);
  LOG(INFO) << "platform_speed: " << (decider_param_.platform_speed);
  RCLCPP_INFO(this->get_logger(), "bypass_speed: %f", decider_param_.bypass_speed);
  LOG(INFO) << "bypass_speed: " << (decider_param_.bypass_speed);
  RCLCPP_INFO(this->get_logger(), "min_safe_dis: %f", decider_param_.min_safe_dis);
  LOG(INFO) << "min_safe_dis: " << (decider_param_.min_safe_dis);
  RCLCPP_INFO(this->get_logger(), "dis_100_speed: %f", decider_param_.dis_100_speed);
  LOG(INFO) << "dis_100_speed: " << (decider_param_.dis_100_speed);
  RCLCPP_INFO(this->get_logger(), "dis_50_speed: %f", decider_param_.dis_50_speed);
  LOG(INFO) << "dis_50_speed: " << (decider_param_.dis_50_speed);
  RCLCPP_INFO(this->get_logger(), "dis_35_speed: %f", decider_param_.dis_35_speed);
  LOG(INFO) << "dis_35_speed: " << (decider_param_.dis_35_speed);
  RCLCPP_INFO(this->get_logger(), "dis_5_speed: %f", decider_param_.dis_5_speed);
  LOG(INFO) << "dis_5_speed: " << (decider_param_.dis_5_speed);

  // 使用 mutex 保护 g_scene_decider 的访问
  {
    std::lock_guard<std::mutex> lock(decider_mutex_);
    g_scene_decider.SetDeciderParam(decider_param_);
  }

  RCLCPP_INFO(this->get_logger(), "wait_point_time: %.2f", wait_point_time_);
  LOG(INFO) << "wait_point_time: " << std::fixed << std::setprecision(2) << (wait_point_time_);
  RCLCPP_INFO(this->get_logger(), "goal_dis_check: %.2f", goal_dis_check_);
  LOG(INFO) << "goal_dis_check: " << std::fixed << std::setprecision(2) << (goal_dis_check_);
  RCLCPP_INFO(this->get_logger(), "point_check_dis: %.2f", point_check_dis_);
  LOG(INFO) << "wait_point_time: " << std::fixed << std::setprecision(2) << wait_point_time_;
  LOG(INFO) << "goal_dis_check: " << std::fixed << std::setprecision(2) << goal_dis_check_;
  LOG(INFO) << "point_check_dis: " << std::fixed << std::setprecision(2) << point_check_dis_;

  robot_raw_speed_ = 0;
  static_wait_obs_time_ = wait_obs_time_;
  wait_count_ = -1;
  control_mode_ = 1;

  route_map_load_flag_ = false;
  traffic_run_ = false;
  traffic_wait_ = false;
  locate_run_ = false;
  locate_wait_ = false;
  locate_reached_ = false;
  cross_run_ = false;
  cross_wait_ = false;
  up_obs_control_ = false;
  haldle_goal_reached_ = false;
  nav_pause_signal_ = false;
  is_avoid_obs_ = false;
  up_run_state_ = -1;
  is_nav_ = false;
  gps_info_.data.clear();
  bs_pause_ = false;
  locate_pause_ = false;
  error_code_3_count_ = 0;
  respawn_route_.curves.clear();
  global_route_.curves.clear();
  currentcurve_ = 0;
  lastcurve_ = -1;
  action_mode_ = 0;
  just_rotate_ = false;

  // 初始化 LocalPlannerNode 通信接口
  // set_plan_client_ = this->create_client<ld_decider_msgs::srv::SetPlan>(
  //   "/local_planner/set_plan");  // 已通过 PlanningInput.curve 传递，不再使用服务调用
  planning_input_pub_ = this->create_publisher<ld_decider_msgs::msg::PlanningInput>(
    "/local_planner/planning_input", 1);
  decider_output_pub_ = this->create_publisher<ld_decider_msgs::msg::DeciderOutput>(
    "/local_planner/decider_output", 1);
  planning_result_sub_ = this->create_subscription<ld_decider_msgs::msg::PlanningResult>(
    "/local_planner/planning_result", 1,
    std::bind(&MoveBase::planning_result_callback, this, std::placeholders::_1));
  RCLCPP_INFO(this->get_logger(), "LocalPlannerNode communication initialized");
  LOG(INFO) << "LocalPlannerNode communication initialized";

  // ---- local_decision 独立节点通信初始化 ----
  // 声明车辆尺寸参数（参数名与 vehicle.yaml 保持一致，默认值取自 vehicle.yaml）
  this->declare_parameter<double>("vehicle.chassis_length", 2.4);
  this->declare_parameter<double>("vehicle.chassis_width", 1.5);
  this->declare_parameter<double>("vehicle.rear_overhang", 0.3);
  this->declare_parameter<double>("vehicle.front_overhang", 0.3);
  this->declare_parameter<double>("vehicle.max_steer", 0.528);
  this->declare_parameter<double>("vehicle.wheel_base", 1.2);
  vehicle_length_ = this->get_parameter("vehicle.chassis_length").as_double();
  vehicle_width_ = this->get_parameter("vehicle.chassis_width").as_double();
  vehicle_rear_overhang_ = this->get_parameter("vehicle.rear_overhang").as_double();
  vehicle_front_overhang_ = this->get_parameter("vehicle.front_overhang").as_double();
  max_steering_angle_ = this->get_parameter("vehicle.max_steer").as_double();
  LOG(INFO) << "vehicle params: chassis_length=" << vehicle_length_
            << ", chassis_width=" << vehicle_width_
            << ", rear_overhang=" << vehicle_rear_overhang_
            << ", front_overhang=" << vehicle_front_overhang_
            << ", max_steer=" << max_steering_angle_;
 
  rcl_interfaces::msg::ParameterDescriptor bridge_descriptor;
  bridge_descriptor.description = "Enable local_decision communication and result consumption at startup";
  bridge_descriptor.read_only = true;
  local_decision_bridge_enabled_ = this->declare_parameter<bool>(
    "local_decision_bridge.enabled", true, bridge_descriptor);
  if (local_decision_bridge_enabled_) {
    // 创建 local_decision 输入话题发布者（8个，话题名与 local_decision_node 订阅一致）
    ld_vehicle_state_pub_ = this->create_publisher<ld_local_decision_output_msgs::msg::VehicleStateMsg>(
      "/vehicle/state", 10);
    ld_global_path_pub_ = this->create_publisher<ld_local_decision_output_msgs::msg::GlobalPathMsg>(
      "/planning/global_path", 1);
    ld_road_width_pub_ = this->create_publisher<ld_local_decision_output_msgs::msg::RoadWidthContextMsg>(
      "/map/road_width_context", 5);
    ld_map_element_pub_ = this->create_publisher<ld_local_decision_output_msgs::msg::MapElementContextMsg>(
      "/map/map_element_context", 2);
    ld_environment_pub_ = this->create_publisher<ld_local_decision_output_msgs::msg::EnvironmentContextMsg>(
      "/environment/context", 5);
    ld_obstacle_map_pub_ = this->create_publisher<ld_local_decision_output_msgs::msg::ObstacleMapContextMsg>(
      "/perception/obstacle_map", 2);
    ld_obstacles_pub_ = this->create_publisher<ld_local_decision_output_msgs::msg::ObstacleInfoArrayMsg>(
      "/perception/obstacles", 5);
    ld_planner_status_pub_ = this->create_publisher<ld_local_decision_output_msgs::msg::LocalPlannerStatusMsg>(
      "/planning/local_planner_status", 10);

    // 创建外部话题订阅者（输入7-8，订阅外部模块数据并转发给local_decision）
    ld_obstacle_map_sub_ = this->create_subscription<nav_msgs::msg::OccupancyGrid>(
      "/occupancy_grid", 2,
      std::bind(&MoveBase::ld_obstacle_map_cb, this, std::placeholders::_1));
    ld_obstacles_sub_ = this->create_subscription<perception_fuse_msgs::msg::DetectedObjectArray>(
      "/perception/prediction/objects", 5,
      std::bind(&MoveBase::ld_obstacles_cb, this, std::placeholders::_1));

    // 创建 local_decision 输出订阅者
    ld_decision_frame_sub_ = this->create_subscription<ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>(
      "/local_decision/local_decision_frame", 10,
      std::bind(&MoveBase::ld_decision_frame_cb, this, std::placeholders::_1));
    ld_scene_status_sub_ = this->create_subscription<ld_local_decision_output_msgs::msg::LocalSceneStatusMsg>(
      "/local_decision/local_scene_status", 10,
      std::bind(&MoveBase::ld_scene_status_cb, this, std::placeholders::_1));

    RCLCPP_INFO(this->get_logger(), "local_decision communication initialized (8 pub + 2 fwd + 2 sub)");
    LOG(INFO) << "local_decision communication initialized (8 pub + 2 fwd + 2 sub)";
  } else {
    RCLCPP_INFO(this->get_logger(), "local_decision bridge disabled at startup");
  }

  state_ = PLANNING;

  // 启动线程
  pub_state_thread_ = std::thread(&MoveBase::pub_state_thread, this);
  // 心跳发布使用独立线程，避免单线程 executor 阻塞导致心跳中断
  heartbeat_thread_ = std::thread([this]() {
    RCLCPP_INFO(this->get_logger(), "Heartbeat thread started");
    LOG(INFO) << "Heartbeat thread started";
    rclcpp::Rate rate(1);  // 1Hz
    while (running_ && rclcpp::ok()) {
      auto hb = communication_msgs::HeartBeatPublisher::getInstance();
      if (!hb) {
        RCLCPP_WARN(this->get_logger(), "HeartBeatPublisher getInstance() returned null");
        LOG(WARNING) << "HeartBeatPublisher getInstance() returned null";
        rate.sleep();
        continue;
      }
      if (!hb->isInitialized()) {
        RCLCPP_WARN(this->get_logger(), "HeartBeatPublisher not initialized");
        LOG(WARNING) << "HeartBeatPublisher not initialized";
        rate.sleep();
        continue;
      }
      auto t_send_start = std::chrono::steady_clock::now();
      bool ok = hb->sendHeartBeat(node_status_.load());
      auto t_send_end = std::chrono::steady_clock::now();
      double send_ms = std::chrono::duration<double, std::milli>(t_send_end - t_send_start).count();
      if (send_ms > 200.0) {
        LOG(WARNING) << "sendHeartBeat took " << send_ms << " ms (>200ms!)";
      }
      if (!ok) {
        RCLCPP_WARN(this->get_logger(), "sendHeartBeat returned false");
        LOG(WARNING) << "sendHeartBeat returned false";
      }
      LOG(INFO) << "Heartbeat published with status: " << static_cast<int>(node_status_.load())
                << ", sendHeartBeat cost: " << send_ms << " ms";
      rate.sleep();
    }
    RCLCPP_INFO(this->get_logger(), "Heartbeat thread exiting");
    LOG(INFO) << "Heartbeat thread exiting";
  });
  
  /* auto request = std::make_shared<sta_nav_srvs::srv::GetRoutePath::Request>();
  geometry_msgs::msg::Point start_point;
  geometry_msgs::msg::Point end_point;
  geometry_msgs::msg::Quaternion start_qua;
  geometry_msgs::msg::Quaternion end_qua;
  // ===================== 工况一 =====================
  // 起点 (49.44, 46.415)，角度 0 rad
  start_point.x = 49.44;
  start_point.y = 46.415;
  start_point.z = 0.0;
  start_qua = createQuaternionFromYaw(0.0);  // 0 弧度

  // 终点 (23.461, 20.484)，角度 -2.343 rad
  end_point.x = 23.461;
  end_point.y = 20.484;
  end_point.z = 0.0;
  end_qua = createQuaternionFromYaw(-2.343);

  // // ===================== 工况二 =====================
  // // 起点 (49.44, 46.415)，角度 0 rad
  // start_point.x = 49.44;
  // start_point.y = 46.415;
  // start_point.z = 0.0;
  // start_qua = createQuaternionFromYaw(0.0);  // 0 弧度

  // // 终点 (54.269, 34.78)，角度 0.808 rad
  // end_point.x = 54.269;
  // end_point.y = 34.78;
  // end_point.z = 0.0;
  // end_qua = createQuaternionFromYaw(0.808);

  // // ===================== 工况三（你写的第二个工况二） =====================
  // // 起点 (49.44, 46.415)，角度 0 rad
  // start_point.x = 49.44;
  // start_point.y = 46.415;
  // start_point.z = 0.0;
  // start_qua = createQuaternionFromYaw(0.0);  // 0 弧度

  // // 终点 (41.398, -8.603)，角度 0 rad
  // end_point.x = 41.398;
  // end_point.y = -8.603;
  // end_point.z = 0.0;
  // end_qua = createQuaternionFromYaw(0.0);

  request->start.position = start_point;
  request->start.orientation = start_qua;
  request->goal.position = end_point;
  request->goal.orientation = end_qua;
  request->plantype = 10;

  if (!route_path_client_->wait_for_service(std::chrono::seconds(SERVICE_WAIT_TIMEOUT_S))) {
    RCLCPP_INFO(this->get_logger(), "route path server is down");
  } else {
    RCLCPP_INFO(this->get_logger(), "route path server send requst");
    auto result_future = route_path_client_->async_send_request(request);
  } */

  RCLCPP_INFO(this->get_logger(), "init over");
  LOG(INFO) << "init over";
  et7_diagnostics::Work initialized(module_diagnostics_, "move_base", "INITIALIZATION", 0.0, false);
  initialized.complete("OK", "INITIALIZED_IDLE");
  et7_diagnostics::Work decider_idle(module_diagnostics_, "decider", "INITIALIZATION", 0.0, false);
  decider_idle.complete("OK", "NOT_CALLED_IDLE");
}

MoveBase::~MoveBase()
{
  running_ = false;
  if (execute_thread_.joinable()) {
    execute_thread_.join();
  }
  if (pub_state_thread_.joinable()) {
    pub_state_thread_.join();
  }
  if (heartbeat_thread_.joinable()) {
    heartbeat_thread_.join();
  }
  publish_zero_velocity("stop");
}

void MoveBase::planning_result_callback(const ld_decider_msgs::msg::PlanningResult::SharedPtr msg)
{
  std::lock_guard<std::mutex> lock(planning_mutex_);
  latest_planning_result_ = *msg;
  planning_result_ready_ = true;
  planning_cv_.notify_one();
}

void MoveBase::odom_callback(const nav_msgs::msg::Odometry::SharedPtr msg)
{
  robot_raw_speed_ = msg->twist.twist.linear.x;
}

void MoveBase::send_action_result(bool result)
{
  action_result_point_.header.stamp = this->now();
  if (result) {
    action_result_point_.header.frame_id = "true";
    action_result_pub_->publish(action_result_point_);
    RCLCPP_INFO(this->get_logger(), "send action succeed");
    LOG(INFO) << "send action succeed";
  } else {
    action_result_point_.header.frame_id = "false";
    action_result_pub_->publish(action_result_point_);
    RCLCPP_INFO(this->get_logger(), "send action failed");
    LOG(INFO) << "send action failed";
  }
}

void MoveBase::controlmode_cb(const std_msgs::msg::UInt8MultiArray::SharedPtr controlmode)
{
  if (controlmode->data.size() < 1) {
    RCLCPP_INFO(this->get_logger(), "wrong size %zu", controlmode->data.size());
    LOG(WARNING) << "wrong size " << (controlmode->data.size());
    return;
  }
  if (control_mode_ == 0 && controlmode->data[0] == 1) {
    RCLCPP_INFO(this->get_logger(), "from handle to auto");
    LOG(INFO) << "from handle to auto";
  }
  if (control_mode_ == 1 && controlmode->data[0] == 0) {
    RCLCPP_INFO(this->get_logger(), "from auto to handle");
    LOG(INFO) << "from auto to handle";
  }
  control_mode_ = controlmode->data[0];
}

void MoveBase::navrunstate_cb(const geometry_msgs::msg::PointStamped::SharedPtr navsignal)
{
  up_run_state_ = static_cast<int>(navsignal->point.x);
  RCLCPP_INFO(this->get_logger(), "up_run_state_ %d", up_run_state_.load());
  LOG(INFO) << "up_run_state_ " << up_run_state_.load();
}

void MoveBase::gps_info_cb(const std_msgs::msg::Float64MultiArray::SharedPtr gps_info)
{
  std::lock_guard<std::mutex> lock(gps_mutex_);
  gps_info_ = *gps_info;
}

void MoveBase::navpause_cb(const geometry_msgs::msg::PointStamped::SharedPtr navsignal)
{
  if (navsignal->point.x > 0) {
    RCLCPP_INFO(this->get_logger(), "navigation set to pause");
    LOG(INFO) << "navigation set to pause";
    nav_pause_signal_ = true;
  } else {
    RCLCPP_INFO(this->get_logger(), "navigation set to continue");
    LOG(INFO) << "navigation set to continue";
    nav_pause_signal_ = false;
  }
}

void MoveBase::trafficstate_cb(const geometry_msgs::msg::PointStamped::SharedPtr navsignal)
{
  Geolib::Point pt(global_pose_x_, global_pose_y_);
  std::string robot_area_id = "XXXX";

  std::lock_guard<std::mutex> lock(traffic_mutex_);

  for (size_t i = 0; i < traffic_area_.size(); ++i) {
    if (Geolib::isInPolygonClose(pt, traffic_area_[i])) {
      robot_area_id = traffic_area_name_[i];
      break;
    }
  }

  if (robot_area_id == "XXXX") {
    double near_x = 0;
    double near_y = 0;
    double near_dis = 10000.0;

    for (size_t i = 0; i < stop_points_.size(); ++i) {
      double dis2 = std::pow(stop_points_[i].x - global_pose_x_, 2) +
                    std::pow(stop_points_[i].y - global_pose_y_, 2);
      if (dis2 < near_dis) {
        near_x = stop_points_[i].x;
        near_y = stop_points_[i].y;
        near_dis = dis2;
      }
    }

    if (near_dis < NEAREST_NODE_THRESHOLD) {
      RCLCPP_INFO(this->get_logger(), "robot_area_id XXX but got %f %f %f", near_x, near_y, near_dis);
      LOG(INFO) << "robot_area_id XXX but got " << near_x << " " << near_y << " " << near_dis;
      Geolib::Point near_pt(near_x, near_y);
      for (size_t i = 0; i < traffic_area_.size(); ++i) {
        if (Geolib::isInPolygonClose(near_pt, traffic_area_[i])) {
          robot_area_id = traffic_area_name_[i];
          break;
        }
      }
    }
  }

  std::string msg_id = "s_" + std::to_string(static_cast<int>(navsignal->point.x));

  traffic_run_ = false;
  
  if (msg_id == robot_area_id) {
    amr_traffic_info_pub_->publish(*navsignal);
    traffic_run_ = true;
  }
  
  if (traffic_run_) {
    RCLCPP_INFO(this->get_logger(), "got run signal");
    LOG(INFO) << "got run signal";
  } else {
    RCLCPP_INFO(this->get_logger(), "got wait signal");
    LOG(INFO) << "got wait signal";
  }
  
  RCLCPP_INFO(this->get_logger(), "robot_area_id: %s, msg_id: %s, traffic_wait: %d, traffic_run_: %d",
              robot_area_id.c_str(), msg_id.c_str(), traffic_wait_.load(), traffic_run_.load());
  LOG(INFO) << "robot_area_id: " << robot_area_id.c_str() << ", msg_id: " << msg_id.c_str() << ", traffic_wait: " << traffic_wait_.load() << ", traffic_run_: " << traffic_run_.load();
}

void MoveBase::replantimeset_cb(const std_msgs::msg::UInt32::SharedPtr time)
{
  RCLCPP_INFO(this->get_logger(), "obs time set to %u", time->data);
  LOG(INFO) << "obs time set to " << time->data;
  wait_obs_time_ = time->data;
  wait_count_ = -1;
  if (wait_obs_time_ == 0) 
  {
    wait_count_ = 0;
  }
  geometry_msgs::msg::PointStamped obs_count;
  obs_count.header.stamp = this->now();
  obs_count.point.x = wait_obs_time_;
  obs_count.point.y = 0;
  obs_count.point.z = wait_obs_time_;
  obstime_count_pub_->publish(obs_count);
}

void MoveBase::pause_cb(const geometry_msgs::msg::PointStamped::SharedPtr /*msg*/)
{
  RCLCPP_INFO(this->get_logger(), "got pauseCB");
  LOG(INFO) << "got pauseCB";
  bs_pause_ = !bs_pause_;
  ispause_ = (bs_pause_ || locate_pause_);

  if (ispause_) 
  {
    RCLCPP_INFO(this->get_logger(), "[pause_cb] control is pause");
    LOG(INFO) << "[pause_cb] control is pause";
    vehicle_state_.run_state = 2;
    robot_state_pub_->publish(vehicle_state_);
  } else {
    RCLCPP_INFO(this->get_logger(), "[pause_cb] control is continue");
    LOG(INFO) << "[pause_cb] control is continue";
  }
}

void MoveBase::handle_goal_cb(const geometry_msgs::msg::PointStamped::SharedPtr /*msg*/)
{
  RCLCPP_INFO(this->get_logger(), "got ui handleGoal");
  LOG(INFO) << "got ui handleGoal";
  haldle_goal_reached_ = true;
}

void MoveBase::uipause_cb(const geometry_msgs::msg::PointStamped::SharedPtr signal)
{
  RCLCPP_INFO(this->get_logger(), "uipauseCB");
  LOG(INFO) << "uipauseCB";
  if ((signal->point.x == 1 && signal->point.y == 1 && signal->point.z == 0) ||
      (signal->point.x == 1 && signal->point.y == 1 && signal->point.z == 1) ||
      (signal->point.x == 1 && signal->point.y == 0 && signal->point.z == 0))
  {
    locate_pause_ = false;
    LOG(INFO) << "locate is continue";
    RCLCPP_INFO(this->get_logger(), "[move_base] : uipause point x: %.2f y: %.2f z: %.2f",
                signal->point.x, signal->point.y, signal->point.z);
  } else {
    locate_pause_ = true;
    LOG(INFO) << "locate is pause";
    RCLCPP_INFO(this->get_logger(), "[move_base] : locate_pause_ is true");
  }

  if (bs_pause_ || locate_pause_)
  {
    ispause_ = true;
  }

  if (ispause_) 
  {
    RCLCPP_INFO(this->get_logger(), "[uipause_cb] control is pause");
    LOG(INFO) << "[uipause_cb] control is pause";
  } else {
    RCLCPP_INFO(this->get_logger(), "[uipause_cb] control is continue");
    LOG(INFO) << "[uipause_cb] control is continue";
  }
}

void MoveBase::uicontinue_cb(const geometry_msgs::msg::PointStamped::SharedPtr /*msg*/)
{
  locate_pause_ = false;
  RCLCPP_INFO(this->get_logger(), "uicontinueCB");
  LOG(INFO) << "uicontinueCB";
  ispause_ = (bs_pause_ || locate_pause_);

  if (ispause_) 
  {
    RCLCPP_INFO(this->get_logger(), "[uicontinue_cb] control is pause");
    LOG(INFO) << "[uicontinue_cb] control is pause";
  } else {
    RCLCPP_INFO(this->get_logger(), "[uicontinue_cb] control is continue");
    LOG(INFO) << "[uicontinue_cb] control is continue";
  }
}

void MoveBase::reset_cb(const geometry_msgs::msg::PointStamped::SharedPtr /*msg*/)
{
  RCLCPP_INFO(this->get_logger(), "got resetCB");
  LOG(INFO) << "got resetCB";
  isreset_ = true;
  if (state_ == CONTROLLING || state_ == CLEARING) 
  {
    RCLCPP_INFO(this->get_logger(), "Reset robot state");
    LOG(INFO) << "Reset robot state";
    isstop_ = true;
  }
}

// void MoveBase::signal_cb(const sta_traffic_msgs::msg::TrafficSignal::SharedPtr signal)
// {
//   traffic_run_ = signal->straight;
//   if (traffic_run_) {
//     RCLCPP_INFO(this->get_logger(), "got run signal");
//   } else {
//     RCLCPP_INFO(this->get_logger(), "got wait signal");
//   }
// }

void MoveBase::upcontrol_cb(const geometry_msgs::msg::PointStamped::SharedPtr signal)
{
  traffic_run_ = false;
  if (signal->point.x == 1) 
  {
    traffic_run_ = true;
  }
  
  if (traffic_run_) 
  {
    RCLCPP_INFO(this->get_logger(), "got traffic run signal");
    LOG(INFO) << "got traffic run signal";
  } else {
    RCLCPP_INFO(this->get_logger(), "got traffic wait signal");
    LOG(INFO) << "got traffic wait signal";
  }
}

void MoveBase::locatecontrol_cb(const geometry_msgs::msg::PointStamped::SharedPtr signal)
{
  if (signal->point.x == 1)
  {
    locate_run_ = true;
  } else {
    locate_run_ = false;
  }
  
  if (locate_run_) 
  {
    RCLCPP_INFO(this->get_logger(), "got locate run signal");
    LOG(INFO) << "got locate run signal";
  } else {
    RCLCPP_INFO(this->get_logger(), "got locate wait signal");
    LOG(INFO) << "got locate wait signal";
  }
}

void MoveBase::crosscheckcontrol_cb(const geometry_msgs::msg::PointStamped::SharedPtr signal)
{
  if (signal->point.x == 1) 
  {
    cross_run_ = true;
  } else {
    cross_run_ = false;
  }
  
  if (cross_run_) 
  {
    RCLCPP_INFO(this->get_logger(), "got cross check run signal");
    LOG(INFO) << "got cross check run signal";
  } else {
    RCLCPP_INFO(this->get_logger(), "got cross check wait signal");
    LOG(INFO) << "got cross check wait signal";
  }
}

void MoveBase::up_obs_cb(const geometry_msgs::msg::PointStamped::SharedPtr signal)
{
  if (signal->point.x > 0) 
  {  // 检测到障碍物
    if (!up_obs_control_) {
      RCLCPP_INFO(this->get_logger(), "upObsCB obs!");
      LOG(INFO) << "upObsCB obs!";
    }
    up_obs_control_ = true;
  }
  if (signal->point.x < 0) 
  {  // 检测障碍物解除
    if (up_obs_control_) {
      RCLCPP_INFO(this->get_logger(), "upObsCB clean!");
      LOG(INFO) << "upObsCB clean!";
    }
    up_obs_control_ = false;
  }
}

void MoveBase::respawn_path_cb(const sta_nav_msgs::msg::RoutePath::SharedPtr path)
{
  std::lock_guard<std::mutex> lock(route_mutex_);
  respawn_route_ = *path;
}

void MoveBase::routemap_cb(const sta_nav_msgs::msg::GeometryGraph::SharedPtr route_map)
{
  if (route_map_load_flag_) 
  {
    return;
  }
  
  nav_graph_ = *route_map;
  route_map_load_flag_ = true;
  RCLCPP_INFO(this->get_logger(), "move_base:got route map");
  LOG(INFO) << "move_base:got route map";

  std::lock_guard<std::mutex> lock(traffic_mutex_);

  stop_points_.clear();
  traffic_area_.clear();
  traffic_area_name_.clear();
  
  for (size_t i = 0; i < route_map->areas.size(); ++i) 
  {
    if (route_map->areas[i].name == "traffic") 
    {
      std::vector<Geolib::Point> geo_area;
      for (size_t k = 0; k < route_map->areas[i].points.size(); ++k) 
      {
          geo_area.push_back(Geolib::Point(
          route_map->areas[i].points[k].x,
          route_map->areas[i].points[k].y));
      }
      traffic_area_.push_back(geo_area);
      traffic_area_name_.push_back(route_map->areas[i].id);
    }
  }
  
  RCLCPP_INFO(this->get_logger(), "move_base:got %zu traffic areas", traffic_area_.size());
  LOG(INFO) << "move_base:got " << (traffic_area_.size()) << " traffic areas";
  
  for (size_t j = 0; j < route_map->nodes.size(); ++j) 
  {
    if (route_map->nodes[j].name == "stop") 
    {
      for (size_t i = 0; i < traffic_area_.size(); ++i) 
      {
        Geolib::Point pt(route_map->nodes[j].point.x, route_map->nodes[j].point.y);
        if (Geolib::isInPolygonClose(pt, traffic_area_[i])) 
        {
          stop_points_.push_back(route_map->nodes[j].point);
          break;
        }
      }
    }
  }
  
  RCLCPP_INFO(this->get_logger(), "move_base:got %zu traffic stop points", stop_points_.size());
  LOG(INFO) << "move_base:got " << (stop_points_.size()) << " traffic stop points";
  
  wait_points_.clear();
  for (size_t j = 0; j < route_map->nodes.size(); ++j) 
  {
    if (route_map->nodes[j].name == "wait") {
      wait_points_.push_back(route_map->nodes[j].point);
    }
  }
  RCLCPP_INFO(this->get_logger(), "move_base:got %zu wait points", wait_points_.size());
  LOG(INFO) << "move_base:got " << (wait_points_.size()) << " wait points";
  
  for (size_t i = 0; i < route_map->areas.size(); ++i) 
  {
    if (route_map->areas[i].type == 1 && route_map->areas[i].name == "check") {
      std::vector<Geolib::Point> geo_area;
      for (size_t j = 0; j < route_map->areas[i].points.size(); ++j) 
      {
          geo_area.push_back(Geolib::Point(route_map->areas[i].points[j].x,route_map->areas[i].points[j].y));
      }
      cross_check_area_.push_back(geo_area);
    }
  }
  RCLCPP_INFO(this->get_logger(), "got %zu cross check areas", cross_check_area_.size());
  LOG(INFO) << "got " << (cross_check_area_.size()) << " cross check areas";
  
  for (size_t i = 0; i < route_map->areas.size(); ++i) 
  {
    if (route_map->areas[i].type == 1 && route_map->areas[i].name == "nocheck") 
    {
      std::vector<Geolib::Point> geo_area;
      for (size_t j = 0; j < route_map->areas[i].points.size(); ++j) 
      {
          geo_area.push_back(Geolib::Point(route_map->areas[i].points[j].x,route_map->areas[i].points[j].y));
      }
      no_cross_check_area_.push_back(geo_area);
    }
  }
  RCLCPP_INFO(this->get_logger(), "got %zu no cross check areas", no_cross_check_area_.size());
  LOG(INFO) << "got " << (no_cross_check_area_.size()) << " no cross check areas";
  
  for (size_t i = 0; i < route_map->areas.size(); ++i) 
  {
    if (route_map->areas[i].type == 11) 
    {  // gps定位区域
      std::vector<Geolib::Point> geo_area;
      for (size_t j = 0; j < route_map->areas[i].points.size(); ++j) 
      {
          geo_area.push_back(Geolib::Point(route_map->areas[i].points[j].x,route_map->areas[i].points[j].y));
      }
      locate_area_.push_back(geo_area);
    }
  }
  RCLCPP_INFO(this->get_logger(), "got %zu gps areas", locate_area_.size());
  LOG(INFO) << "got " << (locate_area_.size()) << " gps areas";
  
  for (size_t i = 0; i < route_map->areas.size(); ++i) 
  {
    if (route_map->areas[i].category == "platform") 
    {
      std::vector<Geolib::Point> geo_area;
      for (size_t j = 0; j < route_map->areas[i].points.size(); ++j) 
      {
          geo_area.push_back(Geolib::Point(route_map->areas[i].points[j].x,route_map->areas[i].points[j].y));
      }
      platform_check_area_.push_back(geo_area);
    } 
    else if (!route_map->areas[i].other.empty()) 
    {
      for (const auto & kv : route_map->areas[i].other) 
      {
        if (kv.key == "category" && kv.value == "junction") 
        {
          std::vector<Geolib::Point> geo_area;
          for (size_t j = 0; j < route_map->areas[i].points.size(); ++j) 
          {
              geo_area.push_back(Geolib::Point(route_map->areas[i].points[j].x,route_map->areas[i].points[j].y));
          }
          junction_check_area_.push_back(geo_area);
        }
      }
    }
  }
  
  RCLCPP_INFO(this->get_logger(), "got %zu platform areas", platform_check_area_.size());
  LOG(INFO) << "got " << (platform_check_area_.size()) << " platform areas";
  RCLCPP_INFO(this->get_logger(), "got %zu junction areas", junction_check_area_.size());
  LOG(INFO) << "got " << (junction_check_area_.size()) << " junction areas";
}

bool MoveBase::get_robot_pose(geometry_msgs::msg::PoseStamped & robot_pose, et7_diagnostics::Work * diagnostic)
{
  geometry_msgs::msg::PoseStamped in_pose;
  in_pose.header.frame_id = robot_base_frame_;
  in_pose.header.stamp = this->now();
  in_pose.pose.orientation.w = 1.0;

  try {
    mb_diag::wait(diagnostic, "WAIT_TF", mb_diag::discovery_seconds, [&] {
      tf_buffer_->transform(in_pose, robot_pose, global_frame_, tf2::durationFromSec(2.0));
    });
    if (diagnostic) diagnostic->observe([&] {
      diagnostic->call_condition("tf_input", true, "MB", "TF_UNAVAILABLE", "原TF变换成功");
    });
    // RCLCPP_INFO(this->get_logger(), "getRobotPose true");
    return true;
  } catch (const tf2::TransformException & ex) {
    if (diagnostic) diagnostic->observe([&] {
      diagnostic->call_condition("tf_input", false, "MB", "TF_UNAVAILABLE",
        "当前任务所需TF原变换失败；执行推进不代表输入可用", {{"original_exception", ex.what()}}, 1);
    });
    RCLCPP_WARN(this->get_logger(), "getRobotPose error: %s", ex.what());
    LOG(WARNING) << "getRobotPose error: " << ex.what();
    return false;
  }
}

bool MoveBase::create_curve_path(sta_nav_msgs::msg::Curve & curve, et7_diagnostics::Work * diagnostic)
{
  mb_diag::phase(diagnostic, "CURVE_LOCAL_PROCESSING", mb_diag::local_seconds);
  if (curve.limit.plan_type == PLAN_TYPE_ROUTE || curve.limit.plan_type == PLAN_TYPE_ROUTE_ALT) {  // route_planner
    if (curve.type == CURVE_TYPE_PRESET) {  // point, 预录点
      RCLCPP_INFO(this->get_logger(), "point size: %zu", curve.points.size());
      LOG(INFO) << "point size: " << (curve.points.size());

      if (curve.points.size() < MIN_CURVE_POINTS) {
        RCLCPP_INFO(this->get_logger(), "not enough points: %zu", curve.points.size());
        LOG(INFO) << "not enough points: " << (curve.points.size());
        return false;
      }
      
      if (curve.points.size() != curve.orientations.size()) {
        RCLCPP_INFO(this->get_logger(), "points and orientations size mismatch: %zu vs %zu",
                    curve.points.size(), curve.orientations.size());
        LOG(INFO) << "points and orientations size mismatch: " << (curve.points.size()) << " vs " << (curve.orientations.size());
        return false;
      }
      
      if (curve.limit.direct == DIRECTION_REVERSE) {  // 倒车转方向
        for (size_t i = 0; i < curve.orientations.size(); ++i) {
          double yaw = getYawFromQuaternion(curve.orientations[i]);
          curve.orientations[i] = createQuaternionFromYaw(yaw + M_PI);
        }
      }
      
      // 计算曲率
      curve.curs.clear();
      curve.curs.push_back(0.0);
      curve.curs.push_back(0.0);
      
      for (size_t i = 2; i < curve.points.size() - 2; ++i) {
        Geolib::Point start(curve.points[i-2].x, curve.points[i-2].y);
        Geolib::Point mid(curve.points[i].x, curve.points[i].y);
        Geolib::Point end(curve.points[i+2].x, curve.points[i+2].y);
        Geolib::Line l1, l2;
        Geolib::Point pt;
        
        if (!Geolib::getSegmentVertical(start, mid, l1) ||
            !Geolib::getSegmentVertical(end, mid, l2)) {
          curve.curs.push_back(0.0);
          continue;
        }
        
        if (!Geolib::getCrossPoint(l1, l2, pt)) {
          curve.curs.push_back(0.0);
          continue;
        }
        
        double r = (pt.distance(start) + pt.distance(mid) + pt.distance(end)) / 3;
        int d_factor = Geolib::lineSideOfPoint(start, mid, end);
        if (r > EPSILON) {
          curve.curs.push_back((1.0 / std::fabs(r)) * d_factor);
        } else {
          curve.curs.push_back(0.0);
        }
      }
      
      curve.curs.push_back(0.0);
      curve.curs.push_back(0.0);
      return true;
      
    } else if (curve.type == CURVE_TYPE_LINE || curve.type == CURVE_TYPE_ARC) {  // 标准矢量格式的路网
      return addPoints(curve);
    } else {
      RCLCPP_INFO(this->get_logger(), "createCurvePath wrong route type");
      LOG(INFO) << "createCurvePath wrong route type";
      return false;
    }
  }
  
  if (curve.limit.plan_type == PLAN_TYPE_FREE) {  // 自由路径规划
    auto request = std::make_shared<sta_nav_srvs::srv::GetRoutePath::Request>();
    request->start.position = curve.startnode.point;
    request->start.orientation = curve.startnode.orientation;
    request->goal.position = curve.endnode.point;
    request->goal.orientation = curve.endnode.orientation;
    
    if (!mb_diag::wait(diagnostic, "CURVE_FREE_SERVICE", mb_diag::discovery_seconds, [&] { return free_path_client_->wait_for_service(std::chrono::seconds(SERVICE_WAIT_TIMEOUT_S)); })) {
      RCLCPP_INFO(this->get_logger(), "free path server is down");
      LOG(INFO) << "free path server is down";
      return false;
    }
    
    auto result_future = free_path_client_->async_send_request(request);
    if (mb_diag::wait(diagnostic, "CURVE_RESPONSE", mb_diag::response_seconds, [&] { return result_future.wait_for(std::chrono::seconds(PLANNING_RESPONSE_TIMEOUT_S)); }) == std::future_status::ready) {
      auto result = result_future.get();
      if (!result || result->routepath.curves.empty()) {
        RCLCPP_ERROR(this->get_logger(), "free path service returned empty result");
        LOG(ERROR) << "free path service returned empty result";
        return false;
      }
      curve = result->routepath.curves[0];
      return curve.points.size() > 0;
    }
    
    RCLCPP_INFO(this->get_logger(), "path is free plan, createCurvePath failed");
    LOG(INFO) << "path is free plan, createCurvePath failed";
    return false;
  }
  
  if (curve.limit.plan_type == PLAN_TYPE_FILE) {  // file plan
    if (curve.limit.pathfile.empty()) {
      RCLCPP_INFO(this->get_logger(), "empty file path");
      LOG(INFO) << "empty file path";
      return false;
    }

    // 路径安全检查：防止目录遍历攻击
    const std::string& filepath = curve.limit.pathfile;
    if (filepath.find("..") != std::string::npos || filepath.find("//") != std::string::npos) {
      RCLCPP_ERROR(this->get_logger(), "invalid file path: contains suspicious characters");
      LOG(ERROR) << "invalid file path: contains suspicious characters";
      return false;
    }
    // 只允许绝对路径且以指定目录开头
    const std::string allowed_prefix = "/opt/leador/path/";
    if (filepath.compare(0, allowed_prefix.length(), allowed_prefix) != 0) {
      RCLCPP_ERROR(this->get_logger(), "invalid file path: not from allowed directory");
      LOG(ERROR) << "invalid file path: not from allowed directory";
      return false;
    }

    // 检查文件大小，防止读取过大文件导致内存耗尽
    FILE * fp = fopen(filepath.c_str(), "rt");
    if (!fp) {
      RCLCPP_INFO(this->get_logger(), "open path file failed: %s", filepath.c_str());
      LOG(INFO) << "open path file failed: " << filepath.c_str();
      return false;
    }

    // 获取文件大小
    fseek(fp, 0, SEEK_END);
    long file_size = ftell(fp);
    fseek(fp, 0, SEEK_SET);
    const long MAX_FILE_SIZE = 10 * 1024 * 1024;  // 10MB 限制
    if (file_size > MAX_FILE_SIZE) {
      RCLCPP_ERROR(this->get_logger(), "file too large: %ld bytes (max %ld)", file_size, MAX_FILE_SIZE);
      LOG(ERROR) << "file too large: " << file_size << " bytes (max " << MAX_FILE_SIZE << ")";
      fclose(fp);
      return false;
    }

    double x, y, yaw;
    std::vector<std::pair<geometry_msgs::msg::Point, double>> points;
    const size_t MAX_POINTS = 100000;  // 最大点数限制

    while (fscanf(fp, "%lf%lf%lf", &x, &y, &yaw) == 3) {
      // 添加点数检查
      if (points.size() >= MAX_POINTS) {
        RCLCPP_WARN(this->get_logger(), "reached maximum points limit: %zu", MAX_POINTS);
        LOG(WARNING) << "reached maximum points limit: " << (MAX_POINTS);
        fclose(fp);
        fp = nullptr;
        break;
      }
      // 添加数值范围检查
      if (std::isfinite(x) && std::isfinite(y) && std::isfinite(yaw)) {
        std::pair<geometry_msgs::msg::Point, double> tmp;
        tmp.first.x = x;
        tmp.first.y = y;
        tmp.second = yaw;
        points.push_back(tmp);
      }
    }
    if (fp) {
      fclose(fp);
    }

    if (points.size() < MIN_FILE_PATH_POINTS) {
      RCLCPP_INFO(this->get_logger(), "not enough points, size: %zu", points.size());
      LOG(INFO) << "not enough points, size: " << (points.size());
      return false;
    }
    
    curve.points.clear();
    curve.orientations.clear();
    curve.curs.clear();
    
    double dis = std::fabs(curve.startnode.point.x - points[0].first.x) +
                 std::fabs(curve.startnode.point.y - points[0].first.y);
    
    for (size_t i = 0; i < points.size(); ++i) {
      geometry_msgs::msg::Point rpt;
      double rpy_yaw;
      
      if (dis > GOAL_PROXIMITY_THRESHOLD) {  // 反向轨迹
        rpt = points[points.size() - i - 1].first;
        rpy_yaw = points[points.size() - i - 1].second + 0.5 * M_PI;
      } else {
        rpt = points[i].first;
        rpy_yaw = points[i].second;
      }
      
      curve.points.push_back(rpt);
      curve.orientations.push_back(createQuaternionFromYaw(rpy_yaw));
      curve.curs.push_back(0.0);
    }
    
    RCLCPP_INFO(this->get_logger(), "path is file plan, read global plan from %s, got %zu points",
                curve.limit.pathfile.c_str(), points.size());
    LOG(INFO) << "path is file plan, read global plan from " << (curve.limit.pathfile.c_str()) << ", got " << (points.size()) << " points";
    return true;
  }
  
  return false;
}

bool MoveBase::reconfigure_path(sta_nav_msgs::msg::RoutePath & plan, et7_diagnostics::Work * diagnostic)
{
  mb_diag::phase(diagnostic, "RECONFIGURE_PATH", mb_diag::local_seconds);
  if (plan.curves.empty()) {
    return false;
  }
  
  std::vector<std::pair<double, double>> flags;
  flags.resize(plan.curves.size());
  
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    RCLCPP_INFO(this->get_logger(), "# %zu: %s", i, plan.curves[i].name.c_str());
    LOG(INFO) << "# " << (i) << ": " << (plan.curves[i].name.c_str());
  }
  
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    RCLCPP_INFO(this->get_logger(), "reconfigure curve # %zu / %zu", i, plan.curves.size());
    LOG(INFO) << "reconfigure curve # " << (i) << " / " << (plan.curves.size());
    
    if (!create_curve_path(plan.curves[i], diagnostic)) {
      RCLCPP_ERROR(this->get_logger(), "createCurvePath failed!");
      LOG(ERROR) << "createCurvePath failed!";
      return false;
    }
    
    RCLCPP_INFO(this->get_logger(), "obstype: %d", plan.curves[i].limit.obstype);
    LOG(INFO) << "obstype: " << static_cast<int>(plan.curves[i].limit.obstype);
    
    plan.curves[i].type = CURVE_TYPE_PRESET;
    plan.curves[i].resolution = PATH_RESOLUTION;
    plan.curves[i].vels.clear();
    plan.curves[i].llanenum.clear();
    plan.curves[i].rlanenum.clear();
    plan.curves[i].lanewidth.clear();
    
    if (plan.curves[i].orientations.empty() || plan.curves[i].points.empty()) {
      RCLCPP_ERROR(this->get_logger(), "curve #%zu has empty orientations or points", i);
      LOG(ERROR) << "curve #" << i << " has empty orientations or points";
      return false;
    }
    flags[i].first = getYawFromQuaternion(plan.curves[i].orientations[0]);  // 起点yaw
    flags[i].second = getYawFromQuaternion(plan.curves[i].orientations[plan.curves[i].orientations.size() - 1]);  // 终点yaw

    double sx = plan.curves[i].points[0].x;
    double sy = plan.curves[i].points[0].y;
    double ex = plan.curves[i].points[plan.curves[i].points.size() - 1].x;
    double ey = plan.curves[i].points[plan.curves[i].points.size() - 1].y;
    
    RCLCPP_INFO(this->get_logger(), "startpoint: (%f, %f) endpoint: (%f, %f)", sx, sy, ex, ey);
    LOG(INFO) << "startpoint: (" << sx << ", " << sy << ") endpoint: (" << ex << ", " << ey << ")";
    RCLCPP_INFO(this->get_logger(), "startyaw: %f endyaw: %f", flags[i].first, flags[i].second);
    LOG(INFO) << "startyaw: " << flags[i].first << " endyaw: " << flags[i].second;
    RCLCPP_INFO(this->get_logger(), "left_lane_num: %d right_lane_num: %d lanewidth: %f",
                plan.curves[i].limit.left_lanenum,
                plan.curves[i].limit.right_lanenum,
                plan.curves[i].limit.lanewidth);
    LOG(INFO) << "left_lane_num: " << static_cast<int>(plan.curves[i].limit.left_lanenum) << " right_lane_num: " << static_cast<int>(plan.curves[i].limit.right_lanenum) << " lanewidth: " << static_cast<float>(plan.curves[i].limit.lanewidth);
    
    for (size_t j = 0; j < plan.curves[i].orientations.size(); ++j) {
      plan.curves[i].vels.push_back(plan.curves[i].limit.maxspeed);
      plan.curves[i].llanenum.push_back(plan.curves[i].limit.left_lanenum);
      plan.curves[i].rlanenum.push_back(plan.curves[i].limit.right_lanenum);
      plan.curves[i].lanewidth.push_back(plan.curves[i].limit.lanewidth);
    }
  }
  
  ori_route_ = plan;
  ori_route_index_ = 0;
  ori_curve_index_ = 0;
  
  sta_nav_msgs::msg::RoutePath globalpathtmp;
  double current_yaw = 0.0;
  double next_yaw = 0.0;
  
  int plantype = plan.curves[0].limit.plan_type;
  int controltype = plan.curves[0].limit.control_type;
  int direct = plan.curves[0].limit.direct;
  int left_lane_num = plan.curves[0].limit.left_lanenum;
  int right_lane_num = plan.curves[0].limit.right_lanenum;
  
  globalpathtmp.curves.push_back(plan.curves[0]);
  current_yaw = flags[0].second;
  std::string id = "0";
  ori_route_.curves[0].id = id;
  
  for (size_t i = 1; i < plan.curves.size(); ++i) {
    next_yaw = flags[i].first;
    
    RCLCPP_INFO(this->get_logger(),
                "curve#%zu: yaw(%.2f->%.2f) plan(%d->%d) ctrl(%d->%d) lane(L%d->%d R%d->%d) dir(%d->%d)",
                i, current_yaw, next_yaw,
                plantype, plan.curves[i].limit.plan_type,
                controltype, plan.curves[i].limit.control_type,
                left_lane_num, plan.curves[i].limit.left_lanenum,
                right_lane_num, plan.curves[i].limit.right_lanenum,
                direct, plan.curves[i].limit.direct);
    LOG(INFO) << "curve#" << (i) << ": yaw(" << std::fixed << std::setprecision(2) << (current_yaw) << "->" << std::fixed << std::setprecision(2) << (next_yaw) << ") plan(" << (plantype) << "->" << (plan.curves[i].limit.plan_type) << ") ctrl(" << (controltype) << "->" << (plan.curves[i].limit.control_type) << ") lane(L" << (left_lane_num) << "->" << (plan.curves[i].limit.left_lanenum) << " R" << (right_lane_num) << "->" << (plan.curves[i].limit.right_lanenum) << ") dir(" << (direct) << "->" << (plan.curves[i].limit.direct) << ")";
    
    if (checkYaw(current_yaw, next_yaw, YAW_CONTINUITY_TOLERANCE) && direct == plan.curves[i].limit.direct) {
      for (size_t j = 0; j < plan.curves[i].points.size(); ++j) {
        globalpathtmp.curves.back().points.push_back(plan.curves[i].points[j]);
        globalpathtmp.curves.back().orientations.push_back(plan.curves[i].orientations[j]);
        globalpathtmp.curves.back().curs.push_back(plan.curves[i].curs[j]);
        globalpathtmp.curves.back().vels.push_back(plan.curves[i].vels[j]);
        globalpathtmp.curves.back().llanenum.push_back(plan.curves[i].llanenum[j]);
        globalpathtmp.curves.back().rlanenum.push_back(plan.curves[i].rlanenum[j]);
        globalpathtmp.curves.back().lanewidth.push_back(plan.curves[i].lanewidth[j]);
      }
      globalpathtmp.curves.back().endnode = plan.curves[i].endnode;
    } else {
      globalpathtmp.curves.push_back(plan.curves[i]);
    }
    
    ori_route_.curves[i].id = globalpathtmp.curves.size() - 1;
    plantype = plan.curves[i].limit.plan_type;
    controltype = plan.curves[i].limit.control_type;
    current_yaw = flags[i].second;
    direct = plan.curves[i].limit.direct;
    left_lane_num = plan.curves[i].limit.left_lanenum;
    right_lane_num = plan.curves[i].limit.right_lanenum;
  }
  
  RCLCPP_INFO(this->get_logger(), "***after reconfigure, curve size: %zu", globalpathtmp.curves.size());
  LOG(INFO) << "***after reconfigure, curve size: " << (globalpathtmp.curves.size());
  
  plan = globalpathtmp;
  publish_global_path(plan);
  
  for (size_t i = 0; i < ori_route_.curves.size(); ++i) {
    RCLCPP_INFO(this->get_logger(), "curve # %zu id: %s direct: %d",
                i, ori_route_.curves[i].id.c_str(),
                ori_route_.curves[i].limit.direct);
    LOG(INFO) << "curve # " << (i) << " id: " << (ori_route_.curves[i].id) << " direct: " << (ori_route_.curves[i].limit.direct);
  }
  
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    RCLCPP_INFO(this->get_logger(), "reconfigure curve # %zu", i);
    LOG(INFO) << "reconfigure curve # " << (i);
    if (plan.curves[i].points.empty() || plan.curves[i].orientations.empty()) {
      RCLCPP_WARN(this->get_logger(), "curve #%zu is empty after reconfigure, skipping log", i);
      LOG(WARNING) << "curve #" << (i) << " is empty after reconfigure, skipping log";
      continue;
    }
    double sx = plan.curves[i].points[0].x;
    double sy = plan.curves[i].points[0].y;
    double ex = plan.curves[i].points.back().x;
    double ey = plan.curves[i].points.back().y;

    RCLCPP_INFO(this->get_logger(), "startpoint: (%f, %f) endpoint: (%f, %f)", sx, sy, ex, ey);
    LOG(INFO) << "startpoint: (" << (sx) << ", " << (sy) << ") endpoint: (" << (ex) << ", " << (ey) << ")";
    double start_yaw = getYawFromQuaternion(plan.curves[i].orientations.front());
    double end_yaw = getYawFromQuaternion(plan.curves[i].orientations.back());
    RCLCPP_INFO(this->get_logger(), "startyaw: %f endyaw: %f", start_yaw, end_yaw);
    LOG(INFO) << "startyaw: " << (start_yaw) << " endyaw: " << (end_yaw);
    RCLCPP_INFO(this->get_logger(), "left_lane_num: %d right_lane_num: %d lanewidth: %f",
                plan.curves[i].limit.left_lanenum,
                plan.curves[i].limit.right_lanenum,
                plan.curves[i].limit.lanewidth);
    LOG(INFO) << "left_lane_num: " << static_cast<int>(plan.curves[i].limit.left_lanenum) << " right_lane_num: " << static_cast<int>(plan.curves[i].limit.right_lanenum) << " lanewidth: " << (plan.curves[i].limit.lanewidth);
  }

  RCLCPP_INFO(this->get_logger(), "traffic <1>reconfigureTraffic");
  LOG(INFO) << "traffic <1>reconfigureTraffic";
  reconfigure_traffic(plan);
  
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    RCLCPP_INFO(this->get_logger(), "traffic <2>reconfigure curve # %zu", i);
    LOG(INFO) << "traffic <2>reconfigure curve # " << (i);
    if (plan.curves[i].points.empty()) {
      RCLCPP_WARN(this->get_logger(), "curve #%zu is empty after traffic reconfigure", i);
      LOG(WARNING) << "curve #" << (i) << " is empty after traffic reconfigure";
      continue;
    }
    double sx = plan.curves[i].points[0].x;
    double sy = plan.curves[i].points[0].y;
    double ex = plan.curves[i].points[plan.curves[i].points.size() - 1].x;
    double ey = plan.curves[i].points[plan.curves[i].points.size() - 1].y;

    RCLCPP_INFO(this->get_logger(), "startpoint: (%f, %f) endpoint: (%f, %f) %d",
                sx, sy, ex, ey, plan.curves[i].endnode.limit.direct_fix);
    LOG(INFO) << "startpoint: (" << (sx) << ", " << (sy) << ") endpoint: (" << (ex) << ", " << (ey) << ") " << (plan.curves[i].endnode.limit.direct_fix);
  }
  
  RCLCPP_INFO(this->get_logger(), "traffic configure over, got %zu curve", plan.curves.size());
  LOG(INFO) << "traffic configure over, got " << (plan.curves.size()) << " curve";
  reconfigure_wait(plan);
  
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    RCLCPP_INFO(this->get_logger(), "wait <2>reconfigure curve # %zu", i);
    LOG(INFO) << "wait <2>reconfigure curve # " << (i);
    if (plan.curves[i].points.empty()) {
      RCLCPP_WARN(this->get_logger(), "curve #%zu is empty after wait reconfigure", i);
      LOG(WARNING) << "curve #" << (i) << " is empty after wait reconfigure";
      continue;
    }
    double sx = plan.curves[i].points[0].x;
    double sy = plan.curves[i].points[0].y;
    double ex = plan.curves[i].points[plan.curves[i].points.size() - 1].x;
    double ey = plan.curves[i].points[plan.curves[i].points.size() - 1].y;

    RCLCPP_INFO(this->get_logger(), "startpoint: (%f, %f) endpoint: (%f, %f) %d",
                sx, sy, ex, ey, plan.curves[i].endnode.limit.direct_fix);
    LOG(INFO) << "startpoint: (" << (sx) << ", " << (sy) << ") endpoint: (" << (ex) << ", " << (ey) << ") " << (plan.curves[i].endnode.limit.direct_fix);
  }
  
  RCLCPP_INFO(this->get_logger(), "wait configure over, got %zu curve", plan.curves.size());
  LOG(INFO) << "wait configure over, got " << (plan.curves.size()) << " curve";
  
  if (need_locate_stop_) {
    reconfigure_change_locate(plan);
    RCLCPP_INFO(this->get_logger(), "locate configure over, got %zu curve", plan.curves.size());
    LOG(INFO) << "locate configure over, got " << (plan.curves.size()) << " curve";
  }
  
  reconfigure_cross_check(plan);
  RCLCPP_INFO(this->get_logger(), "CrossCheck configure over, got %zu curve", plan.curves.size());
  LOG(INFO) << "CrossCheck configure over, got " << (plan.curves.size()) << " curve";

  // 过滤掉空 curve，防止后续 execute_cb 中越界访问
  plan.curves.erase(
    std::remove_if(plan.curves.begin(), plan.curves.end(),
      [](const sta_nav_msgs::msg::Curve & c) { return c.points.empty(); }),
    plan.curves.end());
  RCLCPP_INFO(this->get_logger(), "after removing empty curves, got %zu curve", plan.curves.size());
  LOG(INFO) << "after removing empty curves, got " << (plan.curves.size()) << " curve";

  global_route_ = plan;

  return !plan.curves.empty();
}

bool MoveBase::reconfigure_traffic(sta_nav_msgs::msg::RoutePath & plan)
{
  if (stop_points_.empty()) {
    return true;
  }
  
  sta_nav_msgs::msg::RoutePath globalpathtmp;
  std::vector<int> point_flag(stop_points_.size(), 0);

  if (plan.curves.empty() || plan.curves[0].points.empty()) {
    return true;
  }

  double ddis2 = std::pow(plan.curves[0].points[0].x - stop_points_[0].x, 2) +
                 std::pow(plan.curves[0].points[0].y - stop_points_[0].y, 2);
  if (ddis2 < path_ignore_dis_) {
    RCLCPP_INFO(this->get_logger(), "ignore first stop point %f", ddis2);
    LOG(INFO) << "ignore first stop point " << ddis2;
    point_flag[0] = 1;
  }

  // 修复下溢问题：先检查 size > 0
  if (plan.curves.back().points.empty()) {
    return true;
  }
  size_t curve_num = plan.curves.size() - 1;
  size_t point_num = plan.curves[curve_num].points.size() - 1;
  ddis2 = std::pow(plan.curves[curve_num].points[point_num].x - stop_points_.back().x, 2) +
          std::pow(plan.curves[curve_num].points[point_num].y - stop_points_.back().y, 2);
  if (ddis2 < path_ignore_dis_) {
    RCLCPP_INFO(this->get_logger(), "ignore last stop point %f", ddis2);
    LOG(INFO) << "ignore last stop point " << ddis2;
    if (!point_flag.empty()) {
      point_flag[point_flag.size() - 1] = 1;
    }
  }
  
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    sta_nav_msgs::msg::Curve current_curve;
    sta_nav_msgs::msg::Curve empty_curve;
    
    for (size_t j = 0; j < plan.curves[i].points.size(); ++j) {
      bool is_stop = false;
      
      for (size_t k = 0; k < stop_points_.size(); ++k) {
        if (point_flag[k]) continue;
        
        double dis2 = std::pow(plan.curves[i].points[j].x - stop_points_[k].x, 2) +
                      std::pow(plan.curves[i].points[j].y - stop_points_[k].y, 2);
        if (dis2 < WAYPOINT_MATCH_DIST_SQ) {
          is_stop = true;
          point_flag[k] = 1;
          break;
        }
      }
      
      if (is_stop && j > 0) {
        current_curve.type = CURVE_TYPE_PRESET;
        if (!current_curve.orientations.empty()) {
          current_curve.endnode.orientation = current_curve.orientations.back();
        }
        current_curve.limit = plan.curves[i].limit;
        globalpathtmp.curves.push_back(current_curve);
        current_curve = empty_curve;
      } else {
        current_curve.points.push_back(plan.curves[i].points[j]);
        current_curve.orientations.push_back(plan.curves[i].orientations[j]);
        current_curve.curs.push_back(plan.curves[i].curs[j]);
        current_curve.vels.push_back(plan.curves[i].vels[j]);
        current_curve.llanenum.push_back(plan.curves[i].llanenum[j]);
        current_curve.rlanenum.push_back(plan.curves[i].rlanenum[j]);
        current_curve.lanewidth.push_back(plan.curves[i].lanewidth[j]);
      }
    }
    
    current_curve.type = CURVE_TYPE_PRESET;
    current_curve.endnode = plan.curves[i].endnode;
    current_curve.limit = plan.curves[i].limit;
    globalpathtmp.curves.push_back(current_curve);
  }
  
  plan = globalpathtmp;
  return true;
}

bool MoveBase::reconfigure_cross_check(sta_nav_msgs::msg::RoutePath & plan)
{
  if (cross_check_area_.empty()) return true;
  if (plan.curves.empty() || plan.curves[0].points.empty()) return true;
  
  cross_point_index_ = -1;
  cross_check_points_.clear();
  cross_check_visit_.clear();
  
  bool point_in_area = false;
  Geolib::Point pt(plan.curves[0].points[0].x, plan.curves[0].points[0].y);
  geometry_msgs::msg::PointStamped change_point;
  
  for (size_t k = 0; k < cross_check_area_.size(); ++k) {
    if (Geolib::isInPolygonClose(pt, cross_check_area_[k])) {
      change_point.point = plan.curves[0].points[0];
      cross_check_points_.push_back(change_point);
      cross_check_visit_.push_back(false);
      point_in_area = true;
      break;
    }
  }
  
  sta_nav_msgs::msg::RoutePath globalpathtmp;
  
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    sta_nav_msgs::msg::Curve current_curve;
    sta_nav_msgs::msg::Curve empty_curve;
    
    for (size_t j = 0; j < plan.curves[i].points.size(); ++j) {
      bool current_in_area = false;
      pt.x = plan.curves[i].points[j].x;
      pt.y = plan.curves[i].points[j].y;
      
      for (size_t k = 0; k < cross_check_area_.size(); ++k) {
        if (Geolib::isInPolygonClose(pt, cross_check_area_[k])) {
          current_in_area = true;
          break;
        }
      }
      
      if (!point_in_area && current_in_area) {
        bool point_in_no_check_area = false;
        for (size_t k = 0; k < no_cross_check_area_.size(); ++k) {
          if (Geolib::isInPolygonClose(pt, no_cross_check_area_[k])) {
            point_in_no_check_area = true;
            break;
          }
        }
        
        if (point_in_no_check_area) {
          current_curve.points.push_back(plan.curves[i].points[j]);
          current_curve.orientations.push_back(plan.curves[i].orientations[j]);
          current_curve.curs.push_back(plan.curves[i].curs[j]);
          current_curve.vels.push_back(plan.curves[i].vels[j]);
          current_curve.llanenum.push_back(plan.curves[i].llanenum[j]);
          current_curve.rlanenum.push_back(plan.curves[i].rlanenum[j]);
          current_curve.lanewidth.push_back(plan.curves[i].lanewidth[j]);
        } else {
          change_point.point = plan.curves[i].points[j];
          cross_check_points_.push_back(change_point);
          cross_check_visit_.push_back(false);
          
          current_curve.type = CURVE_TYPE_PRESET;
          if (!current_curve.orientations.empty()) {
            current_curve.endnode.orientation = current_curve.orientations.back();
          }
          current_curve.limit = plan.curves[i].limit;
          globalpathtmp.curves.push_back(current_curve);
          current_curve = empty_curve;
        }
      } else {
        current_curve.points.push_back(plan.curves[i].points[j]);
        current_curve.orientations.push_back(plan.curves[i].orientations[j]);
        current_curve.curs.push_back(plan.curves[i].curs[j]);
        current_curve.vels.push_back(plan.curves[i].vels[j]);
        current_curve.llanenum.push_back(plan.curves[i].llanenum[j]);
        current_curve.rlanenum.push_back(plan.curves[i].rlanenum[j]);
        current_curve.lanewidth.push_back(plan.curves[i].lanewidth[j]);
      }
      point_in_area = current_in_area;
    }
    
    current_curve.type = CURVE_TYPE_PRESET;
    current_curve.endnode = plan.curves[i].endnode;
    current_curve.limit = plan.curves[i].limit;
    globalpathtmp.curves.push_back(current_curve);
  }
  
  plan = globalpathtmp;
  
  for (size_t i = 0; i < cross_check_points_.size(); ++i) {
    RCLCPP_INFO(this->get_logger(), "crosspoint: # %zu %f %f %s",
                i, cross_check_points_[i].point.x, cross_check_points_[i].point.y,
                cross_check_points_[i].header.frame_id.c_str());
    LOG(INFO) << "crosspoint: # " << (i) << " " << (cross_check_points_[i].point.x) << " " << (cross_check_points_[i].point.y) << " " << (cross_check_points_[i].header.frame_id.c_str());
  }
  
  return true;
}

bool MoveBase::reconfigure_change_locate(sta_nav_msgs::msg::RoutePath & plan)
{
  if (locate_area_.empty() || plan.curves.empty() || plan.curves[0].points.empty()) {
    return true;
  }
  
  locate_points_.clear();
  Geolib::Point pt(plan.curves[0].points[0].x, plan.curves[0].points[0].y);
  std::string locate_type = "l";
  
  for (size_t k = 0; k < locate_area_.size(); ++k) {
    if (Geolib::isInPolygonClose(pt, locate_area_[k])) {
      locate_type = "g";
      std_msgs::msg::String send_msgs;
      send_msgs.data = "l2g";
      locate_change_pub_->publish(send_msgs);
      break;
    }
  }
  
  sta_nav_msgs::msg::RoutePath globalpathtmp;
  
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    sta_nav_msgs::msg::Curve current_curve;
    sta_nav_msgs::msg::Curve empty_curve;
    
    for (size_t j = 0; j < plan.curves[i].points.size(); ++j) {
      std::string tmp_locate_type = "l";
      pt.x = plan.curves[i].points[j].x;
      pt.y = plan.curves[i].points[j].y;
      
      for (size_t k = 0; k < locate_area_.size(); ++k) {
        if (Geolib::isInPolygonClose(pt, locate_area_[k])) {
          tmp_locate_type = "g";
          break;
        }
      }
      
      if (tmp_locate_type != locate_type) {
        geometry_msgs::msg::PointStamped change_point;
        change_point.point = plan.curves[i].points[j];
        change_point.header.frame_id = locate_type + "2" + tmp_locate_type;
        locate_type = tmp_locate_type;
        locate_points_.push_back(change_point);
        
        current_curve.type = CURVE_TYPE_PRESET;
        if (!current_curve.orientations.empty()) {
          current_curve.endnode.orientation = current_curve.orientations.back();
        }
        current_curve.limit = plan.curves[i].limit;
        globalpathtmp.curves.push_back(current_curve);
        current_curve = empty_curve;
      } else {
        current_curve.points.push_back(plan.curves[i].points[j]);
        current_curve.orientations.push_back(plan.curves[i].orientations[j]);
        current_curve.curs.push_back(plan.curves[i].curs[j]);
        current_curve.vels.push_back(plan.curves[i].vels[j]);
        current_curve.llanenum.push_back(plan.curves[i].llanenum[j]);
        current_curve.rlanenum.push_back(plan.curves[i].rlanenum[j]);
        current_curve.lanewidth.push_back(plan.curves[i].lanewidth[j]);
      }
    }
    
    current_curve.type = CURVE_TYPE_PRESET;
    current_curve.endnode = plan.curves[i].endnode;
    current_curve.limit = plan.curves[i].limit;
    globalpathtmp.curves.push_back(current_curve);
  }
  
  plan = globalpathtmp;
  
  for (size_t i = 0; i < locate_points_.size(); ++i) {
    RCLCPP_INFO(this->get_logger(), "changepoint: # %zu %f %f %s",
                i, locate_points_[i].point.x, locate_points_[i].point.y,
                locate_points_[i].header.frame_id.c_str());
    LOG(INFO) << "changepoint: # " << (i) << " " << (locate_points_[i].point.x) << " " << (locate_points_[i].point.y) << " " << (locate_points_[i].header.frame_id.c_str());
  }
  
  return true;
}

bool MoveBase::reconfigure_wait(sta_nav_msgs::msg::RoutePath & plan)
{
  if (wait_points_.empty()) return true;
  if (plan.curves.empty()) return true;

  // 找到第一个和最后一个非空 curve 的起点/终点
  geometry_msgs::msg::Point ssp, eep;
  bool found_start = false, found_end = false;
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    if (!plan.curves[i].points.empty()) { ssp = plan.curves[i].points[0]; found_start = true; break; }
  }
  for (size_t i = plan.curves.size(); i > 0; --i) {
    if (!plan.curves[i - 1].points.empty()) { eep = plan.curves[i - 1].points.back(); found_end = true; break; }
  }
  if (!found_start || !found_end) return true;

  sta_nav_msgs::msg::RoutePath globalpathtmp;
  std::vector<int> point_flag(wait_points_.size(), 0);
  
  for (size_t k = 0; k < wait_points_.size(); ++k) {
    if (point_flag[k]) continue;
    
    double dis2 = std::pow(ssp.x - wait_points_[k].x, 2) +
                  std::pow(ssp.y - wait_points_[k].y, 2);
    if (dis2 < WAYPOINT_MATCH_DIST_SQ) {
      point_flag[k] = 1;
      continue;
    }
    
    dis2 = std::pow(eep.x - wait_points_[k].x, 2) +
           std::pow(eep.y - wait_points_[k].y, 2);
    if (dis2 < WAYPOINT_MATCH_DIST_SQ) {
      point_flag[k] = 1;
      continue;
    }
  }
  
  for (size_t i = 0; i < plan.curves.size(); ++i) {
    sta_nav_msgs::msg::Curve current_curve;
    sta_nav_msgs::msg::Curve empty_curve;
    
    for (size_t j = 0; j < plan.curves[i].points.size(); ++j) {
      bool is_stop = false;
      
      for (size_t k = 0; k < wait_points_.size(); ++k) {
        if (point_flag[k]) continue;
        
        double dis2 = std::pow(plan.curves[i].points[j].x - wait_points_[k].x, 2) +
                      std::pow(plan.curves[i].points[j].y - wait_points_[k].y, 2);
        if (dis2 < WAYPOINT_MATCH_DIST_SQ) {
          RCLCPP_INFO(this->get_logger(), "move_base:got wait point (%f %f)",
                      wait_points_[k].x, wait_points_[k].y);
          LOG(INFO) << "move_base:got wait point (" << (wait_points_[k].x) << " " << (wait_points_[k].y) << ")";
          is_stop = true;
          point_flag[k] = 1;
          break;
        }
      }
      
      if (is_stop) {
        current_curve.type = CURVE_TYPE_PRESET;
        if (!current_curve.orientations.empty()) {
          current_curve.endnode.orientation = current_curve.orientations.back();
        }
        current_curve.limit = plan.curves[i].limit;
        globalpathtmp.curves.push_back(current_curve);
        current_curve = empty_curve;
      } else {
        current_curve.points.push_back(plan.curves[i].points[j]);
        current_curve.orientations.push_back(plan.curves[i].orientations[j]);
        current_curve.curs.push_back(plan.curves[i].curs[j]);
        current_curve.vels.push_back(plan.curves[i].vels[j]);
        current_curve.llanenum.push_back(plan.curves[i].llanenum[j]);
        current_curve.rlanenum.push_back(plan.curves[i].rlanenum[j]);
        current_curve.lanewidth.push_back(plan.curves[i].lanewidth[j]);
      }
    }
    
    current_curve.type = CURVE_TYPE_PRESET;
    current_curve.endnode = plan.curves[i].endnode;
    current_curve.limit = plan.curves[i].limit;
    globalpathtmp.curves.push_back(current_curve);
  }
  
  plan = globalpathtmp;
  return true;
}

bool MoveBase::reconfigure_vel(sta_nav_msgs::msg::Curve & curve)
{
  if (curve.points.size() < 20) {  // 路线太短不进行配置
    return true;
  }
  // double curVelRate = -0.5;  // 弧线曲率和速度的比值
  // double lookdistance = 2.0;  // 遇见弯道开始减速距离以及离开弯道后恢复速度的距离
  return true;
}

void MoveBase::publish_zero_velocity(const std::string & msg_name)
{
  geometry_msgs::msg::Twist cmd_vel;
  cmd_vel.linear.x = 0.0;
  cmd_vel.linear.y = 0.0;
  cmd_vel.linear.z = 0.0;
  cmd_vel.angular.z = 0.0;
  
  sta_control_msgs::msg::VehicleControl vehiclecontrol;
  vehiclecontrol.header.frame_id = msg_name;
  vehiclecontrol.header.stamp = this->now();
  vehiclecontrol.steer = 0;
  
  {
    std::lock_guard<std::mutex> ctrl_lock(control_mutex_);
    if (msg_name == "obs" || msg_name == "error_4_0" || msg_name == "traffic_wait" ||
        msg_name == "pause" || msg_name == "nav_pause" || msg_name == "pause1" ||
        msg_name == "pause2") {
      cmd_vel = publish_control_.cmd_vel;
      cmd_vel.linear.x = 0.0;
      cmd_vel.linear.y = 0.0;
      cmd_vel.linear.z = 0.0;
      cmd_vel.angular.z = 0.0;
      vehiclecontrol.steer = publish_control_.steer;
    }
  }

  // vel_pub_->publish(cmd_vel);

  vehiclecontrol.throttle = 0;
  vehiclecontrol.cmd_vel = cmd_vel;
  vehiclecontrol.cmd_vel.linear.x = 0.0;
  vehiclecontrol.cmd_vel.angular.z = 0.0;
  // vehicle_control_pub_->publish(vehiclecontrol);
  {
    std::lock_guard<std::mutex> ctrl_lock(control_mutex_);
    publish_control_ = vehiclecontrol;
  }
}

void MoveBase::start_heartbeat()
{
  // 在此调用 shared_from_this() 是安全的：本函数由 main() 在节点被
  // std::make_shared 接管之后调用，weak_ptr 已就绪（构造期调用则会抛异常）。
  auto hb = communication_msgs::HeartBeatPublisher::getInstance();
  hb->init(shared_from_this(),
        "move_base_node",
        communication_msgs::NodeType::PLANNING,
        "v2.0.0");
  RCLCPP_INFO(this->get_logger(), "HeartBeatPublisher initialized on /monitor/heartbeat");
  LOG(INFO) << "HeartBeatPublisher initialized on /monitor/heartbeat";
}

void MoveBase::set_node_status(communication_msgs::NodeStatus status)
{
  node_status_.store(status);
}

void MoveBase::pub_state_thread()
{
  RCLCPP_INFO(this->get_logger(), "pubStateThread start");
  LOG(INFO) << "pubStateThread start";
  
  double offset_lat = 30.440149999;
  double offset_lon = 114.39096000;
  double offset_x = -104.57;
  double offset_y = -133.55;
  double offset_yaw = 0.0;
  
  // 从参数服务器获取 GPS 参数（declare 已移到构造函数）
  this->get_parameter("local_lat", offset_lat);
  this->get_parameter("local_lon", offset_lon);
  this->get_parameter("local_yaw", offset_yaw);

  if (this->has_parameter("local_lat") && this->has_parameter("local_lon") &&
      this->has_parameter("local_yaw")) {
    RCLCPP_INFO(this->get_logger(), "got gps info lat: %f lon: %f yaw: %f",
                offset_lat, offset_lon, offset_yaw);
    LOG(INFO) << "got gps info lat: " << (offset_lat) << " lon: " << (offset_lon) << " yaw: " << (offset_yaw);
    offset_x = 0.0;
    offset_y = 0.0;
  } else {
    RCLCPP_INFO(this->get_logger(), "use default gps info");
    LOG(INFO) << "use default gps info";
  }
  
  rclcpp::Rate rate(DEFAULT_PUBLISH_RATE_HZ);
  
  double max_speed_param = 1.0;
  this->get_parameter("control.max_linear_drive", max_speed_param);
  
  int nav_info_count = 0;
  int pub_path_count = 0;
  sta_nav_msgs::msg::RoutePath pub_path;
  
  while (running_ && rclcpp::ok()) {
    // 发布决策场景
    decider_scene_pub();
    
    pub_path_count++;
    if (pub_path_count > NAV_INFO_PUBLISH_INTERVAL) {
      pub_path_count = 0;
      pub_path.curves.clear();
      // 使用 route_mutex_ 保护 global_route_ 的访问
      {
        std::lock_guard<std::mutex> route_lock(route_mutex_);
        for (size_t i = currentcurve_; i < global_route_.curves.size(); ++i) {
          pub_path.curves.push_back(global_route_.curves[i]);
        }
      }
      // 只在循环结束后发布一次
      pub_path.header.stamp = this->now();
      global_route_path_pub_->publish(pub_path);
    }
    
    geometry_msgs::msg::PoseStamped robot_pose;
    if (!get_robot_pose(robot_pose)) {
      rate.sleep();
      vehicle_state_.header.stamp = this->now();
      vehicle_state_.run_state = 0; //定位异常
      robot_state_pub_->publish(vehicle_state_);
      continue;
    }
    
    sta_ui_msgs::msg::VehicleState local_vehicle_state;
    local_vehicle_state.vehicle_pose = robot_pose;
    sta_control_msgs::msg::VehicleControl control_snapshot;
    {
      std::lock_guard<std::mutex> ctrl_lock(control_mutex_);
      control_snapshot = publish_control_;
    }
    local_vehicle_state.throttle = control_snapshot.throttle;
    local_vehicle_state.steer = control_snapshot.steer;
    local_vehicle_state.brake = control_snapshot.cmd_vel.angular.x;  // 临时使用该字段记录曲率
    local_vehicle_state.speed_line = control_snapshot.cmd_vel.linear.x;
    local_vehicle_state.speed_theta = control_snapshot.cmd_vel.angular.z;
    
    double current_heading = getYawFromQuaternion(robot_pose.pose.orientation) * 180 / M_PI;
    double gps_heading = 90 - current_heading;
    if (gps_heading < 0) {
      gps_heading += 360;
    }
    local_vehicle_state.heading = gps_heading;
    
    //20260304
    #if 0
    //coordinate_trans::CoordinateTrans trans;
    double gps_tx, gps_ty;
    trans.transform_wgs84_2_xian80(offset_lon, offset_lat, gps_tx, gps_ty);
    
    double robot_tx = local_vehicle_state.vehicle_pose.pose.position.x;
    double robot_ty = local_vehicle_state.vehicle_pose.pose.position.y;
    
    gps_tx += robot_tx * std::cos(offset_yaw) - robot_ty * std::sin(offset_yaw);
    gps_ty += robot_ty * std::cos(offset_yaw) + robot_tx * std::sin(offset_yaw);
    trans.transform_xian80_2_wgs84(gps_tx, gps_ty, local_vehicle_state.lon, local_vehicle_state.lat);
    #endif

    local_vehicle_state.loc_status = -1;

    {
      std::lock_guard<std::mutex> gps_lock(gps_mutex_);
      if (gps_info_.data.size() == 9) {
        local_vehicle_state.alt = gps_info_.data[2];
        local_vehicle_state.base_len = gps_info_.data[3];
        local_vehicle_state.sat_cnt = gps_info_.data[7];
        local_vehicle_state.loc_status = gps_info_.data[8];
      }
    }
    
    local_vehicle_state.header.stamp = this->now();
    local_vehicle_state.run_state = 1;  // 正在行驶
    
    if (ispause_) {
      if (locate_wait_) {
        local_vehicle_state.run_state = 6;
      } else {
        local_vehicle_state.run_state = 2;
      }
    } else if (isobs_ || up_obs_control_) {
      local_vehicle_state.run_state = 4;
    } else if (isreset_) {
      local_vehicle_state.run_state = 3;  // 初始状态
    } else if (traffic_wait_) {
      local_vehicle_state.run_state = 5;
    } else if (locate_wait_) {
      local_vehicle_state.run_state = 6;
    } else if (nav_pause_signal_) {
      local_vehicle_state.run_state = 7;
    } else if (is_avoid_obs_) {
      local_vehicle_state.run_state = 8;
    } else if (cross_wait_) {
      local_vehicle_state.run_state = 9;
    }
    
    if (up_run_state_ != -1 && local_vehicle_state.run_state == 3) {
      local_vehicle_state.run_state = up_run_state_;
    }

    // 使用 route_mutex_ 保护 global_path_ 的访问
    size_t global_path_size = 0;
    {
      std::lock_guard<std::mutex> lock(route_mutex_);
      global_path_size = global_path_.size();

      if (!global_path_.empty()) {
        double rx = local_vehicle_state.vehicle_pose.pose.position.x;
        double ry = local_vehicle_state.vehicle_pose.pose.position.y;
        double mindis = 1e9;

        for (int i = current_index_; i < current_index_ + GLOBAL_PATH_LOOKAHEAD_POINTS; ++i) {
          if (i >= static_cast<int>(global_path_.size())) {
            break;
          }
          double dis = std::hypot(rx - global_path_[i].x, ry - global_path_[i].y);
          if (mindis >= dis) {
            mindis = dis;
            current_index_ = i;
          }
        }
      } else {
        current_index_ = 0;
      }
    }
    
    local_vehicle_state.header.frame_id = std::to_string(current_index_);
    robot_state_pub_->publish(local_vehicle_state);
    vehicle_state_ = local_vehicle_state;

    nav_info_count++;
    if (nav_info_count >= NAV_INFO_PUBLISH_INTERVAL) {
      nav_info_count = 0;
      if (local_vehicle_state.run_state != 3 && global_path_size > 0) {
        std_msgs::msg::UInt8MultiArray nav_info_msgs;
        InfoT nav_info;
        double old_odom = PATH_RESOLUTION * current_index_;
        nav_info.odom_total = PATH_RESOLUTION * global_path_size;
        nav_info.odom_remain = nav_info.odom_total - old_odom;

        double all_time = 0.0;
        double curve_dis = 0.0;
        // 使用 route_mutex_ 保护 ori_route_ 的访问
        {
          std::lock_guard<std::mutex> lock(route_mutex_);
          for (const auto & curve : ori_route_.curves) {
            double max_speed = std::min(curve.limit.maxspeed, max_speed_param);
            double current_dis = PATH_RESOLUTION * curve.points.size();
            if (curve_dis < old_odom && (curve_dis + current_dis) > old_odom) {
              nav_info.time_duration = static_cast<uint32_t>(
                all_time + (old_odom - curve_dis) / max_speed) + 1;
            }
            all_time += current_dis / max_speed;
            curve_dis += current_dis;
          }
        }
        
        nav_info.time_total = static_cast<uint32_t>(all_time);
        if (nav_info.time_total < nav_info.time_duration) {
          nav_info.time_remain = 0;
        } else {
          nav_info.time_remain = nav_info.time_total - nav_info.time_duration;
        }
        
        uint8_t * info_p = reinterpret_cast<uint8_t *>(&nav_info);
        for (size_t i = 0; i < sizeof(InfoT); ++i) {
          nav_info_msgs.data.push_back(info_p[i]);
        }
        nav_info_pub_->publish(nav_info_msgs);
      }
    }
    
    rate.sleep();
  }
}

bool MoveBase::request_path(
  const geometry_msgs::msg::Pose & start,
  const MoveBaseAction::Goal & move_base_goal,
  sta_nav_msgs::msg::RoutePath & routepath,
  const std::shared_ptr<GoalHandleMoveBase> & goal_handle, et7_diagnostics::Work * diagnostic)
{
  if (just_rotate_) {
    RCLCPP_INFO(this->get_logger(), "just_rotate_");
    LOG(INFO) << "just_rotate_";
    routepath.curves.clear();
    sta_nav_msgs::msg::Curve curve_tmp;
    get_default_limit(curve_tmp);
    curve_tmp.limit.control_type = 0;
    
    double path_yaw = getYawFromQuaternion(start.orientation);
    curve_tmp.type = CURVE_TYPE_PRESET;
    curve_tmp.resolution = PATH_RESOLUTION;
    curve_tmp.endnode.orientation = just_rotate_orientation_;
    curve_tmp.endnode.limit.direct_fix = true;
    
    for (int i = 0; i < RESPAWN_PATH_POINT_COUNT; ++i) {
      geometry_msgs::msg::Point pt;
      pt.x = -(RESPAWN_PATH_POINT_COUNT - i) * PATH_RESOLUTION * std::cos(path_yaw) + start.position.x;
      pt.y = -(RESPAWN_PATH_POINT_COUNT - i) * PATH_RESOLUTION * std::sin(path_yaw) + start.position.y;
      curve_tmp.points.push_back(pt);
      curve_tmp.orientations.push_back(just_rotate_orientation_);
      curve_tmp.curs.push_back(0.0);
      curve_tmp.vels.push_back(0.1);
      curve_tmp.llanenum.push_back(0);
      curve_tmp.rlanenum.push_back(0);
      curve_tmp.lanewidth.push_back(0.0);
    }
    
    routepath.curves.push_back(curve_tmp);
    return reconfigure_path(routepath, diagnostic);
  }
  
  auto request = std::make_shared<sta_nav_srvs::srv::GetRoutePath::Request>();
  request->plantype = move_base_goal.actiontype;
  request->start = start;
  request->goal = move_base_goal.goal;
  
  RCLCPP_INFO(this->get_logger(), "request path. start(%f, %f) goal(%f, %f)",
              start.position.x, start.position.y,
              move_base_goal.goal.position.x, move_base_goal.goal.position.y);
  LOG(INFO) << "request path. start(" << (start.position.x) << ", " << (start.position.y) << ") goal(" << (move_base_goal.goal.position.x) << ", " << (move_base_goal.goal.position.y) << ")";
  
  int replantime = 1;
  rclcpp::Rate r(DEFAULT_PUBLISH_RATE_HZ);
  auto cancel_requested = [&]() {
    return isreset_ || (goal_handle && goal_handle->is_canceling());
  };
  
  while (rclcpp::ok() && !cancel_requested()) {
    mb_diag::phase(diagnostic, "REQUEST_PATH_ITERATION", mb_diag::local_seconds);
    if (move_base_goal.actiontype == ACTION_TYPE_ROUTE_PLAN || move_base_goal.actiontype == ACTION_TYPE_ROUTE_REPLAN) {
      RCLCPP_INFO(this->get_logger(), "request route path");
      LOG(INFO) << "request route path";
      
      if (!mb_diag::wait(diagnostic, "REQUEST_ROUTE_SERVICE", mb_diag::discovery_seconds, [&] { return route_path_client_->wait_for_service(std::chrono::seconds(SERVICE_WAIT_TIMEOUT_S)); })) {
        RCLCPP_INFO(this->get_logger(), "route path server is down");
        LOG(INFO) << "route path server is down";
        return false;
      }
      
      auto result_future = route_path_client_->async_send_request(request);
      if (mb_diag::wait(diagnostic, "REQUEST_RESPONSE", mb_diag::response_seconds, [&] { return result_future.wait_for(std::chrono::seconds(PLANNING_RESPONSE_TIMEOUT_S)); }) == std::future_status::ready) {
        if (cancel_requested()) {
          return false;
        }
        auto result = result_future.get();
        if (!result) {
          RCLCPP_ERROR(this->get_logger(), "route path service returned null result");
          LOG(ERROR) << "route path service returned null result";
          return false;
        }
        // 使用临时变量接收服务结果，避免覆写原始路径
        sta_nav_msgs::msg::RoutePath tmp_path = result->routepath;
        if (tmp_path.header.frame_id == "same_mode") {
          RCLCPP_INFO(this->get_logger(), "same mode");
          LOG(INFO) << "same mode";
          global_route_.header.frame_id = "same_mode";
          return false;
        }
        if (reconfigure_path(tmp_path, diagnostic)) {
          routepath = tmp_path;  // 仅在 reconfigure_path 成功后才更新原始路径
          return true;
        }
        return false;
      } else {
        // 服务调用超时，进入重试逻辑
        if (move_base_goal.actiontype == ACTION_TYPE_ROUTE_REPLAN) {
          RCLCPP_INFO(this->get_logger(), "replan failed, will start new plan");
          LOG(INFO) << "replan failed, will start new plan";
          request->plantype = ACTION_TYPE_ROUTE_PLAN;
          for (int i = 0; i < 20; ++i) {
            mb_diag::phase(diagnostic, "LEGAL_REPLAN_STOP_LOOP", mb_diag::loop_seconds);
            publish_zero_velocity("stop");
            if (cancel_requested()) {
              RCLCPP_INFO(this->get_logger(), "action preemptrequested, replan over");
              LOG(INFO) << "action preemptrequested, replan over";
              return false;
            }
            r.sleep();
          }
          continue;
        }

        if (replantime > plan_retry_time_) {
          break;
        }

        RCLCPP_INFO(this->get_logger(), "requestPath: route plan failed, try %d/%d",
                    replantime, plan_retry_time_);
        LOG(INFO) << "requestPath: route plan failed, try " << (replantime) << "/" << (plan_retry_time_);
        replantime++;
        for (int i = 0; i < 50; ++i) {
          mb_diag::phase(diagnostic, "LEGAL_PLAN_RETRY_LOOP", mb_diag::loop_seconds);
          if (cancel_requested()) {
            return false;
          }
          r.sleep();
        }
      }
    } else if (move_base_goal.actiontype == ACTION_TYPE_FREE_PLAN || move_base_goal.actiontype == ACTION_TYPE_FREE_REPLAN) {
      RCLCPP_INFO(this->get_logger(), "creat free path");
      LOG(INFO) << "creat free path";
      
      if (!mb_diag::wait(diagnostic, "REQUEST_FREE_SERVICE", mb_diag::discovery_seconds, [&] { return free_path_client_->wait_for_service(std::chrono::seconds(SERVICE_WAIT_TIMEOUT_S)); })) {
        RCLCPP_INFO(this->get_logger(), "free path server is down");
        LOG(INFO) << "free path server is down";
        return false;
      }
      
      auto result_future = free_path_client_->async_send_request(request);
      if (mb_diag::wait(diagnostic, "REQUEST_RESPONSE", mb_diag::response_seconds, [&] { return result_future.wait_for(std::chrono::seconds(PLANNING_RESPONSE_TIMEOUT_S)); }) == std::future_status::ready) {
        if (cancel_requested()) {
          return false;
        }
        auto result = result_future.get();
        if (!result) {
          RCLCPP_ERROR(this->get_logger(), "free path service returned null result");
          LOG(ERROR) << "free path service returned null result";
          return false;
        }
        routepath = result->routepath;
        return reconfigure_path(routepath, diagnostic);
      } else {
        if (replantime > plan_retry_time_) {
          break;
        }
        RCLCPP_INFO(this->get_logger(), "requestPath: free plan failed, try %d/%d",
                    replantime, plan_retry_time_);
        LOG(INFO) << "requestPath: free plan failed, try " << (replantime) << "/" << (plan_retry_time_);
        replantime++;
        for (int i = 0; i < 50; ++i) {
          mb_diag::phase(diagnostic, "LEGAL_PLAN_RETRY_LOOP", mb_diag::loop_seconds);
          if (cancel_requested()) {
            return false;
          }
          r.sleep();
        }
      }
    } else if (move_base_goal.actiontype == ACTION_TYPE_RESPAWN) {
      sta_nav_msgs::msg::RoutePath respawn_copy;
      {
        std::lock_guard<std::mutex> lock(route_mutex_);
        respawn_copy = respawn_route_;
      }
      if (respawn_copy.curves.size() < 2) {
        RCLCPP_INFO(this->get_logger(), "respawn wrong curves: %zu", respawn_copy.curves.size());
        LOG(INFO) << "respawn wrong curves: " << (respawn_copy.curves.size());
        return false;
      }
      action_mode_ = 1;
      RCLCPP_INFO(this->get_logger(), "respawn path curves: %zu", respawn_copy.curves.size());
      LOG(INFO) << "respawn path curves: " << (respawn_copy.curves.size());
      routepath = respawn_copy;
      routepath.curves.clear();
      current_respawn_curve_ = respawn_copy.curves[0];
      for (size_t i = 1; i < respawn_copy.curves.size(); ++i) {
        routepath.curves.push_back(respawn_copy.curves[i]);
      }
      return reconfigure_path(routepath, diagnostic);
    } else {
      return false;
    }
  }
  
  return false;
}

bool MoveBase::controlpath2routepath(
  const sta_nav_msgs::msg::ControlPath & controlpath,
  sta_nav_msgs::msg::RoutePath & routepath)
{
  if (controlpath.path.empty()) {
    return false;
  }
  
  sta_nav_msgs::msg::Curve curve;
  get_default_limit(curve);
  curve.startnode.point = controlpath.start.position;
  curve.startnode.orientation = controlpath.start.orientation;
  curve.endnode.point = controlpath.goal.position;
  curve.endnode.orientation = controlpath.goal.orientation;
  curve.limit.plan_type = 1;
  curve.limit.control_type = 0;
  curve.type = CURVE_TYPE_PRESET;
  
  routepath.curves.clear();
  routepath.curves.push_back(curve);
  
  routepath.header = controlpath.header;
  routepath.start = controlpath.start;
  routepath.goal = controlpath.goal;
  
  size_t npoint = controlpath.path.size();
  if (controlpath.curs.size() < npoint || controlpath.vels.size() < npoint) {
    RCLCPP_ERROR(this->get_logger(),
                 "controlpath size mismatch: path=%zu curs=%zu vels=%zu",
                 npoint, controlpath.curs.size(), controlpath.vels.size());
    LOG(ERROR) << "controlpath size mismatch: path=" << (npoint) << " curs=" << (controlpath.curs.size()) << " vels=" << (controlpath.vels.size());
    return false;
  }

  RCLCPP_INFO(this->get_logger(), "follow path. start(%f %f) goal(%f %f)",
              controlpath.path[0].position.x, controlpath.path[0].position.y,
              controlpath.path[npoint - 1].position.x, controlpath.path[npoint - 1].position.y);
  LOG(INFO) << "follow path. start(" << (controlpath.path[0].position.x) << " " << (controlpath.path[0].position.y) << ") goal(" << (controlpath.path[npoint - 1].position.x) << " " << (controlpath.path[npoint - 1].position.y) << ")";

  for (size_t i = 0; i < npoint; ++i) {
    routepath.curves[0].points.push_back(controlpath.path[i].position);
    routepath.curves[0].orientations.push_back(controlpath.path[i].orientation);
    routepath.curves[0].curs.push_back(controlpath.curs[i]);
    routepath.curves[0].vels.push_back(controlpath.vels[i]);
    routepath.curves[0].llanenum.push_back(0);
    routepath.curves[0].rlanenum.push_back(0);
    routepath.curves[0].lanewidth.push_back(0.0);
  }
  
  ori_route_ = routepath;
  publish_global_path(routepath);
  return true;
}

// ---- execute_cb 子函数 ----

void MoveBase::finish_canceled_goal(ExecuteContext & ctx, const char * reason, et7_diagnostics::Work * diagnostic)
{
  mb_diag::phase(diagnostic, "CANCEL_LOCAL_PROCESSING", mb_diag::local_seconds);
  send_action_result(false);
  RCLCPP_INFO(this->get_logger(), "%s", reason);
  LOG(INFO) << (reason);
  reset_state();
  // ctx.feedback.statecode = 23;
  // ctx.goal_handle->publish_feedback(std::make_shared<MoveBaseAction::Feedback>(ctx.feedback));
  if (ctx.goal_handle->is_canceling()) {
    // Complete the ROS action cancellation; physical stop is verified separately.
    ctx.goal_handle->canceled(std::make_shared<MoveBaseAction::Result>());
  } else {
    ctx.goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
  }

  // 获取当前实际位姿，用于填充取消消息
  geometry_msgs::msg::PoseStamped current_pose;
  if (get_robot_pose(current_pose, diagnostic)) {
    ctx.robot_pose = current_pose;
  }

  ld_decider_msgs::msg::PlanningInput planning_input;
  planning_input.header.stamp = this->now();
  planning_input.robot_pose = ctx.robot_pose.pose;
  planning_input.user_task_type.type = ld_decider_msgs::msg::UserTaskType::CANCEL;
  RCLCPP_INFO(this->get_logger(), "user task type: %d", planning_input.user_task_type.type);
  LOG(INFO) << "#user task type: " << static_cast<int>(planning_input.user_task_type.type);
  ld_decider_msgs::msg::DeciderOutput decider_output;
  decider_output.header.stamp = this->now();
  decider_output.robot_pose = ctx.robot_pose.pose;
  decider_output_pub_->publish(decider_output);
  planning_input_pub_->publish(planning_input);
}

ExecAction MoveBase::check_interrupts(ExecuteContext & ctx, et7_diagnostics::Work & diagnostic)
{
  if (!get_robot_pose(ctx.robot_pose, &diagnostic)) {
    RCLCPP_INFO(this->get_logger(), "can not getRobotPose");
    LOG(INFO) << "can not getRobotPose";
    publish_zero_velocity("no_pose");
    mb_diag::phase(&diagnostic, "LEGAL_TF_UNAVAILABLE_LOOP", mb_diag::loop_seconds);
    return ExecAction::SKIP_CYCLE;
  }

  ctx.feedback.base_position = ctx.robot_pose.pose;
  global_pose_x_ = ctx.robot_pose.pose.position.x;
  global_pose_y_ = ctx.robot_pose.pose.position.y;

  if (haldle_goal_reached_) {
    send_action_result(true);
    RCLCPP_INFO(this->get_logger(), "haldle_goal_reached");
    LOG(INFO) << "haldle_goal_reached";
    reset_state();
    auto result = std::make_shared<MoveBaseAction::Result>();
    result->finsh = true;
    ctx.goal_handle->succeed(result);
    return ExecAction::EXIT_FUNC;
  }

  if (isreset_) {
    finish_canceled_goal(ctx, "reset navigation", &diagnostic);
    return ExecAction::EXIT_FUNC;
  }

  if (ctx.goal_handle->is_canceling()) {
    finish_canceled_goal(ctx, "action break, goal canceled", &diagnostic);
    return ExecAction::EXIT_FUNC;
  }

  if (up_obs_control_) {
    publish_zero_velocity("obs");
    mb_diag::phase(&diagnostic, "LEGAL_UPSTREAM_OBSTACLE_LOOP", mb_diag::loop_seconds);
    return ExecAction::SKIP_CYCLE;
  }

  if (nav_pause_signal_) {
    publish_zero_velocity("nav_pause");
    mb_diag::phase(&diagnostic, "LEGAL_NAV_PAUSE_LOOP", mb_diag::loop_seconds);
    return ExecAction::SKIP_CYCLE;
  }

  return ExecAction::PROCEED;
}

bool MoveBase::plan_global_path(ExecuteContext & ctx, et7_diagnostics::Work & diagnostic)
{
  ctx.feedback.statecode = 2;
  ctx.goal_handle->publish_feedback(std::make_shared<MoveBaseAction::Feedback>(ctx.feedback));

  RCLCPP_INFO(this->get_logger(), "%f %f %f %f",
              ctx.robot_pose.pose.position.x, ctx.robot_pose.pose.position.y,
              ctx.new_goal.goal.position.x, ctx.new_goal.goal.position.y);
  LOG(INFO) << (ctx.robot_pose.pose.position.x) << " " << (ctx.robot_pose.pose.position.y) << " " << (ctx.new_goal.goal.position.x) << " " << (ctx.new_goal.goal.position.y);

  double goal2start = std::hypot(
    ctx.robot_pose.pose.position.x - ctx.new_goal.goal.position.x,
    ctx.robot_pose.pose.position.y - ctx.new_goal.goal.position.y);

  if (goal2start < std::fabs(goal_dis_check_)) {
    just_rotate_ = false;
    for (size_t i = 0; i < nav_graph_.nodes.size(); ++i) {
      double dis = std::fabs(ctx.new_goal.goal.position.x - nav_graph_.nodes[i].point.x) +
                   std::fabs(ctx.new_goal.goal.position.y - nav_graph_.nodes[i].point.y);
      if (dis < GOAL_PROXIMITY_THRESHOLD && nav_graph_.nodes[i].limit.direct_fix) {
        just_rotate_orientation_ = nav_graph_.nodes[i].orientation;
        just_rotate_ = true;
        RCLCPP_INFO(this->get_logger(), "goal is close to start, just rotate");
        LOG(INFO) << "goal is close to start, just rotate";
      }
    }

    if (!just_rotate_) {
      send_action_result(true);
      reset_state();
      RCLCPP_INFO(this->get_logger(), "goal is close to start, do not need move. dis: %f", goal2start);
      LOG(INFO) << "goal is close to start, do not need move. dis: " << (goal2start);
      auto result = std::make_shared<MoveBaseAction::Result>();
      result->finsh = true;
      ctx.goal_handle->succeed(result);
      return false;
    }
  }

  ctx.updateglobalplan = false;

  RCLCPP_INFO(this->get_logger(), "new_goal.actiontype: %d", ctx.new_goal.actiontype);
  LOG(INFO) << "new_goal.actiontype: " << static_cast<int>(ctx.new_goal.actiontype);

  if (ctx.new_goal.actiontype == ACTION_TYPE_ROUTE_PLAN || ctx.new_goal.actiontype == ACTION_TYPE_ROUTE_REPLAN ||
      ctx.new_goal.actiontype == ACTION_TYPE_FREE_PLAN || ctx.new_goal.actiontype == ACTION_TYPE_FREE_REPLAN ||
      ctx.new_goal.actiontype == ACTION_TYPE_RESPAWN) {
    if (request_path(ctx.robot_pose.pose, ctx.new_goal, ctx.global_path, ctx.goal_handle, &diagnostic)) {
      ctx.curvenum = static_cast<int>(ctx.global_path.curves.size());
    } else {
      if (ctx.goal_handle->is_canceling() || isreset_) {
        finish_canceled_goal(ctx, "plan interrupted", &diagnostic);
        return false;
      }
      if (global_route_.header.frame_id == "same_mode") {
        send_action_result(true);
        reset_state();
        RCLCPP_INFO(this->get_logger(), "same_mode, do not need move");
        LOG(INFO) << "same_mode, do not need move";
        auto result = std::make_shared<MoveBaseAction::Result>();
        result->finsh = true;
        ctx.goal_handle->succeed(result);
        return false;
      }
      // 重规划失败时保持原有任务，不 abort action
      if (ctx.new_goal.actiontype == ACTION_TYPE_ROUTE_REPLAN) {
        RCLCPP_WARN(this->get_logger(), "replan failed, keep original task and path");
        LOG(WARNING) << "replan failed, keep original task and path";
        ctx.new_goal.actiontype = ACTION_TYPE_ROUTE_PLAN;
        ctx.updateglobalplan = false;
        wait_count_ = -1;
        // Keep the executing curve and its actual delivery state with the old path.
        return true;
      }
      send_action_result(false);
      RCLCPP_INFO(this->get_logger(), "plan failed");
      LOG(INFO) << "plan failed";
      reset_state();
      ctx.feedback.statecode = 21;
      ctx.goal_handle->publish_feedback(std::make_shared<MoveBaseAction::Feedback>(ctx.feedback));
      ctx.goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
      return false;
    }
  } else if (ctx.new_goal.actiontype == ACTION_TYPE_FOLLOW_PATH) {
    RCLCPP_INFO(this->get_logger(), "follow path %zu", ctx.new_goal.followpath.path.size());
    LOG(INFO) << "follow path " << (ctx.new_goal.followpath.path.size());
    ctx.curvenum = 1;
    controlpath2routepath(ctx.new_goal.followpath, ctx.global_path);
  } else if (ctx.new_goal.actiontype == ACTION_TYPE_EXTERNAL_PATH) {
    RCLCPP_INFO(this->get_logger(), "follow multy point path");
    LOG(INFO) << "follow multy point path";
    if (request_unstop_path(ctx.robot_pose.pose, ctx.new_goal.followpath.path, ctx.global_path, &diagnostic)) {
      ctx.curvenum = static_cast<int>(ctx.global_path.curves.size());
    } else {
      RCLCPP_INFO(this->get_logger(), "plan failed");
      LOG(INFO) << "plan failed";
      send_action_result(false);
      reset_state();
      ctx.feedback.statecode = 21;
      ctx.goal_handle->publish_feedback(std::make_shared<MoveBaseAction::Feedback>(ctx.feedback));
      ctx.goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
      return false;
    }
  } else {
    RCLCPP_INFO(this->get_logger(), "wrong action type");
    LOG(INFO) << "wrong action type";
    ctx.feedback.statecode = 3;
    ctx.goal_handle->publish_feedback(std::make_shared<MoveBaseAction::Feedback>(ctx.feedback));
    ctx.goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
    return false;
  }

  // Commit execution state only after a replacement path has been accepted.
  ctx.updatelocalplan = false;
  ctx.setcontrolplan = true;
  currentcurve_ = 0;
  lastcurve_ = -1;  // The new first curve must be delivered to local_planner.
  isobs_ = false;
  wait_count_ = -1;
  ctx.feedback.statecode = 4;
  ctx.goal_handle->publish_feedback(std::make_shared<MoveBaseAction::Feedback>(ctx.feedback));
  return true;
}

bool MoveBase::update_local_plan(ExecuteContext & ctx, et7_diagnostics::Work & diagnostic)
{
  RCLCPP_INFO(this->get_logger(), "updatelocalplan start");
  LOG(INFO) << "updatelocalplan start";
  ctx.updatelocalplan = false;
  ctx.setcontrolplan = true;

  MoveBaseAction::Goal tmpgoal = ctx.new_goal;
  sta_nav_msgs::msg::RoutePath tmp_path;
  tmpgoal.actiontype = ACTION_TYPE_FREE_REPLAN;
  tmpgoal.goal = ctx.local_goal;

  if (request_path(ctx.robot_pose.pose, tmpgoal, tmp_path, ctx.goal_handle, &diagnostic)) {
    ctx.global_path.curves[currentcurve_] = tmp_path.curves[0];
  } else {
    if (ctx.goal_handle->is_canceling() || isreset_) {
      finish_canceled_goal(ctx, "local replan interrupted", &diagnostic);
      return false;
    }
    RCLCPP_INFO(this->get_logger(), "updatelocalplan failed");
    LOG(INFO) << "updatelocalplan failed";
    ctx.goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
    return false;
  }

  RCLCPP_INFO(this->get_logger(), "updatelocalplan end");
  LOG(INFO) << "updatelocalplan end";
  return true;
}

ExecAction MoveBase::setup_control_plan(ExecuteContext & ctx)
{
  if (check_wait(ctx.robot_pose.pose.position.x, ctx.robot_pose.pose.position.y) ||
      check_locate_wait(ctx.robot_pose.pose.position.x, ctx.robot_pose.pose.position.y) ||
      check_cross_wait(ctx.robot_pose.pose.position.x, ctx.robot_pose.pose.position.y)) {
    return ExecAction::SKIP_CYCLE;
  }

  size_t path_size = ctx.global_path.curves[currentcurve_].points.size();
  RCLCPP_INFO(this->get_logger(), "setcontrolplan, start control, path %d/%d %zu points",
              currentcurve_ + 1, ctx.curvenum, path_size);
  LOG(INFO) << "setcontrolplan, start control, path " << (currentcurve_ + 1) << "/" << (ctx.curvenum) << " " << (path_size) << " points";

  for (size_t i = 0; i < PATH_DEBUG_PREVIEW_COUNT && i + 1 < path_size; ++i) {
    RCLCPP_INFO(this->get_logger(), "control path#%zu: %f, %f",
                i, ctx.global_path.curves[currentcurve_].points[i].x,
                ctx.global_path.curves[currentcurve_].points[i].y);
    LOG(INFO) << "control path#" << (i) << ": " << (ctx.global_path.curves[currentcurve_].points[i].x) << ", " << (ctx.global_path.curves[currentcurve_].points[i].y);
  }

  for (int i = static_cast<int>(path_size) - PATH_DEBUG_PREVIEW_COUNT; i < static_cast<int>(path_size); ++i) {
    if (i < 0) continue;
    RCLCPP_INFO(this->get_logger(), "control path#%d: %f, %f",
                i, ctx.global_path.curves[currentcurve_].points[i].x,
                ctx.global_path.curves[currentcurve_].points[i].y);
    LOG(INFO) << "control path#" << (i) << ": " << (ctx.global_path.curves[currentcurve_].points[i].x) << ", " << (ctx.global_path.curves[currentcurve_].points[i].y);
  }

  ctx.feedback.statecode = 5;
  ctx.goal_handle->publish_feedback(std::make_shared<MoveBaseAction::Feedback>(ctx.feedback));
  ctx.setcontrolplan = false;

  ctx.control_type = static_cast<int>(ctx.global_path.curves[currentcurve_].limit.control_type);
  RCLCPP_INFO(this->get_logger(), "control_type: %d", ctx.control_type);
  LOG(INFO) << "control_type: " << (ctx.control_type);

  RCLCPP_INFO(this->get_logger(), "point: %zu curve: %zu speed: %zu",
              ctx.global_path.curves[currentcurve_].points.size(),
              ctx.global_path.curves[currentcurve_].curs.size(),
              ctx.global_path.curves[currentcurve_].vels.size());
  LOG(INFO) << "point: " << (ctx.global_path.curves[currentcurve_].points.size()) << " curve: " << (ctx.global_path.curves[currentcurve_].curs.size()) << " speed: " << (ctx.global_path.curves[currentcurve_].vels.size());

  bool control_set_ok = false;

  if (ctx.control_type == CONTROL_TYPE_AUTO_PURSUIT) {
    // SetPlan 服务调用已屏蔽，改为通过 PlanningInput.curve 传递路径数据
    // auto set_plan_request = std::make_shared<ld_decider_msgs::srv::SetPlan::Request>();
    // set_plan_request->curve = ctx.global_path.curves[currentcurve_];
    // if (action_mode_ == 1 && currentcurve_ == 0) {
    //   RCLCPP_INFO(this->get_logger(), "set respawn curve");
    //   set_plan_request->curve = current_respawn_curve_;
    // }
    // if (set_plan_client_->wait_for_service(std::chrono::seconds(SET_PLAN_WAIT_TIMEOUT_S))) {
    //   auto future = set_plan_client_->async_send_request(set_plan_request);
    //   if (future.wait_for(std::chrono::seconds(SET_PLAN_RESPONSE_TIMEOUT_S)) == std::future_status::ready) {
    //     control_set_ok = future.get()->success;
    //   } else {
    //     RCLCPP_ERROR(this->get_logger(), "set_plan service call timeout");
    //   }
    // } else {
    //   RCLCPP_ERROR(this->get_logger(), "set_plan service not available");
    // }
    control_set_ok = true;  // 路径将通过 PlanningInput.curve 在控制循环中传递
    RCLCPP_INFO(this->get_logger(), "setPlan via PlanningInput.curve (service disabled)");
    LOG(INFO) << "setPlan via PlanningInput.curve (service disabled)";
  } else if (ctx.control_type == CONTROL_TYPE_PURE_PURSUIT || ctx.control_type == CONTROL_TYPE_TRAJECTORY || ctx.control_type == CONTROL_TYPE_MPC) {
    RCLCPP_ERROR(this->get_logger(), "control_type %d is not implemented, aborting", ctx.control_type);
    LOG(ERROR) << "control_type " << (ctx.control_type) << " is not implemented, aborting";
  } else {
    RCLCPP_ERROR(this->get_logger(), "unknown control_type %d, aborting", ctx.control_type);
    LOG(ERROR) << "unknown control_type " << (ctx.control_type) << ", aborting";
  }

  if (!control_set_ok) {
    RCLCPP_INFO(this->get_logger(), "setPlan failed");
    LOG(INFO) << "setPlan failed";
    ctx.goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
    return ExecAction::EXIT_FUNC;
  }

  if (check_time_wait(ctx.robot_pose.pose.position.x, ctx.robot_pose.pose.position.y)) {
    ctx.need_delay_time = true;
    ctx.delay_time = wait_point_time_;
    ctx.delay_start_time = this->now();
    RCLCPP_INFO(this->get_logger(), "wait for %f seconds to go", wait_point_time_);
    LOG(INFO) << "wait for " << (wait_point_time_) << " seconds to go";
    return ExecAction::SKIP_CYCLE;
  }

  return ExecAction::PROCEED;
}

void MoveBase::run_control_cycle(ExecuteContext & ctx)
{
  // The original 500 ms deadline bounds only the PlanningResult wait below,
  // not this whole cycle (which also runs decider and other processing).
  et7_diagnostics::Work diagnostic_work(module_diagnostics_, "move_base", "CONTROL_CYCLE", 0.0, true, mb_diag::cycle_seconds);
  const auto observation_stamp = []() noexcept {
    return static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(
      std::chrono::steady_clock::now().time_since_epoch()).count());
  };
  CycleStageTiming cycle_timing(observation_stamp());
  auto observe_stage = [&](CycleStageTiming::Stage stage) noexcept {
    cycle_timing.mark(stage, observation_stamp());
    diagnostic_work.observe([&] { diagnostic_work.phase(CycleStageTiming::names[stage], 0.0); });
  };
  auto finish_cycle = [&](const char * health, const char * result,
      const char * space = "", const char * code = "", const char * reason = "",
      bool output = false, const char * condition = "") noexcept {
    cycle_timing.finish(observation_stamp());
    diagnostic_work.observe([&] {
      et7_diagnostics::Evidence evidence{
        {"original_error_code", std::to_string(static_cast<int>(ctx.error_code))},
        {"request_pairing", "NOT_PROVEN_OR_CHANGED"},
        {"cycle_stage_timing_valid", cycle_timing.valid() ? "true" : "false"},
        {"cycle_stage_observed_total_ns", std::to_string(cycle_timing.total())},
        {"cycle_stage_timing_scope", "Observed wall segments include diagnostic phase calls, logs and unlocks; not pure algorithm time. Sum excludes Work construction and final evidence serialization. Generic last_stage_duration_ns is final completion tail; whole call remains last_work_duration_ns."}};
      for (std::size_t i = 0; i < CycleStageTiming::COUNT; ++i) {
        evidence.emplace_back(std::string("cycle_stage_ns/") + CycleStageTiming::names[i],
                              std::to_string(cycle_timing.elapsed()[i]));
      }
      // Keep the original completed-phase cache key and whole-call duration.
      // These segments include observation overhead, logs and lock release;
      // WAIT_PLANNING_RESULT is not the pure wait_for duration. Resetting the
      // phase makes generic last_stage_duration_ns only the completion tail.
      // Whole-call duration is unchanged; no segment is a timeout budget.
      diagnostic_work.phase("CONTROL_CYCLE", 0.0);
      diagnostic_work.complete(cycle_timing.valid() ? health : "UNKNOWN", result,
        space, code, reason, evidence, output, condition);
    });
  };
  ctx.compute_velocity_command = false;
  ctx.setlimitok = false;
  ctx.error_code = ErrorCode::ERROR_NONE;
  bool goal_reach = true;

  if (ctx.control_type == CONTROL_TYPE_PURE_PURSUIT || ctx.control_type == CONTROL_TYPE_TRAJECTORY || ctx.control_type == CONTROL_TYPE_MPC) {
    RCLCPP_WARN_ONCE(this->get_logger(), "isGoalReached not implemented for control_type %d, defaulting to true", ctx.control_type);
    LOG_FIRST_N(WARNING, 1) << "isGoalReached not implemented for control_type " << (ctx.control_type) << ", defaulting to true";
  }

  if (!get_limit(ctx.robot_pose.pose.position.x, ctx.robot_pose.pose.position.y, ctx.c_limit)) {
    RCLCPP_INFO(this->get_logger(), "move_base:use old limit");
    LOG(INFO) << "move_base:use old limit";
    RCLCPP_INFO(this->get_logger(), "curve: %d/%zu", ori_curve_index_.load(), ori_route_.curves.size());
    LOG(INFO) << "curve: " << (ori_curve_index_.load()) << "/" << (ori_route_.curves.size());
    for (size_t i = 0; i < ori_route_.curves.size(); ++i) {
      RCLCPP_INFO(this->get_logger(), "%zu curve: %s", i,
                  ori_route_.curves[i].id.c_str());
      LOG(INFO) << (i) << " curve: " << (ori_route_.curves[i].id);
    }
  }

  nav_limit_pub_->publish(ctx.c_limit);

  if (ctx.control_type != CONTROL_TYPE_AUTO_PURSUIT) {
    finish_cycle("UNKNOWN", "UNIMPLEMENTED_CONTROL_TYPE");
    return;
  }

  compute_time_.header.stamp = this->now();
  compute_time_pub_->publish(compute_time_);

  geometry_msgs::msg::Pose vehicle_pose = ctx.robot_pose.pose;

  // 阶段1: 发布 PlanningInput 给 LocalPlannerNode
  {
    ld_decider_msgs::msg::PlanningInput planning_input;
    planning_input.header.stamp = this->now();
    planning_input.nav_limit = ctx.c_limit;
    planning_input.robot_pose = vehicle_pose;
    planning_input.is_narrow_channel = false;
    sta_common_msgs::msg::NavLimit scene_limit;
    if (get_limit(vehicle_pose.position.x, vehicle_pose.position.y, scene_limit)) {
      for (const auto & kv : scene_limit.other) {
        if (kv.key == "scene" && kv.value == "narrow") {
          planning_input.is_narrow_channel = true;
        }
      }
    }
    // local_decision 窄通道场景识别结果覆盖
    // SCENE_NARROW_PASSAGE = 2
    if (local_decision_bridge_enabled_ && ld_result_ready_.load()) {
      std::lock_guard<std::mutex> ld_lock(ld_mutex_);
      if (latest_ld_frame_.scene_recognition.primary_scene == 2) {
        planning_input.is_narrow_channel = true;
      }
    }
    // 携带当前curve数据，供local_planner回放/重设路径使用
    if (currentcurve_ < ctx.global_path.curves.size()) {
      if (currentcurve_ != lastcurve_) {
        planning_input.has_curve = true;
        planning_input.curve = ctx.global_path.curves[currentcurve_];
        lastcurve_.store(currentcurve_.load());
      } else {
        planning_input.has_curve = false;
      }
    } else {
      planning_input.has_curve = false;
    }
    {
      observe_stage(CycleStageTiming::RESET_RESULT_LOCK);
      std::lock_guard<std::mutex> lock(planning_mutex_);
      planning_result_ready_ = false;
    }
    observe_stage(CycleStageTiming::PUBLISH_INPUT);

    if (ispause_) {
      planning_input.user_task_type.type = ld_decider_msgs::msg::UserTaskType::PAUSE;
    } else {
      planning_input.user_task_type.type = ld_decider_msgs::msg::UserTaskType::NORMAL;
    }
    planning_input_pub_->publish(planning_input);
    RCLCPP_INFO(this->get_logger(), "move_base:published PlanningInput (has_curve=%d)", planning_input.has_curve);
    LOG(INFO) << "move_base:published PlanningInput (has_curve=" << (planning_input.has_curve) << ")";
  }

  // 等待 PlanningResult
  bool planning_ok = false;
  {
    observe_stage(CycleStageTiming::WAIT_RESULT_LOCK);
    std::unique_lock<std::mutex> lock(planning_mutex_);
    observe_stage(CycleStageTiming::WAIT_RESULT);
    if (!planning_cv_.wait_for(lock, std::chrono::milliseconds(500),
        [this]{ return planning_result_ready_; })) {
      RCLCPP_WARN(this->get_logger(), "move_base:Timeout waiting for PlanningResult");
      LOG(WARNING) << "move_base:Timeout waiting for PlanningResult";
    } else {
      planning_ok = true;
    }
  }

  observe_stage(CycleStageTiming::CONSUME_GOAL);
  if (!planning_ok) {
    RCLCPP_ERROR(this->get_logger(), "move_base:PlanningResult timeout, skip this cycle");
    LOG(ERROR) << "move_base:PlanningResult timeout, skip this cycle";
    ctx.error_code = ErrorCode::ERROR_PLANNING_TIMEOUT;
    compute_time_.header.stamp = this->now();
    compute_time_pub_->publish(compute_time_);
    finish_cycle("DEGRADED", "DEPENDENCY_TIMEOUT", "MB", "9",
      "原PlanningResult等待500ms超时；心跳不证明计算进展", false, "planning_response");
    return;
  }

  RCLCPP_INFO(this->get_logger(), "move_base:received PlanningResult");
  LOG(INFO) << "move_base:received PlanningResult";

  {
    observe_stage(CycleStageTiming::READ_GOAL_LOCK);
    std::lock_guard<std::mutex> lock(planning_mutex_);
    observe_stage(CycleStageTiming::CONSUME_GOAL);
    goal_reach = latest_planning_result_.goal_reached;
  }

  // 短路段也视为到达
  size_t current_curve_point = ctx.global_path.curves[currentcurve_].points.size();
  if (current_curve_point < MIN_CURVE_POINTS) {
    RCLCPP_INFO(this->get_logger(), "currentcurve_ is too short, will run next curve");
    LOG(INFO) << "currentcurve_ is too short, will run next curve";
    goal_reach = true;
  }

  if (control_mode_ == 0) {  // 手动模式
    double goal2start = std::hypot(
      ctx.robot_pose.pose.position.x - ctx.local_goal.position.x,
      ctx.robot_pose.pose.position.y - ctx.local_goal.position.y);
    if (goal2start < MANUAL_MODE_GOAL_DISTANCE && currentcurve_ + 1 < ctx.curvenum) {
      goal_reach = true;
      RCLCPP_INFO(this->get_logger(), "handle mode. close to local goal");
      LOG(INFO) << "handle mode. close to local goal";
    }
  }

  if (goal_reach) {
    RCLCPP_INFO(this->get_logger(), "localcurve end. currentcurve_ %d, curvenum %d",
                currentcurve_ + 1, ctx.curvenum);
    LOG(INFO) << "localcurve end. currentcurve_ " << (currentcurve_ + 1) << ", curvenum " << (ctx.curvenum);

    if (currentcurve_ + 1 < ctx.curvenum) {
      ori_route_index_++;
      currentcurve_++;
      ctx.setcontrolplan = true;
      traffic_run_ = false;
      locate_run_ = false;
      cross_run_ = false;
      locate_reached_ = true;

      LOG(INFO) << "Switching to next curve: " << (currentcurve_ + 1);
    } else {
      RCLCPP_INFO(this->get_logger(), "action over");
      LOG(INFO) << "action over";
      send_action_result(true);
      reset_state();
      auto result = std::make_shared<MoveBaseAction::Result>();
      result->finsh = true;
      ctx.goal_handle->succeed(result);
      // 设置 error_code 为特殊值让调用方知道需要 return
      ctx.error_code = ErrorCode::ERROR_ACTION_OVER;
    }
    finish_cycle("OK", "STAGE_OR_TASK_FINISHED", "", "", "", false, "planning_response");
    return;
  }

  // 用 PlanningResult 喂给 Decider
  ctx.setlimitok = true;
  bool is_bypass_status = false;
  std::vector<geometry_msgs::msg::PoseStamped> local_plan_path;
  int plan_status = 0;
  double plan_speed = 0.0;
  int vehicle_point_index = 0;
  int obstacle_index = 0;
  double obstacle_distance = 0.0;
  move_base_diagnostics::PlanningInputEvidence diagnostic_planning_input;
  {
    observe_stage(CycleStageTiming::READ_RESULT_LOCK);
    std::lock_guard<std::mutex> lock(planning_mutex_);
    observe_stage(CycleStageTiming::CONSUME_RESULT);
    ctx.error_code = static_cast<ErrorCode>(latest_planning_result_.error_code);
    // compute_velocity_command 的赋值依赖 compute_result_valid
    if (latest_planning_result_.compute_result_valid) {
      ctx.compute_velocity_command = latest_planning_result_.compute_success;
    } else {
      ctx.compute_velocity_command = false;
    }
    is_bypass_status = latest_planning_result_.is_bypass;
    local_plan_path = latest_planning_result_.local_path.poses;
    plan_status = latest_planning_result_.plan_status;
    plan_speed = latest_planning_result_.plan_speed;
    vehicle_point_index = latest_planning_result_.vehicle_point_index;
    obstacle_index = latest_planning_result_.obstacle_index;
    obstacle_distance = latest_planning_result_.obstacle_distance;
    diagnostic_work.observe([&] {
      diagnostic_planning_input.header = latest_planning_result_.header;
      diagnostic_planning_input.path_header = latest_planning_result_.local_path.header;
      diagnostic_planning_input.compute_sequence = latest_planning_result_.compute_sequence;
      diagnostic_planning_input.result_stage = latest_planning_result_.result_stage;
      diagnostic_planning_input.captured = true;
    });
  }

  // 发布 local_decision 全部输入（vehicle_state, global_path, planner_status）
  // 必须在 decider_lock 之外调用，避免与 convert_to_planner_status_msg 内部的 decider_mutex_ 死锁
  publish_local_decision_input(ctx);

  {
    observe_stage(CycleStageTiming::WAIT_DECIDER_LOCK);
    std::lock_guard<std::mutex> decider_lock(decider_mutex_);
    observe_stage(CycleStageTiming::PREPARE_DECIDER);
    g_scene_decider.SetCurrentPose(vehicle_pose); // 当前位姿
    g_scene_decider.SetGlobalPath(global_route_); // 全局路径
    const int diagnostic_curve_index = static_cast<int>(currentcurve_);
    g_scene_decider.SetCurrentCurveId(diagnostic_curve_index); //当前 curve id
    g_scene_decider.SetLocalPlanObstacleInfo(
      is_bypass_status, vehicle_point_index, obstacle_index, obstacle_distance); // 绕障状态和障碍物信息
    g_scene_decider.SetLocalPlanPath(local_plan_path); // 局部路径
    g_scene_decider.SetLocalPlanStatus(plan_status, plan_speed); // 局部路径状态和建议速度
    const double diagnostic_static_distance = static_obs_distance_;
    g_scene_decider.SetStaticObsDistance(diagnostic_static_distance); // 静态障碍物距离

    bool is_intersection = update_intersection_scene_status(vehicle_pose, junction_check_area_);
    bool is_narrow_channel = false;
    bool is_platform_scene = false;
    sta_common_msgs::msg::NavLimit scene_limit;
    if (get_limit(vehicle_pose.position.x, vehicle_pose.position.y, scene_limit)) {
      for (const auto & kv : scene_limit.other) {
        if (kv.key == "scene" && kv.value == "narrow") {
          is_narrow_channel = true;
        }
        if (kv.key == "scene" && kv.value == "platform") {
          is_platform_scene = true;
        }
      }
    }
    g_scene_decider.SetIntersectionStatus(is_intersection); // 路口状态
    g_scene_decider.SetNarrowStatus(is_narrow_channel); // 是否窄道
    g_scene_decider.SetPlatformStatus(is_platform_scene); // 是否平台场景

    RCLCPP_INFO(this->get_logger(), "move_base:setDeciderInput from PlanningResult");
    LOG(INFO) << "move_base:setDeciderInput from PlanningResult";
    observe_stage(CycleStageTiming::DECIDER_CALL);
    et7_diagnostics::Work decider_work(module_diagnostics_, "decider", "SCENE_DECIDER", 0.5);
    et7_diagnostics::Evidence diagnostic_decider_input;
    decider_work.observe([&] {
      diagnostic_decider_input = move_base_diagnostics::observeDeciderInputs(decider_work,
        {vehicle_pose, global_route_, diagnostic_curve_index, local_plan_path,
         plan_status, vehicle_point_index, obstacle_index, obstacle_distance,
         diagnostic_static_distance, is_bypass_status, is_intersection,
         is_narrow_channel, is_platform_scene, global_frame_},
        diagnostic_planning_input, this->get_clock());
    });
    DecisionOutput decision_output = g_scene_decider.SceneDeciderProcess(); // 获取决策器处理结果
    observe_stage(CycleStageTiming::PUBLISH_OUTPUT);
    decider_work.observe([&] {
      const bool valid = std::isfinite(decision_output.target_point_x) &&
        std::isfinite(decision_output.target_point_y) && std::isfinite(decision_output.target_speed);
      diagnostic_decider_input.emplace_back("target_speed", std::to_string(decision_output.target_speed));
      diagnostic_decider_input.emplace_back("emergency_brake", decision_output.emergency_brake ? "true" : "false");
      decider_work.complete(valid ? "OK" : "FAULT", "RETURNED", "DECIDER",
        valid ? "" : "NON_FINITE_OUTPUT", valid ? "" : "实际决策输出非有限；未修改原输出",
        diagnostic_decider_input, true, "finite_output");
    });
    RCLCPP_INFO(this->get_logger(), "move_base:SceneDeciderProcess");
    LOG(INFO) << "move_base:SceneDeciderProcess";

    geometry_msgs::msg::Pose target_pose;
    target_pose.position.x = decision_output.target_point_x;
    target_pose.position.y = decision_output.target_point_y;
    double target_speed = decision_output.target_speed;
    bool is_stop = decision_output.emergency_brake;

    // local_decision 窄通道场景决策覆盖与日志
    // 当 local_decision 输出场景为窄通道（primary_scene=2）时，覆盖 target_speed/is_stop 并打印决策日志
    if (local_decision_bridge_enabled_ && ld_result_ready_.load()) {
      std::lock_guard<std::mutex> ld_lock(ld_mutex_);
      // SCENE_NARROW_PASSAGE = 2
      if (latest_ld_frame_.scene_recognition.primary_scene == 2) {
        target_speed = latest_ld_frame_.behavior_decision.target_speed;
        // is_stop = latest_ld_frame_.behavior_decision.need_stop;
        RCLCPP_INFO(this->get_logger(),
          "local_decision narrow_passage: target_speed=%.3f, need_stop=%d, scene=%d",
          target_speed, is_stop, latest_ld_frame_.scene_recognition.primary_scene);
        LOG(INFO) << "local_decision narrow_passage: target_speed=" << target_speed
                  << " need_stop=" << is_stop
                  << " scene=" << latest_ld_frame_.scene_recognition.primary_scene;
      }
    }

    RCLCPP_INFO(this->get_logger(), "decider_target_pose_x: %f", target_pose.position.x);
    LOG(INFO) << "decider_target_pose_x: " << (target_pose.position.x);
    RCLCPP_INFO(this->get_logger(), "decider_target_pose_y: %f", target_pose.position.y);
    LOG(INFO) << "decider_target_pose_y: " << (target_pose.position.y);
    RCLCPP_INFO(this->get_logger(), "decider_target_speed: %f", target_speed);
    LOG(INFO) << "decider_target_speed: " << (target_speed);
    RCLCPP_INFO(this->get_logger(), "decider_emergency_brake: %d", is_stop);
    LOG(INFO) << "decider_emergency_brake: " << (is_stop);
    RCLCPP_INFO(this->get_logger(), "current_scene_type: %d",
                static_cast<int>(decision_output.current_scene_type));
    LOG(INFO) << "current_scene_type: " << static_cast<int>(decision_output.current_scene_type);

    // 阶段2: 发布 DeciderOutput
    ld_decider_msgs::msg::DeciderOutput decider_output;
    decider_output.header.stamp = this->now();
    decider_output.robot_pose = ctx.robot_pose.pose;
    decider_output.target_pose = target_pose;
    decider_output.target_speed = target_speed;
    decider_output.is_stop = is_stop;
    decider_output_pub_->publish(decider_output);
    RCLCPP_INFO(this->get_logger(), "move_base:published DeciderOutput");
    LOG(INFO) << "move_base:published DeciderOutput";
  }

  compute_time_.header.stamp = this->now();
  compute_time_pub_->publish(compute_time_);
  finish_cycle("OK", "CYCLE_COMPLETED", "", "", "", true, "planning_response");
}

void MoveBase::handle_control_error(ExecuteContext & ctx)
{
  if (ctx.error_code != ErrorCode::ERROR_PATH_OR_LOCALIZATION) {
    error_code_3_count_ = 0;
  }
  isobs_ = false;

  // 发布 error_code 给下游节点
  {
    std_msgs::msg::Int16 error_msg;
    error_msg.data = static_cast<int16_t>(ctx.error_code);
    error_code_pub_->publish(error_msg);
  }

  LOG(INFO) << "compute_velocity_command:" << (ctx.compute_velocity_command) << " setlimitok:" << (ctx.setlimitok);
  LOG(INFO) << "error_code:" << static_cast<int>(ctx.error_code);
  if (ctx.compute_velocity_command && ctx.setlimitok) {
    wait_count_ = -1;

    if (ispause_) {
      RCLCPP_INFO(this->get_logger(), "pause stop mode %f %f",
                  robot_raw_speed_.load(), pause_check_stop_speed_);
      LOG(INFO) << "pause stop mode " << (robot_raw_speed_.load()) << " " << (pause_check_stop_speed_);

      if (std::fabs(robot_raw_speed_) > pause_check_stop_speed_) {
        sta_control_msgs::msg::VehicleControl vehicle_control_cmd;
        vehicle_control_cmd.type = 0;
        vehicle_control_cmd.cmd_vel.linear.x = 0.0;
        vehicle_control_cmd.cmd_vel.angular.z = 0.0;
        vehicle_control_cmd.throttle = 0.0;
        // vel_pub_->publish(vehicle_control_cmd.cmd_vel);
        vehicle_control_cmd.header.stamp = this->now();
        vehicle_control_cmd.header.frame_id = "pause2stop";
        LOG(INFO) << "pause2stop";
        // vehicle_control_pub_->publish(vehicle_control_cmd);
        {
          std::lock_guard<std::mutex> ctrl_lock(control_mutex_);
          publish_control_ = vehicle_control_cmd;
        }
      } else {
        LOG(INFO) << "pause1";
        publish_zero_velocity("pause1");
      }
    } else if (traffic_wait_) {
      LOG(INFO) << "traffic_wait";
      publish_zero_velocity("traffic_wait");
    } else {
      RCLCPP_INFO(this->get_logger(), "move_base:vehicle control published by LocalPlannerNode");
      LOG(INFO) << "move_base:vehicle control published by LocalPlannerNode";
    }
  // } else if (ispause_ || traffic_wait_) {
  //   if (ispause_) {
  //     LOG(INFO) << "pause2";
  //     publish_zero_velocity("pause2");
  //   } else {
  //     LOG(INFO) << "traffic_wait";
  //     publish_zero_velocity("traffic_wait");
  //   }
  } else {
    // 分支C：错误处理（compute_velocity_command == false）
    if (ctx.error_code == ErrorCode::ERROR_OBSTACLE_STOP) {
      // 障碍物停车：等待重规划
      LOG(INFO) << "error_obstacle_stop";
      isobs_ = true;
      publish_zero_velocity("obstacle_stop");

      ctx.feedback.statecode = 7;
      ctx.goal_handle->publish_feedback(std::make_shared<MoveBaseAction::Feedback>(ctx.feedback));

      int new_count = wait_count_.fetch_add(1) + 1;
      int current_count = new_count;

      if (current_count / 10 >= static_cast<int>(wait_obs_time_)) {
        RCLCPP_INFO(this->get_logger(), "obs wait over. start replan");
        LOG(INFO) << "obs wait over. start replan";
        wait_obs_time_ = static_wait_obs_time_;
        wait_count_ = -1;
        ctx.updateglobalplan = true;
        if (ctx.new_goal.actiontype == ACTION_TYPE_ROUTE_PLAN) {
          ctx.new_goal.actiontype = ACTION_TYPE_ROUTE_REPLAN;
        }
      } else {
        ctx.need_delay_time = false;

        if (current_count % 10 == 0) {
          RCLCPP_INFO(this->get_logger(), "sleep %d of %f seconds, and replan globalpath",
                      (current_count + 1) / 10, wait_obs_time_);
          LOG(INFO) << "sleep " << ((current_count + 1) / 10) << " of " << (wait_obs_time_) << " seconds, and replan globalpath";
        }

        geometry_msgs::msg::PointStamped obs_count;
        obs_count.header.stamp = this->now();
        obs_count.point.x = wait_obs_time_;
        obs_count.point.y = (current_count + 1) / 10;
        obs_count.point.z = wait_obs_time_ - (current_count + 1) / 10;
        obstime_count_pub_->publish(obs_count);
      }
    } else if (ctx.error_code == ErrorCode::ERROR_PATH_OR_LOCALIZATION) {
      // 路径/定位异常（原 ERROR_CONTROL_EXCEPTION = 3）
      if (control_mode_ == 0) {
        RCLCPP_INFO(this->get_logger(), "handle mode, ignore error 3");
        LOG(INFO) << "handle mode, ignore error 3";
        publish_zero_velocity("handle_mode");
      } else {
        if (error_code_3_count_ > MAX_ERROR3_RETRIES) {
          error_code_3_count_ = 0;
          ctx.feedback.statecode = 22;
          ctx.goal_handle->publish_feedback(std::make_shared<MoveBaseAction::Feedback>(ctx.feedback));
          RCLCPP_INFO(this->get_logger(), "control is wrong, will break");
          LOG(INFO) << "control is wrong, will break";
          isreset_ = true;
        } else {
          error_code_3_count_++;
          RCLCPP_INFO(this->get_logger(), "error 3 wait %d", error_code_3_count_.load());
          LOG(INFO) << "error 3 wait " << (error_code_3_count_.load());
          publish_zero_velocity("error_3_wait");
        }
      }
    } else if (ctx.error_code == ErrorCode::ERROR_LOCALIZATION_JUMP) {
      // 定位跳变（新错误码 12）
      RCLCPP_INFO(this->get_logger(), "localization jump, wait");
      LOG(INFO) << "localization jump, wait";
      publish_zero_velocity("localization_jump");
    } else if (ctx.error_code == ErrorCode::ERROR_GRIDMAP_TIMEOUT) {
      // 栅格地图超时（新错误码 14）：触发全局重规划
      RCLCPP_INFO(this->get_logger(), "gridmap timeout, replan globalpath");
      LOG(INFO) << "gridmap timeout, replan globalpath";
      ctx.updateglobalplan = true;
      if (ctx.new_goal.actiontype == ACTION_TYPE_ROUTE_PLAN) {
        ctx.new_goal.actiontype = ACTION_TYPE_ROUTE_REPLAN;
      }
    } else if (ctx.error_code == ErrorCode::ERROR_EMERGENCY_STOP) {
      // 紧急停车（新错误码 18）
      RCLCPP_INFO(this->get_logger(), "emergency stop");
      LOG(INFO) << "emergency stop";
      publish_zero_velocity("emergency_stop");
    } else if (ctx.error_code == ErrorCode::ERROR_PLANNING_TIMEOUT) {
      // move_base 自身规划超时
      LOG(INFO) << "planning timeout";
      publish_zero_velocity("planning_timeout");
    } else {
      LOG(INFO) << "error_else, error_code=" << static_cast<int>(ctx.error_code);
      publish_zero_velocity("error_else");
    }
  }
}

// ---- execute_cb 主函数 ----

//check_interrupts: 取消/重置 → EXIT_FUNC；无位姿/暂停/障碍 → SKIP_CYCLE；正常 → PROCEED
//setup_control_plan: setPlan 失败 → EXIT_FUNC；等待交通放行 → SKIP_CYCLE；正常 → PROCEED

void MoveBase::execute_cb(const std::shared_ptr<GoalHandleMoveBase> goal_handle)
{
  // Only the execution thread advances stages. Approved watchdogs observe
  // progress; they never change original waits or limit total task duration.
  et7_diagnostics::Work task_diagnostic(module_diagnostics_, "move_base", "TASK_EXECUTION", mb_diag::local_seconds);
  const auto finish_task = [&](const char * health, const char * result) noexcept {
    task_diagnostic.observe([&] {
      task_diagnostic.phase("TASK_EXECUTION", mb_diag::local_seconds);
      task_diagnostic.complete(health, result);
    });
  };
  const auto goal = goal_handle->get_goal();

  is_nav_ = true;
  RCLCPP_INFO(this->get_logger(), "start action. type: %d", goal->actiontype);
  LOG(INFO) << "start action. type: " << static_cast<int>(goal->actiontype);
  isreset_ = false;

  ExecuteContext ctx;
  ctx.goal_handle = goal_handle;
  ctx.new_goal = *goal;
  ctx.local_goal = goal->goal;
  ctx.delay_start_time = this->now();
  currentcurve_ = 0;
  lastcurve_ = -1 ;

  rclcpp::Rate r(DEFAULT_PUBLISH_RATE_HZ);

  while (rclcpp::ok() && !goal_handle->is_canceling() && running_) {
    // 1. 中断检查（位姿获取、取消、暂停等）
    mb_diag::phase(&task_diagnostic, "CHECK_INTERRUPTS", mb_diag::local_seconds);
    auto action = check_interrupts(ctx, task_diagnostic);
    if (action == ExecAction::EXIT_FUNC) {
      finish_task("OK", "TASK_RETURNED_FROM_INTERRUPT_BRANCH");
      return;
    }
    if (action == ExecAction::SKIP_CYCLE) { 
      r.sleep(); 
      continue; 
    }

    // 2. 延时等待
    if (ctx.need_delay_time) {
      double obstime = (this->now() - ctx.delay_start_time).seconds();
      if (obstime < ctx.delay_time) {
        mb_diag::phase(&task_diagnostic, "LEGAL_DELAY_WAIT_LOOP", mb_diag::loop_seconds);
        publish_zero_velocity("wait");
        r.sleep();
        continue;
      } else {
        ctx.need_delay_time = false;
      }
    }

    // 3. 全局路径规划
    if (ctx.updateglobalplan) {
      mb_diag::phase(&task_diagnostic, "GLOBAL_PLAN_LOCAL", mb_diag::local_seconds);
      if (!plan_global_path(ctx, task_diagnostic)) {
        finish_task("OK", "TASK_RETURNED_FROM_GLOBAL_PLAN_BRANCH");
        return;
      }

    }

    // 4. 设置局部目标
    mb_diag::phase(&task_diagnostic, "SET_LOCAL_GOAL", mb_diag::local_seconds);
    if (currentcurve_ < 0 || currentcurve_ >= static_cast<int>(ctx.global_path.curves.size())) {
      RCLCPP_ERROR(this->get_logger(), "currentcurve_ out of range: %d / %zu",
                   currentcurve_.load(), ctx.global_path.curves.size());
      LOG(ERROR) << "currentcurve_ out of range: " << (currentcurve_.load()) << " / " << (ctx.global_path.curves.size());
      ctx.goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
      finish_task("UNKNOWN", "TASK_ABORTED_CURVE_INDEX_OUT_OF_RANGE");
      return;
    }
    ctx.local_goal.position = ctx.global_path.curves[currentcurve_].endnode.point;
    ctx.local_goal.orientation = ctx.global_path.curves[currentcurve_].endnode.orientation;

    // 5. 局部路径更新
    if (ctx.updatelocalplan) {
      mb_diag::phase(&task_diagnostic, "LOCAL_PLAN_LOCAL", mb_diag::local_seconds);
      if (!update_local_plan(ctx, task_diagnostic)) {
        finish_task("OK", "TASK_RETURNED_FROM_LOCAL_PLAN_BRANCH");
        return;
      }
    }

    // 6. 仅规划模式
    if (just_for_plan_) {
      send_action_result(true);
      reset_state();
      RCLCPP_INFO(this->get_logger(), "just_for_plan over");
      LOG(INFO) << "just_for_plan over";
      auto result = std::make_shared<MoveBaseAction::Result>();
      result->finsh = true;
      goal_handle->succeed(result);
      finish_task("OK", "PLAN_ONLY_SUCCEEDED");
      return;
    }

    // 7. 设置控制轨迹
    if (ctx.setcontrolplan) {
      mb_diag::phase(&task_diagnostic, "SET_CONTROL_PLAN", mb_diag::local_seconds);
      auto act = setup_control_plan(ctx);
      if (act == ExecAction::EXIT_FUNC) {
        finish_task("OK", "TASK_RETURNED_FROM_SET_CONTROL_BRANCH");
        return;
      }
      if (act == ExecAction::SKIP_CYCLE) { 
        mb_diag::phase(&task_diagnostic, "LEGAL_CONTROL_PLAN_WAIT_LOOP", mb_diag::loop_seconds);
        r.sleep(); 
        continue; 
      }
    }

    // 8. 控制循环（PlanningInput → PlanningResult → Decider）
    mb_diag::phase(&task_diagnostic, "CONTROL_CYCLE", mb_diag::cycle_seconds);
    run_control_cycle(ctx);
    if (locate_reached_){
      locate_reached_ = false;
      continue;
    }   // 到达局部终点
    if (ctx.error_code == ErrorCode::ERROR_ACTION_OVER) {
      finish_task("OK", "ACTION_OVER_FROM_ORIGINAL_CONTROL_BRANCH");
      return;  // action over, 已在 run_control_cycle 中 succeed
    }

    // 9. 错误处理与速度发布
    mb_diag::phase(&task_diagnostic, "HANDLE_CONTROL_RESULT", mb_diag::local_seconds);
    handle_control_error(ctx);

    mb_diag::phase(&task_diagnostic, "CONTROL_LOOP_SLEEP", mb_diag::loop_seconds);
    r.sleep();
  }

  // 节点关闭或任务取消
  mb_diag::phase(&task_diagnostic, "TASK_FINALIZATION", mb_diag::local_seconds);
  if (goal_handle->is_canceling()) {
    finish_canceled_goal(ctx, "goal handle is canceling", &task_diagnostic);
  } else {
    goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
  }
  finish_task("OK", "TASK_TERMINAL_BRANCH_RETURNED");
}

bool MoveBase::request_unstop_path(
  const geometry_msgs::msg::Pose & start,
  const std::vector<geometry_msgs::msg::Pose> & stop_points,
  sta_nav_msgs::msg::RoutePath & routepath, et7_diagnostics::Work * diagnostic)
{
  mb_diag::phase(diagnostic, "UNSTOP_LOCAL_PROCESSING", mb_diag::local_seconds);
  routepath.curves.clear();
  
  auto request = std::make_shared<sta_nav_srvs::srv::GetRoutePath::Request>();
  request->start = start;
  request->plantype = 40;
  request->points.clear();
  
  if (stop_points.empty()) {
    RCLCPP_INFO(this->get_logger(), "not enough points 0 points");
    LOG(INFO) << "not enough points 0 points";
    return false;
  }
  
  request->points.push_back(start);
  double lastx = start.position.x;
  double lasty = start.position.y;
  
  for (size_t i = 0; i < stop_points.size(); ++i) {
    double goal2start = std::hypot(lastx - stop_points[i].position.x,
                                    lasty - stop_points[i].position.y);
    if (goal2start < GOAL_PROXIMITY_THRESHOLD) {
      RCLCPP_INFO(this->get_logger(), "start and goal too close, continue. #%zu (%f %f) (%f %f)",
                  i, lastx, lasty, stop_points[i].position.x, stop_points[i].position.y);
      LOG(INFO) << "start and goal too close, continue. #" << (i) << " (" << (lastx) << " " << (lasty) << ") (" << (stop_points[i].position.x) << " " << (stop_points[i].position.y) << ")";
      continue;
    }
    request->points.push_back(stop_points[i]);
    lastx = stop_points[i].position.x;
    lasty = stop_points[i].position.y;
  }
  
  RCLCPP_INFO(this->get_logger(), "route path points: %zu", request->points.size());
  LOG(INFO) << "route path points: " << (request->points.size());
  
  if (!mb_diag::wait(diagnostic, "UNSTOP_ROUTE_SERVICE", mb_diag::discovery_seconds, [&] { return route_path_client_->wait_for_service(std::chrono::seconds(SERVICE_WAIT_TIMEOUT_S)); })) {
    RCLCPP_INFO(this->get_logger(), "route path server is down");
    LOG(INFO) << "route path server is down";
    return false;
  }
  
  auto result_future = route_path_client_->async_send_request(request);
  if (mb_diag::wait(diagnostic, "UNSTOP_RESPONSE", mb_diag::response_seconds, [&] { return result_future.wait_for(std::chrono::seconds(PLANNING_RESPONSE_TIMEOUT_S)); }) == std::future_status::ready) {
    auto result = result_future.get();
    if (!result) {
      RCLCPP_ERROR(this->get_logger(), "route path service returned null result in request_unstop_path");
      LOG(ERROR) << "route path service returned null result in request_unstop_path";
      return false;
    }
    for (const auto & curve : result->routepath.curves) {
      routepath.curves.push_back(curve);
    }
    RCLCPP_INFO(this->get_logger(), "request path over");
    LOG(INFO) << "request path over";
  } else {
    RCLCPP_INFO(this->get_logger(), "requestUnStopPath failed");
    LOG(INFO) << "requestUnStopPath failed";
    return false;
  }
  
  return reconfigure_path(routepath, diagnostic);
}

bool MoveBase::check_time_wait(double x, double y)
{
  for (const auto & point : wait_points_) {
    double dis2 = std::pow(point.x - x, 2) + std::pow(point.y - y, 2);
    if (dis2 < std::pow(point_check_dis_, 2)) {
      return true;
    }
  }
  return false;
}

bool MoveBase::check_wait(double x, double y)
{
  bool in_stop_point = false;
  for (const auto & point : stop_points_) {
    double dis2 = std::pow(point.x - x, 2) + std::pow(point.y - y, 2);
    if (dis2 < std::pow(point_check_dis_, 2)) {
      in_stop_point = true;
      break;
    }
  }
  
  if (in_stop_point) {
    if (traffic_run_) {  // 交通放行
      RCLCPP_INFO(this->get_logger(), "traffic allow run");
      LOG(INFO) << "traffic allow run";
      traffic_wait_ = false;
      traffic_run_ = false;
      return false;
    } else {
      RCLCPP_INFO(this->get_logger(), "instop point no traffic allow");
      LOG(INFO) << "instop point no traffic allow";
      traffic_wait_ = true;
      return true;
    }
  }
  return false;
}

bool MoveBase::check_locate_wait(double x, double y)
{
  bool in_stop_point = false;
  std::string locate_change_type = "";
  
  for (size_t i = 0; i < locate_points_.size(); ++i) {
    const auto & pt = locate_points_[i].point;
    double dis2 = std::pow(pt.x - x, 2) + std::pow(pt.y - y, 2);
    if (dis2 < std::pow(point_check_dis_, 2)) {
      locate_change_type = locate_points_[i].header.frame_id;
      in_stop_point = true;
      break;
    }
  }
  
  if (in_stop_point) {
    if (locate_run_) {  // 定位放行
      RCLCPP_INFO(this->get_logger(), "locate allow run");
      LOG(INFO) << "locate allow run";
      locate_wait_ = false;
      locate_run_ = false;
      return false;
    } else {
      std_msgs::msg::String send_msgs;
      send_msgs.data = locate_change_type;
      locate_change_pub_->publish(send_msgs);
      locate_wait_ = true;
      return true;
    }
  } else {
    locate_wait_ = false;
  }
  return false;
}

bool MoveBase::check_cross_wait(double x, double y)
{
  bool in_stop_point = false;
  std::string locate_change_type = "";
  
  for (size_t i = 0; i < cross_check_points_.size(); ++i) {
    const auto & pt = cross_check_points_[i].point;
    double dis2 = std::pow(pt.x - x, 2) + std::pow(pt.y - y, 2);
    if (dis2 < std::pow(point_check_dis_, 2)) {
      locate_change_type = cross_check_points_[i].header.frame_id;
      in_stop_point = true;
      cross_point_index_ = static_cast<int>(i);
      break;
    }
  }
  
  if (in_stop_point) {
    if (cross_run_) {  // 交叉口放行
      RCLCPP_INFO(this->get_logger(), "cross check allow run");
      LOG(INFO) << "cross check allow run";
      cross_wait_ = false;
      cross_run_ = false;
      return false;
    } else {
      cross_wait_ = true;
      return true;
    }
  } else {
    cross_wait_ = false;
    cross_point_index_ = -1;
  }
  return false;
}

void MoveBase::publish_control_path(const sta_nav_msgs::msg::Curve & local_curve)
{
  nav_msgs::msg::Path gui_path;
  gui_path.poses.resize(local_curve.points.size());
  
  for (size_t i = 0; i < local_curve.points.size(); ++i) {
    gui_path.poses[i].pose.position = local_curve.points[i];
  }
  
  gui_path.header.frame_id = "map";
  gui_path.header.stamp = this->now();
  control_path_pub_->publish(gui_path);
}

void MoveBase::publish_global_path(const sta_nav_msgs::msg::RoutePath & global_plan)
{
  nav_msgs::msg::Path gui_path;
  gui_path.header.frame_id = "map";
  gui_path.header.stamp = this->now();

  std::vector<geometry_msgs::msg::Point> path_points;

  for (const auto & curve : global_plan.curves) {
    if (curve.points.size() != curve.orientations.size()) {
      RCLCPP_WARN(this->get_logger(),
                  "curve points size %zu != orientations size %zu, skipping this curve",
                  curve.points.size(), curve.orientations.size());
      LOG(WARNING) << "curve points size " << (curve.points.size()) << " != orientations size " << (curve.orientations.size()) << ", skipping this curve";
      continue;
    }

    for (size_t j = 0; j < curve.points.size(); ++j) {
      geometry_msgs::msg::PoseStamped pose;
      pose.header.frame_id = "map";
      pose.pose.position = curve.points[j];
      pose.pose.orientation = curve.orientations[j];
      gui_path.poses.push_back(pose);
      path_points.push_back(curve.points[j]);
    }
  }

  if (gui_path.poses.empty()) {
    RCLCPP_WARN(this->get_logger(), "global_plan has no valid points, publishing empty path");
    LOG(WARNING) << "global_plan has no valid points, publishing empty path";
  }

  {
    std::lock_guard<std::mutex> lock(route_mutex_);
    global_path_ = std::move(path_points);
    current_index_ = 0;
  }

  global_path_pub_->publish(gui_path);
}

void MoveBase::publish_empty_path()
{
  {
    std::lock_guard<std::mutex> lock(route_mutex_);
    global_path_.clear();
    current_index_ = 0;
  }
  
  nav_msgs::msg::Path gui_path;
  gui_path.header.frame_id = "map";
  gui_path.header.stamp = this->now();
  global_path_pub_->publish(gui_path);
}

bool MoveBase::get_default_limit(sta_nav_msgs::msg::Curve & curve)
{
  // 从参数服务器获取默认限制
  sta_common_msgs::msg::NavLimit default_limit;
  default_limit.id = 0;
  default_limit.name = "default";
  
  // declare 已移到构造函数，此处仅 get
  default_limit.plan_type = this->get_parameter("route_map_server.edge.plan_type").as_int();
  default_limit.control_type = this->get_parameter("route_map_server.edge.control_type").as_int();
  default_limit.direct = this->get_parameter("route_map_server.edge.direct").as_int();
  default_limit.chassistype = this->get_parameter("route_map_server.edge.chassistype").as_int();
  default_limit.obstype = this->get_parameter("route_map_server.edge.obstype").as_int();
  default_limit.maxspeed = this->get_parameter("route_map_server.edge.maxspeed").as_double();
  default_limit.minspeed = this->get_parameter("route_map_server.edge.minspeed").as_double();
  default_limit.maxtheta = this->get_parameter("route_map_server.edge.maxtheta").as_double();
  default_limit.mintheta = this->get_parameter("route_map_server.edge.mintheta").as_double();
  default_limit.rotatevel = this->get_parameter("route_map_server.edge.rotatevel").as_double();
  default_limit.xy_tolerance = this->get_parameter("route_map_server.edge.xy_tolerance").as_double();
  default_limit.theta_tolerance = this->get_parameter("route_map_server.edge.theta_tolerance").as_double();
  default_limit.slowdis = this->get_parameter("route_map_server.edge.slowdis").as_double();
  default_limit.followdis = this->get_parameter("route_map_server.edge.followdis").as_double();
  default_limit.obstime = this->get_parameter("route_map_server.edge.obstime").as_double();
  default_limit.replantime = this->get_parameter("route_map_server.edge.replantime").as_double();
  default_limit.obscost = this->get_parameter("route_map_server.edge.obscost").as_double();
  default_limit.pathfile = this->get_parameter("route_map_server.edge.pathfile").as_string();

  curve.limit = default_limit;

  sta_common_msgs::msg::PointLimit default_point_limit;
  default_point_limit.id = 0;
  default_point_limit.name = "default";
  default_point_limit.direct_fix = this->get_parameter("route_map_server.point.direct_fix").as_bool();
  default_point_limit.startdelay = this->get_parameter("route_map_server.point.startdelay").as_double();
  default_point_limit.enddelay = this->get_parameter("route_map_server.point.enddelay").as_double();
  default_point_limit.task_id = this->get_parameter("route_map_server.point.task_id").as_int();
  
  curve.endnode.limit = default_point_limit;
  
  return true;
}

void MoveBase::reset_state()
{
  bs_pause_ = false;
  locate_pause_ = false;
  ispause_ = false;
  isreset_ = true;
  isstop_ = false;
  isobs_ = false;
  traffic_run_ = false;
  traffic_wait_ = false;
  locate_run_ = false;
  locate_wait_ = false;
  locate_reached_ = false;
  cross_run_ = false;
  cross_wait_ = false;
  haldle_goal_reached_ = false;
  nav_pause_signal_ = false;
  is_nav_ = false;
  error_code_3_count_ = 0;
  action_mode_ = 0;
  just_rotate_ = false;
  
  state_ = PLANNING;
  wait_count_ = -1;
  
  geometry_msgs::msg::Twist cmd_vel;
  cmd_vel.linear.x = 0.0;
  cmd_vel.linear.y = 0.0;
  cmd_vel.linear.z = 1.0;
  cmd_vel.angular.z = 0.0;
  
  // vel_pub_->publish(cmd_vel);
  
  sta_control_msgs::msg::VehicleControl vehiclecontrol;
  vehiclecontrol.header.stamp = this->now();
  vehiclecontrol.header.frame_id = "reset";
  vehiclecontrol.steer = 0;
  vehiclecontrol.throttle = 0;
  vehiclecontrol.cmd_vel = cmd_vel;
  // vehicle_control_pub_->publish(vehiclecontrol);
  {
    std::lock_guard<std::mutex> ctrl_lock(control_mutex_);
    publish_control_ = vehiclecontrol;
  }

  publish_empty_path();
}

bool MoveBase::get_limit(double x, double y, sta_common_msgs::msg::NavLimit & limit)
{
  // 使用 route_mutex_ 保护 ori_route_ 和 current_index_ 的访问
  std::lock_guard<std::mutex> lock(route_mutex_);
  int count_index = 0;
  for (size_t i = 0; i < ori_route_.curves.size(); ++i) {
    int current_dis = static_cast<int>(ori_route_.curves[i].points.size());
    if (current_index_ >= count_index && current_index_ < count_index + current_dis) {
      limit = ori_route_.curves[i].limit;
      return true;
    }
    count_index += current_dis;
  }
  return false;
}

// ==================== local_decision 数据转换与回调实现 ====================

// 转换车辆状态: move_base内部数据 -> VehicleStateMsg
ld_local_decision_output_msgs::msg::VehicleStateMsg MoveBase::convert_to_vehicle_state_msg(
  const geometry_msgs::msg::Pose & vehicle_pose)
{
  ld_local_decision_output_msgs::msg::VehicleStateMsg msg;
  msg.x = vehicle_pose.position.x;
  msg.y = vehicle_pose.position.y;
  msg.yaw = getYawFromQuaternion(vehicle_pose.orientation);
  msg.velocity = robot_raw_speed_.load();
  msg.acceleration = 0.0;  // move_base无加速度数据，填0
  // steer 比例值转弧度
  if (max_steering_angle_ > 0.0) {
    msg.steering_angle = vehicle_state_.steer * max_steering_angle_;
  } else {
    msg.steering_angle = 0.0;
  }
  // gear 映射: 0=无->0(UNKNOWN), 1=空挡->2(NEUTRAL), 2=前进->3(DRIVE), 3=后退->4(REVERSE)
  switch (vehicle_state_.gears) {
    case 1: msg.gear = 2; break;  // NEUTRAL
    case 2: msg.gear = 3; break;  // DRIVE
    case 3: msg.gear = 4; break;  // REVERSE
    default: msg.gear = 0; break; // UNKNOWN
  }
  msg.vehicle_length = vehicle_length_;
  msg.vehicle_width = vehicle_width_;
  msg.vehicle_rear_overhang = vehicle_rear_overhang_;
  msg.vehicle_front_overhang = vehicle_front_overhang_;
  return msg;
}

// 转换全局路径: RoutePath -> GlobalPathMsg
ld_local_decision_output_msgs::msg::GlobalPathMsg MoveBase::convert_to_global_path_msg(
  const sta_nav_msgs::msg::RoutePath & route)
{
  ld_local_decision_output_msgs::msg::GlobalPathMsg msg;
  msg.header.frame_id = "map";
  msg.global_path_id = "default_path";
  msg.task_id = "default_task";
  msg.mission_id = "default_mission";

  // start/goal
  msg.start_pose.x = route.start.position.x;
  msg.start_pose.y = route.start.position.y;
  msg.start_pose.yaw = getYawFromQuaternion(route.start.orientation);
  msg.goal_pose.x = route.goal.position.x;
  msg.goal_pose.y = route.goal.position.y;
  msg.goal_pose.yaw = getYawFromQuaternion(route.goal.orientation);

  // 展平 curves 为 PathPoint 序列并计算累积距离 s
  double cumulative_s = 0.0;
  double prev_x = 0.0, prev_y = 0.0;
  bool first_point = true;

  for (const auto & curve : route.curves) {
    for (size_t j = 0; j < curve.points.size(); ++j) {
      ld_local_decision_output_msgs::msg::PathPointMsg pt;
      pt.x = curve.points[j].x;
      pt.y = curve.points[j].y;

      // yaw: 从 orientations 获取
      if (j < curve.orientations.size()) {
        pt.yaw = getYawFromQuaternion(curve.orientations[j]);
      } else {
        pt.yaw = 0.0;
      }

      // velocity: 从 vels 获取
      if (j < curve.vels.size()) {
        pt.velocity = curve.vels[j];
      } else {
        pt.velocity = 0.0;
      }

      // curvature: 从 curs 获取
      if (j < curve.curs.size()) {
        pt.curvature = curve.curs[j];
      } else {
        pt.curvature = 0.0;
      }

      // s: 累积距离
      if (first_point) {
        prev_x = pt.x;
        prev_y = pt.y;
        first_point = false;
      } else {
        double dx = pt.x - prev_x;
        double dy = pt.y - prev_y;
        cumulative_s += std::hypot(dx, dy);
        prev_x = pt.x;
        prev_y = pt.y;
      }
      pt.s = cumulative_s;
      pt.l = 0.0;  // 路径点在参考线上，横向偏移为0

      msg.global_path_points.push_back(pt);
    }
  }

  msg.total_length = cumulative_s;
  msg.remaining_length = cumulative_s;  // 简化处理，后续可从当前位置计算
  msg.path_valid = !route.curves.empty();

  return msg;
}

// 转换规划器状态: PlanningResult -> LocalPlannerStatusMsg
ld_local_decision_output_msgs::msg::LocalPlannerStatusMsg MoveBase::convert_to_planner_status_msg()
{
  ld_local_decision_output_msgs::msg::LocalPlannerStatusMsg msg;
  msg.task_id = "default_task";
  msg.global_path_id = "default_path";
  msg.decision_sequence = ld_decision_sequence_.fetch_add(1);

  // planner_status 映射: plan_status -> PlannerStatus枚举
  // 0=UNKNOWN, 1=SUCCESS, 2=RUNNING, 3=FAILED, 4=BLOCKED, ...
  std::lock_guard<std::mutex> lock(planning_mutex_);
  int ps = latest_planning_result_.plan_status;
  if (ps <= 0) {
    msg.planner_status = 0;  // PLANNER_UNKNOWN
  } else if (ps == 1) {
    msg.planner_status = 1;  // PLANNER_SUCCESS
  } else {
    msg.planner_status = 2;  // PLANNER_RUNNING
  }

  // failure_code 映射: error_code -> FailureCode枚举
  int ec = latest_planning_result_.error_code;
  if (ec == 0) {
    msg.failure_code = 0;  // FAIL_NONE
  } else if (ec == 1) {
    msg.failure_code = 1;  // FAIL_REFERENCE_BLOCKED
  } else {
    msg.failure_code = 0;  // FAIL_NONE
  }

  // active_scene: 从旧decider获取
  {
    std::lock_guard<std::mutex> decider_lock(decider_mutex_);
    msg.active_scene = static_cast<int32_t>(g_scene_decider.GetCurrentSceneType());
  }
  msg.active_behavior = 0;  // BEHAVIOR_UNKNOWN

  msg.planning_completed = (ps > 0);
  msg.local_path_available = !latest_planning_result_.local_path.poses.empty();
  msg.trajectory_safe = (ec == 0);
  msg.reference_line_blocked = !latest_planning_result_.is_bypass;
  msg.reference_velocity = latest_planning_result_.plan_speed;
  msg.planned_velocity = latest_planning_result_.plan_speed;
  msg.published_velocity = robot_raw_speed_.load();

  // 补充 local_decision 所需字段
  // TODO: obstacle_index 为局部规划器内部索引，与感知障碍物 ID 无直接映射，待后续集成
  msg.blocking_obstacle_id = "";
  msg.failure_reason = "";
  msg.planner_latency_ms = 0.0;
  msg.solver_called = false;
  msg.solver_success = false;
  msg.command_accepted = false;
  msg.safety_result = "";

  return msg;
}

// 转换道路宽度: RoutePath -> RoadWidthContextMsg
namespace
{
struct PointRoadWidth
{
  double lane;
  double left;
  double right;
};

// Merged curves retain the first segment's limit, but their arrays retain each
// point's actual width. Only an absent array may fall back to the legacy limit.
bool point_road_width(const sta_nav_msgs::msg::Curve & curve, size_t index,
  PointRoadWidth & width)
{
  const auto count = curve.points.size();
  if (index >= count ||
    (!curve.lanewidth.empty() && curve.lanewidth.size() != count) ||
    (!curve.llanenum.empty() && curve.llanenum.size() != count) ||
    (!curve.rlanenum.empty() && curve.rlanenum.size() != count)) return false;

  width.lane = curve.lanewidth.empty() ?
    (curve.limit.lanewidth > 0.0 ? curve.limit.lanewidth : 3.5) : curve.lanewidth[index];
  const int left = curve.llanenum.empty() ?
    (curve.limit.left_lanenum > 0 ? curve.limit.left_lanenum : 1) : curve.llanenum[index];
  const int right = curve.rlanenum.empty() ?
    (curve.limit.right_lanenum > 0 ? curve.limit.right_lanenum : 1) : curve.rlanenum[index];
  width.left = width.lane * left;
  width.right = width.lane * right;
  return std::isfinite(width.lane) && width.lane > 0.0 &&
    std::isfinite(width.left + width.right) && left + right > 0;
}
}  // namespace

ld_local_decision_output_msgs::msg::RoadWidthContextMsg MoveBase::convert_to_road_width_msg(
  const sta_nav_msgs::msg::RoutePath & route, int current_curve_idx,
  const geometry_msgs::msg::Pose & vehicle_pose)
{
  ld_local_decision_output_msgs::msg::RoadWidthContextMsg msg;

  msg.query_id = "road_width_query";
  msg.global_path_id = "default_path";

  if (route.curves.empty() || !std::isfinite(vehicle_pose.position.x) ||
    !std::isfinite(vehicle_pose.position.y)) {
    msg.road_width_valid = false;
    msg.failure_reason = "empty global path or invalid vehicle position";
    return msg;
  }

  // 安全约束索引
  int idx = std::max(0, std::min(current_curve_idx, static_cast<int>(route.curves.size()) - 1));
  const auto & curve = route.curves[idx];
  PointRoadWidth matched_width{};
  size_t matched_index = 0;
  double nearest_distance = std::numeric_limits<double>::infinity();
  for (size_t j = 0; j < curve.points.size(); ++j) {
    PointRoadWidth width{};
    const auto & point = curve.points[j];
    if (!point_road_width(curve, j, width) ||
      !std::isfinite(point.x) || !std::isfinite(point.y)) {
      msg.failure_reason = "invalid pointwise road width or geometry";
      return msg;
    }
    const double distance = std::hypot(point.x - vehicle_pose.position.x,
      point.y - vehicle_pose.position.y);
    // Merged segment endpoints can coincide. At that boundary prefer the
    // narrower observation rather than extending the wide segment into it.
    if (distance < nearest_distance - 1e-10 ||
      (std::abs(distance - nearest_distance) <= 1e-10 &&
      width.left + width.right < matched_width.left + matched_width.right)) {
      nearest_distance = distance;
      matched_index = j;
      matched_width = width;
    }
  }
  if (curve.points.empty()) {
    msg.failure_reason = "empty current curve";
    return msg;
  }

  // Match the flattened global path's s convention, including curve joins.
  double matched_s = 0.0;
  const geometry_msgs::msg::Point * previous = nullptr;
  for (int i = 0; i <= idx; ++i) {
    const auto & points = route.curves[i].points;
    const size_t end = i == idx ? matched_index + 1 : points.size();
    for (size_t j = 0; j < end; ++j) {
      if (!std::isfinite(points[j].x) || !std::isfinite(points[j].y)) {
        msg.failure_reason = "invalid global path geometry";
        return msg;
      }
      if (previous) matched_s += std::hypot(points[j].x - previous->x,
        points[j].y - previous->y);
      previous = &points[j];
    }
  }

  msg.matched_s = matched_s;
  msg.matched_road_width = matched_width.left + matched_width.right;
  msg.available_drivable_width = msg.matched_road_width;
  msg.left_available_width = matched_width.left;
  msg.right_available_width = matched_width.right;
  msg.left_boundary_offset = matched_width.left;
  msg.right_boundary_offset = matched_width.right;
  msg.road_width_valid = true;
  msg.failure_reason = "";

  return msg;
}

// 转换地图元素: RoutePath -> MapElementContextMsg
ld_local_decision_output_msgs::msg::MapElementContextMsg MoveBase::convert_to_map_element_msg(
  const sta_nav_msgs::msg::RoutePath & route, int current_curve_idx)
{
  ld_local_decision_output_msgs::msg::MapElementContextMsg msg;

  if (route.curves.empty()) {
    msg.map_element_valid = false;
    msg.map_element_failure_reason = "empty global path";
    return msg;
  }

  double cumulative_s = 0.0;

  // Reject malformed nonempty arrays before publishing any partial geometry.
  for (const auto & curve : route.curves) {
    if (curve.points.empty()) {
      msg.map_element_failure_reason = "empty curve";
      return msg;
    }
    for (size_t j = 0; j < curve.points.size(); ++j) {
      PointRoadWidth width{};
      if (!point_road_width(curve, j, width) ||
        !std::isfinite(curve.points[j].x) || !std::isfinite(curve.points[j].y)) {
        msg.map_element_failure_reason = "invalid pointwise road width or geometry";
        return msg;
      }
    }
  }

  for (size_t ci = 0; ci < route.curves.size(); ++ci) {
    const auto & curve = route.curves[ci];
    const auto & limit = curve.limit;

    PointRoadWidth first_width{};
    point_road_width(curve, 0, first_width);

    double curve_start_s = cumulative_s;

    // ---- 构建道路边界和车道边界 ----
    ld_local_decision_output_msgs::msg::RoadBoundaryElementMsg road_boundary;
    road_boundary.road_id = curve.id.empty() ? ("road_" + std::to_string(ci)) : curve.id;
    // Scalar metadata describes the first point; the polylines below carry
    // the complete varying profile, without flattening it to this summary.
    road_boundary.road_width = first_width.left + first_width.right;
    road_boundary.left_boundary_offset = first_width.left;
    road_boundary.right_boundary_offset = first_width.right;

    ld_local_decision_output_msgs::msg::LaneBoundaryElementMsg lane_boundary;
    lane_boundary.lane_id = curve.id.empty() ? ("lane_" + std::to_string(ci)) : curve.id;
    lane_boundary.lane_width = first_width.lane;
    lane_boundary.lane_change_left_allowed = true;
    lane_boundary.lane_change_right_allowed = true;

    bool first_point = true;
    double prev_x = 0.0, prev_y = 0.0;

    for (size_t j = 0; j < curve.points.size(); ++j) {
      PointRoadWidth width{};
      point_road_width(curve, j, width);
      double px = curve.points[j].x;
      double py = curve.points[j].y;
      double yaw = 0.0;
      if (j < curve.orientations.size()) {
        yaw = getYawFromQuaternion(curve.orientations[j]);
      } else if (j > 0) {
        yaw = std::atan2(py - prev_y, px - prev_x);
      }

      if (!first_point) {
        double dx = px - prev_x;
        double dy = py - prev_y;
        cumulative_s += std::hypot(dx, dy);
      } else {
        first_point = false;
      }
      prev_x = px;
      prev_y = py;

      // 中心线点
      ld_local_decision_output_msgs::msg::PoseMsg center_pt;
      center_pt.x = px;
      center_pt.y = py;
      center_pt.yaw = yaw;
      lane_boundary.centerline.points.push_back(center_pt);

      // 左边界点（中心线左侧偏移）
      double left_offset = width.left;
      ld_local_decision_output_msgs::msg::PoseMsg left_pt;
      left_pt.x = px - left_offset * std::sin(yaw);
      left_pt.y = py + left_offset * std::cos(yaw);
      left_pt.yaw = yaw;
      lane_boundary.left_boundary.points.push_back(left_pt);
      road_boundary.left_road_boundary.points.push_back(left_pt);

      // 右边界点（中心线右侧偏移）
      double right_offset = width.right;
      ld_local_decision_output_msgs::msg::PoseMsg right_pt;
      right_pt.x = px + right_offset * std::sin(yaw);
      right_pt.y = py - right_offset * std::cos(yaw);
      right_pt.yaw = yaw;
      lane_boundary.right_boundary.points.push_back(right_pt);
      road_boundary.right_road_boundary.points.push_back(right_pt);
    }

    msg.road_boundaries.push_back(road_boundary);
    msg.lane_boundaries.push_back(lane_boundary);

    // ---- 限速区 ----
    if (limit.maxspeed > 0.0) {
      ld_local_decision_output_msgs::msg::SpeedLimitElementMsg speed_limit;
      speed_limit.speed_limit_id = "speed_limit_" + std::to_string(ci);
      speed_limit.speed_limit = limit.maxspeed;
      speed_limit.start_s_on_global_path = curve_start_s;
      speed_limit.end_s_on_global_path = cumulative_s;
      msg.speed_limits.push_back(speed_limit);
    }
  }

  // ---- 路口（从 junction_check_area_ 构建 IntersectionElementMsg） ----
  if (!junction_check_area_.empty()) {
    // 计算当前曲线起点的全局累积距离，用于路口 s 值估算
    double current_curve_start_s = 0.0;
    for (int i = 0; i < current_curve_idx && i < static_cast<int>(route.curves.size()); ++i) {
      for (size_t j = 1; j < route.curves[i].points.size(); ++j) {
        double dx = route.curves[i].points[j].x - route.curves[i].points[j - 1].x;
        double dy = route.curves[i].points[j].y - route.curves[i].points[j - 1].y;
        current_curve_start_s += std::hypot(dx, dy);
      }
    }

    for (size_t ji = 0; ji < junction_check_area_.size(); ++ji) {
      const auto & junction = junction_check_area_[ji];
      if (junction.empty()) continue;

      ld_local_decision_output_msgs::msg::IntersectionElementMsg intersection;
      intersection.junction_id = "junction_" + std::to_string(ji);

      // 计算路口中心
      double center_x = 0.0, center_y = 0.0;
      for (const auto & pt : junction) {
        center_x += pt.x;
        center_y += pt.y;
      }
      center_x /= static_cast<double>(junction.size());
      center_y /= static_cast<double>(junction.size());

      // 构建路口边界多边形
      for (const auto & pt : junction) {
        ld_local_decision_output_msgs::msg::PoseMsg boundary_pt;
        boundary_pt.x = pt.x;
        boundary_pt.y = pt.y;
        boundary_pt.yaw = std::atan2(center_y - pt.y, center_x - pt.x);
        intersection.junction_boundary.points.push_back(boundary_pt);
      }

      // 计算路口在路径上的 s 范围：找到路径上距路口中心最近的点
      double min_dist_sq = std::numeric_limits<double>::max();
      double junction_s = current_curve_start_s;
      double temp_cum_s = 0.0;
      bool first = true;
      double prev_px = 0.0, prev_py = 0.0;
      for (int i = 0; i < static_cast<int>(route.curves.size()); ++i) {
        for (size_t j = 0; j < route.curves[i].points.size(); ++j) {
          double px = route.curves[i].points[j].x;
          double py = route.curves[i].points[j].y;
          if (!first) {
            temp_cum_s += std::hypot(px - prev_px, py - prev_py);
          }
          first = false;
          prev_px = px;
          prev_py = py;
          double dist_sq = (px - center_x) * (px - center_x) +
                           (py - center_y) * (py - center_y);
          if (dist_sq < min_dist_sq) {
            min_dist_sq = dist_sq;
            junction_s = temp_cum_s;
          }
        }
      }

      intersection.start_s_on_global_path = junction_s;
      intersection.end_s_on_global_path = junction_s;
      intersection.has_stop_line = false;
      intersection.has_conflict_zone = false;
      msg.intersections.push_back(intersection);
    }
  }

  msg.map_element_valid = true;
  msg.map_element_failure_reason = "";

  return msg;
}

// 发布 local_decision 全部输入
void MoveBase::publish_local_decision_input(const ExecuteContext & ctx)
{
  if (!local_decision_bridge_enabled_) return;
  // 1. vehicle_state
  auto vs_msg = convert_to_vehicle_state_msg(ctx.robot_pose.pose);
  ld_vehicle_state_pub_->publish(vs_msg);

  // 2. global_path + 4. road_width + 5. map_element（共用 route_mutex_）
  {
    std::lock_guard<std::mutex> lock(route_mutex_);
    auto gp_msg = convert_to_global_path_msg(global_route_);
    ld_global_path_pub_->publish(gp_msg);

    // 4. road_width_context: 从全局路径车道信息转换
    auto rw_msg = convert_to_road_width_msg(global_route_, currentcurve_, ctx.robot_pose.pose);
    ld_road_width_pub_->publish(rw_msg);

    // 5. map_element_context: 从全局路径车道信息转换
    auto me_msg = convert_to_map_element_msg(global_route_, currentcurve_);
    ld_map_element_pub_->publish(me_msg);
  }

  // 3. planner_status
  auto ps_msg = convert_to_planner_status_msg();
  ld_planner_status_pub_->publish(ps_msg);

  // 6. environment_context: 发布默认晴天环境
  ld_local_decision_output_msgs::msg::EnvironmentContextMsg env_msg;
  env_msg.query_id = "default_environment";
  env_msg.environment_valid = true;
  env_msg.weather_type = 0;        // 晴天
  env_msg.rain_intensity = 0.0;
  env_msg.snow_intensity = 0.0;
  env_msg.visibility_distance = 10000.0;  // 能见度充足
  env_msg.road_friction = 1.0;          // 干燥路面
  env_msg.wind_speed = 0.0;
  env_msg.low_visibility = false;
  env_msg.slippery_road = false;
  env_msg.severe_weather = false;
  env_msg.failure_reason = "";
  ld_environment_pub_->publish(env_msg);

  // 输入7-8 由外部话题转发回调自动发布，无需在此处主动发布
}

// ---- local_decision 输出回调 ----
void MoveBase::ld_decision_frame_cb(
  const ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg::SharedPtr msg)
{
  if (!local_decision_bridge_enabled_) return;
  if (!msg) return;
  std::lock_guard<std::mutex> lock(ld_mutex_);
  latest_ld_frame_ = *msg;
  ld_result_ready_.store(true);
}

void MoveBase::ld_scene_status_cb(
  const ld_local_decision_output_msgs::msg::LocalSceneStatusMsg::SharedPtr msg)
{
  if (!local_decision_bridge_enabled_) return;
  if (!msg) return;
  std::lock_guard<std::mutex> lock(ld_mutex_);
  latest_ld_scene_ = *msg;
}

// ---- 外部话题转发回调（输入7-8） ----
void MoveBase::ld_obstacle_map_cb(
  const nav_msgs::msg::OccupancyGrid::SharedPtr msg)
{
  if (!local_decision_bridge_enabled_) return;
  if (!msg || !ld_obstacle_map_pub_) return;

  // 将 nav_msgs/OccupancyGrid 转换为 ld_local_decision_output_msgs/ObstacleMapContextMsg
  // 输出统一转换到 global_frame_（通常为 map）坐标系，以便与 global_path 对齐
  ld_local_decision_output_msgs::msg::ObstacleMapContextMsg out_msg;
  out_msg.header.timestamp = msg->header.stamp.sec + msg->header.stamp.nanosec * 1e-9;
  out_msg.header.frame_id = global_frame_;
  out_msg.header.source = "occupancy_grid";
  out_msg.map_id = global_frame_;

  // Invalid frames must replace the previous valid map immediately. Never
  // publish source-frame coordinates under a global-frame header.
  const auto publish_invalid = [&](const std::string & reason) {
    out_msg.obstacle_map_valid = false;
    out_msg.failure_reason = reason;
    out_msg.occupancy_grid.clear();
    out_msg.occupied_cells.clear();
    out_msg.occupied_regions.clear();
    RCLCPP_WARN(this->get_logger(), "ld_obstacle_map_cb: %s", reason.c_str());
    ld_obstacle_map_pub_->publish(out_msg);
  };

  if (msg->header.frame_id.empty() ||
      (msg->header.stamp.sec == 0 && msg->header.stamp.nanosec == 0)) {
    publish_invalid("occupancy_grid has empty frame_id or zero timestamp");
    return;
  }
  const double resolution = static_cast<double>(msg->info.resolution);
  const auto & origin = msg->info.origin;
  const double origin_yaw = getYawFromQuaternion(origin.orientation);
  const size_t cell_count =
      static_cast<size_t>(msg->info.width) * msg->info.height;
  if (msg->info.width == 0 || msg->info.height == 0 ||
      msg->info.width > static_cast<uint32_t>(std::numeric_limits<int32_t>::max()) ||
      msg->info.height > static_cast<uint32_t>(std::numeric_limits<int32_t>::max()) ||
      !std::isfinite(resolution) || resolution <= 0.0 ||
      msg->data.size() < cell_count ||
      !std::isfinite(origin.position.x) || !std::isfinite(origin.position.y) ||
      !std::isfinite(origin_yaw)) {
    publish_invalid("occupancy_grid has invalid dimensions, resolution, data or origin");
    return;
  }

  // Use the grid acquisition time. No latest-TF fallback and no blocking wait:
  // a missing transform invalidates this frame; a later valid frame recovers.
  double tx = 0.0, ty = 0.0, yaw = 0.0;
  if (msg->header.frame_id != global_frame_) {
    try {
      const auto transform = tf_buffer_->lookupTransform(
          global_frame_, msg->header.frame_id, rclcpp::Time(msg->header.stamp));
      tx = transform.transform.translation.x;
      ty = transform.transform.translation.y;
      yaw = getYawFromQuaternion(transform.transform.rotation);
    } catch (const tf2::TransformException & ex) {
      publish_invalid(std::string("occupancy_grid TF unavailable at message timestamp: ") +
                      ex.what());
      return;
    }
  }
  if (!std::isfinite(tx) || !std::isfinite(ty) || !std::isfinite(yaw)) {
    publish_invalid("occupancy_grid TF contains non-finite values");
    return;
  }

  out_msg.resolution = resolution;
  out_msg.width = static_cast<int32_t>(msg->info.width);
  out_msg.height = static_cast<int32_t>(msg->info.height);

  // Compose grid origin -> input frame -> global frame once per message.
  // This includes the grid origin's own yaw, even for an already-global grid.
  const double cos_tf = std::cos(yaw);
  const double sin_tf = std::sin(yaw);
  out_msg.origin.x = tx + cos_tf * origin.position.x - sin_tf * origin.position.y;
  out_msg.origin.y = ty + sin_tf * origin.position.x + cos_tf * origin.position.y;
  out_msg.origin.yaw = std::atan2(std::sin(origin_yaw + yaw),
                                  std::cos(origin_yaw + yaw));
  const double cos_grid = std::cos(out_msg.origin.yaw);
  const double sin_grid = std::sin(out_msg.origin.yaw);

  // Keep the existing sparse occupied-cell representation and threshold.
  // No resampling: transform cell centers without changing grid resolution.
  for (int32_t row = 0; row < out_msg.height; ++row) {
    for (int32_t col = 0; col < out_msg.width; ++col) {
      const size_t idx = static_cast<size_t>(row) * msg->info.width + col;
      const int8_t val = msg->data[idx];
      if (val >= 65) {
        ld_local_decision_output_msgs::msg::ObstacleMapCellMsg cell;
        cell.row = row;
        cell.col = col;
        const double u = (col + 0.5) * resolution;
        const double v = (row + 0.5) * resolution;
        cell.x = out_msg.origin.x + cos_grid * u - sin_grid * v;
        cell.y = out_msg.origin.y + sin_grid * u + cos_grid * v;
        cell.has_world_position = true;
        cell.occupancy_probability = static_cast<double>(val) / 100.0;
        cell.occupied = true;
        cell.unknown = false;
        cell.dynamic = false;
        out_msg.occupied_cells.push_back(cell);
      }
    }
  }

  out_msg.obstacle_map_valid = true;
  out_msg.failure_reason.clear();

  ld_obstacle_map_pub_->publish(out_msg);
}

void MoveBase::ld_obstacles_cb(
  const perception_fuse_msgs::msg::DetectedObjectArray::SharedPtr msg)
{
  if (!local_decision_bridge_enabled_) return;
  if (!msg || !ld_obstacles_pub_) return;

  // 将 perception_fuse_msgs/DetectedObjectArray 转换为 ld_local_decision_output_msgs/ObstacleInfoArrayMsg
  ld_local_decision_output_msgs::msg::ObstacleInfoArrayMsg out_msg;
  out_msg.header.timestamp = msg->header.stamp.sec + msg->header.stamp.nanosec * 1e-9;
  out_msg.header.frame_id = msg->header.frame_id;
  out_msg.header.source = "perception_fuse";

  for (const auto & obj : msg->objects) {
    // valid 字段无实际意义，感知模块已过滤无效目标，此处均为有效目标
    // 动静态判断：predicted_trajectory 为空则为静态目标

    ld_local_decision_output_msgs::msg::ObstacleInfoMsg obstacle;

    // obstacle_id: uint32 -> string
    obstacle.obstacle_id = std::to_string(obj.id);

    // obstacle_pose: geometry_msgs/Pose -> PoseMsg(x, y, yaw)
    obstacle.obstacle_pose.x = obj.pose.position.x;
    obstacle.obstacle_pose.y = obj.pose.position.y;
    obstacle.obstacle_pose.yaw = getYawFromQuaternion(obj.pose.orientation);

    // obstacle_heading: float32 -> float64
    obstacle.obstacle_heading = static_cast<double>(obj.heading);

    // obstacle_velocity: Twist.linear -> scalar speed
    obstacle.obstacle_velocity = std::hypot(obj.velocity.linear.x, obj.velocity.linear.y);

    // obstacle_polygon: dimensions(x,y,z) -> 矩形四角点
    double half_l = obj.dimensions.x * 0.5;
    double half_w = obj.dimensions.y * 0.5;
    double cos_yaw = std::cos(obstacle.obstacle_pose.yaw);
    double sin_yaw = std::sin(obstacle.obstacle_pose.yaw);
    double cx = obj.pose.position.x;
    double cy = obj.pose.position.y;
    // 四个角点（顺时针）
    std::array<std::pair<double, double>, 4> corners = {{
      { half_l,  half_w},
      { half_l, -half_w},
      {-half_l, -half_w},
      {-half_l,  half_w}
    }};
    for (const auto & c : corners) {
      ld_local_decision_output_msgs::msg::PoseMsg pt;
      pt.x = cx + c.first * cos_yaw - c.second * sin_yaw;
      pt.y = cy + c.first * sin_yaw + c.second * cos_yaw;
      pt.yaw = obstacle.obstacle_pose.yaw;
      obstacle.obstacle_polygon.points.push_back(pt);
    }

    // predicted_trajectories: PointStamped[] -> PredictedTrajectoryMsg[]
    if (!obj.predicted_trajectory.empty()) {
      ld_local_decision_output_msgs::msg::PredictedTrajectoryMsg traj;
      for (const auto & pt : obj.predicted_trajectory) {
        ld_local_decision_output_msgs::msg::PathPointMsg path_pt;
        path_pt.x = pt.point.x;
        path_pt.y = pt.point.y;
        path_pt.yaw = 0.0;
        path_pt.s = 0.0;
        path_pt.l = 0.0;
        path_pt.velocity = 0.0;
        path_pt.curvature = 0.0;
        traj.points.push_back(path_pt);
      }
      obstacle.predicted_trajectories.push_back(traj);
    }

    // is_static / is_dynamic: 根据 predicted_trajectory 是否为空判断
    // 空轨迹 -> 静态目标；非空轨迹 -> 动态目标
    obstacle.is_static = obj.predicted_trajectory.empty();
    obstacle.is_dynamic = !obstacle.is_static;
    obstacle.obstacle_type = 0;

    out_msg.obstacles.push_back(obstacle);
  }

  ld_obstacles_pub_->publish(out_msg);
}

// set_decider_input 已内联到 execute_cb 中，使用 PlanningResult 缓存
// 保留空函数以兼容可能的外部调用
void MoveBase::set_decider_input(const geometry_msgs::msg::Pose & /*vehicle_pose*/)
{
  RCLCPP_WARN(this->get_logger(),
    "set_decider_input is deprecated, decider input is now set from PlanningResult in execute_cb");
  LOG(WARNING) << "set_decider_input is deprecated, decider input is now set from PlanningResult in execute_cb";
}

void MoveBase::decider_scene_pub()
{
  // 使用 mutex 保护 g_scene_decider 的访问
  unsigned int decider_scene_type;
  {
    std::lock_guard<std::mutex> lock(decider_mutex_);
    decider_scene_type = g_scene_decider.GetCurrentSceneType();
  }
  ld_decider_msgs::msg::DeciderScene decider_scene;
  decider_scene.scene_type = decider_scene_type;
  decider_scene_pub_->publish(decider_scene);
}

// void MoveBase::decider_scene_callback(
//   const std::shared_ptr<ld_decider_msgs::srv::GetDeciderSceneService::Request> /*req*/,
//   std::shared_ptr<ld_decider_msgs::srv::GetDeciderSceneService::Response> res)
// {
//   // 使用 mutex 保护 g_scene_decider 的访问
//   unsigned int decider_scene;
//   {
//     std::lock_guard<std::mutex> lock(decider_mutex_);
//     decider_scene = g_scene_decider.GetCurrentSceneType();
//   }
//   res->decider_scene = decider_scene;
// }

bool MoveBase::update_intersection_scene_status(
  const geometry_msgs::msg::Pose & vehicle_pose,
  const std::vector<std::vector<Geolib::Point>> & junction_check_area)
{
  if (junction_check_area.empty()) {
    return false;
  }
  
  Geolib::Point pt(vehicle_pose.position.x, vehicle_pose.position.y);
  for (const auto & area : junction_check_area) {
    if (Geolib::isInPolygonClose(pt, area)) {
      return true;
    }
  }
  
  return false;
}

void MoveBase::update_static_obs_distance_cb(const std_msgs::msg::Float64::SharedPtr distance)
{
  static_obs_distance_ = distance->data;
}

// Action 服务器回调
rclcpp_action::GoalResponse MoveBase::handle_goal(
  const rclcpp_action::GoalUUID & /*uuid*/,
  std::shared_ptr<const MoveBaseAction::Goal> goal)
{
  RCLCPP_INFO(this->get_logger(), "Received new goal, actiontype: %d", goal->actiontype);
  LOG(INFO) << "Received new goal, actiontype: " << int(goal->actiontype);  
  // 接受所有目标
  return rclcpp_action::GoalResponse::ACCEPT_AND_EXECUTE;
}

rclcpp_action::CancelResponse MoveBase::handle_cancel(
  const std::shared_ptr<GoalHandleMoveBase> /*goal_handle*/)
{
  RCLCPP_INFO(this->get_logger(), "Received cancel request");
  LOG(INFO) << "Received cancel request";
  return rclcpp_action::CancelResponse::ACCEPT;
}

void MoveBase::handle_accepted(const std::shared_ptr<GoalHandleMoveBase> goal_handle)
{
  // 检查节点是否仍在运行
  if (!running_) {
    RCLCPP_WARN(this->get_logger(), "Node is shutting down, rejecting new goal");
    LOG(WARNING) << "Node is shutting down, rejecting new goal";
    goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
    return;
  }

  // 确保上一个执行线程已结束
  if (execute_thread_.joinable()) {
    isreset_ = true;
    publish_zero_velocity("preempt");
    execute_thread_.join();
  }

  isreset_ = false;

  // 创建新的执行线程
  try {
    execute_thread_ = std::thread(std::bind(&MoveBase::execute_cb, this, goal_handle));
  } catch (const std::system_error& e) {
    RCLCPP_ERROR(this->get_logger(), "Failed to create execute thread: %s", e.what());
    LOG(ERROR) << "Failed to create execute thread: " << e.what();
    goal_handle->abort(std::make_shared<MoveBaseAction::Result>());
  }
}

}  // namespace move_base_ros2
