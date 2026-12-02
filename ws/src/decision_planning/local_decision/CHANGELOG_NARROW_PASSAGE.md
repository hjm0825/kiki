# 本次修改说明：接入"基于障碍物地图的窄通道识别算法"

对应文档：《基于障碍物地图的窄通道识别算法方案》。

## 修改目标

把原来分散、粗略的窄通道识别（`obstacle_analyzer` 的 `obstacle_map_*` 字段 +
`scene_recognizer::IsNarrowPassage`）替换为一个**独立、可测试、带时间滤波**的
窄通道识别组件 `INarrowPassageDetector`，并作为引擎流水线的一个阶段接入。

算法流程（对应文档 §4/§8/§9/§10/§12/§15）：

```text
参考线切片 -> 查询道路边界 -> 查询切片附近障碍物占用 -> 计算左右可通行宽度
-> FREE/NARROW/BLOCKED 状态判定 -> 连续段提取与合并 -> 选择最近段 -> 原因分类
-> M/N 帧时间滤波（§20）
```

## 新增文件

1. `include/local_decision/narrow_passage_detector.hpp`
   —— `NarrowPassageDetectorConfig`、`INarrowPassageDetector`、
   `SliceBasedNarrowPassageDetector`。
2. `src/narrow_passage_detector.cpp` —— 切片式窄通道识别实现。
3. `CHANGELOG_NARROW_PASSAGE.md` —— 本说明。

## 修改文件清单

1. `include/local_decision/common_types.hpp` —— 新增 `enum class NarrowReason`（§14）。
2. `include/local_decision/local_decision_types.hpp` ——
   扩展 `NarrowPassageInfo`（新增 available_width / 左右可用空间 / 起止 s /
   长度 / passable / need_slow_down / need_stop / narrow_reason，§13）；
   `DecisionContext` 新增 `narrow_passage_info`。
3. `include/local_decision/local_decision_engine.hpp` /
   `src/local_decision_engine.cpp` ——
   引擎构造函数新增 `INarrowPassageDetector` 依赖；`ProcessToContext` 在
   障碍物分析之后、场景识别之前调用 `Detect()`，并把结果传入场景识别；
   `ValidateInput` 增加该模块的非空校验。
4. `include/local_decision/scene_recognizer.hpp` /
   `src/scene_recognizer.cpp` ——
   `Recognize()` 新增 `NarrowPassageInfo` 入参；删除内部 `IsNarrowPassage()`，
   直接采纳 detector 的识别结果。
5. `include/local_decision/behavior_selector.hpp` /
   `src/behavior_selector.cpp` ——
   `BehaviorSelectorConfig` 新增 `narrow_passage_crawl_speed` /
   `narrow_passage_low_margin`；`BuildNarrowPassageDecision` 依据 passable /
   need_stop / safety_margin 选择停车、极低速爬行或低速通行（§17）。
6. `src/constraint_builder.cpp` ——
   窄通道场景用识别到的左右可用空间作为横向边界 `lateral_bound_*`（§17）。
7. `src/failure_monitor.cpp` ——
   窄通道不可通行时置 `FAIL_NARROW_PASSAGE_BLOCKED` 并请求 Recovery（§17）。
8. `src/local_decision_node.cpp` ——
   新增 `narrow_passage/*` 参数加载、注入 `SliceBasedNarrowPassageDetector`、
   新增 `narrow_config_` 成员。
9. `config/local_decision.yaml` —— 新增 `narrow_passage` 参数段（§16）。
10. `CMakeLists.txt` —— 编入 `src/narrow_passage_detector.cpp`。
11. `test/test_local_decision_engine.cpp` ——
    适配新构造函数/接口签名；更新障碍物地图窄通道用例为"连续占用"以匹配切片算法；
    新增 detector 单元测试（连续障碍物识别、时间滤波、宽道不误判）。

## 关键设计点

- **接口与实现分离**：`INarrowPassageDetector` 只依赖标准 C++ 结构，不依赖 ROS，
  与框架既有风格一致；实现 `SliceBasedNarrowPassageDetector` 通过依赖注入接入引擎。
- **有状态组件**：时间滤波（连续 M 帧确认进入、连续 N 帧确认退出）需要跨帧状态，
  因此该组件必须以单实例长期持有，不能每帧新建。
- **道路边界查询 v1**：当前用 `RoadWidthContext` 的左右可用宽度作为道路可行驶半宽度；
  后续可升级为基于 `MapElementContext.road_boundaries` 的逐 s 几何查询（接口已预留入参）。
- **兼容旧字段**：`NarrowPassageInfo.passage_width` 等旧字段仍被填充
  （passage_width≈available_width，single_vehicle_passable≈passable）。

## 清理：移除 obstacle_analyzer 中被取代的旧窄通道逻辑

窄通道识别迁移到 detector 后，`obstacle_analyzer` 里那套"障碍物地图投影 + 左右
clearance + 可通行宽度"的机制已无消费方，本次一并删除：

- `local_decision_types.hpp`：删除 `struct ObstacleMapProjectionInfo`；
  `ObstacleAnalysis` 删除全部 `obstacle_map_*` 摘要字段与 `obstacle_map_projections`
  （保留障碍物列表相关字段：obstacle_risks / reference_line_blocked /
  left_side_clear 等）。
- `obstacle_analyzer.hpp` / `.cpp`：删除 `AnalyzeObstacleMap`、
  `AnalyzeObstacleMapPoint`、`UpdateAnalysisWithMapProjection`、`ComputeCellCenter`、
  `ComputeRegionCenter`，以及 `Analyze()` 中对障碍物地图的调用；配置删除
  `obstacle_map_occupancy_threshold` / `obstacle_map_narrow_width_margin` /
  `max_obstacle_map_points`（`ProjectPointToReference` 因障碍物列表仍需使用而保留）。
- `local_decision_node.cpp` / `config/local_decision.yaml`：删除对应的三个
  `obstacle_analyzer/obstacle_map_*` 参数。
- `test/test_local_decision_engine.cpp`：移除对已删除字段的断言。

> 注：障碍物地图输入类型 `ObstacleMapContext` 保留不变，由 detector 直接消费。

## 已知后续项（v2）

1. 抽出公共 `FrenetProjector`，让 `obstacle_analyzer` 与本组件共用同一套参考线投影，
   避免两处投影逻辑漂移（当前本组件内实现了一份局部投影）。
2. 支持 `MapElementContext.narrow_passages` 显式地图标注窄通道作为叠加/兜底来源
   （当前 detector 仅做几何识别，暂未消费地图标注的窄通道）。
3. 结合障碍物列表填充 `opposite_vehicle_detected / need_yield`（动态目标/对向车，§18）。

## 管线示意

```text
DecisionInput
    ↓
route_matcher (matched_s / 局部参考线)
    ↓
obstacle_analyzer
    ↓
narrow_passage_detector.Detect()  ← 新增阶段，结果存入 DecisionContext
    ↓
scene_recognizer (采纳窄通道结果)
    ↓
behavior_selector / obstacle_decider / scene_fusion / constraint_builder / failure_monitor
    ↓
DecisionOutput
```
