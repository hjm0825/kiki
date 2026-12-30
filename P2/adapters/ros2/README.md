# S 本机控制服务 StepV3

本目录是独立的 Humble 接口包 `p2_control_interfaces` 及 Python 边界。无 ROS 的规划库不引入这些生成类型。服务只用于单 T100 新 S 环境，不对接实车或旧话题。

## 独立生成与环境

从仓库根运行。每次使用空目录生成接口，禁止把 V3 叠加到旧 V1 或 V2 前缀。将 Python 及 colcon 创建的临时内容留在构建区。

```bash
ROOT="$PWD"
BUILD="$(mktemp -d "$HOME/p2-step-v3.XXXXXXXX")"
mkdir -p "$BUILD"/{home,tmp,logs}
export PYTHONDONTWRITEBYTECODE=1
source /opt/ros/humble/setup.bash
(
  set -e
  cd "$BUILD"
  export HOME="$BUILD/home" TMPDIR="$BUILD/tmp" COLCON_HOME="$BUILD/home/.colcon"
  export MAKEFLAGS=-j2
  colcon --log-base "$BUILD/log" build --base-paths "$ROOT/P2/adapters/ros2" \
    --merge-install --executor sequential --cmake-args -DBUILD_TESTING=OFF -DCMAKE_BUILD_TYPE=Release
)
source "$BUILD/install/local_setup.bash"
export PYTHONPATH="$ROOT:$PYTHONPATH"
export ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=155 ROS_LOG_DIR="$BUILD/logs"
"$ROOT/S/venv/bin/python" -B -m unittest -v P2.adapters.control.test_controller P2.adapters.ros2.test_channel P2.adapters.ros2.test_stop_channel P2.tests.test_point_validation
```

已验证 S 的 Python 3.10 虚拟环境在加载 Humble 后可直接导入 `rclpy` 和 `yaml`。新 `StepV3` 还需加载上面生成的 `install/local_setup.bash`。测试限域 155，实际 S SDK 专用域 156。独立 SDK 的启动脚本还需使 `P2_CONTROL_PREFIX` 指向同一 `$BUILD/install`。不在闭环性能采集期间构建或运行测试。

## 每次运行的接线

`corridor` 由 [SDK 重置](../simulation/sdk.py)根据真实场景地图、传感器与车型配置绑定。没有有效直道证明时值为 `None`，不影响保守停车。`stop_view` 仅用于撤权后的独立停车校验。示例调用为普通轨迹请求。

控制 SDK 在独立进程的 reset 中固定 [context、vehicle 和 goal](../control/README.md)，stop 或下次 reset 前关闭旧实例。

```python
from P2.adapters.ros2.channel import ControllerServer

server = ControllerServer(context, vehicle, goal, corridor=corridor)
server.start()
# 将 server.identity 与本次冻结清单比较并记录。SDK 停止时调用以下清理。
server.close()
```

规划侧 SDK 每个 reset 新建客户端，首帧前等待服务发现，随后每个世界步只发起一个请求。本拍控制结果只供下一拍更新车体，失联时禁止沿用旧命令。

```python
from P2.adapters.ros2.channel import ControllerClient

client = ControllerClient(context, corridor=corridor)
try:
    if not client.wait_ready(10.0):
        raise RuntimeError("controller_unavailable")
    reply = client.step(dict(now_ms=now_ms, ego=ego, permission=permission,
                             trajectory=trajectory), timeout_s=0.2)
    # 在 S 边界核对回执、授权、时刻及执行限幅，记录实际响应。
finally:
    client.close()
```

- 服务名为 `/p2/simulation/v3/run_<上下文摘要前32位>/control`，客户端和服务端各用进程生命周期独占锁，服务另核对调用方标识及递增请求号。每次 reset 新建上下文和租约。无旧控制节点、旧控制话题或第二个底盘发布者。
- 8 个消息和 `srv/StepV3.srv` 强类型传递控制输入与回执。传输字段 `map_rev`、`seq` 对应业务 `map`、`sequence`。缺省值由 `has_trajectory`、`has_stop_view`、`has_receipt`、`has_cte` 明确区分。`diagnostics_json` 只存诊断与版本证据。
- 业务 v1 固定 SI 单位、坐标和方向，[业务判据](../control/README.md)由服务端独立检查。每次调用包含同机单调截止时间，客户端计入编解码及传输，默认 200 ms，最大 500 ms。超时、重复、无回执或已关闭时，客户端锁定制动，后续旧回复不能恢复运动。服务退出时 S 边界负责禁止旧命令并独立制动。未取得底盘连续反馈时禁止报告停稳。
- `diagnostics` 保存控制进程 PID、域、服务路径、处理耗时与往返耗时（ns）、实测序号、停车持续时间（ms）、轨迹序号、授权与拒绝原因。传输失联时仅保留独立保护的来源和原因，不填造 C1 响应。

## 四列轨迹与历史回读

- 仅生成和注册 `StepV3`。ROS 包版本为 2.0.0，业务头、请求和响应的 `version` 与 `adapter_version` 均保留 1。冻结的 C1.0.0 核心、参数、几何与判据不变。
- `TrajectoryColumns` 以 `x_m`、`y_m`、`yaw_rad`、`speed_mps` 依次传递 4 个 float64 序列。同一下标还原一个业务 Point。最多 4096 点，四列等长、全为有限数，标记无轨迹时禁止隐藏载荷。有效轨迹至少 2 点，站停和跟踪分别执行原控制校验。
- 控制端回传 `wire_version=3`、`trajectory_layout=xy_yaw_speed_columns_f64`、点数和 `trajectory_columns_sha256`。按上述列顺序连续拼接各列小端 IEEE 754 双精度字节。无轨迹对应空字节摘要。请求端核对后才接受回执，校验计入原截止时间。
- 只读保留 V1、V2 声明用于核对历史，CMake 不生成旧服务。按冻结来源和版本只读核对历史记录，V1 不要求 V2 新增字段，V1 与 V2 不要求 V3 的停车见证。未知版本或版本混用拒绝采信。详见[传输测试与回读证据](../../../openspec/changes/implement-p2-mvp/evidence/transport.md)。

## 无车证据范围

2026-12-28 以隔离构建 G1 在 Humble 本机回环环境运行控制端、StepV3、停车见证和逐点校验测试，34/34 通过。旧版单测结果单列。

2026-12-27 在 P5 以 S 的虚拟环境执行 C1 的 10 项与 StepV2 的 11 项测试，21/21 通过。原 StepV1 的 7 项测试保留同一业务预期。新增覆盖全字段二进制回读、错列、非有限值、超限、隐藏轨迹和错误摘要拒绝。独立进程用例逐帧比对 46 帧业务直连与 ROS 的命令、回执和判定，覆盖 450 点轨迹、暂停停稳、恢复、取消及服务退出。其余测试覆盖连续三次重建、重复来源、错车、过期、重放、授权不符、反向、到达、超时迟到、协议和本地域限制。测试使用固定输入向量，未运行仿真，不能计入 MVP 场景或六维性能对比。
