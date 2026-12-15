// 复用节点参数、八路输入回调与真实定时器函数。以确定性的动态快照替换 DDS 感知和预览传输。
#define main unused_local_decision_main
#include "local_decision_node.cpp"
#undef main
#include "common.hpp"
using namespace local_decision;
using namespace ld_local_decision_output_msgs::msg;

struct History: google::LogSink {
  std::string detail;
  void send(google::LogSeverity, const char*, const char*, int, const struct ::tm*,
            const char* data, size_t n) override {
    std::string s(data,n);
    if(s.find("history_reused=")!=std::string::npos ||
       s.find("history_fallback=")!=std::string::npos) detail+=s+" ";
  }
};

int main(int argc, char** argv) {
  google::InitGoogleLogging(argv[0]);
  FLAGS_logtostderr=true;
  rclcpp::init(argc, argv);
  History history;
  google::AddLogSink(&history);
  auto node=std::make_shared<LocalDecisionNode>();
  auto &n=*node;
  if (n.force_all_scenes_ || !n.authoritative_obstacle_behavior_ ||
      !n.dynamic_decision_config_.enabled || !n.require_obstacle_map_) throw std::runtime_error("config");
  auto fs=receiver(n,n.decision_frame_pub_);
  auto ss=receiver(n,n.scene_status_pub_);
  auto ds=receiver(n,n.debug_output_pub_);
  std::ofstream log("ld.jsonl");
  int64_t t=100000;
  DynamicDecisionRawInput raw;
  dynamic_decision::DynamicDecisionOutput result;
  dynamic_decision::DynamicDecisionTrace tr;
  bool called=false;
  std::string err;
  n.engine_->SetDynamicEvaluator([&](uint64_t seq,auto* output,auto* error){
    called=true;
    BehaviorDecision candidate;
    bool ok=n.GetDynamicDecisionAdapter().interface().Run(
        raw,seq,&candidate,output,error,nullptr,{},nullptr,&tr);
    result=*output;
    err=*error;
    return ok;
  });
  auto step=[&](std::string name,int omit=-1,int age=0,double x=0,double y=0,double wall=0){
    t+=100;
    auto vehicle=std::make_shared<VehicleStateMsg>();
    vehicle->vehicle_width=1.5; vehicle->vehicle_length=2.4;
    vehicle->vehicle_front_overhang=vehicle->vehicle_rear_overhang=0.3;
    vehicle->x=x; vehicle->y=y; vehicle->velocity=1; vehicle->gear=int(GearType::DRIVE);
    auto path=std::make_shared<GlobalPathMsg>();
    path->global_path_id="base"; path->path_valid=name!="bad_path";
    path->total_length=40; path->remaining_length=40-x;
    for(int i=0;i<=400;i++){
      PathPointMsg p; p.s=p.x=i*0.1; p.y=y; path->global_path_points.push_back(p);
    }
    auto width=std::make_shared<RoadWidthContextMsg>();
    width->road_width_valid=true; width->available_drivable_width=6;
    width->left_available_width=width->right_available_width=3;
    auto env=std::make_shared<EnvironmentContextMsg>();
    env->environment_valid=true; env->severe_weather=name=="severe";
    auto map=std::make_shared<ObstacleMapContextMsg>();
    map->obstacle_map_valid=name!="bad_map";
    map->width=500;map->height=100;map->origin.x=map->origin.y=-5;map->resolution=0.1;
    if(wall>0) for(int i=0;i<=60;i++) for(int sign:{-1,1}){
      ObstacleMapCellMsg p; p.has_world_position=p.occupied=true;
      p.x=10+i*0.1;p.y=y+sign*wall;p.occupancy_probability=1;
      map->occupied_cells.push_back(p);
    }
    auto obs=std::make_shared<ObstacleInfoArrayMsg>();
    if(name=="moving") {
      ObstacleInfoMsg o;o.obstacle_id="dynamic";o.is_dynamic=true;
      o.obstacle_velocity=0.4;o.obstacle_pose.x=12;o.obstacle_pose.y=y;
      obs->obstacles.push_back(o);
      ObstacleMapCellMsg c;c.x=12;c.y=y;c.dynamic=c.occupied=c.has_world_position=true;
      c.occupancy_probability=1;map->occupied_cells.push_back(c);
    }
    bool *got[]={&n.has_vehicle_state_,&n.has_global_path_,&n.has_road_width_context_,
      &n.has_map_element_context_,&n.has_environment_context_,&n.has_obstacle_map_context_,
      &n.has_obstacles_,&n.has_planner_status_};
    auto ingest=[&](int stream,auto method,auto data){
      *got[stream]=false;
      if(stream==omit && !age)return;
      set_clock(n,t-(stream==omit?age:0));
      (n.*method)(data);
    };
    ingest(0,&LocalDecisionNode::OnVehicleState,vehicle);
    ingest(1,&LocalDecisionNode::OnGlobalPath,path);
    ingest(2,&LocalDecisionNode::OnRoadWidthContext,width);
    ingest(3,&LocalDecisionNode::OnMapElementContext,std::make_shared<MapElementContextMsg>());
    ingest(4,&LocalDecisionNode::OnEnvironmentContext,env);
    ingest(5,&LocalDecisionNode::OnObstacleMapContext,map);
    ingest(6,&LocalDecisionNode::OnObstacles,obs);
    ingest(7,&LocalDecisionNode::OnLocalPlannerStatus,std::make_shared<LocalPlannerStatusMsg>());
    set_clock(n,t);
    n.map_scene_stamp_=n.map_scene_received_at_=n.now();
    n.has_map_scene_=name!="skip";n.map_scene_narrow_=false;
    raw={}; raw.vehicle_state=n.latest_vehicle_state_;
    raw.vehicle_state_fresh=raw.trajectory.fresh=true;raw.perception.fresh=name!="stale_perception";
    raw.trajectory.run_direction=dynamic_decision::RunDirection::FORWARD;
    raw.trajectory.stamp_ns=raw.perception.stamp_ns=n.now().nanoseconds();
    for(int i=-2;i<=(name=="short_window"?4:35);++i) raw.trajectory.points.push_back({x+i,y,1});
    auto object=[&](std::string id,double ox,double oy,double vx,double vy,int count){
      DynamicDecisionObjectInput o;o.id=id;o.x=ox;o.y=oy;o.length=2;o.width=1;
      for(int i=0;i<count;++i)o.predicted_trajectory.push_back({ox+0.1*i*vx,oy+0.1*i*vy});
      raw.perception.objects.push_back(o);
    };
    if(name=="static"||name=="multi")object("static",8,0,0,0,15);
    if(name=="empty_prediction")object("empty",3,0,0,0,0);
    if(name=="lead"||name=="multi")object("lead",3,0,0.5,0,20);
    if(name=="merge")object("merge",3,-3,0.3,0.7,20);
    if(name=="cross"||name=="multi")object("cross",4,-3,0,1,20);
    if(name=="late"||name=="short_window")object("late",9,-9,0,1,20);
    if(name=="beyond")object("beyond",15,-15,0,1,180);
    history.detail.clear();called=false;err.clear();tr={};result={};
    n.OnTimer();
    LocalDecisionFrameMsg f;LocalSceneStatusMsg s;LocalDecisionDebugOutputMsg d;
    if(!poll_msg(fs,f)||!poll_msg(ss,s)||!poll_msg(ds,d))throw std::runtime_error("missing LD outputs");
    auto &b=f.behavior_decision;
    if(d.behavior_decision!=b || d.scene_status!=s)throw std::runtime_error("LD debug mismatch");
    auto &a=f.scene_recognition.narrow_passage_info;
    J center=J::array();
    for(auto &p:a.generated_centerline)
      center.push_back({std::lround(1000*p.x),std::lround(1000*p.y)});
    log<<J{{"name",name},{"ms",t},{"stream",omit},{"age_ms",age},{"match",f.local_route_context.path_match_valid},
      {"scene",f.scene_recognition.primary_scene},{"secondary",f.scene_recognition.secondary_scenes},
      {"rule",d.raw_behavior_decision.behavior_type},{"called",called},{"error",err},{"target",result.target_id},
      {"action",int(result.action)},{"tau",result.tau},{"gap",result.gap},{"tail", {result.prediction_tail_fit_valid,result.prediction_tail_vx,result.prediction_tail_vy}},
      {"window",{tr.configured_horizon,tr.effective_last_sample_time,tr.sample_count}},
      {"valid",b.decision_valid},{"stop",b.need_stop},{"seq",b.decision_sequence},{"stamp",b.source_trajectory_stamp_ns},
      {"behavior",b.behavior_type},{"speed",b.target_speed},{"allow",b.allow_obstacle_avoidance},
      {"reason",b.decision_reason},{"limit",f.planner_constraint.max_speed},
      {"recovery",s.recovery_required},{"failure",s.failure_code},{"narrow",a.is_narrow_passage},
      {"passable",a.passable},{"obstacles",d.input_obstacles.size()},{"geometry",a.geometry_passable},{"kinematic",a.kinematic_passable},
      {"blocked",a.static_intrusion_blocked},{"dynamic",a.dynamic_conflict},{"entry",a.entry_path_ready},
      {"distance",a.entry_distance},{"history",history.detail},{"center_mm",center}}<<std::endl;
  };
  for(int i=0;i<8;i++)for(int age:{0,2100,-100})step(age==0?"missing":age<0?"rollback":"old",i,age);
  for(int age:{499,500,501})step("grid",5,age);
  for(auto name:{"bad_map","bad_path","skip","stale_perception","clear","clear","clear","severe","static","clear","clear","clear",
                 "lead","merge","cross","multi","clear","clear","clear","empty_prediction","late","short_window","beyond"})step(name);
  for(int i=0;i<5;i++)step("far",-1,0,2,0,1.2);
  step("drop",-1,0,2);
  for(int i=0;i<4;i++)step("near",-1,0,9,0,1.2);
  step("moving",-1,0,9,0,1.2);
  for(int i=0;i<5;i++)step("same_id",-1,0,9,2,1.2);
  for(int i=0;i<5;i++)step("blocked",-1,0,9,2,0.55);
  for(int i=0;i<8;i++)step("exit",-1,0,20,2);
  google::RemoveLogSink(&history);
  rclcpp::shutdown();
}
