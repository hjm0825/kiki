#ifndef OBJECT_COLLISION_H
#define OBJECT_COLLISION_H

// C++ includes
#include <iostream>
#include <memory>  // 新增：智能指针支持
#include <vector>

// ROS2 includes - 替换ROS1头文件
#include <geometry_msgs/msg/point.hpp>              // 修改：添加msg::命名空间
#include <geometry_msgs/msg/polygon_stamped.hpp>    // 修改：添加msg::命名空间
#include <geometry_msgs/msg/pose.hpp>               // 修改：添加msg::命名空间
#include <nav2_costmap_2d/costmap_2d_ros.hpp>       // 修改：更新成本地图头文件
#include <nav_msgs/msg/occupancy_grid.hpp>          // 修改：添加msg::命名空间
#include <rclcpp/rclcpp.hpp>                        // 修改：替换ros/ros.h
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>  // 新增：tf2几何转换

namespace local_path_planner {

struct VehicleConfig {
  double robot_length;
  double robot_width;
  double robot_cg2back;
  double first_width;
  double second_width;

  double front_safe;
  double rear_safe;
  double lateral_safe;
};

class ObjectCollision {
 public:
  ObjectCollision();
  // 修改：构造函数接收节点指针
  ObjectCollision(
      std::shared_ptr<rclcpp::Node> node);  // 新增：带节点的构造函数
  ~ObjectCollision();

  // 修改：参数类型更新
  bool isCollision(
      const bool& is_forward,
      const geometry_msgs::msg::Pose& pose,  // 修改：添加msg::命名空间
      const double& vehicle_width,
      const nav_msgs::msg::OccupancyGrid& occ_map);  // 修改：添加msg::命名空间

  // 修改：参数类型更新
  bool obstacleInFront(
      const bool& is_forward, const double& distance_threshold,
      const nav_msgs::msg::OccupancyGrid& costmap);  // 修改：添加msg::命名空间

  void setVehicleWidth();
  void reSetVehicleWidth();

  // 删除：ROS1的NodeHandle
  // ros::NodeHandle nh_;  // 删除：ROS2使用shared_ptr
  // ros::NodeHandle pnh_;  // 删除：ROS2使用shared_ptr

  // 修改：发布器类型更新
  rclcpp::Publisher<geometry_msgs::msg::PolygonStamped>::SharedPtr
      pub_footprint;  // 修改：使用SharedPtr
  rclcpp::Publisher<geometry_msgs::msg::PolygonStamped>::SharedPtr
      pub_footprint_obs;  // 修改：使用SharedPtr

 private:
  void setFootprint();
  void setFootprintFront(const float& xfront, const float& xrear,
                         const float& yhalf);
  void setFootprintRear(const float& xfront, const float& xrear,
                        const float& yhalf);
  void setFootprintFull(const float& xfront, const float& xrear,
                        const float& yhalf);

  // 修改：参数类型更新
  void transformFootprint(
      const geometry_msgs::msg::Pose& pose,  // 修改：添加msg::命名空间
      const std::vector<geometry_msgs::msg::Point>&
          footprint_spec,  // 修改：添加msg::命名空间
      std::vector<geometry_msgs::msg::Point>&
          oriented_footprint);  // 修改：添加msg::命名空间

  // 修改：参数类型更新
  void position2index(
      const nav_msgs::msg::OccupancyGrid& costmap,  // 修改：添加msg::命名空间
      const geometry_msgs::msg::Point& position,    // 修改：添加msg::命名空间
      unsigned int& x_index, unsigned int& y_index);

  // 修改：参数类型更新
  bool isOutOfRange(
      const nav_msgs::msg::OccupancyGrid& costmap,  // 修改：添加msg::命名空间
      const unsigned int& x_index, const unsigned int& y_index);

  // ------ robot config ----
  VehicleConfig vehicle_config_;

  double grid_map_res_, foot_print_res_;

  // 修改：点类型更新
  std::vector<geometry_msgs::msg::Point>
      footprint_full_;  // 修改：添加msg::命名空间
  std::vector<geometry_msgs::msg::Point>
      footprint_front_;  // 修改：添加msg::命名空间
  std::vector<geometry_msgs::msg::Point>
      footprint_rear_;  // 修改：添加msg::命名空间

  // 新增：节点指针
  std::shared_ptr<rclcpp::Node> node_;  // 新增：存储节点指针
};
}  // namespace local_path_planner
#endif  // OBJECT_COLLISION_H
