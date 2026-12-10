#include "intersection_scene_handler.h"

   bool IntersectionSceneHandler::match(const VehicleState& state, const EnvironmentData& env) const  {
        return env.is_intersection;
    }
    
    void IntersectionSceneHandler::decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const  {
        LOG(INFO) << "SceneType: SCENE_INTERSECTION";
        output.current_scene_type = SceneType::SCENE_INTERSECTION; //路口场景
        //output.target_speed = decider_param.intersection_speed;
         geometry_msgs::msg::Pose vehicle_pose = state.vehicle_pose;
        int current_curve_id = env.routing_path.current_curve_id;
        sta_nav_msgs::msg::RoutePath global_path = env.routing_path.global_path;
        double nearest_obstacle_dis = env.nearest_obstacle_dis;

        if(!GeneratePlanningTargetAndSpeed(vehicle_pose,nearest_obstacle_dis,current_curve_id,global_path,output)){
            LOG(ERROR) << "intersection_Generate PlanningTargetAndSpeed Error"; 
            output.target_point_x = vehicle_pose.position.x;
            output.target_point_y = vehicle_pose.position.y;
            output.target_speed = 0.0;
            output.emergency_brake = true;
            
        }
        else{
            output.target_speed = decider_param.intersection_speed;
        }

        LOG(INFO) << "intersection_target_v:"<< output.target_speed;
        LOG(INFO) << "intersection_target_point_x:"<<  output.target_point_x;
        LOG(INFO) << "intersection_target_point_y:"<<  output.target_point_y;
    }