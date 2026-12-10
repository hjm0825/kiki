#pragma once 

#include "common.h"
#include "common_decider.h"

// 绕障场景处理器
class ObstacleSceneHandler : public SceneHandler {
public:
    ObstacleSceneHandler(DeciderParam decider_param) : SceneHandler(SceneType::SCENE_OBSTACLE, 3,decider_param) {}
    
    bool match(const VehicleState& state, const EnvironmentData& env) const override;
    
    void decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const override;
private:
    geometry_msgs::msg::PoseStamped GeneratePlanningTarget(const geometry_msgs::msg::Pose vehicle_pose,const std::vector<geometry_msgs::msg::PoseStamped> local_plan_path,int vehicle_point_index,int obstacle_index,double nearest_obstacle_dis) const;
};