// Exercise the actual replan method against a real ROS action and service.
#include <chrono>
#include <future>
#include <iostream>
#include <stdexcept>
#include <thread>
#include "move_base/move_base.h"
#include "move_base/diagnostic_work_budget.hpp"

using namespace std::chrono_literals;
using namespace move_base_ros2;
using MB = MoveBase;
struct PlanTag {friend auto access(PlanTag);};
template<auto Member> struct PlanAccess {friend auto access(PlanTag) {return Member;}};
template struct PlanAccess<&MB::plan_global_path>;
template<class> struct FirstArgument;
template<class R, class C, class A, class... Args>
struct FirstArgument<R(C::*)(A &, Args...)> {using type = A;};
using Context = FirstArgument<decltype(access(PlanTag{}))>::type;

template<class Tag, typename Tag::type Member> struct Access {
  friend typename Tag::type access(Tag) {return Member;}
};
#define MEMBER_TAG(Tag, Type, Name) \
  struct Tag {using type = Type MB::*; friend type access(Tag);}; \
  template struct Access<Tag, &MB::Name>
MEMBER_TAG(Current, std::atomic<int>, currentcurve_);
MEMBER_TAG(Last, std::atomic<int>, lastcurve_);
MEMBER_TAG(Index, std::atomic<int>, current_index_);
using Points = std::vector<geometry_msgs::msg::Point>;
MEMBER_TAG(CachedPath, Points, global_path_);
MEMBER_TAG(Obstacle, std::atomic<bool>, isobs_);
MEMBER_TAG(Reset, std::atomic<bool>, isreset_);
MEMBER_TAG(Source, std::shared_ptr<et7_diagnostics::Source>, module_diagnostics_);
#undef MEMBER_TAG

static void require(bool ok, const char * message) {
  if (!ok) throw std::runtime_error(message);
}

int main(int argc, char ** argv) {
  rclcpp::init(argc, argv);
  auto node = std::make_shared<MB>(rclcpp::NodeOptions());
  auto peer = std::make_shared<rclcpp::Node>("et8_replan_fixture");
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node);
  executor.add_node(peer);
  std::shared_ptr<GoalHandleMoveBase> handle;
  auto server = rclcpp_action::create_server<MoveBaseAction>(peer, "/et8_replan_fixture",
    [](const rclcpp_action::GoalUUID &, std::shared_ptr<const MoveBaseAction::Goal>) {
      return rclcpp_action::GoalResponse::ACCEPT_AND_EXECUTE;
    }, [](const std::shared_ptr<GoalHandleMoveBase>) {
      return rclcpp_action::CancelResponse::ACCEPT;
    }, [&](const std::shared_ptr<GoalHandleMoveBase> accepted) {handle = accepted;});
  auto client = rclcpp_action::create_client<MoveBaseAction>(peer, "/et8_replan_fixture");
  unsigned requests = 0;
  unsigned response_mode = 0;
  auto route = peer->create_service<sta_nav_srvs::srv::GetRoutePath>("/callroutepath",
    [&](const std::shared_ptr<sta_nav_srvs::srv::GetRoutePath::Request>,
        std::shared_ptr<sta_nav_srvs::srv::GetRoutePath::Response> response) {
      ++requests;
      if (response_mode == 0) return; // Actual empty planning failure.
      if (response_mode == 3) {response->routepath.header.frame_id = "same_mode"; return;}
      auto & curve = response->routepath.curves.emplace_back();
      curve.type = CURVE_TYPE_PRESET;
      curve.limit.plan_type = PLAN_TYPE_ROUTE;
      curve.limit.control_type = CONTROL_TYPE_AUTO_PURSUIT;
      curve.limit.maxspeed = 0.5;
      if (response_mode == 1) return; // Nonempty response, invalid curve geometry.
      for (int i = 0; i < 20; ++i) {
        geometry_msgs::msg::Point point; point.x = 20.0+i*0.1;
        geometry_msgs::msg::Quaternion orientation; orientation.w = 1.0;
        curve.points.push_back(point); curve.orientations.push_back(orientation);
      }
      response->routepath.header.frame_id = "map";
    });
  auto spin_until = [&](auto predicate) {
    const auto end = std::chrono::steady_clock::now()+15s;
    while (!predicate() && std::chrono::steady_clock::now() < end) {
      executor.spin_some(); std::this_thread::sleep_for(5ms);
    }
    require(predicate(), "fixture deadline");
  };
  int code = 0;
  try {
    spin_until([&] {return client->action_server_is_ready();});
    MoveBaseAction::Goal goal;
    goal.actiontype = ACTION_TYPE_ROUTE_REPLAN;
    goal.goal.position.x = 40.0;
    goal.goal.orientation.w = 1.0;
    auto submitted = client->async_send_goal(goal);
    spin_until([&] {return handle && submitted.wait_for(0ms) == std::future_status::ready;});
    auto client_handle = submitted.get();
    require(bool(client_handle), "real action rejected");
    (node.get()->*access(Reset{})).store(false);
    (node.get()->*access(Current{})).store(1);
    (node.get()->*access(Last{})).store(1);
    (node.get()->*access(Index{})).store(7);
    (node.get()->*access(Obstacle{})).store(true);
    geometry_msgs::msg::Point old_point; old_point.x = 99.0;
    (node.get()->*access(CachedPath{})).push_back(old_point);
    Context context;
    context.goal_handle = handle;
    context.new_goal = goal;
    context.robot_pose.pose.orientation.w = 1.0;
    context.global_path.header.frame_id = "map";
    context.global_path.curves.resize(3);
    context.global_path.curves[0].id = "already_completed";
    context.global_path.curves[1].id = "currently_executing";
    context.global_path.curves[2].id = "future";
    context.curvenum = 3;
    context.setcontrolplan = false;
    const auto original = context.global_path;
    auto source = node.get()->*access(Source{});
    et7_diagnostics::Work work(source, "move_base", "TASK_EXECUTION", 2.0);
    auto plan = [&] {
      auto planned = std::async(std::launch::async, [&] {
        return (node.get()->*access(PlanTag{}))(context, work);
      });
      spin_until([&] {return planned.wait_for(0ms) == std::future_status::ready;});
      return planned.get();
    };
    for (response_mode = 0; response_mode < 2; ++response_mode) {
    context.new_goal.actiontype = ACTION_TYPE_ROUTE_REPLAN;
    const bool retained = plan();
    const int current = (node.get()->*access(Current{})).load();
    const int last = (node.get()->*access(Last{})).load();
    std::cout << "replan_return=" << retained << " requests=" << requests
              << " currentcurve=" << current << " lastcurve=" << last
              << " old_path_equal=" << (original == context.global_path)
              << " goal_active=" << handle->is_active() << std::endl;
    require(retained && requests == response_mode+1 && handle->is_active(), "failed replan lost task");
    require(original == context.global_path, "failed replan overwrote old path");
    require(current == 1 && last == 1, "failed replan rewound the executing curve");
    require((node.get()->*access(Index{})).load() == 7 &&
      (node.get()->*access(CachedPath{})) == Points{old_point}, "failed replan changed path cache/index");
    require(!context.setcontrolplan && context.curvenum == 3 &&
      (node.get()->*access(Obstacle{})).load(), "failure falsely committed control setup/obstacle state");
    }
    context.new_goal.actiontype = ACTION_TYPE_ROUTE_REPLAN;
    require(plan(), "valid replacement rejected");
    require(requests == 3 && context.curvenum == 1 && context.setcontrolplan,
      "replacement did not become control plan");
    require((node.get()->*access(Current{})).load() == 0 &&
      (node.get()->*access(Last{})).load() == -1 &&
      (node.get()->*access(Index{})).load() == 0, "replacement cursor/delivery state incorrect");
    require(!(node.get()->*access(Obstacle{})).load(), "replacement kept obsolete obstacle state");
    require((node.get()->*access(CachedPath{})).size() == 20 &&
      context.global_path.curves[0].points.front().x == 20.0, "replacement path cache incorrect");
    std::cout << "PASS failed empty/invalid replan preserves state; successful replacement commits" << std::endl;
    auto canceled = client->async_cancel_goal(client_handle);
    spin_until([&] {return canceled.wait_for(0ms) == std::future_status::ready && handle->is_canceling();});
    require(!plan(), "canceled replan continued old task");
    auto canceled_result = client->async_get_result(client_handle);
    spin_until([&] {return canceled_result.wait_for(0ms) == std::future_status::ready;});
    require(canceled_result.get().code == rclcpp_action::ResultCode::CANCELED,
      "cancel lost actual ROS action terminal");
    handle.reset();
    auto next_goal = client->async_send_goal(goal);
    spin_until([&] {return handle && next_goal.wait_for(0ms) == std::future_status::ready;});
    client_handle = next_goal.get();
    require(bool(client_handle), "same_mode fixture goal rejected");
    context.goal_handle = handle;
    context.new_goal = goal;
    (node.get()->*access(Reset{})).store(false);
    response_mode = 3;
    require(!plan(), "same_mode incorrectly continued task");
    auto same_result = client->async_get_result(client_handle);
    spin_until([&] {return same_result.wait_for(0ms) == std::future_status::ready;});
    const auto completed = same_result.get();
    require(completed.code == rclcpp_action::ResultCode::SUCCEEDED && completed.result->finsh,
      "same_mode lost original successful terminal");
    std::cout << "PASS cancellation and same_mode retain actual ROS action terminals" << std::endl;
    work.complete("OK", "REPLAN_STATE_PRESERVED");
  } catch (const std::exception & error) {
    std::cerr << error.what() << std::endl; code = 1;
  }
  if (handle && handle->is_active()) handle->abort(std::make_shared<MoveBaseAction::Result>());
  executor.remove_node(node); node.reset(); executor.remove_node(peer);
  rclcpp::shutdown(); return code;
}
