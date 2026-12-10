/**

Copyright (c) 2016, Marek Felix
All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
this list of conditions and the following disclaimer in the documentation and/or
other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors
may be used to endorse or promote products derived from this software without
specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

*/

#ifndef local_path_planner_TRANSFORM_GLOBAL_PLAN_H_
#define local_path_planner_TRANSFORM_GLOBAL_PLAN_H_

// 删除ROS1头文件
// #include <ros/ros.h>
// #include <tf/transform_listener.h>
// #include <tf/transform_datatypes.h>
// #include <angles/angles.h>

// 添加ROS2头文件
#include <angles/angles.h>   // 保留：angles库是纯C++，不依赖ROS
#include <tf2/utils.h>       // 修改：替换tf/transform_datatypes.h
#include <tf2_ros/buffer.h>  // 修改：替换tf::TransformListener
#include <tf2_ros/transform_listener.h>

#include <rclcpp/rclcpp.hpp>                        // 修改：替换ros/ros.h
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>  // 新增：tf2几何转换

// ROS2消息头文件
#include <geometry_msgs/msg/point.hpp>         // 修改：添加msg::命名空间
#include <geometry_msgs/msg/pose_stamped.hpp>  // 修改：添加msg::命名空间
#include <geometry_msgs/msg/twist.hpp>         // 修改：添加msg::命名空间
#include <nav_msgs/msg/odometry.hpp>           // 修改：添加msg::命名空间
#include <nav_msgs/msg/path.hpp>               // 修改：添加msg::命名空间

// 删除成本地图头文件，因为不在这个头文件中使用
// #include <costmap_2d/costmap_2d.h>

#include <cmath>
#include <memory>  // 新增：智能指针支持
#include <string>

namespace local_path_planner {
/**
 * @brief  Returns X pose in plan
 * @param tf_buffer A reference to a tf2 buffer
 * @param global_plan The plan being followed
 * @param global_frame The global frame of the local planner
 * @param goal_pose the pose to copy into
 * @param plan_point The index of the point in the plan
 * @return True if achieved, false otherwise
 */
// 修改：函数签名更新
bool getXPose(const std::shared_ptr<tf2_ros::Buffer>&
                  tf_buffer,  // 修改：使用tf2_ros::Buffer
              const std::vector<geometry_msgs::msg::PoseStamped>&
                  global_plan,  // 修改：添加msg::命名空间
              const std::string& global_frame,
              geometry_msgs::msg::PoseStamped&
                  goal_pose,  // 修改：使用geometry_msgs::msg::PoseStamped
              int plan_point);

/**
 * @brief  Transform a pose to a different frame
 * @param tf_buffer A reference to a tf2 buffer
 * @param input_pose The input pose to transform
 * @param target_frame The target frame to transform to
 * @param output_pose The transformed output pose
 * @param timeout The timeout for the transform lookup
 * @return True if transform successful, false otherwise
 */
// 新增：通用的姿态变换函数
bool transformPose(const std::shared_ptr<tf2_ros::Buffer>& tf_buffer,
                   const geometry_msgs::msg::PoseStamped& input_pose,
                   const std::string& target_frame,
                   geometry_msgs::msg::PoseStamped& output_pose,
                   const rclcpp::Duration& timeout = rclcpp::Duration(0, 0));

/**
 * @brief  Find the closest point on the global plan to the current pose
 * @param global_plan The global plan
 * @param current_pose The current robot pose
 * @param start_index The index to start searching from
 * @param goal_index The index of the closest point (output)
 * @param goal_distance The distance to the closest point (output)
 * @return True if a valid point found, false otherwise
 */
// 新增：寻找最近点的函数
bool findClosestPoint(
    const std::vector<geometry_msgs::msg::PoseStamped>& global_plan,
    const geometry_msgs::msg::PoseStamped& current_pose, int start_index,
    int& goal_index, double& goal_distance);

/**
 * @brief  Prune the global plan to remove passed points
 * @param global_plan The global plan
 * @param current_pose The current robot pose
 * @param distance_behind The distance behind which points are considered passed
 * @return The pruned global plan
 */
// 新增：修剪全局路径的函数
std::vector<geometry_msgs::msg::PoseStamped> pruneGlobalPlan(
    const std::vector<geometry_msgs::msg::PoseStamped>& global_plan,
    const geometry_msgs::msg::PoseStamped& current_pose,
    double distance_behind = 1.0);
};  // namespace local_path_planner
#endif
