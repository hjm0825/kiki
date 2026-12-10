// Exercise the production LD converters, including merged per-point widths.
#include <cmath>
#include <chrono>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <thread>
#include "move_base/move_base.h"

using MB = move_base_ros2::MoveBase;
struct MapTag {friend auto access(MapTag);};
template<auto Member> struct MapAccess {friend auto access(MapTag) {return Member;}};
template struct MapAccess<&MB::convert_to_map_element_msg>;
#define METHOD_ACCESS(Tag, Method) \
  struct Tag {friend auto access(Tag);}; \
  template<auto Member> struct Tag##Access {friend auto access(Tag) {return Member;}}; \
  template struct Tag##Access<&MB::Method>
METHOD_ACCESS(WidthTag, convert_to_road_width_msg);
METHOD_ACCESS(MergeTag, reconfigure_path);
METHOD_ACCESS(PublishTag, publish_local_decision_input);
METHOD_ACCESS(RouteTag, global_route_);
#undef METHOD_ACCESS
template<class> struct FirstArgument;
template<class R, class C, class A, class... Args>
struct FirstArgument<R(C::*)(const A &, Args...)> {using type = A;};
using Context = FirstArgument<decltype(access(PublishTag{}))>::type;

void require(bool ok, const char * message) {
  if (!ok) throw std::runtime_error(message);
}
void close(double actual, double expected, const char * message) {
  require(std::isfinite(actual) && std::abs(actual - expected) < 1e-8, message);
}

sta_nav_msgs::msg::RoutePath wide_narrow_wide() {
  sta_nav_msgs::msg::RoutePath route;
  auto & curve = route.curves.emplace_back();
  curve.id = "merged";
  curve.limit.left_lanenum = 6;
  curve.limit.right_lanenum = 6;
  curve.limit.lanewidth = 1.5;
  for (int i = 0; i < 7; ++i) {
    geometry_msgs::msg::Point p; p.x = 10.0 * i;
    geometry_msgs::msg::Quaternion q; q.w = 1.0;
    curve.points.push_back(p);
    curve.orientations.push_back(q);
    curve.llanenum.push_back(i >= 2 && i <= 4 ? 1 : 6);
    curve.rlanenum.push_back(i >= 2 && i <= 4 ? 1 : 6);
    curve.lanewidth.push_back(1.5);
  }
  return route;
}

int main(int argc, char ** argv) {
  rclcpp::init(argc, argv);
  int result = 0;
  {
    auto node = std::make_shared<MB>(rclcpp::NodeOptions());
    try {
      const auto route = wide_narrow_wide();
      const auto map = (node.get()->*access(MapTag{}))(route, 0);
      require(map.map_element_valid && map.road_boundaries.size() == 1,
        "valid merged route rejected");
      const auto & road = map.road_boundaries.front();
      require(road.left_road_boundary.points.size() == 7, "point count changed");
      for (size_t i = 0; i < 7; ++i) {
        const double half_width = i >= 2 && i <= 4 ? 1.5 : 9.0;
        close(road.left_road_boundary.points[i].y, half_width,
          "merged route lost per-point left width");
        close(road.right_road_boundary.points[i].y, -half_width,
          "merged route lost per-point right width");
      }
      std::cout << "PASS merged wide/narrow/wide boundary geometry\n";

      auto width_at = [&](const auto & input, double x, double y = 0.0, int ci = 0) {
        geometry_msgs::msg::Pose pose; pose.position.x = x; pose.position.y = y;
        pose.orientation.w = 1.0;
        return (node.get()->*access(WidthTag{}))(input, ci, pose);
      };
      for (int i = 0; i < 7; ++i) {
        const auto width = width_at(route, i * 10.0 + 0.1);
        require(width.road_width_valid, "valid width rejected");
        close(width.matched_road_width, i >= 2 && i <= 4 ? 3.0 : 18.0,
          "vehicle position did not select pointwise width");
        close(width.matched_s, i * 10.0, "matched_s stayed at curve start");
      }
      std::cout << "PASS vehicle-position width and station\n";

      auto rotated = route;
      for (size_t j = 0; j < 7; ++j) {
        auto & curve = rotated.curves[0];
        curve.points[j].x = 100.0; curve.points[j].y = j * 10.0;
        curve.orientations[j].z = std::sqrt(0.5);
        curve.orientations[j].w = std::sqrt(0.5);
        curve.llanenum[j] = 0; curve.rlanenum[j] = 2; curve.lanewidth[j] = 2.0;
      }
      const auto asymmetric = (node.get()->*access(MapTag{}))(rotated, 0);
      require(asymmetric.map_element_valid, "zero lanes on one side rejected");
      close(asymmetric.road_boundaries[0].left_road_boundary.points[3].x,
        100.0, "zero side widened");
      close(asymmetric.road_boundaries[0].right_road_boundary.points[3].x,
        104.0, "rotated right boundary incorrect");
      close(width_at(rotated, 100.0, 30.0).matched_road_width, 4.0,
        "asymmetric width incorrect");
      std::cout << "PASS rotated asymmetric boundary with valid zero side\n";

      auto legacy = route;
      legacy.curves[0].llanenum.clear(); legacy.curves[0].rlanenum.clear();
      legacy.curves[0].lanewidth.clear();
      close(width_at(legacy, 30.0).matched_road_width, 18.0, "limit fallback changed");
      const auto legacy_map = (node.get()->*access(MapTag{}))(legacy, 0);
      close(legacy_map.road_boundaries[0].left_road_boundary.points[3].y, 9.0,
        "legacy boundary changed");
      legacy.curves[0].limit.lanewidth = 0.0;
      legacy.curves[0].limit.left_lanenum = 0;
      legacy.curves[0].limit.right_lanenum = 0;
      close(width_at(legacy, 30.0).matched_road_width, 7.0, "legacy defaults changed");
      std::cout << "PASS absent-array legacy limit and defaults\n";

      auto multiple = route;
      multiple.curves.push_back(route.curves[0]);
      for (auto & p : multiple.curves[1].points) p.x += 70.0;
      const auto later = width_at(multiple, 100.0, 0.0, 1);
      close(later.matched_s, 100.0, "flattened curve-join station incorrect");
      close(later.matched_road_width, 3.0, "second curve selection incorrect");
      std::cout << "PASS current-curve restriction and flattened station\n";

      auto duplicate = route;
      duplicate.curves[0].points[1] = duplicate.curves[0].points[2];
      close(width_at(duplicate, 20.0).matched_road_width, 3.0,
        "coincident endpoint selected wider width");
      std::cout << "PASS coincident endpoints use narrower observation\n";

      auto reject = [&](const auto & input, const char * message) {
        const auto m = (node.get()->*access(MapTag{}))(input, 0);
        const auto w = width_at(input, 30.0);
        require(!m.map_element_valid && !w.road_width_valid &&
          !m.map_element_failure_reason.empty() && !w.failure_reason.empty() &&
          m.road_boundaries.empty(), message);
      };
      reject(sta_nav_msgs::msg::RoutePath{}, "empty path accepted");
      auto empty = route; empty.curves[0].points.clear();
      reject(empty, "empty curve accepted");
      for (int field = 0; field < 3; ++field) {
        auto broken = route;
        if (field == 0) broken.curves[0].llanenum.pop_back();
        if (field == 1) broken.curves[0].rlanenum.pop_back();
        if (field == 2) broken.curves[0].lanewidth.pop_back();
        reject(broken, "malformed nonempty array accepted");
      }
      for (double value : {0.0, -1.0, std::numeric_limits<double>::infinity(),
        std::numeric_limits<double>::quiet_NaN()}) {
        auto broken = route; broken.curves[0].lanewidth[3] = value;
        reject(broken, "invalid explicit width replaced by limit");
      }
      auto blocked = route; blocked.curves[0].llanenum[3] = 0;
      blocked.curves[0].rlanenum[3] = 0;
      reject(blocked, "zero total lanes accepted");
      auto bad_point = route;
      bad_point.curves[0].points[3].x = std::numeric_limits<double>::quiet_NaN();
      reject(bad_point, "nonfinite geometry accepted");
      require(!width_at(route, std::numeric_limits<double>::quiet_NaN()).road_width_valid,
        "nonfinite vehicle position accepted");
      std::cout << "PASS empty/malformed/nonfinite input rejection without partial geometry\n";

      // Exercise the unchanged real curve construction/merge before conversion.
      sta_nav_msgs::msg::RoutePath segments;
      for (int segment = 0; segment < 3; ++segment) {
        auto & c = segments.curves.emplace_back();
        c.id = "segment_" + std::to_string(segment);
        c.type = move_base_ros2::CURVE_TYPE_PRESET;
        c.limit.plan_type = move_base_ros2::PLAN_TYPE_ROUTE;
        c.limit.control_type = move_base_ros2::CONTROL_TYPE_AUTO_PURSUIT;
        c.limit.maxspeed = 1.0;
        c.limit.lanewidth = 1.5;
        c.limit.left_lanenum = c.limit.right_lanenum = segment == 1 ? 1 : 6;
        for (int j = 0; j <= 20; ++j) {
          geometry_msgs::msg::Point p; p.x = 20.0 * segment + j;
          geometry_msgs::msg::Quaternion q; q.w = 1.0;
          c.points.push_back(p); c.orientations.push_back(q);
        }
      }
      require((node.get()->*access(MergeTag{}))(segments, nullptr), "real reconfigure failed");
      require(segments.curves.size() == 1 && segments.curves[0].points.size() == 63,
        "fixture did not exercise actual merge");
      close(segments.curves[0].limit.left_lanenum, 6.0, "first limit changed");
      close(segments.curves[0].llanenum[30], 1.0, "merge lost pointwise attributes");
      close(width_at(segments, 30.0).matched_road_width, 3.0, "real merged width lost");
      const auto merged_map = (node.get()->*access(MapTag{}))(segments, 0);
      close(merged_map.road_boundaries[0].left_road_boundary.points[30].y, 1.5,
        "real merged boundary lost");
      std::cout << "PASS real create/reconfigure/merge -> production converters\n";

      // Verify that the actual publishing entry forwards the current pose.
      node.get()->*access(RouteTag{}) = route;
      auto peer = std::make_shared<rclcpp::Node>("road_width_conversion_observer");
      using W = ld_local_decision_output_msgs::msg::RoadWidthContextMsg;
      using M = ld_local_decision_output_msgs::msg::MapElementContextMsg;
      W::SharedPtr received_width; M::SharedPtr received_map;
      auto sw = peer->create_subscription<W>("/map/road_width_context", 10,
        [&](W::SharedPtr m) {received_width = m;});
      auto sm = peer->create_subscription<M>("/map/map_element_context", 10,
        [&](M::SharedPtr m) {received_map = m;});
      rclcpp::executors::SingleThreadedExecutor executor;
      executor.add_node(node); executor.add_node(peer);
      Context ctx; ctx.robot_pose.pose.position.x = 30.0;
      ctx.robot_pose.pose.orientation.w = 1.0;
      const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(5);
      while ((!received_width || !received_map) && std::chrono::steady_clock::now() < deadline) {
        (node.get()->*access(PublishTag{}))(ctx);
        executor.spin_some();
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
      }
      require(received_width && received_map, "production topic delivery timed out");
      close(received_width->matched_road_width, 3.0, "publisher did not forward vehicle pose");
      close(received_width->matched_s, 30.0, "publisher station incorrect");
      close(received_map->road_boundaries[0].left_road_boundary.points[3].y, 1.5,
        "published map lost narrow section");
      executor.remove_node(node); executor.remove_node(peer);
      std::cout << "PASS actual LD input publisher -> ROS subscriber\n";
    } catch (const std::exception & error) {
      std::cerr << "FAIL " << error.what() << '\n';
      result = 1;
    }
    node.reset();
  }
  rclcpp::shutdown();
  return result;
}
