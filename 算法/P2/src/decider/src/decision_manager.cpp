

#include "decision_manager.h"

void DecisionManager::MakeDecision(const VehicleState& state, const EnvironmentData& env, DecisionOutput& output) {
    // 默认输出
    output = DecisionOutput();
    
    // 按优先级顺序检查场景
    for (const auto& handler : handlers) {
        if (handler->match(state, env)) {
            handler->decide(state, env, output);
            return;
        }
    }
    
    // 没有匹配的场景，使用默认决策
    output.target_speed = 0.0f;
    output.target_point_x = state.vehicle_pose.position.x;
    output.target_point_y = state.vehicle_pose.position.y;
    output.emergency_brake = true;
}



    


