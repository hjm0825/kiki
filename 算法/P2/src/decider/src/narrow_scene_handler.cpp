
#include "narrow_scene_handler.h"

bool NarrowSceneHandler::match(const VehicleState& state, const EnvironmentData& env) const  {
        return env.is_narrow_channel;
}
    
void NarrowSceneHandler::decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const  {
    LOG(INFO) << "SceneType: SCENE_NARROW_CHANNEL";
    output.current_scene_type = SceneType::SCENE_NARROW_CHANNEL;//窄通道场景
    //output.target_speed = decider_param.narrow_channel_speed;
    LOG(INFO) << "narrow_static_obs_distance:" << env.static_obs_distance;
    if(env.static_obs_distance <= 0.05){
        output.target_speed = decider_param.dis_5_speed;
        output.emergency_brake = false;
    }
    else if((env.static_obs_distance > 0.05) && (env.static_obs_distance < 0.35)){
        output.target_speed = decider_param.dis_35_speed;
    }
    else if((env.static_obs_distance > 0.35) && (env.static_obs_distance <= 0.5)){
        output.target_speed = decider_param.dis_50_speed;
    }
    else if((env.static_obs_distance > 0.5) && (env.static_obs_distance <= 1.0)){
         output.target_speed = decider_param.dis_100_speed;
    }
    else{ //>1.0m 
        geometry_msgs::msg::Pose vehicle_pose = state.vehicle_pose;
        int current_curve_id = env.routing_path.current_curve_id;
        sta_nav_msgs::msg::RoutePath global_path = env.routing_path.global_path;
        double nearest_obstacle_dis = env.nearest_obstacle_dis;
        if(!GeneratePlanningTargetAndSpeed(vehicle_pose,nearest_obstacle_dis,current_curve_id,global_path,output)){
            LOG(ERROR) << "narrow_Generate PlanningTargetAndSpeed Error"; 
            output.target_point_x = vehicle_pose.position.x;
            output.target_point_y = vehicle_pose.position.y;
            output.target_speed = 0.0;
            output.emergency_brake = true;
        }
    }

    LOG(INFO) << "narrow_target_v:"<< output.target_speed;
    LOG(INFO) << "narrow_target_point_x:"<<  output.target_point_x;
    LOG(INFO) << "narrow_target_point_y:"<<  output.target_point_y;
}

