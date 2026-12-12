# P1 局部规划与 C1 控制接口离线验证

本次在 Windows 上用 Python 3.9.13、LLVM-MinGW 的 Clang 19.1.6 运行。共 **99 项断言，0 项失败**，其中 LP 71 项、C1 独立输入 18 项、LP 样本交给 C1 回放 10 项。两次完整运行的 [results.json](results.json) 逐字节相同。通过表示当前代码行为与记录相符，不能证明车辆可以安全运行。

## 复跑

仓库根目录执行以下命令。使用单独的临时构建目录，脚本会写入或覆盖其同名文件。

```powershell
python -X utf8 -B openspec/changes/baseline-p1-planning/evidence/lp/verify.py --compiler D:/kiki-p1-tools/llvm-mingw-20241217-ucrt-x86_64/bin/clang++.exe --build D:/kiki-p1-tools/lp --output D:/kiki-p1-tools/lp/replay.json
```

编译器同目录需有匹配的 llvm-profdata、llvm-cov。缺少覆盖工具可加 `--no-coverage`。只验证 C1 的 18 项可用 `--skip-cpp`。省略 `--output` 输出 JSON 到标准输出，断言失败退出码为 1。源文件换行统一为 LF 后计算 SHA-256，见 `sha256_lf`。摘取依据是当前版本行号，源码变动后应先复核 `verify.py` 中的 `CPP_SEGMENTS` 与相应函数边界。

## 实际执行的代码

- [verify.py](verify.py) 编译 `算法/P1/src/local_path_planner` 中完整的 `src/velocity_set.cpp`、`include/local_path_planner/velocity_set.h`、`offset_transition.hpp`，并按原文摘取 `src/local_path_planner.cpp`。方法定义见 `callbacks` 的 8756–8777、9308–9471、10144–10201、10733–11006、11008–11032 行。另取 `local_path_planner.h` 的 393–410 行状态定义。
- [fixture.cpp](fixture.cpp) 以最小字段容器承载这些方法。任务输入 8813–8831、规划结果 9032–9066、窄道 10258–10304 和 10365–10419、动态决策采纳 10590–10633、窄道停车 10635–10643、计算结果分发 10662–10702 均为原文片段，由测试直接传参。未摘取的窄道退出、融合分支遇到时抛错。
- C++ 用自建消息结构、时间、日志、发布器和空诊断替代 ROS 设施。命令枚举由 P1 的 `.msg` 读取。测试指定直线 0–20 m、401 点、间隔 0.05 m，初始速度上限 2 m/s，LP 限速 1 m/s、加速度 0.25 m/s²、障碍停车距离 8 m。LP 的 `computeVelocityCommands` 返回值由测试注入，另直接调用真实 `VelocitySet` 计算速度。
- Python 执行 `算法/C1/src/c1_control/c1_control/tracker_core.py` 和 `tracker_node.py` 原模块、初始化、回调和 `tick()`。从 `config/control.yaml` 提取数值参数，从 `TaskContext.msg` 取阶段常量。替代 Node、时钟、消息、诊断和租约记录辅助函数。模拟时钟从 1000 ms 起，每步 50 ms，刷新里程计、轨迹及启用时的租约。C++ 输出的所有点的 x 坐标和速度、任务、底盘、方向、目标、坐标系、急停字段交给 C1，补足零航向、单轴位置和时间戳。仅在 JSON 中保留点数、首两点和尾点。

## 与 [基线场景](../../specs/p1-planning-baseline/spec.md) 的对应

| 场景 | 已观察行为与边界 |
| --- | --- |
| 正常周期的两种结果 | `LP.result.*` 初次规划阶段 0 无计算快照，控制阶段 1 保留 401 点、序号 1，后续规划带上次成功快照。 |
| 正常前进、暂停或计算失败 | 常规 map 轨迹 300 点、任务 0，C1 进入 tracking。暂停附任务 8 且全零。注入计算失败且无错误码时，控制快照报 100，发布全零。反向样本首点 −0.2 m/s，C1 拒收。 |
| 取消指令首次送达 | 首次取消输出 9 和零速，下一次零速帧任务为 0。再次收到取消输入可再发 9，反馈 9 清除 LP 取消状态。C1 在已有 ACTIVE 上下文时仅凭命令 9 制动，未回执。在 STOPPING 或无上下文的样本静止满一秒后各回一次 9。 |
| 控制端正常确认分段到达 | 精准停车样本静止 950 ms 无反馈，满 1 s 回一次 2。距目标 14 cm 成功，16 cm 或偏航 9° 未成功。独立注入反馈 2 后 LP 到达标志置位。没有执行任务节点切段。 |
| 动态结果无效且基础决策可用、近距离跟车、来源轨迹已经替换 | 无效帧保留基础 0.7 m/s，跟车 0.35 不抬高基础 0.2。500 ms 有效、501 ms 过期。未知来源的停车请求未生效，旧路径版本无效，回退序号保留原跟车速度。仅测 LP 消费端，未运行 LD 冲突识别与绕障建路。 |
| 通道堵塞、通道内丢失更新 | 静态侵入、几何不通、运动学不通分别要求停车且发布全零。通道内 501 ms 超时要求停车，通道外相同超时未阻断。静态侵入、超时两份样本交给 C1 均制动。 |
| 车辆越过终点进入延长段 | 指定终点 x=20.03 m，车辆在 x=20.13 m 未激活、20.18 m 激活。输出 161 点全零。以该轨迹另给 C1 注入终点后 12 cm 的静止位姿，满 1 s 回一次 2。 |

### 跟车零速边界

`LP.follow.zero_*` 与 `LP_C1.follow_zero_observed` 复现了 **目标速度为 0 仍输出正速度**。基础请求 0.7 m/s、动态 FOLLOW 目标 0、未要求停车、当前速度 0.3 m/s、最近点 40、无障碍。采纳后目标为 0，停车位为假。`velocity_set.cpp` 第 349–383 行从下一点开始处理，只在决策速度大于 0 时用它限速。直接调用五参数 `changeVelocity` 再发布，前两点分别为 0.9949874 和 0.3391165 m/s。C1 在 x=2 m 首次跟踪输出油门 0.15、制动 0。该观察需在完整 LP 调用链中复核，不能视作零速等效停车的依据。

## 覆盖统计与限制

| Clang 插桩对象 | 命中函数 | 命中行 | 命中分支 |
| --- | ---: | ---: | ---: |
| velocity_set.cpp | 19/19 | 401/488 | 134/212 |
| offset_transition.hpp | 1/1 | 32/32 | 19/28 |
| callbacks.inc 摘取方法 | 15/15 | 423/462 | 126/194 |

使用 `-fprofile-instr-generate -fcoverage-mapping`、`llvm-profdata merge -sparse` 和 `llvm-cov export -summary-only`。未将容器、测试代码和嵌入包装函数内的其余片段计入统计。摘取结果不能外推整个 LP 文件。Python 通过 `sys.settrace` 记录原模块执行行号，含定义和初始化，core 共 139 行、node 共 258 行，无分支覆盖率。

调试时恢复加速样本曾误以 0.4 m/s 的请求值作为下一点期望，实测 0.3391165 m/s。按相邻点加速度上限 `sqrt(0.3² + 2 × 0.25 × 0.05)` 修正了测试期望。未改算法。未运行 ROS、DDS、真实端到端回执、调度并发、整条规划路径切换、代价地图、完整绕障或窄道融合、仿真和车辆动力学。
