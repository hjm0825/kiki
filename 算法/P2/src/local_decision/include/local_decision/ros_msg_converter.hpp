#pragma once

#include "ld_local_decision_output_msgs/msg/local_decision_debug_output_msg.hpp"
#include "ld_local_decision_output_msgs/msg/local_decision_frame_msg.hpp"
#include "ld_local_decision_output_msgs/msg/local_planner_status_msg.hpp"
#include "ld_local_decision_output_msgs/msg/local_scene_status_msg.hpp"
#include "ld_local_decision_output_msgs/msg/environment_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/global_path_msg.hpp"
#include "ld_local_decision_output_msgs/msg/map_element_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/obstacle_info_array_msg.hpp"
#include "ld_local_decision_output_msgs/msg/obstacle_map_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/road_width_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/vehicle_state_msg.hpp"
#include "local_decision/local_decision_types.hpp"

namespace local_decision {

using LocalDecisionDebugOutputMsg =
    ld_local_decision_output_msgs::msg::LocalDecisionDebugOutputMsg;
using LocalDecisionFrameMsg =
    ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg;
using LocalPlannerStatusMsg =
    ld_local_decision_output_msgs::msg::LocalPlannerStatusMsg;
using LocalSceneStatusMsg =
    ld_local_decision_output_msgs::msg::LocalSceneStatusMsg;
using EnvironmentContextMsg =
    ld_local_decision_output_msgs::msg::EnvironmentContextMsg;
using GlobalPathMsg = ld_local_decision_output_msgs::msg::GlobalPathMsg;
using MapElementContextMsg =
    ld_local_decision_output_msgs::msg::MapElementContextMsg;
using ObstacleInfoArrayMsg =
    ld_local_decision_output_msgs::msg::ObstacleInfoArrayMsg;
using ObstacleMapContextMsg =
    ld_local_decision_output_msgs::msg::ObstacleMapContextMsg;
using RoadWidthContextMsg =
    ld_local_decision_output_msgs::msg::RoadWidthContextMsg;
using VehicleStateMsg = ld_local_decision_output_msgs::msg::VehicleStateMsg;

// This file is intentionally left as a ROS message conversion boundary.
//
// Recommended design:
//
// ROS msg
//   -> ConvertFromRos(...)
//   -> local_decision standard C++ structs
//   -> LocalDecisionEngine
//   -> local_decision standard C++ structs
//   -> ConvertToRos(...)
//   -> ROS topic publish
//
// Add project-specific input message includes here after upstream .msg files are
// selected.

VehicleState ConvertFromRos(const VehicleStateMsg& msg);
GlobalPath ConvertFromRos(const GlobalPathMsg& msg);
RoadWidthContext ConvertFromRos(const RoadWidthContextMsg& msg);
MapElementContext ConvertFromRos(const MapElementContextMsg& msg);
// ObstacleMapContext ConvertFromRos(const nav_msgs::OccupancyGrid& msg);
ObstacleMapContext ConvertFromRos(const ObstacleMapContextMsg& msg);
EnvironmentContext ConvertFromRos(const EnvironmentContextMsg& msg);
std::vector<ObstacleInfo> ConvertFromRos(const ObstacleInfoArrayMsg& msg);
LocalPlannerStatus ConvertFromRos(const LocalPlannerStatusMsg& msg);

LocalDecisionFrameMsg ConvertToRos(const LocalDecisionFrame& data);
LocalSceneStatusMsg ConvertToRos(const LocalSceneStatus& data);
LocalDecisionDebugOutputMsg ConvertToRos(const LocalDecisionDebugOutput& data);

}  // namespace local_decision
