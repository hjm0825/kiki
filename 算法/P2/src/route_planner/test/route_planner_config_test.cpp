#include <gtest/gtest.h>

#include <memory>
#include <string>
#include <vector>

#include <rclcpp/rclcpp.hpp>
#include <route_planner/route_planner_config.h>

namespace {

class RoutePlannerConfigTest : public ::testing::Test
{
protected:
  static void SetUpTestSuite()
  {
    if (!rclcpp::ok()) {
      int argc = 0;
      char** argv = nullptr;
      rclcpp::init(argc, argv);
    }
  }

  static void TearDownTestSuite()
  {
    if (rclcpp::ok()) rclcpp::shutdown();
  }

  static std::shared_ptr<rclcpp::Node> makeNode(
      const std::string& name,
      const std::vector<rclcpp::Parameter>& overrides = {})
  {
    rclcpp::NodeOptions options;
    options.use_global_arguments(false);
    options.parameter_overrides(overrides);
    return std::make_shared<rclcpp::Node>(name, options);
  }
};

TEST_F(RoutePlannerConfigTest, AcceptsDefaultConfiguration)
{
  route_planner::RoutePlannerConfig config;
  const auto fault = config.load(*makeNode("config_defaults"));
  EXPECT_TRUE(fault.ok());
}

TEST_F(RoutePlannerConfigTest, DoesNotConsumeControlCteParameter)
{
  route_planner::RoutePlannerConfig config;
  auto node = makeNode("cte_independence", {rclcpp::Parameter("move_base.control.cte_stop", -1.0)});
  EXPECT_TRUE(config.load(*node).ok());
  EXPECT_FALSE(node->has_parameter("move_base.control.cte_stop"));
}

TEST_F(RoutePlannerConfigTest, ReportsUnsupportedChassisType)
{
  route_planner::RoutePlannerConfig config;
  const auto node = makeNode(
      "config_bad_chassis",
      {rclcpp::Parameter("move_base.vehicle.chassis_type", 99)});
  const auto fault = config.load(*node);

  ASSERT_FALSE(fault.ok());
  EXPECT_EQ(fault.code(),
            planning_fault::PlanErrorCode::GP2005_UNSUPPORTED_CHASSIS_TYPE);
  EXPECT_EQ(fault.evidence().at("parameter"),
            "move_base.vehicle.chassis_type");
}

TEST_F(RoutePlannerConfigTest, ReportsInvalidTurnThreshold)
{
  route_planner::RoutePlannerConfig config;
  const auto node = makeNode(
      "config_bad_turn_threshold",
      {rclcpp::Parameter("route_planner.turn_angle_threshold", 4.0)});
  const auto fault = config.load(*node);

  ASSERT_FALSE(fault.ok());
  EXPECT_EQ(fault.code(),
            planning_fault::PlanErrorCode::GP2006_INVALID_TURN_THRESHOLD);
}

TEST_F(RoutePlannerConfigTest, ReportsNonPositiveDistanceParameter)
{
  route_planner::RoutePlannerConfig config;
  const auto node = makeNode(
      "config_bad_update_distance",
      {rclcpp::Parameter("route_planner.update_edge_dis", 0.0)});
  const auto fault = config.load(*node);

  ASSERT_FALSE(fault.ok());
  EXPECT_EQ(fault.code(),
            planning_fault::PlanErrorCode::GP2011_INVALID_PLANNER_PARAMETER);
  EXPECT_EQ(fault.evidence().at("parameter"),
            "route_planner.update_edge_dis");
}

}  // namespace
