#include <local_path_planner/debug.h>          // 注意：这个头文件需要是ROS2版本
#include <local_path_planner/hermite_curve.h>  // 注意：这个头文件需要是ROS2版本
#include <local_path_planner/offset_transition.hpp>
#include <local_path_planner/local_path_planner.h>  // 注意：这个头文件需要是ROS2版本
#include <local_path_planner/strategy.h>  // 注意：这个头文件需要是ROS2版本
#include <local_path_planner/diagnostic_trajectory.hpp>
#include <local_path_planner/diagnostic_input.hpp>

#include <ld_planning_msgs/msg/trajectory_infos.hpp>
#include <ld_planning_msgs/msg/trajectory_point.hpp>
#include <sta_control_msgs/msg/vehicle_control.hpp>
#include <ld_control_feedback_msgs/msg/control_feedback.hpp>
                                                                                                                                                                                                                                                                                                                                                                
// move_base 接口消息（由 local_path_planner.h 引入，此处显式包含确保可用）
#include <pcl/point_cloud.h>
#include <pcl/point_types.h>
#include <tf2/utils.h>  // 修改：添加tf2工具函数
#include <tf2_ros/buffer.h>

#include <Eigen/Dense>
#include <Eigen/Geometry>
#include <chrono>
#include <cstdlib>
#include <geometry_msgs/msg/point_stamped.hpp>
#include <geometry_msgs/msg/polygon.hpp>  // 修改：添加msg::命名空间
#include <geometry_msgs/msg/polygon_stamped.hpp>
#include <nav2_costmap_2d/costmap_2d_ros.hpp>
#include <nav_msgs/msg/occupancy_grid.hpp>
#include <nav_msgs/msg/odometry.hpp>
#include <nav_msgs/msg/path.hpp>

#include "ld_decider_msgs/msg/decider_output.hpp"
#include "ld_decider_msgs/msg/planning_input.hpp"
#include "ld_decider_msgs/msg/planning_result.hpp"
// #include <pcl_conversions/pcl_conversions.hpp>
#include <pluginlib/class_loader.hpp>  // 修改：ROS2使用不同的插件系统
#include <rclcpp/rclcpp.hpp>           // 修改：替换ros/ros.h
#include <rclcpp/rclcpp.hpp>
#include <rclcpp_components/register_node_macro.hpp>  // 修改：ROS2组件注册
#include <sensor_msgs/msg/point_cloud2.hpp>
#include <std_msgs/msg/bool.hpp>
#include <std_msgs/msg/float64.hpp>
#include <std_msgs/msg/float64_multi_array.hpp>
#include <std_msgs/msg/int16.hpp>
#include <std_msgs/msg/int32.hpp>  // 修改：添加msg::命名空间
#include <std_msgs/msg/string.hpp>
#include <std_msgs/msg/u_int16.hpp>
#include <std_msgs/msg/u_int8.hpp>
#include <std_msgs/msg/u_int8_multi_array.hpp>
#include <string>
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>  // 修改：替换tf/transform_datatypes.h
#include <visualization_msgs/msg/marker_array.hpp>

// 自定义消息头文件
#include <pcl/point_cloud.h>
#include <pcl/point_types.h>
#include <tf2/exceptions.h>
#include <tf2/utils.h>
#include <tf2_ros/buffer.h>
#include <tf2_ros/transform_listener.h>

#include <Eigen/Dense>
#include <Eigen/Geometry>
#include <algorithm>
#include <cfloat>  // 用于DBL_MAX
#include <cmath>
#include <cstdint>
#include <geometry_msgs/msg/point.hpp>
#include <geometry_msgs/msg/point32.hpp>
#include <geometry_msgs/msg/polygon_stamped.hpp>
#include <geometry_msgs/msg/pose.hpp>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <ld_sensor_msgs/msg/rain_guage.hpp>
#include <location_msgs/msg/location.hpp>
#include <nav2_costmap_2d/costmap_2d_ros.hpp>
#include <nav_msgs/msg/path.hpp>
#include <opencv2/opencv.hpp>  // 用于cv::Point
#include <opencv2/opencv.hpp>
// #include <pcl_conversions/pcl_conversions.hpp>
#include <pcl/common/transforms.h>
#include <pcl/filters/filter.h>

#include <location_msgs/msg/location.hpp>
#include <rclcpp/rclcpp.hpp>
#include <sta_common_msgs/msg/nav_limit.hpp>
#include <sta_common_msgs/msg/point_limit.hpp>
#include <sta_control_msgs/msg/vehicle_control.hpp>
#include <sta_nav_msgs/msg/curve.hpp>
#include <sta_nav_msgs/msg/route_path.hpp>
#include <std_msgs/msg/int16.hpp>
#include <std_msgs/msg/int32.hpp>  // 或int16.hpp
#include <std_msgs/msg/int32.hpp>
#include <std_msgs/msg/string.hpp>
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>
#include <vcu_msgs/msg/chassis_info.hpp>
#include <visualization_msgs/msg/marker.hpp>
#include <visualization_msgs/msg/marker_array.hpp>

#include <glog/logging.h>
#include <iomanip>
#include <limits>
// 删除：using namespace std;  // 不推荐使用

#define KAPPA_MIN_ 0.0001

// Strategy strategy_hd_;  // 注意：需要在使用时创建

// 修改：使用tf2替代tf进行坐标转换
geometry_msgs::msg::Pose calcAbsoluteCoordinate(
    const geometry_msgs::msg::Pose& current_pose,   // 修改：消息类型
    const geometry_msgs::msg::Pose& relative_pose)  // 修改：消息类型
{
  // 创建当前位姿的变换
  tf2::Transform trans;
  tf2::fromMsg(current_pose, trans);  // 修改：使用tf2::fromMsg

  // 创建相对位姿的变换
  tf2::Transform rel_transform;
  tf2::fromMsg(relative_pose, rel_transform);

  // 计算绝对位姿
  tf2::Transform result = trans * rel_transform;

  // 转换回消息类型
  geometry_msgs::msg::Pose result_pose;  // 修改：消息类型
  tf2::toMsg(result, result_pose);       // 修改：使用tf2::toMsg

  return result_pose;
}

// calculation relative coordinate of pose from current_pose frame
// 修改：使用tf2替代tf进行坐标转换
geometry_msgs::msg::Pose calcInverseCoordinate(
    const geometry_msgs::msg::Pose& current_pose,  // 修改：消息类型
    const geometry_msgs::msg::Pose& abs_pose)      // 修改：消息类型
{
  // 创建当前位姿的变换
  tf2::Transform trans;
  tf2::fromMsg(current_pose, trans);  // 修改：使用tf2::fromMsg

  // 计算逆变换
  tf2::Transform inverse_transform = trans.inverse();

  // 创建绝对位姿的变换
  tf2::Transform abs_transform;
  tf2::fromMsg(abs_pose, abs_transform);

  // 计算相对位姿
  tf2::Transform result = inverse_transform * abs_transform;

  // 转换回消息类型
  geometry_msgs::msg::Pose result_pose;  // 修改：消息类型
  tf2::toMsg(result, result_pose);       // 修改：使用tf2::toMsg

  return result_pose;
}

// 修改：使用tf2创建四元数
geometry_msgs::msg::Pose calcNextPose(
    const geometry_msgs::msg::Pose& current_pose,  // 修改：消息类型
    const double& ds, const double& curv) {
  geometry_msgs::msg::Pose predict_pose;  // 修改：消息类型
  predict_pose.position.x = ds;
  predict_pose.position.y = 0.0;
  predict_pose.position.z = 0.0;

  // 修改：使用tf2创建四元数
  double yaw = ds * curv;
  tf2::Quaternion quat;
  quat.setRPY(0.0, 0.0, yaw);
  predict_pose.orientation = tf2::toMsg(quat);

  return calcAbsoluteCoordinate(current_pose, predict_pose);
}

// 修改：ROS2使用不同的插件注册系统
// 删除：PLUGINLIB_EXPORT_CLASS(local_path_planner::LocalPathPlanner,
// nav_planner_core::BaseLocalPlanner) ROS2使用rclcpp_components注册组件


inline rclcpp::Time makeZeroTime(const rclcpp::Node::SharedPtr& node) {
    return rclcpp::Time(static_cast<int64_t>(0), node ? node->get_clock()->get_clock_type() : RCL_ROS_TIME);
}


namespace local_path_planner {

namespace {
double normalizeAngle(double angle) {
  while (angle > M_PI) angle -= 2.0 * M_PI;
  while (angle < -M_PI) angle += 2.0 * M_PI;
  return angle;
}

struct QuinticPolynomial {
  double a0{0.0};
  double a1{0.0};
  double a2{0.0};
  double a3{0.0};
  double a4{0.0};
  double a5{0.0};

  static QuinticPolynomial FromBoundary(double p0, double v0, double acc0,
                                        double p1, double v1, double acc1) {
    QuinticPolynomial result;
    result.a0 = p0;
    result.a1 = v0;
    result.a2 = 0.5 * acc0;
    const double b0 = p1 - result.a0 - result.a1 - result.a2;
    const double b1 = v1 - result.a1 - 2.0 * result.a2;
    const double b2 = acc1 - 2.0 * result.a2;
    result.a3 = 10.0 * b0 - 4.0 * b1 + 0.5 * b2;
    result.a4 = -15.0 * b0 + 7.0 * b1 - b2;
    result.a5 = 6.0 * b0 - 3.0 * b1 + 0.5 * b2;
    return result;
  }

  double evaluate(double t) const {
    return (((((a5 * t + a4) * t + a3) * t + a2) * t + a1) * t + a0);
  }
};

double signedCurvature(double x0, double y0, double x1, double y1,
                       double x2, double y2) {
  const double a = std::hypot(x1 - x0, y1 - y0);
  const double b = std::hypot(x2 - x1, y2 - y1);
  const double c = std::hypot(x2 - x0, y2 - y0);
  const double denominator = a * b * c;
  if (denominator < 1e-8) return 0.0;
  const double cross = (x1 - x0) * (y2 - y0) -
                       (y1 - y0) * (x2 - x0);
  return 2.0 * cross / denominator;
}

template <typename PointContainer>
double distanceToPolyline(
    double x, double y, const PointContainer& points,
    size_t* nearest_segment, double* nearest_ratio) {
  double best = DBL_MAX;
  size_t best_segment = 0;
  double best_ratio = 0.0;
  for (size_t i = 0; i + 1 < points.size(); ++i) {
    const double dx = points[i + 1].x - points[i].x;
    const double dy = points[i + 1].y - points[i].y;
    const double length2 = dx * dx + dy * dy;
    if (length2 < 1e-10) continue;
    const double ratio = std::clamp(
        ((x - points[i].x) * dx + (y - points[i].y) * dy) / length2,
        0.0, 1.0);
    const double distance = std::hypot(
        x - (points[i].x + ratio * dx),
        y - (points[i].y + ratio * dy));
    if (distance < best) {
      best = distance;
      best_segment = i;
      best_ratio = ratio;
    }
  }
  if (nearest_segment) *nearest_segment = best_segment;
  if (nearest_ratio) *nearest_ratio = best_ratio;
  return best;
}

struct PathProjection {
  bool valid{false};
  size_t segment{0};
  double ratio{0.0};
  double distance{DBL_MAX};
  double path_s{0.0};
  double nearest_distance{DBL_MAX};
  double nearest_heading_error{DBL_MAX};
};

PathProjection projectToPath(
    double x, double y, double heading,
    const std::vector<geometry_msgs::msg::PoseStamped>& path,
    const std::vector<double>& path_s, size_t first_segment,
    double max_heading_error) {
  PathProjection best;
  if (path.size() < 2 || path_s.size() != path.size()) return best;
  first_segment = std::min(first_segment, path.size() - 2);
  for (size_t i = first_segment; i + 1 < path.size(); ++i) {
    const double x0 = path[i].pose.position.x;
    const double y0 = path[i].pose.position.y;
    const double dx = path[i + 1].pose.position.x - x0;
    const double dy = path[i + 1].pose.position.y - y0;
    const double length2 = dx * dx + dy * dy;
    if (length2 < 1e-10) continue;
    const double ratio = std::clamp(((x - x0) * dx + (y - y0) * dy) /
                                        length2,
                                    0.0, 1.0);
    const double px = x0 + ratio * dx;
    const double py = y0 + ratio * dy;
    const double distance = std::hypot(x - px, y - py);
    const double path_heading = std::atan2(dy, dx);
    const double heading_error = std::isfinite(heading)
                                     ? std::fabs(normalizeAngle(
                                           heading - path_heading))
                                     : 0.0;
    if (distance < best.nearest_distance) {
      best.nearest_distance = distance;
      best.nearest_heading_error = heading_error;
    }
    if (std::isfinite(heading) &&
        heading_error > max_heading_error) {
      continue;
    }
    if (distance < best.distance) {
      best.valid = true;
      best.segment = i;
      best.ratio = ratio;
      best.distance = distance;
      best.path_s = path_s[i] + ratio * std::sqrt(length2);
    }
  }
  return best;
}
}  // namespace

// ============================================================
// ===  成员变量安全初始化辅助函数（在 initialize() 最前面调用）===
// ============================================================
// [BUG FIX] 构造函数没有初始化列表，大量 POD 成员处于未定义状态，
//           第一次进入 computeVelocityCommands 时即可能崩溃。
//           此函数集中零初始化所有 POD 成员。
static void _zero_init_members(LocalPathPlanner* self)
{
  // 通过 setter 无法覆盖的私有成员，在这里用显式赋值完成
  // （只涉及 public/protected 成员或已通过友元等方式可见的成员）
  // 实际上这些变量在 setPlan 前即被访问，所以必须在 initialize 中显式初始化
  (void)self;  // 所有赋值已移至 initialize() 主体
}

// nav2_core纯虚函数空实现
void LocalPathPlanner::configure(
    const rclcpp_lifecycle::LifecycleNode::WeakPtr& parent, std::string name,
    std::shared_ptr<tf2_ros::Buffer> tf,
    std::shared_ptr<nav2_costmap_2d::Costmap2DROS> costmap_ros) {
  LOG(INFO) << "[lifecycle] configure called";
}

void LocalPathPlanner::cleanup() { LOG(INFO) << "[lifecycle] cleanup called"; }

void LocalPathPlanner::activate() { LOG(INFO) << "[lifecycle] activate called"; }

void LocalPathPlanner::deactivate() { LOG(INFO) << "[lifecycle] deactivate called"; }

void LocalPathPlanner::setPlan(const nav_msgs::msg::Path& path) {}

void LocalPathPlanner::setSpeedLimit(const double& speed_limit,
                                     const bool& percentage) {}
geometry_msgs::msg::TwistStamped LocalPathPlanner::computeVelocityCommands(
    const geometry_msgs::msg::PoseStamped& pose,
    const geometry_msgs::msg::Twist& velocity,
    nav2_core::GoalChecker* goal_checker) {
  // 简单实现
  geometry_msgs::msg::TwistStamped result;
  return result;
}

// 修改：函数签名更新，使用ROS2类型
void LocalPathPlanner::initialize(
    std::string name,
    std::shared_ptr<tf2_ros::Buffer> tf,  // 修改：tf类型
    std::shared_ptr<nav2_costmap_2d::Costmap2DROS>
        costmap_ros)  // 修改：costmap类型
{
  // costmap_ros_ = costmap_ros;
  initialize(name, tf);
}

// 新增：接受外部传入 Node 指针的 initialize 重载（独立节点模式）
void LocalPathPlanner::initialize(const std::string& name,
                                  rclcpp::Node::SharedPtr node,
                                  std::shared_ptr<tf2_ros::Buffer> tf) {
  node_ = node;
  initialize(name, tf);
}

// 修改：主要初始化函数，移除ROS1特有参数
void LocalPathPlanner::initialize(
    std::string name, std::shared_ptr<tf2_ros::Buffer> tf)  // 修改：tf类型
{
  auto node = node_;  // 直接使用，因为已经是shared_ptr  // 修改：获取节点指针
  if (!node) {
	  LOG(ERROR) << "Node is not available";
    return;
  }

  // ============================================================
  // [BUG FIX] POD 成员零初始化
  // 构造函数无初始化列表，以下变量在 computeVelocityCommands 中
  // 即使没有调用 setPlan 也会被访问，必须在此处显式初始化，否则
  // 读取垃圾值或越界访问 global_plan_ 导致段错误。
  // ============================================================
  try {module_diagnostics_ = et7_diagnostics::Source::create(*node, "local_planner", {{"local_planner", 0.0}});} catch (...) {}
  first_control_               = true;
  robot_real_speed_            = 0.0;
  robot_raw_speed_             = 0.0;
  robot_steer_angle_           = 0.0;
  last_speed_set               = 0.0;
  last_steer_set               = 0.0;
  saturated_count_             = 0;
  sliding_back_count_          = 0;
  loop_id_                     = 0;
  point_index_nearest          = 0;
  point_index_follow           = 0;
  close_index                  = 0;
  endIndex                     = 0;
  smoothing_end_index          = 0;
  global_path_size_            = 0;
  near_point_distance_         = DBL_MAX;
  path_yaw_                    = 0.0;
  goal_yaw_                    = 0.0;
  path_end_yaw_                = 0.0;
  obstacle_index_              = -1;
  obstacle_distance_           = -1.0;
  obstacle_static_global_type_ = 0;
  error_code_                  = 0;
  ctrl_error_code_snapshot_    = 0;
  ctrl_compute_success_snapshot_ = false;
  ctrl_compute_result_valid_   = false;
  ctrl_compute_sequence_       = 0;
  plan_type_                   = 0;
  control_type_                = 0;
  direct_                      = 1;
  chassistype_                 = 10;
  vehicle_length_              = 1.0;
  away_from_path_cnt           = 0;
  keep_reverse_cnt             = 10;
  goal_reached_                = false;
  planning_reached_            = false;
  control_reached_             = false;
  e_stop_                      = false;
  e_stop_first_                = false;
  hold_brake_                  = false;
  risk_                        = 0;
  risk_first_                  = 0;
  risk_second_                 = 0;
  rain_grade_                  = 0;
  hold_brake_count_            = 0;
  locate_type_                 = 0;
  lidar_locate_state_          = 0;
  locate_state_                = 0;
  is_first_fixed_              = false;
  is_end_fixed_                = false;
  do_first_fixed_              = false;
  do_end_fixed_                = false;
  xy_tolerance_latch_          = false;
  is_start_rotate_direc_no_set_ = true;
  is_goal_rotate_direc_no_set_  = true;
  is_avoid_                    = false;
  is_avoid_wait_               = false;
  is_handle_control_           = false;
  allow_handle_control_        = true;
  is_with_trailer              = false;
  is_with_trailer_static       = false;
  is_start_from_charge         = false;
  need_time_delay_             = false;
  simple_change_lane_          = true;
  back_line_keep_              = true;
  change_lane_failed_time_     = 0;
  obs_close_time_              = 0;
  replan_failed_time_          = 0;
  tmp_plan_count_              = 0;
  check_obs_start_index_       = 0;
  speed_filter_arry_index      = 0;
  cte_filter_arry_index        = 0;
  for (int _i = 0; _i < SPEED_FILTER_SIZE; ++_i) speed_filter_arry[_i] = 0.0;
  for (int _i = 0; _i < CTE_FILTER_SIZE;   ++_i) cte_filter_arry[_i]   = 0.0;
  version_                     = 0.0;
  avoid_turn_light_            = 0;
  cfg_debug_enable             = false;
  cfg_change_lane_enable       = false;
  decider_target_speed_        = 0.0;
  decider_is_stop_             = false;
  speed_limit_                 = 0.0;
  speed_limit_percentage_      = false;
  is_activated_                = false;
  is_planning_success_         = false;
  has_avoid_point_             = false;
  global_path_size_            = 0;
  current_lane_index           = 0;
  path_resolution_             = 0.1;
  // memset control_log
  memset(&control_log, 0, sizeof(control_log));
  memset(&robot_pose, 0, sizeof(robot_pose));
  // 在已有的 memset 等初始化后面添加
  current_user_task_type_.type = ld_decider_msgs::msg::UserTaskType::NORMAL;
  task_cancel_active_ = false;
  task_cancel_sent_to_control_ = false;
  task_canceled_received_ = false;
  task_pause_active_ = false;
  LOG(INFO) << "[TASK_CANCEL] 任务取消相关标志已初始化";
  LOG(INFO) << "[BUG_FIX] 所有成员变量已安全零初始化";

  // ========== 添加启动日志 ==========
  LOG(INFO) << "=== local_path_planner node started successfully ===";

  if (node)
	  LOG(INFO) << "pp-controller: start running....";

  // ========== 调试使能参数声明（最先声明，供后续逻辑判断） ==========
  // 调试使能1：=1 屏蔽move_base接口，用内部仿真替代；=0 启用真实move_base接口
  node->declare_parameter("debug_enable_1", 0);
  // 调试使能2：=1 屏蔽外部传感器接口，用内部仿真替代；=0 启用真实传感器接口
  node->declare_parameter("debug_enable_2", 0);
  debug_enable_1_ = node->get_parameter("debug_enable_1").as_int();
  debug_enable_2_ = node->get_parameter("debug_enable_2").as_int();
  // 仿真状态初始化
  sim_robot_x_      = 0.0;
  sim_robot_y_      = 0.0;
  sim_robot_yaw_    = 0.0;
  sim_elapsed_time_ = 0.0;

  LOG(INFO) << "=== 调试使能参数: debug_enable_1=" << debug_enable_1_ << ", debug_enable_2=" << debug_enable_2_ << " ===";

  // 修改：先声明所有参数
  node->declare_parameter("vehicle.chassis_type", 10);
  node->declare_parameter("vehicle.wheel_base", 1.0);
  node->declare_parameter("control.odom_topic", std::string("/chassis/odom"));
  node->declare_parameter("control.gridmap_topic",
                          std::string("/occupancy_grid"));
  node->declare_parameter("control.forward_follow_distence_max", 2.5);
  node->declare_parameter("control.forward_follow_distence_min", 0.6);
  node->declare_parameter("control.forward_follow_distence_ratio", 2.0);
  node->declare_parameter("control.backward_follow_distence_min", 0.35);
  node->declare_parameter("control.backward_follow_distence_ratio", 1.5);
  node->declare_parameter("control.collision_width_ratio", 2.0);
  node->declare_parameter("control.turn_light_distance", 8.0);
  node->declare_parameter("control.turn_light_angle", 0.2);
  node->declare_parameter("control.slow_cte_min", 0.4);
  node->declare_parameter("control.slow_cte_max", 0.5);
  node->declare_parameter("control.cte_stop", 0.6);
  node->declare_parameter("control.line_slow_cte_min", 0.4);
  node->declare_parameter("control.line_slow_cte_max", 0.5);
  node->declare_parameter("control.line_cte_stop", 1.5);
  node->declare_parameter("control.obstacle_distance", 15.0);
  node->declare_parameter("control.obstacle_distance_back", 2.5);
  node->declare_parameter("control.hermite_ratio", 20.0);
  node->declare_parameter("control.vector_length", 0.6);
  node->declare_parameter("control.agular_ratio_rotate", 0.3);
  node->declare_parameter("control.rotate_ratio", 0.5);
  node->declare_parameter("control.agular_ratio_drive", 1.0);
  node->declare_parameter("control.yaw_tolerance_rotate", 0.18);
  node->declare_parameter("control.no_spin_yaw_tolerance", 0.26);
  node->declare_parameter("control.location_x_tolerance", 2.0);
  node->declare_parameter("control.location_y_tolerance", 0.8);
  node->declare_parameter("control.location_yaw_tolerance", 0.15);
  node->declare_parameter("control.max_linear_drive", 8.0);
  node->declare_parameter("control.max_linear_drive_avoid", 0.5);
  node->declare_parameter("control.hold_brake_time", 5.0);
  node->declare_parameter("control.avoid_off_distance", 0.25);
  node->declare_parameter("control.avoid_distance_max", 12.0);
  node->declare_parameter("control.max_linear_backwards", 0.2);
  node->declare_parameter("control.max_acc", 0.25);
  node->declare_parameter("control.max_deacc", 0.1);
  node->declare_parameter("control.steer_rate", 1.0);
  node->declare_parameter("control.steer_rate_line", 0.6);
  node->declare_parameter("control.boot_min_linear", 0.2);
  node->declare_parameter("control.boot_distance", 0.1);
  node->declare_parameter("control.end_min_linear", 0.1);
  node->declare_parameter("control.end_distance", 0.2);
  node->declare_parameter("control.locate_dead_reckoning_speed", 0.3);
  node->declare_parameter("control.locate_dead_reckoning_deceleration", 0.3);
  node->declare_parameter("control.max_angular", 0.6);
  node->declare_parameter("control.max_steering", 0.758);
  node->declare_parameter("control.max_steering_line", 0.1);
  node->declare_parameter("control.max_steering_with_trailer", 0.758);
  node->declare_parameter("control.steering_angle_offset", 0.0);
  node->declare_parameter("control.stop_distance_obstacle", 8.0);
  node->declare_parameter("control.ignore_stop_distance_topic_override", false);
  node->declare_parameter("control.buffer_distance", 0.0);
  node->declare_parameter("control.lateral_acceleration", 0.6);
  node->declare_parameter("control.deceleration_decelerate", 0.4);
  node->declare_parameter("control.deceleration_ratio", 0.4);
  node->declare_parameter("control.restart_delay", 0.0);
  node->declare_parameter("control.steer_delay", 0.0);
  node->declare_parameter("control.steer_deadzone", 0.0);
  node->declare_parameter("control.keep_reversing_cnt", 10);
  node->declare_parameter("control.auto_takeover_cte", 0.4);
  node->declare_parameter("control.auto_takeover_yaw", 0.785);
  node->declare_parameter("control.auto_takeover_steer_deg", 0.0);
  node->declare_parameter("control.auto_takeover_speed", 0.05);
  node->declare_parameter("control.auto_takeover_stable_cycles", 5);
  node->declare_parameter("control.goal_location_shift", 0.03);
  node->declare_parameter("control.xy_tolerance", 0.2);
  node->declare_parameter("control.avoid_delay", 0.0);
  node->declare_parameter("control.log_file_days", 1);
  node->declare_parameter("control.decelerate_stop_distance", 0.5);
  node->declare_parameter("x", 0.0);
  node->declare_parameter("y", 0.0);
  node->declare_parameter("z", 0.0);
  node->declare_parameter("yaw", 0.0);
  node->declare_parameter("control.path_dis_front", 1.0);
  node->declare_parameter("control.path_dis_threshold", 13);
  node->declare_parameter("control.obs_dis_threshold", 10);
  node->declare_parameter("control.max_change_angle", 45.0);
  node->declare_parameter("control.min_change_angle", 27.0);
  node->declare_parameter("control.keep_dis", 1.0);
  node->declare_parameter("control.new_line_dis", 1.2);
  node->declare_parameter("control.simple_change_lane", false);
  node->declare_parameter("control.change_lane_check_speed", 0.9);
  node->declare_parameter("control.adjust_append_distance_param", 0.8);
  node->declare_parameter("control.check_obs_start_index", 0);
  node->declare_parameter("control.change_lane_delay_time", 0.0);
  node->declare_parameter("control.allow_handle_control", true);
  node->declare_parameter("vehicle.vehicle_width", 1.2);
  node->declare_parameter("vehicle.vehicle_length", 2.5);
  node->declare_parameter("vehicle.base_link2back", 0.75);
  node->declare_parameter("vehicle.left_margin", 0.1);
  node->declare_parameter("vehicle.right_margin", 0.1);
  node->declare_parameter("vehicle.front_margin", 0.0);
  node->declare_parameter("vehicle.rear_margin", 0.0);
  node->declare_parameter("trailer.trailer_width", 0.8);
  node->declare_parameter("control.aeb_lateral_offset", 0.35);
  node->declare_parameter("gridmap_generator.grid_length_x", 20.0);
  node->declare_parameter("gridmap_generator.grid_length_y", 16.0);
  node->declare_parameter("gridmap_generator.grid_position_x", 0.0);
  node->declare_parameter("gridmap_generator.grid_position_y", 0.0);
  node->declare_parameter("gridmap_generator.grid_resolution", 0.05);
  node->declare_parameter("narrow_adapter.enabled", true);
  node->declare_parameter("narrow_adapter.topic",
                          std::string("/local_decision/local_decision_frame"));
  node->declare_parameter("narrow_adapter.message_timeout", 0.5);
  node->declare_parameter("narrow_adapter.max_projection_distance", 5.0);
  node->declare_parameter("narrow_adapter.max_heading_error", 0.52);
  node->declare_parameter("narrow_adapter.max_lateral_offset", 5.0);
  node->declare_parameter("narrow_adapter.max_cycle_path_jump", 0.20);
  node->declare_parameter("narrow_adapter.entry_blend_distance", 0.0);
  node->declare_parameter("narrow_adapter.exit_hold_distance", 0.0);
  node->declare_parameter("narrow_adapter.exit_blend_distance", 4.0);
  node->declare_parameter("narrow_adapter.min_exit_blend_distance", 1.0);
  node->declare_parameter(
      "narrow_adapter.max_vehicle_to_fused_path_distance", 0.8);
  node->declare_parameter("narrow_adapter.max_exit_curvature", 0.5);
  node->declare_parameter("narrow_adapter.activation_confirm_frames", 2);
  node->declare_parameter("narrow_adapter.exit_confirm_frames", 5);
  node->declare_parameter("narrow_adapter.use_recommended_speed", true);
  node->declare_parameter("narrow_adapter.use_safe_speed_limit", true);
  node->declare_parameter("narrow_adapter.stop_on_invalid_passage", true);
  node->declare_parameter("narrow_adapter.stop_on_timeout_inside", true);
  node->declare_parameter("narrow_adapter.allow_reverse", false);
  node->declare_parameter("narrow_adapter.publish_visualization", true);
  node->declare_parameter("dynamic_decision_adapter.enabled", true);
  node->declare_parameter("dynamic_decision_adapter.trajectory_topic",
                          std::string("/local_planner/dynamic_decision_trajectory"));
  node->declare_parameter("dynamic_decision_adapter.decision_topic",
                          std::string("/local_decision/local_decision_frame"));
  node->declare_parameter("dynamic_decision_adapter.preview_margin", 2.0);
  node->declare_parameter("dynamic_decision_adapter.history_distance", 2.0);
  node->declare_parameter("dynamic_decision_adapter.publish_rate", 20.0);
  node->declare_parameter("dynamic_decision_adapter.message_timeout", 0.5);
  node->declare_parameter("dynamic_decision_adapter.recent_stamp_cache_size", 32);
  node->declare_parameter("dynamic_decision_adapter.stop_without_decision", true);
  node->declare_parameter("dynamic_decision_adapter.stop_on_timeout", true);
  node->declare_parameter(
      "dynamic_decision_adapter.follow_target_speed_required", true);

  // 修改：使用ROS2参数系统
  chassistype_ = node->get_parameter("vehicle.chassis_type").as_int();
  vehicle_length_ = node->get_parameter("vehicle.wheel_base").as_double();
  cfg_odom_topic = node->get_parameter("control.odom_topic").as_string();
  cfg_gridmap_topic = node->get_parameter("control.gridmap_topic").as_string();
  narrow_adapter_enabled_ =
      node->get_parameter("narrow_adapter.enabled").as_bool();
  narrow_topic_ = node->get_parameter("narrow_adapter.topic").as_string();
  narrow_message_timeout_ =
      node->get_parameter("narrow_adapter.message_timeout").as_double();
  narrow_max_projection_distance_ =
      node->get_parameter("narrow_adapter.max_projection_distance").as_double();
  narrow_max_heading_error_ =
      node->get_parameter("narrow_adapter.max_heading_error").as_double();
  narrow_max_lateral_offset_ =
      node->get_parameter("narrow_adapter.max_lateral_offset").as_double();
  narrow_max_cycle_path_jump_ =
      node->get_parameter("narrow_adapter.max_cycle_path_jump").as_double();
  narrow_entry_blend_distance_ =
      node->get_parameter("narrow_adapter.entry_blend_distance").as_double();
  narrow_exit_hold_distance_ =
      node->get_parameter("narrow_adapter.exit_hold_distance").as_double();
  narrow_exit_blend_distance_ =
      node->get_parameter("narrow_adapter.exit_blend_distance").as_double();
  narrow_min_exit_blend_distance_ = node->get_parameter(
      "narrow_adapter.min_exit_blend_distance").as_double();
  narrow_max_vehicle_to_fused_path_distance_ = node->get_parameter(
      "narrow_adapter.max_vehicle_to_fused_path_distance").as_double();
  narrow_max_exit_curvature_ = node->get_parameter(
      "narrow_adapter.max_exit_curvature").as_double();
  narrow_activation_confirm_frames_ = static_cast<int>(
      node->get_parameter("narrow_adapter.activation_confirm_frames").as_int());
  narrow_exit_confirm_frames_ = static_cast<int>(
      node->get_parameter("narrow_adapter.exit_confirm_frames").as_int());
  narrow_use_recommended_speed_ =
      node->get_parameter("narrow_adapter.use_recommended_speed").as_bool();
  narrow_use_safe_speed_limit_ =
      node->get_parameter("narrow_adapter.use_safe_speed_limit").as_bool();
  narrow_stop_on_invalid_passage_ =
      node->get_parameter("narrow_adapter.stop_on_invalid_passage").as_bool();
  narrow_stop_on_timeout_inside_ =
      node->get_parameter("narrow_adapter.stop_on_timeout_inside").as_bool();
  narrow_allow_reverse_ =
      node->get_parameter("narrow_adapter.allow_reverse").as_bool();
  narrow_visualization_enabled_ =
      node->get_parameter("narrow_adapter.publish_visualization").as_bool();
  dynamic_decision_adapter_enabled_ =
      node->get_parameter("dynamic_decision_adapter.enabled").as_bool();
  dynamic_decision_trajectory_topic_ = node->get_parameter(
      "dynamic_decision_adapter.trajectory_topic").as_string();
  dynamic_decision_topic_ = node->get_parameter(
      "dynamic_decision_adapter.decision_topic").as_string();
  dynamic_decision_preview_margin_ = node->get_parameter(
      "dynamic_decision_adapter.preview_margin").as_double();
  dynamic_decision_history_distance_ = node->get_parameter(
      "dynamic_decision_adapter.history_distance").as_double();
  dynamic_decision_publish_rate_ = node->get_parameter(
      "dynamic_decision_adapter.publish_rate").as_double();
  dynamic_decision_message_timeout_ = node->get_parameter(
      "dynamic_decision_adapter.message_timeout").as_double();
  dynamic_decision_stamp_cache_size_ = static_cast<size_t>(std::max<int64_t>(
      2, node->get_parameter(
             "dynamic_decision_adapter.recent_stamp_cache_size").as_int()));
  dynamic_decision_stop_without_decision_ = node->get_parameter(
      "dynamic_decision_adapter.stop_without_decision").as_bool();
  dynamic_decision_stop_on_timeout_ = node->get_parameter(
      "dynamic_decision_adapter.stop_on_timeout").as_bool();
  dynamic_decision_follow_speed_required_ = node->get_parameter(
      "dynamic_decision_adapter.follow_target_speed_required").as_bool();
  narrow_message_timeout_ = std::max(0.01, narrow_message_timeout_);
  narrow_max_projection_distance_ =
      std::max(0.01, narrow_max_projection_distance_);
  narrow_max_heading_error_ = std::clamp(narrow_max_heading_error_,
                                         0.01, M_PI);
  narrow_max_lateral_offset_ = std::max(0.01, narrow_max_lateral_offset_);
  narrow_max_cycle_path_jump_ = std::max(0.001,
                                         narrow_max_cycle_path_jump_);
  narrow_entry_blend_distance_ = std::max(0.0,
                                          narrow_entry_blend_distance_);
  narrow_exit_hold_distance_ = std::max(0.0,
                                        narrow_exit_hold_distance_);
  narrow_exit_blend_distance_ = std::max(0.0,
                                         narrow_exit_blend_distance_);
  narrow_min_exit_blend_distance_ = std::max(
      0.1, narrow_min_exit_blend_distance_);
  narrow_max_vehicle_to_fused_path_distance_ = std::max(
      0.01, narrow_max_vehicle_to_fused_path_distance_);
  narrow_max_exit_curvature_ = std::max(0.01,
                                        narrow_max_exit_curvature_);
  narrow_activation_confirm_frames_ = std::max(
      1, narrow_activation_confirm_frames_);
  narrow_exit_confirm_frames_ = std::max(1, narrow_exit_confirm_frames_);
  dynamic_decision_preview_margin_ =
      std::max(0.0, dynamic_decision_preview_margin_);
  dynamic_decision_history_distance_ =
      std::max(0.0, dynamic_decision_history_distance_);
  dynamic_decision_publish_rate_ =
      std::max(1.0, dynamic_decision_publish_rate_);
  dynamic_decision_message_timeout_ =
      std::max(0.01, dynamic_decision_message_timeout_);
  dynamic_decision_gate_state_ = dynamic_decision_adapter_enabled_
      ? DynamicDecisionGateState::NORMAL
      : DynamicDecisionGateState::DISABLED;

  // 继续获取其他参数...
  cfg_forward_followdis_max =
      node->get_parameter("control.forward_follow_distence_max").as_double();
  cfg_forward_followdis_min =
      node->get_parameter("control.forward_follow_distence_min").as_double();
  cfg_forward_followdis_ratio =
      node->get_parameter("control.forward_follow_distence_ratio").as_double();
  cfg_backward_followdis_min =
      node->get_parameter("control.backward_follow_distence_min").as_double();
  cfg_backward_followdis_ratio =
      node->get_parameter("control.backward_follow_distence_ratio").as_double();
  cfg_collision_width_ratio =
      node->get_parameter("control.collision_width_ratio").as_double();
  cfg_turn_light_distance =
      node->get_parameter("control.turn_light_distance").as_double();
  cfg_turn_light_angle =
      node->get_parameter("control.turn_light_angle").as_double();

  cfg_slow_cte_min = node->get_parameter("control.slow_cte_min").as_double();
  cfg_slow_cte_max = node->get_parameter("control.slow_cte_max").as_double();
  cfg_cte_stop = node->get_parameter("control.cte_stop").as_double();  // add

  cfg_line_slow_cte_min =
      node->get_parameter("control.line_slow_cte_min").as_double();
  cfg_line_slow_cte_max =
      node->get_parameter("control.line_slow_cte_max").as_double();
  cfg_line_cte_stop = node->get_parameter("control.line_cte_stop").as_double();

  cfg_obs_dist = node->get_parameter("control.obstacle_distance").as_double();
  cfg_obs_dist_back =
      node->get_parameter("control.obstacle_distance_back").as_double();

  cfg_hermite_ratio = node->get_parameter("control.hermite_ratio").as_double();
  cfg_vector_length = node->get_parameter("control.vector_length").as_double();

  cfg_agular_ratio_rotate =
      node->get_parameter("control.agular_ratio_rotate").as_double();
  cfg_rotate_ratio = node->get_parameter("control.rotate_ratio").as_double();
  cfg_agular_ratio_drive =
      node->get_parameter("control.agular_ratio_drive").as_double();

  cfg_yaw_tolerance_rotate =
      node->get_parameter("control.yaw_tolerance_rotate").as_double();
  cfg_no_spin_yaw_tolerance =
      node->get_parameter("control.no_spin_yaw_tolerance").as_double();

  cfg_location_x_tolerance =
      node->get_parameter("control.location_x_tolerance").as_double();
  cfg_location_y_tolerance =
      node->get_parameter("control.location_y_tolerance").as_double();
  cfg_location_yaw_tolerance =
      node->get_parameter("control.location_yaw_tolerance").as_double();

  cfg_max_linear = node->get_parameter("control.max_linear_drive").as_double();
  cfg_max_linear_avoid =
      node->get_parameter("control.max_linear_drive_avoid").as_double();
  cfg_hold_brake_time =
      node->get_parameter("control.hold_brake_time").as_double();

  cfg_avoid_off_distance =
      node->get_parameter("control.avoid_off_distance").as_double();
  cfg_avoid_distance_max =
      node->get_parameter("control.avoid_distance_max").as_double();
  cfg_max_linear_back =
      node->get_parameter("control.max_linear_backwards").as_double();

  cfg_max_acc = node->get_parameter("control.max_acc").as_double();
  cfg_max_deacc = node->get_parameter("control.max_deacc").as_double();

  cfg_steer_rate = node->get_parameter("control.steer_rate").as_double();
  cfg_steer_rate_line =
      node->get_parameter("control.steer_rate_line").as_double();

  cfg_boot_min_linear =
      node->get_parameter("control.boot_min_linear").as_double();
  cfg_boot_distance = node->get_parameter("control.boot_distance").as_double();
  cfg_end_min_linear =
      node->get_parameter("control.end_min_linear").as_double();
  cfg_end_distance = node->get_parameter("control.end_distance").as_double();

  cfg_locate_dead_reckoning_speed_ =
      node->get_parameter("control.locate_dead_reckoning_speed").as_double();
  cfg_locate_dead_reckoning_deceleration_ =
      node->get_parameter("control.locate_dead_reckoning_deceleration")
          .as_double();
  cfg_max_angular = node->get_parameter("control.max_angular").as_double();

  cfg_max_steering = node->get_parameter("control.max_steering").as_double();
  cfg_max_steering_line =
      node->get_parameter("control.max_steering_line").as_double();
  cfg_max_steering_with_trailer =
      node->get_parameter("control.max_steering_with_trailer").as_double();

  cfg_steering_angle_offset =
      node->get_parameter("control.steering_angle_offset").as_double();

  cfg_stop_distance_obstacle =
      node->get_parameter("control.stop_distance_obstacle").as_double();  // add
  cfg_ignore_stop_distance_topic_override =
      node->get_parameter("control.ignore_stop_distance_topic_override")
          .as_bool();
  cfg_buffer_distance =
      node->get_parameter("control.buffer_distance").as_double();  // add

  cfg_lateral_acceleration =
      node->get_parameter("control.lateral_acceleration").as_double();  // add
  cfg_deceleration_decelerate =
      node->get_parameter("control.deceleration_decelerate")
          .as_double();  // add
  cfg_deceleration_ratio =
      node->get_parameter("control.deceleration_ratio").as_double();

  cfg_restart_delay = node->get_parameter("control.restart_delay").as_double();

  cfg_steer_delay = node->get_parameter("control.steer_delay").as_double();
  cfg_steer_deadzone =
      node->get_parameter("control.steer_deadzone").as_double();

  cfg_keep_reversing_cnt =
      node->get_parameter("control.keep_reversing_cnt").as_int();
  cfg_auto_takeover_cte_ =
      std::max(0.0,
               node->get_parameter("control.auto_takeover_cte").as_double());
  cfg_auto_takeover_yaw_ =
      std::max(0.0,
               node->get_parameter("control.auto_takeover_yaw").as_double());
  cfg_auto_takeover_steer_deg_ =
      std::max(0.0, node->get_parameter("control.auto_takeover_steer_deg")
                        .as_double());
  cfg_auto_takeover_speed_ =
      std::max(0.0,
               node->get_parameter("control.auto_takeover_speed").as_double());
  cfg_auto_takeover_stable_cycles_ = static_cast<unsigned int>(std::max(
      int64_t{1},
      node->get_parameter("control.auto_takeover_stable_cycles").as_int()));
  cfg_goal_location_shift =
      node->get_parameter("control.goal_location_shift").as_double();
  xy_tolerance_ = node->get_parameter("control.xy_tolerance").as_double();
  avoid_delay_ = node->get_parameter("control.avoid_delay").as_double();

  cfg_max_log_files = node->get_parameter("control.log_file_days").as_int();
  cfg_decelerate_stop_distance =
      node->get_parameter("control.decelerate_stop_distance").as_double();
  xy_tolerance_ = std::fmax(xy_tolerance_, 0.05);  // 修改：使用std::fmax
  lidar_x_ = node->get_parameter("x").as_double();
  lidar_y_ = node->get_parameter("y").as_double();
  lidar_z_ = node->get_parameter("z").as_double();
  lidar_yaw_ = node->get_parameter("yaw").as_double();

  auto cloud_cb =
      std::bind(&LocalPathPlanner::cloudCB, this, std::placeholders::_1);
  pointcloud_sub_ = node->create_subscription<sensor_msgs::msg::PointCloud2>(
      "/segmented_cloud_pure", 1, cloud_cb);

  auto changeobs_cb =
      std::bind(&LocalPathPlanner::changeobsCB, this, std::placeholders::_1);
  up_control_sub_ = node->create_subscription<geometry_msgs::msg::PointStamped>(
      "/change_obs", 1, changeobs_cb);

//  // control_log CSV 日志：写到 launch 文件同目录（由环境变量 ROS_LOG_DIR 指定）
//  const char* ros_log_dir_env = std::getenv("ROS_LOG_DIR");
//  const std::string log_folder = (ros_log_dir_env && ros_log_dir_env[0] != '\0')
//                                     ? std::string(ros_log_dir_env)
//                                     : "/opt/leador/data/control";
//  const std::string log_file_name = "control_log";
//  const std::string record_header =
//      "Version,LoopID,Ego_x,Ego_y,Ego_yaw,Ego_steer,Ego_v_raw,Ego_w,Goal_x,Goal_y,Goal_yaw,\
//Near_index,Near_x,Near_y,Follow_index,Follow_x,Follow_y,Follow_y_relative,Follow_dis,Ref_yaw,Obstacle_index,Obstacle_x,Obstacle_y,Obstacle_dis,Stop_distance,\
//Cte,Curvature,Cmd_vel,Cmd_angular,Cmd_throttle,Cmd_steer,Turn_light,ErrorNo,Risk_level,Left_width,Right_width,Avoid,Hold_brake";
//  cfg_max_log_files *= 24;          // 每天24小时
//  const float log_file_size = 6.0;  // MB per file
//  log_data = std::make_unique<RollingLog>(node);
//  log_data->init(log_folder, log_file_name, log_file_size, cfg_max_log_files);
//  log_data->setHeader(record_header);

  strategy_hd_ = std::make_unique<Strategy>();

  // 修改：发布器使用create_publisher
  pub_localTrajectory_ =
      node->create_publisher<nav_msgs::msg::Path>(  // 修改：消息类型
          "/control/predicted_trajectory", 1);
  pub_footPrintRviz_ = node->create_publisher<
      visualization_msgs::msg::MarkerArray>(  // 修改：消息类型
      "/tractor_trailer/foot_print", 1);
  pub_obstacle_ =
      node->create_publisher<geometry_msgs::msg::Point>(  // 修改：消息类型
          "/nav/obstacle_info", 1);
  pub_turn_light_ =
      node->create_publisher<std_msgs::msg::Int16>(  // 修改：消息类型
          "/turn_light", 1);
  pub_footprint_ = node->create_publisher<
      geometry_msgs::msg::PolygonStamped>(  // 修改：消息类型
      "/foot_print", 1);
  pub_control_state_ =
      node->create_publisher<std_msgs::msg::String>(  // 修改：消息类型
          "/control_state", 1);

  // 新增：创建轨迹信息发布器
  trajectory_infos_pub_ =
      node->create_publisher<ld_planning_msgs::msg::TrajectoryInfos>(
          "/trajectory_infos", 10);
  dynamic_decision_trajectory_pub_ =
      node->create_publisher<ld_planning_msgs::msg::TrajectoryInfos>(
          dynamic_decision_trajectory_topic_, rclcpp::QoS(10).reliable());
  dynamic_decision_trajectory_viz_pub_ =
      node->create_publisher<nav_msgs::msg::Path>(
          "/local_planner/debug/dynamic_decision_trajectory", 1);
  dynamic_decision_status_viz_pub_ =
      node->create_publisher<visualization_msgs::msg::MarkerArray>(
          "/local_planner/debug/dynamic_decision_status", 1);

  global_plan_pub_ =
      node->create_publisher<nav_msgs::msg::Path>(  // 修改：消息类型
          "/dwa/global_plan", 1);
  const auto narrow_viz_qos =
      rclcpp::QoS(1).reliable().transient_local();
  narrow_safe_centerline_pub_ = node->create_publisher<nav_msgs::msg::Path>(
      "/local_planner/narrow_safe_centerline", narrow_viz_qos);
  narrow_entry_marker_pub_ =
      node->create_publisher<visualization_msgs::msg::MarkerArray>(
          "/local_planner/narrow_entry_marker", narrow_viz_qos);
  narrow_fused_static_plan_pub_ =
      node->create_publisher<nav_msgs::msg::Path>(
          "/local_planner/narrow_fused_static_plan", narrow_viz_qos);
  narrow_route_plan_pub_ = node->create_publisher<nav_msgs::msg::Path>(
      "/local_planner/narrow_route_plan", narrow_viz_qos);
  narrow_exit_transition_pub_ = node->create_publisher<nav_msgs::msg::Path>(
      "/local_planner/narrow_exit_transition", narrow_viz_qos);
  best_path_tmp_pub1_ =
      node->create_publisher<nav_msgs::msg::Path>(  // 修改：消息类型
          "/planner/best_path_tmp1", 1);
  best_path_tmp_pub2_ =
      node->create_publisher<nav_msgs::msg::Path>(  // 修改：消息类型
          "/planner/best_path_tmp2", 1);
  offset_dis_ = 0.0;

  // 修改：时间获取
  auto now = node->now();
  bag_name_ = "/opt/leador/data/control/" +
              std::to_string(static_cast<int>(now.seconds())) +
              ".bag";  // 修改：使用seconds()

  int tmp_path_dis_threshold, tmp_obs_dis_threshold;
  path_dis_front_ = node->get_parameter("control.path_dis_front").as_double();
  tmp_path_dis_threshold =
      node->get_parameter("control.path_dis_threshold").as_int();
  tmp_obs_dis_threshold =
      node->get_parameter("control.obs_dis_threshold").as_int();
  max_change_angle_ =
      node->get_parameter("control.max_change_angle").as_double();
  min_change_angle_ =
      node->get_parameter("control.min_change_angle").as_double();
  lane_keep_dis_ = node->get_parameter("control.keep_dis").as_double();
  new_line_dis_ = node->get_parameter("control.new_line_dis").as_double();
  simple_change_lane_ =
      node->get_parameter("control.simple_change_lane").as_bool();
  change_lane_check_speed_ =
      node->get_parameter("control.change_lane_check_speed").as_double();
  adjust_append_distance_param_ =
      node->get_parameter("control.adjust_append_distance_param").as_double();

  if (new_line_dis_ > cfg_cte_stop * 0.7) new_line_dis_ = cfg_cte_stop * 0.7;
  check_obs_start_index_ =
      node->get_parameter("control.check_obs_start_index").as_int();
  if (node) {
	  LOG(INFO) << "check_obs_start_index_: " << check_obs_start_index_;
	  LOG(INFO) << "new_line_dis: " << std::fixed << std::setprecision(6) << new_line_dis_;
	  LOG(INFO) << "path_dis_front: " << std::fixed << std::setprecision(6) << path_dis_front_;
	  LOG(INFO) << "change_lane_check_speed: " << std::fixed << std::setprecision(6) << change_lane_check_speed_;
  }
  change_lane_failed_time_ = 0;
  obs_close_time_ = 0;
  replan_failed_time_ = 0;

  tmp_plan_count_ = 0;
  back_line_keep_ = true;

  max_change_angle_ = std::fabs(max_change_angle_);  // 修改：使用std::fabs
  if (max_change_angle_ > 80) max_change_angle_ = 80;
  if (max_change_angle_ < 10) max_change_angle_ = 10;

  min_change_angle_ = std::fabs(min_change_angle_);
  if (min_change_angle_ > 80) min_change_angle_ = 80;
  if (min_change_angle_ < 10) min_change_angle_ = 10;

  if (max_change_angle_ < min_change_angle_) {
    std::swap(max_change_angle_, min_change_angle_);  // 修改：使用std::swap
  }

  LOG(INFO) << "max_change_angle: " << std::fixed << std::setprecision(3) << max_change_angle_ << "  min_change_angle: " << min_change_angle_;

  path_dis_threshold_ = tmp_path_dis_threshold;
  obs_dis_threshold_ = tmp_obs_dis_threshold;

  LOG(INFO) << "path_dis_threshold: " << path_dis_threshold_ << "  obs_dis_threshold: " << obs_dis_threshold_;
  LOG(INFO) << "path_dis_threshold_: " << path_dis_threshold_ << " obs_dis_threshold_:" << obs_dis_threshold_;

  up_b_ = 30.0;
  down_b_ = -5.0;
  left_b_ = 10.0;
  right_b_ = -10.0;
  map_radius_ = 7.0;

  local_cost_map_.resize(352);
  for (int i = 0; i < static_cast<int>(local_cost_map_.size());
       i++)  // 修改：使用static_cast
  {
    local_cost_map_[i] = std::vector<uint8_t>(202, 254);
  }

  change_lane_delay_time_ =
      node->get_parameter("control.change_lane_delay_time").as_double();
  last_sleep_time_ = node->now();   // 修改：使用node->now()
  start_delay_time_ = node->now();  // 修改：使用node->now()
  need_time_delay_ = false;

  // ========== 调试使能2：非move_base传感器接口 ==========
  // debug_enable_2=1 时跳过真实传感器订阅，改用仿真定时器填充数据
  if (debug_enable_2_ == 0) {
    // 修改：创建其他订阅器
    auto chassis_cb = std::bind(&LocalPathPlanner::chassisCallback, this,
                                std::placeholders::_1);
    chassis_info_sub_ =
        node->create_subscription<vcu_msgs::msg::ChassisInfo>(  // 修改：消息类型
            "/chassis_info", 1, chassis_cb);

    auto contour_cb = std::bind(&LocalPathPlanner::contourCallback, this,
                                std::placeholders::_1);
    contour_sub_ = node->create_subscription<
        std_msgs::msg::Float64MultiArray>(  // 修改：消息类型
        "/footprint_switch", 1, contour_cb);

    auto stop_distance_cb = std::bind(&LocalPathPlanner::stopDistanceCallback,
                                      this, std::placeholders::_1);
    stop_distance_sub_ =
        node->create_subscription<std_msgs::msg::Float64>(  // 修改：消息类型
            "/stop_distance", 1, stop_distance_cb);

    auto cte_stop_cb = std::bind(&LocalPathPlanner::cteStopCallback, this,
                                 std::placeholders::_1);
    cte_stop_sub_ =
        node->create_subscription<std_msgs::msg::Float64>(  // 修改：消息类型
            "/cte_switch", 1, cte_stop_cb);

    auto odom_cb =
        std::bind(&LocalPathPlanner::odomCallback, this, std::placeholders::_1);
    odom_sub_ =
        node->create_subscription<nav_msgs::msg::Odometry>(  // 修改：消息类型
            cfg_odom_topic, 1, odom_cb);

    auto locate_type_cb = std::bind(&LocalPathPlanner::locateTypeCallback, this,
                                    std::placeholders::_1);
    locate_type_sub_ =
        node->create_subscription<std_msgs::msg::UInt8>(  // 修改：消息类型
            "/locate_type", 1, locate_type_cb);

    auto lidar_pose_cb = std::bind(&LocalPathPlanner::lidarPoseCallback, this,
                                   std::placeholders::_1);
    lidar_pose_sub_ = node->create_subscription<
        location_msgs::msg::Location>(  // 修改：消息类型
        "/pose", 1, lidar_pose_cb);

    auto gridmap_cb = std::bind(&LocalPathPlanner::gridmapCallback, this,
                                std::placeholders::_1);
    gridmap_sub_ = node->create_subscription<
        nav_msgs::msg::OccupancyGrid>(  // 修改：消息类型
        cfg_gridmap_topic, 1, gridmap_cb);

    auto risk_cb =
        std::bind(&LocalPathPlanner::riskCallback, this, std::placeholders::_1);
    risk_sub_ =
        node->create_subscription<std_msgs::msg::UInt8>(  // 修改：消息类型
            "/up_control_stop", 1, risk_cb);

    auto risk_all_cb = std::bind(&LocalPathPlanner::riskAllCallback, this,
                                 std::placeholders::_1);
    risk_all_sub_ =
        node->create_subscription<std_msgs::msg::UInt8>(  // 修改：消息类型
            "/up_control_stop_all", 1, risk_all_cb);

    auto rain_grade_cb = std::bind(&LocalPathPlanner::rainGradeCallback, this,
                                   std::placeholders::_1);
    rain_grade_sub_ = node->create_subscription<
        ld_sensor_msgs::msg::RainGuage>(  // 修改：消息类型
        "/rain/gauge", 1, rain_grade_cb);

    auto tele_type_cb =
        std::bind(&LocalPathPlanner::tele_typeCB, this, std::placeholders::_1);
    tele_type_sub_ = node->create_subscription<
        std_msgs::msg::UInt8MultiArray>(  // 修改：消息类型
        "/chassis/state", 1, tele_type_cb);

    auto e_stop_cb =
        std::bind(&LocalPathPlanner::eStopCallback, this, std::placeholders::_1);
    e_stop_sub_ =
        node->create_subscription<std_msgs::msg::UInt16>(  // 修改：消息类型
            "/trouble/diagnose", 1, e_stop_cb);

    // 新增：创建控制反馈订阅器
    auto control_feedback_cb = std::bind(
        &LocalPathPlanner::controlFeedbackCallback, this, std::placeholders::_1);
    control_feedback_sub_ =
        node->create_subscription<ld_control_feedback_msgs::msg::ControlFeedback>(
            "/control_feedback", 10, control_feedback_cb);

	LOG(INFO) << "[DEBUG_ENABLE_2=0] 已订阅真实传感器接口: odom/gridmap/pose/chassis/cloud 等";
  } else {
    // debug_enable_2=1：仿真传感器数据，不订阅真实接口
    // 立即注入仿真初始状态（无障碍物空地图、匀速行驶odom）
    // 这里仅做标志，实际注入由 sim_timer_2_ 定时完成
	  LOG(WARNING) << "[DEBUG_ENABLE_2=1] 已屏蔽真实传感器接口，将使用内部仿真数据 "
		  "(odom=0.5m/s匀速, gridmap=无障碍物, pose=随路径推进, "
		  "chassis/cloud=空数据)";
  }

  nav_allow_ =
      node->create_publisher<std_msgs::msg::Bool>("/nav/allow_continue_nav", 1);

  allow_handle_control_ =
      node->get_parameter("control.allow_handle_control").as_bool();
  is_handle_control_ = false;
  chassis_width_min_ = node->get_parameter("vehicle.vehicle_width").as_double();
  chassis_length_min_ = node->get_parameter("vehicle.vehicle_length").as_double();

  chassis_baselink2back_min_ =
      node->get_parameter("vehicle.base_link2back").as_double();

  left_margin_ = node->get_parameter("vehicle.left_margin").as_double();
  right_margin_ = node->get_parameter("vehicle.right_margin").as_double();
  front_margin_ = node->get_parameter("vehicle.front_margin").as_double();
  rear_margin_ = node->get_parameter("vehicle.rear_margin").as_double();

  double trailer_width = chassis_width_min_;
  trailer_width = node->get_parameter("trailer.trailer_width").as_double();

  double aeb_lateral_offset = 0.35;
  aeb_lateral_offset =
      node->get_parameter("control.aeb_lateral_offset")
          .as_double();

  chassis_width_min_ =
      std::fmax(chassis_width_min_, trailer_width);  // 修改：使用std::fmax

  chassis_baselink2back_min_ += rear_margin_;
  chassis_length_ = chassis_length_min_ + front_margin_ + rear_margin_;
  chassis_width_ = chassis_width_min_ + 2.0 * aeb_lateral_offset +
                   left_margin_ + right_margin_;

  chassis_baselink2back_ = chassis_baselink2back_min_;
  chassis_left_width_ = 0.5 * chassis_width_;
  chassis_right_width_ = 0.5 * chassis_width_;
  if (node) {
	  LOG(INFO) << "pp-controller: new left " << std::fixed << std::setprecision(6) << chassis_left_width_;
	  LOG(INFO) << "pp-controller: new right " << std::fixed << std::setprecision(6) << chassis_right_width_;
  }
  double grid_length_x, grid_length_y, grid_position_x, grid_position_y,
      grid_resolution;
  grid_length_x =
      node->get_parameter("gridmap_generator.grid_length_x").as_double();
  grid_length_y =
      node->get_parameter("gridmap_generator.grid_length_y").as_double();
  grid_position_x =
      node->get_parameter("gridmap_generator.grid_position_x").as_double();
  grid_position_y =
      node->get_parameter("gridmap_generator.grid_position_y").as_double();
  resolution_ =
      node->get_parameter("gridmap_generator.grid_resolution").as_double();

  cv_height_ = static_cast<int>(grid_length_y / resolution_) +
               2;  // 修改：使用static_cast
  cv_width_ = static_cast<int>(grid_length_x / resolution_) + 2;
  originx_ = -grid_length_x * 0.5 + grid_position_x;
  originy_ = -grid_length_y * 0.5 - grid_position_y;

  cv_map_ = cv::Mat::zeros(cv_height_, cv_width_, CV_8U);
  cv_canvas_ = cv::Mat::zeros(cv_height_, cv_width_, CV_8U);
  cv_check_map_ = cv::Mat::zeros(cv_height_, cv_width_, CV_8U);

  tf_buffer_ = tf;  // 修改：使用tf2_ros::Buffer
  gridmap_time_ = node->now();  // 初始化栅格地图时间，与节点时钟一致

  {
    std::lock_guard<std::mutex> lk(reached_flags_mutex_);
    goal_reached_     = false;
    planning_reached_ = false;
    control_reached_  = false;
  }
  is_with_trailer = false;
  is_with_trailer_static = false;

  loop_id_ = 0;
  last_speed_set = 0.0;
  last_steer_set = 0.0;
  cfg_max_linear_avoid = std::fmin(cfg_max_linear_avoid, cfg_max_linear);
  cfg_agular_ratio_rotate = std::fmin(cfg_agular_ratio_rotate, cfg_max_angular);
  cfg_max_steering_with_trailer =
      std::fmin(cfg_max_steering_with_trailer, cfg_max_steering);

  cfg_line_slow_cte_min = std::fmin(cfg_slow_cte_min, cfg_line_slow_cte_min);
  cfg_line_slow_cte_max = std::fmin(cfg_slow_cte_max, cfg_line_slow_cte_max);
  cfg_line_cte_stop = cfg_cte_stop;

  close_index = 0;

  obstacle_index_ = -1;
  obstacle_distance_ = -1.0;

  e_stop_ = false;        // 车辆急停按钮
  e_stop_first_ = false;  // 导航异常急停（如定位异常）
  hold_brake_ = false;
  risk_ = 0;
  rain_grade_ = 0;
  risk_first_ = 0;
  risk_second_ = 0;
  hold_brake_count_ = 0;
  locate_type_ = 0;
  lidar_locate_state_ = 0;
  locate_state_ = 0;
  cfg_max_deacc = std::fmax(cfg_max_deacc, 6.0);  // 修改：使用std::fmax

  set_cte_stop = cfg_cte_stop;
  global_velocity.stop_distance_obstacle_ = cfg_stop_distance_obstacle;
  LOG(INFO) << "[STOP_DISTANCE_CONFIG] yaml_value=" << std::fixed
            << std::setprecision(3) << cfg_stop_distance_obstacle
            << " m, ignore_topic_override=" << std::boolalpha
            << cfg_ignore_stop_distance_topic_override;
  global_velocity.buffer_distance_ = cfg_buffer_distance;
  global_velocity.lateral_acceleration_ =
      std::fabs(cfg_lateral_acceleration);  // 修改：使用std::fabs
  global_velocity.deceleration_decelerate_ =
      std::fabs(cfg_deceleration_decelerate);

  global_velocity.start_vel_ = std::fabs(cfg_boot_min_linear);
  global_velocity.start_vel_distance_ = std::fabs(cfg_boot_distance);
  global_velocity.goal_vel_ = std::fabs(cfg_end_min_linear);
  global_velocity.goal_vel_distance_ = std::fabs(cfg_end_distance);

  global_velocity.max_vel_ = std::fabs(cfg_max_linear);
  global_velocity.acceleration_ = std::fabs(cfg_max_acc);
  global_velocity.deceleration_stop_ = std::fabs(cfg_max_deacc);
  global_velocity.restart_delay_ = std::fabs(cfg_restart_delay);
  global_velocity.decelerate_stop_distance_ = cfg_decelerate_stop_distance;

  version_ = 10.710;
  if (node)
	  LOG(INFO) << "pp-controller: init done!";

  LOG(INFO) << "pp-controller: init done!";

  // ========== 初始化 move_base ROS2 接口（受 debug_enable_1 控制）==========
  if (debug_enable_1_ == 0) {
    // debug_enable_1=0：启用真实 move_base 接口
    // 1. 订阅 PlanningInput（来自 move_base，ld_decider_msgs）
    planning_input_sub_ =
        node->create_subscription<ld_decider_msgs::msg::PlanningInput>(
            "/local_planner/planning_input", 1,
            std::bind(&LocalPathPlanner::onPlanningInput, this,
                      std::placeholders::_1));
	LOG(INFO) << "[DEBUG_ENABLE_1=0] Subscribed to /local_planner/planning_input";

    // 2. 订阅 DeciderOutput（来自 move_base，ld_decider_msgs）
    decider_output_sub_ =
        node->create_subscription<ld_decider_msgs::msg::DeciderOutput>(
            "/local_planner/decider_output", 1,
            std::bind(&LocalPathPlanner::onDeciderOutput, this,
                      std::placeholders::_1));
	LOG(INFO) << "[DEBUG_ENABLE_1=0] Subscribed to /local_planner/decider_output";

    // 3. 发布 PlanningResult（给 move_base，ld_decider_msgs）
    planning_result_pub_ =
        node->create_publisher<ld_decider_msgs::msg::PlanningResult>(
            "/local_planner/planning_result", 10);
	LOG(INFO) << "[DEBUG_ENABLE_1=0] Publisher created on /local_planner/planning_result";

	LOG(INFO) << "[DEBUG_ENABLE_1=0] move_base interface initialized successfully";
  } else {
    // debug_enable_1=1：屏蔽真实 move_base 接口，用内部仿真定时器替代
    // PlanningResult 发布器仍然创建（供仿真调试时查看输出）
    planning_result_pub_ =
        node->create_publisher<ld_decider_msgs::msg::PlanningResult>(
            "/local_planner/planning_result", 10);

	LOG(WARNING) << "[DEBUG_ENABLE_1=1] 已屏蔽真实move_base接口，将用内部仿真定时器"
		"周期触发 planning_input + decider_output 回调";

    // 构建仿真全局路径（20m直线）并注入
    buildSimGlobalPath();

    // 启动仿真定时器1：100ms周期，模拟move_base planning_input触发（10Hz）
    sim_timer_1_ = node->create_wall_timer(
        std::chrono::milliseconds(100),
        std::bind(&LocalPathPlanner::simMovebaseTimer, this));
	LOG(INFO) << "[DEBUG_ENABLE_1=1] 仿真move_base定时器已启动(100ms/10Hz)";
  }

  if (narrow_adapter_enabled_ || dynamic_decision_adapter_enabled_) {
    local_decision_callback_group_ = node->create_callback_group(
        rclcpp::CallbackGroupType::MutuallyExclusive);
  }

  rclcpp::SubscriptionOptions local_decision_subscription_options;
  local_decision_subscription_options.callback_group =
      local_decision_callback_group_;

  if (narrow_adapter_enabled_) {
    narrow_passage_sub_ = node->create_subscription<
        ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>(
        narrow_topic_, rclcpp::QoS(10).best_effort().durability_volatile(),
        std::bind(&LocalPathPlanner::narrowPassageCallback, this,
                  std::placeholders::_1),
        local_decision_subscription_options);
    LOG(INFO) << "[local_decision_adapter] subscribed: " << narrow_topic_
              << ", qos=best_effort, callback_group=dedicated";
    LOG(INFO) << "[NARROW_CONFIG] timeout=" << narrow_message_timeout_
              << " projection=" << narrow_max_projection_distance_
              << " heading=" << narrow_max_heading_error_
              << " lateral=" << narrow_max_lateral_offset_
              << " cycle_jump=" << narrow_max_cycle_path_jump_
              << " blend(entry/hold/exit)=" << narrow_entry_blend_distance_
              << "/" << narrow_exit_hold_distance_ << "/"
              << narrow_exit_blend_distance_
              << " min_exit=" << narrow_min_exit_blend_distance_
              << " vehicle_to_centerline="
              << narrow_max_vehicle_to_fused_path_distance_
              << " max_exit_curvature=" << narrow_max_exit_curvature_
              << " confirm(enter/exit)=" << narrow_activation_confirm_frames_
              << "/" << narrow_exit_confirm_frames_
              << " stop(invalid/timeout)=" << narrow_stop_on_invalid_passage_
              << "/" << narrow_stop_on_timeout_inside_
              << " allow_reverse=" << narrow_allow_reverse_;
  }
  if (dynamic_decision_adapter_enabled_ &&
      (!narrow_adapter_enabled_ || dynamic_decision_topic_ != narrow_topic_)) {
    dynamic_decision_sub_ = node->create_subscription<
        ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>(
        dynamic_decision_topic_,
        rclcpp::QoS(10).best_effort().durability_volatile(),
        std::bind(&LocalPathPlanner::dynamicDecisionCallback, this,
                  std::placeholders::_1),
        local_decision_subscription_options);
    LOG(INFO) << "[DYNAMIC_CONFIG] decision subscribed: "
              << dynamic_decision_topic_;
  }
  if (dynamic_decision_adapter_enabled_) {
    const auto period = std::chrono::milliseconds(static_cast<int>(
        std::max(1.0, 1000.0 / dynamic_decision_publish_rate_)));
    dynamic_decision_trajectory_timer_ = node->create_wall_timer(
        period, [this]() {
          std::lock_guard<std::mutex> lock(movebase_interface_mutex_);
          publishDynamicDecisionTrajectory();
          publishDynamicDecisionStatus();
        });
    LOG(INFO) << "[DYNAMIC_CONFIG] topic="
              << dynamic_decision_trajectory_topic_
              << ", decision_topic=" << dynamic_decision_topic_
              << ", preview_margin=" << dynamic_decision_preview_margin_
              << ", history_distance=" << dynamic_decision_history_distance_
              << ", rate=" << dynamic_decision_publish_rate_
              << ", timeout=" << dynamic_decision_message_timeout_
              << ", stamp_cache=" << dynamic_decision_stamp_cache_size_;
  }

  // ========== 调试使能2：仿真传感器定时器（若已在上方创建了实际订阅则不再需要）==========
  if (debug_enable_2_ == 1) {
    // 启动仿真定时器2：50ms周期，模拟odom/gridmap/pose/chassis（20Hz）
    sim_timer_2_ = node->create_wall_timer(
        std::chrono::milliseconds(50),
        std::bind(&LocalPathPlanner::simSensorTimer, this));
	LOG(INFO) << "[DEBUG_ENABLE_2=1] 仿真传感器定时器已启动(50ms/20Hz)";
  }
  et7_diagnostics::Work initialized(module_diagnostics_, "local_planner", "INITIALIZATION", 0.0, false);
  initialized.complete("OK", "INITIALIZED_IDLE");
}
void LocalPathPlanner::tele_typeCB(
    const std_msgs::msg::UInt8MultiArray::SharedPtr
        goal)  // 修改：消息类型和指针类型
{
  if (goal->data.empty()) {
    auto node = node_;  // 修改：获取节点指针
    if (node)
		LOG(INFO) << "chassis state empty";
    return;
  }
  // 与 PlanningInput/DeciderOutput 串行修改活动路径、最近点及接管状态。
  std::lock_guard<std::mutex> lock(movebase_interface_mutex_);
  if (is_handle_control_ && goal->data[0] == 1) {
    auto node = node_;
    if (node) {
		LOG(WARNING) << "[控制异常] 底盘模式切换: 手动->自动, data[0]=" << goal->data[0];
		LOG(WARNING) << "[自动接管触发] ego=(" << std::fixed
		             << std::setprecision(3) << robot_pose.x << ","
		             << robot_pose.y << ",yaw=" << robot_pose.yaw << ")"
		             << ", real_speed=" << robot_real_speed_
		             << ", real_steer_deg=" << robot_steer_angle_
		             << ", old_near_idx=" << point_index_nearest
		             << ", old_follow_idx=" << point_index_follow
		             << ", active_plan_size=" << global_plan_.size()
		             << ", static_plan_size=" << static_global_plan_.size()
		             << ", global_path_size=" << global_path_size_
		             << ", extended_begin=" << extended_begin_index_
		             << ", is_first_fixed=" << is_first_fixed_
		             << ", is_avoid=" << is_avoid_
		             << ", hold_brake=" << hold_brake_
		             << ", limit(cte,yaw,steer,speed,stable)=("
		             << cfg_auto_takeover_cte_ << ","
		             << cfg_auto_takeover_yaw_ << ","
		             << cfg_auto_takeover_steer_deg_ << ","
		             << cfg_auto_takeover_speed_ << ","
		             << cfg_auto_takeover_stable_cycles_ << ")";
    }

    // 手动驾驶可能已经改变车辆位置、航向和实际轮角。旧的绕障路径、
    // 最近点以及“起步已对准”状态均不能跨越本次自动接管继续使用。
    auto_takeover_pending_ = true;
    auto_takeover_stable_count_ = 0;
    auto_takeover_wait_count_ = 0;
    is_first_fixed_ = false;
    is_start_rotate_direc_no_set_ = true;
    point_index_nearest = 0;
    point_index_follow = 0;
    last_speed_set = 0.0;
    // 与底盘真实轮角同步，不能把软件历史角直接清零。
    last_steer_set = robot_steer_angle_ * M_PI / 180.0;
    hold_brake_ = true;
    hold_brake_count_ = 0;
    resetAvoidanceState(/*restore_static_plan=*/true, "manual_to_auto");
    has_last_planning_result_ = false;
    away_from_path_cnt = 0;
  }
  if (!is_handle_control_ && goal->data[0] != 1) {
    auto node = node_;
    if (node) {
		LOG(WARNING) << "[控制异常] 底盘模式切换: 自动->手动, data[0]=" << goal->data[0];
    }
    auto_takeover_pending_ = false;
    auto_takeover_stable_count_ = 0;
    auto_takeover_wait_count_ = 0;
  }
  if (goal->data[0] == 1)
    is_handle_control_ = false;
  else
    is_handle_control_ = true;

  if (goal->data.size() >= 3) {
    if (goal->data[2] == 1) {
      is_with_trailer = true;
    } else {
      is_with_trailer = false;
    }
  }
}

void LocalPathPlanner::updateVehiclePoseState(
    const geometry_msgs::msg::Pose& vehicle_pose) {
  current_pose_ = vehicle_pose;
  current_pose_.position.z = 0.0;
  robot_pose.x = vehicle_pose.position.x;
  robot_pose.y = vehicle_pose.position.y;
  robot_pose.yaw = tf2::getYaw(vehicle_pose.orientation);
  tf2::Quaternion quat;
  quat.setRPY(0.0, 0.0, robot_pose.yaw);
  current_pose_.orientation = tf2::toMsg(quat);
}

void LocalPathPlanner::resetAvoidanceState(bool restore_static_plan,
                                           const char* reason) {
  is_avoid_ = false;
  is_avoid_wait_ = false;
  replan_failed_time_ = 0;
  obs_close_time_ = 0;
  change_lane_failed_time_ = 0;
  obstacle_index_ = -1;
  obstacle_distance_ = -1.0;
  obstacle_static_global_type_ = 0;
  planning_hold_required_ = false;
  planning_hold_reason_ = PlanningHoldReason::NONE;

  if (restore_static_plan && !static_global_plan_.empty()) {
    global_plan_ = static_global_plan_;
    const size_t static_control_size =
        (has_extended_segment_ && extended_begin_index_ > 0)
            ? std::min(static_global_plan_.size(),
                       static_cast<size_t>(extended_begin_index_))
            : static_global_plan_.size();
    global_path_size_ = static_cast<unsigned int>(static_control_size);
  }
  LOG(WARNING) << "[绕障状态复位] reason=" << reason
               << ", restore_static_plan=" << restore_static_plan
               << ", plan_size=" << global_plan_.size()
               << ", effective_size=" << global_path_size_;
}

void LocalPathPlanner::changeobsCB(
    const geometry_msgs::msg::PointStamped::SharedPtr
        point)  // 修改：消息类型和指针类型
{
  obs_dis_threshold_ =
      static_cast<unsigned int>(point->point.x);  // 修改：添加类型转换
  path_dis_threshold_ = obs_dis_threshold_ - 1;

  auto node = node_;  // 修改：获取节点指针
  if (node) {
	  LOG(INFO) << "change obs dis to " << obs_dis_threshold_;
	  LOG(INFO) << "changeobsCB:path_dis_threshold_:" << path_dis_threshold_ << " obs_dis_threshold_:" << obs_dis_threshold_;
  }
}

void LocalPathPlanner::cloudCB(const sensor_msgs::msg::PointCloud2::SharedPtr
                                   point)  // 修改：消息类型和指针类型
{
  // PCL 1.12 的 transformPointCloud() 无法安全处理 width=0、height=1
  // 的合法空 PointCloud2，会在计算输出布局时触发 SIGFPE。空点云在无障碍
  // 场景中是正常输入，直接清空障碍缓存即可。
  if (point->width == 0 || point->height == 0 || point->data.empty()) {
    obs_points_.clear();
    LOG_EVERY_N(INFO, 500)
        << "[INPUT /segmented_cloud_pure] empty cloud, obstacle cache cleared";
    return;
  }

  pcl::PointCloud<pcl::PointXYZ> tmp;
  pcl::fromROSMsg(*point, tmp);
  std::vector<int> mapping;

  pcl::removeNaNFromPointCloud(tmp, tmp, mapping);  // 必须要移除NAN点

  if (tmp.empty()) {
    obs_points_.clear();
    return;
  }

  Eigen::Affine3f transform_1 = Eigen::Affine3f::Identity();
  transform_1.translation() << lidar_x_, lidar_y_, lidar_z_;
  transform_1.rotate(Eigen::AngleAxisf(lidar_yaw_, Eigen::Vector3f::UnitZ()));
  pcl::transformPointCloud(tmp, obs_points_, transform_1);

  // [输入] 点云数据接收日志（低频打印，避免刷屏）
  LOG_EVERY_N(INFO, 500) << "[INPUT /segmented_cloud_pure] raw_pts=" << (point->width * point->height) << ", valid_pts=" << obs_points_.size() << ", frame=" << point->header.frame_id;
}

void LocalPathPlanner::contourCallback(
    const std_msgs::msg::Float64MultiArray::SharedPtr
        msg)  // 修改：消息类型和指针类型
{
  // msg->data数组大小固定为4，依次代表左右前后到车中心的距离
  if (msg->data.size() == 4) {
    double baselink2front = chassis_length_ - chassis_baselink2back_;
    chassis_left_width_ =
        msg->data[0] >= 0.0 ? msg->data[0] : 0.5 * chassis_width_;
    chassis_right_width_ =
        msg->data[1] >= 0.0 ? msg->data[1] : 0.5 * chassis_width_;
    chassis_baselink2back_ =
        msg->data[3] >= 0.0 ? msg->data[3] : chassis_baselink2back_min_;
    chassis_length_ = (msg->data[2] >= 0.0 ? msg->data[2] : baselink2front) +
                      chassis_baselink2back_;
	// [输入] 底盘轮廓动态更新日志
	LOG_EVERY_N(INFO, 10) << "[INPUT /footprint_switch] 底盘轮廓更新: "
		<< "left=" << std::fixed << std::setprecision(3) << chassis_left_width_
		<< ", right=" << chassis_right_width_
		<< ", front=" << (chassis_length_ - chassis_baselink2back_)
		<< ", back=" << chassis_baselink2back_
		<< ", total_len=" << chassis_length_;
  } else {
	  LOG(WARNING) << "[INPUT /footprint_switch] 数据长度异常: size=" << msg->data.size() << " (期望4)";
  }
}

void LocalPathPlanner::stopDistanceCallback(
    const std_msgs::msg::Float64::SharedPtr msg)  // 修改：消息类型和指针类型
{
  if (cfg_ignore_stop_distance_topic_override) {
    // The topic remains subscribed for diagnostics, but the configured value is
    // authoritative while override suppression is enabled.
    global_velocity.stop_distance_obstacle_ = cfg_stop_distance_obstacle;
    LOG_EVERY_N(INFO, 10)
        << "[INPUT /stop_distance] 话题覆盖已屏蔽: received=" << std::fixed
        << std::setprecision(3) << msg->data
        << " m, keep_yaml_value=" << cfg_stop_distance_obstacle << " m";
    return;
  }

  if (msg->data >= 0.1) {
    // global_velocity.stop_distance_obstacle_ = std::fmax(msg->data,
    // cfg_stop_distance_obstacle);  // 修改：使用std::fmax
    global_velocity.stop_distance_obstacle_ = msg->data;
    // [输入] 障碍物停车距离动态更新日志
	LOG_EVERY_N(INFO, 10) << "[INPUT /stop_distance] 障碍停车距离更新: " << std::fixed << std::setprecision(3) << global_velocity.stop_distance_obstacle_ << " m";
  } else {
	  LOG_EVERY_N(INFO, 10) << "[INPUT /stop_distance] 值过小(" << std::fixed << std::setprecision(3) << msg->data << ")被忽略, 保持原值" << std::setprecision(3) << global_velocity.stop_distance_obstacle_;
  }
}

void LocalPathPlanner::cteStopCallback(
    const std_msgs::msg::Float64::SharedPtr msg)  // 修改：消息类型和指针类型
{
  double old_cte_stop = set_cte_stop;
  if (msg->data > 0.001) {
    set_cte_stop = msg->data;
  } else {
    set_cte_stop = cfg_cte_stop;
  }
  // [输入] 横向误差停车阈值动态更新日志
  if (std::fabs(set_cte_stop - old_cte_stop) > 0.001) {
	  LOG(INFO) << "[INPUT /cte_switch] 横偏停车阈值更新: " << std::fixed << std::setprecision(3) << old_cte_stop << " -> " << std::setprecision(3) << set_cte_stop << " m (raw=" << msg->data << ")";
  }
}

void LocalPathPlanner::chassisCallback(
    const vcu_msgs::msg::ChassisInfo::SharedPtr
        msg)  // 修改：消息类型和指针类型
{
  robot_steer_angle_ = msg->real_angle;
  control_log.ego_steer =
      std::fmin(robot_steer_angle_, 100.0);
  // [deleted] chassis_info per-msg log (20Hz, MONITOR already has steering info)
  // LOG(INFO) << "[INPUT /chassis_info] real_angle=" << std::fixed << std::setprecision(3) << robot_steer_angle_ << " rad";
}

void LocalPathPlanner::odomCallback(
    const nav_msgs::msg::Odometry::SharedPtr msg)  // 修改：消息类型和指针类型
{
  robot_raw_speed_ = msg->twist.twist.linear.x;
  // imposible value
  if ((robot_raw_speed_ > 2 * cfg_max_linear) ||
      (robot_raw_speed_ < -2 * cfg_max_linear_back) ||
      (direct_ == 1 && robot_raw_speed_ < 0) ||
      (direct_ == 2 && robot_raw_speed_ > 0)) {
    auto node = node_;
    if (node)
		LOG(WARNING) << "ERRORCODE007 [输入异常] odom速度异常被过滤: raw_speed=" << std::fixed << std::setprecision(3) << robot_raw_speed_ << ", cfg_max=" << cfg_max_linear << ", cfg_max_back=" << cfg_max_linear_back << ", direct=" << direct_;
    return;
  }
  // robot_real_speed_ is not stable, do filter

  /*
  speed_filter_arry[speed_filter_arry_index++] = msg->twist.twist.linear.x;
  if(speed_filter_arry_index >= SPEED_FILTER_SIZE)
          speed_filter_arry_index = 0;

  double speed = 0;
  for(int i=0; i<SPEED_FILTER_SIZE; i++)
          speed += speed_filter_arry[i];
  speed /= double(SPEED_FILTER_SIZE);
  */
  double ratio = 0.3;
  double speed = ratio * robot_real_speed_ + (1.0 - ratio) * robot_raw_speed_;
  if ((direct_ == 1 && speed < 0) || (direct_ == 2 && speed > 0)) {
    speed = -speed;
  }

  robot_real_speed_ = speed;
  global_velocity.current_vel_ = robot_real_speed_;
}

void LocalPathPlanner::locateTypeCallback(
    const std_msgs::msg::UInt8::SharedPtr msg)  // 修改：消息类型和指针类型
{
  // 2: gps       3: dead reckoning
  uint8_t old_locate_type = locate_type_;
  locate_type_ = static_cast<uint8_t>(msg->data);  // 修改：添加类型转换
  // [输入] 定位类型变更日志
  if (locate_type_ != old_locate_type) {
    const char* type_str = (locate_type_ == 2) ? "GPS" :
                           (locate_type_ == 3) ? "航迹推算(DR)" : "未知";
	LOG(INFO) << "[INPUT /locate_type] 定位类型变更: " << old_locate_type << " -> " << locate_type_ << " (" << type_str << ")";
  }
}

void LocalPathPlanner::lidarPoseCallback(
    const location_msgs::msg::Location::SharedPtr
        msg)  // 修改：消息类型和指针类型
{
  // 0: normal     1: DR       2: Ｅrror (stop)     3: Ｅrror (stop)
  unsigned int old_state = lidar_locate_state_;
  lidar_locate_state_ = static_cast<unsigned int>(msg->x_dev);
  if (lidar_locate_state_ == 3) {
    lidar_locate_state_ = 2;
  }
  if (lidar_locate_state_ != old_state && lidar_locate_state_ >= 2) {
    auto node = node_;
    if (node)
		LOG(WARNING) << "ERRORCODE011 [定位异常] lidar定位状态变化: " << old_state << " -> " << lidar_locate_state_ << " (0=正常,1=DR,2=错误)";
  }
}

void LocalPathPlanner::gridmapCallback(const nav_msgs::msg::OccupancyGrid::SharedPtr msg) {
	auto node = node_;
	const size_t expected_cells =
		static_cast<size_t>(msg->info.width) * msg->info.height;
	if (msg->info.width == 0 || msg->info.height == 0 ||
		msg->info.resolution <= 0.0 || msg->data.size() < expected_cells) {
		LOG(ERROR) << "ERRORCODE034 [Gridmap输入无效] size="
			<< msg->info.width << "x" << msg->info.height
			<< ", resolution=" << msg->info.resolution
			<< ", data=" << msg->data.size()
			<< ", expected=" << expected_cells;
		return;
	}
	if (msg->header.frame_id != "base_link" &&
		msg->header.frame_id != "/base_link") {
		LOG_EVERY_N(ERROR, 20)
			<< "ERRORCODE034 [Gridmap坐标系异常] expected=base_link, actual="
			<< msg->header.frame_id << ", 本帧仍接收但碰撞结果需重点核查";
	}
	if (node) {
		gridmap_time_ = node->now();
	}
	else {
		gridmap_time_ = makeZeroTime(node);
	}

	// [INFO] 打印接收到的地图参数
	LOG_EVERY_N(INFO, 100) << "[INPUT " << cfg_gridmap_topic << "] OccupancyGrid: " << msg->info.width << "x" << msg->info.height << ", res=" << std::fixed << std::setprecision(3) << msg->info.resolution << ", origin=(" << std::setprecision(2) << msg->info.origin.position.x << "," << msg->info.origin.position.y << "), frame=" << msg->header.frame_id;

	gridmap_ = *msg;

	// 检查尺寸/分辨率/原点是否变化，若变化则重新初始化 cv_map_
	bool need_reinit = (msg->info.width != static_cast<unsigned int>(cv_width_) ||
		msg->info.height != static_cast<unsigned int>(cv_height_) ||
		std::abs(msg->info.resolution - resolution_) > 1e-6 ||
		std::abs(msg->info.origin.position.x - originx_) > 1e-6 ||
		std::abs(msg->info.origin.position.y - originy_) > 1e-6);
	if (need_reinit) {
		std::lock_guard<std::mutex> cv_lock(cv_mat_mutex_);
		cv_width_ = static_cast<int>(msg->info.width);
		cv_height_ = static_cast<int>(msg->info.height);
		resolution_ = msg->info.resolution;
		originx_ = msg->info.origin.position.x;
		originy_ = msg->info.origin.position.y;
		cv_map_ = cv::Mat::zeros(cv_height_, cv_width_, CV_8U);
		cv_canvas_ = cv::Mat::zeros(cv_height_, cv_width_, CV_8U);
		cv_check_map_ = cv::Mat::zeros(cv_height_, cv_width_, CV_8U);
		LOG(WARNING) << "[Gridmap] 地图参数变更，重新初始化: " << cv_width_ << "x" << cv_height_ << ", res=" << std::fixed << std::setprecision(3) << resolution_ << ", origin=(" << originx_ << "," << originy_ << ")";
	}

	{
		std::lock_guard<std::mutex> cv_lock(cv_mat_mutex_);
		// 关键修复：先清零整张地图，再写入新数据，避免残留
		cv_map_.setTo(cv::Scalar(0));
		for (int i = 0; i < static_cast<int>(msg->info.height); ++i) {
			if (i >= cv_height_) continue;
			for (int j = 0; j < static_cast<int>(msg->info.width); ++j) {
				if (j >= cv_width_) continue;
				if (msg->data[i * msg->info.width + j] == 100) {
					cv_map_.at<uchar>(i, j) = 255;
				}
				// else 分支不需要，因为已全图置0
			}
		}
	}
}

void LocalPathPlanner::rainGradeCallback(
    const ld_sensor_msgs::msg::RainGuage::SharedPtr
        msg)  // 修改：消息类型和指针类型
{
  unsigned int old_rain_grade = rain_grade_;
  rain_grade_ = msg->rainlevel;  // 修改：直接访问成员
  if (rain_grade_ <= 2) {
    rain_grade_ = 0;
  }
  // [输入] 雨量等级变更日志
  if (rain_grade_ != old_rain_grade) {
	  LOG(INFO) << "[INPUT /rain/gauge] 雨量等级变更: " << old_rain_grade << " -> " << rain_grade_ << " (raw=" << msg->rainlevel << ", 0=无雨/小雨)";
  }
}

void LocalPathPlanner::riskCallback(
    const std_msgs::msg::UInt8::SharedPtr msg)  // 修改：消息类型和指针类型
{
  unsigned int old_risk_first = risk_first_;
  risk_first_ = msg->data;  // 修改：直接访问成员
  if (risk_first_ != 1 && risk_first_ != 2) {
    risk_first_ = 0;
  }
  if (risk_first_ != old_risk_first) {
    auto node = node_;
    if (node)
		LOG(WARNING) << "[风险] risk_first变化: " << old_risk_first << " -> " << risk_first_ << " (raw=" << static_cast<unsigned int>(msg->data) << ")";
  }
}

void LocalPathPlanner::riskAllCallback(
    const std_msgs::msg::UInt8::SharedPtr msg)  // 修改：消息类型和指针类型
{
  unsigned int old_risk_second = risk_second_;
  risk_second_ = msg->data;  // 修改：直接访问成员
  if (risk_second_ != 1 && risk_second_ != 2) {
    risk_second_ = 0;
  }
  if (risk_second_ != old_risk_second) {
    auto node = node_;
    if (node)
		LOG(WARNING) << "[风险] risk_second变化: " << old_risk_second << " -> " << risk_second_ << " (raw=" << static_cast<unsigned int>(msg->data) << ")";
  }
}

void LocalPathPlanner::eStopCallback(
    const std_msgs::msg::UInt16::SharedPtr msg)  // 修改：消息类型和指针类型
{
  bool old_e_stop = e_stop_;
  e_stop_ = false;
  if (msg->data & 1)  // 修改：直接访问成员
  {
    e_stop_ = true;
  }
  if (e_stop_ && !old_e_stop) {
	  auto node = node_;
	  if (node)
		  LOG(WARNING) << "ERRORCODE001 [AEB] 急停按钮已按下! e_stop=true, raw_data=0x" << std::hex << msg->data << std::dec;
  }
  else if (!e_stop_ && old_e_stop) {
	  auto node = node_;
	  if (node)
		  LOG(INFO) << "[AEB] 急停按钮已释放, e_stop=false";
  }
}

bool LocalPathPlanner::setPlan(
    const sta_nav_msgs::msg::RoutePath& orig_global_plan,
    const int& ind)  // 修改：消息类型
{
  if (ind < 0 ||
      ind >= static_cast<int>(
                 orig_global_plan.curves.size())) {  // 修改：添加边界检查
    auto node = node_;
    if (node) {
		LOG(WARNING) << "Invalid curve index: " << ind;
    }
    return false;
  }
  return setPlan(orig_global_plan.curves[ind]);
}

bool LocalPathPlanner::setPlan(
    const sta_nav_msgs::msg::Curve& orig_global_plan)  // 修改：消息类型
{
	// 新任务到来，重置任务取消状态
	current_user_task_type_.type = ld_decider_msgs::msg::UserTaskType::NORMAL;
	task_cancel_active_ = false;
	task_cancel_sent_to_control_ = false;
	task_canceled_received_ = false;
	if (node_) {
		LOG(INFO) << "[TASK_CANCEL] setPlan: 重置取消标志，新任务开始";
	}
  auto node = node_;
  if (node)
	  LOG(INFO) << "[setPlan] 收到路径: type=" << orig_global_plan.type << ", points=" << orig_global_plan.points.size() << ", resolution=" << std::fixed << std::setprecision(4) << orig_global_plan.resolution << ", limit.name=" << orig_global_plan.limit.name << ", direct=" << orig_global_plan.limit.direct << ", obstype=" << orig_global_plan.limit.obstype << ", maxspeed=" << std::setprecision(2) << orig_global_plan.limit.maxspeed;

  path_resolution_ = orig_global_plan.resolution;
  if (!std::isfinite(path_resolution_) || path_resolution_ <= 1e-6) {
    path_resolution_ = 0.05;
    if (node)
		LOG(WARNING) << "ERRORCODE023 [配置异常] path_resolution无效, 已修正为默认值0.05";
  }

  global_plan_.clear();

  // 重置延长段标记；仅 point 类型路径会在下方重新置位
  extended_begin_index_ = 0;
  has_extended_segment_ = false;

  ++loop_id_;
  loop_id_ = std::fmod(loop_id_, 1000);  // 修改：使用std::fmod

  if (orig_global_plan.type == 2) {  // line
    double sx, sy, ex, ey;
    if (orig_global_plan.points.size() != 2) {
      auto node = node_;  // 修改：获取节点指针
      if (node)
		  LOG(INFO) << "pp-controller: wrong line plan " << orig_global_plan.points.size();
      return false;
    }
    sx = orig_global_plan.points[0].x;
    sy = orig_global_plan.points[0].y;
    ex = orig_global_plan.points[1].x;
    ey = orig_global_plan.points[1].y;
    double yaw = std::atan2(ey - sy, ex - sx);  // 修改：使用std::atan2
    path_yaw_ = yaw;
    double dis = std::sqrt((sx - ex) * (sx - ex) +
                           (sy - ey) * (sy - ey));  // 修改：使用std::sqrt
    int size =
        static_cast<int>(dis / path_resolution_);       // 修改：使用static_cast
    if (size == 0) size = 1;                            // 除0保护
    double dx = (ex - sx) / static_cast<double>(size);  // 修改：使用static_cast
    double dy = (ey - sy) / static_cast<double>(size);
    geometry_msgs::msg::PoseStamped pt;  // 修改：消息类型
    for (int i = 0; i < size; i++) {
      // 修改：使用tf2创建位姿
      geometry_msgs::msg::PoseStamped p;  // 修改：消息类型
      p.header.stamp = node_->now();      // 修改：使用自定义时间获取函数
      p.header.frame_id = "map";

      // 设置位置
      p.pose.position.x = sx + i * dx;
      p.pose.position.y = sy + i * dy;
      p.pose.position.z = 0.0;

	  // 设置方向
	  tf2::Quaternion quat;
	  quat.setRPY(0.0, 0.0, yaw);
	  p.pose.orientation = tf2::toMsg(quat);  // 修改：使用tf2::toMsg

	  global_plan_.push_back(p);
	}

	// ★ [BUG FIX] line 类型也必须设置 global_path_size_，
	//   否则后续最近点搜索循环 `if (i >= global_path_size_) break;`
	//   第一轮就退出，point_index_nearest 恒为 0，
	//   cte 变成“自车到第 0 点的距离”随行驶距离线性增长，
	//   最终误触发 error=12“定位回跳”停车。
	global_path_size_ = static_cast<unsigned int>(global_plan_.size());

  }
  else if (orig_global_plan.type == 1)  // point
  {
    if (orig_global_plan.points.size() < 3 ||
        orig_global_plan.orientations.size() <
            orig_global_plan.points.size()) {
      LOG(ERROR) << "ERRORCODE034 [路径输入无效] point路径至少需要3点且"
                 << "orientations数量不能少于points: points="
                 << orig_global_plan.points.size() << ", orientations="
                 << orig_global_plan.orientations.size();
      return false;
    }
    if (orig_global_plan.limit.name != "respawn" &&
        ((orig_global_plan.points.size() != orig_global_plan.curs.size()) ||
         (orig_global_plan.points.size() != orig_global_plan.vels.size()))) {
      LOG(ERROR) << "ERRORCODE034 [路径输入无效] points/curs/vels数量不一致: "
                 << orig_global_plan.points.size() << "/"
                 << orig_global_plan.curs.size() << "/"
                 << orig_global_plan.vels.size();
      return false;
    }
    geometry_msgs::msg::PoseStamped pt;  // 修改：消息类型
    for (size_t i = 0; i < orig_global_plan.points.size();
         i++)  // 修改：使用size_t
    {
      // 修改：使用tf2创建位姿
      geometry_msgs::msg::PoseStamped p;  // 修改：消息类型
      p.header.stamp = node_->now();
      p.header.frame_id = "map";

      // 设置位置
      p.pose.position.x = orig_global_plan.points[i].x;
      p.pose.position.y = orig_global_plan.points[i].y;
      p.pose.position.z = 0.0;

      // 设置方向
      double yaw = tf2::getYaw(
          orig_global_plan.orientations[i]);  // 修改：使用tf2::getYaw
      tf2::Quaternion quat;
      quat.setRPY(0.0, 0.0, yaw);
      p.pose.orientation = tf2::toMsg(quat);

      global_plan_.push_back(p);
      pt = p;
    }
    // ---- add by zqy ----
    orig_global_plan_.header.frame_id = "map";  // 修改：去掉斜杠
    orig_global_plan_.header.stamp = getNodeTime();
    orig_global_plan_.poses.clear();
    for (size_t k = 0; k < global_plan_.size(); k++)  // 修改：使用size_t
    {
      orig_global_plan_.poses.push_back(global_plan_[k]);
    }
    record_curve_.push(orig_global_plan_);

    if (orig_global_plan.limit.name != "respawn") {
      // -------------------------------------------------------------------------------
      // ------------------------------- plan global velocity
      // --------------------------
      // ------------------------------------------------------------------------------
      global_velocity.prev_velocity_plan_ = orig_global_plan;
      global_velocity.velocityPlan(global_velocity.prev_velocity_plan_);
      global_velocity.initializeNewVelocity();
    }

    double sx1, sy1, ex1, ey1;
    sx1 = orig_global_plan.points[orig_global_plan.points.size() - 3].x;
    sy1 = orig_global_plan.points[orig_global_plan.points.size() - 3].y;
    ex1 = orig_global_plan.points[orig_global_plan.points.size() - 1].x;
    ey1 = orig_global_plan.points[orig_global_plan.points.size() - 1].y;
    double yaw = std::atan2(ey1 - sy1, ex1 - sx1);  // 修改：使用std::atan2
    path_end_yaw_ = yaw;
   // 修正前的位置（pt 此时应该是最后一个点）
   double original_x = pt.pose.position.x;
   double original_y = pt.pose.position.y;
    pt.pose.position.x +=
        cfg_goal_location_shift * std::cos(yaw);  // 修改：使用std::cos
    pt.pose.position.y +=
        cfg_goal_location_shift * std::sin(yaw);  // 修改：使用std::sin
    global_goal_ = pt.pose.position;
    goal_pose_.position = global_goal_;
    // 打印修正后的终点
	LOG(INFO) << std::fixed << std::setprecision(3)
		<< "[终点追踪-修正] 修正前: (" << original_x << ", " << original_y
		<< ") -> 修正后: (" << global_goal_.x << ", " << global_goal_.y
		<< "), 偏移量: (" << (cfg_goal_location_shift * std::cos(yaw)) << ", "
		<< (cfg_goal_location_shift * std::sin(yaw)) << ")";

    // 修改：使用tf2创建四元数
    tf2::Quaternion goal_quat;
    goal_quat.setRPY(0.0, 0.0, yaw);
    goal_pose_.orientation = tf2::toMsg(goal_quat);

    global_path_size_ = global_plan_.size();
    if (orig_global_plan.limit.direct == 2) {
      // if(yaw>0.0)
      //     yaw -= M_PI;
      // else
      //     yaw += M_PI;
    }
    goal_yaw_ = tf2::getYaw(
        orig_global_plan.endnode.orientation);        // 修改：使用tf2::getYaw
    // 标记延长段：延长前的尺寸即延长段起始索引
    extended_begin_index_ = static_cast<unsigned int>(global_plan_.size());
    for (double dis = 0.0; dis < kExtendDistance; dis += 0.05) {  // 延长8米
      pt.pose.position.x += 0.05 * std::cos(yaw);
      pt.pose.position.y += 0.05 * std::sin(yaw);
      global_plan_.push_back(pt);
    }
    has_extended_segment_ = true;  // 标记当前 global_plan_ 含 8m 延长段
    int first_fixed_size =
        static_cast<int>(0.5 / path_resolution_);  // 修改：使用static_cast
    first_fixed_size = std::clamp(
        first_fixed_size, 2,
        static_cast<int>(orig_global_plan.points.size()));
    double sx, sy, ex, ey;
    sx = orig_global_plan.points[0].x;
    sy = orig_global_plan.points[0].y;
    ex = orig_global_plan.points[first_fixed_size - 1].x;
    ey = orig_global_plan.points[first_fixed_size - 1].y;
    path_yaw_ = std::atan2(ey - sy, ex - sx);

    auto node = node_;
    if (node) {
		//LOG(INFO) << "// [deleted] · PPplanner goal_yaw/plan_size << std::fixed << std::setprecision(2) << goal_yaw_ << "  path_yaw_  " << path_yaw_;
		//LOG(INFO) << "// [deleted] · global_plan_size << global_plan_.size();
    }
  } else {
    auto node = node_;
    if (node)
		LOG(INFO) << "pp-controller: wrong type plan";
    return false;
  }

  if (orig_global_plan.limit.name == "respawn") {
    return true;
  }

  static_global_plan_ = global_plan_;
  route_global_plan_ = static_global_plan_;
  route_global_plan_s_.assign(route_global_plan_.size(), 0.0);
  for (size_t i = 1; i < route_global_plan_.size(); ++i) {
    route_global_plan_s_[i] = route_global_plan_s_[i - 1] + std::hypot(
        route_global_plan_[i].pose.position.x -
            route_global_plan_[i - 1].pose.position.x,
        route_global_plan_[i].pose.position.y -
            route_global_plan_[i - 1].pose.position.y);
  }
  route_velocity_plan_ = orig_global_plan;
  resetNarrowReferenceState();
  resetDynamicDecisionState("new_plan");
  publishNarrowReferencePaths();
  resetAvoidanceState(/*restore_static_plan=*/false, "new_plan");
  strategy_hd_.reset();

  is_first_fixed_ = false;
  first_control_ = true;
  hold_brake_ = false;
  hold_brake_count_ = 0;

  is_start_rotate_direc_no_set_ = true;
  is_goal_rotate_direc_no_set_ = true;

  point_index_follow = 0;
  point_index_nearest = 0;
  near_point_distance_ = DBL_MAX;
  obstacle_index_ = -1;

  is_end_fixed_ = false;
  xy_tolerance_latch_ = false;
  error_code_ = 0;
  ctrl_error_code_snapshot_ = 0;
  ctrl_compute_success_snapshot_ = false;
  ctrl_compute_result_valid_ = false;
  has_last_planning_result_ = false;
  keep_reverse_cnt = cfg_keep_reversing_cnt;
  away_from_path_cnt = 0;
  {
    std::lock_guard<std::mutex> lk(reached_flags_mutex_);
    bool was_planning = planning_reached_;
    bool was_control  = control_reached_;
    goal_reached_     = false;
    planning_reached_ = false;
    control_reached_  = false;
    if (node_)
		LOG(INFO) << "[ReachedFlags][setPlan] 新任务到来 -> 重置 reached flags "
		<< "(was planning=" << (was_planning ? 1 : 0) << " control=" << (was_control ? 1 : 0)
		<< ")，恢复正常规划与 Topic 发布";
  }
  is_avoid_ = false;
  obstacle_static_global_type_ = 0;
  robot_steer_angle_ = 0.0;
  saturated_count_ = 0;
  sliding_back_count_ = 0;
  locate_state_ = 0;
  is_with_trailer_static = is_with_trailer;

  resetLog();

  auto node_ptr = node_;
  if (node) {
    gridmap_time_ = node->now();  // 修改：使用node->now()
  } else {
    gridmap_time_ = makeZeroTime(node);
  }

  robot_real_speed_ = 0.0;
  robot_raw_speed_ = 0.0;
  last_speed_set = 0.0;
  last_steer_set = 0.0;
  smoothAccelerateInit();

  setLimit(orig_global_plan);
  lanewidth_ = orig_global_plan.lanewidth;
  llanenum_ = orig_global_plan.llanenum;
  rlanenum_ = orig_global_plan.rlanenum;

  return true;
}

rclcpp::Time LocalPathPlanner::getNodeTime() {
  if (node_) {
    return node_->now();
  }
  return rclcpp::Time();
}

bool LocalPathPlanner::setGlobalLimit(
    const sta_common_msgs::msg::NavLimit& limit)  // 修改：消息类型
{
  left_lane_num_ = limit.left_lanenum;
  right_lane_num_ = limit.right_lanenum;
  lane_width_ = std::fabs(limit.lanewidth);  // 修改：使用std::fabs
  obstype_ = limit.obstype;

  auto node = node_;
  if (node)
	  LOG(INFO) << "[setLimit] obstype_=" << obstype_;

  if (limit.name == "slow") {
    // 检测宽度变为2.5米
    check_collision.setVehicleWidth();
  } else {
    check_collision.reSetVehicleWidth();
  }
  // limit.name.c_str());
  return true;
}

bool LocalPathPlanner::setLimit(
    const sta_nav_msgs::msg::Curve& orig_global_plan)  // 修改：消息类型
{
  sta_common_msgs::msg::NavLimit path_limit =
      orig_global_plan.limit;  // 修改：消息类型
  left_lane_num_ = path_limit.left_lanenum;
  right_lane_num_ = path_limit.right_lanenum;
  lane_width_ = std::fabs(path_limit.lanewidth);  // 修改：使用std::fabs

  /*maxbrake_   = path_limit.maxbrake;
  maxthrottle_  = path_limit.maxthrottle;
  minthrottle_  = path_limit.minthrottle;
  minbrake_     = path_limit.minbrake;
  maxsteer_     = path_limit.maxsteer;
  minsteer_     = path_limit.minsteer;
  maxgear_      = path_limit.maxgear;
  mingear_      = path_limit.mingear;
  minspeed_     = path_limit.minspeed;
  replantime_   = path_limit.replantime;
  rotatevel_    = path_limit.rotatevel;  // #原地旋转速度
  obstime_      = path_limit.obstime;
  pathfile_     = path_limit.pathfile;*/

  maxspeed_ = path_limit.maxspeed;  // add by zhl@20200912, enable gloabal(web)
                                    // and local(tool) setting
  // only when path_limit.maxspeed is set && < cfg_max_linear, then we used
  // path_limit.maxspeed (use the smaller value!)
  if ((maxspeed_ > cfg_max_linear) ||
      (maxspeed_ < 0.0000001))  // if maxspeed_ not set, the default value is 0
    maxspeed_ = cfg_max_linear;
  if (maxspeed_ < 0.1) maxspeed_ = 0.1;

  plan_type_ =
      path_limit.plan_type;  // # 0:route plan   1:free plan  3:file plan
  // chassistype_  = path_limit.chassistype ; // #10:diff_wheel_robot 20:vehicle
  obstype_ =
      path_limit.obstype;  // #0:避停  1:自由绕障 2:路网绕障 3:narrow space

  auto node = node_;
  LOG(INFO) << "[setLimit] 关键参数: maxspeed=" << std::fixed << std::setprecision(2) << maxspeed_ << ", path_limit.maxspeed=" << path_limit.maxspeed << ", cfg_max_linear=" << cfg_max_linear;
  if (node)
	  LOG(INFO) << "[setLimit] 关键参数: maxspeed=" << std::fixed << std::setprecision(2) << maxspeed_ << ", direct=" << direct_ << ", obstype=" << obstype_ << ", plan_type=" << plan_type_ << ", lane_width=" << lane_width_ << ", left_lane=" << left_lane_num_ << ", right_lane=" << right_lane_num_;
  if (maxspeed_ < 0.1) {
    if (node)
		LOG(WARNING) << "ERRORCODE022 [配置异常] maxspeed过小(" << std::fixed << std::setprecision(4) << maxspeed_ << "), 已修正为0.1";
  }
  if (direct_ != 1 && direct_ != 2) {
    if (node)
		LOG(WARNING) << "ERRORCODE021 [配置异常] direct值异常: " << direct_ << " (应为1=前进或2=后退)";
  }

  control_type_ =
      path_limit.control_type;  // : 3 # 0:dwa   1:pursuit  3:auto  4:mpc
  maxtheta_ = path_limit.maxtheta;
  mintheta_ = path_limit.mintheta;
  // xy_tolerance_ = path_limit.xy_tolerance; // 停车范围阈值
  obscost_ = path_limit.obscost;

  if (path_limit.direct == 3) { 
    direct_ = 1; // #行走方向 1:前进 2:后退
  } else if (path_limit.direct == 2) {
    direct_ = 2;
  }
  // direct_ = path_limit.direct;  

  if (direct_ == 2) {
    if (path_yaw_ > 0.0)  // 调整方向时使用
      path_yaw_ -= M_PI;
    else
      path_yaw_ += M_PI;
  }

  sta_common_msgs::msg::PointLimit start_point_limit =
      orig_global_plan.startnode.limit;  // 修改：消息类型
  sta_common_msgs::msg::PointLimit end_point_limit =
      orig_global_plan.endnode.limit;  // 修改：消息类型
  do_end_fixed_ = end_point_limit.direct_fix;
  enddelay_ = end_point_limit.enddelay;
  if (end_point_limit.id == 255) {
    enddelay_ = 0.0;
    do_end_fixed_ = false;
  }
  startdelay_ = start_point_limit.startdelay;
  if (start_point_limit.id == 255) startdelay_ = 0.0;
  if (start_point_limit.task_id == 22)
    is_start_from_charge = true;
  else
    is_start_from_charge = false;

  theta_tolerance_ = cfg_yaw_tolerance_rotate;  // path_limit.theta_tolerance;
  if (theta_tolerance_ < 0.05) {
    theta_tolerance_ = 0.05;
    auto node = node_;
    if (node)
		LOG(WARNING) << "ERRORCODE024 [配置异常] theta_tolerance过小, 已修正为0.05";
  }

  {
    auto node = node_;
    if (node)
		LOG(INFO) << "[setLimit] 起终点参数: startdelay=" << std::fixed << std::setprecision(2) << startdelay_ << ", enddelay=" << enddelay_ << ", do_end_fixed=" << do_end_fixed_ << ", is_start_from_charge=" << is_start_from_charge << ", theta_tolerance=" << std::setprecision(3) << theta_tolerance_;
  }
  return true;  // 添加这行
}

void LocalPathPlanner::generatePredictedTrajectory() {
  nav_msgs::msg::Path local_trajectory;  // 修改：消息类型
  auto node = node_;
  if (node) {
    local_trajectory.header.stamp = node->now();  // 修改：使用node->now()
  } else {
    local_trajectory.header.stamp = makeZeroTime(node);
  }
  local_trajectory.header.frame_id = "base_link";  // 修改：去掉斜杠
  local_trajectory.poses.clear();

  geometry_msgs::msg::PoseStamped predict_pose;  // 修改：消息类型
  predict_pose.header.frame_id = "forward";
  if (direct_ == 2) {
    predict_pose.header.frame_id = "reverse";
  }
  predict_pose.pose = current_pose_;
  local_trajectory.poses.push_back(predict_pose);

  double predicted_ds = 0.2;
  if (direct_ == 2) {
    predicted_ds = -1.0 * predicted_ds;
  }
  unsigned int predicted_size = 150;
  double follow_distance = 3.0;
  unsigned int follow_index = point_index_nearest;
  unsigned int global_plan_size =
      static_cast<unsigned int>(global_plan_.size());  // 修改：使用static_cast

  double near_distance = DBL_MAX;
  unsigned int near_index = point_index_nearest;
  for (unsigned int k = 0; k < predicted_size; k++) {
    // ---------- search follow point index
    // search start from nearest point
    near_distance = DBL_MAX;  // addTW20260205
    for (unsigned int i = near_index; i < global_plan_size; i++) {
      if (i >= global_plan_size) {
        break;
      }
      double dx =
          global_plan_[i].pose.position.x - predict_pose.pose.position.x;
      double dy =
          global_plan_[i].pose.position.y - predict_pose.pose.position.y;
      double distance = std::sqrt(dx * dx + dy * dy);  // 修改：使用std::sqrt
      if (near_distance > distance) {
        near_distance = distance;
        near_index = i;
      }
    }

    if (near_distance < 0.05) {
      break;
    } else {
      for (unsigned int j = near_index; j < global_plan_size; j++) {
        if (j == global_plan_size - 1) {
          follow_index = global_plan_size - 1;
          break;
        }

        double dx =
            global_plan_[j].pose.position.x - predict_pose.pose.position.x;
        double dy =
            global_plan_[j].pose.position.y - predict_pose.pose.position.y;
        double distance = std::sqrt(dx * dx + dy * dy);
        if (distance > follow_distance) {
          follow_index = j;
          break;
        }
      }
      // get follow point pose
      geometry_msgs::msg::Point follow_point =
          global_plan_[follow_index].pose.position;  // 修改：消息类型
      // calculate curvature between current pose and follow point
      double control_curvature = calcCurvature(follow_point, predict_pose.pose);

      predict_pose.pose =
          calcNextPose(predict_pose.pose, predicted_ds, control_curvature);
    }

    local_trajectory.poses.push_back(predict_pose);
    if (follow_index == (global_plan_.size() - 1)) {
      break;
    }
  }
  unsigned int current_size = static_cast<unsigned int>(
      local_trajectory.poses.size());  // 修改：使用static_cast
  if (current_size < predicted_size) {
    for (unsigned int i = near_index + 4; i < global_plan_size; i += 4) {
      predict_pose.pose = global_plan_[i].pose;
      local_trajectory.poses.push_back(predict_pose);
      if (local_trajectory.poses.size() > predicted_size) {
        break;
      }
    }
  }
  // transform from map to base_link
  for (auto& p : local_trajectory.poses) {
    p.pose = calcInverseCoordinate(current_pose_, p.pose);
  }

  //if (pub_localTrajectory_) {                         // 检查发布器是否存在
  //  pub_localTrajectory_->publish(local_trajectory);  // 修改：使用->操作符
  //}
}
bool LocalPathPlanner::holdForAutoTakeover(
    sta_control_msgs::msg::VehicleControl& control_cmd,
    const char* control_entry) {
  if (!auto_takeover_pending_) {
    return false;
  }

  control_cmd.cmd_vel.linear.x = 0.0;
  control_cmd.cmd_vel.linear.y = 0.0;
  control_cmd.cmd_vel.angular.x = 0.0;
  control_cmd.cmd_vel.angular.z = 0.0;
  control_cmd.throttle = 0.0;
  control_cmd.brake = 1.0;
  control_cmd.steer = 0.0;  // 停车状态下请求真实前轮回正
  hold_brake_ = true;
  control_log.hold_brake = true;
  control_log.cmd_vel = 0.0;
  control_log.cmd_angular = 0.0;
  control_log.cmd_throttle = 0.0;
  control_log.cmd_steer = 0.0;
  ++auto_takeover_wait_count_;

  if (static_global_plan_.empty()) {
    auto_takeover_stable_count_ = 0;
    control_log.error_no = -12;
    LOG_EVERY_N(ERROR, 10)
        << "ERRORCODE031 [自动接管拒绝] 静态路径为空, entry="
        << control_entry;
    return true;
  }

  const size_t static_control_size =
      (has_extended_segment_ && extended_begin_index_ > 0)
          ? std::min(static_global_plan_.size(),
                     static_cast<size_t>(extended_begin_index_))
          : static_global_plan_.size();
  if (static_control_size == 0) {
    auto_takeover_stable_count_ = 0;
    control_log.error_no = -12;
    LOG_EVERY_N(ERROR, 10)
        << "ERRORCODE031 [自动接管拒绝] 静态有效路径为空, entry="
        << control_entry;
    return true;
  }

  double static_cte = DBL_MAX;
  size_t static_near_index = 0;
  for (size_t i = 0; i < static_control_size; ++i) {
    const double dx = static_global_plan_[i].pose.position.x -
                      current_pose_.position.x;
    const double dy = static_global_plan_[i].pose.position.y -
                      current_pose_.position.y;
    const double distance = std::hypot(dx, dy);
    if (distance < static_cte) {
      static_cte = distance;
      static_near_index = i;
    }
  }

  double active_cte = DBL_MAX;
  size_t active_near_index = 0;
  const size_t active_control_size =
      std::min(global_plan_.size(), static_cast<size_t>(global_path_size_));
  for (size_t i = 0; i < active_control_size; ++i) {
    const double dx =
        global_plan_[i].pose.position.x - current_pose_.position.x;
    const double dy =
        global_plan_[i].pose.position.y - current_pose_.position.y;
    const double distance = std::hypot(dx, dy);
    if (distance < active_cte) {
      active_cte = distance;
      active_near_index = i;
    }
  }

  double static_path_yaw = robot_pose.yaw;
  if (static_control_size > 1) {
    const size_t begin_index =
        (static_near_index + 1 < static_control_size)
            ? static_near_index
            : static_near_index - 1;
    const auto& begin = static_global_plan_[begin_index].pose.position;
    const auto& end = static_global_plan_[begin_index + 1].pose.position;
    static_path_yaw = std::atan2(end.y - begin.y, end.x - begin.x);
    if (direct_ == 2) {
      static_path_yaw = normalize2pi(static_path_yaw + M_PI);
    }
  }
  const double yaw_error =
      std::fabs(normalize2pi(static_path_yaw - robot_pose.yaw));
  const bool speed_ok =
      std::fabs(robot_real_speed_) <= cfg_auto_takeover_speed_;
  const bool steer_gate_enabled = cfg_auto_takeover_steer_deg_ > 0.0;
  const bool steer_ok = !steer_gate_enabled ||
      std::fabs(robot_steer_angle_) <= cfg_auto_takeover_steer_deg_;
  const bool cte_ok = static_cte <= cfg_auto_takeover_cte_;
  const bool yaw_ok = yaw_error <= cfg_auto_takeover_yaw_;
  const bool location_ok = locate_state_ == 0;

  control_log.cte = static_cte;
  control_log.near_index = static_cast<int>(static_near_index);
  control_log.near_x =
      static_global_plan_[static_near_index].pose.position.x;
  control_log.near_y =
      static_global_plan_[static_near_index].pose.position.y;
  control_log.ref_yaw = static_path_yaw;
  control_log.error_no = -12;

  if (speed_ok && steer_ok && cte_ok && yaw_ok && location_ok) {
    ++auto_takeover_stable_count_;
  } else {
    auto_takeover_stable_count_ = 0;
  }

  LOG_EVERY_N(WARNING, 10)
      << "[自动接管等待] entry=" << control_entry
      << ", wait_cycles=" << auto_takeover_wait_count_
      << ", static_cte=" << std::fixed << std::setprecision(3) << static_cte
      << "/" << cfg_auto_takeover_cte_
      << ", active_cte=" << active_cte
      << ", yaw_error=" << yaw_error << "/" << cfg_auto_takeover_yaw_
      << ", real_speed=" << robot_real_speed_ << "/"
      << cfg_auto_takeover_speed_
      << ", real_steer_deg=" << robot_steer_angle_ << "/"
      << cfg_auto_takeover_steer_deg_
      << "(gate=" << steer_gate_enabled << ")"
      << ", locate_state=" << locate_state_
      << ", ok(speed,steer,cte,yaw,loc)=" << speed_ok << "," << steer_ok
      << "," << cte_ok << "," << yaw_ok << "," << location_ok
      << ", stable=" << auto_takeover_stable_count_ << "/"
      << cfg_auto_takeover_stable_cycles_
      << ", near_idx(active/static)=" << active_near_index << "/"
      << static_near_index
      << ", plan_size(active/static/effective)=" << global_plan_.size()
      << "/" << static_global_plan_.size() << "/" << static_control_size
      << ", state(first_fixed,avoid)=" << is_first_fixed_ << ","
      << is_avoid_
      << ", local_hold_cmd(v,steer,brake)=0.000,0.000,1.000"
      << ", output=ZERO_VELOCITY_TRAJECTORY";

  if (auto_takeover_stable_count_ < cfg_auto_takeover_stable_cycles_) {
    control_state.data = "AUTO TAKEOVER WAITING.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    return true;
  }

  // 所有接管条件连续满足后，从静态路径和重新搜索到的索引开始控制。
  global_plan_ = static_global_plan_;
  global_path_size_ = static_cast<unsigned int>(static_control_size);
  point_index_nearest = static_cast<unsigned int>(static_near_index);
  point_index_follow = point_index_nearest;
  last_speed_set = 0.0;
  last_steer_set = robot_steer_angle_ * M_PI / 180.0;
  hold_brake_ = false;
  hold_brake_count_ = 0;
  auto_takeover_pending_ = false;
  auto_takeover_stable_count_ = 0;
  const unsigned int takeover_wait_cycles = auto_takeover_wait_count_;
  auto_takeover_wait_count_ = 0;
  first_control_ = true;
  LOG(WARNING) << "[自动接管完成] static_cte=" << std::fixed
               << std::setprecision(3) << static_cte
               << ", yaw_error=" << yaw_error
               << ", real_steer_deg=" << robot_steer_angle_
               << ", near_idx=" << point_index_nearest
               << ", wait_cycles=" << takeover_wait_cycles
               << ", plan_size=" << global_path_size_;
  return false;
}

bool LocalPathPlanner::computeVelocityCommands(
	sta_control_msgs::msg::VehicleControl& control_cmd,  // 修改：消息类型
	geometry_msgs::msg::Pose vehicle_pose)               // 修改：消息类型
{
	error_code_ = 0;   // 每个控制周期从干净状态开始
	// [NEW] global_plan_ / global_path_size_ null protection
	if (global_plan_.empty()) {
		LOG(ERROR) << "ERRORCODE030 [FATAL] global_plan_ empty, skip planning";
	}
	// ★ [BUG FIX] 兜底：即使 setPlan 某分支漏赋值，也保证最近点搜索能进行
	if (!global_plan_.empty() &&
		(global_path_size_ == 0 ||
			global_path_size_ > global_plan_.size())) {
		LOG(WARNING) << "[BUG_FIX] global_path_size_=" << global_path_size_
			<< " 异常, plan_size=" << global_plan_.size()
			<< ", 已修正为 plan_size";
		global_path_size_ = static_cast<unsigned int>(global_plan_.size());
	}
	e_stop_first_ = false;
  if (control_cmd.type > 9) {
    e_stop_first_ = true;
    auto node = node_;
    if (node)
		LOG(WARNING) << "ERRORCODE002 [AEB] e_stop_first触发: control_cmd.type=" << control_cmd.type << " (>9)";
  }
  control_cmd.cmd_vel.linear.x = 0.0;   // m/s
  control_cmd.cmd_vel.linear.y = 0.0;   // m/s2   // 加速度
  control_cmd.cmd_vel.angular.x = 0.0;  //  1/m
  control_cmd.cmd_vel.angular.z = 0.0;  // rad/s
  control_cmd.throttle = 0.0;           // km/h
  control_cmd.brake = 0.0;
  control_cmd.steer = 0.0;  // rad
  control_cmd.type = 2;  // (added by syzhang) webots simulation: vehicle motion
                         // mode ,[0]differencial, [1]spin , [2]ackermann

  control_log.loop_id = loop_id_;

  updateRiskLevel();


  // ---- Get  map -> base_link Transform. ----
  // tf::Stamped<tf::Pose> global_pose;
  // // pose:3d->2d
  // costmap_ros_->getRobotPose(global_pose);
  // tf::poseTFToMsg(global_pose, current_pose_);

  updateVehiclePoseState(vehicle_pose);

  if (!first_control_) {
    checkLocation();
  }
  last_robot_pose_ = current_pose_;

  // predict pose
  geometry_msgs::msg::Pose predict_pose = current_pose_;  // 修改：消息类型
  {
    double ds = robot_real_speed_ * cfg_steer_delay;

    predict_pose.position.x +=
        std::cos(robot_pose.yaw) * ds;  // 修改：使用std::cos
    predict_pose.position.y +=
        std::sin(robot_pose.yaw) * ds;  // 修改：使用std::sin
    if (chassistype_ == 20) {
      double steer = robot_steer_angle_ * M_PI / 180.0;
      double predict_yaw =
          robot_pose.yaw + cfg_steer_delay * robot_real_speed_ *
                               std::tan(steer) /
                               vehicle_length_;  // 修改：使用std::tan
                                                 // 修改：使用tf2创建四元数
      tf2::Quaternion predict_quat;
      predict_quat.setRPY(0.0, 0.0, predict_yaw);
      predict_pose.orientation = tf2::toMsg(predict_quat);
    }
  }

  // log
  control_log.ego_x = robot_pose.x;
  control_log.ego_y = robot_pose.y;
  control_log.ego_yaw = robot_pose.yaw;
  control_log.ref_yaw = path_yaw_;
  control_log.ego_v = robot_raw_speed_;

  control_log.goal_x = global_goal_.x;
  control_log.goal_y = global_goal_.y;
  control_log.goal_yaw = goal_yaw_;

  control_log.left_width = chassis_left_width_;
  control_log.right_width = chassis_right_width_;
  control_log.stop_distance = global_velocity.stop_distance_obstacle_;
  control_log.hold_brake = false;

  if (is_handle_control_) {
    {
      auto node_tmp = node_;
      if (node_tmp)
		  LOG(INFO) << "[停车] 手动控制模式active, 跳过自动控制 (2param)";
    }
    near_point_distance_ = DBL_MAX;
    for (size_t i = 0; i < global_plan_.size(); i++)  // 修改：使用size_t
    {
      if (i >= global_path_size_) break;
      double dx = global_plan_[i].pose.position.x - current_pose_.position.x;
      double dy = global_plan_[i].pose.position.y - current_pose_.position.y;
      double distance = std::sqrt(dx * dx + dy * dy);  // 修改：使用std::sqrt
      if (near_point_distance_ > distance) {
        near_point_distance_ = distance;
        point_index_nearest =
            static_cast<unsigned int>(i);  // 修改：使用static_cast
      }
    }

    double near_point_distance_static = DBL_MAX;
    int point_index_nearest_static = 0;
    for (size_t i = 0; i < static_global_plan_.size(); i++)  // 修改：使用size_t
    {
      if (i >= global_path_size_) break;
      double dx =
          static_global_plan_[i].pose.position.x - current_pose_.position.x;
      double dy =
          static_global_plan_[i].pose.position.y - current_pose_.position.y;
      double distance = std::sqrt(dx * dx + dy * dy);
      if (near_point_distance_static > distance) {
        near_point_distance_static = distance;
        point_index_nearest_static = static_cast<int>(i);
      }
    }
    if (near_point_distance_static < set_cte_stop &&
        near_point_distance_ > set_cte_stop) {
      auto node = node_;  // 修改：获取节点指针
      if (node)
		  LOG(INFO) << "handle mode reset global plan " << std::fixed << std::setprecision(6) << near_point_distance_static << "  " << near_point_distance_;
      global_plan_ = static_global_plan_;
      near_point_distance_ = near_point_distance_static;
      point_index_nearest =
          static_cast<unsigned int>(point_index_nearest_static);
    }

    control_log.near_index = point_index_nearest;
    // [BUG FIX] 越界保护：global_plan_ 可能为空或 point_index_nearest 超出范围
    if (point_index_nearest < global_plan_.size()) {
      control_log.near_x = global_plan_[point_index_nearest].pose.position.x;
      control_log.near_y = global_plan_[point_index_nearest].pose.position.y;
    }
    control_log.cte = 1.0;
    control_log.error_no = -11;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "manual control...";
    if (pub_control_state_) {                      // 检查发布器
      pub_control_state_->publish(control_state);  // 修改：使用->操作符
    }
    return true;
  }

  if (holdForAutoTakeover(control_cmd, "2param")) {
    recordLog();
    return true;
  }

  nav_msgs::msg::Path gui_path_local;  // 修改：消息类型
  auto node = node_;                   // 修改：获取节点指针
  if (node) {
    gui_path_local.header.frame_id = "map";     // 修改：去掉斜杠
    gui_path_local.header.stamp = node->now();  // 修改：使用node->now()
  } else {
    gui_path_local.header.frame_id = "map";
    gui_path_local.header.stamp = makeZeroTime(node);
  }

  for (int i = point_index_nearest; i < static_cast<int>(global_path_size_);
       i++)  // 修改：使用static_cast
  {
    if (i >= static_cast<int>(global_plan_.size()))
      break;  // 修改：使用static_cast
    gui_path_local.poses.push_back(global_plan_[i]);
  }
  // updatelocalmap(obs_points_);
  static double pre_robot_pose_yaw = 0.0;
  static rclcpp::Time pre_robot_pose_time =
      (node) ? node->now() : makeZeroTime(node);  // 修改：时间类型

  // global obstacle point
  pcl::PointCloud<pcl::PointXYZ> tmp_points;
  Eigen::Affine3f transform_2 = Eigen::Affine3f::Identity();
  transform_2.translation() << current_pose_.position.x,
      current_pose_.position.y, current_pose_.position.z;
  transform_2.rotate(
      Eigen::AngleAxisf(tf2::getYaw(current_pose_.orientation),
                        Eigen::Vector3f::UnitZ()));  // 修改：使用tf2::getYaw
  // 无障碍时缓存为空；PCL 1.12 的 assign 会对 width=0 做除法。
  // tmp_points 是本周期新建的空云，仍需继续清空下面的全局障碍缓存。
  if (!obs_points_.empty()) {
    pcl::transformPointCloud(obs_points_, tmp_points, transform_2);
  }
  global_obs_points_.clear();
  for (pcl::PointCloud<pcl::PointXYZ>::const_iterator item = tmp_points.begin();
       item != tmp_points.end(); item++) {
    double x = item->x;
    double y = item->y;
    if (std::fabs(x) > 10 || std::fabs(y) > 10)
      continue;  // 修改：使用std::fabs
    global_obs_points_.push_back(Geolib::Point(x, y));
  }

  // estimate angular velocity
  auto now_time = (node) ? node->now() : makeZeroTime(node);
  double deta_time =
      (now_time - pre_robot_pose_time).seconds();  // 修改：使用seconds()方法
  deta_time =
      std::fmin(std::fmax(0.01, deta_time), 0.2);  // 修改：使用std::fmin/fmax
  double robot_w =
      normalize2pi(robot_pose.yaw - pre_robot_pose_yaw) / deta_time;
  robot_w = std::fmax(-1.57, std::fmin(robot_w, 1.57));
  pre_robot_pose_yaw = robot_pose.yaw;
  pre_robot_pose_time = now_time;
  control_log.ego_w = robot_w;

  // ---------- start delay operation
  if (first_control_) {
    first_control_ = false;
    delay_time_start_ = (node) ? node->now() : makeZeroTime(node);
  }
  if (delay_time_start_ + rclcpp::Duration::from_seconds(startdelay_) >
      now_time) {  // 修改：使用rclcpp::Duration
    if (node)
		LOG(INFO) << "[等待] 启动延时中: startdelay=" << std::fixed << std::setprecision(2) << startdelay_ << "s, 已等待=" << (now_time - delay_time_start_).seconds() << "s";
    control_log.error_no = -8;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "Start, delay ...";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    return true;
  }

  // ---------- search nearest point index
  near_point_distance_ = DBL_MAX;
  for (unsigned int i = std::max(static_cast<int>(point_index_nearest) - 40,
                                 0);  // 修改：使用static_cast
       i < point_index_nearest + 200; i++) {
    if (i >= global_path_size_) break;

    // modified by zhl@20200729, do not search nearest point in extended line
    double dx = global_plan_[i].pose.position.x - current_pose_.position.x;
    double dy = global_plan_[i].pose.position.y - current_pose_.position.y;
    double distance = std::sqrt(dx * dx + dy * dy);
    if (near_point_distance_ > distance) {
      near_point_distance_ = distance;
      point_index_nearest = i;
    }
  }
  control_log.near_index = point_index_nearest;
  // [BUG FIX] 越界保护：global_plan_ 可能为空或 point_index_nearest 超出范围
  if (point_index_nearest < global_plan_.size()) {
    control_log.near_x = global_plan_[point_index_nearest].pose.position.x;
    control_log.near_y = global_plan_[point_index_nearest].pose.position.y;
  }
  control_log.cte = near_point_distance_;

  generatePredictedTrajectory();

  // ---------- check goal
  local_goal_ = calcRelativeCoordinate(current_pose_.position, goal_pose_);
  if (((global_path_size_ - point_index_nearest) <
       std::floor(xy_tolerance_ / 0.05) + 5) &&     // 修改：使用std::floor
      (local_goal_.x > -std::fabs(xy_tolerance_)))  // 修改：使用std::fabs
  {
    if (std::hypot(local_goal_.y, local_goal_.x) >
        cfg_cte_stop)  // 修改：使用std::hypot
    {
      control_cmd.cmd_vel.linear.x = 0.0;
      control_cmd.cmd_vel.linear.y = 0.0;
      control_cmd.brake = 1.0;
      hold_brake_ = true;
      control_log.hold_brake = hold_brake_;
      if (node)
		  LOG(WARNING) << "ERRORCODE014 [停车] 距离目标太远(2param): goal_dist=" << std::fixed << std::setprecision(3) << std::hypot(local_goal_.y, local_goal_.x) << " > cfg_cte_stop=" << cfg_cte_stop << ", local_goal(" << local_goal_.x << "," << local_goal_.y << "), near_idx=" << point_index_nearest << "/" << global_path_size_;
      error_code_ = 5;
      control_log.error_no = 15;
      last_speed_set = 0.0;
      last_steer_set = 0.0;
      recordLog();
      control_state.data = "ERRORCODE029 ROBOT IS FAR AWAY GOAL.";
      if (pub_control_state_) {
        pub_control_state_->publish(control_state);
      }
      return false;
    }
    xy_tolerance_latch_ = true;
  }

  if (locate_state_ == 2 || locate_state_ == 3) {
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = 0.0;
    control_cmd.steer = last_steer_set;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    last_speed_set = 0.0;
    last_steer_set = control_cmd.steer;
    control_log.hold_brake = hold_brake_;
    if (node)
		LOG(WARNING) << "[定位异常] locate_state=" << locate_state_ << " (2=DR减速,3=错误停车), locate_type=" << locate_type_ << ", lidar_state=" << lidar_locate_state_ << ", near_dist=" << std::fixed << std::setprecision(3) << near_point_distance_ << " (2param)";
    control_state.data = "ERRORCODE028 LOCATION IS WRONG.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }

    if (locate_state_ == 2) {
      error_code_ = 0;
      control_log.error_no = 21;
      recordLog();
      return true;
    } else {
      error_code_ = 3;
      control_log.error_no = 22;

      last_steer_set = 0.0;
      recordLog();
      return false;
    }
  }

  // ----- too far away from nearest point
  // reference curvature : line or curve
  size_t curvature_index = point_index_nearest;
  if (curvature_index > global_velocity.prev_velocity_plan_.curs.size() - 1) {
    curvature_index = global_velocity.prev_velocity_plan_.curs.size() - 1;
  }
  double ref_curvature =
      std::fabs(global_velocity.new_velocity_plan_
                    .curs[curvature_index]);  // 修改：使用std::fabs
  control_log.curvature = ref_curvature;

  curvature_index = point_index_follow;
  if (curvature_index > global_velocity.prev_velocity_plan_.curs.size() - 1) {
    curvature_index = global_velocity.prev_velocity_plan_.curs.size() - 1;
  }
  ref_curvature =
      std::fmax(ref_curvature,  // 修改：使用std::fmax
                std::fabs(global_velocity.new_velocity_plan_
                              .curs[curvature_index]));  // 修改：使用std::fabs

  double eps = 0.01;
  double min_cte_stop =
      std::fabs(ref_curvature) > eps ? set_cte_stop :  // 修改：使用std::fabs
          std::fmin(set_cte_stop, cfg_line_cte_stop);  // 修改：使用std::fmin
  if (near_point_distance_ > min_cte_stop) {
    if (std::fabs(
            calcRelativeCoordinate(global_plan_[point_index_nearest]
                                       .pose.position,  // 修改：使用std::fabs
                                   current_pose_)
                .y) < 0.5 * min_cte_stop) {
      control_cmd.cmd_vel.linear.x = 0.0;
      control_cmd.cmd_vel.linear.y = 0.0;
      control_cmd.brake = 1.0;
      hold_brake_ = true;
      control_log.hold_brake = hold_brake_;
      error_code_ = 12;
      control_log.error_no = 12;
      last_speed_set = 0.0;
      last_steer_set = 0.0;
      recordLog();
	  LOG(WARNING) << "ERRORCODE013 [停车] 定位回跳: CTE=" << std::fixed << std::setprecision(3) << near_point_distance_ << " > min_cte_stop=" << min_cte_stop << " 但横向偏差<" << (0.5 * min_cte_stop) << ", error_no=12";
      control_state.data = "location move back.";
      if (pub_control_state_) {
        pub_control_state_->publish(control_state);
      }
      return false;
    }

    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = -10.0;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    control_log.hold_brake = hold_brake_;
    if (node)
		LOG(WARNING) << "ERRORCODE012 [停车] 偏离路径过远: CTE=" << std::fixed << std::setprecision(3) << near_point_distance_ << " > min_cte_stop=" << min_cte_stop << ", near_idx=" << point_index_nearest << ", ego(" << std::setprecision(2) << robot_pose.x << "," << robot_pose.y << "), near(" << global_plan_[point_index_nearest].pose.position.x << "," << global_plan_[point_index_nearest].pose.position.y << "), error_no=3";
    error_code_ = 6;
    control_log.error_no = 3;

    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "ERRORCODE029 ROBOT IS FAR AWAY PATH.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }

    return false;
  }

  // ----- sliding is saturated for two second
  if (sliding_back_count_ > 50) {
    sliding_back_count_++;
    if (sliding_back_count_ > 70) {
      sliding_back_count_ = 0;
    }
    if (node)
		LOG(WARNING) << "ERRORCODE026 [控制异常] 车辆滑行: sliding_cnt=" << sliding_back_count_ << ", throttle=" << std::fixed << std::setprecision(3) << control_cmd.throttle << ", real_speed=" << std::setprecision(3) << robot_real_speed_;
  }

  if ((now_time - gridmap_time_).seconds() > 5.0)  // 修改：使用seconds()方法
  {
    if (node)
		LOG(WARNING) << "ERRORCODE005 [输入异常] gridmap超时: 已" << std::fixed << std::setprecision(1) << (now_time - gridmap_time_).seconds() << "s未更新(阈值5s), 触发停车, error_no=1";
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = 0.0;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    control_log.hold_brake = hold_brake_;
    error_code_ = 14;
    control_log.error_no = 1;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "No gridmap.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    return false;
  } else if ((now_time - gridmap_time_).seconds() >
             1.0)  // 修改：使用seconds()方法
  {
    if (risk_ == 0) {
      risk_ = 2;
      if (node)
		  LOG(WARNING) << "ERRORCODE006 [输入异常] gridmap延迟: 已" << std::fixed << std::setprecision(1) << (now_time - gridmap_time_).seconds() << "s未更新(1~5s), risk提升为2";
    }
  }

  // ---- robot self-spin before moving
  static double agular_rotate_ratio = cfg_agular_ratio_rotate;
  const double yaw_diff_path_robot = normalize2pi(path_yaw_ - robot_pose.yaw);
  if (chassistype_ == 10) {
    if (!is_first_fixed_) {
      // do not rotate if start from charge station, or may damage the charge
      // connector!!
      if (is_start_from_charge) {
        is_start_from_charge = false;
        if (std::fabs(yaw_diff_path_robot) <
            cfg_no_spin_yaw_tolerance)  // 修改：使用std::fabs
        {
          // go to next stage directly
          is_first_fixed_ = true;
          control_log.error_no = -2;
          recordLog();
          return true;
        }  // else, enable self-spin
      }
      // rotate
      if (checkyaw(robot_pose.yaw, path_yaw_)) {
        control_cmd.cmd_vel.angular.z =
            0;  // add by zhl@20200915, angular should set 0 (clear) after
                // rotate done
        control_cmd.cmd_vel.linear.x = 0;
        control_cmd.cmd_vel.linear.y = 0;
        is_first_fixed_ = true;
        control_log.error_no = -3;
        recordLog();
        return true;
      }

      if (is_start_rotate_direc_no_set_) {
        agular_rotate_ratio =
            cfg_agular_ratio_rotate *
            std::copysign(1.0, yaw_diff_path_robot);  // 修改：使用std::copysign
        is_start_rotate_direc_no_set_ = false;
      }

      double rotate_direction = std::copysign(1.0, agular_rotate_ratio);
      if (searchObstacleInRotatePath(rotate_direction) || (risk_ == 1)) {
        error_code_ = 4;
        control_log.error_no = 4;
        recordLog();
        if (node)
			LOG(WARNING) << "ERRORCODE016 [停车] 原地旋转遇障碍物: risk=" << risk_ << ", rotate_dir=" << std::fixed << std::setprecision(1) << rotate_direction << ", error_no=4";
        control_state.data = "rotating, obstacle.";
        if (pub_control_state_) {
          pub_control_state_->publish(control_state);
        }
        return false;
      }

      agular_rotate_ratio =
          std::fmin(
              std::fmax(0.1,  // 修改：使用std::fmin/fmax
                        cfg_rotate_ratio * std::fabs(yaw_diff_path_robot)),
              cfg_agular_ratio_rotate) *
          rotate_direction;  // 修改：使用std::fabs

      control_cmd.cmd_vel.linear.x = 0;
      control_cmd.cmd_vel.linear.y = 0;
      control_cmd.throttle = 0;
      control_cmd.cmd_vel.angular.z = agular_rotate_ratio;  // -
      control_cmd.type = 1;

      control_log.cmd_vel = control_cmd.cmd_vel.linear.x;
      control_log.cmd_angular = control_cmd.cmd_vel.angular.z;
      control_log.error_no = -4;
      last_speed_set = 0.0;
      recordLog();

      return true;
    }
  } else {
    if (!is_first_fixed_) {
      is_first_fixed_ = true;
      if (std::fabs(yaw_diff_path_robot) > cfg_no_spin_yaw_tolerance &&
          obstype_ != 1)  // 修改：使用std::fabs
      {
        control_cmd.cmd_vel.linear.x = 0.0;
        control_cmd.cmd_vel.linear.y = 0.0;
        if (node)
			LOG(ERROR) << "ERRORCODE020 [配置异常] 初始航向角偏差过大: yaw_diff=" << std::fixed << std::setprecision(3) << yaw_diff_path_robot << " > tolerance=" << cfg_no_spin_yaw_tolerance << ", robot_yaw=" << robot_pose.yaw << ", path_yaw=" << path_yaw_ << ", obstype=" << obstype_ << ", error_no=5";
        error_code_ = 7;
        control_log.error_no = 5;
        last_speed_set = 0.0;
        last_steer_set = 0.0;
        recordLog();
        control_state.data = "init yaw not acceptable.";
        if (pub_control_state_) {
          pub_control_state_->publish(control_state);
        }
        return false;
      }
    }
  }

  // ---------- follow distance set strategy
  // simple rules
  if (direct_ == 2) {
    followdis_ =
        std::fmax(std::fabs(last_speed_set), std::fabs(robot_real_speed_)) *
        cfg_backward_followdis_ratio;  // 修改：使用std::fmax/fabs
    // when car reversing, speed is very small, followdis is short, so no max
    followdis_ = followdis_ < cfg_backward_followdis_min
                     ? cfg_backward_followdis_min
                     : followdis_;
  } else {
    followdis_ =
        std::fmax(std::fabs(last_speed_set), std::fabs(robot_real_speed_)) *
        cfg_forward_followdis_ratio;
    followdis_ =
        followdis_ > cfg_forward_followdis_max   ? cfg_forward_followdis_max
        : followdis_ < cfg_forward_followdis_min ? cfg_forward_followdis_min
                                                 : followdis_;
  }

  if (node) LOG(INFO) << "obstype_=" << obstype_;

  planning_hold_required_ = false;
  planning_hold_reason_ = PlanningHoldReason::NONE;
  obstacle_index_ = -1;
  obstacle_distance_ = -1.0;
  obstacle_static_global_type_ = 0;

  if (obstype_ == 1) {
    int obstacle_found = searchObstacleInPath(vehicle_pose);
    if (obstacle_found == kAvoidanceBlocked ||
        obstacle_found == kAvoidancePathTooShort) {
      if (node)
		  LOG(WARNING) << "ERRORCODE027 [规划保持] searchObstacleInPath返回="
		               << obstacle_found << "(2param): replan_cnt="
		               << replan_failed_time_ << ", 不写入外部risk";
      replan_failed_time_++;
      if (replan_failed_time_ > 100) replan_failed_time_ = 0;
      planning_hold_required_ = true;
      planning_hold_reason_ =
          obstacle_found == kAvoidanceBlocked
              ? PlanningHoldReason::OBSTACLE_BLOCKED
              : PlanningHoldReason::PATH_TOO_SHORT;
      control_log.avoid += 4;
      is_planning_success_ = false;  // 局部绕障路径规划失败
      control_cmd.cmd_vel.linear.x = 0.0;
      control_cmd.cmd_vel.linear.y = 0.0;
      control_cmd.throttle = 0.0;
      control_cmd.brake = 1.0;
      hold_brake_ = true;
      last_speed_set = 0.0;
      error_code_ = obstacle_found == kAvoidanceBlocked
                        ? 4
                        : ld_decider_msgs::msg::PlanningResult::ERROR_INTERNAL_COMPUTE;
      recordLog();
      return false;
    } else {
      replan_failed_time_ = 0;
      obstacle_static_global_type_ = searchObstacleInGlobalPath();
    }
  } else {
    if (is_avoid_) {
      is_avoid_ = false;
    }
    obstacle_static_global_type_ = searchObstacleInGlobalPath();
  }
  control_log.avoid = static_cast<int>(is_avoid_);  // 修改：使用static_cast

  bool is_stop = false;
  if (obstacle_static_global_type_ != 2) {
    global_velocity.changeVelocity(point_index_nearest, obstacle_index_,
                                   obstacle_distance_, is_stop);
  }

  if (risk_ == 1)  // replan
  {
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    hold_brake_count_ = 0;
    control_log.hold_brake = hold_brake_;
    control_cmd.cmd_vel.linear.y = 0.0;
    if (control_cmd.cmd_vel.linear.x - robot_real_speed_ < -0.5) {
      control_cmd.cmd_vel.linear.y = -10.0;
    }
    control_cmd.cmd_vel.angular.x = 0.0;
    control_cmd.cmd_vel.angular.z = 0.0;
    // akam chassis
    control_cmd.steer = 0.0;
    control_cmd.throttle = 0.0;

    if (node)
		LOG(WARNING) << "ERRORCODE004 [AEB] risk=1紧急停车! risk_first=" << risk_first_ << ", risk_second=" << risk_second_ << ", risk_level=" << control_log.risk_level << ", near_idx=" << point_index_nearest << ", ego_speed=" << std::fixed << std::setprecision(3) << robot_real_speed_;
    obstacle_distance_ =
        static_cast<double>(risk_) * 0.01;  // 修改：使用static_cast
    obstacle_index_ = point_index_nearest;
    control_log.obstacle_dis = obstacle_distance_;
    control_log.obstacle_index = obstacle_index_;
    control_log.risk_level = risk_;
    control_log.error_no = 7;
    last_speed_set = 0.0;
    recordLog();
    control_state.data = "Obstacle aroud, stop.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    /*displayObstacleLocation(chassis_left_width_, chassis_right_width_,
                            chassis_length_, chassis_baselink2back_);*/

    error_code_ = 4;
    return false;
  } else {
    if (hold_brake_) {
      hold_brake_count_++;
      if (hold_brake_count_ >
          static_cast<unsigned int>(cfg_hold_brake_time /
                                    0.1))  // 修改：使用static_cast
      {
        hold_brake_ = false;
        hold_brake_count_ = 0;
      }
    } else {
      hold_brake_count_ = 0;
    }
  }

  // ---- publish obstacle information ----
  geometry_msgs::msg::Point obstacle_info;  // 修改：消息类型
  if (obstacle_index_ < 0) {
    obstacle_info.x = -1.0;
    obstacle_info.y = -1.0;
    obstacle_info.z = -1.0;
  } else {
    obstacle_info.x = global_plan_.at(obstacle_index_).pose.position.x;
    obstacle_info.y = global_plan_.at(obstacle_index_).pose.position.y;
    obstacle_info.z = obstacle_distance_;
  }
  if (pub_obstacle_) {  // 检查发布器
    pub_obstacle_->publish(obstacle_info);
  }
  control_log.obstacle_index = obstacle_index_;
  control_log.obstacle_x = obstacle_info.x;
  control_log.obstacle_y = obstacle_info.y;
  control_log.obstacle_dis = obstacle_distance_;

  if (e_stop_ || e_stop_first_)  // 急停按键
  {
    if (node)
		LOG(WARNING) << "ERRORCODE003 [AEB] 急停触发! e_stop=" << e_stop_ << ", e_stop_first=" << e_stop_first_ << ", ego_speed=" << std::fixed << std::setprecision(3) << robot_real_speed_ << ", error_no=8";
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    control_log.hold_brake = hold_brake_;
    control_cmd.cmd_vel.linear.y = -10.0;
    control_cmd.cmd_vel.angular.x = 0.0;
    control_cmd.cmd_vel.angular.z = 0.0;
    // akam chassis
    control_cmd.steer = 0.0;
    control_cmd.throttle = 0.0;

    control_log.obstacle_dis = obstacle_distance_;
    control_log.obstacle_index = obstacle_index_;
    control_log.error_no = 8;
    error_code_ = 18;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "Emergency, stop.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    return true;
  }
  if (is_stop && std::fabs(robot_real_speed_) < 0.05)  // replan
  {
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = 0.0;
    control_cmd.cmd_vel.angular.x = 0.0;
    control_cmd.cmd_vel.angular.z = 0.0;
    // akam chassis
    control_cmd.steer = 0.0;
    control_cmd.throttle = 0.0;
    control_log.obstacle_dis = obstacle_distance_;
    control_log.obstacle_index = obstacle_index_;
    control_log.error_no = 9;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    if(node)
		LOG(INFO) << "ERRORCODE018 [停车] 前方障碍物停车: obs_idx=" << obstacle_index_ << ", obs_dist=" << std::fixed << std::setprecision(3) << obstacle_distance_ << ", ego_speed=" << robot_real_speed_ << ", error_no=9";
    control_state.data = "Obstacle in front, keep stopping.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    error_code_ = 4;
    return false;
  }

  // ---------- search follow point index
  // search start from nearest point
  for (unsigned int i = point_index_nearest; i < global_plan_.size(); i++) {
    if (i == global_plan_.size() - 1) {
      point_index_follow = static_cast<unsigned int>(global_plan_.size() - 1);
      break;
    }

    double dx = global_plan_[i].pose.position.x - current_pose_.position.x;
    double dy = global_plan_[i].pose.position.y - current_pose_.position.y;
    double distance = std::sqrt(dx * dx + dy * dy);
    if (distance > followdis_) {
      point_index_follow = i;
      break;
    }
  }

  // ---------- search turn light point index
  // search start from nearest point
  std_msgs::msg::Int16 turn_light;  // 修改：消息类型
  turn_light.data = 0;
  getTurnLight(turn_light);
  if (direct_ == 2) {
    turn_light.data *= -1;
  }
  if (pub_turn_light_) {  // 检查发布器
    pub_turn_light_->publish(turn_light);
  }

  // ---------- get follow point pose
  geometry_msgs::msg::Point follow_point;  // 修改：消息类型
  geometry_msgs::msg::Pose follow_pose;    // 修改：消息类型
  follow_point.x = global_plan_[point_index_follow].pose.position.x;
  follow_point.y = global_plan_[point_index_follow].pose.position.y;

  // ---------- set akam car steering by calculate curvature between current
  // point and follow point
  double kappa = calcCurvature(follow_point, predict_pose);
  double steer = 0;
  if (std::fabs(kappa) > KAPPA_MIN_)  // 修改：使用std::fabs
  {
    // 转弯半径 -> 阿卡曼底盘转向角
    double turn_radius = 1.0 / kappa;
    steer = std::atan2(vehicle_length_,
                       std::fabs(turn_radius));  // 修改：使用std::atan2/fabs
    if (turn_radius < 0) {
      steer *= -1;
    }
  }

  // smooth accelerate
  size_t velocity_index = point_index_nearest + 1;
  if (velocity_index > global_velocity.prev_velocity_plan_.vels.size() - 1) {
    velocity_index = global_velocity.prev_velocity_plan_.vels.size() - 1;
  }
  double car_speed_set =
      global_velocity.new_velocity_plan_.vels[velocity_index];

  double cte = near_point_distance_;  // replace cte with near_point_distance

  // smooth with cte
  double min_cte_slow = cfg_slow_cte_min;
  double max_cte_slow = cfg_slow_cte_max;
  if (std::fabs(ref_curvature) < eps)  // 修改：使用std::fabs
  {
    min_cte_slow = cfg_line_slow_cte_min;
    max_cte_slow = cfg_line_slow_cte_max;
  }
  double speed_by_cte = car_speed_set;
  if (cte > max_cte_slow) {
    speed_by_cte = cfg_boot_min_linear;
  } else if (cte > min_cte_slow) {
    speed_by_cte = (1 - (cte - min_cte_slow) / (max_cte_slow - min_cte_slow)) *
                       (car_speed_set - cfg_boot_min_linear) +
                   cfg_boot_min_linear;
  }
  car_speed_set =
      std::fmin(car_speed_set, speed_by_cte);  // 修改：使用std::fmin

  // ---- solve velocity change highly after obstacle avoidance ----
  double delta_speed = 0.2;
  double start_speed =
      std::fmin(std::fabs(robot_real_speed_) + delta_speed,
                std::fabs(last_speed_set));  // 修改：使用std::fmin/fabs
  if (car_speed_set > start_speed) {
    car_speed_set = std::fmin(
        car_speed_set,  // 修改：使用std::fmin/fmax
        std::fmax(start_speed, cfg_boot_min_linear) + 0.1 * cfg_max_acc);
  }

  // local avoid velocity plan
  if (is_avoid_) {
    car_speed_set =
        std::fmin(std::fabs(cfg_max_linear_avoid),  // 修改：使用std::fmin/fabs
                  std::sqrt(std::fabs(0.05 / kappa))) *
        std::copysign(1.0, car_speed_set);  // 修改：使用std::sqrt/copysign
    if (last_speed_set > car_speed_set) {
      car_speed_set = decelerateWithSignal(last_speed_set, car_speed_set,
                                           2.0 * cfg_deceleration_decelerate);
    }
	static bool _avoid_once = false;   // 放在函数开始处（或if之前）
	if (node) {
		// 如果node不为空，可以执行某些操作，但不需要再定义_avoid_once
	}
	if (!_avoid_once) { _avoid_once = true; LOG(INFO) << "[avoid] entering avoid mode"; }
  }

  if (risk_ == 2 || obstacle_static_global_type_ == 2 || locate_type_ == 3 ||
      locate_state_ == 1 || rain_grade_ != 0) {
    if (node)
		LOG(INFO) << "[减速] 触发减速: risk=" << risk_ << ", obs_type=" << obstacle_static_global_type_ << ", locate_type=" << locate_type_ << ", locate_state=" << locate_state_ << ", rain=" << rain_grade_;
    double raw_speed = global_velocity.raw_velocity_plan_.vels[velocity_index];
    double raw_speed_decelerate_min = raw_speed;
    if (risk_ == 2) {
      raw_speed_decelerate_min =
          std::fmax(raw_speed * cfg_deceleration_ratio,
                    cfg_boot_min_linear);  // 修改：使用std::fmax
    }
    if (rain_grade_ == 3) {
      raw_speed_decelerate_min = std::fmin(
          raw_speed * 0.6, raw_speed_decelerate_min);  // 修改：使用std::fmin
    } else if (rain_grade_ == 4) {
      raw_speed_decelerate_min =
          std::fmin(raw_speed * 0.3, raw_speed_decelerate_min);
    }

    if (std::fabs(car_speed_set) >=
        std::fabs(last_speed_set))  // 修改：使用std::fabs
    {
      double deceleration_decelerate = cfg_deceleration_decelerate;
      if (obstacle_static_global_type_ == 2) {
        deceleration_decelerate = 2.0 * cfg_deceleration_decelerate;
        if (std::fabs(last_speed_set) > cfg_boot_min_linear) {
          car_speed_set = decelerateWithSignal(
              last_speed_set, cfg_boot_min_linear, deceleration_decelerate);
        }
      } else if (risk_ == 2 || rain_grade_ == 3 || rain_grade_ == 4) {
        if (std::fabs(last_speed_set) >= raw_speed_decelerate_min) {
          car_speed_set =
              decelerateWithSignal(last_speed_set, raw_speed_decelerate_min,
                                   deceleration_decelerate);
        }
      } else {
        if (std::fabs(last_speed_set) > cfg_locate_dead_reckoning_speed_) {
          car_speed_set = decelerateWithSignal(
              last_speed_set, cfg_locate_dead_reckoning_speed_,
              cfg_locate_dead_reckoning_deceleration_);
        }
      }
    }
  }

  car_speed_set = std::fmin(car_speed_set,
                            std::fabs(last_speed_set) +
                                0.1 * cfg_max_acc);  // 修改：使用std::fmin/fabs
  if (direct_ == 2) {
    car_speed_set = -std::fmin(std::fabs(car_speed_set), cfg_max_linear_back);
  }

  if (car_speed_set == 0.0) {
    hold_brake_ = true;
    control_log.hold_brake = hold_brake_;
    control_cmd.brake = 1.0;
    control_cmd.cmd_vel.linear.y = -10.0;
    if (node)
		LOG(INFO) << "ERRORCODE029 [停车] 速度规划为0: car_speed_set=0, 触发hold_brake";
  }

  // [NEW] NaN/Inf detection
  if (std::isnan(car_speed_set) || std::isinf(car_speed_set) ||
      std::isnan(kappa) || std::isinf(kappa)) {
    LOG(ERROR) << "ERRORCODE032 [CTRL_ANOMALY] NaN/Inf cmd_vel=" << car_speed_set
               << ", kappa=" << kappa << ", near_idx=" << point_index_nearest;
    car_speed_set = 0.0; kappa = 0.0;
  }

  last_speed_set = car_speed_set;

  // ---------- commands setup
  // diff chassis command
  control_cmd.cmd_vel.linear.x = car_speed_set;                    // m/s
  control_cmd.cmd_vel.angular.x = kappa * cfg_agular_ratio_drive;  //  1/m
  control_cmd.cmd_vel.angular.z =
      (kappa * robot_real_speed_) * cfg_agular_ratio_drive;  // rad/s
  if (std::fabs(robot_real_speed_) < cfg_boot_min_linear &&
      std::fabs(car_speed_set) >= cfg_boot_min_linear)  // 修改：使用std::fabs
  {
    control_cmd.cmd_vel.angular.z =
        (kappa * car_speed_set) * cfg_agular_ratio_drive;  // rad/s
  }

  control_cmd.cmd_vel.angular.z =
      std::fmax(-cfg_max_angular,  // 修改：使用std::fmax/fmin
                std::fmin(control_cmd.cmd_vel.angular.z, cfg_max_angular));

  // ---- add angular speed according to object angle when avoiding----
  geometry_msgs::msg::Point follow_point_relative =
      calcRelativeCoordinate(follow_point, current_pose_);  // 修改：消息类型
  if (is_avoid_ && chassistype_ == 10) {
    double object_angle =
        std::atan2(follow_point_relative.y,
                   follow_point_relative.x);  // 修改：使用std::atan2
    if ((std::fabs(object_angle) > 0.20))     // 修改：使用std::fabs
    {
      double deta_angular_z =
          std::fmin(0.5 * std::fabs(object_angle),
                    cfg_max_angular) *       // 修改：使用std::fmin/fabs
          std::copysign(1.0, object_angle);  // 修改：使用std::copysign
      control_cmd.cmd_vel.angular.z += deta_angular_z;
      control_cmd.cmd_vel.angular.z =
          std::fmax(-cfg_max_angular,  // 修改：使用std::fmax/fmin
                    std::fmin(control_cmd.cmd_vel.angular.z, cfg_max_angular));
      control_cmd.cmd_vel.linear.x = std::fmin(
          control_cmd.cmd_vel.linear.x,  // 修改：使用std::fmin
          std::fabs(0.1 /
                    control_cmd.cmd_vel.angular.z));  // 修改：使用std::fabs
    }
  }

  // stop steer or spin when running speed is almost zero
  if (std::fabs(control_cmd.cmd_vel.linear.x) < 0.001)  // 修改：使用std::fabs
  {
    control_cmd.cmd_vel.angular.x = 0.0;
    control_cmd.cmd_vel.angular.z = 0.0;  // rad/s
  }

  // record
  control_log.follow_index = point_index_follow;
  control_log.follow_x = follow_point.x;
  control_log.follow_y = follow_point.y;
  control_log.follow_y_relative = follow_point_relative.y;
  control_log.follow_dis = followdis_;

  control_log.cmd_vel = control_cmd.cmd_vel.linear.x;
  control_log.cmd_angular = control_cmd.cmd_vel.angular.z;
  control_log.cmd_throttle = control_cmd.throttle;
  control_log.cmd_steer = steer / M_PI * 180;
  control_log.turn_light = turn_light.data;

  // akam chassis command
  if (!xy_tolerance_latch_) {
    control_cmd.throttle = car_speed_set * 3.6;  // m/s -> km/h
    control_cmd.steer =
        steer * cfg_agular_ratio_drive + cfg_steering_angle_offset;  // rad
    control_cmd.steer = std::fmin(
        std::fmax(
            last_steer_set - 0.1 * cfg_steer_rate,  // 修改：使用std::fmin/fmax
            control_cmd.steer),
        last_steer_set + 0.1 * cfg_steer_rate);
    if (control_cmd.steer > cfg_max_steering) {
      saturated_count_ += 1;
      control_cmd.steer = cfg_max_steering;
    } else if (control_cmd.steer < -cfg_max_steering) {
      saturated_count_ += 1;
      control_cmd.steer = -cfg_max_steering;
    } else {
      saturated_count_ = 0;
    }
    if (is_with_trailer_static) {
      control_cmd.steer = std::fmin(
          std::fmax(-cfg_max_steering_with_trailer,  // 修改：使用std::fmin/fmax
                    control_cmd.steer),
          cfg_max_steering_with_trailer);
    }

    control_log.cmd_steer = control_cmd.steer / M_PI * 180;
    // ----- steering angle is saturated for two second
    if (saturated_count_ > 20) {
      if (node)
		  LOG(WARNING) << "ERRORCODE025 [控制异常] 转向饱和超过2秒: saturated_cnt=" << saturated_count_ << ", steer=" << std::fixed << std::setprecision(3) << control_cmd.steer << "rad(" << std::setprecision(1) << (control_cmd.steer / M_PI * 180) << "deg), max_steer=" << cfg_max_steering << ", CTE=" << near_point_distance_;
    }

    if (control_cmd.throttle * robot_real_speed_ < 0.0 &&
        std::fabs(robot_real_speed_) > 0.3)  // 修改：使用std::fabs
    {
      sliding_back_count_ += 1;
    } else {
      sliding_back_count_ = 0;
    }
  }
  last_steer_set = control_cmd.steer;

  if ((obstacle_index_ != -1) &&
      (std::fabs(control_cmd.cmd_vel.linear.x) < 0.02))  // replan
  {
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = -10.0;
    error_code_ = 4;
    control_log.error_no = 10;
    last_speed_set = 0.0;
    recordLog();
    if (node)
		LOG(INFO) << "ERRORCODE019 [停车] 障碍物前方控制停车: obs_idx=" << obstacle_index_ << ", cmd_speed=" << std::fixed << std::setprecision(3) << control_cmd.cmd_vel.linear.x << "(<0.02), error_no=10";
    control_state.data = "Obstacle in front, control stop.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    return false;
  }

  if (!xy_tolerance_latch_ &&
      (point_index_nearest == (global_path_size_ - 1))) {
    if (((local_goal_.x < -xy_tolerance_) && (direct_ == 1)) ||
        ((local_goal_.x > xy_tolerance_) && (direct_ == 2))) {
      control_cmd.cmd_vel.linear.x = 0.0;
      control_cmd.cmd_vel.linear.y = 0.0;
      if (node)
		  LOG(WARNING) << "ERRORCODE015 [停车] 超过目标点: local_goal.x=" << std::fixed << std::setprecision(3) << local_goal_.x << ", xy_tolerance=" << xy_tolerance_ << ", direct=" << direct_ << ", near_idx=" << point_index_nearest << "/" << global_path_size_ << ", error_no=11";
      error_code_ = 8;
      control_log.error_no = 11;
      recordLog();
      control_state.data = "ERRORCODE029 ROBOT IS FAR AWAY OVER GOAL.";
      if (pub_control_state_) {
        pub_control_state_->publish(control_state);
      }
      return false;
    }
  }

  // ----- do stop
  if (xy_tolerance_latch_) {
    // car reversing to charge station
    // if the car has arrived at the charge connector, keep reversing to make
    // sure the connection is strong enouch this action may triger wrong stop,
    // but it is ok.

    if ((direct_ == 2) && (keep_reverse_cnt > 0)) {
      keep_reverse_cnt--;
      if (node)
		  LOG(INFO) << "pp-controller: keep reversing " << keep_reverse_cnt;
      control_log.error_no = -6;
      recordLog();
      return true;
    }

    if (chassistype_ == 10) {
      // do end rotation if required
      if (!is_end_fixed_ && do_end_fixed_) {
        const double yaw_diff_goal_robot =
            normalize2pi(goal_yaw_ - robot_pose.yaw);
        if (is_goal_rotate_direc_no_set_) {
          agular_rotate_ratio =
              cfg_agular_ratio_rotate *
              std::copysign(1.0,
                            yaw_diff_goal_robot);  // 修改：使用std::copysign
          is_goal_rotate_direc_no_set_ = false;
        }

        if (!checkyaw(robot_pose.yaw, goal_yaw_)) {
          if (risk_ == 1) {
            error_code_ = 4;
            control_log.error_no = 16;
            recordLog();
            if (node)
				LOG(WARNING) << "ERRORCODE017 [停车] 终点旋转遇障碍物: risk=" << risk_ << ", error_no=16";
            control_state.data = "rotating, obstacle.";
            if (pub_control_state_) {
              pub_control_state_->publish(control_state);
            }
            return false;
          }

          agular_rotate_ratio =
              std::fmin(
                  std::fmax(0.1,  // 修改：使用std::fmin/fmax
                            cfg_rotate_ratio * std::fabs(yaw_diff_goal_robot)),
                  cfg_agular_ratio_rotate) *  // 修改：使用std::fabs
              std::copysign(1.0,
                            agular_rotate_ratio);  // 修改：使用std::copysign

          control_cmd.cmd_vel.linear.x = 0;
          control_cmd.cmd_vel.linear.y = 0;
          control_cmd.throttle = 0;
          control_cmd.cmd_vel.angular.z = agular_rotate_ratio;  // -
          control_cmd.type = 1;
          control_log.cmd_vel = control_cmd.cmd_vel.linear.x;
          control_log.cmd_angular = control_cmd.cmd_vel.angular.z;
          control_log.error_no = -5;
          recordLog();
          return true;
        }
        is_end_fixed_ = true;
      }
    }

    // ----- reset important variables
    // diff chassis
    control_state.data = "goal is arrived.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    control_cmd.cmd_vel.linear.x = 0;
    control_cmd.cmd_vel.linear.y = -10.0;
    control_cmd.cmd_vel.angular.x = 0.0;  //  1/m
    control_cmd.cmd_vel.angular.z = 0;
    // akam chassis
    control_cmd.steer = 0;
    control_cmd.throttle = 0;

    control_cmd.brake = 1.0;
    hold_brake_ = true;
    hold_brake_count_ = 0;

    // ----- end delay
    // if(last_valid_control_ + rclcpp::Duration::from_seconds(enddelay_) >
    // node->now())
    //    return true;

    // ----- really end
    if (std::fabs(robot_real_speed_) < 0.005)  // 修改：使用std::fabs
    {
      std::lock_guard<std::mutex> lk(reached_flags_mutex_);
      if (!planning_reached_) {
        planning_reached_ = true;  // 仅置规划到达，不写 goal_reached_
        if (node)
			LOG(INFO) << "[ReachedFlags] PLANNING_REACHED set TRUE (speed=" << std::fixed << std::setprecision(4) << robot_real_speed_ << "), control_reached=" << (control_reached_ ? 1 : 0) << ", goal_reached=" << (goal_reached_ ? 1 : 0) << " -> 减速停车，继续发零速 Topic，不上报 move_base";
      }
    }
  }
  control_log.error_no = -7;

  recordLog();
  return true;
}

bool LocalPathPlanner::isGoalReached() {
  std::lock_guard<std::mutex> lk(reached_flags_mutex_);
  if (goal_reached_) {
    auto node = node_;  // 修改：获取节点指针
    if (node)
		LOG(INFO) << "[isGoalReached] TRUE (planning_reached=" << (planning_reached_ ? 1 : 0) << ", control_reached=" << (control_reached_ ? 1 : 0) << "), goal(" << std::fixed << std::setprecision(2) << global_goal_.x << "," << global_goal_.y << "), ego_speed=" << std::setprecision(3) << robot_real_speed_;
  }
  return goal_reached_;
}

double LocalPathPlanner::decelerateWithSignal(const double& last_speed,
                                              const double& end_speed,
                                              const double& deceleration) {
  if (std::fabs(last_speed) <= std::fabs(end_speed))  // 修改：使用std::fabs
  {
    return end_speed;
  }
  double deceleration_speed =
      std::fabs(last_speed) - 0.1 * deceleration;   // 修改：使用std::fabs
  return std::fmax(deceleration_speed, end_speed);  // 修改：使用std::fmax
}

bool LocalPathPlanner::getRobotPose(
    geometry_msgs::msg::PoseStamped& global_pose) {
  auto node = node_;  // 修改：获取节点指针
  if (!node) {
	  LOG(ERROR) << "Node is not available";
    return false;
  }

  // 修改：使用tf2_ros::Buffer
  if (!tf_buffer_) {
	  LOG(ERROR) << "TF buffer is not available";
    return false;
  }

  geometry_msgs::msg::TransformStamped transform;  // 修改：消息类型
  try {
    // 修改：使用tf2 lookupTransform
    // ROS2中需要使用节点时钟
    rclcpp::Time now = node->now();
    transform = tf_buffer_->lookupTransform(
        "map",                               // 目标坐标系
        "base_link",                         // 源坐标系
        now,                                 // 使用当前时间
        rclcpp::Duration::from_seconds(1.0)  // 超时时间
    );

    // 方法1：直接从transform创建pose（推荐）
    global_pose.header = transform.header;
    global_pose.pose.position.x = transform.transform.translation.x;
    global_pose.pose.position.y = transform.transform.translation.y;
    global_pose.pose.position.z = transform.transform.translation.z;
    global_pose.pose.orientation = transform.transform.rotation;

    return true;
  } catch (tf2::TransformException& ex)  // 修改：使用tf2异常类型
  {
	  LOG(ERROR) << "TF Error looking up robot pose: " << ex.what();
    return false;
  }
}

int LocalPathPlanner::getError() { return ctrl_error_code_snapshot_; }

int LocalPathPlanner::getRunState() {
  if (is_avoid_) return 1;
  return 0;
}

void LocalPathPlanner::getBypassPlanStatusAndPath(
    bool& is_planning_success,
    sta_nav_msgs::msg::Curve& local_bypass_path) {  // 修改：消息类型
  is_planning_success = is_planning_success_;
  if (!is_planning_success) {
    auto node = node_;
    if (node)
		LOG(INFO) << "is_planning_success = " << is_planning_success;
    local_bypass_path.points.clear();
  } else {
    local_bypass_path = local_bypass_path_;
  }
}

void LocalPathPlanner::getAvoidancePoint(
    bool& has_avoid_point,
    geometry_msgs::msg::Point& avoid_point) {  // 修改：消息类型
  has_avoid_point = has_avoid_point_;
  if (!has_avoid_point) {
    auto node = node_;
    if (node)
		LOG(INFO) << "has_avoid_point = " << has_avoid_point;
  } else {
    avoid_point = avoid_point_;
  }
}

bool LocalPathPlanner::checkyaw(const double& yawrobot, const double& yawgoal) {
  // diffyaw is in the interval [-pi,+pi] radians
  if (std::fabs(normalize2pi(yawgoal - yawrobot)) >
      theta_tolerance_)  // 修改：使用std::fabs
    return false;
  return true;
}

void LocalPathPlanner::checkLocation() {
  geometry_msgs::msg::Pose predict_pose;  // 修改：消息类型
  predict_pose = last_robot_pose_;
  double ds = 0.1 * robot_raw_speed_;
  double last_yaw =
      tf2::getYaw(last_robot_pose_.orientation);       // 修改：使用tf2::getYaw
  predict_pose.position.x += std::cos(last_yaw) * ds;  // 修改：使用std::cos
  predict_pose.position.y += std::sin(last_yaw) * ds;  // 修改：使用std::sin

  // 修改：使用tf2进行位姿变换
  tf2::Transform current_pose_tf;
  tf2::fromMsg(current_pose_, current_pose_tf);  // 修改：使用tf2::fromMsg

  tf2::Transform predict_pose_tf;
  tf2::fromMsg(predict_pose, predict_pose_tf);

  // 计算相对变换
  tf2::Transform relative_tf = predict_pose_tf.inverse() * current_pose_tf;

  geometry_msgs::msg::Pose relative_pose;  // 修改：消息类型
  tf2::toMsg(relative_tf, relative_pose);  // 修改：使用tf2::toMsg

  double rel_x = std::fabs(relative_pose.position.x);
  double rel_y = std::fabs(relative_pose.position.y);
  double rel_yaw =
      std::fabs(normalize2pi(tf2::getYaw(relative_pose.orientation)));

  bool is_skip = (rel_x > cfg_location_x_tolerance) ||
                 (rel_y > cfg_location_y_tolerance) ||
                 (rel_yaw > cfg_location_yaw_tolerance);

  int old_locate_state = locate_state_;

  if (locate_type_ == 2) {
    if (is_skip) {
      locate_state_ = 3;
    } else {
      locate_state_ = 0;
    }
  } else {
    if (is_skip) {
      if (lidar_locate_state_ == 0 || lidar_locate_state_ == 1) {
        locate_state_ = 3;
      } else {
        locate_state_ = 2;
      }
    } else {
      locate_state_ = lidar_locate_state_;
    }
  }

  if (is_skip && locate_state_ != old_locate_state) {
	  auto node = node_;
	  if (node)
		  LOG(WARNING) << "ERRORCODE008 [定位异常] 检测到定位跳变! rel_x=" << std::fixed << std::setprecision(3) << rel_x
		  << "(tol=" << cfg_location_x_tolerance << "), rel_y=" << rel_y
		  << "(tol=" << cfg_location_y_tolerance << "), rel_yaw=" << rel_yaw
		  << "(tol=" << cfg_location_yaw_tolerance << "), speed=" << robot_raw_speed_
		  << ", locate_type=" << locate_type_ << ", lidar_state=" << lidar_locate_state_
		  << ", locate_state: " << old_locate_state << "->" << locate_state_;
  }
}

double LocalPathPlanner::normalize2pi(const double& angle) {
  double angle_pi = std::fmod(angle, 2.0 * M_PI);  // 修改：使用std::fmod
  if (angle_pi > M_PI) {
    angle_pi -= 2.0 * M_PI;
  }
  if (angle_pi < (-M_PI)) {
    angle_pi += 2.0 * M_PI;
  }
  return angle_pi;
}

void LocalPathPlanner::recordLog() {
  std::vector<double> record;
  record.clear();

  record.push_back(
      static_cast<double>(control_log.version));  // 修改：使用static_cast
  record.push_back(static_cast<double>(control_log.loop_id));

  record.push_back(static_cast<double>(control_log.ego_x));
  record.push_back(static_cast<double>(control_log.ego_y));
  record.push_back(static_cast<double>(control_log.ego_yaw));
  record.push_back(static_cast<double>(control_log.ego_steer));
  record.push_back(static_cast<double>(control_log.ego_v));
  record.push_back(
      static_cast<double>(control_log.ego_w));  // robot_angular_velocity

  record.push_back(static_cast<double>(control_log.goal_x));
  record.push_back(static_cast<double>(control_log.goal_y));
  record.push_back(static_cast<double>(control_log.goal_yaw));

  record.push_back(static_cast<double>(control_log.near_index));
  record.push_back(static_cast<double>(control_log.near_x));
  record.push_back(static_cast<double>(control_log.near_y));

  record.push_back(static_cast<double>(control_log.follow_index));
  record.push_back(static_cast<double>(control_log.follow_x));
  record.push_back(static_cast<double>(control_log.follow_y));
  record.push_back(static_cast<double>(control_log.follow_y_relative));
  record.push_back(static_cast<double>(control_log.follow_dis));
  record.push_back(static_cast<double>(control_log.ref_yaw));

  record.push_back(static_cast<double>(control_log.obstacle_index));
  record.push_back(static_cast<double>(control_log.obstacle_x));
  record.push_back(static_cast<double>(control_log.obstacle_y));
  record.push_back(static_cast<double>(control_log.obstacle_dis));
  record.push_back(static_cast<double>(control_log.stop_distance));
  record.push_back(static_cast<double>(control_log.cte));

  record.push_back(static_cast<double>(control_log.curvature));
  record.push_back(static_cast<double>(control_log.cmd_vel));  // kappa
  record.push_back(static_cast<double>(control_log.cmd_angular));
  record.push_back(static_cast<double>(control_log.cmd_throttle));
  record.push_back(static_cast<double>(control_log.cmd_steer));
  record.push_back(static_cast<double>(control_log.turn_light));
  record.push_back(static_cast<double>(control_log.error_no));
  record.push_back(static_cast<double>(control_log.risk_level));
  record.push_back(static_cast<double>(control_log.left_width));
  record.push_back(static_cast<double>(control_log.right_width));
  record.push_back(static_cast<double>(control_log.avoid));
  record.push_back(static_cast<double>(control_log.hold_brake));

  // [监控日志] 每控制周期以 THROTTLE 方式输出关键状态，帮助运行时诊断
  if (node_) {
	  LOG(INFO) << "[MONITOR] loop=" << control_log.loop_id
		  << " ego=(" << std::fixed << std::setprecision(2) << control_log.ego_x
		  << "," << control_log.ego_y << ",yaw=" << control_log.ego_yaw << ")"
		  << " v=" << std::setprecision(3) << control_log.ego_v
		  << " steer=" << control_log.ego_steer
		  << " near_idx=" << control_log.near_index
		  << " follow_idx=" << control_log.follow_index
		  << " obs_idx=" << control_log.obstacle_index
		  << " obs_dist=" << std::setprecision(3) << control_log.obstacle_dis
		  << " cte=" << control_log.cte
		  << " cmd_vel=" << control_log.cmd_vel
		  << " cmd_steer=" << control_log.cmd_steer
		  << " error=" << control_log.error_no
		  << " risk=" << control_log.risk_level
		  << " e_stop=" << static_cast<int>(e_stop_ || e_stop_first_);
  }

  //// [BUG FIX] log_data 为空时不写入（避免空指针崩溃）
  //if (log_data) {
  //  log_data->write(record);
  //}

  resetLog();
}

void LocalPathPlanner::resetLog() {
  control_log.version = version_;
  control_log.loop_id = 0;

  control_log.ego_x = 0.0;
  control_log.ego_y = 0.0;
  control_log.ego_yaw = 0.0;
  control_log.ego_steer = 0.0;
  control_log.ego_v = 0.0;
  control_log.ego_w = 0.0;  // robot_angular_velocity

  control_log.goal_x = 0.0;
  control_log.goal_y = 0.0;
  control_log.goal_yaw = 0.0;

  control_log.near_index = 0;
  control_log.near_x = 0.0;
  control_log.near_y = 0.0;

  control_log.follow_index = 0;
  control_log.follow_x = 0.0;
  control_log.follow_y = 0.0;
  control_log.follow_y_relative = 0.0;
  control_log.follow_dis = 0.0;
  control_log.ref_yaw = 0.0;

  control_log.obstacle_index = -1;
  control_log.obstacle_x = 0.0;
  control_log.obstacle_y = 0.0;
  control_log.obstacle_dis = -2.0;
  control_log.stop_distance = 0.0;

  control_log.cte = 0.0;

  control_log.curvature = 0.0;
  control_log.cmd_vel = 0.0;  // kappa
  control_log.cmd_angular = 0.0;
  control_log.cmd_throttle = 0.0;
  control_log.cmd_steer = 0.0;
  control_log.turn_light = 0;
  control_log.error_no = -1;
  control_log.risk_level = 0;
  control_log.left_width = chassis_left_width_;
  control_log.right_width = chassis_right_width_;

  control_log.avoid = false;
  control_log.hold_brake = false;
}

void LocalPathPlanner::updateRiskLevel() {
  // risk_first
  if (risk_first_ == 0) {
    control_log.risk_level = 0;
  } else if (risk_first_ == 1) {
    control_log.risk_level = 10;
  } else if (risk_first_ == 2) {
    control_log.risk_level = 20;
  }

  // risk_second
  if (risk_second_ == 0) {
    control_log.risk_level += 0;
  } else if (risk_second_ == 1) {
    control_log.risk_level += 1;
  } else if (risk_second_ == 2) {
    control_log.risk_level += 2;
  }

  // final risk
  if (control_log.risk_level == 1 || control_log.risk_level == 10 ||
      control_log.risk_level == 11 || control_log.risk_level == 12 ||
      control_log.risk_level == 21) {
    risk_ = 1;
  } else if (control_log.risk_level == 2 || control_log.risk_level == 20 ||
             control_log.risk_level == 22) {
    risk_ = 2;
  } else {
    risk_ = 0;
  }
}

bool LocalPathPlanner::getPointCost(double x, double y, unsigned int& cost) {
  // 修改：使用ROS2 Costmap2DROS
  if (!costmap_ros_) {
    auto node = node_;
    if (node) LOG(ERROR) << "ERRORCODE033 [FATAL] Costmap is not available";
    return false;
  }

  unsigned int cell_x, cell_y;
  auto costmap = costmap_ros_->getCostmap();
  if (costmap->worldToMap(x, y, cell_x, cell_y)) {
    cost = costmap->getCost(cell_x, cell_y);
    return true;
  }
  return false;
}

bool LocalPathPlanner::getPointDis(double x, double y, unsigned int& cost) {
  cost = 0;
  double robot_x = current_pose_.position.x;
  double robot_y = current_pose_.position.y;
  double robot_yaw =
      tf2::getYaw(current_pose_.orientation);  // 修改：使用tf2::getYaw
  double local_x =
      std::sin(robot_yaw) * (y - robot_y) +
      std::cos(robot_yaw) * (x - robot_x);  // 修改：使用std::sin/cos
  double local_y =
      std::cos(robot_yaw) * (y - robot_y) - std::sin(robot_yaw) * (x - robot_x);
  int index_x = static_cast<int>((left_b_ - local_y + 0.1) /
                                 0.1);  // 修改：使用static_cast
  int index_y = static_cast<int>((local_x - (down_b_ - 0.1)) / 0.1);
  if (index_x < 0 || index_x > 201) {
    return false;
  }
  if (index_y < 0 || index_y > 351) {
    return false;
  }
  cost =
      local_cost_map_[static_cast<size_t>(index_y)]
                     [static_cast<size_t>(index_x)];  // 修改：使用static_cast
  return true;
}

unsigned int LocalPathPlanner::searchObstacleInGlobalPath(
    double left_width, double right_width, double chassis_length) {
  // 0: 未遇障；　1：遇障；　2：未遇障但减速
  if (e_stop_ || e_stop_first_ || risk_ == 1) {
    obstacle_index_ = point_index_nearest;
    if (e_stop_) {
      obstacle_distance_ = 0.011;
    } else if (e_stop_first_) {
      obstacle_distance_ = 0.012;
    } else {
      obstacle_distance_ = 0.013;
    }
    return 1;
  }
  const size_t effective_size =
      std::min(global_plan_.size(), static_cast<size_t>(global_path_size_));
  if (path_resolution_ <= 1e-6 || effective_size < 2 ||
      point_index_nearest + 1 >= effective_size) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    planning_hold_required_ = true;
    planning_hold_reason_ = PlanningHoldReason::INVALID_PATH;
    LOG(ERROR) << "ERRORCODE034 [障碍检测路径无效] resolution="
               << path_resolution_ << ", effective_size=" << effective_size
               << ", near_idx=" << point_index_nearest;
    return 1;
  }
  static int findObstacle = -1;
  bool is_forward = true;

  double obs_detect_distance = cfg_obs_dist;

  if (direct_ == 2) {
    obs_detect_distance = cfg_obs_dist_back;
  }

  if (obs_detect_distance <= 0.0) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    findObstacle = -1;
    return 0;
  }
  // search osbtacle from near_point until detect distance
  unsigned int look_ahead =
      point_index_nearest + (int)(obs_detect_distance / path_resolution_);
  look_ahead = fmin(look_ahead, global_plan_.size() - 1);
  look_ahead = std::max(look_ahead, point_index_nearest + 1);

  const double hermite_length =
      fmax(1.5, fmin(fabs(cfg_hermite_ratio * near_point_distance_),
                     obs_detect_distance * 0.6));
  unsigned int hermite_end =
      point_index_nearest + (int)(hermite_length / path_resolution_);
  hermite_end = fmin(hermite_end, global_plan_.size() - 1);
  hermite_end = std::max(hermite_end, point_index_nearest + 1);

  // ---- check whether robot predict path (hermite curve) is blocked ----
  // create hermite path
  geometry_msgs::msg::Pose start_pose =
      current_pose_;  // ROS1: geometry_msgs::Pose -> ROS2:
                      // geometry_msgs::msg::Pose
  if (direct_ == 2) {
    // ROS1: tf::createQuaternionMsgFromYaw -> ROS2: tf2::Quaternion
    tf2::Quaternion q;
    q.setRPY(0, 0, robot_pose.yaw + M_PI);
    start_pose.orientation = tf2::toMsg(q);
  }
  geometry_msgs::msg::Pose follow_pose = global_plan_[hermite_end].pose;
  // ROS2: 使用 tf2 计算四元数
  tf2::Quaternion q_follow;
  q_follow.setRPY(0, 0,
                  atan2(follow_pose.position.y -
                            global_plan_[hermite_end - 1].pose.position.y,
                        follow_pose.position.x -
                            global_plan_[hermite_end - 1].pose.position.x));
  follow_pose.orientation = tf2::toMsg(q_follow);

  std::vector<geometry_msgs::msg::PoseStamped>
      hermite_path;  // ROS1: geometry_msgs::PoseStamped -> ROS2:
                     // geometry_msgs::msg::PoseStamped
  for (unsigned int i = point_index_nearest + 1; i <= look_ahead; i++) {
    if (i >= global_path_size_) {
      break;
    }
    hermite_path.push_back(global_plan_[i]);
  }

  // transform hermite_path from map frame to base_link frame
  tf2::Transform current_pose_tf;  // ROS1: tf::Pose -> ROS2: tf2::Transform
  tf2::fromMsg(current_pose_,
               current_pose_tf);  // ROS1: tf::poseMsgToTF -> ROS2: tf2::fromMsg

  for (unsigned int i = 0; i < hermite_path.size(); i++) {
    tf2::Transform hermite_pose;  // ROS1: tf::Pose -> ROS2: tf2::Transform
    tf2::fromMsg(hermite_path[i].pose,
                 hermite_pose);  // ROS1: tf::poseMsgToTF -> ROS2: tf2::fromMsg
    hermite_pose =
        current_pose_tf.inverse() * hermite_pose;  // ROS2: 乘法运算符依然可用
    tf2::toMsg(hermite_pose, hermite_path[i].pose);
  }

  LOG(INFO) << "left_width: " << std::fixed << std::setprecision(6) << left_width
	  << " right_width: " << right_width
	  << " chassis_length: " << chassis_length
	  << " chassis_baselink2back_: " << chassis_baselink2back_;
  int obs_index = cv_getPointObs(hermite_path, left_width, right_width,
                                 chassis_length, chassis_baselink2back_);
  LOG(INFO) << "obs_index: " << obs_index;

  if (obs_index == -1) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    findObstacle = -1;
    return 0;
  }

  double dis = 0.0;
  for (int i = 1; i < obs_index; i++) {
    dis += hypot(
        hermite_path[i].pose.position.y - hermite_path[i - 1].pose.position.y,
        hermite_path[i].pose.position.x - hermite_path[i - 1].pose.position.x);
  }

  obstacle_index_ = point_index_nearest + obs_index;
  if (obstacle_index_ > ((int)global_path_size_ - 1)) {
    obstacle_index_ = global_path_size_ - 1;
  }
  obstacle_distance_ = dis;
  findObstacle = 1;
  LOG(INFO) << "obs_dis: " << std::fixed << std::setprecision(6) << obstacle_distance_;
  return 1;
}

unsigned int LocalPathPlanner::searchObstacleInGlobalPath() {
  // 0: 未遇障；　1：遇障；　2：未遇障但减速
  if (e_stop_ || e_stop_first_ || risk_ == 1) {
    obstacle_index_ = point_index_nearest;
    if (e_stop_) {
      obstacle_distance_ = 0.011;
    } else if (e_stop_first_) {
      obstacle_distance_ = 0.012;
    } else {
      obstacle_distance_ = 0.013;
    }
    return 1;
  }
  const size_t effective_size =
      std::min(global_plan_.size(), static_cast<size_t>(global_path_size_));
  if (path_resolution_ <= 1e-6 || effective_size < 2 ||
      point_index_nearest + 1 >= effective_size) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    planning_hold_required_ = true;
    planning_hold_reason_ = PlanningHoldReason::INVALID_PATH;
    LOG(ERROR) << "ERRORCODE034 [障碍检测路径无效] resolution="
               << path_resolution_ << ", effective_size=" << effective_size
               << ", near_idx=" << point_index_nearest;
    return 1;
  }
  static int findObstacle = -1;
  bool is_forward = true;

  double obs_detect_distance = cfg_obs_dist;

  if (direct_ == 2) {
    obs_detect_distance = cfg_obs_dist_back;
  }

  if (obs_detect_distance <= 0.0) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    findObstacle = -1;
    return 0;
  }
  // search osbtacle from near_point until detect distance
  unsigned int look_ahead =
      point_index_nearest + (int)(obs_detect_distance / path_resolution_);
  look_ahead = fmin(look_ahead, global_plan_.size() - 1);
  look_ahead = std::max(look_ahead, point_index_nearest + 1);

  const double hermite_length =
      fmax(1.5, fmin(fabs(cfg_hermite_ratio * near_point_distance_),
                     obs_detect_distance * 0.6));
  unsigned int hermite_end =
      point_index_nearest + (int)(hermite_length / path_resolution_);
  hermite_end = fmin(hermite_end, global_plan_.size() - 1);
  hermite_end = std::max(hermite_end, point_index_nearest + 1);

  // ---- check whether robot predict path (hermite curve) is blocked ----
  // create hermite path
  geometry_msgs::msg::Pose start_pose =
      current_pose_;  // ROS1: geometry_msgs::Pose -> ROS2:
                      // geometry_msgs::msg::Pose
  if (direct_ == 2) {
    // ROS1: tf::createQuaternionMsgFromYaw -> ROS2: tf2::Quaternion
    tf2::Quaternion q;
    q.setRPY(0, 0, robot_pose.yaw + M_PI);
    start_pose.orientation = tf2::toMsg(q);
  }
  geometry_msgs::msg::Pose follow_pose = global_plan_[hermite_end].pose;
  // ROS2: 使用 tf2 计算四元数
  tf2::Quaternion q_follow;
  q_follow.setRPY(0, 0,
                  atan2(follow_pose.position.y -
                            global_plan_[hermite_end - 1].pose.position.y,
                        follow_pose.position.x -
                            global_plan_[hermite_end - 1].pose.position.x));
  follow_pose.orientation = tf2::toMsg(q_follow);

  std::vector<geometry_msgs::msg::PoseStamped>
      hermite_path;  // ROS1: geometry_msgs::PoseStamped -> ROS2:
                     // geometry_msgs::msg::PoseStamped
  for (unsigned int i = point_index_nearest + 1; i <= look_ahead; i++) {
    if (i >= global_path_size_) {
      break;
    }
    hermite_path.push_back(global_plan_[i]);
  }

  // transform hermite_path from map frame to base_link frame
  tf2::Transform current_pose_tf;  // ROS1: tf::Pose -> ROS2: tf2::Transform
  tf2::fromMsg(current_pose_,
               current_pose_tf);  // ROS1: tf::poseMsgToTF -> ROS2: tf2::fromMsg

  for (unsigned int i = 0; i < hermite_path.size(); i++) {
    tf2::Transform hermite_pose;  // ROS1: tf::Pose -> ROS2: tf2::Transform
    tf2::fromMsg(hermite_path[i].pose,
                 hermite_pose);  // ROS1: tf::poseMsgToTF -> ROS2: tf2::fromMsg
    hermite_pose =
        current_pose_tf.inverse() * hermite_pose;  // ROS2: 乘法运算符依然可用
    tf2::toMsg(hermite_pose, hermite_path[i].pose);
  }

  int obs_index =
      cv_getPointObs(hermite_path, chassis_left_width_, chassis_right_width_,
                     chassis_length_, chassis_baselink2back_);
  LOG(INFO) << "obss: " << obs_index;

  if (obs_index == -1) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    findObstacle = -1;
    return 0;
  }

  double dis = 0.0;
  for (int i = 1; i < obs_index; i++) {
    dis += hypot(
        hermite_path[i].pose.position.y - hermite_path[i - 1].pose.position.y,
        hermite_path[i].pose.position.x - hermite_path[i - 1].pose.position.x);
  }

  obstacle_index_ = point_index_nearest + obs_index;
  if (obstacle_index_ > ((int)global_path_size_ - 1)) {
    obstacle_index_ = global_path_size_ - 1;
  }
  obstacle_distance_ = dis;
  findObstacle = 1;
  LOG(INFO) << "obs_dis: " << std::fixed << std::setprecision(6) << obstacle_distance_;
  return 1;
}

double LocalPathPlanner::getCollisionWidth(const double& robot_speed,
                                           const double& ratio) {
  double collision_width = fmin(ratio, 3.0) * fabs(robot_speed);
  return fmin(fmax(chassis_width_min_, collision_width),
              2.0 * chassis_width_min_);
}

bool LocalPathPlanner::searchObstacleInRotatePath(const double& sign) {
  // ---- check whether robot predict path (rotate) is blocked ----
  // create rotate path
  bool is_forward = true;
  static int findObstacle = -1;
  std::vector<geometry_msgs::msg::PoseStamped>
      rotate_path;  // ROS1: geometry_msgs::PoseStamped -> ROS2:
                    // geometry_msgs::msg::PoseStamped
  rotate_path.clear();
  geometry_msgs::msg::PoseStamped
      check_pose;  // ROS1: geometry_msgs::PoseStamped -> ROS2:
                   // geometry_msgs::msg::PoseStamped
  check_pose.pose.position.x = 0.0;
  check_pose.pose.position.y = 0.0;
  check_pose.pose.position.z = 0.0;

  double delta_angle = 0.0;
  for (unsigned int i = 1; i < 8; i++) {
    delta_angle = i * 0.017 * 5.0 * sign;
    double check_angle = robot_pose.yaw + delta_angle;

    // ROS1: tf::createQuaternionMsgFromYaw -> ROS2: tf2::Quaternion
    tf2::Quaternion q;
    q.setRPY(0, 0, delta_angle);
    check_pose.pose.orientation = tf2::toMsg(q);

    rotate_path.push_back(check_pose);
    if (normalize2pi(check_angle - path_yaw_) * sign >= 0.084) {
      break;
    }
  }

  if (rotate_path.size() < 1) {
    return 0;
  }

  int obs_index =
      cv_getPointObs(rotate_path, chassis_left_width_, chassis_right_width_,
                     chassis_length_, chassis_baselink2back_);
  if (obs_index != -1) {
    findObstacle++;
    if (findObstacle > 200) {
      findObstacle = 0;
    }
    if (findObstacle == 0) {
		LOG(INFO) << "Stop rotating.";
    }
    return true;
  }

  return false;
}

// ROS2: 这个函数是纯数学计算，不需要修改
tf2::Vector3 point2vector(
    geometry_msgs::msg::Point
        point)  // ROS1: geometry_msgs::Point -> ROS2: geometry_msgs::msg::Point
{
  tf2::Vector3 vector(point.x, point.y,
                      point.z);  // ROS1: tf::Vector3 -> ROS2: tf2::Vector3
  return vector;
}

// ROS2: 这个函数是纯数学计算，不需要修改
double getPlaneDistance(
    geometry_msgs::msg::Point follow_point,
    geometry_msgs::msg::Point target2)  // ROS1: geometry_msgs::Point -> ROS2:
                                        // geometry_msgs::msg::Point
{
  tf2::Vector3 v1 = point2vector(follow_point);
  v1.setZ(0);
  tf2::Vector3 v2 = point2vector(target2);
  v2.setZ(0);
  return tf2::tf2Distance(
      v1, v2);  // ROS1: tf::tfDistance -> ROS2: tf2::tf2Distance
}

tf2::Vector3 LocalPathPlanner::locationShift(
    double to_back, double to_left,
    geometry_msgs::msg::Pose current_pose)  // ROS1: geometry_msgs::Pose ->
                                            // ROS2: geometry_msgs::msg::Pose
{
  tf2::Transform transform;  // ROS1: tf::Transform -> ROS2: tf2::Transform
  tf2::fromMsg(current_pose,
               transform);  // ROS1: tf::poseMsgToTF -> ROS2: tf2::fromMsg

  tf2::Vector3 local_point = {-to_back, to_left,
                              0};  // ROS1: tf::Point -> ROS2: tf2::Vector3
  return transform * local_point;
}

geometry_msgs::msg::Point LocalPathPlanner::calcRelativeCoordinate(
    const geometry_msgs::msg::Point& point_msg,
    const geometry_msgs::msg::Pose&
        current_pose)  // ROS1: geometry_msgs::Pose/Point -> ROS2:
                       // geometry_msgs::msg::Pose/Point
{
  tf2::Transform inverse;  // ROS1: tf::Transform -> ROS2: tf2::Transform
  tf2::fromMsg(current_pose,
               inverse);  // ROS1: tf::poseMsgToTF -> ROS2: tf2::fromMsg
  tf2::Transform transform = inverse.inverse();

  tf2::Vector3 p;              // ROS1: tf::Point -> ROS2: tf2::Vector3
  tf2::fromMsg(point_msg, p);  // ROS1: pointMsgToTF -> ROS2: tf2::fromMsg
  tf2::Vector3 tf_p = transform * p;
  geometry_msgs::msg::Point tf_point_msg;
  tf2::toMsg(tf_p, tf_point_msg);  // ROS1: pointTFToMsg -> ROS2: tf2::toMsg

  return tf_point_msg;
}

double LocalPathPlanner::calcCurvature(
    const geometry_msgs::msg::Point& target,
    const geometry_msgs::msg::Pose&
        robot_pose)  // ROS1: geometry_msgs::Point/Pose -> ROS2:
                     // geometry_msgs::msg::Point/Pose
{
  double kappa;
  double denominator = pow(getPlaneDistance(target, robot_pose.position), 2);
  double numerator = 2 * calcRelativeCoordinate(target, robot_pose).y;

  if (denominator != 0)
    kappa = numerator / denominator;
  else {
    if (numerator > 0)
      kappa = KAPPA_MIN_;
    else
      kappa = -KAPPA_MIN_;
  }
  return kappa;
}

void LocalPathPlanner::smoothAccelerateInit() {
  acc_pre_time_ = now().seconds();  // ROS1: ros::Time::now().toSec() ->
                                    // ROS2: this->now().seconds()
}

void LocalPathPlanner::smoothAccelerateReset() { smoothAccelerateInit(); }

double LocalPathPlanner::smoothAccelerate(double expect_speed) {
  // calculate 'delta_time'
  double time_now = now().seconds();  // ROS1: ros::Time::now().toSec() ->
                                      // ROS2: this->now().seconds()
  double delta_time = time_now - acc_pre_time_;
  if ((delta_time < 0.01) || (delta_time > 0.5)) delta_time = 0.1;
  acc_pre_time_ = time_now;

  double robot_current_speed = robot_real_speed_;
  // ---------- set up acc limitation
  double acc_limit = cfg_max_acc;

  /*
  // 保留注释代码，不做修改
  bool speed_up = true;
  if(((expect_speed>0)&&(expect_speed<robot_current_speed)) ||
          ((expect_speed<0)&&(expect_speed>robot_current_speed))) {
          speed_up = false;
          acc_limit = cfg_max_deacc;
  }
  if(speed_up && (fabs(robot_current_speed)<cfg_boot_min_linear))
          acc_limit = cfg_boot_acc;
  */

  // calculate suitable 'acc'
  double acc = (expect_speed - robot_current_speed) / delta_time;
  if (acc > acc_limit)
    acc = acc_limit;
  else if (acc < -acc_limit)
    acc = -acc_limit;

  // re-calculate speed with suitable acc
  return (robot_current_speed + acc * delta_time);
}

void LocalPathPlanner::trajectoryToMarkers(
    const std::vector<std::vector<geometry_msgs::msg::PoseStamped>>& paths,
    const std::string& frame_id,
    visualization_msgs::msg::MarkerArray&
        markerArray)  // ROS1: visualization_msgs::MarkerArray -> ROS2:
                      // visualization_msgs::msg::MarkerArray
{
  visualization_msgs::msg::Marker
      lane_waypoint_marker;  // ROS1: visualization_msgs::Marker -> ROS2:
                             // visualization_msgs::msg::Marker
  lane_waypoint_marker.header.frame_id = frame_id;
  lane_waypoint_marker.header.stamp =
      this->now();  // ROS1: ros::Time() -> ROS2: this->now()
  lane_waypoint_marker.ns = "rollouts";
  lane_waypoint_marker.action = visualization_msgs::msg::Marker::
      ADD;  // ROS1: visualization_msgs::Marker::ADD -> ROS2:
            // visualization_msgs::msg::Marker::ADD
  lane_waypoint_marker.scale.x = 0.10;
  lane_waypoint_marker.frame_locked = false;

  for (size_t k = 0; k < paths.size(); k++) {
    lane_waypoint_marker.type = visualization_msgs::msg::Marker::
        LINE_STRIP;  // ROS1: visualization_msgs::Marker::LINE_STRIP -> ROS2:
                     // visualization_msgs::msg::Marker::LINE_STRIP
    lane_waypoint_marker.scale.x = 0.10;
    lane_waypoint_marker.color.a = 1.0;
    lane_waypoint_marker.color.r = 1.0;
    lane_waypoint_marker.color.g = 0.0;
    lane_waypoint_marker.color.b = 0.0;
    lane_waypoint_marker.points.clear();
    lane_waypoint_marker.id = k;

    for (size_t m = 0; m < paths[k].size(); m++) {
      geometry_msgs::msg::Point
          wp;  // ROS1: geometry_msgs::Point -> ROS2: geometry_msgs::msg::Point
      wp = paths[k][m].pose.position;
      lane_waypoint_marker.points.push_back(wp);
    }
    if (lane_waypoint_marker.points.size() == 1) {
      lane_waypoint_marker.type = visualization_msgs::msg::Marker::
          POINTS;  // ROS1: visualization_msgs::Marker::POINTS -> ROS2:
                   // visualization_msgs::msg::Marker::POINTS
      lane_waypoint_marker.scale.x = 0.50;
      lane_waypoint_marker.scale.y = 0.50;
      lane_waypoint_marker.color.b = 0.6;
    }
    if (paths.size() == 1) {
      lane_waypoint_marker.color.g = 0.0;
    } else {
      lane_waypoint_marker.color.g = (double)k / (double)(paths.size() - 1);
    }
    markerArray.markers.push_back(lane_waypoint_marker);
  }
}

/**
 * @description: 平滑生成的曲线
 * @param {type}
 * @return:
 */
void LocalPathPlanner::smoothPath(
    std::vector<geometry_msgs::msg::PoseStamped>& path,  // 修改：消息类型
    double weight_data, double weight_smooth, double tolerance) {
  if (path.size() <= 2) return;

  const std::vector<geometry_msgs::msg::PoseStamped>& path_in =
      path;  // 修改：消息类型
  std::vector<geometry_msgs::msg::PoseStamped> smoothPath_out =
      path_in;  // 修改：消息类型

  double change = tolerance;
  double xtemp, ytemp;
  int nIterations = 0;

  int size = static_cast<int>(path_in.size());  // 修改：使用static_cast

  while (change >= tolerance) {
    change = 0.0;
    for (int i = 1; i < size - 1; i++) {
      xtemp = smoothPath_out[i].pose.position.x;
      ytemp = smoothPath_out[i].pose.position.y;

      smoothPath_out[i].pose.position.x +=
          weight_data *
          (path_in[i].pose.position.x - smoothPath_out[i].pose.position.x);
      smoothPath_out[i].pose.position.y +=
          weight_data *
          (path_in[i].pose.position.y - smoothPath_out[i].pose.position.y);

      smoothPath_out[i].pose.position.x +=
          weight_smooth * (smoothPath_out[i - 1].pose.position.x +
                           smoothPath_out[i + 1].pose.position.x -
                           (2.0 * smoothPath_out[i].pose.position.x));
      smoothPath_out[i].pose.position.y +=
          weight_smooth * (smoothPath_out[i - 1].pose.position.y +
                           smoothPath_out[i + 1].pose.position.y -
                           (2.0 * smoothPath_out[i].pose.position.y));

      change += std::fabs(
          xtemp - smoothPath_out[i].pose.position.x);  // 修改：使用std::fabs
      change += std::fabs(ytemp - smoothPath_out[i].pose.position.y);
    }
    nIterations++;
  }
  path = smoothPath_out;
}

void LocalPathPlanner::getTurnLight(
    std_msgs::msg::Int16& turn_light)  // 修改：消息类型
{
  if (std::fabs(robot_real_speed_) < 0.05)  // 修改：使用std::fabs
  {
    turn_light.data = 0;
    return;
  }
  if (is_avoid_) {
    turn_light.data = avoid_turn_light_;
    return;
  }
  // replace global_plan_ with static_global_plan_
  if (point_index_nearest >= (static_global_plan_.size() - 4) ||
      static_global_plan_.size() < 6) {
    return;
  }
  // current angle
  double dx = static_global_plan_[point_index_nearest + 1].pose.position.x -
              static_global_plan_[point_index_nearest].pose.position.x;
  double dy = static_global_plan_[point_index_nearest + 1].pose.position.y -
              static_global_plan_[point_index_nearest].pose.position.y;

  // current angle may be calculated wrongly if two point is almost same
  double delta_distance = std::hypot(dx, dy);  // 修改：使用std::hypot
  if (delta_distance < 0.02) {
    return;
  }

  double current_angle = std::atan2(dy, dx);  // 修改：使用std::atan2
  current_angle = normalize2pi(current_angle);

  std::vector<double> delta_angle;
  delta_angle.clear();

  // path angle
  double distance = 0.0;
  double path_angle = 0.0;

  for (size_t i = point_index_nearest + 1; i < static_global_plan_.size() - 1;
       i++)  // 修改：使用size_t
  {
    if (distance >= cfg_turn_light_distance) {
      break;
    }
    dx = static_global_plan_[i + 1].pose.position.x -
         static_global_plan_[i].pose.position.x;
    dy = static_global_plan_[i + 1].pose.position.y -
         static_global_plan_[i].pose.position.y;
    delta_distance = std::hypot(dx, dy);
    if (delta_distance < 0.02) {
      continue;
    }
    distance += delta_distance;
    double path_angle_raw = std::atan2(dy, dx);
    path_angle = normalize2pi(path_angle_raw);

    path_angle -= current_angle;
    path_angle = normalize2pi(path_angle);

    delta_angle.push_back(path_angle);
  }
  if (!delta_angle.empty())  // 修改：使用empty()替代size()>0
  {
    for (auto one_delta_angle : delta_angle) {
      if (std::fabs(one_delta_angle) >
          cfg_turn_light_angle)  // 修改：使用std::fabs
      {
        turn_light.data = static_cast<int16_t>(std::copysign(
            1.0, one_delta_angle));  // 修改：使用static_cast和std::copysign
      }
    }
  }
}

void LocalPathPlanner::getTurnLightAvoid(
    const std::vector<double>& local_offset) {
  avoid_turn_light_ = 0;
  if (local_offset.size() < 5) {
    return;
  }
  unsigned int m = static_cast<unsigned int>(local_offset.size() /
                                             2);  // 修改：使用static_cast
  double a = local_offset.front();
  double b = local_offset[m];
  double c = local_offset.back();

  double delta_front = b - a;
  double delta_back = c - b;
  if (std::fabs(delta_front) < 0.1)  // 修改：使用std::fabs
  {
    avoid_turn_light_ = 0;
  } else if (delta_front >= 0.1) {
    avoid_turn_light_ = 1;
  } else if (delta_front <= -0.1) {
    avoid_turn_light_ = -1;
  }
}

void LocalPathPlanner::checkAvoid(const std::vector<double>& local_offset) {
  std::vector<double> local_offset_abs;
  local_offset_abs.clear();
  for (auto offset : local_offset) {
    local_offset_abs.push_back(std::fabs(offset));  // 修改：使用std::fabs
  }
  is_avoid_ =
      *std::max_element(local_offset_abs.begin(), local_offset_abs.end()) >
      cfg_avoid_off_distance;
}

void LocalPathPlanner::updateClosestWaypoint(
    const std::vector<geometry_msgs::msg::PoseStamped>&
        current_path,                      // 修改：消息类型
    const geometry_msgs::msg::Pose& pose,  // 修改：消息类型
    unsigned int& waypoint_min, double& distance_min) {
  waypoint_min = 0;
  distance_min = DBL_MAX;
  for (size_t i = 0; i < current_path.size(); i++)  // 修改：使用size_t
  {
    double dx = current_path[i].pose.position.x - pose.position.x;
    double dy = current_path[i].pose.position.y - pose.position.y;
    double d = std::hypot(dx, dy);  // 修改：使用std::hypot
    if (d < distance_min) {
      waypoint_min = static_cast<unsigned int>(i);  // 修改：使用static_cast
      distance_min = d;
    }
  }
}

bool LocalPathPlanner::check_line_ok(
    const std::vector<Geolib::Point>& points,
    std::vector<geometry_msgs::msg::PoseStamped>& path)  // 修改：消息类型
{
  return true;
}

double double_sign(double x) {
  if (x < 0.0) return -1.0;
  if (x > 0.0) return 1.0;
  return 0.0;
}

Geolib::Point vehicle_move_point(geometry_msgs::msg::PoseStamped pose,
                                 double dis)  // 修改：消息类型
{
  // 修改：使用tf2::getYaw
  Geolib::Point pt(pose.pose.position.x, pose.pose.position.y,
                   tf2::getYaw(pose.pose.orientation));
  return pt.verticalPoint(dis);
}

bool LocalPathPlanner::makeOffsetConnection(
    const std::vector<PoseStamped>& reference,
    const std::vector<double>& previous, int begin, int end, double target,
    std::vector<double>& offset) const {
  if (begin < 0 || end < 0 || reference.size() != previous.size()) return false;
  std::vector<double> distance(reference.size(), 0.0);
  for (size_t i = 1; i < reference.size(); ++i) {
    const auto& a = reference[i - 1].pose.position;
    const auto& b = reference[i].pose.position;
    distance[i] = distance[i - 1] + std::hypot(b.x - a.x, b.y - a.y);
  }
  return connectOffset(distance, previous, static_cast<size_t>(begin),
                       static_cast<size_t>(end), target, offset);
}

bool LocalPathPlanner::checkOffsetGeometry(
    const std::vector<PoseStamped>& reference,
    const std::vector<double>& offset) const {
  if (reference.size() != offset.size() || offset.size() < 3) return false;
  const double left = (0.5 + left_lane_num_) * lane_width_;
  const double right = -(0.5 + right_lane_num_) * lane_width_;
  std::vector<Geolib::Point> points;
  // Check the real connection to the retained near-vehicle prefix. The far
  // suffix is outside the rolling control window and is extended next cycle.
  if (point_index_nearest < global_plan_.size()) {
    const auto begin = point_index_nearest > 2 ? point_index_nearest - 2 : 0;
    for (auto i = begin; i < point_index_nearest; ++i) {
      const auto& p = global_plan_[i].pose.position;
      points.emplace_back(p.x, p.y);
    }
  }
  for (size_t i = 0; i < offset.size(); ++i) {
    if (!std::isfinite(offset[i]) || offset[i] < right || offset[i] > left)
      return false;
    auto p = vehicle_move_point(reference[i], offset[i]);
    if (!std::isfinite(p.x) || !std::isfinite(p.y)) return false;
    points.push_back(p);
  }
  // Chassis 10 is differential drive; do not impose a car turning radius.
  if (chassistype_ != 20) return true;
  const double steering = is_with_trailer_static ?
      std::min(cfg_max_steering, cfg_max_steering_with_trailer) : cfg_max_steering;
  if (!std::isfinite(vehicle_length_) || vehicle_length_ <= 0 ||
      !std::isfinite(steering) || steering <= 0 || steering >= M_PI / 2)
    return false;
  const double maximum = std::tan(steering) / vehicle_length_;
  for (size_t i = 1; i + 1 < points.size(); ++i) {
    const double ux = points[i].x - points[i - 1].x;
    const double uy = points[i].y - points[i - 1].y;
    const double vx = points[i + 1].x - points[i].x;
    const double vy = points[i + 1].y - points[i].y;
    const double denominator = std::hypot(ux, uy) * std::hypot(vx, vy) *
        std::hypot(ux + vx, uy + vy);
    if (!std::isfinite(denominator) || denominator <= 1e-12) return false;
    const double curvature = 2 * std::abs(ux * vy - uy * vx) / denominator;
    if (curvature > maximum + 1e-8) return false;
  }
  return true;
}

bool LocalPathPlanner::checkAvoidanceConnection(
    const std::vector<PoseStamped>& reference,
    const std::vector<double>& previous, double target, int preferred_start,
    int end, std::vector<double>& offset, std::vector<PoseStamped>& path) {
  if (preferred_start < 0 || end <= 0 ||
      end >= static_cast<int>(previous.size())) return false;
  preferred_start = std::min(preferred_start, end - 1);
  int last_begin = -1;
  // Six bounded lengths, from the old intersection to the full available
  // approach. This is a search budget, not a relaxed geometry/safety limit.
  for (int trial = 0; trial < 6; ++trial) {
    const int begin = preferred_start * (5 - trial) / 5;
    if (begin == last_begin) continue;
    last_begin = begin;
    std::vector<double> candidate;
    std::vector<PoseStamped> candidate_path;
    if (makeOffsetConnection(reference, previous, begin, end, target, candidate) &&
        checkOffsetGeometry(reference, candidate) &&
        check_line_ok(reference, candidate, candidate_path, end,
                      static_cast<int>(reference.size()))) {
      offset = std::move(candidate);
      path = std::move(candidate_path);
      return true;
    }
  }
  return false;
}

bool LocalPathPlanner::check_line_ok(
    const std::vector<geometry_msgs::msg::PoseStamped>&
        ori_path,  // 修改：消息类型
    std::vector<double>& offset,
    std::vector<geometry_msgs::msg::PoseStamped>& path,  // 修改：消息类型
    int start_index, int end_index) {
  if (offset.size() < 3 || ori_path.size() != offset.size() ||
      start_index < 0 || end_index < 0 ||
      end_index > static_cast<int>(offset.size()) ||
      start_index > static_cast<int>(offset.size())) return false;
  for (size_t i = 1; i < offset.size() - 2; i++)  // 修改：使用size_t
  {
    if (std::fabs(offset[i] - offset[i - 1]) > 0.5)  // 修改：使用std::fabs
    {
      auto node = node_;  // 修改：获取节点指针
      if (node)
		  LOG(INFO) << "check_line_ok falied [" << i << "] " << std::fixed << std::setprecision(2) << offset[i] << "   " << offset[i - 1];
      return false;
    }
  }
  path.clear();

  // Candidate generation owns the connection. Do not average in place here:
  // that moved retained points and destroyed the endpoint derivatives.

  geometry_msgs::msg::PoseStamped pt;  // 修改：消息类型
  pt.header.frame_id = "map";          // 修改：去掉斜杠
  pt.pose.orientation.x = 0;
  pt.pose.position.z = 0.0;

  for (size_t i = 0; i < ori_path.size(); i++)  // 修改：使用size_t
  {
    Geolib::Point pt2 = vehicle_move_point(ori_path[i], offset[i]);
    pt.pose.position.x = pt2.x;
    pt.pose.position.y = pt2.y;
    path.push_back(pt);
  }

  if (path.size() < 2) return false;

  for (size_t i = 1; i < path.size(); i++)  // 修改：使用size_t
  {
    double dy = path[i].pose.position.y - path[i - 1].pose.position.y;
    double dx = path[i].pose.position.x - path[i - 1].pose.position.x;
    double yaw = std::atan2(dy, dx);  // 修改：使用std::atan2

    // 修改：使用tf2创建四元数
    tf2::Quaternion quat;
    quat.setRPY(0.0, 0.0, yaw);
    if (direct_ == 2) {
      quat.setRPY(0.0, 0.0, yaw + M_PI);
    }
    path[i].pose.orientation = tf2::toMsg(quat);
  }
  path[0].pose.orientation = path[1].pose.orientation;

  std::vector<geometry_msgs::msg::PoseStamped> check_path;  // 修改：消息类型
  for (size_t i = 0; i < path.size(); i++)                  // 修改：使用size_t
  {
    check_path.push_back(path[i]);
    geometry_msgs::msg::Pose poset = path[i].pose;  // 修改：消息类型

    // 修改：使用tf2进行坐标变换
    tf2::Transform current_pose_tf;
    tf2::fromMsg(current_pose_, current_pose_tf);

    tf2::Transform hermite_pose;
    tf2::fromMsg(poset, hermite_pose);

    hermite_pose = current_pose_tf.inverse() * hermite_pose;
    tf2::toMsg(hermite_pose, check_path[i].pose);
  }

  if (start_index >= end_index) {
    return !cv_checkPathObs(check_path, chassis_left_width_,
                            chassis_right_width_, chassis_length_,
                            chassis_baselink2back_);
  } else {
    std::vector<geometry_msgs::msg::PoseStamped> check_path1;  // 修改：消息类型
    std::vector<geometry_msgs::msg::PoseStamped> check_path2;  // 修改：消息类型

    for (int i = 0; i < start_index; i++) {
      check_path1.push_back(check_path[i]);
    }
    for (int i = start_index; i < end_index; i++) {
      check_path2.push_back(check_path[i]);
    }

    if (cv_checkPathObs(check_path1, chassis_left_width_ + 0.1,
                        chassis_right_width_ + 0.1, chassis_length_,
                        chassis_baselink2back_)) {
      return false;
    }

    if (cv_checkPathObs(check_path2, 0.5 * path_dis_threshold_ * 0.2,
                        0.5 * path_dis_threshold_ * 0.2, chassis_length_,
                        chassis_baselink2back_)) {
      return false;
    }
  }
  return true;
}

bool LocalPathPlanner::check_line_ok_new(
    const std::vector<geometry_msgs::msg::PoseStamped>&
        ori_path,  // 修改：消息类型
    std::vector<double>& offset,
    std::vector<geometry_msgs::msg::PoseStamped>& path,  // 修改：消息类型
    int start_index, int end_index) {
  auto node = node_;  // 修改：获取节点指针

  if (offset.empty()) return false;

  for (size_t i = 1; i < offset.size() - 2; i++)  // 修改：使用size_t
  {
    if (std::fabs(offset[i] - offset[i - 1]) > 0.5)  // 修改：使用std::fabs
    {
      if (node)
		  LOG(INFO) << "check_line_ok falied [" << i << "] " << std::fixed << std::setprecision(2) << offset[i] << "   " << offset[i - 1];
      return false;
    }
  }

  std::vector<geometry_msgs::msg::PoseStamped> b_path;  // 修改：消息类型
  int path_size = static_cast<int>(ori_path.size()) -
                  static_cast<int>(path.size());  // 修改：使用static_cast
  if (path_size <= 0) return false;

  geometry_msgs::msg::Pose end_pose = path[0].pose;  // 修改：消息类型
  creatbeziercurve(1, end_pose, path_size, b_path);

  for (size_t i = 0; i < path.size(); i++)  // 修改：使用size_t
  {
    b_path.push_back(path[i]);
  }
  path = b_path;

  if (path.size() < 2) return false;

  for (size_t i = 1; i < path.size(); i++)  // 修改：使用size_t
  {
    double dy = path[i].pose.position.y - path[i - 1].pose.position.y;
    double dx = path[i].pose.position.x - path[i - 1].pose.position.x;
    double yaw = std::atan2(dy, dx);  // 修改：使用std::atan2

    // 修改：使用tf2创建四元数
    tf2::Quaternion quat;
    quat.setRPY(0.0, 0.0, yaw);
    if (direct_ == 2) {
      quat.setRPY(0.0, 0.0, yaw + M_PI);
    }
    path[i].pose.orientation = tf2::toMsg(quat);
  }
  path[0].pose.orientation = path[1].pose.orientation;

  std::vector<geometry_msgs::msg::PoseStamped> check_path;  // 修改：消息类型
  for (size_t i = 0; i < path.size(); i++)                  // 修改：使用size_t
  {
    check_path.push_back(path[i]);
    geometry_msgs::msg::Pose poset = path[i].pose;  // 修改：消息类型

    // 修改：使用tf2进行坐标变换
    tf2::Transform current_pose_tf;
    tf2::fromMsg(current_pose_, current_pose_tf);

    tf2::Transform hermite_pose;
    tf2::fromMsg(poset, hermite_pose);

    hermite_pose = current_pose_tf.inverse() * hermite_pose;
    tf2::toMsg(hermite_pose, check_path[i].pose);
  }

  if (start_index >= end_index) {
    return !cv_checkPathObs(check_path, chassis_left_width_,
                            chassis_right_width_, chassis_length_,
                            chassis_baselink2back_);
  } else {
    std::vector<geometry_msgs::msg::PoseStamped> check_path1;  // 修改：消息类型
    std::vector<geometry_msgs::msg::PoseStamped> check_path2;  // 修改：消息类型

    for (int i = 0; i < start_index; i++) {
      check_path1.push_back(check_path[i]);
    }
    for (int i = start_index; i < end_index; i++) {
      check_path2.push_back(check_path[i]);
    }

    if (cv_checkPathObs(check_path1, chassis_left_width_ + 0.1,
                        chassis_right_width_ + 0.1, chassis_length_,
                        chassis_baselink2back_)) {
      return false;
    }

    if (cv_checkPathObs(check_path2, 0.5 * path_dis_threshold_ * 0.2,
                        0.5 * path_dis_threshold_ * 0.2, chassis_length_,
                        chassis_baselink2back_)) {
      return false;
    }
  }

  if (node) {
// [deleted] debug · b_curve/bezier;
	  LOG(INFO) << "   bezier start " << std::fixed << std::setprecision(2) << current_pose_.position.x << "  " << current_pose_.position.y << "  " << tf2::getYaw(current_pose_.orientation);
	  LOG(INFO) << "   bezier end " << std::fixed << std::setprecision(2) << end_pose.position.x << "  " << end_pose.position.y << "  " << tf2::getYaw(end_pose.orientation);
  }
  return true;
}

double mergedis(double ori_dis, double rel_dis) {
  return rel_dis;  // 注意：这里有一个bug，函数立即返回，后面的代码永远不会执行
  if (rel_dis == 0) return ori_dis;
  if (ori_dis == 0) return rel_dis;
  if (ori_dis * rel_dis > 0.0) {
    return std::max(std::fabs(ori_dis), std::fabs(rel_dis)) *
           double_sign(ori_dis);  // 修改：使用std::fabs
  }
  return rel_dis;
}

// 1: 生成返回路线，更新全局轨迹
// 2: 障碍物太近，需要避停
int LocalPathPlanner::checkoffsetplan(
    const std::vector<geometry_msgs::msg::PoseStamped>& ori_path,
    std::vector<double>& offset,
    std::vector<geometry_msgs::msg::PoseStamped>& path) {
  double left_bound = 0.5 * lane_width_ + left_lane_num_ * lane_width_;
  double right_bound = -0.5 * lane_width_ - right_lane_num_ * lane_width_;

  double start_offset = offset[0];
  std::vector<geometry_msgs::msg::PoseStamped> check_path;
  std::vector<geometry_msgs::msg::PoseStamped> check_path_top;

  for (double d_offset = 0.2; d_offset <= 4.8; d_offset += 0.2) {
    check_path.clear();
    check_path_top.clear();

    for (int i = 0; i < (int)offset.size(); i++) {
      Geolib::Point pt2 =
          vehicle_move_point(ori_path[i], start_offset + d_offset);
      check_path.push_back(ori_path[i]);
      geometry_msgs::msg::Pose poset = ori_path[i].pose;
      poset.position.x = pt2.x;
      poset.position.y = pt2.y;

      // ROS2修改：使用tf2替代tf库
      tf2::Transform current_pose_tf;
      tf2::fromMsg(
          current_pose_,
          current_pose_tf);  // ROS2修改：tf2::fromMsg替换tf::poseMsgToTF

      tf2::Transform hermite_pose;
      tf2::fromMsg(poset,
                   hermite_pose);  // ROS2修改：tf2::fromMsg替换tf::poseMsgToTF

      hermite_pose = current_pose_tf.inverse() * hermite_pose;
      tf2::toMsg(
          hermite_pose,
          check_path[i].pose);  // ROS2修改：tf2::toMsg替换tf::poseTFToMsg
    }

    // int obs_index = cv_getPointObs(check_path, chassis_left_width_,
    // chassis_right_width_, chassis_length_, chassis_baselink2back_);
    int obs_index = cv_getPointObs(check_path, path_dis_threshold_ * 0.1,
                                   path_dis_threshold_ * 0.1, chassis_length_,
                                   chassis_baselink2back_);

    if (obs_index == -1) {
      // ROS2修改：使用RCLCPP日志宏替换ROS日志
		LOG(INFO) << "offset check ok " << std::fixed << std::setprecision(2) << (start_offset + d_offset);
		LOG(INFO) << "offset check ok " << (start_offset + d_offset) << "   " << d_offset;

      check_path_top.push_back(ori_path[0]);
      check_path_top[0].pose.position.x = 0;
      check_path_top[0].pose.position.y = 0;
      // ROS2修改：使用tf2创建四元数
      // check_path_top[0].pose.orientation =
      // tf2::toMsg(tf2::Quaternion(tf2::Vector3(0, 0, 1),0));  //
      // ROS2修改：tf2::toMsg替换tf::createQuaternionMsgFromYaw
      check_path_top[0].pose.orientation =
          tf2::toMsg(tf2::Quaternion(0, 0, 0, 1));
      if (cv_getPointObs(check_path_top, d_offset, 0.0, 3.0, 0) == -1) {
        // 路径生成成功
        path.clear();
        for (int i = 0; i < (int)offset.size(); i++) {
          offset[i] = start_offset + d_offset;
          Geolib::Point pt2 =
              vehicle_move_point(ori_path[i], start_offset + d_offset);
          path.push_back(ori_path[i]);
          path[i].pose.position.x = pt2.x;
          path[i].pose.position.y = pt2.y;
        }
        return 1;  // 成功返回
      } else {
		  LOG(INFO) << "offset close check failed";
      }
    } else {
		LOG(INFO) << "offset check failed " << std::fixed << std::setprecision(2) << d_offset << "   obs: " << obs_index;
		LOG(INFO) << "offset check " << d_offset << "   obs: " << obs_index;
    }

    // 测试负偏移
    check_path.clear();
    check_path_top.clear();

    for (int i = 0; i < (int)offset.size(); i++) {
      Geolib::Point pt2 =
          vehicle_move_point(ori_path[i], start_offset - d_offset);
      check_path.push_back(ori_path[i]);
      geometry_msgs::msg::Pose poset = ori_path[i].pose;
      poset.position.x = pt2.x;
      poset.position.y = pt2.y;

      // ROS2修改：使用tf2替代tf库
      tf2::Transform current_pose_tf;
      tf2::fromMsg(
          current_pose_,
          current_pose_tf);  // ROS2修改：tf2::fromMsg替换tf::poseMsgToTF

      tf2::Transform hermite_pose;
      tf2::fromMsg(poset,
                   hermite_pose);  // ROS2修改：tf2::fromMsg替换tf::poseMsgToTF

      hermite_pose = current_pose_tf.inverse() * hermite_pose;
      tf2::toMsg(
          hermite_pose,
          check_path[i].pose);  // ROS2修改：tf2::toMsg替换tf::poseTFToMsg
    }

    // int obs_index = cv_getPointObs(check_path, chassis_left_width_,
    // chassis_right_width_, chassis_length_, chassis_baselink2back_);
    obs_index = cv_getPointObs(check_path, path_dis_threshold_ * 0.1,
                               path_dis_threshold_ * 0.1, chassis_length_,
                               chassis_baselink2back_);

    if (obs_index == -1) {
		LOG(INFO) << "offset check ok " << std::fixed << std::setprecision(2) << (start_offset - d_offset);
		LOG(INFO) << "offset check ok " << (start_offset - d_offset) << "   " << (-d_offset);

      check_path_top.push_back(ori_path[0]);
      check_path_top[0].pose.position.x = 0;
      check_path_top[0].pose.position.y = 0;
      // ROS2修改：使用tf2创建四元数
      // check_path_top[0].pose.orientation =
      // tf2::toMsg(tf2::Quaternion(tf2::Vector3(0, 0, 1),0));  //
      // ROS2修改：tf2::toMsg替换tf::createQuaternionMsgFromYaw
      check_path_top[0].pose.orientation =
          tf2::toMsg(tf2::Quaternion(0, 0, 0, 1));
      if (cv_getPointObs(check_path_top, 0.0, d_offset, 3.0, 0) == -1) {
        // 路径生成成功
        path.clear();
        for (int i = 0; i < (int)offset.size(); i++) {
          offset[i] = start_offset - d_offset;
          Geolib::Point pt2 =
              vehicle_move_point(ori_path[i], start_offset - d_offset);
          path.push_back(ori_path[i]);
          path[i].pose.position.x = pt2.x;
          path[i].pose.position.y = pt2.y;
        }
        return 1;  // 成功返回
      } else {
		  LOG(INFO) << "offset close check failed";
      }
    } else {
		LOG(INFO) << "offset check failed " << std::fixed << std::setprecision(2) << (-d_offset) << "   obs: " << obs_index;
		LOG(INFO) << "offset check " << (-d_offset) << "   obs: " << obs_index;
    }
  }
  return 2;  // 失败返回
}
// return
// 0 : 继续前进 继续沿着平行线走
// 1 : 修改路线，更新轨迹，生成回去的线路
// 2 : 异常停车
int LocalPathPlanner::creatBackLine(
    const std::vector<geometry_msgs::msg::PoseStamped>&
        ori_path,  // 修改：消息类型更新
    std::vector<double>& offset,
    std::vector<geometry_msgs::msg::PoseStamped>& path)  // 修改：消息类型更新
{
	LOG(INFO) << "[creatBackLine] 进入, offset.size=" << offset.size();

  if (offset.empty()) return 2;
  double start_offset = offset[0];

  int base_keep_dis =
      static_cast<int>(std::fabs(chassis_length_ - chassis_baselink2back_) /
                       0.05);  // 修改：使用std::fabs和static_cast
  int keep_index = base_keep_dis +
                   static_cast<int>(std::fabs(lane_keep_dis_) /
                                    0.05);  // 修改：使用std::fabs和static_cast
  int append_index = static_cast<int>(
      std::fabs(start_offset) / std::tan(max_change_angle_ * M_PI / 180) /
      0.05);  // 修改：使用std::fabs、std::tan和static_cast

  double adjust_append_distance_param = adjust_append_distance_param_;
  double check_size = keep_index + adjust_append_distance_param * append_index;

  LOG(INFO) << "check_size:" << std::fixed << std::setprecision(2) << check_size;
  LOG(INFO) << "keep_index:" << keep_index;
  LOG(INFO) << "start_offset:" << std::fixed << std::setprecision(2) << start_offset << ", max_change_angle:" << max_change_angle_;
  LOG(INFO) << "append_index:" << append_index;
  LOG(INFO) << "adjust_append_distance_param:" << std::fixed << std::setprecision(2) << adjust_append_distance_param;
  int offset_size = static_cast<int>(offset.size());  // 修改：使用static_cast
  if (offset_size < 5) {
	  LOG(INFO) << "BackLine chech obs0  offset_size " << offset_size;
    return 2;
  }

  bool close_to_end = false;
  int change_lane_end_index = global_path_size_;
  for (int i = point_index_nearest; i < static_cast<int>(global_path_size_);
       i++)  // 修改：使用static_cast
  {
    if (!llanenum_[i] && !rlanenum_[i]) {
      change_lane_end_index = i;
      break;
    }
  }
  int obs_dis_index = (change_lane_end_index - point_index_nearest);
  if (obs_dis_index <
      static_cast<int>(obs_dis_threshold_ * 0.1 /
                       path_resolution_))  // 修改：使用static_cast
  {
	  LOG(INFO) << "creatBackLine obs_dis_index  " << obs_dis_index << "  /   " << static_cast<int>(obs_dis_threshold_ * 0.1 / path_resolution_);
	  LOG(INFO) << "creatBackLine change_lane_end_index  " << change_lane_end_index << "  point_index_nearest  " << point_index_nearest;
    close_to_end = true;
  }
  bool end_path =
      std::fabs(offset[offset_size - 1]) > 0.05 ||  // 修改：使用std::fabs
      std::fabs(offset[offset_size - 3]) > 0.05 ||  // 修改：使用std::fabs
      std::fabs(offset[offset_size - 5]) > 0.05;    // 修改：使用std::fabs
  LOG(INFO) << "end_path  " << end_path << "  close_to_end  " << close_to_end;
  if (end_path && close_to_end) {
    double pal_offset = 0;
    int pal_index = offset_size - 1;
    for (int i = offset_size - 1; i > 5; i--) {
      if (std::fabs(offset[i] - offset[i - 2]) < 0.01 &&  // 修改：使用std::fabs
          std::fabs(offset[i] - offset[i - 4]) < 0.01)    // 修改：使用std::fabs
      {
        pal_offset = offset[i];
        pal_index = i;
      }
    }
    double new_width =
        chassis_width_ + std::fabs(pal_offset);  // 修改：使用std::fabs
    double new_left = 0.5 * new_width;
    double new_right = 0.5 * new_width;

    double new_offset = pal_offset * 0.5;
	LOG(INFO) << "int(fabs(lane_keep_dis_)/0.05)  " << static_cast<int>(std::fabs(lane_keep_dis_) / 0.05);
	LOG(INFO) << "pal_offset " << std::fixed << std::setprecision(2) << pal_offset;
	LOG(INFO) << "new_width  " << std::fixed << std::setprecision(2) << new_width;
	LOG(INFO) << std::fixed << std::setprecision(2) << chassis_width_ << " " << start_offset;
    std::vector<geometry_msgs::msg::PoseStamped>
        check_path;  // 修改：消息类型更新
    for (int i = 0; i < static_cast<int>(ori_path.size());
         i++)  // 修改：使用static_cast
    {
      if (i >= static_cast<int>(ori_path.size()) - 1)
        break;  // 修改：使用static_cast
      Geolib::Point pt2 = vehicle_move_point(ori_path[i], new_offset);
      check_path.push_back(ori_path[i]);
      geometry_msgs::msg::Pose poset = ori_path[i].pose;  // 修改：消息类型更新
      poset.position.x = pt2.x;
      poset.position.y = pt2.y;

      // 修改：使用tf2替换tf
      tf2::Transform current_pose_tf;
      tf2::fromMsg(current_pose_, current_pose_tf);

      tf2::Transform hermite_pose;
      tf2::fromMsg(poset, hermite_pose);

      hermite_pose = current_pose_tf.inverse() * hermite_pose;
      tf2::toMsg(hermite_pose, check_path[i].pose);
    }
	LOG(INFO) << "check_path.size()  " << check_path.size();
    if (cv_checkPathObs(check_path, new_left, new_right, chassis_length_,
                        chassis_baselink2back_)) {
		LOG(INFO) << "BackLine chech obs1";
      return 2;
    }
  }
  LOG(INFO) << "[creatBackLine] 通过第一段障碍物检测";

  if (std::fabs(offset[offset_size - 1]) <
      0.05)  // 路线是回去的路线，需要检测平行段障碍物
  {
    double pal_offset = 0;
    int pal_index = offset_size - 1;
    for (int i = offset_size - 1; i > 5; i--) {
      if (std::fabs(offset[i] - offset[i - 2]) < 0.01 &&  // 修改：使用std::fabs
          std::fabs(offset[i] - offset[i - 4]) < 0.01)    // 修改：使用std::fabs
      {
        pal_offset = offset[i];
        pal_index = i;
      }
    }
    double new_width =
        chassis_width_ + std::fabs(pal_offset);  // 修改：使用std::fabs
    double new_left = 0.5 * new_width;
    double new_right = 0.5 * new_width;

    double new_offset = pal_offset * 0.5;
	LOG(INFO) << std::fixed << std::setprecision(2) << chassis_width_ << " " << start_offset;
    std::vector<geometry_msgs::msg::PoseStamped>
        check_path;  // 修改：消息类型更新
    for (int i = 0; i < pal_index; i++) {
      if (i >= static_cast<int>(ori_path.size()) - 1)
        break;  // 修改：使用static_cast
      Geolib::Point pt2 = vehicle_move_point(ori_path[i], new_offset);
      check_path.push_back(ori_path[i]);
      geometry_msgs::msg::Pose poset = ori_path[i].pose;  // 修改：消息类型更新
      poset.position.x = pt2.x;
      poset.position.y = pt2.y;

      // 修改：使用tf2替换tf
      tf2::Transform current_pose_tf;
      tf2::fromMsg(current_pose_, current_pose_tf);

      tf2::Transform hermite_pose;
      tf2::fromMsg(poset, hermite_pose);

      hermite_pose = current_pose_tf.inverse() * hermite_pose;
      tf2::toMsg(hermite_pose, check_path[i].pose);
    }
    if (cv_checkPathObs(check_path, new_left, new_right, chassis_length_,
                        chassis_baselink2back_)) {
      if (close_to_end) {
		  LOG(INFO) << "BackLine chech obs2";
        return 2;
      }
      for (int i = pal_index; i < offset_size; i++) {
        offset[i] = pal_offset;
      }
      path.clear();
	  LOG(INFO) << "pal check obs";
      geometry_msgs::msg::PoseStamped pt;          // 修改：消息类型更新
      pt.header.frame_id = "map";  // 注意：ROS2中frame_id通常不带斜杠
      pt.pose.orientation.x = 0;
      pt.pose.position.z = 0.0;
      bool check_cost_flag = false;
      for (int i = 0; i < static_cast<int>(ori_path.size());
           i++)  // 修改：使用static_cast
      {
        Geolib::Point pt2 = vehicle_move_point(ori_path[i], offset[i]);
        pt.pose.position.x = pt2.x;
        pt.pose.position.y = pt2.y;
        path.push_back(pt);
      }
      if (path.size() < 2) return false;
      for (size_t i = 1; i < path.size(); i++)  // 修改：使用size_t
      {
        double yaw =
            std::atan2(path[i].pose.position.y -
                           path[i - 1].pose.position.y,  // 修改：使用std::atan2
                       path[i].pose.position.x - path[i - 1].pose.position.x);

        // 修改：使用tf2创建四元数
        tf2::Quaternion quat;
        quat.setRPY(0.0, 0.0, yaw);
        if (direct_ == 2) {
          quat.setRPY(0.0, 0.0, yaw + M_PI);
        }
        path[i].pose.orientation = tf2::toMsg(quat);

        // ROS_INFO("ori:  %d:   %.2f",i,yaw);
      }
      path[0].pose.orientation = path[1].pose.orientation;
      return 1;
    }
  }
  LOG(INFO) << "[creatBackLine] 通过第二段障碍物检测";
  LOG(INFO) << "offset_size:" << offset_size;
  LOG(INFO) << "return_offset[offset_size - 1]:" << std::fixed << std::setprecision(2) << offset[offset_size - 1];
  if (std::fabs(offset[offset_size - 1]) < 0.05)
    return 0;  // 修改：使用std::fabs
  LOG(INFO) << "return_start_offset:" << std::fixed << std::setprecision(2) << start_offset;
  if (std::fabs(start_offset) < 0.01) return 0;  // 修改：使用std::fabs

  double new_width =
      chassis_width_ + std::fabs(start_offset);  // 修改：使用std::fabs
  double new_left = 0.5 * new_width;
  double new_right = 0.5 * new_width;
  if (start_offset > 0)  // 右侧绕障
    new_right = std::max(std::fabs(start_offset),
                         0.5 * chassis_width_);  // 修改：使用std::fabs
  else
    new_left = std::max(std::fabs(start_offset),
                        0.5 * chassis_width_);  // 修改：使用std::fabs
  double new_offset = start_offset * 0.5;
  LOG(INFO) << std::fixed << std::setprecision(2) << chassis_width_ << " " << start_offset;
  std::vector<geometry_msgs::msg::PoseStamped>
      check_path;  // 修改：消息类型更新

  // for(int i=0;i< keep_index;i++)
  LOG(INFO) << "ori_path.size:" << ori_path.size();
  for (int i = 0; i < static_cast<int>(check_size);
       i++)  // 修改：使用static_cast
  {
    if (i >= static_cast<int>(ori_path.size()) - 1)
      break;  // 修改：使用static_cast
    Geolib::Point pt2 = vehicle_move_point(ori_path[i], new_offset);
    check_path.push_back(ori_path[i]);
    geometry_msgs::msg::Pose poset = ori_path[i].pose;  // 修改：消息类型更新
    poset.position.x = pt2.x;
    poset.position.y = pt2.y;

    // 修改：使用tf2替换tf
    tf2::Transform current_pose_tf;
    tf2::fromMsg(current_pose_, current_pose_tf);

    tf2::Transform hermite_pose;
    tf2::fromMsg(poset, hermite_pose);

    hermite_pose = current_pose_tf.inverse() * hermite_pose;
    tf2::toMsg(hermite_pose, check_path[i].pose);
  }
  LOG(INFO) << "[creatBackLine] 回退检测: new_left=" << std::fixed << std::setprecision(2) << new_left << ", new_right=" << new_right;
  LOG(INFO) << "[creatBackLine] new_left:" << std::fixed << std::setprecision(2) << new_left << " new_right:" << new_right;
  if (cv_checkPathObs(check_path, new_left, new_right, chassis_length_,
                      chassis_baselink2back_)) {
	  LOG(INFO) << "obs check return 0";
    return 0;
  }

  // 保留GUI调试路径功能
  nav_msgs::msg::Path gui_path;            // 修改：消息类型更新
  gui_path.header.frame_id = "base_link";  // 修改：去掉斜杠，ROS2规范
  gui_path.poses.push_back(check_path[0]);
  gui_path.poses.push_back(check_path[0]);
  gui_path.poses.push_back(check_path[0]);
  gui_path.poses.push_back(check_path[0]);
  gui_path.poses[0].pose.position.x = chassis_length_ - chassis_baselink2back_;
  gui_path.poses[0].pose.position.y =
      new_left - 0.5 * std::fabs(start_offset);  // 修改：使用std::fabs
  gui_path.poses[1].pose.position.x = chassis_length_ - chassis_baselink2back_;
  gui_path.poses[1].pose.position.y =
      -new_right - 0.5 * std::fabs(start_offset);  // 修改：使用std::fabs
  gui_path.poses[2].pose.position.x = -chassis_baselink2back_;
  gui_path.poses[2].pose.position.y =
      -new_right - 0.5 * std::fabs(start_offset);  // 修改：使用std::fabs
  gui_path.poses[3].pose.position.x = -chassis_baselink2back_;
  gui_path.poses[3].pose.position.y =
      new_left - 0.5 * std::fabs(start_offset);  // 修改：使用std::fabs
  LOG(INFO) << "creatBackLine  " << std::fixed << std::setprecision(2) << start_offset;
  if (std::fabs(start_offset) < 0.05) return 0;  // 修改：使用std::fabs

  LOG(INFO) << "[creatBackLine] 计算回退路径, start_offset=" << std::fixed << std::setprecision(2) << start_offset;
  // Keep the existing obstacle-clearance distance. Extend the return segment
  // within the available window instead of forcing a sharp linear ramp.
  if (keep_index >= 0 && keep_index + 2 < offset_size) {
    const int minimum_end = std::min(offset_size - 1, keep_index +
        std::max(2, static_cast<int>(std::fabs(start_offset) /
            std::tan(min_change_angle_ * M_PI / 180) / path_resolution_)));
    int last_end = -1;
    for (int trial = 0; trial < 6; ++trial) {
      const int end = minimum_end + (offset_size - 1 - minimum_end) * trial / 5;
      if (end == last_end) continue;
      last_end = end;
      std::vector<double> candidate;
      std::vector<PoseStamped> candidate_path;
      if (makeOffsetConnection(ori_path, offset, keep_index, end, 0.0, candidate) &&
          checkOffsetGeometry(ori_path, candidate) &&
          check_line_ok(ori_path, candidate, candidate_path, 0, 0)) {
        offset = std::move(candidate);
        path = std::move(candidate_path);
        LOG(INFO) << "back line smooth connection keep_index=" << keep_index
                  << " end=" << end;
        return 1;
      }
    }
  }
  LOG(INFO) << "[creatBackLine] 回退路径生成失败, 无法找到合适路径";
  LOG(INFO) << "[creatBackLine] 无法生成回退路径, return 0";

  return 0;
}

void LocalPathPlanner::record_plan_2_bag(
    nav_msgs::msg::Path gui_path) {  // 修改：消息类型
  return;                            // 注意：这个函数是空的，可能需要实现或删除
}

cv::Point LocalPathPlanner::XY2map(double robot_x, double robot_y,
                                   double robot_yaw, double tx, double ty) {
  if (resolution_ <= 0.0 || cv_width_ <= 0 || cv_height_ <= 0) {
    LOG_EVERY_N(ERROR, 10) << "[Gridmap] XY2map输入无效: resolution="
                           << resolution_ << ", size=" << cv_width_ << "x"
                           << cv_height_;
    return cv::Point(0, 0);
  }
  double xx = tx * std::cos(robot_yaw) -
              ty * std::sin(robot_yaw);  // 修改：使用std::cos/sin
  double yy = ty * std::cos(robot_yaw) + tx * std::sin(robot_yaw);
  xx += robot_x;
  yy += robot_y;
  int mx = static_cast<int>(
      std::floor((xx - originx_) / resolution_));  // 修改：使用static_cast
  int my = static_cast<int>(std::floor((yy - originy_) / resolution_));
  const int max_mx = static_cast<int>(cv_width_) - 1;
  const int max_my = static_cast<int>(cv_height_) - 1;
  mx = std::clamp(mx, 0, max_mx);
  my = std::clamp(my, 0, max_my);
  return cv::Point(mx, my);
}

geometry_msgs::msg::Point32 LocalPathPlanner::transformPoint(  // 修改：消息类型
    double robot_x, double robot_y, double robot_yaw, double tx, double ty) {
  geometry_msgs::msg::Point32 point;  // 修改：消息类型
  point.x = tx * std::cos(robot_yaw) - ty * std::sin(robot_yaw) +
            robot_x;  // 修改：使用std::cos/sin
  point.y = ty * std::cos(robot_yaw) + tx * std::sin(robot_yaw) + robot_y;
  point.z = 0.0;
  return point;
}

void LocalPathPlanner::footPrintToMarker(
    const geometry_msgs::msg::PolygonStamped& local_print,  // 修改：消息类型
    const std::string& frame_id,
    visualization_msgs::msg::MarkerArray& markerArray) {  // 修改：消息类型
  auto node = node_;                                      // 修改：获取节点指针

  visualization_msgs::msg::Marker foot_print;  // 修改：消息类型
  foot_print.header.frame_id = frame_id;
  foot_print.header.stamp =
      (node) ? node->now() : makeZeroTime(node);  // 修改：使用node->now()
  foot_print.ns = "robot";
  foot_print.action = visualization_msgs::msg::Marker::ADD;  // 修改：消息类型
  foot_print.scale.x = 0.10;
  foot_print.frame_locked = false;

  foot_print.type =
      visualization_msgs::msg::Marker::LINE_STRIP;  // 修改：消息类型
  foot_print.scale.x = 0.10;
  foot_print.color.a = 1.0;
  foot_print.color.r = 1.0;
  foot_print.color.g = 0.0;
  foot_print.color.b = 0.0;
  foot_print.points.clear();
  foot_print.id = 0;

  // transform footprint from base_link frame to map frame
  // 修改：使用tf2进行坐标变换
  tf2::Transform current_pose_tf;
  tf2::fromMsg(current_pose_, current_pose_tf);

  for (const auto& point : local_print.polygon.points) {
    geometry_msgs::msg::Pose global_pose;  // 修改：消息类型
    global_pose.position.x = point.x;
    global_pose.position.y = point.y;
    global_pose.position.z = 0.0;

    tf2::Transform local_pose;
    tf2::fromMsg(global_pose, local_pose);

    local_pose = current_pose_tf * local_pose;
    tf2::toMsg(local_pose, global_pose);

    geometry_msgs::msg::Point p;  // 修改：消息类型
    p.x = global_pose.position.x;
    p.y = global_pose.position.y;
    p.z = global_pose.position.z;
    foot_print.points.push_back(p);
  }
  foot_print.points.push_back(foot_print.points.front());
  markerArray.markers.push_back(foot_print);
}

namespace {
// XY2map already clips the same integer footprint corners to the map. Pixels
// outside their union's bounding rectangle are zero in the legacy full canvas.
// Keep each draw separate: drawing all contours together can create holes in
// overlapping footprints under OpenCV's even-odd fill rule.
cv::Scalar footprintOverlapSum(
    const cv::Mat& map, const std::vector<std::vector<cv::Point>>& footprints) {
  cv::Rect bounds;
  for (const auto& footprint : footprints) {
    if (!footprint.empty()) bounds |= cv::boundingRect(footprint);
  }
  bounds &= cv::Rect(0, 0, map.cols, map.rows);
  if (bounds.empty()) return cv::Scalar(0);
  cv::Mat canvas = cv::Mat::zeros(bounds.size(), CV_8U);
  for (size_t i = 0; i < footprints.size(); ++i) {
    cv::drawContours(canvas, footprints, static_cast<int>(i), cv::Scalar(255),
                     -1, cv::LINE_8, cv::noArray(), 0, -bounds.tl());
  }
  cv::Mat overlap;
  cv::bitwise_and(canvas, map(bounds), overlap);
  return cv::sum(overlap);
}
}  // namespace

int LocalPathPlanner::cv_getPointObs(
    const std::vector<geometry_msgs::msg::PoseStamped>&
        path_points,  // 修改：消息类型
    double left_width, double right_width, double length, double back_dis) {
  auto node = node_;  // 修改：获取节点指针

  double robot_x, robot_y, robot_yaw;
  double x1, y1, x2, y2, x3, y3, x4, y4;
  x1 = -back_dis;
  y1 = left_width;
  x2 = length - back_dis;
  y2 = left_width;
  x3 = length - back_dis;
  y3 = -right_width;
  x4 = -back_dis;
  y4 = -right_width;
  std::vector<cv::Point> pts(4);

  nav_msgs::msg::Path gui_path2;            // 修改：消息类型
  gui_path2.header.frame_id = "base_link";  // 修改：去掉斜杠

  // Keep the grid stable while checking all sampled footprints.
  std::lock_guard<std::mutex> cv_lock(cv_mat_mutex_);

  for (int i = check_obs_start_index_; i < static_cast<int>(path_points.size());
       i += 10) {  // 修改：使用static_cast
    if (direct_ == 2) {
      if (path_points[i].pose.position.x > 0 &&
          std::fabs(path_points[i].pose.position.y) <
              1.0) {  // 修改：使用std::fabs
        if (node)
			// [deleted] cv_getPointObs loop log  CAR_REVERSE " << i << "  " << std::fixed << std::setprecision(3) << path_points[i].pose.position.x << "  " << path_points[i].pose.position.y;
        continue;
      }
    } else {
      if (path_points[i].pose.position.x < 0 &&
          std::fabs(path_points[i].pose.position.y) <
              1.0) {  // 修改：使用std::fabs
        if (node)
			// [deleted] cv_getPointObs loop log   " << i << "  " << std::fixed << std::setprecision(3) << path_points[i].pose.position.x << "  " << path_points[i].pose.position.y;
        continue;
      }
    }
    gui_path2.poses.push_back(path_points[i]);
    robot_x = path_points[i].pose.position.x;
    robot_y = path_points[i].pose.position.y;
    robot_yaw =
        tf2::getYaw(path_points[i].pose.orientation);  // 修改：使用tf2::getYaw

    pts[0] = XY2map(robot_x, robot_y, robot_yaw, x1, y1);
    pts[1] = XY2map(robot_x, robot_y, robot_yaw, x2, y2);
    pts[2] = XY2map(robot_x, robot_y, robot_yaw, x3, y3);
    pts[3] = XY2map(robot_x, robot_y, robot_yaw, x4, y4);

    std::vector<std::vector<cv::Point>> contours;
    contours.push_back(pts);
    cv::Scalar suum = footprintOverlapSum(cv_map_, contours);

    if (static_cast<double>(suum[0]) > 250) {         // 修改：使用static_cast
                                                      // publish footprint
      geometry_msgs::msg::PolygonStamped foot_print;  // 修改：消息类型
      if (node) {
        foot_print.header.stamp = node->now();  // 修改：使用node->now()
      } else {
        foot_print.header.stamp = makeZeroTime(node);
      }
      foot_print.header.frame_id = "base_link";  // 修改：去掉斜杠

      geometry_msgs::msg::Point32 new_pt;  // 修改：消息类型
      new_pt = transformPoint(robot_x, robot_y, robot_yaw, x1, y1);
      foot_print.polygon.points.push_back(new_pt);
      new_pt = transformPoint(robot_x, robot_y, robot_yaw, x2, y2);
      foot_print.polygon.points.push_back(new_pt);
      new_pt = transformPoint(robot_x, robot_y, robot_yaw, x3, y3);
      foot_print.polygon.points.push_back(new_pt);
      new_pt = transformPoint(robot_x, robot_y, robot_yaw, x4, y4);
      foot_print.polygon.points.push_back(new_pt);

      if (pub_footprint_) {                   // 检查发布器
        pub_footprint_->publish(foot_print);  // 修改：使用->操作符
      }

      visualization_msgs::msg::MarkerArray foot_print_marker;  // 修改：消息类型
      footPrintToMarker(foot_print, "map",
                        foot_print_marker);  // 修改：去掉斜杠

      if (pub_footPrintRviz_) {  // 检查发布器
        pub_footPrintRviz_->publish(foot_print_marker);
      }
	  // [ERROR] 打印碰撞详细信息
	  LOG_EVERY_N(ERROR, 10) << "[OBS_DETECT] 路径点[" << i
	      << "]检测到碰撞, overlap_sum=" << std::fixed
	      << std::setprecision(0) << suum[0]
	      << ", path_point_base_link=(" << std::setprecision(2)
	      << robot_x << "," << robot_y << ",yaw=" << robot_yaw << ")"
	      << ", planning_pose_map=(" << current_pose_.position.x << ","
	      << current_pose_.position.y << ",yaw="
	      << tf2::getYaw(current_pose_.orientation) << ")";
	  // 打印车辆轮廓四个顶点在地图中的坐标和像素值
	  const char* dir_names[4] = { "后左", "前左", "前右", "后右" };
	  for (int k = 0; k < 4; ++k) {
		  int mx = pts[k].x, my = pts[k].y;
		  if (mx >= 0 && mx < cv_width_ && my >= 0 && my < cv_height_) {
			  uchar val = cv_map_.at<uchar>(my, mx);
			  LOG(ERROR) << "  顶点" << k << "(" << dir_names[k] << "): 地图(" << mx << "," << my << ") = " << val;
		  }
		  else {
			  LOG(ERROR) << "  顶点" << k << "(" << dir_names[k] << "): 地图(" << mx << "," << my << ") 越界 (地图范围 " << cv_width_ << "x" << cv_height_ << ")";
		  }
	  }
	  // 可选：打印当前地图中非零像素总数，帮助确认是否真的为空
	  int nonZero = cv::countNonZero(cv_map_);
	  LOG(ERROR) << "[OBS_DETECT] 当前地图非零像素总数 = " << nonZero << " (应为0才为空)";
      return i;
    }
  }
  return -1;
}

//void LocalPathPlanner::displayObstacleLocation(double left_width,
//                                               double right_width,
//                                               double length, double back_dis) {
//  auto node = node_;  // 修改：获取节点指针
//
//  double x1, y1, x2, y2, x3, y3, x4, y4;
//  x1 = -back_dis;
//  y1 = left_width;
//  x2 = length - back_dis;
//  y2 = left_width;
//  x3 = length - back_dis;
//  y3 = -right_width;
//  x4 = -back_dis;
//  y4 = -right_width;
//
//  // publish footprint
//  geometry_msgs::msg::PolygonStamped foot_print;  // 修改：消息类型
//  if (node) {
//    foot_print.header.stamp = node->now();  // 修改：使用node->now()
//  } else {
//    foot_print.header.stamp = makeZeroTime(node);
//  }
//  foot_print.header.frame_id = "base_link";  // 修改：去掉斜杠
//
//  geometry_msgs::msg::Point32 new_pt;  // 修改：消息类型
//  new_pt.x = 0.5 * x2;
//  new_pt.y = 0.0;
//  new_pt.z = 0.0;
//  foot_print.polygon.points.push_back(new_pt);
//  new_pt.x = x2;
//  new_pt.y = y2;
//  new_pt.z = 0.0;
//  foot_print.polygon.points.push_back(new_pt);
//  new_pt.x = x3;
//  new_pt.y = y3;
//  new_pt.z = 0.0;
//  foot_print.polygon.points.push_back(new_pt);
//
//  visualization_msgs::msg::MarkerArray foot_print_marker;   // 修改：消息类型
//  footPrintToMarker(foot_print, "map", foot_print_marker);  // 修改：去掉斜杠
//
//  //if (pub_footPrintRviz_) {  // 检查发布器
//  //  pub_footPrintRviz_->publish(foot_print_marker);
//  //}
//}

bool LocalPathPlanner::cv_checkPathObs(
    std::vector<geometry_msgs::msg::PoseStamped> path_points,  // 修改：消息类型
    double left_width, double right_width, double length, double back_dis) {
  auto node = node_;  // 修改：获取节点指针

  double robot_x, robot_y, robot_yaw;
  double x1, y1, x2, y2, x3, y3, x4, y4;
  x1 = -back_dis;
  y1 = left_width;
  x2 = length - back_dis;
  y2 = left_width;
  x3 = length - back_dis;
  y3 = -right_width;
  x4 = -back_dis;
  y4 = -right_width;
  std::vector<cv::Point> pts(4);
  std::lock_guard<std::mutex> cv_lock(cv_mat_mutex_);
  std::vector<std::vector<cv::Point>> footprints;

  for (int i = check_obs_start_index_; i < static_cast<int>(path_points.size());
       i += 10) {  // 修改：使用static_cast
    if (direct_ == 2) {
      if (path_points[i].pose.position.x > 0 &&
          std::fabs(path_points[i].pose.position.y) <
              1.0) {  // 修改：使用std::fabs
        if (node)
			// [deleted] cv_getPointObs loop log  CAR_REVERSE " << std::fixed << std::setprecision(3) << path_points[i].pose.position.x << "  " << path_points[i].pose.position.y;
        continue;
      }
    } else {
      if (path_points[i].pose.position.x < 0 &&
          std::fabs(path_points[i].pose.position.y) <
              1.0) {  // 修改：使用std::fabs
        if (node)
			// [deleted] cv_getPointObs loop log " << std::fixed << std::setprecision(3) << path_points[i].pose.position.x << "  " << path_points[i].pose.position.y;
        continue;
      }
    }
    robot_x = path_points[i].pose.position.x;
    robot_y = path_points[i].pose.position.y;
    robot_yaw =
        tf2::getYaw(path_points[i].pose.orientation);  // 修改：使用tf2::getYaw

    pts[0] = XY2map(robot_x, robot_y, robot_yaw, x1, y1);
    pts[1] = XY2map(robot_x, robot_y, robot_yaw, x2, y2);
    pts[2] = XY2map(robot_x, robot_y, robot_yaw, x3, y3);
    pts[3] = XY2map(robot_x, robot_y, robot_yaw, x4, y4);

    footprints.push_back(pts);
  }

  cv::Scalar suum = footprintOverlapSum(cv_map_, footprints);

  if (static_cast<double>(suum[0]) > 250) {  // 修改：使用static_cast
    return true;
  }
  return false;
}

bool LocalPathPlanner::cv_checkPointObs(
    geometry_msgs::msg::PoseStamped path_point,  // 修改：消息类型
    double left_width, double right_width, double length, double back_dis) {
  // 修改：使用tf2进行坐标变换
  tf2::Transform current_pose_tf;
  tf2::fromMsg(current_pose_, current_pose_tf);

  tf2::Transform hermite_pose;
  tf2::fromMsg(path_point.pose, hermite_pose);

  hermite_pose = current_pose_tf.inverse() * hermite_pose;
  tf2::toMsg(hermite_pose, path_point.pose);

  if (direct_ == 2) {
    // 修改：使用tf2创建四元数
    double yaw = tf2::getYaw(path_point.pose.orientation) + M_PI;
    tf2::Quaternion quat;
    quat.setRPY(0.0, 0.0, yaw);
    path_point.pose.orientation = tf2::toMsg(quat);
  }

  std::vector<geometry_msgs::msg::PoseStamped> path_points;  // 修改：消息类型
  path_points.push_back(path_point);

  return cv_checkPathObs(path_points, left_width, right_width, length,
                         back_dis);
}

/**
 * @brief 检查障碍物在路径上是否碰撞？
 * @param geometry_msgs::Pose vehicle_pose 当前位置
 * @param return int 0:1:2
 */

int LocalPathPlanner::searchObstacleInPath(
    geometry_msgs::msg::Pose vehicle_pose)  // 修改：消息类型
{
  auto node = node_;  // 修改：获取节点指针

  const size_t effective_size =
      std::min({global_plan_.size(), static_global_plan_.size(),
                static_cast<size_t>(global_path_size_)});
  if (path_resolution_ <= 1e-6 || effective_size == 0 ||
      point_index_nearest >= effective_size) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    LOG(ERROR) << "ERRORCODE034 [绕障输入无效] resolution="
               << path_resolution_ << ", effective_size=" << effective_size
               << ", near_idx=" << point_index_nearest
               << ", plan/static=" << global_plan_.size() << "/"
               << static_global_plan_.size();
    return kAvoidancePathTooShort;
  }

  if (!dynamic_allow_new_avoidance_path_) {
    // 动态决策未授权时不进入任何会修改global_plan_、绕障偏移、计数器或
    // 转向灯状态的路径生成逻辑。上层随后仍调用searchObstacleInGlobalPath()
    // 对当前有效路径执行原碰撞检测和停车判断。
    LOG_EVERY_N(INFO, 20)
        << "[DYNAMIC_PATH_BLOCK] skip avoidance path generation at entry"
        << ", near_idx=" << point_index_nearest
        << ", plan_size=" << global_plan_.size();
    return kAvoidanceClear;
  }

  if (node)
	  LOG(INFO) << "searchObstacleInPath111   " << std::fixed << std::setprecision(3) << last_speed_set << "    " << robot_real_speed_;

  if (node)
	  LOG(INFO) << "searchObstacleInPath";

  unsigned int occost = 0;
  static int findObstacle = -1;
  double obs_detect_distance = cfg_obs_dist;
  if (direct_ == 2) {
    obs_detect_distance = cfg_obs_dist_back;
  }
  if (obs_detect_distance <= 0.0) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    return kAvoidanceClear;
  }

  unsigned int look_ahead =
      point_index_nearest +
      static_cast<int>(obs_detect_distance /
                       path_resolution_);  // 修改：使用static_cast
  const bool reaches_path_end = look_ahead >= effective_size;
  look_ahead = std::min(look_ahead, static_cast<unsigned int>(effective_size));

  if (reaches_path_end)  // 判断终点是否遇障
  {
    if (cv_checkPointObs(static_global_plan_[look_ahead - 1],
                         chassis_left_width_, chassis_right_width_,
                         chassis_length_, chassis_baselink2back_)) {
      if (node)
		  LOG(INFO) << "end obs1";
      obstacle_index_ = look_ahead - 1;
      obstacle_distance_ = std::hypot(
          static_global_plan_[look_ahead - 1]
                  .pose.position.x -  // 修改：使用std::hypot
              static_global_plan_[point_index_nearest].pose.position.x,
          static_global_plan_[look_ahead - 1].pose.position.y -
              static_global_plan_[point_index_nearest].pose.position.y);
      error_code_ = 0;
      return 1;
    }
  }

  if (obstype_ == 0 || obstype_ == 2) {
    if (node)
		LOG(INFO) << "stop mode";
    error_code_ = 0;
    return 1;
  }

  if (left_lane_num_ == 0 && right_lane_num_ == 0) {
	  if (node) LOG(INFO) << "no lane";
	  error_code_ = 0;
	  return 1;
  }

  if (llanenum_.size() < effective_size || rlanenum_.size() < effective_size) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    LOG(ERROR) << "ERRORCODE034 [绕障车道数据无效] effective_size="
               << effective_size << ", left/right=" << llanenum_.size()
               << "/" << rlanenum_.size();
    return kAvoidancePathTooShort;
  }

  std::vector<geometry_msgs::msg::PoseStamped> local_plan;  // 修改：消息类型
  std::vector<geometry_msgs::msg::PoseStamped>
      local_static_plan;  // 修改：消息类型
  std::vector<double> local_offset;
  std::vector<double> local_offset_tmp;
  std::vector<double> local_offset_back;  // 后方来车
  std::vector<double> local_offset_old;

  local_offset.clear();

  int zero_lane_index =
      static_cast<int>(look_ahead) - 1;  // 修改：使用static_cast
  int local_zero_lane_index = 0;
  for (int i = point_index_nearest; i < static_cast<int>(look_ahead);
       i++) {  // 修改：使用static_cast
    local_zero_lane_index++;
    if (!llanenum_[i] && !rlanenum_[i]) {
      zero_lane_index = i;
      break;
    }
  }

  for (int i = point_index_nearest; i < static_cast<int>(look_ahead);
       i++)  // 修改：使用static_cast
  {
    if (i > zero_lane_index) break;
    local_plan.push_back(global_plan_[i]);
    local_static_plan.push_back(static_global_plan_[i]);
    Geolib::Point pt(global_plan_[i].pose.position.x,
                     global_plan_[i].pose.position.y);
    Geolib::Point refer_pt(
        static_global_plan_[i].pose.position.x,
        static_global_plan_[i].pose.position.y,
        tf2::getYaw(
            static_global_plan_[i].pose.orientation));  // 修改：使用tf2::getYaw
    Geolib::Point pt2 = refer_pt.paralPoint(1.0);
    double dis1 = pt.distance(refer_pt);
    if (std::fabs(dis1) < 0.01) dis1 = 0;  // 修改：使用std::fabs
    if (Geolib::lineSideOfPoint(refer_pt, pt2, pt) == -1)
      local_offset.push_back(-dis1);
    else
      local_offset.push_back(dis1);
  }

  if (replan_failed_time_ > 50) {
    replan_failed_time_ = 0;
    Geolib::Point robot_pt1(
        static_global_plan_[point_index_nearest].pose.position.x,
        static_global_plan_[point_index_nearest].pose.position.y,
        tf2::getYaw(static_global_plan_[point_index_nearest]
                        .pose.orientation));  // 修改：使用tf2::getYaw
    Geolib::Point robot_pt2 = robot_pt1.paralPoint(1.0);
    Geolib::Point robot_geo(vehicle_pose.position.x, vehicle_pose.position.y);
    double tmp_robot_dis = robot_pt1.distance(robot_geo);
    if (Geolib::lineSideOfPoint(robot_pt1, robot_pt2, robot_geo) == -1) {
      tmp_robot_dis *= -1.0;
    }
    if (node)
		LOG(INFO) << "replan_failed_time refresh global plan   " << std::fixed << std::setprecision(3) << tmp_robot_dis;
    for (size_t i = 0; i < local_offset.size(); i++) {  // 修改：使用size_t
      local_offset[i] = tmp_robot_dis;
      Geolib::Point pt2 = vehicle_move_point(
          static_global_plan_[i + point_index_nearest], local_offset[i]);
      global_plan_[i + point_index_nearest].pose.position.x = pt2.x;
      global_plan_[i + point_index_nearest].pose.position.y = pt2.y;
      global_plan_[i + point_index_nearest].pose.orientation =
          static_global_plan_[i + point_index_nearest].pose.orientation;
      local_plan[i].pose.position.x = pt2.x;
      local_plan[i].pose.position.y = pt2.y;
      local_plan[i].pose.orientation =
          static_global_plan_[i + point_index_nearest].pose.orientation;
    }
  }

  if (local_offset.empty()) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    if (node) {
      LOG(ERROR) << "[绕障路径无效] local_offset为空, near_idx="
                 << point_index_nearest << ", look_ahead=" << look_ahead;
    }
    resetAvoidanceState(/*restore_static_plan=*/true,
                        "avoidance_offset_empty");
    return kAvoidancePathTooShort;
  }

  if (local_offset.size() < 5 && std::fabs(local_offset.back()) > 0.1) {
    obstacle_index_ = -1;
    obstacle_distance_ = -1.0;
    if (node) {
      LOG(WARNING) << "[绕障路径不足] local_offset_size="
                   << local_offset.size()
                   << ", tail_offset=" << local_offset.back()
                   << ", near_idx=" << point_index_nearest;
    }
    // 旧动态绕障路径已无法安全延续。本周期保持停车，下一规划周期从
    // 静态路径重新定位，避免永久卡在同一短路径失败分支。
    resetAvoidanceState(/*restore_static_plan=*/true,
                        "avoidance_offset_too_short");
    return kAvoidancePathTooShort;
  }

  double dx = static_global_plan_[point_index_nearest].pose.position.x -
              vehicle_pose.position.x;
  double dy = static_global_plan_[point_index_nearest].pose.position.y -
              vehicle_pose.position.y;
  double dis2staticplan = std::sqrt(dx * dx + dy * dy);  // 修改：使用std::sqrt

  if (dis2staticplan < 0.4)  // reset global path
  {
    std::vector<geometry_msgs::msg::PoseStamped> check_path;  // 修改：消息类型
    for (size_t i = 0; i < local_static_plan.size(); i++) {  // 修改：使用size_t
      check_path.push_back(local_static_plan[i]);
      geometry_msgs::msg::Pose poset =
          local_static_plan[i].pose;  // 修改：消息类型

      // 修改：使用tf2进行坐标变换
      tf2::Transform current_pose_tf;
      tf2::fromMsg(current_pose_, current_pose_tf);

      tf2::Transform hermite_pose;
      tf2::fromMsg(poset, hermite_pose);

      hermite_pose = current_pose_tf.inverse() * hermite_pose;
      tf2::toMsg(hermite_pose, check_path[i].pose);
    }
    int obs_index = cv_getPointObs(check_path, chassis_left_width_ + 0.1,
                                   chassis_right_width_ + 0.1, chassis_length_,
                                   chassis_baselink2back_);

    if (obs_index == -1) {
      global_plan_ = static_global_plan_;
      nav_msgs::msg::Path gui_path2;                      // 修改：消息类型
      gui_path2.header.frame_id = "map";                  // 修改：去掉斜杠
      for (size_t i = 0; i < global_plan_.size(); i++) {  // 修改：使用size_t
        gui_path2.poses.push_back(global_plan_[i]);
      }
      if (global_plan_pub_) {                  // 检查发布器
        global_plan_pub_->publish(gui_path2);  // 修改：使用->操作符
      }

      checkAvoid(local_offset);

      for (size_t i = 0; i < local_offset.size(); i++) {  // 修改：使用size_t
        local_offset[i] = 0;
      }
      if (is_avoid_) {
        is_avoid_ = false;
        if (node)
			LOG(INFO) << "reset global path";
      }
      getTurnLightAvoid(local_offset);
      return 0;
    }
  }

  if (node)
	  LOG(INFO) << "[searchObstacleInGlobalPath] offset更新完成";

  for (int i = static_cast<int>(look_ahead); i > point_index_nearest;
       i--) {  // 修改：使用static_cast
    if ((i - point_index_nearest) >= static_cast<int>(local_offset.size()))
      continue;  // 修改：使用static_cast
    if (std::fabs(local_offset[i - point_index_nearest]) >
        0.005) {  // 修改：使用std::fabs
      if (std::fabs(local_offset[i - point_index_nearest]) <
          0.05) {  // 修改：使用std::fabs
        break;
      }
      for (int j = i; j < static_cast<int>(look_ahead);
           j++) {  // 修改：使用static_cast
        if ((j - point_index_nearest) >= static_cast<int>(local_offset.size()))
          continue;  // 修改：使用static_cast
        local_offset[j - point_index_nearest] =
            local_offset[i - point_index_nearest];
        Geolib::Point pt = vehicle_move_point(
            static_global_plan_[j], local_offset[j - point_index_nearest]);
        if (j > zero_lane_index) {
          pt.x = static_global_plan_[j].pose.position.x;
          pt.y = static_global_plan_[j].pose.position.y;
        }
        global_plan_[j].pose.position.x = pt.x;
        global_plan_[j].pose.position.y = pt.y;
        local_plan[j - point_index_nearest].pose.position.x = pt.x;
        local_plan[j - point_index_nearest].pose.position.y = pt.y;
      }
      nav_msgs::msg::Path gui_path2;                      // 修改：消息类型
      gui_path2.header.frame_id = "map";                  // 修改：去掉斜杠
      for (size_t k = 0; k < global_plan_.size(); k++) {  // 修改：使用size_t
        gui_path2.poses.push_back(global_plan_[k]);
      }
      if (global_plan_pub_) {  // 检查发布器
        global_plan_pub_->publish(gui_path2);
      }
      break;
    }
  }

  for (size_t i = 1; i < local_offset.size() / 2; i++) {  // 修改：使用size_t
    if (std::fabs(local_offset[i] - local_offset[i - 1]) >
        0.5) {  // 修改：使用std::fabs
      if (node)
		  LOG(INFO) << "local_offset check falied [" << i << "]   " << std::fixed << std::setprecision(3) << local_offset[i] << "   " << local_offset[i - 1];
      Geolib::Point robot_pt1(
          static_global_plan_[point_index_nearest].pose.position.x,
          static_global_plan_[point_index_nearest].pose.position.y,
          tf2::getYaw(static_global_plan_[point_index_nearest]
                          .pose.orientation));  // 修改：使用tf2::getYaw
      Geolib::Point robot_pt2 = robot_pt1.paralPoint(1.0);
      Geolib::Point robot_geo(vehicle_pose.position.x, vehicle_pose.position.y);
      double tmp_robot_dis = robot_pt1.distance(robot_geo);
      if (Geolib::lineSideOfPoint(robot_pt1, robot_pt2, robot_geo) == -1) {
        tmp_robot_dis *= -1.0;
      }
      if (node)
		  LOG(INFO) << "update offset " << std::fixed << std::setprecision(3) << tmp_robot_dis;

      for (size_t j = 0; j < local_offset.size(); j++) {  // 修改：使用size_t
        local_offset[j] = tmp_robot_dis;
        Geolib::Point pt2 = vehicle_move_point(
            static_global_plan_[j + point_index_nearest], local_offset[j]);
        global_plan_[j + point_index_nearest].pose.position.x = pt2.x;
        global_plan_[j + point_index_nearest].pose.position.y = pt2.y;
        local_plan[j].pose.position.x = pt2.x;
        local_plan[j].pose.position.y = pt2.y;
      }
      break;
    }
  }

  if (node) LOG(INFO) << "end111";

  local_offset_tmp = local_offset;
  bool isstart = false, isend = false;
  int local_obs_start = 0,
      local_obs_end =
          static_cast<int>(local_plan.size()) - 1;  // 修改：使用static_cast
  bool for_ward = true;
  if (direct_ == 2) {
    for_ward = false;
  }
  std::vector<geometry_msgs::msg::PoseStamped> check_path;  // 修改：消息类型
  for (size_t i = 0; i < local_plan.size(); i++) {          // 修改：使用size_t
    check_path.push_back(local_plan[i]);
    geometry_msgs::msg::Pose poset = local_plan[i].pose;  // 修改：消息类型

    // 修改：使用tf2进行坐标变换
    tf2::Transform current_pose_tf;
    tf2::fromMsg(current_pose_, current_pose_tf);

    tf2::Transform hermite_pose;
    tf2::fromMsg(poset, hermite_pose);

    hermite_pose = current_pose_tf.inverse() * hermite_pose;
    tf2::toMsg(hermite_pose, check_path[i].pose);
  }
  int obs_index =
      cv_getPointObs(check_path, chassis_left_width_, chassis_right_width_,
                     chassis_length_, chassis_baselink2back_);

  if (obs_index != -1) {
    if (node)
		LOG(INFO) << "[searchObstacleInGlobalPath] 检测到障碍物: obs_index=" << obs_index;

    isstart = true;
    local_obs_start = obs_index;
    obstacle_index_ = obs_index + point_index_nearest;
    obstacle_distance_ = std::hypot(  // 修改：使用std::hypot
        local_plan[obs_index].pose.position.x - local_plan[0].pose.position.x,
        local_plan[obs_index].pose.position.y - local_plan[0].pose.position.y);
  }

  if (!isstart) {
    std::vector<geometry_msgs::msg::PoseStamped> back_path;  // 修改：消息类型
    int back_res = creatBackLine(local_static_plan, local_offset, back_path);
    if (back_res == 0) {
      //
    } else if (back_res == 1) {
      std::vector<geometry_msgs::msg::PoseStamped> ahead_point,
          left_point;  // 修改：消息类型

      for (int i = 0; i < point_index_nearest; i++) {
        ahead_point.push_back(global_plan_[i]);
      }
      for (size_t i =
               point_index_nearest + back_path.size();  // 修改：使用size_t
           i < global_plan_.size(); i++) {
        left_point.push_back(global_plan_[i]);
      }

      global_plan_.clear();
      for (size_t i = 0; i < ahead_point.size(); i++) {  // 修改：使用size_t
        global_plan_.push_back(ahead_point[i]);
      }
      for (size_t i = 0; i < back_path.size(); i++) {  // 修改：使用size_t
        global_plan_.push_back(back_path[i]);
      }
      for (size_t i = 0; i < left_point.size(); i++) {  // 修改：使用size_t
        global_plan_.push_back(left_point[i]);
      }
      nav_msgs::msg::Path gui_path2;                      // 修改：消息类型
      gui_path2.header.frame_id = "map";                  // 修改：去掉斜杠
      for (size_t i = 0; i < global_plan_.size(); i++) {  // 修改：使用size_t
        gui_path2.poses.push_back(global_plan_[i]);
      }
      if (global_plan_pub_) {  // 检查发布器
        global_plan_pub_->publish(gui_path2);
      }
      if (node)
		  LOG(INFO) << "creat back line";
    } else {
      obstacle_index_ = static_cast<int>(local_plan.size()) - 1 +
                        point_index_nearest;  // 修改：使用static_cast
      obstacle_distance_ =
          std::hypot(local_plan[local_plan.size() - 1]
                             .pose.position.x -  // 修改：使用std::hypot
                         local_plan[0].pose.position.x,
                     local_plan[local_plan.size() - 1].pose.position.y -
                         local_plan[0].pose.position.y);

      if (node)
		  LOG(INFO) << "can not back to goal";
      error_code_ = 0;
      return 1;
    }

    double near_dis = DBL_MAX;
    for (unsigned int i = point_index_nearest; i < point_index_nearest + 200;
         i++) {
      if (i >= global_path_size_) break;
      double dx = global_plan_[i].pose.position.x - current_pose_.position.x;
      double dy = global_plan_[i].pose.position.y - current_pose_.position.y;
      double distance = std::sqrt(dx * dx + dy * dy);  // 修改：使用std::sqrt
      if (near_dis > distance) {
        near_dis = distance;
      }
    }

    findObstacle = -1;
    checkAvoid(local_offset);
    getTurnLightAvoid(local_offset);
    return 0;
  }

  if (obstype_ == 0 || obstype_ == 2) {
    if (node)
		LOG(INFO) << "stop mode";
    error_code_ = 0;
    return 1;
  }

  if (zero_lane_index < local_obs_start) {
    if (node)
		LOG(INFO) << "obs in no lane point";
    error_code_ = 0;
    return 1;
  }

  if (left_lane_num_ == 0 && right_lane_num_ == 0) {
    if (node) LOG(INFO) << "no lane";
    error_code_ = 0;
    return 1;
  }

  if (local_obs_end - local_obs_start < 5) {
    local_obs_start -= 5;
    if (local_obs_start < 0) local_obs_start = 0;
    local_obs_end += 5;
    if (local_obs_end >
        (static_cast<int>(local_plan.size()) - 1))  // 修改：使用static_cast
      local_obs_end = static_cast<int>(local_plan.size()) - 1;
  }

  if (node)
	  LOG(INFO) << "before change lane ";

  int front_index =
      static_cast<int>(path_dis_front_ / 0.05);  // 修改：使用static_cast
  local_obs_start -= front_index;
  if (local_obs_start < 0) local_obs_start = 0;

  if (node)
	  LOG(INFO) << "obs:  start  " << local_obs_start << "  end " << local_obs_end;

  if (local_obs_start < 10) {
    if (node)
		LOG(INFO) << "obs close to robot";

    std::vector<geometry_msgs::msg::PoseStamped> back_path;  // 修改：消息类型
    int offsetcheck = 0;

    obs_close_time_++;
    if (node)
		LOG(INFO) << "obs close to robot " << obs_close_time_;

    if (obs_close_time_ >= 10) {
      obs_close_time_ = 0;
      for (double fix_offset = -0.2; fix_offset <= 0.2; fix_offset += 0.05) {
        double d_fix_offset = fix_offset / 40;
        std::vector<geometry_msgs::msg::PoseStamped>
            check_path;  // 修改：消息类型
        std::vector<double> tmp_offset = local_offset;
        for (int i = 0; i < 40; i++) {
          if (i >= static_cast<int>(local_static_plan.size()) - 1)
            break;  // 修改：使用static_cast
          tmp_offset[i] += (40 - i) * d_fix_offset;
        }
        for (size_t i = 0; i < local_static_plan.size();
             i++) {  // 修改：使用size_t
          Geolib::Point pt2 = vehicle_move_point(
              static_global_plan_[i + point_index_nearest], tmp_offset[i]);
          check_path.push_back(local_plan[i]);
          geometry_msgs::msg::Pose poset =
              local_plan[i].pose;  // 修改：消息类型
          poset.position.x = pt2.x;
          poset.position.y = pt2.y;

          // 修改：使用tf2进行坐标变换
          tf2::Transform current_pose_tf;
          tf2::fromMsg(current_pose_, current_pose_tf);

          tf2::Transform hermite_pose;
          tf2::fromMsg(poset, hermite_pose);

          hermite_pose = current_pose_tf.inverse() * hermite_pose;
          tf2::toMsg(hermite_pose, check_path[i].pose);
        }
        int obs_index = cv_getPointObs(check_path, chassis_left_width_,
                                       chassis_right_width_, chassis_length_,
                                       chassis_baselink2back_);
        if (node)
			LOG(INFO) << "fix_offset: " << std::fixed << std::setprecision(3) << fix_offset << "  obs: " << obs_index;

        if (obs_index == -1) {
          local_offset = tmp_offset;
          for (size_t i = 0; i < local_offset.size();
               i++) {  // 修改：使用size_t
            Geolib::Point pt2 = vehicle_move_point(
                static_global_plan_[i + point_index_nearest], local_offset[i]);
            global_plan_[i + point_index_nearest].pose.position.x = pt2.x;
            global_plan_[i + point_index_nearest].pose.position.y = pt2.y;
            local_plan[i].pose.position.x = pt2.x;
            local_plan[i].pose.position.y = pt2.y;
          }
          nav_msgs::msg::Path gui_path2;      // 修改：消息类型
          gui_path2.header.frame_id = "map";  // 修改：去掉斜杠
          for (size_t i = 0; i < global_plan_.size();
               i++) {  // 修改：使用size_t
            gui_path2.poses.push_back(global_plan_[i]);
          }
          if (global_plan_pub_) {  // 检查发布器
            global_plan_pub_->publish(gui_path2);
          }
          if (node)
			  LOG(INFO) << "creat fix line";

          obstacle_index_ = 0;
          obstacle_distance_ = -1;
          findObstacle = -1;
          checkAvoid(local_offset);
          getTurnLightAvoid(local_offset);
          return 0;
        }
      }
    }
    error_code_ = 0;
    return 1;
  }

  int change_lane_end_index = global_path_size_;
  for (int i = point_index_nearest; i < static_cast<int>(global_path_size_);
       i++) {  // 修改：使用static_cast
    if (!llanenum_[i] && !rlanenum_[i]) {
      change_lane_end_index = i;
      break;
    }
  }

  int obs_dis_index =
      (change_lane_end_index - point_index_nearest - local_obs_start -
       static_cast<int>((chassis_length_ - chassis_baselink2back_) /
                        path_resolution_));  // 修改：使用static_cast

  if (node)
	  LOG(INFO) << "[" << obs_dis_index << "  " << static_cast<int>(obs_dis_threshold_ * 0.1 / path_resolution_) << "]";

  if (node)
	  LOG(INFO) << "[" << change_lane_end_index << "  " << point_index_nearest << "  " << local_obs_start << "  " << static_cast<int>((chassis_length_ - chassis_baselink2back_) / path_resolution_) << "]";

  if (obs_dis_index <
      static_cast<int>(obs_dis_threshold_ * 0.1 /
                       path_resolution_)) {  // 修改：使用static_cast
	  if (node)
		  LOG(INFO) << "obs_dis_index  " << obs_dis_index << "  /   " << static_cast<int>(obs_dis_threshold_ * 0.1 / path_resolution_);
	  if (node)
		  LOG(INFO) << "change_lane_end_index  " << change_lane_end_index << "  point_index_nearest  " << point_index_nearest << " local_obs_start  " << local_obs_start << "  chassis  " << static_cast<int>((chassis_length_ - chassis_baselink2back_) / path_resolution_);

    change_lane_failed_time_++;
    if (node)
		LOG(INFO) << "end obs failed " << change_lane_failed_time_;

    if (change_lane_failed_time_ >= 10) {
      change_lane_failed_time_ = 0;
      Geolib::Point robot_pt1(
          static_global_plan_[point_index_nearest].pose.position.x,
          static_global_plan_[point_index_nearest].pose.position.y,
          tf2::getYaw(static_global_plan_[point_index_nearest]
                          .pose.orientation));  // 修改：使用tf2::getYaw
      Geolib::Point robot_pt2 = robot_pt1.paralPoint(1.0);
      Geolib::Point robot_geo(vehicle_pose.position.x, vehicle_pose.position.y);
      double tmp_robot_dis = robot_pt1.distance(robot_geo);
      if (Geolib::lineSideOfPoint(robot_pt1, robot_pt2, robot_geo) == -1) {
        tmp_robot_dis *= -1.0;
      }
      if (node)
		  LOG(INFO) << "end obs failed refresh global plan   " << std::fixed << std::setprecision(3) << tmp_robot_dis;
      for (size_t i = 0; i < local_offset.size(); i++) {  // 修改：使用size_t
        local_offset[i] = tmp_robot_dis;
        Geolib::Point pt2 = vehicle_move_point(
            static_global_plan_[i + point_index_nearest], local_offset[i]);
        global_plan_[i + point_index_nearest].pose.position.x = pt2.x;
        global_plan_[i + point_index_nearest].pose.position.y = pt2.y;
        global_plan_[i + point_index_nearest].pose.orientation =
            static_global_plan_[i + point_index_nearest].pose.orientation;
        local_plan[i].pose.position.x = pt2.x;
        local_plan[i].pose.position.y = pt2.y;
        local_plan[i].pose.orientation =
            static_global_plan_[i + point_index_nearest].pose.orientation;
      }
    }

    checkAvoid(local_offset);
    getTurnLightAvoid(local_offset);
    error_code_ = 0;
    return 1;
  }

  rclcpp::Time current_time =
      (node) ? node->now() : makeZeroTime(node);  // 修改：使用node->now()
  if ((current_time - last_sleep_time_).seconds() >
      1.0) {  // 修改：使用seconds()
    need_time_delay_ = true;
    start_delay_time_ = current_time;
    if (node)
		LOG(INFO) << "ready time delay   " << std::fixed << std::setprecision(3) << change_lane_delay_time_;
  }

  if (need_time_delay_ &&
      (current_time - start_delay_time_).seconds() <  // 修改：使用seconds()
          change_lane_delay_time_) {
    if (node)
		LOG(INFO) << "time delay ,return true";
    last_sleep_time_ = current_time;
    return 2;
  } else {
    if (node)
		LOG(INFO) << "close time delay";
    need_time_delay_ = false;
  }

  if (node)
	  LOG(INFO) << "ready change lane ";

  offset_dis_ = local_offset[0];
  if (node)
	  LOG(INFO) << "offset_dis_ " << std::fixed << std::setprecision(3) << offset_dis_;
  if (node)
	  LOG(INFO) << "obs:  start  " << local_obs_start << "  end " << local_obs_end;
  if (node)
	  LOG(INFO) << "obs:  start  " << local_plan.size() << "  end " << local_static_plan.size();

  if (node)
	  LOG(INFO) << "offset_dis_  " << std::fixed << std::setprecision(2) << offset_dis_;
  if (node)
	  LOG(INFO) << "obs:  start " << local_obs_start << "  end  " << local_obs_end;
  if (node)
	  LOG(INFO) << "size:  local " << local_plan.size() << "  static  " << local_static_plan.size();

  int base_keep_dis = 0;
  int keep_index =
      base_keep_dis +
      static_cast<int>(std::fabs(lane_keep_dis_ - path_dis_threshold_ * 0.1) /
                       0.05);  // 修改：使用static_cast和std::fabs
  int append_index = static_cast<int>(5 / 0.05);  // 修改：使用static_cast

  double left_bound = 0.5 * lane_width_ + left_lane_num_ * lane_width_;
  double right_bound = -0.5 * lane_width_ - right_lane_num_ * lane_width_;
  double all_width = (left_lane_num_ + right_lane_num_ + 1) * lane_width_;

  bool find_path = false;
  std::vector<geometry_msgs::msg::PoseStamped> best_path;  // 修改：消息类型
  std::vector<geometry_msgs::msg::PoseStamped>
      best_path_safe;                                          // 修改：消息类型
  std::vector<geometry_msgs::msg::PoseStamped> best_path_tmp;  // 修改：消息类型
  int lane_start_index = point_index_nearest;
  int lane_end_index = local_obs_end;
  if (simple_change_lane_)  // simple change lane mode
  {
    auto node = node_;  // 修改：获取节点指针

    double index_double = offset_dis_ / lane_width_;
    if (index_double < 0)
      index_double -= 0.5;
    else
      index_double += 0.5;
    int current_lane = static_cast<int>(index_double);  // 修改：使用static_cast

    double max_v_length =
        0.05 * std::tan(max_change_angle_ * M_PI / 180);  // 修改：使用std::tan
    double min_v_length = 0.05 * std::tan(min_change_angle_ * M_PI / 180);

    double d_length = (max_v_length - min_v_length) * 0.2 - 0.001;

    if (node)
		LOG(INFO) << "bound:  " << std::fixed << std::setprecision(2) << left_bound << "  " << right_bound << "   max_v_length: " << std::setprecision(4) << max_v_length << "  min_v_length: " << min_v_length;

    int offset_flag = 0;  // 负值
    double lane_offset = offset_dis_;

    for (int i = 0; i < (left_lane_num_ + right_lane_num_ + 2); i++) {
      int tmp_index = current_lane + i;
      double tmp_offset = tmp_index * lane_width_;
      if (node)
		  LOG(INFO) << "tmp_offset1111:  " << std::fixed << std::setprecision(2) << tmp_offset;

      Geolib::Point p1, p2, p3, p4, p5, p6;
      if (tmp_index >= -right_lane_num_ && tmp_index <= left_lane_num_)  // 左移
      {
        local_offset = local_offset_tmp;
        std::vector<Geolib::Point> line_points;

        p1.x = local_plan[0].pose.position.x;
        p1.y = local_plan[0].pose.position.y;
        line_points.push_back(p1);

        for (double dd_dis = min_v_length; dd_dis <= max_v_length;
             dd_dis += d_length) {
          local_offset = local_offset_tmp;
          std::vector<double> v_tmp1 = local_offset;
          std::vector<double> v_tmp2 = local_offset;
          bool tmp1_ok = false, tmp2_ok = false;
          int start1_index = 0, start2_index = 0, start3_index = 0;

          for (int ii = local_obs_start, k = 0; ii > 0; ii--, k++) {
            double smooth_offset =
                tmp_offset -
                dd_dis * static_cast<double>(k);  // 修改：使用static_cast
            if (std::fabs(smooth_offset - local_offset[ii]) <=
                0.1)  // 修改：使用std::fabs
            {
              start1_index = ii;
              tmp1_ok = true;
              break;
            }
            v_tmp1[ii] = smooth_offset;
          }

          for (int ii = local_obs_start, k = 0; ii > 0; ii--, k++) {
            double smooth_offset = tmp_offset + dd_dis * static_cast<double>(k);
            if (std::fabs(smooth_offset - local_offset[ii]) <= 0.1) {
              start2_index = ii;
              tmp2_ok = true;
              break;
            }
            v_tmp2[ii] = smooth_offset;
          }

          if (tmp1_ok) {
            local_offset = v_tmp1;
            start3_index = start1_index;
          }
          if (tmp2_ok) {
            local_offset = v_tmp2;
            start3_index = start2_index;
          }

          for (size_t ii = local_obs_start; ii < local_plan.size();
               ii++) {  // 修改：使用size_t
            local_offset[ii] = mergedis(local_offset[ii], tmp_offset);
          }

          // 检测后方来车
          bool is_check_back_car = false;
          local_offset_back = local_offset;
          for (int lane_i = 1; lane_i <= i; lane_i++) {
            int tmp_index_back = current_lane + lane_i;
            double tmp_offset_back = tmp_index_back * lane_width_;
            if (tmp_index_back >= -right_lane_num_ &&
                tmp_index_back <= left_lane_num_) {
              for (size_t ii = 0; ii < local_offset_back.size();
                   ii++) {  // 修改：使用size_t
                local_offset_back[ii] = tmp_offset_back;
              }

              std::vector<geometry_msgs::msg::PoseStamped>
                  best_path_tmp;  // 修改：消息类型

              if (!check_line_ok(
                      local_static_plan, local_offset_back, best_path_tmp, 0,
                      static_cast<int>(
                          local_plan.size()))) {  // 修改：使用static_cast
                if (node)
					LOG(INFO) << "is_check_back_car true  " << std::fixed << std::setprecision(2) << tmp_offset_back;

                is_check_back_car = true;
                nav_msgs::msg::Path path_msg1;  // 修改：消息类型
                path_msg1.poses = best_path_tmp;
                path_msg1.header.frame_id = "map";  // 修改：去掉斜杠

                if (best_path_tmp_pub1_) {  // 检查发布器
                  best_path_tmp_pub1_->publish(
                      path_msg1);  // 修改：使用->操作符
                }
                break;
              } else {
                nav_msgs::msg::Path path_msg2;  // 修改：消息类型
                path_msg2.poses = best_path_tmp;
                path_msg2.header.frame_id = "map";

                if (best_path_tmp_pub2_) {  // 检查发布器
                  best_path_tmp_pub2_->publish(path_msg2);
                }
              }
            }
          }

          // 后方来车检测完成
          if (!is_check_back_car &&
              checkAvoidanceConnection(local_static_plan, local_offset_tmp,
                            tmp_offset, start3_index, local_obs_start,
                            local_offset, best_path)) {  // 修改：使用static_cast
            Geolib::Point pttt = vehicle_move_point(
                local_static_plan[local_obs_start], tmp_offset);
            Geolib::Point pttt2 = vehicle_move_point(
                local_static_plan[local_obs_end], tmp_offset);

            if (node)
				LOG(INFO) << "line:  " << std::fixed << std::setprecision(2) << pttt.x << " " << pttt.y << "    " << pttt2.x << " " << pttt2.y;

            find_path = true;
            if (node)
				LOG(INFO) << "1offset left: " << std::fixed << std::setprecision(2) << tmp_offset << "  ";

            lane_offset = tmp_offset;
            local_offset_tmp = local_offset;
            offset_flag = 1;
            break;
          }
        }
      }

      if (find_path) break;

      tmp_index = current_lane - i;
      tmp_offset = tmp_index * lane_width_;
      if (node)
		  LOG(INFO) << "tmp_offset2222: " << std::fixed << std::setprecision(2) << tmp_offset;

      if (tmp_index >= -right_lane_num_ && tmp_index <= left_lane_num_)  // 右移
      {
        local_offset = local_offset_tmp;
        std::vector<Geolib::Point> line_points;

        p1.x = local_plan[0].pose.position.x;
        p1.y = local_plan[0].pose.position.y;
        line_points.push_back(p1);

        for (double dd_dis = min_v_length; dd_dis <= max_v_length;
             dd_dis += d_length) {
          local_offset = local_offset_tmp;
          std::vector<double> v_tmp1 = local_offset;
          std::vector<double> v_tmp2 = local_offset;
          bool tmp1_ok = false, tmp2_ok = false;
          int start1_index = 0, start2_index = 0, start3_index = 0;

          for (int ii = local_obs_start, k = 0; ii > 0; ii--, k++) {
            double smooth_offset = tmp_offset - dd_dis * static_cast<double>(k);
            if (std::fabs(smooth_offset - local_offset[ii]) <= 0.1) {
              start1_index = ii;
              tmp1_ok = true;
              break;
            }
            v_tmp1[ii] = smooth_offset;
          }

          for (int ii = local_obs_start, k = 0; ii > 0; ii--, k++) {
            double smooth_offset = tmp_offset + dd_dis * static_cast<double>(k);
            if (std::fabs(smooth_offset - local_offset[ii]) <= 0.1) {
              start2_index = ii;
              tmp2_ok = true;
              break;
            }
            v_tmp2[ii] = smooth_offset;
          }

          if (tmp1_ok) {
            local_offset = v_tmp1;
            start3_index = start1_index;
          }
          if (tmp2_ok) {
            local_offset = v_tmp2;
            start3_index = start2_index;
          }

          for (size_t ii = local_obs_start; ii < local_plan.size();
               ii++) {  // 修改：使用size_t
            local_offset[ii] = mergedis(local_offset[ii], tmp_offset);
          }

          // 检测后方来车
          bool is_check_back_car = false;
          local_offset_back = local_offset;
          for (int lane_i = 1; lane_i <= i; lane_i++) {
            int tmp_index_back = current_lane - lane_i;
            double tmp_offset_back = tmp_index_back * lane_width_;
            if (tmp_index_back >= -right_lane_num_ &&
                tmp_index_back <= left_lane_num_) {
              for (size_t ii = 0; ii < local_offset_back.size();
                   ii++) {  // 修改：使用size_t
                local_offset_back[ii] = tmp_offset_back;
              }

              std::vector<geometry_msgs::msg::PoseStamped>
                  best_path_tmp;  // 修改：消息类型

              if (!check_line_ok(
                      local_static_plan, local_offset_back, best_path_tmp, 0,
                      static_cast<int>(
                          local_plan.size()))) {  // 修改：使用static_cast
                if (node)
					LOG(INFO) << "is_check_back_car true  " << std::fixed << std::setprecision(2) << tmp_offset_back;

                is_check_back_car = true;
                nav_msgs::msg::Path path_msg1;  // 修改：消息类型
                path_msg1.poses = best_path_tmp;
                path_msg1.header.frame_id = "map";

                if (best_path_tmp_pub1_) {  // 检查发布器
                  best_path_tmp_pub1_->publish(path_msg1);
                }
                break;
              } else {
                nav_msgs::msg::Path path_msg2;  // 修改：消息类型
                path_msg2.poses = best_path_tmp;
                path_msg2.header.frame_id = "map";

                if (best_path_tmp_pub2_) {  // 检查发布器
                  best_path_tmp_pub2_->publish(path_msg2);
                }
              }
            }
          }

          // 后方来车检测完成
          if (!is_check_back_car &&
              checkAvoidanceConnection(local_static_plan, local_offset_tmp,
                            tmp_offset, start3_index, local_obs_start,
                            local_offset, best_path)) {  // 修改：使用static_cast
            Geolib::Point pttt = vehicle_move_point(
                local_static_plan[local_obs_start], tmp_offset);
            Geolib::Point pttt2 = vehicle_move_point(
                local_static_plan[local_obs_end], tmp_offset);

            if (node)
				LOG(INFO) << "line:  " << std::fixed << std::setprecision(2) << pttt.x << " " << pttt.y << "    " << pttt2.x << " " << pttt2.y;

            find_path = true;
            if (node)
				LOG(INFO) << "1offset right: " << std::fixed << std::setprecision(2) << tmp_offset << "  ";

            lane_offset = tmp_offset;
            local_offset_tmp = local_offset;
            offset_flag = -1;
            break;
          }
        }
      }
      if (find_path) break;
    }
  } else {
    auto node = node_;  // 修改：获取节点指针

    double max_v_length =
        0.05 * std::tan(max_change_angle_ * M_PI / 180);  // 修改：使用std::tan
    double min_v_length = 0.05 * std::tan(min_change_angle_ * M_PI / 180);

    double d_length = (max_v_length - min_v_length) * 0.2 - 0.001;

    if (node)
		LOG(INFO) << "bound:  " << std::fixed << std::setprecision(2) << left_bound << "  " << right_bound << "   max_v_length: " << std::setprecision(4) << max_v_length << "  min_v_length: " << min_v_length;

    int offset_flag = 0;  // 负值
    double lane_offset = offset_dis_;

    for (double d_off = 0.0; d_off < all_width; d_off += 0.3) {
      double tmp_offset = offset_dis_ + d_off;
      if (node)
		  LOG(INFO) << "tmp_offset1111: " << std::fixed << std::setprecision(2) << tmp_offset;

      double min_angle =
          std::atan2(d_off, static_cast<double>(local_obs_start + 1) *
                                0.05);  // 修改：使用std::atan2
      if (min_angle > max_change_angle_ * M_PI / 180) {
        if (node)
			LOG(INFO) << "min_angle:  " << std::fixed << std::setprecision(2) << min_angle << "  max_change_angle: " << (max_change_angle_ * M_PI / 180);
        break;
      }

      Geolib::Point p1, p2, p3, p4, p5, p6;
      if (tmp_offset > right_bound && tmp_offset < left_bound)  // 左移
      {
        if (node)
			LOG(INFO) << "check offset1:    " << std::fixed << std::setprecision(3) << tmp_offset;

        local_offset = local_offset_tmp;
        std::vector<Geolib::Point> line_points;

        p1.x = local_plan[0].pose.position.x;
        p1.y = local_plan[0].pose.position.y;
        line_points.push_back(p1);

        for (double dd_dis = min_v_length; dd_dis <= max_v_length;
             dd_dis += d_length) {
          local_offset = local_offset_tmp;
          std::vector<double> v_tmp1 = local_offset;
          std::vector<double> v_tmp2 = local_offset;
          bool tmp1_ok = false, tmp2_ok = false;
          int start1_index = 0, start2_index = 0, start3_index = 0;

          for (int i = local_obs_start, k = 0; i > 0; i--, k++) {
            double smooth_offset = tmp_offset - dd_dis * static_cast<double>(k);
            if (std::fabs(smooth_offset - local_offset[i]) <= 0.1) {
              start1_index = i;
              tmp1_ok = true;
              break;
            }
            v_tmp1[i] = smooth_offset;
          }

          for (int i = local_obs_start, k = 0; i > 0; i--, k++) {
            double smooth_offset = tmp_offset + dd_dis * static_cast<double>(k);
            if (std::fabs(smooth_offset - local_offset[i]) <= 0.1) {
              start2_index = i;
              tmp2_ok = true;
              break;
            }
            v_tmp2[i] = smooth_offset;
          }

          if (tmp1_ok) {
            local_offset = v_tmp1;
            start3_index = start1_index;
          }
          if (tmp2_ok) {
            local_offset = v_tmp2;
            start3_index = start2_index;
          }
		  if (!tmp1_ok && !tmp2_ok)
		  {
			  LOG(INFO) << "both tmp1 and tmp2 failed";
			  continue;
		  }

          for (size_t i = local_obs_start; i < local_plan.size();
               i++) {  // 修改：使用size_t
            local_offset[i] = mergedis(local_offset[i], tmp_offset);
          }

          if (checkAvoidanceConnection(local_static_plan, local_offset_tmp,
                            tmp_offset, start3_index, local_obs_start,
                            local_offset, best_path)) {  // 修改：使用static_cast
            Geolib::Point pttt = vehicle_move_point(
                local_static_plan[local_obs_start], tmp_offset);
            Geolib::Point pttt2 = vehicle_move_point(
                local_static_plan[local_obs_end], tmp_offset);

            if (node)
				LOG(INFO) << "line:  " << std::fixed << std::setprecision(2) << pttt.x << " " << pttt.y << "    " << pttt2.x << " " << pttt2.y;

            find_path = true;
            if (node)
				LOG(INFO) << "offset left: " << std::fixed << std::setprecision(2) << tmp_offset << "  ";

            lane_offset = tmp_offset;
            local_offset_tmp = local_offset;
            offset_flag = 1;
            break;
          }
        }
      }

      if (find_path) break;

      if (d_off < 0.00001) continue;
      tmp_offset = offset_dis_ - d_off;
      if (node)
		  LOG(INFO) << "tmp_offset2222: " << std::fixed << std::setprecision(2) << tmp_offset;

      if (tmp_offset > right_bound && tmp_offset < left_bound)  // 右移
      {
        if (node)
			LOG(INFO) << "check offset2:    " << std::fixed << std::setprecision(3) << tmp_offset;

        local_offset = local_offset_tmp;
        std::vector<Geolib::Point> line_points;

        p1.x = local_plan[0].pose.position.x;
        p1.y = local_plan[0].pose.position.y;
        line_points.push_back(p1);

        for (double dd_dis = min_v_length; dd_dis <= max_v_length;
             dd_dis += d_length) {
          local_offset = local_offset_tmp;
          std::vector<double> v_tmp1 = local_offset;
          std::vector<double> v_tmp2 = local_offset;
          bool tmp1_ok = false, tmp2_ok = false;
          int start1_index = 0, start2_index = 0, start3_index = 0;

          for (int i = local_obs_start, k = 0; i > 0; i--, k++) {
            double smooth_offset = tmp_offset - dd_dis * static_cast<double>(k);
            if (std::fabs(smooth_offset - local_offset[i]) <= 0.1) {
              start1_index = i;
              tmp1_ok = true;
              break;
            }
            v_tmp1[i] = smooth_offset;
          }

          for (int i = local_obs_start, k = 0; i > 0; i--, k++) {
            double smooth_offset = tmp_offset + dd_dis * static_cast<double>(k);
            if (std::fabs(smooth_offset - local_offset[i]) <= 0.1) {
              start2_index = i;
              tmp2_ok = true;
              break;
            }
            v_tmp2[i] = smooth_offset;
          }

          if (tmp1_ok) {
            local_offset = v_tmp1;
            start3_index = start1_index;
          }
          if (tmp2_ok) {
            local_offset = v_tmp2;
            start3_index = start2_index;
          }
		  if (!tmp1_ok && !tmp2_ok)
		  {
			  LOG(INFO) << "both tmp1 and tmp2 failed";
			  continue;
		  }

          for (size_t i = local_obs_start; i < local_plan.size();
               i++) {  // 修改：使用size_t
            local_offset[i] = mergedis(local_offset[i], tmp_offset);
          }

          if (checkAvoidanceConnection(local_static_plan, local_offset_tmp,
                            tmp_offset, start3_index, local_obs_start,
                            local_offset, best_path)) {  // 修改：使用static_cast
            Geolib::Point pttt = vehicle_move_point(
                local_static_plan[local_obs_start], tmp_offset);
            Geolib::Point pttt2 = vehicle_move_point(
                local_static_plan[local_obs_end], tmp_offset);

            if (node)
				LOG(INFO) << "line:  " << std::fixed << std::setprecision(2) << pttt.x << " " << pttt.y << "    " << pttt2.x << " " << pttt2.y;

            find_path = true;
            if (node)
				LOG(INFO) << "offset right: " << std::fixed << std::setprecision(2) << tmp_offset << "  ";

            lane_offset = tmp_offset;
            local_offset_tmp = local_offset;
            offset_flag = -1;
            break;
          }
        }
      }
      if (find_path) break;
    }
  }
  checkAvoid(local_offset);
  getTurnLightAvoid(local_offset);

  if (!find_path) {
    change_lane_failed_time_++;
    if (node)
		LOG(INFO) << "not find_path " << change_lane_failed_time_;
    if (change_lane_failed_time_ >= 10) {
      change_lane_failed_time_ = 0;
      Geolib::Point robot_pt1(
          static_global_plan_[point_index_nearest].pose.position.x,
          static_global_plan_[point_index_nearest].pose.position.y,
          tf2::getYaw(static_global_plan_[point_index_nearest]
                          .pose.orientation));  // 修改：使用tf2::getYaw
      Geolib::Point robot_pt2 = robot_pt1.paralPoint(1.0);
      Geolib::Point robot_geo(vehicle_pose.position.x, vehicle_pose.position.y);
      double tmp_robot_dis = robot_pt1.distance(robot_geo);
      if (Geolib::lineSideOfPoint(robot_pt1, robot_pt2, robot_geo) == -1) {
        tmp_robot_dis *= -1.0;
      }
      if (node)
		  LOG(INFO) << "refresh global plan   " << std::fixed << std::setprecision(3) << tmp_robot_dis;
      for (size_t i = 0; i < local_offset.size(); i++) {  // 修改：使用size_t
        local_offset[i] = tmp_robot_dis;
        Geolib::Point pt2 = vehicle_move_point(
            static_global_plan_[i + point_index_nearest], local_offset[i]);
        global_plan_[i + point_index_nearest].pose.position.x = pt2.x;
        global_plan_[i + point_index_nearest].pose.position.y = pt2.y;
        global_plan_[i + point_index_nearest].pose.orientation =
            static_global_plan_[i + point_index_nearest].pose.orientation;
        local_plan[i].pose.position.x = pt2.x;
        local_plan[i].pose.position.y = pt2.y;
        local_plan[i].pose.orientation =
            static_global_plan_[i + point_index_nearest].pose.orientation;
      }
    }
    nav_msgs::msg::Path tmp_path;  // 修改：消息类型
    record_plan_2_bag(tmp_path);
    error_code_ = 0;
    return 1;
  } else {
    change_lane_failed_time_ = 0;
  }

  double near_dis = DBL_MAX;
  for (unsigned int i = point_index_nearest; i < point_index_nearest + 200;
       i++) {
    if (i >= global_path_size_) break;
    double dx = global_plan_[i].pose.position.x - current_pose_.position.x;
    double dy = global_plan_[i].pose.position.y - current_pose_.position.y;
    double distance = std::sqrt(dx * dx + dy * dy);  // 修改：使用std::sqrt
    if (near_dis > distance) {
      near_dis = distance;
    }
  }

  if (near_dis > std::fabs(set_cte_stop - 0.1)) {  // 修改：使用std::fabs
    if (node)
		LOG(INFO) << "out of cte " << std::fixed << std::setprecision(3) << near_dis;
    Geolib::Point robot_pt1(
        static_global_plan_[point_index_nearest].pose.position.x,
        static_global_plan_[point_index_nearest].pose.position.y,
        tf2::getYaw(static_global_plan_[point_index_nearest]
                        .pose.orientation));  // 修改：使用tf2::getYaw
    Geolib::Point robot_pt2 = robot_pt1.paralPoint(1.0);
    Geolib::Point robot_geo(vehicle_pose.position.x, vehicle_pose.position.y);
    double tmp_robot_dis = robot_pt1.distance(robot_geo);
    if (Geolib::lineSideOfPoint(robot_pt1, robot_pt2, robot_geo) == -1) {
      tmp_robot_dis *= -1.0;
    }
    if (node)
		LOG(INFO) << "out of cte refresh global plan   " << std::fixed << std::setprecision(3) << tmp_robot_dis;
    for (size_t i = 0; i < local_offset.size(); i++) {  // 修改：使用size_t
      local_offset[i] = tmp_robot_dis;
      Geolib::Point pt2 = vehicle_move_point(
          static_global_plan_[i + point_index_nearest], local_offset[i]);
      global_plan_[i + point_index_nearest].pose.position.x = pt2.x;
      global_plan_[i + point_index_nearest].pose.position.y = pt2.y;
      global_plan_[i + point_index_nearest].pose.orientation =
          static_global_plan_[i + point_index_nearest].pose.orientation;
      local_plan[i].pose.position.x = pt2.x;
      local_plan[i].pose.position.y = pt2.y;
      local_plan[i].pose.orientation =
          static_global_plan_[i + point_index_nearest].pose.orientation;
    }
    return 0;
  }

  nav_msgs::msg::Path gui_path;                    // 修改：消息类型
  gui_path.header.frame_id = "map";                // 修改：去掉斜杠
  for (size_t i = 0; i < best_path.size(); i++) {  // 修改：使用size_t
    gui_path.poses.push_back(best_path[i]);
  }
  if (node)
	  LOG(INFO) << "update global path";
  if (global_plan_pub_) {               // 检查发布器
    global_plan_pub_->publish(gui_path);
  }

  std::vector<geometry_msgs::msg::PoseStamped> ahead_point,
      left_point;  // 修改：消息类型
  for (int i = 0; i < point_index_nearest; i++) {
    ahead_point.push_back(global_plan_[i]);
  }
  for (size_t i = point_index_nearest + best_path.size();  // 修改：使用size_t
       i < global_plan_.size(); i++) {
    left_point.push_back(global_plan_[i]);
  }
  global_plan_.clear();
  for (size_t i = 0; i < ahead_point.size(); i++) {  // 修改：使用size_t
    global_plan_.push_back(ahead_point[i]);
  }
  for (size_t i = 0; i < best_path.size(); i++) {  // 修改：使用size_t
    global_plan_.push_back(best_path[i]);
  }
  for (size_t i = 0; i < left_point.size(); i++) {  // 修改：使用size_t
    global_plan_.push_back(left_point[i]);
  }
  nav_msgs::msg::Path gui_path2;  // 修改：消息类型
  gui_path2.header.frame_id = "map";
  for (size_t i = 0; i < global_plan_.size(); i++) {  // 修改：使用size_t
    gui_path2.poses.push_back(global_plan_[i]);
  }
  if (global_plan_pub_) {  // 检查发布器
    global_plan_pub_->publish(gui_path2);
  }
  if (node)
	  LOG(INFO) << "[searchObstacleInGlobalPath] global_plan已发布";
  record_plan_2_bag(gui_path2);
  if (node)
	  LOG(INFO) << "[searchObstacleInGlobalPath] bag记录完成";

  return 0;
}

Geolib::Point LocalPathPlanner::global2map(const Geolib::Point& point) {
  // 这个函数是空的，保持原样
  Geolib::Point pointRet;
  return pointRet;
}

Geolib::Point LocalPathPlanner::map2global(const Geolib::Point& point) {
  // 这个函数是空的，保持原样
  Geolib::Point pointRet;
  return pointRet;
}

bool LocalPathPlanner::updatelocalmap(
    const pcl::PointCloud<pcl::PointXYZ>& obs_points) {
  auto node = node_;  // 修改：获取节点指针

  for (size_t i = 0; i < local_cost_map_.size(); i++) {  // 修改：使用size_t
    for (size_t j = 0; j < local_cost_map_[i].size();
         j++) {  // 修改：使用size_t
      local_cost_map_[i][j] = 254;
    }
  }

  int count = 0;
  for (size_t i = 0; i < obs_points.size(); i += 3) {  // 修改：使用size_t
    double tx = obs_points.points[i].x;
    double ty = obs_points.points[i].y;
    if (std::isnan(tx) || std::isnan(ty)) continue;
    if (tx > up_b_ || tx < down_b_) continue;
    if (ty > left_b_ || ty < right_b_) continue;
    int index_x =
        static_cast<int>((left_b_ - ty + 0.1) / 0.1);  // 修改：使用static_cast
    int index_y = static_cast<int>((tx - (down_b_ - 0.1)) / 0.1);

    if (local_cost_map_[index_y][index_x] == 0) {
      continue;
    }
    local_cost_map_[index_y][index_x] = 0;

    for (int xx = index_x - 50; xx <= index_x + 50; xx++) {
      if (xx < 0 || xx > 201) continue;
      for (int yy = index_y - 50; yy <= index_y + 50; yy++) {
        if (yy < 0 || yy > 351) continue;
        int new_dis =
            static_cast<int>(std::sqrt(  // 修改：使用static_cast和std::sqrt
                static_cast<double>(xx - index_x) *
                    static_cast<double>(xx - index_x) +
                static_cast<double>(yy - index_y) *
                    static_cast<double>(yy - index_y)));
        if (local_cost_map_[yy][xx] == 254) {
          local_cost_map_[yy][xx] = new_dis;
        } else {
          local_cost_map_[yy][xx] =
              std::min(new_dis,
                       static_cast<int>(
                           local_cost_map_[yy][xx]));  // 修改：使用static_cast
        }
      }
    }
    count++;
  }
  return true;
}

bool LocalPathPlanner::creatbeziercurve(
    int mode, geometry_msgs::msg::Pose endpose, int pointsize,
    std::vector<geometry_msgs::msg::PoseStamped>& path) {
  double bezier_factor = 0.5;

  // 获取起终点朝向
  double start_yaw = tf2::getYaw(current_pose_.orientation);
  double end_yaw = tf2::getYaw(endpose.orientation);

  Geolib::Point ps(current_pose_.position.x, current_pose_.position.y,
                   start_yaw);
  Geolib::Point pe(endpose.position.x, endpose.position.y, end_yaw);

  double dis = ps.distance(pe);
  if (dis < 0.1) {  // 距离太近，直接连接
	  LOG(WARNING) << "Start and end too close: " << std::fixed << std::setprecision(3) << dis << "m";
    return false;
  }

  std::vector<Geolib::Point> control_points;
  control_points.push_back(ps);

  if (mode == 1) {  // 3阶贝塞尔曲线（4个控制点）
    // 控制点1：沿起点方向
    control_points.emplace_back(ps.x + dis * bezier_factor * cos(start_yaw),
                                ps.y + dis * bezier_factor * sin(start_yaw),
                                start_yaw);

    // 控制点2：沿终点反方向
    control_points.emplace_back(pe.x - dis * bezier_factor * cos(end_yaw),
                                pe.y - dis * bezier_factor * sin(end_yaw),
                                end_yaw);

  } else {  // 4阶贝塞尔曲线（5个控制点）
    double factor1 = bezier_factor;
    double factor2 = std::min(1.0, bezier_factor * 1.5);

    // 控制点1
    control_points.emplace_back(ps.x + dis * factor1 * cos(start_yaw),
                                ps.y + dis * factor1 * sin(start_yaw),
                                start_yaw);

    // 控制点2
    control_points.emplace_back(ps.x + dis * factor2 * cos(start_yaw),
                                ps.y + dis * factor2 * sin(start_yaw),
                                start_yaw);

    // 控制点3
    control_points.emplace_back(pe.x - dis * bezier_factor * cos(end_yaw),
                                pe.y - dis * bezier_factor * sin(end_yaw),
                                end_yaw);
  }

  control_points.push_back(pe);

  // 创建贝塞尔曲线
  Geolib::GeoBezier bes(control_points);

  // 清除旧路径
  path.clear();
  path.reserve(pointsize + 1);

  // 改进的采样：避免浮点误差
  int actual_points = pointsize;
  double step = 1.0 / (actual_points - 1);

  for (int i = 0; i < actual_points; ++i) {
    double t = std::min(1.0, i * step);

    // 获取位置
    Geolib::Point point = bes.getPoint(t);

    // 获取切线方向（计算朝向）
    // 使用数值微分计算切线方向

    double dt = 0.001;

    double t1 = std::min(1.0, t + dt);

    double t2 = std::max(0.0, t - dt);

    Geolib::Point p1 = bes.getPoint(t1);

    Geolib::Point p2 = bes.getPoint(t2);

    double dx = p1.x - p2.x;

    double dy = p1.y - p2.y;

    double yaw = atan2(dy, dx);

    // 创建位姿
    geometry_msgs::msg::PoseStamped pose_stamped;
    pose_stamped.header.frame_id = "map";
    pose_stamped.header.stamp = node_->now();

    pose_stamped.pose.position.x = point.x;
    pose_stamped.pose.position.y = point.y;
    pose_stamped.pose.position.z = 0.0;

    // 设置朝向
    pose_stamped.pose.orientation =
        tf2::toMsg(tf2::Quaternion(tf2::Vector3(0, 0, 1), yaw));

    path.push_back(pose_stamped);
  }

  // 确保最后一个点精确到达终点
  if (!path.empty()) {
    auto& last_pose = path.back().pose;
    last_pose.position.x = pe.x;
    last_pose.position.y = pe.y;

    // 终点朝向精确匹配
    last_pose.orientation =
        tf2::toMsg(tf2::Quaternion(tf2::Vector3(0, 0, 1), end_yaw));
  }

  LOG(INFO) << "Generated bezier curve with " << path.size() << " points, distance: " << std::fixed << std::setprecision(3) << dis << "m";

  return true;
}

/**
 * @brief pathDecider 绕障决策函数
 * @param
 * @return true:绕障场景状态 false: 非绕障场景状态
 */

bool LocalPathPlanner::pathDecider() {
  auto node = node_;  // 修改：获取节点指针

  /* last_speed_set:上一帧下发的速度
     robot_real_speed_:当前底盘反馈的实际速度
     change_lane_check_speed_ : 配置参数(0.9m/s)
     obstype_ : 路网绕障属性(1:路网绕障)
  */

  // 生成绕障场景状态
  if ((std::fabs(std::fabs(last_speed_set) * 0.5 +
                 std::fabs(robot_real_speed_) * 0.5) <=  // 修改：使用std::fabs
       change_lane_check_speed_) &&
      (obstype_ == 1)) {
    return true;  // 绕障场景状态
  }

  return false;  // 非绕障场景状态
}

/**
 * @brief pathDecider 绕障决策规划函数
 * @param [in] vehicle_pose :当前位置
 * @param [out] is_bypass_status: 是否是绕障状态(true/false
 * )plan_speed:期望规划速度
 * @return int //0:正常规划 1:制动规划
 */

int LocalPathPlanner::pathDeciderAndPlanning(
    bool& is_bypass_status, bool& is_narrow_channel, double& plan_speed,
    const geometry_msgs::msg::Pose& vehicle_pose) {  // 修改：消息类型
  auto node = node_;                                 // 修改：获取节点指针

  // [REFACTOR] 规划层不再清零 error_code_，错误码由控制层 computeVelocityCommands 统一管理
  int plan_status = 0;  // 0:正常规划 1:制动规划
  // 对外障碍物信息只表示本规划周期的真实检测结果，禁止沿用旧值。
  obstacle_index_ = -1;
  obstacle_distance_ = -1.0;
  obstacle_static_global_type_ = 0;
  planning_hold_required_ = false;
  planning_hold_reason_ = PlanningHoldReason::NONE;
  is_bypass_status = pathDecider();

  if (node)
	  LOG(INFO) << "[pathDeciderAndPlanning] is_bypass=" << is_bypass_status << ", is_narrow=" << is_narrow_channel << ", obstype=" << obstype_ << ", last_speed=" << std::fixed << std::setprecision(3) << last_speed_set << ", real_speed=" << robot_real_speed_;

  if (is_bypass_status)  // 绕障场景
  {
    int obstacle_found = searchObstacleInPath(vehicle_pose);
    if (obstacle_found == kAvoidanceBlocked) {
      if (node)
		  LOG(WARNING) << "ERRORCODE027 [绕障受阻] searchObstacleInPath返回阻塞: replan_cnt=" << replan_failed_time_ << ", 独立触发规划保持";
      replan_failed_time_++;
      if (replan_failed_time_ > 100) replan_failed_time_ = 0;
      planning_hold_required_ = true;
      planning_hold_reason_ = PlanningHoldReason::OBSTACLE_BLOCKED;
      plan_speed = 0.0;
      plan_status = 1;
    } else if (obstacle_found == kAvoidancePathTooShort) {
      planning_hold_required_ = true;
      planning_hold_reason_ = PlanningHoldReason::PATH_TOO_SHORT;
      plan_speed = 0.0;
      plan_status = 1;
      if (node) {
        LOG(ERROR) << "ERRORCODE034 [绕障路径异常] 剩余路径不足，"
                   << "本周期安全制动但不设置risk，不上报虚假障碍";
      }
    } else {
      replan_failed_time_ = 0;
      obstacle_static_global_type_ = searchObstacleInGlobalPath();
      if (obstacle_static_global_type_ <= 0)  // no obstacle
      {
        if (is_avoid_ == 1) {
          // get global_plan
          plan_speed = 0.5;  // 绕障规划速度(默认值)
          plan_status = 0;   // 正常规划
        } else {
          is_bypass_status = false;  // 切换成一般模式
          plan_status = 0;           // 正常规划
        }
      } else  // has obstacle
      {
        plan_speed = 0.0;
        plan_status = 1;  // 制动
      }
    }
  } else  // 非绕障场景
  {
    if (is_avoid_ && dynamic_allow_new_avoidance_path_) {
      is_avoid_ = false;
    }

    double left_width = chassis_left_width_;
    double right_width = chassis_right_width_;
    double chassis_length = chassis_length_;

    if (node) {
		LOG(INFO) << "chassis_left_width: " << std::fixed << std::setprecision(3) << chassis_left_width_ << " chassis_right_width:" << chassis_right_width_;

		LOG(INFO) << "is_narrow_channel: " << is_narrow_channel;
    }

    if (is_narrow_channel) {  //
      left_width = 0.5 * chassis_width_min_;
      right_width = 0.5 * chassis_width_min_;
      if (node)
		  LOG(INFO) << "narrow_left_width: " << std::fixed << std::setprecision(3) << left_width << " narrow_right_width:" << right_width;
    }

    obstacle_static_global_type_ =
        searchObstacleInGlobalPath(left_width, right_width, chassis_length);
    if (obstacle_static_global_type_ <= 0) {
      plan_status = 0;  // 正常规划
      plan_speed = 1.0;
    } else {
      plan_status = 1;   // 制动规划
      plan_speed = 0.0;  //
    }
  }

  if (node)
	  LOG(INFO) << "[pathDeciderAndPlanning] 结果: plan_status=" << plan_status << "(" << (plan_status == 0 ? "正常" : "制动") << "), plan_speed=" << std::fixed << std::setprecision(3) << plan_speed << ", is_bypass=" << is_bypass_status << ", obs_type=" << obstacle_static_global_type_ << ", obs_idx=" << obstacle_index_ << ", obs_dist=" << std::fixed << std::setprecision(3) << obstacle_distance_;

  return plan_status;
}

int LocalPathPlanner::runPlanningWithoutPathMutation(
    bool& is_bypass_status, bool& is_narrow_channel, double& plan_speed,
    const geometry_msgs::msg::Pose& vehicle_pose,
    bool& path_mutation_attempted) {
  // 在真正的路径生成入口关闭修改权限，保留pathDeciderAndPlanning中的
  // 原碰撞检测、障碍信息和安全速度计算，避免事后回滚遗漏内部状态。
  const bool previous_permission = dynamic_allow_new_avoidance_path_;
  dynamic_allow_new_avoidance_path_ = false;
  const int status = pathDeciderAndPlanning(
      is_bypass_status, is_narrow_channel, plan_speed, vehicle_pose);
  dynamic_allow_new_avoidance_path_ = previous_permission;
  path_mutation_attempted = is_bypass_status &&
      obstacle_static_global_type_ > 0;
  return status;
}

/*
 * @brief getLocalPath 获取局部规划路径
 * @param [out] local_plan_path: 局部规划路径
 * @return void
 */
void LocalPathPlanner::getLocalPath(
    std::vector<geometry_msgs::msg::PoseStamped>&
        local_plan_path) {  // 修改：消息类型
  local_plan_path = global_plan_;
}

/*
 * @brief getLocalPath 获取障碍物信息
 * @param [out] vehicle_point_index:本车最近投影Index obstacle_index:
 * 障碍物最近投影Index obstacle_distance:本车距离最近的障碍物距离
 * @return void
 */

void LocalPathPlanner::getObstacleInfo(int& vehicle_point_index,
                                       int& obstacle_index,
                                       double& obstacle_distance) {
  vehicle_point_index = point_index_nearest;
  obstacle_index = obstacle_index_;
  obstacle_distance = obstacle_distance_;
}

void LocalPathPlanner::speedPlanning(
    const geometry_msgs::msg::Pose& target_pose,  // 修改：消息类型
    double& target_speed, bool& is_stop) {
  global_velocity.changeVelocity(point_index_nearest, obstacle_index_,
                                 obstacle_distance_, target_speed, is_stop);
}

// add decider speed
bool LocalPathPlanner::computeVelocityCommands(
	sta_control_msgs::msg::VehicleControl& control_cmd,  // 修改：消息类型
	geometry_msgs::msg::Pose vehicle_pose,               // 修改：消息类型
	geometry_msgs::msg::Pose target_pose,                // 修改：消息类型
	double target_speed, bool is_stop) {
	auto node = node_;  // 修改：获取节点指针
	error_code_ = 0;   // 每个控制周期从干净状态开始
	// ★ [BUG FIX] 兜底：即使 setPlan 某分支漏赋值，也保证最近点搜索能进行
	if (!global_plan_.empty() &&
		(global_path_size_ == 0 ||
			global_path_size_ > global_plan_.size())) {
		LOG(WARNING) << "[BUG_FIX] global_path_size_=" << global_path_size_
			<< " 异常, plan_size=" << global_plan_.size()
			<< ", 已修正为 plan_size";
		global_path_size_ = static_cast<unsigned int>(global_plan_.size());
	}
  e_stop_first_ = false;
  if (control_cmd.type > 9) {
    e_stop_first_ = true;
    if (node)
		LOG(WARNING) << "ERRORCODE002 [AEB] e_stop_first触发(5param): control_cmd.type=" << control_cmd.type << " (>9)";
  }
  control_cmd.cmd_vel.linear.x = 0.0;   // m/s
  control_cmd.cmd_vel.linear.y = 0.0;   // m/s2   // 加速度
  control_cmd.cmd_vel.angular.x = 0.0;  //  1/m
  control_cmd.cmd_vel.angular.z = 0.0;  // rad/s
  control_cmd.throttle = 0.0;           // km/h
  control_cmd.brake = 0.0;
  control_cmd.steer = 0.0;  // rad
  control_cmd.type = 2;  // (added by syzhang) webots simulation: vehicle motion
                         // mode ,[0]differencial, [1]spin , [2]ackermann

  control_log.loop_id = loop_id_;

  updateRiskLevel();


  updateVehiclePoseState(vehicle_pose);

  if (!first_control_) {
    checkLocation();
  }
  last_robot_pose_ = current_pose_;

  // predict pose
  geometry_msgs::msg::Pose predict_pose = current_pose_;  // 修改：消息类型
  {
    double ds = robot_real_speed_ * cfg_steer_delay;

    predict_pose.position.x +=
        std::cos(robot_pose.yaw) * ds;  // 修改：使用std::cos
    predict_pose.position.y +=
        std::sin(robot_pose.yaw) * ds;  // 修改：使用std::sin
    if (chassistype_ == 20) {
      double steer = robot_steer_angle_ * M_PI / 180.0;
      double predict_yaw =
          robot_pose.yaw + cfg_steer_delay * robot_real_speed_ *
                               std::tan(steer) /  // 修改：使用std::tan
                               vehicle_length_;
      tf2::Quaternion predict_quat;
      predict_quat.setRPY(0.0, 0.0, predict_yaw);
      predict_pose.orientation = tf2::toMsg(predict_quat);
    }
  }

  // log
  control_log.ego_x = robot_pose.x;
  control_log.ego_y = robot_pose.y;
  control_log.ego_yaw = robot_pose.yaw;
  control_log.ref_yaw = path_yaw_;
  control_log.ego_v = robot_raw_speed_;

  control_log.goal_x = global_goal_.x;
  control_log.goal_y = global_goal_.y;
  control_log.goal_yaw = goal_yaw_;

  control_log.left_width = chassis_left_width_;
  control_log.right_width = chassis_right_width_;
  control_log.stop_distance = global_velocity.stop_distance_obstacle_;
  control_log.hold_brake = false;

  if (is_handle_control_) {
    {
      auto node_tmp = node_;
      if (node_tmp)
		  LOG(INFO) << "[停车] 手动控制模式active, 跳过自动控制 (5param)";
    }
    near_point_distance_ = DBL_MAX;
    for (size_t i = 0; i < global_plan_.size(); i++) {  // 修改：使用size_t
      if (i >= global_path_size_) break;
      double dx = global_plan_[i].pose.position.x - current_pose_.position.x;
      double dy = global_plan_[i].pose.position.y - current_pose_.position.y;
      double distance = std::sqrt(dx * dx + dy * dy);  // 修改：使用std::sqrt
      if (near_point_distance_ > distance) {
        near_point_distance_ = distance;
        point_index_nearest = static_cast<int>(i);  // 修改：使用static_cast
      }
    }

    double near_point_distance_static = DBL_MAX;
    int point_index_nearest_static = 0;
    for (size_t i = 0; i < static_global_plan_.size();
         i++) {  // 修改：使用size_t
      if (i >= global_path_size_) break;
      double dx =
          static_global_plan_[i].pose.position.x - current_pose_.position.x;
      double dy =
          static_global_plan_[i].pose.position.y - current_pose_.position.y;
      double distance = std::sqrt(dx * dx + dy * dy);
      if (near_point_distance_static > distance) {
        near_point_distance_static = distance;
        point_index_nearest_static = static_cast<int>(i);
      }
    }
    if (near_point_distance_static < set_cte_stop &&
        near_point_distance_ > set_cte_stop) {
      if (node)
		  LOG(INFO) << "handle mode  reset global plan " << std::fixed << std::setprecision(3) << near_point_distance_static << "  " << near_point_distance_;
      global_plan_ = static_global_plan_;
      near_point_distance_ = near_point_distance_static;
      point_index_nearest = point_index_nearest_static;
    }

    control_log.near_index = point_index_nearest;
    control_log.near_x = global_plan_[point_index_nearest].pose.position.x;
    control_log.near_y = global_plan_[point_index_nearest].pose.position.y;
    control_log.cte = 1.0;
    control_log.error_no = -11;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "manual control...";
    if (pub_control_state_) {                      // 检查发布器
      pub_control_state_->publish(control_state);  // 修改：使用->操作符
    }
    return true;
  }

  if (holdForAutoTakeover(control_cmd, "5param")) {
    recordLog();
    return true;
  }

  if (planning_hold_required_) {
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = 0.0;
    control_cmd.throttle = 0.0;
    control_cmd.brake = 1.0;
    control_cmd.steer = 0.0;
    hold_brake_ = true;
    last_speed_set = 0.0;
    control_log.hold_brake = true;
    control_log.cmd_vel = 0.0;
    control_log.error_no =
        planning_hold_reason_ == PlanningHoldReason::OBSTACLE_BLOCKED ? 9 : 34;
    error_code_ =
        planning_hold_reason_ == PlanningHoldReason::OBSTACLE_BLOCKED
            ? 4
            : ld_decider_msgs::msg::PlanningResult::ERROR_INTERNAL_COMPUTE;
    LOG(WARNING) << "[规划保持] reason="
                 << static_cast<int>(planning_hold_reason_)
                 << ", obs_idx=" << obstacle_index_
                 << ", obs_dist=" << obstacle_distance_
                 << ", 与外部risk隔离，发布零速轨迹";
    recordLog();
    return false;
  }

  // 接管门控通过后才允许更新速度规划，避免等待期间生成非零速度并
  // 在日志中造成“车辆将要起步”的误判。
	global_velocity.changeVelocity(point_index_nearest, obstacle_index_,
		obstacle_distance_, target_speed, is_stop);

  size_t print_num = point_index_nearest + 10;
  if (print_num >= global_velocity.new_velocity_plan_.vels.size()) {
    print_num = global_velocity.new_velocity_plan_.vels.size();
  }
  // Do not log every trajectory point on every planning cycle.  With glog's
  // immediate flush this produced thousands of synchronous writes and could
  // delay the local-decision callback beyond its safety timeout.
  if (node && point_index_nearest < print_num) {
    const size_t last_index = print_num - 1;
    LOG_EVERY_N(INFO, 20)
        << "[VELOCITY_PLAN] real_speed=" << std::fixed
        << std::setprecision(3) << robot_real_speed_
        << ", range=" << point_index_nearest << ".." << last_index
        << ", first="
        << global_velocity.new_velocity_plan_.vels[point_index_nearest]
        << ", last=" << global_velocity.new_velocity_plan_.vels[last_index];
  }

  nav_msgs::msg::Path gui_path_local;      // 修改：消息类型
  gui_path_local.header.frame_id = "map";  // 修改：去掉斜杠
  if (node) {
    gui_path_local.header.stamp = node->now();  // 修改：使用node->now()
  } else {
    gui_path_local.header.stamp = makeZeroTime(node);
  }
  for (int i = point_index_nearest; i < static_cast<int>(global_path_size_);
       i++) {  // 修改：使用static_cast
    if (i >= static_cast<int>(global_plan_.size())) break;
    gui_path_local.poses.push_back(global_plan_[i]);
  }

  static double pre_robot_pose_yaw = 0.0;
  static rclcpp::Time pre_robot_pose_time =
      (node) ? node->now() : makeZeroTime(node);  // 修改：使用node->now()

  // global obstalce point
  pcl::PointCloud<pcl::PointXYZ> tmp_points;
  Eigen::Affine3f transform_2 = Eigen::Affine3f::Identity();
  transform_2.translation() << current_pose_.position.x,
      current_pose_.position.y, current_pose_.position.z;
  transform_2.rotate(Eigen::AngleAxisf(
      tf2::getYaw(current_pose_.orientation),  // 修改：使用tf2::getYaw
      Eigen::Vector3f::UnitZ()));
  // 无障碍时缓存为空；PCL 1.12 的 assign 会对 width=0 做除法。
  // tmp_points 是本周期新建的空云，仍需继续清空下面的全局障碍缓存。
  if (!obs_points_.empty()) {
    pcl::transformPointCloud(obs_points_, tmp_points, transform_2);
  }
  global_obs_points_.clear();
  for (pcl::PointCloud<pcl::PointXYZ>::const_iterator item = tmp_points.begin();
       item != tmp_points.end(); item++) {
    double x = item->x;
    double y = item->y;
    if (std::fabs(x) > 10 || std::fabs(y) > 10)
      continue;  // 修改：使用std::fabs
    global_obs_points_.push_back(Geolib::Point(x, y));
  }

  // estimate angular velocity
  rclcpp::Time current_time = (node) ? node->now() : makeZeroTime(node);
  double deta_time =
      (current_time - pre_robot_pose_time).seconds();  // 修改：使用seconds()
  deta_time =
      std::fmin(std::fmax(0.01, deta_time), 0.2);  // 修改：使用std::fmin/fmax
  double robot_w =
      normalize2pi(robot_pose.yaw - pre_robot_pose_yaw) / deta_time;
  robot_w =
      std::fmax(-1.57, std::fmin(robot_w, 1.57));  // 修改：使用std::fmax/fmin
  pre_robot_pose_yaw = robot_pose.yaw;
  pre_robot_pose_time = current_time;
  control_log.ego_w = robot_w;

  // ---------- start delay operation
  if (first_control_) {
    first_control_ = false;
    delay_time_start_ = (node) ? node->now() : makeZeroTime(node);
  }
  rclcpp::Duration start_delay = rclcpp::Duration::from_seconds(
      startdelay_);  // 修改：使用rclcpp::Duration
  if ((delay_time_start_ + start_delay) > current_time) {
    if (node)
		LOG(INFO) << "[等待] 启动延时中(5param): startdelay=" << std::fixed << std::setprecision(2) << startdelay_ << "s, 已等待=" << (current_time - delay_time_start_).seconds() << "s";
    control_log.error_no = -8;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "Start, delay ...";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    return true;
  }

  // ---------- search nearest point index
  near_point_distance_ = DBL_MAX;
  for (int i = std::max(static_cast<int>(point_index_nearest) - 40, 0);
       i < point_index_nearest + 200; i++) {
    if (i >= static_cast<int>(global_path_size_))
      break;  // 修改：使用static_cast

    double dx = global_plan_[i].pose.position.x - current_pose_.position.x;
    double dy = global_plan_[i].pose.position.y - current_pose_.position.y;
    double distance = std::sqrt(dx * dx + dy * dy);
    if (near_point_distance_ > distance) {
      near_point_distance_ = distance;
      point_index_nearest = i;
    }
  }
  control_log.near_index = point_index_nearest;
  control_log.near_x = global_plan_[point_index_nearest].pose.position.x;
  control_log.near_y = global_plan_[point_index_nearest].pose.position.y;
  control_log.cte = near_point_distance_;

  generatePredictedTrajectory();

  // ---------- check goal
  local_goal_ = calcRelativeCoordinate(current_pose_.position, goal_pose_);
  if (((global_path_size_ - point_index_nearest) <
       std::floor(xy_tolerance_ / 0.05) + 5) &&       // 修改：使用std::floor
      (local_goal_.x > -std::fabs(xy_tolerance_))) {  // 修改：使用std::fabs
    if (std::hypot(local_goal_.y, local_goal_.x) >
        cfg_cte_stop) {  // 修改：使用std::hypot
      control_cmd.cmd_vel.linear.x = 0.0;
      control_cmd.cmd_vel.linear.y = 0.0;
      control_cmd.brake = 1.0;
      hold_brake_ = true;
      control_log.hold_brake = hold_brake_;
      if (node)
		  LOG(WARNING) << "ERRORCODE014 [停车] 距离目标太远(5param): goal_dist=" << std::fixed << std::setprecision(3) << std::hypot(local_goal_.y, local_goal_.x) << " > cfg_cte_stop=" << cfg_cte_stop << ", local_goal(" << local_goal_.x << "," << local_goal_.y << "), near_idx=" << point_index_nearest << "/" << global_path_size_;
      error_code_ = 5;
      control_log.error_no = 15;
      last_speed_set = 0.0;
      last_steer_set = 0.0;
      recordLog();
      control_state.data = "ERRORCODE029 ROBOT IS FAR AWAY GOAL.";
      if (pub_control_state_) {
        pub_control_state_->publish(control_state);
      }
      return false;
    }
    xy_tolerance_latch_ = true;
  }

  if (locate_state_ == 2 || locate_state_ == 3) {
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = 0.0;
    control_cmd.steer = last_steer_set;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    last_speed_set = 0.0;
    last_steer_set = control_cmd.steer;
    control_log.hold_brake = hold_brake_;
    if (node)
		LOG(WARNING) << "[定位异常] locate_state=" << locate_state_ << " (2=DR减速,3=错误停车), locate_type=" << locate_type_ << ", lidar_state=" << lidar_locate_state_ << ", near_dist=" << std::fixed << std::setprecision(3) << near_point_distance_ << " (2param)";
    control_state.data = "ERRORCODE028 LOCATION IS WRONG.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }

    if (locate_state_ == 2) {
      error_code_ = 0;
      control_log.error_no = 21;
      recordLog();
      return true;
    } else {
      error_code_ = 3;
      control_log.error_no = 22;

      last_steer_set = 0.0;
      recordLog();
      return false;
    }
  }

  // ----- too far away from nearest point
  // reference curvature : line or curve
  size_t curvature_index = point_index_nearest;
  if (curvature_index > global_velocity.prev_velocity_plan_.curs.size() - 1) {
    curvature_index = global_velocity.prev_velocity_plan_.curs.size() - 1;
  }
  double ref_curvature =
      std::fabs(global_velocity.new_velocity_plan_
                    .curs[curvature_index]);  // 修改：使用std::fabs
  control_log.curvature = ref_curvature;

  curvature_index = point_index_follow;
  if (curvature_index > global_velocity.prev_velocity_plan_.curs.size() - 1) {
    curvature_index = global_velocity.prev_velocity_plan_.curs.size() - 1;
  }
  ref_curvature = std::fmax(
      ref_curvature,  // 修改：使用std::fmax
      std::fabs(global_velocity.new_velocity_plan_.curs[curvature_index]));

  double eps = 0.01;
  double min_cte_stop =
      std::fabs(ref_curvature) > eps
          ? set_cte_stop
          : std::fmin(set_cte_stop,
                      cfg_line_cte_stop);  // 修改：使用std::fabs/fmin
  if (near_point_distance_ > min_cte_stop) {
   // if (std::fabs(calcRelativeCoordinate(
   //                   global_plan_[point_index_nearest].pose.position,
   //                   current_pose_)
   //                   .y) < 0.5 * min_cte_stop) {  // 修改：使用std::fabs
   //   control_cmd.cmd_vel.linear.x = 0.0;
   //   control_cmd.cmd_vel.linear.y = 0.0;
   //   control_cmd.brake = 1.0;
   //   hold_brake_ = true;
   //   control_log.hold_brake = hold_brake_;
   //   error_code_ = 12;
   //   control_log.error_no = 12;
   //   last_speed_set = 0.0;
   //   last_steer_set = 0.0;
   //   recordLog();
	  //LOG(WARNING) << "ERRORCODE013 [停车] 定位回跳: CTE=" << std::fixed << std::setprecision(3) << near_point_distance_ << " > min_cte_stop=" << min_cte_stop << " 但横向偏差<" << (0.5 * min_cte_stop) << ", error_no=12";
   //   control_state.data = "location move back.";
   //   if (pub_control_state_) {
   //     pub_control_state_->publish(control_state);
   //   }
   //   return false;
   // }

    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = -10.0;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    control_log.hold_brake = hold_brake_;
    if (node)
		LOG(WARNING) << "ERRORCODE012 [停车] 偏离路径过远(5param): CTE=" << std::fixed << std::setprecision(3) << near_point_distance_ << " > min_cte_stop=" << min_cte_stop << ", near_idx=" << point_index_nearest << ", ego(" << std::setprecision(2) << robot_pose.x << "," << robot_pose.y << "), error_no=3";
    error_code_ = 6;
    control_log.error_no = 3;

    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "ERRORCODE029 ROBOT IS FAR AWAY PATH.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }

    return false;
  }

  // ----- sliding is saturated for two second
  if (sliding_back_count_ > 50) {
    sliding_back_count_++;
    if (sliding_back_count_ > 70) {
      sliding_back_count_ = 0;
    }
    if (node)
		LOG(WARNING) << "ERRORCODE026 [控制异常] 车辆滑行: sliding_cnt=" << sliding_back_count_ << ", throttle=" << std::fixed << std::setprecision(3) << control_cmd.throttle << ", real_speed=" << std::setprecision(3) << robot_real_speed_;
  }

  rclcpp::Time current_gridmap_time = (node) ? node->now() : makeZeroTime(node);
  if ((current_gridmap_time - gridmap_time_).seconds() >
      5.0) {  // 修改：使用seconds()
    if (node)
		LOG(WARNING) << "ERRORCODE005 [输入异常] gridmap超时(5param): 已" << std::fixed << std::setprecision(1) << (current_gridmap_time - gridmap_time_).seconds() << "s未更新(阈值5s), 触发停车";
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = 0.0;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    control_log.hold_brake = hold_brake_;
    error_code_ = 14;
    control_log.error_no = 1;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "No gridmap.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    return false;
  } else if ((current_gridmap_time - gridmap_time_).seconds() >
             1.0) {  // 修改：使用seconds()
    if (risk_ == 0) {
      risk_ = 2;
      if (node)
		  LOG(WARNING) << "ERRORCODE006 [输入异常] gridmap延迟(5param): 已" << std::fixed << std::setprecision(1) << (current_gridmap_time - gridmap_time_).seconds() << "s未更新(1~5s), risk提升为2";
    }
  }

  // ---- robot self-spin before moving
  static double agular_rotate_ratio = cfg_agular_ratio_rotate;
  const double yaw_diff_path_robot = normalize2pi(path_yaw_ - robot_pose.yaw);
  if (chassistype_ == 10) {
    if (!is_first_fixed_) {
      if (is_start_from_charge) {
        is_start_from_charge = false;
        if (std::fabs(yaw_diff_path_robot) <
            cfg_no_spin_yaw_tolerance) {  // 修改：使用std::fabs
          is_first_fixed_ = true;
          control_log.error_no = -2;
          recordLog();
          return true;
        }
      }
      if (checkyaw(robot_pose.yaw, path_yaw_)) {
        control_cmd.cmd_vel.angular.z = 0;
        control_cmd.cmd_vel.linear.x = 0;
        control_cmd.cmd_vel.linear.y = 0;
        is_first_fixed_ = true;
        control_log.error_no = -3;
        recordLog();
        return true;
      }

      if (is_start_rotate_direc_no_set_) {
        agular_rotate_ratio =
            cfg_agular_ratio_rotate *
            std::copysign(1.0,
                          yaw_diff_path_robot);  // 修改：使用std::copysign
        is_start_rotate_direc_no_set_ = false;
      }

      double rotate_direction = std::copysign(1.0, agular_rotate_ratio);
      if (searchObstacleInRotatePath(rotate_direction) || (risk_ == 1)) {
        error_code_ = 4;
        control_log.error_no = 4;
        recordLog();
        if (node)
			LOG(INFO) << "Stop rotating, obstacle. error_code : " << error_code_;
        control_state.data = "rotating, obstacle.";
        if (pub_control_state_) {
          pub_control_state_->publish(control_state);
        }
        return false;
      }

      agular_rotate_ratio =
          std::fmin(
              std::fmax(
                  0.1,
                  cfg_rotate_ratio *
                      std::fabs(
                          yaw_diff_path_robot)),  // 修改：使用std::fmin/fmax/fabs
              cfg_agular_ratio_rotate) *
          rotate_direction;

      control_cmd.cmd_vel.linear.x = 0;
      control_cmd.cmd_vel.linear.y = 0;
      control_cmd.throttle = 0;
      control_cmd.cmd_vel.angular.z = agular_rotate_ratio;
      control_cmd.type = 1;

      control_log.cmd_vel = control_cmd.cmd_vel.linear.x;
      control_log.cmd_angular = control_cmd.cmd_vel.angular.z;
      control_log.error_no = -4;
      last_speed_set = 0.0;
      recordLog();

      return true;
    }
  } else {
    if (!is_first_fixed_) {
      is_first_fixed_ = true;
      if (std::fabs(yaw_diff_path_robot) >
              cfg_no_spin_yaw_tolerance &&  // 修改：使用std::fabs
          obstype_ != 1) {
        control_cmd.cmd_vel.linear.x = 0.0;
        control_cmd.cmd_vel.linear.y = 0.0;
        if (node)
			LOG(ERROR) << "ERRORCODE020 [配置异常] 初始航向角偏差过大: yaw_diff=" << std::fixed << std::setprecision(3) << yaw_diff_path_robot << " > tolerance=" << cfg_no_spin_yaw_tolerance << ", robot_yaw=" << robot_pose.yaw << ", path_yaw=" << path_yaw_ << ", obstype=" << obstype_ << ", error_no=5";
        error_code_ = 7;
        control_log.error_no = 5;
        last_speed_set = 0.0;
        last_steer_set = 0.0;
        recordLog();
        control_state.data = "init yaw not acceptable.";
        if (pub_control_state_) {
          pub_control_state_->publish(control_state);
        }
        return false;
      }
    }
  }

  // ---------- follow distance set strategy
  if (direct_ == 2) {
    followdis_ =
        std::fmax(std::fabs(last_speed_set),
                  std::fabs(robot_real_speed_)) *  // 修改：使用std::fmax/fabs
        cfg_backward_followdis_ratio;
    followdis_ = followdis_ < cfg_backward_followdis_min
                     ? cfg_backward_followdis_min
                     : followdis_;
  } else {
    followdis_ =
        std::fmax(std::fabs(last_speed_set), std::fabs(robot_real_speed_)) *
        cfg_forward_followdis_ratio;
    followdis_ =
        followdis_ > cfg_forward_followdis_max   ? cfg_forward_followdis_max
        : followdis_ < cfg_forward_followdis_min ? cfg_forward_followdis_min
                                                 : followdis_;
  }

  control_log.avoid = static_cast<int>(is_avoid_);  // 修改：使用static_cast

  if (risk_ == 1)  // replan
  {
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    hold_brake_count_ = 0;
    control_log.hold_brake = hold_brake_;
    control_cmd.cmd_vel.linear.y = 0.0;
    if (control_cmd.cmd_vel.linear.x - robot_real_speed_ < -0.5) {
      control_cmd.cmd_vel.linear.y = -10.0;
    }
    control_cmd.cmd_vel.angular.x = 0.0;
    control_cmd.cmd_vel.angular.z = 0.0;
    control_cmd.steer = 0.0;
    control_cmd.throttle = 0.0;

    if (node)
		LOG(WARNING) << "ERRORCODE004 [AEB] risk=1紧急停车! risk_first=" << risk_first_ << ", risk_second=" << risk_second_ << ", risk_level=" << control_log.risk_level << ", near_idx=" << point_index_nearest << ", ego_speed=" << std::fixed << std::setprecision(3) << robot_real_speed_;
    obstacle_distance_ =
        static_cast<double>(risk_) * 0.01;  // 修改：使用static_cast
    obstacle_index_ = point_index_nearest;
    control_log.obstacle_dis = obstacle_distance_;
    control_log.obstacle_index = obstacle_index_;
    control_log.risk_level = risk_;
    control_log.error_no = 7;
    last_speed_set = 0.0;
    recordLog();
    control_state.data = "Obstacle aroud, stop.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    /*displayObstacleLocation(chassis_left_width_, chassis_right_width_,
                            chassis_length_, chassis_baselink2back_);*/

    error_code_ = 4;
    return false;
  } else {
    if (hold_brake_) {
      hold_brake_count_++;
      if (hold_brake_count_ >
          static_cast<unsigned int>(cfg_hold_brake_time /
                                    0.1)) {  // 修改：使用static_cast
        hold_brake_ = false;
        hold_brake_count_ = 0;
      }
    } else {
      hold_brake_count_ = 0;
    }
  }

  // ---- publish obstacle information ----
  if (obstacle_index_ < 0) {
    obstacle_info.x = -1.0;
    obstacle_info.y = -1.0;
    obstacle_info.z = -1.0;
  } else {
    obstacle_info.x = global_plan_.at(obstacle_index_).pose.position.x;
    obstacle_info.y = global_plan_.at(obstacle_index_).pose.position.y;
    obstacle_info.z = obstacle_distance_;
  }
  if (pub_obstacle_) {  // 检查发布器
    pub_obstacle_->publish(obstacle_info);
  }
  control_log.obstacle_index = obstacle_index_;
  control_log.obstacle_x = obstacle_info.x;
  control_log.obstacle_y = obstacle_info.y;
  control_log.obstacle_dis = obstacle_distance_;

  if (e_stop_ || e_stop_first_)  // 急停按键
  {
    if (node)
		LOG(WARNING) << "ERRORCODE003 [AEB] 急停触发! e_stop=" << e_stop_ << ", e_stop_first=" << e_stop_first_ << ", ego_speed=" << std::fixed << std::setprecision(3) << robot_real_speed_ << ", error_no=8";
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.brake = 1.0;
    hold_brake_ = true;
    control_log.hold_brake = hold_brake_;
    control_cmd.cmd_vel.linear.y = -10.0;
    control_cmd.cmd_vel.angular.x = 0.0;
    control_cmd.cmd_vel.angular.z = 0.0;
    control_cmd.steer = 0.0;
    control_cmd.throttle = 0.0;

    control_log.obstacle_dis = obstacle_distance_;
    control_log.obstacle_index = obstacle_index_;
    control_log.error_no = 8;
    error_code_ = 18;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    control_state.data = "Emergency, stop.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    return true;
  }

  if (is_stop && std::fabs(robot_real_speed_) < 0.05)  // replan
  {
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = 0.0;
    control_cmd.cmd_vel.angular.x = 0.0;
    control_cmd.cmd_vel.angular.z = 0.0;
    control_cmd.steer = 0.0;
    control_cmd.throttle = 0.0;
    control_log.obstacle_dis = obstacle_distance_;
    control_log.obstacle_index = obstacle_index_;
    control_log.error_no = 9;
    last_speed_set = 0.0;
    last_steer_set = 0.0;
    recordLog();
    if (node)
		LOG(INFO) << "ERRORCODE018 [停车] 前方障碍物停车: obs_idx=" << obstacle_index_ << ", obs_dist=" << std::fixed << std::setprecision(3) << obstacle_distance_ << ", ego_speed=" << robot_real_speed_ << ", error_no=9";
    control_state.data = "Obstacle in front, keep stopping.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    error_code_ = 4;
    return false;
  }

  // ---------- search follow point index
  for (size_t i = point_index_nearest; i < global_plan_.size();
       i++) {  // 修改：使用size_t
    if (i == global_plan_.size() - 1) {
      point_index_follow =
          static_cast<int>(global_plan_.size() - 1);  // 修改：使用static_cast
      break;
    }

    double dx = global_plan_[i].pose.position.x - current_pose_.position.x;
    double dy = global_plan_[i].pose.position.y - current_pose_.position.y;
    double distance = std::sqrt(dx * dx + dy * dy);
    if (distance > followdis_) {
      point_index_follow = static_cast<int>(i);
      break;
    }
  }

  // ---------- search turn light point index
  std_msgs::msg::Int16 turn_light;  // 修改：消息类型
  turn_light.data = 0;
  getTurnLight(turn_light);
  if (direct_ == 2) {
    turn_light.data *= -1;
  }
  if (pub_turn_light_) {  // 检查发布器
    pub_turn_light_->publish(turn_light);
  }

  // ---------- get follow point pose
  geometry_msgs::msg::Point follow_point;  // 修改：消息类型
  follow_point.x = global_plan_[point_index_follow].pose.position.x;
  follow_point.y = global_plan_[point_index_follow].pose.position.y;

  // ---------- set akam car steering by calculate curvature between current
  // point and follow point
  double kappa = calcCurvature(follow_point, predict_pose);
  double steer = 0;
  if (std::fabs(kappa) > KAPPA_MIN_) {  // 修改：使用std::fabs
    double turn_radius = 1.0 / kappa;
    steer = std::atan2(vehicle_length_,
                       std::fabs(turn_radius));  // 修改：使用std::atan2/fabs
    if (turn_radius < 0) {
      steer *= -1;
    }
  }

  // smooth accelerate
  size_t velocity_index = point_index_nearest + 2;
  if (velocity_index > global_velocity.prev_velocity_plan_.vels.size() - 1) {
    velocity_index = global_velocity.prev_velocity_plan_.vels.size() - 1;
  }
  double car_speed_set =
      global_velocity.new_velocity_plan_.vels[velocity_index];
  if (node)
	  LOG(INFO) << "car_speed_set_0:" << std::fixed << std::setprecision(3) << car_speed_set << " velocity_index:" << velocity_index;

  double cte = near_point_distance_;  // replace cte with near_point_distance

  // smooth with cte
  double min_cte_slow = cfg_slow_cte_min;
  double max_cte_slow = cfg_slow_cte_max;
  if (std::fabs(ref_curvature) < eps) {  // 修改：使用std::fabs
    min_cte_slow = cfg_line_slow_cte_min;
    max_cte_slow = cfg_line_slow_cte_max;
  }
  double speed_by_cte = car_speed_set;
  if (cte > max_cte_slow) {
    speed_by_cte = cfg_boot_min_linear;
  } else if (cte > min_cte_slow) {
    speed_by_cte = (1 - (cte - min_cte_slow) / (max_cte_slow - min_cte_slow)) *
                       (car_speed_set - cfg_boot_min_linear) +
                   cfg_boot_min_linear;
  }
  car_speed_set = std::fmin(car_speed_set, speed_by_cte);
  if (node)
	  LOG(INFO) << "car_speed_set_1:" << std::fixed << std::setprecision(3) << car_speed_set << " speed_by_cte:" << speed_by_cte;

  // ---- solve velocity change highly after obstacle avoidance ----
  double delta_speed = 0.2;
  double start_speed =
      std::fmin(std::fabs(robot_real_speed_) + delta_speed,
                std::fabs(last_speed_set));  // 修改：使用std::fabs
  start_speed = std::fmax(start_speed, 0.5);
  if (car_speed_set > start_speed) {
    car_speed_set =
        std::fmin(car_speed_set, std::fmax(start_speed, cfg_boot_min_linear) +
                                     0.1 * cfg_max_acc);
    if (node)
		LOG(INFO) << "car_speed_set_2:" << std::fixed << std::setprecision(3) << car_speed_set << " start_speed:" << start_speed;
  }

  if (node)
	  LOG(INFO) << "last_speed_set_1:" << std::fixed << std::setprecision(3) << last_speed_set;

  // local avoid velocity plan
  if (is_avoid_) {
    double avoid_car_speed_set =
        std::fmin(
            std::fabs(cfg_max_linear_avoid),
            std::sqrt(std::fabs(0.05 / kappa))) *  // 修改：使用std::fabs/sqrt
        std::copysign(1.0, car_speed_set);         // 修改：使用std::copysign
    car_speed_set = std::fmin(avoid_car_speed_set, car_speed_set);
    if (last_speed_set > car_speed_set) {
      car_speed_set = decelerateWithSignal(last_speed_set, car_speed_set,
                                           2.0 * cfg_deceleration_decelerate);
    }
    if (node)
		LOG(INFO) << "car_speed_set_3:" << std::fixed << std::setprecision(3) << car_speed_set;
    if (node) LOG(INFO) << "Avoiding obstacle ......";
  }

  if (risk_ == 2 || obstacle_static_global_type_ == 2 || locate_type_ == 3 ||
      locate_state_ == 1) {
    if (node)
		LOG(INFO) << "[减速] 触发减速(5param): risk=" << risk_ << ", obs_type=" << obstacle_static_global_type_ << ", locate_type=" << locate_type_ << ", locate_state=" << locate_state_;
    double raw_speed = global_velocity.raw_velocity_plan_.vels[velocity_index];
    double raw_speed_decelerate_min =
        std::fmax(raw_speed * cfg_deceleration_ratio,
                  cfg_boot_min_linear);  // 修改：使用std::fmax
    if (std::fabs(car_speed_set) >=
        std::fabs(last_speed_set)) {  // 修改：使用std::fabs
      double deceleration_decelerate = cfg_deceleration_decelerate;
      if (obstacle_static_global_type_ == 2) {
        deceleration_decelerate = 2.0 * cfg_deceleration_decelerate;
        if (std::fabs(last_speed_set) > cfg_boot_min_linear) {
          car_speed_set = decelerateWithSignal(
              last_speed_set, cfg_boot_min_linear, deceleration_decelerate);
        }
      } else if (risk_ == 2) {
        if (node)
			LOG(INFO) << "raw_speed_decelerate_min:" << std::fixed << std::setprecision(3) << raw_speed_decelerate_min << " deceleration_decelerate:" << deceleration_decelerate;
        car_speed_set = decelerateWithSignal(
            last_speed_set, raw_speed_decelerate_min, deceleration_decelerate);
        if (node)
			LOG(INFO) << "car_speed_set_4:" << std::fixed << std::setprecision(3) << car_speed_set;
      } else {
        if (std::fabs(last_speed_set) > cfg_locate_dead_reckoning_speed_) {
          car_speed_set = decelerateWithSignal(
              last_speed_set, cfg_locate_dead_reckoning_speed_,
              cfg_locate_dead_reckoning_deceleration_);
        }
      }
    }
  }

  car_speed_set = std::fmin(car_speed_set,
                            std::fabs(last_speed_set) +
                                0.1 * cfg_max_acc);  // 修改：使用std::fmin/fabs
  if (node)
	  LOG(INFO) << "car_speed_set_5:" << std::fixed << std::setprecision(3) << car_speed_set;

  if (direct_ == 2) {
    car_speed_set =
        -std::fmin(std::fabs(car_speed_set),
                   cfg_max_linear_back);  // 修改：使用std::fmin/fabs
  }

  last_speed_set = car_speed_set;

  // ---------- commands setup
  // diff chassis command
  control_cmd.cmd_vel.linear.x = car_speed_set;                    // m/s
  control_cmd.cmd_vel.angular.x = kappa * cfg_agular_ratio_drive;  //  1/m
  control_cmd.cmd_vel.angular.z =
      (kappa * robot_real_speed_) * cfg_agular_ratio_drive;  // rad/s
  if (std::fabs(robot_real_speed_) <
          cfg_boot_min_linear &&  // 修改：使用std::fabs
      std::fabs(car_speed_set) >= cfg_boot_min_linear) {
    control_cmd.cmd_vel.angular.z =
        (kappa * car_speed_set) * cfg_agular_ratio_drive;  // rad/s
  }

  control_cmd.cmd_vel.angular.z = std::fmax(  // 修改：使用std::fmax/fmin
      -cfg_max_angular,
      std::fmin(control_cmd.cmd_vel.angular.z, cfg_max_angular));

  // ---- add angular speed according to object angle when avoiding----
  geometry_msgs::msg::Point follow_point_relative =  // 修改：消息类型
      calcRelativeCoordinate(follow_point, current_pose_);
  if (is_avoid_ && chassistype_ == 10) {
    double object_angle =
        std::atan2(follow_point_relative.y,
                   follow_point_relative.x);  // 修改：使用std::atan2
    if ((std::fabs(object_angle) > 0.20)) {   // 修改：使用std::fabs
      double deta_angular_z =
          std::fmin(0.5 * std::fabs(object_angle),
                    cfg_max_angular) *       // 修改：使用std::fmin/fabs
          std::copysign(1.0, object_angle);  // 修改：使用std::copysign
      control_cmd.cmd_vel.angular.z += deta_angular_z;
      control_cmd.cmd_vel.angular.z =
          std::fmax(-cfg_max_angular,
                    std::fmin(control_cmd.cmd_vel.angular.z, cfg_max_angular));
      control_cmd.cmd_vel.linear.x =
          std::fmin(control_cmd.cmd_vel.linear.x,
                    std::fabs(0.1 / control_cmd.cmd_vel.angular.z));
    }
  }

  // stop steer or spin when running speed is almost zero
  if (std::fabs(control_cmd.cmd_vel.linear.x) < 0.001) {  // 修改：使用std::fabs
    control_cmd.cmd_vel.angular.x = 0.0;
    control_cmd.cmd_vel.angular.z = 0.0;  // rad/s
  }

  // record
  control_log.follow_index = point_index_follow;
  control_log.follow_x = follow_point.x;
  control_log.follow_y = follow_point.y;
  control_log.follow_y_relative = follow_point_relative.y;
  control_log.follow_dis = followdis_;

  control_log.cmd_vel = control_cmd.cmd_vel.linear.x;
  control_log.cmd_angular = control_cmd.cmd_vel.angular.z;
  control_log.cmd_throttle = control_cmd.throttle;
  control_log.cmd_steer = steer / M_PI * 180;
  control_log.turn_light = turn_light.data;

  // akam chassis command
  if (!xy_tolerance_latch_) {
    control_cmd.throttle = car_speed_set * 3.6;  // m/s -> km/h
    control_cmd.steer =
        steer * cfg_agular_ratio_drive + cfg_steering_angle_offset;  // rad
    control_cmd.steer = std::fmin(  // 修改：使用std::fmin/fmax
        std::fmax(last_steer_set - 0.1 * cfg_steer_rate, control_cmd.steer),
        last_steer_set + 0.1 * cfg_steer_rate);
    if (control_cmd.steer > cfg_max_steering) {
      saturated_count_ += 1;
      control_cmd.steer = cfg_max_steering;
    } else if (control_cmd.steer < -cfg_max_steering) {
      saturated_count_ += 1;
      control_cmd.steer = -cfg_max_steering;
    } else {
      saturated_count_ = 0;
    }
    if (is_with_trailer_static) {
      control_cmd.steer = std::fmin(
          std::fmax(-cfg_max_steering_with_trailer, control_cmd.steer),
          cfg_max_steering_with_trailer);
    }

    control_log.cmd_steer = control_cmd.steer / M_PI * 180;
    // ----- steering angle is saturated for two second
    if (saturated_count_ > 20) {
      if (node)
		  LOG(WARNING) << "ERRORCODE025 [控制异常] 转向饱和超过2秒: saturated_cnt=" << saturated_count_ << ", steer=" << std::fixed << std::setprecision(3) << control_cmd.steer << "rad(" << std::setprecision(1) << (control_cmd.steer / M_PI * 180) << "deg), max_steer=" << cfg_max_steering << ", CTE=" << near_point_distance_;
    }

    if (control_cmd.throttle * robot_real_speed_ < 0.0 &&
        std::fabs(robot_real_speed_) > 0.3) {  // 修改：使用std::fabs
      sliding_back_count_ += 1;
    } else {
      sliding_back_count_ = 0;
    }
  }
  last_steer_set = control_cmd.steer;

  if ((obstacle_index_ != -1) &&
      (std::fabs(control_cmd.cmd_vel.linear.x) < 0.02))  // replan
  {
    control_cmd.cmd_vel.linear.x = 0.0;
    control_cmd.cmd_vel.linear.y = -10.0;
    error_code_ = 4;
    control_log.error_no = 10;
    last_speed_set = 0.0;
    recordLog();
    if (node)
		LOG(INFO) << "ERRORCODE019 [停车] 障碍物前方控制停车: obs_idx=" << obstacle_index_ << ", cmd_speed=" << std::fixed << std::setprecision(3) << control_cmd.cmd_vel.linear.x << "(<0.02), error_no=10";
    control_state.data = "Obstacle in front, control stop.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    return false;
  }

  if (!xy_tolerance_latch_ &&
      (point_index_nearest ==
       (static_cast<int>(global_path_size_) - 1))) {  // 修改：使用static_cast
    if (((local_goal_.x < -xy_tolerance_) && (direct_ == 1)) ||
        ((local_goal_.x > xy_tolerance_) && (direct_ == 2))) {
      control_cmd.cmd_vel.linear.x = 0.0;
      control_cmd.cmd_vel.linear.y = 0.0;
      if (node)
		  LOG(WARNING) << "ERRORCODE015 [停车] 超过目标点: local_goal.x=" << std::fixed << std::setprecision(3) << local_goal_.x << ", xy_tolerance=" << xy_tolerance_ << ", direct=" << direct_ << ", near_idx=" << point_index_nearest << "/" << global_path_size_ << ", error_no=11";
      error_code_ = 8;
      control_log.error_no = 11;
      recordLog();
      control_state.data = "ERRORCODE029 ROBOT IS FAR AWAY OVER GOAL.";
      if (pub_control_state_) {
        pub_control_state_->publish(control_state);
      }
      return false;
    }
  }

  // ----- do stop
  if (xy_tolerance_latch_) {
    if ((direct_ == 2) && (keep_reverse_cnt > 0)) {
      keep_reverse_cnt--;
      if (node)
		  LOG(INFO) << "pp-controller: keep reversing " << keep_reverse_cnt;
      control_log.error_no = -6;
      recordLog();
      return true;
    }

    if (chassistype_ == 10) {
      if (!is_end_fixed_ && do_end_fixed_) {
        const double yaw_diff_goal_robot =
            normalize2pi(goal_yaw_ - robot_pose.yaw);
        if (is_goal_rotate_direc_no_set_) {
          agular_rotate_ratio =
              cfg_agular_ratio_rotate * std::copysign(1.0, yaw_diff_goal_robot);
          is_goal_rotate_direc_no_set_ = false;
        }

        if (!checkyaw(robot_pose.yaw, goal_yaw_)) {
          if (risk_ == 1) {
            error_code_ = 4;
            control_log.error_no = 16;
            recordLog();
            if (node)
				LOG(INFO) << "Stop rotating, obstacle. error_code : " << error_code_;
            control_state.data = "rotating, obstacle.";
            if (pub_control_state_) {
              pub_control_state_->publish(control_state);
            }
            return false;
          }

          agular_rotate_ratio =
              std::fmin(
                  std::fmax(
                      0.1,
                      cfg_rotate_ratio *
                          std::fabs(
                              yaw_diff_goal_robot)),  // 修改：使用std::fmin/fmax/fabs
                  cfg_agular_ratio_rotate) *
              std::copysign(1.0,
                            agular_rotate_ratio);  // 修改：使用std::copysign

          control_cmd.cmd_vel.linear.x = 0;
          control_cmd.cmd_vel.linear.y = 0;
          control_cmd.throttle = 0;
          control_cmd.cmd_vel.angular.z = agular_rotate_ratio;
          control_cmd.type = 1;
          control_log.cmd_vel = control_cmd.cmd_vel.linear.x;
          control_log.cmd_angular = control_cmd.cmd_vel.angular.z;
          control_log.error_no = -5;
          recordLog();
          return true;
        }
        is_end_fixed_ = true;
      }
    }

    // ----- reset important variables
    // diff chassis
    control_state.data = "goal is arrived.";
    if (pub_control_state_) {
      pub_control_state_->publish(control_state);
    }
    control_cmd.cmd_vel.linear.x = 0;
    control_cmd.cmd_vel.linear.y = -10.0;
    control_cmd.cmd_vel.angular.x = 0.0;
    control_cmd.cmd_vel.angular.z = 0;
    // akam chassis
    control_cmd.steer = 0;
    control_cmd.throttle = 0;

    control_cmd.brake = 1.0;
    hold_brake_ = true;
    hold_brake_count_ = 0;

    // ----- really end
    if (std::fabs(robot_real_speed_) < 0.005) {  // 修改：使用std::fabs
      std::lock_guard<std::mutex> lk(reached_flags_mutex_);
      if (!planning_reached_) {
        planning_reached_ = true;  // 仅置规划到达，不写 goal_reached_
        if (node)
			LOG(INFO) << "[ReachedFlags] PLANNING_REACHED set TRUE (speed=" << std::fixed << std::setprecision(4) << robot_real_speed_ << "), control_reached=" << (control_reached_ ? 1 : 0) << ", goal_reached=" << (goal_reached_ ? 1 : 0) << " -> 减速停车，继续发零速 Topic，不上报 move_base";
      }
    }
  }
  control_log.error_no = -7;
  control_log.hold_brake = hold_brake_;

  recordLog();

  // ---- TrajectoryInfos 发布已迁移到 publishTrajectoryInfos() ----
  // ---- 由 onDeciderOutput() 回调统一调用，不再在此处发布 ----
  // if (trajectory_infos_pub_ && !global_plan_.empty()) {
  //     ...
  // }
  // ---- end of migration ----

  return true;
}

// 新增：控制反馈回调函数实现
void LocalPathPlanner::controlFeedbackCallback(
    const ld_control_feedback_msgs::msg::ControlFeedback::SharedPtr msg) {
  if (msg->feedback ==
      ld_control_feedback_msgs::msg::ControlFeedback::ARRIVE_DEST) {
    std::lock_guard<std::mutex> lk(reached_flags_mutex_);
    control_reached_ = true;
    goal_reached_    = true;  // 唯一触发源：控制反馈到达 -> 向 move_base 上报
	LOG(INFO) << "[ReachedFlags] CONTROL_REACHED set TRUE (feedback=ARRIVE_DEST) "
		<< "-> 停止发 Topic，上报 move_base "
		<< "(planning_reached=" << (planning_reached_ ? 1 : 0) << ", goal_reached=" << (goal_reached_ ? 1 : 0) << ")";
  } else if (msg->feedback ==
             ld_control_feedback_msgs::msg::ControlFeedback::ROTATION_DONE) {
	  LOG(INFO) << "[ReachedFlags] feedback=ROTATION_DONE";
  } else if (msg->feedback == ld_control_feedback_msgs::msg::ControlFeedback::TASK_CANCELED) {
	  std::lock_guard<std::mutex> lock(movebase_interface_mutex_);
	  task_canceled_received_ = true;
	  // 取消流程完成，退出取消模式
	  task_cancel_active_ = false;
	  task_cancel_sent_to_control_ = false;
	  LOG(INFO) << "[controlFeedbackCallback] 收到控制端的 TASK_CANCELED 反馈，取消流程完成，退出取消模式";
  }
}

// ========== move_base 接口回调实现 ==========

// PlanningInput 话题回调
void LocalPathPlanner::onPlanningInput(
	const ld_decider_msgs::msg::PlanningInput::SharedPtr msg) {
  et7_diagnostics::Work diagnostic_work(module_diagnostics_, "local_planner", "PLANNING_INPUT", 0.5);
  local_path_planner_diagnostics::InputObservation diagnostic_input;
  diagnostic_work.observe([&] {
    diagnostic_input.capture(diagnostic_work, "planning_input", msg->header, node_->get_clock());
  });
  diagnostic_work.observe([&] {
    // Observe the delivered payload only. Never filter, repair, or re-order it.
    const auto & p = msg->robot_pose.position;
    const auto & q = msg->robot_pose.orientation;
    bool finite = std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z) &&
      std::isfinite(q.x) && std::isfinite(q.y) && std::isfinite(q.z) && std::isfinite(q.w) &&
      std::isfinite(msg->nav_limit.maxspeed);
    if (msg->has_curve) {
      for (const auto & point : msg->curve.points) {
        finite = finite && std::isfinite(point.x) && std::isfinite(point.y) && std::isfinite(point.z);
      }
      for (const auto & orientation : msg->curve.orientations) {
        finite = finite && std::isfinite(orientation.x) && std::isfinite(orientation.y) &&
          std::isfinite(orientation.z) && std::isfinite(orientation.w);
      }
    }
    if (diagnostic_input.mayRecheck(finite)) diagnostic_work.condition("planning_input_finite", finite, "LP", "NON_FINITE_PLANNING_INPUT",
      "实际PlanningInput必要几何/速度含非有限数；原输入和业务执行保持",
      {{"scope", "finite_geometry_and_speed_only; no_request_pairing_or_age_claim"},
       {"source_stamp_sec", std::to_string(msg->header.stamp.sec)},
       {"source_stamp_nanosec", std::to_string(msg->header.stamp.nanosec)}});
  });
	std::lock_guard<std::mutex> lock(movebase_interface_mutex_);
	// 处理用户任务类型
	current_user_task_type_ = msg->user_task_type;
	if (current_user_task_type_.type == ld_decider_msgs::msg::UserTaskType::CANCEL) {
		LOG(INFO) << "[onPlanningInput] 收到 CANCEL 任务，激活取消模式";
		task_cancel_active_ = true;
		task_cancel_sent_to_control_ = false;
		task_canceled_received_ = false;
	}
	else if (current_user_task_type_.type == ld_decider_msgs::msg::UserTaskType::PAUSE) {
		LOG(INFO) << "[onPlanningInput] 收到 PAUSE 任务，激活暂停模式";
		task_pause_active_ = true;
	}
	else if (current_user_task_type_.type == ld_decider_msgs::msg::UserTaskType::NORMAL) {
		// 不在收到 NORMAL 时清除取消状态，取消状态由控制反馈 TASK_CANCELED 来重置
		if (task_cancel_active_) {
			LOG(INFO) << "[onPlanningInput] 收到 NORMAL 任务，但取消状态仍然保持活跃（等待控制反馈）";
		}
		// 不修改任何取消标志
		task_pause_active_ = false;
	}
	// PAUSE 类型可按需求处理，这里暂不实现
  const auto diagnostic_input_log_started = std::chrono::steady_clock::now();
	LOG(INFO) << "[onPlanningInput] 收到规划输入: robot(" << std::fixed << std::setprecision(2) << msg->robot_pose.position.x << "," << msg->robot_pose.position.y << "), is_narrow=" << msg->is_narrow_channel << ", nav_limit(obstype=" << msg->nav_limit.obstype << ", direct=" << msg->nav_limit.direct << ", maxspeed=" << std::setprecision(2) << msg->nav_limit.maxspeed << ")";
  const auto diagnostic_input_log_finished = std::chrono::steady_clock::now();

	// 回放支持：如果携带了 curve 数据，先调用 setPlan 设入全局路径
	if (msg->has_curve && !msg->curve.points.empty()) {
		bool ok = setPlan(msg->curve);
		LOG(INFO) << "[onPlanningInput] setPlan from embedded curve: " << (ok ? "success" : "failed") << ", type=" << msg->curve.type << ", points=" << msg->curve.points.size();
	}

	// 检查global_plan是否为空
	if (global_plan_.empty()) {
		LOG(WARNING) << "[onPlanningInput] global_plan_为空! 可能还未收到全局路径(curve)";
    diagnostic_work.observe([&] {
      diagnostic_work.complete("OK", "EMPTY_PATH_WAITING", "", "", "", diagnostic_input.with());
    });
    return;   // 提前结束回调，避免后续操作访问空路径
	}

	// 规划碰撞检测必须使用当前 PlanningInput 的位姿，不能依赖随后到达的
	// onDeciderOutput 才更新成员状态。
	updateVehiclePoseState(msg->robot_pose);

	// ========== [REFACTOR] 规划层不再读写 error_code_，改为读快照 ==========
	// onDeciderOutput 在 computeVelocityCommands 返回后会将 error_code_ 锁存到
	// ctrl_error_code_snapshot_。规划层通过 getError() 读取快照，
	// 不再清零或赋值 error_code_。PlanningResult.error 与控制层诊断一致。
	// ===============================================================

	// 1. 设置全局限制
  const auto diagnostic_global_limit_started = std::chrono::steady_clock::now();
	setGlobalLimit(msg->nav_limit);
  const auto diagnostic_global_limit_finished = std::chrono::steady_clock::now();

	// 2. 执行路径决策和规划。手动模式及自动接管等待期间隔离规划层：
	// 不运行绕障、不修改活动路径，也不生成虚假的障碍物结果。
	bool is_bypass = false;
	bool is_narrow_channel = msg->is_narrow_channel;
	double plan_speed = 0.0;
	int plan_status = 1;
  if (is_handle_control_ || auto_takeover_pending_) {
		obstacle_index_ = -1;
		obstacle_distance_ = -1.0;
		obstacle_static_global_type_ = 0;
		planning_hold_required_ = false;
		planning_hold_reason_ = PlanningHoldReason::NONE;
		LOG_EVERY_N(INFO, 10)
			<< "[规划隔离] mode="
			<< (is_handle_control_ ? "manual" : "auto_takeover_pending")
			<< ", 跳过障碍检测和绕障规划，保持静态路径与零规划速度";
  } else {
    const auto dynamic_decision =
        getDynamicDecisionSnapshot(node_->now());
    const int32_t stop_action =
        ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_STOP;
    const int32_t follow_action =
        ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_FOLLOW;
    const int32_t keep_action =
        ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_KEEP;
    const int32_t overtake_action =
        ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_OVERTAKE;

    const bool stop_decision = dynamic_decision_adapter_enabled_ &&
        dynamic_decision.valid &&
        (dynamic_decision.need_stop || dynamic_decision.action == stop_action);
    const bool follow_decision = dynamic_decision_adapter_enabled_ &&
        dynamic_decision.valid && dynamic_decision.action == follow_action;
    const bool allow_original = !dynamic_decision_adapter_enabled_ ||
        (dynamic_decision.valid &&
         (dynamic_decision.action == keep_action ||
          dynamic_decision.action == overtake_action) &&
         dynamic_decision.allow_avoidance);

    if (allow_original) {
      plan_status = pathDeciderAndPlanning(is_bypass, is_narrow_channel,
                                           plan_speed, msg->robot_pose);
      setDynamicDecisionGateState(
          dynamic_decision_adapter_enabled_
              ? DynamicDecisionGateState::ALLOW_ORIGINAL_PLANNING
              : DynamicDecisionGateState::DISABLED,
          dynamic_decision_adapter_enabled_ ? "KEEP/OVERTAKE"
                                            : "adapter disabled");
      if (dynamic_decision_adapter_enabled_) {
        LOG_EVERY_N(INFO, 10)
            << "[DYNAMIC_ALLOW] action=" << dynamic_decision.action
            << ", sequence=" << dynamic_decision.sequence
            << ", original_planning_executed=1";
      }
    } else {
      bool mutation_attempted = false;
      double original_safe_speed = 0.0;
      int original_status = 1;
      if (!stop_decision) {
        original_status = runPlanningWithoutPathMutation(
            is_bypass, is_narrow_channel, original_safe_speed,
            msg->robot_pose, mutation_attempted);
      }

      if (stop_decision) {
        plan_status = 1;
        plan_speed = 0.0;
        is_bypass = is_avoid_;
        // STOP分支没有执行本周期碰撞检测，显式清空障碍快照，避免对外
        // 发布上一周期的陈旧障碍物索引和距离。
        obstacle_index_ = -1;
        obstacle_distance_ = -1.0;
        obstacle_static_global_type_ = 0;
        setDynamicDecisionGateState(DynamicDecisionGateState::HOLD_STOP,
                                    "STOP decision");
        LOG_EVERY_N(WARNING, 10)
            << "[DYNAMIC_STOP] target=" << dynamic_decision.target_id
            << ", sequence=" << dynamic_decision.sequence
            << ", reason=" << dynamic_decision.reason
            << ", path_generation_skipped=1";
      } else if (follow_decision) {
        // FOLLOW保留原碰撞检测与安全速度；原规划要求制动或试图生成绕障
        // 路径时必须停车，只有当前路径安全时才按更严格速度跟车。
        if (original_status != 0 || mutation_attempted) {
          plan_status = 1;
          plan_speed = 0.0;
        } else {
          plan_status = 0;
          plan_speed = std::min(std::max(0.0, original_safe_speed),
                                std::max(0.0, dynamic_decision.target_speed));
        }
        setDynamicDecisionGateState(DynamicDecisionGateState::HOLD_FOLLOW,
                                    "FOLLOW decision");
        LOG_EVERY_N(INFO, 10)
            << "[DYNAMIC_FOLLOW] target=" << dynamic_decision.target_id
            << ", original_safe_speed=" << original_safe_speed
            << ", decision_speed=" << dynamic_decision.target_speed
            << ", final_speed=" << plan_speed
            << ", original_status=" << original_status
            << ", path_mutation_blocked=" << mutation_attempted
            << ", sequence=" << dynamic_decision.sequence;
      } else {
        const bool has_received_decision =
            dynamic_decision.receive_time.nanoseconds() != 0;
        const bool hold_when_missing = has_received_decision
            ? dynamic_decision_stop_on_timeout_
            : dynamic_decision_stop_without_decision_;
        plan_status = original_status;
        plan_speed = original_safe_speed;
        if (mutation_attempted) {
          if (hold_when_missing) {
            plan_status = 1;
            plan_speed = 0.0;
            setDynamicDecisionGateState(
                DynamicDecisionGateState::HOLD_NO_DECISION,
                dynamic_decision.valid ? "decision prohibits avoidance"
                                       : "no fresh matching decision");
          } else {
            // 明确关闭缺失/超时停车策略时，保持原系统兼容行为，重新
            // 打开路径生成权限并执行原规划。
            plan_status = pathDeciderAndPlanning(
                is_bypass, is_narrow_channel, plan_speed, msg->robot_pose);
            setDynamicDecisionGateState(
                DynamicDecisionGateState::ALLOW_ORIGINAL_PLANNING,
                "missing-decision hold disabled");
          }
        } else {
          setDynamicDecisionGateState(DynamicDecisionGateState::NORMAL,
                                      "original checks preserved; no mutation");
        }
        LOG_EVERY_N(WARNING, 10)
            << "[DYNAMIC_GATE] action=" << dynamic_decision.action
            << ", valid=" << dynamic_decision.valid
            << ", original_status=" << original_status
            << ", original_safe_speed=" << original_safe_speed
            << ", path_mutation_blocked=" << mutation_attempted
            << ", final_status=" << plan_status
            << ", final_speed=" << plan_speed;
      }
    }
	}

	// ========== [BUG FIX] 恢复控制层面错误码（已废弃） ==========
	// [REFACTOR] 此代码块已过时。pathDeciderAndPlanning 不再清零 error_code_，
	// 控制层错误码通过 ctrl_error_code_snapshot_ 锁存，规划层只读。
	// 保留此处标记便于代码审查，下一版本可彻底删除。
	// ==========================================================

	// 3. 获取局部路径
	std::vector<geometry_msgs::msg::PoseStamped> local_plan_path;
	getLocalPath(local_plan_path);

	// 4. 获取障碍物信息
	int vehicle_point_index = -1;
	int obstacle_index = -1;
	double obstacle_distance = -1.0;
	getObstacleInfo(vehicle_point_index, obstacle_index, obstacle_distance);

	// 5. 检查是否到达目标
	bool goal_reached = isGoalReached();

	// 6. 获取错误码（从控制层锁存的快照读取）
	int error_code = getError();

	// 7. 组装 PlanningResult 消息
	ld_decider_msgs::msg::PlanningResult result;
	result.header.stamp = node_->now();
	result.header.frame_id = "map";
	result.result_stage = ld_decider_msgs::msg::PlanningResult::PLANNING_STAGE;
	result.goal_reached = goal_reached;
	result.error_code = error_code;
	result.plan_status = plan_status;
	result.plan_speed = plan_speed;
	result.vehicle_point_index = vehicle_point_index;
	result.obstacle_index = obstacle_index;
	result.obstacle_distance = obstacle_distance;
	result.is_bypass = is_bypass;
	result.compute_result_valid = ctrl_compute_result_valid_;
	result.compute_success = ctrl_compute_success_snapshot_;
	result.compute_stamp = ctrl_compute_stamp_;
	result.compute_sequence = ctrl_compute_sequence_;

	// 8. 转换 local_plan_path 为 nav_msgs::msg::Path
	result.local_path.header.stamp = node_->now();
	result.local_path.header.frame_id = "map";
	result.local_path.poses = local_plan_path;

	// 9. 发布 PlanningResult 给 move_base
	LOG(INFO) << "[onPlanningInput] 发布PlanningResult: goal_reached=" << result.goal_reached
		<< ", error=" << result.error_code
		<< ", plan_status=" << result.plan_status
		<< "(" << (result.plan_status == 0 ? "正常" : "制动") << ")"
		<< ", plan_speed=" << std::fixed << std::setprecision(3) << result.plan_speed
		<< ", bypass=" << result.is_bypass
		<< ", obs_idx=" << result.obstacle_index
		<< ", obs_dist=" << std::fixed << std::setprecision(3) << result.obstacle_distance
		<< ", path_size=" << result.local_path.poses.size();
	last_planning_result_ = result;
	has_last_planning_result_ = true;
	planning_result_pub_->publish(result);
  diagnostic_work.observe([&] {
    const bool valid = std::isfinite(result.plan_speed) && std::isfinite(result.obstacle_distance);
    diagnostic_work.complete(valid ? "OK" : "FAULT", "PLANNING_RESULT_PUBLISHED", "LP",
      valid ? "" : "NON_FINITE_OUTPUT", valid ? "" : "实际规划摘要含非有限数；原输出保持",
      diagnostic_input.with({{"input_log_section_ns", std::to_string(std::chrono::duration_cast<std::chrono::nanoseconds>(
          diagnostic_input_log_finished - diagnostic_input_log_started).count())},
       {"input_log_to_global_limit_ns", std::to_string(std::chrono::duration_cast<std::chrono::nanoseconds>(
          diagnostic_global_limit_started - diagnostic_input_log_finished).count())},
       {"global_limit_section_ns", std::to_string(std::chrono::duration_cast<std::chrono::nanoseconds>(
          diagnostic_global_limit_finished - diagnostic_global_limit_started).count())},
       {"original_has_curve", msg->has_curve ? "true" : "false"},
       {"original_error_code_snapshot", std::to_string(result.error_code)},
       {"original_compute_sequence", std::to_string(result.compute_sequence)},
       {"plan_status", std::to_string(result.plan_status)},
       {"scope", "planning_summary_only; control_snapshot_is_not_new_computation"}}), true, "planning_output");
  });
}

const char* LocalPathPlanner::narrowReferenceStateName(
    NarrowReferenceState state) {
  switch (state) {
    case NarrowReferenceState::NORMAL: return "NORMAL";
    case NarrowReferenceState::ENTERING: return "ENTERING";
    case NarrowReferenceState::ACTIVE: return "ACTIVE";
    case NarrowReferenceState::EXITING: return "EXITING";
    case NarrowReferenceState::HOLD_STOP: return "HOLD_STOP";
  }
  return "UNKNOWN";
}

void LocalPathPlanner::setNarrowReferenceState(
    NarrowReferenceState state, const char* reason) {
  if (narrow_reference_state_ == state) return;
  LOG(INFO) << "[NARROW_STATE] "
            << narrowReferenceStateName(narrow_reference_state_) << " -> "
            << narrowReferenceStateName(state) << ", reason="
            << (reason ? reason : "none")
            << ", active=" << narrow_reference_active_
            << ", enter_count=" << narrow_activation_count_
            << ", exit_count=" << narrow_exit_count_;
  narrow_reference_state_ = state;
}

void LocalPathPlanner::resetNarrowReferenceState() {
  std::lock_guard<std::mutex> lock(narrow_mutex_);
  LOG(INFO) << "[NARROW_RESET] new route/reset, previous_state="
            << narrowReferenceStateName(narrow_reference_state_)
            << ", previous_active=" << narrow_reference_active_
            << ", cached_frame=" << has_narrow_frame_
            << ", route_points=" << route_global_plan_.size();
  has_narrow_frame_ = false;
  latest_narrow_info_ =
      ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg();
  latest_narrow_frame_id_.clear();
  narrow_reference_active_ = false;
  narrow_reference_state_ = NarrowReferenceState::NORMAL;
  narrow_activation_count_ = 0;
  narrow_exit_count_ = 0;
  narrow_active_end_s_ = 0.0;
  narrow_active_range_valid_ = false;
  narrow_active_begin_index_ = 0;
  narrow_active_end_index_ = 0;
  narrow_base_prev_vels_.clear();
  narrow_base_raw_vels_.clear();
  narrow_base_new_vels_.clear();
  narrow_speed_baseline_valid_ = false;
}

void LocalPathPlanner::publishNarrowCenterline(
    const ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg& narrow) {
  if (!narrow_visualization_enabled_ || !node_ ||
      !narrow_safe_centerline_pub_) {
    return;
  }
  nav_msgs::msg::Path path;
  path.header.stamp = node_->now();
  path.header.frame_id = "map";
  path.poses.reserve(narrow.generated_centerline.size());
  for (size_t i = 0; i < narrow.generated_centerline.size(); ++i) {
    const auto& source = narrow.generated_centerline[i];
    geometry_msgs::msg::PoseStamped pose;
    pose.header = path.header;
    pose.pose.position.x = source.x;
    pose.pose.position.y = source.y;
    pose.pose.position.z = 0.0;
    const size_t prev = i == 0 ? 0 : i - 1;
    const size_t next = std::min(i + 1,
                                 narrow.generated_centerline.size() - 1);
    const double yaw = std::atan2(
        narrow.generated_centerline[next].y -
            narrow.generated_centerline[prev].y,
        narrow.generated_centerline[next].x -
            narrow.generated_centerline[prev].x);
    tf2::Quaternion q;
    q.setRPY(0.0, 0.0, yaw);
    pose.pose.orientation = tf2::toMsg(q);
    path.poses.push_back(pose);
  }
  narrow_safe_centerline_pub_->publish(path);
  LOG_EVERY_N(INFO, 20) << "[NARROW_VIZ] safe_centerline points="
                        << path.poses.size();
}

void LocalPathPlanner::publishNarrowEntryMarker(
    const ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg& narrow,
    const std::string& frame_id) {
  if (!narrow_visualization_enabled_ || !node_ || !narrow_entry_marker_pub_) {
    return;
  }

  visualization_msgs::msg::MarkerArray markers;
  visualization_msgs::msg::Marker clear;
  clear.header.stamp = node_->now();
  clear.header.frame_id =
      (frame_id.empty() || frame_id == "/map") ? "map" : frame_id;
  clear.ns = "narrow_entry";
  clear.action = visualization_msgs::msg::Marker::DELETEALL;
  markers.markers.push_back(clear);

  const bool finite = std::isfinite(narrow.entry_center_x) &&
                      std::isfinite(narrow.entry_center_y) &&
                      std::isfinite(narrow.entry_center_yaw);
  if (narrow.entry_center_valid && finite) {
    visualization_msgs::msg::Marker point;
    point.header = clear.header;
    point.ns = "narrow_entry";
    point.id = 0;
    point.type = visualization_msgs::msg::Marker::SPHERE;
    point.action = visualization_msgs::msg::Marker::ADD;
    point.pose.position.x = narrow.entry_center_x;
    point.pose.position.y = narrow.entry_center_y;
    point.pose.position.z = 0.15;
    point.pose.orientation.w = 1.0;
    point.scale.x = point.scale.y = point.scale.z = 0.35;
    point.color.r = narrow.entry_path_ready ? 0.0F : 1.0F;
    point.color.g = narrow.entry_path_ready ? 1.0F : 0.65F;
    point.color.b = 0.0F;
    point.color.a = 0.95F;
    markers.markers.push_back(point);

    visualization_msgs::msg::Marker heading = point;
    heading.id = 1;
    heading.type = visualization_msgs::msg::Marker::ARROW;
    tf2::Quaternion q;
    q.setRPY(0.0, 0.0, narrow.entry_center_yaw);
    heading.pose.orientation = tf2::toMsg(q);
    heading.scale.x = 1.0;
    heading.scale.y = 0.12;
    heading.scale.z = 0.12;
    markers.markers.push_back(heading);

    visualization_msgs::msg::Marker text = point;
    text.id = 2;
    text.type = visualization_msgs::msg::Marker::TEXT_VIEW_FACING;
    text.pose.position.z = 0.75;
    text.scale.x = 0.0;
    text.scale.y = 0.0;
    text.scale.z = 0.32;
    text.color.r = text.color.g = text.color.b = text.color.a = 1.0F;
    text.text = std::string("entry ") +
        (narrow.entry_path_ready ? "READY" : "OBSERVING") +
        " frames=" + std::to_string(narrow.entry_observation_frames) +
        " distance=" + std::to_string(narrow.entry_distance);
    markers.markers.push_back(text);
  }
  narrow_entry_marker_pub_->publish(markers);
}

void LocalPathPlanner::publishNarrowReferencePaths() {
  if (!narrow_visualization_enabled_ || !node_) return;
  const auto stamp = node_->now();
  if (narrow_route_plan_pub_) {
    nav_msgs::msg::Path route;
    route.header.stamp = stamp;
    route.header.frame_id = "map";
    route.poses = route_global_plan_;
    for (auto& pose : route.poses) pose.header = route.header;
    narrow_route_plan_pub_->publish(route);
  }
  if (narrow_fused_static_plan_pub_) {
    nav_msgs::msg::Path fused;
    fused.header.stamp = stamp;
    fused.header.frame_id = "map";
    fused.poses = static_global_plan_;
    for (auto& pose : fused.poses) pose.header = fused.header;
    narrow_fused_static_plan_pub_->publish(fused);
  }
  LOG_EVERY_N(INFO, 20)
      << "[NARROW_VIZ] route_points=" << route_global_plan_.size()
      << ", fused_static_points=" << static_global_plan_.size()
      << ", active=" << narrow_reference_active_;
}

void LocalPathPlanner::publishNarrowExitTransition(
    const NarrowFusionRange& range) {
  if (!narrow_visualization_enabled_ || !node_ ||
      !narrow_exit_transition_pub_ || static_global_plan_.empty() ||
      range.center_end >= static_global_plan_.size() ||
      range.end >= static_global_plan_.size() || range.center_end > range.end) {
    return;
  }
  nav_msgs::msg::Path path;
  path.header.stamp = node_->now();
  path.header.frame_id = "map";
  path.poses.reserve(range.end - range.center_end + 1);
  for (size_t i = range.center_end; i <= range.end; ++i) {
    auto pose = static_global_plan_[i];
    pose.header = path.header;
    path.poses.push_back(pose);
  }
  narrow_exit_transition_pub_->publish(path);
  LOG_EVERY_N(INFO, 20)
      << "[NARROW_VIZ] exit_transition points=" << path.poses.size()
      << ", index=" << range.center_end << ".." << range.end;
}

const char* LocalPathPlanner::dynamicDecisionGateStateName(
    DynamicDecisionGateState state) {
  switch (state) {
    case DynamicDecisionGateState::DISABLED: return "DISABLED";
    case DynamicDecisionGateState::NORMAL: return "NORMAL";
    case DynamicDecisionGateState::HOLD_NO_DECISION: return "HOLD_NO_DECISION";
    case DynamicDecisionGateState::HOLD_STOP: return "HOLD_STOP";
    case DynamicDecisionGateState::HOLD_FOLLOW: return "HOLD_FOLLOW";
    case DynamicDecisionGateState::ALLOW_ORIGINAL_PLANNING:
      return "ALLOW_ORIGINAL_PLANNING";
  }
  return "UNKNOWN";
}

void LocalPathPlanner::setDynamicDecisionGateState(
    DynamicDecisionGateState state, const char* reason) {
  if (dynamic_decision_gate_state_ == state) return;
  LOG(INFO) << "[DYNAMIC_GATE] "
            << dynamicDecisionGateStateName(dynamic_decision_gate_state_)
            << " -> " << dynamicDecisionGateStateName(state)
            << ", revision=" << dynamic_path_revision_
            << ", reason=" << (reason ? reason : "none");
  dynamic_decision_gate_state_ = state;
}

void LocalPathPlanner::resetDynamicDecisionState(const char* reason) {
  std::lock_guard<std::mutex> lock(dynamic_decision_mutex_);
  latest_dynamic_decision_ = DynamicDecisionSnapshot{};
  recent_dynamic_trajectories_.clear();
  dynamic_last_accepted_sequence_ = 0;
  dynamic_last_path_hash_ = 0;
  ++dynamic_path_revision_;
  dynamic_decision_gate_state_ = dynamic_decision_adapter_enabled_
      ? DynamicDecisionGateState::NORMAL
      : DynamicDecisionGateState::DISABLED;
  LOG(INFO) << "[DYNAMIC_RESET] revision=" << dynamic_path_revision_
            << ", reason=" << (reason ? reason : "none");
}

void LocalPathPlanner::updateDynamicDecisionCache(
    const ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg& msg) {
  if (!dynamic_decision_adapter_enabled_ || !node_) return;
  const auto& behavior = msg.behavior_decision;
  DynamicDecisionSnapshot snapshot;
  snapshot.valid = behavior.decision_valid;
  snapshot.action = behavior.behavior_type;
  snapshot.sequence = behavior.decision_sequence;
  snapshot.source_stamp_ns = behavior.source_trajectory_stamp_ns;
  snapshot.target_speed = behavior.target_speed;
  snapshot.need_stop = behavior.need_stop;
  snapshot.allow_avoidance = behavior.allow_obstacle_avoidance;
  snapshot.target_id = behavior.target_obstacle_id;
  snapshot.reason = behavior.decision_reason;
  snapshot.receive_time = node_->now();
  bool source_valid = false;

  std::lock_guard<std::mutex> lock(dynamic_decision_mutex_);
  // An invalid decision is a valid protocol response (for example, inputs are
  // not synchronized yet).  It has no trajectory stamp to validate.  Store it
  // immediately so a previously valid command cannot remain active, and do
  // not misreport source_stamp=0 as an unknown-stamp transport failure.
  if (!snapshot.valid) {
    latest_dynamic_decision_ = snapshot;
    LOG_EVERY_N(INFO, 10)
        << "[DYNAMIC_DECISION_RX_INVALID] sequence=" << snapshot.sequence
        << ", action=" << snapshot.action
        << ", source_stamp=" << snapshot.source_stamp_ns
        << ", reason=" << snapshot.reason;
    return;
  }
  if (snapshot.sequence < dynamic_last_accepted_sequence_) {
    LOG(WARNING) << "[DYNAMIC_DECISION_REJECT] reason=sequence_rollback"
                 << ", received=" << snapshot.sequence
                 << ", accepted=" << dynamic_last_accepted_sequence_;
    return;
  }
  auto record = std::find_if(recent_dynamic_trajectories_.begin(),
                             recent_dynamic_trajectories_.end(),
      [&](const DynamicTrajectoryRecord& item) {
        return item.stamp_ns == snapshot.source_stamp_ns;
      });
  if (record == recent_dynamic_trajectories_.end()) {
    snapshot.valid = false;
    LOG_EVERY_N(WARNING, 20)
        << "[DYNAMIC_DECISION_REJECT] reason=unknown_stamp, sequence="
        << snapshot.sequence << ", source_stamp=" << snapshot.source_stamp_ns;
  } else {
    snapshot.path_revision = record->path_revision;
    const double source_age =
        (snapshot.receive_time - record->publish_time).seconds();
    if (source_age < 0.0 ||
        source_age > dynamic_decision_message_timeout_) {
      snapshot.valid = false;
      LOG(WARNING) << "[DYNAMIC_DECISION_REJECT] reason=source_timeout"
                   << ", source_age=" << source_age
                   << ", timeout=" << dynamic_decision_message_timeout_;
    } else if (snapshot.path_revision != dynamic_path_revision_) {
      snapshot.valid = false;
      LOG(WARNING) << "[DYNAMIC_DECISION_REJECT] reason=old_revision"
                   << ", decision=" << snapshot.path_revision
                   << ", current=" << dynamic_path_revision_;
    } else {
      source_valid = true;
    }
  }
  if (snapshot.need_stop) {
    snapshot.action = ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_STOP;
    // need_stop 是最高优先级安全字段，但仍必须来自当前有效轨迹请求。
    snapshot.valid = source_valid;
    snapshot.allow_avoidance = false;
    snapshot.target_speed = 0.0;
  }
  if (snapshot.action ==
          ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_FOLLOW &&
      (!std::isfinite(snapshot.target_speed) || snapshot.target_speed < 0.0)) {
    const double invalid_follow_speed = snapshot.target_speed;
    if (snapshot.valid && source_valid) {
      snapshot.action =
          ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_STOP;
      snapshot.need_stop = true;
      snapshot.allow_avoidance = false;
      snapshot.target_speed = 0.0;
    }
    LOG(WARNING) << "[DYNAMIC_DECISION_FALLBACK] reason=invalid_follow_speed"
                 << ", speed=" << invalid_follow_speed
                 << ", fallback_stop=" << snapshot.valid;
  }
  latest_dynamic_decision_ = snapshot;
  if (snapshot.valid) dynamic_last_accepted_sequence_ = snapshot.sequence;
  LOG_EVERY_N(INFO, 10)
      << "[DYNAMIC_DECISION_RX] sequence=" << snapshot.sequence
      << ", source_stamp=" << snapshot.source_stamp_ns
      << ", revision=" << snapshot.path_revision
      << ", action=" << snapshot.action << ", valid=" << snapshot.valid
      << ", target_id=" << snapshot.target_id
      << ", target_speed=" << snapshot.target_speed
      << ", need_stop=" << snapshot.need_stop
      << ", allow_avoidance=" << snapshot.allow_avoidance
      << ", reason=" << snapshot.reason;
}

LocalPathPlanner::DynamicDecisionSnapshot
LocalPathPlanner::getDynamicDecisionSnapshot(const rclcpp::Time& now) {
  std::lock_guard<std::mutex> lock(dynamic_decision_mutex_);
  DynamicDecisionSnapshot snapshot = latest_dynamic_decision_;
  if (!snapshot.valid) return snapshot;
  const double age = (now - snapshot.receive_time).seconds();
  if (age < 0.0 || age > dynamic_decision_message_timeout_ ||
      snapshot.path_revision != dynamic_path_revision_) {
    snapshot.valid = false;
    LOG_EVERY_N(WARNING, 20)
        << "[DYNAMIC_DECISION_REJECT] reason="
        << (snapshot.path_revision != dynamic_path_revision_
                ? "old_revision" : "timeout")
        << ", age=" << age << ", decision_revision="
        << snapshot.path_revision << ", current_revision="
        << dynamic_path_revision_;
  }
  return snapshot;
}

void LocalPathPlanner::computeDynamicDecisionTrajWindow(
    size_t& start_index, size_t& point_count) const {
  if (global_plan_.empty()) {
    start_index = 0;
    point_count = 0;
    return;
  }

  const size_t nearest_index = std::min(
      static_cast<size_t>(point_index_nearest), global_plan_.size() - 1);
  const double resolution = path_resolution_ > 1e-6 ? path_resolution_ : 0.05;
  const size_t requested_history_points = static_cast<size_t>(std::ceil(
      dynamic_decision_history_distance_ / resolution));
  start_index = nearest_index > requested_history_points
                    ? nearest_index - requested_history_points
                    : 0;
  const size_t actual_history_points = nearest_index - start_index;
  const double base = direct_ == 2 ? cfg_obs_dist_back : cfg_obs_dist;
  size_t forward_point_count = static_cast<size_t>(std::ceil(
      std::max(0.0, base + dynamic_decision_preview_margin_) / resolution));
  forward_point_count = std::max<size_t>(10, forward_point_count);

  // Keep the original forward preview unchanged and prepend history behind
  // the ego projection.  This prevents the ego from being projected onto the
  // first endpoint, which local_decision correctly treats as invalid.
  point_count = std::min(actual_history_points + forward_point_count,
                         global_plan_.size() - start_index);
}

void LocalPathPlanner::publishDynamicDecisionTrajectory() {
  if (!dynamic_decision_adapter_enabled_ || !node_ ||
      !dynamic_decision_trajectory_pub_ || global_plan_.empty()) return;

  uint64_t path_hash = 1469598103934665603ULL;
  for (const auto& point : global_plan_) {
    const int64_t x = static_cast<int64_t>(
        std::llround(point.pose.position.x * 1000.0));
    const int64_t y = static_cast<int64_t>(
        std::llround(point.pose.position.y * 1000.0));
    path_hash ^= static_cast<uint64_t>(x);
    path_hash *= 1099511628211ULL;
    path_hash ^= static_cast<uint64_t>(y);
    path_hash *= 1099511628211ULL;
  }
  uint64_t current_revision = 0;
  {
    std::lock_guard<std::mutex> lock(dynamic_decision_mutex_);
    if (dynamic_last_path_hash_ != 0 && path_hash != dynamic_last_path_hash_) {
      ++dynamic_path_revision_;
      latest_dynamic_decision_.valid = false;
      recent_dynamic_trajectories_.clear();
      LOG(INFO) << "[DYNAMIC_PATH_REVISION] path geometry changed, revision="
                << dynamic_path_revision_;
    }
    dynamic_last_path_hash_ = path_hash;
    current_revision = dynamic_path_revision_;
  }

  ld_planning_msgs::msg::TrajectoryInfos msg;
  msg.header.stamp = node_->now();
  msg.header.frame_id = "map";
  if (chassistype_ == 10) {
    msg.chassis_type.type = ld_planning_msgs::msg::ChassisType::DIFFERENTIAL;
  } else {
    msg.chassis_type.type = ld_planning_msgs::msg::ChassisType::ACKERMAN;
  }
  msg.run_direction_type.type = direct_ == 2
      ? ld_planning_msgs::msg::RunDirectionType::REVERSE
      : ld_planning_msgs::msg::RunDirectionType::FORWARD;
  size_t start_index = 0;
  size_t point_count = 0;
  computeDynamicDecisionTrajWindow(start_index, point_count);
  const size_t nearest_index = std::min(
      static_cast<size_t>(point_index_nearest), global_plan_.size() - 1);
  const double history_resolution =
      path_resolution_ > 1e-6 ? path_resolution_ : 0.05;
  const size_t requested_history_points = static_cast<size_t>(std::ceil(
      dynamic_decision_history_distance_ / history_resolution));
  const size_t actual_history_points = nearest_index - start_index;
  size_t synthetic_history_points =
      requested_history_points > actual_history_points
          ? requested_history_points - actual_history_points
          : 0;

  // A newly received route commonly starts exactly at the ego pose.  In that
  // case there are no source points behind nearest_index=0, so merely moving
  // start_index backwards cannot put the ego projection inside the polyline.
  // Extrapolate only the dynamic-decision input; never mutate global_plan_ or
  // the trajectory sent to the controller.
  if (synthetic_history_points > 0 && global_plan_.size() >= 2) {
    const auto& first = global_plan_.front().pose;
    size_t tangent_index = 1;
    double tangent_x = 0.0;
    double tangent_y = 0.0;
    double tangent_norm = 0.0;
    while (tangent_index < global_plan_.size()) {
      tangent_x = global_plan_[tangent_index].pose.position.x -
                  first.position.x;
      tangent_y = global_plan_[tangent_index].pose.position.y -
                  first.position.y;
      tangent_norm = std::hypot(tangent_x, tangent_y);
      if (tangent_norm > 1e-6) break;
      ++tangent_index;
    }
    if (tangent_norm > 1e-6) {
      tangent_x /= tangent_norm;
      tangent_y /= tangent_norm;
      double planned_velocity = last_speed_set;
      if (global_velocity.getSize() > 0) {
        planned_velocity = global_velocity.getVelocity(0);
      }
      if (direct_ == 2) {
        planned_velocity =
            -std::fmin(std::fabs(planned_velocity), cfg_max_linear_back);
      }
      for (size_t offset = synthetic_history_points; offset > 0; --offset) {
        ld_planning_msgs::msg::TrajectoryPoint point;
        point.header = msg.header;
        point.pose = first;
        const double distance =
            static_cast<double>(offset) * history_resolution;
        point.pose.position.x -= tangent_x * distance;
        point.pose.position.y -= tangent_y * distance;
        point.longitudinal_velocity_mps =
            static_cast<float>(planned_velocity);
        msg.trajectory.points.push_back(point);
      }
    } else {
      LOG_EVERY_N(WARNING, 20)
          << "[DYNAMIC_TRAJ_HISTORY_REJECT] reason=degenerate_path_start"
          << ", requested_points=" << synthetic_history_points
          << ", plan_size=" << global_plan_.size();
      synthetic_history_points = 0;
    }
  } else if (synthetic_history_points > 0) {
    LOG_EVERY_N(WARNING, 20)
        << "[DYNAMIC_TRAJ_HISTORY_REJECT] reason=insufficient_path_points"
        << ", requested_points=" << synthetic_history_points
        << ", plan_size=" << global_plan_.size();
    synthetic_history_points = 0;
  }
  // 决策输入保留规划轨迹的名义速度，避免 STOP/FOLLOW 的控制结果反向把
  // 下一帧决策输入速度清零，形成决策振荡。
  fillTrajectoryPoints(msg, start_index, point_count, false, false);
  msg.destination_info.command =
      ld_planning_msgs::msg::DestinationInfo::ACCURATE_PARKING;
  msg.destination_info.position = goal_pose_;

  const uint64_t stamp_ns =
      static_cast<uint64_t>(msg.header.stamp.sec) * 1000000000ULL +
      static_cast<uint64_t>(msg.header.stamp.nanosec);
  {
    std::lock_guard<std::mutex> lock(dynamic_decision_mutex_);
    recent_dynamic_trajectories_.push_back(
        {stamp_ns, current_revision, node_->now()});
    while (recent_dynamic_trajectories_.size() >
           dynamic_decision_stamp_cache_size_) {
      recent_dynamic_trajectories_.pop_front();
    }
  }
  dynamic_decision_trajectory_pub_->publish(msg);

  if (dynamic_decision_trajectory_viz_pub_) {
    nav_msgs::msg::Path path;
    path.header = msg.header;
    path.poses.reserve(msg.trajectory.points.size());
    for (const auto& point : msg.trajectory.points) {
      PoseStamped pose;
      pose.header = path.header;
      pose.pose = point.pose;
      path.poses.push_back(pose);
    }
    dynamic_decision_trajectory_viz_pub_->publish(path);
  }
  LOG_EVERY_N(INFO, 20)
      << "[DYNAMIC_TRAJ_TX] stamp=" << stamp_ns
      << ", revision=" << current_revision
      << ", base_lookahead=" << (direct_ == 2 ? cfg_obs_dist_back : cfg_obs_dist)
      << ", preview_margin=" << dynamic_decision_preview_margin_
      << ", history_distance=" << dynamic_decision_history_distance_
      << ", nearest_index="
      << std::min(static_cast<size_t>(point_index_nearest),
                  global_plan_.size() - 1)
      << ", history_points="
      << actual_history_points
      << ", synthetic_history_points=" << synthetic_history_points
      << ", start_index=" << start_index << ", point_count=" << point_count
      << ", published_point_count=" << msg.trajectory.points.size()
      << ", plan_size=" << global_plan_.size();
}

void LocalPathPlanner::publishDynamicDecisionStatus() {
  if (!dynamic_decision_adapter_enabled_ || !node_ ||
      !dynamic_decision_status_viz_pub_) return;

  const auto snapshot = getDynamicDecisionSnapshot(node_->now());
  std::string label = "NO_DECISION";
  float red = 1.0F, green = 0.55F, blue = 0.0F;  // 无效/超时：橙色
  if (snapshot.valid) {
    switch (snapshot.action) {
      case ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_STOP:
        label = "STOP"; red = 1.0F; green = 0.0F; blue = 0.0F; break;
      case ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_FOLLOW:
        label = "FOLLOW"; red = 1.0F; green = 1.0F; blue = 0.0F; break;
      case ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_KEEP:
        label = "KEEP"; red = 0.0F; green = 1.0F; blue = 0.0F; break;
      case ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_OVERTAKE:
        label = "OVERTAKE"; red = 0.0F; green = 0.35F; blue = 1.0F; break;
      default: label = "UNKNOWN"; break;
    }
  }

  geometry_msgs::msg::Point anchor;
  if (!global_plan_.empty()) {
    const size_t index = std::min(static_cast<size_t>(point_index_nearest),
                                  global_plan_.size() - 1);
    anchor = global_plan_[index].pose.position;
  }

  visualization_msgs::msg::MarkerArray markers;
  visualization_msgs::msg::Marker sphere;
  sphere.header.stamp = node_->now();
  sphere.header.frame_id = "map";
  sphere.ns = "dynamic_decision_status";
  sphere.id = 0;
  sphere.type = visualization_msgs::msg::Marker::SPHERE;
  sphere.action = visualization_msgs::msg::Marker::ADD;
  sphere.pose.position = anchor;
  sphere.pose.position.z += 1.0;
  sphere.pose.orientation.w = 1.0;
  sphere.scale.x = sphere.scale.y = sphere.scale.z = 0.45;
  sphere.color.r = red;
  sphere.color.g = green;
  sphere.color.b = blue;
  sphere.color.a = 0.9F;
  markers.markers.push_back(sphere);

  visualization_msgs::msg::Marker text_marker = sphere;
  text_marker.id = 1;
  text_marker.type = visualization_msgs::msg::Marker::TEXT_VIEW_FACING;
  text_marker.pose.position.z += 0.6;
  text_marker.scale.x = 0.0;
  text_marker.scale.y = 0.0;
  text_marker.scale.z = 0.45;
  text_marker.color.a = 1.0F;
  text_marker.text = "Dynamic: " + label + " | Gate: " +
      dynamicDecisionGateStateName(dynamic_decision_gate_state_) +
      " | Seq: " + std::to_string(snapshot.sequence);
  markers.markers.push_back(text_marker);
  dynamic_decision_status_viz_pub_->publish(markers);
}

void LocalPathPlanner::narrowPassageCallback(
    const ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg::SharedPtr msg) {
  if (!msg || !node_) return;
  if (dynamic_decision_adapter_enabled_ &&
      dynamic_decision_topic_ == narrow_topic_) {
    updateDynamicDecisionCache(*msg);
  }
  const auto& narrow = msg->scene_recognition.narrow_passage_info;
  if (narrow_adapter_enabled_) {
    const rclcpp::Time receive_time = node_->now();
    double callback_gap = 0.0;
    {
      std::lock_guard<std::mutex> lock(narrow_mutex_);
      if (has_narrow_frame_) {
        callback_gap = (receive_time - latest_narrow_stamp_).seconds();
      }
      latest_narrow_info_ = narrow;
      latest_narrow_frame_id_ = msg->header.frame_id;
      latest_narrow_stamp_ = receive_time;
      has_narrow_frame_ = true;
    }
    if (callback_gap > narrow_message_timeout_) {
      LOG(WARNING) << "[NARROW_RX_DELAY] callback_gap=" << callback_gap
                   << ", timeout=" << narrow_message_timeout_
                   << ", topic=" << narrow_topic_;
    }
    // Visualization publication is intentionally outside narrow_mutex_.
    // Planning only needs the lightweight cached narrow-passage fields and
    // must not wait for DDS publication.
    if (msg->header.frame_id.empty() || msg->header.frame_id == "map" ||
        msg->header.frame_id == "/map") {
      publishNarrowCenterline(narrow);
      publishNarrowEntryMarker(narrow, msg->header.frame_id);
    } else {
      LOG_EVERY_N(WARNING, 20)
          << "[NARROW_VIZ] skip centerline with non-map frame: "
          << msg->header.frame_id;
    }
  }
  LOG_EVERY_N(INFO, 20)
      << "[NARROW_RX] frame=" << msg->header.frame_id
      << ", passage_id=" << narrow.narrow_passage_id
      << ", is_narrow=" << narrow.is_narrow_passage
      << ", points=" << narrow.generated_centerline.size()
      << ", passable=" << narrow.passable
      << ", geometry=" << narrow.geometry_passable
      << ", kinematic=" << narrow.kinematic_passable
      << ", need_stop=" << narrow.need_stop
      << ", static_blocked=" << narrow.static_intrusion_blocked
      << ", recommended_speed=" << narrow.recommended_speed
      << ", safe_speed=" << narrow.safe_speed_limit;
  const bool entry_finite = std::isfinite(narrow.entry_s) &&
      std::isfinite(narrow.entry_distance) &&
      std::isfinite(narrow.entry_center_x) &&
      std::isfinite(narrow.entry_center_y) &&
      std::isfinite(narrow.entry_center_yaw) &&
      std::isfinite(narrow.entry_path_start_s);
  double entry_to_centerline = -1.0;
  if (narrow.entry_center_valid && !narrow.generated_centerline.empty() &&
      entry_finite) {
    entry_to_centerline = std::hypot(
        narrow.entry_center_x - narrow.generated_centerline.front().x,
        narrow.entry_center_y - narrow.generated_centerline.front().y);
  }
  LOG_EVERY_N(INFO, 20)
      << "[NARROW_ENTRY_RX] passage_id=" << narrow.narrow_passage_id
      << ", center_valid=" << narrow.entry_center_valid
      << ", path_ready=" << narrow.entry_path_ready
      << ", entry_s=" << narrow.entry_s
      << ", entry_distance=" << narrow.entry_distance
      << ", entry_xy_yaw=(" << narrow.entry_center_x << ","
      << narrow.entry_center_y << "," << narrow.entry_center_yaw << ")"
      << ", path_start_s=" << narrow.entry_path_start_s
      << ", observation_frames=" << narrow.entry_observation_frames
      << ", first_centerline_gap=" << entry_to_centerline
      << ", finite=" << entry_finite
      << ", compatibility_mode=diagnostic_only";
  if (narrow.entry_center_valid && !entry_finite) {
    LOG_EVERY_N(WARNING, 20)
        << "[NARROW_ENTRY_REJECT] diagnostic only: non-finite entry fields; "
        << "legacy narrow-passage logic remains active";
  }
}

void LocalPathPlanner::dynamicDecisionCallback(
    const ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg::SharedPtr msg) {
  if (!msg || !node_) return;
  updateDynamicDecisionCache(*msg);
}

bool LocalPathPlanner::buildFusedNarrowPlan(
    const ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg& narrow,
    std::vector<PoseStamped>* fused, NarrowFusionRange* range) const {
  if (!fused || !range || route_global_plan_.size() < 2 ||
      route_global_plan_s_.size() != route_global_plan_.size() ||
      narrow.generated_centerline.size() < 2) {
    LOG(ERROR) << "[NARROW_REJECT] invalid input: fused=" << (fused != nullptr)
               << ", range=" << (range != nullptr)
               << ", route_points=" << route_global_plan_.size()
               << ", route_s=" << route_global_plan_s_.size()
               << ", center_points="
               << narrow.generated_centerline.size();
    return false;
  }

  const auto& center = narrow.generated_centerline;
  std::vector<double> projected_s;
  projected_s.reserve(center.size());
  size_t first_segment = 0;
  for (size_t j = 0; j < center.size(); ++j) {
    const size_t prev = (j == 0) ? 0 : j - 1;
    const size_t next = std::min(j + 1, center.size() - 1);
    const double heading = std::atan2(center[next].y - center[prev].y,
                                      center[next].x - center[prev].x);
    const PathProjection projection = projectToPath(
        center[j].x, center[j].y, heading, route_global_plan_,
        route_global_plan_s_, first_segment, narrow_max_heading_error_);
    if (!projection.valid ||
        projection.distance > narrow_max_projection_distance_ ||
        projection.distance > narrow_max_lateral_offset_) {
      LOG(ERROR) << "[NARROW_REJECT] projection failed: point=" << j
                 << ", xy=(" << center[j].x << "," << center[j].y << ")"
                 << ", yaw=" << heading
                 << ", valid=" << projection.valid
                 << ", nearest_distance=" << projection.nearest_distance
                 << ", heading_error=" << projection.nearest_heading_error
                 << ", max_projection=" << narrow_max_projection_distance_
                 << ", max_lateral=" << narrow_max_lateral_offset_
                 << ", max_heading=" << narrow_max_heading_error_
                 << ", search_from_segment=" << first_segment;
      return false;
    }
    if (!projected_s.empty() &&
        projection.path_s + 1e-3 < projected_s.back()) {
      LOG(ERROR) << "[NARROW_REJECT] non-monotonic projection: point=" << j
                 << ", xy=(" << center[j].x << "," << center[j].y << ")"
                 << ", projected_s=" << projection.path_s
                 << ", previous_s=" << projected_s.back()
                 << ", segment=" << projection.segment;
      return false;
    }
    projected_s.push_back(projection.path_s);
    first_segment = projection.segment;
  }
  if (projected_s.back() - projected_s.front() < 0.1) {
    LOG(ERROR) << "[NARROW_REJECT] projected centerline too short: start_s="
               << projected_s.front() << ", end_s=" << projected_s.back()
               << ", points=" << projected_s.size();
    return false;
  }

  const double start_s = projected_s.front();
  const double center_end_s = projected_s.back();
  const auto begin_it = std::lower_bound(route_global_plan_s_.begin(),
                                         route_global_plan_s_.end(), start_s);
  const auto center_end_it = std::lower_bound(
      route_global_plan_s_.begin(), route_global_plan_s_.end(), center_end_s);
  range->begin = std::min(
      static_cast<size_t>(std::distance(route_global_plan_s_.begin(), begin_it)),
      route_global_plan_.size() - 1);
  range->center_end = std::min(
      static_cast<size_t>(
          std::distance(route_global_plan_s_.begin(), center_end_it)),
      route_global_plan_.size() - 1);

  const double requested_exit_s = std::min(
      center_end_s + narrow_exit_blend_distance_,
      route_global_plan_s_.back());
  const auto exit_it = std::lower_bound(route_global_plan_s_.begin(),
                                        route_global_plan_s_.end(),
                                        requested_exit_s);
  range->end = std::min(
      static_cast<size_t>(std::distance(route_global_plan_s_.begin(), exit_it)),
      route_global_plan_.size() - 1);
  if (range->begin >= range->center_end) {
    LOG(ERROR) << "[NARROW_REJECT] invalid centerline fusion range: begin="
               << range->begin << ", center_end=" << range->center_end
               << ", projected_s=" << start_s << ".." << center_end_s;
    return false;
  }

  *fused = route_global_plan_;
  size_t center_index = 0;
  for (size_t i = range->begin; i <= range->center_end; ++i) {
    const double path_s = route_global_plan_s_[i];
    while (center_index + 1 < projected_s.size() &&
           projected_s[center_index + 1] < path_s) {
      ++center_index;
    }
    double target_x = center.back().x;
    double target_y = center.back().y;
    if (i == range->begin) {
      // S 点直接作为融合起点，不再由局部规划做第二次入口渐变。
      target_x = center.front().x;
      target_y = center.front().y;
    } else if (center_index + 1 < projected_s.size()) {
      const double span = projected_s[center_index + 1] -
                          projected_s[center_index];
      const double ratio = span > 1e-6
                               ? std::clamp(
                                     (path_s - projected_s[center_index]) / span,
                                     0.0, 1.0)
                               : 0.0;
      target_x = center[center_index].x + ratio *
          (center[center_index + 1].x - center[center_index].x);
      target_y = center[center_index].y + ratio *
          (center[center_index + 1].y - center[center_index].y);
    }

    if (static_global_plan_.size() == fused->size() &&
        narrow_reference_active_ && narrow_max_cycle_path_jump_ > 1e-3) {
      const double dx = target_x - static_global_plan_[i].pose.position.x;
      const double dy = target_y - static_global_plan_[i].pose.position.y;
      const double jump = std::hypot(dx, dy);
      if (jump > narrow_max_cycle_path_jump_) {
        const double scale = narrow_max_cycle_path_jump_ / jump;
        target_x = static_global_plan_[i].pose.position.x + scale * dx;
        target_y = static_global_plan_[i].pose.position.y + scale * dy;
      }
    }
    (*fused)[i].pose.position.x = target_x;
    (*fused)[i].pose.position.y = target_y;
  }

  const double actual_exit_distance =
      route_global_plan_s_[range->end] - center_end_s;
  const bool route_end_truncated =
      requested_exit_s + 1e-6 >= route_global_plan_s_.back() &&
      center_end_s + narrow_exit_blend_distance_ >
          route_global_plan_s_.back() + 1e-6;
  if (range->end <= range->center_end || actual_exit_distance < 1e-3) {
    const double endpoint_gap = std::hypot(
        center.back().x - route_global_plan_.back().pose.position.x,
        center.back().y - route_global_plan_.back().pose.position.y);
    if (endpoint_gap > 0.1) {
      LOG(ERROR) << "[NARROW_EXIT_REJECT] no room for C-E curve: center_end_s="
                 << center_end_s << ", route_end_s="
                 << route_global_plan_s_.back() << ", endpoint_gap="
                 << endpoint_gap;
      return false;
    }
    range->end = range->center_end;
  } else {
    const double c_yaw = std::atan2(
        center.back().y - center[center.size() - 2].y,
        center.back().x - center[center.size() - 2].x);
    const size_t e_prev = range->end > 0 ? range->end - 1 : range->end;
    const size_t e_next = std::min(range->end + 1,
                                   route_global_plan_.size() - 1);
    const double e_yaw = std::atan2(
        route_global_plan_[e_next].pose.position.y -
            route_global_plan_[e_prev].pose.position.y,
        route_global_plan_[e_next].pose.position.x -
            route_global_plan_[e_prev].pose.position.x);
    double c_curvature = 0.0;
    if (center.size() >= 3) {
      const size_t n = center.size();
      c_curvature = signedCurvature(
          center[n - 3].x, center[n - 3].y,
          center[n - 2].x, center[n - 2].y,
          center[n - 1].x, center[n - 1].y);
    }
    double e_curvature = 0.0;
    if (e_prev < range->end && range->end < e_next) {
      e_curvature = signedCurvature(
          route_global_plan_[e_prev].pose.position.x,
          route_global_plan_[e_prev].pose.position.y,
          route_global_plan_[range->end].pose.position.x,
          route_global_plan_[range->end].pose.position.y,
          route_global_plan_[e_next].pose.position.x,
          route_global_plan_[e_next].pose.position.y);
    }
    const double derivative_scale = std::max(
        actual_exit_distance,
        std::hypot(route_global_plan_[range->end].pose.position.x -
                       center.back().x,
                   route_global_plan_[range->end].pose.position.y -
                       center.back().y));
    const double c_vx = derivative_scale * std::cos(c_yaw);
    const double c_vy = derivative_scale * std::sin(c_yaw);
    const double e_vx = derivative_scale * std::cos(e_yaw);
    const double e_vy = derivative_scale * std::sin(e_yaw);
    const double scale2 = derivative_scale * derivative_scale;
    const double c_ax = -std::sin(c_yaw) * c_curvature * scale2;
    const double c_ay = std::cos(c_yaw) * c_curvature * scale2;
    const double e_ax = -std::sin(e_yaw) * e_curvature * scale2;
    const double e_ay = std::cos(e_yaw) * e_curvature * scale2;
    const auto curve_x = QuinticPolynomial::FromBoundary(
        center.back().x, c_vx, c_ax,
        route_global_plan_[range->end].pose.position.x, e_vx, e_ax);
    const auto curve_y = QuinticPolynomial::FromBoundary(
        center.back().y, c_vy, c_ay,
        route_global_plan_[range->end].pose.position.y, e_vy, e_ay);
    const double curve_s0 = route_global_plan_s_[range->center_end];
    const double curve_s1 = route_global_plan_s_[range->end];
    for (size_t i = range->center_end; i <= range->end; ++i) {
      const double t = std::clamp(
          (route_global_plan_s_[i] - curve_s0) /
              std::max(1e-6, curve_s1 - curve_s0),
          0.0, 1.0);
      double target_x = curve_x.evaluate(t);
      double target_y = curve_y.evaluate(t);
      // E 必须严格落回原始静态路径，不能被周期限跳留在上一帧偏移位置。
      if (i != range->end && static_global_plan_.size() == fused->size() &&
          narrow_reference_active_ && narrow_max_cycle_path_jump_ > 1e-3) {
        const double dx = target_x - static_global_plan_[i].pose.position.x;
        const double dy = target_y - static_global_plan_[i].pose.position.y;
        const double jump = std::hypot(dx, dy);
        if (jump > narrow_max_cycle_path_jump_) {
          const double scale = narrow_max_cycle_path_jump_ / jump;
          target_x = static_global_plan_[i].pose.position.x + scale * dx;
          target_y = static_global_plan_[i].pose.position.y + scale * dy;
        }
      }
      (*fused)[i].pose.position.x = target_x;
      (*fused)[i].pose.position.y = target_y;
    }

    double max_curve_curvature = 0.0;
    size_t validation_segment = range->center_end > 1
                                    ? range->center_end - 2
                                    : 0;
    double previous_curve_s = -DBL_MAX;
    for (size_t i = range->center_end; i <= range->end; ++i) {
      const size_t prev = i > 0 ? i - 1 : i;
      const size_t next = std::min(i + 1, fused->size() - 1);
      max_curve_curvature = std::max(
          max_curve_curvature,
          std::fabs(signedCurvature(
              (*fused)[prev].pose.position.x, (*fused)[prev].pose.position.y,
              (*fused)[i].pose.position.x, (*fused)[i].pose.position.y,
              (*fused)[next].pose.position.x, (*fused)[next].pose.position.y)));
      const double heading = std::atan2(
          (*fused)[next].pose.position.y - (*fused)[prev].pose.position.y,
          (*fused)[next].pose.position.x - (*fused)[prev].pose.position.x);
      const auto projection = projectToPath(
          (*fused)[i].pose.position.x, (*fused)[i].pose.position.y, heading,
          route_global_plan_, route_global_plan_s_, validation_segment,
          narrow_max_heading_error_);
      if (!projection.valid ||
          projection.distance > narrow_max_lateral_offset_ ||
          projection.path_s + 1e-3 < previous_curve_s) {
        LOG(ERROR) << "[NARROW_EXIT_REJECT] invalid fitted point: index=" << i
                   << ", valid=" << projection.valid
                   << ", distance=" << projection.distance
                   << ", projected_s=" << projection.path_s
                   << ", previous_s=" << previous_curve_s;
        return false;
      }
      validation_segment = projection.segment;
      previous_curve_s = projection.path_s;
    }
    if (max_curve_curvature > narrow_max_exit_curvature_) {
      // Keep the C-E quintic exit curve even when its diagnostic curvature
      // threshold is exceeded. The threshold is retained for logs only and
      // must no longer reject fusion or trigger HOLD_STOP.
      LOG(WARNING) << "[NARROW_EXIT_CURVATURE_WARN] curvature exceeds "
                      "diagnostic threshold but fusion is accepted: max="
                   << max_curve_curvature << ", threshold="
                   << narrow_max_exit_curvature_ << ", actual_distance="
                   << actual_exit_distance << ", accepted=1";
    }
    LOG_EVERY_N(INFO, 10)
        << "[NARROW_EXIT_CURVE] C_s=" << center_end_s
        << ", E_s=" << route_global_plan_s_[range->end]
        << ", configured_distance=" << narrow_exit_blend_distance_
        << ", actual_distance=" << actual_exit_distance
        << ", min_distance=" << narrow_min_exit_blend_distance_
        << ", route_end_truncated=" << route_end_truncated
        << ", C_xy=(" << center.back().x << "," << center.back().y << ")"
        << ", E_xy=(" << route_global_plan_[range->end].pose.position.x
        << "," << route_global_plan_[range->end].pose.position.y << ")"
        << ", yaw(C/E)=" << c_yaw << "/" << e_yaw
        << ", curvature(C/E/max)=" << c_curvature << "/" << e_curvature
        << "/" << max_curve_curvature;
    if (actual_exit_distance < narrow_min_exit_blend_distance_) {
      LOG_EVERY_N(WARNING, 10)
          << "[NARROW_EXIT_SHORT] route end truncated fitted distance: actual="
          << actual_exit_distance << ", configured_min="
          << narrow_min_exit_blend_distance_;
    }
  }
  // 新一帧中心线的覆盖范围可能缩短。对当前范围之外、上一帧仍有
  // 融合偏移的点也执行周期跳变限制，避免直接跳回原始任务路径。
  if (narrow_reference_active_ && static_global_plan_.size() == fused->size()) {
    for (size_t i = 0; i < fused->size(); ++i) {
      if (i >= range->begin && i <= range->end) continue;
      const double dx = (*fused)[i].pose.position.x -
                        static_global_plan_[i].pose.position.x;
      const double dy = (*fused)[i].pose.position.y -
                        static_global_plan_[i].pose.position.y;
      const double jump = std::hypot(dx, dy);
      if (jump > narrow_max_cycle_path_jump_) {
        const double scale = narrow_max_cycle_path_jump_ / jump;
        (*fused)[i].pose.position.x =
            static_global_plan_[i].pose.position.x + scale * dx;
        (*fused)[i].pose.position.y =
            static_global_plan_[i].pose.position.y + scale * dy;
      }
    }
  }
  return true;
}

void LocalPathPlanner::recomputePathOrientation(
    std::vector<PoseStamped>* path, const NarrowFusionRange& range) const {
  if (!path || path->size() < 2) return;
  const size_t begin = range.begin > 2 ? range.begin - 2 : 0;
  const size_t end = std::min(range.end + 2, path->size() - 1);
  for (size_t i = begin; i <= end; ++i) {
    const size_t prev = i == 0 ? 0 : i - 1;
    const size_t next = std::min(i + 1, path->size() - 1);
    const double yaw = std::atan2(
        (*path)[next].pose.position.y - (*path)[prev].pose.position.y,
        (*path)[next].pose.position.x - (*path)[prev].pose.position.x);
    tf2::Quaternion q;
    q.setRPY(0.0, 0.0, yaw);
    (*path)[i].pose.orientation = tf2::toMsg(q);
  }
}

void LocalPathPlanner::recomputeNarrowCurvature(
    const NarrowFusionRange& range) {
  auto update = [&](sta_nav_msgs::msg::Curve* curve) {
    if (!curve || curve->curs.empty() || static_global_plan_.size() < 3) return;
    const size_t end = std::min(range.end, curve->curs.size() - 1);
    for (size_t i = std::max<size_t>(1, range.begin);
         i <= end && i + 1 < static_global_plan_.size(); ++i) {
      const auto& p0 = static_global_plan_[i - 1].pose.position;
      const auto& p1 = static_global_plan_[i].pose.position;
      const auto& p2 = static_global_plan_[i + 1].pose.position;
      const double yaw0 = std::atan2(p1.y - p0.y, p1.x - p0.x);
      const double yaw1 = std::atan2(p2.y - p1.y, p2.x - p1.x);
      const double ds = std::max(1e-3, std::hypot(p2.x - p0.x, p2.y - p0.y));
      curve->curs[i] = normalizeAngle(yaw1 - yaw0) / ds * 2.0;
    }
  };
  update(&global_velocity.prev_velocity_plan_);
  update(&global_velocity.raw_velocity_plan_);
  update(&global_velocity.new_velocity_plan_);
  LOG_EVERY_N(INFO, 20) << "[NARROW_CURVATURE] updated range="
                        << range.begin << ".." << range.end
                        << ", prev/raw/new sizes="
                        << global_velocity.prev_velocity_plan_.curs.size()
                        << "/" << global_velocity.raw_velocity_plan_.curs.size()
                        << "/" << global_velocity.new_velocity_plan_.curs.size();
}

void LocalPathPlanner::applyNarrowSpeedLimit(
    const ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg& narrow,
    const NarrowFusionRange& range) {
  double limit = std::numeric_limits<double>::infinity();
  if (narrow_use_recommended_speed_ && narrow.recommended_speed > 0.0)
    limit = std::min(limit, narrow.recommended_speed);
  if (narrow_use_safe_speed_limit_ && narrow.rolling_safety_valid &&
      narrow.safe_speed_limit > 0.0)
    limit = std::min(limit, narrow.safe_speed_limit);
  size_t effective_begin = range.begin;
  size_t effective_end = range.end;
  if (narrow_active_range_valid_) {
    effective_begin = std::min(effective_begin, narrow_active_begin_index_);
    effective_end = std::max(effective_end, narrow_active_end_index_);
  }
  if (!narrow_speed_baseline_valid_ ||
      narrow_base_prev_vels_.size() !=
          global_velocity.prev_velocity_plan_.vels.size() ||
      narrow_base_raw_vels_.size() !=
          global_velocity.raw_velocity_plan_.vels.size() ||
      narrow_base_new_vels_.size() !=
          global_velocity.new_velocity_plan_.vels.size()) {
    narrow_base_prev_vels_ = global_velocity.prev_velocity_plan_.vels;
    narrow_base_raw_vels_ = global_velocity.raw_velocity_plan_.vels;
    narrow_base_new_vels_ = global_velocity.new_velocity_plan_.vels;
    narrow_speed_baseline_valid_ = true;
    LOG(INFO) << "[NARROW_SPEED_BASELINE] captured prev/raw/new sizes="
              << narrow_base_prev_vels_.size() << "/"
              << narrow_base_raw_vels_.size() << "/"
              << narrow_base_new_vels_.size();
  }

  auto apply = [&](sta_nav_msgs::msg::Curve* curve,
                   const std::vector<double>& baseline) {
    if (!curve || curve->vels.empty() || baseline.empty()) return;
    const size_t available_size = std::min(curve->vels.size(), baseline.size());
    if (effective_begin >= available_size || effective_begin > effective_end)
      return;
    const size_t end = std::min(effective_end, available_size - 1);
    for (size_t i = effective_begin; i <= end; ++i) {
      const double base_velocity = baseline[i];
      curve->vels[i] = std::copysign(
          std::min(std::fabs(base_velocity), limit), base_velocity);
    }
  };
  apply(&global_velocity.prev_velocity_plan_, narrow_base_prev_vels_);
  apply(&global_velocity.raw_velocity_plan_, narrow_base_raw_vels_);
  apply(&global_velocity.new_velocity_plan_, narrow_base_new_vels_);
  LOG_EVERY_N(INFO, 20)
      << "[NARROW_SPEED] mode="
      << (std::isfinite(limit) ? "limited_from_baseline" : "baseline_restored")
      << ", final_limit=" << limit
      << ", recommended=" << narrow.recommended_speed
      << ", rolling_valid=" << narrow.rolling_safety_valid
      << ", safe_limit=" << narrow.safe_speed_limit
      << ", requested_range=" << range.begin << ".." << range.end
      << ", effective_range=" << effective_begin << ".." << effective_end;
}

bool LocalPathPlanner::restoreRouteReferenceSmoothly() {
  if (route_global_plan_.size() != static_global_plan_.size()) {
    LOG(ERROR) << "[NARROW_RESTORE] size mismatch: route="
               << route_global_plan_.size()
               << ", static=" << static_global_plan_.size();
    return false;
  }
  bool complete = true;
  double max_remaining = 0.0;
  for (size_t i = 0; i < route_global_plan_.size(); ++i) {
    double dx = route_global_plan_[i].pose.position.x -
                static_global_plan_[i].pose.position.x;
    double dy = route_global_plan_[i].pose.position.y -
                static_global_plan_[i].pose.position.y;
    const double distance = std::hypot(dx, dy);
    max_remaining = std::max(max_remaining, distance);
    if (distance > 1e-3) {
      complete = false;
      const double scale = distance > narrow_max_cycle_path_jump_
                               ? narrow_max_cycle_path_jump_ / distance
                               : 1.0;
      static_global_plan_[i].pose.position.x += scale * dx;
      static_global_plan_[i].pose.position.y += scale * dy;
    }
  }
  const size_t all_end = static_global_plan_.empty()
                             ? 0
                             : static_global_plan_.size() - 1;
  NarrowFusionRange all{0, all_end, all_end};
  recomputePathOrientation(&static_global_plan_, all);
  global_plan_ = static_global_plan_;
  publishNarrowReferencePaths();
  LOG_EVERY_N(INFO, 10) << "[NARROW_RESTORE] progress: max_remaining="
                        << max_remaining
                        << ", step_limit=" << narrow_max_cycle_path_jump_
                        << ", points=" << route_global_plan_.size();
  if (complete) {
    static_global_plan_ = route_global_plan_;
    global_plan_ = static_global_plan_;
    global_velocity.prev_velocity_plan_ = route_velocity_plan_;
    global_velocity.velocityPlan(global_velocity.prev_velocity_plan_);
    global_velocity.initializeNewVelocity();
    narrow_reference_active_ = false;
    narrow_base_prev_vels_.clear();
    narrow_base_raw_vels_.clear();
    narrow_base_new_vels_.clear();
    narrow_speed_baseline_valid_ = false;
    setNarrowReferenceState(NarrowReferenceState::NORMAL,
                            "route reference restored");
    LOG(INFO) << "[NARROW_RESTORE] complete: route_points="
              << route_global_plan_.size();
  }
  return true;
}

bool LocalPathPlanner::updateNarrowPassageReference(
    const rclcpp::Time& now, const Pose& vehicle_pose) {
  ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg narrow;
  std::string frame_id;
  rclcpp::Time stamp(0, 0, now.get_clock_type());
  {
    std::lock_guard<std::mutex> lock(narrow_mutex_);
    if (!has_narrow_frame_) {
      LOG_EVERY_N(WARNING, 50)
          << "[NARROW_WAIT] no centerline frame, active="
          << narrow_reference_active_;
      return !narrow_reference_active_;
    }
    narrow = latest_narrow_info_;
    frame_id = latest_narrow_frame_id_;
    stamp = latest_narrow_stamp_;
  }
  const double message_age = (now - stamp).seconds();
  if (message_age > narrow_message_timeout_) {
    if (narrow_reference_active_ && narrow_stop_on_timeout_inside_) {
      setNarrowReferenceState(NarrowReferenceState::HOLD_STOP,
                              "centerline message timeout");
      LOG_EVERY_N(ERROR, 20)
          << "[NARROW_STOP] timeout inside passage: age=" << message_age
          << ", threshold=" << narrow_message_timeout_
          << ", keep_last_safe_path=1";
      return false;
    }
    LOG_EVERY_N(WARNING, 50)
        << "[NARROW_WAIT] stale message outside passage: age=" << message_age
        << ", threshold=" << narrow_message_timeout_;
    return true;
  }

  if (!frame_id.empty() && frame_id != "map" && frame_id != "/map") {
    setNarrowReferenceState(NarrowReferenceState::HOLD_STOP,
                            "centerline frame is not map");
    LOG(ERROR) << "[narrow_adapter] expected map-frame XY, got frame_id="
               << frame_id;
    return false;
  }
  if (!narrow_allow_reverse_ && route_velocity_plan_.limit.direct == 2) {
    LOG_EVERY_N(INFO, 50)
        << "[NARROW_SKIP] reverse route ignored: direct="
        << route_velocity_plan_.limit.direct;
    return true;
  }
  if (!narrow.is_narrow_passage) {
    narrow_activation_count_ = 0;
    if (!narrow_reference_active_) return true;
    // Decision has released the narrow-passage speed limit. Keep the fused
    // geometry until the vehicle passes its end, but restore route speeds now
    // instead of carrying the historical minimum speed through the exit.
    if (narrow_active_range_valid_) {
      NarrowFusionRange active_speed_range{
          narrow_active_begin_index_, narrow_active_end_index_,
          narrow_active_end_index_};
      // is_narrow_passage=false is the authoritative release signal. Do not
      // reuse recommended/safe speed fields that may be left over from the
      // previous narrow frame.
      auto speed_release = narrow;
      speed_release.recommended_speed = 0.0;
      speed_release.rolling_safety_valid = false;
      speed_release.safe_speed_limit = 0.0;
      applyNarrowSpeedLimit(speed_release, active_speed_range);
      LOG_EVERY_N(INFO, 20)
          << "[NARROW_SPEED_RELEASE] is_narrow=0, range="
          << active_speed_range.begin << ".." << active_speed_range.end
          << ", geometry_kept_until_exit=1";
    }
    const PathProjection vehicle_projection = projectToPath(
        vehicle_pose.position.x, vehicle_pose.position.y,
        std::numeric_limits<double>::quiet_NaN(), route_global_plan_,
        route_global_plan_s_, 0, narrow_max_heading_error_);
    if (!vehicle_projection.valid ||
        vehicle_projection.distance > narrow_max_projection_distance_) {
      setNarrowReferenceState(NarrowReferenceState::HOLD_STOP,
                              "vehicle XY cannot project during exit");
      LOG_EVERY_N(ERROR, 20)
          << "[NARROW_STOP] exit vehicle projection failed: xy=("
          << vehicle_pose.position.x << "," << vehicle_pose.position.y << ")"
          << ", valid=" << vehicle_projection.valid
          << ", distance=" << vehicle_projection.nearest_distance
          << ", threshold=" << narrow_max_projection_distance_;
      return false;
    }
    if (vehicle_projection.path_s + 0.2 < narrow_active_end_s_) {
      narrow_exit_count_ = 0;
      LOG_EVERY_N(WARNING, 20)
          << "[NARROW_EXIT_WAIT] decision left passage before vehicle passed "
             "fused C-E end: vehicle_s="
          << vehicle_projection.path_s
          << ", active_end_s=" << narrow_active_end_s_
          << ", keep_last_safe_path=1";
      return true;
    }
    if (++narrow_exit_count_ < narrow_exit_confirm_frames_) {
      LOG_EVERY_N(INFO, 5) << "[NARROW_EXIT_CONFIRM] count="
                           << narrow_exit_count_ << "/"
                           << narrow_exit_confirm_frames_;
      return true;
    }
    setNarrowReferenceState(NarrowReferenceState::EXITING,
                            "exit confirmed");
    return restoreRouteReferenceSmoothly();
  }

  const bool blocked = narrow.need_stop || !narrow.passable ||
      !narrow.geometry_passable || !narrow.kinematic_passable ||
      narrow.static_intrusion_blocked;
  if (blocked) {
    setNarrowReferenceState(NarrowReferenceState::HOLD_STOP,
                            "decision reports passage blocked");
    LOG_EVERY_N(ERROR, 20)
        << "[NARROW_STOP] blocked: passage_id=" << narrow.narrow_passage_id
        << ", passable=" << narrow.passable
        << ", geometry=" << narrow.geometry_passable
        << ", kinematic=" << narrow.kinematic_passable
        << ", need_stop=" << narrow.need_stop
        << ", static_blocked=" << narrow.static_intrusion_blocked
        << ", narrow_reason=" << narrow.narrow_reason
        << ", geometry_failure_xy=(" << narrow.geometry_failure_x << ","
        << narrow.geometry_failure_y << ")"
        << ", kinematic_failure_xy=(" << narrow.kinematic_failure_x << ","
        << narrow.kinematic_failure_y << ")";
    return !narrow_stop_on_invalid_passage_;
  }
  if (narrow.generated_centerline.empty()) {
    // A narrow-passage flag may arrive before the decision module has a
    // usable centerline, or an occasional frame may contain no centerline.
    // Keep the latest active global_plan_ in both cases: before the first
    // fusion it is the vehicle's original plan; after a successful fusion it
    // is the most recent fused plan. An empty centerline alone must not stop.
    narrow_activation_count_ = 0;
    // Geometry remains the latest safe fused plan, while speed follows the
    // current decision frame. This allows 0.1 -> 0.3/0.5 recovery even when
    // the refreshed centerline is temporarily empty.
    if (narrow_reference_active_ && narrow_active_range_valid_) {
      NarrowFusionRange active_speed_range{
          narrow_active_begin_index_, narrow_active_end_index_,
          narrow_active_end_index_};
      applyNarrowSpeedLimit(narrow, active_speed_range);
    }
    setNarrowReferenceState(
        narrow_reference_active_ ? NarrowReferenceState::ACTIVE
                                 : NarrowReferenceState::NORMAL,
        "empty centerline; keep latest global plan");
    LOG_EVERY_N(WARNING, 20)
        << "[NARROW_CENTERLINE_EMPTY_KEEP_PLAN] passage_id="
        << narrow.narrow_passage_id
        << ", centerline_points=0"
        << ", narrow_active=" << narrow_reference_active_
        << ", current_plan_points=" << global_plan_.size()
        << ", action=keep_latest_global_plan_update_speed, request_stop=0";
    return true;
  }
  if (narrow.generated_centerline.size() < 2) {
    setNarrowReferenceState(NarrowReferenceState::HOLD_STOP,
                            "centerline has only one point");
    LOG(ERROR) << "[NARROW_REJECT] centerline has only one point";
    return false;
  }

  size_t vehicle_center_segment = 0;
  double vehicle_center_ratio = 0.0;
  const double vehicle_center_distance = distanceToPolyline(
      vehicle_pose.position.x, vehicle_pose.position.y,
      narrow.generated_centerline, &vehicle_center_segment,
      &vehicle_center_ratio);
  const auto& vehicle_center_begin =
      narrow.generated_centerline[vehicle_center_segment];
  const auto& vehicle_center_end =
      narrow.generated_centerline[vehicle_center_segment + 1];
  const double vehicle_center_heading = std::atan2(
      vehicle_center_end.y - vehicle_center_begin.y,
      vehicle_center_end.x - vehicle_center_begin.x);
  const double vehicle_yaw = tf2::getYaw(vehicle_pose.orientation);
  const double vehicle_center_heading_error = std::fabs(
      normalizeAngle(vehicle_yaw - vehicle_center_heading));
  LOG_EVERY_N(INFO, 10)
      << "[NARROW_VEHICLE_MATCH] vehicle_xy=(" << vehicle_pose.position.x
      << "," << vehicle_pose.position.y << ")"
      << ", center_start=(" << narrow.generated_centerline.front().x << ","
      << narrow.generated_centerline.front().y << ")"
      << ", nearest_segment=" << vehicle_center_segment
      << ", ratio=" << vehicle_center_ratio
      << ", distance=" << vehicle_center_distance
      << ", heading_error=" << vehicle_center_heading_error
      << ", limits(distance/heading)="
      << narrow_max_vehicle_to_fused_path_distance_ << "/"
      << narrow_max_heading_error_;
  if (!std::isfinite(vehicle_center_distance) ||
      vehicle_center_distance >
          narrow_max_vehicle_to_fused_path_distance_ ||
      vehicle_center_heading_error > narrow_max_heading_error_) {
    setNarrowReferenceState(NarrowReferenceState::HOLD_STOP,
                            "vehicle too far from safe centerline");
    LOG(ERROR) << "[NARROW_REJECT] vehicle cannot safely enter centerline: "
               << "distance=" << vehicle_center_distance
               << ", distance_limit="
               << narrow_max_vehicle_to_fused_path_distance_
               << ", heading_error=" << vehicle_center_heading_error
               << ", heading_limit=" << narrow_max_heading_error_
               << ", keep_last_safe_path=" << narrow_reference_active_;
    return false;
  }

  narrow_exit_count_ = 0;
  if (!narrow_reference_active_ &&
      ++narrow_activation_count_ < narrow_activation_confirm_frames_) {
    setNarrowReferenceState(NarrowReferenceState::ENTERING,
                            "waiting activation confirmation");
    LOG(INFO) << "[NARROW_ENTER_CONFIRM] count=" << narrow_activation_count_
              << "/" << narrow_activation_confirm_frames_
              << ", passage_id=" << narrow.narrow_passage_id;
    return true;
  }

  std::vector<PoseStamped> fused;
  NarrowFusionRange range;
  if (!buildFusedNarrowPlan(narrow, &fused, &range)) {
    setNarrowReferenceState(NarrowReferenceState::HOLD_STOP,
                            "XY projection/fusion rejected");
    return false;
  }
  double max_lateral_shift = 0.0;
  for (size_t i = range.begin; i <= range.end; ++i) {
    max_lateral_shift = std::max(
        max_lateral_shift,
        std::hypot(fused[i].pose.position.x -
                       route_global_plan_[i].pose.position.x,
                   fused[i].pose.position.y -
                       route_global_plan_[i].pose.position.y));
  }
  NarrowFusionRange affected_range = range;
  if (narrow_active_range_valid_) {
    affected_range.begin = std::min(affected_range.begin,
                                    narrow_active_begin_index_);
    affected_range.end = std::max(affected_range.end,
                                  narrow_active_end_index_);
  }
  recomputePathOrientation(&fused, affected_range);
  static_global_plan_.swap(fused);
  global_plan_ = static_global_plan_;
  const double current_end_s = route_global_plan_s_[range.end];
  narrow_active_end_s_ = narrow_reference_active_
                             ? std::max(narrow_active_end_s_, current_end_s)
                             : current_end_s;
  narrow_active_begin_index_ = affected_range.begin;
  narrow_active_end_index_ = affected_range.end;
  narrow_active_range_valid_ = true;
  recomputeNarrowCurvature(affected_range);
  applyNarrowSpeedLimit(narrow, range);
  narrow_reference_active_ = true;
  setNarrowReferenceState(NarrowReferenceState::ACTIVE,
                          "centerline fusion applied");
  publishNarrowReferencePaths();
  publishNarrowExitTransition(range);
  LOG_EVERY_N(INFO, 10)
      << "[NARROW_FUSION] passage_id=" << narrow.narrow_passage_id
      << ", center_points=" << narrow.generated_centerline.size()
      << ", route_points=" << route_global_plan_.size()
      << ", range=" << range.begin << ".." << range.center_end << ".."
      << range.end
      << ", range_s=" << route_global_plan_s_[range.begin] << ".."
      << route_global_plan_s_[range.center_end] << ".."
      << route_global_plan_s_[range.end]
      << ", max_lateral_shift=" << max_lateral_shift
      << ", recommended_speed=" << narrow.recommended_speed
      << ", safe_speed=" << narrow.safe_speed_limit;
  return true;
}

// DeciderOutput 话题回调
void LocalPathPlanner::onDeciderOutput(
    const ld_decider_msgs::msg::DeciderOutput::SharedPtr msg) {
  et7_diagnostics::Work diagnostic_work(module_diagnostics_, "local_planner", "CONTROL_COMPUTE", 0.5);
  local_path_planner_diagnostics::InputObservation diagnostic_input;
  diagnostic_work.observe([&] {
    diagnostic_input.capture(diagnostic_work, "decider_output", msg->header, node_->get_clock());
  });
  diagnostic_work.observe([&] {
    const auto & p = msg->robot_pose.position;
    const auto & q = msg->robot_pose.orientation;
    const auto & target = msg->target_pose.position;
    const bool finite = std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z) &&
      std::isfinite(q.x) && std::isfinite(q.y) && std::isfinite(q.z) && std::isfinite(q.w) &&
      std::isfinite(target.x) && std::isfinite(target.y) && std::isfinite(target.z) &&
      std::isfinite(msg->target_speed);
    if (diagnostic_input.mayRecheck(finite)) diagnostic_work.condition("decider_input_finite", finite, "LP", "NON_FINITE_DECIDER_INPUT",
      "实际DeciderOutput必要几何/速度含非有限数；原输入和业务执行保持",
      {{"scope", "finite_geometry_and_speed_only; no_request_pairing_or_age_claim"},
       {"source_stamp_sec", std::to_string(msg->header.stamp.sec)},
       {"source_stamp_nanosec", std::to_string(msg->header.stamp.nanosec)}});
  });
  std::lock_guard<std::mutex> lock(movebase_interface_mutex_);

  // 快照到达标志（短临界区，避免与 controlFeedbackCallback 死锁）
  bool ctrl_reached_snap;
  bool plan_reached_snap;
  {
    std::lock_guard<std::mutex> lk(reached_flags_mutex_);
    ctrl_reached_snap = control_reached_;
    plan_reached_snap = planning_reached_;
  }

  // 控制反馈到达：立即停止发布 Topic，等待 setPlan 下发新任务
  if (ctrl_reached_snap) {
	  LOG(INFO) << "[onDeciderOutput] control_reached_=true，跳过 computeVelocityCommands "
		  << "与 publishTrajectoryInfos（控制模块已自行停车）";
    diagnostic_work.observe([&] {
      diagnostic_work.complete("OK", "CONTROL_REACHED_IDLE", "", "", "", diagnostic_input.with());
    });
    return;
  }

  LOG(INFO) << "[onDeciderOutput] 收到决策输出: target_speed=" << std::fixed << std::setprecision(3) << msg->target_speed
	  << ", is_stop=" << msg->is_stop
	  << ", robot(" << std::setprecision(2) << msg->robot_pose.position.x << "," << msg->robot_pose.position.y << ")"
	  << ", target(" << msg->target_pose.position.x << "," << msg->target_pose.position.y << ")"
	  << ", planning_reached=" << (plan_reached_snap ? 1 : 0);

  // 检查global_plan是否为空
  if (global_plan_.empty()) {
	  LOG(WARNING) << "[onDeciderOutput] global_plan_为空! 跳过computeVelocityCommands";
    diagnostic_work.observe([&] {
      diagnostic_work.complete("OK", "EMPTY_PATH_WAITING", "", "", "", diagnostic_input.with());
    });
    return;
  }

  // 1. 缓存 DeciderOutput 参数（供 publishTrajectoryInfos 使用）
  decider_target_speed_ = msg->target_speed;
  decider_is_stop_ = msg->is_stop;
  decider_target_pose_ = msg->target_pose;

  if (dynamic_decision_adapter_enabled_) {
    const auto dynamic_decision = getDynamicDecisionSnapshot(node_->now());
    if (dynamic_decision.valid &&
        (dynamic_decision.need_stop ||
         dynamic_decision.action ==
             ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_STOP)) {
      decider_is_stop_ = true;
      decider_target_speed_ = 0.0;
    } else if (dynamic_decision.valid &&
               dynamic_decision.action ==
                   ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_FOLLOW) {
      if (std::isfinite(dynamic_decision.target_speed) &&
          dynamic_decision.target_speed >= 0.0) {
        decider_target_speed_ = std::min(
            std::max(0.0, msg->target_speed), dynamic_decision.target_speed);
        LOG_EVERY_N(INFO, 10)
            << "[DYNAMIC_FOLLOW] original_speed=" << msg->target_speed
            << ", decision_speed=" << dynamic_decision.target_speed
            << ", final_speed=" << decider_target_speed_;
      } else if (dynamic_decision_follow_speed_required_) {
        decider_is_stop_ = true;
        decider_target_speed_ = 0.0;
      }
    } else if (!dynamic_decision.valid) {
      // An invalid dynamic frame is diagnostic state, not an executable STOP.
      // Keep the upstream decider result here.  Missing-decision fail-safe for
      // an attempted path mutation remains enforced in onPlanningInput(), so
      // this does not authorize an unapproved avoidance path and cannot turn a
      // transient input/projection failure into a permanent stop feedback loop.
      LOG_EVERY_N(WARNING, 20)
          << "[DYNAMIC_INVALID_PRESERVE_BASE] gate="
          << dynamicDecisionGateStateName(dynamic_decision_gate_state_)
          << ", received_before="
          << (dynamic_decision.receive_time.nanoseconds() != 0)
          << ", base_is_stop=" << msg->is_stop
          << ", base_target_speed=" << msg->target_speed
          << ", final_is_stop=" << decider_is_stop_
          << ", final_target_speed=" << decider_target_speed_;
    }
  }

  if (narrow_adapter_enabled_ &&
      !updateNarrowPassageReference(node_->now(), msg->robot_pose)) {
    decider_is_stop_ = true;
    LOG_EVERY_N(WARNING, 20)
        << "[NARROW_STOP] adapter rejected current frame, state="
        << narrowReferenceStateName(narrow_reference_state_)
        << ", request_stop=1, keep_last_safe_path="
        << narrow_reference_active_;
  }

  // 2. 调用 computeVelocityCommands 更新内部状态
  //    该函数更新: 航点跟踪、障碍物检测、速度规划、到达目标检测等
  //    注：VehicleControl 输出不再直接发布，改为通过 TrajectoryInfos 发送
  sta_control_msgs::msg::VehicleControl vehicle_control_cmd;
  vehicle_control_cmd.type = 0;

  // 如果处于任务取消/暂停激活状态，仍然执行 computeVelocityCommands
  // 以保持 checkLocation、CTE、障碍物检测等诊断状态持续更新，
  // 对外只发零速轨迹不发正常轨迹，在发布阶段统一处理。
  // （原 task_cancel_active_ / task_pause_active_ 早期返回已移除）

  bool compute_ok = computeVelocityCommands(vehicle_control_cmd,
      msg->robot_pose, msg->target_pose,
      decider_target_speed_, decider_is_stop_);

  // 锁存本次函数的原始返回值和错误码。二者独立表达，禁止再由错误码
  // 反推 computeVelocityCommands 是否成功。
  ctrl_compute_success_snapshot_ = compute_ok;
  ctrl_compute_result_valid_ = true;
  ctrl_compute_stamp_ = node_->now();
  ++ctrl_compute_sequence_;
  ctrl_error_code_snapshot_ = error_code_;
  if (!compute_ok && ctrl_error_code_snapshot_ == 0) {
    ctrl_error_code_snapshot_ =
        ld_decider_msgs::msg::PlanningResult::ERROR_INTERNAL_COMPUTE;
    LOG(ERROR) << "[onDeciderOutput] computeVelocityCommands返回false但未设置错误码，"
               << "统一上报ERROR_INTERNAL_COMPUTE(100)";
  }

  if (task_cancel_active_ || task_pause_active_) {
      // 任务取消/暂停时：computeVelocityCommands 已正常运行并更新了所有诊断状态
      // （checkLocation、CTE、障碍物检测、error_code_等），对外只发零速轨迹
      publishZeroVelocityTrajectory();
      LOG(INFO) << "[onDeciderOutput] 任务"
                << (task_cancel_active_ ? "取消" : "暂停")
                << "激活中，已发布零速轨迹: error_code=" << error_code_
                << ", locate_state=" << locate_state_;
  }
  else if (auto_takeover_pending_) {
      // VehicleControl 已不直接发布；接管等待时必须在统一发布层显式发送
      // 零速轨迹，不能让旧速度规划随正常 TrajectoryInfos 下发。
      publishZeroVelocityTrajectory();
      LOG(WARNING) << "[onDeciderOutput] 自动接管等待中, 已发布零速轨迹: "
                   << "compute_ok=" << compute_ok
                   << ", static_cte=" << control_log.cte
                   << ", real_speed=" << robot_real_speed_
                   << ", real_steer_deg=" << robot_steer_angle_;
  }
  else if (compute_ok) {
      publishTrajectoryInfos();
      LOG(INFO) << "[onDeciderOutput] computeVelocityCommands成功, 已发布TrajectoryInfos";
  }
  else {
      // 失败时也发布零速轨迹，确保下游控制器始终有输入
      publishZeroVelocityTrajectory();
      LOG(WARNING) << "[onDeciderOutput] computeVelocityCommands失败, 已发布零速轨迹: error_code=" << error_code_ << ", goal_reached=" << goal_reached_ << ", e_stop=" << e_stop_ << ", risk=" << risk_ << ", locate_state=" << locate_state_;
  }
  publishControlResult(compute_ok);
  diagnostic_work.observe([&] {
    const int code = ctrl_error_code_snapshot_;
    const bool known = code == 0 || code == 3 || code == 4 || code == 5 || code == 6 ||
      code == 7 || code == 8 || code == 12 || code == 14 || code == 18 || code == 100;
    const char * health = !known ? "UNKNOWN" : (code == 100 ? "FAULT" :
      ((code == 3 || code == 12 || code == 14) ? "DEGRADED" : "OK"));
    diagnostic_work.complete(health, compute_ok ? "COMPUTE_SUCCEEDED" : "COMPUTE_FAILED",
      "LP", code == 0 || !known ? "" : std::to_string(code),
      code ? "原控制计算错误快照；停车/取消与模块异常分别记录" : "",
      diagnostic_input.with({{"compute_sequence", std::to_string(ctrl_compute_sequence_)},
       {"original_error_code", std::to_string(code)},
       {"compute_success", compute_ok ? "true" : "false"},
       {"cancel_active", task_cancel_active_ ? "true" : "false"},
       {"pause_active", task_pause_active_ ? "true" : "false"}}), true, "control_result");
  });
}

// ===========================================================================
// 终点延长线（8m）过冲检测 + 轨迹窗口选择
// ---------------------------------------------------------------------------
// 设计说明：
//   setPlan 会把全局路径向终点方向延长 8m，对应索引区间
//   [extended_begin_index_, global_plan_.size())。
//   正常规划用的 point_index_nearest 搜索被限制在 [0, global_path_size_)，
//   永远进不了延长段，因此这里用一套独立的、只读的判定来识别"车辆是否已
//   过冲到延长线"，绝不修改 point_index_nearest，避免干扰正常轨迹规划。
// ===========================================================================

// 在含延长段的 global_plan_ 上，从 point_index_nearest 向后小窗口查找最近点。
// 过冲时 point_index_nearest 已停在原始终点附近，窗口很小（O(8m/分辨率)）。
unsigned int LocalPathPlanner::findNearestIndexFull(
    const geometry_msgs::msg::Pose& veh) const {
  if (global_plan_.empty()) return 0;
  unsigned int begin = point_index_nearest;
  if (begin >= global_plan_.size()) begin = global_plan_.size() - 1;
  unsigned int best = begin;
  double best_dist = DBL_MAX;
  for (unsigned int i = begin; i < global_plan_.size(); ++i) {
    double dx = global_plan_[i].pose.position.x - veh.position.x;
    double dy = global_plan_[i].pose.position.y - veh.position.y;
    double d = dx * dx + dy * dy;
    if (d < best_dist) {
      best_dist = d;
      best = i;
    }
  }
  return best;
}

// 判断车辆最近全局路径点是否落在 8m 延长线上（即已越过原始终点）。
// 加最小过界量（2 个点 ≈ 0.1m）抑制车辆压在终点时的分支抖动。
bool LocalPathPlanner::isVehicleOnExtension(
    const geometry_msgs::msg::Pose& veh) const {
  if (!has_extended_segment_ || global_plan_.empty()) return false;
  if (extended_begin_index_ >= global_plan_.size()) return false;
  // 早退：正常段搜索被限制在 [0, global_path_size_)，过冲时 point_index_nearest
  // 会停在原始终点（≈ extended_begin_index_-1）附近。若车辆跟踪的最近点离原始
  // 终点还很远，则不可能过冲到延长线，直接返回 false（同时避免全程 O(N) 扫描）。
  const unsigned int kNearEndMargin = 5;
  if (extended_begin_index_ > kNearEndMargin &&
      point_index_nearest + kNearEndMargin < extended_begin_index_) {
    return false;
  }
  const unsigned int kHysteresisPts = 2;  // 最小过界量，防终点处抖动
  unsigned int nearest = findNearestIndexFull(veh);
  return nearest >= extended_begin_index_ + kHysteresisPts;
}

// 计算本次发布轨迹的起点索引与点数。
void LocalPathPlanner::computeTrajWindow(const geometry_msgs::msg::Pose& veh,
                                         size_t& start_index,
                                         size_t& point_count) const {
  // 绕障前视距离保持原有逻辑：前进使用 cfg_obs_dist，倒车使用
  // cfg_obs_dist_back。轨迹发布点数不再使用该变量，避免倒车轨迹被
  // cfg_obs_dist_back 截短。
  double lookahead_distance = (direct_ == 2) ? cfg_obs_dist_back : cfg_obs_dist;
  double res = (path_resolution_ > 1e-6) ? path_resolution_ : 0.05;

  // 控制器轨迹发布距离与绕障前视距离解耦：前进、倒车均使用
  // cfg_obs_dist，保证相同分辨率下发布相同数量的轨迹点。
  const double trajectory_publish_distance = cfg_obs_dist;
  int trajectory_publish_points =
      static_cast<int>(trajectory_publish_distance / res);
  if (trajectory_publish_points < 10) trajectory_publish_points = 10;

  // 保留绕障距离的计算与合法性检查，不参与轨迹发布窗口计算。
  if (lookahead_distance <= 0.0) {
    LOG(WARNING) << "[computeTrajWindow] 绕障前视距离配置无效: direct="
                 << direct_ << ", lookahead_distance=" << lookahead_distance;
  }

  if (isVehicleOnExtension(veh)) {
    // 过冲支：起点 = 距终点(goal_pose_)最近的全局路径点；长度 = 固定 8m。
    unsigned int end_ref_idx = 0;
    double best = DBL_MAX;
    unsigned int search_end =
        std::min(static_cast<unsigned int>(global_plan_.size()),
                 extended_begin_index_);
    for (unsigned int i = 0; i < search_end; ++i) {
      double dx = global_plan_[i].pose.position.x - goal_pose_.position.x;
      double dy = global_plan_[i].pose.position.y - goal_pose_.position.y;
      double d = dx * dx + dy * dy;
      if (d < best) {
        best = d;
        end_ref_idx = i;
      }
    }
    start_index = end_ref_idx;
    point_count = static_cast<size_t>(kExtendDistance / res) + 1;  // 固定 8m
  } else {
    // 正常支：前进、倒车均按 cfg_obs_dist 计算发布窗口。
    start_index = point_index_nearest;
    point_count = static_cast<size_t>(trajectory_publish_points);
  }

  // 统一裁剪到 global_plan_ 范围内
  if (start_index >= global_plan_.size()) {
    start_index = global_plan_.empty() ? 0 : global_plan_.size() - 1;
  }
  if (start_index + point_count > global_plan_.size()) {
    point_count = global_plan_.size() - start_index;
  }
}

// 按 [start_index, start_index+point_count) 填充轨迹点。
void LocalPathPlanner::fillTrajectoryPoints(
    ld_planning_msgs::msg::TrajectoryInfos& traj_msg, size_t start_index,
    size_t point_count, bool zero_velocity, bool honor_decider_stop) {
  size_t end_index = start_index + point_count;
  if (end_index > global_plan_.size()) end_index = global_plan_.size();

  for (size_t i = start_index; i < end_index; ++i) {
    ld_planning_msgs::msg::TrajectoryPoint traj_point;
    traj_point.header = traj_msg.header;
    traj_point.pose = global_plan_[i].pose;

    double planned_velocity = 0.0;
    if (!zero_velocity) {
      if (i < global_velocity.getSize()) {
        planned_velocity = global_velocity.getVelocity(i);
      } else {
        planned_velocity = last_speed_set;
      }
      if (direct_ == 2) {  // 倒车速度为负
        planned_velocity =
            -std::fmin(std::fabs(planned_velocity), cfg_max_linear_back);
      }
      if (honor_decider_stop && decider_is_stop_) {
        planned_velocity = 0.0;
      }
    }

    traj_point.longitudinal_velocity_mps =
        static_cast<float>(planned_velocity);
    traj_msg.trajectory.points.push_back(traj_point);
  }
}

// 发布 TrajectoryInfos 给 trajectory_controller
void LocalPathPlanner::publishTrajectoryInfos() {
  if (!trajectory_infos_pub_ || global_plan_.empty()) {
	  LOG(WARNING) << "[publishTrajectoryInfos] 无法发布: pub=" << (trajectory_infos_pub_ ? "有效" : "空") << ", plan_size=" << global_plan_.size();
    return;
  }

  ld_planning_msgs::msg::TrajectoryInfos traj_msg;
  traj_msg.header.stamp = node_->now();
  traj_msg.header.frame_id = "map";

  // ========== 填充车辆类型信息 ==========
  if (chassistype_ == 10) {
    traj_msg.chassis_type.type =
        ld_planning_msgs::msg::ChassisType::DIFFERENTIAL;
  } else {
    traj_msg.chassis_type.type = ld_planning_msgs::msg::ChassisType::ACKERMAN;
  }

  // 行驶方向
  if (direct_ == 1) {
    traj_msg.run_direction_type.type =
        ld_planning_msgs::msg::RunDirectionType::FORWARD;
  } else if (direct_ == 2) {
    traj_msg.run_direction_type.type =
        ld_planning_msgs::msg::RunDirectionType::REVERSE;
  }

  // ========== 填充轨迹点 ==========
  // 正常支：起点 = point_index_nearest，前进/倒车均按 cfg_obs_dist 发布；临近终点
  //         因 global_plan_ 含 8m 延长段而自然收缩到 ~8m）。
  // 过冲支：车辆最近点已落在 8m 延长线上，起点改为距终点最近全局路径点，
  //         发固定 8m 长度轨迹（速度全 0），便于下游索引比较及时停车。
  size_t start_index = point_index_nearest;
  size_t point_count = 0;
  computeTrajWindow(current_pose_, start_index, point_count);
  bool on_extension = isVehicleOnExtension(current_pose_);
  fillTrajectoryPoints(traj_msg, start_index, point_count,
                       /*zero_velocity=*/on_extension);

  LOG(INFO) << "[TrajectoryInfos] 轨迹窗口: on_extension=" << on_extension
            << ", direct=" << direct_
            << ", publish_distance=" << cfg_obs_dist
            << ", obstacle_lookahead="
            << ((direct_ == 2) ? cfg_obs_dist_back : cfg_obs_dist)
            << ", start_index=" << start_index
            << ", point_count=" << point_count
            << ", extended_begin=" << extended_begin_index_
            << ", plan_size=" << global_plan_.size();

  // ========== 填充目的地信息 ==========
    traj_msg.destination_info.command =
        ld_planning_msgs::msg::DestinationInfo::ACCURATE_PARKING;
    traj_msg.destination_info.position = goal_pose_;

  // ========== 填充急停命令 ==========
  if (decider_is_stop_ || e_stop_) {
    traj_msg.estop_command.command =
        ld_planning_msgs::msg::EStopCommand::ESTOP_COMMAND;
  } else {
    traj_msg.estop_command.command =
        ld_planning_msgs::msg::EStopCommand::NO_COMMAND;
  }

  // task_type 字段暂不赋值，保持默认值 NO_COMMAND (0)，后续任务扩展时再实现
  // 任务类型（正常任务时始终为 NO_COMMAND）
  ld_planning_msgs::msg::TaskType task_type_msg;
  task_type_msg.header.stamp = node_->now();
  task_type_msg.header.frame_id = "map";
  task_type_msg.command = ld_planning_msgs::msg::TaskType::NO_COMMAND;
  traj_msg.task_type = task_type_msg;
  // ========== 发布 ==========
  trajectory_infos_pub_->publish(traj_msg);
  local_path_planner_diagnostics::observePublishedTrajectory(module_diagnostics_, traj_msg);
}

void LocalPathPlanner::publishZeroVelocityTrajectory() {
	if (!trajectory_infos_pub_ || global_plan_.empty()) {
		LOG(WARNING) << "[publishZeroVelocityTrajectory] 无法发布: pub=" << (trajectory_infos_pub_ ? "有效" : "空") << ", plan_size=" << global_plan_.size();
		return;
	}

	ld_planning_msgs::msg::TrajectoryInfos traj_msg;
	traj_msg.header.stamp = node_->now();
	traj_msg.header.frame_id = "map";

	// 车辆类型
	if (chassistype_ == 10) {
		traj_msg.chassis_type.type = ld_planning_msgs::msg::ChassisType::DIFFERENTIAL;
	}
	else {
		traj_msg.chassis_type.type = ld_planning_msgs::msg::ChassisType::ACKERMAN;
	}

	// 行驶方向
	if (direct_ == 1) {
		traj_msg.run_direction_type.type = ld_planning_msgs::msg::RunDirectionType::FORWARD;
	}	else if (direct_ == 2) {
		traj_msg.run_direction_type.type = ld_planning_msgs::msg::RunDirectionType::REVERSE;
	}

	// 目的地信息
	traj_msg.destination_info.command = ld_planning_msgs::msg::DestinationInfo::ACCURATE_PARKING;
	traj_msg.destination_info.position = goal_pose_;

	// 急停命令
	if (decider_is_stop_ || e_stop_) {
		traj_msg.estop_command.command = ld_planning_msgs::msg::EStopCommand::ESTOP_COMMAND;
	}
	else {
		traj_msg.estop_command.command = ld_planning_msgs::msg::EStopCommand::NO_COMMAND;
	}

	// ===== 新增：任务类型字段 =====
	ld_planning_msgs::msg::TaskType task_type_msg;
	task_type_msg.header.stamp = node_->now();
	task_type_msg.header.frame_id = "map";

	if (task_cancel_active_ && !task_cancel_sent_to_control_) {
		task_type_msg.command = ld_planning_msgs::msg::TaskType::CANCEL_TASK;
		task_cancel_sent_to_control_ = true;
		LOG(INFO) << "[publishZeroVelocityTrajectory] 发送 CANCEL_TASK 指令给控制";
	} else if (task_pause_active_) {
    task_type_msg.command = ld_planning_msgs::msg::TaskType::PAUSE_TASK;
	LOG(INFO) << "[publishZeroVelocityTrajectory] 发送 PAUSE_TASK 指令给控制";
  }	else {
		task_type_msg.command = ld_planning_msgs::msg::TaskType::NO_COMMAND;
	}
	traj_msg.task_type = task_type_msg;

	// 填充零速轨迹点（位置沿用全局路径，速度全为0）
	// 同样支持过冲支：车辆过冲到延长线时，computeVelocityCommands 返回 false 后
	// 走到这里，起点改为距终点最近全局路径点、发固定 8m 长度，便于下游判过冲停车。
	size_t start_index = point_index_nearest;
	size_t point_count = 0;
	computeTrajWindow(current_pose_, start_index, point_count);
	bool on_extension = isVehicleOnExtension(current_pose_);
	fillTrajectoryPoints(traj_msg, start_index, point_count,
	                     /*zero_velocity=*/true);

	trajectory_infos_pub_->publish(traj_msg);
	local_path_planner_diagnostics::observePublishedTrajectory(module_diagnostics_, traj_msg);
	LOG(INFO) << "[publishZeroVelocityTrajectory] 已发布零速轨迹，on_extension="
	          << on_extension << ", start_index=" << start_index
	          << ", 点数=" << point_count;
}

void LocalPathPlanner::publishControlResult(bool compute_success) {
  if (!planning_result_pub_) {
    return;
  }

  ld_decider_msgs::msg::PlanningResult result;
  if (has_last_planning_result_) {
    result = last_planning_result_;
  }
  result.header.stamp = node_ ? node_->now() : makeZeroTime(node_);
  result.header.frame_id = "map";
  result.result_stage =
      ld_decider_msgs::msg::PlanningResult::CONTROL_STAGE;
  result.error_code = ctrl_error_code_snapshot_;
  result.compute_result_valid = true;
  result.compute_success = compute_success;
  result.compute_stamp = ctrl_compute_stamp_;
  result.compute_sequence = ctrl_compute_sequence_;
  planning_result_pub_->publish(result);

  LOG(INFO) << "[publishControlResult] 发布CONTROL_STAGE: success="
            << result.compute_success
            << ", error_code=" << result.error_code
            << ", sequence=" << result.compute_sequence;
}

// ============================================================
// ===  调试仿真函数实现（debug_enable_1 / debug_enable_2）  ===
// ============================================================

// -------------------------------------------------------------------
// buildSimGlobalPath：生成 20m 沿 X 轴正方向的直线仿真全局路径
// 调用时机：debug_enable_1=1 时在 initialize() 中调用一次
// -------------------------------------------------------------------
void LocalPathPlanner::buildSimGlobalPath() {
  global_plan_.clear();
  static_global_plan_.clear();

  const double path_length  = 20.0;   // 路径总长 20m
  const double step         = 0.1;    // 路径点间距 0.1m
  const double start_x      = 0.0;
  const double start_y      = 0.0;
  const double heading_rad  = 0.0;   // 沿 X 轴正方向，航向 = 0 rad

  path_resolution_ = step;
  path_yaw_        = heading_rad;
  path_end_yaw_    = heading_rad;
  ++loop_id_;
  loop_id_ = loop_id_ % 1000u;

  tf2::Quaternion q;
  q.setRPY(0.0, 0.0, heading_rad);

  for (double d = 0.0; d <= path_length + 1e-6; d += step) {
    geometry_msgs::msg::PoseStamped ps;
    ps.header.frame_id = "map";
    ps.header.stamp    = node_ ? node_->now() : makeZeroTime(node_);
    ps.pose.position.x = start_x + d * std::cos(heading_rad);
    ps.pose.position.y = start_y + d * std::sin(heading_rad);
    ps.pose.position.z = 0.0;
    ps.pose.orientation = tf2::toMsg(q);
    global_plan_.push_back(ps);
    static_global_plan_.push_back(ps);
  }

  point_index_nearest = 0;
  point_index_follow  = 0;
  global_path_size_   = static_cast<unsigned int>(global_plan_.size());
  // 仿真路径不做 8m 延长，清除延长段标记
  extended_begin_index_ = 0;
  has_extended_segment_ = false;

  // ========== 关键修复：初始化 global_velocity，防止空向量访问崩溃 ==========
  {
    sta_nav_msgs::msg::Curve sim_curve;
    sim_curve.type = 1;                     // point type
    sim_curve.resolution = static_cast<float>(path_resolution_);
    sim_curve.limit.maxspeed = 0.5f;
    sim_curve.limit.direct = 1;             // 前进

    // 为每个路径点填充 points、vels、curs
    for (size_t i = 0; i < global_plan_.size(); ++i) {
      geometry_msgs::msg::Point p;
      p.x = global_plan_[i].pose.position.x;
      p.y = global_plan_[i].pose.position.y;
      p.z = 0.0;
      sim_curve.points.push_back(p);
      sim_curve.vels.push_back(0.5f);      // 0.5 m/s 匀速
      sim_curve.curs.push_back(0.0f);      // 直线段曲率为 0
    }

    global_velocity.prev_velocity_plan_ = sim_curve;
    global_velocity.velocityPlan(global_velocity.prev_velocity_plan_);
    global_velocity.initializeNewVelocity();
  }

  // 同步 setPlan 中的状态重置
  if (strategy_hd_) {
    strategy_hd_->reset();
  } else {
    strategy_hd_ = std::make_unique<Strategy>();
  }
  is_first_fixed_                = false;
  first_control_                 = true;
  hold_brake_                    = false;
  hold_brake_count_              = 0;
  is_start_rotate_direc_no_set_  = true;
  is_goal_rotate_direc_no_set_   = true;
  near_point_distance_           = DBL_MAX;
  obstacle_index_                = -1;
  is_end_fixed_                  = false;
  xy_tolerance_latch_            = false;
  error_code_                    = 0;
  keep_reverse_cnt               = static_cast<unsigned char>(cfg_keep_reversing_cnt);
  away_from_path_cnt             = 0;
  {
    std::lock_guard<std::mutex> lk(reached_flags_mutex_);
    goal_reached_     = false;
    planning_reached_ = false;
    control_reached_  = false;
  }
  is_avoid_                      = false;
  obstacle_static_global_type_   = 0;
  do_first_fixed_                = false;
  do_end_fixed_                  = false;

  if (!global_plan_.empty()) {
    goal_pose_  = global_plan_.back().pose;
    local_goal_.x = goal_pose_.position.x;
    local_goal_.y = goal_pose_.position.y;
    global_goal_ = local_goal_;
  }

  if (node_) {
	  LOG(INFO) << "[SIM] 已构建仿真全局路径: 20m直线, 点数=" << global_plan_.size() << ", 步长=" << std::fixed << std::setprecision(2) << step;
	  LOG(INFO) << "[SIM] global_plan_pub_ 是否为空? " << (global_plan_pub_ ? "否" : "是");
    if (global_plan_pub_) {
        nav_msgs::msg::Path path_msg;
        path_msg.header.stamp = node_->now();
        path_msg.header.frame_id = "map";
        path_msg.poses = global_plan_;
        global_plan_pub_->publish(path_msg);
		LOG(INFO) << "[SIM] 已发布全局路径到 /dwa/global_plan";
    } else {
		LOG(ERROR) << "[SIM] global_plan_pub_ 为空，无法发布!";
    }
}
}

// -------------------------------------------------------------------
// simMovebaseTimer：周期性模拟 move_base 发来的 PlanningInput + DeciderOutput
// 调用时机：debug_enable_1=1，100ms 周期定时器触发
// 效果：
//   1. 调用 onPlanningInput 触发路径规划（不含 curve，路径已由
//      buildSimGlobalPath 注入 global_plan_）
//   2. 调用 onDeciderOutput 触发速度规划
// -------------------------------------------------------------------
void LocalPathPlanner::simMovebaseTimer() {
  if (!node_) return;

  // 仿真机器人位姿：沿 X 轴以 0.5m/s 匀速行驶
  const double sim_speed_mps = 0.5;
  const double dt_s          = 0.1;    // 与定时器周期匹配（100ms）

  // 沿全局路径最近点的航向推进位置
  double path_yaw = 0.0;  // 默认 X 轴方向
  // [BUG FIX] 在访问 global_plan_ 前同时检查 point_index_nearest 是否越界
  if (!global_plan_.empty() && point_index_nearest < global_plan_.size()) {
    path_yaw = tf2::getYaw(global_plan_[point_index_nearest].pose.orientation);
  }

  sim_robot_x_      += sim_speed_mps * dt_s * std::cos(path_yaw);
  sim_robot_y_      += sim_speed_mps * dt_s * std::sin(path_yaw);
  sim_robot_yaw_     = path_yaw;
  sim_elapsed_time_ += dt_s;

  // -------- 构造仿真机器人位姿（geometry_msgs::msg::Pose）--------
  geometry_msgs::msg::Pose sim_robot_pose;
  sim_robot_pose.position.x = sim_robot_x_;
  sim_robot_pose.position.y = sim_robot_y_;
  sim_robot_pose.position.z = 0.0;
  {
    tf2::Quaternion q;
    q.setRPY(0.0, 0.0, sim_robot_yaw_);
    sim_robot_pose.orientation = tf2::toMsg(q);
  }

  // -------- 构造目标点：路径上前瞻 0.5m 处 --------
  geometry_msgs::msg::Pose sim_target_pose = sim_robot_pose;
  // 向前找一个稍远的路径点作为目标
  // [BUG FIX] point_index_nearest 越界检查已在上方做过
  for (size_t i = point_index_nearest; i < global_plan_.size(); ++i) {
    double dx = global_plan_[i].pose.position.x - sim_robot_x_;
    double dy = global_plan_[i].pose.position.y - sim_robot_y_;
    if (std::hypot(dx, dy) >= 0.5) {
      sim_target_pose = global_plan_[i].pose;
      break;
    }
  }

  // [BUG FIX] 原代码在同一线程内连续两次 lock_guard 加同一把 std::mutex，
  //           std::mutex 不可重入，第二次加锁会死锁。
  //           修复：将整个仿真流程放在同一把锁内，只加锁一次。
  std::lock_guard<std::mutex> lock(movebase_interface_mutex_);

  // ========== 模拟 PlanningInput 触发（路径规划）==========
  {
    // 设置全局限制（使用默认 NavLimit：允许正常行驶，无特殊限制）
    sta_common_msgs::msg::NavLimit sim_nav_limit;
    sim_nav_limit.maxspeed  = static_cast<float>(sim_speed_mps * 1.2f);
    sim_nav_limit.obstype   = 0;
    sim_nav_limit.direct    = 1;  // 前进
    setGlobalLimit(sim_nav_limit);

    // 执行路径决策和规划
    bool is_bypass         = false;
    bool is_narrow_channel = false;
    double plan_speed      = 0.0;
    int plan_status = pathDeciderAndPlanning(is_bypass, is_narrow_channel,
                                             plan_speed, sim_robot_pose);

    // 获取局部路径
    std::vector<geometry_msgs::msg::PoseStamped> local_plan_path;
    getLocalPath(local_plan_path);

    // 获取障碍物信息
    int vehicle_point_index = -1, obstacle_index = -1;
    double obstacle_distance = -1.0;
    getObstacleInfo(vehicle_point_index, obstacle_index, obstacle_distance);

    // 发布 PlanningResult（供调试查看）
    if (planning_result_pub_) {
      ld_decider_msgs::msg::PlanningResult result;
      result.header.stamp    = node_->now();
      result.header.frame_id = "map";
      result.result_stage =
          ld_decider_msgs::msg::PlanningResult::PLANNING_STAGE;
      result.goal_reached    = isGoalReached();
      result.error_code      = getError();
      result.plan_status     = plan_status;
      result.plan_speed      = plan_speed;
      result.vehicle_point_index = vehicle_point_index;
      result.obstacle_index      = obstacle_index;
      result.obstacle_distance   = obstacle_distance;
      result.is_bypass           = is_bypass;
      result.compute_result_valid = ctrl_compute_result_valid_;
      result.compute_success      = ctrl_compute_success_snapshot_;
      result.compute_stamp        = ctrl_compute_stamp_;
      result.compute_sequence     = ctrl_compute_sequence_;
      result.local_path.header   = result.header;
      result.local_path.poses    = local_plan_path;
      last_planning_result_       = result;
      has_last_planning_result_   = true;
      planning_result_pub_->publish(result);
    }

	LOG(INFO) << "[SIM_MOVEBASE] plan_status=" << plan_status
		<< ", plan_speed=" << std::fixed << std::setprecision(3) << plan_speed
		<< ", local_path_size=" << local_plan_path.size()
		<< ", robot=(" << std::setprecision(2) << sim_robot_x_ << "," << sim_robot_y_ << ",yaw=" << sim_robot_yaw_ << "), t=" << std::setprecision(1) << sim_elapsed_time_ << "s";
  }

  // ========== 模拟 DeciderOutput 触发（速度规划）==========
  {
    if (!global_plan_.empty()) {
      // 缓存参数
      decider_target_speed_ = sim_speed_mps;
      decider_is_stop_      = false;
      decider_target_pose_  = sim_target_pose;

      // 调用速度规划
      sta_control_msgs::msg::VehicleControl vc;
      vc.type = 0;
      bool ok = computeVelocityCommands(vc, sim_robot_pose,
                                        sim_target_pose, sim_speed_mps, false);
      // 仿真路径也锁存独立的错误码和函数返回值快照。
      ctrl_compute_success_snapshot_ = ok;
      ctrl_compute_result_valid_ = true;
      ctrl_compute_stamp_ = node_->now();
      ++ctrl_compute_sequence_;
      ctrl_error_code_snapshot_ = error_code_;
      if (!ok && ctrl_error_code_snapshot_ == 0) {
        ctrl_error_code_snapshot_ =
            ld_decider_msgs::msg::PlanningResult::ERROR_INTERNAL_COMPUTE;
      }
      if (ok) {
        publishTrajectoryInfos();
		LOG(INFO) << "[SIM_MOVEBASE] computeVelocityCommands OK, TrajectoryInfos已发布";
      } else {
		  LOG(WARNING) << "[SIM_MOVEBASE] computeVelocityCommands FAILED: error=" << error_code_;
      }
      publishControlResult(ok);
    }
  }

  // ========== 新增：每次仿真周期发布一次全局路径 ==========
  if (global_plan_pub_ && !global_plan_.empty()) {
    nav_msgs::msg::Path path_msg;
    path_msg.header.stamp = node_->now();
    path_msg.header.frame_id = "map";
    path_msg.poses = global_plan_;
    global_plan_pub_->publish(path_msg);
	LOG(INFO) << "[SIM] 定期发布全局路径到 /dwa/global_plan, 点数=" << global_plan_.size();
  }

  // 到达路径终点则重置仿真（循环跑）
  if (!global_plan_.empty()) {
    double dx = global_plan_.back().pose.position.x - sim_robot_x_;
    double dy = global_plan_.back().pose.position.y - sim_robot_y_;
    if (std::hypot(dx, dy) < 0.3) {
		LOG(INFO) << "[SIM_MOVEBASE] 已到达路径终点，重置仿真位置至起点 (t=" << std::fixed << std::setprecision(1) << sim_elapsed_time_ << "s)";
      sim_robot_x_      = 0.0;
      sim_robot_y_      = 0.0;
      sim_robot_yaw_    = 0.0;
      sim_elapsed_time_ = 0.0;
      point_index_nearest = 0;
      point_index_follow  = 0;
      {
        std::lock_guard<std::mutex> lk(reached_flags_mutex_);
        goal_reached_     = false;
        planning_reached_ = false;
        control_reached_  = false;
      }
    }
  }
}

// -------------------------------------------------------------------
// simSensorTimer：周期性注入仿真传感器数据
// 调用时机：debug_enable_2=1，50ms 周期定时器触发
// 效果：
//   - robot_real_speed_  设为 0.5m/s（模拟 odom）
//   - gridmap_          设为全0（无障碍物占用栅格）
//   - obs_points_       设为空点云（无障碍物点云）
//   - lidar_locate_state_ 设为0（正常定位）
//   - locate_state_       设为0
//   - is_handle_control_  设为 false（自动驾驶模式）
//   - e_stop_ / risk_     设为 false / 0
// -------------------------------------------------------------------
void LocalPathPlanner::simSensorTimer() {
  if (!node_) return;

  // 与 simMovebaseTimer 互斥：防止并发修改 robot_real_speed_、obs_points_ 等
  // 共享状态被 pathDeciderAndPlanning 读取时被同步覆写导致 UB。
  // 加锁顺序遵循 movebase_interface_mutex_ → cv_mat_mutex_，与 simMovebaseTimer 一致。
  std::lock_guard<std::mutex> sensor_lock(movebase_interface_mutex_);

  const double sim_speed = 0.5;   // 仿真车速 0.5m/s

  // -------- 模拟 odom：匀速行驶 --------
  robot_raw_speed_  = sim_speed;
  robot_real_speed_ = sim_speed;
  global_velocity.current_vel_ = robot_real_speed_;

  // -------- 模拟 gridmap：无障碍物占用栅格 --------
  // 仅在 gridmap_ 为空时初始化一次，之后保持有效
  if (gridmap_.data.empty()) {
    // 使用 gridmap_generator 参数
    const double res = 0.05;
    const int    w   = static_cast<int>(
        node_->get_parameter("gridmap_generator.grid_length_x").as_double() / res);
    const int    h   = static_cast<int>(
        node_->get_parameter("gridmap_generator.grid_length_y").as_double() / res);

    gridmap_.header.frame_id = "base_link";
    gridmap_.info.resolution = static_cast<float>(res);
    gridmap_.info.width      = static_cast<unsigned int>(w);
    gridmap_.info.height     = static_cast<unsigned int>(h);
    gridmap_.info.origin.position.x =
        -node_->get_parameter("gridmap_generator.grid_position_x").as_double();
    gridmap_.info.origin.position.y =
        -node_->get_parameter("gridmap_generator.grid_position_y").as_double();
    gridmap_.data.assign(static_cast<size_t>(w * h), 0);  // 全 0 = 无障碍物

    // 同步 OpenCV 内部地图（需额外保护，防止 gridmapCallback 并发写同一矩阵）
    {
      std::lock_guard<std::mutex> cv_lock(cv_mat_mutex_);
      cv_map_       = cv::Mat(h, w, CV_8UC1, cv::Scalar(0));
      cv_canvas_    = cv::Mat(h, w, CV_8UC1, cv::Scalar(0));
      cv_check_map_ = cv::Mat(h, w, CV_8UC1, cv::Scalar(0));
      originx_   = gridmap_.info.origin.position.x;
      originy_   = gridmap_.info.origin.position.y;
      resolution_= res;
      cv_width_  = w;
      cv_height_ = h;
    }

	LOG(INFO) << "[SIM_SENSOR] 仿真OccupancyGrid已初始化: " << w << "x" << h << ", res=" << std::fixed << std::setprecision(2) << res << " (无障碍物)";
  }
  gridmap_.header.stamp = node_->now();
   gridmap_time_ = node_->now();
  // -------- 模拟点云：空点云（无障碍物）--------
  obs_points_.clear();
  global_obs_points_.clear();

  // -------- 模拟定位状态：正常 --------
  lidar_locate_state_ = 0;   // 0 = 正常
  locate_state_       = 0;
  locate_type_        = 2;   // 2 = GPS/正常定位

  // -------- 模拟底盘状态：自动驾驶，无挂车 --------
  is_handle_control_ = false;
  is_with_trailer    = false;
  robot_steer_angle_ = 0.0;

  // -------- 清除急停和风险 --------
  e_stop_      = false;
  e_stop_first_= false;
  risk_        = 0;
  risk_first_  = 0;
  risk_second_ = 0;
  rain_grade_  = 0;

  LOG(INFO) << "[SIM_SENSOR] 仿真传感器数据已注入: speed=" << std::fixed << std::setprecision(2) << sim_speed << "m/s, gridmap=无障碍物, cloud=空, locate=正常, estop=false, risk=0";
}

communication_msgs::NodeStatus LocalPathPlanner::getHeartbeatStatus() const
{
	// 根据内部状态返回对应的枚举值
	if (error_code_ != 0 || e_stop_ || e_stop_first_ || risk_ > 0)
		return communication_msgs::NodeStatus::ERROR;
	if (locate_state_ != 0 || lidar_locate_state_ >= 2 || hold_brake_)
		return communication_msgs::NodeStatus::WARNING;
	if (is_handle_control_)
		return communication_msgs::NodeStatus::STANDBY;
	return communication_msgs::NodeStatus::RUNNING;
}

}  // namespace local_path_planner
