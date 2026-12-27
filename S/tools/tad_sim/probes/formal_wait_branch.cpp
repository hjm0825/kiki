// 只运行随包 move_base 的成功及障碍停车分支。发布接入本地变量。
#include <atomic>
#include <cmath>
#include <memory>
#include <mutex>
#include <iostream>
#include <string>
#include <stdexcept>
#define LOG(level) if (false) std::cerr
#define RCLCPP_INFO(...) ((void)0)
#include "error.inc"
struct Header { int stamp; std::string frame_id; };
struct Point { double x=0, y=0, z=0; };
namespace geometry_msgs::msg {
struct PointStamped { Header header; Point point; };
}
namespace sta_control_msgs::msg {
struct VehicleControl { Header header; int type; double throttle; struct {Point linear,angular;} cmd_vel; };
}
struct MoveBaseAction { struct Feedback {int statecode=0;}; };
struct Goal {
  void publish_feedback(std::shared_ptr<MoveBaseAction::Feedback> v) {
    if (v->statecode!=7) throw std::runtime_error("feedback");
  }
};
enum { ACTION_TYPE_ROUTE_PLAN, ACTION_TYPE_ROUTE_REPLAN };
struct Context {
  bool compute_velocity_command=false,setlimitok=true,updateglobalplan=false,need_delay_time=true;
  ErrorCode error_code=ErrorCode::ERROR_OBSTACLE_STOP;
  MoveBaseAction::Feedback feedback;
  Goal goal;
  Goal *goal_handle=&goal;
  struct {int actiontype=ACTION_TYPE_ROUTE_PLAN;} new_goal;
};
struct Counter {
  int elapsed=-1;
  void publish(geometry_msgs::msg::PointStamped v) { elapsed=static_cast<int>(v.point.y); }
};
struct Branch {
  std::atomic<int> wait_count_{-1};
  std::atomic<double> robot_raw_speed_{0.};
  double wait_obs_time_,static_wait_obs_time_,pause_check_stop_speed_;
  bool ispause_=false,traffic_wait_=false,isobs_=false;
  std::mutex control_mutex_;
  sta_control_msgs::msg::VehicleControl publish_control_;
  Counter counter;
  Counter *obstime_count_pub_=&counter;
  std::string why;
  int now() const { return 0; }
  void publish_zero_velocity(std::string cause) { why=cause; }
  void step(Context& ctx) {
#include "branch.inc"
  }
};
int main() {
  double budget, threshold;
  if (!(std::cin>>budget>>threshold)) return 1;
  for (int mode=0;mode<4;mode++) {
    Branch b;
    b.wait_obs_time_=b.static_wait_obs_time_=budget;
    b.pause_check_stop_speed_=threshold;
    b.ispause_=mode&1;
    b.traffic_wait_=mode&2;
    for (int i=1;i<=50001;i++) {
      Context ctx;
      b.why.clear();
      b.counter.elapsed=-1;
      b.step(ctx);
      if (b.why!="obstacle_stop" || ctx.feedback.statecode!=7) return 2;
      if (i==1 || i==100 || i==101 || i>=50000 || ctx.updateglobalplan)
        std::cout<<mode<<" "<<i<<" "<<b.wait_count_<<" "<<b.counter.elapsed<<" "<<ctx.updateglobalplan<<" "<<b.why<<"\n";
    }
    Context pre;
    b.step(pre);
    Context ok;
    ok.compute_velocity_command=true;
    ok.error_code=ErrorCode::ERROR_NONE;
    b.why="-";
    b.counter.elapsed=-1;
    b.step(ok);
    std::cout<<mode<<" 0 "<<b.wait_count_<<" "<<b.counter.elapsed<<" "<<ok.updateglobalplan<<" "<<b.why<<"\n";
  }
}
