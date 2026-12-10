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

#include <local_path_planner/hermite_curve.h>

#include <algorithm>  // 新增：算法库
#include <cmath>      // 新增：C++数学库

namespace local_path_planner {
// 修改：使用tf2替代tf
void createVectorFromPose(const geometry_msgs::msg::Pose& p,  // 修改：消息类型
                          tf2::Vector3* v)  // 修改：使用tf2::Vector3
{
  if (!v) {
    return;
  }

  // 修改：使用tf2::getYaw从四元数获取偏航角
  double yaw = tf2::getYaw(p.orientation);

  // 计算单位方向向量
  v->setX(std::cos(yaw));
  v->setY(std::sin(yaw));
  v->setZ(0.0);
}

// 修改：更新消息类型
void getPointAndVectorFromPose(
    const geometry_msgs::msg::Pose& pose,  // 修改：消息类型
    Element2D* point, Element2D* vector) {
  if (!point || !vector) {
    return;
  }

  point->set(pose.position.x, pose.position.y);

  tf2::Vector3 tmp_tf_vector;  // 修改：使用tf2::Vector3
  createVectorFromPose(pose, &tmp_tf_vector);
  vector->set(tmp_tf_vector.getX(), tmp_tf_vector.getY());
}

// 修改：更新消息类型
void generateHermiteCurveForROS(
    const geometry_msgs::msg::Pose& start,  // 修改：消息类型
    const geometry_msgs::msg::Pose& end,    // 修改：消息类型
    const double vlength,
    std::vector<geometry_msgs::msg::PoseStamped>& wps)  // 修改：消息类型
{
  wps.clear();  // 新增：清空输出向量

  Element2D p0(0, 0), v0(0, 0), p1(0, 0), v1(0, 0);
  getPointAndVectorFromPose(start, &p0, &v0);
  getPointAndVectorFromPose(end, &p1, &v1);

  std::vector<Element2D> result = generateHermiteCurve(p0, v0, p1, v1, vlength);

  for (size_t i = 0; i < result.size(); i++)  // 修改：使用size_t
  {
    geometry_msgs::msg::PoseStamped wp;  // 修改：消息类型
    wp.pose.position.x = result.at(i).x;
    wp.pose.position.y = result.at(i).y;
    wp.pose.position.z = 0.0;  // 新增：设置z坐标

    wps.push_back(wp);
  }

  const double step = 0.05;
  fixPathDensity(wps, step);
}

std::vector<Element2D> generateHermiteCurve(const Element2D& p0,
                                            const Element2D& v0,
                                            const Element2D& p1,
                                            const Element2D& v1,
                                            const double vlength) {
  std::vector<Element2D> result;

  // 参数检查
  if (vlength <= 0) {
    return result;
  }

  const double interval = 0.05;
  double arcLength =
      std::hypot(p1.y - p0.y, p1.x - p0.x);  // 修改：使用std::hypot

  // 避免除零
  if (arcLength < std::numeric_limits<double>::epsilon()) {
    result.push_back(p0);
    return result;
  }

  int32_t divide = static_cast<int32_t>(
      std::ceil(arcLength / interval));  // 修改：使用static_cast

  for (int32_t i = 0; i < divide; i++) {
    double u = static_cast<double>(i) /
               static_cast<double>(divide - 1);  // 修改：使用static_cast
    double u_square = std::pow(u, 2);            // 修改：使用std::pow
    double u_cube = std::pow(u, 3);              // 修改：使用std::pow
    double coeff_p0 = 2 * u_cube - 3 * u_square + 1;
    double coeff_v0 = u_cube - 2 * u_square + u;
    double coeff_p1 = (-1) * 2 * u_cube + 3 * u_square;
    double coeff_v1 = u_cube - u_square;

    double x = p0.x * coeff_p0 + vlength * v0.x * coeff_v0 + p1.x * coeff_p1 +
               vlength * v1.x * coeff_v1;
    double y = p0.y * coeff_p0 + vlength * v0.y * coeff_v0 + p1.y * coeff_p1 +
               vlength * v1.y * coeff_v1;

    result.emplace_back(x, y);  // 修改：使用emplace_back提高效率
  }

  return result;
}

// 修改：更新消息类型
void fixPathDensity(
    std::vector<geometry_msgs::msg::PoseStamped>& path,  // 修改：消息类型
    const double& distanceDensity) {
  if (path.size() < 2 || distanceDensity <= 0)  // 修改：添加<=0检查
  {
    return;
  }

  double d = 0, a = 0;
  double margin = distanceDensity * 0.01;
  double remaining = 0;
  int nPoints = 0;
  std::vector<geometry_msgs::msg::PoseStamped> fixedPath;  // 修改：消息类型
  fixedPath.push_back(path.at(0));

  for (size_t si = 0, ei = 1; ei < path.size();)  // 修改：使用size_t
  {
    d += std::hypot(
             path.at(ei).pose.position.x -
                 path.at(ei - 1).pose.position.x,  // 修改：使用std::hypot
             path.at(ei).pose.position.y - path.at(ei - 1).pose.position.y) +
         remaining;
    a = std::atan2(path.at(ei).pose.position.y -
                       path.at(si).pose.position.y,  // 修改：使用std::atan2
                   path.at(ei).pose.position.x - path.at(si).pose.position.x);

    // 修改：使用tf2创建四元数
    tf2::Quaternion point_orientation;  // 修改：使用tf2::Quaternion
    point_orientation.setRPY(0.0, 0.0, a);
    geometry_msgs::msg::Quaternion ros_quat =
        tf2::toMsg(point_orientation);  // 修改：使用tf2::toMsg

    if (d < distanceDensity - margin)  // skip
    {
      ei++;
      remaining = 0;
    } else if (d > (distanceDensity + margin))  // skip
    {
      geometry_msgs::msg::PoseStamped pm = path.at(si);  // 修改：消息类型
      nPoints = static_cast<int>(d / distanceDensity);  // 修改：使用static_cast
      for (int k = 0; k < nPoints; k++) {
        pm.pose.position.x =
            pm.pose.position.x +
            distanceDensity * std::cos(a);  // 修改：使用std::cos
        pm.pose.position.y =
            pm.pose.position.y +
            distanceDensity * std::sin(a);  // 修改：使用std::sin
        pm.pose.orientation = ros_quat;
        fixedPath.push_back(pm);
      }
      remaining = d - nPoints * distanceDensity;
      si++;
      path.at(si) = pm;
      d = 0;
      ei++;
    } else {
      d = 0;
      remaining = 0;
      path.at(ei).pose.orientation = ros_quat;
      fixedPath.push_back(path.at(ei));
      ei++;
      si = ei - 1;
    }
  }

  // 设置第一个点的方向与第二个点相同
  if (fixedPath.size() > 1) {
    fixedPath.at(0).pose.orientation = fixedPath.at(1).pose.orientation;
  }

  path = fixedPath;
}

}  // namespace local_path_planner
