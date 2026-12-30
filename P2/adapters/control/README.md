# T100 单车仿真控制接入

`Controller(context, vehicle, goal).step(frame)` 是不依赖 ROS 的 Python 入口。一实例只绑定一个运行和一台车，调用方串行提交每个世界步。S 的正式接线采用[独立进程服务](../ros2/README.md)。

## 实际执行来源

- `frozen.load(vehicle)` 只读调用新 S 的 `release_store.verify` 和 `identity`，要求 `C1_Control` 精确匹配冻结的 C1.0.0，核对源码、构建、配置和协议，再从实际 install 加载 `tracker_core.py`、`share/c1_control/config/control.yaml`。直接校验并编译读取的源码字节，避免执行未计入发布指纹的缓存。几何及运动限值匹配 `S/vehicle/t100.yaml`。
- 沿用原 `Tracker`、`TrackerConfig`、`LeaseGate`、`destination_errors` 与 `destination_overshot`。新适配承担 P2 权限和有效期校验、控制仲裁、实测连续停稳计时、回执和失效制动。未启动旧 `tracker_node.py`，未加载旧 ROS 消息。发布身份中的 `interface`、`protocol_sha256` 指向原冻结注册，当前传输版本见 `diagnostics.profile`、`adapter_version` 与服务名。实际服务运行的控制 SDK 与规划 SDK 进程应具有不同 PID。
- 通过 `controller.identity`、`diagnostics.controller` 记录冻结身份及生效参数，`tracker_executed` 单独说明本帧是否实际调用原跟踪器。实测制动与规划状态分别留在 S 对应帧，不用发出指令替代车辆响应。

## 业务值和判定

字典字段逐项对应 `P2/contracts/include/p2/contracts.hpp` 的 v1 类型。固定地图 ENU 米制坐标，车体后轴中心，偏航角自东逆时针弧度，正向阿克曼，车速 m/s。转向量沿用 C1 右正归一化约定，由 S 按 `-steer * steer_limit_rad` 转成前轮角。

| 字段 | 语义 |
|---|---|
| context、vehicle、goal | `Context`、`Vehicle`、`Pose`。每个 reset 新建控制实例，冻结上下文、目标和 T100 构型 |
| frame | 包含 `now_ms`、`ego`、`permission`、`trajectory` 和可选 `stop_view`。仿真时间从 0 开始，50 ms 一步。输入头为当前时刻，100 ms 有效期，序号递增，`instance=context.task` |
| ego | `Ego`，来源 `vehicle`，`measured=true`。缺样、错车和非数拒绝，不累计停稳 |
| permission | `Permission`，非零 grant，枚举按小写字符串。撤权及恢复必须切换代次。暂停后需 held 且实测已停稳才恢复。取消、故障等终态不可恢复 |
| trajectory | 允许运动时提供来源 `lp` 的 `Trajectory`，含匹配 grant 及 2 到 4096 个 `{pose, speed}` 点。明确 `stop` 只能是全零速度且有原因。撤权后传 `None`，不用旧轨迹维持控制 |
| stop_view | 仅在撤权后可用。绑定 `stop_monitor`、实际车态、grant、同拍 S 原始空观测有效期和保护配置摘要。无权恢复运动或向规划提供感知数据 |
| 返回值 | `receipt`、`throttle`、`brake`、`steer`、`target_speed`、`cte`、`state`、`reason`、`diagnostics`。停止时未计算的横向误差为 `None` |
| receipt | 来源 `c1`，带完整头和 grant。`accepted` 只说明采纳本次请求，含有效制动。`stopped` 取实测速度绝对值 ≤ 0.005 m/s 连续至少 1000 ms。`at_goal` 还要求 `goal_hold`、误差 ≤ 0.12 m 和 ≤ 8°、无过冲 |
| 拒绝或失联 | 非法轨迹、过冲、无效授权、控制请求超时等均禁止运动，油门 0、制动 1、转向 0。可关联的控制拒绝为 `accepted=false`，传输失联或身份无法关联时为 `receipt=None`。不得据此确认车辆已停。有效故障制动仍可根据后续连续实测回报停稳 |

## 无车检查

在仓库根运行以下命令。使用的输入均为单元向量，无实际车辆或仿真世界。

```bash
/usr/bin/python3 -B -m unittest -v P2.adapters.control.test_controller
```

2026-12-27 本机 10 项控制单测通过。覆盖精确冻结和配置、几何不符、身份与代次、反向与越限、重放与丢帧、暂停恢复及取消、租约超时、到位与过冲、全零停车、实测停稳。S 的 Python 与系统 Python 均通过运行时字节复核。摘要与 `release_store.digest_file` 使用相同读法。

| 内容 | SHA-256 |
|---|---|
| C1 构建 | `be356df1a39be66e480dff4a7f016da95b0d1ee1c253a15015fba53e774a289c` |
| C1 参数集合 | `d74f7072e21e37dd62bbb3eecd18e1ed7f6453175d424e3effc732766e21601c` |
| 实际 tracker_core.py | `898aa7bbfa2f56510b849031ed92ed7432e4fdc2b4b28f3de124fe7d1442c668` |
| 实际 control.yaml | `d22b63f1f8f40f1ec2b656ac75cc5455e7a1667a484ddd32bb7137987eac8ea8` |

本机外部 `sha256sum` 对该 Python 源码返回了不同摘要。复核时用 S 的 Python 和发布库读取实际执行字节。以上检查不对 36 次闭环、Windows 环境或实车能力作结论。

## 撤权后制动

在 `Controller(..., corridor=corridor)` 下按当前运行的固定 T100 直道边界复核 `StopView`，只有同拍、连续、完整且空的观测和可证制动余量允许受控停车。C1 的原始授权和跟踪不变。撤权即停止跟踪，清空轨迹、禁用运动权限、油门归零。当拍发出制动，下一拍从 S 读取实测响应。控制适配、请求端和实录复算分别核对。

- `controlled` 表示本拍允许在安全包络内制动，最多 18 拍，实际停稳仍需连续实测确认。
- `held` 用于已达零速时的持停。不能单凭此字样确认停稳。
- `hard` 表示证明不足、观测丢失、响应异常或其他必须全制动的情况。锁存期间不恢复受控减速。控制拒绝和失联专门保留原回执或缺失状态，保护制动不能冒充 C1 已受理。

适用输入、实测局限和失效边界见[技术决定](../../../openspec/changes/implement-p2-mvp/evidence/decisions.md)。本分支只验证固定仿真域。
