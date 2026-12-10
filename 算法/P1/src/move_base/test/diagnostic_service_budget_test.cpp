// Actual MoveBase private production methods against isolated DDS services.
#include <atomic>
#include <chrono>
#include <future>
#include <iostream>
#include <stdexcept>
#include <thread>
#include <vector>
#include "move_base/move_base.h"
#include "move_base/diagnostic_work_budget.hpp"
#include <module_diagnostics/msg/module_health.hpp>
using namespace std::chrono_literals;
using namespace move_base_ros2;
using MB = MoveBase;
using Health = module_diagnostics::msg::ModuleHealth;
using Service = sta_nav_srvs::srv::GetRoutePath;
template<class Tag, typename Tag::type Member> struct Access {
  friend typename Tag::type get(Tag) {return Member;}
};
struct SourceMember {using type = std::shared_ptr<et7_diagnostics::Source> MB::*; friend type get(SourceMember);};
struct ResetMember {using type = std::atomic<bool> MB::*; friend type get(ResetMember);};
struct PathMember {
  using type = bool (MB::*)(const geometry_msgs::msg::Pose &, const MoveBaseAction::Goal &,
    sta_nav_msgs::msg::RoutePath &, const std::shared_ptr<GoalHandleMoveBase> &, et7_diagnostics::Work *);
  friend type get(PathMember);
};
struct UnstopMember {
  using type = bool (MB::*)(const geometry_msgs::msg::Pose &, const std::vector<geometry_msgs::msg::Pose> &,
    sta_nav_msgs::msg::RoutePath &, et7_diagnostics::Work *);
  friend type get(UnstopMember);
};
struct CurveMember {
  using type = bool (MB::*)(sta_nav_msgs::msg::Curve &, et7_diagnostics::Work *);
  friend type get(CurveMember);
};
template struct Access<SourceMember, &MB::module_diagnostics_>;
template struct Access<ResetMember, &MB::isreset_>;
template struct Access<PathMember, &MB::request_path>;
template struct Access<UnstopMember, &MB::request_unstop_path>;
template struct Access<CurveMember, &MB::create_curve_path>;
static void require(bool value, const char * reason) {if (!value) throw std::runtime_error(reason);}
int main(int argc, char ** argv) {
  rclcpp::init(argc, argv);
  auto node = std::make_shared<MB>(rclcpp::NodeOptions());
  auto peer = std::make_shared<rclcpp::Node>("et7_actual_service_fixture");
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node); executor.add_node(peer);
  std::vector<Health> samples;
  auto subscription = peer->create_subscription<Health>("/diagnostics/module_health", 200,
    [&](Health::ConstSharedPtr value) {if (value->module_id == "move_base") samples.push_back(*value);});
  auto source = node.get()->*get(SourceMember{});
  // Same precondition as a normally accepted task; fixture submits no action.
  (node.get()->*get(ResetMember{})).store(false);
  rclcpp::Service<Service>::SharedPtr route, free;
  bool respond = false;
  unsigned requests = 0;
  auto serve = [&](bool is_route, std::shared_ptr<rmw_request_id_t> header,
                   std::shared_ptr<Service::Request>) {
    ++requests;
    if (respond) {
      Service::Response response; // Actual empty failure, never a synthetic successful plan.
      (is_route ? route : free)->send_response(*header, response);
    }
  };
  int code = 0;
  try {
    for (unsigned mode = 0; mode < 3; ++mode) {
      if (mode == 1) {
        route = peer->create_service<Service>("/callroutepath",
          [&](std::shared_ptr<rmw_request_id_t> h, std::shared_ptr<Service::Request> r) {serve(true,h,r);});
        free = peer->create_service<Service>("/callfreepath",
          [&](std::shared_ptr<rmw_request_id_t> h, std::shared_ptr<Service::Request> r) {serve(false,h,r);});
      }
      respond = mode == 2;
      for (unsigned branch = 0; branch < 4; ++branch) {
        et7_diagnostics::Work work(source, "move_base", "TASK_EXECUTION", 2.0);
        const auto start = std::chrono::steady_clock::now();
        const size_t first = samples.size();
        const unsigned before_requests = requests;
        auto result = std::async(std::launch::async, [&] {
          geometry_msgs::msg::Pose start_pose, end_pose;
          start_pose.orientation.w = end_pose.orientation.w = 1.0;
          end_pose.position.x = 10.0;
          sta_nav_msgs::msg::RoutePath output;
          if (branch < 2) {
            MoveBaseAction::Goal goal;
            goal.goal = end_pose;
            goal.actiontype = branch == 0 ? ACTION_TYPE_ROUTE_PLAN : ACTION_TYPE_FREE_PLAN;
            return (node.get()->*get(PathMember{}))(start_pose, goal, output, nullptr, &work);
          }
          if (branch == 2) {
            sta_nav_msgs::msg::Curve curve;
            curve.limit.plan_type = PLAN_TYPE_FREE;
            curve.endnode.point = end_pose.position;
            return (node.get()->*get(CurveMember{}))(curve, &work);
          }
          return (node.get()->*get(UnstopMember{}))(start_pose, {end_pose}, output, &work);
        });
        // The production caller really blocks. Observer never renews its phase.
        while (result.wait_for(0ms) != std::future_status::ready) {
          executor.spin_some(); std::this_thread::sleep_for(5ms);
        }
        require(!result.get(), "original failure became success");
        const auto elapsed = std::chrono::steady_clock::now() - start;
        require(mode != 0 || elapsed >= 1900ms, "original discovery timeout shortened");
        require(mode != 1 || elapsed >= 9900ms, "original response timeout shortened");
        require(mode == 0 || requests == before_requests + 1, "unexpected extra service request/retry");
        bool budget_seen = mode == 2;
        for (size_t i = first; i < samples.size(); ++i) {
          for (size_t j = 0; j < samples[i].evidence_keys.size(); ++j)
            if (samples[i].evidence_keys[j].find("/stage_budget_ns") != std::string::npos &&
                samples[i].evidence_values[j] == (mode == 0 ? "2500000000" : "10500000000")) budget_seen = true;
          for (const auto & issue : samples[i].issues)
            require(issue.code != "WORK_PROGRESS_STALE" && issue.code != "WORK_BUDGET_EXCEEDED",
                    "legal original wait became work fault");
        }
        require(budget_seen, "missing live stage budget evidence");
        work.phase("TASK_EXECUTION", 2.0); work.complete("OK", "ORIGINAL_FAILURE_RETURNED");
        std::cout << "case mode=" << mode << " branch=" << branch << " original=false elapsed_ms="
                  << std::chrono::duration_cast<std::chrono::milliseconds>(elapsed).count() << std::endl;
      }
    }
    require(requests == 8, "unexpected total service requests");
    std::cout << "PASS_REAL_MB_SERVICES four production branches x absent/timeout/empty; requests=" << requests << std::endl;
  } catch (const std::exception & error) {std::cerr << error.what() << std::endl; code = 1;}
  source.reset(); executor.remove_node(node); node.reset(); executor.remove_node(peer);
  rclcpp::shutdown(); return code;
}
