#include "common_decider.h"

bool SceneHandler::GeneratePlanningTargetAndSpeed(geometry_msgs::msg::Pose vehicle_pose,double nearest_obs_dis,
                                        int current_curve_id,sta_nav_msgs::msg::RoutePath global_path,
                                        DecisionOutput &decider_output) const{
if(global_path.curves.size() <= 0){
        LOG(ERROR) << "global_path.size() <= 0"; 
        return false;
    }
   
    if((unsigned int)current_curve_id > global_path.curves.size() - 1){
        return false;
    }

    sta_nav_msgs::msg::Curve current_curve = global_path.curves[current_curve_id];
    int cruve_size = current_curve.points.size();
    int pre_index = 0;
    double v = 0.0;
    int index = 0;
    int target_index = 0;
    geometry_msgs::msg::Point target_position;

    double resolution = 0.0;
    if(current_curve.resolution <= 0.0){
        resolution = 0.05;
    }
    else{
        resolution = current_curve.resolution;
    }
    //LOG(INFO) << "resolution:" << resolution;
    
    if(!ComputeCurveProject(vehicle_pose,current_curve,index)){
        LOG(ERROR) << "Compute Curve Project Error";
        return false;
    }

    if(nearest_obs_dis > 0.0 && nearest_obs_dis <= decider_param.min_safe_dis){ //has obstacle 
        LOG(INFO) << "emergency_stop";
        decider_output.target_point_x = vehicle_pose.position.x;
        decider_output.target_point_y = vehicle_pose.position.y;
        decider_output.target_speed = 0.0;
        decider_output.emergency_brake = true;
        return true;
    }

    if(nearest_obs_dis > decider_param.min_safe_dis){ //has obstacle
        LOG(INFO) << "comfort_stop";
        pre_index = ceil((nearest_obs_dis - decider_param.min_safe_dis) / resolution) ;
        if((index + pre_index) >= (cruve_size - 1) ){
            target_index = cruve_size - 1;
            v = 0;
        }
        else{
            target_index = index + pre_index;
            v = current_curve.vels[target_index];
        }

        decider_output.target_point_x = target_position.x;
        decider_output.target_point_y = target_position.y;
        decider_output.target_speed = v;
        decider_output.emergency_brake = false;
        return true;
    }

    //no obstacle
    double pre_distance = decider_param.pre_distacne;//10.0;
    pre_index = ceil(pre_distance / resolution);
    if((index + pre_index) >= (cruve_size - 1) ){
        target_index = cruve_size - 1;
        v = 0;
    }
    else{
        target_index = index + pre_index; 
        v = current_curve.vels[target_index];
    }

    target_position = current_curve.points[target_index];
    LOG(INFO) << "target_v:"<< v;
    LOG(INFO) << "target_point_x:"<<  target_position.x;
    LOG(INFO) << "target_point_y:"<<  target_position.y;
    decider_output.target_point_x = target_position.x;
    decider_output.target_point_y = target_position.y;
    decider_output.target_speed = v;
    return true;


} 

bool SceneHandler::ComputeCurveProject(geometry_msgs::msg::Pose vehicle_pose,sta_nav_msgs::msg::Curve current_curve,int &index) const{
    if(current_curve.points.size() <= 0){
        LOG(ERROR) << "_current_curve.points.size() <= 0"; 
        return false;
    }

    #if 0
    LOG(INFO) << "vehicle_pose_x:"<<  vehicle_pose.position.x;
    LOG(INFO) << "vehicle_pose_y:"<<  vehicle_pose.position.y;

    for(size_t k = 0; k< current_curve.points.size(); k++){
        LOG(INFO) <<"k = " << k << ","<< "current_curve_x,y:"<<  current_curve.points[k].x << "," << current_curve.points[k].y;
    }
    #endif

    double min_dis = 10.0;
    index = 0;
    for(size_t i = 0; i < current_curve.points.size();){
        double dis = sqrtf((vehicle_pose.position.x - current_curve.points[i].x) * (vehicle_pose.position.x - current_curve.points[i].x) 
                          + (vehicle_pose.position.y - current_curve.points[i].y)* (vehicle_pose.position.y - current_curve.points[i].y));
        if(dis < min_dis){
            min_dis = dis;
            index = i;
        }
        i = i+2;
    }

    LOG(INFO) << "index:"<< index; 
    return true;

}
    