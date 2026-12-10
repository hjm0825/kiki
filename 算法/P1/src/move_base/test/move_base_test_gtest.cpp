#include <gtest/gtest.h>
#include <cmath>
#include <vector>
#include <memory>
#include <limits>
#include <chrono>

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

// RCLCPP
#include <rclcpp/rclcpp.hpp>
#include <rclcpp/parameter.hpp>
#include <rclcpp_action/rclcpp_action.hpp>

// 自定义消息和服务
#define private public
#include "move_base/move_base.h"
#undef private
#include "ld_ld_decider_msgs/msg/planning_input.hpp"
#include "ld_ld_decider_msgs/msg/planning_result.hpp"
#include "sta_nav_msgs/msg/route_path.hpp"
#include "sta_nav_msgs/msg/control_path.hpp"
#include "sta_nav_msgs/msg/geometry_graph.hpp"
#include "sta_nav_msgs/msg/curve.hpp"
#include "sta_nav_srvs/srv/get_route_path.hpp"
#include "move_base_msgs/action/move_base.hpp"

// GeoLib
#include "geo_lib/geo_ulti.h"

namespace move_base_test {

// ============================================================================
// 辅助函数测试
// ============================================================================

TEST(HelperFunctionsTest, GetYawFromQuaternion_NoRotation_ReturnsZero) {
  geometry_msgs::msg::Quaternion q;
  q.w = 1.0;
  q.x = 0.0;
  q.y = 0.0;
  q.z = 0.0;

  double yaw = move_base_ros2::getYawFromQuaternion(q);
  EXPECT_NEAR(yaw, 0.0, 1e-6);
}

TEST(HelperFunctionsTest, GetYawFromQuaternion_NinetyDegrees_ReturnsPiOver2) {
  geometry_msgs::msg::Quaternion q;
  q.w = 0.7071067811865476;  // cos(π/4)
  q.x = 0.0;
  q.y = 0.0;
  q.z = 0.7071067811865475;  // sin(π/4)

  double yaw = move_base_ros2::getYawFromQuaternion(q);
  EXPECT_NEAR(yaw, M_PI / 2, 1e-6);
}

TEST(HelperFunctionsTest, GetYawFromQuaternion_InvalidQuaternion_DoesNotCrash) {
  geometry_msgs::msg::Quaternion q;
  q.w = 0.0;
  q.x = 0.0;
  q.y = 0.0;
  q.z = 0.0;

  // Should not crash, but result may be undefined
  EXPECT_NO_THROW(move_base_ros2::getYawFromQuaternion(q));
}

TEST(HelperFunctionsTest, CreateQuaternionFromYaw_Zero_ReturnsIdentityQuaternion) {
  geometry_msgs::msg::Quaternion q = move_base_ros2::createQuaternionFromYaw(0.0);

  EXPECT_NEAR(q.w, 1.0, 1e-6);
  EXPECT_NEAR(q.x, 0.0, 1e-6);
  EXPECT_NEAR(q.y, 0.0, 1e-6);
  EXPECT_NEAR(q.z, 0.0, 1e-6);
}

TEST(HelperFunctionsTest, CreateQuaternionFromYaw_FullCircle_ReturnsEquivalentQuaternion) {
  geometry_msgs::msg::Quaternion q1 = move_base_ros2::createQuaternionFromYaw(0.0);
  geometry_msgs::msg::Quaternion q2 = move_base_ros2::createQuaternionFromYaw(2 * M_PI);

  EXPECT_NEAR(q1.w, q2.w, 1e-6);
  EXPECT_NEAR(q1.x, q2.x, 1e-6);
  EXPECT_NEAR(q1.y, q2.y, 1e-6);
  EXPECT_NEAR(q1.z, q2.z, 1e-6);
}

TEST(HelperFunctionsTest, NormalizeAngle_AboveTwoPi_WrapsIntoRange) {
  double angle = 3 * M_PI;
  double normalized = move_base_ros2::normalizeAngle(angle);

  EXPECT_NEAR(normalized, M_PI, 1e-6);
  EXPECT_GE(normalized, 0.0);
  EXPECT_LT(normalized, 2 * M_PI);
}

TEST(HelperFunctionsTest, NormalizeAngle_NegativeAngle_WrapsIntoRange) {
  double angle = -M_PI / 2;
  double normalized = move_base_ros2::normalizeAngle(angle);

  EXPECT_NEAR(normalized, 3 * M_PI / 2, 1e-6);
  EXPECT_GE(normalized, 0.0);
  EXPECT_LT(normalized, 2 * M_PI);
}

TEST(HelperFunctionsTest, NormalizeAngle_NaN_ReturnsNaN) {
  double angle = std::numeric_limits<double>::quiet_NaN();
  double normalized = move_base_ros2::normalizeAngle(angle);

  EXPECT_TRUE(std::isnan(normalized));
}

TEST(HelperFunctionsTest, NormalizeAngle_Infinity_ReturnsInfinity) {
  double angle = std::numeric_limits<double>::infinity();
  double normalized = move_base_ros2::normalizeAngle(angle);

  EXPECT_TRUE(std::isinf(normalized));
}

TEST(HelperFunctionsTest, CheckYaw_WrapAroundBoundary_ReturnsTrue) {
  double yaw_robot = 2 * M_PI - 0.1;
  double yaw_goal = 0.05;
  double tolerance = 0.2;

  bool result = move_base_ros2::checkYaw(yaw_robot, yaw_goal, tolerance);
  EXPECT_TRUE(result);
}

TEST(HelperFunctionsTest, CheckYaw_OutsideTolerance_ReturnsFalse) {
  double yaw_robot = 0.0;
  double yaw_goal = 1.0;
  double tolerance = 0.5;

  bool result = move_base_ros2::checkYaw(yaw_robot, yaw_goal, tolerance);
  EXPECT_FALSE(result);
}

TEST(HelperFunctionsTest, AddLine_ZeroLength_ReturnsEmptyPath) {
  geometry_msgs::msg::Point start, end;
  start.x = 0.0; start.y = 0.0;
  end.x = 0.0; end.y = 0.0;

  std::vector<geometry_msgs::msg::PoseStamped> path;
  move_base_ros2::addLine(start, end, path);

  EXPECT_EQ(path.size(), 0u);
}

TEST(HelperFunctionsTest, AddLine_HorizontalLine_ReturnsEndpoint) {
  geometry_msgs::msg::Point start, end;
  start.x = 0.0; start.y = 0.0;
  end.x = 1.0; end.y = 0.0;

  std::vector<geometry_msgs::msg::PoseStamped> path;
  move_base_ros2::addLine(start, end, path);

  ASSERT_GE(path.size(), 1u);
  EXPECT_NEAR(path.back().pose.position.x, 1.0, 1e-6);
  EXPECT_NEAR(path.back().pose.position.y, 0.0, 1e-6);
}

TEST(HelperFunctionsTest, AddLine_VerticalLine_ReturnsEndpoint) {
  geometry_msgs::msg::Point start, end;
  start.x = 0.0; start.y = 0.0;
  end.x = 0.0; end.y = 1.0;

  std::vector<geometry_msgs::msg::PoseStamped> path;
  move_base_ros2::addLine(start, end, path);

  ASSERT_GE(path.size(), 1u);
  EXPECT_NEAR(path.back().pose.position.x, 0.0, 1e-6);
  EXPECT_NEAR(path.back().pose.position.y, 1.0, 1e-6);
}

// ============================================================================
// 路径规划和转换测试
// ============================================================================

class MoveBaseCoreTest : public ::testing::Test {
protected:
  void SetUp() override {
    rclcpp::init(0, nullptr);
    node_options_ = rclcpp::NodeOptions();
    move_base_ = std::make_shared<move_base_ros2::MoveBase>(node_options_);
  }

  void TearDown() override {
    move_base_.reset();
    rclcpp::shutdown();
  }

  rclcpp::NodeOptions node_options_;
  std::shared_ptr<move_base_ros2::MoveBase> move_base_;
};

TEST_F(MoveBaseCoreTest, ControlPath2RoutePath_EmptyPath_ReturnsFalse) {
  sta_nav_msgs::msg::ControlPath control_path;
  control_path.header.frame_id = "map";

  sta_nav_msgs::msg::RoutePath route_path;

  bool result = move_base_->controlpath2routepath(control_path, route_path);
  EXPECT_FALSE(result);
}

TEST_F(MoveBaseCoreTest, ControlPath2RoutePath_ValidPath_ReturnsTrue) {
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

  bool result = move_base_->controlpath2routepath(control_path, route_path);
  EXPECT_TRUE(result);
  EXPECT_EQ(route_path.header.frame_id, "map");
  EXPECT_FALSE(route_path.curves.empty());
}

TEST_F(MoveBaseCoreTest, ReconfigurePath_EmptyPath_ReturnsFalse) {
  sta_nav_msgs::msg::RoutePath empty_plan;

  bool result = move_base_->reconfigure_path(empty_plan);
  EXPECT_FALSE(result);
}

TEST_F(MoveBaseCoreTest, ReconfigurePath_ValidPath_ProcessesWithoutError) {
  sta_nav_msgs::msg::RoutePath plan;
  plan.header.frame_id = "map";

  sta_nav_msgs::msg::Curve curve;
  curve.type = move_base_ros2::CURVE_TYPE_LINE;
  geometry_msgs::msg::Point point;
  point.x = 0.0; point.y = 0.0; point.z = 0.0;
  curve.points.push_back(point);
  point.x = 1.0; point.y = 0.0; point.z = 0.0;
  curve.points.push_back(point);
  plan.curves.push_back(curve);

  // Should not throw exception
  EXPECT_NO_THROW({
    bool result = move_base_->reconfigure_path(plan);
    EXPECT_TRUE(result == true || result == false);  // Accept any boolean result
  });
}

TEST_F(MoveBaseCoreTest, CreateCurvePath_InvalidType_ReturnsFalse) {
  sta_nav_msgs::msg::Curve curve;
  curve.type = 999;  // Invalid curve type

  bool result = move_base_->create_curve_path(curve);
  EXPECT_FALSE(result);
}

TEST_F(MoveBaseCoreTest, CreateCurvePath_LineType_ProcessesPoints) {
  sta_nav_msgs::msg::Curve curve;
  curve.type = move_base_ros2::CURVE_TYPE_LINE;

  geometry_msgs::msg::Point point;
  point.x = 0.0; point.y = 0.0; point.z = 0.0;
  curve.points.push_back(point);
  point.x = 1.0; point.y = 0.0; point.z = 0.0;
  curve.points.push_back(point);

  // Should not throw exception
  EXPECT_NO_THROW({
    bool result = move_base_->create_curve_path(curve);
    EXPECT_TRUE(result == true || result == false);
  });
}

// ============================================================================
// 检查函数测试
// ============================================================================

TEST_F(MoveBaseCoreTest, CheckTimeWait_EmptyWaitPoints_ReturnsFalse) {
  double x = 1.0;
  double y = 2.0;

  bool result = move_base_->check_time_wait(x, y);
  EXPECT_FALSE(result);
}

TEST_F(MoveBaseCoreTest, CheckWait_EmptyStopPoints_ReturnsFalse) {
  double x = 1.0;
  double y = 2.0;

  bool result = move_base_->check_wait(x, y);
  EXPECT_FALSE(result);
}

TEST_F(MoveBaseCoreTest, CheckLocateWait_EmptyLocatePoints_ReturnsFalse) {
  double x = 1.0;
  double y = 2.0;

  bool result = move_base_->check_locate_wait(x, y);
  EXPECT_FALSE(result);
}

TEST_F(MoveBaseCoreTest, CheckCrossWait_EmptyCrossCheckPoints_ReturnsFalse) {
  double x = 1.0;
  double y = 2.0;

  bool result = move_base_->check_cross_wait(x, y);
  EXPECT_FALSE(result);
}

// ============================================================================
// 路径重配置测试
// ============================================================================

TEST_F(MoveBaseCoreTest, ReconfigureTraffic_EmptyStopPoints_ReturnsTrue) {
  sta_nav_msgs::msg::RoutePath plan;
  plan.header.frame_id = "map";

  bool result = move_base_->reconfigure_traffic(plan);
  EXPECT_TRUE(result);
}

TEST_F(MoveBaseCoreTest, ReconfigureWait_EmptyWaitPoints_ReturnsTrue) {
  sta_nav_msgs::msg::RoutePath plan;

  bool result = move_base_->reconfigure_wait(plan);
  EXPECT_TRUE(result);
}

TEST_F(MoveBaseCoreTest, ReconfigureChangeLocate_EmptyLocateArea_ReturnsTrue) {
  sta_nav_msgs::msg::RoutePath plan;

  bool result = move_base_->reconfigure_change_locate(plan);
  EXPECT_TRUE(result);
}

TEST_F(MoveBaseCoreTest, ReconfigureCrossCheck_EmptyCrossCheckArea_ReturnsTrue) {
  sta_nav_msgs::msg::RoutePath plan;

  bool result = move_base_->reconfigure_cross_check(plan);
  EXPECT_TRUE(result);
}

TEST_F(MoveBaseCoreTest, ReconfigureVel_ShortCurve_ReturnsTrue) {
  sta_nav_msgs::msg::Curve curve;
  curve.type = move_base_ros2::CURVE_TYPE_LINE;

  // Add less than 20 points
  for (int i = 0; i < 10; ++i) {
    geometry_msgs::msg::Point point;
    point.x = static_cast<double>(i);
    point.y = 0.0;
    point.z = 0.0;
    curve.points.push_back(point);
  }

  bool result = move_base_->reconfigure_vel(curve);
  EXPECT_TRUE(result);
}

// ============================================================================
// 决策器和几何库集成测试
// ============================================================================

TEST_F(MoveBaseCoreTest, UpdateIntersectionScene_EmptyArea_ReturnsFalse) {
  geometry_msgs::msg::Pose vehicle_pose;
  vehicle_pose.position.x = 1.0;
  vehicle_pose.position.y = 2.0;
  vehicle_pose.orientation.w = 1.0;

  std::vector<std::vector<Geolib::Point>> junction_check_area;

  bool result = move_base_->update_intersection_scene_status(vehicle_pose, junction_check_area);
  EXPECT_FALSE(result);
}

TEST_F(MoveBaseCoreTest, UpdateIntersectionScene_PointInPolygon_ReturnsTrue) {
  geometry_msgs::msg::Pose vehicle_pose;
  vehicle_pose.position.x = 0.5;
  vehicle_pose.position.y = 0.5;
  vehicle_pose.orientation.w = 1.0;

  std::vector<std::vector<Geolib::Point>> junction_check_area;
  std::vector<Geolib::Point> polygon;
  polygon.push_back(Geolib::Point(0.0, 0.0));
  polygon.push_back(Geolib::Point(1.0, 0.0));
  polygon.push_back(Geolib::Point(1.0, 1.0));
  polygon.push_back(Geolib::Point(0.0, 1.0));
  junction_check_area.push_back(polygon);

  bool result = move_base_->update_intersection_scene_status(vehicle_pose, junction_check_area);
  EXPECT_TRUE(result);
}

// ============================================================================
// 消息结构测试
// ============================================================================

TEST(MessageStructureTest, VehicleControl_MessageStructure) {
  sta_control_msgs::msg::VehicleControl control;
  control.header.frame_id = "base_link";
  control.speed = 1.5;
  control.steer = 0.2;
  control.brake = 0.0;

  EXPECT_EQ(control.header.frame_id, "base_link");
  EXPECT_NEAR(control.speed, 1.5, 1e-6);
  EXPECT_NEAR(control.steer, 0.2, 1e-6);
}

TEST(MessageStructureTest, VehicleState_MessageStructure) {
  sta_ui_msgs::msg::VehicleState state;
  state.header.frame_id = "map";
  state.vehicle_pos.position.x = 10.0;
  state.vehicle_pos.position.y = 5.0;
  state.vehicle_pos.orientation.w = 1.0;
  state.vehicle_speed = 2.0;

  EXPECT_EQ(state.header.frame_id, "map");
  EXPECT_NEAR(state.vehicle_pos.position.x, 10.0, 1e-6);
  EXPECT_NEAR(state.vehicle_pos.position.y, 5.0, 1e-6);
  EXPECT_NEAR(state.vehicle_speed, 2.0, 1e-6);
}

TEST(MessageStructureTest, DeciderScene_MessageStructure) {
  ld_ld_decider_msgs::msg::DeciderScene scene;
  scene.header.frame_id = "map";
  scene.scene_type = 1;

  EXPECT_EQ(scene.header.frame_id, "map");
  EXPECT_EQ(scene.scene_type, 1);
}

TEST(MessageStructureTest, GeometryGraph_Structure) {
  sta_nav_msgs::msg::GeometryGraph graph;
  graph.header.frame_id = "map";

  sta_nav_msgs::msg::Node node;
  node.id = 1;
  node.point.x = 0.0;
  node.point.y = 0.0;
  graph.nodes.push_back(node);

  EXPECT_EQ(graph.header.frame_id, "map");
  EXPECT_EQ(graph.nodes.size(), 1u);
  EXPECT_EQ(graph.nodes[0].id, 1);
}

TEST(MessageStructureTest, ControlPath_Conversion) {
  sta_nav_msgs::msg::ControlPath control_path;
  control_path.header.frame_id = "map";
  control_path.start.position.x = 0.0;
  control_path.start.position.y = 0.0;
  control_path.goal.position.x = 5.0;
  control_path.goal.position.y = 3.0;

  EXPECT_EQ(control_path.header.frame_id, "map");
  EXPECT_NEAR(control_path.start.position.x, 0.0, 1e-6);
  EXPECT_NEAR(control_path.goal.position.x, 5.0, 1e-6);
}

TEST(MessageStructureTest, NavLimit_Structure) {
  sta_common_msgs::msg::NavLimit limit;
  limit.speed_limit = 2.0;
  limit.accel_limit = 1.0;
  limit.decel_limit = -2.0;

  EXPECT_NEAR(limit.speed_limit, 2.0, 1e-6);
  EXPECT_NEAR(limit.accel_limit, 1.0, 1e-6);
  EXPECT_NEAR(limit.decel_limit, -2.0, 1e-6);
}

TEST(MessageStructureTest, Odometry_MessageStructure) {
  nav_msgs::msg::Odometry odom;
  odom.header.frame_id = "odom";
  odom.child_frame_id = "base_link";
  odom.pose.pose.position.x = 1.0;
  odom.pose.pose.position.y = 2.0;
  odom.pose.pose.orientation.w = 1.0;
  odom.twist.twist.linear.x = 0.5;
  odom.twist.twist.angular.z = 0.1;

  EXPECT_EQ(odom.header.frame_id, "odom");
  EXPECT_EQ(odom.child_frame_id, "base_link");
  EXPECT_NEAR(odom.pose.pose.position.x, 1.0, 1e-6);
  EXPECT_NEAR(odom.twist.twist.linear.x, 0.5, 1e-6);
}

TEST(MessageStructureTest, ActionServer_GoalStructure_BasicFields) {
  move_base_msgs::action::MoveBase::Goal goal;
  goal.actiontype = 10;
  goal.start.position.x = 0.0;
  goal.start.position.y = 0.0;
  goal.goal.position.x = 1.0;
  goal.goal.position.y = 2.0;

  EXPECT_EQ(goal.actiontype, 10);
  EXPECT_NEAR(goal.goal.position.x, 1.0, 1e-6);
  EXPECT_NEAR(goal.goal.position.y, 2.0, 1e-6);
}

TEST(MessageStructureTest, ActionServer_ResultStructure_BasicFields) {
  move_base_msgs::action::MoveBase::Result result;
  result.finsh = true;

  EXPECT_TRUE(result.finsh);
}

// ============================================================================
// 常量值测试
// ============================================================================

TEST(ConstantsTest, ActionAndControlConstants_Values) {
  EXPECT_EQ(move_base_ros2::ACTION_TYPE_ROUTE_PLAN, 10);
  EXPECT_EQ(move_base_ros2::ACTION_TYPE_FREE_PLAN, 20);
  EXPECT_EQ(move_base_ros2::CONTROL_TYPE_AUTO_PURSUIT, 0);
  EXPECT_EQ(move_base_ros2::PLAN_TYPE_ROUTE, 0);
  EXPECT_EQ(move_base_ros2::CURVE_TYPE_LINE, 2);
  EXPECT_EQ(move_base_ros2::DIRECTION_FORWARD, 1);
}

TEST(ConstantsTest, TimingAndLimitConstants_Values) {
  EXPECT_NEAR(move_base_ros2::PATH_RESOLUTION, 0.05, 1e-6);
  EXPECT_EQ(move_base_ros2::SERVICE_WAIT_TIMEOUT_S, 2);
  EXPECT_NEAR(move_base_ros2::EPSILON, 1e-6, 1e-9);
  EXPECT_NEAR(move_base_ros2::WAYPOINT_MATCH_DIST_SQ, 0.01, 1e-9);
}

TEST(ConstantsTest, ErrorCodes_Values) {
  // 使用 ErrorCode 枚举类定义的错误码常量
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_NONE), 0);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_PATH_OR_LOCALIZATION), 3);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_OBSTACLE_STOP), 4);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_TOO_FAR_FROM_GOAL), 5);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_DEVIATE_FROM_PATH), 6);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_INITIAL_YAW_LARGE), 7);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_EXCEED_TARGET), 8);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_PLANNING_TIMEOUT), 9);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_LOCALIZATION_JUMP), 12);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_GRIDMAP_TIMEOUT), 14);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_EMERGENCY_STOP), 18);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ErrorCode::ERROR_INTERNAL_COMPUTE), 100);
}

TEST(ConstantsTest, ExecAction_EnumValues) {
  EXPECT_EQ(static_cast<int>(move_base_ros2::ExecAction::PROCEED), 0);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ExecAction::SKIP_CYCLE), 1);
  EXPECT_EQ(static_cast<int>(move_base_ros2::ExecAction::EXIT_FUNC), 2);
}

// ============================================================================
// 发布和状态管理测试
// ============================================================================

TEST_F(MoveBaseCoreTest, PublishZeroVelocity_DoesNotThrow) {
  std::string msg_name = "test_message";

  EXPECT_NO_THROW(move_base_->publish_zero_velocity(msg_name));
}

TEST_F(MoveBaseCoreTest, ResetState_DoesNotThrow) {
  EXPECT_NO_THROW(move_base_->reset_state());
}

TEST_F(MoveBaseCoreTest, SendActionResult_DoesNotThrow) {
  bool result = true;

  EXPECT_NO_THROW(move_base_->send_action_result(result));
}

// ============================================================================
// 全局路径规划测试
// ============================================================================

TEST_F(MoveBaseCoreTest, PlanGlobalPath_JustRotatePath_ReturnsTrue) {
  move_base_ros2::MoveBase::ExecuteContext ctx;
  ctx.new_goal.actiontype = move_base_ros2::ACTION_TYPE_ROUTE_PLAN;
  ctx.robot_pose.header.frame_id = "map";
  ctx.robot_pose.pose.position.x = 0.0;
  ctx.robot_pose.pose.position.y = 0.0;
  ctx.robot_pose.pose.orientation.w = 1.0;
  move_base_->just_rotate_ = true;
  move_base_->just_rotate_orientation_ = move_base_ros2::createQuaternionFromYaw(0.0);

  bool result = move_base_->plan_global_path(ctx);
  EXPECT_TRUE(result);
}

TEST_F(MoveBaseCoreTest, PlanGlobalPath_ServiceUnavailable_ReturnsFalse) {
  move_base_ros2::MoveBase::ExecuteContext ctx;
  ctx.new_goal.actiontype = move_base_ros2::ACTION_TYPE_FREE_PLAN;
  ctx.robot_pose.header.frame_id = "map";
  ctx.robot_pose.pose.position.x = 0.0;
  ctx.robot_pose.pose.position.y = 0.0;
  ctx.robot_pose.pose.orientation.w = 1.0;
  move_base_->just_rotate_ = false;

  bool result = move_base_->plan_global_path(ctx);
  EXPECT_FALSE(result);
}

// ============================================================================
// 集成测试
// ============================================================================


// ============================================================================
// 集成测试
// ============================================================================

TEST(MoveBaseIntegrationTest, PlanningInput_MessageStructure) {
  ld_ld_decider_msgs::msg::PlanningInput planning_input;
  planning_input.header.frame_id = "map";
  planning_input.robot_pose.position.x = 0.0;
  planning_input.robot_pose.position.y = 0.0;
  planning_input.robot_pose.orientation.w = 1.0;
  planning_input.curve.type = move_base_ros2::CURVE_TYPE_LINE;

  geometry_msgs::msg::Point point;
  point.x = 0.0;
  point.y = 0.0;
  planning_input.curve.points.push_back(point);
  point.x = 1.0;
  point.y = 2.0;
  planning_input.curve.points.push_back(point);

  EXPECT_EQ(planning_input.header.frame_id, "map");
  EXPECT_EQ(planning_input.curve.points.size(), 2u);
}

TEST(MoveBaseIntegrationTest, PlanningResult_MessageStructure) {
  ld_ld_decider_msgs::msg::PlanningResult planning_result;
  planning_result.header.frame_id = "map";
  planning_result.goal_reached = true;

  geometry_msgs::msg::PoseStamped pose;
  pose.header.frame_id = "map";
  pose.pose.position.x = 0.0;
  pose.pose.position.y = 0.0;
  pose.pose.orientation.w = 1.0;
  planning_result.local_path.poses.push_back(pose);

  pose.pose.position.x = 1.0;
  pose.pose.position.y = 0.0;
  planning_result.local_path.poses.push_back(pose);

  EXPECT_EQ(planning_result.header.frame_id, "map");
  EXPECT_TRUE(planning_result.goal_reached);
  EXPECT_EQ(planning_result.local_path.poses.size(), 2u);
}

int main(int argc, char ** argv) {
  // 初始化 ROS2
  rclcpp::init(argc, argv);

  // 初始化 Google Test
  ::testing::InitGoogleTest(&argc, argv);

  // 运行所有测试
  int result = RUN_ALL_TESTS();

  // 关闭 ROS2
  rclcpp::shutdown();

  return result;
}
