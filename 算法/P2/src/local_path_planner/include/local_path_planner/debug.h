#ifndef __DEBUG_H__
#define __DEBUG_H__

// 删除ROS1头文件，添加ROS2头文件
#include <fstream>                             // 修改：添加文件流支持
#include <geometry_msgs/msg/pose_stamped.hpp>  // 修改：添加msg::命名空间
#include <memory>                              // 修改：添加智能指针支持
#include <nav_msgs/msg/path.hpp>               // 修改：添加路径消息支持
#include <rclcpp/rclcpp.hpp>                   // 修改：替换ros/ros.h
#include <vector>                              // 修改：添加vector支持
#include <visualization_msgs/msg/marker.hpp>   // 修改：添加可视化消息支持

class Debug {
 public:
  Debug();
  Debug(std::shared_ptr<rclcpp::Node> node,
        bool enable);  // 修改：使用shared_ptr替代NodeHandle
  ~Debug();            // 新增：析构函数

  // 发布函数，消息类型改为ROS2格式
  void pub_follow_point(double x, double y);
  void pub_near_point(double x, double y);
  void pub_curr_pose(
      geometry_msgs::msg::Pose& curr_pose);  // 修改：添加msg::命名空间
  void pub_goal_point(double x, double y);
  void pub_plan(std::vector<geometry_msgs::msg::PoseStamped>
                    poses);  // 修改：添加msg::命名空间
  void pub_turning_radius(double curr_x, double curr_y, double target_x,
                          double target_y, double radius);

  // 记录函数保持不变
  void record(double pose_self_x, double pose_self_y, double pose_self_yaw,
              double ref_yaw, double& p_near_x, double& p_near_y,
              double& p_follow_x, double& p_follow_y, double& k,
              double& follow_dis, double& twist_velocity, double& twist_angular,
              double& akaman_throttle, double& akaman_steer, double& real_speed,
              double& cte);

  void record_acc(double speed_req, double speed_set, double speed_cur,
                  double acc_set, double acc_limit, double max_acc,
                  double max_deacc, double delta_time);

  void record_steer(double steer_before, double steer_after,
                    double steer_intergral, double cte);

  void record_slow(double slow_by_goal_distance, double slow_by_cte,
                   double slow_by_steer, double slow_by_road);

  void exit();

 private:
  // 文件指针改为C++文件流
  std::ofstream record_fp;  // 修改：使用ofstream替代FILE*
  std::ofstream record_speed_fp;
  std::ofstream record_steer_fp;
  std::ofstream record_slow_fp;

  bool enable;

  // 发布器改为ROS2类型
  rclcpp::Publisher<visualization_msgs::msg::Marker>::SharedPtr
      puber_follow_point;  // 修改：使用SharedPtr
  rclcpp::Publisher<visualization_msgs::msg::Marker>::SharedPtr
      puber_near_point;
  rclcpp::Publisher<geometry_msgs::msg::PoseStamped>::SharedPtr puber_curr_pose;
  rclcpp::Publisher<visualization_msgs::msg::Marker>::SharedPtr
      puber_goal_point;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr
      puber_plan_path;  // 修改：使用Path消息
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr puber_turning_radius;

  // 节点指针
  std::shared_ptr<rclcpp::Node> node_;  // 新增：存储节点指针

  // 私有辅助函数
  void pub_point(rclcpp::Publisher<visualization_msgs::msg::Marker>::SharedPtr&
                     pub_hd,  // 修改：参数类型
                 double x, double y, int id, const std::string& ns);

  void pub_path(rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr& pub_hd,
                std::vector<geometry_msgs::msg::PoseStamped> poses);

  // 新增：创建Marker的辅助函数
  visualization_msgs::msg::Marker create_marker(
      int id, const std::string& ns,  // 新增：辅助函数
      double x, double y, float r, float g, float b, float a);
};

#endif