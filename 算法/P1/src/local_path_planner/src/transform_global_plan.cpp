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

#include <local_path_planner/transform_global_plan.h>
#include <tf2/utils.h>  // 新增：tf2工具函数

#include <rclcpp/rclcpp.hpp>                        // 新增：ROS2日志支持
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>  // 新增：tf2几何转换
#include <glog/logging.h>
#include <iomanip>
namespace local_path_planner {
bool getXPose(
    const std::shared_ptr<tf2_ros::Buffer>& tf_buffer,  // 修改：参数类型
    const std::vector<geometry_msgs::msg::PoseStamped>&
        global_plan,  // 修改：消息类型
    const std::string& global_frame,
    geometry_msgs::msg::PoseStamped& goal_pose,  // 修改：消息类型
    int plan_point) {
  if (global_plan.empty()) {
	  LOG(ERROR) << "Received plan with zero length";
    return false;
  }

  if (plan_point >=
      static_cast<int>(global_plan.size()))  // 修改：使用static_cast
  {
	  LOG(ERROR) << "Goal_functions: Plan_point " << plan_point << " to big. Plan size: " << global_plan.size();
    return false;
  }

  const geometry_msgs::msg::PoseStamped& plan_goal_pose =
      global_plan.at(plan_point);  // 修改：消息类型

  // 检查tf_buffer是否有效
  if (!tf_buffer) {
	  LOG(ERROR) << "TF buffer is null";
    return false;
  }

  try {
    // 如果已经在目标坐标系中，直接返回
    if (plan_goal_pose.header.frame_id == global_frame) {
      goal_pose = plan_goal_pose;
      return true;
    }

    // 使用tf2进行坐标变换
    // ROS2的transform方法会自动处理时间戳
    geometry_msgs::msg::PoseStamped transformed_pose;  // 修改：消息类型

    // 使用tf2的transform方法，支持超时
    transformed_pose = tf_buffer->transform(
        plan_goal_pose, global_frame,
        tf2::durationFromSec(0.5));  // 修改：使用tf2转换，0.5秒超时

    goal_pose = transformed_pose;
    return true;
  } catch (const tf2::LookupException& ex)  // 修改：使用tf2::LookupException
  {
	  LOG(ERROR) << "No Transform available Error: " << ex.what();
    return false;
  } catch (const tf2::ConnectivityException&
               ex)  // 修改：使用tf2::ConnectivityException
  {
	  LOG(ERROR) << "Connectivity Error: " << ex.what();
    return false;
  } catch (const tf2::ExtrapolationException&
               ex)  // 修改：使用tf2::ExtrapolationException
  {
	  LOG(ERROR) << "Extrapolation Error: " << ex.what();
    if (!global_plan.empty())
		LOG(ERROR) << "Global Frame: " << global_frame << " Plan Frame size " << global_plan.size() << ": " << global_plan[0].header.frame_id;
    return false;
  } catch (const tf2::TransformException& ex)  // 新增：捕获通用的tf2异常
  {
	  LOG(ERROR) << "Transform Error: " << ex.what();
    return false;
  }
}

// 新增：transformPose函数的实现
bool transformPose(
    const std::shared_ptr<tf2_ros::Buffer>& tf_buffer,
    const geometry_msgs::msg::PoseStamped& input_pose,  // 修改：消息类型
    const std::string& target_frame,
    geometry_msgs::msg::PoseStamped& output_pose,  // 修改：消息类型
    const rclcpp::Duration& timeout) {
  if (!tf_buffer) {
	  LOG(ERROR) << "TF buffer is null in transformPose";
    return false;
  }

  if (input_pose.header.frame_id == target_frame) {
    output_pose = input_pose;
    return true;
  }

  try {
    // 转换超时
    tf2::Duration tf_timeout =
        tf2::durationFromSec(timeout.seconds());  // 修改：使用tf2转换

    // 执行坐标变换
    output_pose = tf_buffer->transform(input_pose, target_frame, tf_timeout);
    return true;

  } catch (
      const tf2::TransformException& ex) {  // 修改：使用tf2::TransformException
	  LOG(ERROR) << "Transform failed: " << ex.what();
    return false;
  }
}

// 新增：findClosestPoint函数的实现
bool findClosestPoint(
    const std::vector<geometry_msgs::msg::PoseStamped>&
        global_plan,                                      // 修改：消息类型
    const geometry_msgs::msg::PoseStamped& current_pose,  // 修改：消息类型
    int start_index, int& goal_index, double& goal_distance) {
  if (global_plan.empty()) {
	  LOG(WARNING) << "Empty global plan in findClosestPoint";
    return false;
  }

  // 确保起始索引有效
  if (start_index < 0) {
    start_index = 0;
  }
  if (start_index >=
      static_cast<int>(global_plan.size())) {  // 修改：使用static_cast
    start_index =
        static_cast<int>(global_plan.size()) - 1;  // 修改：使用static_cast
  }

  double min_distance = std::numeric_limits<double>::max();
  int closest_index = -1;

  // 从起始索引开始搜索
  for (int i = start_index; i < static_cast<int>(global_plan.size());
       ++i) {  // 修改：使用static_cast
    const auto& pose = global_plan[i];

    // 确保位姿坐标系一致
    if (pose.header.frame_id != current_pose.header.frame_id) {
		LOG_FIRST_N(WARNING, 1) << "Frame mismatch in findClosestPoint: " << pose.header.frame_id << " vs " << current_pose.header.frame_id;
      continue;
    }

    // 计算距离
    double dx = pose.pose.position.x - current_pose.pose.position.x;
    double dy = pose.pose.position.y - current_pose.pose.position.y;
    double distance = std::sqrt(dx * dx + dy * dy);

    if (distance < min_distance) {
      min_distance = distance;
      closest_index = i;
    }
  }

  if (closest_index >= 0) {
    goal_index = closest_index;
    goal_distance = min_distance;
    return true;
  }

  LOG(WARNING) << "No closest point found in findClosestPoint";
  return false;
}

// 新增：pruneGlobalPlan函数的实现
std::vector<geometry_msgs::msg::PoseStamped> pruneGlobalPlan(  // 修改：返回类型
    const std::vector<geometry_msgs::msg::PoseStamped>&
        global_plan,                                      // 修改：参数类型
    const geometry_msgs::msg::PoseStamped& current_pose,  // 修改：参数类型
    double distance_behind) {
  std::vector<geometry_msgs::msg::PoseStamped> pruned_plan;  // 修改：消息类型

  if (global_plan.empty()) {
	  LOG(WARNING) << "Empty global plan in pruneGlobalPlan";
    return pruned_plan;
  }

  // 找到第一个在当前姿态后面的点
  int start_index = 0;
  bool found_start = false;

  for (size_t i = 0; i < global_plan.size() - 1; ++i) {
    const auto& pose1 = global_plan[i];
    const auto& pose2 = global_plan[i + 1];

    // 确保坐标系一致
    if (pose1.header.frame_id != current_pose.header.frame_id ||
        pose2.header.frame_id != current_pose.header.frame_id) {
		LOG_FIRST_N(WARNING, 1) << "Frame mismatch in pruneGlobalPlan";
      continue;
    }

    // 计算当前点到线段(pose1-pose2)的投影
    double ax = current_pose.pose.position.x - pose1.pose.position.x;
    double ay = current_pose.pose.position.y - pose1.pose.position.y;
    double bx = pose2.pose.position.x - pose1.pose.position.x;
    double by = pose2.pose.position.y - pose1.pose.position.y;

    double dot_product = ax * bx + ay * by;
    double line_length_sq = bx * bx + by * by;

    // 计算投影参数
    double t = 0.0;
    if (line_length_sq > 0.0) {
      t = std::max(0.0, std::min(1.0, dot_product / line_length_sq));
    }

    // 计算投影点
    double proj_x = pose1.pose.position.x + t * bx;
    double proj_y = pose1.pose.position.y + t * by;

    // 计算距离
    double dx = current_pose.pose.position.x - proj_x;
    double dy = current_pose.pose.position.y - proj_y;
    double distance = std::sqrt(dx * dx + dy * dy);

    if (distance < distance_behind) {
      start_index = static_cast<int>(i);  // 修改：使用static_cast
      found_start = true;
      break;
    }
  }

  // 如果没有找到合适的起点，使用整个路径
  if (!found_start) {
    start_index = 0;
  }

  // 从起点开始复制路径
  for (size_t i = start_index; i < global_plan.size(); ++i) {
    pruned_plan.push_back(global_plan[i]);
  }

  LOG(INFO) << "Pruned global plan: original size=" << global_plan.size() << ", pruned size=" << pruned_plan.size() << ", start_index=" << start_index;

  return pruned_plan;
}
}  // namespace local_path_planner
