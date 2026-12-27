// 仅接入随包 LP 的接管等待函数。输入路径与姿态是内存样本，状态发布接空接收端。
#include <algorithm>
#include <cfloat>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>
#define LOG_EVERY_N(level,n) if (false) std::cerr
#define LOG(level) if (false) std::cerr
struct Point { double x=0, y=0, z=0; };
struct Pose { Point position; };
struct Waypoint { Pose pose; };
namespace sta_control_msgs::msg {
struct VehicleControl {
  struct {Point linear,angular;} cmd_vel;
  double throttle=1, brake=0, steer=1;
};
}
struct LocalPathPlanner {
  struct {bool hold_brake; double cmd_vel,cmd_angular,cmd_throttle,cmd_steer,cte,near_x,near_y,ref_yaw;
          int error_no,near_index;} control_log{};
  struct Message {std::string data;} control_state;
  struct Sink {void publish(const Message&) {}} sink,*pub_control_state_=&sink;
  bool auto_takeover_pending_=true, hold_brake_=false,has_extended_segment_=false;
  bool is_first_fixed_=false,is_avoid_=false,first_control_=false;
  unsigned int auto_takeover_wait_count_=0,auto_takeover_stable_count_=0,extended_begin_index_=0;
  unsigned int point_index_nearest=99,point_index_follow=99,global_path_size_=0,hold_brake_count_=0;
  unsigned int cfg_auto_takeover_stable_cycles_=0;
  int direct_=1,locate_state_=0;
  double cfg_auto_takeover_cte_,cfg_auto_takeover_yaw_,cfg_auto_takeover_speed_,cfg_auto_takeover_steer_deg_;
  double robot_real_speed_=0,robot_steer_angle_=0,last_speed_set=1,last_steer_set=0;
  Pose current_pose_;
  struct {double yaw=0;} robot_pose;
  std::vector<Waypoint> static_global_plan_,global_plan_;
  double normalize2pi(const double&);
  bool holdForAutoTakeover(sta_control_msgs::msg::VehicleControl&,const char*);
};
#include "takeover.inc"
int main() {
  LocalPathPlanner base;
  if (!(std::cin>>base.cfg_auto_takeover_cte_>>base.cfg_auto_takeover_yaw_>>base.cfg_auto_takeover_speed_
        >>base.cfg_auto_takeover_steer_deg_>>base.cfg_auto_takeover_stable_cycles_)) return 1;
  std::cout<<std::setprecision(17);
  std::string name;
  while (std::cin>>name) {
    auto node=base;
    double x,y,yaw,speed,angle;
    int length,extended,invalid,glitch;
    if (!(std::cin>>x>>y>>yaw>>speed>>angle>>length>>extended>>invalid>>glitch)) return 2;
    node.current_pose_.position={x,y,0};
    node.robot_pose.yaw=yaw;
    node.robot_real_speed_=speed;
    node.robot_steer_angle_=angle;
    node.has_extended_segment_=extended>0;
    node.extended_begin_index_=extended;
    for(int i=0;i<length;i++) node.static_global_plan_.push_back({{{i*.05,0,0}}});
    node.global_plan_.push_back({node.current_pose_});
    node.global_path_size_=1;
    for (int k=1;k<=11;k++) {
      node.locate_state_=invalid || k==glitch;
      sta_control_msgs::msg::VehicleControl cmd;
      bool held=node.holdForAutoTakeover(cmd,"offline");
      if (cmd.brake!=1 || cmd.throttle!=0 || cmd.steer!=0) return 3;
      std::cout<<name<<" "<<k<<" "<<held<<" "<<node.auto_takeover_stable_count_
               <<" "<<node.control_log.cte<<" "<<node.point_index_nearest<<" "<<node.global_path_size_
               <<" "<<node.last_steer_set<<" "<<node.auto_takeover_pending_<<"\n";
      if (!held) break;
    }
  }
}
