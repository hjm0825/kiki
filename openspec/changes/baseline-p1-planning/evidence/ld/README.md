# P1 局部决策离线实测

本次在 Windows x64 对提交 `81c17086` 的 [local_decision](../../../../../算法/P1/src/local_decision/) 执行原有 111 项 GoogleTest 和新增 11 项组合测试。**122 项通过，0 项失败，0 项跳过。** 原始测试文件、决策代码与配置均未改动。测试结果只覆盖独立的 C++ 计算与数据转换层。

- [results.json](results.json) 记录输入文件 SHA-256、编译器版本、配置取值和每个用例结果。
- [coverage.json](coverage.json) 记录 LLVM 插桩统计。包含可映射的生产实现与头文件，排除测试、适配头、GoogleTest 和系统库。
- [baseline.cpp](baseline.cpp) 使用真实决策引擎、动态算法、窄道检测器与场景构造器。新增测试从配置读取 9 个动态参数，包括 `enabled=true`、`force_all_scenes=false`、`authoritative_obstacle_behavior=true`。其他算法参数沿用 C++ 构造默认值。输入车辆为测试构造值，常规例长 2 m、宽 1.2 m，窄道例取 s11 初态。

| LLVM 统计项 | 命中 / 总数 | 范围 |
| --- | ---: | --- |
| 文件 | 25 / 27 | 15 个 .cpp 全部命中，12 个头文件中 10 个命中 |
| 行 | 6,905 / 9,057 | 76.24% |
| 函数 | 227 / 303 | 74.92% |
| 分支 | 2,751 / 4,372 | 62.92% |

仅对 `src/` 内编入测试的翻译单元插桩。头文件只统计这些翻译单元关联的映射，测试代码直接调用的内联方法可能未计入。没有编入的 ROS 2 节点与可视化适配器也不进入分母。

## 复跑

本次使用 Python 3.9.13、LLVM-MinGW 20241217 UCRT 的 Clang 19.1.6、GoogleTest 1.14.0。将编译器和 GoogleTest 放在仓库外，在仓库根目录运行以下命令。编译器旁需有 `llvm-profdata.exe` 与 `llvm-cov.exe`。

```powershell
python -X utf8 -B openspec/changes/baseline-p1-planning/evidence/ld/run.py --cxx D:/kiki-p1-tools/llvm-mingw-20241217-ucrt-x86_64/bin/clang++.exe --gtest D:/kiki-p1-tools/googletest-1.14.0/googletest --build D:/kiki-p1-tools/ld --jobs 3
```

[run.py](run.py) 在构建目录创建独立子目录，保留可执行文件、临时头、控制台日志、GoogleTest XML 与原始覆盖数据。默认更新本文同目录下两个 JSON，另存时可加 `--out D:/kiki-p1-tools/ld/results.json`，覆盖摘要会随结果写到同级目录。首轮编译遇到 Windows 未定义 `M_PI`，已通过编译选项 `-D_USE_MATH_DEFINES` 提供平台数学常量。

适配范围如下。

- [logging.h](logging.h) 提供串行日志流和测试接收器，窄道测试对日志文本的检查照常运行。日志级别、文件滚动与多线程行为未验证。
- 由 43 个 `.msg` 文件临时生成仅含字段、数组和常量的 C++ 结构体，以编译仓库的 `ros_msg_converter.cpp` 和 5 个转换测试。ROS 2 类型支持、序列化、DDS、回调时序、TF 和节点参数装载均未运行。
- 时间由测试输入直接给定，`fresh` 与 `map_scene_valid` 由用例指定。未运行 `local_decision_node.cpp`、`dynamic_decision_ros_adapter.cpp`、ROS 窄道闭环程序及 rosbag 回放。原有场景测试在单个用例中遍历 11 个静态场景，使用 35 m 前视和单帧确认。新增 s11 组合测试另用检测器构造默认值。

## 规格场景与证据

与[行为规格](../../specs/p1-planning-baseline/spec.md)中的场景对应。表内短名称均属于 `P1Baseline`。

| 规格场景 | 实测用例 | 观察结果与边界 |
| --- | --- | --- |
| 横穿预测冲突、停车后恢复 | CrossingWinsOverFollowAndOvertakeThenReleases | 同帧有可超越静态目标、同向慢车和横穿目标，停车选中横穿目标。清空障碍后前两帧保留停车，第三次有效动态结果释放。逐帧检查预览来源戳。 |
| 横穿预测冲突 | TenSecondHorizonSeesLateCrossing | 自车沿正 x 方向 1 m/s，目标自 (9, -9) 沿正 y 方向 1 m/s。10 秒时域发现 6 秒以后的冲突，改成 6 秒后选择 KEEP。此处只切换时域，没有加载 P2 模块。 |
| 近距离跟车 | FollowUsesBridgeSpeedWhenTargetIdMatches | 预测速度 0.5 m/s，桥接同 ID 速度 0.25 m/s，LD 目标为 0.25 m/s。局部规划端限速另测。 |
| 识别出窄道、通道堵塞 | RealBlockedNarrowSceneSkipsDynamic | 自带 s11 场景第一帧判窄且不可通行，跳过普通动态评估，报告恢复请求。未验证下游轨迹和停车。 |
| 识别出窄道、动态结果无效 | MapGatingSkipsButStalePerceptionExecutesFallback | 地图场景无效或指示窄道时均不调用动态评估。场景恢复后传入过期感知，动态原始输出无效，权威融合产生带来源戳的有效停车。与节点必需栅格过期的无效帧不同。 |
| 停车后恢复 | SkippedCyclePausesClearCounter | 恢复序列中间插入一次地图场景无效，释放计数暂停。总共第三次有效清空结果释放。 |
| 动态目标决策边界 | StaticThreeMeterGapIsOvertake、SevereWeatherOverridesDynamicKeep | 静态净距 3.00 m 请求超越，2.99 m 停车。恶劣天气覆盖动态 KEEP，目标速度为零。 |

必需栅格超时属于节点层。来源轨迹替换、动态无效后基础决策如何执行、窄道内更新丢失及最终轨迹属于下游层，不能据本套件判为闭环通过。

## 重构前需单列的观测

下列三项固定了**当前实现**。它们用于发现后续行为变化，是否保留仍需评审。

- `PlannerFailureCountAndDynamicKeepCoexist` 连续 5 帧输入规划失败，在动态预览新鲜且无目标时同时出现恢复请求与有效的非停车行为。恢复后失败计数清零。
- `InvalidPathCanReportRecoveryWithDynamicKeep` 保留有效动态预览，单独将全局路径标为无效，主场景为 BLOCKED，恢复请求为真，融合行为依然有效且未要求停车。两项均需在下游确认状态优先级。
- `CurvatureReplacesZeroSpeedWhenPredictionsStillMove` 刻意让桥接速度为零而同一前车预测仍移动。直线 FOLLOW 输出 0，只修改全局路径第 3 个点的 yaw 为 0.1 弧度，保持动态预览直线，此时 FOLLOW 输出约 0.2111 m/s。对应 `local_decision_engine.cpp` 第 126–129、288–301、506–509 行。该用例构造了两个来源不一致的快照，未证明真实仿真会产生同一组输入或车辆运动。
