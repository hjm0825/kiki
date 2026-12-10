
#include "general_scene_handler.h"

bool GeneralSceneHandler::match(const VehicleState& state, const EnvironmentData& env) const  {
        return !env.is_bypass_obstacle && !env.is_intersection && !env.is_narrow_channel && !env.is_platform_scene;
}
    
void GeneralSceneHandler::decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const  {
    LOG(INFO) << "SceneType: SCENE_GENERAL";
    output.current_scene_type = SceneType::SCENE_GENERAL; //一般场景
    geometry_msgs::msg::Pose vehicle_pose = state.vehicle_pose;
    int current_curve_id = env.routing_path.current_curve_id;
    sta_nav_msgs::msg::RoutePath global_path = env.routing_path.global_path;

    int plan_status = env.plan_status;
    double plan_speed = env.plan_speed;
    int vehicle_point_index = env.vehicle_point_index;
    std::vector<geometry_msgs::msg::PoseStamped> local_plan_path = env.local_plan_path;
    int obstacle_index = env.obstacle_index;
    double nearest_obstacle_dis = env.nearest_obstacle_dis;

    LOG(INFO) << "general_plan_status "<< plan_status; 
    if(!GeneratePlanningTargetAndSpeed(vehicle_pose,nearest_obstacle_dis,current_curve_id,global_path,output)){
        LOG(ERROR) << "Generate PlanningTargetAndSpeed Error"; 
        output.target_point_x = vehicle_pose.position.x;
        output.target_point_y = vehicle_pose.position.y;
        output.target_speed = 0.0;
        output.emergency_brake = true;
    }

}
