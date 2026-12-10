// Offline algorithm replay. No ROS publishers, timers or vehicle commands.
#include <cstdint>
#include <cstring>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <stdexcept>
#include <glog/logging.h>
#include <rclcpp/serialization.hpp>
#include <rclcpp/serialized_message.hpp>
#include "local_decision/narrow_passage_detector.hpp"
#include "local_decision/ros_msg_converter.hpp"
#include "../src/narrow_reference_geometry.hpp"

template<class T> T Decode(const std::vector<char>& bytes) {
  rclcpp::SerializedMessage serialized(bytes.size());
  auto& raw = serialized.get_rcl_serialized_message();
  std::memcpy(raw.buffer, bytes.data(), bytes.size());
  raw.buffer_length = bytes.size();
  T result;
  rclcpp::Serialization<T>().deserialize_message(&serialized, &result);
  return result;
}

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  google::InitGoogleLogging(argv[0]);
  FLAGS_logtostderr = true;
  FLAGS_minloglevel = std::getenv("NARROW_REPLAY_DIAGNOSTICS") ? 0 : 1;
  std::ifstream input(argv[1], std::ios::binary);
  if (!input) return 2;
  using namespace local_decision;
  NarrowPassageDetectorConfig config;
  config.lateral_safety_buffer = 0.05;
  SliceBasedNarrowPassageDetector detector(config);
  std::vector<ObstacleInfo> obstacles;
  std::ofstream path_dump;
  if (const char* path = std::getenv("NARROW_REPLAY_PATH_DUMP")) {
    path_dump.open(path);
    path_dump << std::setprecision(17) << "timestamp_ns,index,x,y,s,l\n";
  }
  std::cout << "timestamp_ns,old_scene,old_ready,new_scene,new_ready,points,entry_valid,entry_frames,entry_distance,available_width,passable,need_stop,road_geometries,max_exit_local_curvature,max_exit_lateral_step\n";
  uint32_t topic = 0, size = 0;
  uint64_t stamp = 0;
  while (input.read(reinterpret_cast<char*>(&topic), sizeof(topic))) {
    if (!input.read(reinterpret_cast<char*>(&stamp), sizeof(stamp)) ||
        !input.read(reinterpret_cast<char*>(&size), sizeof(size)) || size > 100000000)
      throw std::runtime_error("invalid replay record");
    std::vector<char> bytes(size);
    if (!input.read(bytes.data(), size)) throw std::runtime_error("truncated replay record");
    if (topic == 27) {
      obstacles = ConvertFromRos(Decode<ObstacleInfoArrayMsg>(bytes));
      continue;
    }
    const auto frame = Decode<LocalDecisionFrameMsg>(bytes);
    const auto& recorded = frame.local_route_context;
    LocalRouteContext route;
    route.global_path_id = recorded.global_path_id;
    route.path_match_valid = recorded.path_match_valid;
    route.matched_s = recorded.matched_s;
    for (const auto& p : recorded.local_reference_points) {
      PathPoint point;
      point.x = p.x; point.y = p.y; point.yaw = p.yaw;
      point.s = p.s; point.l = p.l; point.curvature = p.curvature;
      route.local_reference_points.push_back(point);
    }
    const auto elements = ConvertFromRos(frame.map_element_context);
    LOG(INFO) << "[ReplayFrame] timestamp_ns=" << stamp;
    const auto result = detector.Detect(ConvertFromRos(frame.vehicle_state), route,
        ConvertFromRos(frame.road_width_context), elements,
        ConvertFromRos(frame.obstacle_map_context), obstacles);
    const auto& previous = frame.scene_recognition.narrow_passage_info;
    double max_curvature = 0.0, max_lateral_step = 0.0;
    const auto& reference = result.generated_centerline;
    for (size_t i = 0; i < reference.size(); ++i) {
      const auto& p = reference[i];
      if (path_dump) path_dump << stamp << ',' << i << ',' << p.x << ','
          << p.y << ',' << p.s << ',' << p.l << '\n';
      if (i > 0 && p.s >= result.narrow_end_s) max_lateral_step = std::max(
          max_lateral_step, std::abs(p.l-reference[i-1].l));
      if (i == 0 || i+1 == reference.size() ||
          reference[i+1].s < result.narrow_end_s) continue;
      const auto& a = reference[i-1];
      const auto& c = reference[i+1];
      const double denominator = std::hypot(p.x-a.x, p.y-a.y) *
          std::hypot(c.x-p.x, c.y-p.y) * std::hypot(c.x-a.x, c.y-a.y);
      if (denominator > 1e-12) max_curvature = std::max(max_curvature,
          std::abs(2*((p.x-a.x)*(c.y-a.y)-(p.y-a.y)*(c.x-a.x))/denominator));
    }
    std::cout << stamp << ',' << previous.is_narrow_passage << ',' << previous.entry_path_ready
              << ',' << result.is_narrow_passage << ',' << result.entry_path_ready
              << ',' << result.generated_centerline.size() << ',' << result.entry_center_valid
              << ',' << result.entry_observation_frames << ',' << result.entry_distance
              << ',' << result.available_width << ',' << result.passable << ',' << result.need_stop
              << ',' << elements.road_boundaries.size() << ',' << max_curvature
              << ',' << max_lateral_step << '\n';
    if (result.entry_path_ready != !result.generated_centerline.empty()) return 3;
    if (result.entry_path_ready) {
      const auto& path = result.generated_centerline;
      std::vector<PathPoint> projected;
      const char* geometry = detail::ProjectAndValidateReferenceGeometry(
          path, route.local_reference_points, config.slice_resolution, true, &projected);
      if (std::string(geometry) != "none") {
        std::cerr << "invalid reference coordinates at recorded timestamp " << stamp
                  << ": " << geometry << '\n';
        return 5;
      }
      bool valid = result.entry_center_valid && path.size() >= 2 &&
          path.size() == result.channel_profile_s.size() &&
          path.size() == result.channel_profile_left_width.size() &&
          path.size() == result.channel_profile_right_width.size() &&
          path.size() == result.channel_profile_available_width.size() &&
          path.size() == result.channel_profile_center_offset.size() &&
          std::abs(path.front().s - result.entry_path_start_s) < 1e-6;
      bool gate_found = false;
      for (size_t i = 0; i < path.size(); ++i) {
        const auto& point = path[i];
        valid = valid && std::isfinite(point.x) && std::isfinite(point.y) &&
            std::isfinite(point.s) && std::isfinite(point.yaw) && std::isfinite(point.curvature);
        if (i > 0) valid = valid && point.s > path[i - 1].s &&
            point.s - path[i - 1].s <= 2.0 * config.slice_resolution + 1e-5 &&
            std::hypot(point.x - path[i - 1].x, point.y - path[i - 1].y) > 1e-7;
        if (std::abs(point.s - result.entry_s) < 1e-5) {
          const double yaw_error = point.yaw - result.entry_center_yaw;
          gate_found = std::hypot(point.x - result.entry_center_x,
                                  point.y - result.entry_center_y) < 1e-5 &&
              std::abs(std::atan2(std::sin(yaw_error), std::cos(yaw_error))) <= 0.05;
        }
      }
      // A passed gate may lie behind a safely clipped historical prefix.
      if (!valid || (!gate_found && result.entry_s >= path.front().s - 1e-5)) {
        std::cerr << "invalid reference geometry at recorded timestamp " << stamp << '\n';
        return 4;
      }
    }
  }
  return 0;
}
