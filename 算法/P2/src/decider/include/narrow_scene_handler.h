#pragma once 

#include "common.h"
#include "common_decider.h"

// 窄通道场景处理器
class NarrowSceneHandler : public SceneHandler {
public:

    NarrowSceneHandler(DeciderParam decider_param) : SceneHandler(SceneType::SCENE_NARROW_CHANNEL, 4,decider_param) {}
    
    bool match(const VehicleState& state, const EnvironmentData& env) const override;
    
    void decide(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) const override;

};