// 双适配器始终开启，复用发布目标文件，不修改生产源码。
#include <glog/logging.h>
#include "local_path_planner/local_path_planner.h"
#include "common.hpp"
using LP=local_path_planner::LocalPathPlanner;
using Frame=ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg;
using namespace ld_decider_msgs::msg;
using Traj=ld_planning_msgs::msg::TrajectoryInfos;
using Path=std::vector<geometry_msgs::msg::PoseStamped>;

LP::Curve straight(int type=0,double k=0,int size=601) {
  LP::Curve c;c.type=1;c.resolution=0.05;c.limit.direct=3;
  c.limit.obstype=type;c.limit.maxspeed=1;c.limit.lanewidth=3;
  c.limit.left_lanenum=c.limit.right_lanenum=2;
  for(int i=0;i<size;++i){
    geometry_msgs::msg::Point p;p.x=i*0.05;
    geometry_msgs::msg::Quaternion q;q.w=1;
    c.points.push_back(p);c.orientations.push_back(q);c.curs.push_back(k);c.vels.push_back(1);
    c.llanenum.push_back(2);c.rlanenum.push_back(2);c.lanewidth.push_back(3);
  }
  return c;
}
double extent(const Path &path){
  double peak=0;
  for(auto &p:path)if(std::abs(p.pose.position.y)>std::abs(peak))peak=p.pose.position.y;
  return peak;
}
double curvature(const Path &path){
  double peak=0;
  for(size_t i=2;i<path.size();++i){
    auto a=path[i-2].pose.position,b=path[i-1].pose.position,c=path[i].pose.position;
    double x=b.x-a.x,y=b.y-a.y,u=c.x-b.x,v=c.y-b.y;
    double d=std::hypot(x,y)*std::hypot(u,v)*std::hypot(x+u,y+v);
    if(d>1e-12)peak=std::max(peak,2*std::abs(x*v-u*y)/d);
  }
  return peak;
}

struct Probe {
  std::ofstream log{"lp.jsonl"},paths{"samples.jsonl"};
  std::shared_ptr<rclcpp::Node> node=std::make_shared<rclcpp::Node>("local_path_planner");
  std::shared_ptr<tf2_ros::Buffer> tf=std::make_shared<tf2_ros::Buffer>(node->get_clock());
  LP p;
  std::shared_ptr<rclcpp::Subscription<PlanningResult>> rs;
  std::shared_ptr<rclcpp::Subscription<Traj>> ts;
  auto now(){return node->now();}
  int64_t t=1000;
  int seq=0;
  auto clock(int advance=100){set_clock(*node,t+=advance);return now().nanoseconds();}
  std::shared_ptr<PlanningInput> in=std::make_shared<PlanningInput>();
  std::shared_ptr<DeciderOutput> d=std::make_shared<DeciderOutput>();
  std::shared_ptr<nav_msgs::msg::OccupancyGrid> grid=std::make_shared<nav_msgs::msg::OccupancyGrid>();
  Probe(){
    clock();
    p.initialize("local_path_planner",node,tf);
    if(std::abs(p.vehicle_length_-1.1989967077)>1.e-7)throw std::runtime_error("T100 wheelbase "+std::to_string(p.vehicle_length_));
    if(!p.dynamic_decision_adapter_enabled_ || !p.narrow_adapter_enabled_ || p.chassistype_!=20)
      throw std::runtime_error("config");
    rs=receiver(*node,p.planning_result_pub_);ts=receiver(*node,p.trajectory_infos_pub_);
    grid->header.frame_id="base_link";grid->info.width=600;grid->info.height=300;
    grid->info.origin.position.x=-10;grid->info.origin.position.y=-15;
    grid->info.resolution=0.1;grid->info.origin.orientation.w=1;grid->data.assign(180000,0);
    in->robot_pose.orientation.w=1;d->target_speed=0.8;
    mode(1);
  }
  void mode(int value){
    auto m=std::make_shared<std_msgs::msg::UInt8MultiArray>();m->data={uint8_t(value)};
    p.tele_typeCB(m);
  }
  void feedback(int value){
    auto m=std::make_shared<ld_control_feedback_msgs::msg::ControlFeedback>();m->feedback=value;
    p.controlFeedbackCallback(m);
  }
  void route(LP::Curve c=straight()){
    in->curve=c;in->nav_limit=c.limit;in->robot_pose.position.x=0;
    in->user_task_type.type=0;seq=0;
    if(!p.setPlan(c))throw std::runtime_error("setPlan");
  }
  auto frame(int behavior=1,double speed=0.8){
    p.publishDynamicDecisionTrajectory();
    if(p.recent_dynamic_trajectories_.empty())throw std::runtime_error("preview");
    auto m=std::make_shared<Frame>();m->header.frame_id="map";
    auto &b=m->behavior_decision;
    b.decision_valid=true;b.target_speed=speed;b.behavior_type=behavior;b.need_stop=behavior==3;
    b.decision_sequence=++seq;b.source_trajectory_stamp_ns=p.recent_dynamic_trajectories_.back().stamp_ns;
    b.allow_obstacle_avoidance=behavior==1 || behavior==4;
    return m;
  }
  void step(std::string name,bool curve=false,bool plan=true,bool control=true){
    Path before=p.global_plan_;
    LOG(INFO)<<"PROBE_START "<<name<<" "<<t;
    grid->header.stamp=now();p.gridmapCallback(grid);
    in->header.stamp=now();in->has_curve=curve;
    d->header.stamp=now();d->robot_pose=d->target_pose=in->robot_pose;
    d->target_pose.position.x+=1;
    PlanningResult r,c; Traj a;
    if(plan)p.onPlanningInput(in);
    bool planned=poll_msg(rs,r,p.global_plan_.empty()||!plan?15:1000);
    if(control)p.onDeciderOutput(d);
    int wait=p.global_plan_.empty()||p.control_reached_||!control?15:1000;
    bool computed=poll_msg(rs,c,wait);
    bool sent=poll_msg(ts,a,wait);
    if(planned && r.result_stage!=0)throw std::runtime_error("plan phase");
    if(computed && c.result_stage!=1)throw std::runtime_error("compute phase");
    if(sent!=computed || (wait==1000 && !computed) || (plan && !p.global_plan_.empty() && !planned))
      throw std::runtime_error("missing publication: "+name);
    double maxv=0;
    J points=J::array();
    for(auto &pt:a.trajectory.points){
      if(!std::isfinite(pt.longitudinal_velocity_mps))throw std::runtime_error("speed");
      maxv=std::max(maxv,std::abs(double(pt.longitudinal_velocity_mps)));
      points.push_back({pt.pose.position.x,pt.pose.position.y,pt.longitudinal_velocity_mps});
    }
    if(sent)paths<<J{{"name",name},{"ms",t},{"frame",a.header.frame_id},{"chassis",a.chassis_type.type},
      {"direction",a.run_direction_type.type},{"destination",a.destination_info.command},
      {"goal",a.destination_info.position.position.x},{"task",a.task_type.command},{"estop",a.estop_command.command},
      {"points",points}}<<std::endl;
    auto dyn=p.getDynamicDecisionSnapshot(now());
    double jump=0;
    if(before.size()==p.global_plan_.size())for(size_t i=0;i<before.size();++i)
      jump=std::max(jump,std::abs(before[i].pose.position.y-p.global_plan_[i].pose.position.y));
    int old_hit=-1,new_hit=-1;
    if(p.obstype_==1 || name=="stop_only"){
      auto first=[&](const Path &path){return p.cv_getPointObs(path,p.chassis_left_width_,p.chassis_right_width_,p.chassis_length_,p.chassis_baselink2back_);};
      old_hit=first(p.route_global_plan_);new_hit=first(p.global_plan_);
    }
    J peak=J::array();
    if(std::abs(extent(p.global_plan_))>0.1){
      double k=0;
      for(size_t i=1;i+1<p.global_plan_.size();++i){
        Path local{p.global_plan_[i-1],p.global_plan_[i],p.global_plan_[i+1]};
        if(curvature(local)>k){
          k=curvature(local);peak=J::array();
          for(auto &pt:local)peak.push_back({pt.pose.position.x,pt.pose.position.y});
        }
      }
    }
    log<<J{{"peak",peak},{"jump",jump},{"hits",{old_hit,new_hit}},{"v20",points.size()>20?points[20][2]:J(nullptr)},{"k_in",in->curve.curs.empty()?0:in->curve.curs[0]},{"name",name},{"ms",t},{"paths",{p.global_plan_.size(),p.static_global_plan_.size(),p.route_global_plan_.size()}},
      {"x",in->robot_pose.position.x},{"revision",p.dynamic_path_revision_},{"previews",p.recent_dynamic_trajectories_.size()},
      {"source",dyn.source_stamp_ns},{"accepted",dyn.valid},{"seq",dyn.sequence},{"gate",p.dynamicDecisionGateStateName(p.dynamic_decision_gate_state_)},
      {"stop",p.decider_is_stop_},{"speed",p.decider_target_speed_},{"sent",{planned,computed,sent}},
      {"snap",{p.ctrl_compute_result_valid_,p.ctrl_compute_success_snapshot_,p.ctrl_compute_sequence_,p.ctrl_error_code_snapshot_}},
      {"plan",{r.plan_status,r.compute_result_valid,r.compute_success,r.compute_sequence,r.obstacle_index,r.obstacle_distance}},
      {"reached",{p.goal_reached_,p.planning_reached_,p.control_reached_}},{"takeover",p.auto_takeover_pending_},
      {"max",maxv},{"cmd",a.task_type.command},{"n",points.size()},{"cancel",p.task_cancel_active_},
      {"dy",extent(p.global_plan_)},{"k",curvature(p.global_plan_)},{"narrow",p.narrowReferenceStateName(p.narrow_reference_state_)},
      {"active",p.narrow_reference_active_},{"enter",p.narrow_activation_count_},{"exit",p.narrow_exit_count_},
      {"end",p.narrow_active_end_s_}}<<std::endl;
    clock();
  }

  void lifecycle(){
    step("empty");
    route();step("normal",true);
    feedback(2);step("arrive");
    in->curve=straight(0,0,401);step("switch",true);
    in->curve.orientations.pop_back();step("bad_curve",true);
    in->curve=straight();step("recover",true);
    in->curve=straight(0,0,381);in->curve.limit.name="respawn";step("respawn",true);
    route();step("reinit");
    mode(0);step("manual");mode(1);
    for(int i=0;i<6;++i)step("takeover");
    in->user_task_type.type=1;step("pause");
    in->user_task_type.type=2;step("cancel_first");step("late_decider",false,false);
    step("cancel_repeat");in->user_task_type.type=0;step("normal_before_ack");
    feedback(9);step("cancel_ack");
    step("before_cancel",false,false);in->user_task_type.type=2;step("only_cancel",false,true,false);
    step("after_cancel",false,false);step("after_cancel_again",false,false);feedback(9);in->user_task_type.type=0;
    auto shortline=straight();shortline.type=2;shortline.points.resize(2);shortline.points[1].x=0.02;
    route(shortline);p.narrowPassageCallback(frame());step("short");
    route();step("recovered");in->robot_pose.position.x=30.18;step("overshoot");
    step("overshoot_settled");
    auto reverse=straight();reverse.limit.direct=2;for(auto &pt:reverse.points)pt.x=-pt.x;
    route(reverse);step("reverse");
  }

  void dynamic(){
    for(double k:{0.,0.2,0.35,2.5}){
      route(straight(0,k,181));p.robot_real_speed_=0.3;
      for(std::string name:{"follow","zero","stop","restore"}){
        auto m=frame(name=="stop"?3:name=="restore"?1:2,name=="follow"?0.25:0.);
        p.narrowPassageCallback(m);step(name);
      }
    }
    route();p.narrowPassageCallback(frame(2,0.25));step("good");
    auto m=frame(3);m->behavior_decision.decision_sequence=0;
    p.narrowPassageCallback(m);step("rollback");
    m=frame(3);m->behavior_decision.source_trajectory_stamp_ns+=1;
    p.narrowPassageCallback(m);step("unknown");
    m=frame(3);clock(501);p.narrowPassageCallback(m);step("old_source");
    m=frame(3);p.narrowPassageCallback(m);clock(501);step("timeout");
    m=frame();p.narrowPassageCallback(m);step("current");route(straight(0,0,401));
    p.narrowPassageCallback(m);step("replaced");
    m=frame();p.recent_dynamic_trajectories_.back().path_revision--;
    p.narrowPassageCallback(m);step("old_record");
  }

  void avoid(){
    for(std::string name:{"stop_only","left","right","low","high","blocked","no_permission"}){
      route(straight(name=="stop_only"?0:1));p.last_speed_set=0;
      p.robot_real_speed_=name=="high"?1.81:name=="low"?1.79:0.;
      int y=name=="right"?155:145;
      grid->data.assign(180000,0);
      for(int row=name=="blocked"?5:y;row<=(name=="blocked"?295:y);++row)grid->data[row*600+190]=100;
      auto m=frame();if(name=="no_permission")m->behavior_decision.source_trajectory_stamp_ns++;
      p.narrowPassageCallback(m);step(name);
    }
    grid->data.assign(180000,0);
  }

  void narrow(){
    route();
    for(std::string name:{"flag","one","far","opposite","geometry","kinematic","intrusion","entry","active",
                          "speed_up","inside_timeout","fresh","exit_before_end","exit","exit","exit","exit","exit","exit"}){
      auto m=frame();auto &a=m->scene_recognition.narrow_passage_info;
      a.is_narrow_passage=name.find("exit")!=0;a.passable=true;
      a.geometry_passable=name!="geometry";a.kinematic_passable=name!="kinematic";
      a.static_intrusion_blocked=name=="intrusion";a.recommended_speed=name=="speed_up"?0.5:0.1;
      int count=name=="flag"||name=="speed_up"?0:name=="one"?1:81;
      for(int i=0;i<count;i++){
        ld_local_decision_output_msgs::msg::PathPointMsg pt;pt.x=pt.s=i*0.1;
        pt.y=name=="far"?1.1:0.08;pt.yaw=0;
        if(name=="opposite"){pt.x=-pt.x;pt.yaw=M_PI;}
        a.generated_centerline.push_back(pt);
      }
      if(name=="inside_timeout")clock(501);else p.narrowPassageCallback(m);
      if(name=="exit")in->robot_pose.position.x=15;
      step(name);
    }
  }
  void rotated_grid(){
    std::ofstream cells("grid.jsonl");
    auto map=std::make_shared<nav_msgs::msg::OccupancyGrid>();
    map->info.width=5;map->info.height=1;map->info.resolution=1;
    map->info.origin.orientation.z=map->info.origin.orientation.w=std::sqrt(0.5);
    map->data={-1,64,65,99,100};
    for(auto frame:{"base_link","missing"}){
      map->header.frame_id=frame;p.gridmapCallback(map);
      J hits=J::array(),mask=J::array();
      for(int i=0;i<5;++i){
        mask.push_back(p.cv_map_.at<uchar>(0,i));
        geometry_msgs::msg::PoseStamped pose;
        pose.pose.position.x=i+0.5;pose.pose.position.y=0.5;pose.pose.orientation.w=1;
        hits.push_back(p.cv_checkPointObs(pose,0.1,0.1,0.2,0.1));
      }
      cells<<J{{"frame",frame},{"hits",hits},{"pixels",mask}}<<std::endl;
    }
  }
  void from_ld(){
    route();
    std::ifstream ld("ld.jsonl");J row;
    if(!ld)throw std::runtime_error("missing ld.jsonl");
    while(ld>>row){
      std::string name=row.at("name");
      if(name=="far")break;
      t=row.at("ms");clock(0);
      auto m=frame();auto &b=m->behavior_decision;
      b.decision_valid=row.at("valid");b.need_stop=row.at("stop");b.behavior_type=row.at("behavior");
      b.decision_sequence=row.at("seq");b.target_speed=row.at("speed");
      b.allow_obstacle_avoidance=row.at("allow");b.source_trajectory_stamp_ns=row.at("stamp");
      b.decision_reason=row.at("reason");p.narrowPassageCallback(m);step("ld_"+name);
    }
  }
};

int main(int argc,char **argv){
  google::InitGoogleLogging(argv[0]);FLAGS_logtostderr=true;
  rclcpp::init(argc,argv);
  {
    Probe a;a.lifecycle();a.dynamic();a.avoid();a.narrow();a.from_ld();a.rotated_grid();
  }
  rclcpp::shutdown();
}
