/*
 * Copyright 2015-2019 Autoware Foundation. All rights reserved.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

#ifndef VELOCITY_SET_H
#define VELOCITY_SET_H

// 删除ROS1头文件
// #include <glog/logging.h>  // 注意：glog不是ROS1特有，但需要检查是否需要保留

// C++ includes
#include <cmath>   // 新增：数学函数
#include <memory>  // 新增：智能指针支持
#include <vector>

// ROS2 includes
#include <rclcpp/rclcpp.hpp>           // 新增：ROS2日志支持
#include <sta_nav_msgs/msg/curve.hpp>  // 修改：添加msg::命名空间

namespace local_path_planner {
// 为方便使用，添加类型别名
using Curve = sta_nav_msgs::msg::Curve;  // 新增：类型别名

enum class EControl {
  KEEP = -1,
  STOP = 1,
  STOPGOAL = 2,
  DECELERATE = 3,
  OTHERS = 4,
};

// 新增：控制状态结构体
struct ControlState {
  EControl current_control;
  EControl previous_control;
  int obstacle_index;
  double current_velocity;
  double target_velocity;

  ControlState()
      : current_control(EControl::KEEP),
        previous_control(EControl::KEEP),
        obstacle_index(-1),
        current_velocity(0.0),
        target_velocity(0.0) {}

  std::string toString() const {
    std::string control_str;
    switch (current_control) {
      case EControl::KEEP:
        control_str = "KEEP";
        break;
      case EControl::STOP:
        control_str = "STOP";
        break;
      case EControl::STOPGOAL:
        control_str = "STOPGOAL";
        break;
      case EControl::DECELERATE:
        control_str = "DECELERATE";
        break;
      default:
        control_str = "OTHERS";
        break;
    }

    std::ostringstream ss;
    ss << "ControlState: " << control_str
       << ", obstacle_idx: " << obstacle_index
       << ", curr_vel: " << current_velocity
       << ", target_vel: " << target_velocity;
    return ss.str();
  }
};

class VelocitySet {
 public:
  VelocitySet();
  // 新增：带节点的构造函数
  explicit VelocitySet(
      std::shared_ptr<rclcpp::Node> node);  // 新增：支持ROS2日志
  ~VelocitySet();
  // 新增方法
    size_t getSize() const;
    double getVelocity(size_t index) const;

  // 新增：设置节点指针
  void setNode(std::shared_ptr<rclcpp::Node> node);

  // velocity plan static
  void velocityPlan(Curve& lane);  // 修改：使用类型别名
  void changeStartVelocity(Curve& lane, const int& start_idx, int& end_idx,
                           const double& distance, const double& velocity);
  void applyAcceleration(Curve& lane, const double& acceleration);
  void applyCurvature(Curve& lane, const double& v_max, const double& ay);

  // velocity plan dynamic
  void changeVelocity(const int& closest_waypoint, const int& obstacle_waypoint,
                      const double& obstacle_distance, bool& is_stop);
  // add decider speed
  void changeVelocity(const int& closest_waypoint, const int& obstacle_waypoint,
                      const double& obstacle_distance,
                      const double& decider_speed, bool& is_stop);

  void initializeNewVelocity();
  void changeVelocityForDeceleration(const double& deceleration,
                                     const int& closest_waypoint,
                                     const int& obstacle_waypoint);
  void changeVelocityForStopping(const int& stop_waypoint,
                                 const int& obstacle_waypoint,
                                 const int& closest_waypoint,
                                 const double& deceleration);
  void avoidSuddenAcceleration(const double& velocity_change_limit,
                               const double& acceleration,
                               const int& closest_waypoint);
  // add decider speed
  void avoidSuddenAcceleration(const double& velocity_change_limit,
                               const double& acceleration,
                               const int& closest_waypoint,
                               const double& decider_speed);

  void avoidSuddenDeceleration(const double& velocity_change_limit,
                               const double& deceleration,
                               const int& closest_waypoint);

  // 新增：平滑速度变化
  void smoothVelocityTransition(Curve& lane, double start_velocity,
                                double end_velocity, int start_index,
                                int end_index);

  // 新增：计算安全停止距离
  double calculateSafeStoppingDistance(double current_velocity,
                                       double deceleration) const;

  // 新增：检查速度是否合理
  bool validateVelocity(double velocity) const;

  double calcInterval(const int begin, const int end) const;
  bool checkWaypoint(const int num) const;
  int calcWaypointIndexReverse(const Curve& lane,  // 修改：使用类型别名
                               const int begin_waypoint, const double distance);

  // 新增：获取当前控制状态
  ControlState getControlState() const;

  // 新增：重置所有状态
  void reset();

  // 修改：使用类型别名
  Curve prev_velocity_plan_;
  Curve new_velocity_plan_;
  Curve raw_velocity_plan_;

  EControl detection_result_;
  EControl prev_detection_result_;
  int prev_obstacle_waypoint_;

  // bool set_path_;
  double current_vel_;
  double start_vel_;
  double start_vel_distance_;
  double max_vel_;
  double min_vel_;
  double goal_vel_;
  double goal_vel_distance_;
  double restart_delay_;

  // parameters
  double deceleration_range_;      // if obstacle is in this range, decelerate
  double stop_distance_obstacle_;  // (meter) stopping distance from obstacles
  double buffer_distance_;
  double acceleration_;       // (m/s^2) max acceleration for speed up
  double deceleration_stop_;  // (m/s^2) max deceleration for obstacles stop
  double deceleration_decelerate_;   // (m/s^2) deceleration for obstacles
                                     // decelerate
  double velocity_change_limit_;     // (m/s)
  double decelerate_vel_min_;        // （m/s）
  double lateral_acceleration_;      // (m/s^2) max lateral acceleration for
                                     // anti_slip or anti_roll
  double decelerate_stop_distance_;  //(m)

 private:
  // 新增：节点指针，用于ROS2日志
  std::shared_ptr<rclcpp::Node> node_;

  // 新增：内部辅助函数
  double calculateVelocityFromDistance(double distance, double target_velocity,
                                       double deceleration) const;

  void applyVelocityToLane(Curve& lane, int start_index, int end_index,
                           double velocity);

  // 新增：日志辅助函数
  void logDebug(const std::string& message) const;
  void logInfo(const std::string& message) const;
  void logWarn(const std::string& message) const;
  void logError(const std::string& message) const;
};
}  // namespace local_path_planner
#endif  // VELOCITY_SET_H
