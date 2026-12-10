#include <gtest/gtest.h>
#include <gmock/gmock.h>
#include <cmath>
#include <vector>
#include <memory>
#include <limits>
#include <chrono>

// 包含必要的头文件
#include <geometry_msgs/msg/quaternion.hpp>
#include <geometry_msgs/msg/point.hpp>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <geometry_msgs/msg/point_stamped.hpp>
#include <geometry_msgs/msg/twist.hpp>
#include <nav_msgs/msg/odometry.hpp>
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>
#include <rclcpp/rclcpp.hpp>
#include <rclcpp/parameter.hpp>
#include <tf2_ros/buffer.h>
#include <tf2_ros/transform_listener.h>

// 包含MoveBase头文件
#include "move_base/move_base.h"

// 包含自定义消息类型
// #include "ld_planning_msgs/msg/planning_result.hpp"
#include "sta_nav_msgs/msg/route_path.hpp"
#include "sta_common_msgs/msg/nav_limit.hpp"
#include "sta_control_msgs/msg/vehicle_control.hpp"
#include "sta_ui_msgs/msg/vehicle_state.hpp"
#include "move_base_msgs/action/move_base.hpp"

// =============================================================================
// 命名空间和工具函数定义
// =============================================================================
namespace move_base_ros2_test {

// 辅助函数：从四元数获取偏航角
double getYawFromQuaternion(const geometry_msgs::msg::Quaternion & q) {
  tf2::Quaternion tf_q;
  tf2::fromMsg(q, tf_q);
  tf2::Matrix3x3 rot_matrix(tf_q);
  double roll, pitch, yaw;
  rot_matrix.getRPY(roll, pitch, yaw);
  return yaw;
}

// 辅助函数：从偏航角创建四元数
geometry_msgs::msg::Quaternion createQuaternionFromYaw(double yaw) {
  tf2::Quaternion q;
  q.setRPY(0, 0, yaw);
  return tf2::toMsg(q);
}

// 辅助函数：角度规范化
double normalizeAngle(double angle) {
  if (!std::isfinite(angle)) {
    return angle;
  }
  angle = std::fmod(angle, 2 * M_PI);
  if (angle < 0) {
    angle += 2 * M_PI;
  }
  return angle;
}

// 辅助函数：检查角度是否在容差内
bool checkYaw(double yaw_robot, double yaw_goal, double theta_tolerance) {
  yaw_robot = normalizeAngle(yaw_robot);
  yaw_goal = normalizeAngle(yaw_goal);

  double diff_yaw = std::fabs(yaw_robot - yaw_goal);
  if (diff_yaw < theta_tolerance) {
    return true;
  }
  if (std::fabs(diff_yaw - 2 * M_PI) < theta_tolerance) {
    return true;
  }
  return false;
}

// 辅助函数：添加直线路径点（简化版）
void addLine(
  const geometry_msgs::msg::Point & start,
  const geometry_msgs::msg::Point & end,
  std::vector<geometry_msgs::msg::PoseStamped> & path)
{
  path.clear();
  double start_yaw = std::atan2(end.y - start.y, end.x - start.x);
  double res = 0.1;  // 简化分辨率
  double line_length = std::hypot(end.x - start.x, end.y - start.y);
  if (line_length < 1e-6) return;

  geometry_msgs::msg::PoseStamped rpt;
  rpt.pose.orientation = createQuaternionFromYaw(start_yaw);

  for (double t = 0.0; t < line_length; t += res) {
    rpt.pose.position.x = start.x + t * std::cos(start_yaw);
    rpt.pose.position.y = start.y + t * std::sin(start_yaw);
    path.push_back(rpt);
  }
  // 添加终点
  rpt.pose.position.x = end.x;
  rpt.pose.position.y = end.y;
  path.push_back(rpt);
}

}  // namespace move_base_ros2_test

// =============================================================================
// 测试夹具：用于共享测试设置和清理
// =============================================================================
class MoveBaseUtilsTest : public ::testing::Test {
protected:
  void SetUp() override {
    // 初始化测试数据
  }

  void TearDown() override {
    // 清理测试数据
  }
};

// =============================================================================
// 工具函数测试套件
// =============================================================================

// 测试 getYawFromQuaternion 函数
TEST_F(MoveBaseUtilsTest, GetYawFromQuaternion_NoRotation) {
  // 等价类：无旋转四元数
  geometry_msgs::msg::Quaternion q;
  q.w = 1.0; q.x = 0.0; q.y = 0.0; q.z = 0.0;
  double yaw = move_base_ros2_test::getYawFromQuaternion(q);
  EXPECT_NEAR(yaw, 0.0, 1e-6);
}

TEST_F(MoveBaseUtilsTest, GetYawFromQuaternion_90Degrees) {
  // 等价类：90度旋转
  geometry_msgs::msg::Quaternion q;
  q.w = 0.7071067811865476; q.x = 0.0; q.y = 0.0; q.z = 0.7071067811865475;
  double yaw = move_base_ros2_test::getYawFromQuaternion(q);
  EXPECT_NEAR(yaw, M_PI / 2, 1e-6);
}

TEST_F(MoveBaseUtilsTest, GetYawFromQuaternion_180Degrees) {
  // 边界值：180度旋转
  geometry_msgs::msg::Quaternion q;
  q.w = 0.0; q.x = 0.0; q.y = 0.0; q.z = 1.0;
  double yaw = move_base_ros2_test::getYawFromQuaternion(q);
  EXPECT_NEAR(yaw, M_PI, 1e-6);
}

TEST_F(MoveBaseUtilsTest, GetYawFromQuaternion_Negative90Degrees) {
  // 等价类：负90度旋转
  geometry_msgs::msg::Quaternion q;
  q.w = 0.7071067811865476; q.x = 0.0; q.y = 0.0; q.z = -0.7071067811865475;
  double yaw = move_base_ros2_test::getYawFromQuaternion(q);
  EXPECT_NEAR(yaw, -M_PI / 2, 1e-6);
}

TEST_F(MoveBaseUtilsTest, GetYawFromQuaternion_InvalidQuaternion) {
  // 异常情况：无效四元数（非单位四元数）
  geometry_msgs::msg::Quaternion q;
  q.w = 2.0; q.x = 0.0; q.y = 0.0; q.z = 0.0;  // 非单位四元数
  double yaw = move_base_ros2_test::getYawFromQuaternion(q);
  // 对于非单位四元数，结果可能不准确，但函数应不崩溃
  EXPECT_TRUE(std::isfinite(yaw));
}

// 测试 createQuaternionFromYaw 函数
TEST_F(MoveBaseUtilsTest, CreateQuaternionFromYaw) {
  double yaw = M_PI / 4;
  auto q = move_base_ros2_test::createQuaternionFromYaw(yaw);
  EXPECT_NEAR(q.w, std::cos(yaw / 2), 1e-6);
  EXPECT_NEAR(q.z, std::sin(yaw / 2), 1e-6);
  EXPECT_NEAR(q.x, 0.0, 1e-6);
  EXPECT_NEAR(q.y, 0.0, 1e-6);
}

TEST_F(MoveBaseUtilsTest, CreateQuaternionFromYaw_Zero) {
  // 边界值：零角度
  double yaw = 0.0;
  auto q = move_base_ros2_test::createQuaternionFromYaw(yaw);
  EXPECT_NEAR(q.w, 1.0, 1e-6);
  EXPECT_NEAR(q.z, 0.0, 1e-6);
}

TEST_F(MoveBaseUtilsTest, CreateQuaternionFromYaw_FullCircle) {
  // 边界值：完整圆周 (2π应该等价于0)
  double yaw = 2 * M_PI;
  auto q = move_base_ros2_test::createQuaternionFromYaw(yaw);
  // 由于浮点精度，2π可能产生-1而不是1，但这是等价的
  EXPECT_TRUE(std::abs(std::abs(q.w) - 1.0) < 1e-6);
  EXPECT_NEAR(q.z, 0.0, 1e-6);
}

// 测试 normalizeAngle 函数
TEST_F(MoveBaseUtilsTest, NormalizeAngle) {
  // 等价类：大于2π的角度
  EXPECT_NEAR(move_base_ros2_test::normalizeAngle(3.5 * M_PI), 1.5 * M_PI, 1e-6);
  // 等价类：小于0的角度
  EXPECT_NEAR(move_base_ros2_test::normalizeAngle(-3.5 * M_PI), 0.5 * M_PI, 1e-6);
  // 边界值：π
  EXPECT_NEAR(move_base_ros2_test::normalizeAngle(M_PI), M_PI, 1e-6);
  // 边界值：2π
  EXPECT_NEAR(move_base_ros2_test::normalizeAngle(2 * M_PI), 0.0, 1e-6);
}

TEST_F(MoveBaseUtilsTest, NormalizeAngle_NaN) {
  // 异常情况：NaN输入
  double nan_val = std::numeric_limits<double>::quiet_NaN();
  EXPECT_TRUE(std::isnan(move_base_ros2_test::normalizeAngle(nan_val)));
}

TEST_F(MoveBaseUtilsTest, NormalizeAngle_Infinity) {
  // 异常情况：无穷大输入
  EXPECT_TRUE(std::isinf(move_base_ros2_test::normalizeAngle(std::numeric_limits<double>::infinity())));
}

// 测试 checkYaw 函数
TEST_F(MoveBaseUtilsTest, CheckYaw_WithinTolerance) {
  EXPECT_TRUE(move_base_ros2_test::checkYaw(0.0, 0.1, 0.2));
  EXPECT_TRUE(move_base_ros2_test::checkYaw(2 * M_PI - 0.1, 0.0, 0.2));
}

TEST_F(MoveBaseUtilsTest, CheckYaw_OutsideTolerance) {
  EXPECT_FALSE(move_base_ros2_test::checkYaw(0.0, 1.0, 0.2));
}

TEST_F(MoveBaseUtilsTest, CheckYaw_BoundaryTolerance) {
  // 边界值：正好在容差内
  EXPECT_TRUE(move_base_ros2_test::checkYaw(0.0, 0.199999, 0.2));  // 稍微小于0.2
  // 边界值：正好在容差外
  EXPECT_FALSE(move_base_ros2_test::checkYaw(0.0, 0.200001, 0.2));  // 稍微大于0.2
}

TEST_F(MoveBaseUtilsTest, CheckYaw_WrapAround) {
  // 测试角度环绕
  EXPECT_TRUE(move_base_ros2_test::checkYaw(2 * M_PI - 0.1, 0.0, 0.15));
  EXPECT_TRUE(move_base_ros2_test::checkYaw(0.0, 2 * M_PI - 0.1, 0.15));
}

// 测试 addLine 函数
TEST_F(MoveBaseUtilsTest, AddLine_Basic) {
  geometry_msgs::msg::Point start, end;
  start.x = 0; start.y = 0; start.z = 0;
  end.x = 1; end.y = 0; end.z = 0;
  std::vector<geometry_msgs::msg::PoseStamped> path;
  move_base_ros2_test::addLine(start, end, path);
  ASSERT_GT(path.size(), 0);
  EXPECT_NEAR(path[0].pose.position.x, 0.0, 1e-6);
  EXPECT_NEAR(path.back().pose.position.x, 1.0, 1e-6);
}

TEST_F(MoveBaseUtilsTest, AddLine_ZeroLength) {
  geometry_msgs::msg::Point start, end;
  start.x = 0; start.y = 0; start.z = 0;
  end.x = 0; end.y = 0; end.z = 0;
  std::vector<geometry_msgs::msg::PoseStamped> path;
  move_base_ros2_test::addLine(start, end, path);
  EXPECT_EQ(path.size(), 0);
}

TEST_F(MoveBaseUtilsTest, AddLine_Vertical) {
  // 等价类：垂直线
  geometry_msgs::msg::Point start, end;
  start.x = 0; start.y = 0; start.z = 0;
  end.x = 0; end.y = 1; end.z = 0;
  std::vector<geometry_msgs::msg::PoseStamped> path;
  move_base_ros2_test::addLine(start, end, path);
  ASSERT_GT(path.size(), 0);
  EXPECT_NEAR(path.back().pose.position.y, 1.0, 1e-6);
}

TEST_F(MoveBaseUtilsTest, AddLine_Diagonal) {
  // 等价类：对角线
  geometry_msgs::msg::Point start, end;
  start.x = 0; start.y = 0; start.z = 0;
  end.x = 1; end.y = 1; end.z = 0;
  std::vector<geometry_msgs::msg::PoseStamped> path;
  move_base_ros2_test::addLine(start, end, path);
  ASSERT_GT(path.size(), 0);
  EXPECT_NEAR(path.back().pose.position.x, 1.0, 1e-6);
  EXPECT_NEAR(path.back().pose.position.y, 1.0, 1e-6);
}

// =============================================================================
// 参数化测试示例
// =============================================================================
class AngleNormalizationTest : public ::testing::TestWithParam<std::tuple<double, double>> {};

TEST_P(AngleNormalizationTest, NormalizeAngleParametrized) {
  auto [input, expected] = GetParam();
  EXPECT_NEAR(move_base_ros2_test::normalizeAngle(input), expected, 1e-6);
}

INSTANTIATE_TEST_SUITE_P(
  AngleNormalizationTests,
  AngleNormalizationTest,
  ::testing::Values(
    std::make_tuple(0.0, 0.0),
    std::make_tuple(M_PI, M_PI),
    std::make_tuple(2 * M_PI, 0.0),
    std::make_tuple(3 * M_PI, M_PI),
    std::make_tuple(-M_PI, M_PI),
    std::make_tuple(-3 * M_PI, M_PI)
  )
);

// =============================================================================
// 性能测试（如果需要）
// =============================================================================
TEST_F(MoveBaseUtilsTest, DISABLED_Performance_AddLine) {
  // 性能测试：可以标记为DISABLED_，在需要时运行
  geometry_msgs::msg::Point start, end;
  start.x = 0; start.y = 0; start.z = 0;
  end.x = 100; end.y = 100; end.z = 0;
  std::vector<geometry_msgs::msg::PoseStamped> path;

  auto start_time = std::chrono::high_resolution_clock::now();
  move_base_ros2_test::addLine(start, end, path);
  auto end_time = std::chrono::high_resolution_clock::now();

  auto duration = std::chrono::duration_cast<std::chrono::microseconds>(end_time - start_time);
  EXPECT_LT(duration.count(), 1000);  // 期望小于1ms
}

// =============================================================================
// 集成测试示例（简单的非mock测试）
// =============================================================================
class MoveBaseIntegrationTest : public ::testing::Test {
protected:
  void SetUp() override {
    // 这里可以初始化一些共享资源
  }

  void TearDown() override {
    // 清理资源
  }
};

TEST_F(MoveBaseIntegrationTest, NamespaceFunctionsAccessible) {
  // 测试命名空间函数可访问性
  geometry_msgs::msg::Quaternion q;
  q.w = 1.0; q.x = 0.0; q.y = 0.0; q.z = 0.0;
  double yaw = move_base_ros2_test::getYawFromQuaternion(q);
  EXPECT_NEAR(yaw, 0.0, 1e-6);
}

TEST_F(MoveBaseIntegrationTest, QuaternionRoundTrip) {
  // 测试四元数往返转换
  double original_yaw = M_PI / 3;
  auto q = move_base_ros2_test::createQuaternionFromYaw(original_yaw);
  double recovered_yaw = move_base_ros2_test::getYawFromQuaternion(q);
  EXPECT_NEAR(recovered_yaw, original_yaw, 1e-6);
}

// =============================================================================
// 主函数
// =============================================================================
int main(int argc, char **argv) {
  ::testing::InitGoogleTest(&argc, argv);
  return RUN_ALL_TESTS();
}
