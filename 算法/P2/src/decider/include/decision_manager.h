#pragma once 

#include "common_decider.h"
#include "obstacle_scene_handler.h"
#include "intersection_scene_handler.h"
#include "general_scene_handler.h"
#include "narrow_scene_handler.h"
#include "platform_scene_handler.h"

// 决策管理器类
class DecisionManager {
public:
    DecisionManager(DeciderParam decider_param) {
        // 注册所有场景处理器（按优先级排序）
        handlers.emplace_back(std::unique_ptr<ObstacleSceneHandler>(new ObstacleSceneHandler(decider_param)));
        handlers.emplace_back(std::unique_ptr<IntersectionSceneHandler>(new IntersectionSceneHandler(decider_param)));
        handlers.emplace_back(std::unique_ptr<GeneralSceneHandler>(new GeneralSceneHandler(decider_param)));
        handlers.emplace_back(std::unique_ptr<NarrowSceneHandler>(new NarrowSceneHandler(decider_param)));
        handlers.emplace_back(std::unique_ptr<PlatfromSceneHandler>(new PlatfromSceneHandler(decider_param)));
    }
    
    void UpdateParam(DeciderParam decider_param) {
        for (auto& handler : handlers) {
            handler->UpdateParam(decider_param);
        }
    }

    void MakeDecision(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output);

    void UpdateSceneInfo(EnvironmentData& env_data);

private:
    std::vector<std::unique_ptr<SceneHandler>> handlers;
};