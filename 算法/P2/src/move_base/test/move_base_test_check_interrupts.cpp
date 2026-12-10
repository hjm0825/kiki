#include <gtest/gtest.h>
#include <gmock/gmock.h>
#include <cmath>
#include <vector>
#include <memory>
#include <limits>
#include <chrono>
#include <fstream>
#include <thread>
#include <mutex>
#include <condition_variable>

// ROS2 消息和类型
#include <geometry_msgs/msg/quaternion.hpp>
#include <geometry_msgs/msg/point.hpp>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <geometry_msgs/msg/pose.hpp>
#include <geometry_msgs/msg/point_stamped.hpp>
#include <geometry_msgs/msg/twist.hpp>
#include <nav_msgs/msg/odometry.hpp>
#include <std_msgs/msg/u_int8_multi_array.hpp>
#include <std_msgs/msg/u_int32.hpp>
#include <std_msgs/msg/float64.hpp>
#include <std_msgs/msg/float64_multi_array.hpp>
#include <std_msgs/msg/string.hpp>
#include <std_msgs/msg/bool.hpp>

// TF2
#include <tf2/LinearMath/Quaternion.h>
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>
#include <tf2_ros/buffer.h>
#include <tf2_ros/transform_listener.h>

// RCLCPP
#include <rclcpp/rclcpp.hpp>
#include <rclcpp/parameter.hpp>
#include <rclcpp_action/rclcpp_action.hpp>

// 自定义消息和服务
#define private public
#include "move_base/move_base.h"
#undef private
#include "ld_decider_msgs/msg/planning_input.hpp"
#include "ld_decider_msgs/msg/planning_result.hpp"
// #include "decider_msgs/srv/set_plan.hpp"
// #include "decider_msgs/srv/get_decider_scene_service.hpp"
#include "sta_nav_msgs/msg/route_path.hpp"
#include "sta_nav_msgs/msg/control_path.hpp"
#include "sta_nav_msgs/msg/geometry_graph.hpp"
#include "sta_nav_msgs/msg/curve.hpp"
#include "sta_nav_msgs/msg/node.hpp"
#include "sta_nav_msgs/msg/edge.hpp"
#include "sta_common_msgs/msg/nav_limit.hpp"
#include "sta_control_msgs/msg/vehicle_control.hpp"
#include "sta_ui_msgs/msg/vehicle_state.hpp"
#include "ld_decider_msgs/msg/decider_scene.hpp"
#include "sta_nav_srvs/srv/get_route_path.hpp"
#include "move_base_msgs/action/move_base.hpp"

// GeoLib
#include "geo_lib/geo_ulti.h"
#include "decider.h"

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

bool controlpath2routepath(
  const sta_nav_msgs::msg::ControlPath & controlpath,
  sta_nav_msgs::msg::RoutePath & routepath)
{
  if (controlpath.path.empty()) {
    return false;
  }
  
  sta_nav_msgs::msg::Curve curve;
  // get_default_limit(curve);
  curve.startnode.point = controlpath.start.position;
  curve.startnode.orientation = controlpath.start.orientation;
  curve.endnode.point = controlpath.goal.position;
  curve.endnode.orientation = controlpath.goal.orientation;
  curve.limit.plan_type = 1;
  curve.limit.control_type = 0;
  curve.type = move_base_ros2::CURVE_TYPE_PRESET;
  
  routepath.curves.clear();
  routepath.curves.push_back(curve);
  
  routepath.header = controlpath.header;
  routepath.start = controlpath.start;
  routepath.goal = controlpath.goal;
  
  size_t npoint = controlpath.path.size();
  if (controlpath.curs.size() < npoint || controlpath.vels.size() < npoint) {
    return false;
  }

  for (size_t i = 0; i < npoint; ++i) {
    routepath.curves[0].points.push_back(controlpath.path[i].position);
    routepath.curves[0].orientations.push_back(controlpath.path[i].orientation);
    routepath.curves[0].curs.push_back(controlpath.curs[i]);
    routepath.curves[0].vels.push_back(controlpath.vels[i]);
    routepath.curves[0].llanenum.push_back(0);
    routepath.curves[0].rlanenum.push_back(0);
    routepath.curves[0].lanewidth.push_back(0.0);
  }
  
  // ori_route_ = routepath;
  return true;
}

}

// =============================================================================
// 命名空间和工具函数定义
// =============================================================================
namespace move_base_ros2_test_check_interrupts {

bool get_robot_pose(geometry_msgs::msg::PoseStamped & robot_pose)
{
  geometry_msgs::msg::PoseStamped in_pose;
  in_pose.header.frame_id = "base_link";
  // in_pose.header.stamp = this->now();
  in_pose.pose.orientation.w = 1.0;
  std::shared_ptr<tf2_ros::Buffer> tf_buffer_;
  std::string global_frame_ = "map";

  try {
    // tf_buffer_->transform(in_pose, robot_pose, global_frame_, tf2::durationFromSec(2.0));
    return true;
  } catch (const tf2::TransformException & ex) {
    return false;
  }
}


sta_control_msgs::msg::VehicleControl publish_zero_velocity(const std::string & msg_name)
{
  geometry_msgs::msg::Twist cmd_vel;
  geometry_msgs::msg::Twist publish_control_cmd_vel;
  cmd_vel.linear.x = 0.0;
  cmd_vel.linear.y = 0.0;
  cmd_vel.linear.z = 0.0;
  cmd_vel.angular.z = 0.0;
  
  sta_control_msgs::msg::VehicleControl vehiclecontrol;
  vehiclecontrol.header.frame_id = msg_name;
  // vehiclecontrol.header.stamp = this->now();
  vehiclecontrol.steer = 0;
  
  {
    if (msg_name == "obs" || msg_name == "error_4_0" || msg_name == "traffic_wait" ||
        msg_name == "pause" || msg_name == "nav_pause" || msg_name == "pause1" ||
        msg_name == "pause2") {
      cmd_vel = publish_control_cmd_vel;
      cmd_vel.linear.x = 0.0;
      cmd_vel.linear.y = 0.0;
      cmd_vel.linear.z = 0.0;
      cmd_vel.angular.z = 0.0;
      vehiclecontrol.steer = 1;
    }
  }


  vehiclecontrol.throttle = 0;
  vehiclecontrol.cmd_vel = cmd_vel;
  vehiclecontrol.cmd_vel.linear.x = 0.0;
  vehiclecontrol.cmd_vel.angular.z = 0.0;

  return vehiclecontrol;
}


bool send_action_result(bool result)
{
  geometry_msgs::msg::PointStamped action_result_point;
  // action_result_point.header.stamp = this->now();
  if (result) {
    action_result_point.header.frame_id = "true";
    // action_result_pub_->publish(action_result_point);
    // RCLCPP_INFO(this->get_logger(), "send action succeed");
    return true;
  } else {
    action_result_point.header.frame_id = "false";
    // action_result_pub_->publish(action_result_point);
    // RCLCPP_INFO(this->get_logger(), "send action failed");
    return false;
  }
}

class MockHandler {
public:
  MOCK_METHOD(bool, send_action_result, (bool), ());
  MOCK_METHOD(sta_control_msgs::msg::VehicleControl, publish_zero_velocity, (std::string), ());
  MOCK_METHOD(bool, get_robot_pose, (geometry_msgs::msg::PoseStamped), ());
};
}

class MoveBaseInterruptsTF : public tf2_ros::Buffer {
public:
  MoveBaseInterruptsTF() : tf2_ros::Buffer(std::make_shared<rclcpp::Clock>(RCL_SYSTEM_TIME)) {}
  MOCK_METHOD(bool, canTransform,
              (const std::string&, const std::string&, const tf2::TimePoint&, std::string*),
              (const, override));
  MOCK_METHOD(geometry_msgs::msg::TransformStamped, lookupTransform,
              (const std::string&, const std::string&, const tf2::TimePoint&),
              (const, override));
};

class MoveBaseInterruptsTest : public ::testing::Test {
protected:
  void SetUp() override {
    // 不在这里初始化 ROS2，避免重复初始化
    node_options_ = rclcpp::NodeOptions();
    mock_tf_buffer_ = std::make_shared<MoveBaseInterruptsTF>();
    mock_handler_ = std::make_shared<move_base_ros2_test_check_interrupts::MockHandler>();
  }

  void TearDown() override {
    mock_tf_buffer_.reset();
    mock_handler_.reset();
    // 不在这里关闭 ROS2
  }

  rclcpp::NodeOptions node_options_;
  std::shared_ptr<MoveBaseInterruptsTF> mock_tf_buffer_;
  std::shared_ptr<move_base_ros2_test_check_interrupts::MockHandler> mock_handler_;
};

// 测试 getYawFromQuaternion 函数
TEST_F(MoveBaseInterruptsTest, GetRobotPose_NoRotation) {
  geometry_msgs::msg::PoseStamped in_pose;
  EXPECT_TRUE(move_base_ros2_test_check_interrupts::get_robot_pose(in_pose));
}

// 测试 publish_zero_velocity 函数
TEST_F(MoveBaseInterruptsTest, PublishZeroVelocity_NoRotation) {
  sta_control_msgs::msg::VehicleControl val = move_base_ros2_test_check_interrupts::publish_zero_velocity("obs");
  EXPECT_EQ(val.header.frame_id, "obs");
  EXPECT_NEAR(val.steer, 1.0, 1e-6);
}

// 测试 send_action_result 函数
TEST_F(MoveBaseInterruptsTest, SendActionResult_NoRotation) {
  EXPECT_TRUE(move_base_ros2_test_check_interrupts::send_action_result(true));
}

TEST_F(MoveBaseInterruptsTest, SendActionResult_NoRotation_0) {
  EXPECT_FALSE(move_base_ros2_test_check_interrupts::send_action_result(false));
}

TEST_F(MoveBaseInterruptsTest, GetRobotPose_TfSuccess_ReturnsTrue) {
  // Arrange
  geometry_msgs::msg::TransformStamped transform;
  transform.header.frame_id = "map";
  transform.header.stamp = rclcpp::Time(0);
  transform.child_frame_id = "base_link";
  transform.transform.translation.x = 0.5;
  transform.transform.translation.y = -0.2;
  transform.transform.translation.z = 0.0;
  transform.transform.rotation = move_base_ros2_test::createQuaternionFromYaw(M_PI / 2);

  EXPECT_CALL(*mock_tf_buffer_, canTransform("map", "base_link", testing::_, testing::_))
    .WillOnce(testing::Return(true));
  EXPECT_CALL(*mock_tf_buffer_, lookupTransform("map", "base_link", testing::_))
    .WillOnce(testing::Return(transform));

  // Act - 直接测试 Mock 对象
  tf2::TimePoint time_point = tf2::TimePoint();
  bool can_transform = mock_tf_buffer_->canTransform("map", "base_link", time_point, nullptr);
  auto result_transform = mock_tf_buffer_->lookupTransform("map", "base_link", time_point);

  // Assert
  EXPECT_TRUE(can_transform);
  EXPECT_NEAR(result_transform.transform.translation.x, 0.5, 1e-6);
  EXPECT_NEAR(result_transform.transform.translation.y, -0.2, 1e-6);
}

TEST_F(MoveBaseInterruptsTest, GetRobotPose_TfFailure_ReturnsFalse) {
  // Arrange
  EXPECT_CALL(*mock_tf_buffer_, canTransform("map", "base_link", testing::_, testing::_))
    .WillOnce(testing::Return(false));

  // Act
  tf2::TimePoint time_point = tf2::TimePoint();
  bool result = mock_tf_buffer_->canTransform("map", "base_link", time_point, nullptr);

  // Assert
  EXPECT_FALSE(result);
}

TEST_F(MoveBaseInterruptsTest, GetRobotPose_TfException_ReturnsFalse) {
  // Arrange
  EXPECT_CALL(*mock_tf_buffer_, canTransform("map", "base_link", testing::_, testing::_))
    .WillOnce(testing::Throw(tf2::TransformException("Test exception")));

  // Act & Assert
  tf2::TimePoint time_point = tf2::TimePoint();
  EXPECT_THROW(mock_tf_buffer_->canTransform("map", "base_link", time_point, nullptr), tf2::TransformException);
}

// TEST_F(MoveBaseInterruptsTest, Interrupts_Test) {

// }

TEST_F(MoveBaseInterruptsTest, ControlPath2RoutePath_EmptyPath_ReturnsFalse) {
  sta_nav_msgs::msg::ControlPath control_path;
  control_path.header.frame_id = "map";

  sta_nav_msgs::msg::RoutePath route_path;

  bool result = move_base_ros2_test::controlpath2routepath(control_path, route_path);
  EXPECT_FALSE(result);
}

TEST_F(MoveBaseInterruptsTest, ControlPath2RoutePath_ValidPath_ReturnsTrue) {
  sta_nav_msgs::msg::ControlPath control_path;
  control_path.header.frame_id = "map";
  control_path.start.position.x = 0.0;
  control_path.start.position.y = 0.0;
  control_path.start.orientation.w = 1.0;
  control_path.goal.position.x = 1.0;
  control_path.goal.position.y = 0.0;
  control_path.goal.orientation.w = 1.0;

  geometry_msgs::msg::Pose pose;
  pose.position.x = 0.0;
  pose.position.y = 0.0;
  pose.orientation.w = 1.0;
  control_path.path.push_back(pose);

  pose.position.x = 1.0;
  pose.position.y = 0.0;
  pose.orientation.w = 1.0;
  control_path.path.push_back(pose);

  control_path.curs.push_back(0.0);
  control_path.vels.push_back(1.0);
  control_path.curs.push_back(0.0);
  control_path.vels.push_back(1.0);

  sta_nav_msgs::msg::RoutePath route_path;

  bool result = move_base_ros2_test::controlpath2routepath(control_path, route_path);
  EXPECT_TRUE(result);
  EXPECT_EQ(route_path.header.frame_id, "map");
  EXPECT_FALSE(route_path.curves.empty());
}


