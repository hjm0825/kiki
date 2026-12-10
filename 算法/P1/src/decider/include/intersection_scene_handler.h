#pragma once 

#include "common.h"
#include "common_decider.h"

// 路口场景处理器
class IntersectionSceneHandler : public SceneHandler {
public:
    IntersectionSceneHandler(DeciderParam decider_param) : SceneHandler(SceneType::SCENE_INTERSECTION, 2,decider_param) {}
    
    bool match(const VehicleState& state, const EnvironmentData& env) const override;
    
    void decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const override;
};