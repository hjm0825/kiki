#pragma once 
#include "common.h"

// 场景处理器抽象基类
class SceneHandler {
public:
    SceneType type;
    int priority;
    DeciderParam decider_param;
    
    SceneHandler(SceneType scene_type, int priority, DeciderParam decider_param) : type(scene_type), priority(priority), decider_param(decider_param){}

    virtual ~SceneHandler() = default;

    // 更新决策参数
    void UpdateParam(DeciderParam param) { decider_param = param; }
    
    // 判断是否匹配当前场景
    virtual bool match(const VehicleState& state, const EnvironmentData& env) const = 0;
    
    // 做出决策
    virtual void decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const = 0;
    
    // 优先级比较
    bool operator<(const SceneHandler& other) const {
        return priority < other.priority;
    }

    bool GeneratePlanningTargetAndSpeed(geometry_msgs::msg::Pose vehicle_pose,double nearest_obs_dis,
                                        int current_curve_id,sta_nav_msgs::msg::RoutePath global_path,
                                        DecisionOutput &decider_output) const;
    bool ComputeCurveProject(geometry_msgs::msg::Pose vehicle_pose,sta_nav_msgs::msg::Curve current_curve,int &index) const;
    
};