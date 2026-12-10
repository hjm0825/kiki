/*

 * @Github: https://github.com/sunmiaozju

 */
#ifndef UTILS_H
#define UTILS_H

#include <math.h>  // 保留：C标准数学库

#include <cmath>  // 新增：C++标准数学库
// 删除：#include <ros/ros.h>  // ROS2不再需要这个头文件
#include <geometry_msgs/msg/point.hpp>  // 修改：添加msg::命名空间
#include <memory>                       // 新增：智能指针支持
#include <sstream>
#include <string>
#include <vector>

namespace local_path_planner {

// 为方便使用，添加类型别名
using Point = geometry_msgs::msg::Point;  // 新增：类型别名

class Mat3 {
  double m[3][3];

 public:
  Mat3() {
    // initialize Identity by default
    for (int i = 0; i < 3; i++)
      for (int j = 0; j < 3; j++) m[i][j] = 0;

    m[0][0] = m[1][1] = m[2][2] = 1;
  }

  Mat3(double transX, double transY, bool mirrorX, bool mirrorY) {
    m[0][0] = (mirrorX == true) ? -1 : 1;
    m[0][1] = 0;
    m[0][2] = transX;
    m[1][0] = 0;
    m[1][1] = (mirrorY == true) ? -1 : 1;
    m[1][2] = transY;
    m[2][0] = 0;
    m[2][1] = 0;
    m[2][2] = 1;
  }

  Mat3(double transX, double transY) {
    m[0][0] = 1;
    m[0][1] = 0;
    m[0][2] = transX;
    m[1][0] = 0;
    m[1][1] = 1;
    m[1][2] = transY;
    m[2][0] = 0;
    m[2][1] = 0;
    m[2][2] = 1;
  }

  Mat3(double rotation_angle) {
    double c = cos(rotation_angle);
    double s = sin(rotation_angle);
    m[0][0] = c;
    m[0][1] = -s;
    m[0][2] = 0;
    m[1][0] = s;
    m[1][1] = c;
    m[1][2] = 0;
    m[2][0] = 0;
    m[2][1] = 0;
    m[2][2] = 1;
  }

  // 修改：使用类型别名
  Point operator*(const Point& v)  // 修改：使用const引用
  {
    Point result;  // 修改：使用类型别名
    result.x = m[0][0] * v.x + m[0][1] * v.y + m[0][2] * 1;
    result.y = m[1][0] * v.x + m[1][1] * v.y + m[1][2] * 1;
    result.z = v.z;  // 保持z坐标不变
    return result;
  }

  // 新增：乘以向量的静态方法
  static void transformPoint(const double m[3][3], const Point& in_point,
                             Point& out_point)  // 修改：使用类型别名
  {
    out_point.x = m[0][0] * in_point.x + m[0][1] * in_point.y + m[0][2] * 1;
    out_point.y = m[1][0] * in_point.x + m[1][1] * in_point.y + m[1][2] * 1;
    out_point.z = in_point.z;
  }

  // 新增：获取变换矩阵
  void getMatrix(double output[3][3]) const {
    for (int i = 0; i < 3; i++)
      for (int j = 0; j < 3; j++) output[i][j] = m[i][j];
  }

  // 新增：设置变换矩阵
  void setMatrix(const double input[3][3]) {
    for (int i = 0; i < 3; i++)
      for (int j = 0; j < 3; j++) m[i][j] = input[i][j];
  }
};

class TrajectoryCost {
 public:
  int index;
  int relative_index;

  double cost;
  double priority_cost;    // 0 to 1
  double transition_cost;  // 0 to 1
  // double lateral_cost;
  double longitudinal_cost;

  double closest_obj_distance;
  // double closest_obj_velocity;

  bool bBlocked;
  double distance_from_center;

  TrajectoryCost() {
    index = -1;
    distance_from_center = 0;
    relative_index = -100;
    // closest_obj_velocity = 0;
    priority_cost = 0;
    transition_cost = 0;
    cost = 0;
    closest_obj_distance = -1;
    // lateral_cost = 0;
    longitudinal_cost = 0;
    bBlocked = false;
  }

  // 新增：带参数的构造函数
  TrajectoryCost(int idx, double cst, bool blocked = false) {
    index = idx;
    relative_index = idx;
    cost = cst;
    priority_cost = 0;
    transition_cost = 0;
    closest_obj_distance = -1;
    longitudinal_cost = 0;
    bBlocked = blocked;
    distance_from_center = 0;
  }

  std::string ToString() const  // 修改：添加const限定符
  {
    std::ostringstream str;
    str.precision(4);
    str << "Index: " << index;
    str << ", In : " << relative_index;
    str << ", Co : " << cost;
    str << ", Pr : " << priority_cost;
    str << ", Tr : " << transition_cost;
    // str << ", La : " << lateral_cost;
    str << ", Lo : " << longitudinal_cost;
    str << ", Bl : " << (bBlocked ? "true" : "false");
    str << ", Dist: " << closest_obj_distance;
    return str.str();
  }

  // 新增：重置函数
  void reset() {
    index = -1;
    relative_index = -100;
    cost = 0;
    priority_cost = 0;
    transition_cost = 0;
    closest_obj_distance = -1;
    longitudinal_cost = 0;
    bBlocked = false;
    distance_from_center = 0;
  }
};

class PlanningParams {
 public:
  double maxSpeed;
  double minSpeed;
  double planningDistance;
  double microPlanDistance;
  double carTipMargin;
  double rollInMargin;
  double rollInSpeedFactor;
  double pathDensity;
  double rollOutDensity;
  int rollOutNumber;
  double horizonDistance;
  double horizonRatio;
  double minFollowingDistance;  // should be bigger than Distance to follow
  double minDistanceToAvoid;  // should be smaller than minFollowingDistance and
                              // larger than maxDistanceToAvoid
  double maxDistanceToAvoid;  // should be smaller than minDistanceToAvoid
  double lateralSkipDistance;
  double speedProfileFactor;
  double smoothingDataWeight;
  double smoothingSmoothWeight;
  double smoothingToleranceError;

  double stopSignStopTime;

  double additionalBrakingDistance;
  double verticalSafetyDistance;
  double
      horizontalSafetyDistancel;  // 注意：拼写错误，应该是horizontalSafetyDistance

  double giveUpDistance;

  int nReliableCount;

  bool enableLaneChange;
  bool enableSwerving;
  bool enableFollowing;
  bool enableHeadingSmoothing;
  bool enableTrafficLightBehavior;
  bool enableStopSignBehavior;

  bool
      enabTrajectoryVelocities;  // 注意：拼写错误，应该是enableTrajectoryVelocities
  double minIndicationDistance;

  PlanningParams() {
    maxSpeed = 3;
    lateralSkipDistance = 6.0;
    minSpeed = 0;
    planningDistance = 10000;
    microPlanDistance = 30;
    carTipMargin = 4.0;
    rollInMargin = 12.0;
    rollInSpeedFactor = 0.25;
    pathDensity = 0.25;
    rollOutDensity = 0.5;
    rollOutNumber = 4;
    horizonDistance = 10;
    horizonRatio = 1.0;
    minFollowingDistance = 35;
    minDistanceToAvoid = 15;
    maxDistanceToAvoid = 5;
    speedProfileFactor = 1.0;
    smoothingDataWeight = 0.47;
    smoothingSmoothWeight = 0.2;
    smoothingToleranceError = 0.05;

    stopSignStopTime = 2.0;

    additionalBrakingDistance = 10.0;
    verticalSafetyDistance = 0.0;
    horizontalSafetyDistancel = 0.0;  // 修复拼写错误

    giveUpDistance = -4;
    nReliableCount = 2;

    enableHeadingSmoothing = false;
    enableSwerving = false;
    enableFollowing = false;
    enableTrafficLightBehavior = false;
    enableLaneChange = false;
    enableStopSignBehavior = false;
    enabTrajectoryVelocities = false;  // 修复拼写错误
    minIndicationDistance = 15;
  }

  // 新增：从参数设置函数
  void fromParameters(
      const std::vector<std::pair<std::string, double>>& params) {
    for (const auto& param : params) {
      if (param.first == "maxSpeed")
        maxSpeed = param.second;
      else if (param.first == "minSpeed")
        minSpeed = param.second;
      else if (param.first == "planningDistance")
        planningDistance = param.second;
      // 可以继续添加其他参数...
    }
  }

  // 新增：获取所有参数的字符串表示
  std::string toString() const {
    std::ostringstream ss;
    ss << "PlanningParams:\n";
    ss << "  maxSpeed: " << maxSpeed << "\n";
    ss << "  minSpeed: " << minSpeed << "\n";
    ss << "  planningDistance: " << planningDistance << "\n";
    ss << "  minFollowingDistance: " << minFollowingDistance << "\n";
    // 可以继续添加其他参数...
    return ss.str();
  }
};

class CAR_BASIC_INFO {
 public:
  double wheel_base;
  double length;
  double width;

  // 新增：安全距离
  double front_safe_distance;
  double rear_safe_distance;
  double lateral_safe_distance;

  CAR_BASIC_INFO() {
    wheel_base = 2.7;
    length = 4.3;
    width = 1.82;
    front_safe_distance = 0.5;    // 新增：默认值
    rear_safe_distance = 0.5;     // 新增：默认值
    lateral_safe_distance = 0.3;  // 新增：默认值
  }

  // 新增：计算车辆轮廓点
  void getVehicleOutline(
      std::vector<Point>& outline) const  // 修改：使用类型别名
  {
    outline.clear();

    // 车辆四个角点（局部坐标系，以车辆中心为原点）
    Point p;

    // 前右
    p.x = length / 2.0;
    p.y = width / 2.0;
    p.z = 0.0;
    outline.push_back(p);

    // 前左
    p.x = length / 2.0;
    p.y = -width / 2.0;
    outline.push_back(p);

    // 后左
    p.x = -length / 2.0;
    p.y = -width / 2.0;
    outline.push_back(p);

    // 后右
    p.x = -length / 2.0;
    p.y = width / 2.0;
    outline.push_back(p);
  }

  // 新增：获取带安全距离的车辆轮廓
  void getVehicleOutlineWithSafety(std::vector<Point>& outline) const {
    getVehicleOutline(outline);

    // 扩展安全距离
    for (auto& p : outline) {
      if (p.x > 0)
        p.x += front_safe_distance;  // 前方
      else
        p.x -= rear_safe_distance;  // 后方

      if (p.y > 0)
        p.y += lateral_safe_distance;  // 右侧
      else
        p.y -= lateral_safe_distance;  // 左侧
    }
  }
};

// 新增：工具函数
namespace utils {

// 计算两点间距离
inline double distance(const Point& p1, const Point& p2)  // 修改：使用类型别名
{
  double dx = p2.x - p1.x;
  double dy = p2.y - p1.y;
  double dz = p2.z - p1.z;
  return std::sqrt(dx * dx + dy * dy + dz * dz);
}

// 计算二维距离（忽略z）
inline double distance2D(const Point& p1, const Point& p2) {
  double dx = p2.x - p1.x;
  double dy = p2.y - p1.y;
  return std::sqrt(dx * dx + dy * dy);
}

// 角度归一化到[-π, π]
inline double normalizeAngle(double angle) {
  while (angle > M_PI) angle -= 2.0 * M_PI;
  while (angle < -M_PI) angle += 2.0 * M_PI;
  return angle;
}

// 线性插值
inline double lerp(double a, double b, double t) { return a + t * (b - a); }

// 点线性插值
inline Point lerpPoint(const Point& a, const Point& b,
                       double t)  // 修改：使用类型别名
{
  Point result;
  result.x = lerp(a.x, b.x, t);
  result.y = lerp(a.y, b.y, t);
  result.z = lerp(a.z, b.z, t);
  return result;
}
}  // namespace utils

}  // namespace local_path_planner

#endif  // UTILS_H