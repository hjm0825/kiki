
#include "obstacle_scene_handler.h"

 bool ObstacleSceneHandler::match(const VehicleState& state, const EnvironmentData& env) const  {
        return env.is_bypass_obstacle;
}
    
void ObstacleSceneHandler::decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const {
    LOG(INFO) << "SceneType: SCENE_OBSTACLE";
    output.current_scene_type = SceneType::SCENE_OBSTACLE; //绕障场景
    geometry_msgs::msg::Pose vehicle_pose = state.vehicle_pose;
    int plan_status = env.plan_status;
    double plan_speed = env.plan_speed;
    int vehicle_point_index = env.vehicle_point_index;
    std::vector<geometry_msgs::msg::PoseStamped> local_plan_path = env.local_plan_path;
    int obstacle_index = env.obstacle_index;
    double nearest_obstacle_dis = env.nearest_obstacle_dis;
    //input_check
    if((local_plan_path.size() <= 0) || (plan_status == -1) || (vehicle_point_index == -1)){
        LOG(ERROR)<<"local_plan_path.size() <= 0 || plan_status == -1 || vehicle_point_index == -1";
        output.target_speed = 0.0; 
        output.target_point_x = vehicle_pose.position.x;
        output.target_point_y = vehicle_pose.position.y;
        output.emergency_brake = true;
        return;
    }

    LOG(INFO) << "obstacle_plan_status "<< plan_status; 
    if(plan_status == 1){ //
        output.target_speed = 0.0; 
    }
    else{
        output.target_speed = decider_param.bypass_speed; 
    }

    geometry_msgs::msg::PoseStamped target_position = GeneratePlanningTarget(vehicle_pose,local_plan_path,vehicle_point_index, obstacle_index, nearest_obstacle_dis);
    output.target_point_x = target_position.pose.position.x;
    output.target_point_y = target_position.pose.position.y;    

    LOG(INFO) << "obstacle_target_v:"<< output.target_speed;
    LOG(INFO) << "obstacle_target_point_x:"<<  output.target_point_x;
    LOG(INFO) << "obstacle_target_point_y:"<<  output.target_point_y;
}


geometry_msgs::msg::PoseStamped ObstacleSceneHandler::GeneratePlanningTarget(const geometry_msgs::msg::Pose vehicle_pose,const std::vector<geometry_msgs::msg::PoseStamped> local_plan_path,
                                                                                int vehicle_point_index,int obstacle_index,double nearest_obstacle_dis) const {
     geometry_msgs::msg::PoseStamped target_position;
     int pre_index = 0;
     int cruve_size = local_plan_path.size();
     int target_index = 0;

    LOG(INFO) << "nearest_obstacle_dis:"<< nearest_obstacle_dis;
    LOG(INFO) << "obstacle_index:"<<  obstacle_index;
    LOG(INFO) << "obstacle_cruve_size:"<<  cruve_size;
    // for(size_t k = 0; k < cruve_size; k++){
    //     LOG(INFO) <<"k = " << k << ","<< "local_plan_path_x,y:"<<  local_plan_path[k].pose.position.x << "," << local_plan_path[k].pose.position.x;
    // }
    double min_safe_dis = decider_param.min_safe_dis;
    if((nearest_obstacle_dis >= 0.0) && (nearest_obstacle_dis <= min_safe_dis)){//has obstacle
        target_position.pose.position.x = vehicle_pose.position.x;
        target_position.pose.position.y = vehicle_pose.position.y;    
        return target_position;
    }

    if(obstacle_index == -1 || nearest_obstacle_dis <= -1.0){ //no obstacle
        double pre_distance = decider_param.pre_distacne;
        pre_index = ceil(pre_distance / 0.05); 
        if((vehicle_point_index + pre_index) >= (cruve_size - 1) ){
            target_index = cruve_size - 1;
        }
        else{
            target_index = vehicle_point_index + pre_index;
        }

        target_position = local_plan_path[target_index];
        return target_position;
    }


    pre_index = ceil((nearest_obstacle_dis - min_safe_dis) / 0.05);
    if((vehicle_point_index + pre_index) >= (cruve_size - 1) ){
        target_index = cruve_size - 1;
    }
    else{
        target_index = vehicle_point_index + pre_index;
    }

    target_position = local_plan_path[target_index];
    return target_position;
}
