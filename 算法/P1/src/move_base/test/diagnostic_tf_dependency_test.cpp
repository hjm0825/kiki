// Isolated real MoveBase/TF/DDS fixture. No CARLA or simulated successful transform.
#include <chrono>
#include <iostream>
#include <stdexcept>
#include <thread>
#include <vector>
#include "move_base/move_base.h"
#include "move_base/diagnostic_work_budget.hpp"
#include <tf2_ros/static_transform_broadcaster.h>
#include <module_diagnostics/msg/module_health.hpp>

using MB = move_base_ros2::MoveBase;
using Health = module_diagnostics::msg::ModuleHealth;
using namespace std::chrono_literals;
// Explicit member-pointer instantiation accesses the real private function
// without changing the production class, its implementation or its layout.
template<class Tag, typename Tag::type Member> struct Access {
  friend typename Tag::type get(Tag) {return Member;}
};
struct PoseMember {
  using type = bool (MB::*)(geometry_msgs::msg::PoseStamped &, et7_diagnostics::Work *);
  friend type get(PoseMember);
};
struct SourceMember {
  using type = std::shared_ptr<et7_diagnostics::Source> MB::*;
  friend type get(SourceMember);
};
template struct Access<PoseMember, &MB::get_robot_pose>;
template struct Access<SourceMember, &MB::module_diagnostics_>;
static void require(bool value, const char * reason) {
  if (!value) throw std::runtime_error(reason);
}
int main(int argc, char ** argv) {
  rclcpp::init(argc, argv);
  auto node = std::make_shared<MB>(rclcpp::NodeOptions());
  auto observer = std::make_shared<rclcpp::Node>("et7_real_mb_tf_fixture");
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(observer);
  Health latest;
  std::vector<Health> history;
  auto subscription = observer->create_subscription<Health>("/diagnostics/module_health", 100,
    [&](Health::ConstSharedPtr value) {
      if (value->module_id == "move_base") {latest = *value; history.push_back(*value);}
    });
  auto source = node.get()->*get(SourceMember{});
  auto pose = get(PoseMember{});
  auto active = [&] {
    unsigned count = 0;
    for (const auto & issue : latest.issues) if (issue.active && issue.code == "TF_UNAVAILABLE") ++count;
    return count;
  };
  auto await = [&](auto predicate, et7_diagnostics::Work & work) {
    const auto deadline = std::chrono::steady_clock::now() + 4s;
    while (std::chrono::steady_clock::now() < deadline) {
      move_base_diagnostics::phase(&work, "LEGAL_TF_UNAVAILABLE_LOOP", .5);
      executor.spin_some();
      if (predicate()) return true;
      std::this_thread::sleep_for(10ms);
    }
    return false;
  };
  int result = 0;
  try {
    et7_diagnostics::Work work(source, "move_base", "TASK_EXECUTION", 2.0);
    geometry_msgs::msg::PoseStamped output;
    for (unsigned attempt = 0; attempt < 3; ++attempt) {
      const auto start = std::chrono::steady_clock::now();
      require(!(node.get()->*pose)(output, &work), "missing TF returned success");
      require(std::chrono::steady_clock::now() - start >= 1900ms, "original TF wait shortened");
      require(await([&] {return active() == 1;}, work), "actual TF failure not diagnosed");
      require(latest.health == "DEGRADED", "missing TF was not degraded");
      for (const auto & issue : latest.issues)
        require(issue.code != "WORK_PROGRESS_STALE" && issue.code != "WORK_BUDGET_EXCEEDED",
                "original2s TF timeout became work deadline failure");
    }
    auto broadcaster = std::make_shared<tf2_ros::StaticTransformBroadcaster>(observer);
    geometry_msgs::msg::TransformStamped transform;
    transform.header.stamp = observer->now();
    transform.header.frame_id = "map";
    transform.child_frame_id = "base_link";
    transform.transform.translation.x = 12.0;
    transform.transform.rotation.w = 1.0;
    broadcaster->sendTransform(transform);
    std::this_thread::sleep_for(100ms);
    require((node.get()->*pose)(output, &work), "real static TF did not recover");
    require(output.header.frame_id == "map" && output.pose.position.x == 12.0,
            "original transformed result changed");
    const auto returned = std::chrono::steady_clock::now();
    require(await([&] {return active() == 0;}, work), "actual transform success did not clear dependency");
    require(latest.health != "OK", "recovery bypassed stabilization");
    require(await([&] {return latest.health == "OK";}, work), "valid real TF did not stabilize");
    require(std::chrono::steady_clock::now() - returned >= 1900ms, "recovery shorter than approved2s");
    work.phase("TASK_EXECUTION", 2.0);
    work.complete("OK", "FIXTURE_RETURNED");
    std::cout << "PASS_REAL_MB_TF three original2s failures; one actual static transform; stabilized recovery; snapshots="
              << history.size() << std::endl;
  } catch (const std::exception & error) {std::cerr << error.what() << std::endl; result = 1;}
  source.reset();
  node.reset();
  executor.remove_node(observer);
  rclcpp::shutdown();
  return result;
}
