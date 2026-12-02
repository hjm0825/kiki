# local_decision

局部决策模块 C++ 框架代码。

后续接手及服务器构建修复记录见 [项目记忆](../../项目记忆.md)。

## 设计原则

- 核心算法使用标准 C++ 接口，不依赖 ROS。
- ROS 节点只负责 Topic 回调、数据缓存、消息转换和发布。
- 局部决策直接接收 A-B 全局路径。
- 道路宽度通过外部接口获取。
- 地图元素通过地图元素适配接口获取。
- 障碍物地图作为可选输入接入，当前主要用于窄通道识别中的左右占用边界和可通行宽度估计。
- 天气、能见度、路面附着等作为 EnvironmentContext 输入，作为全局风险因子修正决策。
- 输出 LocalDecisionFrame、LocalSceneStatus、LocalDecisionDebugOutput。
- 使用 DecisionContext 保存单帧决策的输入、中间结果、输出状态和调试信息，便于后续回放。
- 场景识别支持主场景 + 次级场景，便于窄通道、绕障、跟车、路口等组合场景融合。
- 行为选择器预留轻量防抖状态，避免低优先级行为频繁抖动。

## 目录结构

```text
local_decision/
├── include/local_decision/
│   ├── common_types.hpp
│   ├── local_decision_types.hpp
│   ├── local_decision_engine.hpp
│   ├── scene_recognizer.hpp
│   ├── behavior_selector.hpp
│   ├── obstacle_analyzer.hpp
│   ├── obstacle_decider.hpp
│   ├── narrow_passage_detector.hpp
│   ├── lane_change_scene_recognizer.hpp
│   ├── scene_fusion_policy.hpp
│   ├── constraint_builder.hpp
│   ├── route_matcher.hpp
│   ├── failure_monitor.hpp
│   └── ros_msg_converter.hpp
├── src/
│   ├── local_decision_engine.cpp
│   ├── scene_recognizer.cpp
│   ├── behavior_selector.cpp
│   ├── obstacle_analyzer.cpp
│   ├── obstacle_decider.cpp
│   ├── narrow_passage_detector.cpp
│   ├── lane_change_scene_recognizer.cpp
│   ├── scene_fusion_policy.cpp
│   ├── constraint_builder.cpp
│   ├── route_matcher.cpp
│   ├── failure_monitor.cpp
│   ├── ros_msg_converter.cpp
│   └── local_decision_node.cpp
├── test/
│   └── test_local_decision_engine.cpp
├── config/
│   └── local_decision.yaml
├── CMakeLists.txt
└── package.xml
```

## 核心输入

- VehicleState
- GlobalPath
- RoadWidthContext
- MapElementContext
- ObstacleMapContext
- EnvironmentContext
- ObstacleInfo
- LocalPlannerStatus

核心算法内部会将上述输入整理为 `DecisionContext`。`DecisionContext` 不替代输入输出接口，它用于保存一次决策周期内的：

- 路径匹配结果
- 障碍物风险排序结果
- 障碍物地图窄通道辅助分析结果
- 场景识别结果
- 环境风险修正结果
- 原始行为决策结果
- 场景融合后的最终行为决策结果
- 障碍物级决策结果
- 规划约束
- Recovery 状态
- 调试原因、置信度、耗时

## 核心输出

- LocalDecisionFrame
- LocalSceneStatus
- LocalDecisionDebugOutput

## 当前扩展点

- `IRouteMatcher`：全局路径匹配和局部参考路径截取。
- `IObstacleAnalyzer`：对多个动静态障碍物做路径投影、距离、TTC、预测轨迹风险排序。
- `INarrowPassageDetector`：基于障碍物地图的窄通道识别（参考线切片 + 道路边界 + 障碍物占用），输出可通行宽度、左右可用空间、窄通道起止/长度、可通行性与形成原因，并带 M/N 帧时间滤波。
- `ISceneRecognizer`：识别主场景并填充次级场景，同时生成环境风险标签。
- `ILaneChangeSceneRecognizer`：识别变道候选，并判断目标侧空间和前后间隙是否安全。
- `IBehaviorSelector`：根据场景、环境风险和局部规划反馈选择行为，默认实现带轻量防抖。
- `IObstacleDecider`：生成障碍物级别的绕行、让行、忽略和安全距离决策，并按环境风险放大安全距离。
- `ISceneFusionPolicy`：融合主场景、次级场景、障碍物风险和障碍物决策，输出最终行为。
- `IConstraintBuilder`：把行为和环境上下文转换为局部规划约束，雨雪雾等风险会降低速度/加速度并增大安全 buffer。
- `FailureMonitor`：统计局部规划失败并输出 Recovery 状态。

## 编译

放入 catkin 工作空间：

```bash
cd ~/catkin_ws/src
unzip local_decision_framework.zip
cd ..
catkin_make
```

## 后续需要补充

1. 根据项目实际 `.msg` 定义补齐 `ros_msg_converter`。
2. 在 `local_decision_node.cpp` 中启用真实 ROS Subscriber 和 Publisher。
3. 按真实业务规则继续扩展障碍物决策、风险评估和行为状态机。
4. 接入地图元素适配接口、道路宽度查询接口、障碍物地图接口和环境上下文接口。
5. 接入 RViz / Web 调试可视化。


## 2026-07-09 更新：业务输出与调试输出拆分

本版本将 `DecisionOutput` 调整为只包含业务输出：

```cpp
struct DecisionOutput {
  LocalDecisionFrame decision_frame;
  LocalSceneStatus scene_status;
};
```

`LocalDecisionDebugOutput` 不再作为 `DecisionOutput` 的必选字段，而是通过独立接口生成：

```cpp
LocalDecisionDebugOutput LocalDecisionEngine::BuildDebugOutput(
    const DecisionContext& context) const;
```

同时保留了基于 `DecisionInput + DecisionOutput + latency` 的旧重载，便于已有调用过渡。

ROS 节点中由 `OnTimer()` 调用 `ProcessToContext()` 生成完整决策上下文，再通过 `BuildOutput()` 和 `BuildDebugOutput()` 分别生成业务输出和调试可视化输出。只需要业务输出的调用方仍可直接调用 `Process()`。
