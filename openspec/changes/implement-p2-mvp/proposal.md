# Proposal

## Why

[用户签认 6.3](../design-p2-planning/tasks.md#acceptance-63)后，需要把既定架构落实为可单独构建、可在 S 内与独立 C1 闭环和复核的单 T100 最小版本。

## What Changes

- 按[首轮计划](../design-p2-planning/review/mvp.md)建立跨平台 C++17 契约、任务管理、路网、GP、LD、LP 与独立校验。分模块并行研发，性能采集串行隔离。
- 引入仿真、ROS 2、控制适配和可追溯的逐次录制。在 S 原生播放及报告中核对同一运行。
- 实测 M01–M12 各三次，六维复算与缺证清单一起交付。原安排为结束后停在内部复核。按[2026-12-28 00:17 补充授权](evidence/decisions.md#交付顺序)，全部技术门槛满足并记录里程碑后，直接继续已批准的 P2.0.0 完整迁移及新 S 界面，无需再次请求启动许可。未满足的项目按[阶段复核](evidence/acceptance.md)保留。

## Capabilities

### New Capabilities

- `p2-mvp` 单车首轮闭环与证据验收。

### Modified Capabilities

无。原五份目标规格、正式功能迁移、九类专项及四层回归范围不变。

## Impact

新增独立 P2/ 开发工程与 S 接入。保留旧算法目录、包、注册、P1 数据及运行环境，不覆盖旧 P2_Planning，不接入实车，不发布或上传。完整版本目录按目标设计 7.1 在正式交付阶段处理。
