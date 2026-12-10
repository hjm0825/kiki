#ifndef LOCAL_PATH_PLANNER_DIAGNOSTIC_TRAJECTORY_HPP
#define LOCAL_PATH_PLANNER_DIAGNOSTIC_TRAJECTORY_HPP

#include <carla_sim_msgs/diagnostic_source.hpp>
#include <ld_planning_msgs/msg/trajectory_infos.hpp>
#include <cmath>

namespace local_path_planner_diagnostics {
inline bool finitePose(const geometry_msgs::msg::Pose & pose) noexcept {
  return std::isfinite(pose.position.x) && std::isfinite(pose.position.y) &&
    std::isfinite(pose.position.z) && std::isfinite(pose.orientation.x) &&
    std::isfinite(pose.orientation.y) && std::isfinite(pose.orientation.z) &&
    std::isfinite(pose.orientation.w);
}

// Finite numeric fields only: this does not establish geometry, frame, quaternion
// normalization, physical feasibility, or freshness of the trajectory.
inline bool finiteTrajectory(const ld_planning_msgs::msg::TrajectoryInfos & message) noexcept {
  if (!finitePose(message.destination_info.position) || !finitePose(message.rotate.rotate_center)) return false;
  for (const auto & point : message.trajectory.points) {
    if (!finitePose(point.pose) || !std::isfinite(point.kappa) ||
        !std::isfinite(point.front_wheel_angle_rad) || !std::isfinite(point.rear_wheel_angle_rad) ||
        !std::isfinite(point.heading_rate_rps) || !std::isfinite(point.longitudinal_velocity_mps) ||
        !std::isfinite(point.lateral_velocity_mps) || !std::isfinite(point.longitudinal_acceleration_mps2) ||
        !std::isfinite(point.lateral_acceleration_mps2) || !std::isfinite(point.longitudinal_jerk_mps3) ||
        !std::isfinite(point.lateral_jerk_mps3)) return false;
  }
  for (const auto & point : message.rotate.rotate_points) {
    if (!std::isfinite(point.rotate_angle_rad) || !std::isfinite(point.rotate_angle_rate_rps)) return false;
  }
  return true;
}

inline void observePublishedTrajectory(const std::shared_ptr<et7_diagnostics::Source> & source,
    const ld_planning_msgs::msg::TrajectoryInfos & message) noexcept {
  if (!source) return;
  source->observe([&] {
    source->condition("local_planner", "trajectory_output_finite", finiteTrajectory(message),
      "LP", "NON_FINITE_TRAJECTORY_OUTPUT", "实际发布的TrajectoryInfos包含非有限数",
      {{"point_count", std::to_string(message.trajectory.points.size())},
       {"frame_id", message.header.frame_id},
       {"stamp_sec", std::to_string(message.header.stamp.sec)},
       {"stamp_nanosec", std::to_string(message.header.stamp.nanosec)}}, 2);
  });
}
}
#endif
