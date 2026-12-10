#pragma once 

#include "common.h"
#include "common_decider.h"

// 一般场景处理器
class GeneralSceneHandler : public SceneHandler {
public:

    GeneralSceneHandler(DeciderParam decider_param) : SceneHandler(SceneType::SCENE_GENERAL, 1,decider_param) {}
    
    bool match(const VehicleState& state, const EnvironmentData& env) const override;
    
    void decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const override;

};