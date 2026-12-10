#include <gtest/gtest.h>

#include "local_decision/ros_msg_converter.hpp"

namespace local_decision {
namespace {

TEST(RosMsgConverterTest, ConvertsRequiredInputs) {
  VehicleStateMsg vehicle_msg;
  vehicle_msg.x = 1.0;
  vehicle_msg.y = -2.0;
  vehicle_msg.yaw = 0.3;
  vehicle_msg.velocity = 0.4;
  vehicle_msg.vehicle_length = 4.5;
  vehicle_msg.vehicle_width = 1.6;

  const VehicleState vehicle = ConvertFromRos(vehicle_msg);
  EXPECT_DOUBLE_EQ(vehicle.x, 1.0);
  EXPECT_DOUBLE_EQ(vehicle.y, -2.0);
  EXPECT_DOUBLE_EQ(vehicle.velocity, 0.4);
  EXPECT_DOUBLE_EQ(vehicle.vehicle_width, 1.6);

  GlobalPathMsg path_msg;
  path_msg.header.timestamp = 12.0;
  path_msg.header.frame_id = "map";
  path_msg.global_path_id = "path-1";
  path_msg.task_id = "task-1";
  path_msg.path_valid = true;
  ld_local_decision_output_msgs::msg::PathPointMsg point;
  point.x = 3.0;
  point.y = 4.0;
  point.s = 5.0;
  path_msg.global_path_points.push_back(point);

  const GlobalPath path = ConvertFromRos(path_msg);
  EXPECT_EQ(path.header.frame_id, "map");
  EXPECT_EQ(path.global_path_id, "path-1");
  ASSERT_EQ(path.global_path_points.size(), 1u);
  EXPECT_DOUBLE_EQ(path.global_path_points.front().s, 5.0);
}

TEST(RosMsgConverterTest, PublishesDynamicDecisionUsingSynchronizedOutputContract) {
  LocalDecisionFrame frame;
  auto& decision = frame.behavior_decision;
  decision.behavior_type = BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE;
  decision.decision_valid = true;
  decision.decision_sequence = 17U;
  decision.source_trajectory_stamp_ns = 1234567890U;
  decision.target_obstacle_id = "obstacle_42";
  decision.decision_reason = "static_obstacle_overtake";
  decision.target_speed = -0.6;
  decision.allow_obstacle_avoidance = true;
  decision.decision_gap = 5.0;  // 仅内部诊断，不要求已同步消息增加字段。
  decision.decision_tau = 2.0;

  const auto msg = ConvertToRos(frame);
  EXPECT_EQ(msg.behavior_decision.behavior_type,
            ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_OVERTAKE);
  EXPECT_TRUE(msg.behavior_decision.decision_valid);
  EXPECT_EQ(msg.behavior_decision.decision_sequence, 17U);
  EXPECT_EQ(msg.behavior_decision.source_trajectory_stamp_ns, 1234567890U);
  EXPECT_EQ(msg.behavior_decision.target_obstacle_id, "obstacle_42");
  EXPECT_EQ(msg.behavior_decision.decision_reason, "static_obstacle_overtake");
  EXPECT_DOUBLE_EQ(msg.behavior_decision.target_speed, -0.6);
  EXPECT_TRUE(msg.behavior_decision.allow_obstacle_avoidance);
}

TEST(RosMsgConverterTest, MapsInternalSceneBehaviorsToSupportedInterfaceActions) {
  LocalDecisionFrame frame;

  frame.behavior_decision.behavior_type =
      BehaviorType::BEHAVIOR_LANE_CHANGE_LEFT;
  EXPECT_EQ(ConvertToRos(frame).behavior_decision.behavior_type,
            ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_OVERTAKE);

  frame.behavior_decision.behavior_type =
      BehaviorType::BEHAVIOR_LANE_CHANGE_RIGHT;
  EXPECT_EQ(ConvertToRos(frame).behavior_decision.behavior_type,
            ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_OVERTAKE);

  frame.behavior_decision.behavior_type =
      BehaviorType::BEHAVIOR_NARROW_PASSAGE_PASS;
  EXPECT_EQ(ConvertToRos(frame).behavior_decision.behavior_type,
            ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_KEEP);

  frame.behavior_decision.behavior_type =
      BehaviorType::BEHAVIOR_INTERSECTION_PASS;
  EXPECT_EQ(ConvertToRos(frame).behavior_decision.behavior_type,
            ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_KEEP);

  frame.behavior_decision.behavior_type =
      BehaviorType::BEHAVIOR_REPLAN_REQUEST;
  EXPECT_EQ(ConvertToRos(frame).behavior_decision.behavior_type,
            ld_local_decision_output_msgs::msg::BehaviorDecisionMsg::BEHAVIOR_STOP);
}

TEST(RosMsgConverterTest, ConvertsObstacleMapAndObstacleArray) {
  ObstacleMapContextMsg map_msg;
  map_msg.map_id = "obstacle-map";
  map_msg.resolution = 0.2;
  map_msg.width = 10;
  map_msg.height = 20;
  map_msg.obstacle_map_valid = true;
  map_msg.occupancy_grid = {0, 100, -1};

  ld_local_decision_output_msgs::msg::ObstacleMapRegionMsg region;
  region.region_id = "region-1";
  region.length = 1.0;
  region.width = 0.5;
  region.occupied = true;
  map_msg.occupied_regions.push_back(region);

  const ObstacleMapContext map = ConvertFromRos(map_msg);
  EXPECT_EQ(map.map_id, "obstacle-map");
  EXPECT_EQ(map.occupancy_grid.size(), 3u);
  ASSERT_EQ(map.occupied_regions.size(), 1u);
  EXPECT_EQ(map.occupied_regions.front().region_id, "region-1");

  ObstacleInfoArrayMsg obstacles_msg;
  ld_local_decision_output_msgs::msg::ObstacleInfoMsg obstacle;
  obstacle.obstacle_id = "obstacle-1";
  obstacle.is_static = true;
  obstacle.obstacle_pose.x = 8.0;
  obstacles_msg.obstacles.push_back(obstacle);

  const std::vector<ObstacleInfo> obstacles =
      ConvertFromRos(obstacles_msg);
  ASSERT_EQ(obstacles.size(), 1u);
  EXPECT_EQ(obstacles.front().obstacle_id, "obstacle-1");
  EXPECT_TRUE(obstacles.front().is_static);
  EXPECT_DOUBLE_EQ(obstacles.front().obstacle_pose.x, 8.0);
}

TEST(RosMsgConverterTest, PreservesEntranceAttributesWithoutPublishingAPath) {
  LocalDecisionFrame frame;
  auto& narrow = frame.scene_recognition.narrow_passage_info;
  narrow.is_narrow_passage = true;
  narrow.entry_center_valid = true;
  narrow.entry_center_x = 10.0;
  narrow.entry_center_y = 0.5;
  narrow.entry_s = 10.0;
  narrow.entry_distance = 8.0;
  narrow.entry_observation_frames = 3;
  const auto msg = ConvertToRos(frame);
  const auto& output = msg.scene_recognition.narrow_passage_info;
  EXPECT_TRUE(output.entry_center_valid);
  EXPECT_FALSE(output.entry_path_ready);
  EXPECT_DOUBLE_EQ(10.0, output.entry_center_x);
  EXPECT_DOUBLE_EQ(0.5, output.entry_center_y);
  EXPECT_DOUBLE_EQ(8.0, output.entry_distance);
  EXPECT_EQ(3, output.entry_observation_frames);
  EXPECT_TRUE(output.generated_centerline.empty());
}

}  // namespace
}  // namespace local_decision
