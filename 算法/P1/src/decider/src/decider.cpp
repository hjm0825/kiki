#include "decider.h"

namespace decider{

    SceneDecider::SceneDecider(){
        decision_manager_ = std::unique_ptr<DecisionManager>(new DecisionManager(decider_param_));
    }

    SceneDecider::~SceneDecider(){
        decision_manager_.reset();
        decision_manager_ = nullptr;
    }

    void SceneDecider::SetDeciderParam(DeciderParam decider_param){
	decider_param_ = decider_param;
	decision_manager_->UpdateParam(decider_param_);
    }

    void SceneDecider::SetCurrentPose(geometry_msgs::msg::Pose vehicle_pose){
        vehicle_state_.vehicle_pose = vehicle_pose;
    }

    void SceneDecider::SetGlobalPath(sta_nav_msgs::msg::RoutePath global_path){
        environment_data_.routing_path.global_path = global_path;
    }

    void SceneDecider::SetCurrentCurveId(int current_curve_id){
        environment_data_.routing_path.current_curve_id = current_curve_id;
    }

    void SceneDecider::SetLocalPlanPath(std::vector<geometry_msgs::msg::PoseStamped> local_plan_path){
        environment_data_.local_plan_path = local_plan_path;
    }

    void SceneDecider::SetLocalPlanObstacleInfo(bool is_bypass_status, int vehicle_point_index,int obstacle_index,double nearest_obs_dis){
        environment_data_.is_bypass_obstacle = is_bypass_status;
        environment_data_.vehicle_point_index = vehicle_point_index;
        environment_data_.obstacle_index = obstacle_index;
        environment_data_.nearest_obstacle_dis = nearest_obs_dis;
    }

    void SceneDecider::SetLocalPlanStatus(int plan_status,double plan_speed){
        environment_data_.plan_status = plan_status;
        environment_data_.plan_speed = plan_speed;
    }

    void SceneDecider::SetByPassPath(bool is_planning_success,sta_nav_msgs::msg::Curve local_bypass_path){
        environment_data_.local_bypass_path.is_planning_success = is_planning_success;
        environment_data_.local_bypass_path.local_bypass_path = local_bypass_path;
    }

    void SceneDecider::SetAvoidancePoint(bool has_avoid_point, geometry_msgs::msg::Point avoid_point){
        environment_data_.is_avoid_status = has_avoid_point;
        environment_data_.local_avoid_info.avoid_point = avoid_point;
    }

    void SceneDecider::SetIntersectionStatus(bool is_intersection){
        environment_data_.is_intersection = is_intersection; 
    }
 
    void SceneDecider::SetNarrowStatus(bool is_narrow_channel){
        environment_data_.is_narrow_channel = is_narrow_channel;
    }

    void SceneDecider::SetPlatformStatus(bool is_platform_scene){
        environment_data_.is_platform_scene = is_platform_scene;
    }

    void SceneDecider::SetStaticObsDistance(double static_obs_distance){
        environment_data_.static_obs_distance = static_obs_distance;
    }

    DecisionOutput SceneDecider::SceneDeciderProcess(){
        DecisionOutput decision_output = DecisionOutput();
        decision_manager_->MakeDecision(vehicle_state_,environment_data_,decision_output);
        current_scene_type_ = decision_output.current_scene_type;
        return decision_output;
    }
}//namespace decider
