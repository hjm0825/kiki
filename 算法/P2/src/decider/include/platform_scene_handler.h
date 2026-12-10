#pragma once 

#include "common.h"
#include "common_decider.h"

// 月台场景处理器
class PlatfromSceneHandler : public SceneHandler {
public:

    PlatfromSceneHandler(DeciderParam decider_param) : SceneHandler(SceneType::SCENE_PLATFORM, 5,decider_param) {}
    
    bool match(const VehicleState& state, const EnvironmentData& env) const override;
    
    void decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const override;

};