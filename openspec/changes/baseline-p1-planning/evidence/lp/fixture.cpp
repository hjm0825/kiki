/* Offline containers only. All included *.inc bodies come from P1 at run time. */
#include <algorithm>
#include <cassert>
#include <cfloat>
#include <cstdint>
#include <deque>
#include <iostream>
#include <iomanip>
#include <memory>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include <local_path_planner/velocity_set.h>
#include <local_path_planner/offset_transition.hpp>
#include <glog/logging.h>
#include "constants.inc"

namespace geometry_msgs::msg {
struct Pose { struct { double x=0, y=0; } position; };
}
using Pose = geometry_msgs::msg::Pose;
struct Header { rclcpp::Time stamp; std::string frame_id; };
struct PoseStamped { Pose pose; };
namespace ld_planning_msgs::msg {
struct ChassisType : CodesChassisType {int type=0;};
struct RunDirectionType : CodesRunDirectionType {int type=0;};
struct TaskType : CodesTaskType {Header header; int command=0;};
struct DestinationInfo : CodesDestinationInfo {Pose position; int command=0;};
struct EStopCommand : CodesEStopCommand {int command=0;};
struct TrajectoryPoint {Header header; Pose pose; float longitudinal_velocity_mps=0;};
struct TrajectoryInfos {
    Header header;
    ChassisType chassis_type;
    RunDirectionType run_direction_type;
    TaskType task_type;
    DestinationInfo destination_info;
    EStopCommand estop_command;
    struct {std::vector<TrajectoryPoint> points;} trajectory;
};
}
namespace ld_control_feedback_msgs::msg {
struct ControlFeedback : CodesControlFeedback {
    using SharedPtr = std::shared_ptr<ControlFeedback>;
    int feedback=0;
};
}
namespace ld_decider_msgs::msg {
struct UserTaskType : CodesUserTaskType {int type=0;};
struct PlanningResult : CodesPlanningResult {
    Header header;
    int result_stage=0,error_code=0,plan_status=0,vehicle_point_index=0,obstacle_index=0;
    bool goal_reached=false,is_bypass=false,compute_result_valid=false,compute_success=false;
    double plan_speed=0,obstacle_distance=0;
    rclcpp::Time compute_stamp;
    uint64_t compute_sequence=0;
    struct {Header header; std::vector<PoseStamped> poses;} local_path;
};
}
namespace ld_local_decision_output_msgs::msg {
struct BehaviorDecisionMsg : CodesBehaviorDecisionMsg {
    bool decision_valid=true, need_stop=false, allow_obstacle_avoidance=true;
    int behavior_type=BEHAVIOR_KEEP;
    uint64_t decision_sequence=2, source_trajectory_stamp_ns=1000000000;
    double target_speed=0.5;
    std::string target_obstacle_id, decision_reason;
};
struct LocalDecisionFrameMsg {BehaviorDecisionMsg behavior_decision;};
struct NarrowPassageInfoMsg {
    bool is_narrow_passage=true, need_stop=false, passable=true, geometry_passable=true,
         kinematic_passable=true, static_intrusion_blocked=false, rolling_safety_valid=false;
    double geometry_failure_x=0,geometry_failure_y=0,kinematic_failure_x=0,kinematic_failure_y=0,
           safe_speed_limit=0,recommended_speed=0;
    std::string narrow_passage_id,narrow_reason;
    std::vector<Pose> generated_centerline;
};
}
using namespace ld_planning_msgs::msg;
using namespace ld_local_decision_output_msgs::msg;
using ld_control_feedback_msgs::msg::ControlFeedback;
using ld_decider_msgs::msg::UserTaskType;
namespace local_path_planner_diagnostics {
void observePublishedTrajectory(int, const TrajectoryInfos&) {}
}
struct Publisher {
    TrajectoryInfos last;
    int count=0;
    void publish(const TrajectoryInfos& msg) {last=msg; ++count;}
};
struct LocalPathPlanner {
    #include "state.inc"
    rclcpp::Node clock;
    rclcpp::Node* node_=&clock;
    int module_diagnostics_=0;
    Publisher recorder;
    Publisher* trajectory_infos_pub_=&recorder;
    std::vector<PoseStamped> global_plan_;
    local_path_planner::VelocitySet global_velocity;
    Pose current_pose_,goal_pose_,decider_target_pose_;
    unsigned int point_index_nearest=0,extended_begin_index_=0;
    static constexpr double kExtendDistance=8.;
    bool has_extended_segment_=false, decider_is_stop_=false, e_stop_=false;
    int direct_=1,chassistype_=20;
    double path_resolution_=0.05,cfg_obs_dist=15,cfg_obs_dist_back=2.5,cfg_max_linear_back=0.2,
           last_speed_set=0, decider_target_speed_=0;
    bool task_cancel_active_=false,task_pause_active_=false,task_cancel_sent_to_control_=false,
         task_canceled_received_=false,control_reached_=false,goal_reached_=false,planning_reached_=false;
    UserTaskType current_user_task_type_;
    std::mutex reached_flags_mutex_,movebase_interface_mutex_,dynamic_decision_mutex_,narrow_mutex_;
    bool dynamic_decision_adapter_enabled_=true,dynamic_decision_follow_speed_required_=true;
    uint64_t dynamic_last_accepted_sequence_=0,dynamic_path_revision_=1,dynamic_last_path_hash_=0;
    double dynamic_decision_message_timeout_=0.5,dynamic_decision_preview_margin_=2.,dynamic_decision_history_distance_=2.;
    DynamicDecisionSnapshot latest_dynamic_decision_;
    std::deque<DynamicTrajectoryRecord> recent_dynamic_trajectories_;
    enum class DynamicDecisionGateState {NORMAL,DISABLED};
    DynamicDecisionGateState dynamic_decision_gate_state_=DynamicDecisionGateState::NORMAL;
    const char* dynamicDecisionGateStateName(DynamicDecisionGateState) {return "fixture";}
    bool has_narrow_frame_=true,narrow_reference_active_=false,narrow_stop_on_timeout_inside_=true,
         narrow_stop_on_invalid_passage_=true,narrow_allow_reverse_=false,narrow_active_range_valid_=false,
         narrow_speed_baseline_valid_=false,narrow_use_recommended_speed_=true,narrow_use_safe_speed_limit_=true;
    double narrow_message_timeout_=0.5;
    size_t narrow_activation_count_=0,narrow_active_begin_index_=0,narrow_active_end_index_=0;
    std::vector<double> narrow_base_prev_vels_,narrow_base_raw_vels_,narrow_base_new_vels_;
    struct NarrowFusionRange {size_t begin,center_end,end;};
    enum class NarrowReferenceState {NORMAL, ACTIVE, HOLD_STOP};
    void setNarrowReferenceState(NarrowReferenceState,const char*) {}
    NarrowPassageInfoMsg latest_narrow_info_;
    rclcpp::Time latest_narrow_stamp_{1,0,0};
    std::string latest_narrow_frame_id_="map";
    local_path_planner::Curve route_velocity_plan_;
    void controlFeedbackCallback(ControlFeedback::SharedPtr);
    void resetDynamicDecisionState(const char*);
    void updateDynamicDecisionCache(const LocalDecisionFrameMsg&);
    DynamicDecisionSnapshot getDynamicDecisionSnapshot(const rclcpp::Time&);
    void computeDynamicDecisionTrajWindow(size_t&,size_t&) const;
    void applyNarrowSpeedLimit(const NarrowPassageInfoMsg&,const NarrowFusionRange&);
    bool updateNarrowPassageReference(const rclcpp::Time&,const Pose&);
    unsigned int findNearestIndexFull(const Pose&) const;
    bool isVehicleOnExtension(const Pose&) const;
    void computeTrajWindow(const Pose&, size_t&,size_t&) const;
    void fillTrajectoryPoints(TrajectoryInfos&,size_t,size_t,bool,bool=true);
    void publishTrajectoryInfos();
    void publishZeroVelocityTrajectory();
    using Result=ld_decider_msgs::msg::PlanningResult;
    Result last_planning_result_;
    struct Recorder {Result last; void publish(const Result& msg){last=msg;}} reports;
    Recorder* planning_result_pub_=&reports;
    bool has_last_planning_result_=false,ctrl_compute_success_snapshot_=false,ctrl_compute_result_valid_=false;
    bool auto_takeover_pending_=false,narrow_adapter_enabled_=true;
    int error_code_=0,ctrl_error_code_snapshot_=0,locate_state_=0,risk_=0;
    uint64_t ctrl_compute_sequence_=0;
    double robot_real_speed_=0,robot_steer_angle_=0;
    struct {double cte=0;} control_log;
    rclcpp::Time ctrl_compute_stamp_;
    rclcpp::Time makeZeroTime(rclcpp::Node*){return {};}
    void publishControlResult(bool);
    void report() {
        int error_code=ctrl_error_code_snapshot_,plan_status=0,vehicle_point_index=point_index_nearest,obstacle_index=-1;
        double plan_speed=1.,obstacle_distance=-1.;
        bool goal_reached=goal_reached_,is_bypass=false;
        const auto& local_plan_path=global_plan_;
        #include "report.inc"
    }
    void finish(bool compute_ok){
        #include "finish.inc"
    }
    NarrowReferenceState narrow_reference_state_=NarrowReferenceState::NORMAL;
    const char* narrowReferenceStateName(NarrowReferenceState) {return "fixture";}
    void guard() {
        struct Decision { Pose robot_pose; } input;
        auto msg=&input;
        #include "guard.inc"
    }
    void task(int code){
        struct Input { UserTaskType user_task_type; } input;
        input.user_task_type.type=code;
        auto msg=&input;
        #include "task.inc"
    }
    void apply(double requested) {
        struct Decision { Pose target_pose; double target_speed; bool is_stop=false; } input;
        input.target_speed=requested;
        auto msg=&input;
        #include "apply.inc"
    }
};
#include "callbacks.inc"
// Only the original timeout, frame, reverse, blocked, empty and single-point
// branches are exercised. Reaching an omitted path is an error, never a pass.
#include "narrow_start.inc"
    if (!narrow.is_narrow_passage) throw std::logic_error("exit not tested");
#include "narrow_block.inc"
    throw std::logic_error("fusion not tested");
}

void expect(const char* key,double actual,double expected){
    std::cout<<std::setprecision(12)<<"{\"name\":\"LP."<<key<<"\",\"actual\":"<<actual
             <<",\"expected\":"<<expected<<",\"passed\":"<<(std::abs(actual-expected)<1e-6?"true":"false")<<"}\n";
}
void send(const char* key,const TrajectoryInfos& t) {
    std::cout<<std::setprecision(10)<<"{\"sample\":\""<<key<<"\",\"task\":"<<t.task_type.command
             <<",\"chassis\":"<<t.chassis_type.type<<",\"direction\":"<<t.run_direction_type.type
             <<",\"destination\":"<<t.destination_info.command<<",\"goal\":"<<t.destination_info.position.position.x
             <<",\"frame\":\""<<t.header.frame_id<<"\",\"estop\":"<<t.estop_command.command<<",\"points\":[";
    bool comma=false;
    for(const auto& p:t.trajectory.points){
        if(comma) std::cout<<",";
        comma=true;
        std::cout<<"["<<p.pose.position.x<<","<<p.longitudinal_velocity_mps<<"]";
    }
    std::cout<<"]}\n";
}
bool allZero(const TrajectoryInfos& t) {
    const auto& pts=t.trajectory.points;
    return !pts.empty() && std::all_of(pts.begin(),pts.end(),[](const auto& p){return p.longitudinal_velocity_mps==0;});
}
int main() {
    using namespace local_path_planner;
    std::vector<double> result;
    expect("offset.valid",connectOffset({0,1,2,3,4},{0,0,0,0,0},0,4,1,result),1);
    expect("offset.midpoint",result.at(2),.5);
    expect("offset.repeated_s",connectOffset({0,1,1},{0,0,0},0,2,1,result),0);
    LocalPathPlanner p;
    auto& v=p.global_velocity;
    auto& c=v.prev_velocity_plan_;
    for(int i=0;i<401;i++){
        c.points.push_back({i*.05,0});
        c.curs.push_back(0);
        c.vels.push_back(2.);
        PoseStamped s;
        s.pose.position.x=i*.05;
        p.global_plan_.push_back(s);
    }
    p.goal_pose_.position.x=20.03;
    v.max_vel_=1.; v.start_vel_distance_=.1; v.goal_vel_=.1;
    v.acceleration_=.25; v.deceleration_decelerate_=.4; v.deceleration_stop_=6;
    v.stop_distance_obstacle_=8;
    v.velocityPlan(c); v.initializeNewVelocity();
    expect("speed.cap",*std::max_element(c.vels.begin(),c.vels.end()),1);
    expect("speed.start",c.vels.front(),.2); expect("speed.end",c.vels.back(),.1);
    p.report();
    expect("result.planning",p.reports.last.result_stage,0);
    expect("result.initial_no_snapshot",p.reports.last.compute_result_valid,0);
    p.finish(true);
    expect("result.control",p.reports.last.result_stage,1);
    expect("result.keep_path",p.reports.last.local_path.poses.size(),401);
    expect("result.sequence",p.reports.last.compute_sequence,1);
    p.report();
    expect("result.previous_success",p.reports.last.compute_success && p.reports.last.compute_result_valid,1);
    auto& t=p.recorder.last;
    send("normal",t);
    expect("normal.length",t.trajectory.points.size(),300);
    expect("normal.positive",t.trajectory.points.front().longitudinal_velocity_mps>0 &&
        t.header.frame_id=="map" && t.task_type.command==0,1);
    p.direct_=2; p.publishTrajectoryInfos(); send("reverse",t);
    expect("reverse.first",t.trajectory.points.front().longitudinal_velocity_mps,-.2);
    p.direct_=1;
    p.finish(false); expect("result.fallback_error",p.reports.last.error_code,100);
    expect("result.failed_zero",allZero(t) && !p.reports.last.compute_success,1);
    p.task(1); p.finish(true); send("pause",t);
    expect("pause.command",t.task_type.command,8); expect("pause.zero",allZero(t),1);
    p.task(0); p.task(2); p.finish(true); send("cancel",t);
    expect("cancel.first",allZero(t) ? t.task_type.command : -1,9);
    p.task(0); p.publishZeroVelocityTrajectory();
    expect("cancel.second",t.task_type.command,0);
    expect("cancel.held",p.task_cancel_active_,1);
    p.task(2); p.publishZeroVelocityTrajectory();
    expect("cancel.repeated_input",t.task_type.command,9);
    auto feedback=std::make_shared<ControlFeedback>();
    feedback->feedback=9; p.controlFeedbackCallback(feedback); expect("cancel.released",p.task_cancel_active_,0);
    feedback->feedback=1; p.controlFeedbackCallback(feedback); expect("rotate.not_arrived",p.goal_reached_,0);
    p.planning_reached_=true; expect("planning.not_arrived",p.goal_reached_,0);
    feedback->feedback=2; p.controlFeedbackCallback(feedback);
    expect("feedback.arrived",p.control_reached_ && p.goal_reached_,1);
    p.control_reached_=p.goal_reached_=p.planning_reached_=false;
    size_t start=0,count=0;
    p.point_index_nearest=40; p.computeDynamicDecisionTrajWindow(start,count);
    expect("preview.start",start,0); expect("preview.length",count,380);
    LocalDecisionFrameMsg frame;
    auto& b=frame.behavior_decision;
    p.recent_dynamic_trajectories_.push_back({1000000000,1,{1,0,0}});
    b.behavior_type=2; b.target_speed=.35;
    p.updateDynamicDecisionCache(frame); p.apply(.7);
    expect("follow.limit",p.decider_target_speed_,.35);
    p.apply(.2); expect("follow.no_raise",p.decider_target_speed_,.2);
    expect("dynamic.age500",p.getDynamicDecisionSnapshot({1,500000000,0}).valid,1);
    expect("dynamic.age501",p.getDynamicDecisionSnapshot({1,501000000,0}).valid,0);
    b.decision_sequence=1; b.target_speed=.1; p.updateDynamicDecisionCache(frame);
    p.apply(.7); expect("dynamic.rollback_keeps_previous",p.decider_target_speed_,.35);
    b.decision_sequence=3; b.target_speed=0; p.updateDynamicDecisionCache(frame); p.apply(.7);
    expect("follow.zero_target",p.decider_target_speed_,0); expect("follow.zero_stop_bit",p.decider_is_stop_,0);
    bool stop=p.decider_is_stop_;
    v.current_vel_=.3;
    v.changeVelocity(40,-1,-1,p.decider_target_speed_,stop);
    p.publishTrajectoryInfos(); send("follow_zero",t);
    expect("follow.zero_target_positive_point",t.trajectory.points.at(1).longitudinal_velocity_mps>0,1);
    b.target_speed=-.1; p.updateDynamicDecisionCache(frame); p.apply(.7);
    expect("follow.invalid_stop",p.decider_is_stop_,1);
    p.publishTrajectoryInfos(); send("stop",t); expect("stop.all_zero",allZero(t),1);
    b.decision_valid=false; p.updateDynamicDecisionCache(frame); p.apply(.7);
    expect("invalid.keep_base",p.decider_target_speed_,.7); expect("invalid.no_stop",p.decider_is_stop_,0);
    b.decision_valid=true; b.need_stop=true; b.source_trajectory_stamp_ns=39;
    p.updateDynamicDecisionCache(frame); p.apply(.7); expect("unknown_stamp.no_stop",p.decider_is_stop_,0);
    b.source_trajectory_stamp_ns=1000000000; ++p.dynamic_path_revision_;
    p.updateDynamicDecisionCache(frame); expect("dynamic.old_revision",p.latest_dynamic_decision_.valid,0);
    p.resetDynamicDecisionState("test"); expect("dynamic.reset_cache",p.recent_dynamic_trajectories_.size(),0);
    expect("speed.bad_index",v.calcInterval(-1,1),0);
    expect("speed.interval",v.calcInterval(40,60),1);
    expect("speed.outside",v.getVelocity(1000),0);
    stop=true;
    v.changeVelocity(40,-1,-1,.7,stop);
    expect("speed.explicit_stop",v.getVelocity(40),0);
    stop=false;
    v.changeVelocity(40,-1,-1,.25,stop);
    expect("speed.follow_positive",v.getVelocity(41),.25);
    v.changeVelocity(40,205,8.25,.5,stop);
    expect("speed.obstacle_hold",stop,1);
    expect("speed.obstacle_end",v.getVelocity(205),0);
    stop=false;
    v.changeVelocity(40,200,7.99,.5,stop);
    expect("speed.near_obstacle",v.getVelocity(40),0);
    stop=false;
    v.changeVelocity(40,-1,-1,.4,stop);
    // At 0.05 m the acceleration envelope is still below the requested 0.4 m/s.
    expect("speed.resume",v.getVelocity(41),std::sqrt(.3*.3 + 2.*.25*.05));
    auto legacy=v;
    legacy.changeVelocity(40,200,8.,stop);
    expect("speed.legacy_hold",stop,1);
    legacy.changeVelocity(40,-1,-1,stop);
    expect("speed.legacy_resume",stop,0);
    legacy.current_vel_=0.6;
    legacy.changeVelocityForDeceleration(.4,40,50);
    expect("speed.legacy_decelerate",legacy.getVelocity(49)<=.5,1);
    auto& narrow=p.latest_narrow_info_;
    auto run=[&](int ms){return p.updateNarrowPassageReference({1,ms*1000000,0},{});};
    expect("narrow.stale_outside",run(501),1);
    p.narrow_reference_active_=true;
    expect("narrow.stale_inside",run(501),0); expect("narrow.empty_centerline",run(500),1);
    narrow.static_intrusion_blocked=true; expect("narrow.intrusion",run(10),0);
    p.guard(); p.finish(true); send("blocked",t);
    expect("narrow.intrusion_zero",allZero(t) && p.decider_is_stop_,1);
    p.decider_is_stop_=false; p.latest_narrow_stamp_={0,499000000,0};
    p.guard(); p.finish(true); send("timeout",t);
    expect("narrow.timeout_zero",allZero(t) && p.decider_is_stop_,1);
    p.decider_is_stop_=false; p.latest_narrow_stamp_={1,0,0};
    narrow.static_intrusion_blocked=false; narrow.geometry_passable=false;
    p.guard(); p.finish(true);
    expect("narrow.geometry_zero",allZero(t) && p.decider_is_stop_,1);
    p.decider_is_stop_=false; narrow.geometry_passable=true; narrow.kinematic_passable=false;
    p.guard(); p.finish(true);
    expect("narrow.kinematic_zero",allZero(t) && p.decider_is_stop_,1);
    p.decider_is_stop_=false;
    narrow.kinematic_passable=true; narrow.generated_centerline.push_back({}); expect("narrow.one_point",run(10),0);
    narrow.recommended_speed=.4; narrow.rolling_safety_valid=true; narrow.safe_speed_limit=.2;
    p.applyNarrowSpeedLimit(narrow,{90,95,110}); expect("narrow.speed",c.vels.at(100),.2);
    narrow.recommended_speed=0; narrow.rolling_safety_valid=false;
    p.applyNarrowSpeedLimit(narrow,{90,95,110}); expect("narrow.release",c.vels.at(100),1);
    p.has_extended_segment_=true; p.extended_begin_index_=401; p.point_index_nearest=400;
    for(int i=1;i<=160;++i){PoseStamped s; s.pose.position.x=20.03+i*.05; p.global_plan_.push_back(s);}
    p.current_pose_.position.x=20.13; expect("extension.hysteresis",p.isVehicleOnExtension(p.current_pose_),0);
    p.current_pose_.position.x=20.18; expect("extension.active",p.isVehicleOnExtension(p.current_pose_),1);
    p.publishTrajectoryInfos(); send("extension",t);
    expect("extension.length",t.trajectory.points.size(),161);
    expect("extension.zero",allZero(t),1);
}
