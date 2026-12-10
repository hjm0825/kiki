// ET8 B2/B3/B7: exercise production callbacks and control; no output repair.
#include <chrono>
#include <iostream>
#include <stdexcept>
#include <thread>
#include "local_path_planner/local_path_planner.h"

namespace {
using LP = local_path_planner::LocalPathPlanner;
template<class Tag, auto Member> struct Access {friend auto access(Tag) {return Member;}};
#define MEMBER(Tag, Name) struct Tag {friend auto access(Tag);}; template struct Access<Tag, &LP::Name>
MEMBER(StopDistance, stopDistanceCallback);
MEMBER(Velocity, global_velocity);
MEMBER(Grid, gridmapCallback);
MEMBER(CachedGrid, gridmap_);
MEMBER(GridTime, gridmap_time_);
MEMBER(CvMap, cv_map_);
MEMBER(Active, global_plan_);
MEMBER(Hold, planning_hold_required_);
MEMBER(Error, error_code_);
MEMBER(Mode, tele_typeCB);
#undef MEMBER
void require(bool value, const char *message) {if (!value) throw std::runtime_error(message);}
struct Fixture {
  std::shared_ptr<rclcpp::Node> node;
  std::shared_ptr<tf2_ros::Buffer> tf;
  LP planner;
  Fixture(const char *name, bool ignore = false) {
    rclcpp::NodeOptions options;
    std::vector<rclcpp::Parameter> params{
      rclcpp::Parameter("dynamic_decision_adapter.enabled", false),
      rclcpp::Parameter("narrow_adapter.enabled", false),
      rclcpp::Parameter("vehicle.chassis_type", 20),
      rclcpp::Parameter("control.stop_distance_obstacle", 0.6)};
    // Omit the override in the first fixture to test the actual default.
    if (ignore) params.emplace_back("control.ignore_stop_distance_topic_override", true);
    options.parameter_overrides(params);
    node = std::make_shared<rclcpp::Node>(name, options);
    tf = std::make_shared<tf2_ros::Buffer>(node->get_clock());
    planner.initialize(name, node, tf);
    auto mode = std::make_shared<std_msgs::msg::UInt8MultiArray>();
    mode->data = {1}; (planner.*access(Mode{}))(mode);
  }
};
LP::Curve route() {
  LP::Curve curve;
  curve.type = 1; curve.resolution = 0.05;
  curve.limit.direct = 3; curve.limit.maxspeed = 0.5; curve.limit.obstype = 1;
  for (int i = 0; i < 100; ++i) {
    geometry_msgs::msg::Point point; point.x = i*0.05;
    geometry_msgs::msg::Quaternion q; q.w = 1.0;
    curve.points.push_back(point); curve.orientations.push_back(q);
    curve.curs.push_back(0.0); curve.vels.push_back(0.5);
    curve.llanenum.push_back(2); curve.rlanenum.push_back(2); curve.lanewidth.push_back(1.5);
  }
  return curve;
}
std::shared_ptr<nav_msgs::msg::OccupancyGrid> grid() {
  auto result = std::make_shared<nav_msgs::msg::OccupancyGrid>();
  result->header.frame_id = "base_link";
  result->info.width = 20; result->info.height = 12; result->info.resolution = 0.5;
  result->info.origin.position.x = -2.0; result->info.origin.position.y = -1.0;
  result->info.origin.orientation.w = 1.0; result->data.assign(240, 0);
  return result;
}
void drive(LP &planner, const std::shared_ptr<nav_msgs::msg::OccupancyGrid> &map) {
  LP::Pose here, target; here.orientation.w = target.orientation.w = 1.0;
  target.position.x = 1.0;
  for (int i = 0; i < 12; ++i) {
    (planner.*access(Grid{}))(map);
    LP::VehicleControl command;
    if (planner.computeVelocityCommands(command, here, target, 0.5, false) &&
        std::isfinite(command.cmd_vel.linear.x) && command.cmd_vel.linear.x > 1e-6) return;
    std::this_thread::sleep_for(std::chrono::milliseconds(10));
  }
  throw std::runtime_error("boundary fixture failed to recover fresh nonzero forward command");
}
}  // namespace

void runInputBoundaryRegression() {
  Fixture fixture("et8_lp_input_boundary");
  auto &planner = fixture.planner;
  auto distance = std::make_shared<std_msgs::msg::Float64>();
  require(!fixture.node->get_parameter("control.ignore_stop_distance_topic_override").as_bool(),
    "stop_distance override default changed");
  require((planner.*access(Velocity{})).stop_distance_obstacle_ == 0.6, "configured stop distance lost");
  distance->data = 3.0; (planner.*access(StopDistance{}))(distance);
  require((planner.*access(Velocity{})).stop_distance_obstacle_ == 3.0, "valid stop distance not applied");
  distance->data = 0.05; (planner.*access(StopDistance{}))(distance);
  require((planner.*access(Velocity{})).stop_distance_obstacle_ == 3.0, "tiny stop distance replaced valid value");
  {
    Fixture ignored("et8_lp_ignore_stop_distance", true);
    distance->data = 3.0; (ignored.planner.*access(StopDistance{}))(distance);
    require((ignored.planner.*access(Velocity{})).stop_distance_obstacle_ == 0.6,
      "ignore=true did not retain configured stop distance");
  }
  std::cout << "PASS stop_distance default override, tiny rejection, configured ignore=true" << std::endl;

  const auto valid = route();
  auto map = grid();
  require(planner.setPlan(valid), "valid point fixture rejected");
  map->data[6*20+6] = 100; (planner.*access(Grid{}))(map);
  const auto before = planner.*access(CachedGrid{});
  const auto received = planner.*access(GridTime{});
  for (int variant = 0; variant < 5; ++variant) {
    auto invalid = std::make_shared<nav_msgs::msg::OccupancyGrid>(*map);
    if (variant == 0) invalid->info.width = 0;
    if (variant == 1) invalid->info.height = 0;
    if (variant == 2) invalid->data.pop_back();
    if (variant == 3) invalid->info.resolution = 0.0;
    if (variant == 4) invalid->info.resolution = -0.5;
    (planner.*access(Grid{}))(invalid);
    require((planner.*access(CachedGrid{})) == before, "invalid grid changed retained valid map");
    require((planner.*access(GridTime{})) == received, "invalid grid refreshed valid receive time");
    require((planner.*access(CvMap{})).at<uchar>(6,6) == 255, "invalid grid cleared retained obstacle");
  }
  std::cout << "PASS invalid grid dimensions/data/resolution retain valid cache and timestamp" << std::endl;
  // Clear through the real callback, demonstrate moving control, then let real time expire.
  map->data[6*20+6] = 0; drive(planner, map);
  std::this_thread::sleep_for(std::chrono::milliseconds(5200));
  LP::Pose here, aim; here.orientation.w = aim.orientation.w = 1.0; aim.position.x = 1.0;
  for (int entry : {2, 5}) {
    LP::VehicleControl command;
    const bool ok = entry == 2 ? planner.computeVelocityCommands(command, here) :
      planner.computeVelocityCommands(command, here, aim, 0.5, false);
    require(!ok && command.cmd_vel.linear.x == 0.0 && command.brake == 1.0 &&
      planner.*access(Error{}) == 14, "expired grid did not fail safely at actual control entry");
  }
  drive(planner, map);
  std::cout << "PASS actual >5s grid timeout in both entries and fresh-grid nonzero recovery" << std::endl;

  for (int variant = 0; variant < 5; ++variant) {
    auto invalid = valid;
    if (variant == 0) invalid.orientations.pop_back();
    if (variant == 1) invalid.curs.pop_back();
    if (variant == 2) invalid.vels.pop_back();
    if (variant == 3) invalid.points.resize(2);
    if (variant == 4) {invalid.type = 2; invalid.points.resize(1);}
    require(!planner.setPlan(invalid), "invalid route array accepted");
    require((planner.*access(Active{})).empty(), "invalid route left active old path");
    LP::VehicleControl command;
    require(!planner.computeVelocityCommands(command, here), "empty route control reported success");
    require(planner.setPlan(valid), "valid path did not recover after rejection");
    require(!(planner.*access(Hold{})), "new valid path retained planning hold");
    drive(planner, map);
  }
  std::cout << "PASS invalid point arrays/line endpoints refused and valid new-path control recovers" << std::endl;

  auto short_line = valid;
  short_line.type = 2; short_line.points.resize(2); short_line.points[1].x = 0.02;
  require(planner.setPlan(short_line), "supported short line rejected before planning gate");
  (planner.*access(Grid{}))(map);
  bool bypass = false, narrow = false; double speed = 0.5;
  const int status = planner.pathDeciderAndPlanning(bypass, narrow, speed, here);
  require(status == 1 && speed == 0.0 && planner.*access(Hold{}), "short line failed to request native planning hold");
  LP::VehicleControl command;
  require(!planner.computeVelocityCommands(command, here, aim, speed, false) &&
    command.cmd_vel.linear.x == 0.0 && command.throttle == 0.0 && command.brake == 1.0,
    "short-path planning hold failed to reach zero/brake control");
  require(planner.setPlan(valid) && !(planner.*access(Hold{})), "valid new plan failed to clear short-path hold");
  drive(planner, map);
  std::cout << "PASS actual short-line planning hold/zero command and valid new-plan recovery" << std::endl;
}
