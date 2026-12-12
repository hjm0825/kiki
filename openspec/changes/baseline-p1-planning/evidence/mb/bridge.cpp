#include <geo_lib/geo_ulti.h>
#include <iomanip>
#include <thread>
#include "constants.inc"
#define RCLCPP_ERROR(...)
#define observe_stage(...) ((void)0)
namespace et7_diagnostics {struct Work{};}
namespace mb_diag {constexpr double local_seconds=0; void phase(...){}}
#include <gtest/gtest.h>
#include <fstream>
#include <atomic>
#include <condition_variable>
#include "decider.h"
#include "ld_local_decision_output_msgs/msg/local_planner_status_msg.hpp"
#include "ld_local_decision_output_msgs/msg/road_width_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/map_element_context_msg.hpp"
#include "ld_local_decision_output_msgs/msg/global_path_msg.hpp"
#include "ld_local_decision_output_msgs/msg/obstacle_map_context_msg.hpp"
#define RCLCPP_WARN(...)
#define RCLCPP_INFO(...)
using namespace ld_local_decision_output_msgs::msg;
using namespace ld_decider_msgs::msg;
using namespace geometry_msgs::msg;
using sta_nav_msgs::msg::RoutePath;
using nav_msgs::msg::OccupancyGrid;
namespace tf2 {using TransformException=std::runtime_error;}
namespace rclcpp {using Time=builtin_interfaces::msg::Time;}
double getYawFromQuaternion(const Quaternion &q){return 2*std::atan2(q.z,q.w);} // planar fixtures only
struct Buffer {
  struct Response {struct {Point translation; Quaternion rotation;} transform;};
  bool missing=true;
  Response lookupTransform(std::string,std::string,rclcpp::Time) {
    if(missing) throw tf2::TransformException("offline");
    Response r; r.transform.translation.x=5; return r;
  }
};
template<class T> struct Sink {T item; void publish(const T& value){item=value;}};
namespace geometry_msgs::msg {struct PointStamped {std_msgs::msg::Header header; Point point;};}
namespace std_msgs::msg {struct String {std::string data;};}
namespace move_base_diagnostics {struct PlanningInputEvidence {
  std_msgs::msg::Header header,path_header; uint64_t compute_sequence; int result_stage; bool captured;
};}
struct MoveBase {
  std::vector<Point> stop_points_,wait_points_;
  std::vector<PointStamped> locate_points_,cross_check_points_;
  std::vector<std::vector<Geolib::Point>> cross_check_area_,no_cross_check_area_,locate_area_;
  std::vector<bool> cross_check_visit_;
  int cross_point_index_=0,ori_route_index_=0,ori_curve_index_=0,control_mode_=1;
  double path_ignore_dis_=1;
  bool need_locate_stop_=true,traffic_run_=false,locate_run_=false,cross_run_=false,locate_reached_=false;
  Sink<std_msgs::msg::String> change;
  Sink<std_msgs::msg::String>* locate_change_pub_=&change;
  RoutePath ori_route_,global_route_,sent;
  void publish_global_path(const RoutePath &r){sent=r;}
  bool create_curve_path(sta_nav_msgs::msg::Curve&,et7_diagnostics::Work*){return true;}
  bool reconfigure_path(RoutePath&,et7_diagnostics::Work*);
  bool reconfigure_traffic(RoutePath&);
  bool reconfigure_cross_check(RoutePath&);
  bool reconfigure_change_locate(RoutePath&);
  bool reconfigure_wait(RoutePath&);
  std::atomic<int> currentcurve_{0},lastcurve_{-1};
  struct MoveBaseAction {struct Result {bool finsh=false;};};
  struct Handle {bool done=false; void succeed(std::shared_ptr<MoveBaseAction::Result> r){done=r->finsh;}} handle;
  enum class ErrorCode {ERROR_PLANNING_TIMEOUT=9,ERROR_ACTION_OVER=999};
  struct {RoutePath global_path; PoseStamped robot_pose; Pose local_goal; int curvenum=2;
    bool setcontrolplan=false,setlimitok=false,compute_velocity_command=false;
    Handle *goal_handle; ErrorCode error_code{};} ctx;
  struct {bool is_narrow_channel=false,has_curve=false;sta_nav_msgs::msg::Curve curve;} planning_input;
  struct Watch {template<class F>void observe(F f){f();}} diagnostic_work;
  struct Compute {std_msgs::msg::Header header;} compute_time_;
  Sink<Compute> timer; Sink<Compute>* compute_time_pub_=&timer;
  std::string reason,code;
  void finish_cycle(std::string,std::string r,std::string,std::string c,std::string,bool,std::string){reason=r;code=c;}
  void send_action_result(bool){}
  void reset_state(){}
  bool goal_reach=false;
  int seen_stage=-1,seen_length=-1,seen_seq=-1;
  void input(){
#include "input.inc"
  }
  void cycle(PlanningResult::SharedPtr between={}){
    ctx.goal_handle=&handle;
#include "wait.inc"
    if(between) planning_result_callback(between);
#include "consume.inc"
    seen_stage=diagnostic_planning_input.result_stage; seen_length=local_plan_path.size();
    seen_seq=diagnostic_planning_input.compute_sequence;
  }
  std::mutex planning_mutex_,decider_mutex_,ld_mutex_;
  std::condition_variable planning_cv_;
  PlanningResult latest_planning_result_;
  bool planning_result_ready_=false,local_decision_bridge_enabled_=true;
  std::atomic<bool> ld_result_ready_{true};
  std::atomic<uint64_t> ld_decision_sequence_{0};
  std::atomic<double> robot_raw_speed_{0};
  std::string global_frame_="map";
  decider::SceneDecider g_scene_decider;
  std::vector<std::vector<Point>> junction_check_area_;
  struct {struct {int primary_scene=2;} scene_recognition;
          struct {double target_speed=.125; bool need_stop=false;} behavior_decision;} latest_ld_frame_;
  std::unique_ptr<Buffer> tf_buffer_=std::make_unique<Buffer>();
  std::unique_ptr<Sink<ObstacleMapContextMsg>> ld_obstacle_map_pub_=std::make_unique<Sink<ObstacleMapContextMsg>>();
  std::unique_ptr<Sink<DeciderOutput>> decider_output_pub_=std::make_unique<Sink<DeciderOutput>>();
  rclcpp::Time now(){return {};}
  void planning_result_callback(const PlanningResult::SharedPtr);
  LocalPlannerStatusMsg convert_to_planner_status_msg();
  GlobalPathMsg convert_to_global_path_msg(const RoutePath&);
  RoadWidthContextMsg convert_to_road_width_msg(const RoutePath&,int,const Pose&);
  MapElementContextMsg convert_to_map_element_msg(const RoutePath&,int);
  void ld_obstacle_map_cb(const OccupancyGrid::SharedPtr);
  void send(DecisionOutput decision_output, Pose pose) {
    struct {PoseStamped robot_pose;} ctx;
    ctx.robot_pose.pose=pose;
#include "output.inc"
  }
};
#include "methods.inc"
static std::ofstream record("observations.csv");
TEST(Offline, Handlers) {
  record<<"flags,dynamic_m,static_m,points,status,scene,x,y,speed,brake,ld_scene,ld_need_stop,out_x,out_y,out_speed,out_stop\n";
  auto sample=[](int flags,double dist,double fixed,int n,int status,int scene,double x,double y,double speed,bool brake) {
    SCOPED_TRACE(::testing::Message()<<flags<<","<<dist<<","<<fixed<<","<<n);
    MoveBase mb;
    auto &d=mb.g_scene_decider;
    d.SetDeciderParam(DeciderParam{});
    Pose car; car.position={4,2,0};
    RoutePath r; r.curves.resize(1); auto &c=r.curves[0]; c.resolution=1;
    std::vector<PoseStamped> path(n);
    for(int i=0;i<n;++i){path[i].pose.position={4.+i,2,0}; c.points.push_back(path[i].pose.position); c.vels.push_back(.875);}
    d.SetGlobalPath(r); d.SetCurrentCurveId(0); d.SetCurrentPose(car);
    d.SetLocalPlanPath(path); d.SetLocalPlanStatus(status,.8);
    d.SetLocalPlanObstacleInfo(flags&1,0,1,dist);
    d.SetIntersectionStatus(flags&2); d.SetNarrowStatus(flags&4); d.SetPlatformStatus(flags&8);
    d.SetStaticObsDistance(fixed);
    auto o=d.SceneDeciderProcess();
    EXPECT_EQ(int(o.current_scene_type),scene);
    EXPECT_DOUBLE_EQ(o.target_speed,speed); EXPECT_EQ(o.emergency_brake,brake);
    EXPECT_DOUBLE_EQ(o.target_point_x,x); EXPECT_DOUBLE_EQ(o.target_point_y,y);
    for(int ld:{0,2}){
      mb.latest_ld_frame_.scene_recognition.primary_scene=ld;
      mb.latest_ld_frame_.behavior_decision.need_stop=!brake;
      mb.send(o,car); auto v=mb.decider_output_pub_->item;
      EXPECT_DOUBLE_EQ(v.target_speed,ld==2?.125:speed); EXPECT_EQ(v.is_stop,brake);
      EXPECT_DOUBLE_EQ(v.target_pose.position.x,x); EXPECT_DOUBLE_EQ(v.target_pose.position.y,y);
      record<<flags<<','<<dist<<','<<fixed<<','<<n<<','<<status<<','<<int(o.current_scene_type)<<','
            <<o.target_point_x<<','<<o.target_point_y<<','<<o.target_speed<<','<<o.emergency_brake<<','
            <<ld<<','<<!brake<<','<<v.target_pose.position.x<<','<<v.target_pose.position.y<<','<<v.target_speed<<','<<v.is_stop<<'\n';
    }
  };
  for(int f=0;f<16;++f){
    int scene=f&1?1:f&2?2:f&4?3:f&8?4:0;
    sample(f,0,.35,16,0,scene,scene==1?4:14,2,scene==1||scene==2?.5:.875,false);
  }
  for(int f:{4,8}) for(double s:{.05,.349,.351,.5,1.,1.1})
    sample(f,-1,s,16,0,f==4?3:4,s>1?14:0,s>1?2:0,s==.05?0:s<.35?.1:s<=.5?.3:s<=1?.5:.875,false);
  for(double dist:{.999,1.}) sample(0,dist,.35,16,0,0,4,2,0,true);
  sample(0,1.001,.35,16,0,0,0,0,.875,false);
  sample(2,1,.35,16,0,2,4,2,.5,true);
  sample(0,-1,.35,2,0,0,5,2,0,false);
  sample(1,-1,.35,2,1,1,5,2,0,false);
  sample(1,1.001,.35,16,0,1,5,2,.5,false);
  for(int f:{0,1,2,4,8}) sample(f,-1,.35,0,0,f==8?4:f==4?3:f,4,2,0,true);
}
TEST(Offline, ArrivalAndStatus){
  MoveBase b;
  auto p=std::make_shared<PlanningResult>();
  for(int first:{0,1}) {
    for(int stage:{first,1-first}) {
      p->result_stage=stage; p->compute_sequence=8-stage; p->goal_reached=stage; p->header.stamp.sec=8-stage;
      p->local_path.poses.resize(stage?0:3);
      b.planning_result_ready_=false; b.planning_result_callback(p);
      std::lock_guard<std::mutex> lock(b.planning_mutex_);
      EXPECT_TRUE(b.planning_result_ready_); EXPECT_EQ(b.latest_planning_result_.result_stage,stage);
      EXPECT_EQ(b.latest_planning_result_.compute_sequence,8-stage);
      EXPECT_EQ(b.latest_planning_result_.local_path.poses.size(),stage?0:3);
      EXPECT_EQ(b.latest_planning_result_.goal_reached,bool(stage));
    }
  }
  int seq=0;
  for(int ps:{-1,0,1,2,3}) for(int error:{0,1,3,4,14,18,100}){
    p->plan_status=ps; p->error_code=error; b.planning_result_callback(p);
    auto msg=b.convert_to_planner_status_msg();
    EXPECT_EQ(msg.decision_sequence,seq++); EXPECT_EQ(msg.planner_status,ps<=0?0:ps==1?1:2);
    EXPECT_EQ(msg.failure_code,error==1); EXPECT_EQ(msg.planning_completed,ps>0);
    EXPECT_EQ(msg.trajectory_safe,error==0);
  }
}
TEST(Offline, WidthAndMap){
  MoveBase b;
  Pose car; car.position.x=1;
  RoutePath r;
  auto sample=[&](double width){
    auto m=b.convert_to_map_element_msg(r,0); auto w=b.convert_to_road_width_msg(r,0,car);
    EXPECT_EQ(m.map_element_valid,width>0); EXPECT_EQ(w.road_width_valid,width>0);
    EXPECT_EQ(m.map_element_failure_reason.empty(),width>0); EXPECT_EQ(w.failure_reason.empty(),width>0);
    if(width>0){ EXPECT_DOUBLE_EQ(w.matched_road_width,width); EXPECT_DOUBLE_EQ(w.matched_s,1);}
  };
  sample(0); r.curves.resize(1); sample(0);
  auto &c=r.curves[0]; c.points={{0,0,0},{1,0,0},{1,0,0},{2,0,0}};
  c.limit.maxspeed=1; b.junction_check_area_={c.points}; sample(7);
  c.llanenum=c.rlanenum={0,0,0,0}; sample(0);
  EXPECT_TRUE(b.convert_to_global_path_msg(r).path_valid);
  c.llanenum={1,1,1,1}; sample(3.5);
  c.lanewidth={4,4,2,4}; sample(2);
  c.rlanenum={1,1,1,1}; sample(4);
  auto m=b.convert_to_map_element_msg(r,0); EXPECT_EQ(m.intersections.size(),1u);
  EXPECT_EQ(m.speed_limits.size(),1u); EXPECT_DOUBLE_EQ(b.convert_to_global_path_msg(r).total_length,2);
  c.lanewidth.pop_back(); sample(0);
  c.lanewidth={4,4,0,4}; sample(0);
  c.lanewidth.clear(); c.llanenum.resize(2); sample(0);
}
TEST(Offline, Grid){
  MoveBase b; auto p=std::make_shared<OccupancyGrid>(); auto &o=b.ld_obstacle_map_pub_->item;
  p->info.width=5; p->info.height=1; p->info.resolution=1;
  p->header.frame_id="map"; p->data={-1,64,65,99,100};
  p->info.origin.orientation={0,0,std::sqrt(.5),std::sqrt(.5)};
  b.ld_obstacle_map_cb(p); EXPECT_FALSE(o.obstacle_map_valid);
  p->header.stamp.sec=10; b.ld_obstacle_map_cb(p);
  ASSERT_EQ(o.occupied_cells.size(),3u);
  for(int i=0;i<3;++i){EXPECT_NEAR(o.occupied_cells[i].x,-.5,1e-8); EXPECT_NEAR(o.occupied_cells[i].y,2.5+i,1e-8);}
  p->header.frame_id="odom"; b.ld_obstacle_map_cb(p);
  EXPECT_FALSE(o.obstacle_map_valid); EXPECT_TRUE(o.occupied_cells.empty());
  b.tf_buffer_->missing=false; b.ld_obstacle_map_cb(p);
  ASSERT_TRUE(o.obstacle_map_valid); ASSERT_EQ(o.occupied_cells.size(),3u);
  EXPECT_NEAR(o.occupied_cells.front().x,4.5,1e-8);
  p->data.pop_back(); b.ld_obstacle_map_cb(p); EXPECT_FALSE(o.obstacle_map_valid);
}
TEST(Offline, Cycle){
  auto plan=std::make_shared<PlanningResult>(); plan->header.stamp.sec=8;
  plan->result_stage=0; plan->compute_sequence=8; plan->local_path.poses.resize(3);
  auto old=std::make_shared<PlanningResult>(); old->header.stamp.sec=7;
  old->result_stage=1; old->compute_sequence=7; old->goal_reached=true;
  MoveBase b;
  b.ctx.global_path.curves.resize(2);
  for(auto &c:b.ctx.global_path.curves)c.points.resize(6);
  b.input(); EXPECT_TRUE(b.planning_input.has_curve); EXPECT_TRUE(b.planning_input.is_narrow_channel);
  b.planning_result_callback(plan); b.cycle(old);
  EXPECT_FALSE(b.goal_reach); EXPECT_EQ(b.seen_stage,1); EXPECT_EQ(b.seen_seq,7); EXPECT_EQ(b.seen_length,0);
  b.input(); EXPECT_FALSE(b.planning_input.has_curve);
  auto start=std::chrono::steady_clock::now(); b.cycle();
  auto ms=std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now()-start).count();
  std::cout<<"timeout_ms="<<ms<<std::endl;
  EXPECT_GE(ms,499); EXPECT_EQ(b.code,"9"); EXPECT_EQ(b.reason,"DEPENDENCY_TIMEOUT");
  EXPECT_EQ(int(b.ctx.error_code),9); EXPECT_FALSE(b.goal_reach);
  b.input();
  std::thread late([&]{std::this_thread::sleep_for(std::chrono::milliseconds(25)); b.planning_result_callback(plan);});
  b.cycle(); late.join(); EXPECT_EQ(b.seen_seq,8); EXPECT_EQ(b.seen_length,3);
  b.input(); b.planning_result_callback(old); b.cycle();
  EXPECT_EQ(b.currentcurve_,1); EXPECT_TRUE(b.ctx.setcontrolplan);
  b.input(); EXPECT_TRUE(b.planning_input.has_curve);
  b.ctx.global_path.curves[1].points.resize(4);
  b.planning_result_callback(plan); b.cycle(); EXPECT_TRUE(b.handle.done);
}
TEST(Offline, Segments){
  for(int k=0;k<7;k++){
    MoveBase b; RoutePath r; r.curves.resize(2);
    const double yaw=k==1?.301:.299;
    for(int j=0;j<2;j++){
      auto &c=r.curves[j]; c.limit.direct=1+(k==2 && j); c.limit.maxspeed=1+j;
      c.limit.lanewidth=4-j; c.limit.left_lanenum=1;
      for(int i=0;i<8;i++){
        c.points.push_back({double(i+8*j),0,0}); c.curs.push_back(.01);
        c.orientations.push_back({0,0,std::sin(j*yaw/2),std::cos(j*yaw/2)});
      }
    }
    std::vector<Geolib::Point> area={{3.5,-1},{6.5,-1},{6.5,1},{3.5,1},{3.5,-1}};
    if(k==3)b.stop_points_={{4,0,0}};
    if(k==4)b.wait_points_={{4,0,0}};
    if(k==5)b.locate_area_={area};
    if(k==6)b.cross_check_area_={area};
    ASSERT_TRUE(b.reconfigure_path(r,nullptr));
    EXPECT_EQ(b.ori_route_.curves.size(),2u); EXPECT_EQ(b.sent.curves.size(),k==1||k==2?2:1);
    EXPECT_EQ(b.global_route_.curves.size(),k==0?1:k==5?3:2);
    size_t total=0;
    for(auto &c:r.curves){
      size_t n=c.points.size(); total+=n;
      EXPECT_EQ(n,c.curs.size()); EXPECT_EQ(n,c.orientations.size()); EXPECT_EQ(n,c.vels.size());
      EXPECT_EQ(n,c.llanenum.size()); EXPECT_EQ(n,c.rlanenum.size()); EXPECT_EQ(n,c.lanewidth.size());
    }
    EXPECT_EQ(total,k<3?16u:k==5?14u:15u);
    for(auto &c:r.curves) for(auto &pt:c.points){
      if(k>=3) EXPECT_NE(pt.x,4);
      if(k==5) EXPECT_NE(pt.x,7);
    }
    if(k==0){EXPECT_EQ(r.curves.front().limit.maxspeed,1); EXPECT_EQ(r.curves.front().vels.back(),2);}
    if(k>=3)EXPECT_EQ(r.curves.front().points.size(),4u);
  }
}
TEST(Offline, Yaw){
  EXPECT_TRUE(checkYaw(-.01,.01,.03)); EXPECT_FALSE(checkYaw(0,.125,.125));
  EXPECT_EQ(normalizeAngle(NAN),0);
}
