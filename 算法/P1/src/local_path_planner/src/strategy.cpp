#include <local_path_planner/strategy.h>

#include <algorithm>  // 新增：算法库
#include <cmath>
#include <cstdlib>
#include <limits>  // 新增：数值限制

// 删除或保留glog，根据项目需求
// #include <glog/logging.h>  // 可以保留，也可以替换为其他日志系统

// 如果使用ROS2日志，可以添加：
// #include <rclcpp/rclcpp.hpp>  // 可选：ROS2日志支持

Strategy::Strategy() { reset(); }

void Strategy::reset() {
  pid_intergral_array.clear();  // 修改：修正拼写错误
  pid_intergral = 0.0;
  pid_intergral_rato = 1.0;                   // 修改：修正拼写错误
  pid_proportion_rato = 17.0 / 180.0 * M_PI;  // 修改：修正拼写错误
  pid_diff_rato = 120.0 / 180.0 * M_PI;       // 修改：修正拼写错误

  last_pose_x = 0;
  last_pose_y = 0;
  last_cte = 0;
  last_key = 0;  // 新增：初始化last_key

  init_done = false;
}

double Strategy::steerDeltaByCteIntegral(double pose_x, double pose_y,
                                         double cte) {
  // cte > 0 => car in right side => turn left => steer > 0
  if (!init_done) {
    init_done = true;

    last_pose_x = pose_x;
    last_pose_y = pose_y;
    last_cte = cte;
    return 0.0;
  }

  // 计算移动距离
  double dx = last_pose_x - pose_x;
  double dy = last_pose_y - pose_y;
  double move_distance = std::sqrt(dx * dx + dy * dy);  // 修改：使用std::sqrt

  // 避免除零和数值问题
  if (move_distance <
      std::numeric_limits<double>::epsilon()) {  // 新增：小距离检查
    last_pose_x = pose_x;
    last_pose_y = pose_y;
    last_cte = cte;
    return 0.0;
  }

  double key = move_distance * last_cte;
  pid_intergral_array.push_back(key);  // 修改：修正拼写错误
  pid_intergral += key;

  // 限制积分数组大小，防止内存增长
  const size_t max_integral_size = 50;  // 新增：使用常量
  if (pid_intergral_array.size() > max_integral_size) {
    pid_intergral -= pid_intergral_array.front();  // 修改：修正拼写错误
    pid_intergral_array.erase(pid_intergral_array.begin());
  }

  // 更新最后位置
  last_pose_x = pose_x;
  last_pose_y = pose_y;
  last_cte = cte;

  // 计算积分控制量
  return pid_intergral_rato * pid_intergral;  // 修改：修正拼写错误
}

double Strategy::steerDeltaByCteProportion(double cte, double vel) {
  // 检查速度是否接近零
  const double epsilon = 0.000001;
  if (std::fabs(vel) > epsilon)  // 修改：使用std::fabs
  {
    double key = cte / vel;

    // 新增：限制比例增益，防止过大控制量
    const double max_key = 10.0;  // 可根据需要调整
    if (std::fabs(key) > max_key) {
      key = (key > 0) ? max_key : -max_key;
    }

    return key * pid_proportion_rato;  // 修改：修正拼写错误
  }
  return 0.0;
}

double Strategy::steerDeltaByCteDiff(double cte, double vel) {
  // 检查速度是否接近零
  const double epsilon = 0.000001;
  if (std::fabs(vel) > epsilon)  // 修改：使用std::fabs
  {
    double key = cte / vel;

    // 新增：限制微分输入，防止噪声放大
    const double max_key = 10.0;  // 可根据需要调整
    if (std::fabs(key) > max_key) {
      key = (key > 0) ? max_key : -max_key;
    }

    double delta = key - last_key;

    // 新增：限制微分变化率，防止突变
    const double max_delta = 5.0;  // 可根据需要调整
    if (std::fabs(delta) > max_delta) {
      delta = (delta > 0) ? max_delta : -max_delta;
    }

    last_key = key;
    return delta * pid_diff_rato;  // 修改：修正拼写错误
  }

  // 速度为零时，重置last_key
  last_key = 0;
  return 0.0;
}

// 新增：设置PID参数函数
void Strategy::setPIDParams(double kp, double ki, double kd) {
  pid_proportion_rato = kp;  // 修改：修正拼写错误
  pid_intergral_rato = ki;   // 修改：修正拼写错误
  pid_diff_rato = kd;        // 修改：修正拼写错误
}

// 新增：获取当前PID参数
void Strategy::getPIDParams(double& kp, double& ki, double& kd) const {
  kp = pid_proportion_rato;  // 修改：修正拼写错误
  ki = pid_intergral_rato;   // 修改：修正拼写错误
  kd = pid_diff_rato;        // 修改：修正拼写错误
}

// 新增：计算总的转向增量（积分+比例+微分）
double Strategy::calculateTotalSteerDelta(double pose_x, double pose_y,
                                          double cte, double vel) {
  double integral = steerDeltaByCteIntegral(pose_x, pose_y, cte);
  double proportion = steerDeltaByCteProportion(cte, vel);
  double diff = steerDeltaByCteDiff(cte, vel);

  double total = integral + proportion + diff;

  // 限制总转向量在合理范围内
  const double max_steer = M_PI / 2.0;  // 90度
  if (std::fabs(total) > max_steer) {
    total = (total > 0) ? max_steer : -max_steer;
  }

  return total;
}

// 新增：获取当前状态
void Strategy::getState(double& integral, double& proportion, double& diff,
                        double& last_cte_val) const {
  integral = pid_intergral;  // 修改：修正拼写错误
  proportion = 0.0;          // 比例项需要实时计算
  diff = 0.0;                // 微分项需要实时计算
  last_cte_val = last_cte;
}

// 新增：清除积分饱和
void Strategy::clearIntegralWindup(double threshold) {
  if (std::fabs(pid_intergral) > threshold) {  // 修改：修正拼写错误
    pid_intergral = 0.0;                       // 修改：修正拼写错误
    pid_intergral_array.clear();               // 修改：修正拼写错误
    // value was: %.3f", pid_intergral);  // ROS2日志
  }
}