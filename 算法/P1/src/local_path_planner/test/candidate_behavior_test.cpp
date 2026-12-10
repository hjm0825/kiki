// Finite tests of production LP callbacks and control entries; no CARLA claim.
#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <thread>
#include <glog/logging.h>
#include "local_path_planner/local_path_planner.h"

using LP = local_path_planner::LocalPathPlanner;
void runAvoidanceRegression();
void runInputBoundaryRegression();
void runCollisionConsistencyRegression();
template<class Tag, auto Member> struct Access {
  friend auto access(Tag) {return Member;}
};
#define MEMBER(Tag, Name) struct Tag {friend auto access(Tag);}; \
  template struct Access<Tag, &LP::Name>
MEMBER(Mode, tele_typeCB);
MEMBER(Odom, odomCallback);
MEMBER(Cloud, cloudCB);
MEMBER(Grid, gridmapCallback);
MEMBER(XY, XY2map);
MEMBER(RawSpeed, robot_raw_speed_);
MEMBER(RealSpeed, robot_real_speed_);
MEMBER(Direct, direct_);
MEMBER(Pending, auto_takeover_pending_);
MEMBER(Stable, auto_takeover_stable_count_);
MEMBER(StableRequired, cfg_auto_takeover_stable_cycles_);
MEMBER(Obs, obs_points_);
MEMBER(GlobalObs, global_obs_points_);
MEMBER(CvMap, cv_map_);
MEMBER(StaticPlan, static_global_plan_);
MEMBER(ActivePlan, global_plan_);
MEMBER(Near, point_index_nearest);
MEMBER(PlanningReached, planning_reached_);
MEMBER(Feedback, controlFeedbackCallback);
#undef MEMBER

static void require(bool value, const char * reason) {
  if (!value) throw std::runtime_error(reason);
}
static void stopped(const LP::VehicleControl & command) {
  require(command.cmd_vel.linear.x == 0.0 && command.throttle == 0.0 &&
    command.brake == 1.0, "takeover guard did not hold stationary");
}

int main(int argc, char ** argv) {
  rclcpp::init(argc, argv);
  google::InitGoogleLogging(argv[0]);
  FLAGS_logtostderr = true;
  int result = 0;
  try {
    rclcpp::NodeOptions options;
    options.parameter_overrides({rclcpp::Parameter("dynamic_decision_adapter.enabled", false),
      rclcpp::Parameter("narrow_adapter.enabled", false),
      rclcpp::Parameter("vehicle.chassis_type", 20)});
    auto node = std::make_shared<rclcpp::Node>("et8_lp_behavior_fixture", options);
    auto tf = std::make_shared<tf2_ros::Buffer>(node->get_clock());
    LP planner;
    planner.initialize("et8_lp_behavior_fixture", node, tf);
    auto odom = std::make_shared<nav_msgs::msg::Odometry>();
    for (const double input : {0.0, 0.00005, -0.00005, 0.2, -0.2}) {
      planner.*access(Direct{}) = input < 0.0 ? 2 : 1;
      planner.*access(RealSpeed{}) = 0.0;
      odom->twist.twist.linear.x = input;
      (planner.*access(Odom{}))(odom);
      require(planner.*access(RawSpeed{}) == input, "raw odometry was changed");
      require(std::abs(planner.*access(RealSpeed{})-0.7*input) < 1e-12,
        "valid signed odometry filter changed");
    }
    std::cout << "PASS raw zero/tiny positive/tiny negative/forward/reverse odometry" << std::endl;

    auto grid = std::make_shared<nav_msgs::msg::OccupancyGrid>();
    grid->header.frame_id = "base_link";
    grid->info.width = 20; grid->info.height = 12; grid->info.resolution = 0.5;
    grid->info.origin.position.x = -2.0; grid->info.origin.position.y = -1.0;
    grid->info.origin.orientation.w = 1.0;
    grid->data.assign(240, 0); grid->data[6*20+6] = 100;
    (planner.*access(Grid{}))(grid);
    require((planner.*access(XY{}))(0,0,0,1,2) == cv::Point(6,6), "offset origin mapping wrong");
    require((planner.*access(CvMap{})).at<uchar>(6,6) == 255, "occupied cell lost");
    require((planner.*access(XY{}))(1,1,M_PI/2,1,0) == cv::Point(6,6), "rotated mapping wrong");
    require((planner.*access(XY{}))(0,0,0,100,100) == cv::Point(19,11), "upper grid boundary wrong");
    require((planner.*access(XY{}))(0,0,0,-100,-100) == cv::Point(0,0), "lower grid boundary wrong");
    grid->data[6*20+6] = 0; (planner.*access(Grid{}))(grid);
    require((planner.*access(CvMap{})).at<uchar>(6,6) == 0, "clear grid retained old obstacle");
    std::cout << "PASS actual grid callback/offset origin/rotation/edge/clear cell" << std::endl;

    auto cloud = std::make_shared<sensor_msgs::msg::PointCloud2>();
    pcl::PointCloud<pcl::PointXYZ> points;
    points.push_back(pcl::PointXYZ(2.0f,3.0f,1.0f));
    pcl::toROSMsg(points, *cloud); (planner.*access(Cloud{}))(cloud);
    require((planner.*access(Obs{})).size() == 1, "finite obstacle not loaded");
    auto empty = std::make_shared<sensor_msgs::msg::PointCloud2>();
    empty->height = 1; (planner.*access(Cloud{}))(empty);
    require((planner.*access(Obs{})).empty(), "empty cloud retained obstacle");
    (planner.*access(Cloud{}))(cloud);
    require((planner.*access(Obs{})).size() == 1, "NaN case did not start with a real obstacle");
    points[0].x = std::numeric_limits<float>::quiet_NaN(); points.is_dense = false;
    pcl::toROSMsg(points, *cloud); (planner.*access(Cloud{}))(cloud);
    require((planner.*access(Obs{})).empty(), "all-NaN cloud retained obstacle");
    points[0].x = 2.0f; points.is_dense = true;
    pcl::toROSMsg(points, *cloud); (planner.*access(Cloud{}))(cloud);
    require((planner.*access(Obs{})).size() == 1, "finite cloud failed to recover");
    (planner.*access(Cloud{}))(empty);
    std::cout << "PASS finite/empty/all-NaN/finite cloud cache transitions" << std::endl;

    LP::Curve curve;
    curve.type = 1; curve.resolution = 0.05;
    // Route/NavLimit forward encoding is 3; LP's internal forward state is 1.
    curve.limit.direct = 3; curve.limit.maxspeed = 0.5;
    for (int i = 0; i < 100; ++i) {
      geometry_msgs::msg::Point point; point.x = i*0.05;
      geometry_msgs::msg::Quaternion q; q.w = 1.0;
      curve.points.push_back(point); curve.orientations.push_back(q);
      curve.curs.push_back(0.0); curve.vels.push_back(0.5);
      curve.llanenum.push_back(2); curve.rlanenum.push_back(2); curve.lanewidth.push_back(1.5);
    }
    require(planner.setPlan(curve), "real setPlan rejected valid route");
    require(planner.*access(Direct{}) == 1, "route forward encoding did not select forward control");
    auto mode = std::make_shared<std_msgs::msg::UInt8MultiArray>();
    mode->data = {0}; (planner.*access(Mode{}))(mode);
    mode->data = {1}; (planner.*access(Mode{}))(mode);
    require(planner.*access(Pending{}), "manual-to-auto did not arm takeover gate");
    LP::Pose pose; pose.orientation.w = 1.0;
    LP::Pose target = pose; target.position.x = 1.0;
    LP::VehicleControl command;
    // Actual control entries must both honor the gate while moving.
    odom->twist.twist.linear.x = 0.2; (planner.*access(Odom{}))(odom);
    planner.computeVelocityCommands(command, pose); stopped(command);
    planner.computeVelocityCommands(command, pose, target, 0.5, false); stopped(command);
    require(planner.*access(Pending{}) && planner.*access(Stable{}) == 0,
      "moving takeover unexpectedly released");
    // Settle using real odometry callbacks, retaining candidate low-pass behavior.
    odom->twist.twist.linear.x = 0.0;
    for (int i = 0; i < 30; ++i) (planner.*access(Odom{}))(odom);
    pose.position.y = 1.0;
    planner.computeVelocityCommands(command, pose); stopped(command);
    require(planner.*access(Pending{}) && planner.*access(Stable{}) == 0,
      "off-path takeover unexpectedly released");
    pose.position.y = 0.0;
    const auto required = planner.*access(StableRequired{});
    require(required == 5, "candidate default stability threshold changed");
    for (unsigned i = 1; i < required; ++i) {
      planner.computeVelocityCommands(command, pose); stopped(command);
      require(planner.*access(Pending{}) && planner.*access(Stable{}) == i,
        "takeover did not retain original consecutive-cycle requirement");
    }
    require(!planner.holdForAutoTakeover(command, "test_release"), "valid takeover did not release");
    require(!(planner.*access(Pending{})) &&
      (planner.*access(ActivePlan{})) == (planner.*access(StaticPlan{})),
      "takeover did not resume static route");
    std::cout << "PASS real mode callback, both guarded control entries, off-path hold and stable release" << std::endl;

    for (const int entry : {2,5}) {
      (planner.*access(GlobalObs{})).push_back(Geolib::Point(1,1));
      (planner.*access(Grid{}))(grid);
      if (entry == 2) planner.computeVelocityCommands(command, pose);
      else planner.computeVelocityCommands(command, pose, target, 0.5, false);
      require((planner.*access(GlobalObs{})).empty(), "control entry retained global empty-cloud obstacle");
      require(std::isfinite(command.cmd_vel.linear.x), "control emitted nonfinite speed");
    }
    std::cout << "PASS both actual control entries clear empty global obstacle cache without PCL fault" << std::endl;
    auto drive = [&](const LP::Pose & here, const LP::Pose & aim, double speed) {
      for (int i = 0; i < 12; ++i) {
        (planner.*access(Grid{}))(grid);
        command = LP::VehicleControl{};
        const bool computed = planner.computeVelocityCommands(command, here, aim, speed, false);
        if (computed && std::abs(command.cmd_vel.linear.x) > 1e-6) return;
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
      }
      throw std::runtime_error("finite aligned control did not resume nonzero velocity");
    };
    drive(pose, target, 0.5);
    require(command.cmd_vel.linear.x > 0, "forward recovery command has wrong sign");
    std::cout << "PASS forward control resumes after takeover: " << command.cmd_vel.linear.x << std::endl;

    // Same supported ackermann entry, reverse route and rearward target.
    curve.limit.direct = 2;
    for (auto & point : curve.points) point.x = -point.x;
    require(planner.setPlan(curve), "reverse route rejected");
    require(planner.*access(Direct{}) == 2, "reverse route did not select reverse control");
    pose.position.x = 0.0; target.position.x = -1.0;
    drive(pose, target, 0.2);
    require(command.cmd_vel.linear.x < 0, "reverse command has wrong sign");
    std::cout << "PASS native reverse control sign: " << command.cmd_vel.linear.x << std::endl;
    // Independent near-end pose fixture, not a simulated physical traversal.
    require(planner.setPlan(curve), "near-end reverse route rejected");
    pose.position.x = -4.95; target.position.x = -4.98;
    for (int i = 0; i < 20 && !(planner.*access(PlanningReached{})); ++i) {
      (planner.*access(Grid{}))(grid);
      planner.computeVelocityCommands(command, pose, target, 0.2, false);
      std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    require(planner.*access(PlanningReached{}), "near-end reverse controller did not reach planning stop");
    stopped(command);
    require(!planner.isGoalReached(), "planning stop falsely completed task without feedback");
    auto feedback = std::make_shared<ld_control_feedback_msgs::msg::ControlFeedback>();
    feedback->feedback = ld_control_feedback_msgs::msg::ControlFeedback::ARRIVE_DEST;
    (planner.*access(Feedback{}))(feedback);
    require(planner.isGoalReached(), "real arrival feedback did not complete LP task state");
    std::cout << "PASS reverse near-end stop waits for actual feedback callback before goal reached" << std::endl;
    runAvoidanceRegression();
    runInputBoundaryRegression();
    runCollisionConsistencyRegression();
  } catch (const std::exception & error) {
    std::cerr << "FAIL " << error.what() << std::endl; result = 1;
  }
  rclcpp::shutdown(); google::ShutdownGoogleLogging(); return result;
}
