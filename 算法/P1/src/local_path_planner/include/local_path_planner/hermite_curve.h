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

#ifndef HERMITE_CURVE_H
#define HERMITE_CURVE_H

// C++ includes
#include <cmath>
#include <cstdio>
#include <iostream>
#include <vector>

// ROS2 includes - 替换ROS1头文件
#include <tf2/LinearMath/Vector3.h>  // 修改：添加tf2 Vector3支持
#include <tf2/utils.h>               // 修改：替换tf::transform_datatypes.h

#include <geometry_msgs/msg/pose.hpp>               // 修改：添加msg::命名空间
#include <geometry_msgs/msg/pose_stamped.hpp>       // 修改：添加msg::命名空间
#include <geometry_msgs/msg/quaternion.hpp>         // 修改：添加msg::命名空间
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>  // 修改：添加tf2几何转换

namespace local_path_planner {
struct Element2D {
  Element2D(double x, double y) {
    this->x = x;
    this->y = y;
  }
  void set(double x, double y) {
    this->x = x;
    this->y = y;
  }
  double x;
  double y;
};

// 生成埃尔米特曲线函数
std::vector<Element2D> generateHermiteCurve(const Element2D& p0,
                                            const Element2D& v0,
                                            const Element2D& p1,
                                            const Element2D& v1,
                                            const double vlength = 10);

// 为ROS生成埃尔米特曲线 - 更新消息类型
void generateHermiteCurveForROS(
    const geometry_msgs::msg::Pose& start,  // 修改：添加msg::命名空间
    const geometry_msgs::msg::Pose& end,    // 修改：添加msg::命名空间
    const double vlength,
    std::vector<geometry_msgs::msg::PoseStamped>&
        wps);  // 修改：添加msg::命名空间

// 从位姿创建向量 - 更新为tf2
void createVectorFromPose(
    const geometry_msgs::msg::Pose& p,  // 修改：添加msg::命名空间
    tf2::Vector3* v);                   // 修改：使用tf2::Vector3

// 修复路径密度函数
void fixPathDensity(std::vector<geometry_msgs::msg::PoseStamped>&
                        path,  // 修改：添加msg::命名空间
                    const double& distanceDensity);
}  // namespace local_path_planner
#endif  // HERMITE_CURVE_H
