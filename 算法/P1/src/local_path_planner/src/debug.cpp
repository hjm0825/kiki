#include <local_path_planner/debug.h>

#include <chrono>  // 新增：现代C++时间库
#include <cmath>   // 新增：数学函数
#include <cstdlib>
#include <filesystem>  // 修改：使用C++17文件系统库替代boost
#include <geometry_msgs/msg/point_stamped.hpp>  // 修改：添加msg::命名空间
#include <geometry_msgs/msg/pose_stamped.hpp>   // 新增：位姿消息
#include <iomanip>                              // 新增：格式化输出
#include <iostream>
#include <nav_msgs/msg/path.hpp>  // 修改：添加msg::命名空间
#include <sstream>                // 新增：字符串流
#include <string>
#include <visualization_msgs/msg/marker.hpp>  // 新增：可视化消息
#include <glog/logging.h>
// 删除：using namespace std;  // 不推荐使用
// 删除所有boost头文件

Debug::Debug()
    : enable(false)  // 初始化成员变量
{
  // 默认构造函数
}

Debug::Debug(std::shared_ptr<rclcpp::Node> node, bool enable)  // 修改：参数类型
{
  this->enable = enable;
  this->node_ = node;  // 存储节点指针

  if (!enable || !node_) return;

  // 使用C++标准库获取当前时间
  auto now = std::chrono::system_clock::now();
  auto in_time_t = std::chrono::system_clock::to_time_t(now);

  // 格式化时间字符串
  std::stringstream time_ss;
  time_ss << std::put_time(std::localtime(&in_time_t), "%Y%m%d_%H%M%S");
  std::string current_time_str = time_ss.str();

  // 日志目录：读取环境变量 ROS_LOG_DIR（由 launch 文件设置为 launch 文件同目录）
  // 若未设置则回退到当前目录
  const char* ros_log_dir_env = std::getenv("ROS_LOG_DIR");
  std::string log_dir = (ros_log_dir_env && ros_log_dir_env[0] != '\0')
                            ? std::string(ros_log_dir_env) + "/"
                            : "./";
  if (!std::filesystem::exists(log_dir)) {
    std::error_code ec;
    bool created = std::filesystem::create_directories(log_dir, ec);
    if (!created) {
		LOG(ERROR) << "Failed to create log directory: " << log_dir << ", error: " << ec.message();
    }
  }

  // 打开记录文件
  std::string file_path = log_dir + "record_" + current_time_str + ".txt";
  record_fp.open(file_path);

  if (!record_fp.is_open()) {
	  LOG(ERROR) << "Failed to open log file: " << file_path;
  }

  // 打开其他记录文件
  file_path = log_dir + "record_slow_" + current_time_str + ".txt";
  record_slow_fp.open(file_path);

  // 修改：使用ROS2的create_publisher创建发布器
  puber_follow_point = node_->create_publisher<
      visualization_msgs::msg::Marker>(  // 修改：使用Marker消息
      "/controller/follow_point", 1);
  puber_near_point = node_->create_publisher<visualization_msgs::msg::Marker>(
      "/controller/near_point", 1);
  puber_curr_pose = node_->create_publisher<
      geometry_msgs::msg::PoseStamped>(  // 修改：消息类型
      "/controller/curr_pose", 1);
  puber_goal_point = node_->create_publisher<visualization_msgs::msg::Marker>(
      "/controller/goal_point", 1);
  puber_plan_path =
      node_->create_publisher<nav_msgs::msg::Path>(  // 修改：消息类型
          "/controller/plan_path", 1);
  puber_turning_radius =
      node_->create_publisher<nav_msgs::msg::Path>("/controller/trace_path", 1);

  LOG(INFO) << "Debug initialized, logs saved to: " << log_dir;
}

Debug::~Debug()  // 新增：析构函数
{
  exit();  // 确保文件正确关闭
}

void Debug::pub_follow_point(double x, double y) {
  if (!enable || !puber_follow_point) return;
  pub_point(puber_follow_point, x, y, 1,
            "follow_point");  // 修改：调用新的辅助函数
}

void Debug::pub_near_point(double x, double y) {
  if (!enable || !puber_near_point) return;
  pub_point(puber_near_point, x, y, 2, "near_point");
}

void Debug::pub_curr_pose(
    geometry_msgs::msg::Pose& curr_pose)  // 修改：消息类型
{
  if (!enable || !puber_curr_pose) return;

  geometry_msgs::msg::PoseStamped curr_pose_msg;  // 修改：消息类型
  curr_pose_msg.header.stamp = node_->now();      // 修改：使用ROS2时间
  curr_pose_msg.header.frame_id = "map";          // 修改：去掉斜杠
  curr_pose_msg.pose = curr_pose;

  puber_curr_pose->publish(curr_pose_msg);  // 修改：使用->操作符
}

void Debug::pub_goal_point(double x, double y) {
  if (!enable || !puber_goal_point) return;
  pub_point(puber_goal_point, x, y, 3, "goal_point");
}

void Debug::pub_plan(
    std::vector<geometry_msgs::msg::PoseStamped> poses)  // 修改：消息类型
{
  if (!enable || !puber_plan_path) return;
  pub_path(puber_plan_path, poses);
}

void Debug::pub_turning_radius(double curr_x, double curr_y, double target_x,
                               double target_y, double radius) {
  if (!enable || !puber_turning_radius) return;

  double c1 = 0, c2 = 0, A = 0, B = 0, C = 0, y01 = 0, x01 = 0, x02 = 0,
         y02 = 0;

  // 避免除零
  if (std::fabs(target_x - curr_x) < 1e-6) {
	  LOG(WARNING) << "Cannot compute turning radius: target_x == curr_x";
    return;
  }

  c1 = (std::pow(target_x, 2) - std::pow(curr_x, 2) +  // 修改：使用std::pow
        std::pow(target_y, 2) - std::pow(curr_y, 2)) /
       2.0 / (target_x - curr_x);
  c2 = (target_y - curr_y) / (target_x - curr_x);

  A = 1.0 + std::pow(c2, 2);
  B = 2.0 * (curr_x - c1) * c2 - 2.0 * curr_y;
  C = std::pow((curr_x - c1), 2) + std::pow(curr_y, 2) - std::pow(radius, 2);

  double discriminant = B * B - 4.0 * A * C;
  if (discriminant < 0) {
	  LOG(WARNING) << "Cannot compute turning radius: negative discriminant";
    return;
  }

  y01 = (-B + std::sqrt(discriminant)) / 2.0 / A;
  x01 = c1 - c2 * y01;

  y02 = (-B - std::sqrt(discriminant)) / 2.0 / A;
  x02 = c1 - c2 * y02;

  std::vector<geometry_msgs::msg::PoseStamped> poses;  // 修改：消息类型
  geometry_msgs::msg::PoseStamped pt;                  // 修改：消息类型

  pt.pose.position.x = x01;
  pt.pose.position.y = y01;
  poses.push_back(pt);

  pt.pose.position.x = curr_x;
  pt.pose.position.y = curr_y;
  poses.push_back(pt);

  pt.pose.position.x = x02;
  pt.pose.position.y = y02;
  poses.push_back(pt);

  pub_path(puber_turning_radius, poses);
}

// 修改：更新辅助函数签名
void Debug::pub_point(
    rclcpp::Publisher<visualization_msgs::msg::Marker>::SharedPtr&
        pub_hd,  // 修改：参数类型
    double x, double y, int id, const std::string& ns) {
  auto marker = create_marker(id, ns, x, y, 1.0, 0.0, 0.0, 1.0);  // 红色
  marker.type = visualization_msgs::msg::Marker::SPHERE;  // 修改：消息类型
  marker.scale.x = 0.3;
  marker.scale.y = 0.3;
  marker.scale.z = 0.3;

  pub_hd->publish(marker);  // 修改：使用->操作符
}

void Debug::pub_path(
    rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr&
        pub_hd,                                          // 修改：参数类型
    std::vector<geometry_msgs::msg::PoseStamped> poses)  // 修改：消息类型
{
  nav_msgs::msg::Path path;  // 修改：消息类型
  path.poses = poses;
  path.header.stamp = node_->now();  // 修改：使用ROS2时间
  path.header.frame_id = "map";      // 修改：去掉斜杠
  pub_hd->publish(path);             // 修改：使用->操作符
}

// 新增：创建Marker的辅助函数
visualization_msgs::msg::Marker Debug::create_marker(
    int id, const std::string& ns,  // 修改：消息类型
    double x, double y, float r, float g, float b, float a) {
  visualization_msgs::msg::Marker marker;  // 修改：消息类型
  marker.header.stamp = node_->now();
  marker.header.frame_id = "map";
  marker.ns = ns;
  marker.id = id;
  marker.action = visualization_msgs::msg::Marker::ADD;   // 修改：消息类型
  marker.type = visualization_msgs::msg::Marker::SPHERE;  // 修改：消息类型

  marker.pose.position.x = x;
  marker.pose.position.y = y;
  marker.pose.position.z = 0.0;
  marker.pose.orientation.w = 1.0;

  marker.color.r = r;
  marker.color.g = g;
  marker.color.b = b;
  marker.color.a = a;

  return marker;
}

// cte: crosstrack error
// ye: yaw error
// p_self: pose of robot
// p_near: point near
// p_follow: point follow
// k: curvature
// v_set: velocity set
// v_get: velocity get
void Debug::record(double pose_self_x, double pose_self_y, double pose_self_yaw,
                   double ref_yaw, double& p_near_x, double& p_near_y,
                   double& p_follow_x, double& p_follow_y, double& k,
                   double& follow_dis, double& twist_velocity,
                   double& twist_angular, double& akaman_throttle,
                   double& akaman_steer, double& real_speed, double& cte) {
  if (!enable || !record_fp.is_open())  // 修改：使用is_open()
    return;

  // 角度转换：弧度到度
  const double rad_to_deg = 180.0 / M_PI;
  pose_self_yaw *= rad_to_deg;
  ref_yaw *= rad_to_deg;

  // 角度归一化到[-180, 180]
  pose_self_yaw =
      std::fmod(pose_self_yaw + 180.0, 360.0) - 180.0;  // 修改：使用std::fmod
  ref_yaw = std::fmod(ref_yaw + 180.0, 360.0) - 180.0;

  // 使用C++文件流格式化输出
  record_fp << std::fixed << std::setprecision(6) << pose_self_x << " "
            << pose_self_y << " " << pose_self_yaw << " " << ref_yaw << " "
            << p_near_x << " " << p_near_y << " " << p_follow_x << " "
            << p_follow_y << " " << k << " " << follow_dis << " "
            << twist_velocity << " " << twist_angular << " " << akaman_throttle
            << " " << akaman_steer << " " << real_speed << " " << cte
            << std::endl;
}

void Debug::record_acc(double speed_req, double speed_set, double speed_cur,
                       double acc_set, double acc_limit, double max_acc,
                       double max_deacc, double delta_time) {
  if (!enable || !record_speed_fp.is_open())  // 修改：使用is_open()
    return;

  if (record_speed_fp.is_open()) {  // 检查文件是否打开
    record_speed_fp << std::fixed << std::setprecision(6) << speed_req << " "
                    << speed_set << " " << speed_cur << " " << acc_set << " "
                    << acc_limit << " " << max_acc << " " << max_deacc << " "
                    << delta_time << std::endl;
  }
}

void Debug::record_steer(double steer_before, double steer_after,
                         double steer_intergral, double cte) {
  if (!enable || !record_steer_fp.is_open())  // 修改：使用is_open()
    return;

  if (record_steer_fp.is_open()) {
    record_steer_fp << std::fixed << std::setprecision(6) << steer_before << " "
                    << steer_after << " " << steer_intergral << " " << cte
                    << std::endl;
  }
}

void Debug::record_slow(double slow_by_goal_distance, double slow_by_cte,
                        double slow_by_steer, double slow_by_road) {
  if (!enable || !record_slow_fp.is_open())  // 修改：使用is_open()
    return;

  if (record_slow_fp.is_open()) {
    record_slow_fp << std::fixed << std::setprecision(6)
                   << slow_by_goal_distance << " " << slow_by_cte << " "
                   << slow_by_steer << " " << slow_by_road << std::endl;
  }
}

void Debug::exit() {
  if (record_steer_fp.is_open())  // 修改：使用is_open()
    record_steer_fp.close();

  if (record_speed_fp.is_open()) record_speed_fp.close();

  if (record_fp.is_open()) record_fp.close();

  if (record_slow_fp.is_open()) record_slow_fp.close();
}